"""Replies the reader has no answer to: where a repertoire stops and opponents do not.

Every line the reader saved is walked into one tree per colour, so a reply answered in any
of their repertoires of that colour is not a gap in another. Replies they have actually met
come first, then ones the bundled book says are common enough to prepare for.
"""

import hashlib
import json
import sqlite3
import threading

from . import openingbook, openings
from .chess import Chess, START

STOPS_AFTER = 3                 # games past the end of a line before it is worth extending
BOOK_GAMES = 30                 # the book has to have seen a reply this often to speak for it
BOOK_CHANCE = 0.01              # ...and it has to come up at least once in a hundred games


def clean(san):
    return (san or "").rstrip("+#!?")


class Gaps:
    def __init__(self, library, me):
        self.library = library
        self.me = me
        self.lock = threading.Lock()
        self.trees = {}

    # ---------- the reader's own preparation ----------

    def _tree(self, color):
        """Every position the reader's lines of this colour leave the opponent to move in.

        {key: {"fen", "moves", "replies": {san: next key}, "rep"}}, and the positions in
        which the reader has a move ready.
        """
        rows = self.library.connect().execute(
            "SELECT id, name, data FROM repertoires WHERE color=? ORDER BY id", (color,)).fetchall()
        stamp = hashlib.sha1(repr([tuple(r) for r in rows]).encode()).hexdigest()
        with self.lock:
            if self.trees.get(color, (None,))[0] == stamp:
                return self.trees[color][1]
        theirs, answered, seen = {}, {}, {}
        for row in rows:
            for line in json.loads(row["data"] or "{}").get("lines") or []:
                start = line.get("fen") or START
                if start != START:
                    continue                       # a set-up position is a drill, not a way games begin
                board, path = Chess(start), []
                key = board.key()
                for san in line.get("moves") or []:
                    here = (key, clean(san))
                    if board.turn == color:
                        answered.setdefault(key, []).append(clean(san))
                    else:
                        spot = theirs.setdefault(key, {"fen": board.fen(), "moves": list(path), "replies": {},
                                                       "rep": {"id": row["id"], "name": row["name"]}})
                    # Lines share most of their moves, and making one is the slow part.
                    if here in seen:
                        played, fen, after = seen[here]
                        board = Chess(fen)
                    else:
                        try:
                            played = board.move(san)
                        except ValueError:
                            break
                        after = board.key()
                        seen[here] = (played, board.fen(), after)
                    if board.turn == color:        # that was the opponent's move
                        spot["replies"][clean(played)] = after
                    path.append(played)
                    key = after
                else:
                    if board.turn != color and path:
                        theirs.setdefault(key, {"fen": board.fen(), "moves": list(path), "replies": {},
                                                "rep": {"id": row["id"], "name": row["name"]}})
        out = (theirs, answered)
        with self.lock:
            self.trees[color] = (stamp, out)
        return out

    # ---------- what opponents do ----------

    def _met(self, keys, color, names):
        """{key: {reply: [games, points]}} from the reader's own indexed games."""
        if not names or not keys:
            return {}
        out, db = {}, self.library.connect()
        mine = "white" if color == "w" else "black"
        for start in range(0, len(keys), 300):
            part = keys[start:start + 300]
            for row in db.execute(
                    "SELECT p.hash, p.next_san, COUNT(DISTINCT p.game_id) AS games, "
                    "SUM(CASE g.result WHEN '1-0' THEN ? WHEN '0-1' THEN ? WHEN '1/2-1/2' THEN 0.5 ELSE 0 END) AS points, "
                    "SUM(g.result IN ('1-0','0-1','1/2-1/2')) AS decided "
                    "FROM positions p JOIN games g ON g.id=p.game_id WHERE p.hash IN (%s) AND g.%s IN (%s) "
                    "AND p.next_san IS NOT NULL AND p.next_san<>'' AND (g.fen IS NULL OR g.fen='') "
                    "GROUP BY p.hash, p.next_san" % (",".join("?" * len(part)), mine, ",".join("?" * len(names))),
                    [int(color == "w"), int(color == "b"), *part, *names]):
                entry = out.setdefault(row["hash"], {}).setdefault(clean(row["next_san"]), [0, 0.0, 0])
                entry[0] += row["games"]
                entry[1] += row["points"] or 0
                entry[2] += row["decided"] or 0
        return out

    @staticmethod
    def _book(keys):
        if not openingbook.BOOK.is_file():
            return {}
        out = {}
        db = sqlite3.connect(openingbook.BOOK.as_uri() + "?mode=ro", uri=True)
        try:
            for start in range(0, len(keys), 300):
                part = keys[start:start + 300]
                for key, san, games in db.execute(
                        "SELECT hash, san, white+draws+black FROM moves WHERE hash IN (%s)" % ",".join("?" * len(part)),
                        part):
                    out.setdefault(key, {})[clean(san)] = games
        finally:
            db.close()
        return out

    @staticmethod
    def _chances(theirs, answered, book):
        """How often a game gets to each position, if the reader plays their own moves."""
        order = sorted(theirs, key=lambda k: len(theirs[k]["moves"]))
        chance = {}
        for key in order:
            spot = theirs[key]
            # Positions before the opponent's first choice are reached every time.
            here = chance.get(key, 1.0 if len(spot["moves"]) < 2 else 0.0)
            known = book.get(key) or {}
            total = sum(known.values())
            for reply, after in spot["replies"].items():
                share = known.get(reply, 0) / total if total else 0
                # The reader's answer leads to the next position the opponent moves in.
                for onward in spot.get("onward", {}).get(reply, ()):
                    chance[onward] = max(chance.get(onward, 0), here * share)
            chance[key] = here
        return chance

    def _onward(self, theirs, answered):
        """For each reply, the opponent positions the reader's own answers lead on to."""
        for spot in theirs.values():
            if "onward" in spot:
                continue
            spot["onward"] = {}
            for reply, after in spot["replies"].items():
                found = set()
                for san in set(answered.get(after, ())):
                    board = Chess(spot["fen"])
                    try:
                        board.move(reply)
                        board.move(san)
                    except ValueError:
                        continue
                    found.add(board.key())
                spot["onward"][reply] = found

    # ---------- the report ----------

    def ignored(self):
        try:
            return json.loads(self.library.setting("ignored_gaps") or "[]")
        except ValueError:
            return []

    def ignore(self, gap):
        kept = [g for g in self.ignored() if g != gap] + [str(gap)[:200]]
        self.library.setting("ignored_gaps", json.dumps(kept[-1000:]))

    def restore(self):
        self.library.setting("ignored_gaps", "[]")

    def find(self, limit=60):
        names, ignored = self.me.names(), set(self.ignored())
        met_gaps, book_gaps, hidden, lines = [], [], 0, 0
        for color in ("w", "b"):
            theirs, answered = self._tree(color)
            lines += len(theirs)
            if not theirs:
                continue
            self._onward(theirs, answered)
            keys = list(theirs)
            met, book = self._met(keys, color, names), self._book(keys)
            chance = self._chances(theirs, answered, book)
            for key, spot in theirs.items():
                mine, known = met.get(key) or {}, book.get(key) or {}
                total, ends = sum(known.values()), not spot["replies"]
                if ends:
                    # Every line stops somewhere. It is only a gap once games keep going past it.
                    past = sum(v[0] for v in mine.values())
                    if past < STOPS_AFTER:
                        continue
                    found = [max(mine, key=lambda s: mine[s][0])]
                else:
                    found = [s for s in set(mine) | set(known) if s not in spot["replies"]]
                for san in found:
                    games, points, decided = mine.get(san, (0, 0.0, 0))
                    often = chance.get(key, 0) * (known.get(san, 0) / total if total else 0)
                    common = often >= BOOK_CHANCE and known.get(san, 0) >= BOOK_GAMES
                    # One odd reply is an accident; the second time it is something to prepare for.
                    if games < 2 and not common:
                        continue
                    if not self._leaves(spot["fen"], san, answered):
                        continue
                    ident = "%s:%s:%s" % (color, key, san)
                    if ident in ignored:
                        hidden += 1
                        continue
                    gap = {"id": ident, "color": color, "fen": spot["fen"], "moves": spot["moves"], "reply": san,
                           "repertoire": spot["rep"], "ends": ends, "games": games,
                           "score_pct": round(100 * points / decided, 1) if decided else None,
                           "often": round(often, 4) if common else None}
                    (met_gaps if games else book_gaps).append(gap)
        met_gaps.sort(key=lambda g: (-g["games"], g["score_pct"] if g["score_pct"] is not None else 101))
        book_gaps.sort(key=lambda g: -g["often"])
        chosen = (met_gaps + book_gaps)[:limit]
        for gap in chosen:
            board = Chess(gap["fen"])
            gap["reply"] = board.move(gap["reply"])
            gap["after"] = board.fen()
            named = openings.classify(gap["moves"] + [gap["reply"]])
            gap["name"] = named["opening"] if named else None
        return {"gaps": chosen, "met": len(met_gaps), "common": len(book_gaps), "ignored": hidden,
                "positions": lines, "names": names, "unindexed": self.me.unindexed()["games"]}

    @staticmethod
    def _leaves(fen, san, answered):
        """Whether this reply really leaves the preparation, and is not another way into it."""
        board = Chess(fen)
        try:
            board.move(san)
        except ValueError:
            return False
        return board.key() not in answered
