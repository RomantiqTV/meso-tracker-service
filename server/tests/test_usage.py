"""Usage tracking (app/usage.py): the login-gap rule, the hashed IP, which routes record what, and that tracking can never break a login."""
import datetime
import os
import sys
import unittest
from contextlib import contextmanager
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_main_integration import FakeStore, fake_connect, fake_repo_for  # noqa: E402  (sets the test env vars too)

from fastapi.testclient import TestClient  # noqa: E402

from app import main, ratelimit, repo, security, trials, usage  # noqa: E402

T0 = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)


class RuleTests(unittest.TestCase):
    def test_new_run_after_the_gap_only(self):
        self.assertTrue(usage.new_run(None, T0))
        self.assertFalse(usage.new_run(T0 - datetime.timedelta(minutes=61), T0))      # the hourly price refresh keeps one run going
        self.assertTrue(usage.new_run(T0 - datetime.timedelta(minutes=76), T0))

    def test_ip_hash_is_keyed_and_short(self):
        a = usage.ip_hash("pepper", "203.0.113.5")
        self.assertEqual(len(a), 16)
        self.assertNotIn("203", a)
        self.assertEqual(a, usage.ip_hash("pepper", "203.0.113.5"))
        self.assertNotEqual(a, usage.ip_hash("other", "203.0.113.5"))


class Sql:
    """Records SQL; answers the SELECT with a preset last_seen_at."""

    def __init__(self, last_seen=None, exists=True):
        self.calls, self.commits, self.last_seen, self.exists = [], 0, last_seen, exists

    @contextmanager
    def connect(self):
        outer = self

        class Cur:
            def execute(self, q, args=()):
                outer.calls.append((q, args))

            def fetchone(self):
                return {"last_seen_at": outer.last_seen} if outer.exists else None

        class Conn:
            def cursor(self):
                return Cur()

            def commit(self):
                outer.commits += 1
        yield Conn()


class RecordTests(unittest.TestCase):
    def test_first_sighting_is_a_login_with_version(self):
        db = Sql()
        usage.record_customer(db.connect, "c1", "1.3.15", now=T0)
        ins = db.calls[-1][1]
        self.assertEqual(ins[:4], (T0.date(), "c1", 1, "1.3.15"))
        self.assertEqual(db.commits, 1)

    def test_same_run_is_not_a_second_login_and_keeps_the_version(self):
        db = Sql(last_seen=T0 - datetime.timedelta(minutes=60))
        usage.record_customer(db.connect, "c1", None, now=T0)
        self.assertEqual(db.calls[-1][1][2:4], (0, None))                              # COALESCE keeps the version a licence check reported
        self.assertEqual(db.calls[1][1][1], None)

    def test_unknown_customer_writes_nothing(self):
        db = Sql(exists=False)
        usage.record_customer(db.connect, "c1", "1.3.15", now=T0)
        self.assertEqual((len(db.calls), db.commits), (1, 0))

    def test_errors_are_swallowed(self):
        @contextmanager
        def boom():
            raise RuntimeError("db down")
            yield
        usage.record_customer(boom, "c1", "1.3.15")
        usage.record_open(boom, "p", "1.2.3.4")

    def test_open_counts_by_day_and_hashed_ip(self):
        db = Sql()
        usage.record_open(db.connect, "pepper", "203.0.113.5", now=T0)
        self.assertEqual(db.calls[0][1], (T0.date(), usage.ip_hash("pepper", "203.0.113.5")))
        self.assertEqual(db.commits, 1)


class RouteTests(unittest.TestCase):
    def setUp(self):
        ratelimit._hits.clear()
        self.store = FakeStore()
        self.customer = self.store.add_customer("buyer@example.com")
        self.store.active_customers.add(self.customer["id"])
        self.key = "MESO-WXYZ-ABCD-EFGH-JKLM"
        self.store.add_license(self.customer, self.key)
        fake = fake_repo_for(self.store)
        for pt in (mock.patch.object(main, "repo", fake), mock.patch.object(trials, "repo", fake), mock.patch.object(main.db, "connect", fake_connect)):
            pt.start()
            self.addCleanup(pt.stop)
        self.c = TestClient(main.app)
        self.body = {"email": "buyer@example.com", "license_key": self.key, "hwid": "a" * 64, "app_version": "1.3.15"}

    def test_activate_and_status_record_the_customer_and_version(self):
        with mock.patch.object(usage, "record_customer") as rc:
            self.assertEqual(self.c.post("/v1/activate", json=self.body).status_code, 200)
            self.assertEqual(self.c.post("/v1/status", json=self.body).status_code, 200)
        self.assertEqual([c.args[1:] for c in rc.call_args_list], [(self.customer["id"], "1.3.15")] * 2)

    def test_a_refused_login_records_nothing(self):
        with mock.patch.object(usage, "record_customer") as rc:
            self.assertEqual(self.c.post("/v1/status", json={**self.body, "license_key": "MESO-AAAA-BBBB-CCCC-DDDD"}).status_code, 401)
        rc.assert_not_called()

    def test_tracking_failure_never_breaks_a_login(self):
        with mock.patch.object(usage, "record_customer", side_effect=RuntimeError("boom")):
            r = TestClient(main.app, raise_server_exceptions=False).post("/v1/activate", json=self.body)
        self.assertEqual(r.status_code, 200)
        self.assertIn("session_token", r.json())

    def test_version_counts_an_open(self):
        with mock.patch.object(usage, "record_open") as ro:
            self.assertEqual(self.c.get("/v1/version").status_code, 200)
        self.assertEqual(ro.call_count, 1)

    def test_price_fetch_records_the_session_customer(self):
        tok = security.issue_session(main.settings.jwt_secret, "cust-9", "lic-9", "a" * 64, 24)
        with mock.patch.object(usage, "record_customer") as rc, \
                mock.patch.object(main.repo, "get_prices", create=True, return_value={"generated_at": T0, "item_count": 0, "items": []}):
            r = self.c.get("/v1/prices", headers={"Authorization": "Bearer " + tok})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(rc.call_args.args[1:], ("cust-9",))


if __name__ == "__main__":
    unittest.main()
