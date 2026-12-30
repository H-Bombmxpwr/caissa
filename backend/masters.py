"""One master's games in one opening, fetched and filed ready to study.

PGN Mentor publishes a free archive per player. The archive is kept beside the library,
so asking for a second opening by the same player is a read rather than a download.
Openings are recognised from the positions a game reaches, not from its ECO tag, so a
game that transposes into the Najdorf is found and one mislabelled as it is not.
"""

import html
import io
import json
import os
import re
import threading
import time
import urllib.request
import zipfile
from collections import Counter

from . import openings, pgnutil
from .chess import Chess, START, name as square_name

SITE = "https://www.pgnmentor.com/"
CATALOG_KEY = "mentor_players"
FRESH = 30 * 86400
MAX_ARCHIVE = 60 * 1024 * 1024
ROW = re.compile(r'href="players/([A-Za-z0-9_-]+)\.(zip|pgn)">[^<]*</a>.*?</td><td>(.*?),\s*([\d,]+)\s+games', re.S)


def _get(url, limit=MAX_ARCHIVE, progress=None):
    request = urllib.request.Request(url, headers={"User-Agent": "Caissa desktop"})
    with urllib.request.urlopen(request, timeout=60) as response:
        total = int(response.headers.get("Content-Length") or 0)
        out = bytearray()
        while True:
            chunk = response.read(65536)
            if not chunk:
                return bytes(out)
            out += chunk
            if len(out) > limit:
                raise ValueError("That archive is larger than expected")
            if progress:
                progress(len(out), total)


def parse_catalog(text):
    found = {}
    for ident, kind, title, games in ROW.findall(text):
        title = re.sub(r"<[^>]*>", "", html.unescape(title)).strip()
        found[ident] = {"id": ident, "name": title, "games": int(games.replace(",", "")),
                        "file": "players/%s.%s" % (ident, kind)}
    return sorted(found.values(), key=lambda p: p["name"].split()[-1])


# ---------- openings, by name ----------

_names = None


def opening_names():
    """Every named opening and the family names above it: {name: (eco, shallowest ply)}."""
    global _names
    if _names is None:
        found = {}
        for eco, title, ply in openings.index().values():
            parts = [title] + [title[:m.start()] for m in re.finditer(r"[:,]", title)]
            for part in parts:
                known = found.get(part)
                if known is None or ply < known[1] or (ply == known[1] and eco < known[0]):
                    found[part] = (eco, ply)
        _names = found
    return _names


def plain(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower().replace("defence", "defense")
                  .replace("ü", "u").replace("’", "").replace("'", "")).strip()


def suggest_openings(term, limit=12):
    """Names holding every word typed; whole families before their branches."""
    words = plain(term).split()
    hits = []
    for title, (eco, ply) in opening_names().items():
        flat = plain(title)
        if all(any(w.startswith(word) for w in flat.split()) for word in words) or \
                (len(words) == 1 and eco.lower().startswith(words[0])):
            lead = 0 if words and flat.startswith(words[0]) else 1
            hits.append((title.count(":") + title.count(","), lead, len(title), title, eco))
    hits.sort()
    return [{"name": h[3], "eco": h[4]} for h in hits[:limit]]


def resolve_opening(text):
    """The opening a reader typed, or None for "all of them"."""
    text = (text or "").strip()
    if not text:
        return None
    if text in opening_names():
        return text
    hits = suggest_openings(text, 1)
    if not hits:
        raise ValueError("No opening is called “%s”. Pick one from the list." % text)
    return hits[0]["name"]


def reaches(sans, opening, table=None):
    """The ply at which a game enters an opening for good, or None if it never does."""
    table = table if table is not None else openings.index()
    depth = min(openings.MAX_PLIES, max(20, opening_names()[opening][1] + 6))
    family, board, entered = opening.split(":")[0].split(",")[0], Chess(), None
    for ply, san in enumerate(sans[:depth], 1):
        try:
            board.move(san)
        except (ValueError, KeyError, IndexError):
            break
        found = table.get(board.key())
        if not found:
            continue
        if entered is None and (found[1] == opening or found[1].startswith((opening + ":", opening + ","))):
            entered = ply
        elif entered is not None and found[1].split(":")[0].split(",")[0] != family:
            entered = None              # a Gruenfeld begins as a King's Indian; it is not one
    return entered


# ---------- who is who ----------

def same_person(name):
    """Compares "Carlsen,M", "Carlsen, Magnus" and "Magnus Carlsen" as one name."""
    name = (name or "").strip().lower()
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
    else:
        bits = name.split()
        last, first = (bits[-1], " ".join(bits[:-1])) if bits else ("", "")
    return last, first[:1]


def subject_of(games):
    """The player an archive is about: whoever is in the most games."""
    tally = Counter()
    for tags in games:
        for side in ("White", "Black"):
            tally[same_person(tags.get(side))] += 1
    return tally.most_common(1)[0][0] if tally else ("", "")


def side_of(tags, person):
    """Which side a person played. An initial that is missing matches any."""
    for side, letter in (("White", "w"), ("Black", "b")):
        last, first = same_person(tags.get(side))
        if last == person[0] and (first == person[1] or not first or not person[1]):
            return letter
    return None


class Masters:
    def __init__(self, library, study, import_lock):
        self.library = library
        self.study = study
        self.import_lock = import_lock
        self.folder = os.path.join(library.dir, "master-archives")
        self.lock = threading.Lock()
        self.job = {"running": False, "stage": None, "done": 0, "total": 0, "error": None, "result": None}
        self.get = _get                                     # replaced in tests

    # ---------- the players ----------

    def players(self):
        cached = self.library.setting(CATALOG_KEY)
        if cached:
            stored = json.loads(cached)
            if time.time() - stored["at"] < FRESH:
                return stored["players"]
        try:
            players = parse_catalog(self.get(SITE + "files.html").decode("utf-8", "replace"))
        except OSError:
            if cached:
                return stored["players"]
            raise ConnectionError("Could not reach PGN Mentor. Check your connection.") from None
        if players:
            self.library.setting(CATALOG_KEY, json.dumps({"at": time.time(), "players": players}))
        return players

    def suggest(self, term, limit=12):
        words = plain(term).split()
        hits = [p for p in self.players()
                if all(any(w.startswith(word) for w in plain(p["name"] + " " + p["id"]).split()) for word in words)]
        hits.sort(key=lambda p: (0 if words and plain(p["name"]).split()[-1:] == words[-1:] else 1, -p["games"]))
        return hits[:limit]

    def player(self, text):
        text = (text or "").strip()
        exact = [p for p in self.players() if plain(p["name"]) == plain(text) or p["id"].lower() == text.lower()]
        found = exact or (self.suggest(text, 2) if text else [])
        if not found:
            raise ValueError("Pick a player from the list")
        if not exact and len(found) > 1:
            raise ValueError("Several players match “%s”. Pick one from the list." % text)
        return found[0]

    # ---------- fetching ----------

    def start(self, body):
        player = self.player(body.get("player"))
        opening = resolve_opening(body.get("opening"))
        color = body.get("color") if body.get("color") in ("w", "b") else None
        years = [int(body[k]) if str(body.get(k) or "").isdigit() else None for k in ("since", "until")]
        with self.lock:
            if self.job["running"]:
                raise ValueError("A download is already running")
            self.job = {"running": True, "stage": "Starting", "done": 0, "total": 0, "error": None, "result": None}
        threading.Thread(target=self._thread, args=(player, opening, color, years), daemon=True,
                         name="master-games").start()
        return dict(self.job)

    def _thread(self, *args):
        try:
            self.job["result"] = self.run(*args)
        except Exception as err:                            # noqa: BLE001 - shown on the page
            self.job["error"] = str(err) or type(err).__name__
        finally:
            self.job["running"] = False
            self.library.close()

    def archive(self, player):
        path = os.path.join(self.folder, player["id"] + ".pgn")
        if not (os.path.isfile(path) and time.time() - os.path.getmtime(path) < FRESH):
            self.job.update(stage="Downloading %s’s games" % player["name"], done=0, total=0)
            try:
                data = self.get(SITE + player["file"],
                                progress=lambda done, total: self.job.update(done=done, total=total))
            except OSError:
                if not os.path.isfile(path):
                    raise ConnectionError("Could not reach PGN Mentor. Check your connection.") from None
            else:
                if data[:2] == b"PK":
                    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
                        names = [i for i in bundle.infolist() if i.filename.lower().endswith(".pgn")]
                        if not names or sum(i.file_size for i in names) > 4 * MAX_ARCHIVE:
                            raise ValueError("That archive does not hold a game file")
                        data = b"\n\n".join(bundle.read(i) for i in names)
                os.makedirs(self.folder, exist_ok=True)
                with open(path + ".part", "wb") as handle:
                    handle.write(data)
                os.replace(path + ".part", path)
        with open(path, "rb") as handle:
            data = handle.read()
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("cp1252", "replace")

    def run(self, player, opening=None, color=None, years=(None, None)):
        texts = pgnutil.split_games(self.archive(player))
        tags = [pgnutil.headers(text) for text in texts]
        person = subject_of(tags)
        self.job.update(stage="Finding the " + opening if opening else "Reading the games", done=0, total=len(texts))
        kept, sides, table = [], Counter(), openings.index()
        for n, (text, head) in enumerate(zip(texts, tags)):
            if n % 100 == 0:
                self.job["done"] = n
            side = side_of(head, person)
            year = (head.get("Date") or "")[:4]
            if (color and side != color) or (years[0] and not (year.isdigit() and int(year) >= years[0])) or \
                    (years[1] and not (year.isdigit() and int(year) <= years[1])):
                continue
            if opening and reaches(pgnutil.moves(text, openings.MAX_PLIES), opening, table) is None:
                continue
            kept.append(text)
            sides[side] += 1
        if not kept:
            raise ValueError("%s has no games like that in the archive" % player["name"])
        label = " ".join(filter(None, [
            opening or "All games", {"w": "as White", "b": "as Black"}.get(color),
            "%s–%s" % (years[0] or "", years[1] or "") if any(years) else None]))
        # A slash would read as a folder; an opening's own punctuation is fine in a name.
        name = "Masters / %s / %s" % (player["name"], label.replace("/", "-"))
        self.job.update(stage="Saving %d games" % len(kept), done=0, total=0)
        if not self.import_lock.acquire(timeout=900):
            raise ValueError("Another import is still running")
        batch = None
        try:
            batch = self.library.begin_import("%s: %s" % (player["name"], label))
            added = self.library.add_games("\n\n".join(kept), collection=name, source="PGN Mentor")
        finally:
            if batch:
                self.library.end_import(batch)
            self.import_lock.release()
        info = self.library.collection(name)
        self._index(info["name"])
        spelled = self._spelling(info["id"], person)
        return {"collection": info["id"], "name": info["name"], "games": len(kept), "added": added["added"],
                "linked": added.get("linked", 0), "player": spelled, "title": player["name"], "opening": opening,
                "color": color or ("w" if sides["w"] >= sides["b"] else "b"),
                "white": sides["w"], "black": sides["b"]}

    def _index(self, name):
        """Index the new collection, waiting for any index already being built."""
        self.job.update(stage="Building the opening tree", done=0, total=0)
        started = False
        for _ in range(6000):
            state = self.study.state
            if state["running"]:
                if started:
                    self.job.update(done=state["done"], total=state["total"])
            elif started:
                return
            else:
                try:
                    self.study.index(name)
                    started = True
                except ValueError:
                    pass
            time.sleep(0.1)

    def _spelling(self, collection, person):
        """How this collection spells the player, as the opening tree wants it."""
        return person[0].title() if not person[0] else next(
            (r["name"].split(",")[0].strip() for r in self.library.players(collection, 5)
             if same_person(r["name"])[0] == person[0]), person[0].title())

    # ---------- learning from them ----------

    def _games(self, collection, player=None, limit=4000):
        info = self.library.collection(collection)
        if not info:
            raise ValueError("Choose an existing collection")
        rows = self.library.connect().execute(
            "SELECT id, white, black, result FROM games WHERE (collection_id=? OR id IN "
            "(SELECT game_id FROM game_collections WHERE collection_id=?)) AND (fen IS NULL OR fen='') "
            "ORDER BY date DESC, id DESC LIMIT ?", (info["id"], info["id"], limit)).fetchall()
        wanted = (player or "").strip().lower()
        for row in rows:
            for side in ("white", "black"):
                if not wanted or (row[side] or "").lower().startswith(wanted):
                    yield row, side[0]
                    break

    def lines(self, collection, player, color, depth=16, limit=12, min_share=0.12):
        """The player's own main lines: their usual move, against each reply worth knowing.

        At the player's turns the tree follows what they play most. At the opponent's it
        keeps every reply met often enough to prepare for, so the result is a repertoire
        rather than a list of the longest games.
        """
        class Node:
            __slots__ = ("games", "score", "next")

            def __init__(self):
                self.games, self.score, self.next = 0, 0.0, {}

        root, total = Node(), 0
        for row, side in self._games(collection, player):
            if side != color:
                continue
            score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(row["result"])
            if score is None:
                continue
            score = score if side == "w" else 1 - score
            total += 1
            node = root
            for san in [None] + pgnutil.moves(self.library.game_pgn(row["id"]) or "", depth):
                if san is not None:
                    node = node.next.setdefault(san.rstrip("+#!?"), Node())
                node.games += 1
                node.score += score
        # A line ends where the evidence does: two games are an outing, not a habit.
        floor = 1 if total < 8 else 2 if total < 40 else max(3, round(total * 0.025))
        found = []

        def walk(node, path):
            mine = (len(path) % 2 == 0) == (color == "w")
            ranked = sorted(node.next.items(), key=lambda kv: -kv[1].games)
            ranked = [kv for kv in ranked if kv[1].games >= floor]
            # The first moves are shared by everything below, so a second choice of the
            # player's own is offered only while it is a real habit and not an outing.
            ranked = ([kv for kv in ranked[:2] if kv[1].games >= 0.35 * node.games] or ranked[:1]) if mine \
                else [kv for kv in ranked if kv[1].games >= min_share * node.games][:4]
            if len(path) >= depth or not ranked:
                if len(path) >= 4:
                    found.append({"moves": path, "games": node.games,
                                  "score_pct": round(100 * node.score / node.games, 1)})
                return
            for san, child in ranked:
                walk(child, path + [san])

        walk(root, [])
        found.sort(key=lambda line: -line["games"])
        out, kept = [], []
        for line in found:
            # End on the player's own move: a line to drill finishes with an answer.
            moves = line["moves"]
            if moves and (len(moves) % 2 == 1) != (color == "w"):
                moves = moves[:-1]
            # Without the reply it ended on, a line can be the start of one already here.
            if any(other[:len(moves)] == moves for other in kept) or len(out) >= limit:
                continue
            kept.append(moves)
            board, sans = Chess(), []
            for san in moves:
                sans.append(board.move(san))
            named = openings.classify(sans)
            out.append({**line, "moves": sans, "fen": board.fen(), "name": named["opening"] if named else None})
        return {"games": total, "color": color, "lines": out}

    def compare(self, collection, player, mine, limit=20, depth=30):
        """Where the reader's own games first leave the moves this player chooses."""
        book, starts = {}, 0
        for row, side in self._games(collection, player):
            starts += 1
            score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(row["result"], 0.5)
            score = score if side == "w" else 1 - score
            board = Chess()
            for san in pgnutil.moves(self.library.game_pgn(row["id"]) or "", depth):
                key = board.key()
                try:
                    played = board.move(san)
                except ValueError:
                    break
                entry = book.setdefault((side, key), {}).setdefault(played, [0, 0.0])
                entry[0] += 1
                entry[1] += score
        if not mine:
            raise ValueError("Tell Caissa which player you are first")
        marks = ",".join("?" * len(mine))
        rows = self.library.connect().execute(
            "SELECT id, white, black, result, date FROM games WHERE (white IN (%s) OR black IN (%s)) "
            "AND (fen IS NULL OR fen='') ORDER BY date DESC, id DESC LIMIT 3000" % (marks, marks),
            list(mine) * 2).fetchall()
        away, followed, met = {}, 0, 0
        for row in rows:
            side = "w" if row["white"] in mine else "b"
            score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(row["result"])
            if score is None:
                continue
            score = score if side == "w" else 1 - score
            board, sans, shared = Chess(), [], 0
            for san in pgnutil.moves(self.library.game_pgn(row["id"]) or "", depth):
                here = board.turn == side
                choices = book.get((side, board.key())) if here else None
                if here and not choices:
                    break                                   # they left it, or neither of them ever came here
                fen = board.fen()
                try:
                    played = board.move(san)
                except ValueError:
                    break
                if choices:
                    # One stray game is no recommendation, however strong the player.
                    known = sum(c[0] for c in choices.values())
                    if played not in choices:
                        if known >= 3 and len(sans) >= 2:
                            spot = away.setdefault((side, " ".join(sans)), {
                                "color": side, "fen": fen, "moves": list(sans), "mine": {}, "games": [],
                                "theirs": sorted(({"san": s, "games": c[0], "score_pct": round(100 * c[1] / c[0], 1)}
                                                  for s, c in choices.items()), key=lambda m: -m["games"])[:3]})
                            move = spot["mine"].setdefault(played, [0, 0.0])
                            move[0] += 1
                            move[1] += score
                            spot["games"].append(row["id"])
                        break
                    shared += 1
                sans.append(played)
            met += shared > 1
            followed += shared
        out = []
        for spot in away.values():
            spot["mine"] = sorted(({"san": s, "games": c[0], "score_pct": round(100 * c[1] / c[0], 1)}
                                   for s, c in spot["mine"].items()), key=lambda m: -m["games"])
            spot["count"] = len(spot["games"])
            spot["games"] = spot["games"][:6]
            named = openings.classify(spot["moves"])
            spot["name"] = named["opening"] if named else None
            out.append(spot)
        out.sort(key=lambda s: -s["count"])
        return {"their_games": starts, "my_games": len(rows), "met": met, "departures": out[:limit]}


def uci_of(board, san):
    """The coordinates of a SAN move in this position."""
    legal = board.legal()
    wanted = san.rstrip("+#!?")
    for move in legal:
        if board.san(move, legal).rstrip("+#") == wanted:
            return square_name(move[0]) + square_name(move[1]) + move[2]
    raise ValueError("Illegal move: " + san)


START_FEN = START
