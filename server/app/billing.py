"""Stripe integration. Stripe holds every card number and handles PCI compliance - this server never sees a card number, only
webhook events telling it what happened. Signature verification (stripe.Webhook.construct_event) is what stops anyone but Stripe
from forging a "payment succeeded" event against this endpoint."""
import datetime
import logging

import stripe

from . import discord_link, email, repo, security

log = logging.getLogger("meso.billing")

# The stripe-python 11.3.0 SDK defaults to an API version that predates "Managed Payments" (now required on new
# accounts for Checkout Sessions). Pin a version that supports it rather than relying on the SDK's bundled default.
stripe.api_version = "2025-03-31.basil"


# plan key -> which Settings attribute holds its Price ID. Add a new tier by adding one entry here, one env var in
# config.py, and one radio option in the website's pricing form - nothing else needs to change.
PLAN_PRICE_ATTR = {"monthly": "stripe_price_id", "6mo": "stripe_price_id_6mo", "yearly": "stripe_price_id_yearly"}


# The Boxing Day sale: one payment, no renewals. No Price has to be made in the Stripe dashboard (the amount is sent with the checkout), and it
# closes by itself once 31 December is over everywhere on earth. The website (script.js, SALE_ENDS) hides its banner at the same moment.
LIFETIME_CENTS = 1500
LIFETIME_ENDS = datetime.datetime(2027, 1, 1, 12, 0, tzinfo=datetime.timezone.utc)
LIFETIME_PREFIX = "lifetime_"           # subscriptions.stripe_subscription_id of a lifetime purchase: status 'active', no end date


def lifetime_on_sale(now=None):
    return (now or datetime.datetime.now(datetime.timezone.utc)) < LIFETIME_ENDS


def price_id_for(settings, plan):
    """None if `plan` is unknown, or known but not configured yet (Price not created in Stripe / env var not set)."""
    attr = PLAN_PRICE_ATTR.get(plan)
    return getattr(settings, attr, None) if attr else None


def _create_lifetime_session(settings, customer_email):
    stripe.api_key = settings.stripe_secret_key
    kwargs = dict(
        mode="payment",
        customer_creation="always",                  # the webhook needs a customer to hang the licence on
        line_items=[{"quantity": 1, "price_data": {"currency": "usd", "unit_amount": LIFETIME_CENTS, "product_data": {
            "name": "Meso Tracker - lifetime access (Boxing Day sale)", "tax_code": "txcd_10103000"}}}],      # software as a service, personal use
        metadata={"plan": "lifetime"},
        success_url=f"{settings.site_url}/success.html?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{settings.site_url}/cancel.html",
    )
    if customer_email:
        kwargs["customer_email"] = customer_email
    return stripe.checkout.Session.create(**kwargs).url


def create_checkout_session(settings, customer_email=None, plan="monthly", ref_code=None, friend_discount=False):
    if plan == "lifetime":
        return _create_lifetime_session(settings, customer_email)
    price_id = price_id_for(settings, plan)
    if not price_id:
        raise ValueError(f"no Price configured for plan {plan!r}")
    stripe.api_key = settings.stripe_secret_key
    kwargs = dict(
        mode="subscription",
        line_items=[{"price": price_id, "quantity": 1}],
        success_url=f"{settings.site_url}/success.html?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{settings.site_url}/cancel.html",
        allow_promotion_codes=True,
    )
    if friend_discount:                              # a referred friend: $1.99 off the first payment (Stripe does not allow a coupon and promo codes together)
        kwargs.pop("allow_promotion_codes")
        kwargs["discounts"] = [{"coupon": _friend_coupon(settings)}]
    if ref_code:
        kwargs["metadata"] = {"ref": ref_code}
    # Pre-existing bug, surfaced while testing the new plans: `customer_creation` is only valid in `mode="payment"` -
    # in subscription mode Stripe always creates the Customer itself, so there's nothing to set when email is absent.
    # Previously this raised stripe.error.InvalidRequestError (500) for any checkout call that omitted email - never
    # hit by the website itself (its email field is required), but a real latent bug for any other caller.
    if customer_email:
        kwargs["customer_email"] = customer_email
    session = stripe.checkout.Session.create(**kwargs)
    return session.url


def _friend_coupon(settings):
    from . import referrals
    stripe.api_key = settings.stripe_secret_key
    cid = "MESO-FRIEND-%d" % referrals.FRIEND_DISCOUNT_CENTS
    try:
        stripe.Coupon.retrieve(cid)
    except stripe.error.InvalidRequestError:
        stripe.Coupon.create(id=cid, amount_off=referrals.FRIEND_DISCOUNT_CENTS, currency="usd", duration="once", name="Referred by a friend")
    return cid


def create_billing_portal_session(settings, stripe_customer_id):
    stripe.api_key = settings.stripe_secret_key
    session = stripe.billing_portal.Session.create(customer=stripe_customer_id, return_url=settings.site_url)
    return session.url


def verify_and_parse(settings, payload, sig_header):
    """Raises stripe.error.SignatureVerificationError if `payload`/`sig_header` weren't really sent by Stripe."""
    stripe.api_key = settings.stripe_secret_key
    return stripe.Webhook.construct_event(payload, sig_header, settings.stripe_webhook_secret)


SYNC_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded", "customer.subscription.updated", "customer.subscription.created", "customer.subscription.deleted")


def handle_event(settings, conn, event):
    """Mutates the DB for the handful of event types we care about; returns a short description for logging. Afterwards a linked customer's
    Discord roles are brought in line (best-effort: discord_link never raises, and it runs only after the licence work is committed)."""
    result = _handle_event(settings, conn, event)
    if event["type"] in SYNC_EVENTS and discord_link.enabled(settings):
        obj = event["data"]["object"]
        try:
            customer = repo.get_customer_by_stripe_id(conn.cursor(), obj["customer"]) if obj.get("customer") else None
        except Exception:
            log.exception("discord sync lookup failed")
            customer = None
        if customer:
            discord_link.sync_customer(settings, conn, customer["id"])
    return result


def _handle_event(settings, conn, event):
    cur = conn.cursor()
    t = event["type"]
    obj = event["data"]["object"]

    if t in ("checkout.session.completed", "checkout.session.async_payment_succeeded") and (obj.get("metadata") or {}).get("plan") == "lifetime":
        return _grant_lifetime(settings, conn, obj)

    if t == "checkout.session.completed":
        customer_email = (obj.get("customer_details") or {}).get("email") or obj.get("customer_email")
        stripe_customer_id = obj.get("customer")
        if not customer_email or not stripe_customer_id:
            return "checkout.session.completed: missing email/customer, skipped"
        customer = repo.create_customer(cur, customer_email.strip().lower(), stripe_customer_id)
        sub_id = obj.get("subscription")
        if sub_id:
            stripe.api_key = settings.stripe_secret_key
            sub = stripe.Subscription.retrieve(sub_id)
            repo.upsert_subscription(cur, customer["id"], sub.id, sub.status, _period_end(sub))
        ref_code = (obj.get("metadata") or {}).get("ref")
        if ref_code and not repo.get_live_license_for_customer(cur, customer["id"]) and not repo.get_trial(cur, customer["id"]):
            try:
                from . import referrals
                referrals.guarded_register(cur, ref_code, customer, None)          # a friend paying straight away (no trial): their first sign-up
            except Exception:
                log.exception("referral register at checkout failed")
        if repo.get_trial(cur, customer["id"]):
            # A free-trial customer paying: their trial row stops counting and they KEEP the licence they already have (no second key, nothing to re-enter in the app).
            repo.convert_trial(cur, customer["id"])
            if repo.get_live_license_for_customer(cur, customer["id"]):
                conn.commit()
                try:
                    email.send_trial_converted(settings, customer_email)
                except Exception:
                    log.exception("trial-converted email did not send")
                return f"trial customer {customer['id']} subscribed, kept their licence"
        raw_key = security.generate_license_key()
        lic = repo.create_license(cur, customer["id"], security.hash_key(raw_key, settings.key_pepper),
                                   security.key_hint(raw_key), settings.max_activations)
        conn.commit()
        email.send_welcome(settings, customer_email, raw_key, settings.download_url)
        return f"issued license {lic['id']} to {customer_email}"

    if t in ("customer.subscription.updated", "customer.subscription.created"):
        customer = repo.get_customer_by_stripe_id(cur, obj["customer"])
        if customer:
            repo.upsert_subscription(cur, customer["id"], obj["id"], obj["status"], _period_end(obj))
            conn.commit()
        return f"subscription {obj['id']} -> {obj['status']}"

    if t == "customer.subscription.deleted":
        customer = repo.get_customer_by_stripe_id(cur, obj["customer"])
        if customer:
            repo.upsert_subscription(cur, customer["id"], obj["id"], "canceled", _period_end(obj))
            conn.commit()
        return f"subscription {obj['id']} canceled"

    if t == "invoice.payment_failed":
        customer = repo.get_customer_by_stripe_id(cur, obj["customer"])
        if customer:
            try:
                email.send_payment_failed(settings, customer["email"])
            except Exception:
                log.exception("payment-failed email did not send")
        return "payment_failed notified"

    return f"ignored {t}"


def _grant_lifetime(settings, conn, obj):
    """A paid lifetime checkout. The buyer may be new, on a free trial or already subscribing: they end up with exactly one licence (the one
    they have, if any), a row that never expires, and no further renewals. Safe to run again for the same event."""
    if obj.get("payment_status") != "paid":
        return "lifetime checkout not paid yet"
    mail = ((obj.get("customer_details") or {}).get("email") or obj.get("customer_email") or "").strip().lower()
    stripe_customer_id = obj.get("customer")
    if not mail or not stripe_customer_id:
        log.error("lifetime payment without email/customer: session %s", obj.get("id"))
        return "lifetime checkout: missing email/customer, skipped"
    cur = conn.cursor()
    existing = repo.get_customer_by_email(cur, mail)
    # keep the Stripe customer they already have: their running subscription (and the billing portal) belongs to it
    customer = repo.create_customer(cur, mail, (existing or {}).get("stripe_customer_id") or stripe_customer_id)
    renewing = repo.renewing_subscription_ids(cur, customer["id"])
    repo.upsert_subscription(cur, customer["id"], LIFETIME_PREFIX + obj["id"], "active", None)
    if repo.get_trial(cur, customer["id"]):
        repo.convert_trial(cur, customer["id"])
    raw_key = None
    if not repo.get_live_license_for_customer(cur, customer["id"]):
        raw_key = security.generate_license_key()
        repo.create_license(cur, customer["id"], security.hash_key(raw_key, settings.key_pepper), security.key_hint(raw_key), settings.max_activations)
    conn.commit()
    stripe.api_key = settings.stripe_secret_key
    for sub_id in renewing:
        try:
            stripe.Subscription.modify(sub_id, cancel_at_period_end=True)
        except Exception:
            log.exception("lifetime buyer %s: could not stop renewals of %s - cancel it in the Stripe dashboard", customer["id"], sub_id)
    try:
        if raw_key:
            email.send_welcome(settings, mail, raw_key, settings.download_url)
        else:
            email.send_lifetime(settings, mail)
    except Exception:
        log.exception("lifetime email did not send (customer %s)", customer["id"])
    return f"lifetime access for customer {customer['id']}"


def _period_end(sub):
    """sub: a Subscription (dict from a webhook, or a stripe.Subscription object from .retrieve()). Recent Stripe API
    versions (this app pins 2025-03-31.basil) moved current_period_end off the Subscription itself and onto each
    subscription item, so the top-level field is normally absent now - fall back to the first item's."""
    import datetime
    ts = sub.get("current_period_end") if isinstance(sub, dict) else getattr(sub, "current_period_end", None)
    if not ts:
        items = sub.get("items") if isinstance(sub, dict) else getattr(sub, "items", None)
        data = (items.get("data") if isinstance(items, dict) else getattr(items, "data", None)) or []
        if data:
            first = data[0]
            ts = first.get("current_period_end") if isinstance(first, dict) else getattr(first, "current_period_end", None)
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc) if ts else None
