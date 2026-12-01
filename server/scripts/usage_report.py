"""Daily usage from the usage tracking tables (app/usage.py, migrations/006_usage.sql). Prints counts only, never emails.

    python -m scripts.usage_report [days=14]          (from server/, with DATABASE_URL set)

Per UTC day: unique users (paid / trial), logins (separate runs of the app), users who logged in more than once, the most logins by one
user, app opens (every launch, logged in or not) and the distinct places they came from (hashed IPs). Then the versions of everyone seen
in the last 7 days. Tracking started with the 006 migration; days before it are empty."""
import os
import sys

import psycopg


def main(days=14):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        cur = conn.cursor()
        cur.execute("""
            WITH paid AS (SELECT DISTINCT customer_id FROM subscriptions WHERE status = 'active')
            SELECT u.day, count(*), count(*) FILTER (WHERE u.customer_id IN (SELECT customer_id FROM paid)),
                   sum(u.logins), count(*) FILTER (WHERE u.logins > 1), max(u.logins)
            FROM usage_daily u WHERE u.day > current_date - %s GROUP BY u.day""", (days,))
        users = {r[0]: r[1:] for r in cur.fetchall()}
        cur.execute("SELECT day, sum(opens), count(*) FROM app_opens_daily WHERE day > current_date - %s GROUP BY day", (days,))
        opens = {r[0]: r[1:] for r in cur.fetchall()}
        print(f"{'day (UTC)':<11} {'users':>5} {'paid':>4} {'trial':>5} {'logins':>6} {'2+ logins':>9} {'max':>3}   {'opens':>5} {'places':>6}")
        for day in sorted(set(users) | set(opens)):
            n, paid, logins, multi, mx = users.get(day, (0, 0, 0, 0, 0))
            o, places = opens.get(day, (0, 0))
            print(f"{day!s:<11} {n:>5} {paid:>4} {n - paid:>5} {logins or 0:>6} {multi:>9} {mx or 0:>3}   {o:>5} {places:>6}")
        cur.execute("SELECT coalesce(last_seen_version, '?'), count(*) FROM customers WHERE last_seen_at > now() - interval '7 days' "
                    "GROUP BY 1 ORDER BY 1 DESC")
        rows = cur.fetchall()
        print("\nversions, users seen in the last 7 days:", ", ".join(f"{v}: {n}" for v, n in rows) or "none yet")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 14)
