"""Crash reports: the app's native crash dump (faulthandler: version, Windows, numpy, and the stack of every thread at the moment the process died) sent on the next start.

Stored in the same SEPARATE database as the opt-in contributions (env CONTRIB_DATABASE_URL, contrib.get_store()), table crash_reports, so nothing touches the licence database;
with the variable unset the route answers 503 and the app simply keeps the file for its next start. The uploader is stored only as the same keyed hash of the licence id the
contributions use (/v1/contrib/delete removes these too). The text is cleaned here as well as in the app: printable characters only, Windows user-folder names removed, size capped.
"""
import hashlib
import os
import re

MAX_REPORTS = 5                 # per request
MAX_TEXT = 64_000               # one dump: a few KB normally (every thread's stack)
MIN_TEXT = 20
PER_DAY = 20                    # reports one uploader may store in 24 h: a crash loop must not fill the free database
MAX_TOTAL_BYTES = 40 * 1024 * 1024
_USER_DIR = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+)[^\\/\s\"']+")


def clean_text(text):
    """Printable characters (and newlines / tabs) only, the Windows account name replaced, capped. -> str."""
    if not isinstance(text, str):
        return ""
    t = "".join(c for c in text if c.isprintable() or c in "\n\t")
    t = _USER_DIR.sub(lambda m: m.group(1) + "<user>", t)
    return t[:MAX_TEXT]


def validate(report):
    """report: {"name": str, "text": str, "app_version": str}. -> (app_version, text, sha256) or raises ValueError(reason)."""
    if not isinstance(report, dict):
        raise ValueError("not an object")
    text = clean_text(report.get("text"))
    if len(text) < MIN_TEXT:
        raise ValueError("too short")
    if "Meso Tracker" not in text.splitlines()[0]:
        raise ValueError("not a Meso Tracker crash file")
    ver = report.get("app_version")
    ver = "".join(c for c in ver if c.isprintable())[:20] if isinstance(ver, str) else ""
    return ver, text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def accept(store, who, reports):
    """-> {"accepted", "duplicates", "rejected", "full"}. `store` needs usage_crashes(who) -> (rows in 24 h, total bytes) and insert_crashes(who, rows) -> newly stored."""
    day, total = store.usage_crashes(who)
    room = max(0, PER_DAY - day)
    good, rejected = [], 0
    for rep in (reports or [])[:MAX_REPORTS]:
        try:
            good.append(validate(rep))
        except ValueError:
            rejected += 1
    full = total >= MAX_TOTAL_BYTES or room <= 0
    stored = 0
    if good and not full:
        stored = store.insert_crashes(who, good[:room])
    return {"accepted": stored, "duplicates": (len(good[:room]) - stored) if not full else 0, "rejected": rejected + max(0, len(reports or []) - MAX_REPORTS), "full": bool(full)}


SCHEMA = """
CREATE TABLE IF NOT EXISTS crash_reports (
    id          BIGSERIAL PRIMARY KEY,
    sha256      TEXT UNIQUE NOT NULL,
    contributor TEXT NOT NULL,
    app_version TEXT NOT NULL,
    text        TEXT NOT NULL,
    size        INTEGER NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS crash_reports_contributor ON crash_reports (contributor, created_at);
"""


class CrashStore:
    """Postgres access (same DSN as contrib.Store). One short connection per call."""

    def __init__(self, dsn):
        self.dsn = dsn
        self._ready = False

    def _connect(self):
        import psycopg
        conn = psycopg.connect(self.dsn, autocommit=False)
        if not self._ready:
            with conn.cursor() as cur:
                cur.execute(SCHEMA)
            conn.commit()
            self._ready = True
        return conn

    def usage_crashes(self, who):
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM crash_reports WHERE contributor = %s AND created_at > now() - interval '1 day'", (who,))
            day = cur.fetchone()[0]
            cur.execute("SELECT COALESCE(sum(size), 0) FROM crash_reports")
            return int(day), int(cur.fetchone()[0])

    def insert_crashes(self, who, rows):
        n = 0
        with self._connect() as conn, conn.cursor() as cur:
            for ver, text, sha in rows:
                cur.execute("INSERT INTO crash_reports (sha256, contributor, app_version, text, size) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (sha256) DO NOTHING",
                            (sha, who, ver, text, len(text)))
                n += cur.rowcount
            conn.commit()
        return n

    def delete_crashes(self, who):
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM crash_reports WHERE contributor = %s", (who,))
            n = cur.rowcount
            conn.commit()
        return n


_store = None


def get_store():
    """-> the CrashStore, or None when CONTRIB_DATABASE_URL is not set (feature off; the same variable, hence the same database, as contrib.get_store())."""
    global _store
    dsn = os.environ.get("CONTRIB_DATABASE_URL", "")
    if not dsn:
        return None
    if _store is None or _store.dsn != dsn:
        _store = CrashStore(dsn)
    return _store
