"""Every SQL statement the server runs, in one place, all parameterized (no string-built SQL anywhere, so request data can never
be interpreted as SQL)."""


def get_customer_by_email(cur, email):
    cur.execute("SELECT * FROM customers WHERE email = %s", (email,))
    return cur.fetchone()


def get_customer_by_stripe_id(cur, stripe_customer_id):
    cur.execute("SELECT * FROM customers WHERE stripe_customer_id = %s", (stripe_customer_id,))
    return cur.fetchone()


def create_customer(cur, email, stripe_customer_id):
    cur.execute(
        "INSERT INTO customers (email, stripe_customer_id) VALUES (%s, %s) "
        "ON CONFLICT (email) DO UPDATE SET stripe_customer_id = EXCLUDED.stripe_customer_id RETURNING *",
        (email, stripe_customer_id),
    )
    return cur.fetchone()


def renewing_subscription_ids(cur, customer_id):
    """The customer's real Stripe subscriptions that would still bill them."""
    cur.execute("SELECT stripe_subscription_id FROM subscriptions WHERE customer_id = %s AND status IN ('active', 'trialing', 'past_due') "
                "AND stripe_subscription_id LIKE 'sub%%'", (customer_id,))
    return [r["stripe_subscription_id"] for r in cur.fetchall()]


def has_lifetime(cur, email):
    cur.execute("SELECT 1 FROM customers c JOIN subscriptions s ON s.customer_id = c.id "
                "WHERE c.email = %s AND s.status = 'active' AND s.stripe_subscription_id LIKE 'lifetime%%' LIMIT 1", (email,))
    return cur.fetchone() is not None


def upsert_subscription(cur, customer_id, stripe_subscription_id, status, current_period_end):
    cur.execute(
        "INSERT INTO subscriptions (customer_id, stripe_subscription_id, status, current_period_end) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (stripe_subscription_id) DO UPDATE "
        "SET status = EXCLUDED.status, current_period_end = EXCLUDED.current_period_end, updated_at = now()",
        (customer_id, stripe_subscription_id, status, current_period_end),
    )


# "May this subscription run right now?" Paid: status active. Free trial: status trialing AND not past its end (NULL end = the 5 days have not started: the app has not been opened yet).
LIVE_SUB = "(s.status = 'active' OR (s.status = 'trialing' AND (s.current_period_end IS NULL OR s.current_period_end > now())))"


def get_current_userbase_emails(cur):
    """Distinct emails of every customer with a currently active or trialing subscription - the people actually
    running the app right now, as opposed to past/canceled customers who shouldn't be re-contacted."""
    cur.execute(
        "SELECT DISTINCT c.email FROM customers c JOIN subscriptions s ON s.customer_id = c.id "
        "WHERE " + LIVE_SUB + " ORDER BY c.email"
    )
    return [r["email"] for r in cur.fetchall()]


def has_active_subscription(cur, customer_id):
    cur.execute(
        "SELECT 1 FROM subscriptions s WHERE s.customer_id = %s AND " + LIVE_SUB + " LIMIT 1",
        (customer_id,),
    )
    return cur.fetchone() is not None


def has_paid_subscription(cur, customer_id):
    """True if the customer has ever had a real (Stripe) subscription. A free trial is stored as a 'trial_<id>' subscription row, which does not count."""
    cur.execute("SELECT 1 FROM subscriptions WHERE customer_id = %s AND stripe_subscription_id NOT LIKE 'trial%%' LIMIT 1", (customer_id,))
    return cur.fetchone() is not None


def get_subscription_for_customer(cur, customer_id):
    """The subscription to show in the app's account info: prefers an active/trialing one, else the most recently
    updated row (so a just-canceled subscription still reports its real current_period_end instead of nothing)."""
    cur.execute(
        "SELECT * FROM subscriptions s WHERE s.customer_id = %s ORDER BY " + LIVE_SUB + " DESC, (s.stripe_subscription_id LIKE 'lifetime%%') DESC, "
        "s.updated_at DESC LIMIT 1",
        (customer_id,),
    )
    return cur.fetchone()


def create_license(cur, customer_id, key_hash, key_hint_, max_activations):
    cur.execute(
        "INSERT INTO licenses (customer_id, key_hash, key_hint, max_activations) VALUES (%s, %s, %s, %s) RETURNING *",
        (customer_id, key_hash, key_hint_, max_activations),
    )
    return cur.fetchone()


def get_license_by_key_hash(cur, email, key_hash):
    cur.execute(
        "SELECT l.* FROM licenses l JOIN customers c ON c.id = l.customer_id "
        "WHERE c.email = %s AND l.key_hash = %s AND l.revoked_at IS NULL",
        (email, key_hash),
    )
    return cur.fetchone()


def bind_hwid(cur, license_id, hwid):
    cur.execute("UPDATE licenses SET hwid = %s WHERE id = %s", (hwid, license_id))


def clear_hwid(cur, license_id):
    cur.execute("UPDATE licenses SET hwid = NULL WHERE id = %s", (license_id,))


def log_activation(cur, license_id, event, hwid, ip, app_version):
    cur.execute(
        "INSERT INTO activation_log (license_id, event, hwid, ip, app_version) VALUES (%s, %s, %s, %s, %s)",
        (license_id, event, hwid, ip, app_version),
    )


# ---------------------------------------------------------------------------------------------------------------------- free trial (no card; see trials.py)
def get_live_license_for_customer(cur, customer_id):
    cur.execute("SELECT * FROM licenses WHERE customer_id = %s AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1", (customer_id,))
    return cur.fetchone()


def get_trial_by_canon(cur, email_canon):
    cur.execute("SELECT * FROM trials WHERE email_canon = %s", (email_canon,))
    return cur.fetchone()


def count_trials_from_ip(cur, ip, hours=24):
    cur.execute("SELECT count(*) AS n FROM trials WHERE ip = %s AND created_at > now() - make_interval(hours => %s)", (ip, hours))
    return cur.fetchone()["n"]


def create_trial(cur, customer_id, email_canon, ip):
    """The trials row plus its subscriptions row (status trialing, no end yet)."""
    cur.execute("INSERT INTO trials (customer_id, email_canon, ip) VALUES (%s, %s, %s) RETURNING *", (customer_id, email_canon, ip))
    t = cur.fetchone()
    upsert_subscription(cur, customer_id, "trial_" + str(t["id"]), "trialing", None)
    return t


def get_trial(cur, customer_id):
    """-> {id, started_at, status, ends_at} or None. status is the trial subscription's: 'trialing' (running, or expired when ends_at is past) | 'converted' | 'canceled'."""
    cur.execute(
        "SELECT t.id, t.started_at, t.days, s.status, s.current_period_end AS ends_at FROM trials t "
        "JOIN subscriptions s ON s.stripe_subscription_id = 'trial_' || t.id::text WHERE t.customer_id = %s",
        (customer_id,),
    )
    return cur.fetchone()


def start_trial(cur, trial_id, days):
    """Starts the clock (first activation only). -> the trial's end timestamp."""
    cur.execute("UPDATE trials SET started_at = now() WHERE id = %s AND started_at IS NULL", (trial_id,))
    cur.execute(
        "UPDATE subscriptions SET current_period_end = now() + make_interval(days => %s), updated_at = now() "
        "WHERE stripe_subscription_id = 'trial_' || %s::text AND current_period_end IS NULL RETURNING current_period_end",
        (days, str(trial_id)),
    )
    row = cur.fetchone()
    return row["current_period_end"] if row else None


def trial_device_owner(cur, hwid):
    cur.execute("SELECT trial_id FROM trial_devices WHERE hwid = %s", (hwid,))
    row = cur.fetchone()
    return row["trial_id"] if row else None


def add_trial_device(cur, hwid, trial_id):
    cur.execute("INSERT INTO trial_devices (hwid, trial_id) VALUES (%s, %s) ON CONFLICT (hwid) DO NOTHING", (hwid, trial_id))


def convert_trial(cur, customer_id):
    """The customer paid: the trial's subscription row stops counting (their real Stripe subscription takes over)."""
    cur.execute(
        "UPDATE subscriptions SET status = 'converted', updated_at = now() "
        "WHERE customer_id = %s AND stripe_subscription_id LIKE 'trial%%' AND status = 'trialing'",
        (customer_id,),
    )
    return cur.rowcount


def put_prices(cur, generated_at, items):
    """Replaces the one stored market price list."""
    from psycopg.types.json import Jsonb
    cur.execute(
        "INSERT INTO price_snapshot (id, generated_at, received_at, item_count, items) VALUES (1, %s, now(), %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET generated_at = EXCLUDED.generated_at, received_at = now(), item_count = EXCLUDED.item_count, items = EXCLUDED.items",
        (generated_at, len(items), Jsonb(items)),
    )


def get_prices(cur):
    """-> {generated_at, received_at, item_count, items} or None when nothing was ever pushed."""
    cur.execute("SELECT generated_at, received_at, item_count, items FROM price_snapshot WHERE id = 1")
    return cur.fetchone()


# ---------------------------------------------------------------------------------------------------------------------- browser tracker (see web.py)
def claim_web_session(cur, license_id, session_id, previous_id, stale_after_s):
    """Takes this licence's single browser slot. -> True if taken: it was free, its holder went quiet, or the caller IS the holder (a page reload).
    One statement, so two logins arriving together cannot both win."""
    cur.execute(
        "INSERT INTO web_sessions (license_id, session_id) VALUES (%s, %s) ON CONFLICT (license_id) DO UPDATE "
        "SET session_id = EXCLUDED.session_id, started_at = now(), last_seen = now() "
        "WHERE web_sessions.session_id = %s OR web_sessions.last_seen < now() - make_interval(secs => %s) RETURNING session_id",
        (license_id, session_id, previous_id, stale_after_s),
    )
    return cur.fetchone() is not None


def touch_web_session(cur, license_id, session_id):
    """Heartbeat. -> False when this session no longer holds the slot."""
    cur.execute("UPDATE web_sessions SET last_seen = now() WHERE license_id = %s AND session_id = %s", (license_id, session_id))
    return cur.rowcount == 1


def end_web_session(cur, license_id, session_id):
    cur.execute("DELETE FROM web_sessions WHERE license_id = %s AND session_id = %s", (license_id, session_id))


def license_is_live(cur, license_id):
    cur.execute("SELECT 1 FROM licenses l JOIN subscriptions s ON s.customer_id = l.customer_id "
                "WHERE l.id = %s AND l.revoked_at IS NULL AND " + LIVE_SUB + " LIMIT 1", (license_id,))
    return cur.fetchone() is not None


def license_live_until(cur, license_id):
    """-> (live?, when to stop believing it: a free trial's end, or None for a paid plan). Same rule as license_is_live."""
    cur.execute("SELECT s.status, s.current_period_end FROM licenses l JOIN subscriptions s ON s.customer_id = l.customer_id "
                "WHERE l.id = %s AND l.revoked_at IS NULL AND " + LIVE_SUB, (license_id,))
    rows = cur.fetchall()
    if not rows:
        return False, None
    if any(row["status"] == "active" for row in rows):
        return True, None
    ends = [row["current_period_end"] for row in rows if row["current_period_end"]]
    return True, max(ends) if ends else None


def get_web_file(cur, name):
    cur.execute("SELECT content FROM web_files WHERE name = %s", (name,))
    row = cur.fetchone()
    return bytes(row["content"]) if row else None


def put_web_file(cur, name, content):
    cur.execute("INSERT INTO web_files (name, content) VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET content = EXCLUDED.content, updated_at = now()",
                (name, content))


# ------------------------------------------------------------------------------------------------------------------------------ referrals
def get_code_for_customer(cur, customer_id):
    cur.execute("SELECT code FROM referral_codes WHERE customer_id = %s", (customer_id,))
    row = cur.fetchone()
    return row["code"] if row else None


def create_code(cur, customer_id, code):
    """-> True if stored (False: that code is taken, or the customer already has one)."""
    cur.execute("INSERT INTO referral_codes (customer_id, code) VALUES (%s, %s) ON CONFLICT DO NOTHING", (customer_id, code))
    return cur.rowcount == 1


def get_customer_by_code(cur, code):
    cur.execute("SELECT c.* FROM referral_codes r JOIN customers c ON c.id = r.customer_id WHERE r.code = %s", (code,))
    return cur.fetchone()


def get_referral_by_referee(cur, referee_id):
    cur.execute("SELECT * FROM referrals WHERE referee_id = %s", (referee_id,))
    return cur.fetchone()


def create_referral(cur, referrer_id, referee_id, code, signup_ip, flagged):
    cur.execute(
        "INSERT INTO referrals (referrer_id, referee_id, code, signup_ip, flagged) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (referee_id) DO NOTHING RETURNING *",
        (referrer_id, referee_id, code, signup_ip, flagged),
    )
    return cur.fetchone()


def count_referrals_since(cur, referrer_id, hours):
    cur.execute("SELECT count(*) AS n FROM referrals WHERE referrer_id = %s AND created_at > now() - make_interval(hours => %s)", (referrer_id, hours))
    return cur.fetchone()["n"]


def count_granted_since(cur, referrer_id, days):
    cur.execute("SELECT count(*) AS n FROM referrals WHERE referrer_id = %s AND status = 'granted' AND granted_at > now() - make_interval(days => %s)", (referrer_id, days))
    return cur.fetchone()["n"]


def recent_ips_for_customer(cur, customer_id, days=90):
    cur.execute(
        "SELECT DISTINCT a.ip FROM activation_log a JOIN licenses l ON l.id = a.license_id "
        "WHERE l.customer_id = %s AND a.ip IS NOT NULL AND a.at > now() - make_interval(days => %s)", (customer_id, days))
    return {r["ip"] for r in cur.fetchall()}


def hwids_for_customer(cur, customer_id):
    """Every PC this customer's licence has ever run on."""
    cur.execute(
        "SELECT l.hwid AS h FROM licenses l WHERE l.customer_id = %s AND l.hwid IS NOT NULL "
        "UNION SELECT a.hwid FROM activation_log a JOIN licenses l ON l.id = a.license_id WHERE l.customer_id = %s AND a.hwid IS NOT NULL",
        (customer_id, customer_id))
    return {r["h"] for r in cur.fetchall()}


def referrals_open(cur):
    """Referrals the sweep still has work on: waiting for a payment, in the hold, or granted but still inside the clawback window."""
    cur.execute(
        "SELECT r.*, a.email AS referrer_email, a.stripe_customer_id AS referrer_stripe, b.email AS referee_email, b.stripe_customer_id AS referee_stripe "
        "FROM referrals r JOIN customers a ON a.id = r.referrer_id JOIN customers b ON b.id = r.referee_id "
        "WHERE r.status IN ('pending', 'paid') OR (r.status = 'granted' AND r.clawback_until > now()) ORDER BY r.created_at")
    return cur.fetchall()


def update_referral(cur, referral_id, **fields):
    cols = sorted(fields)
    allowed = {"status", "void_reason", "flagged", "approved", "paid_at", "granted_at", "clawback_until", "clawed_back_at", "credit_cents", "credit_txn", "clawback_txn"}
    assert set(cols) <= allowed, cols
    cur.execute("UPDATE referrals SET " + ", ".join(c + " = %s" for c in cols) + " WHERE id = %s", [fields[c] for c in cols] + [referral_id])


def referral_stats(cur, referrer_id):
    cur.execute(
        "SELECT count(*) AS invited, count(*) FILTER (WHERE status = 'granted') AS earned, "
        "count(*) FILTER (WHERE status IN ('pending', 'paid')) AS pending FROM referrals WHERE referrer_id = %s", (referrer_id,))
    return cur.fetchone()


def list_flagged_referrals(cur):
    cur.execute("SELECT r.id, r.status, r.flagged, r.approved, r.created_at, a.email AS referrer_email, b.email AS referee_email FROM referrals r "
                "JOIN customers a ON a.id = r.referrer_id JOIN customers b ON b.id = r.referee_id WHERE r.flagged IS NOT NULL ORDER BY r.created_at DESC LIMIT 200")
    return cur.fetchall()


def set_trial_days(cur, customer_id, days):
    cur.execute("UPDATE trials SET days = %s WHERE customer_id = %s", (days, customer_id))
