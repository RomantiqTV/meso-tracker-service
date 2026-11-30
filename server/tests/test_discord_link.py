"""Optional Discord link (app/discord_link.py + its routes): signed state, who gets which role, best-effort syncing that never breaks a licence
flow, the account-info field, and the Stripe-event hook. No network: Discord's HTTP calls are mocked at discord_link._req, the
database at the SQL the module runs (a tiny in-memory interpreter for exactly those statements)."""
import os
import re
import sys
import time
import unittest
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for k, v in dict(DATABASE_URL="x", STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_testsecret",
                  STRIPE_PRICE_ID="price_x", RESEND_API_KEY="re_x", JWT_SIGNING_SECRET="unit-test-jwt-secret",
                  LICENSE_KEY_PEPPER="unit-test-pepper").items():
    os.environ.setdefault(k, v)

from fastapi.testclient import TestClient  # noqa: E402

from app import billing, discord_link as DL, main  # noqa: E402

SECRET = "unit-test-jwt-secret"


def cfg(**kw):
    base = dict(discord_client_id="111", discord_client_secret="cs", discord_bot_token="bt", discord_guild_id="999",
                discord_subscriber_role_id="R_SUB", discord_redirect_uri="https://api.example/v1/discord/callback",
                discord_trial_role_id="", discord_invite_url="https://discord.gg/x", jwt_secret=SECRET)
    base.update(kw)
    return SimpleNamespace(**base)


class DB:
    """subs: customer_id -> list of (stripe_subscription_id, status, ends_in_s or None). links: customer_id -> row."""
    def __init__(self):
        self.subs, self.links, self.commits, self.rollbacks = {}, {}, 0, 0

    def connect(self):
        db = self

        class Conn:
            def cursor(self):
                return Cur(db)

            def commit(self):
                db.commits += 1

            def rollback(self):
                db.rollbacks += 1

        @contextmanager
        def cm():
            yield Conn()
        return cm()


class Cur:
    def __init__(self, db):
        self.db, self.rows, self.rowcount = db, [], 0

    def execute(self, sql, params=()):
        self.rows = []
        return self._dispatch(re.sub(r"\s+", " ", sql), params)

    def _dispatch(self, q, params):
        db = self.db
        now = time.time()
        if q.startswith("SELECT 1 FROM subscriptions") and "status = 'active'" in q:
            cid = params[0]
            self.rows = [{"x": 1}] if any(st == "active" and not sid.startswith("trial") for sid, st, _ in db.subs.get(cid, [])) else []
        elif q.startswith("SELECT 1 FROM subscriptions") and "status = 'trialing'" in q:
            cid = params[0]
            self.rows = [{"x": 1}] if any(st == "trialing" and sid.startswith("trial") and (end is None or end > now)
                                          for sid, st, end in db.subs.get(cid, [])) else []
        elif q.startswith("SELECT * FROM discord_links WHERE customer_id"):
            r = db.links.get(params[0])
            self.rows = [dict(r)] if r else []
        elif q.startswith("SELECT customer_id FROM discord_links WHERE discord_user_id"):
            uid, cid = params
            self.rows = [{"customer_id": c} for c, r in db.links.items() if r["discord_user_id"] == uid and c != cid]
        elif q.startswith("SELECT customer_id FROM discord_links"):
            self.rows = [{"customer_id": c} for c in db.links]
        elif q.startswith("DELETE FROM discord_links"):
            db.links.pop(params[0], None)
        elif q.startswith("INSERT INTO discord_links"):
            cid, uid, name = params
            db.links[cid] = {"customer_id": cid, "discord_user_id": uid, "discord_username": name, "role_state": "none"}
        elif q.startswith("UPDATE discord_links SET role_state"):
            state, cid = params
            if cid in db.links:
                db.links[cid]["role_state"] = state
        else:
            raise AssertionError("unexpected SQL: " + q)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class Calls:
    """Records Discord HTTP calls made through discord_link._req; `fail` maps (method, path-substring) -> status to raise."""
    def __init__(self, fail=None):
        self.log, self.fail = [], fail or {}

    def __call__(self, method, path, **kw):
        self.log.append((method, path))
        for (m, pattern), status in self.fail.items():                      # pattern: a regex searched in the path
            if m == method and re.search(pattern, path):
                raise DL.DiscordError(status, "x")
        return None


# ---------------------------------------------------------------------------------------------------------------------- unit
class StateTests(unittest.TestCase):
    def test_round_trip(self):
        st = DL.make_state(SECRET, "cust-1")
        self.assertEqual(DL.read_state(SECRET, st), "cust-1")

    def test_tampered_or_foreign_state_is_refused(self):
        st = DL.make_state(SECRET, "cust-1")
        body, sig = st.split(".")
        forged = DL._b64u(b'{"cid":"cust-2","exp":9999999999}') + "." + sig
        self.assertIsNone(DL.read_state(SECRET, forged))
        self.assertIsNone(DL.read_state("another-secret", st))
        self.assertIsNone(DL.read_state(SECRET, "garbage"))
        self.assertIsNone(DL.read_state(SECRET, ""))

    def test_expires_after_15_minutes(self):
        st = DL.make_state(SECRET, "cust-1", now=1000.0)
        self.assertEqual(DL.read_state(SECRET, st, now=1000.0 + 14 * 60), "cust-1")
        self.assertIsNone(DL.read_state(SECRET, st, now=1000.0 + 16 * 60))

    def test_the_state_cannot_be_reused_as_a_session_token(self):
        """Signed under its own label: a valid licence session JWT signature is not a valid Discord state signature."""
        from app import security
        tok = security.issue_session(SECRET, "cust-1", "lic-1", "a" * 64, 1)
        self.assertIsNone(DL.read_state(SECRET, tok))


class UrlAndSwitchTests(unittest.TestCase):
    def test_authorize_url(self):
        u = DL.authorize_url(cfg(), "cust-1")
        self.assertTrue(u.startswith("https://discord.com/oauth2/authorize?"))
        self.assertIn("client_id=111", u)
        self.assertIn("scope=identify+guilds.join", u)
        self.assertIn("redirect_uri=https%3A%2F%2Fapi.example%2Fv1%2Fdiscord%2Fcallback", u)
        st = re.search(r"state=([^&]+)", u).group(1)
        import urllib.parse
        self.assertEqual(DL.read_state(SECRET, urllib.parse.unquote(st)), "cust-1")

    def test_off_unless_every_required_value_is_set(self):
        self.assertTrue(DL.enabled(cfg()))
        for k in ("discord_client_id", "discord_client_secret", "discord_bot_token", "discord_guild_id", "discord_subscriber_role_id", "discord_redirect_uri"):
            self.assertFalse(DL.enabled(cfg(**{k: ""})), k)
        self.assertTrue(DL.enabled(cfg(discord_trial_role_id="", discord_invite_url="")))      # the two optional ones


class RoleTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        self.cid = str(uuid.uuid4())

    def want(self, s=None):
        with self.db.connect() as c:
            return DL.desired(c.cursor(), self.cid, s or cfg())

    def test_paid_active_is_subscriber(self):
        self.db.subs[self.cid] = [("sub_1", "active", None)]
        self.assertEqual(self.want(), "subscriber")

    def test_lapsed_or_canceled_or_past_due_is_none(self):
        for st in ("canceled", "past_due", "unpaid", "incomplete"):
            self.db.subs[self.cid] = [("sub_1", st, None)]
            self.assertEqual(self.want(), "none", st)

    def test_trial_gets_nothing_unless_a_trial_role_is_configured(self):
        self.db.subs[self.cid] = [("trial_1", "trialing", time.time() + 3600)]
        self.assertEqual(self.want(), "none")
        self.assertEqual(self.want(cfg(discord_trial_role_id="R_TRIAL")), "trial")

    def test_expired_or_converted_trial_is_not_a_trial(self):
        s = cfg(discord_trial_role_id="R_TRIAL")
        self.db.subs[self.cid] = [("trial_1", "trialing", time.time() - 10)]
        self.assertEqual(self.want(s), "none")
        self.db.subs[self.cid] = [("trial_1", "converted", None), ("sub_9", "active", None)]
        self.assertEqual(self.want(s), "subscriber")

    def test_apply_sets_and_removes_roles(self):
        calls = Calls()
        with mock.patch.object(DL, "_req", calls):
            self.assertEqual(DL.apply(cfg(), "U1", "subscriber"), "subscriber")
            self.assertEqual(DL.apply(cfg(), "U1", "none"), "none")
        self.assertEqual(calls.log, [("PUT", "/guilds/999/members/U1/roles/R_SUB"), ("DELETE", "/guilds/999/members/U1/roles/R_SUB")])

    def test_apply_with_a_trial_role_handles_both(self):
        calls = Calls()
        with mock.patch.object(DL, "_req", calls):
            DL.apply(cfg(discord_trial_role_id="R_TRIAL"), "U1", "trial")
        self.assertEqual(calls.log, [("DELETE", "/guilds/999/members/U1/roles/R_SUB"), ("PUT", "/guilds/999/members/U1/roles/R_TRIAL")])

    def test_not_in_the_server_is_recorded_as_absent(self):
        with mock.patch.object(DL, "_req", Calls(fail={("PUT", "/roles/"): 404})):
            self.assertEqual(DL.apply(cfg(), "U1", "subscriber"), "absent")


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        self.cid = "C1"
        self.db.links[self.cid] = {"customer_id": self.cid, "discord_user_id": "U1", "discord_username": "farmer", "role_state": "subscriber"}

    def sync(self, calls, s=None):
        with mock.patch.object(DL, "_req", calls), self.db.connect() as c:
            return DL.sync_customer(s or cfg(), c, self.cid)

    def test_unchanged_customer_costs_no_discord_call(self):
        self.db.subs[self.cid] = [("sub_1", "active", None)]
        calls = Calls()
        self.assertEqual(self.sync(calls), "subscriber")
        self.assertEqual(calls.log, [])

    def test_cancellation_removes_the_role_and_records_it(self):
        self.db.subs[self.cid] = [("sub_1", "canceled", None)]
        calls = Calls()
        self.assertEqual(self.sync(calls), "none")
        self.assertEqual(calls.log, [("DELETE", "/guilds/999/members/U1/roles/R_SUB")])
        self.assertEqual(self.db.links[self.cid]["role_state"], "none")

    def test_discord_down_never_raises_and_retries_later(self):
        self.db.subs[self.cid] = [("sub_1", "canceled", None)]
        self.assertIsNone(self.sync(Calls(fail={("DELETE", "/roles/"): 500})))
        self.assertEqual(self.db.links[self.cid]["role_state"], "subscriber")      # unchanged, so the next sync tries again
        self.assertEqual(self.sync(Calls()), "none")

    def test_disabled_does_nothing(self):
        calls = Calls()
        self.assertIsNone(self.sync(calls, cfg(discord_bot_token="")))
        self.assertEqual(calls.log, [])

    def test_unlinked_customer_does_nothing(self):
        self.db.links.clear()
        calls = Calls()
        self.assertIsNone(self.sync(calls))
        self.assertEqual(calls.log, [])

    def test_sweep_fixes_every_mismatch(self):
        self.db.subs[self.cid] = [("sub_1", "canceled", None)]
        self.db.links["C2"] = {"customer_id": "C2", "discord_user_id": "U2", "discord_username": "b", "role_state": "none"}
        self.db.subs["C2"] = [("sub_2", "active", None)]
        calls = Calls()
        with mock.patch.object(DL, "_req", calls):
            DL.sweep(cfg(), self.db.connect)
        self.assertEqual(sorted(calls.log), [("DELETE", "/guilds/999/members/U1/roles/R_SUB"), ("PUT", "/guilds/999/members/U2/roles/R_SUB")])

    def test_maybe_sweep_runs_at_most_every_six_hours(self):
        with mock.patch.object(DL, "sweep") as sw, mock.patch.object(DL, "_last_sweep", [0.0]):
            self.assertTrue(DL.maybe_sweep(cfg(), self.db.connect, now=100000.0))
            time.sleep(0.05)
            self.assertFalse(DL.maybe_sweep(cfg(), self.db.connect, now=100000.0 + 3600))
            self.assertTrue(DL.maybe_sweep(cfg(), self.db.connect, now=100000.0 + 7 * 3600))
            time.sleep(0.05)
        self.assertEqual(sw.call_count, 2)
        self.assertFalse(DL.maybe_sweep(cfg(discord_bot_token=""), self.db.connect))


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()

    def link(self, cid, uid, calls):
        with mock.patch.object(DL, "_req", calls), self.db.connect() as c:
            return DL.link(cfg(), c, cid, uid, "farmer", "ACCESS")

    def test_subscriber_is_added_to_the_server_with_the_role(self):
        self.db.subs["C1"] = [("sub_1", "active", None)]
        calls = Calls()
        self.assertEqual(self.link("C1", "U1", calls), ("subscriber", True))
        self.assertEqual(calls.log[0], ("PUT", "/guilds/999/members/U1"))
        self.assertIn(("PUT", "/guilds/999/members/U1/roles/R_SUB"), calls.log)
        self.assertEqual(self.db.links["C1"]["discord_user_id"], "U1")

    def test_a_discord_account_moves_between_licences_and_a_licence_between_accounts(self):
        self.db.subs["C1"] = [("sub_1", "active", None)]
        self.db.subs["C2"] = [("sub_2", "active", None)]
        self.link("C1", "U1", Calls())
        self.link("C2", "U1", Calls())                          # U1 now belongs to C2 only
        self.assertNotIn("C1", self.db.links)
        calls = Calls()
        self.link("C2", "U2", calls)                            # C2 switches to another Discord account: U1 loses the role
        self.assertIn(("DELETE", "/guilds/999/members/U1/roles/R_SUB"), calls.log)
        self.assertEqual(self.db.links["C2"]["discord_user_id"], "U2")

    def test_join_refused_still_links(self):
        self.db.subs["C1"] = [("sub_1", "active", None)]
        st = self.link("C1", "U1", Calls(fail={("PUT", r"/members/U1$"): 403}))
        self.assertEqual(st[1], False)
        self.assertIn("C1", self.db.links)

    def test_role_refused_right_after_linking_keeps_the_link_for_the_sweep(self):
        self.db.subs["C1"] = [("sub_1", "active", None)]
        self.assertEqual(self.link("C1", "U1", Calls(fail={("PUT", "/roles/"): 500})), ("none", True))
        self.assertEqual(self.db.links["C1"]["role_state"], "none")             # differs from 'subscriber': the next sync/sweep applies it

    def test_unlink_clears_roles_and_forgets(self):
        self.db.subs["C1"] = [("sub_1", "active", None)]
        self.link("C1", "U1", Calls())
        calls = Calls()
        with mock.patch.object(DL, "_req", calls), self.db.connect() as c:
            self.assertTrue(DL.unlink(cfg(), c, "C1"))
            self.assertFalse(DL.unlink(cfg(), c, "C1"))
        self.assertEqual(calls.log, [("DELETE", "/guilds/999/members/U1/roles/R_SUB")])
        self.assertNotIn("C1", self.db.links)


# ---------------------------------------------------------------------------------------------------------------------- routes
from tests.test_main_integration import FakeStore, fake_repo_for, fake_connect  # noqa: E402


class RouteTests(unittest.TestCase):
    KEY = "MESO-WXYZ-ABCD-EFGH-JKLM"

    def setUp(self):
        self.store = FakeStore()
        self.customer = self.store.add_customer("buyer@example.com")
        self.store.active_customers.add(self.customer["id"])
        self.store.add_license(self.customer, self.KEY)
        fake = fake_repo_for(self.store)
        for pt in (mock.patch.object(main, "repo", fake), mock.patch.object(main.db, "connect", fake_connect)):
            pt.start()
            self.addCleanup(pt.stop)
        self.client = TestClient(main.app)

    def on(self):
        p = mock.patch.multiple(main.settings, **{k: v for k, v in vars(cfg()).items() if k != "jwt_secret"})
        p.start()
        self.addCleanup(p.stop)

    def test_disabled_by_default_and_licences_unaffected(self):
        r = self.client.post("/v1/discord/link-start", json={"email": "buyer@example.com", "license_key": self.KEY})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.client.get("/healthz").json(), {"ok": True})
        r = self.client.post("/v1/activate", json={"email": "buyer@example.com", "license_key": self.KEY, "hwid": "a" * 64, "app_version": "9.9.9"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["discord_username"])

    def test_link_start_needs_the_right_key(self):
        self.on()
        r = self.client.post("/v1/discord/link-start", json={"email": "buyer@example.com", "license_key": "MESO-AAAA-AAAA-AAAA-AAAA"})
        self.assertEqual(r.status_code, 401)
        r = self.client.post("/v1/discord/link-start", json={"email": "nobody@example.com", "license_key": self.KEY})
        self.assertEqual(r.status_code, 401)

    def test_link_start_url_carries_this_customer(self):
        self.on()
        r = self.client.post("/v1/discord/link-start", json={"email": "buyer@example.com", "license_key": self.KEY})
        self.assertEqual(r.status_code, 200, r.text)
        import urllib.parse
        st = urllib.parse.parse_qs(urllib.parse.urlparse(r.json()["url"]).query)["state"][0]
        self.assertEqual(DL.read_state(main.settings.jwt_secret, st), self.customer["id"])

    def test_callback_bad_state_cancel_and_success(self):
        self.on()
        r = self.client.get("/v1/discord/callback", params={"code": "c", "state": "forged.sig"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Connect Discord", r.text)
        r = self.client.get("/v1/discord/callback", params={"error": "access_denied"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("nothing was changed", r.text)
        st = DL.make_state(main.settings.jwt_secret, self.customer["id"])
        with mock.patch.object(DL, "exchange_code", return_value="TOK"), \
                mock.patch.object(DL, "get_user", return_value=("U1", "<b>Farmer</b>", "farmer")), \
                mock.patch.object(DL, "link", return_value=("subscriber", True)) as lk:
            r = self.client.get("/v1/discord/callback", params={"code": "c", "state": st})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("Subscriber", r.text)
        self.assertIn("&lt;b&gt;Farmer&lt;/b&gt;", r.text)                    # the Discord display name is escaped
        self.assertEqual(lk.call_args[0][2:], (self.customer["id"], "U1", "<b>Farmer</b>", "TOK"))

    def test_callback_discord_failure_is_a_page_not_a_crash(self):
        self.on()
        st = DL.make_state(main.settings.jwt_secret, self.customer["id"])
        with mock.patch.object(DL, "exchange_code", side_effect=DL.DiscordError(400, "invalid_grant")):
            r = self.client.get("/v1/discord/callback", params={"code": "c", "state": st})
        self.assertEqual(r.status_code, 502)
        self.assertIn("try again", r.text)

    def test_status_reports_the_link_and_syncs_in_the_background(self):
        self.on()
        self.store.licenses[next(iter(self.store.licenses))]["hwid"] = "a" * 64
        with mock.patch.object(DL, "info", return_value={"discord_username": "farmer"}), mock.patch.object(DL, "sync_later") as sl:
            r = self.client.post("/v1/status", json={"email": "buyer@example.com", "license_key": self.KEY, "hwid": "a" * 64, "app_version": "9.9.9"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["discord_username"], "farmer")
        sl.assert_called_once()


def resp(status, body=b"", headers=None, as_json=None):
    r = mock.Mock(status_code=status, content=body, text=body.decode() if body else "", headers=headers or {})
    if as_json is None:
        r.json.side_effect = ValueError("not json")
    else:
        r.json.return_value = as_json
    return r


class RateLimitTests(unittest.TestCase):
    def test_short_route_limit_is_waited_out(self):
        seq = [resp(429, b'{"retry_after": 0.2}', as_json={"retry_after": 0.2}), resp(200, b'{"ok": 1}', as_json={"ok": 1})]
        with mock.patch.object(DL.requests, "request", side_effect=seq), mock.patch.object(DL.time, "sleep") as sl:
            self.assertEqual(DL._req("GET", "/x", bot="b"), {"ok": 1})
        sl.assert_called_once()

    def test_cloudflare_block_fails_at_once_without_retrying(self):
        r = resp(429, b"error code: 1015", headers={"Retry-After": "900"})
        with mock.patch.object(DL.requests, "request", return_value=r) as rq, mock.patch.object(DL.time, "sleep") as sl:
            with self.assertRaises(DL.DiscordError) as cm:
                DL._req("POST", "/oauth2/token", data={"code": "c"})
        self.assertEqual((cm.exception.status, cm.exception.retry_after), (429, 900.0))
        self.assertEqual(rq.call_count, 1)                                  # retrying now would only extend the block
        sl.assert_not_called()

    def test_long_global_wait_fails_at_once(self):
        r = resp(429, b'{"retry_after": 120, "global": true}', as_json={"retry_after": 120, "global": True})
        with mock.patch.object(DL.requests, "request", return_value=r) as rq:
            with self.assertRaises(DL.DiscordError) as cm:
                DL._req("GET", "/x", bot="b")
        self.assertEqual(cm.exception.retry_after, 120.0)
        self.assertEqual(rq.call_count, 1)

    def test_kinds_and_logging_never_include_the_request(self):
        with self.assertLogs("meso.discord", "WARNING") as lg:
            self.assertEqual(DL.rate_limit(resp(429, b"<html>blocked</html>"), "POST", "/oauth2/token?x=1"), (600.0, "cloudflare"))
            self.assertEqual(DL.rate_limit(resp(429, b"{}", headers={"X-RateLimit-Scope": "user"}, as_json={"retry_after": 2}), "GET", "/y"), (2.0, "route"))
        self.assertIn("kind=cloudflare", lg.output[0])
        self.assertNotIn("x=1", lg.output[0])

    def test_callback_explains_a_rate_limit(self):
        p = mock.patch.multiple(main.settings, **{k: v for k, v in vars(cfg()).items() if k != "jwt_secret"})
        p.start()
        self.addCleanup(p.stop)
        st = DL.make_state(main.settings.jwt_secret, "C1")
        with mock.patch.object(DL, "exchange_code", side_effect=DL.DiscordError(429, "rate limited (cloudflare) for 900s", retry_after=900)):
            r = TestClient(main.app).get("/v1/discord/callback", params={"code": "c", "state": st})
        self.assertEqual(r.status_code, 503)
        self.assertIn("Discord is busy", r.text)
        self.assertIn("in about 15 minutes", r.text)


class ProxyTests(unittest.TestCase):
    def call(self, **settings_kw):
        p = mock.patch.multiple(main.settings, **settings_kw)
        p.start()
        self.addCleanup(p.stop)
        with mock.patch.object(DL.requests, "request", return_value=resp(200, b'{"ok": 1}', as_json={"ok": 1})) as rq:
            DL._req("GET", "/users/1", bot="b")
        return rq.call_args

    def test_direct_by_default_and_no_key_sent_to_discord(self):
        c = self.call(discord_api_base="", discord_proxy_key="secret")
        self.assertEqual(c.args[1], "https://discord.com/api/v10/users/1")
        self.assertNotIn("X-Proxy-Key", c.kwargs["headers"])

    def test_through_the_worker_with_its_key(self):
        c = self.call(discord_api_base="https://meso-discord.example.workers.dev/api/v10", discord_proxy_key="secret")
        self.assertEqual(c.args[1], "https://meso-discord.example.workers.dev/api/v10/users/1")
        self.assertEqual(c.kwargs["headers"]["X-Proxy-Key"], "secret")
        self.assertEqual(c.kwargs["headers"]["Authorization"], "Bot b")

    def test_hunts_multipart_goes_the_same_way(self):
        from app import hunts as H
        p = mock.patch.multiple(main.settings, discord_api_base="https://w.example/api/v10", discord_proxy_key="k")
        p.start()
        self.addCleanup(p.stop)
        r = resp(200, b'{"id": "1"}', as_json={"id": "1"})
        with mock.patch("requests.request", return_value=r) as rq:
            H.bot_request(SimpleNamespace(discord_bot_token="bt"), "POST", "/channels/1/messages", {"a": 1}, png=b"x")
        self.assertEqual(rq.call_args.args[1], "https://w.example/api/v10/channels/1/messages")
        self.assertEqual(rq.call_args.kwargs["headers"]["X-Proxy-Key"], "k")

    def test_wait_words(self):
        self.assertEqual(DL.wait_words(30), "in a minute")
        self.assertEqual(DL.wait_words(900), "in about 15 minutes")
        self.assertEqual(DL.wait_words(3 * 3600), "in about 3 hours")
        self.assertEqual(DL.wait_words(61000), "tomorrow")
        self.assertEqual(DL.wait_words(10 * 3600), "later today")


class WebhookHookTests(unittest.TestCase):
    def test_subscription_events_sync_the_linked_customer_after_the_licence_work(self):
        s = cfg()
        ev = {"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_1", "customer": "cus_1", "status": "canceled"}}}
        order = []
        with mock.patch.object(billing, "_handle_event", side_effect=lambda *a: order.append("licence") or "done"), \
                mock.patch.object(billing.repo, "get_customer_by_stripe_id", return_value={"id": "C1"}), \
                mock.patch.object(DL, "sync_customer", side_effect=lambda *a: order.append("discord")) as sc:
            self.assertEqual(billing.handle_event(s, mock.MagicMock(), ev), "done")
        self.assertEqual(order, ["licence", "discord"])
        self.assertEqual(sc.call_args[0][2], "C1")

    def test_disabled_or_unrelated_events_do_not_touch_discord(self):
        with mock.patch.object(billing, "_handle_event", return_value="x"), mock.patch.object(DL, "sync_customer") as sc:
            billing.handle_event(cfg(discord_bot_token=""), mock.MagicMock(),
                                 {"type": "customer.subscription.deleted", "data": {"object": {"customer": "cus_1"}}})
            billing.handle_event(cfg(), mock.MagicMock(), {"type": "invoice.payment_failed", "data": {"object": {"customer": "cus_1"}}})
        sc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
