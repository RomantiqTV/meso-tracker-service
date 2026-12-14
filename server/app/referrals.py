"""Referrals: a customer shares a code; the friend gets a longer free trial and $1.99 off their first payment; the referrer gets one month's worth of credit
- but only once the friend has REALLY paid and stayed. The rules live in evaluate() (pure, tested); sweep() applies them using Stripe's own data.

Design against abuse (every rule is checked again at the moment the reward is given, from Stripe, not from what we stored earlier):
  * Nothing is paid for a sign-up or a trial: the friend's first payment above $0 starts a HOLD_DAYS hold (the 7-day refund window plus a day).
  * A refund or a dispute on any of the friend's payments, or the friend cancelling (cancelled now, or set to end), before the hold ends = no reward at all.
  * After the reward there is a CLAWBACK_DAYS window: a refund, dispute or cancellation inside it takes the month back (a reversing Stripe credit).
  * Self-referral: the same mailbox (gmail dots / +tags ignored), the same PC, or the same payment card on both sides = void. Same network, or a burst of
    sign-ups from one referrer, = flagged for a human (a household can share an IP; we do not punish that automatically).
  * A friend must be new: a code only counts at their first sign-up, one referrer per friend, ever.
  * CAP_PER_YEAR rewards per referrer per rolling year.
  * The credit goes through a Stripe idempotency key, so a retry can never pay twice.
"""
import datetime
import logging
import secrets

import stripe

from . import repo, trials

log = logging.getLogger("meso.referrals")

HOLD_DAYS = 8                  # after the friend's first payment: the website's 7-day refund window plus a day (the 60-day clawback below covers anything later)
CLAWBACK_DAYS = 60             # from the friend's first payment: leaving inside this takes the month back
EXPIRE_DAYS = 60               # a sign-up that never pays
DEFER_MAX_DAYS = 90            # a referrer who never subscribed (nothing to credit): give up after this long past the hold
CAP_PER_YEAR = 12
REWARD_CENTS = 199             # one month on the Monthly plan
FRIEND_TRIAL_DAYS = 14
FRIEND_DISCOUNT_CENTS = 199
BURST_LIMIT = 5                # sign-ups with one referrer's code in 24 h before a human looks
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # no 0/O/1/I/L: nobody mistypes it


def make_code():
    return "MESO-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(5))


def normalize_code(code):
    return (code or "").strip().upper().replace(" ", "")


def code_for(cur, customer_id):
    """The customer's code, creating it on first use."""
    code = repo.get_code_for_customer(cur, customer_id)
    for _ in range(8):
        if code:
            return code
        candidate = make_code()
        if repo.create_code(cur, customer_id, candidate):
            return candidate
        code = repo.get_code_for_customer(cur, customer_id)        # lost a race for the customer, or the code was taken: look again / retry
    return code


# --------------------------------------------------------------------------------------------------------------------------- sign-up
def register(cur, code, referee, ip):
    """Links a brand-new customer to the owner of `code`. -> the referral row, or None (unknown code, own code, already referred). Never raises for a bad code:
    a typo must not stop someone starting a trial."""
    code = normalize_code(code)
    if not code:
        return None
    referrer = repo.get_customer_by_code(cur, code)
    if not referrer or str(referrer["id"]) == str(referee["id"]):
        return None
    if trials.canon_email(referrer["email"]) == trials.canon_email(referee["email"]):
        return None                                                              # inviting your own mailbox
    if repo.get_referral_by_referee(cur, referee["id"]):
        return None
    flagged = None
    if ip and ip in repo.recent_ips_for_customer(cur, referrer["id"]):
        flagged = "friend signed up from the referrer's own network"
    elif repo.count_referrals_since(cur, referrer["id"], 24) >= BURST_LIMIT:
        flagged = "many sign-ups with one code in a day"
    return repo.create_referral(cur, referrer["id"], referee["id"], code, ip, flagged)


def guarded_register(cur, code, referee, ip):
    """register() that can never hurt the caller: runs inside a savepoint, so even a failing SQL statement leaves the sign-up / webhook transaction usable.
    -> the referral row, or None (bad code, refused, or an error - the error is logged)."""
    try:
        cur.execute("SAVEPOINT referral_register")
        row = register(cur, code, referee, ip)
        cur.execute("RELEASE SAVEPOINT referral_register")
        return row
    except Exception:
        log.exception("referral register failed")
        try:
            cur.execute("ROLLBACK TO SAVEPOINT referral_register")
        except Exception:
            pass
        return None


def offer_for_email(cur, email):
    """-> (referral row or None) for a friend who signed up with a code and now pays: they keep their discount."""
    c = repo.get_customer_by_email(cur, email)
    return repo.get_referral_by_referee(cur, c["id"]) if c else None


# --------------------------------------------------------------------------------------------------------------------------- the rules
def evaluate(ref, f, now):
    """-> (action, reason). `ref` is the referral row, `f` the facts (see Facts below). Actions: wait | paid | grant | void | clawback | expire.

    f = {first_paid_at, refunded, disputed, cancelled, self_match (reason or None), referrer_granted_last_year, referrer_has_stripe}"""
    status = ref["status"]
    if status == "granted":
        if f["refunded"] or f["disputed"]:
            return "clawback", "the friend refunded or disputed a payment"
        if f["cancelled"]:
            return "clawback", "the friend cancelled"
        return "wait", ""
    if f["refunded"] or f["disputed"]:
        return "void", "the friend refunded or disputed a payment"
    if f["self_match"]:
        return "void", f["self_match"]
    if status == "pending":
        if f["first_paid_at"] is None:
            if now - ref["created_at"] > datetime.timedelta(days=EXPIRE_DAYS):
                return "expire", "the friend never paid"
            return "wait", ""
        return "paid", ""
    # status == "paid": in the hold
    if f["cancelled"]:
        return "void", "the friend cancelled"
    if ref["flagged"] and not ref["approved"]:
        return "wait", "needs a human look: " + ref["flagged"]
    paid_at = ref["paid_at"] or f["first_paid_at"]
    if now < paid_at + datetime.timedelta(days=HOLD_DAYS):
        return "wait", ""
    if f["referrer_granted_last_year"] >= CAP_PER_YEAR:
        return "void", "the referrer reached the yearly limit"
    if not f["referrer_has_stripe"]:
        if now > paid_at + datetime.timedelta(days=HOLD_DAYS + DEFER_MAX_DAYS):
            return "void", "the referrer never subscribed"
        return "wait", "the referrer has no subscription to credit yet"
    return "grant", ""


# --------------------------------------------------------------------------------------------------------------------------- Stripe
def _g(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


class StripeFacts:
    """Everything the rules need from Stripe, behind one small interface so tests can replace it."""

    def __init__(self, settings):
        self.settings = settings
        stripe.api_key = settings.stripe_secret_key

    def customer_facts(self, stripe_customer_id):
        """-> {first_paid_at, refunded, disputed, cancelled, fingerprints} for one Stripe customer. No customer yet = nothing paid."""
        out = {"first_paid_at": None, "refunded": False, "disputed": False, "cancelled": False, "fingerprints": set()}
        if not stripe_customer_id:
            return out
        paid = []
        for inv in stripe.Invoice.list(customer=stripe_customer_id, status="paid", limit=100).auto_paging_iter():
            if _g(inv, "amount_paid", 0) > 0:
                paid.append(_g(_g(inv, "status_transitions") or {}, "paid_at") or _g(inv, "created"))
        if paid:
            out["first_paid_at"] = datetime.datetime.fromtimestamp(min(paid), tz=datetime.timezone.utc)
        for ch in stripe.Charge.list(customer=stripe_customer_id, limit=100).auto_paging_iter():
            if _g(ch, "amount_refunded", 0) > 0 or _g(ch, "refunded", False):
                out["refunded"] = True
            if _g(ch, "disputed", False):
                out["disputed"] = True
            card = _g(_g(ch, "payment_method_details") or {}, "card") or {}
            if _g(card, "fingerprint"):
                out["fingerprints"].add(_g(card, "fingerprint"))
        for pm in stripe.PaymentMethod.list(customer=stripe_customer_id, type="card", limit=20).auto_paging_iter():
            fp = _g(_g(pm, "card") or {}, "fingerprint")
            if fp:
                out["fingerprints"].add(fp)
        subs = list(stripe.Subscription.list(customer=stripe_customer_id, status="all", limit=20).auto_paging_iter())
        live = [s for s in subs if _g(s, "status") in ("active", "trialing", "past_due")]
        # "cancelled" = they have a subscription history but nothing live, or what is live is set to end
        out["cancelled"] = bool(subs) and (not live or any(_g(s, "cancel_at_period_end", False) for s in live))
        return out

    def credit(self, stripe_customer_id, cents, description, key):
        """cents > 0 gives the customer credit (a negative balance), cents < 0 takes it back. -> the transaction id."""
        txn = stripe.Customer.create_balance_transaction(stripe_customer_id, amount=-int(cents), currency="usd", description=description, idempotency_key=key)
        return _g(txn, "id")


# --------------------------------------------------------------------------------------------------------------------------- the sweep
def _facts(cur, ref, sf, now):
    friend = sf.customer_facts(ref["referee_stripe"])
    referrer_fp = sf.customer_facts(ref["referrer_stripe"])["fingerprints"] if ref["referrer_stripe"] else set()
    self_match = None
    if trials.canon_email(ref["referrer_email"]) == trials.canon_email(ref["referee_email"]):
        self_match = "same mailbox"
    elif repo.hwids_for_customer(cur, ref["referrer_id"]) & repo.hwids_for_customer(cur, ref["referee_id"]):
        self_match = "same PC"
    elif friend["fingerprints"] & referrer_fp:
        self_match = "same payment card"
    return {**friend, "self_match": self_match, "referrer_has_stripe": bool(ref["referrer_stripe"]),
            "referrer_granted_last_year": repo.count_granted_since(cur, ref["referrer_id"], 365)}


def sweep(settings, conn, sf=None, now=None):
    """Applies the rules to every open referral. Safe to call often and from several processes (an advisory lock lets one run at a time). -> list of what it did."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cur = conn.cursor()
    cur.execute("SELECT pg_try_advisory_lock(7700112)")           # session-level: _step commits after every referral, which would end a transaction-level lock
    row = cur.fetchone()
    if row and not (next(iter(row.values())) if isinstance(row, dict) else row[0]):
        return []
    try:
        sf = sf or StripeFacts(settings)
        done = []
        for ref in repo.referrals_open(cur):
            try:
                done.extend(_step(settings, conn, cur, sf, ref, now))
            except Exception:
                conn.rollback()
                log.exception("referral %s: sweep step failed", ref.get("id"))
        return done
    finally:
        try:
            cur.execute("SELECT pg_advisory_unlock(7700112)")
            conn.commit()
        except Exception:
            log.exception("could not release the referral sweep lock")


def _step(settings, conn, cur, sf, ref, now):
    out = []
    f = _facts(cur, ref, sf, now)
    action, reason = evaluate(ref, f, now)
    if action == "paid":                                   # the friend has paid: the hold starts at that payment, and the same pass may already finish it
        repo.update_referral(cur, ref["id"], status="paid", paid_at=f["first_paid_at"])
        ref = {**ref, "status": "paid", "paid_at": f["first_paid_at"]}
        out.append((ref["id"], "paid", ""))
        action, reason = evaluate(ref, f, now)
    if action == "void" or action == "expire":
        repo.update_referral(cur, ref["id"], status="void" if action == "void" else "expired", void_reason=reason)
        out.append((ref["id"], action, reason))
    elif action == "grant":
        key = "referral-grant-" + str(ref["id"])
        txn = sf.credit(ref["referrer_stripe"], REWARD_CENTS, "Meso Tracker referral: a friend subscribed", key)
        repo.update_referral(cur, ref["id"], status="granted", granted_at=now, credit_cents=REWARD_CENTS, credit_txn=txn,
                             clawback_until=(ref["paid_at"] or f["first_paid_at"]) + datetime.timedelta(days=CLAWBACK_DAYS))
        out.append((ref["id"], "grant", ""))
    elif action == "clawback":
        txn = sf.credit(ref["referrer_stripe"], -(ref["credit_cents"] or REWARD_CENTS), "Meso Tracker referral reversed: " + reason, "referral-clawback-" + str(ref["id"]))
        repo.update_referral(cur, ref["id"], status="clawed_back", clawed_back_at=now, clawback_txn=txn, void_reason=reason)
        out.append((ref["id"], "clawback", reason))
    conn.commit()
    return out


_last = {"t": 0.0}


def maybe_sweep(settings, connect, min_gap_s=600):
    """Called from busy routes (status checks, webhooks): runs the sweep at most once per `min_gap_s` per process, never raising into the caller."""
    import time
    if time.monotonic() - _last["t"] < min_gap_s:
        return
    _last["t"] = time.monotonic()
    try:
        with connect() as conn:
            sweep(settings, conn)
    except Exception:
        log.exception("referral sweep failed")


def account_block(cur, settings, customer_id):
    """What the app shows in Settings > Account."""
    code = code_for(cur, customer_id)
    s = repo.referral_stats(cur, customer_id) or {}
    return {"referral": {"code": code, "link": f"{settings.site_url}/?ref={code}", "invited": s.get("invited", 0), "earned": s.get("earned", 0), "pending": s.get("pending", 0),
                         "friend_trial_days": FRIEND_TRIAL_DAYS, "friend_discount_cents": FRIEND_DISCOUNT_CENTS, "reward_cents": REWARD_CENTS}}
