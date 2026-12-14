"""Referral rules (app/referrals.py): every way someone might try to take a reward they did not earn, plus the sweep against an in-memory fake of the DB and Stripe."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_main_integration import main  # noqa: E402,F401  (sets the env vars app.config needs)
from app import referrals as R  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
D = datetime.timedelta


def ref(status="paid", paid_days_ago=20, flagged=None, approved=False, created_days_ago=30, **kw):
    return {"id": "r1", "status": status, "created_at": NOW - D(days=created_days_ago), "paid_at": NOW - D(days=paid_days_ago) if paid_days_ago is not None else None,
            "flagged": flagged, "approved": approved, "referrer_stripe": "cus_a", "referee_stripe": "cus_b", "credit_cents": None,
            "referrer_id": "A", "referee_id": "B", "referrer_email": "a@x.com", "referee_email": "b@x.com", **kw}


def facts(**kw):
    f = {"first_paid_at": NOW - D(days=20), "refunded": False, "disputed": False, "cancelled": False, "self_match": None,
         "referrer_granted_last_year": 0, "referrer_has_stripe": True}
    f.update(kw)
    return f


class EvaluateTests(unittest.TestCase):
    def test_happy_path_grants_after_the_hold(self):
        self.assertEqual(R.evaluate(ref(), facts(), NOW)[0], "grant")

    def test_still_in_the_hold_waits(self):
        self.assertEqual(R.evaluate(ref(paid_days_ago=R.HOLD_DAYS - 1), facts(first_paid_at=NOW - D(days=R.HOLD_DAYS - 1)), NOW)[0], "wait")

    def test_a_signup_alone_pays_nothing(self):
        r = ref("pending", paid_days_ago=None, created_days_ago=3)
        self.assertEqual(R.evaluate(r, facts(first_paid_at=None), NOW)[0], "wait")

    def test_a_signup_that_never_pays_expires(self):
        r = ref("pending", paid_days_ago=None, created_days_ago=R.EXPIRE_DAYS + 1)
        self.assertEqual(R.evaluate(r, facts(first_paid_at=None), NOW)[0], "expire")

    def test_first_payment_moves_pending_to_paid(self):
        self.assertEqual(R.evaluate(ref("pending", paid_days_ago=None), facts(), NOW)[0], "paid")

    def test_refund_in_the_hold_voids(self):
        self.assertEqual(R.evaluate(ref(), facts(refunded=True), NOW)[0], "void")

    def test_dispute_in_the_hold_voids(self):
        self.assertEqual(R.evaluate(ref(), facts(disputed=True), NOW)[0], "void")

    def test_cancel_in_the_hold_voids(self):
        self.assertEqual(R.evaluate(ref(paid_days_ago=3), facts(cancelled=True, first_paid_at=NOW - D(days=3)), NOW)[0], "void")

    def test_refund_after_the_hold_but_before_the_grant_voids(self):
        self.assertEqual(R.evaluate(ref(paid_days_ago=40), facts(refunded=True), NOW)[0], "void")

    def test_self_referral_voids_even_with_a_payment(self):
        for why in ("same mailbox", "same PC", "same payment card"):
            self.assertEqual(R.evaluate(ref(), facts(self_match=why), NOW), ("void", why))

    def test_flagged_waits_for_a_human_and_then_grants(self):
        self.assertEqual(R.evaluate(ref(flagged="same network"), facts(), NOW)[0], "wait")
        self.assertEqual(R.evaluate(ref(flagged="same network", approved=True), facts(), NOW)[0], "grant")

    def test_a_flag_does_not_stop_a_refund_voiding_it(self):
        self.assertEqual(R.evaluate(ref(flagged="x", approved=True), facts(refunded=True), NOW)[0], "void")

    def test_yearly_cap(self):
        self.assertEqual(R.evaluate(ref(), facts(referrer_granted_last_year=R.CAP_PER_YEAR), NOW)[0], "void")
        self.assertEqual(R.evaluate(ref(), facts(referrer_granted_last_year=R.CAP_PER_YEAR - 1), NOW)[0], "grant")

    def test_referrer_without_a_subscription_waits_then_gives_up(self):
        self.assertEqual(R.evaluate(ref(), facts(referrer_has_stripe=False), NOW)[0], "wait")
        old = ref(paid_days_ago=R.HOLD_DAYS + R.DEFER_MAX_DAYS + 1)
        self.assertEqual(R.evaluate(old, facts(referrer_has_stripe=False), NOW)[0], "void")

    def test_granted_then_friend_refunds_is_clawed_back(self):
        g = ref("granted", paid_days_ago=25, clawback_until=NOW + D(days=35))
        self.assertEqual(R.evaluate(g, facts(refunded=True), NOW)[0], "clawback")
        self.assertEqual(R.evaluate(g, facts(disputed=True), NOW)[0], "clawback")

    def test_granted_then_friend_cancels_is_clawed_back(self):
        g = ref("granted", paid_days_ago=25, clawback_until=NOW + D(days=35))
        self.assertEqual(R.evaluate(g, facts(cancelled=True), NOW)[0], "clawback")

    def test_granted_and_all_fine_stays(self):
        g = ref("granted", paid_days_ago=25, clawback_until=NOW + D(days=35))
        self.assertEqual(R.evaluate(g, facts(), NOW)[0], "wait")


class CodeTests(unittest.TestCase):
    def test_codes_are_unambiguous(self):
        for _ in range(200):
            c = R.make_code()
            self.assertRegex(c, r"^MESO-[A-HJKMNP-Z2-9]{5}$")

    def test_normalize(self):
        self.assertEqual(R.normalize_code(" meso-ab 12c "), "MESO-AB12C")
        self.assertEqual(R.normalize_code(None), "")


class FakeRepo:
    """Just what register() and the sweep call."""

    def __init__(self):
        self.codes = {"MESO-AAAAA": {"id": "A", "email": "a@x.com"}}
        self.referrals = {}
        self.ips = {"A": {"9.9.9.9"}}
        self.hwids = {"A": {"hw-a"}, "B": {"hw-b"}}
        self.recent = 0
        self.granted = 0

    def get_customer_by_code(self, cur, code):
        return self.codes.get(code)

    def get_referral_by_referee(self, cur, rid):
        return self.referrals.get(rid)

    def recent_ips_for_customer(self, cur, cid, days=90):
        return self.ips.get(cid, set())

    def count_referrals_since(self, cur, rid, hours):
        return self.recent

    def create_referral(self, cur, referrer_id, referee_id, code, ip, flagged):
        r = {"id": "r-" + referee_id, "referrer_id": referrer_id, "referee_id": referee_id, "status": "pending", "flagged": flagged, "approved": False, "created_at": NOW}
        self.referrals[referee_id] = r
        return r

    def hwids_for_customer(self, cur, cid):
        return self.hwids.get(cid, set())

    def count_granted_since(self, cur, rid, days):
        return self.granted

    def update_referral(self, cur, rid, **kw):
        for r in self.referrals.values():
            if r["id"] == rid:
                r.update(kw)


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.fr = FakeRepo()
        p = mock.patch.object(R, "repo", self.fr)
        p.start()
        self.addCleanup(p.stop)

    def friend(self, email="b@x.com"):
        return {"id": "B", "email": email}

    def test_a_valid_code_links_the_friend(self):
        self.assertIsNotNone(R.register(None, "meso-aaaaa", self.friend(), "1.1.1.1"))

    def test_unknown_code_is_ignored_not_an_error(self):
        self.assertIsNone(R.register(None, "MESO-ZZZZZ", self.friend(), "1.1.1.1"))
        self.assertIsNone(R.register(None, "", self.friend(), "1.1.1.1"))

    def test_your_own_code_or_mailbox_does_not_count(self):
        self.assertIsNone(R.register(None, "MESO-AAAAA", {"id": "A", "email": "a@x.com"}, "1.1.1.1"))
        self.assertIsNone(R.register(None, "MESO-AAAAA", self.friend("a+second@x.com"), "1.1.1.1"))

    def test_one_referrer_per_friend(self):
        self.assertIsNotNone(R.register(None, "MESO-AAAAA", self.friend(), "1.1.1.1"))
        self.assertIsNone(R.register(None, "MESO-AAAAA", self.friend(), "1.1.1.1"))

    def test_same_network_is_flagged_not_refused(self):
        r = R.register(None, "MESO-AAAAA", self.friend(), "9.9.9.9")
        self.assertIn("network", r["flagged"])

    def test_a_burst_of_signups_is_flagged(self):
        self.fr.recent = R.BURST_LIMIT
        self.assertIn("many sign-ups", R.register(None, "MESO-AAAAA", self.friend(), "1.1.1.1")["flagged"])


class FakeStripe:
    def __init__(self):
        self.cust = {"cus_a": {"first_paid_at": None, "refunded": False, "disputed": False, "cancelled": False, "fingerprints": {"card-a"}},
                     "cus_b": {"first_paid_at": NOW - D(days=20), "refunded": False, "disputed": False, "cancelled": False, "fingerprints": {"card-b"}}}
        self.credits = []

    def customer_facts(self, cid):
        return self.cust.get(cid) or {"first_paid_at": None, "refunded": False, "disputed": False, "cancelled": False, "fingerprints": set()}

    def credit(self, cid, cents, desc, key):
        self.credits.append((cid, cents, key))
        return "txn_%d" % len(self.credits)


class FakeConn:
    def cursor(self):
        return self

    def execute(self, *a, **k):
        pass

    def fetchone(self):
        return {"pg_try_advisory_lock": True}

    def commit(self):
        pass

    def rollback(self):
        pass


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.fr = FakeRepo()
        self.sf = FakeStripe()
        row = {"id": "r1", "referrer_id": "A", "referee_id": "B", "status": "pending", "flagged": None, "approved": False, "created_at": NOW - D(days=30), "paid_at": None,
               "referrer_email": "a@x.com", "referee_email": "b@x.com", "referrer_stripe": "cus_a", "referee_stripe": "cus_b", "credit_cents": None}
        self.fr.referrals["B"] = row
        self.fr.referrals_open = lambda cur: [r for r in self.fr.referrals.values() if r["status"] in ("pending", "paid", "granted")]
        p = mock.patch.object(R, "repo", self.fr)
        p.start()
        self.addCleanup(p.stop)

    def run_sweep(self, now=NOW):
        return R.sweep(None, FakeConn(), sf=self.sf, now=now)

    def test_pays_the_referrer_once_and_only_once(self):
        done = self.run_sweep()
        self.assertEqual([d[1] for d in done], ["paid", "grant"])
        self.assertEqual(self.sf.credits, [("cus_a", R.REWARD_CENTS, "referral-grant-r1")])
        self.assertEqual(self.fr.referrals["B"]["status"], "granted")
        self.run_sweep()
        self.assertEqual(len(self.sf.credits), 1)

    def test_a_refund_before_the_grant_pays_nothing(self):
        self.sf.cust["cus_b"]["refunded"] = True
        self.run_sweep()
        self.assertEqual(self.sf.credits, [])
        self.assertEqual(self.fr.referrals["B"]["status"], "void")

    def test_friend_cancelling_before_the_grant_pays_nothing(self):
        self.sf.cust["cus_b"]["cancelled"] = True
        self.run_sweep()
        self.assertEqual(self.sf.credits, [])

    def test_the_same_card_on_both_sides_pays_nothing(self):
        self.sf.cust["cus_b"]["fingerprints"] = {"card-a"}
        self.run_sweep()
        self.assertEqual(self.sf.credits, [])
        self.assertEqual(self.fr.referrals["B"]["void_reason"], "same payment card")

    def test_the_same_pc_on_both_sides_pays_nothing(self):
        self.fr.hwids["B"] = {"hw-a"}
        self.run_sweep()
        self.assertEqual(self.sf.credits, [])
        self.assertEqual(self.fr.referrals["B"]["void_reason"], "same PC")

    def test_refund_after_the_grant_takes_the_month_back(self):
        self.run_sweep()
        self.sf.cust["cus_b"]["refunded"] = True
        self.fr.referrals["B"]["clawback_until"] = NOW + D(days=30)
        done = self.run_sweep(NOW + D(days=1))
        self.assertEqual([d[1] for d in done], ["clawback"])
        self.assertEqual(self.sf.credits[-1], ("cus_a", -R.REWARD_CENTS, "referral-clawback-r1"))
        self.assertEqual(self.fr.referrals["B"]["status"], "clawed_back")

    def test_cancelling_after_the_grant_takes_the_month_back(self):
        self.run_sweep()
        self.sf.cust["cus_b"]["cancelled"] = True
        self.fr.referrals["B"]["clawback_until"] = NOW + D(days=30)
        self.assertEqual([d[1] for d in self.run_sweep(NOW + D(days=1))], ["clawback"])

    def test_friend_who_has_not_paid_yet_just_waits(self):
        self.sf.cust["cus_b"]["first_paid_at"] = None
        self.assertEqual(self.run_sweep(), [])
        self.assertEqual(self.fr.referrals["B"]["status"], "pending")

    def test_a_stripe_failure_on_one_referral_does_not_stop_the_sweep(self):
        self.sf.customer_facts = mock.Mock(side_effect=RuntimeError("stripe down"))
        self.assertEqual(self.run_sweep(), [])
        self.assertEqual(self.fr.referrals["B"]["status"], "pending")


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------------------------------------------------------------------------ the routes
from test_trial import TrialBase  # noqa: E402


class SignupRouteTests(TrialBase):
    def setUp(self):
        super().setUp()
        self.registered, self.days_set = [], []
        fake = main.repo
        fake.set_trial_days = lambda cur, cid, days: self.days_set.append(days)
        p = mock.patch.object(main.referrals, "register", lambda cur, code, friend, ip: self.registered.append(code) or ({"id": "r"} if code == "MESO-GOOD1" else None))
        p.start()
        self.addCleanup(p.stop)

    def test_a_good_code_gives_the_longer_trial(self):
        r = self.c.post("/v1/trial", json={"email": "friend@example.com", "ref": "MESO-GOOD1"}, headers={"x-forwarded-for": "1.1.1.1"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["days"], R.FRIEND_TRIAL_DAYS)
        self.assertEqual(self.days_set, [R.FRIEND_TRIAL_DAYS])
        self.assertEqual(self.sent[-1][2], R.FRIEND_TRIAL_DAYS)                      # the welcome email says 14 days too

    def test_a_bad_code_still_starts_the_normal_trial(self):
        r = self.c.post("/v1/trial", json={"email": "friend2@example.com", "ref": "MESO-NOPE1"}, headers={"x-forwarded-for": "1.1.1.2"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["days"], 5)
        self.assertEqual(self.days_set, [])

    def test_a_crash_in_the_referral_code_never_blocks_a_trial(self):
        with mock.patch.object(main.referrals, "register", side_effect=RuntimeError("boom")):
            r = self.c.post("/v1/trial", json={"email": "friend3@example.com", "ref": "MESO-GOOD1"}, headers={"x-forwarded-for": "1.1.1.3"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["days"], 5)


class RedeemRouteTests(TrialBase):
    """The app's "Have a friend's code?" box: POST /v1/referral/redeem."""
    def setUp(self):
        super().setUp()
        self.linked = []
        r = main.repo
        r.get_referral_by_referee = lambda cur, cid: None
        r.get_customer_by_code = lambda cur, code: {"id": "ref-owner"} if code == "MESO-GOOD1" else None
        self.sub = False
        r.has_paid_subscription = lambda cur, cid: self.sub
        p = mock.patch.object(main.referrals, "register", lambda cur, code, c, ip: self.linked.append(code) or {"id": "r"})
        p.start()
        self.addCleanup(p.stop)
        self.key = self.started("trialist@example.com")

    def redeem(self, code="MESO-GOOD1", key=None, email="trialist@example.com"):
        return self.c.post("/v1/referral/redeem", json={"email": email, "license_key": key or self.key, "code": code}, headers={"x-forwarded-for": "9.9.9.9"})

    def test_a_trial_account_can_add_a_code_and_gets_the_discount_promise(self):
        r = self.redeem()
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True, "discount_cents": R.FRIEND_DISCOUNT_CENTS}))
        self.assertEqual(self.linked, ["MESO-GOOD1"])

    def test_typing_it_in_lowercase_with_spaces_works(self):
        self.assertEqual(self.redeem(" meso-good1 ").status_code, 200)

    def test_an_unknown_code_is_a_404_and_links_nothing(self):
        self.assertEqual(self.redeem("MESO-NOPE1").status_code, 404)
        self.assertEqual(self.linked, [])

    def test_someone_who_has_subscribed_is_refused(self):
        self.sub = True
        r = self.redeem()
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.linked, [])

    def test_a_second_code_is_refused(self):
        main.repo.get_referral_by_referee = lambda cur, cid: {"id": "old"}
        self.assertEqual(self.redeem().status_code, 409)
        self.assertEqual(self.linked, [])

    def test_the_wrong_licence_key_is_refused(self):
        self.assertEqual(self.redeem(key="MESO-AAAAA-AAAAA-AAAAA-AAAAA").status_code, 401)
        self.assertEqual(self.linked, [])
