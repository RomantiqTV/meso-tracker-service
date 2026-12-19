"""What the server answers from memory so the database can sleep (Neon bills every hour it is awake, and it stays awake 5 minutes after any query).

Holds: the market price list, the browser tracker's one-per-licence slots, and usage counts waiting to be written. All of it is rebuilt from the database after a
restart, so it assumes ONE server process (as ratelimit.py already does)."""
import datetime
import logging
import threading
import time

from . import prices, repo, usage

log = logging.getLogger("memo")

SAVE_EVERY_S = 12 * 3600          # how old the stored price list may get while the server stays up
SAVE_HOURS = (0, 12)              # a push made from a list generated in these UTC hours is always stored (a freshly woken server does not know the stored copy's age)
AWAKE_S = 60                      # the database was used this recently = writing now costs nothing extra
LIVE_TTL_S = 30 * 60              # how long "this licence is paid up" is believed (the longest a manual revocation takes to reach a browser)
MAX_EVENTS = 5000


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


class PriceList:
    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        self.row = None               # the current list (repo.get_prices's shape)
        self.loaded = False           # True once the stored list has been read into it
        self.pending = False          # True while it holds pushes the database has not been given
        self.saved_at = None          # when the stored copy was written

    def _load(self, cur):
        stored = repo.get_prices(cur)
        self.loaded = True
        self.saved_at = (stored or {}).get("received_at")
        if stored is None:
            return
        if self.row is None or stored["generated_at"] > self.row["generated_at"]:
            self.row, self.pending = stored, False
        else:                                                        # pushes arrived before anything read the database: keep them, fill the gaps from the stored list
            self.row = self._make(self.row["generated_at"], prices.merge(stored, self.row["generated_at"], self.row["items"]))

    def _save(self, conn, cur):
        repo.put_prices(cur, self.row["generated_at"], self.row["items"])
        conn.commit()
        self.saved_at, self.pending = _utcnow(), False

    @staticmethod
    def _make(generated_at, items):
        return {"generated_at": generated_at, "item_count": len(items), "items": items}

    def get(self, connect):
        """-> the list, or None when nothing was ever pushed. Reads the database once per process."""
        with self.lock:
            if not self.loaded:
                with connect() as conn:
                    cur = conn.cursor()
                    self._load(cur)
                    if self.pending:                                  # the database is awake anyway
                        try:
                            self._save(conn, cur)
                        except Exception:                             # a failed save must not fail a price request: the next push tries again
                            log.exception("price list save failed")
            return self.row

    def push(self, connect, generated_at, items, db_idle_s):
        """A new push. Served at once; stored only when due or when the database is already awake. -> the merged items."""
        with self.lock:
            self.row = self._make(generated_at, prices.merge(self.row, generated_at, items))
            self.pending = True
            old = self.saved_at is not None and (_utcnow() - self.saved_at).total_seconds() >= SAVE_EVERY_S
            if old or generated_at.astimezone(datetime.timezone.utc).hour in SAVE_HOURS or db_idle_s < AWAKE_S:
                with connect() as conn:
                    cur = conn.cursor()
                    if not self.loaded:
                        self._load(cur)
                    self._save(conn, cur)
            return self.row["items"]


class WebSlots:
    """The browser tracker's "one tab per licence", kept in memory. The database still records who signed in; heartbeats no longer reach it."""

    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        self.slots = {}               # licence id -> {sid, seen, checked, until}

    def busy(self, lid, previous, stale_s):
        """Someone else is using this licence right now (the database's last_seen is old, so it cannot answer this)."""
        with self.lock:
            s = self.slots.get(lid)
            return bool(s and s["sid"] != previous and time.time() - s["seen"] < stale_s)

    def take(self, lid, sid):
        with self.lock:
            self.slots[lid] = {"sid": sid, "seen": time.time(), "checked": 0.0, "until": None}

    def drop(self, lid, sid):
        with self.lock:
            if (self.slots.get(lid) or {}).get("sid") == sid:
                del self.slots[lid]

    def holds(self, connect, lid, sid):
        """-> True if this session has the slot. Anything memory does not confirm is asked of the database (restart, or signed in elsewhere)."""
        with self.lock:
            s = self.slots.get(lid)
            if s and s["sid"] == sid:
                s["seen"] = time.time()
                return True
        with connect() as conn:
            ok = repo.touch_web_session(conn.cursor(), lid, sid)
            conn.commit()
        if ok:
            self.take(lid, sid)
        return ok

    def live(self, connect, lid):
        """Is the licence paid up (or its trial still running)? Believed for LIVE_TTL_S, never past the trial's end."""
        with self.lock:
            s = self.slots.get(lid)
            if s and time.time() - s["checked"] < LIVE_TTL_S and (s["until"] is None or _utcnow() < s["until"]):
                return True
        with connect() as conn:
            ok, until = repo.license_live_until(conn.cursor(), lid)
        if ok:
            self.remember(lid, until)
        return ok

    def remember(self, lid, until):
        with self.lock:
            s = self.slots.get(lid)
            if s:
                s["checked"], s["until"] = time.time(), until

    def forget_live(self):
        """Something about billing changed: check every licence again at its next heartbeat."""
        with self.lock:
            for s in self.slots.values():
                s["checked"] = 0.0

    def save(self, connect, stale_s):
        """Shutting down (a deploy): tell the database who is still here, so the next server does not give their slot away."""
        with self.lock:
            active = [(lid, s["sid"]) for lid, s in self.slots.items() if time.time() - s["seen"] < stale_s]
        if not active:
            return
        with connect() as conn:
            for lid, sid in active:
                repo.touch_web_session(conn.cursor(), lid, sid)
            conn.commit()


class UsageBuffer:
    """App opens and price-fetch sightings, written the next time the database is used for something else."""

    def __init__(self):
        self.lock = threading.Lock()
        self.flushing = threading.Lock()
        self.reset()

    def reset(self):
        self.events = []

    def _add(self, event):
        with self.lock:
            if len(self.events) < MAX_EVENTS:
                self.events.append(event)

    def note_open(self, pepper, ip):
        self._add(("open", (pepper, ip), _utcnow()))

    def note_customer(self, customer_id):
        self._add(("customer", (customer_id,), _utcnow()))

    def flush(self, connect):
        if not self.flushing.acquire(blocking=False):
            return
        try:
            while True:                                        # until empty: counts noted while we write go out too
                with self.lock:
                    events, self.events = self.events, []
                if not events:
                    break
                for kind, args, at in events:
                    try:
                        (usage.record_open if kind == "open" else usage.record_customer)(connect, *args, now=at)
                    except Exception:
                        log.exception("usage flush failed")
        finally:
            self.flushing.release()

    def flush_later(self, connect):
        if self.events:
            threading.Thread(target=self.flush, args=(connect,), daemon=True).start()


price_list = PriceList()
web_slots = WebSlots()
usage_buffer = UsageBuffer()


def reset():
    price_list.reset()
    web_slots.reset()
    usage_buffer.reset()
