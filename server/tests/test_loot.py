"""The rare loot log and monster collection board (app/loot.py, /v1/loot/*): what counts as rare, who is included (linked Discord only), the
species list, the post limit, the leaderboard message and the routes. No network and no Postgres."""
import os
import sys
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

from app import discord_link as DL, loot as L, main, security  # noqa: E402


def cfg(**kw):
    base = dict(discord_bot_token="bt", discord_guild_id="999", discord_loot_channel_id="LOOT", discord_leaderboard_channel_id="", loot_min_value=1e6)
    base.update(kw)
    return SimpleNamespace(**base)


class DB:
    def __init__(self):
        self.links, self.species, self.board = {"C1": "Sam*"}, set(), {}
        self.kills, self.batches = {}, {}

    def connect(self):
        db = self

        class Cur:
            def execute(self, q, p=()):
                self.rows, self.rowcount = [], 0
                if q.startswith("SELECT * FROM discord_links"):
                    n = db.links.get(p[0])
                    self.rows = [{"discord_username": n}] if n else []
                elif q.startswith("INSERT INTO loot_species (customer_id, species, kills)"):
                    db.species.add((p[0], p[1]))
                    db.kills[(p[0], p[1])] = db.kills.get((p[0], p[1]), 0) + p[2]
                elif q.startswith("INSERT INTO loot_species"):
                    self.rowcount = 0 if tuple(p) in db.species else 1
                    db.species.add(tuple(p))
                elif q.startswith("INSERT INTO loot_batches"):
                    self.rowcount = 0 if db.batches.get(p[0]) == p[1] else 1
                    db.batches[p[0]] = p[1]
                elif q.startswith("DELETE FROM loot_batches"):
                    db.batches.pop(p[0], None)
                elif q.startswith("SELECT DISTINCT ON"):
                    top = {}
                    for (c, sp), k in sorted(db.kills.items(), key=lambda x: x[1]):
                        top[sp] = {"species": sp, "who": db.links[c], "kills": k}
                    self.rows = list(top.values())
                elif q.startswith("DELETE FROM loot_species"):
                    gone = {x for x in db.species if x[0] == p[0]}
                    db.species -= gone
                    self.rowcount = len(gone)
                elif q.startswith("SELECT l.discord_username"):
                    n = {}
                    for c, _s in db.species:
                        n[c] = n.get(c, 0) + 1
                    self.rows = sorted(({"who": db.links[c], "n": v, "species": [s for k, s in db.species if k == c]} for c, v in n.items() if c in db.links),
                                       key=lambda r: -r["n"])
                elif q.startswith(("SELECT message_id FROM loot_board", "SELECT digest FROM loot_board")):
                    self.rows = [db.board[p[0]]] if p[0] in db.board else []
                elif q.startswith("INSERT INTO loot_board"):
                    db.board[p[0]] = {"message_id": p[1], "digest": p[2]}
                else:
                    raise AssertionError(q)

            def fetchone(self):
                return self.rows[0] if self.rows else None

            def fetchall(self):
                return self.rows

        class Conn:
            def cursor(self):
                return Cur()

            def commit(self):
                pass

        @contextmanager
        def cm():
            yield Conn()
        return cm()


DROP = {"name": "Work Glove", "qty": 1, "value": 5e6, "rate": 0, "map": "Ant Tunnel I"}


class LootTests(unittest.TestCase):
    def test_rare_is_value_or_published_rate(self):
        got = L.rare_drops(cfg(), [DROP, {"name": "Scroll", "value": 10, "rate": 0.5}, {"name": "Junk", "value": 10, "rate": 40},
                                   {"name": "Unpriced", "value": 0, "rate": 0}, "nonsense"])
        self.assertEqual([d["name"] for d in got], ["Work Glove", "Scroll"])

    def test_ores_and_cheap_potions_are_never_rare(self):
        drop = lambda name, value, rate=0.5: {"name": name, "value": value, "rate": rate}
        got = L.rare_drops(cfg(), [drop("Gold Ore", 10), drop("Power Crystal Ore", 5e6), drop("Red Potion", 100), drop("Elixir", 49_999),
                                   drop("Power Elixir", 50_000), drop("Warrior Pill", 10), drop("Auto HP Potion Skill", 10), drop("Pillow", 10)])
        self.assertEqual([d["name"] for d in got], ["Power Elixir", "Auto HP Potion Skill", "Pillow"])

    def test_bow_and_crossbow_arrows_are_never_rare(self):
        drop = lambda name: {"name": name, "value": 5e6, "rate": 0.5}
        got = L.rare_drops(cfg(), [drop("Arrows for Bows"), drop("Bronze Arrows for Crossbows"), drop("Adamantium Arrows for Bows"),
                                   drop("Scroll for Bow for ATT"), drop("Maple Bow")])
        self.assertEqual([d["name"] for d in got], ["Scroll for Bow for ATT", "Maple Bow"])

    def test_card_look_follows_the_item_tab(self):
        from app import loot_cards as C
        for name, tab in (("Work Gloves", "Equip"), ("White Potion", "Use"), ("No Such Item", None)):
            self.assertEqual(L.drop_card_args("Sam", {**DROP, "name": name, "mob": ""})["tab"], tab)
        looks = {C.drop_card("Sam", "Thing", 1, "", "", "", None, tab=tab) for tab in C.THEMES}
        self.assertEqual(len(looks), len(C.THEMES))          # every tab draws its own card

    def test_player_picture(self):
        uid, asked = "123456789012345678", []
        users = {uid: {"id": uid, "avatar": "a" * 32}}
        w = L.Worker(cfg(), None, req=lambda m, p, json_body=None, png=None: users.get(p.rsplit("/", 1)[1]), fetch=lambda url: asked.append(url) or b"PNG")
        self.assertEqual(w.avatar(uid), b"PNG")
        users[uid]["avatar"] = None
        w.avatar(uid)
        self.assertEqual(asked, [f"{L.CDN}/avatars/{uid}/{'a' * 32}.png?size=128", f"{L.CDN}/embed/avatars/{(int(uid) >> 22) % 6}.png"])
        self.assertIsNone(w.avatar("../x"))
        self.assertIsNone(w.avatar("999"))                   # Discord has no such user
        from app import loot_cards as C
        plain = C.drop_card("Sam", "Thing", 1, "", "", "", None)
        self.assertEqual(C.drop_card("Sam", "Thing", 1, "", "", "", None, avatar_png=b"not a picture"), plain)


        db = DB()
        with db.connect() as conn:
            self.assertEqual(L.report(cfg(), conn, "NOBODY", [DROP], ["Snail"]), (False, []))
        self.assertEqual(db.species, set())

    def test_post_and_board_then_forget(self):
        db, sent = DB(), []

        def req(method, path, json_body=None, png=None):
            sent.append((method, path, json_body))
            return {"id": "M1"}
        w = L.Worker(cfg(), db.connect, req=req)
        with db.connect() as conn:
            linked, jobs = L.report(cfg(), conn, "C1", [DROP], ["snail", "Snail", "Not A Monster"])
        self.assertTrue(linked)
        self.assertEqual(db.species, {("C1", "Snail")})
        for j in jobs:
            w.handle(j)
        self.assertEqual(sent[0][:2], ("POST", "/channels/LOOT/messages"))
        self.assertIn("Sam\\*", sent[0][2]["content"])
        self.assertEqual(sent[0][2]["allowed_mentions"], {"parse": []})
        self.assertIn("Monster collection", sent[1][2]["content"])
        self.assertEqual(db.board[1]["message_id"], "M1")
        w.board_done_at = 0
        with db.connect() as conn:
            for j in L.forget(conn, "C1"):
                w.handle(j)
        self.assertEqual(db.species, set())
        self.assertIn(("PATCH", "/channels/LOOT/messages/M1"), [x[:2] for x in sent[2:]])                  # the collection board is redrawn

    def test_deleted_board_message_is_posted_again(self):
        db, sent = DB(), []
        db.board, db.species = {1: {"message_id": "OLD", "digest": ""}}, {("C1", "Snail")}

        def req(method, path, json_body=None, png=None):
            sent.append(method)
            if method == "PATCH":
                raise DL.DiscordError(404, "unknown message")
            return {"id": "NEW"}
        L.Worker(cfg(), db.connect, req=req).handle({"kind": "board"})
        self.assertEqual((sent, db.board[1]["message_id"]), (["PATCH", "POST", "PUT"], "NEW"))

    def test_kills_add_up_once_per_batch_and_only_changed_pages_are_redrawn(self):
        db, sent = DB(), []
        db.links["C2"] = "Kit"

        def req(method, path, json_body=None, png=None):
            sent.append(method)
            return {"id": "M%d" % len(sent)}
        with db.connect() as conn:
            for who, batch, n in (("C1", "a", 5), ("C1", "a", 5), ("C1", "b", 2), ("C2", "a", 9)):
                L.report(cfg(), conn, who, [], [], kills={"snail": n, "Nobody": 3}, batch=batch)
        self.assertEqual(db.kills, {("C1", "Snail"): 7, ("C2", "Snail"): 9})
        w = L.Worker(cfg(), db.connect, req=req)
        pages = -(-len(L.SPECIES) // L.PER_PAGE)
        w.handle({"kind": "kills"})
        self.assertEqual(sent.count("POST"), pages)
        self.assertEqual(sorted(db.board), list(range(2, pages + 2)))
        del sent[:]
        with db.connect() as conn:
            L.report(cfg(), conn, "C1", [], [], kills={"Snail": 4}, batch="c")
        w.kills_done_at = 0
        w.handle({"kind": "kills"})
        self.assertEqual(sent, ["PATCH"])

    def test_post_limit(self):
        db = DB()
        with db.connect() as conn:
            _l, jobs = L.report(cfg(), conn, "C1", [DROP], [], allow=lambda key: False)
        self.assertEqual(jobs, [])

    def test_browser_routes_need_the_browser_slot(self):
        db, client = DB(), TestClient(main.app)
        from app import memo
        tok = security.issue_session(main.settings.jwt_secret + ":web", "C1", "L1", "s" * 32, 1)
        desktop = security.issue_session(main.settings.jwt_secret, "C1", "L1", "h" * 64, 1)
        auth = lambda t: {"Authorization": "Bearer " + t}
        with mock.patch.multiple(main.settings, discord_bot_token="bt", discord_guild_id="1", discord_loot_channel_id="LOOT"), \
                mock.patch.object(main.db, "connect", db.connect), mock.patch.object(L, "_worker", [mock.Mock()]), \
                mock.patch.object(memo.web_slots, "holds", lambda connect, lid, sid: True):
            self.assertEqual(client.post("/v1/web/loot/report", json={}, headers=auth(desktop)).status_code, 401)
            r = client.post("/v1/web/loot/report", json={"kills": {"Snail": 3}, "batch": "a"}, headers=auth(tok))
            self.assertEqual((r.status_code, r.json()["linked"], db.kills), (200, True, {("C1", "Snail"): 3}))
            self.assertEqual(client.post("/v1/web/loot/forget", headers=auth(tok)).status_code, 200)

    def test_routes(self):
        db, client = DB(), TestClient(main.app)
        with mock.patch.multiple(main.settings, discord_bot_token="bt", discord_guild_id="1", discord_loot_channel_id=""):
            self.assertEqual(client.post("/v1/loot/report", json={}).status_code, 503)
        with mock.patch.multiple(main.settings, discord_bot_token="bt", discord_guild_id="1", discord_loot_channel_id="LOOT"), \
                mock.patch.object(main.db, "connect", db.connect), mock.patch.object(L, "_worker", [mock.Mock()]):
            self.assertEqual(client.post("/v1/loot/report", json={}).status_code, 401)
            tok = security.issue_session(main.settings.jwt_secret, "C1", "L1", "h" * 64, 1)
            r = client.post("/v1/loot/report", json={"species": ["Slime"]}, headers={"Authorization": "Bearer " + tok})
            self.assertEqual((r.status_code, r.json()["linked"]), (200, True))
            self.assertEqual(client.post("/v1/loot/forget", headers={"Authorization": "Bearer " + tok}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
