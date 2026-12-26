"""The Meso Tracker licence server. Run locally:  uvicorn app.main:app --reload --port 8000  (from server/, with env vars set -
see ../../SETUP.md). On Render, render.yaml points at this same app."""
import html
import logging
import time

import stripe
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr

from . import billing, contrib, crashes, db, discord_link, email, hunts, memo, prices, ratelimit, referrals, repo, security, trials, usage, versioning, web
from .config import settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("meso.server")

app = FastAPI(title="Meso Tracker Licence Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.site_url, "null"],      # "null" = file:// during local testing of the static site
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],       # Authorization: the browser tracker (web.py)
)


@app.on_event("startup")
def _startup():
    db.run_migrations()


db.after_use.append(lambda: memo.usage_buffer.flush_later(db.connect_quiet))


@app.on_event("shutdown")
def _shutdown():
    try:
        memo.web_slots.save(db.connect_quiet, web.STALE_S)
        if db.idle_s() < 240:                                    # still awake: writing the waiting counts costs nothing
            memo.usage_buffer.flush(db.connect_quiet)
    except Exception:
        log.exception("shutdown save failed")


@app.get("/healthz")
def healthz():
    discord_link.maybe_sweep(settings, db.connect)          # Render's health checks keep the Discord role sweep ticking: no cron needed
    if hunts.enabled(settings):
        hunts.worker(settings, db.connect).maybe_sweep()     # Hunting Board: take down cards whose app stopped sending (at most once a minute)
    return {"ok": True}


def _version_info():
    return {"latest_version": settings.latest_version, "min_supported_version": settings.min_supported_version,
            "download_url": settings.download_url, "release_notes": settings.release_notes}


@app.get("/v1/version")
def version(request: Request):
    """Public, no login needed - the app checks this before showing the login window too, so even someone who downloaded
    an old installer months ago and hasn't activated yet finds out immediately. Edit LATEST_VERSION/MIN_SUPPORTED_VERSION/
    RELEASE_NOTES in Render's env vars whenever you ship a build; no redeploy needed, this just reads them each request.
    Every launch calls this, so it is also where app opens are counted (usage.py; written when the database is next awake: memo.py)."""
    memo.usage_buffer.note_open(settings.key_pepper, _client_ip(request))
    return _version_info()


# ---------------------------------------------------------------------------------------------------------------------- checkout
class CheckoutBody(BaseModel):
    email: EmailStr | None = None
    plan: str = "monthly"       # "monthly" | "6mo" | "yearly" - see billing.PLAN_PRICE_ATTR; "lifetime" while the sale is on
    ref: str | None = None      # a friend's referral code (referrals.py)


@app.post("/v1/checkout")
def checkout(body: CheckoutBody, request: Request):
    if not ratelimit.allow("checkout:" + _client_ip(request), max_per_window=10, window_s=60):
        raise HTTPException(429, "Too many requests, try again shortly")
    if body.plan == "lifetime":
        if not billing.lifetime_on_sale():
            raise HTTPException(410, "The lifetime sale has ended")
        if body.email:
            with db.connect() as conn:
                if repo.has_lifetime(conn.cursor(), body.email.strip().lower()):
                    raise HTTPException(409, "That email already has lifetime access")
    elif body.plan not in billing.PLAN_PRICE_ATTR:
        raise HTTPException(400, "Unknown plan")
    ref_code, discount = None, False
    if body.email and body.plan != "lifetime":              # the friend discount is for subscriptions
        try:
            with db.connect() as conn:
                cur = conn.cursor()
                mail = body.email.strip().lower()
                existing = repo.get_referral_by_referee(cur, repo.get_customer_by_email(cur, mail)["id"]) if repo.get_customer_by_email(cur, mail) else None
                if existing and existing["status"] == "pending":
                    discount = True                                   # signed up with a code, now paying
                elif not repo.get_customer_by_email(cur, mail) and body.ref and repo.get_customer_by_code(cur, referrals.normalize_code(body.ref)):
                    ref_code, discount = referrals.normalize_code(body.ref), True       # brand new and paying straight away
        except Exception:
            log.exception("referral lookup at checkout failed")
    try:
        url = billing.create_checkout_session(settings, body.email, body.plan, ref_code=ref_code, friend_discount=discount)
    except ValueError:
        raise HTTPException(503, "That plan isn't available yet - try Monthly, or try again later")
    return {"url": url}


class PortalBody(BaseModel):
    email: EmailStr
    license_key: str


@app.post("/v1/billing-portal")
def billing_portal(body: PortalBody):
    """Requires the licence key too (not just the email) so a billing-portal link can't be generated for someone else's account
    just by guessing their email address."""
    with db.connect() as conn:
        cur = conn.cursor()
        customer = repo.get_customer_by_email(cur, body.email.strip().lower())
        lic = repo.get_license_by_key_hash(cur, body.email.strip().lower(), security.hash_key(body.license_key, settings.key_pepper)) \
            if customer else None
        if not customer or not lic:
            raise HTTPException(401, "Invalid email or licence key")
    if not customer["stripe_customer_id"]:                  # a free-trial customer has no Stripe customer yet: "Manage billing" leads to the plans instead
        return {"url": settings.site_url + "/#pricing"}
    return {"url": billing.create_billing_portal_session(settings, customer["stripe_customer_id"])}


# ---------------------------------------------------------------------------------------------------------------------- webhook
@app.post("/v1/webhooks/stripe")
async def stripe_webhook(request: Request, stripe_signature: str = Header(None, alias="stripe-signature")):
    payload = await request.body()
    try:
        event = billing.verify_and_parse(settings, payload, stripe_signature)
    except (stripe.error.SignatureVerificationError, ValueError):
        raise HTTPException(400, "Invalid signature")
    with db.connect() as conn:
        result = billing.handle_event(settings, conn, event)
    memo.web_slots.forget_live()                                    # a cancellation or payment reaches browser trackers at their next heartbeat
    if event["type"].startswith("customer.subscription."):              # a friend cancelling must void or claw back a referral reward promptly
        referrals.maybe_sweep(settings, db.connect, min_gap_s=60)
    log.info("stripe webhook %s: %s", event["type"], result)
    return {"received": True}


# ---------------------------------------------------------------------------------------------------------------------- licensing
class ActivateBody(BaseModel):
    email: EmailStr
    license_key: str
    hwid: str
    app_version: str = ""


def _client_ip(request: Request):
    fwd = request.headers.get("x-forwarded-for")
    return (fwd.split(",")[0].strip() if fwd else request.client.host) or "unknown"


def _authenticate(cur, email, license_key, app_version=""):
    """-> license row, or raises HTTPException. Shared by /activate and /status. A client reporting a version older than
    settings.min_supported_version is refused with 426 (the standard "Upgrade Required" status) - this is REAL
    enforcement of a required update, not just a UI suggestion: an old client simply can't get a session token."""
    if versioning.is_older(app_version, settings.min_supported_version):
        raise HTTPException(426, f"This version of Meso Tracker is no longer supported. Please download the latest "
                                  f"version from {settings.download_url}")
    if not security.is_well_formed_key(license_key):
        raise HTTPException(401, "Invalid email or licence key")
    customer = repo.get_customer_by_email(cur, email)
    if not customer:
        raise HTTPException(401, "Invalid email or licence key")
    lic = repo.get_license_by_key_hash(cur, email, security.hash_key(license_key, settings.key_pepper))
    if not lic:
        raise HTTPException(401, "Invalid email or licence key")
    if not repo.has_active_subscription(cur, customer["id"]):
        trial = repo.get_trial(cur, customer["id"])
        if trial and trial["status"] == "trialing":             # a trial row that is still 'trialing' but no longer live = its days ran out
            raise HTTPException(402, trials.ended_message(settings))
        raise HTTPException(402, "Your subscription isn't active - update your payment method and try again")
    return customer, lic


def _account_info(cur, customer_id):
    """Shown in the app's Settings > Account tab: subscription status and when the current period ends."""
    sub = repo.get_subscription_for_customer(cur, customer_id)
    dl = discord_link.info(cur, customer_id) if discord_link.enabled(settings) else {"discord_username": None}
    try:
        cur.execute("SAVEPOINT referral_block")                           # a failing query here must not poison the login's transaction
        ref = referrals.account_block(cur, settings, customer_id)         # the invite code shown in Settings > Account; it must never break a login
        cur.execute("RELEASE SAVEPOINT referral_block")
    except Exception:
        log.exception("referral block failed")
        try:
            cur.execute("ROLLBACK TO SAVEPOINT referral_block")
        except Exception:
            pass
        ref = {}
    if not sub:
        return {"subscription_status": None, "current_period_end": None, **dl, **ref}
    end = sub["current_period_end"]
    return {"subscription_status": sub["status"], "current_period_end": end.isoformat() if end else None, **dl, **ref}


@app.post("/v1/activate")
def activate(body: ActivateBody, request: Request, background: BackgroundTasks):
    ip = _client_ip(request)
    if not ratelimit.allow("activate:" + ip, max_per_window=20, window_s=60):
        raise HTTPException(429, "Too many attempts, try again shortly")
    if not security.is_well_formed_hwid(body.hwid):
        raise HTTPException(400, "Malformed hardware id")
    email = body.email.strip().lower()
    with db.connect() as conn:
        cur = conn.cursor()
        customer, lic = _authenticate(cur, email, body.license_key, body.app_version)
        if lic["hwid"] is None:
            try:
                trials.on_bind(settings, cur, customer["id"], body.hwid)       # free trial: one PC per trial, and the first activation starts the clock
            except trials.TrialError as e:
                repo.log_activation(cur, lic["id"], "denied_trial_device", body.hwid, ip, body.app_version)
                conn.commit()
                raise HTTPException(e.status, e.message)
            repo.bind_hwid(cur, lic["id"], body.hwid)
            event = "activate"
        elif lic["hwid"] == body.hwid:
            event = "reactivate"
        else:
            repo.log_activation(cur, lic["id"], "denied_hwid_mismatch", body.hwid, ip, body.app_version)
            conn.commit()
            raise HTTPException(409, "This licence is already active on another PC. Open the app on that PC and choose "
                                      "'Deactivate this device' in Settings, then try again here.")
        repo.log_activation(cur, lic["id"], event, body.hwid, ip, body.app_version)
        account = _account_info(cur, customer["id"])
        ttl, grace = trials.session_limits(settings, cur, customer["id"])
        conn.commit()
    background.add_task(usage.record_customer, db.connect, customer["id"], body.app_version)
    token = security.issue_session(settings.jwt_secret, str(customer["id"]), str(lic["id"]), body.hwid, ttl)
    return {"session_token": token, "expires_in_hours": ttl, "offline_grace_hours": grace, **account, **_version_info()}


class StatusBody(BaseModel):
    email: EmailStr
    license_key: str
    hwid: str
    app_version: str = ""


@app.post("/v1/status")
def status(body: StatusBody, request: Request, background: BackgroundTasks):
    """Re-validate a device that's already activated (periodic phone-home, no HWID binding change). Also what the app calls right
    after a cancellation to confirm it should stop working, and - since every running copy calls this periodically - where a
    required-update refusal (426) actually reaches people who are already logged in, not just new activations."""
    ip = _client_ip(request)
    if not ratelimit.allow("status:" + ip, max_per_window=30, window_s=60):
        raise HTTPException(429, "Too many attempts, try again shortly")
    email = body.email.strip().lower()
    with db.connect() as conn:
        cur = conn.cursor()
        customer, lic = _authenticate(cur, email, body.license_key, body.app_version)
        if lic["hwid"] != body.hwid:
            raise HTTPException(409, "This licence is active on a different PC")
        account = _account_info(cur, customer["id"])
        ttl, grace = trials.session_limits(settings, cur, customer["id"])
        if account.get("discord_username"):
            discord_link.sync_later(settings, db.connect, customer["id"])    # background, best-effort: a login never waits on Discord
    background.add_task(usage.record_customer, db.connect, customer["id"], body.app_version)
    background.add_task(referrals.maybe_sweep, settings, db.connect)
    token = security.issue_session(settings.jwt_secret, str(customer["id"]), str(lic["id"]), body.hwid, ttl)
    return {"session_token": token, "expires_in_hours": ttl, "offline_grace_hours": grace, **account, **_version_info()}


class TrialBody(BaseModel):
    email: EmailStr
    ref: str | None = None


@app.post("/v1/trial")
def start_trial(body: TrialBody, request: Request):
    """Free trial, no card: creates a customer + licence + trial and EMAILS the key (the email is the verification). The TRIAL_DAYS clock starts when the app is first opened with that key."""
    ip = _client_ip(request)
    mail = body.email.strip().lower()
    if not ratelimit.allow("trial:" + ip, max_per_window=6, window_s=3600) or not ratelimit.allow("trialmail:" + mail, max_per_window=3, window_s=3600):
        raise HTTPException(429, "Too many attempts, try again later")
    with db.connect() as conn:
        cur = conn.cursor()
        days = settings.trial_days
        try:
            raw_key = trials.sign_up(settings, cur, mail, ip)
            if body.ref:                                                 # a friend's code: a longer trial, and the friend is linked to whoever invited them
                try:
                    friend = repo.get_customer_by_email(cur, mail)
                    if friend and referrals.guarded_register(cur, body.ref, friend, ip):
                        repo.set_trial_days(cur, friend["id"], referrals.FRIEND_TRIAL_DAYS)
                        days = referrals.FRIEND_TRIAL_DAYS
                except Exception:
                    log.exception("referral register at sign-up failed")        # a bad code must never stop a trial
        except trials.TrialError as e:
            raise HTTPException(e.status, e.message)
        except Exception as e:                                       # e.g. a race on the unique email / mailbox constraints
            if type(e).__name__ == "UniqueViolation":
                raise HTTPException(409, "That email has already had a free trial or has an account.")
            raise
        try:
            email.send_trial_welcome(settings, mail, raw_key, settings.download_url, days)
        except Exception:
            conn.rollback()                                          # nothing was created: they can simply try again
            log.exception("trial welcome email did not send")
            raise HTTPException(502, "We couldn't send the email just now. Please try again in a minute.")
        conn.commit()
    return {"ok": True, "days": days}


class DeactivateBody(BaseModel):
    email: EmailStr
    license_key: str


@app.post("/v1/deactivate")
def deactivate(body: DeactivateBody, request: Request):
    """Frees this licence's device slot (e.g. moving to a new PC). Knowing the e-mail + licence key is the only credential - same
    as every other endpoint here - so this can't be used to kick someone else off their own device."""
    with db.connect() as conn:
        cur = conn.cursor()
        customer, lic = _authenticate(cur, body.email.strip().lower(), body.license_key)
        repo.clear_hwid(cur, lic["id"])
        repo.log_activation(cur, lic["id"], "deactivate", lic["hwid"], _client_ip(request), "")
        conn.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------------------------------------------------- optional Discord link
class DiscordBody(BaseModel):
    email: EmailStr
    license_key: str


def _discord_customer(body, request):
    if not discord_link.enabled(settings):
        raise HTTPException(503, "Connecting Discord isn't available right now")
    if not ratelimit.allow("discord:" + _client_ip(request), max_per_window=20, window_s=60):
        raise HTTPException(429, "Too many attempts, try again shortly")
    mail = body.email.strip().lower()
    with db.connect() as conn:
        cur = conn.cursor()
        customer = repo.get_customer_by_email(cur, mail)
        lic = repo.get_license_by_key_hash(cur, mail, security.hash_key(body.license_key, settings.key_pepper)) \
            if customer and security.is_well_formed_key(body.license_key) else None
        if not customer or not lic:
            raise HTTPException(401, "Invalid email or licence key")
    return customer


@app.post("/v1/discord/link-start")
def discord_link_start(body: DiscordBody, request: Request):
    """Optional. -> {"url"}: the Discord page where the customer approves the link. Any valid licence may link (the role follows the subscription)."""
    customer = _discord_customer(body, request)
    return {"url": discord_link.authorize_url(settings, customer["id"])}


@app.post("/v1/discord/me")
def discord_me(body: DiscordBody, request: Request):
    customer = _discord_customer(body, request)
    with db.connect() as conn:
        return discord_link.info(conn.cursor(), customer["id"])


@app.post("/v1/discord/unlink")
def discord_unlink(body: DiscordBody, request: Request):
    customer = _discord_customer(body, request)
    with db.connect() as conn:
        return {"unlinked": discord_link.unlink(settings, conn, customer["id"])}


@app.get("/v1/discord/callback", response_class=HTMLResponse)
def discord_callback(code: str = "", state: str = "", error: str = ""):
    """Discord sends the browser here after the customer approves (or cancels). Answers with a small page, never JSON."""
    inv = settings.discord_invite_url
    if not discord_link.enabled(settings):
        return HTMLResponse(discord_link.page("Not available", "Connecting Discord isn't available right now."), status_code=503)
    if error:
        return HTMLResponse(discord_link.page("Not connected", "You cancelled on Discord, so nothing was changed. "
                                                                 "You can try again from Settings &gt; Account in Meso Tracker."))
    cid = discord_link.read_state(settings.jwt_secret, state)
    if not cid or not code:
        return HTMLResponse(discord_link.page("Link expired", "This link is too old or not valid. Click <b>Connect Discord</b> "
                                                               "in Meso Tracker again."), status_code=400)
    try:
        token = discord_link.exchange_code(settings, code)
        uid, name, _handle = discord_link.get_user(token)
    except discord_link.DiscordError as e:
        if e.status == 429:
            log.warning("discord oauth exchange rate limited: %s", e)
            return HTMLResponse(discord_link.page("Discord is busy", "Discord is limiting requests from our server right now, so the link didn't go "
                                                                     f"through. Please try again {discord_link.wait_words(e.retry_after)} from "
                                                                     "Settings &gt; Account in Meso Tracker."), status_code=503)
        log.exception("discord oauth exchange failed")
        return HTMLResponse(discord_link.page("Something went wrong", "Discord didn't confirm the link (sign-in step). Please try again in a minute."),
                            status_code=502)
    except Exception:
        log.exception("discord oauth exchange failed")
        return HTMLResponse(discord_link.page("Something went wrong", "Discord didn't confirm the link (sign-in step). Please try again in a minute."), status_code=502)
    with db.connect() as conn:
        try:
            now_state, _joined = discord_link.link(settings, conn, cid, uid, name, token)
        except Exception:
            log.exception("discord link failed")
            return HTMLResponse(discord_link.page("Something went wrong", "Your Discord account couldn't be linked (saving step). Please try again in a minute."),
                                status_code=500)
    who = html.escape(name)
    if now_state == "subscriber":
        msg = f"Linked to <b>{who}</b>. You now have the <b>Subscriber</b> role in the Meso Tracker Discord."
    elif now_state == "trial":
        msg = f"Linked to <b>{who}</b>. You have the <b>Trial</b> role; it becomes <b>Subscriber</b> when you subscribe."
    elif now_state == "absent":
        msg = f"Linked to <b>{who}</b>. Join the Meso Tracker Discord and your role is added within a few hours."
    else:
        msg = f"Linked to <b>{who}</b>. The Subscriber role is added automatically while your subscription is active."
    return HTMLResponse(discord_link.page("Discord connected", msg, inv))


# ---------------------------------------------------------------------------------------------------------------------- the Hunting Board (optional)
class HuntBeatBody(BaseModel):
    session_key: str
    paused: bool = False
    show_as: str = "anon"              # "discord" (needs a linked Discord account) | "anon" (a stable codename)
    recap: bool = False
    data: dict = {}


class HuntEndBody(BaseModel):
    session_key: str = ""
    recap: bool | None = None
    data: dict | None = None


def _hunt_session(authorization):
    if not hunts.enabled(settings):
        raise HTTPException(503, "The Hunting Board isn't available right now")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Missing session token")
    try:
        return security.verify_session(settings.jwt_secret, token.strip())["cid"]
    except (security.TokenError, ValueError, KeyError):
        raise HTTPException(401, "Invalid or expired session")


@app.post("/v1/hunt/beat")
def hunt_beat(body: HuntBeatBody, authorization: str = Header(default="")):
    """About once a minute while a customer who chose "Share my live hunt" is farming. Only stores; the card is drawn in the background."""
    cid = _hunt_session(authorization)
    if not ratelimit.allow("hunt:" + cid, max_per_window=6, window_s=60):
        raise HTTPException(429, "Too many updates")
    w = hunts.worker(settings, db.connect)
    with db.connect() as conn:
        jobs = hunts.beat(settings, conn, cid, body.session_key, body.paused, body.show_as, body.recap, body.data)
    w.submit(jobs)
    w.maybe_sweep()
    return {"ok": True}


@app.post("/v1/hunt/end")
def hunt_end(body: HuntEndBody, authorization: str = Header(default="")):
    """The hunt is over (sharing switched off, session reset, app closed): the card comes down, the recap goes up if chosen."""
    cid = _hunt_session(authorization)
    if not ratelimit.allow("huntend:" + cid, max_per_window=10, window_s=60):
        raise HTTPException(429, "Too many updates")
    with db.connect() as conn:
        jobs = hunts.end(settings, conn, cid, body.session_key, body.data, body.recap)
    hunts.worker(settings, db.connect).submit(jobs)
    return {"ok": True, "ended": bool(jobs)}


# ---------------------------------------------------------------------------------------------------------------------- opt-in failed-read contributions
class ContribBody(BaseModel):
    items: list[dict]


def _contrib_who(authorization):
    """Bearer session token (the one /v1/activate and /v1/status hand out) -> the uploader's keyed-hash id. 401 on anything wrong."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Missing session token")
    try:
        payload = security.verify_session(settings.jwt_secret, token.strip())
    except (security.TokenError, ValueError):
        raise HTTPException(401, "Invalid or expired session")
    return contrib.contributor_id(settings.key_pepper, payload.get("lid", ""))


@app.post("/v1/contrib")
def contrib_upload(body: ContribBody, authorization: str = Header(default="")):
    """Stores crops of failed pickup-line reads from customers who opted in (contrib.py). 503 when the feature is not configured."""
    store = contrib.get_store()
    if store is None:
        raise HTTPException(503, "Contributions are not enabled")
    who = _contrib_who(authorization)
    if not ratelimit.allow("contrib:" + who, max_per_window=12, window_s=60):
        raise HTTPException(429, "Too many uploads, try again shortly")
    return contrib.accept(store, who, body.items)


class CrashBody(BaseModel):
    reports: list[dict]


@app.post("/v1/crash")
def crash_upload(body: CrashBody, authorization: str = Header(default="")):
    """Stores the native crash dump(s) an app found from its previous run (crashes.py): version / Windows / numpy header + every thread's stack. 503 when not configured."""
    store = crashes.get_store()
    if store is None:
        raise HTTPException(503, "Crash reports are not enabled")
    who = _contrib_who(authorization)
    if not ratelimit.allow("crash:" + who, max_per_window=6, window_s=60):
        raise HTTPException(429, "Too many uploads, try again shortly")
    return crashes.accept(store, who, body.reports)


@app.post("/v1/contrib/delete")
def contrib_delete(authorization: str = Header(default="")):
    """Deletes everything this licence ever contributed (the app's "Delete my contributed data" button), crash reports included."""
    store = contrib.get_store()
    if store is None:
        raise HTTPException(503, "Contributions are not enabled")
    who = _contrib_who(authorization)
    deleted = store.delete_all(who)
    cs = crashes.get_store()
    if cs is not None:
        deleted += cs.delete_crashes(who)
    return {"deleted": deleted}


# ---------------------------------------------------------------------------------------------------------------------- shared market price list
@app.get("/v1/prices")
def get_market_prices(response: Response, authorization: str = Header(default=""), if_none_match: str = Header(default="")):
    """The latest market price list (items: name, category, price, npc_buy, npc_sell, sold), for licensed apps only (same session token as /v1/contrib). Sends an
    ETag, so the app's startup / hourly refresh costs a 304 when nothing changed. 503 until the operator's push has delivered a first list."""
    who = _contrib_who(authorization)
    if not ratelimit.allow("prices:" + who, max_per_window=30, window_s=60):
        raise HTTPException(429, "Too many requests, try again shortly")
    cid = security.verify_session(settings.jwt_secret, authorization.partition(" ")[2].strip()).get("cid")
    if cid:                                                  # fetched at launch and hourly: keeps a running app counted as one login (usage.py)
        memo.usage_buffer.note_customer(cid)                     # noted before the read below, so a first read writes it straight away
    row = memo.price_list.get(db.connect)
    if not row:
        raise HTTPException(503, "No price list yet")
    tag = prices.etag(row["generated_at"], row["item_count"])
    if prices.etag_matches(if_none_match, tag):
        return Response(status_code=304, headers={"ETag": tag})
    response.headers["ETag"] = tag
    response.headers["Cache-Control"] = "private, max-age=60"
    return prices.payload(row["generated_at"], row["items"])


@app.post("/v1/admin/prices")
def push_market_prices(body: dict, x_push_key: str = Header(default="")):
    """The operator's hourly push (tools/push_prices.py on the PC that holds the meso.watch session), merged with the stored list: a price this push
    lacks is kept from an earlier one for up to prices.HOLD_DAYS (each row's priced_at says when it was seen). Disabled (404) unless PRICES_PUSH_KEY
    is set in the environment and matches; a list with too few items or too few prices is refused (400), never stored."""
    import hmac
    if not settings.prices_push_key or not hmac.compare_digest(x_push_key.encode(), settings.prices_push_key.encode()):
        raise HTTPException(404)
    try:
        generated_at, items = prices.validate_push(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    new = sum(1 for i in items if i["price"] is not None)
    items = memo.price_list.push(db.connect, generated_at, items, db.idle_s())
    held = sum(1 for i in items if i["price"] is not None) - new
    return {"stored": len(items), "generated_at": generated_at.isoformat(), "priced": new, "held": held}


@app.get("/v1/referral/check")
def referral_check(code: str, request: Request):
    """For the website: is this a real code, and what does the friend get? Says nothing about whose it is."""
    if not ratelimit.allow("refcheck:" + _client_ip(request), max_per_window=30, window_s=60):
        raise HTTPException(429, "Too many attempts, try again shortly")
    with db.connect() as conn:
        ok = repo.get_customer_by_code(conn.cursor(), referrals.normalize_code(code)) is not None
    return {"valid": ok, "trial_days": referrals.FRIEND_TRIAL_DAYS, "discount_cents": referrals.FRIEND_DISCOUNT_CENTS} if ok else {"valid": False}


class RedeemBody(BaseModel):
    email: EmailStr
    license_key: str
    code: str


@app.post("/v1/referral/redeem")
def referral_redeem(body: RedeemBody, request: Request):
    """The app's "Have a friend's code?" box, for an account that signed up WITHOUT a code and has not paid yet (a trial user). It links the
    account to the code's owner exactly like a sign-up code would, so the $1.99 off applies at their first checkout. It adds no trial days (the
    trial is already running). Anyone who has ever had a subscription is refused: codes are for new customers."""
    ip = _client_ip(request)
    if not ratelimit.allow("redeem:" + ip, max_per_window=10, window_s=3600):
        raise HTTPException(429, "Too many attempts, try again later")
    with db.connect() as conn:
        cur = conn.cursor()
        customer, _lic = _authenticate(cur, body.email.strip().lower(), body.license_key)
        if repo.get_referral_by_referee(cur, customer["id"]):
            raise HTTPException(409, "A referral code is already linked to your account.")
        if repo.has_paid_subscription(cur, customer["id"]):
            raise HTTPException(409, "Referral codes are for new customers who have not subscribed yet.")
        code = referrals.normalize_code(body.code)
        if not code or not repo.get_customer_by_code(cur, code):
            raise HTTPException(404, "That code isn't valid. Check it and try again.")
        if not referrals.guarded_register(cur, code, customer, ip):
            raise HTTPException(409, "That code can't be used on this account.")
        conn.commit()
    return {"ok": True, "discount_cents": referrals.FRIEND_DISCOUNT_CENTS}


@app.get("/v1/admin/referrals")
def admin_referrals(x_admin_key: str = Header(default="")):
    """Referrals that were flagged for a human look (same network, burst of sign-ups). ADMIN_KEY only, like the other admin tools."""
    if not settings.admin_key or x_admin_key != settings.admin_key:
        raise HTTPException(404)
    with db.connect() as conn:
        rows = repo.list_flagged_referrals(conn.cursor())
    return {"flagged": [{**r, "id": str(r["id"]), "created_at": r["created_at"].isoformat()} for r in rows]}


@app.post("/v1/admin/referrals/{referral_id}/{verdict}")
def admin_referral_verdict(referral_id: str, verdict: str, x_admin_key: str = Header(default="")):
    if not settings.admin_key or x_admin_key != settings.admin_key:
        raise HTTPException(404)
    if verdict not in ("approve", "void"):
        raise HTTPException(400, "approve or void")
    with db.connect() as conn:
        cur = conn.cursor()
        if verdict == "approve":
            repo.update_referral(cur, referral_id, approved=True)
        else:
            repo.update_referral(cur, referral_id, status="void", void_reason="a human voided it")
        conn.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------------------------------------------------- the browser tracker
app.include_router(web.build_router(settings, _authenticate, _client_ip))


# ---------------------------------------------------------------------------------------------------------------------- one-off admin
@app.post("/v1/admin/broadcast-update")
def broadcast_update(request: Request, x_admin_key: str = Header(default="")):
    """Manual, one-off tool: emails every currently-active/trialing customer the update announcement (see
    email.send_update_announcement). Disabled unless ADMIN_KEY is set in the environment; set it in Render only for
    the duration of this task, call this once with ?dry_run=true to sanity-check the recipient count, then once for
    real, then clear ADMIN_KEY again. Never exposed to the website or the app - admin-only, by design."""
    if not settings.admin_key or x_admin_key != settings.admin_key:
        raise HTTPException(404)
    with db.connect() as conn:
        cur = conn.cursor()
        emails = repo.get_current_userbase_emails(cur)
    if request.query_params.get("dry_run") == "true":
        return {"recipients": len(emails), "sample": emails[:5]}
    sent, failed = [], []
    for to in emails:
        try:
            email.send_update_announcement(settings, to, settings.download_url)
            sent.append(to)
        except Exception as exc:
            failed.append({"email": to, "error": str(exc)})
        time.sleep(0.3)
    return {"sent": len(sent), "failed": failed}
