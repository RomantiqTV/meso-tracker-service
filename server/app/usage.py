"""Usage tracking: unique users per day, how many separate runs (logins) each started, the version they run, and total app opens.

What the server can see (the app is unchanged):
  - every launch calls GET /v1/version (no login)                -> record_open: app opens per day, grouped by a hashed IP
  - a licence check (/v1/activate, /v1/status) carries app_version -> record_customer(..., app_version)
  - the price list is fetched at launch and then hourly, with the session token -> record_customer(...)
A customer seen again after more than GAP_S of silence has started a new run of the app: that is one "login". The hourly price refresh keeps a
running app inside the gap, so a long session is one login, not one per hour.

Everything here is best-effort and runs after the response has been sent (FastAPI background task, own connection): it never slows down
or breaks a login, and any error is only logged."""
import datetime
import hashlib
import hmac
import logging

log = logging.getLogger("meso.usage")

GAP_S = 75 * 60


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _day(now):
    return now.astimezone(datetime.timezone.utc).date()


def new_run(prev_seen, now):
    return prev_seen is None or (now - prev_seen).total_seconds() > GAP_S


def ip_hash(pepper, ip):
    return hmac.new(pepper.encode(), ("ip:" + (ip or "")).encode(), hashlib.sha256).hexdigest()[:16]


def record_customer(connect, customer_id, app_version=None, now=None):
    try:
        now = now or _now()
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT last_seen_at FROM customers WHERE id = %s FOR UPDATE", (customer_id,))
            row = cur.fetchone()
            if not row:
                return
            login = 1 if new_run(row["last_seen_at"], now) else 0
            ver = (app_version or "").strip()[:20] or None
            cur.execute("UPDATE customers SET last_seen_at = %s, last_seen_version = COALESCE(%s, last_seen_version) WHERE id = %s",
                        (now, ver, customer_id))
            cur.execute("INSERT INTO usage_daily (day, customer_id, logins, checks, app_version, first_at, last_at) VALUES (%s, %s, %s, 1, %s, %s, %s) "
                        "ON CONFLICT (day, customer_id) DO UPDATE SET logins = usage_daily.logins + EXCLUDED.logins, checks = usage_daily.checks + 1, "
                        "app_version = COALESCE(EXCLUDED.app_version, usage_daily.app_version), last_at = EXCLUDED.last_at",
                        (_day(now), customer_id, login, ver, now, now))
            conn.commit()
    except Exception:
        log.exception("usage: record_customer failed")


def record_open(connect, pepper, ip, now=None):
    try:
        now = now or _now()
        with connect() as conn:
            conn.cursor().execute("INSERT INTO app_opens_daily (day, ip_hash, opens) VALUES (%s, %s, 1) "
                                  "ON CONFLICT (day, ip_hash) DO UPDATE SET opens = app_opens_daily.opens + 1", (_day(now), ip_hash(pepper, ip)))
            conn.commit()
    except Exception:
        log.exception("usage: record_open failed")
