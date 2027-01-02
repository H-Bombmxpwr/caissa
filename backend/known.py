"""What the reader already knows, and so is never asked to train again.

A rating sets a floor: everything players of that strength are taken to know is skipped in
one go. Anything can then be brought back, or marked as known, by hand, and a choice made by
hand outlives a later change of rating.
"""

import json

KEY = "known"
# Caissa is for players from here up, so what comes before it is never asked at all.
FLOOR = 1800
LEVELS = (2000, 2200, 2400)
# The rating by which each practice endgame is usually second nature. Judgement, not
# measurement, which is why every one of them can be brought back.
ENDGAMES = {
    "triangle": 1900, "reti": 2000,
    "lucena": 1900, "philidor": 1900, "back-rank": 1900, "short-side": 2000, "rook-behind": 2000, "two-pawns": 2100,
    "vancura": 2200, "frontal": 2200, "f-and-h": 2400,
    "r-vs-b": 2000, "r-vs-n": 2200, "second-rank": 2300, "rb-philidor": 2400,
    "opposite": 2000, "far-pawns": 2100, "same-bishop": 2200, "n-vs-p": 2000, "bn-mate": 2200,
    "q-vs-r": 2300, "q-pawn": 2500,
}
THEMES = {"mateIn1": 1000, "oneMove": 1000}
KINDS = ("endgames", "themes", "concepts")


class Known:
    def __init__(self, library):
        self.library = library

    def _held(self):
        try:
            held = json.loads(self.library.setting(KEY) or "{}")
        except ValueError:
            held = {}
        return {"level": held.get("level") if held.get("level") in LEVELS else 0,
                **{k: dict(held.get(k) or {}) for k in KINDS}}

    def level(self):
        return self._held()["level"]

    def set(self, kind, held=None):
        """Every id of a kind that is skipped."""
        held = held or self._held()
        floor = {"endgames": ENDGAMES, "themes": THEMES}.get(kind, {})
        out = {i for i, rating in floor.items() if rating < (held["level"] or FLOOR)}
        return (out | {i for i, on in held[kind].items() if on}) - {i for i, on in held[kind].items() if not on}

    def status(self):
        held = self._held()
        return {"level": held["level"], "levels": LEVELS, "suggested": None if held["level"] else self.suggest(),
                **{k: sorted(self.set(k, held)) for k in KINDS}}

    def change(self, body):
        held = self._held()
        if "level" in body:
            level = int(body["level"] or 0)
            if level and level not in LEVELS:
                raise ValueError("Choose one of the ratings offered")
            held["level"] = level
        if body.get("kind") is not None:
            kind, ident = body["kind"], str(body.get("id") or "")[:200]
            if kind not in KINDS or not ident:
                raise ValueError("Say what you already know")
            held[kind][ident] = bool(body.get("known"))
        self.library.setting(KEY, json.dumps(held))
        return self.status()

    # Both are given by the API, once it knows the reader.
    names = staticmethod(lambda: [])
    rated = staticmethod(lambda: 0)

    def suggest(self):
        """The level nearest below their over-the-board rating, or failing that their best online one."""
        names, best = self.names(), self.rated()
        marks = ",".join("?" * len(names))
        for speed in () if best or not names else ("blitz", "rapid", "classical"):
            row = self.library.connect().execute(
                "SELECT CASE WHEN white IN (%s) THEN white_elo ELSE black_elo END FROM games "
                "WHERE (white IN (%s) OR black IN (%s)) AND speed=? ORDER BY date DESC, id DESC LIMIT 1"
                % (marks, marks, marks), names * 3 + [speed]).fetchone()
            best = max(best, (row and row[0]) or 0)
        return max((level for level in LEVELS if level <= best), default=None)
