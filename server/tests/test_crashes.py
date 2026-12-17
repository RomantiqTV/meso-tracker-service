"""Crash reports sent by the app on its next start: validation, cleaning, caps, auth, deletion (app.crashes + /v1/crash), against an in-memory store."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for k, v in dict(DATABASE_URL="x", STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_testsecret",
                  STRIPE_PRICE_ID="price_x", RESEND_API_KEY="re_x", JWT_SIGNING_SECRET="unit-test-jwt-secret",
                  LICENSE_KEY_PEPPER="unit-test-pepper").items():
    os.environ.setdefault(k, v)

from fastapi.testclient import TestClient  # noqa: E402

from app import contrib, crashes, main, ratelimit, security  # noqa: E402

HEADER = "Meso Tracker 1.3.35 | started 2026-12-16 21:00:00 | pid 4242 | Python 3.12.1 | Windows-10-10.0.26300-SP0 | numpy 2.2.6\n"


def report(n=0, **kw):
    body = kw.pop("text", None)
    if body is None:
        body = HEADER + "Windows fatal exception: access violation\n\nThread 0x%08x (most recent call first):\n  File \"meso_overlay\\decor.py\", line %d in _push\n" % (n, 100 + n)
    return {"name": "crash_%d.log" % n, "text": body, "app_version": kw.pop("app_version", "1.3.35")}


class FakeStore:
    def __init__(self):
        self.rows = {}          # sha -> (who, ver, text, ts)

    def usage_crashes(self, who):
        return sum(1 for r in self.rows.values() if r[0] == who and time.time() - r[3] < 86400), sum(len(r[2]) for r in self.rows.values())

    def insert_crashes(self, who, rows):
        n = 0
        for ver, text, sha in rows:
            if sha not in self.rows:
                self.rows[sha] = (who, ver, text, time.time())
                n += 1
        return n

    def delete_crashes(self, who):
        gone = [s for s, r in self.rows.items() if r[0] == who]
        for s in gone:
            del self.rows[s]
        return len(gone)


class ValidateTests(unittest.TestCase):
    def test_good_report(self):
        ver, text, sha = crashes.validate(report(1))
        self.assertEqual(ver, "1.3.35")
        self.assertIn("access violation", text)
        self.assertEqual(len(sha), 64)

    def test_refuses_bad_input(self):
        for bad in ("string", {"text": 5}, {"text": ""}, {"text": "short"}, {"text": "some other program's log file with enough characters in it\nline two"}):
            with self.assertRaises(ValueError, msg=str(bad)[:40]):
                crashes.validate(bad)

    def test_windows_user_name_is_removed(self):
        t = HEADER + 'File "C:\\Users\\Jane Doe\\AppData\\Local\\MesoTracker\\x.py", line 3\nFile "c:/users/bob/y.py"\n'
        _v, text, _s = crashes.validate({"text": t})
        self.assertNotIn("Jane", text)
        self.assertNotIn("bob", text)
        self.assertIn("C:\\Users\\<user>", text)

    def test_control_characters_dropped_and_size_capped(self):
        _v, text, _s = crashes.validate({"text": HEADER + "a\x00b\x1b[31m" + "x" * 200_000})
        self.assertNotIn("\x00", text)
        self.assertNotIn("\x1b", text)
        self.assertLessEqual(len(text), crashes.MAX_TEXT)


class AcceptTests(unittest.TestCase):
    def test_stores_dedupes_and_counts_rejects(self):
        s = FakeStore()
        r = crashes.accept(s, "u1", [report(1), report(1), report(2), {"text": "nope"}])
        self.assertEqual((r["accepted"], r["rejected"], r["full"]), (2, 1, False))

    def test_daily_cap(self):
        s = FakeStore()
        got = 0
        for i in range(0, 40, 5):
            got += crashes.accept(s, "u1", [report(i + j) for j in range(5)])["accepted"]
        self.assertEqual(got, crashes.PER_DAY)
        self.assertTrue(crashes.accept(s, "u1", [report(99)])["full"])
        self.assertEqual(crashes.accept(s, "u2", [report(98)])["accepted"], 1)             # another uploader is unaffected

    def test_total_bytes_cap(self):
        s = FakeStore()
        with mock.patch.object(crashes, "MAX_TOTAL_BYTES", 300):
            self.assertEqual(crashes.accept(s, "u1", [report(1), report(2)])["accepted"], 2)
            r = crashes.accept(s, "u2", [report(3)])
            self.assertEqual(r["accepted"], 0)
            self.assertTrue(r["full"])

    def test_batch_limit(self):
        r = crashes.accept(FakeStore(), "u1", [report(i) for i in range(crashes.MAX_REPORTS + 3)])
        self.assertEqual(r["accepted"], crashes.MAX_REPORTS)
        self.assertEqual(r["rejected"], 3)


class RouteTests(unittest.TestCase):
    def setUp(self):
        ratelimit._hits.clear()
        self.c = TestClient(main.app)
        self.store = FakeStore()
        self.tok = security.issue_session(main.settings.jwt_secret, "cust-1", "lic-1", "a" * 64, 24)
        self.h = {"Authorization": "Bearer " + self.tok}

    def post(self, reports, headers=None, store="default"):
        st = self.store if store == "default" else store
        with mock.patch.object(crashes, "get_store", lambda: st):
            return self.c.post("/v1/crash", json={"reports": reports}, headers=self.h if headers is None else headers)

    def test_upload_and_delete(self):
        r = self.post([report(1), report(2)])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["accepted"], 2)
        who = contrib.contributor_id(main.settings.key_pepper, "lic-1")
        self.assertTrue(all(v[0] == who for v in self.store.rows.values()))            # the keyed hash, never the licence id
        self.assertNotIn("lic-1", repr([v[:3] for v in self.store.rows.values()]))

        class Base:
            def delete_all(self_, who_):
                return 0
        with mock.patch.object(contrib, "get_store", lambda: Base()), mock.patch.object(crashes, "get_store", lambda: self.store):
            d = self.c.post("/v1/contrib/delete", headers=self.h)
        self.assertEqual(d.json(), {"deleted": 2})                                       # "Delete my contributed data" removes the crash reports too
        self.assertEqual(self.store.rows, {})

    def test_auth_required(self):
        self.assertEqual(self.post([report(1)], headers={}).status_code, 401)
        self.assertEqual(self.post([report(1)], headers={"Authorization": "Bearer nope"}).status_code, 401)
        expired = security.issue_session(main.settings.jwt_secret, "c", "l", "a" * 64, -1)
        self.assertEqual(self.post([report(1)], headers={"Authorization": "Bearer " + expired}).status_code, 401)
        self.assertEqual(self.store.rows, {})

    def test_disabled_without_database(self):
        self.assertEqual(self.post([report(1)], store=None).status_code, 503)

    def test_rate_limit(self):
        codes = [self.post([report(100 + i)]).status_code for i in range(8)]
        self.assertEqual(codes[:6], [200] * 6)
        self.assertEqual(codes[6:], [429, 429])

    def test_get_store_off_when_unset(self):
        with mock.patch.dict(os.environ, {"CONTRIB_DATABASE_URL": ""}):
            self.assertIsNone(crashes.get_store())


if __name__ == "__main__":
    unittest.main()
