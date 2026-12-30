"""Repertoire gaps, the weekly summary, and backups that survive a restore."""
import datetime
import io
import json
import os
import sqlite3
import sys
import time
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_facelift import Case, pgn                            # noqa: E402
from test_training import wait                                 # noqa: E402
from backend import backup, me                                 # noqa: E402
from backend.api import Api                                    # noqa: E402
from backend.chess import START                                # noqa: E402


class Gaps(Case):
    def rep(self, color, *lines):
        self.lib.save_repertoire("My " + color, color, json.dumps({"lines": [
            {"moves": line.split(), "fen": START} for line in lines]}))

    def played(self, *games, me_white=True):
        text = "".join(pgn("Me" if me_white else "Them %d" % i, "Them %d" % i if me_white else "Me", moves, result=result)
                       for i, (moves, result) in enumerate(games))
        self.lib.add_games(text, collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me"]})
        self.call("POST", "me/index", {})
        wait(lambda: self.api.study.state["running"])

    def gaps(self, **query):
        return self.call("GET", "me/gaps", **query)

    def test_a_reply_i_have_met_and_not_prepared_comes_first(self):
        self.rep("w", "e4 e5 Nf3 Nc6 Bb5")
        self.played(("1. e4 d5 2. exd5 Qxd5 ", "0-1"), ("1. e4 d5 2. exd5 Nf6 ", "1/2-1/2"), ("1. e4 e5 2. Nf3 Nc6 3. Bb5 ", "1-0"))
        found = self.gaps()["gaps"]
        self.assertEqual((found[0]["reply"], found[0]["games"], found[0]["score_pct"], found[0]["moves"]),
                         ("d5", 2, 25.0, ["e4"]))
        self.assertNotIn("e5", [g["reply"] for g in found if g["moves"] == ["e4"]])
        # The Sicilian has not been met, and is common enough to be told about anyway.
        sicilian = next(g for g in found if g["reply"] == "c5" and g["moves"] == ["e4"])
        self.assertEqual(sicilian["games"], 0)
        self.assertGreater(sicilian["often"], 0.05)
        self.assertGreater(found.index(sicilian), 0)

    def test_another_repertoire_of_the_same_colour_covers_it(self):
        self.rep("w", "e4 e5 Nf3 Nc6 Bb5")
        self.rep("w", "e4 c5 Nf3 d6 d4")
        self.assertNotIn(("e4",), {tuple(g["moves"]) for g in self.gaps()["gaps"] if g["reply"] in ("c5", "e5")})

    def test_a_transposition_into_a_prepared_position_is_not_a_gap(self):
        self.rep("w", "d4 d5 c4 e6 Nc3", "d4 e6 c4 Nf6 Nc3")
        self.played(("1. d4 e6 2. c4 d5 3. Nc3 ", "1-0"), ("1. d4 e6 2. c4 d5 3. Nc3 ", "0-1"))
        self.assertFalse([g for g in self.gaps()["gaps"] if g["moves"] == ["d4", "e6", "c4"] and g["reply"] == "d5"])

    def test_the_end_of_a_line_is_a_gap_only_once_games_run_past_it(self):
        self.rep("b", "e4 c5")
        game = ("1. e4 c5 2. Nf3 d6 ", "0-1")
        self.played(game, game, me_white=False)
        self.assertFalse([g for g in self.gaps()["gaps"] if g["ends"]])
        self.lib.add_games("".join(pgn("Late %d" % i, "Me", *game[:1], result="0-1") for i in range(2)), collection="Mine")
        self.call("POST", "me/index", {})
        wait(lambda: self.api.study.state["running"])
        ends = [g for g in self.gaps()["gaps"] if g["ends"]]
        self.assertEqual([(g["reply"], g["color"]) for g in ends], [("Nf3", "b")])

    def test_setting_a_gap_aside_lasts_until_it_is_brought_back(self):
        self.rep("w", "e4 e5 Nf3")
        first = self.gaps()["gaps"][0]["id"]
        after = self.call("POST", "me/gaps", {"ignore": first})
        self.assertNotIn(first, [g["id"] for g in after["gaps"]])
        self.assertEqual(after["ignored"], 1)
        self.assertIn(first, [g["id"] for g in self.call("POST", "me/gaps", {"restore": True})["gaps"]])

    def test_editing_a_repertoire_closes_the_gap(self):
        self.rep("w", "e4 e5 Nf3")
        self.assertIn("c5", [g["reply"] for g in self.gaps()["gaps"] if g["moves"] == ["e4"]])
        self.rep("w", "e4 c5 Nf3")
        self.assertNotIn("c5", [g["reply"] for g in self.gaps()["gaps"] if g["moves"] == ["e4"]])

    def test_no_repertoire_and_broken_lines_are_quiet(self):
        self.assertEqual(self.gaps()["positions"], 0)
        self.rep("w", "e4 Ke7 Nf3")
        self.gaps()


class Week(Case):
    NOW = datetime.date(2026, 3, 11)                        # a Wednesday

    def test_last_week_against_the_one_before(self):
        def game(day, result, elo, opening="Sicilian Defense: Najdorf Variation"):
            return pgn("Me", "You", "1. e4 c5 2. Nf3 d6 ", date=day, result=result, WhiteElo=str(elo), TimeControl="300+0",
                       Site="https://lichess.org/g" + day.replace(".", ""), Opening=opening)
        self.lib.add_games(game("2026.02.25", "1-0", 1500) + game("2026.03.02", "0-1", 1492) +
                           game("2026.03.05", "0-1", 1484) + game("2026.03.08", "1/2-1/2", 1485) +
                           game("2026.03.10", "1-0", 1493), collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me"]})
        with mock.patch.object(me, "today", return_value=self.NOW):
            db = self.lib.connect()
            db.executemany("INSERT INTO activity VALUES (?,?,?)", [("2026-03-02", "puzzles", 12), ("2026-03-04", "lines", 3),
                                                                   ("2026-02-24", "puzzles", 5)])
            db.execute("INSERT INTO goal_days VALUES ('2026-03-02', 1)")
            db.commit()
            week = self.call("GET", "me/week")
            self.assertEqual((week["back"], week["first"], week["last"]), (1, "2026-03-02", "2026-03-08"))
            self.assertEqual((week["games"]["wins"], week["games"]["draws"], week["games"]["losses"]), (0, 1, 2))
            self.assertEqual(week["games_before"]["score_pct"], 100)
            self.assertEqual([(r["site"], r["rating"], r["change"]) for r in week["ratings"]], [("lichess", 1485, -15)])
            self.assertEqual((week["opening"]["name"], week["opening"]["games"]), ("Sicilian Defense", 3))
            self.assertTrue(week["opening"]["moves"])
            self.assertEqual((week["practice"], week["practice_before"]), ({"puzzles": 12, "lines": 3}, {"puzzles": 5}))
            self.assertEqual((week["days_active"], week["days_met"]), (2, 1))
            self.assertEqual(self.call("GET", "me/week", back="0")["games"]["wins"], 1)

    def lichess(self, ident, when, elo, change, result, white=True):
        side, other = ("White", "Black") if white else ("Black", "White")
        return pgn("Me" if white else ident, ident if white else "Me", "1. e4 e5 ", date=when[:10], result=result,
                   UTCDate=when[:10], UTCTime=when[11:], TimeControl="600+5", Site="https://lichess.org/" + ident,
                   **{side + "Elo": str(elo), other + "Elo": "1950", side + "RatingDiff": "%+d" % change})

    def test_one_win_after_a_losing_day_is_a_gain(self):
        # An account arrives newest first, so the later of two games on a day has the lower id.
        self.lib.add_games(self.lichess("aaaaaaaa", "2026.12.30 01:52:22", 1898, 21, "1-0") +
                           self.lichess("bbbbbbbb", "2026.09.14 01:45:06", 1905, -7, "1-0", white=False) +
                           self.lichess("cccccccc", "2026.09.14 01:43:59", 1914, -9, "1-0", white=False), collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me"]})
        with mock.patch.object(me, "today", return_value=datetime.date(2026, 12, 30)):
            week = self.call("GET", "me/week", back="0")
            self.assertEqual([(r["rating"], r["change"]) for r in week["ratings"]], [(1919, 21)])
            line = self.call("GET", "me/progress", speed="rapid")["ratings"][0]["points"]
        self.assertEqual([p["rating"] for p in line], [1898, 1919])
        self.assertEqual([g["at"][-8:] for g in self.call("GET", "me")["recent"]], ["01:52:22", "01:45:06", "01:43:59"])

    def test_the_linked_account_says_how_current_it_is(self):
        self.assertEqual((self.call("GET", "me/account")["linked"], self.call("GET", "me/account")["user"]), (False, None))
        self.lib.setting("lichess_token", "lip_secret")
        self.lib.setting("lichess_username", "Me")
        found = self.call("GET", "me/account")
        self.assertEqual((found["linked"], found["user"], found["saved"]), (True, "Me", None))
        self.assertNotIn("lip_", json.dumps(found))
        with mock.patch.object(self.api.sync, "sync"):
            self.call("POST", "sync", {"service": "chesscom", "user": "someone"})
            self.call("POST", "sync", {"service": "lichess", "user": "me"})
        self.api.sync.stop()
        self.assertEqual(self.call("GET", "me/account")["saved"]["user"], "me")

    def test_a_quiet_week_and_no_name_still_answer(self):
        self.assertEqual(self.call("GET", "me/week")["back"], 0)

    def test_puzzles_are_counted_by_theme(self):
        now = int(time.time())
        db = self.api.puzzles.connect()
        db.executemany("INSERT INTO attempts (id, won, rating, themes, at) VALUES ('x',?,1500,'fork short',?)",
                       [(1, now), (0, now), (0, now - 40 * 86400)])
        db.commit()
        db.close()
        found = self.call("GET", "me/week", back="0")["puzzles"]
        self.assertEqual((found["tried"], found["solved"]), (2, 1))
        self.assertIn({"theme": "fork", "tried": 2, "solved": 1}, found["themes"])


class Backup(Case):
    def make(self):
        self.call("POST", "backup", {})
        wait(lambda: self.api.backups.state["running"])
        self.assertIsNone(self.api.backups.state["error"])
        return self.api.backups.path(self.api.backups.state["name"])

    def test_a_round_trip_brings_everything_back(self):
        self.lib.add_games(pgn("Kept", "Game", "1. e4 e5 "), collection="Old")
        self.lib.save_repertoire("Kept lines", "w", "{}")
        self.lib.setting("lichess_token", "lip_secret_value")
        made = self.make()
        self.lib.add_games(pgn("Later", "Game", "1. d4 d5 "), collection="New")
        ready = self.call("POST", "backup/restore", {"name": os.path.basename(made)})
        self.assertEqual(ready["pending"]["games"], 1)
        self.assertEqual(self.lib.connect().execute("SELECT COUNT(*) FROM games").fetchone()[0], 2, "nothing moves yet")
        self.lib.close()
        before = backup.apply_pending(self.lib.dir)
        self.assertIsNone(backup.apply_pending(self.lib.dir), "once is enough")
        again = Api(self.lib.dir)
        try:
            rows = again.library.connect().execute("SELECT id, white FROM games").fetchall()
            self.assertEqual([r["white"] for r in rows], ["Kept"])
            self.assertIn("1. e4 e5", again.library.game_pgn(rows[0]["id"]))
            self.assertEqual(again.library.repertoires()[0]["name"], "Kept lines")
            self.assertEqual(again.library.setting("lichess_token"), "lip_secret_value", "still connected here")
        finally:
            again.library.close()
        with sqlite3.connect(os.path.join(before, "library.db")) as old:
            self.assertEqual(old.execute("SELECT COUNT(*) FROM games").fetchone()[0], 2, "the replaced library is kept")

    def test_the_token_never_travels(self):
        for token in ("lip_first_token", "lip_second_token"):
            self.lib.setting("lichess_token", token)
        with zipfile.ZipFile(self.make()) as bundle:
            for name in bundle.namelist():
                self.assertNotIn(b"lip_", bundle.read(name), name)

    def test_other_files_are_refused_and_leave_nothing_behind(self):
        def packed(files):
            held = io.BytesIO()
            with zipfile.ZipFile(held, "w") as bundle:
                for name, data in files.items():
                    bundle.writestr(name, data)
            held.seek(0)
            return held
        good = {backup.MANIFEST: json.dumps({"app": "Caissa", "format": 1}), "library.db": b""}
        with open(self.lib.db_path, "rb") as handle:
            good["library.db"] = handle.read()
        for bad in (io.BytesIO(b"not a zip"), packed({"library.db": "x"}), packed({**good, "library.db": "not a database"}),
                    packed({**good, "collections/../../escaped.pgn": "x"}), packed({**good, "webview/x": "x"}),
                    packed({**good, "/etc/x": "x"}), packed({**good, "collections\\..\\..\\x": "x"})):
            with self.assertRaises(ValueError):
                self.api.backups.stage(bad)
            self.assertIsNone(self.api.backups.pending())
            self.assertFalse(os.path.exists(os.path.join(self.lib.dir, backup.STAGING)))

    def test_an_interrupted_restore_is_finished_by_the_next_launch(self):
        self.lib.add_games(pgn("Kept", "Game"), collection="Old")
        self.api.backups.stage(self.make())
        self.lib.close()
        real, calls = os.rename, []

        def cut(old, new):
            calls.append(new)
            if ".restore" in old and len([c for c in calls if "before-restore" not in c]) == 2:
                raise KeyboardInterrupt
            return real(old, new)
        with mock.patch.object(backup.os, "rename", cut), self.assertRaises(KeyboardInterrupt):
            backup.apply_pending(self.lib.dir)
        backup.apply_pending(self.lib.dir)
        with sqlite3.connect(self.lib.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM games").fetchone()[0], 1)

    def test_a_library_that_cannot_be_moved_is_put_back(self):
        self.lib.add_games(pgn("Kept", "Game"), collection="Old")
        self.api.backups.stage(self.make())
        self.lib.close()
        real = os.rename

        def locked(old, new):
            if old.endswith("library.db") and "before-restore" in new:
                raise PermissionError(13, "in use")
            return real(old, new)
        with mock.patch.object(backup.os, "rename", locked), self.assertRaises(backup.NotRestored):
            backup.apply_pending(self.lib.dir)
        self.assertTrue(os.path.isfile(self.lib.db_path))
        self.assertTrue(os.listdir(os.path.join(self.lib.dir, "collections")))

    def test_cancel_and_delete(self):
        made = self.make()
        self.api.backups.stage(made)
        self.assertIsNone(self.call("DELETE", "backup/restore")["pending"])
        self.assertEqual(self.call("DELETE", "backup/" + os.path.basename(made))["backups"], [])
        with self.assertRaises(ValueError):
            self.api.backups.path("../library.db")


class Positions(Case):
    def setUp(self):
        super().setUp()
        self.lib.add_games(pgn("A", "B"), collection="Games")
        self.lib.add_games(pgn("C", "D", "1. d4 d5 "), collection="A study", kind="studies")

    def look(self):
        self.settle()
        found = self.call("GET", "positions")
        return found["games"], found["missing"]

    def test_one_button_reads_everything(self):
        self.assertEqual(self.look(), (2, 2))
        self.call("POST", "positions", {})
        self.assertEqual(self.look(), (2, 0))

    def test_a_game_on_two_shelves_is_one_game(self):
        self.lib.link_game(self.lib.connect().execute("SELECT id FROM games WHERE white='A'").fetchone()[0], "A study")
        self.assertEqual(self.look(), (2, 2))
        self.call("POST", "positions", {})
        self.assertEqual(self.look(), (2, 0))

    def test_games_and_studies_look_after_themselves_separately(self):
        self.call("PUT", "positions", {"games": False, "studies": False})
        self.call("POST", "positions/new", {})
        self.assertEqual(self.look(), (2, 2))
        self.call("PUT", "positions", {"studies": True})
        self.settle()
        left = [c["name"] for c in self.call("GET", "positions")["collections"] if c["missing"]]
        self.assertEqual(left, ["Games"])
        self.call("PUT", "positions", {"games": True})
        self.assertEqual(self.look(), (2, 0))

    def test_an_edited_game_is_read_again(self):
        self.call("POST", "positions", {})
        self.settle()
        ident = self.lib.connect().execute("SELECT id FROM games WHERE white='A'").fetchone()[0]
        self.lib.replace_game(ident, pgn("A", "B", "1. c4 e5 "))
        self.assertEqual(self.look(), (2, 1))
        self.call("POST", "positions/new", {})
        self.assertEqual(self.look(), (2, 0))

    def test_a_reference_base_is_left_out_for_good(self):
        db = self.lib.connect()
        with db:
            db.execute("INSERT INTO reference_bases VALUES (?,?,?,0,1)", (self.lib.collection("Games")["id"], "x.pgn", 1))
        self.call("POST", "positions", {})
        self.assertEqual(self.look(), (1, 0))
        self.assertEqual(self.lib.indexed_total(), 1)

    def test_a_huge_collection_waits_to_be_asked(self):
        with mock.patch("backend.positions.AUTO_LIMIT", 0):
            self.call("POST", "positions/new", {})
            self.assertEqual(self.look(), (2, 2))
        self.call("POST", "positions", {"collection": self.lib.collection("Games")["id"]})
        self.assertEqual(self.look(), (2, 1))

    def test_a_game_that_cannot_be_read_is_said_once_and_tried_again_on_request(self):
        self.lib.add_games(pgn("E", "F", "1. e4 e5 2. Ke4 "), collection="Broken")
        self.call("POST", "positions", {})
        self.settle()
        found = self.call("GET", "positions")
        self.assertEqual((found["missing"], found["unreadable"]), (0, 1))
        self.call("POST", "positions/new", {})
        self.assertFalse(self.api.study.state["running"])


if __name__ == "__main__":
    unittest.main()
