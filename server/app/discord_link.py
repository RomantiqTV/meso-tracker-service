"""Optional Discord link: a customer connects their Discord account from the app (Settings > Account > Connect Discord), and the server
keeps the Subscriber role in the Meso Tracker Discord server in step with their subscription. Nothing about buying, the trial or using
the app depends on this: every Discord call is best-effort, and a failure is logged and retried later, never raised to a licence flow.

Flow
  1. POST /v1/discord/link-start (email + licence key)  -> a Discord authorize URL carrying a signed, 15-minute `state` (customer id).
  2. The customer approves in the browser (scopes: identify = their user id and name; guilds.join = add them to the server if needed).
  3. GET /v1/discord/callback?code&state -> code exchanged for a one-off access token (never stored), user read, link saved,
     the member added to the server if missing, then the roles set. A small HTML page says what happened.
  4. Afterwards the roles follow the subscription: Stripe webhook events, the app's periodic /v1/status, and a sweep (at most once
     every SWEEP_EVERY_S, started by ordinary traffic, so no cron is needed) apply any change. role_state records what Discord was
     last told, so an unchanged customer costs no Discord call.

Who gets what: a paid, active subscription -> Subscriber. A live free trial -> the Trial role, only if DISCORD_TRIAL_ROLE_ID is set.
Anything else -> neither (the member stays in the server, only the role goes)."""
import base64
import hashlib
import hmac
import html
import json
import logging
import threading
import time
import urllib.parse

import requests

log = logging.getLogger("meso.discord")

API = "https://discord.com/api/v10"


def api_base():
    """discord.com, or our Cloudflare Worker when DISCORD_API_BASE is set (Discord sometimes blocks Render's shared IPs)."""
    from .config import settings
    return getattr(settings, "discord_api_base", "") or API


def proxy_headers():
    """The Worker's key, only when going through the Worker (never sent to discord.com)."""
    from .config import settings
    key = getattr(settings, "discord_proxy_key", "")
    return {"X-Proxy-Key": key} if key and getattr(settings, "discord_api_base", "") else {}
STATE_TTL_S = 15 * 60
SWEEP_EVERY_S = 6 * 3600
_sweep_lock = threading.Lock()
_last_sweep = [0.0]


def enabled(s):
    return bool(s.discord_client_id and s.discord_client_secret and s.discord_bot_token and s.discord_guild_id
                and s.discord_subscriber_role_id and s.discord_redirect_uri)


# ---------------------------------------------------------------------------------------------------------------------- signed state
def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(secret, body):
    return _b64u(hmac.new(secret.encode(), b"discord-link-state:" + body.encode(), hashlib.sha256).digest())


def make_state(secret, customer_id, now=None):
    body = _b64u(json.dumps({"cid": str(customer_id), "exp": int((now or time.time()) + STATE_TTL_S)}, separators=(",", ":")).encode())
    return body + "." + _sig(secret, body)


def read_state(secret, state, now=None):
    """-> customer id, or None if the state is forged, malformed or older than 15 minutes."""
    try:
        body, sig = (state or "").split(".")
        if not hmac.compare_digest(sig, _sig(secret, body)):
            return None
        data = json.loads(_unb64u(body))
        if data.get("exp", 0) < (now or time.time()):
            return None
        return data.get("cid") or None
    except Exception:
        return None


def authorize_url(s, customer_id):
    q = {"client_id": s.discord_client_id, "response_type": "code", "redirect_uri": s.discord_redirect_uri,
         "scope": "identify guilds.join", "state": make_state(s.jwt_secret, customer_id), "prompt": "consent"}
    return "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(q)


# ---------------------------------------------------------------------------------------------------------------------- Discord HTTP
class DiscordError(Exception):
    def __init__(self, status, text="", retry_after=None):
        super().__init__(f"discord {status}: {text[:200]}")
        self.status = status
        self.retry_after = retry_after          # seconds Discord asked us to wait (429 only), when it said


MAX_INLINE_WAIT_S = 6.0                         # a 429 asking for longer than this is not waited out inside a request: it fails at once


def wait_words(seconds):
    """A wait for people: "in a minute", "in about 15 minutes", "in about 3 hours", "later today" / "tomorrow"."""
    s = float(seconds or 600)
    if s <= 90:
        return "in a minute"
    if s < 90 * 60:
        return f"in about {round(s / 60)} minutes"
    if s < 8 * 3600:
        h = round(s / 3600)
        return f"in about {h} hour{'s' if h != 1 else ''}"
    return "later today" if s < 16 * 3600 else "tomorrow"


def rate_limit(r, method, path):
    """A 429 from Discord -> (seconds to wait, kind). kind: "route" (normal per-route limit), "global", or "cloudflare" (the IP itself is
    blocked for a while: an HTML/plain answer without Discord's JSON; on shared hosting other apps on the same IP can cause it). Logged
    with the details needed to tell them apart (never the request body)."""
    ra_header = r.headers.get("Retry-After")
    try:
        j = r.json()
        wait = float(j.get("retry_after", ra_header or 1.0))
        kind = "global" if j.get("global") else "route"
    except Exception:
        try:
            wait = float(ra_header) if ra_header else 600.0
        except ValueError:
            wait = 600.0
        kind = "cloudflare"
    log.warning("discord 429 on %s %s: kind=%s retry_after=%.1fs scope=%s bucket=%s body=%r", method, path.split("?")[0], kind, wait,
                r.headers.get("X-RateLimit-Scope"), r.headers.get("X-RateLimit-Bucket"), (r.text or "")[:160])
    return wait, kind


def _req(method, path, *, bot=None, bearer=None, json_body=None, data=None, timeout=8):
    headers = {"User-Agent": "DiscordBot (https://mesotracker.pro, 1.0)", **proxy_headers()}
    if bot:
        headers["Authorization"] = "Bot " + bot
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    for _ in range(3):
        r = requests.request(method, api_base() + path, headers=headers, json=json_body, data=data, timeout=timeout)
        if r.status_code == 429:
            wait, kind = rate_limit(r, method, path)
            if kind == "cloudflare" or wait > MAX_INLINE_WAIT_S:
                raise DiscordError(429, f"rate limited ({kind}) for {wait:.0f}s", retry_after=wait)    # retrying now only extends a block
            time.sleep(wait + 0.1)
            continue
        if r.status_code >= 400:
            raise DiscordError(r.status_code, r.text)
        return r.json() if r.content else None
    raise DiscordError(429, "rate limited", retry_after=None)


def exchange_code(s, code):
    """-> access token (used at once, never stored)."""
    tok = _req("POST", "/oauth2/token", data={"client_id": s.discord_client_id, "client_secret": s.discord_client_secret,
                                              "grant_type": "authorization_code", "code": code, "redirect_uri": s.discord_redirect_uri})
    return tok["access_token"]


def get_user(access_token):
    u = _req("GET", "/users/@me", bearer=access_token)
    return u["id"], (u.get("global_name") or u.get("username") or "")[:100], u.get("username") or ""


def add_member(s, user_id, access_token, role_ids):
    """Adds the user to the server (guilds.join). If they are already a member Discord changes nothing (204), roles are set separately."""
    body = {"access_token": access_token}
    if role_ids:
        body["roles"] = role_ids
    _req("PUT", f"/guilds/{s.discord_guild_id}/members/{user_id}", bot=s.discord_bot_token, json_body=body)


def _set_role(s, user_id, role_id, on):
    _req("PUT" if on else "DELETE", f"/guilds/{s.discord_guild_id}/members/{user_id}/roles/{role_id}", bot=s.discord_bot_token)


# ---------------------------------------------------------------------------------------------------------------------- entitlement + sync
def desired(cur, customer_id, s):
    """'subscriber' | 'trial' | 'none'. Paid = an active real (Stripe) subscription; trial = a live free trial, only when a Trial role is configured."""
    cur.execute("SELECT 1 FROM subscriptions WHERE customer_id = %s AND status = 'active' AND stripe_subscription_id NOT LIKE 'trial%%' LIMIT 1",
                (customer_id,))
    if cur.fetchone():
        return "subscriber"
    if s.discord_trial_role_id:
        cur.execute("SELECT 1 FROM subscriptions WHERE customer_id = %s AND stripe_subscription_id LIKE 'trial%%' AND status = 'trialing' "
                    "AND (current_period_end IS NULL OR current_period_end > now()) LIMIT 1", (customer_id,))
        if cur.fetchone():
            return "trial"
    return "none"


def apply(s, user_id, want):
    """Makes Discord match `want`. -> the role_state to record ('absent' when the user is not in the server)."""
    sub, trial = s.discord_subscriber_role_id, s.discord_trial_role_id
    try:
        _set_role(s, user_id, sub, want == "subscriber")
        if trial:
            _set_role(s, user_id, trial, want == "trial")
    except DiscordError as e:
        if e.status == 404:                               # not in the server (left, or never joined): nothing to set; retried on the next sweep
            return "absent"
        raise
    return want


def get_link(cur, customer_id):
    cur.execute("SELECT * FROM discord_links WHERE customer_id = %s", (customer_id,))
    return cur.fetchone()


def sync_customer(s, conn, customer_id, force=False):
    """Best-effort: brings one linked customer's roles in line with their subscription. Never raises. -> new role_state or None."""
    if not enabled(s):
        return None
    try:
        cur = conn.cursor()
        link = get_link(cur, customer_id)
        if not link:
            return None
        want = desired(cur, customer_id, s)
        if not force and link["role_state"] == want:
            return want
        state = apply(s, link["discord_user_id"], want)
        cur.execute("UPDATE discord_links SET role_state = %s, synced_at = now() WHERE customer_id = %s", (state, customer_id))
        conn.commit()
        log.info("discord roles for customer %s: %s -> %s", customer_id, link["role_state"], state)
        return state
    except Exception:
        log.exception("discord role sync failed for customer %s", customer_id)
        try:
            conn.rollback()
        except Exception:
            pass
        return None


def sync_later(s, connect, customer_id):
    """sync_customer on a background thread with its own connection: for request paths (the app's /v1/status) that must never wait on Discord."""
    if not enabled(s):
        return

    def run():
        try:
            with connect() as conn:
                sync_customer(s, conn, customer_id)
        except Exception:
            log.exception("background discord sync failed")
    threading.Thread(target=run, daemon=True).start()


def link(s, conn, customer_id, user_id, username, access_token):
    """Saves the link (moving this Discord account off any other licence first), adds the member to the server if needed and sets the roles.
    -> (role_state, joined_now: bool)."""
    cur = conn.cursor()
    cur.execute("SELECT customer_id FROM discord_links WHERE discord_user_id = %s AND customer_id <> %s", (user_id, customer_id))
    prev = cur.fetchone()
    if prev:                                              # the same Discord account was linked to another licence: that link ends
        cur.execute("DELETE FROM discord_links WHERE customer_id = %s", (prev["customer_id"],))
    old = get_link(cur, customer_id)
    if old and old["discord_user_id"] != user_id:         # this licence moves to a different Discord account: the old one loses its roles
        try:
            apply(s, old["discord_user_id"], "none")
        except Exception:
            log.exception("could not clear roles of the previously linked Discord account")
    cur.execute("INSERT INTO discord_links (customer_id, discord_user_id, discord_username, role_state) VALUES (%s, %s, %s, 'none') "
                "ON CONFLICT (customer_id) DO UPDATE SET discord_user_id = EXCLUDED.discord_user_id, discord_username = EXCLUDED.discord_username, "
                "linked_at = now(), role_state = 'none'", (customer_id, user_id, username))
    conn.commit()
    want = desired(cur, customer_id, s)
    joined = False
    roles = [s.discord_subscriber_role_id] if want == "subscriber" else ([s.discord_trial_role_id] if want == "trial" else [])
    try:
        add_member(s, user_id, access_token, roles)
        joined = True
    except DiscordError as e:
        log.warning("could not add Discord user to the server: %s", e)
    try:
        state = apply(s, user_id, want)
    except Exception:                                     # Discord refused or is down: the link stands, role_state stays 'none', the sweep retries
        log.exception("could not set Discord roles right after linking")
        return "none", joined
    cur.execute("UPDATE discord_links SET role_state = %s, synced_at = now() WHERE customer_id = %s", (state, customer_id))
    conn.commit()
    return state, joined


def unlink(s, conn, customer_id):
    """Removes the roles (best-effort) and forgets the link. -> True if there was one."""
    cur = conn.cursor()
    l = get_link(cur, customer_id)
    if not l:
        return False
    if enabled(s):
        try:
            apply(s, l["discord_user_id"], "none")
        except Exception:
            log.exception("could not clear roles on unlink")
    cur.execute("DELETE FROM discord_links WHERE customer_id = %s", (customer_id,))
    conn.commit()
    return True


def info(cur, customer_id):
    """For the app's Account tab: {"discord_username": name or None}."""
    try:
        l = get_link(cur, customer_id)
    except Exception:
        return {"discord_username": None}
    return {"discord_username": l["discord_username"] if l else None}


def sweep(s, connect):
    """Re-checks every linked customer whose recorded role_state differs from what they should have now (trials and cancellations that
    produced no event reach Discord here), plus members recorded 'absent' (they may have joined since)."""
    if not enabled(s):
        return 0
    n = 0
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT customer_id FROM discord_links")
        ids = [r["customer_id"] for r in cur.fetchall()]
        for cid in ids:
            if sync_customer(s, conn, cid) is not None:
                n += 1
    return n


def maybe_sweep(s, connect, now=None):
    """Starts a background sweep if the last one was more than SWEEP_EVERY_S ago. Called from ordinary requests; returns at once."""
    if not enabled(s):
        return False
    t = now or time.time()
    if t - _last_sweep[0] < SWEEP_EVERY_S or not _sweep_lock.acquire(blocking=False):
        return False
    _last_sweep[0] = t

    def run():
        try:
            sweep(s, connect)
        except Exception:
            log.exception("discord sweep failed")
        finally:
            _sweep_lock.release()
    threading.Thread(target=run, daemon=True).start()
    return True


# ---------------------------------------------------------------------------------------------------------------------- callback page
def page(title, body, invite_url=""):
    btn = (f'<p><a class="b" href="{html.escape(invite_url)}">Open the Meso Tracker Discord</a></p>' if invite_url else "")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} - Meso Tracker</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#2590ea;font:16px/1.5 system-ui,Segoe UI,sans-serif;color:#2c1404}}
.c{{background:#fffaea;border:3px solid #e2b062;border-radius:14px;padding:28px 32px;max-width:460px;box-shadow:0 8px 30px rgba(0,0,0,.2)}}
h1{{margin:0 0 8px;font-size:22px}} p{{margin:8px 0}} .b{{display:inline-block;margin-top:8px;background:#5865f2;color:#fff;text-decoration:none;
padding:10px 16px;border-radius:8px;font-weight:600}} small{{color:#7a5a3c}}</style></head><body><div class="c"><h1>{html.escape(title)}</h1>
<p>{body}</p>{btn}<p><small>You can close this tab and go back to Meso Tracker.</small></p></div></body></html>"""
