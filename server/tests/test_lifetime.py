"""The lifetime sale: what is sent to Stripe, when it closes, and what a paid checkout does. Stripe, email and the database are faked."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for k, v in dict(DATABASE_URL="x", STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_testsecret",
                  STRIPE_PRICE_ID="price_x", RESEND_API_KEY="re_x", JWT_SIGNING_SECRET="unit-test-jwt-secret",
                  LICENSE_KEY_PEPPER="unit-test-pepper").items():
    os.environ.setdefault(k, v)

from app import billing  # noqa: E402
from app.config import Settings  # noqa: E402


def event(**obj):
    base = {"id": "cs_1", "payment_status": "paid", "customer": "cus_new", "customer_details": {"email": "A@b.co"}, "metadata": {"plan": "lifetime"}}
    return {"type": "checkout.session.completed", "data": {"object": dict(base, **obj)}}


class Checkout(unittest.TestCase):
    def test_one_off_fifteen_dollars(self):
        with mock.patch.object(billing.stripe.checkout.Session, "create") as create:
            create.return_value.url = "u"
            self.assertEqual(billing.create_checkout_session(Settings(), "a@b.co", "lifetime"), "u")
        kw = create.call_args.kwargs
        self.assertEqual((kw["mode"], kw["line_items"][0]["price_data"]["unit_amount"], kw["metadata"]), ("payment", 1500, {"plan": "lifetime"}))

    def test_the_sale_closes_when_new_years_eve_is_over_everywhere(self):
        at = lambda d, h: datetime.datetime(2027, 1, d, h, tzinfo=datetime.timezone.utc)
        self.assertTrue(billing.lifetime_on_sale(at(1, 11)))
        self.assertFalse(billing.lifetime_on_sale(at(1, 12)))


class Grant(unittest.TestCase):
    def run_event(self, ev, existing=None, licence=None, renewing=()):
        repo, mail, modify = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
        repo.get_customer_by_email.return_value = existing
        repo.create_customer.return_value = {"id": 1}
        repo.get_trial.return_value = None
        repo.get_live_license_for_customer.return_value = licence
        repo.renewing_subscription_ids.return_value = list(renewing)
        with mock.patch.object(billing, "repo", repo), mock.patch.object(billing, "email", mail), mock.patch.object(billing.stripe.Subscription, "modify", modify):
            billing._handle_event(Settings(), mock.MagicMock(), ev)
        return repo, mail, modify

    def test_a_new_buyer_gets_a_key_and_a_row_that_never_ends(self):
        repo, mail, modify = self.run_event(event())
        self.assertEqual(repo.upsert_subscription.call_args.args[1:], (1, "lifetime_cs_1", "active", None))
        repo.create_license.assert_called_once()
        mail.send_welcome.assert_called_once()
        modify.assert_not_called()

    def test_a_subscriber_keeps_their_key_and_stops_renewing(self):
        repo, mail, modify = self.run_event(event(), existing={"id": 1, "stripe_customer_id": "cus_old"}, licence={"id": 9}, renewing=["sub_1"])
        self.assertEqual(repo.create_customer.call_args.args[1:], ("a@b.co", "cus_old"))
        repo.create_license.assert_not_called()
        mail.send_lifetime.assert_called_once()
        modify.assert_called_once_with("sub_1", cancel_at_period_end=True)

    def test_an_unpaid_checkout_grants_nothing(self):
        repo, _mail, _modify = self.run_event(event(payment_status="unpaid"))
        repo.upsert_subscription.assert_not_called()


if __name__ == "__main__":
    unittest.main()
