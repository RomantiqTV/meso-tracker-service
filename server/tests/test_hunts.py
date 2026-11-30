"""The Hunting Board (app/hunts.py, app/hunt_art.py, /v1/hunt/*): input cleaning, the theme (codenames, emblems, regions, mood, pace, rank,
badges), the pace chart history, the drawn cards (only what was shared; odd names; Discord limits), the Components V2 messages with their
text, the live_hunts lifecycle (start, update, new session, end, stale), the Discord worker (post / edit / re-post / take down / recap / board,
text-only when drawing fails) and the routes. No network and no Postgres: Discord calls go to a recorder, the SQL to a tiny interpreter."""
import datetime
import io
import os
import re
import sys
import time
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for k, v in dict(DATABASE_URL="x", STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_testsecret",
                  STRIPE_PRICE_ID="price_x", RESEND_API_KEY="re_x", JWT_SIGNING_SECRET="unit-test-jwt-secret",
                  LICENSE_KEY_PEPPER="unit-test-pepper").items():
    os.environ.setdefault(k, v)

from fastapi.testclient import TestClient  # noqa: E402

from PIL import Image  # noqa: E402

from app import discord_link as DL, hunt_art as A, hunts as H, main, security  # noqa: E402


def cfg(**kw):
    base = dict(discord_bot_token="bt", discord_guild_id="999", discord_hunt_channel_id="HUNT", discord_huntlog_channel_id="LOG",
                discord_client_id="", discord_client_secret="", discord_subscriber_role_id="", discord_redirect_uri="", discord_trial_role_id="")
    base.update(kw)
    return SimpleNamespace(**base)


def _val(x):
    return getattr(x, "obj", x)          # psycopg Jsonb -> the wrapped value


class DB:
    def __init__(self):
        self.hunts, self.board, self.links = {}, {}, {}

    def connect(self):
        db = self

        class Conn:
            def cursor(self):
                return Cur(db)

            def commit(self):
                pass

            def rollback(self):
                pass

        @contextmanager
        def cm():
            yield Conn()
        return cm()


class Cur:
    def __init__(self, db):
        self.db, self.rows = db, []

    def execute(self, sql, params=()):
        db, q = self.db, re.sub(r"\s+", " ", sql)
        self.rows = []
        if q.startswith("SELECT * FROM live_hunts WHERE customer_id"):
            r = db.hunts.get(params[0])
            self.rows = [dict(r)] if r else []
        elif q.startswith("SELECT * FROM live_hunts WHERE last_beat_at"):
            cutoff = time.time() - params[0]
            self.rows = [dict(r) for r in db.hunts.values() if r["last_beat_at"] < cutoff]
        elif q.startswith("SELECT * FROM live_hunts ORDER BY"):
            self.rows = [dict(r) for r in sorted(db.hunts.values(), key=lambda r: r["started_at"])]
        elif q.startswith("INSERT INTO live_hunts"):
            cid, key, started, p, show_as, recap, paused, momentum, sample, spark = params
            db.hunts[cid] = dict(customer_id=cid, session_key=key, started_at=datetime.datetime.fromtimestamp(started, datetime.timezone.utc),
                                 last_beat_at=time.time(), payload=_val(p), show_as=show_as, recap=recap, paused=paused, momentum=momentum,
                                 sample=_val(sample), spark=_val(spark), message_id=None, rendered_at=None)
        elif q.startswith("UPDATE live_hunts SET last_beat_at"):
            p, show_as, recap, paused, momentum, sample, spark, cid = params
            db.hunts[cid].update(last_beat_at=time.time(), payload=_val(p), show_as=show_as, recap=recap, paused=paused, momentum=momentum,
                                 sample=_val(sample), spark=_val(spark))
        elif q.startswith("UPDATE live_hunts SET message_id"):
            mid, cid = params
            if cid in db.hunts:
                db.hunts[cid]["message_id"] = mid
        elif q.startswith("DELETE FROM live_hunts"):
            db.hunts.pop(params[0], None)
        elif q.startswith("SELECT message_id FROM hunt_board"):
            self.rows = [dict(db.board)] if db.board else []
        elif q.startswith("INSERT INTO hunt_board"):
            db.board = {"message_id": params[0]}
        elif q.startswith("SELECT * FROM discord_links WHERE customer_id"):
            r = db.links.get(params[0])
            self.rows = [r] if r else []
        else:
            raise AssertionError("unexpected SQL: " + q)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class Req:
    """Records Discord calls; POST returns increasing message ids; fail: {(method, regex): status}."""
    def __init__(self, fail=None):
        self.log, self.fail, self.n, self.pngs = [], fail or {}, 0, []

    def __call__(self, method, path, json_body=None, png=None):
        self.log.append((method, path, json_body))
        self.pngs.append(png)
        for (m, pat), st in self.fail.items():
            if m == method and re.search(pat, path):
                raise DL.DiscordError(st, "x")
        if method == "POST":
            self.n += 1
            return {"id": f"M{self.n}"}
        return None

    def calls(self):
        return [(m, p) for m, p, _ in self.log]


FULL = {"map": "Ant Tunnel IV", "monsters": ["Zombie Mushroom"], "duration_s": 5400, "exp_per_hour": 118400, "exp_total": 177600, "level_pct": 52.4,
        "pct_per_hour": 9.1, "eta_h": 5.2, "kills": 1520, "mesos_per_hour": 52310, "mesos_total": 78465, "items_per_hour": 806, "items_total": 1209,
        "net_per_hour": 70239, "net_total": 105358, "best_find": {"name": "Sap of Ancient Tree", "qty": 2}, "level_ups": 1, "maps": ["Ant Tunnel IV"]}


# ---------------------------------------------------------------------------------------------------------------------- pure
class CleanTests(unittest.TestCase):
    def test_keeps_known_fields_in_range(self):
        p = H.clean_payload(dict(FULL, exp_per_hour=-5, level_pct=250, kills=True, secret="x", eta_h=float("nan")))
        self.assertEqual(p["exp_per_hour"], 0)
        self.assertEqual(p["level_pct"], 100)
        self.assertNotIn("kills", p)                     # a bool is not a number
        self.assertNotIn("eta_h", p)
        self.assertNotIn("secret", p)

    def test_text_cannot_mention_link_or_format(self):
        p = H.clean_payload({"map": "@everyone **Ant** [x](https://evil) <@123> `__Tunnel__`", "best_find": {"name": "<@&1> Gem", "qty": 3},
                             "monsters": ["Stump", 5, "~~Boar~~"]})
        for s in (p["map"], p["best_find"]["name"], *p["monsters"]):
            self.assertFalse(re.search(r"[@<>*`\[\]~/_|#]", s), s)
        self.assertEqual(p["monsters"], ["Stump", "Boar"])
        self.assertLessEqual(len(H.clean_payload({"map": "A" * 500})["map"]), 60)

    def test_garbage_is_ignored(self):
        self.assertEqual(H.clean_payload("nope"), {})
        self.assertEqual(H.clean_payload({"best_find": {"name": "Gem", "qty": "lots"}})["best_find"], {"name": "Gem", "qty": 1})


class ThemeTests(unittest.TestCase):
    def test_codename_is_stable_and_friendly(self):
        a = H.codename("cust-1")
        self.assertEqual(a, H.codename("cust-1"))
        adj, mon = a.split(" ", 1)
        self.assertIn(adj, H.ADJ)
        self.assertIn(mon, H.MON)
        self.assertGreater(len({H.codename(f"c{i}") for i in range(50)}), 25)

    def test_emblems(self):
        self.assertEqual(H.emblem("Ant Tunnel IV"), "🐜")
        self.assertEqual(H.emblem("The Burnt Land I"), "🔥")
        self.assertEqual(H.emblem("The Murky Swamp II"), "🐊")
        self.assertEqual(H.emblem("Some New Place"), "🗺️")
        self.assertEqual(H.emblem(None), "🗺️")
        self.assertEqual(H.region("Ant Tunnel IV"), "Sleepywood")
        self.assertIsNone(H.region("The Murky Swamp II"))                 # only regions we are sure of are named

    def test_mood_changes_with_the_hunt_but_not_every_minute(self):
        self.assertEqual(H.mood("k", 1.1), H.mood("k", 1.9))          # same stage -> same line
        self.assertIn(H.mood("k", 0.05), H.STAGES[0][1])
        self.assertIn(H.mood("k", 5)[:20], " ".join(H.STAGES[-1][1]))
        self.assertIn("Zombie Mushrooms are getting nervous", H.mood("k", 1.0, ["Zombie Mushroom"]))
        self.assertNotIn("nervous", H.mood("k", 0.1, ["Zombie Mushroom"]))

    def test_rank_and_bar_and_numbers(self):
        self.assertEqual(H.rank(0.1), "Rookie Hunter")
        self.assertEqual(H.rank(4.5), "Legendary Hunter")
        self.assertEqual(H.fmt_num(118400), "118.4k")
        self.assertEqual(H.fmt_num(2_500_000), "2.50M")
        self.assertEqual(H.fmt_num(-950), "-950")
        self.assertEqual(H.fmt_dur(5400), "1h 30m")

    def test_pace(self):
        m, s = H.pace(None, 0, 100, 600)
        self.assertIsNone(m)
        m, s2 = H.pace(s, 60, 120, 620)                   # only 20 s of active time later: keep the old sample
        self.assertIsNone(m)
        self.assertEqual(s2, s)
        avg_like = 100 / 600 * 60                          # 60 s at the average pace
        self.assertEqual(H.pace(s, 60, 100 + avg_like, 660)[0], "steady")
        self.assertEqual(H.pace(s, 60, 100 + 3 * avg_like, 660)[0], "rising")
        self.assertEqual(H.pace(s, 60, 100 + 0.2 * avg_like, 660)[0], "falling")
        self.assertIsNone(H.pace(s, 60, 50, 660)[0])      # totals went backwards: a reset, start over


class SparkTests(unittest.TestCase):
    def test_one_point_a_minute_from_two_minutes_on(self):
        sp = H.spark_add([], {"duration_s": 60, "exp_per_hour": 10})
        self.assertEqual(sp, [])                                           # too early to chart
        sp = H.spark_add(sp, {"duration_s": 130, "exp_per_hour": 10})
        sp = H.spark_add(sp, {"duration_s": 150, "exp_per_hour": 11})      # 20 s later: no new point
        sp = H.spark_add(sp, {"duration_s": 190, "exp_per_hour": 12})
        self.assertEqual(sp, [[130, 10], [190, 12]])
        self.assertEqual(H.spark_add(sp, {"duration_s": 300, "mesos_per_hour": 5})[-1], [300, 5])     # mesos/h when EXP isn't shared
        self.assertEqual(H.spark_add(sp, {"duration_s": 300}), sp)                                     # nothing shared to chart
        self.assertEqual(H.spark_add(sp, {"duration_s": 125, "exp_per_hour": 9}), [[125, 9]])          # time went backwards: start over

    def test_thinned_to_the_limit_keeping_the_latest(self):
        sp = []
        for i in range(400):
            sp = H.spark_add(sp, {"duration_s": 120 + 60 * i, "exp_per_hour": i})
        self.assertLessEqual(len(sp), H.SPARK_MAX)
        self.assertEqual(sp[-1][1], 399)
        self.assertEqual(sp[0][0], 120)


def png_of(b):
    im = Image.open(io.BytesIO(b))
    im.load()
    return im


class ArtTests(unittest.TestCase):
    MOOD = "Deep in the grind. The Zombie Mushrooms are getting nervous."

    def test_live_card_full_and_minimal(self):
        p = H.clean_payload(FULL)
        full = png_of(A.render_live(p, "Farmer Joe", "Veteran Hunter", "🐜", "Sleepywood", self.MOOD, "rising", [1, 3, 2, 5]))
        mini = png_of(A.render_live(H.clean_payload({"duration_s": 60}), "Mossy Stump", "Rookie Hunter", "🗺️", None, "Fresh boots.", "paused", []))
        self.assertEqual(full.width, 1200)
        self.assertEqual(mini.width, 1200)
        self.assertLess(mini.height, full.height)                          # unshared parts take no room

    def test_every_pace_and_odd_input_draws(self):
        for pace in ("rising", "steady", "falling", "paused"):
            A.render_live({"map": "M" * 60, "kills": 1e8, "level_pct": 100, "best_find": {"name": "W" * 60, "qty": 999999}}, "N" * 40,
                          "Legendary Hunter", "❓", "Region", "x" * 300, pace, [5, 5])           # an unknown emoji is skipped, long text is clipped
        A.render_live({}, "", "Rookie Hunter", "🗺️", None, "", "steady", [])

    def test_names_the_font_cannot_draw(self):
        self.assertEqual(A.fit("Ṃeso Ża"), "Meso Za")                 # not in the font: folded to the plain letter
        self.assertEqual(A.fit("青い ★"), "")
        self.assertEqual(A.fit("  a   b "), "a b")
        png_of(A.render_live({}, "青い", "Rookie Hunter", "🗺️", None, "", "steady", []))   # nothing drawable: falls back to "Hunter"

    def test_recap(self):
        p = H.clean_payload(dict(FULL, duration_s=4 * 3600, maps=["A", "B", "C"], level_ups=2))
        full = png_of(A.render_recap(p, "Farmer Joe", "Legendary Hunter", "🐜", H.badges(p, "rising"), [1, 2, 3]))
        mini = png_of(A.render_recap({"map": "X"}, "Mossy Stump", "Rookie Hunter", "🗺️", [], []))
        self.assertGreater(full.height, mini.height)

    def test_board_grows_and_caps(self):
        h = {"who": "A", "map": "Ant Tunnel IV", "emblem": "🐜", "rate": "1k", "dur": "1h 00m", "pace": "rising", "rank": "Veteran"}
        quiet, one, many = (png_of(A.render_board(x)) for x in ([], [h], [h] * 40))
        self.assertEqual(quiet.height, one.height)
        self.assertEqual(many.height, png_of(A.render_board([h] * A.MAX_NOTES)).height)

    def test_wrap(self):
        from PIL import ImageDraw
        d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        f = A.font("fredoka", 16, 600)
        lines = A.wrap(d, "Sap of Ancient Tree", f, 140)
        self.assertEqual(len(lines), 2)
        self.assertTrue(A.wrap(d, "Supercalifragilisticexpialidocious " * 5, f, 140)[-1].endswith("…"))


class TextTests(unittest.TestCase):
    def test_live_text_only_what_was_shared(self):
        t = H.live_text(H.clean_payload(FULL), "Farmer Joe", 1000, "rising", 1.5)
        for s_ in ("**Farmer Joe** is hunting in **Ant Tunnel IV**", "<t:1000:t>", "118.4k EXP/h", "52.3k mesos/h", "1,520 kills", "Heating up", "Seasoned Hunter"):
            self.assertIn(s_, t)
        bare = H.live_text({}, "Mossy Stump", 1000, "paused", 0.1)
        self.assertIn("is out hunting", bare)
        self.assertNotIn("<t:", bare)                                      # hunt time not shared: no start time either
        for word in ("EXP", "mesos", "kills"):
            self.assertNotIn(word, bare)

    def test_names_cannot_format_or_mention(self):
        t = H.live_text({}, "**@everyone** <@1> _x_", 0, "steady", 0)
        self.assertNotIn("**@everyone**", t)
        self.assertIn("\\*\\*\\@everyone\\*\\*", t)

    def test_recap_text_and_badges(self):
        p = H.clean_payload(dict(FULL, duration_s=4 * 3600, maps=["A", "B", "C"], level_ups=2))
        t = H.recap_text(p, "Farmer Joe", "ended", 5000, "rising")
        for s_ in ("returned from **Ant Tunnel IV** after **4h 00m**", "<t:5000:t>", "🏃 Marathon", "⭐ Level up ×2", "🧭 Explorer", "🔥 Finished strong",
                   "💀 Spawn sweeper", "+2 levels"):
            self.assertIn(s_, t)
        self.assertIn("signal faded", H.recap_text({}, "x", "lost", 0, "steady"))

    def test_board_text(self):
        self.assertIn("quiet", H.board_text([]))
        hs = [{"who": f"H{i}", "map": None, "exp_per_hour": None, "started_ts": i, "paused": i == 1, "momentum": "steady"} for i in range(20)]
        t = H.board_text(hs)
        self.assertIn("20 hunters in the field", t)
        self.assertIn("and 5 more", t)
        self.assertIn("⏸️", t)

    def test_v2_message(self):
        m = H.v2_message("hello", 0xFF0000, True)
        self.assertEqual(m["flags"], 1 << 15)
        box = m["components"][0]
        self.assertEqual((box["type"], box["accent_color"]), (17, 0xFF0000))
        self.assertEqual([c["type"] for c in box["components"]], [12, 10])
        self.assertEqual(box["components"][0]["items"][0]["media"]["url"], "attachment://card.png")
        self.assertEqual(m["attachments"], [{"id": 0, "filename": "card.png"}])
        self.assertEqual(m["allowed_mentions"], {"parse": []})
        t = H.v2_message("x" * 9000, 1, False)
        self.assertEqual([c["type"] for c in t["components"][0]["components"]], [10])
        self.assertEqual(t["attachments"], [])
        self.assertLessEqual(len(t["components"][0]["components"][0]["content"]), 4000)


# ---------------------------------------------------------------------------------------------------------------------- lifecycle
class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.db, self.s = DB(), cfg()

    def beat(self, key="k1", data=None, **kw):
        with self.db.connect() as c:
            return H.beat(self.s, c, "C1", key, kw.get("paused", False), kw.get("show_as", "anon"), kw.get("recap", True), data or {"duration_s": 600, "exp_total": 1000})

    def test_first_beat_starts_a_hunt(self):
        jobs = self.beat()
        self.assertEqual(jobs, [{"kind": "render", "cid": "C1"}])
        h = self.db.hunts["C1"]
        self.assertEqual(h["session_key"], "k1")
        self.assertAlmostEqual(h["started_at"].timestamp(), time.time() - 600, delta=5)

    def test_later_beats_update_and_a_new_session_retires_the_old_hunt(self):
        self.beat()
        self.db.hunts["C1"]["message_id"] = "M7"
        self.beat(data={"duration_s": 700, "exp_total": 1200, "map": "Ant Tunnel IV"})
        self.assertEqual(self.db.hunts["C1"]["payload"]["map"], "Ant Tunnel IV")
        with mock.patch.object(H, "identity", return_value=("Mossy Stump", None)):
            jobs = self.beat(key="k2", data={"duration_s": 30})
        self.assertEqual(jobs[0]["kind"], "retire")
        self.assertEqual(jobs[0]["message_id"], "M7")
        self.assertEqual(jobs[0]["recap"]["p"]["map"], "Ant Tunnel IV")
        self.assertEqual(jobs[0]["recap"]["reason"], "new")
        self.assertEqual(self.db.hunts["C1"]["session_key"], "k2")
        self.assertIsNone(self.db.hunts["C1"]["message_id"])

    def test_end_takes_the_hunt_down_with_the_final_numbers(self):
        self.beat(recap=False)
        with self.db.connect() as c, mock.patch.object(H, "identity", return_value=("x", None)):
            jobs = H.end(self.s, c, "C1", "k1", {"duration_s": 4000, "map": "The Burnt Land I"}, True)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["recap"]["p"]["map"], "The Burnt Land I")
        self.assertNotIn("C1", self.db.hunts)
        with self.db.connect() as c:
            self.assertEqual(H.end(self.s, c, "C1", "k1", None, None), [])        # nothing live any more

    def test_no_recap_unless_asked(self):
        self.beat(recap=False)
        with self.db.connect() as c, mock.patch.object(H, "identity", return_value=("x", None)):
            self.assertIsNone(H.end(self.s, c, "C1", "k1", None, None)[0]["recap"])

    def test_end_for_another_session_is_ignored(self):
        self.beat()
        with self.db.connect() as c:
            self.assertEqual(H.end(self.s, c, "C1", "other", None, None), [])
        self.assertIn("C1", self.db.hunts)

    def test_stale_hunts_are_retired(self):
        self.beat()
        self.db.hunts["C1"]["last_beat_at"] = time.time() - H.STALE_S - 5
        with self.db.connect() as c, mock.patch.object(H, "identity", return_value=("x", None)):
            jobs = H.stale(self.s, c)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["recap"]["reason"], "lost")
        self.assertNotIn("C1", self.db.hunts)

    def test_identity(self):
        with self.db.connect() as c:
            self.assertEqual(H.identity(self.s, c.cursor(), "C1", "discord"), (H.codename("C1"), None))     # not linked -> codename
            self.db.links["C1"] = {"discord_user_id": "U1", "discord_username": "Farmer Joe"}
            H._avatar_urls.clear()
            with mock.patch.object(DL, "_req", return_value={"avatar": "abc"}):
                self.assertEqual(H.identity(self.s, c.cursor(), "C1", "discord"),
                                 ("Farmer Joe", "https://cdn.discordapp.com/avatars/U1/abc.png?size=128"))
            self.assertEqual(H.identity(self.s, c.cursor(), "C1", "anon"), (H.codename("C1"), None))        # linked, but chose anonymous


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        self.req = Req()
        self.w = H.Worker(cfg(), self.db.connect, req=self.req)
        with self.db.connect() as c:
            H.beat(cfg(), c, "C1", "k1", False, "anon", True, {"duration_s": 600, "map": "Ant Tunnel IV", "exp_per_hour": 5000})

    def test_render_puts_the_board_first_then_posts_edits_and_reposts_a_deleted_card(self):
        self.w._render("C1")
        self.assertEqual(self.req.calls(), [("POST", "/channels/HUNT/messages"), ("PUT", "/channels/HUNT/pins/M1"), ("POST", "/channels/HUNT/messages")])
        self.assertEqual(self.db.board["message_id"], "M1")
        self.assertEqual(self.db.hunts["C1"]["message_id"], "M2")
        body, png = self.req.log[2][2], self.req.pngs[2]
        self.assertEqual(body["flags"], 1 << 15)
        self.assertEqual(body["allowed_mentions"], {"parse": []})
        self.assertIn("Ant Tunnel IV", body["components"][0]["components"][1]["content"])
        self.assertEqual(png_of(png).width, 1200)                          # the drawn card goes with it
        self.assertEqual(png_of(self.req.pngs[0]).width, 1200)             # and the drawn board
        self.w._render("C1")
        self.assertEqual(self.req.calls()[-1], ("PATCH", "/channels/HUNT/messages/M2"))
        self.assertIsNotNone(self.req.pngs[-1])                            # the edit replaces the image
        self.req.fail = {("PATCH", "/messages/M2"): 404}
        self.w._render("C1")
        self.assertEqual(self.req.calls()[-1], ("POST", "/channels/HUNT/messages"))
        self.assertEqual(self.db.hunts["C1"]["message_id"], "M3")

    def test_drawing_failure_still_sends_the_text_card(self):
        with mock.patch.object(A, "render_live", side_effect=RuntimeError("boom")), mock.patch.object(A, "render_board", side_effect=RuntimeError("boom")):
            self.w._render("C1")
        body = self.req.log[-1][2]
        self.assertIsNone(self.req.pngs[-1])
        self.assertEqual(body["attachments"], [])
        self.assertEqual([c["type"] for c in body["components"][0]["components"]], [10])
        self.assertEqual(self.db.hunts["C1"]["message_id"], "M2")

    def test_retire_deletes_and_posts_the_recap(self):
        rc = {"p": {"map": "Ant Tunnel IV", "duration_s": 4000, "exp_total": 9000}, "who": "Farmer Joe", "momentum": "rising", "reason": "ended",
              "ended": 5000, "spark": [1, 2, 3]}
        self.w._retire({"message_id": "M9", "recap": rc})
        self.assertEqual(self.req.calls(), [("DELETE", "/channels/HUNT/messages/M9"), ("POST", "/channels/LOG/messages")])
        self.assertIn("returned from **Ant Tunnel IV**", self.req.log[1][2]["components"][0]["components"][1]["content"])
        self.assertEqual(png_of(self.req.pngs[1]).width, 1200)
        self.req.log.clear()
        self.req.fail = {("DELETE", "M9"): 404}
        self.w._retire({"message_id": "M9", "recap": None})                   # already gone, no recap: fine
        self.assertEqual(self.req.calls(), [("DELETE", "/channels/HUNT/messages/M9")])

    def test_no_recap_channel_no_recap(self):
        w = H.Worker(cfg(discord_huntlog_channel_id=""), self.db.connect, req=self.req)
        w._retire({"message_id": None, "recap": {"p": {}, "who": "x", "momentum": "steady", "reason": "ended", "ended": 0, "spark": []}})
        self.assertEqual(self.req.calls(), [])

    def test_board_is_created_pinned_then_edited(self):
        self.w._board()
        self.assertEqual(self.req.calls(), [("POST", "/channels/HUNT/messages"), ("PUT", "/channels/HUNT/pins/M1")])
        self.assertIn("1 hunter in the field", self.req.log[0][2]["components"][0]["components"][1]["content"])
        self.w._board()
        self.assertEqual(self.req.calls()[-1], ("PATCH", "/channels/HUNT/messages/M1"))

    def test_the_worker_thread_runs_jobs_in_order_and_survives_errors(self):
        self.req.fail = {("POST", "/channels/LOG/"): 500}
        rc = {"p": {"map": "X"}, "who": "x", "momentum": "steady", "reason": "ended", "ended": 0, "spark": []}
        self.w.submit([{"kind": "retire", "message_id": "M5", "recap": rc}, {"kind": "render", "cid": "C1"}, {"kind": "render", "cid": "C1"}])
        deadline = time.time() + 20
        while time.time() < deadline and self.db.hunts["C1"]["message_id"] is None:
            time.sleep(0.05)
        calls = self.req.calls()
        self.assertEqual(calls[0], ("DELETE", "/channels/HUNT/messages/M5"))         # the failed recap post did not stop the worker
        self.assertEqual(calls[2:4], [("POST", "/channels/HUNT/messages"), ("PUT", "/channels/HUNT/pins/M1")])     # board first
        self.assertEqual(sum(1 for m, p in calls if p == "/channels/HUNT/messages" and m == "POST"), 2)     # the board + ONE card (renders merged)
        self.assertEqual(self.db.hunts["C1"]["message_id"], "M2")

    def test_a_rate_limit_pauses_the_whole_board(self):
        err = DL.DiscordError(429, "x", retry_after=300)
        with mock.patch.object(self.w, "_render", side_effect=err):
            self.w._safe(self.w._render, "C1")
        self.assertAlmostEqual(self.w.blocked_until, time.time() + 300, delta=5)
        with mock.patch.object(H.time, "sleep") as sl, mock.patch.object(self.w, "_board") as bd:
            self.w._safe(self.w._board)
        self.assertGreater(sl.call_args[0][0], 290)                          # waited out the block before calling Discord again
        bd.assert_called_once()

    def test_sweep_at_most_once_a_minute(self):
        self.db.hunts["C1"]["last_beat_at"] = 0
        with mock.patch.object(H, "identity", return_value=("x", None)), mock.patch.object(self.w, "submit") as sub:
            self.assertTrue(self.w.maybe_sweep(now=1000.0))
            self.assertFalse(self.w.maybe_sweep(now=1030.0))
        sub.assert_called_once()
        self.assertNotIn("C1", self.db.hunts)


class AvatarTests(unittest.TestCase):
    def setUp(self):
        H._avatar_urls.clear()
        H._avatar_imgs.clear()

    def test_url_is_looked_up_once_and_cached(self):
        with mock.patch.object(DL, "_req", return_value={"avatar": "h1"}) as rq:
            self.assertEqual(H.avatar_url(cfg(), "U1"), "https://cdn.discordapp.com/avatars/U1/h1.png?size=128")
            H.avatar_url(cfg(), "U1")
        rq.assert_called_once_with("GET", "/users/U1", bot="bt")

    def test_no_custom_avatar_or_discord_trouble(self):
        with mock.patch.object(DL, "_req", return_value={"avatar": None}):
            self.assertIsNone(H.avatar_url(cfg(), "U2"))
        H._avatar_urls["U3"] = ("https://cdn.discordapp.com/avatars/U3/old.png?size=128", 0)          # known, but stale
        with mock.patch.object(DL, "_req", side_effect=DL.DiscordError(500, "x")):
            self.assertEqual(H.avatar_url(cfg(), "U3"), "https://cdn.discordapp.com/avatars/U3/old.png?size=128")   # the last known one is kept

    def test_image_only_from_discords_cdn_and_failures_are_none(self):
        buf = io.BytesIO()
        Image.new("RGB", (128, 128), "red").save(buf, "PNG")
        ok = mock.Mock(status_code=200, content=buf.getvalue())
        with mock.patch("requests.get", return_value=ok) as g:
            self.assertIsNone(H.avatar_image("https://evil.example/a.png"))
            self.assertIsNone(H.avatar_image(None))
            g.assert_not_called()
            im = H.avatar_image("https://cdn.discordapp.com/avatars/U1/h.png?size=128")
            self.assertEqual(im.size, (128, 128))
            H.avatar_image("https://cdn.discordapp.com/avatars/U1/h.png?size=128")
            self.assertEqual(g.call_count, 1)                              # cached by URL
        with mock.patch("requests.get", side_effect=OSError("down")):
            self.assertIsNone(H.avatar_image("https://cdn.discordapp.com/avatars/U9/x.png?size=128"))
        with mock.patch("requests.get", return_value=mock.Mock(status_code=200, content=b"not an image")):
            self.assertIsNone(H.avatar_image("https://cdn.discordapp.com/avatars/U8/x.png?size=128"))

    def test_cards_draw_with_an_avatar(self):
        av = Image.new("RGBA", (128, 128), (200, 40, 40, 255))
        png_of(A.render_live({"map": "Ant Tunnel IV"}, "Farmer Joe", "Rookie Hunter", "🐜", None, "x", "steady", [], av))
        png_of(A.render_recap({"map": "Ant Tunnel IV"}, "Farmer Joe", "Rookie Hunter", "🐜", [], [], av))
        png_of(A.render_board([{"who": "A", "map": "M", "emblem": "🐜", "rate": None, "dur": None, "pace": "steady", "rank": "Rookie", "avatar": av}]))

    def test_worker_passes_the_avatar_only_for_discord_names(self):
        db, req = DB(), Req()
        w = H.Worker(cfg(), db.connect, req=req)
        db.links["C1"] = {"discord_user_id": "U1", "discord_username": "Farmer Joe"}
        av = Image.new("RGBA", (64, 64), "blue")
        with db.connect() as c:
            H.beat(cfg(), c, "C1", "k", False, "discord", True, {"map": "Ant Tunnel IV"})
            H.beat(cfg(), c, "C2", "k", False, "anon", True, {"map": "Ant Tunnel IV"})
        seen = {}

        def fake_live(*a):
            seen[a[1]] = a[8]
            return b"png"
        with mock.patch.object(H, "avatar_url", return_value="https://cdn.discordapp.com/avatars/U1/a.png"), \
                mock.patch.object(H, "avatar_image", side_effect=lambda u: av if u else None), \
                mock.patch.object(A, "render_live", side_effect=fake_live), mock.patch.object(A, "render_board", return_value=b"png"):
            w._render("C1")
            w._render("C2")
        self.assertIs(seen["Farmer Joe"], av)
        self.assertIsNone(seen[H.codename("C2")])


class MultipartTests(unittest.TestCase):
    def test_bot_request_sends_payload_json_and_the_png(self):
        r = mock.Mock(status_code=200, content=b'{"id":"9"}')
        r.json.return_value = {"id": "9"}
        with mock.patch("requests.request", return_value=r) as rq:
            out = H.bot_request(cfg(), "POST", "/channels/HUNT/messages", {"flags": 1}, png=b"PNGDATA")
        self.assertEqual(out, {"id": "9"})
        kw = rq.call_args.kwargs
        self.assertEqual(kw["headers"]["Authorization"], "Bot bt")
        self.assertEqual(kw["data"], {"payload_json": '{"flags": 1}'})
        self.assertEqual(kw["files"]["files[0]"], ("card.png", b"PNGDATA", "image/png"))

    def test_without_an_image_it_is_plain_json(self):
        with mock.patch.object(DL, "_req", return_value={"id": "1"}) as rq:
            H.bot_request(cfg(), "PATCH", "/x", {"a": 1})
        rq.assert_called_once_with("PATCH", "/x", bot="bt", json_body={"a": 1})


# ---------------------------------------------------------------------------------------------------------------------- routes
class RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.tok = security.issue_session(main.settings.jwt_secret, "C1", "L1", "a" * 64, 1)

    def on(self):
        p = mock.patch.multiple(main.settings, discord_bot_token="bt", discord_guild_id="999", discord_hunt_channel_id="HUNT", discord_huntlog_channel_id="LOG")
        p.start()
        self.addCleanup(p.stop)

    def test_off_by_default(self):
        r = self.client.post("/v1/hunt/beat", json={"session_key": "k"}, headers={"Authorization": "Bearer " + self.tok})
        self.assertEqual(r.status_code, 503)

    def test_needs_a_valid_session(self):
        self.on()
        self.assertEqual(self.client.post("/v1/hunt/beat", json={"session_key": "k"}).status_code, 401)
        self.assertEqual(self.client.post("/v1/hunt/beat", json={"session_key": "k"}, headers={"Authorization": "Bearer nope"}).status_code, 401)

    def test_beat_and_end_store_and_hand_jobs_to_the_worker(self):
        self.on()
        w = mock.Mock()

        @contextmanager
        def conn():
            yield mock.Mock()
        with mock.patch.object(H, "worker", return_value=w), mock.patch.object(main.db, "connect", conn), \
                mock.patch.object(H, "beat", return_value=[{"kind": "render", "cid": "C1"}]) as b, \
                mock.patch.object(H, "end", return_value=[{"kind": "retire"}]) as e:
            r = self.client.post("/v1/hunt/beat", json={"session_key": "k", "show_as": "discord", "recap": True, "data": {"map": "X"}},
                                 headers={"Authorization": "Bearer " + self.tok})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(b.call_args[0][2:], ("C1", "k", False, "discord", True, {"map": "X"}))
            r = self.client.post("/v1/hunt/end", json={"session_key": "k"}, headers={"Authorization": "Bearer " + self.tok})
            self.assertEqual(r.json(), {"ok": True, "ended": True})
            e.assert_called_once()
        self.assertEqual(w.submit.call_count, 2)


if __name__ == "__main__":
    unittest.main()
