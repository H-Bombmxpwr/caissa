"""Concept packs: positions and games from the reader's own studies, grouped by idea.

A pack is a small JSON file in the library's `packs` folder. It holds titles, an order and
what to do with each chapter; the position itself stays in the study it came from, so an
edit there shows up here, and sharing a pack shares nobody's private study.
"""

import json
import os
import re
import time

from . import pgnutil
from .chess import Chess, START

SCHEMA = """
CREATE TABLE IF NOT EXISTS concept_progress (
  item TEXT PRIMARY KEY, tried INTEGER NOT NULL DEFAULT 0, solved INTEGER NOT NULL DEFAULT 0,
  interval INTEGER NOT NULL DEFAULT 0, due INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID;
"""
FOLDER = "packs"
TASKS = ("move", "play", "read")
IDENT = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
SIZE = 2 * 1024 * 1024


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:50] or "pack"


class Concepts:
    def __init__(self, library, me, known):
        self.library, self.me, self.known = library, me, known
        self.dir = os.path.join(library.dir, FOLDER)
        library.connect().executescript(SCHEMA)

    # ---------- the files ----------

    def packs(self):
        out = []
        try:
            names = sorted(n for n in os.listdir(self.dir) if n.endswith(".json") and not n.startswith("."))
        except OSError:
            return out
        for name in names:
            path = os.path.join(self.dir, name)
            try:
                if os.path.getsize(path) > SIZE:
                    raise ValueError("too large")
                with open(path, encoding="utf-8") as handle:
                    out.append(self.clean(json.load(handle), name[:-5]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
                out.append({"id": slug(name[:-5]), "title": name, "by": "", "about": "", "concepts": [],
                            "error": "This pack could not be read: " + str(err)})
        return out

    @staticmethod
    def clean(pack, fallback):
        """Only what the app uses, in the shape it expects. The file may be somebody else's."""
        text = lambda value, size=400: str(value or "")[:size]                            # noqa: E731
        ident = slug(fallback)                              # the file's name, which no other pack can share
        concepts = []
        for c in pack["concepts"][:60]:
            items = []
            for n, item in enumerate(c.get("items") or []):
                if len(items) >= 200 or not (item.get("chapter") or item.get("game")):
                    continue
                task = item.get("task") if item.get("task") in TASKS else "move"
                items.append({
                    "id": "%s/%s/%s" % (ident, slug(c.get("id") or c["title"]), slug(item.get("id") or n + 1)),
                    "chapter": text(item.get("chapter"), 200), "game": int(item.get("game") or 0), "ply": max(0, int(item.get("ply") or 0)),
                    "title": text(item.get("title"), 120) or "Position", "ask": text(item.get("ask")), "task": task,
                    "answers": [text(a, 5) for a in (item.get("answers") or [])[:6] if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", str(a))],
                    "goal": "draw" if item.get("goal") == "draw" else "win", "note": text(item.get("note"), 1200)})
            concepts.append({"id": ident + "/" + slug(c.get("id") or c["title"]), "title": text(c["title"], 120),
                             "idea": text(c.get("idea"), 600), "items": items})
        return {"id": ident, "title": text(pack.get("title") or fallback, 120), "by": text(pack.get("by"), 120),
                "about": text(pack.get("about"), 600), "concepts": concepts}

    def _resolve(self, packs):
        """Point each item at the game that holds it now; a chapter no longer here is counted, not shown."""
        db = self.library.connect()
        has = db.execute("SELECT 1 FROM sqlite_master WHERE name='lichess_chapters'").fetchone()
        chapters = {r[0]: r[1] for r in db.execute("SELECT url, game_id FROM lichess_chapters")} if has else {}
        games = {r[0] for r in db.execute("SELECT id FROM games WHERE id IN (%s)" % (",".join(
            str(int(g)) for g in set(chapters.values()) | {i["game"] for p in packs for c in p["concepts"] for i in c["items"]}) or "0"))}
        progress = {r["item"]: dict(r) for r in db.execute("SELECT * FROM concept_progress")}
        known = self.known.set("concepts")
        for pack in packs:
            pack["missing"] = 0
            for concept in pack["concepts"]:
                kept = []
                for item in concept["items"]:
                    item["game"] = chapters.get(item["chapter"]) if item["chapter"] else item["game"]
                    if item["game"] not in games:
                        pack["missing"] += 1
                        continue
                    held = progress.get(item["id"])
                    item["tried"], item["solved"] = (held["tried"], held["solved"]) if held else (0, 0)
                    item["due"] = held["due"] if held else 0
                    kept.append(item)
                concept["items"], concept["known"] = kept, concept["id"] in known
                for item in kept:
                    item["known"] = concept["known"] or item["id"] in known
                concept["learned"] = sum(i["solved"] > 0 or i["known"] for i in kept)
        return packs

    def status(self):
        packs = self._resolve(self.packs())
        return {"packs": packs, "folder": self.dir, "due": len(self.due(packs))}

    def due(self, packs=None):
        """What to train now: items come back after 3, 9 and 27 days; then new ones, in order."""
        packs = self._resolve(self.packs()) if packs is None else packs
        now, again, new = time.time(), [], []
        for pack in packs:
            for concept in pack["concepts"]:
                for item in concept["items"]:
                    if item["known"]:
                        continue
                    entry = {"id": item["id"], "concept": concept["title"], "concept_id": concept["id"], "idea": concept["idea"], "due": item["due"]}
                    if not item["tried"]:
                        new.append(entry)
                    elif item["due"] <= now:
                        again.append(entry)
        return sorted(again, key=lambda e: e["due"]) + new

    def _item(self, ident):
        for pack in self._resolve(self.packs()):
            for concept in pack["concepts"]:
                for item in concept["items"]:
                    if item["id"] == ident:
                        return concept, item
        raise ValueError("That position is not in a pack any more")

    def item(self, ident):
        """The position to solve, with the move that led to it when there is one."""
        concept, item = self._item(ident)
        text = self.library.game_pgn(item["game"]) or ""
        tags = pgnutil.headers(text)
        board, sans = Chess(tags.get("FEN") or START), pgnutil.moves(text)
        before, lead = None, None
        for san in sans[:item["ply"]]:
            before, lead = board.fen(), san
            board.move(san)
        return {**item, "concept": concept["title"], "idea": concept["idea"], "fen": board.fen(), "before": before, "lead": lead,
                "side": board.turn, "study": sans[item["ply"]] if item["ply"] < len(sans) else None,
                "source": tags.get("ChapterName") or tags.get("Event") or ""}

    def record(self, ident, won):
        """Solved ones come back after 3, 9, then 27 days; a missed one the next day."""
        self._item(ident)
        db = self.library.connect()
        held = db.execute("SELECT interval FROM concept_progress WHERE item=?", (ident,)).fetchone()
        interval = min(90, max(3, (held["interval"] if held else 0) * 3)) if won else 1
        with self.library._write_lock, db:
            db.execute("INSERT INTO concept_progress VALUES (?,1,?,?,?) ON CONFLICT(item) DO UPDATE SET tried=tried+1, "
                       "solved=solved+excluded.solved, interval=excluded.interval, due=excluded.due",
                       (ident, int(bool(won)), interval if won else 0, int(time.time()) + interval * 86400 - 3600))
        self.me.did("concepts")
        return {"interval": interval}

    # ---------- making one ----------

    GROUPS = (("pawns", "Pawn endings", "Count first: tempi, opposition, and who queens with check."),
              ("endings", "Endgames", "Few pieces, exact play. Know the result before you choose the move."),
              ("middlegames", "Middlegame positions", "Find the move, and say what it is for."),
              ("openings", "Opening lines", "Play through them until the plans are familiar."),
              ("games", "Games to study", "Cover the moves and guess the next one."))

    def make(self, collection):
        """A first draft from any study, sorted by what is on the board."""
        info = next((c for c in self.library.collections() if c["id"] == int(collection)), None)
        if not info:
            raise ValueError("No such study")
        db = self.library.connect()
        has = db.execute("SELECT 1 FROM sqlite_master WHERE name='lichess_chapters'").fetchone()
        urls = {r[1]: r[0] for r in db.execute("SELECT url, game_id FROM lichess_chapters")} if has else {}
        groups = {g[0]: [] for g in self.GROUPS}
        for row in db.execute("SELECT id, fen, ply_count FROM games WHERE collection_id=? ORDER BY id", (info["id"],)):
            tags = pgnutil.headers(self.library.game_pgn(row["id"]) or "")
            men = (row["fen"] or "").split(" ")[0]
            pieces = sum(ch in "qrbnQRBN" for ch in men)
            if not men and not row["ply_count"]:
                continue
            kind = ("pawns" if not pieces else "endings" if pieces <= 4 else "middlegames") if men else \
                "games" if row["ply_count"] >= 40 else "openings"
            where = {"chapter": urls[row["id"]]} if row["id"] in urls else {"game": row["id"]}
            groups[kind].append({**where, "id": str(row["id"]), "title": tags.get("ChapterName") or "Position",
                                 "task": "move" if men else "read"})
        concepts = [{"id": g, "title": title, "idea": idea, "items": groups[g]} for g, title, idea in self.GROUPS if groups[g]]
        if not concepts:
            raise ValueError("There is nothing in that study to train yet")
        self.save({"id": slug(info["name"]), "title": info["name"], "about": "Sorted by what is on the board.", "concepts": concepts})
        return self.status()

    def save(self, pack):
        ident = slug(pack["id"])
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, ident + ".json")
        if os.path.exists(path):
            raise ValueError("There is already a pack with that name")
        with open(path + ".part", "w", encoding="utf-8") as handle:
            json.dump(pack, handle, ensure_ascii=False, indent=1)
        os.replace(path + ".part", path)

    def remove(self, ident):
        """Forget the grouping. The studies behind it are not touched."""
        if not IDENT.fullmatch(ident):
            raise ValueError("No such pack")
        for name in os.listdir(self.dir) if os.path.isdir(self.dir) else []:
            if name.endswith(".json") and slug(name[:-5]) == ident:
                os.remove(os.path.join(self.dir, name))
                return self.status()
        raise ValueError("No such pack")
