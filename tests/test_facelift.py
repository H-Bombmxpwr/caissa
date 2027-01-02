"""Paging, combined sorts, bulk actions, duplicates, material search, sync and puzzles."""
import io
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from backend.api import Api, ApiError                         # noqa: E402
from backend.engine import LiveAnalysis                       # noqa: E402
from backend.study import material_of, material_sides         # noqa: E402

LONG = ("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 "
        "8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 11. Nbd2 Bb7 ")


def pgn(white, black, moves="1. e4 e5 2. Nf3 Nc6 ", date="2020.01.01", result="1-0", **tags):
    extra = "".join('[%s "%s"]\n' % (k, v) for k, v in tags.items())
    return ('[Event "Test"]\n[White "%s"]\n[Black "%s"]\n[Date "%s"]\n[Result "%s"]\n%s\n%s%s\n\n'
            % (white, black, date, result, extra, moves, result))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.api = Api(self.tmp.name)
        self.lib = self.api.library

    def tearDown(self):
        self.settle()
        self.api.sync.stop()
        self.api.autoimport.stop()
        self.api.live.stop()
        self.lib.close()
        self.tmp.cleanup()

    def settle(self):
        for _ in range(500):                                # indexing that an import started by itself
            if not self.api.study.state["running"]:
                return
            time.sleep(.01)

    def call(self, method, path, body=None, **query):
        return self.api.handle(method, "/api/" + path, query, body)[1]

    def index(self, collection):
        self.api.study.index(collection)
        for _ in range(200):
            if not self.api.study.state["running"]:
                return
            time.sleep(0.02)
        self.fail("indexing did not finish")


class Listing(Case):
    def test_sort_reverses_and_combines(self):
        self.lib.add_games(pgn("Beta", "X", date="2020.01.01") + pgn("alpha", "Y", date="2021.01.01")
                           + pgn("Beta", "Z", date="2022.01.01"))
        def black(sort):
            return [g["black"] for g in self.lib.search(sort=sort)["games"]]
        self.assertEqual(black("white,-date"), ["Y", "X", "Z"])      # -date is oldest first
        self.assertEqual(black("white,date"), ["Y", "Z", "X"])
        self.assertEqual(black("-white,date"), ["Z", "X", "Y"])
        self.assertEqual(black("nonsense"), black("date"))

    def test_every_sort_pages_without_repeats(self):
        self.lib.add_games("".join(pgn("Same", "P%02d" % i, "1. e4 e5 2. Nf3 Nc6 3. a%d " % (3 + i % 2))
                                   for i in range(30)))
        for name in self.lib.SORTS:
            for sort in (name, "-" + name):
                seen = [g["id"] for start in range(0, 30, 7)
                        for g in self.lib.search(sort=sort, limit=7, offset=start)["games"]]
                self.assertEqual(len(set(seen)), 30, sort)

    def test_a_deep_page_matches_the_same_rows_read_from_the_top(self):
        text = lambda tag, n: "".join(pgn("W%03d" % (i * 7 % 400), tag + str(i), date="20%02d.01.01" % (i % 20))
                                      for i in range(n))
        added = self.lib.add_games(text("g", 1300), collection="Played")
        self.assertEqual(added["added"], 1300)
        kinds = [dict(), dict(kind="games")]
        for step in range(3):
            if step == 1:                                   # another kind of collection exists
                self.lib.ensure_collection("Notes", "studies")
                self.lib.add_games(text("s", 40), collection="Notes")
            if step == 2:                                   # and one of its games is linked here
                played, note = self.lib.collection("Played")["id"], self.lib.search(collection="Notes")["games"][0]["id"]
                self.lib.connect().execute("INSERT INTO game_collections VALUES (?,?,0)", (note, played))
                self.lib.connect().commit()
            for scope in kinds + [dict(kind="games", collection="Played"), dict(kind="games", white="W")]:
                for sort in ("white", "-date", "white,-date", "event"):
                    ids = lambda **k: [g["id"] for g in self.lib.search(sort=sort, count="none", **scope, **k)["games"]]
                    with self.subTest(step=step, scope=scope, sort=sort):
                        self.assertEqual(ids(limit=50, offset=1200), ids(limit=1250)[1200:])
                        self.assertEqual(len(ids(limit=50, offset=1200)), 50)

    def test_count_can_be_skipped_or_asked_alone(self):
        self.lib.add_games(pgn("A", "B") + pgn("C", "D"))
        self.assertIsNone(self.call("GET", "games", count="none", q="A")["total"])
        only = self.call("GET", "games", count="only", kind="games")
        self.assertEqual((only["total"], only["games"]), (2, []))

    def test_speed_filter_takes_several(self):
        self.lib.add_games(pgn("A", "B", TimeControl="180+0") + pgn("C", "D", TimeControl="60+0")
                           + pgn("E", "F", TimeControl="5400+30"))
        found = self.call("GET", "games", speed="blitz,bullet")
        self.assertEqual({g["white"] for g in found["games"]}, {"A", "C"})


class Bulk(Case):
    def setUp(self):
        super().setUp()
        self.lib.add_games(pgn("A", "B") + pgn("C", "D") + pgn("E", "F"), collection="One")
        self.ids = [g["id"] for g in self.lib.search(sort="white")["games"]]

    def bulk(self, **body):
        return self.call("POST", "games/bulk", body)

    def test_tag_and_untag(self):
        self.bulk(action="tag", ids=self.ids[:2], tags=["prep", " "])
        self.assertEqual(self.lib.search(tag="prep")["total"], 2)
        self.bulk(action="untag", ids=self.ids[:1], tags=["prep"])
        self.assertEqual(self.lib.search(tag="prep")["total"], 1)

    def test_link_lists_the_game_twice_but_keeps_one(self):
        self.assertEqual(self.bulk(action="link", ids=self.ids, collection="Two")["linked"], 3)
        self.assertEqual(self.lib.search(collection="Two")["total"], 3)
        self.assertEqual(self.lib.search()["total"], 3)

    def test_moved_games_outlive_their_old_collection(self):
        self.bulk(action="link", ids=self.ids[:1], collection="Two")
        self.assertEqual(self.bulk(action="move", ids=self.ids[:2], collection="Two")["moved"], 2)
        self.assertEqual(self.lib.search(collection="Two")["total"], 2)
        self.lib.delete_collection("One", remove_files=True)
        self.assertIn('[White "A"]', self.lib.game_pgn(self.ids[0]))

    def test_filters_select_everything_that_matches(self):
        out = self.bulk(action="export", filters={"white": "C", "kind": "games"})
        self.assertEqual(out["games"], 1)
        self.assertIn('[White "C"]', out["pgn"])
        out = self.bulk(action="export", filters={"kind": "games"}, **{"except": self.ids[:1]})
        self.assertEqual(out["games"], 2)

    def test_delete_refuses_a_stale_count(self):
        with self.assertRaises(ApiError):
            self.bulk(action="delete", filters={"collection": "One"}, expected=2)
        self.assertEqual(self.bulk(action="delete", filters={"collection": "One"}, expected=3)["deleted"], 3)

    def test_nothing_selected_and_unknown_filter_are_refused(self):
        with self.assertRaises(ApiError):
            self.bulk(action="delete", ids=[])
        with self.assertRaises(ApiError):
            self.bulk(action="delete", filters={"anything": "1"})


class Duplicates(Case):
    def test_same_game_from_two_sources(self):
        self.lib.add_games(pgn("Kasparov, Garry", "Karpov, Anatoly", LONG, "1985.09.03"))
        self.lib.add_games(pgn("Kasparov,G", "Karpov,A", LONG + "{a note} ", "1985.??.??"))
        self.lib.add_games(pgn("Kasparov,G", "Karpov,A", LONG, "1986.09.03"))      # another year
        self.lib.add_games(pgn("Short", "Draw") + pgn("Short, B", "Draw, C"))       # too short to tell
        out = self.call("GET", "games/duplicates")
        self.assertEqual((out["total_groups"], out["extra"]), (1, 1))
        self.assertTrue(out["groups"][0]["keep"]["has_annotations"])


class Material(Case):
    def test_signatures(self):
        self.assertEqual(material_of(list("KRPPkrp")), "KRPPvKRP")
        self.assertEqual(material_sides("krp v kr"), ("KRPvKR", "KRvKRP"))
        self.assertEqual(material_sides("R+P vs R")[0], "KRPvKR")
        for bad in ("rook ending", "KX v K", ""):
            with self.assertRaises(ValueError):
                material_sides(bad)

    def test_search_finds_an_ending_from_either_side(self):
        start = "4k3/8/8/8/8/8/r3P3/R3K3 w - - 0 1"
        self.lib.add_games('[White "End"]\n[Black "Game"]\n[SetUp "1"]\n[FEN "%s"]\n[Result "*"]\n\n'
                           '1. Rxa2 Kd7 2. Kd2 Kd6 *' % start, collection="E")
        self.index("E")
        for text in ("KRP v K", "K v KRP"):
            self.assertEqual(self.call("GET", "games", material=text)["total"], 1, text)
        self.assertEqual(self.call("GET", "games", material="KR v KR")["total"], 0)

    def test_older_indexes_are_filled_in(self):
        self.lib.add_games(pgn("A", "B"), collection="E")
        self.index("E")
        with self.lib.connect() as db:
            db.execute("DELETE FROM material_games")
        self.index("E")
        self.assertEqual(self.api.study.state["done"], 1)
        self.index("E")
        self.assertEqual(self.api.study.state["done"], 0)


class Sync(Case):
    def add(self, **body):
        with mock.patch.object(self.api.sync, "sync"):
            return self.call("POST", "sync", dict({"service": "lichess", "user": "me"}, **body))

    def test_second_run_asks_only_for_what_is_new(self):
        self.add()
        asked = []

        def fetch(library, user, collection, token=None, since=None, progress=None):
            asked.append(since)
            return library.add_games(pgn("me", "you%d" % len(asked)), collection)
        with mock.patch("backend.sync.lichess.import_all_user_games", fetch), \
                mock.patch("backend.sync.lichess.count_user_games", return_value=1):
            self.api.sync.run()
            self.api.sync.run()
        self.assertIsNone(asked[0])
        self.assertLess(abs(asked[1] / 1000 - (time.time() - 7200)), 60)
        self.assertEqual(self.lib.search(collection="me (lichess)")["total"], 2)

    def test_a_sync_with_nothing_new_still_indexes_what_is_there(self):
        self.lib.add_games(pgn("me", "you"), "me (lichess)")
        self.add()
        with mock.patch("backend.sync.lichess.import_all_user_games", return_value={"added": 0}), \
                mock.patch("backend.sync.lichess.count_user_games", return_value=1):
            self.api.sync.run()
        self.settle()
        self.assertEqual(self.lib.connect().execute("SELECT COUNT(*) FROM indexed_games").fetchone()[0], 1)

    def test_failure_is_reported_and_leaves_the_cursor(self):
        self.add(service="chesscom", history="month")
        before = self.api.sync.accounts()[0]["cursor"]
        with mock.patch("backend.sync.importers.chesscom", side_effect=OSError("offline")):
            self.api.sync.run()
        account = self.api.sync.accounts()[0]
        self.assertEqual((account["cursor"], account["last_error"]), (before, "offline"))
        self.assertFalse(self.api.import_lock.locked())

    def test_bad_and_repeated_accounts_are_refused(self):
        self.add()
        for body in ({}, {"user": "ME"}, {"user": "a/b"}, {"service": "icc"}):
            with self.assertRaises((ApiError, ValueError)):
                self.add(**body)
        self.assertEqual(self.call("DELETE", "sync/" + self.api.sync.accounts()[0]["id"])["accounts"], [])


CSV = "PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n" + "".join(
    "p%03d,8/8/8/8/8/5k2/8/7K w - - 0 1,h1g1 f3g3,%d,80,%d,900,%s,https://lichess.org/x,\n"
    % (i, 1000 + i * 10, 20 if i == 0 else 95, "fork short" if i % 2 else "pin") for i in range(100))


class PuzzleSet(Case):
    def setUp(self):
        super().setUp()
        self.api.puzzles.load(io.StringIO(CSV), 80)

    def test_load_stops_at_the_wanted_count_and_drops_poor_ones(self):
        status = self.call("GET", "puzzles")
        self.assertEqual((status["puzzles"], status["rating"]), (80, 1800))
        self.assertEqual({t["theme"] for t in status["themes"]}, {"fork", "short", "pin"})

    def test_next_is_near_the_rating_and_on_theme(self):
        for _ in range(20):
            puzzle = self.call("GET", "puzzles/next", theme="pin")["puzzle"]
            self.assertIn("pin", puzzle["themes"])
            self.assertLessEqual(abs(puzzle["rating"] - 1800), 300)

    def test_rating_moves_once_per_puzzle_and_failures_come_back(self):
        lost = self.call("POST", "puzzles/result", {"id": "p050", "won": False})
        self.assertLess(lost["change"], 0)
        self.assertEqual(self.call("GET", "puzzles/retry")["puzzle"]["id"], "p050")
        again = self.call("POST", "puzzles/result", {"id": "p050", "won": True})
        self.assertEqual((again["change"], again["to_retry"], again["streak"]), (0, 0, 1))
        self.assertIsNone(self.call("GET", "puzzles/retry")["puzzle"])

    def test_solved_puzzles_do_not_return(self):
        for _ in range(80):
            puzzle = self.call("GET", "puzzles/next")["puzzle"]
            self.call("POST", "puzzles/result", {"id": puzzle["id"], "won": True, "rated": False})
        self.assertIsNone(self.call("GET", "puzzles/next")["puzzle"])


class Live(unittest.TestCase):
    def test_moving_on_keeps_the_same_engine_process(self):
        live = LiveAnalysis()
        if not live.engine.available():
            self.skipTest("Stockfish is not bundled")
        try:
            live.start("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 1)
            pid = live.engine.proc.pid
            for fen in ("8/8/8/8/8/5k2/8/7K w - - 0 1", "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"):
                state = live.start(fen, 2)
                self.assertEqual((live.engine.proc.pid, state["fen"]), (pid, fen))
            for _ in range(100):
                if live.status()["lines"]:
                    break
                time.sleep(0.02)
            self.assertTrue(live.status()["lines"])
            live.halt()
            self.assertFalse(live.status()["running"])
        finally:
            live.stop()
        self.assertIsNone(live.engine.proc)


if __name__ == "__main__":
    unittest.main()
