"""The reader: which names are theirs, what they did today, and how they are getting on.

Everything here is counted from what actually happened in the library and the trainers.
The stages on the path are practice milestones on the way to a title, not rating estimates.
"""

import datetime
import json
import math
import os
import re
import time

from . import openings, pgnutil
from .known import ENDGAMES

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
  day TEXT NOT NULL, kind TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS goal_days (day TEXT PRIMARY KEY, met INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS endgame_results (
  id TEXT PRIMARY KEY, solved INTEGER NOT NULL DEFAULT 0, tried INTEGER NOT NULL DEFAULT 0,
  best INTEGER, last_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS game_accuracy (
  game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  signature TEXT, white REAL, black REAL);
"""

KINDS = {"puzzles": "Puzzles", "lines": "Repertoire lines", "endgames": "Endgames",
         "reviews": "Games reviewed", "mistakes": "Mistakes replayed", "blindfold": "Blindfold exercises",
         "concepts": "Concept positions", "wins": "Won positions converted"}
# Changed by hand in the goals dialog; a kind set to zero is not asked for.
DEFAULT_GOALS = {"daily": {"puzzles": 10, "lines": 3, "endgames": 0, "reviews": 1, "mistakes": 0, "blindfold": 0},
                 "counts": "any", "rest_days": 1, "stage": None}

# (id, title, the rating it leads to, about, daily plan, milestones). A milestone is
# (measure, target, label). They are amounts of work, never an estimate of strength.
PATH = [
    ("expert", "Towards Expert", 2000, "Stop losing to tactics, and have a repertoire you trust with both colours.",
     {"puzzles": 15, "lines": 5, "endgames": 1, "reviews": 1},
     [("puzzle_rating", 2100, "Reach a puzzle rating of 2100"), ("puzzles_solved", 1000, "Solve 1,000 puzzles"),
      ("endgames_beaten", 6, "Win or hold 6 endgames"), ("lines_learned", 60, "Learn 60 repertoire lines"),
      ("games_reviewed", 30, "Review 30 of your games")]),
    ("master", "Towards National Master", 2200, "Convert what you win, and calculate one move further than your opponent.",
     {"puzzles": 20, "lines": 8, "endgames": 1, "reviews": 1, "mistakes": 3},
     [("puzzle_rating", 2400, "Reach a puzzle rating of 2400"), ("puzzles_solved", 3000, "Solve 3,000 puzzles"),
      ("endgames_beaten", 12, "Win or hold 12 endgames"), ("lines_learned", 150, "Learn 150 repertoire lines"),
      ("games_reviewed", 80, "Review 80 of your games")]),
    ("fm", "Towards FIDE Master", 2300, "Prepare for the person, and play theoretical endings exactly.",
     {"puzzles": 20, "lines": 12, "endgames": 2, "reviews": 1, "mistakes": 5},
     [("puzzle_rating", 2600, "Reach a puzzle rating of 2600"), ("puzzles_solved", 8000, "Solve 8,000 puzzles"),
      ("endgames_beaten", 17, "Win or hold 17 endgames"), ("lines_learned", 300, "Learn 300 repertoire lines"),
      ("games_reviewed", 200, "Review 200 of your games")]),
    ("im", "Towards International Master", 2400, "Hold a norm performance for a whole event.",
     {"puzzles": 25, "lines": 15, "endgames": 2, "reviews": 1, "mistakes": 5},
     [("puzzle_rating", 2700, "Reach a puzzle rating of 2700"), ("puzzles_solved", 15000, "Solve 15,000 puzzles"),
      ("endgames_beaten", 21, "Win or hold 21 endgames"), ("lines_learned", 500, "Learn 500 repertoire lines"),
      ("games_reviewed", 400, "Review 400 of your games")]),
]


def today():
    return datetime.date.today()


def place(site):
    site = (site or "").lower()
    return "lichess" if "lichess" in site else "chess.com" if "chess.com" in site else "Over the board"


TAG = re.compile(r'^\[(UTCDate|UTCTime|WhiteRatingDiff|BlackRatingDiff) "([^"]*)"\]', re.M)


def win_percent(cp):
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * max(-1000, min(1000, cp)))) - 1)


def evaluations(text):
    """White's centipawns after each main-line move, the start included; None where unscored."""
    out, depth = [15], 0
    for token in pgnutil.TOKEN_RE.finditer(pgnutil.movetext(text)):
        if token.group(2):
            depth += 1
        elif token.group(3):
            depth = max(0, depth - 1)
        elif depth:
            continue
        elif token.group(7) and len(token.group(7)) > 1:
            out.append(None)
        elif token.group(1):
            found = re.search(r"\[%eval\s+(#?)(-?\d+(?:\.\d+)?)", token.group(1))
            if found and len(out) > 1:
                value = float(found[2])
                out[-1] = (1000 if value > 0 or found[2] == "0" else -1000) if found[1] else round(value * 100)
    return out


def accuracy(text):
    """(white, black) by lichess's published formula, or (None, None) without evaluations.

    The page's own review does the same sum; this one serves the charts, which need it for
    hundreds of games at once.
    """
    cps = evaluations(text)
    # A mated position is often left unscored; a game mostly unscored is not judged.
    if len(cps) < 8 or sum(c is not None for c in cps) < 0.9 * len(cps):
        return None, None
    wins, last = [], 15
    for cp in cps:
        last = cp if cp is not None else last
        wins.append(win_percent(last))
    window = max(2, min(8, round(len(wins) / 10)))
    sides = {0: [], 1: []}
    for i in range(1, len(wins)):
        before, after = (wins[i - 1], wins[i]) if i % 2 else (100 - wins[i - 1], 100 - wins[i])
        score = max(0, min(100, 103.1668100711649 * math.exp(-0.04354415386753951 * max(0, before - after))
                           - 3.166924740191411 + 1))
        around = wins[max(0, min(i - window // 2, len(wins) - window)):][:window]
        mean = sum(around) / len(around)
        weight = max(0.5, min(12, math.sqrt(sum((w - mean) ** 2 for w in around) / len(around))))
        sides[(i - 1) % 2].append((score, weight))
    out = []
    for rows in (sides[0], sides[1]):
        weighted = sum(s * w for s, w in rows) / sum(w for _, w in rows)
        harmonic = len(rows) / sum(1 / max(s, 0.1) for s, _ in rows)
        out.append(round((weighted + harmonic) / 2, 1))
    return tuple(out)


class Me:
    def __init__(self, library, puzzles, sync, lichess_name, known=None):
        self.known = known
        self.library = library
        self.puzzles = puzzles
        self.sync = sync
        self.lichess_name = lichess_name
        self._played = {}
        library.connect().executescript(SCHEMA)

    # Given by the plan: the reader's rating, and the weekdays their schedule leaves free.
    strength = staticmethod(lambda: 0)
    free_days = staticmethod(lambda: ())

    # ---------- when a game was played, and the rating it left ----------

    def played(self, rows):
        """The rows in the order they were played, each with the reader's side of it added:
        `elo` going in, `after` coming out, and `known` when the game itself says so.

        A date is not enough for the order, because an account arrives newest game first.
        And lichess writes the rating held before a game, with what it changed beside it.
        """
        names, db = self.names(), self.library.connect()
        rows = [dict(r) for r in rows]
        missing = [r["id"] for r in rows if self._played.get(r["id"], (None,))[0] != r["signature"]]
        for start in range(0, len(missing), 400):
            part, files = missing[start:start + 400], {}
            for r in db.execute("SELECT id, signature, path, byte_offset, byte_length FROM games WHERE id IN (%s)"
                                % ",".join("?" * len(part)), part):
                files.setdefault(r["path"], []).append(r)
            for path, held in files.items():
                try:
                    with open(os.path.join(self.library.dir, path), "rb") as handle:
                        for r in held:
                            handle.seek(r["byte_offset"])
                            tags = dict(TAG.findall(handle.read(min(r["byte_length"], 3000)).decode("utf-8", "replace")))
                            self._played[r["id"]] = (
                                r["signature"], tags.get("UTCDate", "") + " " + tags.get("UTCTime", ""),
                                *(int(d) if re.fullmatch(r"[+-]?\d{1,4}", d or "") else None
                                  for d in (tags.get("WhiteRatingDiff"), tags.get("BlackRatingDiff"))))
                except OSError:
                    continue                                # the index still has the date and the rating
        for r in rows:
            _, at, white, black = self._played.get(r["id"], (None, "", None, None))
            mine = r["white"] in names
            change = white if mine else black
            r["elo"] = r["white_elo"] if mine else r["black_elo"]
            r["known"], r["at"] = change is not None, at
            r["after"] = r["elo"] + (change or 0) if r["elo"] else None
        rows.sort(key=lambda r: (r["date"] or "", r["at"], r["id"]))
        return rows

    # ---------- which player is the reader ----------

    def listed(self):
        try:
            return json.loads(self.library.setting("my_names") or "[]")
        except ValueError:
            return []

    def names(self):
        """Every spelling of the reader's name that the library actually holds."""
        wanted = self.listed() + [a["user"] for a in self.sync.accounts()] + [self.lichess_name() or ""]
        # ChessBase writes "Fischer,Robert" and everybody else "Fischer, Robert".
        wanted = {form for w in wanted if w and w.strip() for form in
                  (w.strip(), re.sub(r",\s*", ", ", w.strip()), re.sub(r",\s*", ",", w.strip()))}
        found = []
        for name in wanted:
            for row in self.library.connect().execute(
                    "SELECT name FROM player_totals WHERE games>0 AND name=? COLLATE NOCASE", (name,)):
                if row[0] not in found:
                    found.append(row[0])
        return found

    def set_names(self, names):
        clean = []
        for name in names or []:
            name = str(name).strip()[:100]
            if name and name not in clean:
                clean.append(name)
        self.library.setting("my_names", json.dumps(clean[:20]))
        return self.identity()

    def identity(self):
        return {"names": self.names(), "listed": self.listed(),
                "accounts": [a["user"] for a in self.sync.accounts()]}

    def unindexed(self):
        names = self.names()
        if not names:
            return {"games": 0, "collections": []}
        marks = ",".join("?" * len(names))
        rows = self.library.connect().execute(
            "SELECT c.id, c.name, COUNT(*) AS games FROM games g JOIN collections c ON c.id=g.collection_id "
            "WHERE (g.white IN (%s) OR g.black IN (%s)) AND g.ply_count>0 "
            "AND NOT EXISTS (SELECT 1 FROM positions p WHERE p.game_id=g.id) "
            "GROUP BY c.id ORDER BY 3 DESC" % (marks, marks), names * 2).fetchall()
        return {"games": sum(r["games"] for r in rows), "collections": [dict(r) for r in rows]}

    # ---------- goals and the streak ----------

    def goals(self):
        out = json.loads(json.dumps(DEFAULT_GOALS))
        try:
            stored = json.loads(self.library.setting("goals") or "{}")
        except ValueError:
            stored = {}
        out["daily"].update({k: v for k, v in stored.pop("daily", {}).items() if k in KINDS})
        out.update({k: v for k, v in stored.items() if k in out})
        return out

    def set_goals(self, body):
        goals = self.goals()
        for kind, count in (body.get("daily") or {}).items():
            if kind in KINDS:
                goals["daily"][kind] = max(0, min(500, int(count or 0)))
        if body.get("counts") in ("any", "goal"):
            goals["counts"] = body["counts"]
        if "rest_days" in body:
            goals["rest_days"] = max(0, min(3, int(body["rest_days"])))
        if "stage" in body:
            goals["stage"] = body["stage"] if body["stage"] in [p[0] for p in PATH] else None
        if not any(goals["daily"].values()):
            raise ValueError("Set at least one daily goal")
        self.library.setting("goals", json.dumps(goals))
        self._judge(today().isoformat())
        return self.overview()

    def did(self, kind, count=1):
        if kind not in KINDS:
            raise ValueError("Unknown activity")
        count, day = max(1, min(100, int(count))), today().isoformat()
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT INTO activity VALUES (?,?,?) ON CONFLICT(day,kind) DO UPDATE SET "
                       "count=count+excluded.count", (day, kind, count))
        self._judge(day)

    def _day(self, day):
        return {r[0]: r[1] for r in self.library.connect().execute(
            "SELECT kind, count FROM activity WHERE day=?", (day,))}

    def _judge(self, day):
        """Whether today's goal is met is settled today: raising a goal later must not
        take back a day that was already earned."""
        done, goals = self._day(day), self.goals()["daily"]
        met = all(done.get(k, 0) >= n for k, n in goals.items() if n)
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT INTO goal_days VALUES (?,?) ON CONFLICT(day) DO UPDATE SET met=max(met,excluded.met)",
                       (day, int(met)))

    def met(self, day):
        """A finished training session is a day's work, whatever the separate goals say."""
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT OR REPLACE INTO goal_days VALUES (?,1)", (day,))

    def streak(self):
        """Days in a row, allowing the chosen number of days off in any seven.

        A day the weekly schedule leaves free is not a day off: nothing was asked of it.

        Today never breaks a streak: it is not over yet.
        """
        goals, db = self.goals(), self.library.connect()
        if goals["counts"] == "goal":
            days = {r[0] for r in db.execute("SELECT day FROM goal_days WHERE met=1")}
        else:
            days = {r[0] for r in db.execute("SELECT DISTINCT day FROM activity WHERE count>0")}
        now, free = today(), set(self.free_days())

        def run(start):
            length, day, missed = 0, start, []
            while True:
                if day.isoformat() in days:
                    length += 1
                elif day != now and day.weekday() not in free:
                    missed = [m for m in missed if (m - day).days < 7] + [day]
                    if len(missed) > goals["rest_days"]:
                        return length
                day -= datetime.timedelta(days=1)
                if (start - day).days > 3700:
                    return length
        current = run(now)
        best = max([current] + [run(datetime.date.fromisoformat(d)) for d in sorted(days)[-400:]]) if days else 0
        return {"current": current, "best": best, "today": now.isoformat() in days}

    def calendar(self, weeks=16):
        start = today() - datetime.timedelta(days=today().weekday() + 7 * (weeks - 1))
        db = self.library.connect()
        totals = {r[0]: r[1] for r in db.execute(
            "SELECT day, SUM(count) FROM activity WHERE day>=? GROUP BY day", (start.isoformat(),))}
        met = {r[0] for r in db.execute("SELECT day FROM goal_days WHERE met=1 AND day>=?", (start.isoformat(),))}
        return [{"day": d, "count": totals.get(d, 0), "met": d in met}
                for d in ((start + datetime.timedelta(days=i)).isoformat() for i in range((today() - start).days + 1))]

    # ---------- the path ----------

    def measures(self):
        db = self.library.connect()
        puzzles = self.puzzles.standing()
        learned = due = lines = 0
        for rep in db.execute("SELECT data FROM repertoires"):
            for line in (json.loads(rep["data"] or "{}").get("lines") or []):
                lines += 1
                learned += (line.get("successes") or 0) >= 2
                due += not line.get("due") or line["due"] <= time.time() * 1000
        return {"puzzle_rating": puzzles["rating"] if puzzles["tried"] else 0,
                "puzzles_solved": puzzles["solved"], "lines_learned": learned,
                "endgames_beaten": len({r[0] for r in db.execute("SELECT id FROM endgame_results WHERE solved>0")
                                        if r[0] in ENDGAMES} | (self.known.set("endgames") if self.known else set())),
                "games_reviewed": db.execute("SELECT COALESCE(SUM(count),0) FROM activity WHERE kind='reviews'")
                .fetchone()[0], "lines": lines, "lines_due": due, "to_retry": puzzles["to_retry"],
                "mine_due": puzzles["mine_due"], "mine": puzzles["mine"], "puzzles": puzzles["puzzles"]}

    def path(self, measures):
        stages = []
        strength = self.strength()
        for ident, title, rating, about, daily, marks in PATH:
            steps = [{"label": label, "value": min(measures[m], target), "target": target,
                      "done": measures[m] >= target} for m, target, label in marks]
            stages.append({"id": ident, "title": title, "about": about, "daily": daily, "steps": steps, "rating": rating,
                           "passed": strength >= rating,
                           "done": all(s["done"] for s in steps)})
        chosen = self.goals()["stage"]
        # Left to itself the path stands where the rating does, or at the first unfinished stage.
        current = next((s["id"] for s in stages if s["id"] == chosen), None) or \
            next((s["id"] for s in stages if not s["done"] and not s["passed"]), stages[-1]["id"])
        return {"stages": stages, "current": current, "chosen": bool(chosen)}

    def overview(self):
        goals, done, measures = self.goals(), self._day(today().isoformat()), self.measures()
        names, recent = self.names(), []
        if names:
            marks = ",".join("?" * len(names))
            recent = [dict(r) for r in self.library.connect().execute(
                "SELECT id, signature, white, black, white_elo, black_elo, result, date, speed, opening, has_annotations "
                "FROM games WHERE white IN (%s) OR black IN (%s) ORDER BY date DESC, id DESC LIMIT 60"
                % (marks, marks), names * 2)]
            recent = self.played(recent)[:-7:-1]
            for game in recent:
                game["side"] = "w" if game["white"] in names else "b"
        return {"goals": goals, "kinds": KINDS, "done": done, "streak": self.streak(), "calendar": self.calendar(),
                "met": all(done.get(k, 0) >= n for k, n in goals["daily"].items() if n),
                "measures": measures, "path": self.path(measures), "recent": recent, "me": self.identity()}

    # ---------- endgames ----------

    def endgames(self):
        return {r["id"]: dict(r) for r in self.library.connect().execute("SELECT * FROM endgame_results")}

    def endgame(self, ident, won, moves=None):
        ident = str(ident)[:60]
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT INTO endgame_results VALUES (?,?,1,?,?) ON CONFLICT(id) DO UPDATE SET "
                       "solved=solved+excluded.solved, tried=tried+1, last_at=excluded.last_at, "
                       "best=CASE WHEN excluded.best IS NULL THEN best WHEN best IS NULL THEN excluded.best "
                       "ELSE min(best,excluded.best) END",
                       (ident, int(bool(won)), int(moves) if won and moves else None, int(time.time())))
        if won:
            self.did("endgames")
        return {"results": self.endgames()}

    # ---------- progress ----------

    def _accuracies(self, rows, budget=1.5):
        """Accuracy for games that carry evaluations, worked out once each and kept."""
        db, out, fresh = self.library.connect(), {}, []
        known = {}
        ids = [r["id"] for r in rows]
        for start in range(0, len(ids), 400):
            part = ids[start:start + 400]
            known.update({r["game_id"]: r for r in db.execute(
                "SELECT * FROM game_accuracy WHERE game_id IN (%s)" % ",".join("?" * len(part)), part)})
        deadline = time.time() + budget
        pending = 0
        for row in rows:
            held = known.get(row["id"])
            if held and held["signature"] == row["signature"]:
                out[row["id"]] = (held["white"], held["black"])
            elif time.time() > deadline:
                pending += 1
            else:
                text = self.library.game_pgn(row["id"]) or ""
                out[row["id"]] = accuracy(text) if "%eval" in text else (None, None)
                fresh.append((row["id"], row["signature"], *out[row["id"]]))
        if fresh:
            with self.library._write_lock, db:
                db.executemany("INSERT OR REPLACE INTO game_accuracy VALUES (?,?,?,?)", fresh)
        return out, pending

    def progress(self, speed=None, months=None):
        names = self.names()
        if not names:
            return {"me": self.identity(), "games": 0}
        marks = ",".join("?" * len(names))
        rows = self.library.connect().execute(
            "SELECT id, signature, white, black, white_elo, black_elo, result, date, speed, site, opening, eco, "
            "has_annotations FROM games WHERE white IN (%s) OR black IN (%s) ORDER BY date, id" % (marks, marks),
            names * 2).fetchall()
        rows = self.played(rows)
        speeds, standing = {}, {}
        for row in rows:
            # The newest rating at each time control on each site, whatever period is being looked at.
            if row["after"] and place(row["site"]) != "Over the board" and row["speed"]:
                cell = standing.setdefault((place(row["site"]), row["speed"]), {"games": 0, "best": 0})
                cell.update(rating=row["after"], day=(row["date"] or "").replace(".", "-"), games=cell["games"] + 1,
                            best=max(cell["best"], row["after"]))
            speeds[row["speed"] or "unknown"] = speeds.get(row["speed"] or "unknown", 0) + 1
        speed = speed if speed in speeds or speed == "all" else (max(speeds, key=speeds.get) if speeds else "all")
        since = (today() - datetime.timedelta(days=round(30.44 * int(months)))).strftime("%Y.%m.%d") if months else ""
        chosen = [r for r in rows if (speed == "all" or (r["speed"] or "unknown") == speed)
                  and (r["date"] or "") >= since]
        accuracies, pending = self._accuracies([r for r in chosen if r["has_annotations"]][-3000:])

        def bucket():
            return {"games": 0, "wins": 0, "draws": 0, "losses": 0}
        ratings, by_month, by_opening, latest, totals = {}, {}, {}, {}, bucket()
        month_accuracy = {}
        for row in chosen:
            white = row["white"] in names
            score = {"1-0": 1, "0-1": 0, "1/2-1/2": 0.5}.get(row["result"])
            date = row["date"] or ""
            dated = bool(re.match(r"\d{4}\.\d\d\.\d\d$", date)) and not date.startswith("0000")
            if row["after"] and dated and speed != "all":
                ratings.setdefault(place(row["site"]), {})[date.replace(".", "-")] = row["after"]     # the last game of a day
            if row["id"] in accuracies and dated:
                mine = accuracies[row["id"]][0 if white else 1]
                if mine is not None:
                    month_accuracy.setdefault(date[:7].replace(".", "-"), []).append(mine)
            if score is None:
                continue
            score = score if white else 1 - score
            outcome = "wins" if score == 1 else "draws" if score == 0.5 else "losses"
            family = (row["opening"] or "Unnamed").split(":")[0].split(",")[0]
            latest["w" if white else "b", family] = row["id"]
            cells = [totals, by_opening.setdefault(("w" if white else "b", family), bucket())]
            if dated:
                cells.append(by_month.setdefault(date[:7].replace(".", "-"), bucket()))
            for cell in cells:
                cell["games"] += 1
                cell[outcome] += 1

        def scored(cell):
            cell["score_pct"] = round(100 * (cell["wins"] + cell["draws"] / 2) / cell["games"], 1)
            return cell
        return {
            "me": self.identity(), "games": len(chosen), "speed": speed, "speeds": speeds,
            "totals": scored(totals) if totals["games"] else totals,
            "ratings": [{"site": where, "points": [{"day": d, "rating": r} for d, r in sorted(days.items())]}
                        for where, days in ratings.items()],
            "standing": [{"site": k[0], "speed": k[1], **v} for k, v in standing.items()],
            "accuracy": [{"month": m, "accuracy": round(sum(v) / len(v), 1), "games": len(v)}
                         for m, v in sorted(month_accuracy.items())],
            "accuracy_pending": pending,
            "months": [{"month": m, **scored(c)} for m, c in sorted(by_month.items())][-24:],
            "openings": self._with_moves(sorted(
                ({"color": k[0], "name": k[1], "id": latest[k], **scored(c)} for k, c in by_opening.items()),
                key=lambda o: -o["games"])[:40]),
        }

    # ---------- the week ----------

    def _week_games(self, names, first, last):
        """The reader's games in a span of days, each with their side and points."""
        marks = ",".join("?" * len(names))
        rows = self.library.connect().execute(
            "SELECT id, signature, white, black, white_elo, black_elo, result, date, speed, site, opening FROM games "
            "WHERE (white IN (%s) OR black IN (%s)) AND date>=? AND date<=? ORDER BY date, id" % (marks, marks),
            names * 2 + [first.strftime("%Y.%m.%d"), last.strftime("%Y.%m.%d")]).fetchall() if names else []
        out = []
        for row in self.played(rows):
            white = row["white"] in names
            score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(row["result"])
            if score is not None:
                out.append({**row, "side": "w" if white else "b", "points": score if white else 1 - score,
                            "place": place(row["site"])})
        return out

    def _rating_before(self, names, first, where, speed):
        """The rating the reader's last earlier game left them with."""
        marks = ",".join("?" * len(names))
        rows = self.library.connect().execute(
                "SELECT id, signature, date, white, white_elo, black_elo, site FROM games WHERE (white IN (%s) OR black IN (%s)) "
                "AND date<? AND date GLOB '[12][0-9][0-9][0-9].[01][0-9].[0-3][0-9]' AND speed IS ? "
                "ORDER BY date DESC, id DESC LIMIT 200" % (marks, marks),
                names * 2 + [first.strftime("%Y.%m.%d"), speed]).fetchall()
        return next((r["after"] for r in reversed(self.played(rows)) if r["after"] and place(r["site"]) == where), None)

    def week(self, back=None):
        """One week, Monday to Sunday, beside the one before. 0 is the week now running.

        Left to itself it is the last finished week, unless nothing happened in it.
        """
        if back is None:
            last = self.week(1)
            return last if last["games"]["games"] or last["days_active"] else self.week(0)
        back = max(0, min(520, int(back)))
        first = today() - datetime.timedelta(days=today().weekday() + 7 * back)
        names, day = self.names(), datetime.timedelta(days=1)

        def tally(games):
            cell = {"games": len(games), "wins": sum(g["points"] == 1 for g in games),
                    "draws": sum(g["points"] == 0.5 for g in games), "losses": sum(g["points"] == 0 for g in games)}
            cell["score_pct"] = round(100 * sum(g["points"] for g in games) / len(games), 1) if games else None
            return cell

        def practice(start):
            out = {}
            for row in self.library.connect().execute(
                    "SELECT kind, SUM(count) FROM activity WHERE day>=? AND day<=? GROUP BY kind",
                    (start.isoformat(), (start + 6 * day).isoformat())):
                out[row[0]] = row[1]
            return out

        def seconds(date):
            return int(datetime.datetime.combine(date, datetime.time()).timestamp())
        games = self._week_games(names, first, first + 6 * day)
        ratings, openings_lost = {}, {}
        for game in games:
            if game["elo"]:
                cell = ratings.setdefault((game["place"], game["speed"]),
                                          {"games": 0, "first": game["elo"], "known": game["known"]})
                cell["games"] += 1
                cell["now"] = game["after"]
            family = (game["opening"] or "").split(":")[0].split(",")[0]
            if family:
                cell = openings_lost.setdefault((game["side"], family), {"games": 0, "points": 0.0})
                cell["games"] += 1
                cell["points"] += game["points"]
                cell["id"] = game["id"]
        moved = []
        for (where, speed), cell in sorted(ratings.items(), key=lambda kv: -kv[1]["games"])[:4]:
            # chess.com writes the rating a game left, so there the start is the game before it.
            was = None if cell["known"] else self._rating_before(names, first, where, speed)
            moved.append({"site": where, "speed": speed, "games": cell["games"], "rating": cell["now"],
                          "change": cell["now"] - (was or cell["first"])})
        # What an opening cost is what an even score would have earned and it did not.
        costly = [{"color": k[0], "name": k[1], "games": c["games"], "id": c["id"],
                   "score_pct": round(100 * c["points"] / c["games"], 1), "dropped": c["games"] / 2 - c["points"]}
                  for k, c in openings_lost.items() if c["games"] >= 2 and c["points"] < c["games"] / 2]
        costly.sort(key=lambda c: (-c["dropped"], -c["games"]))
        days = self.library.connect().execute(
            "SELECT COUNT(DISTINCT a.day), (SELECT COUNT(*) FROM goal_days WHERE met=1 AND day>=? AND day<=?) "
            "FROM activity a WHERE a.count>0 AND a.day>=? AND a.day<=?",
            (first.isoformat(), (first + 6 * day).isoformat()) * 2).fetchone()
        return {"back": back, "first": first.isoformat(), "last": (first + 6 * day).isoformat(), "names": names,
                "games": tally(games), "games_before": tally(self._week_games(names, first - 7 * day, first - day)),
                "ratings": moved, "opening": self._with_moves(costly[:1])[0] if costly else None,
                "puzzles": self.puzzles.between(seconds(first), seconds(first + 7 * day)),
                "practice": practice(first), "practice_before": practice(first - 7 * day), "kinds": KINDS,
                "days_active": days[0], "days_met": days[1], "streak": self.streak()}

    def _with_moves(self, rows):
        """The moves that reach each opening, taken from the latest game in it."""
        for row in rows:
            sans = pgnutil.moves(self.library.game_pgn(row.pop("id")) or "", 24)
            row["moves"] = []
            for step in openings.progression(sans):
                if step["opening"].split(":")[0].split(",")[0] == row["name"]:
                    row["moves"] = sans[:step["ply"]]
                    break
        return rows
