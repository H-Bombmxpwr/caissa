"""The game library: PGN files on disk plus a SQLite index over them.

Layout (DATA_DIR defaults to ./library, or /data on Railway with a volume)::

    library/
      library.db                  index + repertoires + settings
      collections/
        my-games/games.pgn        plain PGN, appended to; still valid PGN
        masters/games.pgn

Games stay in ordinary PGN files you can copy elsewhere or open in any other
program; the database only remembers where each one starts and ends.
"""

import os
import sqlite3
import threading
import time
import hashlib
import re
import uuid
from datetime import datetime, timedelta

from . import openings
from . import pgnutil

SCHEMA = """
CREATE TABLE IF NOT EXISTS collections (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL DEFAULT 'games',
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
  id INTEGER PRIMARY KEY,
  collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  byte_offset INTEGER NOT NULL,
  byte_length INTEGER NOT NULL,
  white TEXT, black TEXT,
  white_elo INTEGER, black_elo INTEGER,
  result TEXT, date TEXT, event TEXT, site TEXT, round TEXT,
  eco TEXT, opening TEXT, variant TEXT, time_control TEXT,
  fen TEXT, ply_count INTEGER,
  first_moves TEXT,
  source TEXT,
  source_id TEXT,
  event_date TEXT, event_type TEXT,
  white_team TEXT, black_team TEXT,
  white_title TEXT, black_title TEXT,
  white_fide_id TEXT, black_fide_id TEXT,
  source_title TEXT, variation TEXT,
  speed TEXT, rated INTEGER,
  added_at INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS games_source_id ON games(source_id) WHERE source_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS games_collection ON games(collection_id);
-- Browsing a collection means filtering by it and ordering by date. With only the
-- single-column index SQLite gathers every match and sorts it to hand back thirty
-- rows: thirty-seven seconds on a ten-million-game collection. Carrying the sort key
-- in the index turns that into a range scan that stops after thirty.
CREATE INDEX IF NOT EXISTS games_collection_date ON games(collection_id, date, id);
CREATE INDEX IF NOT EXISTS games_white ON games(white);
CREATE INDEX IF NOT EXISTS games_black ON games(black);
CREATE INDEX IF NOT EXISTS games_eco ON games(eco);
CREATE INDEX IF NOT EXISTS games_date ON games(date);
CREATE INDEX IF NOT EXISTS games_event ON games(event);
CREATE INDEX IF NOT EXISTS games_opening ON games(opening);

-- A game belongs to the collection it was first imported into, and may be linked
-- into others. Importing a game that is already in the library used to drop it
-- silently as a duplicate, which lost the fact that it belongs in both places;
-- now that fact is recorded here instead. One row of PGN, many shelves.
CREATE TABLE IF NOT EXISTS game_collections (
  game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
  added_at INTEGER NOT NULL,
  PRIMARY KEY (game_id, collection_id)
);
CREATE INDEX IF NOT EXISTS game_collections_collection ON game_collections(collection_id);
-- Which collections are attached bases rather than imported games. Deriving this by
-- scanning games for source='reference' costs a full table scan — eight seconds on ten
-- million rows, every time the Master games view opens. It is two rows of fact; it gets
-- a table. Counting each base's games then goes through games(collection_id).
-- One row per opening name in the library, with the ECO span it covers and how many
-- games carry it. Deriving this with GROUP BY on demand reads every row — thirty-seven
-- seconds on ten million games, per keystroke of the opening box. It changes only when
-- games are imported, so it is computed then and read instantly after.
CREATE TABLE IF NOT EXISTS opening_summary (
  name TEXT PRIMARY KEY,
  eco_from TEXT,
  eco_to TEXT,
  games INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reference_bases (
  collection_id INTEGER PRIMARY KEY REFERENCES collections(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  attached_at INTEGER NOT NULL,
  -- 0 while the scan is running. A scan of ten million games can be interrupted — the
  -- machine runs short of memory, the app is closed — and a base that holds some
  -- unknown fraction of its file must say so rather than look finished.
  complete INTEGER NOT NULL DEFAULT 0,
  -- How far into the PGN the last committed batch reached, so an interrupted scan
  -- carries on from there instead of starting the eight gigabytes again.
  scanned_bytes INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS repertoires (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  color TEXT NOT NULL,
  data TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- How many games each collection owns and how many are linked onto it. COUNT(*) over
-- games reads one index entry per game: a ten-million-game base made every question
-- of "how big is this collection?" thirty-five seconds cold, and the app asked it at
-- launch and on every page change. Triggers keep the answer exact on every insert,
-- delete and move, whichever code path or connection makes the change.
CREATE TABLE IF NOT EXISTS collection_counts (
  collection_id INTEGER PRIMARY KEY,
  owned INTEGER NOT NULL DEFAULT 0,
  linked INTEGER NOT NULL DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS count_game_insert AFTER INSERT ON games BEGIN
  INSERT INTO collection_counts (collection_id, owned) VALUES (NEW.collection_id, 1)
    ON CONFLICT(collection_id) DO UPDATE SET owned = owned + 1;
END;
CREATE TRIGGER IF NOT EXISTS count_game_delete AFTER DELETE ON games BEGIN
  UPDATE collection_counts SET owned = owned - 1 WHERE collection_id = OLD.collection_id;
END;
CREATE TRIGGER IF NOT EXISTS count_game_move AFTER UPDATE OF collection_id ON games
  WHEN OLD.collection_id IS NOT NEW.collection_id BEGIN
  UPDATE collection_counts SET owned = owned - 1 WHERE collection_id = OLD.collection_id;
  INSERT INTO collection_counts (collection_id, owned) VALUES (NEW.collection_id, 1)
    ON CONFLICT(collection_id) DO UPDATE SET owned = owned + 1;
END;
CREATE TRIGGER IF NOT EXISTS count_link_insert AFTER INSERT ON game_collections BEGIN
  INSERT INTO collection_counts (collection_id, linked) VALUES (NEW.collection_id, 1)
    ON CONFLICT(collection_id) DO UPDATE SET linked = linked + 1;
END;
CREATE TRIGGER IF NOT EXISTS count_link_delete AFTER DELETE ON game_collections BEGIN
  UPDATE collection_counts SET linked = linked - 1 WHERE collection_id = OLD.collection_id;
END;
CREATE TRIGGER IF NOT EXISTS count_collection_delete AFTER DELETE ON collections BEGIN
  DELETE FROM collection_counts WHERE collection_id = OLD.id;
END;

-- Who plays most often, for the explorer's player picker. Answering it with GROUP BY
-- over white UNION ALL black reads every game twice, every time the explorer opens.
-- player_totals counts the whole library (owned games only, so nothing twice);
-- player_counts counts each collection, links included. Triggers keep both exact;
-- rows that fall to zero are left in place and filtered out on reading. Nameless and
-- '?' players are never counted, as the picker never shows them.
CREATE TABLE IF NOT EXISTS player_totals (
  name TEXT PRIMARY KEY,
  games INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS player_totals_top ON player_totals(games DESC, name);
CREATE TABLE IF NOT EXISTS player_counts (
  collection_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  games INTEGER NOT NULL,
  PRIMARY KEY (collection_id, name)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS player_counts_top ON player_counts(collection_id, games DESC, name);
CREATE TRIGGER IF NOT EXISTS players_game_insert AFTER INSERT ON games BEGIN
  INSERT INTO player_totals (name, games) SELECT NEW.white, 1
    WHERE NEW.white IS NOT NULL AND NEW.white NOT IN ('', '?')
    ON CONFLICT(name) DO UPDATE SET games = games + 1;
  INSERT INTO player_totals (name, games) SELECT NEW.black, 1
    WHERE NEW.black IS NOT NULL AND NEW.black NOT IN ('', '?')
    ON CONFLICT(name) DO UPDATE SET games = games + 1;
  INSERT INTO player_counts (collection_id, name, games) SELECT NEW.collection_id, NEW.white, 1
    WHERE NEW.white IS NOT NULL AND NEW.white NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
  INSERT INTO player_counts (collection_id, name, games) SELECT NEW.collection_id, NEW.black, 1
    WHERE NEW.black IS NOT NULL AND NEW.black NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
END;
-- BEFORE, not AFTER: the game's links are removed by cascade once the row is gone, and
-- a trigger on game_collections can no longer read the names off a deleted game. So
-- the game takes its own links' counts down here, while it can still see them, and the
-- link trigger below stands aside when its game is already gone.
CREATE TRIGGER IF NOT EXISTS players_game_delete BEFORE DELETE ON games BEGIN
  UPDATE player_totals SET games = games - 1 WHERE name = OLD.white;
  UPDATE player_totals SET games = games - 1 WHERE name = OLD.black;
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.white AND collection_id = OLD.collection_id;
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.black AND collection_id = OLD.collection_id;
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.white AND collection_id IN
    (SELECT collection_id FROM game_collections WHERE game_id = OLD.id);
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.black AND collection_id IN
    (SELECT collection_id FROM game_collections WHERE game_id = OLD.id);
END;
-- Ownership and each link are counted separately, as the one-time count does. A game
-- moved onto a shelf it was already linked to is counted there twice until the link
-- goes, which delete_collection's rescue does next; merging them here instead would
-- make that link's removal take one away that was never added.
CREATE TRIGGER IF NOT EXISTS players_owner_update AFTER UPDATE OF white, black, collection_id ON games
  WHEN OLD.white IS NOT NEW.white OR OLD.black IS NOT NEW.black
    OR OLD.collection_id IS NOT NEW.collection_id BEGIN
  UPDATE player_totals SET games = games - 1 WHERE name = OLD.white;
  UPDATE player_totals SET games = games - 1 WHERE name = OLD.black;
  INSERT INTO player_totals (name, games) SELECT NEW.white, 1
    WHERE NEW.white IS NOT NULL AND NEW.white NOT IN ('', '?')
    ON CONFLICT(name) DO UPDATE SET games = games + 1;
  INSERT INTO player_totals (name, games) SELECT NEW.black, 1
    WHERE NEW.black IS NOT NULL AND NEW.black NOT IN ('', '?')
    ON CONFLICT(name) DO UPDATE SET games = games + 1;
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.white AND collection_id = OLD.collection_id;
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.black AND collection_id = OLD.collection_id;
  INSERT INTO player_counts (collection_id, name, games) SELECT NEW.collection_id, NEW.white, 1
    WHERE NEW.white IS NOT NULL AND NEW.white NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
  INSERT INTO player_counts (collection_id, name, games) SELECT NEW.collection_id, NEW.black, 1
    WHERE NEW.black IS NOT NULL AND NEW.black NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
END;
-- A rename changes who the game's links count, too; a move alone leaves them as they were.
CREATE TRIGGER IF NOT EXISTS players_name_update AFTER UPDATE OF white, black ON games
  WHEN OLD.white IS NOT NEW.white OR OLD.black IS NOT NEW.black BEGIN
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.white AND collection_id IN
    (SELECT collection_id FROM game_collections WHERE game_id = OLD.id);
  UPDATE player_counts SET games = games - 1 WHERE name = OLD.black AND collection_id IN
    (SELECT collection_id FROM game_collections WHERE game_id = OLD.id);
  INSERT INTO player_counts (collection_id, name, games)
    SELECT collection_id, NEW.white, 1 FROM game_collections
    WHERE game_id = NEW.id AND NEW.white IS NOT NULL AND NEW.white NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
  INSERT INTO player_counts (collection_id, name, games)
    SELECT collection_id, NEW.black, 1 FROM game_collections
    WHERE game_id = NEW.id AND NEW.black IS NOT NULL AND NEW.black NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
END;
CREATE TRIGGER IF NOT EXISTS players_link_insert AFTER INSERT ON game_collections BEGIN
  INSERT INTO player_counts (collection_id, name, games)
    SELECT NEW.collection_id, g.white, 1 FROM games g
    WHERE g.id = NEW.game_id AND g.white IS NOT NULL AND g.white NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
  INSERT INTO player_counts (collection_id, name, games)
    SELECT NEW.collection_id, g.black, 1 FROM games g
    WHERE g.id = NEW.game_id AND g.black IS NOT NULL AND g.black NOT IN ('', '?')
    ON CONFLICT(collection_id, name) DO UPDATE SET games = games + 1;
END;
CREATE TRIGGER IF NOT EXISTS players_link_delete AFTER DELETE ON game_collections
  WHEN EXISTS (SELECT 1 FROM games WHERE id = OLD.game_id) BEGIN
  UPDATE player_counts SET games = games - 1 WHERE collection_id = OLD.collection_id
    AND name = (SELECT white FROM games WHERE id = OLD.game_id);
  UPDATE player_counts SET games = games - 1 WHERE collection_id = OLD.collection_id
    AND name = (SELECT black FROM games WHERE id = OLD.game_id);
END;
CREATE TRIGGER IF NOT EXISTS players_collection_delete AFTER DELETE ON collections BEGIN
  DELETE FROM player_counts WHERE collection_id = OLD.id;
END;

CREATE TABLE IF NOT EXISTS explorer_cache (
  fen TEXT PRIMARY KEY,
  db TEXT NOT NULL,
  body TEXT NOT NULL,
  fetched_at INTEGER NOT NULL
);
"""


def slugify(name):
    keep = "".join(c if c.isalnum() or c in "-_ " else " " for c in str(name))
    slug = "-".join(keep.lower().split()).strip("-_")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "collection"


class Library:
    # Each import reports for itself: two can overlap, and one must not count for the other.
    @property
    def on_progress(self):
        return getattr(self._local, "on_progress", None)

    @on_progress.setter
    def on_progress(self, report):
        self._local.on_progress = report

    def __init__(self, data_dir):
        self.dir = os.path.abspath(data_dir)
        self.collections_dir = os.path.join(self.dir, "collections")
        os.makedirs(self.collections_dir, exist_ok=True)
        self.db_path = os.path.join(self.dir, "library.db")
        self._local = threading.local()
        self._pool = []
        self._write_lock = threading.Lock()
        self._active_imports = set()
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS import_batches (
                  id TEXT PRIMARY KEY, created_at INTEGER, label TEXT, undone INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS import_members (
                  batch TEXT REFERENCES import_batches(id),
                  game_id INTEGER REFERENCES games(id) ON DELETE CASCADE,
                  PRIMARY KEY(batch, game_id));
            ''')
            # A library that attached a base before the scan tracked completeness has
            # the table without the column, and CREATE TABLE IF NOT EXISTS will not add
            # it. Existing bases are taken as finished: they were, under the old rule.
            # Sorting by rating used to sort on an expression, and an expression is
            # something no index can answer: ten million rows gathered and sorted to
            # return thirty, thirty-seven seconds a go. A generated column is the same
            # expression given a name, so it can be indexed — and being generated it
            # cannot drift from the two columns it reads, and no insert has to set it.
            # table_info hides generated columns; table_xinfo is the one that lists them,
            # and asking the wrong one adds the column a second time on every launch.
            if 'top_elo' not in {r[1] for r in conn.execute('PRAGMA table_xinfo(games)')}:
                conn.execute('ALTER TABLE games ADD COLUMN top_elo INTEGER '
                             'GENERATED ALWAYS AS (MAX(COALESCE(white_elo,0),'
                             'COALESCE(black_elo,0))) VIRTUAL')
            conn.execute('CREATE INDEX IF NOT EXISTS games_top_elo ON games(top_elo)')
            registry = {r[1] for r in conn.execute('PRAGMA table_info(reference_bases)')}
            if 'complete' not in registry:
                conn.execute('ALTER TABLE reference_bases ADD COLUMN complete INTEGER NOT NULL DEFAULT 1')
            if 'scanned_bytes' not in registry:
                conn.execute('ALTER TABLE reference_bases ADD COLUMN scanned_bytes INTEGER NOT NULL DEFAULT 0')
            columns = {r[1] for r in conn.execute('PRAGMA table_info(games)')}
            # ChessBase metadata, added to existing libraries in place. Every one is
            # optional: a PGN that carries none of them stores empty strings.
            for name, kind in [('annotator','TEXT'),('termination','TEXT'),('has_annotations','INTEGER'),
                               ('event_date','TEXT'),('event_type','TEXT'),
                               ('white_team','TEXT'),('black_team','TEXT'),
                               ('white_title','TEXT'),('black_title','TEXT'),
                               ('white_fide_id','TEXT'),('black_fide_id','TEXT'),
                               ('source_title','TEXT'),('variation','TEXT'),
                               ('speed','TEXT'),('rated','INTEGER')]:
                if name not in columns:
                    conn.execute('ALTER TABLE games ADD COLUMN '+name+' '+kind)
            if 'signature' not in columns:
                conn.execute('ALTER TABLE games ADD COLUMN signature TEXT')
            conn.execute('CREATE INDEX IF NOT EXISTS games_signature ON games(signature)')
            conn.execute('CREATE INDEX IF NOT EXISTS games_event_date ON games(event_date)')
            conn.execute('CREATE INDEX IF NOT EXISTS games_speed ON games(speed)')
            # These two backfills exist for libraries written before the columns did.
            # Neither column is indexed, so merely ASKING whether there is anything to
            # do is a full table scan — fifty seconds on a ten-million-game library,
            # paid on every single launch to be told "nothing". A one-time job is
            # recorded as done when it is done, and never asked about again.
            self._backfill_once(conn, 'chessbase_columns', '''SELECT id FROM games
                WHERE has_annotations IS NULL OR event_date IS NULL OR speed IS NULL''',
                lambda cx, ident, text: self._update_extra_metadata(cx, ident, text))
            self._backfill_once(conn, 'game_signatures',
                'SELECT id FROM games WHERE signature IS NULL',
                lambda cx, ident, text: cx.execute('UPDATE games SET signature=? WHERE id=?',
                                                   (self.signature(text), ident)))
            # The triggers keep collection_counts exact from the moment they exist; a
            # library written before them is counted once, here, and never again.
            if not conn.execute("SELECT 1 FROM settings WHERE key='backfill:collection_counts'").fetchone():
                conn.execute('DELETE FROM collection_counts')
                conn.execute('''INSERT INTO collection_counts (collection_id, owned)
                    SELECT collection_id, COUNT(*) FROM games GROUP BY collection_id''')
                conn.execute('''INSERT INTO collection_counts (collection_id, linked)
                    SELECT collection_id, COUNT(*) FROM game_collections WHERE true GROUP BY collection_id
                    ON CONFLICT(collection_id) DO UPDATE SET linked = excluded.linked''')
                conn.execute("INSERT OR REPLACE INTO settings VALUES ('backfill:collection_counts','1')")
        self._start_upgrades()

    # Below this many games a one-time upgrade is milliseconds and runs as the library
    # opens. Above it, it is a full pass over a big file and runs behind the app, so the
    # first launch after an update does not sit frozen while an index builds.
    UPGRADE_INLINE = 50000

    def _pending_upgrades(self, conn):
        pending = []
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='games_added'").fetchone():
            pending.append('games_added')
        if not conn.execute("SELECT 1 FROM settings WHERE key='backfill:player_counts'").fetchone():
            pending.append('player_counts')
        return pending

    def _start_upgrades(self):
        conn = self.connect()
        if not self._pending_upgrades(conn):
            return
        if self.game_count() <= self.UPGRADE_INLINE:
            self.run_upgrades()
            return
        thread = threading.Thread(target=self._upgrade_in_background, daemon=True)
        self._upgrade_thread = thread
        thread.start()

    def _upgrade_in_background(self):
        try:
            self.run_upgrades()
        except Exception:                 # an upgrade is a speed-up; the old paths still work
            pass
        finally:
            self.close()

    def run_upgrades(self):
        """One-time work a library written by an older Caissa needs. Safe to repeat."""
        conn = self.connect()
        for name in self._pending_upgrades(conn):
            with self._write_lock, conn:
                if name == 'games_added':
                    # "Recently added" sorted every row in the library to show thirty.
                    conn.execute('CREATE INDEX IF NOT EXISTS games_added ON games(added_at, id)')
                elif name == 'player_counts':
                    # The triggers keep these exact from here on; this is the one count
                    # of everything that was written before they existed. One transaction,
                    # so no write can land between the clear and the refill.
                    named = "name IS NOT NULL AND name NOT IN ('', '?')"
                    conn.execute('DELETE FROM player_totals')
                    conn.execute('INSERT INTO player_totals (name, games) SELECT name, COUNT(*) FROM ('
                                 'SELECT white AS name FROM games UNION ALL SELECT black FROM games) '
                                 'WHERE ' + named + ' GROUP BY name')
                    conn.execute('DELETE FROM player_counts')
                    conn.execute('INSERT INTO player_counts (collection_id, name, games) '
                                 'SELECT collection_id, name, COUNT(*) FROM ('
                                 'SELECT collection_id, white AS name FROM games '
                                 'UNION ALL SELECT collection_id, black FROM games '
                                 'UNION ALL SELECT l.collection_id, g.white FROM game_collections l '
                                 '  JOIN games g ON g.id = l.game_id '
                                 'UNION ALL SELECT l.collection_id, g.black FROM game_collections l '
                                 '  JOIN games g ON g.id = l.game_id) '
                                 'WHERE ' + named + ' GROUP BY collection_id, name')
                    conn.execute("INSERT OR REPLACE INTO settings VALUES ('backfill:player_counts','1')")

    def players(self, collection=None, limit=40):
        """Who appears most often, in one collection or the whole library."""
        conn = self.connect()
        limit = max(1, int(limit))
        if conn.execute("SELECT 1 FROM settings WHERE key='backfill:player_counts'").fetchone():
            if collection:
                rows = conn.execute('SELECT name, games FROM player_counts WHERE collection_id = ? '
                                    'AND games > 0 ORDER BY games DESC, name LIMIT ?',
                                    (int(collection), limit))
            else:
                rows = conn.execute('SELECT name, games FROM player_totals WHERE games > 0 '
                                    'ORDER BY games DESC, name LIMIT ?', (limit,))
            return [dict(r) for r in rows]
        # Still being counted for the first time (a big library, in the background).
        # The scan gives the same answer, only slower.
        clauses, params = [], []
        if collection:
            clauses.append("(collection_id = ? OR id IN "
                           "(SELECT game_id FROM game_collections WHERE collection_id = ?))")
            params.extend([int(collection), int(collection)])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            "SELECT name, COUNT(*) AS games FROM ("
            "  SELECT white AS name FROM games" + where +
            "  UNION ALL SELECT black AS name FROM games" + where +
            ") WHERE name IS NOT NULL AND name <> '' AND name <> '?' "
            "GROUP BY name ORDER BY games DESC, name LIMIT ?",
            params + params + [limit]).fetchall()
        return [dict(r) for r in rows]

    def _backfill_once(self, conn, name, finder, apply):
        """Run a one-time repair over old rows, and remember that it ran.

        The marker is written whether or not anything needed repairing, because the
        expensive part is the search, not the repair. Rows written from now on carry
        these columns already, so there is nothing for a second run to find.
        """
        done = conn.execute('SELECT value FROM settings WHERE key=?',
                            ('backfill:' + name,)).fetchone()
        if done:
            return
        for row in conn.execute(finder).fetchall():
            text = self.game_pgn(row['id'])
            if text:
                apply(conn, row['id'], text)
        conn.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('backfill:' + name, '1'))

    @staticmethod
    def _update_extra_metadata(conn, ident, text):
        meta = pgnutil.describe(text)
        conn.execute('''UPDATE games SET annotator=?,termination=?,has_annotations=?,
            event_date=?,event_type=?,white_team=?,black_team=?,white_title=?,black_title=?,
            white_fide_id=?,black_fide_id=?,source_title=?,variation=?,speed=?,rated=? WHERE id=?''',
            (meta['annotator'],meta['termination'],meta['has_annotations'],
             meta['event_date'],meta['event_type'],meta['white_team'],meta['black_team'],
             meta['white_title'],meta['black_title'],meta['white_fide_id'],
             meta['black_fide_id'],meta['source_title'],meta['variation'],
             meta['speed'],meta['rated'],ident))

    @staticmethod
    def signature(text):
        tags = pgnutil.headers(text)
        identity = '|'.join(tags.get(k, '') for k in ('White','Black','Date','Event','Round','Result','FEN'))
        return hashlib.sha256((identity+'|'+' '.join(pgnutil.moves(text))).encode('utf-8')).hexdigest()

    # ---------- plumbing ----------

    # Connections kept between requests. The server runs every request on a new thread,
    # and a connection opened per request throws away SQLite's page cache each time, so
    # every page change began by re-reading index pages off a seven-gigabyte file.
    POOL_SIZE = 4

    def connect(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            try:
                conn = self._pool.pop()      # list.pop is atomic; no lock needed
            except IndexError:
                # check_same_thread=False only because a pooled connection passes from
                # one request thread to the next; it is never used by two at once.
                conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA cache_size=-32768")      # 32 MB, not the default 2
                conn.execute("PRAGMA temp_store=MEMORY")
            self._local.conn = conn
        return conn

    def release(self):
        """Hand this thread's connection back for the next request to reuse."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            return
        self._local.conn = None
        try:
            if conn.in_transaction:
                conn.rollback()
        except sqlite3.Error:
            conn.close()
            return
        if len(self._pool) < self.POOL_SIZE:
            self._pool.append(conn)
        else:
            conn.close()

    def close(self):
        """Close this thread's connection and every idle pooled one.

        Callers rely on close() letting go of the file — Windows will not delete a
        library folder while any connection holds it — so the pool goes too. It
        refills on the next requests.
        """
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None
        while self._pool:
            try:
                self._pool.pop().close()
            except IndexError:          # another thread took the last one first
                break

    # ---------- collections ----------

    def collections(self):
        rows = self.connect().execute(
            """SELECT c.id, c.name, c.kind, c.created_at,
                      COALESCE(n.owned, 0) + COALESCE(n.linked, 0) AS games,
                      COALESCE(n.linked, 0) AS linked
               FROM collections c LEFT JOIN collection_counts n ON n.collection_id = c.id
               ORDER BY c.name"""
        ).fetchall()
        result = [dict(r) for r in rows]
        summary = self._indexed_summary()
        if summary is not None:
            counts = summary[1]
            for item in result:
                item['indexed_games'] = counts.get(item['id'], 0)
        return result

    def indexed_total(self):
        """How many games have a position index, across the whole library."""
        summary = self._indexed_summary()
        return summary[0] if summary else 0

    def _indexed_summary(self):
        """(total indexed games, {collection_id: indexed games}), or None without an index.

        Every page change asks for these, and counting them means visiting every indexed
        game. They only change when indexing runs or an indexed game changes shelves, and
        triggers record exactly that in index_version, so the counts are worked out once
        per change and served from memory in between.
        """
        db = self.connect()
        try:
            version = db.execute('SELECT v FROM index_version').fetchone()
        except sqlite3.OperationalError:
            return None                    # no Study on this library: nothing is indexed
        version = version[0] if version else 0
        cached = getattr(self, '_indexed_cache', None)
        if cached and cached[0] == version:
            return cached[1]
        # The version is read before the counts: a write landing in between leaves the
        # cache one step behind, which the next call notices, never one step ahead.
        total = db.execute('SELECT COUNT(*) FROM indexed_games').fetchone()[0]
        counts = dict(db.execute('''SELECT collection_id, COUNT(*) FROM (
            SELECT g.collection_id AS collection_id, g.id AS game_id
            FROM indexed_games i JOIN games g ON g.id = i.game_id
            UNION
            SELECT l.collection_id, l.game_id FROM game_collections l
            JOIN indexed_games i ON i.game_id = l.game_id
        ) GROUP BY collection_id'''))
        self._indexed_cache = (version, (total, counts))
        return total, counts

    def collection(self, ident):
        conn = self.connect()
        if isinstance(ident, int) or str(ident).isdigit():
            row = conn.execute("SELECT * FROM collections WHERE id = ?", (int(ident),)).fetchone()
        else:
            row = conn.execute("SELECT * FROM collections WHERE name = ?", (ident,)).fetchone()
        return dict(row) if row else None

    def ensure_collection(self, name, kind="games"):
        existing = self.collection(name)
        if existing:
            return existing
        with self._write_lock:
            conn = self.connect()
            conn.execute(
                "INSERT OR IGNORE INTO collections (name, kind, created_at) VALUES (?, ?, ?)",
                (name, kind, int(time.time())),
            )
            conn.commit()
        os.makedirs(os.path.join(self.collections_dir, slugify(name)), exist_ok=True)
        return self.collection(name)

    def rename_collection(self, ident, name):
        """Give a collection a new name, taking its PGN folder with it.

        Games record where their text lives as a path under the library, so the folder
        move and the paths have to travel together or the games stop being readable. If
        the destination folder is already taken the files stay where they are: the games
        still read correctly from the old folder, and only new imports land under the new
        name.
        """
        info = self.collection(ident)
        if not info:
            return None
        name = (name or "").strip()
        if not name:
            raise ValueError("a collection needs a name")
        clash = self.collection(name)
        if clash and clash["id"] != info["id"]:
            raise ValueError("another collection is already called " + name)
        old_slug, new_slug = slugify(info["name"]), slugify(name)
        with self._write_lock:
            conn = self.connect()
            conn.execute("UPDATE collections SET name = ? WHERE id = ?", (name, info["id"]))
            old_dir = os.path.join(self.collections_dir, old_slug)
            new_dir = os.path.join(self.collections_dir, new_slug)
            if new_slug != old_slug and os.path.isdir(old_dir) and not os.path.exists(new_dir):
                os.rename(old_dir, new_dir)
                # Stored paths were written with whichever separator built them, so both
                # spellings are rewritten rather than guessed at.
                for sep in ("/", os.sep):
                    old_rel, new_rel = "collections" + sep + old_slug + sep, "collections" + sep + new_slug + sep
                    conn.execute("UPDATE games SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ?",
                                 (new_rel, len(old_rel) + 1, len(old_rel), old_rel))
            conn.commit()
        os.makedirs(os.path.join(self.collections_dir, new_slug), exist_ok=True)
        return self.collection(info["id"])

    def collect_into(self, name, filters, kind="games"):
        """Put every game matching a search onto one shelf, without copying it.

        The master collections are built this way. PGN Mentor ships one archive per
        player, so a collection for one opening of that player's is the archive filtered:
        the games keep living in the collection they were imported into and are linked
        onto the new shelf, rather than being stored a second time.
        """
        info = self.ensure_collection(name, kind)
        found = self.search(limit=200000, **filters)
        linked = 0
        with self._write_lock:
            conn = self.connect()
            for game in found["games"]:
                if game["collection_id"] == info["id"]:
                    continue
                linked += conn.execute("INSERT OR IGNORE INTO game_collections VALUES (?,?,?)",
                                       (game["id"], info["id"], int(time.time()))).rowcount
            conn.commit()
        return {"collection": info["name"], "id": info["id"],
                "matched": len(found["games"]), "linked": linked}

    def collections_for(self, game_ids):
        """Every collection each of these games sits in, owner first then links."""
        ids = [int(i) for i in game_ids]
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = self.connect().execute(
            "SELECT g.id AS game_id, c.id, c.name, c.kind, 1 AS owner "
            "FROM games g JOIN collections c ON c.id = g.collection_id "
            "WHERE g.id IN (" + marks + ") "
            "UNION ALL "
            "SELECT l.game_id, c.id, c.name, c.kind, 0 AS owner "
            "FROM game_collections l JOIN collections c ON c.id = l.collection_id "
            "WHERE l.game_id IN (" + marks + ")",
            ids + ids).fetchall()
        out = {}
        for row in rows:
            out.setdefault(row["game_id"], []).append(
                {"id": row["id"], "name": row["name"], "kind": row["kind"],
                 "owner": bool(row["owner"])})
        for entries in out.values():
            entries.sort(key=lambda c: (not c["owner"], c["name"].lower()))
        return out

    def link_game(self, game_id, collection):
        """Shelve an existing game in another collection. Returns False if it is already there."""
        info = self.collection(collection)
        if not info:
            raise ValueError("Choose an existing collection")
        row = self.connect().execute("SELECT collection_id FROM games WHERE id=?",
                                     (int(game_id),)).fetchone()
        if not row:
            raise ValueError("No such game")
        if row["collection_id"] == info["id"]:
            return False
        with self._write_lock, self.connect() as db:
            cur = db.execute("INSERT OR IGNORE INTO game_collections VALUES (?,?,?)",
                             (int(game_id), info["id"], int(time.time())))
        return bool(cur.rowcount)

    def unlink_game(self, game_id, collection):
        """Take a game off a shelf it was linked onto. The owning collection is not a link."""
        info = self.collection(collection)
        if not info:
            raise ValueError("Choose an existing collection")
        with self._write_lock, self.connect() as db:
            cur = db.execute("DELETE FROM game_collections WHERE game_id=? AND collection_id=?",
                             (int(game_id), info["id"]))
        return bool(cur.rowcount)

    def name_openings(self, collection=None):
        """Fill in opening names for games imported before, or without, an Opening tag."""
        db = self.connect()
        sql = "SELECT id, eco, opening, first_moves, fen FROM games WHERE opening IS NULL OR opening = ''"
        params = []
        if collection:
            info = self.collection(collection)
            if not info:
                return {"named": 0, "checked": 0}
            sql += " AND collection_id = ?"
            params.append(info["id"])
        rows = db.execute(sql, params).fetchall()
        updates = []
        for row in rows:
            found = openings.name_for({"opening": row["opening"], "eco": row["eco"], "fen": row["fen"]},
                                      (row["first_moves"] or "").split())
            if found:
                updates.append((found["eco"], found["opening"], row["id"]))
        if updates:
            with self._write_lock, db:
                db.executemany("UPDATE games SET eco = ?, opening = ? WHERE id = ?", updates)
        return {"named": len(updates), "checked": len(rows)}

    def delete_collection(self, ident, remove_files=False):
        info = self.collection(ident)
        if not info:
            return False
        with self._write_lock:
            conn = self.connect()
            # A game this collection owns but another collection also holds must not
            # disappear with it. Hand it to the other collection instead, and drop the
            # link that has just become its ownership.
            rescued = conn.execute(
                """SELECT l.game_id, MIN(l.collection_id) AS new_owner
                   FROM game_collections l JOIN games g ON g.id = l.game_id
                   WHERE g.collection_id = ? AND l.collection_id <> ?
                   GROUP BY l.game_id""", (info["id"], info["id"])).fetchall()
            for row in rescued:
                conn.execute("UPDATE games SET collection_id = ? WHERE id = ?",
                             (row["new_owner"], row["game_id"]))
                conn.execute("DELETE FROM game_collections WHERE game_id = ? AND collection_id = ?",
                             (row["game_id"], row["new_owner"]))
            conn.execute("DELETE FROM games WHERE collection_id = ?", (info["id"],))
            conn.execute("DELETE FROM collections WHERE id = ?", (info["id"],))
            conn.commit()
        if remove_files:
            folder = os.path.join(self.collections_dir, slugify(info["name"]))
            if os.path.isdir(folder):
                for entry in os.listdir(folder):
                    # A game moved or handed to another collection is still read from here.
                    rel = os.path.relpath(os.path.join(folder, entry), self.dir)
                    if conn.execute("SELECT 1 FROM games WHERE path = ? LIMIT 1", (rel,)).fetchone():
                        continue
                    os.remove(os.path.join(folder, entry))
                if not os.listdir(folder):
                    os.rmdir(folder)
        return True

    def _pgn_path(self, collection_name):
        folder = os.path.join(self.collections_dir, slugify(collection_name))
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, "games.pgn")

    # ---------- importing ----------

    def add_games(self, pgn_text, collection="My games", source="import", skip_duplicates=True,
                  kind="games"):
        """Append every game in `pgn_text` to a collection. Returns a summary dict.

        `kind` only applies when the collection is being created: a collection that
        already exists keeps whatever kind it was given, so importing into it never
        moves somebody's games out of the database behind their back.
        """
        info = self.ensure_collection(collection, kind or "games")
        texts = pgnutil.split_games(pgn_text)
        if not texts:
            return {"added": 0, "duplicates": 0, "skipped": 0, "collection": info["name"]}

        path = self._pgn_path(info["name"])
        rel = os.path.relpath(path, self.dir)
        added = duplicates = skipped = linked = 0
        rows = []

        with self._write_lock:
            conn = self.connect()
            # Only this batch's own games live here; the library is asked through its
            # indexes, one game at a time. Loading every source_id in the library into
            # a set cost a full scan per call, and importers call this once per hundred
            # games, so a big import into a big library went quadratic.
            known = set()

            def existing_game(signature, source_id):
                row = conn.execute('SELECT id, collection_id FROM games WHERE signature=? LIMIT 1',
                                   (signature,)).fetchone()
                if row is None and source_id:
                    row = conn.execute('SELECT id, collection_id FROM games WHERE source_id=?',
                                       (source_id,)).fetchone()
                return row

            report = getattr(self, "on_progress", None)
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                for position, text in enumerate(texts):
                    # Coarse enough that a 100k-game archive does not pay for a callback a game.
                    if report and position % 25 == 0:
                        report(position, len(texts))
                    meta = pgnutil.describe(text)
                    if meta['variant'].lower() not in ('standard', 'chess', 'from position'):
                        skipped += 1
                        continue
                    if not meta["ply_count"] and not meta["fen"]:
                        skipped += 1
                        continue
                    signature = self.signature(text)
                    in_batch = (meta["source_id"] and meta["source_id"] in known) or signature in known
                    existing = existing_game(signature, meta["source_id"]) if skip_duplicates and not in_batch else None
                    if skip_duplicates and (in_batch or existing):
                        # The same game arriving for a second collection is not noise:
                        # it belongs on both shelves, so link it rather than drop it.
                        if existing and existing["collection_id"] != info["id"]:
                            if conn.execute(
                                'INSERT OR IGNORE INTO game_collections VALUES (?,?,?)',
                                (existing["id"], info["id"], int(time.time()))).rowcount:
                                linked += 1
                            else:
                                duplicates += 1
                        else:
                            duplicates += 1
                        continue
                    # A file carrying only an ECO code would otherwise show up with no
                    # opening name at all; its own Opening tag is never overwritten.
                    named = openings.name_for(meta, meta["first_moves"].split())
                    if named:
                        meta["eco"], meta["opening"] = named["eco"], named["opening"]
                    if meta["source_id"]:
                        known.add(meta["source_id"])
                    known.add(signature)
                    meta['signature'] = signature

                    blob = text.strip() + "\n\n"
                    offset = handle.tell()
                    handle.write(blob)
                    rows.append((info["id"], rel, offset, len(blob.encode("utf-8")), meta, source))
                    added += 1

            for collection_id, relpath, offset, length, meta, src in rows:
                cursor = conn.execute(
                    """INSERT OR IGNORE INTO games
                       (collection_id, path, byte_offset, byte_length, white, black,
                        white_elo, black_elo, result, date, event, site, round, eco,
                        opening, variant, time_control, fen, ply_count, first_moves,
                        source, source_id, added_at, signature)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        collection_id, relpath, offset, length,
                        meta["white"], meta["black"], meta["white_elo"], meta["black_elo"],
                        meta["result"], meta["date"], meta["event"], meta["site"], meta["round"],
                        meta["eco"], meta["opening"], meta["variant"], meta["time_control"],
                        meta["fen"], meta["ply_count"], meta["first_moves"],
                        src, meta["source_id"], int(time.time()), meta['signature'],
                    ),
                )
                batch = getattr(self._local, 'batch', None)
                if cursor.rowcount:
                    conn.execute('''UPDATE games SET annotator=?,termination=?,has_annotations=?,
                        event_date=?,event_type=?,white_team=?,black_team=?,white_title=?,black_title=?,
                        white_fide_id=?,black_fide_id=?,source_title=?,variation=?,speed=?,rated=? WHERE id=?''',
                        (meta['annotator'],meta['termination'],meta['has_annotations'],
                         meta['event_date'],meta['event_type'],meta['white_team'],meta['black_team'],
                         meta['white_title'],meta['black_title'],meta['white_fide_id'],
                         meta['black_fide_id'],meta['source_title'],meta['variation'],
                         meta['speed'],meta['rated'],cursor.lastrowid))
                if batch and cursor.rowcount:
                    conn.execute('INSERT INTO import_members VALUES (?,?)', (batch, cursor.lastrowid))
            self.merge_openings(conn, [(meta['opening'], meta['eco'])
                                       for _, _, _, _, meta, _ in rows])
            conn.commit()

        if report:
            report(len(texts), len(texts))
        return {
            "added": added,
            "duplicates": duplicates,
            "skipped": skipped,
            "linked": linked,
            "collection": info["name"],
            "collection_id": info["id"],
        }

    # ---------- reading ----------

    def game_pgn(self, game_id):
        row = self.connect().execute(
            "SELECT path, byte_offset, byte_length FROM games WHERE id = ?", (game_id,)
        ).fetchone()
        if not row:
            return None
        full = os.path.join(self.dir, row["path"])
        if not os.path.exists(full):
            return None
        with open(full, "rb") as handle:
            handle.seek(row["byte_offset"])
            return handle.read(row["byte_length"]).decode("utf-8", "replace").strip()

    def game(self, game_id):
        row = self.connect().execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["pgn"] = self.game_pgn(game_id)
        out["collections"] = self.collections_for([game_id]).get(int(game_id), [])
        return out

    SORTS = {
        "date": "date DESC, id DESC",
        "date_asc": "date ASC, id ASC",
        "white": "white COLLATE NOCASE ASC",
        "black": "black COLLATE NOCASE ASC",
        "elo": "top_elo DESC",
        "added": "added_at DESC, id DESC",
        "length": "ply_count DESC",
        "event": "event COLLATE NOCASE ASC, date DESC",
        "annotator": "annotator COLLATE NOCASE ASC, id DESC",
        "eco": "eco ASC, date DESC",
        # ChessBase sorts by the tournament, not by the individual game's date.
        "event_date": "COALESCE(NULLIF(event_date,''), date) DESC, event COLLATE NOCASE ASC, round ASC",
        "round": "event COLLATE NOCASE ASC, LENGTH(round) ASC, round ASC",
        "result": "result ASC, date DESC",
        "opening": "opening COLLATE NOCASE ASC, eco ASC",
    }

    @classmethod
    def order_by(cls, sort):
        """The ORDER BY for "white", for "-date", or for several at once: "event,-elo".

        A leading "-" is the same sort read from the other end, so a column heading can be
        clicked twice; flipping every term lets one index serve both directions.
        """
        keys = [k for k in str(sort or "date").split(",") if k.lstrip("-") in cls.SORTS] or ["date"]
        terms, used = [], set()
        for position, key in enumerate(keys):
            order = cls.SORTS[key.lstrip("-")]
            if key.startswith("-"):
                order = re.sub(r"\b(ASC|DESC)\b", lambda m: "DESC" if m.group(1) == "ASC" else "ASC", order)
            parts = re.split(r",\s*(?![^()]*\))", order)
            # Only the last sort keeps its own tie-breaks: earlier ones would settle
            # every tie before the next column the reader asked for was consulted.
            for part in (parts if position == len(keys) - 1 else parts[:1]):
                column = re.sub(r"\s+(COLLATE NOCASE\s+)?(ASC|DESC)$", "", part)
                if column not in used:
                    used.add(column)
                    terms.append(part)
        if "id" not in used:
            # Pages are fetched separately, so ties need a fixed order or a game could be
            # listed on two of them. rowid follows any index, so this costs no sort.
            terms.append("id " + terms[-1].rsplit(" ", 1)[1])
        return ", ".join(terms)

    def search(self, query=None, collection=None, player=None, white=None, black=None,
               eco=None, result=None, opening=None, min_elo=None, year=None,
               sort="date", limit=100, offset=0, event=None, min_length=None, max_length=None, tag=None,
               added_from=None, added_to=None, position=None, eco_to=None, max_elo=None, outcome=None,
               player_prefix=None, white_prefix=None, black_prefix=None, event_prefix=None,
               annotator=None, site=None, round=None, termination=None, annotated=None,
               date_from=None, date_to=None, source=None, category=None,
               white_min_elo=None, white_max_elo=None, black_min_elo=None, black_max_elo=None,
               kind=None, team=None, title=None, fide_id=None, source_title=None,
               variation=None, event_type=None, event_date_from=None, event_date_to=None,
               speed=None, material=None, count=None):
        where, params = [], []
        conn = self.connect()
        # When nothing but kind and collection narrows the search, the total is already
        # known from collection_counts and the ten-million-row COUNT is skipped.
        known_total = None

        # Collections carry a kind: ordinary games, saved study positions, or imported
        # opening trees. The game database asks for 'games' so studies and repertoire
        # trees stay out of it; every other caller can still reach them by naming a kind
        # or by passing none at all, which searches the whole library.
        #
        # Written as an OR of two subqueries this made SQLite gather every matching row
        # and sort them all to return thirty: a minute to open the database view once a
        # reference base was attached. The kinds are resolved here instead, and the
        # clause is phrased so the sort order's own index can answer it and stop early.
        if kind:
            sizes = conn.execute('''SELECT c.id, c.kind = ? AS wanted, COALESCE(n.owned, 0)
                FROM collections c LEFT JOIN collection_counts n ON n.collection_id = c.id''',
                (str(kind),)).fetchall()
            wanted = [r[0] for r in sizes if r[1]]
            others = [r[0] for r in sizes if not r[1]]
            linked_in = conn.execute(
                'SELECT 1 FROM game_collections WHERE collection_id IN (%s) LIMIT 1'
                % ','.join('?' * len(wanted)), wanted).fetchone() if wanted else None
            if not wanted:
                where.append('0')
                known_total = 0
            elif others:
                wanted_games = sum(r[2] for r in sizes if r[1])
                other_games = sum(r[2] for r in sizes if not r[1])
                # Membership of the few is an index lookup; membership of the many is
                # best tested row by row while walking the sort index, which stops as
                # soon as a page is full.
                if wanted_games <= other_games:
                    clause = 'collection_id IN (%s)' % ','.join('?' * len(wanted))
                    params.extend(wanted)
                else:
                    clause = '+collection_id NOT IN (%s)' % ','.join('?' * len(others))
                    params.extend(others)
                if linked_in:
                    clause = ('(%s OR id IN (SELECT game_id FROM game_collections WHERE collection_id IN (%s)))'
                              % (clause, ','.join('?' * len(wanted))))
                    params.extend(wanted)
                where.append(clause)
                known_total = wanted_games
                if linked_in:
                    # Games shelved here from a collection of another kind. Links are
                    # few, so these are counted from the link table, not from games.
                    marks = ','.join('?' * len(wanted))
                    known_total += conn.execute(
                        '''SELECT COUNT(DISTINCT l.game_id) FROM game_collections l
                           JOIN games g ON g.id = l.game_id
                           WHERE l.collection_id IN (%s) AND g.collection_id NOT IN (%s)'''
                        % (marks, marks), wanted + wanted).fetchone()[0]
            else:
                known_total = sum(r[2] for r in sizes)   # every collection is this kind

        if collection:
            info = self.collection(collection)
            if not info:
                return {"total": 0, "games": []}
            if not kind or info['kind'] == str(kind):
                # Every game shelved in a collection of the asked-for kind passes the
                # kind test, so that test is dropped rather than left for the planner
                # to trip over, and the total is the collection's own.
                if kind and where:
                    params = params[where[0].count('?'):]
                    where = where[1:]
                known_total = self.owned_count(info['id']) + (conn.execute(
                    'SELECT linked FROM collection_counts WHERE collection_id=?',
                    (info['id'],)).fetchone() or [0])[0]
            else:
                known_total = None
            # A collection holds the games it owns plus any linked onto it. Asking for
            # both with an OR costs the index: SQLite cannot walk one index for a query
            # that reaches into two, so it gathers every match and sorts — thirty-seven
            # seconds to show thirty rows of a ten-million-game collection. Most
            # collections have no links at all, and for those the question is simply
            # not asked.
            linked = self.connect().execute(
                'SELECT 1 FROM game_collections WHERE collection_id=? LIMIT 1',
                (info['id'],)).fetchone()
            if linked:
                where.append("(collection_id = ? OR id IN "
                             "(SELECT game_id FROM game_collections WHERE collection_id = ?))")
                params.extend([info["id"], info["id"]])
            else:
                where.append("collection_id = ?")
                params.append(info["id"])
        scoped_clauses = len(where)
        if query:
            # Eleven LIKE '%term%' columns cannot use an index, so every row is read:
            # thirty-nine seconds on a ten-million-game library. That is affordable on
            # an ordinary one, where it also matches a forename in the middle of
            # "Carlsen, Magnus", so the honest answer depends on which library this is.
            for term in query.split():
                if self.is_large():
                    where.append(self._fast_text_clause(term, params))
                else:
                    like = "%" + term + "%"
                    where.append("(white LIKE ? OR black LIKE ? OR event LIKE ? OR opening LIKE ? "
                                 "OR eco LIKE ? OR annotator LIKE ? OR site LIKE ? OR white_team LIKE ? "
                                 "OR black_team LIKE ? OR source_title LIKE ? OR variation LIKE ?)")
                    params.extend([like] * 11)
        # "Kasparov, Garry" and ChessBase's "Kasparov,Garry" name the same person, so
        # both spellings are searched however the reader typed it.
        def spellings(name):
            name = name.strip()
            variants = {name, name.replace(", ", ","), re.sub(r",\s*", ", ", name)}
            return ["%" + v + "%" for v in variants if v]

        # "%Carlsen%" cannot use an index, so on a ten-million-game base it reads every
        # row — about thirty-five seconds a search. A surname is a prefix, and a prefix
        # is a range an index answers instantly, so the modules that ask for a surname
        # ask for a prefix. `player` keeps its substring meaning for the database's own
        # free-text box, where matching a forename mid-string is the point.
        #
        # The ranges go in as a subquery of ids rather than as an OR of comparisons: a
        # query carrying two ranges leaves SQLite to pick one index, and it reliably
        # picks ECO — which on a whole-alphabet range is every row. Resolving the names
        # first through their own covering indexes, then probing by rowid, is the plan
        # that stays fast when a search also narrows by opening and by year.
        def prefixes(name):
            name = name.strip()
            forms = {name, name[:1].upper() + name[1:], name.replace(", ", ",")}
            return [(f, f + "\uffff") for f in forms if f]

        for columns, value in ((("white", "black"), player_prefix),
                               (("white",), white_prefix), (("black",), black_prefix),
                               (("event",), event_prefix)):
            if not value:
                continue
            reads = []
            for column in columns:
                for low, high in prefixes(value):
                    reads.append("SELECT id FROM games WHERE %s >= ? AND %s < ?" % (column, column))
                    params.extend([low, high])
            where.append("id IN (" + " UNION ".join(reads) + ")")
        if player:
            clause = " OR ".join(["white LIKE ? OR black LIKE ?"] * len(spellings(player)))
            where.append("(" + clause + ")")
            for like in spellings(player):
                params.extend([like, like])
        for column, value in (("white", white), ("black", black)):
            if value:
                where.append("(" + " OR ".join([column + " LIKE ?"] * len(spellings(value))) + ")")
                params.extend(spellings(value))
        if eco:
            where.append("eco LIKE ?")
            params.append(eco.upper() + "%")
        if opening:
            # The names are already gathered in opening_summary — a few hundred rows
            # rather than ten million — so the substring match happens there and the
            # games are found by an indexed equality. Same answer, without the scan.
            # The summary only ever gains names, so it cannot lose a match; a library
            # that has never imported through add_games falls back to the old way.
            if self.connect().execute('SELECT 1 FROM opening_summary LIMIT 1').fetchone():
                where.append('opening IN (SELECT name FROM opening_summary WHERE name LIKE ?)')
            else:
                where.append('opening LIKE ?')
            params.append("%" + opening + "%")
        if result:
            where.append("result = ?")
            params.append(result)
        if min_elo:
            # "either player at least this" is what top_elo already stores, and unlike
            # the two-column OR it is a column an index can range over.
            where.append("top_elo >= ?")
            params.append(int(min_elo))
        if max_elo:
            # A ceiling means nobody above it; an unrated player is not treated as 9999.
            where.append("(COALESCE(white_elo,0) <= ? AND COALESCE(black_elo,0) <= ?)")
            params.extend([int(max_elo), int(max_elo)])
        if outcome == 'draw':
            where.append("result = '1/2-1/2'")
        elif outcome in ('win', 'loss'):
            # Win and loss only mean something from somebody's side of the board.
            won, lost = ('1-0', '0-1') if outcome == 'win' else ('0-1', '1-0')
            if white:
                where.append("result = ?")
                params.append(won)
            elif black:
                where.append("result = ?")
                params.append(lost)
            elif player:
                like = "%" + player.strip() + "%"
                where.append("((white LIKE ? AND result = ?) OR (black LIKE ? AND result = ?))")
                params.extend([like, won, like, lost])
        if year:
            where.append("date LIKE ?")
            params.append(str(year) + "%")
        if event:
            where.append('event LIKE ?')
            params.append('%'+event+'%')
        for column,value in [('annotator',annotator),('site',site),('round',round),('termination',termination),
                             ('source',source),('source_title',source_title),('variation',variation),
                             ('event_type',event_type)]:
            if value:
                where.append(column+' LIKE ?')
                params.append('%'+value+'%')
        # ChessBase tags one side at a time; a reader looking for a club or a title
        # means "either player", which is the only reading that is ever useful.
        for low, high, value in [('white_team','black_team',team),
                                 ('white_title','black_title',title),
                                 ('white_fide_id','black_fide_id',fide_id)]:
            if value:
                where.append('(%s LIKE ? OR %s LIKE ?)' % (low, high))
                params.extend(['%'+str(value)+'%'] * 2)
        for value, operator in [(event_date_from,'>='), (event_date_to,'<=')]:
            if value:
                date = datetime.strptime(value,'%Y-%m-%d').strftime('%Y.%m.%d')
                where.append("COALESCE(NULLIF(event_date,''), date) "+operator+' ?')
                params.append(date)
        if annotated in ('0','1',0,1):
            where.append('has_annotations=?')
            params.append(int(annotated))
        for column,low,high in [('white_elo',white_min_elo,white_max_elo),('black_elo',black_min_elo,black_max_elo)]:
            for value,op in [(low,'>='),(high,'<=')]:
                if value is not None and value!='':
                    where.append(column+' '+op+' ?')
                    params.append(int(value))
        for value,op in [(date_from,'>='),(date_to,'<=')]:
            if value:
                date=datetime.strptime(value,'%Y-%m-%d').strftime('%Y.%m.%d')
                where.append('date '+op+' ?')
                params.append(date)
        if category:
            where.append('collection_id IN (SELECT cf.collection_id FROM collection_folders cf JOIN folders f ON f.id=cf.folder_id WHERE f.category=?)')
            params.append(category)
        if min_length:
            where.append('ply_count >= ?')
            params.append(int(min_length))
        if max_length:
            where.append('ply_count <= ?')
            params.append(int(max_length))
        if tag:
            where.append('id IN (SELECT game_id FROM game_tags WHERE tag=?)')
            params.append(tag)
        for value, operator, extra in ((added_from, '>=', 0), (added_to, '<', 1)):
            if value:
                stamp = (datetime.strptime(value, '%Y-%m-%d') + timedelta(days=extra)).timestamp()
                where.append('added_at '+operator+' ?')
                params.append(int(stamp))
        if eco_to:
            # Big bases subdivide ECO: Lumbras writes B90a, B92d, E04a. An inclusive
            # "eco <= 'B99'" sorts every one of those above the bound and drops the
            # whole final bucket — and "B90 through B90" then matches nothing at all.
            # Reaching past the last suffix keeps a three-letter range meaning what it
            # says, whichever spelling the base uses.
            where.append('eco < ?')
            params.append(eco_to.upper() + '￿')
            if eco:
                index = where.index('eco LIKE ?')
                where[index] = 'eco >= ?'
                # Each clause before ECO may have multiple parameters.
                param_index = sum(clause.count('?') for clause in where[:index])
                params[param_index] = eco.upper()
        if speed:
            wanted = [s for s in str(speed).split(',') if s]
            where.append('speed IN (%s)' % ','.join('?' * len(wanted)))
            params.extend(wanted)
        if material:
            from .study import material_sides
            where.append('id IN (SELECT game_id FROM game_material WHERE signature IN (?,?))')
            params.extend(material_sides(material))
        if position:
            from .chess import Chess
            where.append('id IN (SELECT game_id FROM positions WHERE hash=?)')
            params.append(Chess(position).key())

        clause = (" WHERE " + " AND ".join(where)) if where else ""
        order = self.order_by(sort)
        if count == "none":
            # The list asks for later pages of a search whose size it already knows, and
            # counting a filtered search again costs as much as finding it.
            total = None
        elif known_total is not None and len(where) == scoped_clauses:
            total = known_total
        else:
            total = conn.execute("SELECT COUNT(*) FROM games" + clause, params).fetchone()[0]
        if count == "only":
            return {"total": total, "games": []}
        source, values, page = "games" + clause, list(params), [int(limit), int(offset)]
        if page[1] >= 1000:
            # Everything before a deep page has to be stepped over, and stepping over whole
            # rows costs ten times what stepping over index entries does. So the page's ids
            # are found first, and the kind test is put as a set of ids: that one can be
            # answered without opening the rows either.
            inner = clause.replace("+collection_id NOT IN (", "id NOT IN (SELECT id FROM games WHERE "
                                   "collection_id IN (", 1)
            if inner != clause:
                end = inner.index(")", inner.index("collection_id IN ("))
                inner = inner[:end] + ")" + inner[end:]
            source = "games WHERE id IN (SELECT id FROM games" + inner + " ORDER BY " + order + " LIMIT ? OFFSET ?)"
            values, page = values + page, [-1, 0]
        rows = conn.execute(
            "SELECT id, collection_id, white, black, white_elo, black_elo, result, date, "
            "event, site, round, annotator, termination, has_annotations, eco, opening, ply_count, "
            "source, first_moves, added_at, signature, path, byte_offset, byte_length, "
            "event_date, event_type, white_team, black_team, white_title, black_title, "
            "white_fide_id, black_fide_id, source_title, variation "
            "FROM " + source + " ORDER BY " + order + " LIMIT ? OFFSET ?",
            values + page,
        ).fetchall()
        games = [dict(r) for r in rows]
        memberships = self.collections_for([g["id"] for g in games])
        for game in games:
            game["collections"] = memberships.get(game["id"], [])
        return {"total": total, "games": games}

    REFERENCE_DIR = 'reference'

    def references(self):
        """The reference bases attached to this library, and their PGNs' health.

        A base is attached, not imported: its rows carry a path into a file that lives
        outside any collection folder. So the honest answer includes whether that file
        is still where the rows say it is — a base whose PGN has moved is a collection
        of games that cannot be opened, and the reader should be told which.
        """
        db = self.connect()
        rows = db.execute(
            """SELECT r.collection_id AS id, c.name, r.path, r.complete, r.scanned_bytes
               FROM reference_bases r JOIN collections c ON c.id = r.collection_id
               ORDER BY r.attached_at""").fetchall()
        out = []
        for row in rows:
            full = os.path.join(self.dir, row['path'])
            games = self.owned_count(row['id'])
            size = os.path.getsize(full) if os.path.isfile(full) else 0
            out.append(dict(id=row['id'], name=row['name'], games=games,
                            path=row['path'], missing=not os.path.isfile(full),
                            complete=bool(row['complete']), bytes=size,
                            scanned_bytes=row['scanned_bytes'],
                            scanned_pct=round(100 * row['scanned_bytes'] / size, 1) if size else 0))
        out.sort(key=lambda base: -base['games'])
        return out

    def attachable(self, minimum_bytes=50 * 1024 * 1024):
        """Big PGNs in the library's reference folder that nothing has attached yet.

        This is what lets the app notice a gigabase and offer to use it, instead of
        making somebody find a file picker for something already sitting in place.
        """
        folder = os.path.join(self.dir, self.REFERENCE_DIR)
        if not os.path.isdir(folder):
            return []
        taken = {r[0] for r in self.connect().execute('SELECT path FROM reference_bases')}
        found = []
        for name in sorted(os.listdir(folder)):
            if not name.lower().endswith('.pgn'):
                continue
            full = os.path.join(folder, name)
            relative = os.path.relpath(full, self.dir)
            if relative in taken or os.path.getsize(full) < minimum_bytes:
                continue
            found.append(dict(name=name, path=relative, bytes=os.path.getsize(full)))
        return found

    LARGE_LIBRARY = 200000

    def is_large(self):
        """Is this library big enough that a full scan is felt rather than measured?

        Read from collection_counts, which the triggers keep exact.
        """
        return self.game_count() > self.LARGE_LIBRARY

    def game_count(self):
        """Every game in the library, without counting ten million rows to find out."""
        return self.connect().execute(
            'SELECT COALESCE(SUM(owned), 0) FROM collection_counts').fetchone()[0]

    def owned_count(self, collection_id):
        row = self.connect().execute('SELECT owned FROM collection_counts WHERE collection_id=?',
                                     (collection_id,)).fetchone()
        return row[0] if row else 0

    def _fast_text_clause(self, term, params):
        """One search term, answered from indexes instead of by reading every row.

        Names, events and ECO codes match from the start — the same bargain the Master
        games search makes, and for the same reason. Opening names still match anywhere
        inside, because "Najdorf" sits in the middle of what that opening is called:
        the few hundred distinct names are filtered first and the games looked up by
        the name itself, which is indexed.

        What it gives up against the slow path is mid-string matching on people, events
        and sites — a forename, or a word from the middle of a tournament's name. Those
        have their own fields in the filter dialog, which still search anywhere.
        """
        reads = []
        for column in ('white', 'black', 'event', 'eco'):
            reads.append('SELECT id FROM games WHERE %s >= ? AND %s < ?' % (column, column))
            params.extend([term, term + '\uffff'])
            capital = term[:1].upper() + term[1:]
            if capital != term:
                reads.append('SELECT id FROM games WHERE %s >= ? AND %s < ?' % (column, column))
                params.extend([capital, capital + '\uffff'])
        reads.append('SELECT id FROM games WHERE opening IN '
                     '(SELECT name FROM opening_summary WHERE name LIKE ?)')
        params.append('%' + term + '%')
        return 'id IN (' + ' UNION '.join(reads) + ')'

    OPENING_SUMMARY_SQL = """
        INSERT INTO opening_summary (name, eco_from, eco_to, games)
        SELECT opening,
               MIN(CASE WHEN eco GLOB '[A-E][0-9][0-9]*' THEN substr(eco,1,3) END),
               MAX(CASE WHEN eco GLOB '[A-E][0-9][0-9]*' THEN substr(eco,1,3) END),
               COUNT(*)
        FROM games WHERE opening IS NOT NULL AND opening <> ''
        GROUP BY opening"""

    def merge_openings(self, conn, added):
        """Fold newly imported games into the opening summary.

        A rebuild is a full scan; an import knows exactly which openings it brought and
        how many of each, so it adds those counts rather than recounting the library.
        The ECO span widens to cover whatever arrived.
        """
        tally = {}
        for opening, eco in added:
            if not opening:
                continue
            code = eco[:3] if eco and len(eco) >= 3 and eco[0] in 'ABCDE' else None
            count, low, high = tally.get(opening, (0, code, code))
            tally[opening] = (count + 1,
                              min(x for x in (low, code) if x) if (low or code) else None,
                              max(x for x in (high, code) if x) if (high or code) else None)
        for name, (count, low, high) in tally.items():
            conn.execute("""INSERT INTO opening_summary (name, eco_from, eco_to, games)
                VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET
                    games = games + excluded.games,
                    eco_from = CASE WHEN eco_from IS NULL THEN excluded.eco_from
                                    WHEN excluded.eco_from IS NULL THEN eco_from
                                    ELSE MIN(eco_from, excluded.eco_from) END,
                    eco_to = CASE WHEN eco_to IS NULL THEN excluded.eco_to
                                  WHEN excluded.eco_to IS NULL THEN eco_to
                                  ELSE MAX(eco_to, excluded.eco_to) END""",
                         (name, low, high, count))
        if tally:
            # The summary is being kept up to date, which is what the flag records —
            # so the picker stops asking for a rebuild it does not need.
            conn.execute("INSERT OR REPLACE INTO settings VALUES ('opening_summary_games','1')")

    def rebuild_opening_summary(self):
        """Recount the openings in the library. One full pass, run when games change."""
        with self._write_lock:
            conn = self.connect()
            conn.execute('DELETE FROM opening_summary')
            conn.execute(self.OPENING_SUMMARY_SQL)
            conn.execute("INSERT OR REPLACE INTO settings VALUES ('opening_summary_games','1')")
            conn.commit()
        return conn.execute('SELECT COUNT(*) FROM opening_summary').fetchone()[0]

    def openings(self, term='', limit=40):
        """Opening names for the picker, and whether the summary behind them is current.

        Never rebuilds inline: the caller is a keystroke, and a rebuild is a full scan.
        A stale answer with `stale: True` beside it is worth more than a frozen box.
        """
        conn = self.connect()
        sql = ('SELECT name, eco_from, eco_to, games FROM opening_summary'
               + (' WHERE name LIKE ?' if term else '')
               + ' ORDER BY games DESC, name LIMIT ?')
        params = (['%' + term + '%'] if term else []) + [max(1, min(int(limit), 200))]
        rows = [dict(r) for r in conn.execute(sql, params)]
        built = conn.execute("SELECT value FROM settings WHERE key='opening_summary_games'").fetchone()
        return rows, built is None

    def begin_import(self, label):
        batch = uuid.uuid4().hex
        with self._write_lock, self.connect() as db:
            db.execute('INSERT INTO import_batches(id,created_at,label) VALUES (?,?,?)',
                       (batch, int(time.time()), label))
            self._active_imports.add(batch)
        self._local.batch = batch
        return batch

    def end_import(self, batch):
        with self._write_lock:
            self._active_imports.discard(batch)
        self._local.batch = None

    def import_history(self):
        return [dict(r) for r in self.connect().execute('''SELECT b.*,
            (SELECT COUNT(*) FROM import_members m WHERE m.batch=b.id) AS games
            FROM import_batches b ORDER BY created_at DESC, rowid DESC LIMIT 30''')]

    def undo_import(self, batch):
        with self._write_lock, self.connect() as db:
            if batch in self._active_imports:
                raise ValueError('Wait for this import to finish before undoing it')
            count = db.execute('DELETE FROM games WHERE id IN (SELECT game_id FROM import_members WHERE batch=?)', (batch,)).rowcount
            db.execute('UPDATE import_batches SET undone=1 WHERE id=?', (batch,))
        return {'deleted': count}

    def delete_game(self, game_id):
        """Drops the index entry. The PGN text stays in the file until compacted."""
        with self._write_lock:
            conn = self.connect()
            cur = conn.execute("DELETE FROM games WHERE id = ?", (game_id,))
            conn.commit()
        return cur.rowcount > 0

    def replace_game(self, game_id, pgn_text):
        """Save an edited/annotated game: appended fresh, index re-pointed at it."""
        row = self.connect().execute(
            "SELECT collection_id, path FROM games WHERE id = ?", (game_id,)
        ).fetchone()
        if not row:
            return False
        info = self.connect().execute(
            "SELECT name FROM collections WHERE id = ?", (row["collection_id"],)
        ).fetchone()
        path = self._pgn_path(info["name"])
        rel = os.path.relpath(path, self.dir)
        meta = pgnutil.describe(pgn_text)
        blob = pgn_text.strip() + "\n\n"
        with self._write_lock:
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                offset = handle.tell()
                handle.write(blob)
            conn = self.connect()
            conn.execute(
                """UPDATE games SET path=?, byte_offset=?, byte_length=?, white=?, black=?,
                       white_elo=?, black_elo=?, result=?, date=?, event=?, eco=?, opening=?,
                       ply_count=?, first_moves=? WHERE id=?""",
                (
                    rel, offset, len(blob.encode("utf-8")), meta["white"], meta["black"],
                    meta["white_elo"], meta["black_elo"], meta["result"], meta["date"],
                    meta["event"], meta["eco"], meta["opening"], meta["ply_count"],
                    meta["first_moves"], game_id,
                ),
            )
            self._update_extra_metadata(conn, game_id, pgn_text)
            # source_id identifies where the game came from and is unique across the
            # library; annotating a game must not let it claim another game's identity.
            conn.execute('UPDATE games SET signature=?, fen=?, variant=? WHERE id=?',
                         (self.signature(pgn_text), meta['fen'], meta['variant'], game_id))
            if meta['source_id']:
                taken = conn.execute('SELECT id FROM games WHERE source_id=? AND id<>?',
                                     (meta['source_id'], game_id)).fetchone()
                if not taken:
                    conn.execute('UPDATE games SET source_id=? WHERE id=?', (meta['source_id'], game_id))
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='positions'").fetchone():
                conn.execute('DELETE FROM positions WHERE game_id=?', (game_id,))
                conn.execute('DELETE FROM game_material WHERE game_id=?', (game_id,))
                conn.execute('DELETE FROM material_games WHERE game_id=?', (game_id,))
            conn.commit()
        return True

    # ---------- odds and ends ----------

    def stats(self, full=False):
        """The library's headline numbers.

        `full` adds three whole-table aggregates — commonest players, commonest
        openings, counts by source. Ranking players means grouping white and black
        together, which is two rows per game: seventeen million for a library with a
        reference base attached, and a minute of work for a panel that does not exist.
        The database page asks for the cheap answer; anything that actually wants the
        rankings asks for them.
        """
        conn = self.connect()
        out = {
            "games": self.game_count(),
            "data_dir": self.dir,
        }
        if not full:
            return out
        out["collections"] = self.collections()
        out["by_source"] = {
            r["source"] or "unknown": r["n"]
            for r in conn.execute("SELECT source, COUNT(*) AS n FROM games GROUP BY source").fetchall()
        }
        out["top_players"] = [dict(r) for r in conn.execute(
            """SELECT name, COUNT(*) AS n FROM (
                   SELECT white AS name FROM games UNION ALL SELECT black FROM games
               ) GROUP BY name ORDER BY n DESC LIMIT 10""")]
        out["top_openings"] = [dict(r) for r in conn.execute(
            "SELECT opening, COUNT(*) AS n FROM games WHERE opening <> '' "
            "GROUP BY opening ORDER BY n DESC LIMIT 15")]
        return out

    def setting(self, key, value=None):
        conn = self.connect()
        if value is None:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else None
        with self._write_lock:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()
        return value

    def repertoires(self):
        rows = self.connect().execute(
            "SELECT id, name, color, updated_at FROM repertoires ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def repertoire(self, rep_id):
        row = self.connect().execute("SELECT * FROM repertoires WHERE id = ?", (rep_id,)).fetchone()
        return dict(row) if row else None

    def save_repertoire(self, name, color, data, rep_id=None):
        with self._write_lock:
            conn = self.connect()
            now = int(time.time())
            if rep_id:
                conn.execute(
                    "UPDATE repertoires SET name=?, color=?, data=?, updated_at=? WHERE id=?",
                    (name, color, data, now, rep_id),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO repertoires (name, color, data, updated_at) VALUES (?,?,?,?)",
                    (name, color, data, now),
                )
                rep_id = cur.lastrowid
            conn.commit()
        return rep_id

    def delete_repertoire(self, rep_id):
        with self._write_lock:
            conn = self.connect()
            cur = conn.execute("DELETE FROM repertoires WHERE id = ?", (rep_id,))
            conn.commit()
        return cur.rowcount > 0

    def cache_explorer(self, fen, db_name, body=None, max_age=7 * 24 * 3600):
        conn = self.connect()
        if body is None:
            row = conn.execute(
                "SELECT body, fetched_at FROM explorer_cache WHERE fen = ? AND db = ?", (fen, db_name)
            ).fetchone()
            if row and (time.time() - row["fetched_at"]) < max_age:
                return row["body"]
            return None
        with self._write_lock:
            conn.execute(
                "INSERT INTO explorer_cache (fen, db, body, fetched_at) VALUES (?,?,?,?) "
                "ON CONFLICT(fen) DO UPDATE SET body=excluded.body, db=excluded.db, "
                "fetched_at=excluded.fetched_at",
                (fen, db_name, body, int(time.time())),
            )
            conn.commit()
        return body
