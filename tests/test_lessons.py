"""Live lessons (deploy/lessons.py and serve.py): who may do what, what the student may see, and the limits."""
import json
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))
import lessons                                               # noqa: E402
import serve                                                 # noqa: E402


class Room(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.site = lessons.Lessons(clock=lambda: self.now[0])
        made = self.site.start({"role": "student", "name": "Sam"}, "1.1.1.1")
        self.student, self.coach = made["id"] + "." + made["key"], made["id"] + "." + made["invite"]

    def act(self, token, /, **body):
        return self.site.act(token, body)

    def refused(self, status, token, /, **body):
        with self.assertRaises(lessons.Refused) as caught:
            self.act(token, **body)
        self.assertEqual(caught.exception.status, status)

    def test_both_sides_share_a_board_and_its_variations(self):
        self.act(self.coach, do="move", at=-1, uci="e2e4")
        self.act(self.student, do="move", at=0, uci="e7e5")
        out = self.act(self.coach, do="move", at=0, uci="c7c5")
        self.assertEqual(out["game"]["nodes"], [[-1, "e2e4"], [0, "e7e5"], [0, "c7c5"]])
        # Playing a move that is there already goes to it instead of adding it twice.
        self.assertEqual(self.act(self.student, do="move", at=0, uci="e7e5")["game"]["at"], 1)
        out = self.act(self.coach, do="cut", at=0)
        self.assertEqual((out["game"]["nodes"], out["game"]["at"]), ([None, None, None], -1))

    def test_only_the_coach_hands_out_the_board(self):
        self.refused(403, self.student, do="control", who="student")
        self.act(self.coach, do="control", who="coach")
        self.refused(403, self.student, do="move", at=-1, uci="e2e4")
        self.refused(403, self.student, do="shapes", shapes=[])
        self.assertEqual(self.act(self.student, do="chat", text="ready")["chat"][0], {"who": "student", "text": "ready"})
        self.act(self.coach, do="control", who="student")
        self.refused(403, self.coach, do="move", at=-1, uci="e2e4")

    def test_a_question_hides_what_follows_until_it_is_found(self):
        self.act(self.coach, do="load", title="Game", nodes=[[-1, "e2e4"], [0, "e7e5"], [1, "g1f3"], [0, "c7c5"]])
        self.act(self.coach, do="goto", at=0)
        self.act(self.coach, do="question", on=True, text="What now?")
        seen = self.site.look(self.student)
        self.assertEqual(seen["game"]["nodes"], [[-1, "e2e4"], None, None, None])
        self.assertEqual(self.site.look(self.coach)["game"]["nodes"][1], [0, "e7e5"])
        self.refused(400, self.student, do="goto", at=1)
        self.refused(400, self.student, do="move", at=1, uci="g1f3")
        self.refused(403, self.student, do="open", game=0)
        self.assertEqual(self.act(self.student, do="move", at=0, uci="d7d5")["game"]["nodes"][4], [0, "d7d5"])
        self.act(self.student, do="goto", at=0)
        out = self.act(self.student, do="move", at=0, uci="e7e5")
        self.assertEqual(out["game"]["nodes"][1:3], [[0, "e7e5"], None])
        self.act(self.coach, do="question", on=False)
        self.assertNotIn(None, self.site.look(self.student)["game"]["nodes"])

    def test_keys_open_one_side_of_one_lesson(self):
        other = self.site.start({"role": "coach"}, "1.1.1.1")
        for token in ("", "x", self.student[:-1], other["id"] + "." + self.student.split(".")[1]):
            with self.assertRaises(lessons.Refused):
                self.site.look(token)
        with self.assertRaises(lessons.Refused):
            self.site.end(self.coach)                       # the student started it
        self.site.end(self.student)
        with self.assertRaises(lessons.Refused):
            self.site.look(self.coach)

    def test_nonsense_is_refused(self):
        for body in ({"do": "move", "at": -1, "uci": "e2e9"}, {"do": "move", "at": 7, "uci": "e2e4"}, {"do": "move", "at": True, "uci": "e2e4"},
                     {"do": "load", "fen": "<b>"}, {"do": "load", "nodes": [[0, "e2e4"]]}, {"do": "load", "nodes": [[-1, "e2e4"]] * 2001},
                     {"do": "shapes", "shapes": [{"square": "a1", "brand": "url(x)"}]}, {"do": "open", "game": 9}, {"do": "fly"}):
            with self.subTest(body=str(body)[:60]):
                self.refused(400, self.coach, **body)

    def test_limits_and_forgetting(self):
        for _ in range(lessons.NEW_PER_HOUR):
            self.site.start({"role": "coach"}, "2.2.2.2")
        with self.assertRaises(lessons.Refused) as caught:
            self.site.start({"role": "coach"}, "2.2.2.2")
        self.assertEqual(caught.exception.status, 429)
        self.now[0] += 13 * 3600
        for room in self.site.rooms.values():
            room.started = 1000.0
        self.site.start({"role": "coach"}, "2.2.2.2")
        self.assertEqual(len(self.site.rooms), 1)

    def test_a_waiting_page_hears_at_once(self):
        rev, heard = self.site.look(self.coach)["rev"], []
        rev = self.site.look(self.student, rev)["rev"]
        waiter = threading.Thread(target=lambda: heard.append(self.site.look(self.coach, rev, 5)))
        waiter.start()
        self.act(self.student, do="move", at=-1, uci="d2d4")
        waiter.join(3)
        self.assertEqual(heard[0]["game"]["nodes"], [[-1, "d2d4"]])


class Service(unittest.TestCase):
    def setUp(self):
        serve.Handler.log_message = lambda *args: None
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(serve.Handler, directory=str(ROOT / "deploy")))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, method, path, body=None, token=None):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.httpd.server_port, path), method=method,
                                         data=body if body is None or isinstance(body, bytes) else json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + token} if token else {})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def test_a_lesson_over_http(self):
        status, headers, data = self.ask("POST", "/api/lesson", {"role": "coach"})
        made = json.loads(data)
        self.assertEqual((status, headers["Access-Control-Allow-Origin"]), (200, "*"))
        token = made["id"] + "." + made["invite"]
        self.assertEqual(json.loads(self.ask("GET", "/api/lesson?after=0", token=token)[2])["role"], "student")
        self.assertEqual(self.ask("POST", "/api/lesson/act", {"do": "move", "at": -1, "uci": "e2e4"}, token)[0], 200)
        self.assertEqual(self.ask("GET", "/api/lesson", token="nobody")[0], 404)
        self.assertEqual(self.ask("POST", "/api/lesson", b"[1]")[0], 400)
        self.assertEqual(self.ask("POST", "/api/lesson", b"{" + b" " * serve.LARGEST)[0], 413)
        self.assertEqual(self.ask("POST", "/elsewhere", {})[0], 405)

    def test_pages(self):
        status, headers, page = self.ask("GET", "/lesson")
        self.assertIn(b"Lesson", page)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertIsNone(self.ask("GET", "/")[1]["Content-Security-Policy"])

    def test_the_hosted_copies_are_current(self):
        found = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_lesson.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(found.returncode, 0, "run tools/sync_lesson.py: " + found.stdout)


if __name__ == "__main__":
    unittest.main()
