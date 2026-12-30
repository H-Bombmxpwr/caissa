"""Puzzles cut from the reader's own games: the moments they went wrong.

A mistake becomes a puzzle only when there is one clearly best answer. "Something better
was available" is a review note; "find the move" needs a move to find.
"""

import re
import threading

from .chess import Chess, START
from .engine import Engine, EngineError
from .masters import uci_of
from .me import evaluations, win_percent
from . import pgnutil

LOSS = 15                       # points of winning chance given away
CLEAR = 12                      # how far ahead of the second choice the answer must be


def _chance(line):
    """Winning chance for the side to move, from an engine line."""
    if line.get("mate") is not None:
        return 100.0 if line["mate"] > 0 else 0.0
    return win_percent(line.get("cp") or 0)


class OwnPuzzles:
    def __init__(self, library, puzzles, me, engine=None):
        self.library = library
        self.puzzles = puzzles
        self.me = me
        self.engine = engine or Engine(threads=1, hash_mb=64)
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.state = {"running": False, "done": 0, "total": 0, "found": 0, "error": None}

    def waiting(self):
        """Games not looked at yet, newest first."""
        names = self.me.names()
        if not names:
            return []
        marks = ",".join("?" * len(names))
        seen = self.puzzles.scanned()
        rows = self.library.connect().execute(
            "SELECT id, white, black, signature, date, ply_count, fen FROM games WHERE (white IN (%s) OR black IN (%s)) "
            "AND ply_count>=16 ORDER BY date DESC, id DESC LIMIT 5000" % (marks, marks), names * 2)
        return [dict(r, side="w" if r["white"] in names else "b") for r in rows if r["signature"] not in seen]

    def status(self):
        return {**self.state, "waiting": len(self.waiting()), "engine": self.engine.available(),
                "names": self.me.names()}

    def start(self, games=30):
        if not self.engine.available():
            raise ValueError("Stockfish is needed to find puzzles in your games")
        chosen = self.waiting()[:max(1, min(500, int(games)))]
        if not chosen:
            raise ValueError("No new games of yours to look through")
        with self.lock:
            if self.state["running"]:
                raise ValueError("Your games are already being looked through")
            self.stop_flag.clear()
            self.state = {"running": True, "done": 0, "total": len(chosen), "found": 0, "error": None}
        threading.Thread(target=self._thread, args=(chosen,), daemon=True, name="own-puzzles").start()
        return self.status()

    def _thread(self, games):
        try:
            for game in games:
                if self.stop_flag.is_set():
                    break
                self.state["found"] += self.scan(game)
                self.state["done"] += 1
        except (EngineError, OSError) as err:
            self.state["error"] = str(err)
        finally:
            self.state["running"] = False
            self.engine.stop()
            self.library.close()

    def scan(self, game):
        text = self.library.game_pgn(game["id"]) or ""
        sans, found = pgnutil.moves(text), 0
        scores = evaluations(text)
        stored = len(scores) == len(sans) + 1 and sum(s is not None for s in scores) > 0.9 * len(scores)
        board = Chess(game["fen"] or START)
        fens, last = [board.fen()], 15
        try:
            for san in sans:
                board.move(san)
                fens.append(board.fen())
        except (ValueError, KeyError, IndexError):
            fens = []                                       # not a game the rules engine can follow
        chances = []
        for i, fen in enumerate(fens):
            if self.stop_flag.is_set():
                return found
            if stored:
                last = scores[i] if scores[i] is not None else last
                chances.append(win_percent(last))
            else:
                line = (self.engine.analyze(fen, depth=11)["lines"] or [None])[0]
                white = fen.split()[1] == "w"
                chance = _chance(line) if line else (chances[-1] if chances else 50)
                chances.append(chance if white or not line else 100 - chance)
        for i in range(2, len(fens)):
            mover = fens[i - 1].split()[1]
            if mover != game["side"]:
                continue
            before, after = chances[i - 1], chances[i]
            if mover == "b":
                before, after = 100 - before, 100 - after
            if before - after < LOSS or before < 25:
                continue
            line = self.solution(fens[i - 1])
            if not line:
                continue
            played = uci_of(Chess(fens[i - 1]), sans[i - 1])
            if played == line[0]:
                continue
            lead = uci_of(Chess(fens[i - 2]), sans[i - 2])
            self.puzzles.add_mine({
                "id": "mine-%d-%d" % (game["id"], i - 1), "game_id": game["id"], "ply": i - 1, "fen": fens[i - 2],
                "moves": " ".join([lead] + line), "played": sans[i - 1],
                "label": "%s — %s%s" % (game["white"], game["black"], " · " + re.sub(r"\.(\?\?|00)", "", game["date"]).replace(".", "-")
                                       if game["date"] and game["date"][0] not in "?0" else "")})
            found += 1
            if found >= 4:
                break                                       # one bad game should not fill the whole set
        self.puzzles.mark_scanned(game["signature"])
        return found

    def solution(self, fen, longest=5):
        """The only good line from here, as far as it stays the only one; None if there is a choice."""
        out, board = [], Chess(fen)
        while len(out) < longest:
            lines = self.engine.analyze(board.fen(), movetime=350 if out else 700, multipv=2)["lines"]
            if not lines or not lines[0].get("pv"):
                break
            best = _chance(lines[0])
            mates = [ln.get("mate") for ln in lines[:2]]
            alone = len(lines) == 1 or best - _chance(lines[1]) >= CLEAR or \
                (mates[0] == 1 and mates[1] != 1)
            if not alone or best < 40:
                break
            out.append(lines[0]["pv"][0])
            board.move(out[-1])
            if not board.legal() or len(out) >= longest:
                break
            reply = self.engine.analyze(board.fen(), movetime=250)["bestmove"]
            if not reply or reply in ("0000", "(none)"):
                break
            board.move(reply)
            out.append(reply)
        # The line must end on the solver's own move.
        if len(out) % 2 == 0:
            out = out[:-1]
        return out or None

    def stop(self):
        self.stop_flag.set()
        self.engine.stop()
