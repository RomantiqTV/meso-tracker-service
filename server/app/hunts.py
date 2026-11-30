"""The Hunting Board: live grind sessions on the Meso Tracker Discord.

Customers who switch on "Share my live hunt" (Settings > Hunting Board in the app) send a heartbeat about once a minute while they farm.
Each live hunt is a card in #current-grinds: a drawn parchment-scroll image (hunt_art.py: region emblem, mood line, pace seal, stat tiles,
EXP bar, pace chart, rank) plus the same facts as text, in a Components V2 message, showing ONLY the numbers the customer chose to share.
A drawn notice board pinned at the top lists everyone in the field. When the hunt ends (the app says so, a new session starts, or no heartbeat for STALE_S) the card is taken down
and, if the customer asked for it, a "Hunt complete" recap with badges is posted to #hunt-log.

Rules: optional and best-effort. Nothing here can affect a licence, a login or billing: requests only validate and store, and every Discord
call runs on one background worker (which also keeps the channel inside Discord's rate limits). Names are the customer's Discord name
(when linked and chosen) or a stable codename; every string from the app is cleaned and length-limited, and no message can mention anyone."""
import hashlib
import io
import json
import logging
import queue
import re
import threading
import time

from . import discord_link

log = logging.getLogger("meso.hunts")

STALE_S = 6 * 60                  # no heartbeat for this long = the hunt is over (PC off, app closed without saying so)
SWEEP_EVERY_S = 60
BOARD_EVERY_S = 60
MAX_BOARD_ROWS = 15
COLORS = {"rising": 0xF08A1D, "steady": 0xFFC93C, "falling": 0x5FBBF8, "paused": 0x7A5A3C, "recap": 0x4CB944}
NO_MENTIONS = {"parse": []}

# ---------------------------------------------------------------------------------------------------------------------- input
NUM_FIELDS = {                     # field -> (min, max)
    "duration_s": (0, 3 * 86400), "exp_per_hour": (0, 1e10), "exp_total": (0, 1e12), "level_pct": (0, 100), "pct_per_hour": (0, 10000),
    "eta_h": (0, 9999), "kills": (0, 1e8), "kills_per_hour": (0, 1e7), "mesos_per_hour": (0, 1e10), "mesos_total": (0, 1e12),
    "items_per_hour": (0, 1e8), "items_total": (0, 1e9), "net_per_hour": (-1e10, 1e10), "net_total": (-1e12, 1e12), "level_ups": (0, 200),
}
_CLEAN = re.compile(r"[^\w '.,:&()!?\-]")


def clean_text(s, n=60):
    s = _CLEAN.sub("", str(s or "")).replace("_", " ")
    return re.sub(r"\s+", " ", s).strip()[:n]


def clean_payload(data):
    """Keeps only known fields, in range, with cleaned text. Unknown fields are dropped silently (an older/newer app never breaks the board)."""
    out = {}
    if not isinstance(data, dict):
        return out
    for k, (lo, hi) in NUM_FIELDS.items():
        v = data.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            continue
        out[k] = max(lo, min(hi, float(v)))
    if data.get("map"):
        m = clean_text(data["map"])
        if m:
            out["map"] = m
    mons = [clean_text(x, 40) for x in (data.get("monsters") or [])[:3] if isinstance(x, str)]
    if any(mons):
        out["monsters"] = [m for m in mons if m]
    maps = [clean_text(x) for x in (data.get("maps") or [])[:12] if isinstance(x, str)]
    if any(maps):
        out["maps"] = [m for m in maps if m]
    bf = data.get("best_find")
    if isinstance(bf, dict) and bf.get("name"):
        name = clean_text(bf["name"])
        qty = bf.get("qty")
        if name:
            out["best_find"] = {"name": name, "qty": int(max(1, min(1e6, qty))) if isinstance(qty, (int, float)) and not isinstance(qty, bool) else 1}
    return out


# ---------------------------------------------------------------------------------------------------------------------- theme
ADJ = ["Swift", "Silent", "Lucky", "Grumpy", "Sleepy", "Golden", "Shadow", "Mossy", "Frosty", "Rusty", "Brave", "Sneaky", "Mighty", "Jolly",
       "Wandering", "Stormy"]
MON = ["Snail", "Slime", "Stump", "Pig", "Mushroom", "Octopus", "Stirge", "Boar", "Golem", "Ligator", "Wraith", "Fairy", "Drake", "Yeti",
       "Ratz", "Jr. Necki"]


def codename(customer_id):
    """A stable, friendly alias for hunters who stay anonymous: the same customer always gets the same one."""
    h = hashlib.sha256(("hunter:" + str(customer_id)).encode()).digest()
    return f"{ADJ[h[0] % len(ADJ)]} {MON[h[1] % len(MON)]}"


REGIONS = [  # first match wins: keyword in the map name -> (emblem, region shown on the card or None)
    (("ant tunnel", "sleepywood", "cave", "dungeon"), "🐜", "Sleepywood"), (("swamp", "ligator", "necki"), "🐊", None),
    (("burnt", "perion", "rocky", "excavation"), "🔥", "Perion"), (("mushroom", "henesys", "hunting ground"), "🍄", "Henesys"),
    (("ellinia", "forest", "tree"), "🌳", "Ellinia"), (("kerning", "subway", "line 1", "construction"), "🚇", "Kerning City"),
    (("orbis", "cloud", "garden"), "☁️", "Orbis"), (("el nath", "snow", "ice", "frozen", "chief"), "❄️", "El Nath"),
    (("ludi", "toy", "clock", "eos", "helios"), "🧸", "Ludibrium"), (("beach", "florina", "lith", "harbor", "port"), "🏖️", None),
    (("golem", "temple", "ruins"), "🗿", None), (("wild boar", "boar"), "🐗", None),
]


def _region_row(map_name):
    m = (map_name or "").lower()
    return next(((e, r) for keys, e, r in REGIONS if any(k in m for k in keys)), ("🗺️", None))


def emblem(map_name):
    return _region_row(map_name)[0]


def region(map_name):
    return _region_row(map_name)[1]


STAGES = [  # (minimum hours, lines) - one line per stage, picked from the session key so it doesn't flicker
    (0.0, ["Just left town, potions stacked.", "Fresh boots, full pots.", "Sharpening the blade on the first spawn."]),
    (0.25, ["Finding the rhythm.", "Warming up the spawn route.", "The first loot is rolling in."]),
    (1.0, ["Deep in the grind.", "The spawn timer fears them.", "Has the route memorised now."]),
    (2.0, ["Locked in. Do not disturb.", "Has stopped blinking.", "Running on potions and willpower."]),
    (4.0, ["Legend status. Someone bring them water.", "Has become one with the map.", "Ballads will be written about this hunt."]),
]
RANKS = [(0.0, "Rookie Hunter"), (0.5, "Seasoned Hunter"), (2.0, "Veteran Hunter"), (4.0, "Legendary Hunter")]
PACE = {"rising": "🔥 Heating up", "steady": "⚖️ Steady pace", "falling": "🧊 Cooling off", "paused": "⏸️ Taking a breather"}
BADGE_EMOJI = {"Marathon": "🏃", "Level up": "⭐", "Explorer": "🧭", "Finished strong": "🔥", "Spawn sweeper": "💀"}


def _pick(key, options):
    return options[int(hashlib.sha256(str(key).encode()).hexdigest(), 16) % len(options)]


def mood(session_key, hours, monsters=None):
    lines = [l for h, l in STAGES if hours >= h][-1]
    line = _pick(session_key + str(len([1 for h, _ in STAGES if hours >= h])), lines)
    if monsters and hours >= 0.25:
        line += f" The {monsters[0]}s are getting nervous."
    return line


def rank(hours):
    return [r for h, r in RANKS if hours >= h][-1]


def fmt_num(x):
    x = float(x)
    a = abs(x)
    if a >= 1e9:
        return f"{x / 1e9:.2f}B"
    if a >= 1e6:
        return f"{x / 1e6:.2f}M"
    if a >= 1e4:
        return f"{x / 1e3:.1f}k"
    return f"{x:,.0f}"


def fmt_dur(seconds):
    m = int(seconds // 60)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def pace(prev, now_t, total, duration_s):
    """Recent pace vs the hunt's average -> (momentum, sample to keep). total = the best running total shared (EXP, else mesos, else kills).
    Uses ACTIVE time (duration_s), so a pause neither heats nor cools the hunt. momentum None = keep the previous one."""
    if total is None or not duration_s:
        return None, prev
    cur = {"t": now_t, "total": total, "d": duration_s}
    if not prev or duration_s <= prev.get("d", 0) or total < prev.get("total", 0):
        return None, cur                                  # first sample, or the totals went backwards (a reset)
    if duration_s - prev["d"] < 45:
        return None, prev                                 # too close to the last sample to say anything: keep it
    if duration_s < 300:
        return None, cur
    avg = total / duration_s
    if avg <= 0:
        return "steady", cur
    r = ((total - prev["total"]) / (duration_s - prev["d"])) / avg
    return ("rising" if r > 1.25 else "falling" if r < 0.75 else "steady"), cur


SPARK_MAX = 90


def spark_add(spark, p):
    """The pace chart's history: one [active seconds, EXP/h (else mesos/h)] point per minute of hunting, thinned to SPARK_MAX points."""
    series = "exp_per_hour" if "exp_per_hour" in p else "mesos_per_hour" if "mesos_per_hour" in p else None
    d = p.get("duration_s")
    sp = list(spark or [])
    if not series or d is None or d < 120:
        return sp
    if sp and d < sp[-1][0]:
        sp = []                                            # time went backwards: a different session's history
    if not sp or d - sp[-1][0] >= 50:
        sp.append([round(d), round(p[series], 1)])
    if len(sp) > SPARK_MAX:
        sp = sp[:-1][::2] + [sp[-1]]
    return sp


def badges(p, momentum):
    b = []
    d = p.get("duration_s") or 0
    if d >= 3 * 3600:
        b.append("Marathon")
    if (p.get("level_ups") or 0) >= 1:
        b.append("Level up" + (f" ×{int(p['level_ups'])}" if p["level_ups"] > 1 else ""))
    if len(p.get("maps") or []) >= 3:
        b.append("Explorer")
    if momentum == "rising":
        b.append("Finished strong")
    if d >= 3600 and (p.get("kills") or 0) >= 1000:
        b.append("Spawn sweeper")
    return b


def _badge_label(b):
    return next((e for k, e in BADGE_EMOJI.items() if b.startswith(k)), "🏅") + " " + b


_MD = re.compile(r"([\\*_`~|>#\[\]()<@:-])")


def md(s):
    """Discord markdown escaped (names come from Discord; nothing in them may format or link)."""
    return _MD.sub(r"\\\1", str(s or ""))


def _stats_line(p, live=True):
    bits = []
    if live:
        if "exp_per_hour" in p:
            bits.append(f"⚔️ {fmt_num(p['exp_per_hour'])} EXP/h")
        if "mesos_per_hour" in p:
            bits.append(f"💰 {fmt_num(p['mesos_per_hour'])} mesos/h")
        if "kills" in p:
            bits.append(f"💀 {fmt_num(p['kills'])} kills")
        if "eta_h" in p:
            bits.append("⏳ next level in " + ("99h+" if p["eta_h"] >= 99 else fmt_dur(p["eta_h"] * 3600)))
        if "level_pct" in p:
            bits.append(f"📈 {p['level_pct']:.1f}% of this level")
        if "items_per_hour" in p:
            bits.append(f"🎒 {fmt_num(p['items_per_hour'])} items/h")
        if "net_per_hour" in p:
            bits.append(f"🧪 {fmt_num(p['net_per_hour'])} net/h")
    else:
        if "exp_total" in p:
            bits.append(f"⚔️ {fmt_num(p['exp_total'])} EXP")
        if p.get("level_ups"):
            bits.append(f"⭐ +{int(p['level_ups'])} level{'s' if p['level_ups'] > 1 else ''}")
        if "mesos_total" in p:
            bits.append(f"💰 {fmt_num(p['mesos_total'])} mesos")
        if "kills" in p:
            bits.append(f"💀 {fmt_num(p['kills'])} kills")
        if "items_total" in p:
            bits.append(f"🎒 {fmt_num(p['items_total'])} items")
        if "net_total" in p:
            bits.append(f"🧪 {fmt_num(p['net_total'])} net")
    if "best_find" in p:
        bits.append(f"💎 {md(p['best_find']['name'])} ×{p['best_find']['qty']}")
    return " · ".join(bits)


def live_text(p, who, started_ts, state, hours):
    """The text under the live card's image (searchable, screen-reader friendly, and the whole card if the image ever fails)."""
    where = p.get("map")
    head = f"{emblem(where)} **{md(who)}** is hunting in **{md(where)}**" if where else f"🗺️ **{md(who)}** is out hunting"
    if "duration_s" in p:
        head += f" · since <t:{int(started_ts)}:t> ({fmt_dur(p['duration_s'])})"
    lines = [head]
    st = _stats_line(p)
    if st:
        lines.append(st)
    lines.append(f"-# {PACE[state]} · {rank(hours)} · Meso Tracker Hunting Board, updates every minute")
    return "\n".join(lines)


def recap_text(p, who, reason, ended_ts, momentum):
    where = p.get("map")
    head = f"🏁 **{md(who)}** returned from **{md(where)}**" if where else f"🏁 **{md(who)}** is back from the wilds"
    if "duration_s" in p:
        head += f" after **{fmt_dur(p['duration_s'])}**"
    head += f" · <t:{int(ended_ts)}:t>"
    lines = [head]
    st = _stats_line(p, live=False)
    if st:
        lines.append(st)
    bs = badges(p, momentum)
    if bs:
        lines.append("  ".join(f"`{_badge_label(b)}`" for b in bs))
    if reason == "lost":
        lines.append("-# 📡 The signal faded, so these are the last numbers we heard.")
    return "\n".join(lines)


def board_text(hunters):
    if not hunters:
        return ("📜 **The board is quiet.** Nobody is out hunting right now.\n"
                "-# Put your hunt up here: in Meso Tracker open Settings → Hunting Board and switch on Share my live hunt. You choose exactly what's shown.")
    n = len(hunters)
    rows = [f"📜 **{n} hunter{'s' if n != 1 else ''} in the field right now**"]
    for h in hunters[:MAX_BOARD_ROWS]:
        bits = [f"{emblem(h.get('map'))} **{md(h['who'])}**", md(h.get("map") or "somewhere in Maple World")]
        if h.get("exp_per_hour") is not None:
            bits.append(f"{fmt_num(h['exp_per_hour'])} EXP/h")
        bits.append(("⏸️ " if h.get("paused") else ({"rising": "🔥 ", "falling": "🧊 "}.get(h.get("momentum"), ""))) + f"since <t:{int(h['started_ts'])}:t>")
        rows.append(" · ".join(bits))
    if n > MAX_BOARD_ROWS:
        rows.append(f"*…and {n - MAX_BOARD_ROWS} more out there.*")
    rows.append("-# Live from Meso Tracker · switch it on in Settings → Hunting Board")
    return "\n".join(rows)


IMAGE = "card.png"
V2 = 1 << 15                                   # IS_COMPONENTS_V2


def v2_message(text_md, accent, has_image):
    """A Components V2 message: a container in the pace colour holding the drawn card (when there is one) and the text."""
    comps = []
    if has_image:
        comps.append({"type": 12, "items": [{"media": {"url": "attachment://" + IMAGE}}]})
    comps.append({"type": 10, "content": text_md[:3800]})
    return {"flags": V2, "components": [{"type": 17, "accent_color": accent, "components": comps}],
            "attachments": [{"id": 0, "filename": IMAGE}] if has_image else [], "allowed_mentions": NO_MENTIONS}


def _draw(fn, *a):
    """The image, or None when drawing fails (the message then goes out text-only: the board never stops because of the art)."""
    try:
        from . import hunt_art
        return getattr(hunt_art, fn)(*a)
    except Exception:
        log.exception("hunting board: drawing %s failed", fn)
        return None


# ---------------------------------------------------------------------------------------------------------------------- switch + identity
def enabled(s):
    return bool(s.discord_bot_token and s.discord_guild_id and s.discord_hunt_channel_id)


def identity(s, cur, customer_id, show_as):
    """-> (name, avatar url or None). Discord name and avatar only when the customer chose "My Discord name" AND has linked Discord;
    otherwise their codename and no avatar (the card then shows the region emblem)."""
    if show_as == "discord":
        l = discord_link.get_link(cur, customer_id)
        if l:
            return l["discord_username"], avatar_url(s, l["discord_user_id"])
    return codename(customer_id), None


AVATAR_TTL_S = 3 * 3600
_avatar_urls = {}                      # discord user id -> (url or None, fetched at)
_avatar_imgs = {}                      # url -> PIL image (bounded)


def avatar_url(s, user_id):
    """The user's current custom avatar (128 px PNG on Discord's CDN), or None when they have none or Discord can't be asked. Cached a few
    hours, so a changed avatar shows up the same afternoon."""
    hit = _avatar_urls.get(user_id)
    if hit and time.time() - hit[1] < AVATAR_TTL_S:
        return hit[0]
    url = None
    try:
        u = discord_link._req("GET", f"/users/{user_id}", bot=s.discord_bot_token)
        if u and u.get("avatar"):
            url = f"https://cdn.discordapp.com/avatars/{user_id}/{u['avatar']}.png?size=128"
    except Exception:
        log.warning("hunting board: could not look up a Discord avatar")
        url = hit[0] if hit else None                          # keep the last known one through a hiccup
    _avatar_urls[user_id] = (url, time.time())
    return url


def avatar_image(url):
    """-> a PIL image of the avatar, or None (no avatar, not a Discord CDN address, download failed). Downloads are cached by URL; a new
    avatar has a new URL, so nothing stale is ever drawn."""
    if not url or not url.startswith("https://cdn.discordapp.com/avatars/"):
        return None
    if url in _avatar_imgs:
        return _avatar_imgs[url]
    img = None
    try:
        import requests
        from PIL import Image
        r = requests.get(url, timeout=8, headers={"User-Agent": "DiscordBot (https://mesotracker.pro, 1.0)"})
        if r.status_code == 200 and len(r.content) < 2_000_000:
            im = Image.open(io.BytesIO(r.content))
            im.load()
            img = im.convert("RGBA")
    except Exception:
        log.warning("hunting board: could not download a Discord avatar")
        return None                                          # not cached: try again next time
    if len(_avatar_imgs) > 300:
        _avatar_imgs.clear()
    _avatar_imgs[url] = img
    return img


# ---------------------------------------------------------------------------------------------------------------------- DB
def _get(cur, customer_id):
    cur.execute("SELECT * FROM live_hunts WHERE customer_id = %s", (customer_id,))
    return cur.fetchone()


def beat(s, conn, customer_id, session_key, paused, show_as, want_recap, data, now=None):
    """Stores a heartbeat. -> list of jobs for the worker (drawn and sent later, off the request)."""
    from psycopg.types.json import Jsonb
    now = now or time.time()
    p = clean_payload(data)
    key = clean_text(session_key, 64) or "s"
    show_as = "discord" if show_as == "discord" else "anon"
    cur = conn.cursor()
    row = _get(cur, customer_id)
    jobs = []
    if row and row["session_key"] != key:                       # a new session: the previous hunt is over
        jobs.append(_retire_job(s, cur, row, "new"))
        cur.execute("DELETE FROM live_hunts WHERE customer_id = %s", (customer_id,))
        row = None
    total = next((p[k] for k in ("exp_total", "mesos_total", "kills") if k in p), None)
    if row is None:
        started = now - (p.get("duration_s") or 0)
        sample = {"t": now, "total": total, "d": p.get("duration_s") or 0} if total is not None else None
        cur.execute("INSERT INTO live_hunts (customer_id, session_key, started_at, payload, show_as, recap, paused, momentum, sample, spark) "
                    "VALUES (%s, %s, to_timestamp(%s), %s, %s, %s, %s, %s, %s, %s)",
                    (customer_id, key, started, Jsonb(p), show_as, bool(want_recap), bool(paused), "steady", Jsonb(sample) if sample else None,
                     Jsonb(spark_add([], p))))
    else:
        m, sample = pace(row.get("sample"), now, total, p.get("duration_s"))
        cur.execute("UPDATE live_hunts SET last_beat_at = now(), payload = %s, show_as = %s, recap = %s, paused = %s, momentum = %s, sample = %s, spark = %s "
                    "WHERE customer_id = %s",
                    (Jsonb(p), show_as, bool(want_recap), bool(paused), m or row["momentum"], Jsonb(sample) if sample else None,
                     Jsonb(spark_add(row.get("spark"), p)), customer_id))
    conn.commit()
    jobs.append({"kind": "render", "cid": str(customer_id)})
    return jobs


def end(s, conn, customer_id, session_key, data, want_recap):
    """The app says the hunt is over (stopped sharing, reset, closed). A final payload replaces the stored one. -> jobs."""
    cur = conn.cursor()
    row = _get(cur, customer_id)
    if not row or (session_key and row["session_key"] != clean_text(session_key, 64)):
        return []
    p = clean_payload(data) if data else None
    if p:
        row = dict(row, payload=p)
    if want_recap is not None:
        row = dict(row, recap=bool(want_recap))
    job = _retire_job(s, cur, row, "ended")
    cur.execute("DELETE FROM live_hunts WHERE customer_id = %s", (customer_id,))
    conn.commit()
    return [job]


def _retire_job(s, cur, row, reason):
    """Everything needed to take the card down and post the recap, captured now (the row is deleted right after; the worker draws later)."""
    rc = None
    if row["recap"] and row["payload"]:
        who, avatar = identity(s, cur, row["customer_id"], row["show_as"])
        rc = {"p": row["payload"], "who": who, "avatar": avatar, "momentum": row["momentum"], "reason": reason, "ended": time.time(),
              "spark": [v for _, v in (row.get("spark") or [])]}
    return {"kind": "retire", "message_id": row.get("message_id"), "recap": rc}


def stale(s, conn):
    """Hunts with no heartbeat for STALE_S. -> jobs."""
    cur = conn.cursor()
    cur.execute("SELECT * FROM live_hunts WHERE last_beat_at < now() - make_interval(secs => %s)", (STALE_S,))
    jobs = []
    for row in cur.fetchall():
        jobs.append(_retire_job(s, cur, row, "lost"))
        cur.execute("DELETE FROM live_hunts WHERE customer_id = %s", (row["customer_id"],))
    conn.commit()
    return jobs


# ---------------------------------------------------------------------------------------------------------------------- Discord HTTP with an image
def bot_request(s, method, path, json_body=None, png=None):
    """Like discord_link._req for the bot, plus an optional PNG sent as files[0] (multipart, payload_json)."""
    if png is None:
        return discord_link._req(method, path, bot=s.discord_bot_token, json_body=json_body)
    import requests
    headers = {"User-Agent": "DiscordBot (https://mesotracker.pro, 1.0)", "Authorization": "Bot " + s.discord_bot_token, **discord_link.proxy_headers()}
    for _ in range(3):
        r = requests.request(method, discord_link.api_base() + path, headers=headers, timeout=20,
                             data={"payload_json": json.dumps(json_body)}, files={"files[0]": (IMAGE, png, "image/png")})
        if r.status_code == 429:
            wait, kind = discord_link.rate_limit(r, method, path)
            if kind == "cloudflare" or wait > discord_link.MAX_INLINE_WAIT_S:
                raise discord_link.DiscordError(429, f"rate limited ({kind}) for {wait:.0f}s", retry_after=wait)
            time.sleep(wait + 0.1)
            continue
        if r.status_code >= 400:
            raise discord_link.DiscordError(r.status_code, r.text)
        return r.json() if r.content else None
    raise discord_link.DiscordError(429, "rate limited")


# ---------------------------------------------------------------------------------------------------------------------- worker
class Worker:
    """One thread does every Discord call for the board, in order (and draws the images). render jobs for the same customer are merged;
    the board is redrawn after changes, at most every BOARD_EVERY_S (immediately when a hunt starts or ends)."""

    def __init__(self, s, connect, req=None):
        self.s, self.connect = s, connect
        self.req = req or (lambda m, p, json_body=None, png=None: bot_request(s, m, p, json_body, png))
        self.q = queue.Queue()
        self.pending = set()
        self.lock = threading.Lock()
        self.thread = None
        self.board_dirty_at = 0.0
        self.board_done_at = 0.0
        self.last_sweep = 0.0
        self.blocked_until = 0.0                       # Discord said "wait": every call waits until then (blocked calls only extend a block)

    def submit(self, jobs):
        with self.lock:
            for j in jobs:
                if j["kind"] == "render":
                    if j["cid"] in self.pending:
                        continue
                    self.pending.add(j["cid"])
                self.q.put(j)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()

    def _run(self):
        while True:
            try:
                j = self.q.get(timeout=BOARD_EVERY_S + 5)
            except queue.Empty:
                if self.board_dirty_at > self.board_done_at:
                    self._safe(self._board)
                    continue
                return
            if j["kind"] == "render":
                with self.lock:
                    self.pending.discard(j["cid"])
                self._safe(self._render, j["cid"])
            elif j["kind"] == "retire":
                self._safe(self._retire, j)
                self.board_dirty_at = time.time()
                self.board_done_at = 0.0                      # a hunt ended: refresh the board now
            if self.board_dirty_at > self.board_done_at and (time.time() - self.board_done_at >= BOARD_EVERY_S or self.board_done_at == 0.0):
                self._safe(self._board)

    def _safe(self, fn, *a):
        wait = self.blocked_until - time.time()
        if wait > 0:
            time.sleep(min(wait, 600))
        try:
            fn(*a)
        except discord_link.DiscordError as e:
            if e.status == 429 and e.retry_after:
                self.blocked_until = time.time() + min(e.retry_after, 3600)
                log.warning("hunting board: Discord asked us to wait %.0fs; pausing all board updates until then", e.retry_after)
            else:
                log.exception("hunting board: %s failed", getattr(fn, "__name__", fn))
        except Exception:
            log.exception("hunting board: %s failed", getattr(fn, "__name__", fn))

    def _channel(self):
        return self.s.discord_hunt_channel_id

    def _send(self, method, path, text_md, accent, png):
        return self.req(method, path, json_body=v2_message(text_md, accent, png is not None), png=png)

    def _render(self, cid):
        with self.connect() as conn:
            cur = conn.cursor()
            row = _get(cur, cid)
            if not row:
                return
            who, avatar = identity(self.s, cur, cid, row["show_as"])
            p = row["payload"]
            started = row["started_at"].timestamp()
            hours = (p.get("duration_s") or max(0, time.time() - started)) / 3600
            state = "paused" if row["paused"] else (row["momentum"] or "steady")
            spark = [v for _, v in (row.get("spark") or [])]
            png = _draw("render_live", p, who, rank(hours), emblem(p.get("map")), region(p.get("map")),
                        mood(row["session_key"], hours, p.get("monsters")), state, spark, avatar_image(avatar))
            txt = live_text(p, who, started, state, hours)
            mid = row.get("message_id")
            new_card = False
            if mid:
                try:
                    self._send("PATCH", f"/channels/{self._channel()}/messages/{mid}", txt, COLORS[state], png)
                except discord_link.DiscordError as e:
                    if e.status != 404:
                        raise
                    mid = None                                 # someone deleted the card: post it again
            if not mid:
                cur.execute("SELECT message_id FROM hunt_board WHERE id = 1")
                b = cur.fetchone()
                if not (b and b["message_id"]):
                    self._board()                              # the board goes up first, so it stays above every card
                mid = self._send("POST", f"/channels/{self._channel()}/messages", txt, COLORS[state], png)["id"]
                new_card = True
            cur.execute("UPDATE live_hunts SET message_id = %s, rendered_at = now() WHERE customer_id = %s", (mid, cid))
            conn.commit()
        self.board_dirty_at = time.time()
        if new_card:
            self.board_done_at = 0.0                           # a hunt started: refresh the board now

    def _retire(self, j):
        if j.get("message_id"):
            try:
                self.req("DELETE", f"/channels/{self._channel()}/messages/{j['message_id']}")
            except discord_link.DiscordError as e:
                if e.status != 404:
                    raise
        rc = j.get("recap")
        if rc and self.s.discord_huntlog_channel_id:
            p = rc["p"]
            hours = (p.get("duration_s") or 0) / 3600
            png = _draw("render_recap", p, rc["who"], rank(hours), emblem(p.get("map")), badges(p, rc["momentum"]), rc["spark"],
                        avatar_image(rc.get("avatar")))
            self._send("POST", f"/channels/{self.s.discord_huntlog_channel_id}/messages",
                       recap_text(p, rc["who"], rc["reason"], rc["ended"], rc["momentum"]), COLORS["recap"], png)

    def _board(self):
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM live_hunts ORDER BY started_at ASC")
            rows = cur.fetchall()
            hunters, art = [], []
            now = time.time()
            for r in rows:
                who, avatar = identity(self.s, cur, r["customer_id"], r["show_as"])
                p = r["payload"]
                started = r["started_at"].timestamp()
                state = "paused" if r["paused"] else (r["momentum"] or "steady")
                hours = (p.get("duration_s") or max(0, now - started)) / 3600
                hunters.append({"who": who, "map": p.get("map"), "exp_per_hour": p.get("exp_per_hour"), "started_ts": started,
                                "paused": r["paused"], "momentum": r["momentum"]})
                art.append({"who": who, "map": p.get("map") or "", "emblem": emblem(p.get("map")), "avatar": avatar_image(avatar),
                            "rate": fmt_num(p["exp_per_hour"]) if "exp_per_hour" in p else None,
                            "dur": fmt_dur(p["duration_s"]) if "duration_s" in p else None, "pace": state, "rank": rank(hours).split()[0]})
            png = _draw("render_board", art)
            txt = board_text(hunters)
            accent = COLORS["rising"] if hunters else COLORS["steady"]
            cur.execute("SELECT message_id FROM hunt_board WHERE id = 1")
            b = cur.fetchone()
            mid = b["message_id"] if b else None
            if mid:
                try:
                    self._send("PATCH", f"/channels/{self._channel()}/messages/{mid}", txt, accent, png)
                except discord_link.DiscordError as e:
                    if e.status != 404:
                        raise
                    mid = None
            if not mid:
                mid = self._send("POST", f"/channels/{self._channel()}/messages", txt, accent, png)["id"]
                try:
                    self.req("PUT", f"/channels/{self._channel()}/pins/{mid}")
                except Exception:
                    pass
                cur.execute("INSERT INTO hunt_board (id, message_id, rendered_at) VALUES (1, %s, now()) "
                            "ON CONFLICT (id) DO UPDATE SET message_id = EXCLUDED.message_id, rendered_at = now()", (mid,))
                conn.commit()
        self.board_done_at = time.time()

    def maybe_sweep(self, now=None):
        """Retires stale hunts, at most every SWEEP_EVERY_S. Called from ordinary traffic (heartbeats, health checks)."""
        t = now or time.time()
        if t - self.last_sweep < SWEEP_EVERY_S:
            return False
        self.last_sweep = t
        try:
            with self.connect() as conn:
                jobs = stale(self.s, conn)
            if jobs:
                self.submit(jobs)
        except Exception:
            log.exception("hunting board sweep failed")
        return True


_worker = [None]


def worker(s, connect):
    if _worker[0] is None:
        _worker[0] = Worker(s, connect)
    return _worker[0]
