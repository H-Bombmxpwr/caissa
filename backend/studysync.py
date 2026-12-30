"""All of the connected account's lichess studies, private ones included, kept in step.

A study becomes a collection of kind 'studies' named after it. Later runs read only the
studies lichess says have changed. A chapter that changed there is updated here, unless
it was also edited here: the reader's own notes are never overwritten.
"""

import hashlib
import json
import threading
import time

from . import lichess, pgnutil

SCHEMA = """
CREATE TABLE IF NOT EXISTS lichess_studies (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, updated_at INTEGER NOT NULL, collection_id INTEGER);
CREATE TABLE IF NOT EXISTS lichess_chapters (
  url TEXT PRIMARY KEY, study TEXT NOT NULL, game_id INTEGER NOT NULL,
  remote TEXT NOT NULL, local TEXT NOT NULL);
"""
FOLDER = "Lichess studies"


class Stopped(Exception):
    pass


def digest(text):
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


class StudySync:
    def __init__(self, library, study, token, import_lock):
        self.library = library
        self.study = study
        self.token = token
        self.import_lock = import_lock
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stopping = False
        self.thread = None
        self.source = lichess                               # replaced in tests
        self.state = {"running": False, "done": 0, "total": 0, "label": None, "error": None, "result": None}
        library.connect().executescript(SCHEMA)

    def options(self):
        try:
            return json.loads(self.library.setting("study_sync") or "{}")
        except ValueError:
            return {}

    def status(self):
        db, options = self.library.connect(), self.options()
        studies = [dict(r) for r in db.execute(
            "SELECT s.id, s.name, s.updated_at, c.id AS collection_id, c.name AS collection, "
            "(SELECT COUNT(*) FROM lichess_chapters h JOIN games g ON g.id=h.game_id WHERE h.study=s.id) AS chapters "
            "FROM lichess_studies s JOIN collections c ON c.id=s.collection_id ORDER BY s.updated_at DESC")]
        return {**self.state, "studies": studies, "automatic": bool(options.get("automatic")),
                "index": options.get("index", True),
                "unindexed": len(self.study.unindexed([s["collection_id"] for s in studies])),
                "last_synced": options.get("last_synced"), "connected": bool(self.token())}

    def set_options(self, changes):
        options = self.options()
        options.update({k: bool(changes[k]) for k in ("automatic", "index") if k in changes})
        self.library.setting("study_sync", json.dumps(options))
        self.apply()
        if changes.get("index"):
            self.index()                                    # the ones already here as well
        return self.status()

    def index(self):
        """Make every imported study searchable by position, if the reader wants that."""
        if self.options().get("index", True):
            self.study.index_later([r[0] for r in self.library.connect().execute(
                "SELECT DISTINCT s.collection_id FROM lichess_studies s JOIN collections c ON c.id=s.collection_id "
                "ORDER BY 1")], "Lichess studies")

    def start(self):
        if not self.token():
            raise PermissionError("Connect your lichess account first")
        with self.lock:
            if self.state["running"]:
                return self.status()
            self.stopping = False
            self.state = {"running": True, "started": time.time(), "done": 0, "total": 0,
                          "label": "Asking lichess for your studies", "error": None, "result": None}
        threading.Thread(target=self._thread, daemon=True, name="study-sync").start()
        return self.status()

    def _thread(self):
        try:
            self.state["result"] = self.run()
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.state["error"] = str(err) or type(err).__name__
        try:
            self.index()                                    # whatever did arrive, even if the rest did not
        finally:
            self.state["running"] = False
            self.library.close()

    def run(self):
        token = self.token()
        listed = self.source.studies(self.source.account(token)["username"], token)
        db = self.library.connect()
        held = {r["id"]: r for r in db.execute("SELECT * FROM lichess_studies")}
        exists = {r[0] for r in db.execute("SELECT id FROM collections")}
        wanted = [s for s in listed if s["id"] not in held or held[s["id"]]["collection_id"] not in exists
                  or (s["updated_at"] or 0) > held[s["id"]]["updated_at"]]
        out = {"studies": 0, "listed": len(listed), "added": 0, "updated": 0, "kept": 0, "failed": []}
        self.state["total"] = len(wanted)
        for study in wanted:
            self.state["label"] = study["name"]
            try:
                self._one(study, token, held.get(study["id"]), out)
                out["studies"] += 1
            except (PermissionError, Stopped, lichess.RateLimited):
                raise                                       # the next one would fail the same way
            except Exception as err:                        # noqa: BLE001 - reported by name
                out["failed"].append({"name": study["name"], "error": str(err) or type(err).__name__})
            self.state["done"] += 1
        options = self.options()
        options["last_synced"] = int(time.time())
        self.library.setting("study_sync", json.dumps(options))
        return out

    def _collection(self, study, held):
        """The study's own collection. Two studies, or a study and a pile of games, may
        share a name; they never share a collection."""
        if held and self.library.collection(held["collection_id"]):
            return self.library.collection(held["collection_id"])["name"]
        db, base = self.library.connect(), (study["name"] or "Study").replace("/", "-").strip()[:120] or "Study"
        name, n = base, 1
        while db.execute("SELECT 1 FROM collections WHERE name=? COLLATE NOCASE", (name,)).fetchone():
            n += 1
            name = "%s (%d)" % (base, n)
        return name

    def _one(self, study, token, held, out):
        # Taken before the download: lichess wants one export at a time, and a whole
        # account's games can take far longer than any time limit worth setting here.
        while not self.import_lock.acquire(timeout=1):
            self.state["waiting"] = True
            if self.stopping:
                raise Stopped("Stopped before it finished")
        self.state["waiting"] = False
        batch = None
        try:
            chapters = pgnutil.split_games(self.source.study_pgn(study["id"], token))
            name, db = self._collection(study, held), self.library.connect()
            info = self.library.ensure_collection(name, "studies")
            fresh = []
            for n, text in enumerate(chapters):
                url = pgnutil.headers(text).get("ChapterURL") or "%s#%d" % (study["id"], n)
                known = db.execute("SELECT * FROM lichess_chapters WHERE url=?", (url,)).fetchone()
                mine = self.library.game_pgn(known["game_id"]) if known else None
                if mine is None:
                    fresh.append((url, text))
                elif known["remote"] != digest(text):
                    if known["local"] != digest(mine):
                        out["kept"] += 1
                        continue
                    self.library.replace_game(known["game_id"], text)
                    self._remember(url, study["id"], known["game_id"], text)
                    out["updated"] += 1
            if fresh:
                batch = self.library.begin_import("Lichess study: " + study["name"])
                # Chapters are the reader's own work, so one that repeats another is still kept.
                added = self.library.add_games("\n\n".join(t for _, t in fresh), collection=name,
                                               source="lichess-study", kind="studies", skip_duplicates=False)
                out["added"] += added["added"]
                rows = {}
                for row in db.execute("SELECT id, signature FROM games WHERE collection_id=? ORDER BY id DESC LIMIT ?",
                                      (info["id"], added["added"])):
                    rows.setdefault(row["signature"], []).append(row["id"])
                for url, text in fresh:
                    ids = rows.get(self.library.signature(text))
                    if ids:
                        self._remember(url, study["id"], ids.pop(), text)
        finally:
            if batch:
                self.library.end_import(batch)
            self.import_lock.release()
        with self.library._write_lock, db:
            db.execute("INSERT OR REPLACE INTO lichess_studies VALUES (?,?,?,?)",
                       (study["id"], study["name"], study["updated_at"] or 0, info["id"]))
        if not held:
            try:
                self.study.shelve(info["id"], FOLDER, "Chess studies")
            except (ValueError, KeyError, OSError):
                pass                                        # the study is in; its shelf is a convenience

    def _remember(self, url, study, game_id, text):
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT OR REPLACE INTO lichess_chapters VALUES (?,?,?,?,?)",
                       (url, study, game_id, digest(text), digest(self.library.game_pgn(game_id))))

    def apply(self):
        wanted = bool(self.options().get("automatic")) and bool(self.token())
        if wanted and not (self.thread and self.thread.is_alive()):
            self.wake.clear()
            self.thread = threading.Thread(target=self._loop, daemon=True, name="study-sync-timer")
            self.thread.start()
        elif not wanted:
            self.wake.set()

    def _loop(self):
        try:
            while not self.wake.wait(60):
                last = self.options().get("last_synced") or 0
                if time.time() - last > 3600 and not self.state["running"]:
                    try:
                        self.start()
                    except PermissionError:
                        break
                    self.wake.wait(600)
        finally:
            self.library.close()

    def stop(self):
        self.stopping = True
        self.wake.set()
