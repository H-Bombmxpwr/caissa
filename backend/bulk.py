"""Work on many games at once: tag, shelve, move, export, delete, and find duplicates.

The interface names games either one by one or as "everything these filters match".
Both arrive here as a list of ids, so an action never has to care which it was.
"""

import time

CHUNK = 400                      # below SQLite's oldest variable limit
SAME_GAME = """lower(trim(CASE WHEN instr({0}, ',') > 0 THEN substr({0}, 1, instr({0}, ',') - 1) ELSE {0} END))"""


def chunks(ids):
    for start in range(0, len(ids), CHUNK):
        yield ids[start:start + CHUNK]


def _marks(ids):
    return ",".join("?" * len(ids))


def tag(library, ids, names, remove=False):
    names = [str(n).strip() for n in names if str(n).strip()]
    if not names:
        raise ValueError("Give at least one tag")
    with library._write_lock, library.connect() as db:
        for name in names:
            if remove:
                for part in chunks(ids):
                    db.execute("DELETE FROM game_tags WHERE tag=? AND game_id IN (%s)" % _marks(part),
                               [name] + part)
            else:
                for part in chunks(ids):
                    db.execute("INSERT OR IGNORE INTO game_tags (game_id, tag) "
                               "SELECT id, ? FROM games WHERE id IN (%s)" % _marks(part), [name] + part)
    return {"tagged": len(ids), "tags": names}


def link(library, ids, collection, kind="games"):
    """List the games in another collection too, without copying them."""
    info = library.ensure_collection(str(collection).strip(), kind)
    added = 0
    with library._write_lock, library.connect() as db:
        for part in chunks(ids):
            added += db.execute(
                "INSERT OR IGNORE INTO game_collections SELECT id, ?, ? FROM games "
                "WHERE collection_id <> ? AND id IN (%s)" % _marks(part),
                [info["id"], int(time.time()), info["id"]] + part).rowcount
    return {"linked": added, "collection": info["name"]}


def move(library, ids, collection, kind="games"):
    """Hand the games to another collection. Their PGN stays where it was written."""
    info = library.ensure_collection(str(collection).strip(), kind)
    moved = 0
    with library._write_lock, library.connect() as db:
        for part in chunks(ids):
            moved += db.execute("UPDATE games SET collection_id=? WHERE collection_id<>? AND id IN (%s)"
                                % _marks(part), [info["id"], info["id"]] + part).rowcount
            # A link onto the shelf that now owns the game would list it there twice.
            db.execute("DELETE FROM game_collections WHERE collection_id=? AND game_id IN (%s)"
                       % _marks(part), [info["id"]] + part)
    return {"moved": moved, "collection": info["name"]}


def delete(library, ids):
    gone = 0
    with library._write_lock, library.connect() as db:
        for part in chunks(ids):
            gone += db.execute("DELETE FROM games WHERE id IN (%s)" % _marks(part), part).rowcount
    return {"deleted": gone}


def export(library, ids):
    texts = []
    for ident in ids:
        text = library.game_pgn(ident)
        if text:
            texts.append(text.strip())
    return {"pgn": "\n\n".join(texts) + "\n", "games": len(texts)}


def duplicates(library, collection=None, limit=200):
    """Games that look like the same game entered twice.

    Import already refuses byte-for-byte repeats. What is left is one game from two
    sources, so this matches on what they cannot disagree about: both surnames, the
    result, the year, the length and the opening moves. Very short games are left alone,
    since two players can repeat a five-move draw honestly.
    """
    where, params = "ply_count >= 20 AND white NOT IN ('', '?') AND black NOT IN ('', '?')", []
    if collection:
        info = library.collection(collection)
        if not info:
            raise ValueError("Choose an existing collection")
        where += " AND collection_id = ?"
        params.append(info["id"])
    rows = library.connect().execute(
        "SELECT group_concat(id) AS ids, COUNT(*) AS n FROM games WHERE " + where +
        " GROUP BY first_moves, ply_count, result, substr(date,1,4), "
        + SAME_GAME.format("white") + ", " + SAME_GAME.format("black") +
        " HAVING n > 1", params).fetchall()
    groups, extra = [], 0
    for row in rows:
        extra += row["n"] - 1
        if len(groups) >= limit:
            continue
        ids = [int(i) for i in row["ids"].split(",")]
        games = [dict(g) for g in library.connect().execute(
            "SELECT g.id, g.white, g.black, g.date, g.event, g.result, g.has_annotations, "
            "g.byte_length, g.source, c.name AS collection FROM games g "
            "JOIN collections c ON c.id = g.collection_id WHERE g.id IN (%s)" % _marks(ids), ids)]
        # The copy worth keeping is the one somebody wrote on, then the fullest one.
        games.sort(key=lambda g: (not g["has_annotations"], -(g["byte_length"] or 0), g["id"]))
        groups.append({"keep": games[0], "drop": games[1:]})
    return {"groups": groups, "total_groups": len(rows), "extra": extra}
