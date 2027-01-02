"""A training plan built from the reader's own slow games.

Every move that gave away winning chances is put in one of five areas, and the areas are
ranked by what they cost. That ranking, and nothing else, decides what a session trains.
It says where points go; it is not a rating estimate and does not claim to be one.
"""

import datetime
import json
import re
import threading
import time
import uuid

from . import pgnutil
from .chess import Chess, START
from .engine import Engine, EngineError
from .known import ENDGAMES
from .me import evaluations, place, today, win_percent

SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_games (
  game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  signature TEXT, side TEXT NOT NULL, measured TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_ratings (
  day TEXT NOT NULL, kind TEXT NOT NULL, rating INTEGER NOT NULL, PRIMARY KEY (day, kind)) WITHOUT ROWID;
"""

SLIP, BIG, GIFT, WINNING = 10, 20, 15, 85                   # points of winning chance
WINDOW = 60                                                 # the newest games a plan is made from
AREAS = {
    "missed": ("Punishing mistakes", "Moves where your opponent had just gone wrong and you let it pass."),
    "winning": ("Winning won games", "Points given back when you were already clearly winning."),
    "opening": ("Openings", "Points lost in your first ten moves."),
    "middlegame": ("Middlegame decisions", "Points lost from move 11 to move 30."),
    "endgame": ("Late-game technique", "Points lost after move 30."),
}
RATING_KINDS = ("US Chess", "FIDE", "Other")
MINUTES = (15, 30, 45, 60, 90, 120)
# What a scheduled session can be about. The areas are trained in turn; an empty list is for
# what happens away from the trainers, and is ticked off by hand or by the game itself.
FOCUS = {
    "auto": ("Your weak spots", None),
    "openings": ("Openings", ["opening"]),
    "calculation": ("Calculation", ["missed", "middlegame"]),
    "middlegame": ("Middlegame and conversion", ["middlegame", "winning"]),
    "endgames": ("Endgames", ["endgame"]),
    "concepts": ("Concepts", ["concepts"]),
    "review": ("Review your games", ["review"]),
    "game": ("Play a slow game", []),
    "lesson": ("Lesson with a coach", []),
}
# A rating is only the first condition for some of these; the page links to the full rules.
TITLES = (
    ("US Chess", "https://new.uschess.org/", (("Expert", 2000, 0), ("National Master", 2200, 0), ("Senior Master", 2400, 0))),
    ("FIDE", "https://handbook.fide.com/", (("Candidate Master", 2200, 0), ("FIDE Master", 2300, 0),
                                            ("International Master", 2400, 3), ("Grandmaster", 2500, 3))),
)
DEFAULT = {"on": False, "target": 2200, "minutes": 30, "tournament": [], "weekly_games": 2, "declined": [], "norms": {}}
CLOCK = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+)")


def measure(scores, side, first="w", clocks=(), control="", number=1):
    """What one game cost its player. `scores` are White's centipawns, the start included."""
    chances, last = [], 15
    for score in scores:
        last = score if score is not None else last
        chances.append(win_percent(last))
    out = {"moves": 0, "big": 0, "lost": {a: 0 for a in AREAS}, "slips": [], "gifts": 0, "missed": 0, "rushed": 0}
    best, gift = 0, False
    found = re.match(r"(\d+)\+(\d+)$", control or "")
    base, extra = (int(found[1]), int(found[2])) if found else (0, 0)
    for i in range(1, len(chances)):
        mover = first if i % 2 else ("b" if first == "w" else "w")
        before, after = chances[i - 1], chances[i]
        if mover == "b":
            before, after = 100 - before, 100 - after
        drop = max(0, before - after)
        if mover != side:
            gift = drop >= GIFT
            out["gifts"] += gift
            continue
        out["moves"] += 1
        best = max(best, before)
        if drop >= SLIP:
            move = number + (i - (1 if first == "w" else 0)) // 2
            area = "missed" if gift and drop >= GIFT else "winning" if before >= WINNING else \
                "opening" if move <= 10 else "middlegame" if move <= 30 else "endgame"
            out["missed"] += area == "missed"
            out["lost"][area] += round(drop, 1)
            out["slips"].append([i - 1, area, round(drop, 1), round(before)])
            if drop >= BIG:
                out["big"] += 1
                # A big mistake played at once with plenty of time left is a habit, not a blind spot.
                if base and i > 2 and len(clocks) >= i:
                    spent, left = clocks[i - 3] + extra - clocks[i - 1], clocks[i - 1]
                    out["rushed"] += 0 <= spent <= max(5, base // 90) and left > base / 4
        gift = False
    final = chances[-1] if side == "w" else 100 - chances[-1]
    out["best"], out["final"], out["clocked"] = round(best), round(final), bool(base and clocks)
    return out


class Plan:
    def __init__(self, library, me, puzzles, concepts, engine=None):
        self.library, self.me, self.puzzles, self.concepts = library, me, puzzles, concepts
        self.engine = engine or Engine(threads=1, hash_mb=64)
        self.lock = threading.Lock()
        self.stopping = False
        self.state = {"running": False, "done": 0, "total": 0, "error": None}
        library.connect().executescript(SCHEMA)

    # ---------- choices ----------

    def options(self):
        out = dict(DEFAULT)
        try:
            out.update({k: v for k, v in json.loads(self.library.setting("plan") or "{}").items() if k in DEFAULT})
        except ValueError:
            pass
        return out

    def set_options(self, body):
        options = self.options()
        if "on" in body:
            options["on"] = bool(body["on"])
        if "target" in body:
            options["target"] = max(1800, min(2900, int(body["target"])))
        if "minutes" in body:
            options["minutes"] = min(MINUTES, key=lambda m: abs(m - int(body["minutes"])))
        if "weekly_games" in body:
            options["weekly_games"] = max(0, min(14, int(body["weekly_games"])))
        if "norms" in body:
            options["norms"] = {t: max(0, min(9, int(body["norms"].get(t) or 0))) for t in ("International Master", "Grandmaster")}
        for key in ("tournament", "declined"):
            if key in body:
                options[key] = sorted({int(i) for i in body[key]})
        self.library.setting("plan", json.dumps(options))
        return self.status()

    # ---------- over-the-board ratings ----------

    def ratings(self):
        return [dict(r) for r in self.library.connect().execute("SELECT day, kind, rating FROM plan_ratings ORDER BY day")]

    def add_rating(self, rating, kind, day=None):
        rating, kind = int(rating), kind if kind in RATING_KINDS else RATING_KINDS[0]
        if not 100 <= rating <= 3000:
            raise ValueError("Give a rating between 100 and 3000")
        day = datetime.date.fromisoformat(day).isoformat() if day else today().isoformat()
        if day > today().isoformat():
            raise ValueError("That date has not come yet")
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT OR REPLACE INTO plan_ratings VALUES (?,?,?)", (day, kind, rating))
        return self.status()

    def remove_rating(self, day, kind):
        with self.library._write_lock, self.library.connect() as db:
            db.execute("DELETE FROM plan_ratings WHERE day=? AND kind=?", (day, kind))
        return self.status()

    def titles(self):
        """Both ladders, with where the reader's own ratings put them. A rung once reached stays reached."""
        held, out = self.ratings(), []
        norms = self.options()["norms"]
        for system, link, rungs in TITLES:
            mine = [r["rating"] for r in held if r["kind"] == system]
            best = max(mine, default=0)
            steps = [{"title": t, "rating": r, "norms": n, "have": norms.get(t, 0), "reached": best >= r,
                      "done": best >= r and norms.get(t, 0) >= n} for t, r, n in rungs]
            out.append({"system": system, "link": link, "rating": mine[-1] if mine else None, "steps": steps,
                        "next": next((s["title"] for s in steps if not s["done"]), None)})
        return out

    def rated(self):
        """The latest over-the-board rating, the higher one of US Chess and FIDE, or 0."""
        latest = {r["kind"]: r["rating"] for r in self.ratings()}
        return max((latest.get(k, 0) for k in ("US Chess", "FIDE")), default=0)

    # ---------- the weekly schedule ----------

    def _json(self, key, empty):
        try:
            return json.loads(self.library.setting(key) or "null") or empty
        except ValueError:
            return empty

    def slots(self):
        return self._json("plan_schedule", [])

    def set_schedule(self, slots):
        held, out = {s["id"]: s for s in self.slots()}, []
        for slot in (slots or [])[:28]:
            day, focus = int(slot["day"]), str(slot.get("focus") or "auto")
            if not 0 <= day <= 6 or focus not in FOCUS:
                raise ValueError("Choose a day and what to work on")
            old = held.get(slot.get("id"))
            # A session put on another weekday starts afresh: its past days were never on the plan.
            kept = old if old and old["day"] == day else None
            out.append({"id": kept["id"] if kept else uuid.uuid4().hex[:8], "day": day, "focus": focus,
                        "minutes": min(MINUTES, key=lambda m: abs(m - int(slot.get("minutes") or 60))),
                        "since": kept["since"] if kept else today().isoformat()})
        out.sort(key=lambda s: s["day"])
        self.library.setting("plan_schedule", json.dumps(out))
        return self.week_plan()

    def free_days(self):
        slots = self.slots()
        return set(range(7)) - {s["day"] for s in slots} if slots else set()

    def _mark(self, key, state, to=None):
        log = self._json("plan_schedule_log", {})
        old = (today() - datetime.timedelta(days=120)).isoformat()
        log = {k: v for k, v in log.items() if k[:10] >= old}
        log[key] = {"state": state, **({"to": to} if to else {})}
        self.library.setting("plan_schedule_log", json.dumps(log))

    def week_plan(self, back=0):
        """One Monday to Sunday of it: what was done, what was missed, what is still to come."""
        now, log, slots = today(), self._json("plan_schedule_log", {}), self.slots()
        first = now - datetime.timedelta(days=now.weekday() + 7 * max(-8, min(12, int(back or 0))))
        played = {(g["date"] or "").replace(".", "-") for g in self.games()} if any(s["focus"] == "game" for s in slots) else set()
        days = {(first + datetime.timedelta(days=i)).isoformat(): [] for i in range(7)}

        def entry(slot, due, shown, note):
            state = note.get("state")
            if state in (None, "moved"):
                done = slot["focus"] == "game" and shown in played
                state = "done" if done else "today" if shown == now.isoformat() else "missed" if shown < now.isoformat() else "coming"
            return {"key": due + "/" + slot["id"], "focus": slot["focus"], "title": FOCUS[slot["focus"]][0], "minutes": slot["minutes"],
                    "state": state, "by_hand": not FOCUS[slot["focus"]][1] and slot["focus"] != "auto", "moved": shown != due}
        # A moved session can come from the week before or go to the week after.
        for i in range(-14, 21):
            date = first + datetime.timedelta(days=i)
            due = date.isoformat()
            for slot in slots:
                if slot["day"] == date.weekday() and due >= slot["since"]:
                    note = log.get(due + "/" + slot["id"], {})
                    shown = note.get("to") or due
                    if shown in days:
                        days[shown].append(entry(slot, due, shown, note))
        return {"first": first.isoformat(), "slots": slots, "focus": {k: v[0] for k, v in FOCUS.items()},
                "days": [{"day": d, "sessions": s} for d, s in days.items()]}

    def change(self, body):
        """Move one session to another day, skip it, or tick it off."""
        key, what = str(body.get("key") or ""), body.get("do")
        due, _, ident = key.partition("/")
        if what not in ("move", "skip", "done") or not any(s["id"] == ident for s in self.slots()):
            raise ValueError("That session is not on your schedule any more")
        datetime.date.fromisoformat(due)
        if what == "move":
            to = datetime.date.fromisoformat(str(body.get("to")))
            if not 0 <= (to - today()).days <= 13:
                raise ValueError("Move it to a day in the next two weeks")
            self._mark(key, "moved", to.isoformat())
        else:
            self._mark(key, "skipped" if what == "skip" else "done", self._json("plan_schedule_log", {}).get(key, {}).get("to"))
        return self.week_plan()

    # ---------- which games ----------

    def _chapters(self, collection):
        """(game row, the name on the side the study is shown from) for each game in a study."""
        out = []
        for row in self.library.connect().execute(
                "SELECT id, signature, date, fen, ply_count, time_control FROM games WHERE collection_id=? AND ply_count>=20",
                (collection,)):
            if row["fen"]:
                continue
            tags = pgnutil.headers(self.library.game_pgn(row["id"]) or "")
            side = "b" if tags.get("Orientation", "").lower() == "black" else "w"
            title = re.sub(r"\s+[-–—]+\s+(?:round|rd|r)\.?\s*\d+.*$", "", tags.get("ChapterName", ""), flags=re.I)
            names = re.split(r"\s+(?:vs?\.?|[-–—])\s+", title, maxsplit=1, flags=re.I)
            out.append((row, side, names[0 if side == "w" else 1].strip().lower() if len(names) == 2 else ""))
        return out

    def suggestions(self):
        """Studies that look like the reader's tournaments: one name is always on the near side."""
        options, out, known = self.options(), [], set()
        for c in self.library.collections():
            if c["kind"] != "studies" or not c["games"] or c["games"] > 20 or c["id"] in options["declined"]:
                continue
            held = self._chapters(c["id"])
            names = {name for _, _, name in held}
            if c["id"] in options["tournament"]:
                known |= {name.title() for name in names if name}
            elif held and len(names) == 1 and "" not in names:
                out.append({"id": c["id"], "name": c["name"], "games": len(held), "player": names.pop().title()})
        if options["tournament"] or options["declined"]:
            return [s for s in out if s["player"] in known]
        # A single study with one name throughout may be about an opening or somebody else, so it
        # is offered only when no name comes back from one study to the next.
        names = [s["player"] for s in out]
        repeated = [s for s in out if names.count(s["player"]) > 1]
        return repeated or [s for s in out if s["games"] >= 3]

    def games(self):
        """The newest slow games: tournament studies, then rapid, classical and over the board."""
        found = []
        for collection in self.options()["tournament"]:
            found += [dict(row, side=side, where="Over the board") for row, side, _ in self._chapters(collection)]
        names = self.me.names()
        if names:
            marks = ",".join("?" * len(names))
            for row in self.library.connect().execute(
                    "SELECT id, signature, date, fen, ply_count, time_control, white, speed, site, source FROM games "
                    "WHERE (white IN (%s) OR black IN (%s)) AND ply_count>=20 AND (fen IS NULL OR fen='') "
                    "AND (speed IN ('rapid','classical') OR COALESCE(speed,'')='') ORDER BY date DESC, id DESC LIMIT 400"
                    % (marks, marks), names * 2):
                where = place(row["site"])
                if not row["speed"] and (where != "Over the board" or "lichess" in (row["source"] or "")):
                    continue                                # an online game that never said how fast it was
                found.append(dict(row, side="w" if row["white"] in names else "b", where=where))
        newest = sorted({g["id"]: g for g in found}.values(), key=lambda g: (g["date"] or "", g["id"]), reverse=True)
        # Over-the-board games are few and are what the plan is for, so online ones never crowd them out.
        board = [g for g in newest if g["where"] == "Over the board"][:WINDOW // 2]
        kept = {g["id"] for g in board + [g for g in newest if g["where"] != "Over the board"][:WINDOW - len(board)]}
        return [g for g in newest if g["id"] in kept]

    def _held(self, games):
        db, held = self.library.connect(), {}
        ids = [g["id"] for g in games]
        for start in range(0, len(ids), 400):
            part = ids[start:start + 400]
            held.update({r["game_id"]: r for r in db.execute(
                "SELECT * FROM plan_games WHERE game_id IN (%s)" % ",".join("?" * len(part)), part)})
        return {g["id"]: json.loads(held[g["id"]]["measured"]) for g in games
                if g["id"] in held and held[g["id"]]["signature"] == g["signature"] and held[g["id"]]["side"] == g["side"]}

    def _keep(self, game, measured):
        with self.library._write_lock, self.library.connect() as db:
            db.execute("INSERT OR REPLACE INTO plan_games VALUES (?,?,?,?)",
                       (game["id"], game["signature"], game["side"], json.dumps(measured)))

    def _scores(self, text):
        scores = evaluations(text)
        return scores if len(scores) > 8 and sum(s is not None for s in scores) >= .9 * len(scores) else None

    def _measure(self, game, text, scores):
        clocks = [int(h) * 3600 + int(m) * 60 + int(s) for h, m, s in CLOCK.findall(text)]
        if len(clocks) != len(scores) - 1:
            clocks = []
        self._keep(game, measure(scores, game["side"], clocks=clocks, control=game["time_control"]))

    def saved(self):
        """Games that bring their evaluations along cost nothing to read, so they are read at once."""
        games = self.games()
        held, waiting = self._held(games), []
        for game in games:
            if game["id"] in held:
                continue
            text = self.library.game_pgn(game["id"]) or ""
            scores = self._scores(text)
            if scores:
                self._measure(game, text, scores)
            else:
                waiting.append(game)
        return games, self._held(games), waiting

    def read(self):
        """Have the engine look at the rest, in the background."""
        if not self.engine.available():
            raise ValueError("Stockfish is needed to read your games")
        with self.lock:
            if self.state["running"]:
                return self.state
            waiting = self.saved()[2]
            self.stopping = False
            self.state = {"running": bool(waiting), "done": 0, "total": len(waiting), "error": None}
        if waiting:
            threading.Thread(target=self._thread, args=(waiting,), daemon=True, name="plan-read").start()
        return self.state

    def _thread(self, games):
        try:
            for game in games:
                if self.stopping:
                    break
                text, board = self.library.game_pgn(game["id"]) or "", Chess(START)
                scores = [15]
                try:
                    for san in pgnutil.moves(text):
                        board.move(san)
                        if self.stopping:
                            return
                        line = (self.engine.analyze(board.fen(), depth=12)["lines"] or [None])[0]
                        if not line:                        # mate or stalemate: nothing left to look at
                            scores.append((-1000 if board.turn == "w" else 1000) if board.check() else 0)
                            continue
                        score = line["cp"] if line.get("mate") is None else 1000 if line["mate"] > 0 else -1000
                        scores.append(score if board.turn == "w" else -score)
                except (ValueError, KeyError, IndexError):
                    pass                                    # an illegal move in the file ends the game there
                self._measure(game, text, scores)
                self.state["done"] += 1
        except (EngineError, OSError) as err:
            self.state["error"] = str(err)
        finally:
            self.state["running"] = False
            self.engine.stop()
            self.library.close()

    def stop(self):
        self.stopping = True
        self.engine.stop()

    # ---------- what they say ----------

    def profile(self):
        games, held, waiting = self.saved()
        read = [(g, held[g["id"]]) for g in games if g["id"] in held]

        def cost(part, area):
            return round(sum(m["lost"][area] for _, m in part) / len(part), 1) if part else None
        half = len(read) // 2
        newer, older = (read[:half], read[half:]) if len(read) >= 16 else (read, [])
        areas = [{"id": a, "title": title, "about": about, "cost": cost(read, a),
                  "now": cost(newer, a) if older else None, "before": cost(older, a)}
                 for a, (title, about) in AREAS.items()] if read else []
        areas.sort(key=lambda a: -a["cost"])
        total = lambda key: sum(m[key] for _, m in read)                                  # noqa: E731
        won = [m for _, m in read if m["best"] >= WINNING]
        moves = total("moves")
        return {"games": len(read), "tournament": sum(g["where"] == "Over the board" for g, _ in read),
                "waiting": len(waiting), "areas": areas, "gifts": total("gifts"), "missed": total("missed"),
                "big_per_100": round(100 * total("big") / moves, 1) if moves else None,
                "had_won": len(won), "let_go": sum(m["final"] < 65 for m in won),
                "rushed": total("rushed"), "big_clocked": sum(m["big"] for _, m in read if m["clocked"])}

    def won_positions(self, limit=12):
        """Positions from the reader's games that were winning until the next move."""
        games, out = self.games(), []
        held = self._held(games)
        for game in games:
            slips = [s for s in (held.get(game["id"]) or {"slips": []})["slips"] if s[1] == "winning" and s[2] >= GIFT]
            if not slips:
                continue
            ply = max(slips, key=lambda s: s[2])[0]
            board, sans = Chess(START), pgnutil.moves(self.library.game_pgn(game["id"]) or "")
            try:
                for san in sans[:ply]:
                    board.move(san)
            except (ValueError, KeyError, IndexError):
                continue
            out.append({"game": game["id"], "ply": ply, "fen": board.fen(), "side": game["side"],
                        "played": sans[ply] if ply < len(sans) else "", "date": game["date"]})
            if len(out) >= limit:
                break
        return out

    def _to_review(self):
        """The newest slow games not yet looked at here, lost ones first."""
        done = set(json.loads(self.library.setting("plan_reviewed") or "[]"))
        games = [g for g in self.games()[:15] if g["id"] not in done]
        held = self._held(games)
        games.sort(key=lambda g: (g["where"] != "Over the board", held.get(g["id"], {"final": 100})["final"] > 35))
        return games

    def week(self):
        """Slow games played in the last seven days. A date is all an over-the-board game has."""
        since = (today() - datetime.timedelta(days=6)).strftime("%Y.%m.%d")
        return sum((g["date"] or "") >= since for g in self.games())

    # ---------- a session ----------

    def _block(self, area, minutes, measures, turn):
        """One exercise for an area, or None if the pieces for it are not there yet."""
        title = AREAS[area][0]
        have = measures["puzzles"]

        def puzzles(name, why, theme, level, each):
            return have and {"title": name, "why": why, "kind": "puzzles", "target": max(3, round(minutes / each)),
                             "open": {"page": "tactics", "theme": theme, "level": level}}
        if area == "missed":
            return puzzles("Punish the mistake", "Every one starts just after an opponent's error, the moment you let most go.",
                           "", 0, 1) or None
        if area == "winning":
            won = self.won_positions()
            if won:
                pick = won[turn % len(won)]
                return {"title": "Win it this time", "why": "You were winning here and it slipped. Play it out against Stockfish.",
                        "kind": "wins", "target": 1, "open": {"page": "computer", **pick}}
            return puzzles("Finish the job", "Find the move that settles a winning position.", "crushing", 0, 1.5) or None
        if area == "opening":
            if measures["lines"]:
                return {"title": "Drill your repertoire", "why": "Lines that are due, so your first ten moves come by themselves.", "kind": "lines",
                        "target": max(2, round(minutes / 2.5)), "open": {"page": "repertoire"}}
            return puzzles("Opening tactics", "Points are going in your first ten moves. A repertoire will help more: "
                           "start one when you can.", "opening", 0, 1) or None
        if area == "middlegame":
            if measures["mine_due"] and turn % 2:
                return {"title": "Your own mistakes", "why": "Positions you got wrong, until you get them right.", "kind": "mistakes",
                        "target": min(measures["mine_due"], max(3, round(minutes / 2))), "open": {"page": "mine"}}
            return puzzles("Calculate", "Longer lines, a little above your level. Work the whole line out before you move.",
                           "long" if turn % 3 else "veryLong", 100, 3) or None
        left = len(ENDGAMES) - len(self.me.known.set("endgames")) if self.me.known else len(ENDGAMES)
        if have and (turn % 2 or not left):
            return puzzles("Endgame tactics", "Points are going after move 30.", "endgame", 0, 1.5)
        if not left:
            return None
        return {"title": "Play an endgame", "why": "Know the result, then prove it against perfect defence.",
                "kind": "endgames", "target": 1 if minutes < 15 else 2, "open": {"page": "endgames"}}

    def _focused(self, areas, minutes, measures, turn):
        """A session about one thing: its exercises in every variety there is."""
        due, games, limit = self.concepts.due(), self._to_review(), max(2, minutes // 15)

        def made(share):
            blocks = []
            for step in range(limit):
                for area in areas:
                    if area == "review":
                        block = self._review(games[step]) if step < len(games) and step < max(1, minutes // 30) else None
                    elif area == "concepts":
                        ids = list(dict.fromkeys(d["concept_id"] for d in due))
                        block = self._concept(ids[step], due, 6) if step < len(ids) else None
                    else:
                        block = self._block(area, share, measures, turn + step)
                    same = [b for b in blocks if block and b["open"] == block["open"]]
                    if block and not same and len(blocks) < limit:
                        blocks.append({"area": area, **block})
            return blocks
        # How many there are decides how long each one gets, so it is worked out twice.
        count = len(made(15))
        return [{"minutes": round(minutes / count), **b} for b in made(minutes / count)] if count else []

    @staticmethod
    def _concept(ident, due, most=3):
        mine = [d for d in due if d["concept_id"] == ident]
        return {"title": "Concept: " + mine[0]["concept"], "why": mine[0]["idea"], "kind": "concepts",
                "target": min(most, len(mine)), "open": {"page": "concepts", "concept": ident}}

    @staticmethod
    def _review(game):
        return {"title": "Review a slow game", "why": "Say what you were thinking at each mistake before you look at the answer.",
                "kind": "reviews", "target": 1, "open": {"page": "analysis", "game": game["id"]}}

    def build(self, minutes, focus="auto"):
        """Worst areas first, concepts and a review between them. Two sittings differ."""
        measures, areas = self.me.measures(), [a["id"] for a in self.profile()["areas"] if a["cost"]]
        areas += [a for a in ("missed", "middlegame", "endgame", "opening", "winning") if a not in areas]
        turn = int(self.library.setting("plan_sessions") or 0)
        if FOCUS[focus][1]:
            # Nothing of that kind waiting is no reason to lose the evening.
            blocks = self._focused(FOCUS[focus][1], minutes, measures, turn)
            if blocks:
                return blocks
        count = {15: 2, 30: 3, 45: 4, 60: 5, 90: 6, 120: 7}[minutes]
        share, blocks = minutes / count, []
        due = self.concepts.due()
        review = self._to_review()
        # The worst area is always trained; the other places take turns between the rest.
        others = areas[1:]
        wanted = [areas[0]] + [others[(turn + i) % len(others)] for i in range(len(others))]
        extras = []
        if due:
            extras.append(self._concept(due[0]["concept_id"], due))
        if review and count >= 3:
            extras.append(self._review(review[0]))
        for area in wanted:
            if len(blocks) + len(extras) >= count and blocks:
                break
            block = self._block(area, share, measures, turn)
            if block and not any(b["title"] == block["title"] for b in blocks):
                blocks.append({"area": area, **block})
        blocks[1:1] = extras
        return [{"minutes": round(share), **b} for b in blocks[:max(count, 1)]]

    def session(self):
        """The one under way today, with progress; yesterday's is quietly forgotten."""
        try:
            held = json.loads(self.library.setting("plan_session") or "null")
        except ValueError:
            held = None
        if not held or held["day"] != today().isoformat():
            return None
        done = self.me._day(held["day"])
        if held["at"] < len(held["blocks"]):
            block = held["blocks"][held["at"]]
            block["done"] = max(0, done.get(block["kind"], 0) - block["base"])
        return {**held, "finished": held["at"] >= len(held["blocks"])}

    def _save(self, held):
        self.library.setting("plan_session", json.dumps(held) if held else "")

    def start(self, minutes, key=None):
        options, focus = self.options(), "auto"
        if key:
            slot = next((s for s in self.slots() if s["id"] == str(key).partition("/")[2]), None)
            if not slot:
                raise ValueError("That session is not on your schedule any more")
            minutes, focus = slot["minutes"], slot["focus"]
        minutes = min(MINUTES, key=lambda m: abs(m - int(minutes or options["minutes"])))
        blocks = self.build(minutes, focus)
        if not blocks:
            raise ValueError("There is nothing to train with yet. Get your puzzles on the Set up page first.")
        options.update(on=True, minutes=minutes)
        self.library.setting("plan", json.dumps(options))
        blocks[0]["base"] = self.me._day(today().isoformat()).get(blocks[0]["kind"], 0)
        self._save({"day": today().isoformat(), "minutes": minutes, "at": 0, "blocks": blocks, "slot": key, "focus": FOCUS[focus][0] if key else None})
        return self.session()

    def next(self):
        held = self.session()
        if not held or held["finished"]:
            return held
        block = held["blocks"][held["at"]]
        block["skipped"] = not block.get("done")
        if block["kind"] == "reviews" and block.get("done"):
            reviewed = json.loads(self.library.setting("plan_reviewed") or "[]") + [block["open"]["game"]]
            self.library.setting("plan_reviewed", json.dumps(reviewed[-200:]))
        held["at"] += 1
        held.pop("finished")
        if held["at"] < len(held["blocks"]):
            following = held["blocks"][held["at"]]
            following["base"] = self.me._day(held["day"]).get(following["kind"], 0)
        else:
            self.library.setting("plan_sessions", str(int(self.library.setting("plan_sessions") or 0) + 1))
            if any(b.get("done") for b in held["blocks"]):
                self.me.met(held["day"])
                self._kept(held)
        self._save(held)
        return self.session()

    def _kept(self, held):
        if held.get("slot"):
            self._mark(held["slot"], "done", self._json("plan_schedule_log", {}).get(held["slot"], {}).get("to"))

    def cancel(self):
        held = self.session()
        if held and not held["finished"] and any(b.get("done") for b in held["blocks"]):
            self._kept(held)
        self._save(None)

    def status(self):
        return {"options": self.options(), "ratings": self.ratings(), "kinds": RATING_KINDS, "minutes": MINUTES,
                "profile": self.profile(), "reading": dict(self.state), "session": self.session(),
                "suggestions": self.suggestions(), "slow_games": self.week(), "titles": self.titles(), "week": self.week_plan(),
                "puzzles": bool(self.puzzles.standing()["puzzles"])}
