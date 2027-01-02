"""The plan, concept packs, the engine update and the guided database: everything behind Set up and Training plan."""
import contextlib
import datetime
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_facelift import Case as Base                         # noqa: E402
from backend import basefetch, plan, stockfish               # noqa: E402

MOVES = ("e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7 h3 h6 Nbd2 Re8").split()


def pgn(tags, moves=MOVES, scores=None, result="*"):
    body = []
    for i, san in enumerate(moves):
        body.append(("%d. " % (i // 2 + 1) if i % 2 == 0 else "") + san + (" { [%%eval %.2f] }" % scores[i] if scores else ""))
    return "".join('[%s "%s"]\n' % kv for kv in tags.items()) + '[Result "%s"]\n\n%s %s\n\n' % (result, " ".join(body), result)


def wait(ready, seconds=15):
    end = time.time() + seconds
    while not ready():
        if time.time() > end:
            raise AssertionError("still waiting")
        time.sleep(.02)


class Case(Base):
    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("STOCKFISH_PATH", None)
        super().setUp()
        self.library = self.lib

    def call(self, method, path, body=None, query=None):
        return 200, super().call(method, path, body, **(query or {}))

    def study(self, name, chapters):
        self.library.add_games("".join(chapters), collection=name, kind="studies")
        return next(c["id"] for c in self.library.collections() if c["name"] == name)


class Measure(unittest.TestCase):
    def test_each_loss_goes_to_one_area(self):
        # White: fine, then lets a gift on move 2 pass, then throws a won game on move 4.
        scores = [0, 0, 400, 0, 0, 0, 900, 0]
        out = plan.measure(scores, "w")
        self.assertEqual((out["gifts"], out["missed"]), (2, 2))
        self.assertGreater(out["lost"]["missed"], 0)
        self.assertEqual(out["lost"]["opening"], 0)
        self.assertEqual(out["moves"], 4)

    def test_a_slip_from_a_won_position_is_not_an_opening_mistake(self):
        out = plan.measure([900, 900, 900, 0], "w")
        self.assertGreater(out["lost"]["winning"], 0)
        self.assertEqual(out["lost"]["opening"], 0)
        self.assertEqual(out["best"] >= plan.WINNING, True)

    def test_the_same_game_read_for_black_mirrors_it(self):
        scores = [0, 30, -400, 20, 300]
        flipped = plan.measure([-s for s in scores], "b", first="b")
        self.assertEqual(plan.measure(scores, "w")["lost"], flipped["lost"])

    def test_fast_mistakes_are_counted_only_with_a_clock(self):
        scores = [0, 0, 0, 0, 0, -500]
        slow = plan.measure(scores, "w", clocks=[900, 900, 890, 890, 800], control="900+0")
        fast = plan.measure(scores, "w", clocks=[900, 900, 890, 890, 889], control="900+0")
        self.assertEqual((slow["rushed"], fast["rushed"]), (0, 1))
        self.assertEqual(plan.measure(scores, "w")["rushed"], 0)


class Planning(Case):
    def test_tournament_studies_are_recognised_by_the_returning_name(self):
        def chapter(title, side):
            return pgn({"Event": title, "ChapterName": title, "Orientation": side})
        mine = [self.study("Spring Open", [chapter("Robin - Alex", "white"), chapter("Max vs Robin - Round 2", "black")]),
                self.study("Autumn Open", [chapter("Robin v Kim", "white")])]
        self.study("Some opening", [chapter("London - %d" % i, "white") for i in range(4)])
        found = self.call("GET", "plan")[1]["suggestions"]
        self.assertEqual({s["id"] for s in found}, set(mine))
        self.assertEqual({s["player"] for s in found}, {"Robin"})
        status = self.call("PUT", "plan", {"on": True, "tournament": mine})[1]
        self.assertEqual(status["suggestions"], [])
        self.assertEqual(status["profile"]["waiting"], 3)

    def test_online_games_never_crowd_out_the_tournament_ones(self):
        ident = self.study("Open", [pgn({"Event": "A", "ChapterName": "Robin - Alex", "Orientation": "white", "Date": "2020.01.01"})])
        self.library.add_games("".join(pgn({"Event": "R", "Site": "https://lichess.org/abcdefg%d" % i, "White": "Me", "Black": "P%d" % i,
                                            "Date": "2026.12.%02d" % (i + 1), "TimeControl": "900+10"}) for i in range(6)), collection="Mine")
        self.api.me.set_names(["Me"])
        self.api.plan.set_options({"tournament": [ident]})
        with mock.patch.object(plan, "WINDOW", 4):
            games = self.api.plan.games()
        self.assertEqual([g["where"] for g in games], ["lichess"] * 3 + ["Over the board"])

    def test_ratings_are_kept_checked_and_removed(self):
        self.call("POST", "plan/rating", {"rating": 1850, "kind": "US Chess", "day": "2026-05-01"})
        data = self.call("POST", "plan/rating", {"rating": 1910, "kind": "US Chess", "day": "2026-08-01"})[1]
        self.assertEqual([r["rating"] for r in data["ratings"]], [1850, 1910])
        tomorrow = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
        for bad in ({"rating": 9}, {"rating": 1900, "day": tomorrow}):
            with self.assertRaises(Exception):
                self.api.plan.add_rating(bad["rating"], "FIDE", bad.get("day"))
        data = self.call("DELETE", "plan/rating", None, {"day": "2026-05-01", "kind": "US Chess"})[1]
        self.assertEqual(len(data["ratings"]), 1)

    def test_a_session_counts_what_was_done_since_it_started(self):
        self.api.me.did("endgames")
        first = self.call("POST", "plan/session", {"minutes": 15})[1]["session"]
        self.assertEqual((first["at"], first["finished"]), (0, False))
        block = first["blocks"][0]
        self.assertEqual(block["kind"], "endgames")             # no puzzles, no repertoire: this is always there
        self.assertEqual(self.call("GET", "plan/session")[1]["session"]["blocks"][0]["done"], 0)
        self.api.me.did("endgames")
        self.assertEqual(self.call("GET", "plan/session")[1]["session"]["blocks"][0]["done"], 1)
        held = first
        for _ in first["blocks"]:
            held = self.call("POST", "plan/session/next")[1]["session"]
        self.assertTrue(held["finished"])
        self.assertIsNone(self.call("DELETE", "plan/session")[1]["session"])

    def test_yesterdays_session_is_gone(self):
        self.call("POST", "plan/session", {"minutes": 15})
        later = datetime.date.today() + datetime.timedelta(days=1)
        with mock.patch.object(plan, "today", return_value=later):
            self.assertIsNone(self.api.plan.session())

    def test_the_costliest_area_is_trained_first(self):
        scores = [.2] * 15 + [3.5] + [.3] * 4
        self.library.add_games("".join(pgn({"Event": "R", "Site": "https://lichess.org/abcdefg%d" % i, "White": "Me", "Black": "P%d" % i,
                                            "Date": "2026.12.%02d" % (i + 1), "TimeControl": "900+10"}, scores=scores, result="0-1")
                                       for i in range(3)), collection="Mine")
        self.api.me.set_names(["Me"])
        profile = self.call("GET", "plan")[1]["profile"]
        self.assertEqual((profile["games"], profile["areas"][0]["id"]), (3, "missed"))
        self.assertEqual(profile["missed"], 3)
        with mock.patch.object(self.api.me, "measures", return_value={**self.api.me.measures(), "puzzles": 500}):
            blocks = self.api.plan.build(30)
        self.assertEqual(blocks[0]["area"], "missed")
        self.assertIn("Review a slow game", [b["title"] for b in blocks])

    def test_games_without_evaluations_are_read_by_the_engine(self):
        self.library.add_games(pgn({"Event": "R", "White": "Me", "Black": "You", "Date": "2026.12.01", "TimeControl": "900+10",
                                    "Site": "https://lichess.org/abcdefgh"}), collection="Mine")
        self.api.me.set_names(["Me"])
        self.assertEqual(self.api.plan.profile()["waiting"], 1)
        with mock.patch.object(self.api.plan.engine, "analyze", return_value={"lines": [{"cp": 10, "mate": None}]}):
            self.call("POST", "plan/read", {})
            wait(lambda: not self.api.plan.state["running"])
        profile = self.api.plan.profile()
        self.assertEqual((profile["waiting"], profile["games"]), (0, 1))


class Concepts(Case):
    def setUp(self):
        super().setUp()
        self.study("Ideas", [
            pgn({"Event": "a", "ChapterName": "Back rank", "SetUp": "1", "FEN": "6k1/5ppp/8/8/8/8/5PPP/1R4K1 w - - 0 1"}, ["Rb8#"]),
            pgn({"Event": "b", "ChapterName": "Opening"}, MOVES)])
        self.ids = [r[0] for r in self.library.connect().execute("SELECT id FROM games ORDER BY id")]

    def write(self, name, pack):
        os.makedirs(self.api.concepts.dir, exist_ok=True)
        Path(self.api.concepts.dir, name).write_text(pack if isinstance(pack, str) else json.dumps(pack), encoding="utf-8")

    def test_an_item_shows_the_move_that_led_to_it(self):
        self.write("one.json", {"title": "One", "concepts": [{"title": "Develop", "items": [{"game": self.ids[1], "ply": 2, "answers": ["g1f3", "nonsense"]}]}]})
        item = self.call("GET", "concepts")[1]["packs"][0]["concepts"][0]["items"][0]
        found = self.call("GET", "concepts/item", None, {"id": item["id"]})[1]
        self.assertEqual((found["lead"], found["side"], found["study"], found["answers"]), ("e5", "w", "Nf3", ["g1f3"]))

    def test_solved_items_wait_longer_each_time_and_missed_ones_come_back(self):
        self.write("one.json", {"title": "One", "concepts": [{"title": "Mate", "items": [{"game": self.ids[0], "ply": 0}]}]})
        ident = self.api.concepts.due()[0]["id"]
        gaps = [self.call("POST", "concepts/result", {"id": ident, "won": won})[1]["interval"] for won in (True, True, True, False, True)]
        self.assertEqual(gaps, [3, 9, 27, 1, 3])
        self.assertEqual(self.api.concepts.due(), [])
        self.assertEqual(self.api.me.overview()["done"].get("concepts"), 5)

    def test_a_missing_study_and_a_broken_file_are_said_not_raised(self):
        self.write("gone.json", {"title": "Gone", "concepts": [{"title": "X", "items": [{"chapter": "https://lichess.org/study/aaaaaaaa/bbbbbbbb"}]}]})
        self.write("torn.json", "{not json")
        packs = {p["id"]: p for p in self.call("GET", "concepts")[1]["packs"]}
        self.assertEqual(packs["gone"]["missing"], 1)
        self.assertIn("could not be read", packs["torn"]["error"])

    def test_a_set_is_made_from_a_study_once_and_removed_alone(self):
        ident = next(c["id"] for c in self.library.collections() if c["name"] == "Ideas")
        pack = self.call("POST", "concepts/make", {"collection": ident})[1]["packs"][0]
        self.assertEqual({c["id"].split("/")[1]: len(c["items"]) for c in pack["concepts"]}, {"endings": 1, "openings": 1})
        with self.assertRaises(ValueError):
            self.api.concepts.make(ident)
        self.assertEqual(self.call("DELETE", "concepts/" + pack["id"])[1]["packs"], [])
        self.assertEqual(self.library.connect().execute("SELECT COUNT(*) FROM games").fetchone()[0], 2)
        for bad in ("../library", "..", "nothing-here"):
            with self.assertRaises(ValueError):
                self.api.concepts.remove(bad)

    def test_the_name_in_the_file_cannot_take_another_packs_place(self):
        same = {"id": "one", "title": "T", "concepts": [{"title": "C", "items": [{"game": self.ids[0]}]}]}
        self.write("one.json", same)
        self.write("two.json", same)
        self.assertEqual([p["id"] for p in self.api.concepts.packs()], ["one", "two"])


class EngineUpdates(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.changed = []
        self.update = stockfish.EngineUpdate(self.temp.name, None, self.changed.append)
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as archive:
            info = tarfile.TarInfo("stockfish/stockfish-any")
            info.size = 6
            archive.addfile(info, io.BytesIO(b"engine"))
        self.blob = packed.getvalue()
        self.digest = "sha256:" + hashlib.sha256(self.blob).hexdigest()

    def serve(self, version="sf_99", digest=None, url=stockfish.DOWNLOADS + "x/stockfish.tar.gz"):
        release = {"tag_name": version, "assets": [{"name": "stockfish-any.tar.gz", "size": len(self.blob), "digest": digest or self.digest,
                                                    "browser_download_url": url}]}
        self.update.release = None
        self.update.opener = lambda request, timeout: contextlib.closing(
            io.BytesIO(json.dumps(release).encode() if request.full_url == stockfish.RELEASES else self.blob))

    def run_it(self, answers=True):
        with mock.patch.object(stockfish, "pick_asset", side_effect=lambda assets: assets[0]), \
                mock.patch.object(stockfish, "answers", return_value=answers):
            self.update.install()

    def test_a_checked_download_becomes_the_engine(self):
        self.serve()
        self.assertEqual((self.update.check()["latest"], self.update.check()["newer"]), ("99", True))
        self.run_it()
        held = stockfish.installed(self.temp.name)
        self.assertEqual(held["version"], "99")
        self.assertEqual(Path(held["path"]).read_bytes(), b"engine")
        self.assertEqual(self.changed, [held["path"]])

    def test_a_wrong_checksum_no_checksum_or_another_site_is_refused(self):
        for bad in ({"digest": "sha256:" + "0" * 64}, {"digest": "none"}, {"url": "https://example.com/stockfish.tar.gz"}):
            self.serve(**bad)
            with self.assertRaises(ValueError):
                self.run_it()
        self.assertIsNone(stockfish.installed(self.temp.name))
        self.assertEqual(self.changed, [])

    def test_an_engine_that_does_not_start_leaves_the_old_one(self):
        self.serve("sf_98")
        self.run_it()
        self.serve("sf_99")
        with self.assertRaises(ValueError):
            self.run_it(answers=False)
        self.assertEqual(stockfish.installed(self.temp.name)["version"], "98")

    def test_the_newer_engine_wins_and_a_chosen_one_always_does(self):
        bundled = os.path.join(self.temp.name, "bin", "stockfish")
        os.makedirs(os.path.dirname(bundled))
        Path(os.path.dirname(bundled), "VERSION.txt").write_text("sf_17.1")
        self.serve("sf_17")
        self.run_it()
        environ = {k: v for k, v in os.environ.items() if k != "STOCKFISH_PATH"}
        with mock.patch.dict(os.environ, environ, clear=True):
            self.assertEqual(stockfish.choose(self.temp.name, bundled), bundled)
            self.serve("sf_18")
            self.run_it()
            self.assertEqual(stockfish.choose(self.temp.name, bundled), stockfish.installed(self.temp.name)["path"])
            os.environ["STOCKFISH_PATH"] = bundled
            self.assertEqual(stockfish.choose(self.temp.name, bundled), bundled)


class GuidedDatabase(Case):
    def setUp(self):
        super().setUp()
        self.downloads = tempfile.TemporaryDirectory()
        self.addCleanup(self.downloads.cleanup)
        self.api.base_fetch.downloads = self.downloads.name
        patch = mock.patch.object(basefetch, "SMALLEST", 50)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, name, blob, age=3600):
        path = os.path.join(self.downloads.name, name)
        Path(path).write_bytes(blob)
        os.utime(path, (time.time() - age,) * 2)
        return path

    def add(self, path):
        self.call("POST", "setup/base", {"path": path})
        wait(lambda: not self.api.base_fetch.state["running"])
        return self.api.base_fetch.status()

    def zipped(self, name="Elite.pgn"):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            archive.writestr(name, "".join(pgn({"Event": "E%d" % i, "White": "A", "Black": "B%d" % i}, result="1-0") for i in range(3)))
        return packed.getvalue()

    def test_a_finished_download_is_found_unpacked_and_attached(self):
        path = self.put("LumbrasGigaBase_OTB_Elite.zip", self.zipped())
        found = self.call("GET", "setup/base")[1]["files"]
        self.assertEqual([(f["name"], f["likely"], f["ready"]) for f in found], [("LumbrasGigaBase_OTB_Elite.zip", True, True)])
        out = self.add(path)
        self.assertIsNone(out["error"])
        self.assertEqual(out["attached"], [{"name": "Reference / Elite", "games": 3}])
        self.assertTrue(os.path.exists(path))
        self.assertIn("already have", self.add(path)["error"])

    def test_a_download_still_arriving_is_not_offered_as_ready(self):
        self.put("LumbrasGigaBase_OTB_Elite.zip", self.zipped(), age=0)
        self.assertFalse(self.api.base_fetch.find()[0]["ready"])
        self.assertTrue(self.api.base_fetch.find()[0]["ready"])          # the same size a moment later
        self.put("LumbrasGigaBase_OTB_Elite.zip.crdownload", b"x")
        self.assertFalse(self.api.base_fetch.find()[0]["ready"])

    def test_names_inside_cannot_leave_the_folder_and_bad_files_are_explained(self):
        self.assertIsNone(self.add(self.put("gigabase.zip", self.zipped("../../escaped.pgn")))["error"])
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "reference")), ["escaped.pgn"])
        self.assertIn("no PGN", self.add(self.put("gigabase2.zip", self.zipped("readme.txt")))["error"])
        for bad in ("", "/nowhere/at/all.pgn", __file__):
            with self.assertRaises(ValueError):
                self.api.base_fetch.start(bad)

    def test_setup_lists_every_piece(self):
        data = self.call("GET", "setup")[1]
        self.assertEqual(set(data), {"engine", "base", "puzzles", "positions", "account", "names", "plan"})


if __name__ == "__main__":
    unittest.main()
