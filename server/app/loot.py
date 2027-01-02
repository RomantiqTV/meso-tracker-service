"""Rare loot posts and the monster collection leaderboard on the Meso Tracker Discord.

Who is included: customers who have linked their Discord account (discord_link.py) and have not switched "Share rare loot" off in the app. Nothing is stored
or posted for anyone else. The app sends candidate drops and the monster species it identified; this module decides what counts as rare, posts it to
#rare-loot, and keeps the leaderboard messages up to date: most different species killed, and pages naming the top killer of each monster.

The figures come from the player's own app, so they are taken on trust: names are length-limited and cleaned, species must be on the known list, posts are
rate-limited, and no message can mention anyone. Optional and best-effort: a Discord failure is logged and never reaches a licence flow."""
import hashlib
import json
import logging
import os
import queue
import re
import threading
import time

from . import discord_link

log = logging.getLogger("meso.loot")

BOARD_EVERY_S = 60                 # the leaderboard message is edited at most this often
BOARD_ROWS = 10
KILLS_EVERY_S = 600                # the per-monster pages change with every kill: redrawn at most this often
PER_PAGE = 24
MAX_KILLS = 100000                 # per monster per report
MAX_DROPS = 10                     # per report
MAX_POSTS_PER_HOUR = 20            # per customer: a misreading app cannot flood the channel
RARE_PCT = 1.0                     # a published drop chance at or below this is rare, whatever the price
POTION_MIN_VALUE = 50_000          # a potion under this is never posted, however low its drop chance
NO_MENTIONS = {"parse": []}
CDN = "https://cdn.discordapp.com"
AVATAR_MAX_BYTES = 2_000_000

ART = os.path.join(os.path.dirname(__file__), "assets", "art")      # item icons and monster pictures from the game client

with open(os.path.join(os.path.dirname(__file__), "assets", "species.json"), encoding="utf-8") as _f:
    SPECIES = {s.lower(): s for s in json.load(_f)["species"]}
with open(os.path.join(os.path.dirname(__file__), "assets", "item_tabs.json"), encoding="utf-8") as _f:
    ITEM_TABS = json.load(_f)                      # item name, lower case -> inventory tab: picks the card's look

_CLEAN = re.compile(r"[^\w '.,:%&()+!?\-\[\]]")
_MD = re.compile(r"([\\*_`~|>#\[\]()<@:-])")


def enabled(s):
    return bool(s.discord_bot_token and s.discord_guild_id and s.discord_loot_channel_id)


def clean_text(s, n=60):
    return re.sub(r"\s+", " ", _CLEAN.sub("", str(s or ""))).strip()[:n]


def md(s):
    """Discord markdown escaped: nothing in a name may format or link."""
    return _MD.sub(r"\\\1", str(s or ""))


def _num(v, hi):
    return float(max(0, min(hi, v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else 0.0


_ORE = re.compile(r"\bore$", re.I)
_POTION = re.compile(r"\b(?:potion|elixir|pill)$", re.I)


_ARROW = re.compile(r"\barrows? for (?:cross)?bows?$", re.I)


def never_posted(name, value):
    """Ores and arrows for bows and crossbows never count as rare loot, nor do potions (elixirs and pills too) worth under POTION_MIN_VALUE."""
    return bool(_ORE.search(name) or _ARROW.search(name) or (_POTION.search(name) and value < POTION_MIN_VALUE))


def rare_drops(s, drops):
    """-> the cleaned drops that count as rare: market value >= LOOT_MIN_VALUE, or a published chance of RARE_PCT or less.
    Never: anything never_posted() names."""
    out = []
    for d in (drops or [])[:MAX_DROPS]:
        if not isinstance(d, dict):
            continue
        name = clean_text(d.get("name"))
        value, rate = _num(d.get("value"), 1e12), _num(d.get("rate"), 100)
        if name and not never_posted(name, value) and (value >= s.loot_min_value or 0 < rate <= RARE_PCT):
            out.append({"name": name, "qty": int(_num(d.get("qty"), 1e6)) or 1, "value": value, "rate": rate, "map": clean_text(d.get("map")),
                        "mob": SPECIES.get(str(d.get("mob") or "").lower(), "")})
    return out


def art(kind, name):
    """kind "items" | "mobs" -> the picture's path, or None. The slug can only hold a-z, 0-9 and '-', so a name cannot leave the folder."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    path = os.path.join(ART, kind, slug + ".png")
    return path if slug and os.path.isfile(path) else None


def draw(fn, **kw):
    """A card image, or None when drawing fails (the message then goes out as text: the art never stops a post)."""
    try:
        from . import loot_cards
        return getattr(loot_cards, fn)(**kw)
    except Exception:
        log.exception("loot log: drawing %s failed", fn)
        return None


def drop_card_args(who, d):
    return {"who": who, "item": d["name"], "qty": d["qty"], "value_text": f"{fmt_mesos(d['value'])} mesos" if d["value"] else "",
            "rate_text": f"{d['rate']:g}%" if 0 < d["rate"] <= RARE_PCT else "", "map_name": d["map"], "item_png": art("items", d["name"]),
            "mob_png": art("mobs", d["mob"]), "mob_name": d["mob"] or None, "tab": ITEM_TABS.get(d["name"].lower())}


def fmt_mesos(x):
    if x >= 1e9:
        return f"{x / 1e9:.2f}B"
    if x >= 1e6:
        return f"{x / 1e6:.2f}M"
    if x >= 1e4:
        return f"{x / 1e3:.0f}k"
    return f"{x:,.0f}"


def fetch_avatar(url):
    """A picture from Discord's image server -> its bytes."""
    import requests
    r = requests.get(url, timeout=6, headers={"User-Agent": "DiscordBot (https://mesotracker.pro, 1.0)"})
    return r.content if r.status_code == 200 and len(r.content) <= AVATAR_MAX_BYTES else None


def drop_text(who, d):
    head = f"💎 **{md(who)}** looted **{md(d['name'])}**" + (f" ×{d['qty']}" if d["qty"] > 1 else "")
    bits = []
    if d["map"]:
        bits.append(md(d["map"]))
    if d["value"]:
        bits.append(f"~{fmt_mesos(d['value'])} mesos")
    if 0 < d["rate"] <= RARE_PCT:
        bits.append(f"{d['rate']:g}% drop")
    return head + ("\n-# " + " · ".join(bits) if bits else "")


def board_text(rows):
    lines = ["🏆 **Monster collection** · most different monsters killed"]
    medals = ("🥇", "🥈", "🥉")
    for i, r in enumerate(rows[:BOARD_ROWS]):
        lines.append(f"{medals[i] if i < 3 else f'`{i + 1:>2}`'} **{md(r['who'])}** · {r['n']} of {len(SPECIES)}")
    if not rows:
        lines.append("Nobody is on the board yet.")
    lines.append("-# Connect Discord in Meso Tracker (Settings > Account) to appear here.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------- reports
def report(s, conn, customer_id, drops, species, allow=lambda key: True, kills=None, batch=""):
    """-> (linked, jobs). Unlinked customers: (False, []) and nothing is stored. allow(key) is the per-hour post limit."""
    cur = conn.cursor()
    link = discord_link.get_link(cur, customer_id)
    if not link:
        return False, []
    jobs = []
    for d in rare_drops(s, drops):
        if allow("lootpost:" + str(customer_id)):
            jobs.append({"kind": "drop", "text": drop_text(link["discord_username"], d), "card": drop_card_args(link["discord_username"], d),
                         "user_id": str(link.get("discord_user_id") or "")})
    new = False
    for name in {SPECIES[x.lower()] for x in (species or [])[:len(SPECIES)] if isinstance(x, str) and x.lower() in SPECIES}:
        cur.execute("INSERT INTO loot_species (customer_id, species) VALUES (%s, %s) ON CONFLICT DO NOTHING", (customer_id, name))
        new = new or cur.rowcount > 0
    counted = False
    batch = str(batch or "")[:64]
    if isinstance(kills, dict) and kills and batch:
        cur.execute("INSERT INTO loot_batches (customer_id, batch) VALUES (%s, %s) ON CONFLICT (customer_id) DO UPDATE SET batch = EXCLUDED.batch "
                    "WHERE loot_batches.batch <> EXCLUDED.batch", (customer_id, batch))
        if cur.rowcount > 0:                  # 0: this batch was already counted
            for name, n in list(kills.items())[:len(SPECIES)]:
                name, n = SPECIES.get(str(name).lower()), int(_num(n, MAX_KILLS))
                if name and n:
                    cur.execute("INSERT INTO loot_species (customer_id, species, kills) VALUES (%s, %s, %s) ON CONFLICT (customer_id, species) "
                                "DO UPDATE SET kills = loot_species.kills + EXCLUDED.kills, kills_at = now()", (customer_id, name, n))
                    counted = True
    conn.commit()
    if new:
        jobs.append({"kind": "board"})
    if counted:
        jobs.append({"kind": "kills"})
    return True, jobs


def forget(conn, customer_id):
    """The customer switched sharing off: their collection is deleted. -> jobs (a redraw when they were on the board)."""
    cur = conn.cursor()
    cur.execute("DELETE FROM loot_species WHERE customer_id = %s", (customer_id,))
    gone = cur.rowcount > 0
    cur.execute("DELETE FROM loot_batches WHERE customer_id = %s", (customer_id,))
    conn.commit()
    return [{"kind": "board"}, {"kind": "kills"}] if gone else []


def kill_pages(holders):
    """holders {species: (who, kills)} -> [page], each [(species, who or None, kills)], every monster in name order."""
    names = sorted(SPECIES.values())
    return [[(n, *holders.get(n, (None, 0))) for n in names[i:i + PER_PAGE]] for i in range(0, len(names), PER_PAGE)]


def kill_text(page, number, pages):
    """The words behind a page card (all of it is shown if the picture cannot be drawn)."""
    head = f"⚔️ **Top hunters** · {page[0][0]} to {page[-1][0]} · page {number} of {pages}"
    return "\n".join([head] + [f"{n}: **{md(who)}** {kills:,}" for n, who, kills in page if who])


# ---------------------------------------------------------------------------------------------------------------------- Discord HTTP with an image
IMAGE = "card.png"


def message(text, png):
    """With a card the picture says it all, so the text under it is only the first line (it shows in notifications and if images are off)."""
    body = {"content": (text.split("\n")[0] if png else text)[:1900], "allowed_mentions": NO_MENTIONS}
    if png:
        body["attachments"] = [{"id": 0, "filename": IMAGE}]
    return body


def bot_request(s, method, path, json_body=None, png=None):
    """discord_link._req for the bot, plus an optional PNG sent as files[0] (multipart, payload_json)."""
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
    """One thread does every Discord call, in order. The leaderboard is redrawn after changes, at most every BOARD_EVERY_S."""

    def __init__(self, s, connect, req=None, fetch=None):
        self.s, self.connect = s, connect
        self.fetch = fetch or fetch_avatar
        self.req = req or (lambda m, p, json_body=None, png=None: bot_request(s, m, p, json_body, png))
        self.q = queue.Queue()
        self.lock = threading.Lock()
        self.thread = None
        self.board_dirty = False
        self.board_done_at = 0.0
        self.kills_dirty = False
        self.kills_done_at = 0.0

    def submit(self, jobs):
        with self.lock:
            for j in jobs:
                self.q.put(j)
            if jobs and (self.thread is None or not self.thread.is_alive()):
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()

    def _run(self):
        while True:
            try:
                j = self.q.get(timeout=BOARD_EVERY_S + 5)
            except queue.Empty:
                self.flush_board(force=True)
                return
            self.handle(j)

    def handle(self, j):
        if j["kind"] == "drop":
            card = {**j["card"], "avatar_png": self.avatar(j.get("user_id"))}
            self._safe(self._post, self.s.discord_loot_channel_id, j["text"], draw("drop_card", **card))
        elif j["kind"] == "kills":
            self.kills_dirty = True
        else:
            self.board_dirty = True
        self.flush_board()

    def avatar(self, user_id):
        """The player's Discord picture (their default one when they have none), or None: a card never waits on it or fails over it."""
        uid = str(user_id or "")
        if not uid.isdigit():
            return None
        try:
            user = self.req("GET", f"/users/{uid}") or {}
            if str(user.get("id")) != uid:
                return None
            key = str(user.get("avatar") or "")
            if re.fullmatch(r"(a_)?[0-9a-f]{32}", key):
                return self.fetch(f"{CDN}/avatars/{uid}/{key}.png?size=128")
            return self.fetch(f"{CDN}/embed/avatars/{(int(uid) >> 22) % 6}.png")
        except Exception:
            log.warning("loot log: could not fetch a Discord picture", exc_info=True)
            return None

    def flush_board(self, force=False):
        if self.board_dirty and (force or time.time() - self.board_done_at >= BOARD_EVERY_S):
            self.board_dirty, self.board_done_at = False, time.time()
            self._safe(self._board)
        if self.kills_dirty and (force or time.time() - self.kills_done_at >= KILLS_EVERY_S):
            self.kills_dirty, self.kills_done_at = False, time.time()
            self._safe(self._kill_boards)

    def _safe(self, fn, *a):
        try:
            fn(*a)
        except Exception:
            log.exception("loot log: %s failed", getattr(fn, "__name__", fn))

    def _post(self, channel, text, png=None):
        return self.req("POST", f"/channels/{channel}/messages", json_body=message(text, png), png=png)

    def _board(self):
        channel = self.s.discord_leaderboard_channel_id or self.s.discord_loot_channel_id
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT l.discord_username AS who, count(*) AS n, array_agg(s.species ORDER BY s.first_at DESC) AS species "
                        "FROM loot_species s JOIN discord_links l USING (customer_id) "
                        "GROUP BY s.customer_id, l.discord_username ORDER BY n DESC, max(s.first_at) ASC LIMIT %s", (BOARD_ROWS,))
            rows = cur.fetchall()
            png = draw("board_card", rows=[(r["who"], r["n"], [p for p in (art("mobs", x) for x in r["species"]) if p][:4]) for r in rows[:BOARD_ROWS]], total=len(SPECIES))
            self._put(conn, channel, 1, board_text(rows), png)

    def _kill_boards(self):
        channel = self.s.discord_leaderboard_channel_id or self.s.discord_loot_channel_id
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT ON (s.species) s.species, l.discord_username AS who, s.kills FROM loot_species s "
                        "JOIN discord_links l USING (customer_id) WHERE s.kills > 0 ORDER BY s.species, s.kills DESC, s.kills_at ASC")
            pages = kill_pages({r["species"]: (r["who"], r["kills"]) for r in cur.fetchall()})
            for i, page in enumerate(pages):
                digest = hashlib.sha1(json.dumps(page).encode()).hexdigest()
                cur.execute("SELECT digest FROM loot_board WHERE id = %s", (i + 2,))
                row = cur.fetchone()
                if row and row["digest"] == digest:
                    continue                                        # nothing on this page changed
                png = draw("kill_board", entries=[(n, art("mobs", n), who, k) for n, who, k in page], page=i + 1, pages=len(pages))
                self._put(conn, channel, i + 2, kill_text(page, i + 1, len(pages)), png, digest)

    def _put(self, conn, channel, slot, text, png, digest=""):
        """Edit the leaderboard message in this slot, or post (and pin) it when there is none."""
        cur = conn.cursor()
        body = message(text, png)
        cur.execute("SELECT message_id FROM loot_board WHERE id = %s", (slot,))
        row = cur.fetchone()
        mid = row and row["message_id"]
        if mid:
            try:
                self.req("PATCH", f"/channels/{channel}/messages/{mid}", json_body=body, png=png)
            except discord_link.DiscordError as e:
                if e.status != 404:
                    raise                                           # 404: someone deleted it, post a new one
                mid = None
        if not mid:
            mid = self.req("POST", f"/channels/{channel}/messages", json_body=body, png=png)["id"]
            try:
                self.req("PUT", f"/channels/{channel}/pins/{mid}")
            except Exception:
                log.warning("loot log: could not pin a leaderboard")
        cur.execute("INSERT INTO loot_board (id, message_id, digest) VALUES (%s, %s, %s) ON CONFLICT (id) DO UPDATE SET message_id = EXCLUDED.message_id, "
                    "digest = EXCLUDED.digest", (slot, mid, digest))
        conn.commit()


_worker = [None]


def worker(s, connect):
    if _worker[0] is None:
        _worker[0] = Worker(s, connect)
    return _worker[0]
