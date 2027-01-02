"""Rated tactics from the lichess puzzle database (CC0), kept in their own file.

The published list is ordered by puzzle id, which is random, so the first hundred
thousand rows are a fair sample of all of them. That is what makes a small set quick:
the download simply stops once enough have been read.
"""

import csv
import io
import os
import random
import sqlite3
import threading
import time
import urllib.request

URL = "https://database.lichess.org/lichess_db_puzzle.csv.zst"
SIZES = {"starter": 50000, "large": 300000, "huge": 1000000}
START_RATING = 1800

SCHEMA = """
CREATE TABLE IF NOT EXISTS puzzles (
  id TEXT PRIMARY KEY, fen TEXT NOT NULL, moves TEXT NOT NULL, rating INTEGER NOT NULL,
  popularity INTEGER, themes TEXT NOT NULL, url TEXT, openings TEXT) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS puzzles_rating ON puzzles(rating, id);
CREATE TABLE IF NOT EXISTS puzzle_themes (
  theme TEXT NOT NULL, rating INTEGER NOT NULL, id TEXT NOT NULL,
  PRIMARY KEY (theme, rating, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS theme_counts (theme TEXT PRIMARY KEY, puzzles INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
  n INTEGER PRIMARY KEY, id TEXT NOT NULL, won INTEGER NOT NULL, puzzle_rating INTEGER,
  rating INTEGER NOT NULL, theme TEXT, themes TEXT, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS attempts_id ON attempts(id);
CREATE TABLE IF NOT EXISTS mine (
  id TEXT PRIMARY KEY, game_id INTEGER NOT NULL, ply INTEGER NOT NULL, fen TEXT NOT NULL, moves TEXT NOT NULL,
  played TEXT, label TEXT, due INTEGER NOT NULL DEFAULT 0, interval INTEGER NOT NULL DEFAULT 0,
  tried INTEGER NOT NULL DEFAULT 0, solved INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS scanned (signature TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rushes (
  n INTEGER PRIMARY KEY, mode TEXT NOT NULL, score INTEGER NOT NULL, best_rating INTEGER, at INTEGER NOT NULL);
"""
RUSH_MODES = ("3", "5", "survival")


class Puzzles:
    def __init__(self, data_dir, skills=None):
        self.skills = skills                                # what the solver already knows, if anybody asked
        self.path = os.path.join(data_dir, "puzzles.sqlite3")
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.state = {"running": False, "done": 0, "total": 0, "error": None}
        self.known = False

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        if not self.known:
            db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)
            self.known = True
        return db

    # ---------- getting them ----------

    def download(self, size, opener=None):
        if size not in SIZES:
            raise ValueError("Choose how many puzzles to download")
        with self.lock:
            if self.state["running"]:
                raise ValueError("Puzzles are already downloading")
            self.stop_flag.clear()
            self.state = {"running": True, "done": 0, "total": SIZES[size], "error": None}
        threading.Thread(target=self._download, args=(SIZES[size], opener or self._open), daemon=True).start()
        return self.status()

    def _open(self):
        try:
            import zstandard
        except ImportError as err:
            raise RuntimeError("Reading the puzzle file needs the 'zstandard' package: uv sync") from err
        request = urllib.request.Request(URL, headers={"User-Agent": "Caissa desktop"})
        response = urllib.request.urlopen(request, timeout=60)
        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(response),
                                encoding="utf-8", newline="")

    def _download(self, wanted, opener):
        try:
            with opener() as stream:
                self.load(stream, wanted)
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.state["error"] = str(err) or type(err).__name__
        finally:
            self.state["running"] = False

    def load(self, stream, wanted):
        db = self.connect()
        try:
            kept, puzzles, themes = 0, [], []

            def flush():
                with db:
                    db.executemany("INSERT OR IGNORE INTO puzzles VALUES (?,?,?,?,?,?,?,?)", puzzles)
                    db.executemany("INSERT OR IGNORE INTO puzzle_themes VALUES (?,?,?)", themes)
                puzzles.clear()
                themes.clear()
                self.state["done"] = kept

            for row in csv.DictReader(stream):
                if kept >= wanted or self.stop_flag.is_set():
                    break
                # Voted down or barely tried: usually ambiguous, and there are plenty more.
                if int(row["Popularity"]) < 70 or int(row["NbPlays"]) < 50:
                    continue
                rating = int(row["Rating"])
                puzzles.append((row["PuzzleId"], row["FEN"], row["Moves"], rating, int(row["Popularity"]),
                                row["Themes"], row["GameUrl"], row.get("OpeningTags") or ""))
                themes.extend((t, rating, row["PuzzleId"]) for t in row["Themes"].split())
                kept += 1
                if len(puzzles) >= 5000:
                    flush()
            flush()
            with db:
                db.execute("DELETE FROM theme_counts")
                db.execute("INSERT INTO theme_counts SELECT theme, COUNT(*) FROM puzzle_themes GROUP BY theme")
        finally:
            db.close()

    def stop(self):
        self.stop_flag.set()

    # ---------- solving them ----------

    def _rating(self, db):
        row = db.execute("SELECT rating FROM attempts ORDER BY n DESC LIMIT 1").fetchone()
        return row[0] if row else max(START_RATING, self.skills.level() if self.skills else 0)

    def next(self, theme=None, offset=0, exclude=None):
        """A puzzle near the solver's rating that they have not already solved.

        Themes the solver knows are left out, unless one of them is what was asked for.
        """
        known = self.skills.set("themes") - {theme} if self.skills else set()
        db = self.connect()
        try:
            target = self._rating(db) + int(offset or 0)
            source, args = ("puzzle_themes", [theme]) if theme else ("puzzles", [])
            where = "theme=? AND " if theme else ""
            for width in (75, 200, 500, 4000):
                low = target - width + random.randint(0, width)
                # Start at a random rating in the window and read on from there; the
                # index answers this without ever listing the whole window.
                for start in (low, target - width):
                    found = [r[0] for r in db.execute(
                        "SELECT id FROM " + source + " AS p WHERE " + where +
                        "rating BETWEEN ? AND ? AND id<>? AND NOT EXISTS "
                        "(SELECT 1 FROM attempts a WHERE a.id=p.id) ORDER BY rating LIMIT 200",
                        args + [start, target + width, exclude or ""])]
                    random.shuffle(found)
                    for ident in found:
                        puzzle = self._puzzle(db, ident)
                        if not known & set(puzzle["themes"]):
                            return puzzle
            return None
        finally:
            db.close()

    @staticmethod
    def _puzzle(db, ident):
        row = db.execute("SELECT * FROM puzzles WHERE id=?", (ident,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["moves"], out["themes"] = out["moves"].split(), out["themes"].split()
        return out

    def retry(self):
        """The oldest failure that has not been solved since."""
        db = self.connect()
        try:
            row = db.execute("""SELECT id FROM attempts a WHERE won=0 AND NOT EXISTS
                (SELECT 1 FROM attempts b WHERE b.id=a.id AND b.n>a.n) ORDER BY n LIMIT 1""").fetchone()
            return self._puzzle(db, row[0]) if row else None
        finally:
            db.close()

    def record(self, ident, won, theme=None, rated=True):
        with self.lock:
            db = self.connect()
            try:
                puzzle = db.execute("SELECT rating, themes FROM puzzles WHERE id=?", (ident,)).fetchone()
                if not puzzle:
                    raise ValueError("No such puzzle")
                before = after = self._rating(db)
                seen = db.execute("SELECT 1 FROM attempts WHERE id=?", (ident,)).fetchone()
                # A puzzle met before is practice: knowing the answer is not strength.
                if rated and not seen:
                    played = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
                    swing = 60 if played < 15 else 32 if played < 60 else 18
                    expected = 1 / (1 + 10 ** ((puzzle["rating"] - before) / 400))
                    after = max(400, min(3200, round(before + swing * ((1 if won else 0) - expected))))
                with db:
                    db.execute("INSERT INTO attempts (id,won,puzzle_rating,rating,theme,themes,at) "
                               "VALUES (?,?,?,?,?,?,?)", (ident, int(bool(won)), puzzle["rating"], after,
                                                          theme or None, puzzle["themes"], int(time.time())))
                return {"before": before, "rating": after, "change": after - before, **self._summary(db)}
            finally:
                db.close()

    @staticmethod
    def _summary(db):
        streak = 0
        for row in db.execute("SELECT won FROM attempts ORDER BY n DESC LIMIT 1000"):
            if not row[0]:
                break
            streak += 1
        solved, tried = db.execute("SELECT COALESCE(SUM(won),0), COUNT(*) FROM attempts").fetchone()
        failed = db.execute("""SELECT COUNT(*) FROM attempts a WHERE won=0 AND NOT EXISTS
            (SELECT 1 FROM attempts b WHERE b.id=a.id AND b.n>a.n)""").fetchone()[0]
        return {"streak": streak, "solved": solved, "tried": tried, "to_retry": failed}

    # ---------- a rush ----------

    def rush(self, count=120):
        """A run of puzzles that climbs from easy to very hard."""
        db = self.connect()
        try:
            out, used = [], set()
            for n in range(count):
                target = 700 + 22 * n if n < 70 else 2240 + 8 * (n - 70)
                start = target + random.randint(-40, 40)
                for low, high in ((start, start + 90), (target - 250, target + 250), (0, 4000)):
                    rows = [r for r in db.execute("SELECT id FROM puzzles WHERE rating BETWEEN ? AND ? "
                                                  "ORDER BY rating LIMIT 150", (low, high)) if r[0] not in used]
                    if rows:
                        ident = random.choice(rows)[0]
                        used.add(ident)
                        out.append(self._puzzle(db, ident))
                        break
            out.sort(key=lambda p: p["rating"])
            return {"puzzles": out, "best": self._bests(db)}
        finally:
            db.close()

    @staticmethod
    def _bests(db):
        return {r[0]: r[1] for r in db.execute("SELECT mode, MAX(score) FROM rushes GROUP BY mode")}

    def finish_rush(self, mode, score, best_rating=None):
        if mode not in RUSH_MODES:
            raise ValueError("Unknown rush")
        db = self.connect()
        try:
            before = self._bests(db).get(mode)
            with db:
                db.execute("INSERT INTO rushes (mode,score,best_rating,at) VALUES (?,?,?,?)",
                           (mode, max(0, int(score)), int(best_rating or 0) or None, int(time.time())))
            recent = [dict(r) for r in db.execute("SELECT score, at FROM rushes WHERE mode=? ORDER BY n DESC LIMIT 10",
                                                  (mode,))]
            return {"best": self._bests(db), "record": before is not None and score > before, "recent": recent}
        finally:
            db.close()

    # ---------- the reader's own ----------

    def add_mine(self, puzzle):
        db = self.connect()
        try:
            with db:
                db.execute("INSERT OR IGNORE INTO mine (id,game_id,ply,fen,moves,played,label) "
                           "VALUES (:id,:game_id,:ply,:fen,:moves,:played,:label)", puzzle)
        finally:
            db.close()

    def scanned(self):
        db = self.connect()
        try:
            return {r[0] for r in db.execute("SELECT signature FROM scanned")}
        finally:
            db.close()

    def mark_scanned(self, signature):
        db = self.connect()
        try:
            with db:
                db.execute("INSERT OR IGNORE INTO scanned VALUES (?)", (signature,))
        finally:
            db.close()

    def next_mine(self, exclude=None):
        db = self.connect()
        try:
            row = db.execute("SELECT * FROM mine WHERE due<=? ORDER BY id=?, tried=0, due, id DESC LIMIT 1",
                             (int(time.time()), exclude or "")).fetchone()
            if not row:
                return None
            out = dict(row)
            out["moves"] = out["moves"].split()
            return out
        finally:
            db.close()

    def record_mine(self, ident, won):
        """Solved ones come back after 3, 9, then 27 days; a missed one the next day."""
        db = self.connect()
        try:
            row = db.execute("SELECT interval FROM mine WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ValueError("No such puzzle")
            interval = min(90, max(3, row[0] * 3)) if won else 1
            with db:
                db.execute("UPDATE mine SET tried=tried+1, solved=solved+?, interval=?, due=? WHERE id=?",
                           (int(bool(won)), interval if won else 0, int(time.time()) + interval * 86400 - 3600, ident))
            return {"interval": interval, **self._mine(db)}
        finally:
            db.close()

    def remove_mine(self, ident):
        db = self.connect()
        try:
            with db:
                db.execute("DELETE FROM mine WHERE id=?", (ident,))
            return self._mine(db)
        finally:
            db.close()

    @staticmethod
    def _mine(db):
        total, due = db.execute("SELECT COUNT(*), COALESCE(SUM(due<=?),0) FROM mine", (int(time.time()),)).fetchone()
        return {"mine": total, "mine_due": due}

    def standing(self):
        """The few numbers other pages show, without reading every theme."""
        db = self.connect()
        try:
            return {"rating": self._rating(db), **self._summary(db), **self._mine(db),
                    "puzzles": db.execute("SELECT EXISTS(SELECT 1 FROM puzzles)").fetchone()[0]}
        finally:
            db.close()

    def between(self, start, end):
        """Attempts made in a span of time, in all and by theme. Times are Unix seconds."""
        db, tally, won, tried = self.connect(), {}, 0, 0
        try:
            for row in db.execute("SELECT themes, won FROM attempts WHERE at>=? AND at<?", (start, end)):
                tried += 1
                won += row["won"]
                for theme in (row["themes"] or "").split():
                    cell = tally.setdefault(theme, {"theme": theme, "tried": 0, "solved": 0})
                    cell["tried"] += 1
                    cell["solved"] += row["won"]
        finally:
            db.close()
        return {"tried": tried, "solved": won, "themes": list(tally.values())}

    def status(self):
        db = self.connect()
        try:
            themes = [dict(r) for r in db.execute("SELECT theme, puzzles FROM theme_counts ORDER BY puzzles DESC")]
            total = db.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0]
            tally = {}
            for row in db.execute("SELECT themes, won FROM attempts ORDER BY n DESC LIMIT 2000"):
                for theme in (row["themes"] or "").split():
                    mine = tally.setdefault(theme, [0, 0])
                    mine[0] += row["won"]
                    mine[1] += 1
            for theme in themes:
                theme["solved"], theme["tried"] = tally.get(theme["theme"], (0, 0))
            history = [r[0] for r in db.execute("SELECT rating FROM attempts ORDER BY n DESC LIMIT 100")][::-1]
            return {"puzzles": total, "themes": themes, "rating": self._rating(db), "history": history,
                    "download": dict(self.state), "rush": self._bests(db), **self._mine(db), **self._summary(db)}
        finally:
            db.close()
