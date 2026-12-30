"""Master games, goals and streaks, study sync, books, own puzzles, suggestions and the prep plan."""
import base64
import datetime
import io
import json
import os
import sys
import threading
import time
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_facelift import Case, LONG, pgn                      # noqa: E402
from backend import me                       # noqa: E402
from backend.api import ApiError                               # noqa: E402

NAJDORF = "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 "
# The same position by a different road: 2...a6 first, d6 later.
OTHER_ROAD = "1. e4 c5 2. Nf3 a6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 d6 "
PAGE = ('<a href="players/Tal.zip">Tal.pgn</a></td><td>Mikhail Tal, 6 games</td>'
        '<a href="players/PolgarJ.zip">PolgarJ.pgn</a></td><td>Judit Polgar, 2 games</td>')


def wait(running, seconds=20):
    end = time.time() + seconds
    while running():
        if time.time() > end:
            raise AssertionError("still running")
        time.sleep(0.02)


class MasterGames(Case):
    def setUp(self):
        super().setUp()
        archive = "".join([
            pgn("Tal,M", "Smyslov,V", NAJDORF + "6. Bg5 e6 7. f4 Be7 ", "1959.01.01"),
            pgn("Tal,M", "Petrosian,T", NAJDORF + "6. Bg5 e6 7. f4 Be7 ", "1960.01.01"),
            pgn("Tal,M", "Olafsson,F", OTHER_ROAD + "6. Bg5 e6 7. f4 Qc7 ", "1961.01.01", "1/2-1/2"),
            pgn("Fischer,R", "Tal,M", NAJDORF + "6. Bc4 e6 ", "1959.10.01"),
            pgn("Tal,M", "Botvinnik,M", LONG, "1960.03.01"),
            pgn("Tal,M", "Benko,P", "1. d4 Nf6 2. c4 g6 3. Nc3 d5 ", "1962.03.01")])
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("Tal.pgn", archive)
        self.asked = []

        def get(url, *_args, **_kw):
            self.asked.append(url)
            return PAGE.encode() if url.endswith(".html") else packed.getvalue()
        self.api.masters.get = get

    def fetch(self, **body):
        self.call("POST", "masters/fetch", {"player": "Mikhail Tal", **body})
        wait(lambda: self.api.masters.job["running"])
        self.assertIsNone(self.api.masters.job["error"])
        return self.api.masters.job["result"]

    def test_games_reach_the_opening_by_any_move_order(self):
        out = self.fetch(opening="Najdorf")
        self.assertEqual((out["games"], out["white"], out["black"]), (4, 3, 1))
        self.assertEqual(out["name"], "Masters / Mikhail Tal / Sicilian Defense: Najdorf Variation")
        # The collection is ready for the explorer, and a second opening is not a second download.
        tree = self.call("GET", "tree/position", collection=str(out["collection"]), player=out["player"], color="w")
        self.assertEqual(tree["totals"]["games"], 3)
        self.assertEqual(self.fetch(opening="Najdorf", color="b")["games"], 1)
        self.assertEqual(sum(u.endswith(".zip") for u in self.asked), 1)

    def test_an_opening_that_became_another_is_left_out(self):
        self.call("POST", "masters/fetch", {"player": "Mikhail Tal", "opening": "King's Indian Defense"})
        wait(lambda: self.api.masters.job["running"])
        self.assertTrue(self.api.masters.job["error"], "the only candidate is a Gruenfeld")

    def test_lines_follow_their_choice_and_end_on_it(self):
        out = self.fetch(opening="Najdorf")
        found = self.call("GET", "masters/lines", collection=out["collection"], player=out["player"], color="w")
        self.assertEqual(found["games"], 3)
        for line in found["lines"]:
            self.assertEqual(len(line["moves"]) % 2, 1, "White's line ends on White's move")
        self.assertTrue(any("Bg5" in line["moves"] for line in found["lines"]))

    def test_compare_finds_where_i_leave_their_moves(self):
        out = self.fetch(opening="Najdorf")
        with self.assertRaises(ValueError):
            self.api.masters.compare(out["collection"], out["player"], [])
        self.lib.add_games(pgn("Me", "You", NAJDORF + "6. h3 e5 "), collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me"]})
        found = self.call("GET", "masters/compare", collection=out["collection"], player=out["player"])
        self.assertEqual(found["departures"][0]["mine"][0]["san"], "h3")
        self.assertEqual(found["departures"][0]["theirs"][0]["san"], "Bg5")

    def test_unknown_player_and_no_games_say_so(self):
        for body in ({"player": "Nobody Atall"}, {"player": "Mikhail Tal", "opening": "zzz"}):
            with self.assertRaises((ApiError, ValueError)):
                self.api.masters.start(body)


class Suggestions(Case):
    def options(self, kind, q):
        return [o["value"] for o in self.call("GET", "suggest", kind=kind, q=q)["options"]]

    def test_every_field_answers_as_it_is_typed(self):
        self.lib.add_games(pgn("Fischer, Robert", "Spassky, Boris", Annotator="Kmoch") +
                           pgn("Fischer, Robert", "Tal, Mikhail", "1. d4 d5 "), collection="Sixties")
        self.assertEqual(self.options("player", "fis"), ["Fischer, Robert"])
        self.assertEqual(self.options("player", "mikh"), ["Tal, Mikhail"])
        self.assertEqual(self.options("annotator", "km"), ["Kmoch"])
        self.assertEqual(self.options("event", "te"), ["Test"])
        self.assertEqual(self.options("collection", "six"), ["Sixties"])
        self.assertIn("Sicilian Defense: Najdorf Variation", self.options("opening", "najd"))
        with self.assertRaises(ApiError):
            self.options("password", "x")

    def test_one_box_finds_everything_without_going_online(self):
        self.lib.add_games(pgn("Fischer, Robert", "Spassky, Boris"), collection="Fischer games")
        with mock.patch.object(self.api.masters, "get", side_effect=AssertionError("went online")):
            found = self.call("GET", "find", q="fischer")
        self.assertEqual(found["players"][0]["value"], "Fischer, Robert")
        self.assertEqual(found["collections"][0]["name"], "Fischer games")
        self.assertEqual(found["games"][0]["black"], "Spassky, Boris")
        with mock.patch.object(self.lib, "is_large", return_value=True):
            self.assertEqual(len(self.call("GET", "find", q="fischer")["games"]), 1)
            self.assertEqual(self.options("player", "fis"), ["Fischer, Robert"])


class GoalsAndStreaks(Case):
    def on(self, day, *kinds):
        with mock.patch.object(me, "today", return_value=day):
            for kind in kinds:
                self.api.me.did(kind)

    def streak(self, day):
        with mock.patch.object(me, "today", return_value=day):
            return self.api.me.streak()

    def test_a_streak_survives_the_rest_days_it_was_given_and_no_more(self):
        first = datetime.date(2026, 3, 2)
        day = lambda n: first + datetime.timedelta(days=n)
        for n in (0, 1, 2, 4, 5):
            self.on(day(n), "puzzles")
        self.assertEqual(self.streak(day(5))["current"], 5)
        self.assertTrue(self.streak(day(5))["today"])
        # Not having played yet today breaks nothing.
        self.assertEqual(self.streak(day(6))["current"], 5)
        self.assertEqual(self.streak(day(9))["current"], 0)
        self.assertEqual(self.streak(day(9))["best"], 5)
        self.call("PUT", "me/goals", {"rest_days": 0})
        self.assertEqual(self.streak(day(5))["current"], 2)

    def test_whole_plan_streaks_need_the_whole_plan(self):
        self.call("PUT", "me/goals", {"daily": {"puzzles": 2, "lines": 0, "reviews": 0}, "counts": "goal"})
        today = datetime.date.today()
        self.on(today, "puzzles")
        self.assertFalse(self.streak(today)["today"])
        self.on(today, "puzzles")
        self.assertTrue(self.streak(today)["today"])

    def test_goals_are_checked(self):
        with self.assertRaises(ValueError):
            self.api.me.set_goals({"daily": {k: 0 for k in me.KINDS}})
        with self.assertRaises(ValueError):
            self.api.me.did("winning")

    def test_overview_path_and_endgames(self):
        out = self.call("GET", "me")
        self.assertEqual(out["path"]["current"], "foundations")
        self.call("POST", "me/endgames", {"id": "lucena", "won": True, "moves": 12})
        self.call("POST", "me/endgames", {"id": "lucena", "won": True, "moves": 9})
        self.call("POST", "me/endgames", {"id": "philidor", "won": False})
        got = self.call("GET", "me/endgames")["results"]
        self.assertEqual((got["lucena"]["best"], got["lucena"]["solved"], got["philidor"]["solved"]), (9, 2, 0))
        self.lib.save_repertoire("Mine", "w", json.dumps({"lines": [
            {"moves": ["e4"], "due": 0, "successes": 0}, {"moves": ["d4"], "due": 4e12, "successes": 3}]}))
        got = self.call("GET", "me")["measures"]
        self.assertEqual((got["endgames_beaten"], got["lines"], got["lines_due"], got["lines_learned"]), (1, 2, 1, 1))

    def test_progress_reads_my_games_from_my_side(self):
        for n, (white, black, result) in enumerate((("Me", "A", "1-0"), ("B", "Me", "1-0"), ("Me", "C", "1/2-1/2"))):
            self.lib.add_games(pgn(white, black, LONG, "2024.0%d.10" % (n + 1), result, WhiteElo=1500 + n, BlackElo=1600 + n,
                                   TimeControl="180+0", Site="https://lichess.org/x%d" % n), collection="Mine")
        self.assertEqual(self.call("GET", "me/progress")["games"], 0)
        self.call("PUT", "me/names", {"names": ["Me"]})
        out = self.call("GET", "me/progress")
        self.assertEqual((out["speed"], out["totals"]["wins"], out["totals"]["draws"], out["totals"]["losses"]),
                         ("blitz", 1, 1, 1))
        self.assertEqual([p["rating"] for p in out["ratings"][0]["points"]], [1500, 1601, 1502])
        spanish = next(o for o in out["openings"] if o["color"] == "w")
        self.assertEqual(spanish["name"], "Ruy Lopez")
        self.assertEqual(spanish["moves"][-1], "Bb5")

    def test_my_tree_covers_every_name_exactly(self):
        self.lib.add_games(pgn("Me", "A") + pgn("B", "me2") + pgn("Mercedes", "C"), collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me", "me2"]})
        self.assertEqual(self.call("GET", "me/index")["games"], 2)
        self.call("POST", "me/index", {})
        wait(lambda: self.api.study.state["running"])
        out = self.call("GET", "tree/position", me="1")
        self.assertEqual((out["totals"]["games"], out["totals"]["wins"]), (2, 1))
        self.assertEqual(self.call("GET", "me/index")["games"], 0)


class StudySync(Case):
    def setUp(self):
        super().setUp()
        self.lib.setting("lichess_token", "lip_x")
        self.remote = {"aaaa": ["Endgames", 100, {"c1": "1. e4 e5 ", "c2": "1. d4 d5 "}],
                       "bbbb": ["Endgames", 100, {"c3": "1. c4 e5 "}]}
        self.read = []
        source = mock.Mock()
        source.account.return_value = {"username": "me"}
        source.studies.side_effect = lambda user, token: [
            {"id": k, "name": v[0], "updated_at": v[1]} for k, v in self.remote.items()]

        def study(ident, token):
            self.read.append(ident)
            self.assertEqual(token, "lip_x", "private studies need the token")
            return "\n\n".join(pgn("?", "?", moves, result="*", StudyName=self.remote[ident][0], ChapterName=c,
                                   ChapterURL="https://lichess.org/study/%s/%s" % (ident, c))
                               for c, moves in self.remote[ident][2].items())
        source.study_pgn.side_effect = study
        self.api.study_sync.source = source

    def sync(self):
        self.read.clear()
        self.call("POST", "lichess/studies/sync", {})
        wait(lambda: self.api.study_sync.state["running"])
        self.assertIsNone(self.api.study_sync.state["error"])
        return self.api.study_sync.state["result"]

    def chapter(self, url):
        row = self.lib.connect().execute("SELECT game_id FROM lichess_chapters WHERE url LIKE ?", ("%" + url,)).fetchone()
        return row[0]

    def test_every_study_arrives_once_in_a_collection_of_its_own(self):
        out = self.sync()
        self.assertEqual((out["studies"], out["added"]), (2, 3))
        status = self.call("GET", "lichess/studies/sync")
        self.assertEqual(sorted(s["collection"] for s in status["studies"]), ["Endgames", "Endgames (2)"])
        self.assertEqual(sorted(s["chapters"] for s in status["studies"]), [1, 2])
        self.assertIn("Lichess studies", [f["name"] for f in self.api.study.folders()["folders"]])
        again = self.sync()
        self.assertEqual((again["studies"], again["added"], self.read), (0, 0, []))

    def test_changes_there_arrive_and_edits_here_survive(self):
        self.sync()
        mine = self.chapter("c1")
        self.lib.replace_game(mine, pgn("?", "?", "1. e4 {my note} e5 ", result="*"))
        self.remote["aaaa"] = ["Endgames", 200, {"c1": "1. e4 c5 ", "c2": "1. d4 Nf6 ", "c9": "1. f4 "}]
        out = self.sync()
        self.assertEqual((out["added"], out["updated"], out["kept"], self.read), (1, 1, 1, ["aaaa"]))
        self.assertIn("my note", self.lib.game_pgn(mine))
        self.assertIn("Nf6", self.lib.game_pgn(self.chapter("c2")))

    def test_a_broken_study_does_not_stop_the_rest(self):
        good = self.api.study_sync.source.study_pgn.side_effect

        def flaky(ident, token):
            if ident == "aaaa":
                raise ConnectionError("no")
            return good(ident, token)
        self.api.study_sync.source.study_pgn.side_effect = flaky
        out = self.sync()
        self.assertEqual((out["studies"], [f["name"] for f in out["failed"]]), (1, ["Endgames"]))

    def test_it_waits_for_another_import_and_then_brings_everything(self):
        with self.api.import_lock:
            self.call("POST", "lichess/studies/sync", {})
            wait(lambda: not self.api.study_sync.state.get("waiting"))
            self.assertEqual(self.read, [], "lichess allows one export at a time")
        wait(lambda: self.api.study_sync.state["running"])
        self.assertEqual((self.api.study_sync.state["result"]["studies"], self.api.study_sync.state["waiting"]), (2, False))

    def searchable(self):
        self.settle()
        return self.lib.connect().execute("SELECT COUNT(*) FROM indexed_games").fetchone()[0]

    def test_studies_are_searchable_as_they_arrive(self):
        self.sync()
        self.assertEqual(self.searchable(), 3)
        # A chapter that changed there is found by its new moves, not its old ones.
        self.remote["bbbb"] = ["Endgames", 200, {"c3": "1. f4 e5 "}]
        self.sync()
        self.assertEqual(self.searchable(), 3)
        moves = {m["san"] for m in self.api.study.position("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")["moves"]}
        self.assertEqual(moves, {"e4", "d4", "f4"})

    def test_indexing_can_be_declined_and_asked_for_later(self):
        self.call("PUT", "lichess/studies/sync", {"index": False})
        self.sync()
        self.assertEqual(self.searchable(), 0)
        status = self.call("GET", "lichess/studies/sync")
        self.assertEqual((status["index"], status["unindexed"], status["automatic"]), (False, 3, False))
        self.call("PUT", "lichess/studies/sync", {"index": True})
        self.assertEqual(self.searchable(), 3)
        self.assertEqual(self.call("GET", "lichess/studies/sync")["unindexed"], 0)

    def test_studies_wait_for_an_index_already_running(self):
        self.lib.add_games(pgn("A", "B"), collection="Games")
        self.call("PUT", "lichess/studies/sync", {"index": False})
        self.sync()
        hold = threading.Event()
        real = self.api.study._index_games
        with mock.patch.object(self.api.study, "_index_games", lambda *a: (hold.wait(10), real(*a))):
            self.api.study.index("Games")
            self.call("PUT", "lichess/studies/sync", {"index": True})
            self.assertTrue(self.api.study.index("Games")["running"], "asked twice, queued once")
            hold.set()
            self.assertEqual(self.searchable(), 4)

    def test_a_chapter_that_cannot_be_replayed_is_tried_once(self):
        self.remote["bbbb"][2]["c3"] = "1. e4 e5 2. Ke4 "
        self.sync()
        self.assertEqual(self.searchable(), 2)
        self.assertEqual(self.call("GET", "lichess/studies/sync")["unindexed"], 0)
        self.assertFalse(self.api.study.index_later([c["id"] for c in self.lib.collections()], "again"))

    def test_it_needs_an_account(self):
        self.lib.setting("lichess_token", "")
        with self.assertRaises(ApiError):
            self.call("POST", "lichess/studies/sync", {})


class Books(Case):
    PDF = b"%PDF-1.4\n<</Type/Pages/Kids[]/Count 212>>\n%%EOF"

    def test_shelf_notes_and_removal(self):
        book = self.call("POST", "books", {"title": "My System", "data": base64.b64encode(self.PDF).decode()})["id"]
        path = self.api.books.file(book)
        self.assertEqual(self.call("GET", "books")["books"][0]["pages"], 212)
        self.call("PUT", "books/%d" % book, {"page": 40, "author": "Nimzowitsch"})
        with self.assertRaises((ApiError, ValueError)):
            self.api.books.add_note(book, {"page": 40, "note": "  "})
        notes = self.call("POST", "books/%d/notes" % book, {"page": 40, "note": "Blockade", "fen": "8/8/8/8/8/8/8/K1k5 w - - 0 1"})["notes"]
        self.assertEqual((notes[0]["page"], notes[0]["note"]), (40, "Blockade"))
        got = self.call("GET", "books")["books"][0]
        self.assertEqual((got["author"], got["page"], got["notes"]), ("Nimzowitsch", 40, 1))
        self.call("DELETE", "books/%d" % book)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.call("GET", "books")["books"], [])


class OwnPuzzles(Case):
    def test_missed_moves_with_one_answer_become_puzzles_that_come_back(self):
        self.lib.add_games(pgn("Me", "You", "1. e4 {[%eval 0.3]} e5 {[%eval 0.3]} 2. Nf3 {[%eval 0.3]} f6 {[%eval 1.5]} "
                               "3. Nxe5 {[%eval 0.9]} fxe5 {[%eval 6.0]} 4. d3 {[%eval 0.0]} Nc6 {[%eval 0.0]} 5. Be2 {[%eval 0.0]} "
                               "Nf6 {[%eval 0.0]} 6. O-O {[%eval 0.0]} d5 {[%eval 0.0]} 7. exd5 {[%eval 0.0]} Nxd5 {[%eval 0.0]} "
                               "8. Nc3 {[%eval 0.0]} Be6 {[%eval 0.0]} "), collection="Mine")
        self.call("PUT", "me/names", {"names": ["Me"]})
        engine = mock.Mock()
        engine.available.return_value = True
        # Qh5+ is far better than anything else, and after it there is no single best move.
        lines = iter([{"lines": [{"cp": 600, "pv": ["d1h5"]}, {"cp": 0, "pv": ["d2d4"]}]},
                      {"lines": [{"cp": 600, "pv": ["h5e5"]}, {"cp": 590, "pv": ["h5h4"]}]}])
        engine.analyze.side_effect = lambda fen, **kw: next(lines) if kw.get("multipv") else {"bestmove": "e8e7", "lines": []}
        self.api.mine.engine = engine
        self.call("POST", "puzzles/mine/scan", {})
        wait(lambda: self.api.mine.state["running"])
        self.assertIsNone(self.api.mine.state["error"])
        puzzle = self.call("GET", "puzzles/mine/next")["puzzle"]
        self.assertEqual((puzzle["moves"], puzzle["played"]), (["f6e5", "d1h5"], "d3"))
        out = self.call("POST", "puzzles/mine/result", {"id": puzzle["id"], "won": True})
        self.assertEqual((out["interval"], out["mine_due"]), (3, 0))
        self.assertIsNone(self.call("GET", "puzzles/mine/next")["puzzle"])
        self.assertEqual(self.call("GET", "puzzles/mine")["waiting"], 0)
        self.assertEqual(self.call("GET", "me")["done"], {"puzzles": 1, "mistakes": 1})

    def test_rush_climbs_and_remembers_the_best(self):
        rows = "".join("p%03d,6k1/5ppp/8/8/8/8/r4PPP/1R4K1 b - - 0 1,a2a3 b1b8,%d,80,95,900,mate,https://lichess.org/x,\n"
                       % (n, 600 + n * 10) for n in range(200))
        self.api.puzzles.load(io.StringIO("PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n" + rows), 200)
        ratings = [p["rating"] for p in self.call("GET", "puzzles/rush")["puzzles"]]
        self.assertEqual(ratings, sorted(ratings))
        self.assertEqual(len(ratings), 120)
        before = self.call("GET", "puzzles")["rating"]
        self.call("POST", "puzzles/rush", {"mode": "3", "score": 11, "tried": 14})
        out = self.call("POST", "puzzles/rush", {"mode": "3", "score": 9, "tried": 12})
        self.assertEqual((out["best"]["3"], out["record"]), (11, False))
        self.assertEqual(self.call("GET", "puzzles")["rating"], before, "a rush is not rated")


class PrepPlan(Case):
    def test_the_plan_names_what_they_play_and_where_they_score_worst(self):
        french, spanish = "1. e4 e6 2. d4 d5 3. Nc3 Bb4 4. e5 c5 ", LONG
        self.lib.add_games("".join(pgn("Rival %d" % i, "Target", french, "2020.01.%02d" % (i + 1), "1-0") for i in range(5)) +
                           "".join(pgn("Rival %d" % i, "Target", spanish, "2020.02.%02d" % (i + 1), "0-1") for i in range(6)),
                           collection="Prep")
        plan = self.call("GET", "scouting", player="Target", min_games="3")["plan"]
        self.assertEqual(plan["w"]["games"], 11)
        self.assertEqual(plan["w"]["habits"][0]["moves"], ["e4", "e5"])
        self.assertIn("French", plan["w"]["target"]["opening"])
        self.assertIn("Ruy Lopez", plan["w"]["avoid"]["opening"])
        self.assertEqual(plan["b"]["games"], 0)


if __name__ == "__main__":
    unittest.main()
