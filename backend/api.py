"""JSON API over the library.

Every handler returns (status, payload). Payloads are dicts (sent as JSON) or a
(bytes, content_type) tuple for raw downloads.
"""

import datetime
import json
import os
import re
import threading
import time
import uuid
import urllib.parse

from . import bulk
from . import lichess
from . import masters
from .autoimport import AutoImport
from .engine import AnnotationJob, Engine, EngineError, LiveAnalysis, default_binary
from .store import Library
from .study import Study
from .studysync import StudySync
from .positions import PositionSearch
from .basefetch import BaseFetch
from .concepts import Concepts
from .plan import Plan
from .stockfish import EngineUpdate, choose
from . import importers
from . import literature
from . import openingtree
from . import openings as opening_names
from . import repertoire as repertoire_pgn
from .backup import Backups
from .books import Books
from .gaps import Gaps
from .masters import Masters
from .known import Known
from .me import Me
from .mine import OwnPuzzles
from .puzzles import Puzzles
from .scouting import Scouting
from .sounds import Sounds
from .sync import AccountSync

EXTRA_FILTERS = ('annotator','site','round','termination','annotated','date_from','date_to','source','category',
                 'white_min_elo','white_max_elo','black_min_elo','black_max_elo','kind',
                 'team','title','fide_id','source_title','variation','event_type',
                 'event_date_from','event_date_to','speed','material')

# Every filter the game list can send, for the routes that act on a whole search.
GAME_FILTERS = {'query', 'collection', 'player', 'player_prefix', 'white_prefix', 'black_prefix',
                'event_prefix', 'white', 'black', 'eco', 'eco_to', 'result', 'opening', 'min_elo',
                'max_elo', 'outcome', 'year', 'sort', 'event', 'min_length', 'max_length', 'tag',
                'added_from', 'added_to', 'position'} | set(EXTRA_FILTERS)

# What POST /api/collections/link may filter on: the game fields a saved search is
# built from, and nothing that would let a request reach outside the library.
COLLECT_FILTERS = ('query', 'collection', 'player', 'player_prefix', 'white_prefix',
                   'black_prefix', 'event_prefix', 'white', 'black', 'eco', 'eco_to', 'result',
                   'outcome', 'opening', 'event', 'year', 'date_from', 'date_to', 'min_elo',
                   'max_elo', 'min_length', 'max_length', 'position', 'tag', 'kind')

# What a collection can hold. The game database lists COLLECTION_KINDS[0] only.
COLLECTION_KINDS = ('games', 'studies', 'openings')


def _epoch_ms(value, end_of_day=False):
    """lichess wants milliseconds; a person picking a date wants a date. Accepts both.

    `end_of_day` makes an inclusive upper bound: "until 2024-06-30" should keep the
    games played on the 30th rather than stopping at midnight that morning.
    """
    if value in (None, ''):
        return None
    text = str(value).strip()
    if text.isdigit() and len(text) > 8:
        return int(text)
    try:
        stamp = datetime.datetime.strptime(text.replace('.', '-')[:10], '%Y-%m-%d')
    except ValueError:
        return None
    if end_of_day:
        stamp += datetime.timedelta(days=1, milliseconds=-1)
    return int(stamp.replace(tzinfo=datetime.timezone.utc).timestamp() * 1000)


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status
        self.message = message


class Api:
    def __init__(self, data_dir):
        self.library = Library(data_dir)
        self.study = Study(self.library)
        self.scouting = Scouting(self.library)
        self.books = Books(self.library)
        self.crawler = lichess.MastersCrawler(self.library)
        engine_path = choose(self.library.dir, default_binary())
        self.engine = Engine(engine_path)
        self.opponent = Engine(engine_path, threads=1, hash_mb=32)
        self.live = LiveAnalysis()
        self.live.engine.path = engine_path
        self.annotation = AnnotationJob(self.engine, self.library)
        # Watches the linked lichess account for new games. Off unless switched on, and
        # started here so it survives the view that turned it on being navigated away from.
        self.autoimport = AutoImport(self.library, self._lichess_token, self.study)
        self.import_lock = threading.Lock()
        self.known = Known(self.library)
        self.puzzles = Puzzles(self.library.dir, self.known)
        self.sounds = Sounds(self.library.dir)
        self.delete_previews = {}
        # A starter collection for an empty library only. Re-creating one the user has
        # deleted would make "delete collection" look broken after every restart.
        if not self.library.connect().execute('SELECT 1 FROM collections LIMIT 1').fetchone():
            self.library.ensure_collection("My games")
        self.import_status = {'running': False, 'label': '', 'done': 0, 'total': 0,
                              'added': 0, 'duplicates': 0, 'skipped': 0, 'error': None, 'batch_id': None}
        self.autoimport.apply()
        self.sync = AccountSync(self.library, self._lichess_token, self.study,
                                self.import_lock)
        self.sync.apply()
        self.me = Me(self.library, self.puzzles, self.sync, lambda: self.library.setting('lichess_username'), self.known)
        self.mine = OwnPuzzles(self.library, self.puzzles, self.me)
        self.masters = Masters(self.library, self.study, self.import_lock)
        self.study_sync = StudySync(self.library, self.study, self._lichess_token, self.import_lock)
        self.study_sync.apply()
        self.gaps = Gaps(self.library, self.me)
        self.positions = PositionSearch(self.library, self.study, self.sync, self.study_sync)
        self.mine.engine.path = engine_path
        self.known.names = self.me.names
        self.concepts = Concepts(self.library, self.me, self.known)
        self.plan = Plan(self.library, self.me, self.puzzles, self.concepts,
                         Engine(engine_path, threads=1, hash_mb=64))
        self.known.rated = self.plan.rated
        self.me.strength = lambda: self.plan.rated() or self.known.level()
        self.me.free_days = self.plan.free_days
        self.engine_update = EngineUpdate(self.library.dir, default_binary(), self._use_engine)
        self.base_fetch = BaseFetch(self.library, self._attach_base)
        self.backups = Backups(self.library, self.puzzles, self.import_lock)

    # ---------- dispatch ----------

    def handle(self, method, path, query, body):
        parts = [p for p in path.strip("/").split("/") if p]     # ['api', ...]
        if not parts or parts[0] != "api":
            raise ApiError("not an api route", 404)
        rest = parts[1:]
        if not rest:
            raise ApiError("no endpoint given", 404)

        head = rest[0]
        handler = getattr(self, "_route_" + head, None)
        if handler is None:
            raise ApiError("unknown endpoint: " + head, 404)
        try:
            is_import = method == 'POST' and ((head == 'import' and rest[1:] != ['undo'])
                                             or (head == 'games' and len(rest) == 1)
                                             or (head == 'lichess' and rest[1:] == ['studies']))
            if is_import:
                label = (body or {}).get('collection') or 'Import'
                batch = self.library.begin_import(label)
                # Imports run inside the request, so the only way a view that has been
                # navigated away from can still report one is to publish progress here.
                before = self.import_status
                status_of = self.import_status = {
                    'running': True, 'started': time.time(), 'label': label, 'done': 0, 'total': 0,
                    'added': 0, 'duplicates': 0, 'skipped': 0, 'error': None, 'batch_id': batch}
                whole_account = (bool((body or {}).get('all')) or rest[1:] == ['reference']
                                 or str((body or {}).get('max', '')) in ('0', 'all'))
                streaming = (head == 'import' and (rest[1:] != ['lichess'] or whole_account)) or head == 'lichess'
                self.library.on_progress = self._counter(status_of, streaming)
                try:
                    status, payload = handler(method, rest[1:], query, body)
                    payload['batch_id'] = batch
                    for key in ('added', 'duplicates', 'skipped'):
                        status_of[key] = payload.get(key, 0)
                    return status, payload
                except (ApiError, ValueError, KeyError, OSError) as err:
                    status_of['error'] = getattr(err, 'message', str(err))
                    if before['running']:                   # refused because that one is still going
                        self.import_status = before
                    raise
                finally:
                    self.library.on_progress = None
                    status_of['running'] = False
                    self.library.end_import(batch)
            return handler(method, rest[1:], query, body)
        except (ValueError, KeyError) as err:
            raise ApiError(str(err)) from err

    def _route_scouting(self, method, rest, query, body):
        if method == 'GET' and rest == ['human']:
            return 200, self.scouting.human_moves(query)
        if method == 'GET' and not rest:
            return 200, self.scouting.report(query)
        if rest == ['drills']:
            if method == 'GET':
                return 200, {'drills': self.scouting.drills(query.get('player', ''))}
            if method == 'POST':
                try:
                    return 200, self.scouting.create_drill(body or {}, self.engine)
                except EngineError as err:
                    raise ApiError(str(err), 503) from err
        if method == 'POST' and len(rest) == 2 and rest[0] == 'review':
            return 200, self.scouting.review(rest[1], body or {})
        raise ApiError('unsupported scouting request', 405)

    def _route_openings(self, method, rest, query, body):
        """Opening names actually present in the library, with the ECO span each covers.

        There is no bundled ECO table and inventing one would be worse than useless, so
        the suggestions and the ranges behind them come from the games already imported.
        """
        if method == 'POST' and rest == ['classify']:
            return 200, self.library.name_openings((body or {}).get('collection'))
        if method == 'POST' and rest == ['name']:
            body = body or {}
            moves = [san for san in (body.get('moves') or []) if isinstance(san, str)]
            return 200, {'names': opening_names.progression(moves, body.get('fen') or None)}
        if method != 'GET':
            raise ApiError('unsupported openings request', 405)
        term = (query.get('q') or '').strip()
        rows, never_built = self.library.openings(term)
        if never_built:
            # First ask on a library that predates the summary. Building it is a full
            # scan, so it happens behind the request rather than inside it: this answer
            # is empty, the next one is not.
            self._start_opening_summary()
        return 200, {'openings': rows, 'building': never_built}

    OPENING_SUMMARY_INLINE = 50000

    def _start_opening_summary(self):
        """Recount openings: inline for an ordinary library, behind the request for a big one.

        The scan is proportional to the library. For the few thousand games most people
        have it is milliseconds and belongs in the request, where it cannot outlive what
        it is reading. Only a library big enough for that to be felt gets a thread.
        """
        big = self.library.connect().execute(
            'SELECT 1 FROM games LIMIT 1 OFFSET ?', (self.OPENING_SUMMARY_INLINE,)).fetchone()
        if not big:
            try:
                self.library.rebuild_opening_summary()
            except Exception:             # a summary is a convenience, never a crash
                pass
            return
        if getattr(self, '_opening_summary_thread', None) and self._opening_summary_thread.is_alive():
            return
        self._opening_summary_thread = threading.Thread(
            target=self._rebuild_opening_summary, daemon=True)
        self._opening_summary_thread.start()

    def _rebuild_opening_summary(self):
        try:
            self.library.rebuild_opening_summary()
        except Exception:                 # a summary is a convenience; never a crash
            pass
        finally:
            self.library.close()

    @staticmethod
    def _counter(status, streaming):
        """Adds up the library's batch-by-batch counts into one import's running count."""
        seen = {'offset': 0, 'last': 0}

        def report(done, total):
            if done < seen['last']:
                seen['offset'] += seen['last']
            seen['last'] = done
            status['done'] = seen['offset'] + done
            status['total'] = 0 if streaming else total
        return report

    def _route_study(self, method, rest, query, body):
        action = rest[0] if rest else 'position'
        body = body or {}

        if action == 'position' and method == 'GET':
            return 200, self.study.position(query['fen'])
        if action == 'index':
            if method == 'GET':
                return 200, self.study.state.copy()
            if method == 'POST':
                return 200, self.study.index(body['collection'])
        if action == 'pins' and method == 'POST':
            return 200, self.study.pin(body)
        if action == 'pins' and method == 'DELETE' and len(rest) == 2:
            with self.library.connect() as db:
                db.execute('DELETE FROM pins WHERE id=?', (int(rest[1]),))
            return 200, {'deleted': True}
        if action == 'folders':
            if method == 'PUT' and len(rest) == 2:
                return 200, self.study.categorize_folder(rest[1], body['category'])
            if method == 'GET':
                return 200, self.study.folders()
            if method == 'POST':
                return 200, self.study.create_folder(body)
            if method == 'DELETE' and len(rest) == 2:
                return 200, self.study.delete_folder(rest[1])
        if action == 'assign' and method == 'POST':
            return 200, self.study.assign(body)
        if action == 'tags' and method == 'GET':
            return 200, {'tags': [r[0] for r in self.library.connect().execute(
                'SELECT tag FROM game_tags WHERE game_id=?', (int(query['game_id']),))]}
        if action == 'tags' and method == 'PUT':
            with self.library._write_lock, self.library.connect() as db:
                db.execute('DELETE FROM game_tags WHERE game_id=?', (int(body['game_id']),))
                db.executemany('INSERT OR IGNORE INTO game_tags VALUES(?,?)',
                    [(int(body['game_id']), str(t).strip()) for t in body.get('tags', []) if str(t).strip()])
            return 200, {'saved': True}
        raise ApiError('unsupported study request', 405)

    # ---------- routes ----------

    def _route_health(self, method, rest, query, body):
        return 200, {
            "ok": True,
            "data_dir": self.library.dir,
            "games": self.library.game_count(),
            "time": int(time.time()),
        }

    def _route_stats(self, method, rest, query, body):
        return 200, self.library.stats(full=query.get('full') in ('1', 'true'))

    def _route_books(self, method, rest, query, body):
        if method=='GET' and not rest:
            return 200, {'books':self.books.list()}
        if method=='POST' and not rest:
            return 200,self.books.add(body or {})
        if method=='PUT' and len(rest)==1:
            return 200,self.books.update(rest[0],body or {})
        if method=='DELETE' and len(rest)==1:
            return 200,self.books.remove(rest[0])
        if len(rest)>=2 and rest[1]=='notes':
            if method=='GET' and len(rest)==2:
                return 200,{'notes':self.books.notes(rest[0])}
            if method=='POST' and len(rest)==2:
                return 200,{'notes':self.books.add_note(rest[0],body or {})}
            if method=='DELETE' and len(rest)==3:
                return 200,{'notes':self.books.remove_note(rest[0],rest[2])}
        raise ApiError('Unsupported books request',405)

    def _route_tree(self, method, rest, query, body):
        """One player's openings: what was played, and how it went for them.

        The player may be the reader or anyone else in the library — a collection of
        Fischer's games is exactly what this is for. The same filters drive all three
        views, so the weakest-line list and the position report are always talking
        about the same set of games.
        """
        from .chess import Chess
        if method != "GET":
            raise ApiError("Use GET", 405)
        action = rest[0] if rest else "position"

        if action == "players":
            return 200, {"players": openingtree.players(
                self.library, query.get("collection"), int(query.get("limit", 40)))}

        filters = openingtree.Filters(
            player=query.get("player"), color=query.get("color"),
            collection=query.get("collection"), speed=query.get("speed"),
            since=query.get("since"), until=query.get("until"),
            min_opponent_elo=query.get("min_opponent_elo") or None,
            max_opponent_elo=query.get("max_opponent_elo") or None,
            rated=query.get("rated") if query.get("rated") not in (None, "") else None,
            kind=query.get("kind") or None,
            names=self.me.names() if query.get("me") else None,
        )
        if query.get("me") and not filters.names:
            raise ApiError("Tell Caissa which player you are first")

        if action == "weakest":
            return 200, {
                "player": filters.player or None,
                "weakest": openingtree.weakest(
                    self.library, filters,
                    min_games=max(1, int(query.get("min_games", openingtree.DEFAULT_MIN_GAMES))),
                    limit=max(1, min(int(query.get("limit", 15)), 50)),
                    max_ply=max(2, min(int(query.get("max_ply", openingtree.MAX_SCAN_PLY)), 80)),
                ),
            }

        if action == "position":
            fen = Chess(query.get("fen") or Chess().fen()).fen()
            report = openingtree.position(self.library, fen, filters)
            report["indexed_games"] = self.library.indexed_total()
            return 200, report

        raise ApiError("unsupported tree request", 404)

    def _route_book(self, method, rest, query, body):
        from .chess import Chess
        if method!='GET':
            raise ApiError('Use GET',405)
        fen=query.get('fen') or Chess().fen()
        source=query.get('source','local')
        if source=='bundled':
            from .openingbook import lookup
            return 200,lookup(fen)
        if source not in ('local','masters','lichess'):
            raise ApiError('Choose local, masters or lichess')
        if source!='local':
            options={key:query[key] for key in ('since','until','ratings','speeds') if query.get(key)}
            _,data=self._route_explorer('GET',[],dict(options,db=source,fen=fen,moves='50',top='15'),None)
            return 200,{'fen':fen,'source':source,'cached':data.get('_cached',False),
                'stale':data.get('_stale',False),'opening':data.get('opening'),
                'total':sum(data.get(k,0) for k in ('white','draws','black')),
                'moves':[dict(san=m['san'],games=sum(m.get(k,0) for k in ('white','draws','black')),
                    white=m.get('white',0),draws=m.get('draws',0),black=m.get('black',0),
                    average_elo=m.get('averageRating')) for m in data.get('moves',[])],
                'games':[],'reference_games':data.get('topGames',[])}
        clause='p.hash=?'
        params=[Chess(fen).key()]
        if query.get('collection'):
            clause+=' AND g.collection_id=?'
            params.append(int(query['collection']))
        db=self.library.connect()
        rows=[dict(r) for r in db.execute('''SELECT next_san AS san, COUNT(*) AS games,
            SUM(result='1-0') AS white, SUM(result='0-1') AS black,
            SUM(result='1/2-1/2') AS draws, SUM(result='*') AS unfinished,
            ROUND(AVG(elo)) AS average_elo FROM (
              SELECT DISTINCT p.game_id,p.next_san,g.result,
                (g.white_elo+g.black_elo)/2.0 AS elo
              FROM positions p JOIN games g ON g.id=p.game_id WHERE '''+clause+'''
              AND p.next_san IS NOT NULL) GROUP BY next_san ORDER BY games DESC,san''',params)]
        games=[dict(r) for r in db.execute('''SELECT DISTINCT g.id,g.white,g.black,g.date,g.event,g.result
            FROM positions p JOIN games g ON g.id=p.game_id WHERE '''+clause+' ORDER BY g.date DESC LIMIT 20',params)]
        return 200,{'fen':fen,'moves':rows,'games':games}

    def _route_network(self, method, rest, query, body):
        import urllib.request
        try:
            req=urllib.request.Request('https://www.pgnmentor.com/files.html',method='HEAD',headers={'User-Agent':'Caissa/1.0'})
            with urllib.request.urlopen(req,timeout=4) as response:
                reachable=response.status<400
        except Exception:
            reachable=False
        return 200,{'reachable':reachable,'service':'PGN Mentor','checked_at':int(time.time())}

    def _route_collections(self, method, rest, query, body):
        if method == "GET" and not rest:
            return 200, {"collections": self.library.collections()}
        if method == "POST" and not rest:
            name = (body or {}).get("name", "").strip()
            if not name:
                raise ApiError("a collection needs a name")
            return 200, {"collection": self.library.ensure_collection(name, (body or {}).get("kind", "games"))}
        if method == "POST" and rest == ["link"]:
            body = body or {}
            name = str(body.get("name", "")).strip()
            if not name:
                raise ApiError("a collection needs a name")
            kind = body.get("kind") or "games"
            if kind not in COLLECTION_KINDS:
                raise ApiError("unknown collection kind: " + str(kind))
            filters = {key: value for key, value in (body.get("filters") or {}).items()
                       if key in COLLECT_FILTERS and value not in (None, "")}
            if not filters:
                raise ApiError("Narrow the search before collecting it: an empty filter is the whole library.")
            try:
                return 200, self.library.collect_into(name, filters, kind)
            except ValueError as err:      # a malformed date or ELO never reaches SQL
                raise ApiError(str(err))
        if method == "PUT" and len(rest) == 1:
            info = self.library.collection(rest[0])
            if not info:
                raise ApiError("no such collection", 404)
            try:
                renamed = self.library.rename_collection(info["id"], (body or {}).get("name", ""))
            except ValueError as err:
                raise ApiError(str(err))
            folder = self.library.connect().execute(
                'SELECT folder_id FROM collection_folders WHERE collection_id=?', (info['id'],)).fetchone()
            if folder:
                self.study.write_manifest(folder['folder_id'])
            return 200, {"collection": renamed}
        if rest and rest[-1] == "pgn" and method == "GET":
            info = self.library.collection(rest[0])
            if not info:
                raise ApiError("no such collection", 404)
            found = self.library.search(collection=info["name"], limit=100000)
            chunks = [self.library.game_pgn(g["id"]) for g in found["games"]]
            text = "\n\n".join(c for c in chunks if c) + "\n"
            return 200, (text.encode("utf-8"), "application/x-chess-pgn")
        if method == "DELETE" and rest:
            info = self.library.collection(rest[0])
            folder = self.library.connect().execute(
                'SELECT folder_id FROM collection_folders WHERE collection_id=?', (info['id'],)).fetchone() if info else None
            removed = self.library.delete_collection(rest[0], remove_files=query.get("files") == "1")
            if removed and folder:
                self.study.write_manifest(folder['folder_id'])
            if not removed:
                raise ApiError("no such collection", 404)
            return 200, {"deleted": True}
        raise ApiError("unsupported collections request", 405)

    def _route_sync(self, method, rest, query, body):
        """Saved lichess and chess.com accounts, and fetching what is new on them."""
        body = body or {}
        if method == 'GET' and not rest:
            return 200, self.sync.status()
        if method == 'POST' and not rest:
            if body.get('service') == 'chesscom' and body.get('check'):
                body = {**body, 'user': importers.chesscom_player(body.get('user'))}
            return 200, self.sync.add(body)
        if method == 'PUT' and rest == ['options']:
            return 200, self.sync.set_options(body)
        if method == 'POST' and rest == ['now']:
            return 200, self.sync.sync(body.get('id'))
        if method == 'DELETE' and len(rest) == 1:
            return 200, self.sync.remove(rest[0])
        raise ApiError('unsupported sync request', 405)

    def _route_puzzles(self, method, rest, query, body):
        body = body or {}
        action = rest[0] if rest else ''
        if method == 'GET' and not action:
            return 200, self.puzzles.status()
        if method == 'GET' and action == 'download':
            return 200, dict(self.puzzles.state)
        if method == 'GET' and action == 'next':
            return 200, {'puzzle': self.puzzles.next(query.get('theme'), int(query.get('offset') or 0),
                                                     query.get('exclude'))}
        if method == 'GET' and action == 'retry':
            return 200, {'puzzle': self.puzzles.retry()}
        if method == 'POST' and action == 'download':
            return 200, self.puzzles.download(body.get('size', 'starter'))
        if method == 'POST' and action == 'stop':
            self.puzzles.stop()
            return 200, {'stopping': True}
        if method == 'GET' and action == 'rush':
            return 200, self.puzzles.rush()
        if method == 'POST' and action == 'rush':
            tried = max(0, int(body.get('tried') or 0))
            if tried:
                self.me.did('puzzles', min(100, tried))
            return 200, self.puzzles.finish_rush(str(body.get('mode')), int(body.get('score') or 0),
                                                 body.get('best_rating'))
        if action == 'mine':
            what = rest[1] if len(rest) > 1 else ''
            if method == 'GET' and not what:
                return 200, self.mine.status()
            if method == 'GET' and what == 'next':
                return 200, {'puzzle': self.puzzles.next_mine(query.get('exclude'))}
            if method == 'POST' and what == 'scan':
                return 200, self.mine.start(body.get('games') or 30)
            if method == 'POST' and what == 'stop':
                self.mine.stop_flag.set()
                return 200, {'stopping': True}
            if method == 'POST' and what == 'result':
                self.me.did('puzzles')
                self.me.did('mistakes')
                return 200, self.puzzles.record_mine(str(body['id']), bool(body.get('won')))
            if method == 'DELETE' and what:
                return 200, self.puzzles.remove_mine(what)
        if method == 'POST' and action == 'result':
            self.me.did('puzzles')
            return 200, self.puzzles.record(str(body['id']), bool(body.get('won')), body.get('theme'),
                                            body.get('rated', True))
        raise ApiError('unsupported puzzles request', 405)

    def _use_engine(self, path):
        """Move every engine over to a new build. Each starts again the next time it is asked."""
        for engine in (self.engine, self.opponent, self.live.engine, self.mine.engine, self.plan.engine):
            engine.path = path
            # One that is thinking keeps its process, and picks the new one up when it next starts.
            if engine.lock.acquire(blocking=False):
                try:
                    if engine is not self.live.engine or not self.live.state['running']:
                        engine.stop()
                finally:
                    engine.lock.release()

    def _attach_base(self, path, collection):
        """Attach a fetched database, behind any import that is already running."""
        while True:
            try:
                return self.handle('POST', 'api/import/reference', {}, {'path': path, 'collection': collection})[1]['added']
            except ApiError as err:
                if err.status != 409:
                    raise
                time.sleep(1)

    def _route_setup(self, method, rest, query, body):
        """What Caissa needs before it is at its best, and getting each piece of it."""
        body, action = body or {}, rest[0] if rest else ''
        try:
            if method == 'GET' and not action:
                puzzles, positions = self.puzzles.status(), self.positions.status()
                return 200, {
                    'engine': self.engine_update.status(), 'base': self.base_fetch.status(),
                    'puzzles': {'puzzles': puzzles['puzzles'], 'download': puzzles['download']},
                    'positions': {k: positions[k] for k in ('games', 'missing', 'state')},
                    'account': self._account_status(), 'names': self.me.names(), 'plan': self.plan.options()['on']}
            if action == 'engine':
                if method == 'POST' and rest[1:] == ['check']:
                    return 200, self.engine_update.check()
                if method == 'POST' and len(rest) == 1:
                    return 200, self.engine_update.start()
                if method == 'GET':
                    return 200, self.engine_update.status()
            if action == 'base' and len(rest) == 1:
                return 200, self.base_fetch.start(body.get('path')) if method == 'POST' else self.base_fetch.status(True)
        except ConnectionError as err:
            raise ApiError(str(err), 503) from err
        raise ApiError('unsupported request', 405)

    def _route_plan(self, method, rest, query, body):
        """The training plan: where points go, over-the-board ratings, and the session under way."""
        body, action = body or {}, rest[0] if rest else ''
        if not action and method == 'GET':
            return 200, self.plan.status()
        if not action and method == 'PUT':
            return 200, self.plan.set_options(body)
        if action == 'read' and method == 'POST':
            return 200, dict(self.plan.read())
        if action == 'read' and method == 'GET':
            return 200, dict(self.plan.state)
        if action == 'rating' and method == 'POST':
            return 200, self.plan.add_rating(body.get('rating') or 0, body.get('kind'), body.get('day'))
        if action == 'rating' and method == 'DELETE':
            return 200, self.plan.remove_rating(query.get('day'), query.get('kind'))
        if action == 'schedule':
            if method == 'PUT':
                return 200, self.plan.set_schedule(body.get('slots'))
            return 200, self.plan.change(body) if method == 'POST' else self.plan.week_plan(query.get('back'))
        if action == 'session':
            if method == 'POST':
                return 200, {'session': self.plan.next() if rest[1:] == ['next'] else self.plan.start(body.get('minutes'), body.get('key'))}
            if method == 'DELETE':
                self.plan.cancel()
            return 200, {'session': self.plan.session(), 'on': self.plan.options()['on'],
                         'minutes': self.plan.options()['minutes'], 'week': self.plan.week_plan()}
        raise ApiError('unsupported request', 405)

    def _route_concepts(self, method, rest, query, body):
        """Packs of positions from the reader's own studies, grouped by idea."""
        body = body or {}
        if method == 'GET' and not rest:
            return 200, self.concepts.status()
        if method == 'GET' and rest == ['item']:
            return 200, self.concepts.item(query.get('id') or '')
        if method == 'POST' and rest == ['result']:
            return 200, self.concepts.record(body['id'], body.get('won'))
        if method == 'POST' and rest == ['make']:
            return 200, self.concepts.make(body['collection'])
        if method == 'DELETE' and len(rest) == 1:
            return 200, self.concepts.remove(rest[0])
        raise ApiError('unsupported request', 405)

    def _route_positions(self, method, rest, query, body):
        """What can be found by position, reading the rest, and doing that by itself."""
        body = body or {}
        if method == 'GET' and not rest:
            return 200, self.positions.status()
        if method == 'PUT' and not rest:
            return 200, self.positions.set_automatic(body)
        if method == 'POST' and rest == ['new']:
            return 200, self.positions.catch_up()
        if method == 'POST' and not rest:
            return 200, self.positions.read(body.get('collection'))
        raise ApiError('unsupported request', 405)

    def _account_status(self):
        """The linked account and how current it is, answered from here without asking lichess."""
        name = self.library.setting('lichess_username') or None
        linked, sync, studies = bool(self._lichess_token()), self.sync.status(), self.study_sync.status()
        accounts = sync['accounts']
        saved = next((a for a in accounts if a['service'] == 'lichess' and name and a['user'].lower() == name.lower()),
                     None if linked else next(iter(accounts), None))
        rows = [{'service': a['service'], 'user': a['user'], 'saved': a} for a in accounts]
        if linked and name and not saved:
            rows.insert(0, {'service': 'lichess', 'user': name, 'saved': None})
        rows.sort(key=lambda r: not (linked and r['service'] == 'lichess' and r['user'].lower() == (name or '').lower()))
        return {'accounts': rows, 'linked': linked, 'user': (name if linked else None) or (saved or {}).get('user'), 'saved': saved,
                'syncing': sync['syncing'], 'waiting': sync['waiting'], 'progress': sync['progress'],
                'indexing': self.study.state['running'],
                'automatic': sync['options']['automatic'], 'minutes': sync['options']['minutes'],
                'studies': {k: studies.get(k) for k in ('running', 'waiting', 'done', 'total', 'error', 'automatic',
                                                        'last_synced')} | {'held': len(studies['studies'])}}

    def _route_me(self, method, rest, query, body):
        """The reader's own names, goals, streak, path and charts."""
        body, action = body or {}, rest[0] if rest else ''
        if method == 'GET' and not action:
            return 200, self.me.overview()
        if method == 'GET' and action == 'account':
            return 200, self._account_status()
        if method == 'GET' and action == 'identity':
            return 200, self.me.identity()
        if action == 'index':
            # Which of the reader's own games the opening tree cannot see yet, by collection.
            waiting = self.me.unindexed()
            if method == 'POST' and waiting['collections']:
                self.study.index(waiting['collections'][0]['id'])
            return 200, waiting
        if action == 'known':
            return 200, self.known.change(body) if method == 'PUT' else self.known.status()
        if method == 'PUT' and action == 'names':
            return 200, self.me.set_names(body.get('names'))
        if method == 'PUT' and action == 'goals':
            return 200, self.me.set_goals(body)
        if method == 'POST' and action == 'did':
            self.me.did(str(body.get('kind')), body.get('count') or 1)
            return 200, {'done': True}
        if method == 'GET' and action == 'progress':
            months = query.get('months')
            return 200, self.me.progress(query.get('speed'), int(months) if months else None)
        if method == 'GET' and action == 'week':
            back = query.get('back')
            return 200, self.me.week(int(back) if back else None)
        if action == 'gaps':
            if method == 'POST' and body.get('restore'):
                self.gaps.restore()
            elif method == 'POST' and body.get('ignore'):
                self.gaps.ignore(body['ignore'])
            return 200, self.gaps.find(max(1, min(200, int(query.get('limit') or 60))))
        if action == 'endgames':
            if method == 'GET':
                return 200, {'results': self.me.endgames()}
            if method == 'POST':
                return 200, self.me.endgame(body['id'], body.get('won'), body.get('moves'))
        raise ApiError('unsupported request', 405)

    def _route_backup(self, method, rest, query, body):
        """Backups of the library. The files themselves are streamed by the server."""
        if method == 'POST' and not rest:
            return 200, self.backups.start()
        if method == 'DELETE' and rest == ['restore']:
            self.backups.cancel()
        elif method == 'DELETE' and len(rest) == 1:
            self.backups.remove(rest[0])
        elif method == 'POST' and rest == ['restore']:
            self.backups.stage(self.backups.path((body or {}).get('name')))
        elif method != 'GET' or rest:
            raise ApiError('unsupported request', 405)
        return 200, self.backups.status()

    def _route_suggest(self, method, rest, query, body):
        """What a field could mean, as it is typed. Best guesses first."""
        if method != 'GET':
            raise ApiError('Use GET', 405)
        kind, term = query.get('kind') or '', (query.get('q') or '').strip()
        limit = max(1, min(30, int(query.get('limit') or 12)))
        try:
            return 200, {'options': self._suggestions(kind, term, limit, query.get('collection'))}
        except ConnectionError as err:
            raise ApiError(str(err), 503) from err

    SUGGEST_COLUMNS = {'event': ('event',), 'site': ('site',), 'annotator': ('annotator',),
                       'team': ('white_team', 'black_team'), 'source_title': ('source_title',),
                       'variation': ('variation',)}

    def _suggestions(self, kind, term, limit, collection=None):
        db, large = self.library.connect(), self.library.is_large()
        count = lambda n, what='game': '%s %s%s' % (format(n, ','), what, '' if n == 1 else 's')
        if kind == 'master':
            return [{'value': p['name'], 'label': count(p['games'])} for p in self.masters.suggest(term, limit)]
        if kind == 'opening':
            return [{'value': o['name'], 'label': o['eco']} for o in masters.suggest_openings(term, limit)]
        if kind == 'collection':
            rows = db.execute("SELECT c.name, COALESCE(n.owned,0)+COALESCE(n.linked,0) FROM collections c "
                              "LEFT JOIN collection_counts n ON n.collection_id=c.id WHERE c.name LIKE ? "
                              "ORDER BY 2 DESC, 1 LIMIT ?", ('%' + term + '%', limit))
            return [{'value': r[0], 'label': count(r[1])} for r in rows]
        if kind == 'tag':
            rows = db.execute("SELECT tag, COUNT(*) FROM game_tags WHERE tag LIKE ? GROUP BY tag ORDER BY 2 DESC LIMIT ?",
                              ('%' + term + '%', limit))
            return [{'value': r[0], 'label': count(r[1])} for r in rows]
        if kind == 'player' and collection:
            rows = db.execute("SELECT name, games FROM player_counts WHERE collection_id=? AND games>0 AND name<>'?' "
                              "AND name LIKE ? ORDER BY games DESC LIMIT ?",
                              (int(collection), '%' + '%'.join(term.split()) + '%', limit))
            return [{'value': r[0], 'label': count(r[1])} for r in rows]
        if not term:
            if kind == 'player':
                names = self.me.names()
                rows = db.execute("SELECT name, games FROM player_totals WHERE games>0 AND name<>'?' "
                                  "ORDER BY games DESC LIMIT ?", (limit,)).fetchall()
                rows.sort(key=lambda r: r[0] not in names)
                return [{'value': r[0], 'label': count(r[1])} for r in rows]
            return []
        # A prefix is a range an index answers. Matching inside a name reads every one, which
        # is instant for an ordinary library and not for a ten-million-game base.
        probes = dict.fromkeys((term, term[:1].upper() + term[1:], term.title()))
        if kind == 'player':
            found = {}
            for probe in probes:
                for row in db.execute("SELECT name, games FROM player_totals WHERE name>=? AND name<? AND games>0 "
                                      "LIMIT 3000", (probe, probe + '\uffff')):
                    found[row[0]] = row[1]
            if len(found) < limit and not large:
                for row in db.execute("SELECT name, games FROM player_totals WHERE name LIKE ? AND games>0 LIMIT 500",
                                      ('%' + '%'.join(term.split()) + '%',)):
                    found.setdefault(row[0], row[1])
            return [{'value': n, 'label': count(g)} for n, g in sorted(found.items(), key=lambda i: -i[1])[:limit]]
        columns = self.SUGGEST_COLUMNS.get(kind)
        if not columns:
            raise ApiError('Unknown suggestion')
        found = {}
        for column in columns:
            if large:
                if column != 'event':
                    continue                                # the only one of these with an index
                for probe in probes:
                    for row in db.execute("SELECT DISTINCT event FROM games WHERE event>=? AND event<? LIMIT ?",
                                          (probe, probe + '\uffff', limit)):
                        found.setdefault(row[0], None)
            else:
                for row in db.execute("SELECT %s, COUNT(*) FROM games WHERE %s LIKE ? GROUP BY 1 ORDER BY 2 DESC LIMIT ?"
                                      % (column, column), ('%' + term + '%', limit)):
                    found[row[0]] = found.get(row[0], 0) + row[1]
        ranked = sorted(found.items(), key=lambda i: -(i[1] or 0))[:limit]
        return [{'value': n, 'label': count(g) if g else ''} for n, g in ranked]

    def _route_find(self, method, rest, query, body):
        """One box for everything: people, openings, collections, books and games."""
        term = (query.get('q') or '').strip()
        if method != 'GET' or not term:
            return 200, {'players': [], 'openings': [], 'collections': [], 'games': [], 'books': [], 'masters': []}
        db = self.library.connect()
        collections = db.execute("SELECT id, name, kind FROM collections WHERE name LIKE ? ORDER BY length(name) LIMIT 6",
                                 ('%' + term + '%',))
        # Reading inside every name takes seconds on a reference base, so there it is a prefix.
        how = {'player_prefix': term[:1].upper() + term[1:]} if self.library.is_large() else {'query': term}
        found = self.library.search(kind='games', limit=6, count='none', **how)
        out = {'players': self._suggestions('player', term, 5), 'openings': masters.suggest_openings(term, 5),
               'collections': [dict(r) for r in collections],
               'games': [{k: g[k] for k in ('id', 'white', 'black', 'date', 'event', 'result')} for g in found['games']],
               'books': [b for b in self.books.list() if term.lower() in (b['title'] + ' ' + b['author']).lower()][:4]}
        # Offered from the list already on this computer: a search box should not wait on a website.
        out['masters'] = self.masters.suggest(term, 3) if self.library.setting(masters.CATALOG_KEY) else []
        return 200, out

    def _filtered(self, filters):
        """The interface's own filter names, checked and spelled the way search() wants."""
        filters = {k: v for k, v in dict(filters or {}).items() if k not in ('limit', 'offset', 'count')}
        if 'q' in filters:
            filters['query'] = filters.pop('q')
        if set(filters) - GAME_FILTERS:
            raise ApiError('Unknown filter')
        return filters

    def _bulk_games(self, body):
        """One action on the games ticked in the list, or on everything the filters match."""
        action = body.get('action')
        if body.get('filters') is not None:
            ids = [g['id'] for g in self.library.search(**self._filtered(body['filters']), limit=-1)['games']]
        else:
            ids = [int(i) for i in body.get('ids') or []]
        # Ticking everything and then unticking a few is still one selection.
        spared = {int(i) for i in body.get('except') or []}
        ids = [i for i in ids if i not in spared]
        if not ids:
            raise ApiError('Select some games first')
        kind = body.get('kind') or 'games'
        if kind not in COLLECTION_KINDS:
            raise ApiError('unknown collection kind: ' + str(kind))
        if action in ('link', 'move') and not str(body.get('collection') or '').strip():
            raise ApiError('Name the collection')
        if action in ('tag', 'untag'):
            return bulk.tag(self.library, ids, body.get('tags') or [], remove=action == 'untag')
        if action == 'link':
            return bulk.link(self.library, ids, body['collection'], kind)
        if action == 'move':
            return bulk.move(self.library, ids, body['collection'], kind)
        if action == 'export':
            return bulk.export(self.library, ids)
        if action == 'delete':
            # "Everything that matches" is confirmed against a count; if the library has
            # changed underneath it, the reader agreed to something else.
            if body.get('expected') is not None and int(body['expected']) != len(ids):
                raise ApiError('The matching games have changed; check the selection again', 409)
            return bulk.delete(self.library, ids)
        raise ApiError('Unknown action')

    def _route_games(self, method, rest, query, body):
        if rest == ['bulk'] and method == 'POST':
            return 200, self._bulk_games(body or {})
        if rest == ['duplicates'] and method == 'GET':
            return 200, bulk.duplicates(self.library, query.get('collection'))
        if rest == ['delete-preview'] and method == 'POST':
            filters = self._filtered((body or {}).get('filters'))
            found = self.library.search(**filters, limit=-1)
            token = uuid.uuid4().hex
            now = time.time()
            self.delete_previews = {k:v for k,v in self.delete_previews.items() if now-v[0]<600}
            # Bind confirmation to row identity as well as id (SQLite may reuse ids).
            ids = [(g['id'],g['signature'],g['path'],g['byte_offset'],g['byte_length']) for g in found['games']]
            self.delete_previews[token] = (now, ids)
            return 200, {'token': token, 'total': found['total'], 'sample': found['games'][:10]}
        if rest == ['delete-confirm'] and method == 'POST':
            entry = self.delete_previews.pop((body or {}).get('token'), None)
            if not entry or time.time()-entry[0]>600:
                raise ApiError('Deletion preview expired; preview the filters again')
            with self.library._write_lock, self.library.connect() as db:
                count = 0
                for identity in entry[1]:
                    count += db.execute('DELETE FROM games WHERE id=? AND signature=? AND path=? AND byte_offset=? AND byte_length=?',identity).rowcount
            return 200, {'deleted': count}
        if method == "GET" and not rest:
            found = self.library.search(
                query=query.get("q"),
                collection=query.get("collection"),
                player=query.get("player"),
                white=query.get("white"),
                black=query.get("black"),
                eco=query.get("eco"), max_elo=query.get("max_elo"), outcome=query.get("outcome"),
                result=query.get("result"),
                opening=query.get("opening"),
                min_elo=query.get("min_elo"),
                year=query.get("year"),
                sort=query.get("sort", "date"), count=query.get("count"),
                limit=min(int(query.get("limit", 100)), 500),
                offset=int(query.get("offset", 0)),
                event=query.get('event'), min_length=query.get('min_length'),
                max_length=query.get('max_length'), tag=query.get('tag'),
                added_from=query.get('added_from'), added_to=query.get('added_to'),
                position=query.get('position'), eco_to=query.get('eco_to'),
                player_prefix=query.get('player_prefix'), event_prefix=query.get('event_prefix'),
                white_prefix=query.get('white_prefix'), black_prefix=query.get('black_prefix'),
                **{key:query.get(key) for key in EXTRA_FILTERS},
            )
            # A library big enough to take the indexed path searches names from the
            # start rather than anywhere inside. The reader should be told, once, by
            # the box itself rather than by wondering where a result went.
            found['narrow_text'] = self.library.is_large()
            return 200, found
        # /api/games/<id>/collections — the shelves one game sits on.
        if len(rest) >= 2 and rest[1] == "collections":
            game_id = int(rest[0])
            if method == "GET":
                return 200, {"collections": self.library.collections_for([game_id]).get(game_id, [])}
            if method == "POST":
                name = str((body or {}).get("collection", "")).strip()
                if not name:
                    raise ApiError("Name the collection to add this game to.")
                kind = (body or {}).get("kind") or "games"
                if kind not in COLLECTION_KINDS:
                    raise ApiError("unknown collection kind: " + str(kind))
                if not self.library.collection(name):
                    self.library.ensure_collection(name, kind)
                linked = self.library.link_game(game_id, name)
                return 200, {"linked": linked, "collection": name,
                             "collections": self.library.collections_for([game_id]).get(game_id, [])}
            if method == "DELETE" and len(rest) == 3:
                removed = self.library.unlink_game(game_id, urllib.parse.unquote(rest[2]))
                if not removed:
                    raise ApiError("That game is not linked into this collection. A game's "
                                   "own collection is changed by moving it, not by unlinking.")
                return 200, {"unlinked": True,
                             "collections": self.library.collections_for([game_id]).get(game_id, [])}
            raise ApiError("unsupported collections request", 405)

        if method == "GET" and rest:
            game = self.library.game(int(rest[0]))
            if not game:
                raise ApiError("no such game", 404)
            return 200, {"game": game}
        if method == "POST" and not rest:
            pgn = (body or {}).get("pgn", "")
            if not pgn.strip():
                raise ApiError("no PGN given")
            kind = (body or {}).get("kind") or "games"
            if kind not in COLLECTION_KINDS:
                raise ApiError("unknown collection kind: " + kind)
            result = self.library.add_games(
                pgn,
                collection=(body or {}).get("collection") or "My games",
                source=(body or {}).get("source") or "import",
                kind=kind,
            )
            return 200, result
        if method == "PUT" and rest:
            pgn = (body or {}).get("pgn", "")
            if not pgn.strip():
                raise ApiError("no PGN given")
            if not self.library.replace_game(int(rest[0]), pgn):
                raise ApiError("no such game", 404)
            return 200, {"saved": True, "game": self.library.game(int(rest[0]))}
        if method == "DELETE" and rest:
            if not self.library.delete_game(int(rest[0])):
                raise ApiError("no such game", 404)
            return 200, {"deleted": True}
        raise ApiError("unsupported games request", 405)

    def _route_import(self, method, rest, query, body):
        if method == 'GET' and rest == ['status']:
            synced = self.sync.progress                     # whichever is running, else whichever ran last
            order = lambda s: (s['running'], s.get('started', 0))
            return 200, dict(max(self.import_status, synced, key=order))
        if method == 'GET' and rest == ['history']:
            return 200, {'batches': self.library.import_history()}
        if method == 'POST' and rest == ['undo']:
            return 200, self.library.undo_import((body or {})['batch_id'])
        if method != "POST" or not rest:
            raise ApiError("unsupported import request", 405)
        kind = rest[0]
        body = body or {}

        if kind == 'reference':
            # Attaching is a scan, not a download. The file is already here; the only
            # thing produced is index rows pointing back into it.
            if not self.import_lock.acquire(blocking=False):
                raise ApiError('An import is already running', 409)
            try:
                attached = importers.attach_reference(
                    self.library, str(body.get('path', '')).strip(),
                    body.get('collection') or 'Reference base',
                    progress=self.library.on_progress)
                try:
                    attached['folder'] = self.study.shelve(
                        attached['collection_id'], body.get('folder') or 'Reference')
                except (ValueError, KeyError, OSError) as err:
                    attached['folder_error'] = str(err)   # the games are in; the shelf is not worth failing for
                return 200, attached
            except OSError as err:
                raise ApiError('Could not read that PGN: ' + str(err), 503) from err
            finally:
                self.import_lock.release()

        if kind in ('source', 'chesscom'):
            if not self.import_lock.acquire(blocking=False):
                raise ApiError('An import is already running', 409)
            try:
                if kind == 'source':
                    source = str(body.get('path', '')).strip()
                    if not source:
                        raise ApiError('Give a local path or download URL')
                    return 200, importers.import_source(self.library, source, body.get('collection') or 'My games')
                user = str(body.get('user', '')).strip()
                shown, self.library.on_progress = self.import_status, None

                def months(done, part, parts):
                    shown.update(done=done, part=part, parts=parts, unit='month')
                # 0 (or "all") means the whole account; anything else is a game count.
                wanted = body.get('max', 100)
                wanted = 0 if wanted in (0, '0', 'all', None, '') else max(1, int(wanted))
                return 200, importers.chesscom(self.library, user, body.get('collection') or 'chess.com imports',
                                               wanted, perf=body.get('perf'), since=body.get('since'),
                                               until=body.get('until'), progress=months)
            except OSError as err:
                raise ApiError('Could not import source: '+str(err), 503) from err
            finally:
                self.import_lock.release()

        if kind == "lichess":
            user = str(body.get("user", "")).strip()
            if not user:
                raise ApiError("give a lichess username")
            if not self.import_lock.acquire(blocking=False):
                raise ApiError("an import is already running — one at a time keeps lichess happy", 409)
            try:
                token = body.get("token") or self.library.setting("lichess_token") or None
                if body.get("token"):
                    self.library.setting("lichess_token", body["token"])
                collection = body.get("collection") or "lichess imports"
                selection = {"color": body.get("color"), "rated": body.get("rated"),
                             "perf": body.get("perf"), "since": _epoch_ms(body.get("since")),
                             "until": _epoch_ms(body.get("until"), end_of_day=True)}
                everything = body.get("all") or str(body.get("max", "")) in ("0", "all")
                wanted = None if everything else max(1, int(body.get("max", 100)))
                # The export is read as it arrives, so what has arrived is what is counted.
                shown, self.library.on_progress = self.import_status, None
                shown["total"] = wanted or 0
                if not any(v is not None and v != "" for v in selection.values()):
                    held = lichess.count_user_games(user, token)
                    shown["total"] = min(wanted or held, held) or wanted or 0
                return 200, lichess.import_all_user_games(
                    self.library, user, collection, token=token, max_games=wanted,
                    progress=lambda done: shown.update(done=done), **selection)
            except lichess.RateLimited as err:
                raise ApiError(
                    "lichess is rate limiting us — try again in %ss" % err.retry_after, 429
                ) from err
            except FileNotFoundError as err:
                raise ApiError("no such lichess user: " + user, 404) from err
            except PermissionError as err:
                raise ApiError(str(err), 401) from err
            except ConnectionError as err:
                raise ApiError("could not reach lichess: %s" % err, 503) from err
            finally:
                self.import_lock.release()

        if kind == "dump":
            path = str(body.get("path", "")).strip()
            if not path or not os.path.exists(path):
                raise ApiError("give the path of a .pgn or .pgn.zst file on this machine")
            if not self.import_lock.acquire(blocking=False):
                raise ApiError("an import is already running", 409)
            try:
                result = lichess.import_dump(
                    self.library, path,
                    collection=body.get("collection") or "Masters",
                    limit=body.get("limit"),
                )
                return 200, result
            except RuntimeError as err:
                raise ApiError(str(err), 400) from err
            finally:
                self.import_lock.release()

        raise ApiError("unknown import source: " + kind, 404)

    def _route_tablebase(self, method, rest, query, body):
        from .chess import Chess
        if method != 'GET':
            raise ApiError('Use GET', 405)
        fen = Chess(query['fen']).fen()
        if sum(c.isalpha() for c in fen.split()[0]) > 7:
            raise ApiError('Tablebase supports at most seven pieces, including kings')
        cached = self.library.setting('tablebase:'+fen)
        if cached:
            return 200, json.loads(cached)
        try:
            data = json.loads(lichess._request('https://tablebase.lichess.org/standard?'+urllib.parse.urlencode({'fen':fen}), 'application/json'))
        except Exception as err:
            raise ApiError('Tablebase unavailable. Connect to the internet and try again.', 503) from err
        self.library.setting('tablebase:'+fen, json.dumps(data))
        return 200, data

    def _route_literature(self, method, rest, query, body):
        """Free study material for the line on the board."""
        if method != "GET":
            raise ApiError("unsupported literature request", 405)
        raw = query.get("moves") or "[]"
        try:
            sans = json.loads(raw) if raw.strip().startswith("[") else raw.split()
        except ValueError:
            sans = raw.split()
        if not isinstance(sans, list):
            raise ApiError("moves must be a list of SAN moves")
        return 200, literature.references(
            [str(m) for m in sans][:24],
            opening=query.get("opening"),
            eco=query.get("eco"),
            online=query.get("offline") != "1",
        )

    def _route_facts(self, method, rest, query, body):
        """What Wikipedia has to say about the players, the event, and maybe the game."""
        if method != "GET":
            raise ApiError("unsupported facts request", 405)
        headers = {key: query.get(key.lower(), "") for key in ("White", "Black", "Event", "Site", "Date")}
        if not (headers["White"] or headers["Black"] or headers["Event"]):
            raise ApiError("give at least a player or an event to look up")
        # Older results trusted Wikipedia's search ranking and could recommend
        # a different year's championship. Do not reuse those cached suggestions.
        key = "facts:v2:" + json.dumps(headers, sort_keys=True)
        cached = self.library.setting(key)
        if cached:
            found = json.loads(cached)
            found["cached"] = True
            return 200, found
        found = literature.game_facts(headers, online=query.get("offline") != "1")
        # Only a real answer is worth keeping; an offline miss must not become permanent.
        if found.get("groups") or found.get("note"):
            self.library.setting(key, json.dumps(found))
        return 200, found

    def _route_explorer(self, method, rest, query, body):
        if method != "GET":
            raise ApiError("unsupported explorer request", 405)
        db = query.get("db", "masters")
        if db not in ("masters", "lichess"):
            raise ApiError("db must be masters or lichess")
        play = query.get("play", "")
        fen = query.get("fen")
        extra={key:query[key] for key in ('since','until','ratings','speeds') if query.get(key)}
        if db=='masters':
            extra={key:value for key,value in extra.items() if key in ('since','until')}
        cache_key = json.dumps([db,fen,play,query.get('moves','12'),query.get('top','8'),extra],sort_keys=True)
        cached = self.library.cache_explorer(cache_key, db)
        if cached:
            return 200, dict(json.loads(cached),_cached=True)
        try:
            data = lichess.explorer(
                db,
                play=[m for m in play.split(",") if m] if play else None,
                fen=fen,
                moves=int(query.get("moves", 12)),
                top_games=int(query.get("top", 8)),
                extra=extra,
                # lichess requires a signed-in account on the explorer endpoints now.
                token=self._lichess_token(),
            )
        except Exception as err:
            stale=self.library.cache_explorer(cache_key,db,max_age=10**12)
            if stale:
                return 200,dict(json.loads(stale),_cached=True,_stale=True)
            if isinstance(err,lichess.RateLimited):
                raise ApiError("explorer is rate limiting us — try again shortly",429) from err
            raise ApiError("could not reach the explorer: %s" % err,503) from err
        self.library.cache_explorer(cache_key, db, json.dumps(data))
        return 200, data

    def _route_masters(self, method, rest, query, body):
        action = rest[0] if rest else ""
        if action == 'fetch':
            try:
                return 200, self.masters.start(body or {}) if method == 'POST' else dict(self.masters.job)
            except ConnectionError as err:
                raise ApiError(str(err), 503) from err
        if action == 'lines' and method == 'GET':
            return 200, self.masters.lines(query.get('collection'), query.get('player'), query.get('color') or 'w',
                                           depth=max(6, min(30, int(query.get('depth') or 16))))
        if action == 'compare' and method == 'GET':
            return 200, self.masters.compare(query.get('collection'), query.get('player'), self.me.names())
        if action == 'references' and method == 'GET':
            return 200, {'references': self.library.references(),
                         'attachable': self.library.attachable(),
                         'folder': self.library.REFERENCE_DIR}
        if action == 'detach' and method == 'POST':
            body = body or {}
            return 200, importers.detach_reference(self.library, body['collection'],
                                                   force=bool(body.get('force')))
        if action == 'dependents' and method == 'GET':
            return 200, {'dependents': importers.reference_dependents(
                self.library, int(query['collection']))}
        if action == 'players' and method == 'GET':
            names={name:{'name':name,'source':'Master player'} for name in
                'Carlsen Kasparov Karpov Fischer Spassky Tal Botvinnik Smyslov Petrosian Alekhine Capablanca Lasker Steinitz Anand Kramnik Topalov Polgar Ding Gukesh Nakamura Caruana Aronian Giri So Nepomniachtchi Firouzja Erigaisi Abdusattorov Praggnanandhaa Keymer Short Adams Ivanchuk Shirov Morozevich Svidler Grischuk Gelfand Rubinstein Nimzowitsch Reti Tarrasch Bronstein Korchnoi Reshevsky Najdorf Larsen Euwe'.split()}
            cached=self.library.setting('mentor_catalog')
            for player in json.loads(cached or '[]'):
                names[player['name']]={'name':player['name'],'source':'PGN Mentor collection'}
            needle=query.get('q','').strip()
            if needle:
                for probe in {needle, needle[:1].upper()+needle[1:]}:
                    rows=self.library.connect().execute('''SELECT DISTINCT name FROM
                        (SELECT white AS name FROM games WHERE white>=? AND white<?
                         UNION SELECT black AS name FROM games WHERE black>=? AND black<?)
                        LIMIT 60''',(probe,probe+'\uffff',probe,probe+'\uffff'))
                    for row in rows:
                        name=row['name'].split(',')[0].strip()
                        if name and name!='?':names.setdefault(name,{'name':name,'source':'Your library'})
            return 200,{'players':sorted([p for p in names.values() if needle.casefold() in p['name'].casefold()],key=lambda p:p['name'])[:100]}
        if action == 'catalog' and method == 'GET':
            from html.parser import HTMLParser
            class Catalog(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.players = {}
                def handle_starttag(self, tag, attrs):
                    href = dict(attrs).get('href', '')
                    if tag == 'a' and re.fullmatch(r'players/[A-Za-z0-9_-]+\.(pgn|zip)', href):
                        name = href.split('/')[-1][:-4]
                        self.players[name] = {'name': name, 'url':'https://www.pgnmentor.com/'+href}
            cached = self.library.setting('mentor_catalog')
            if cached:
                players = json.loads(cached)
            else:
                try:
                    parser = Catalog()
                    parser.feed(lichess._request('https://www.pgnmentor.com/files.html','text/html'))
                    players = list(parser.players.values())
                    if players:
                        self.library.setting('mentor_catalog',json.dumps(players))
                except Exception as err:
                    raise ApiError('Could not load PGN Mentor. Check your connection.',503) from err
            needle = query.get('q','').strip().casefold()
            return 200, {'players':[p for p in players if needle in p['name'].casefold()][:100]}
        if action == "status" and method == "GET":
            return 200, self.crawler.status()
        if action == "crawl" and method == "POST":
            body = body or {}
            started = self.crawler.start(
                max_depth=int(body.get("depth", 8)),
                max_positions=int(body.get("positions", 300)),
                min_games=int(body.get("min_games", 200)),
                top_games=int(body.get("top_games", 8)),
                collection=body.get("collection") or "Masters",
                opening_moves=body.get("moves") or [],
            )
            if not started:
                raise ApiError("a crawl is already running", 409)
            return 200, {"started": True, "status": self.crawler.status()}
        if action == "stop" and method == "POST":
            self.crawler.stop()
            return 200, {"stopping": True}
        raise ApiError("unsupported masters request", 405)

    def _route_repertoires(self, method, rest, query, body):
        if method == "POST" and rest == ["import"]:
            return self._import_repertoire(body or {})
        if method == "GET" and not rest:
            return 200, {"repertoires": self.library.repertoires()}
        if method == "GET" and rest:
            rep = self.library.repertoire(int(rest[0]))
            if not rep:
                raise ApiError("no such repertoire", 404)
            return 200, {"repertoire": rep}
        if method in ("POST", "PUT"):
            body = body or {}
            name = str(body.get("name", "")).strip()
            if not name:
                raise ApiError("a repertoire needs a name")
            rep_id = int(rest[0]) if rest else body.get("id")
            new_id = self.library.save_repertoire(
                name, body.get("color", "w"), json.dumps(body.get("data") or {}), rep_id
            )
            return 200, {"id": new_id}
        if method == "DELETE" and rest:
            if not self.library.delete_repertoire(int(rest[0])):
                raise ApiError("no such repertoire", 404)
            return 200, {"deleted": True}
        raise ApiError("unsupported repertoire request", 405)

    def _import_repertoire(self, body):
        """Read an opening PGN into repertoire lines, keeping the PGN itself searchable.

        The games go into a collection of kind 'openings' rather than the game
        database: an opening tree is reference material, not games that were played.
        """
        pgn = str(body.get("pgn", ""))
        if not pgn.strip():
            raise ApiError("Choose a PGN file, or paste one in.")
        name = str(body.get("name", "")).strip()
        if not name:
            raise ApiError("Name the repertoire these lines belong to.")
        color = "b" if str(body.get("color", "w")).lower().startswith("b") else "w"
        try:
            max_plies = max(4, min(int(body.get("max_plies") or repertoire_pgn.MAX_PLIES), 200))
        except (TypeError, ValueError):
            max_plies = repertoire_pgn.MAX_PLIES
        parsed = repertoire_pgn.from_pgn(pgn, color, max_plies)
        if not parsed["lines"]:
            raise ApiError("No playable lines were found in that PGN.")

        rep_id = body.get("id")
        added = len(parsed["lines"])
        lines = parsed["lines"]
        if rep_id:
            existing = self.library.repertoire(int(rep_id))
            if not existing:
                raise ApiError("no such repertoire", 404)
            stored = json.loads(existing["data"] or "{}")
            lines, added = repertoire_pgn.merge(stored.get("lines") or [], parsed["lines"])
            name, color = existing["name"], existing["color"]
        new_id = self.library.save_repertoire(name, color, json.dumps({"lines": lines}), rep_id)

        stored_games = None
        if body.get("keep_pgn", True):
            collection = str(body.get("collection", "")).strip() or "Opening trees"
            stored_games = self.library.add_games(pgn, collection=collection,
                                                  source="repertoire", kind="openings")
        return 200, {"id": new_id, "name": name, "color": color, "lines": len(lines),
                     "added": added, "chapters": parsed["chapters"],
                     "skipped_chapters": parsed["skipped"], "truncated": parsed["truncated"],
                     "collection": (stored_games or {}).get("collection"),
                     "games_added": (stored_games or {}).get("added", 0)}

    # ---------- the lichess account, and the studies it can reach ----------

    def _lichess_token(self):
        return self.library.setting("lichess_token") or None

    def _lichess_call(self, work):
        """One place to turn lichess's failure modes into answers a reader can act on."""
        try:
            return work()
        except PermissionError as err:
            raise ApiError(str(err), 401) from err
        except lichess.RateLimited as err:
            raise ApiError("lichess is rate limiting us — try again in %ss" % err.retry_after, 429) from err
        except FileNotFoundError as err:
            raise ApiError("lichess has no such user or study", 404) from err
        except (ConnectionError, OSError) as err:
            raise ApiError("could not reach lichess: %s" % err, 503) from err

    def _route_lichess(self, method, rest, query, body):
        body = body or {}
        action = rest[0] if rest else "account"

        if action == "account" and method == "GET":
            token = self._lichess_token()
            if not token:
                return 200, {"connected": False, "token_url": lichess.TOKEN_URL,
                             "scopes_needed": list(lichess.SCOPES)}
            try:
                details = self._lichess_call(lambda: lichess.account(token))
            except ApiError as err:
                # A token that has been revoked should say so rather than look connected.
                return 200, {"connected": False, "error": err.message, "stored": True, "rejected": err.status == 401,
                             "token_url": lichess.TOKEN_URL, "scopes_needed": list(lichess.SCOPES)}
            if details.get("username"):
                self.library.setting("lichess_username", details["username"])
            details.update(connected=True, token_url=lichess.TOKEN_URL,
                           scopes_needed=list(lichess.SCOPES))
            return 200, details

        if action == "account" and method == "PUT":
            token = str(body.get("token", "")).strip()
            if not token:
                raise ApiError("Paste the personal access token from lichess.")
            details = self._lichess_call(lambda: lichess.account(token))
            self.library.setting("lichess_token", token)
            self.library.setting("lichess_username", details.get("username") or "")
            self.study_sync.apply()
            self.autoimport.state["user"] = details.get("username")
            self.autoimport.apply()
            details.update(connected=True, saved=True)
            return 200, details

        if action == "account" and method == "DELETE":
            self.library.setting("lichess_token", "")
            self.library.setting("lichess_username", "")
            self.study_sync.stop()
            self.autoimport.stop()
            return 200, {"connected": False, "forgotten": True}

        if action == "studies" and rest[1:] == ["sync"]:
            if method == "GET":
                return 200, self.study_sync.status()
            if method == "PUT":
                return 200, self.study_sync.set_options(body)
            if method == "POST":
                return 200, self._lichess_call(self.study_sync.start)

        if action == "studies" and method == "GET":
            token = self._lichess_token()
            user = (query.get("user") or "").strip()
            if not user:
                if not token:
                    raise ApiError("Connect your lichess account, or name a user.", 401)
                user = self._lichess_call(lambda: lichess.account(token))["username"]
            found = self._lichess_call(lambda: lichess.studies(user, token))
            return 200, {"user": user, "studies": found, "authenticated": bool(token)}

        if action == "studies" and method == "POST":
            return self._import_lichess_studies(body)

        if action == "autoimport":
            if method == "GET":
                return 200, self.autoimport.status()
            if method == "PUT":
                if body.get("enabled") and not self._lichess_token():
                    raise ApiError("Connect your lichess account before switching this on.", 401)
                self.autoimport.save(body)
                return 200, self.autoimport.status()
            if method == "POST":
                # An explicit "check now", which also works while the watcher is off.
                result = self.autoimport.run_once()
                if result.get("error"):
                    raise ApiError(result["error"], 503)
                return 200, dict(result, status=self.autoimport.status())

        raise ApiError("unsupported lichess request", 405)

    def _import_lichess_studies(self, body):
        """Bring chosen studies in as PGN, and optionally as drillable repertoire lines.

        Studies are reference material, so they are filed under a collection of kind
        'studies' and stay out of the game database while remaining searchable there.
        """
        # Either [{id, name}] or bare ids. The name matters: a collection called after
        # the study is the one the reader will go looking for afterwards.
        chosen = body.get("studies") or [{"id": i} for i in (body.get("ids") or [])]
        chosen = [{"id": str(s.get("id", "")).strip(), "name": str(s.get("name", "")).strip()}
                  for s in chosen if str(s.get("id", "")).strip()]
        if not chosen:
            raise ApiError("Choose at least one study to import.")
        ids = [s["id"] for s in chosen]
        token = self._lichess_token()
        # A blank collection name means "one collection per study, named after it".
        shared = str(body.get("collection", "")).strip()
        kind = body.get("kind") or "studies"
        if kind not in COLLECTION_KINDS:
            raise ApiError("unknown collection kind: " + str(kind))
        as_repertoire = bool(body.get("as_repertoire"))
        color = "b" if str(body.get("color", "w")).lower().startswith("b") else "w"

        added = duplicates = skipped = 0
        rep_id = body.get("repertoire_id")
        rep_lines_added = 0
        failures = []
        imported = []
        linked = 0
        collections = []
        for part, study in enumerate(chosen, 1):
            study_id, label = study["id"], study["name"]
            self.import_status.update(part=part, parts=len(chosen), unit="study")
            try:
                pgn = self._lichess_call(lambda sid=study_id: lichess.study_pgn(sid, token))
            except ApiError as err:
                failures.append({"id": study_id, "name": label, "error": err.message})
                continue
            if not pgn.strip():
                failures.append({"id": study_id, "name": label,
                                 "error": "that study exported no chapters"})
                continue
            target = shared or label or ("Lichess study " + study_id)
            result = self.library.add_games(pgn, collection=target,
                                            source="lichess-study", kind=kind)
            added += result["added"]
            duplicates += result["duplicates"]
            skipped += result["skipped"]
            linked += result.get("linked", 0)
            if result["collection"] not in collections:
                collections.append(result["collection"])
            imported.append(study_id)
            if as_repertoire:
                parsed = repertoire_pgn.from_pgn(pgn, color)
                if parsed["lines"]:
                    name = str(body.get("name", "")).strip() or "Lichess repertoire"
                    if rep_id:
                        existing = self.library.repertoire(int(rep_id))
                        stored = json.loads(existing["data"] or "{}") if existing else {}
                        merged, fresh = repertoire_pgn.merge(stored.get("lines") or [], parsed["lines"])
                        name, color = (existing["name"], existing["color"]) if existing else (name, color)
                    else:
                        merged, fresh = parsed["lines"], len(parsed["lines"])
                    rep_id = self.library.save_repertoire(name, color, json.dumps({"lines": merged}), rep_id)
                    rep_lines_added += fresh
        return 200, {"added": added, "duplicates": duplicates, "skipped": skipped,
                     "linked": linked, "collection": collections[0] if collections else None,
                     "collections": collections, "kind": kind, "studies": len(imported),
                     "repertoire_id": rep_id, "repertoire_lines": rep_lines_added,
                     "failures": failures}

    def _route_engine(self, method, rest, query, body):
        action = rest[0] if rest else "info"
        body = body or {}
        if action == 'live':
            if method == 'GET':
                return 200, self.live.status()
            if method == 'DELETE':
                with self.live.lock:
                    self.live.halt()
                return 200, {'stopped': True}
            if method == 'POST':
                from .chess import Chess
                fen = Chess(body['fen']).fen()
                try:
                    return 200, self.live.start(fen, max(1, min(5, int(body.get('multipv', 3)))))
                except EngineError as err:
                    raise ApiError(str(err), 503) from err

        if action == 'play' and method == 'POST':
            from .chess import Chess
            level = int(body.get('level', 5))
            if not 1 <= level <= 11:
                raise ApiError('Choose a computer level from 1 to 11')
            fen = Chess(body.get('fen', '')).fen()
            try:
                return 200, self.opponent.analyze(fen, skill=(level-1)*2,
                                                 movetime=100+level*75)
            except EngineError as err:
                raise ApiError(str(err), 503) from err

        if action == "info" and method == "GET":
            return 200, self.engine.info()

        if action == "analyze" and method == "POST":
            fen = body.get("fen")
            if not fen:
                raise ApiError("give a position (fen)")
            try:
                return 200, self.engine.analyze(
                    fen,
                    movetime=body.get("movetime"),
                    depth=body.get("depth"),
                    multipv=body.get("multipv", 1),
                )
            except EngineError as err:
                raise ApiError(str(err), 503) from err

        if action == "annotate" and method == "POST":
            positions = body.get("positions") or []
            if not positions:
                raise ApiError("give the positions to analyze")
            started = self.annotation.start(
                body.get("game_id"),
                positions,
                movetime=int(body.get("movetime", 300)),
                depth=body.get("depth"),
            )
            if not started:
                raise ApiError("an annotation run is already going", 409)
            return 200, {"started": True, "total": len(positions)}

        if action == "annotate" and method == "GET":
            return 200, self.annotation.status()

        if action == "stop" and method == "POST":
            self.annotation.stop()
            return 200, {"stopping": True}

        raise ApiError("unsupported engine request", 405)

    # Credentials live in the settings table but must not leave through the settings
    # route: the account route reports who the token belongs to instead.
    SECRET_SETTINGS = ("lichess_token",)

    def _route_sounds(self, method, rest, query, body):
        """The sound sets on this computer. chess.com's is fetched only by whoever asks for it."""
        try:
            if method == "GET" and not rest:
                return 200, self.sounds.status()
            if method == "GET" and len(rest) == 2:
                return 200, (self.sounds.read(*rest), "audio/mpeg")
            if rest == ["chesscom"] and method in ("POST", "DELETE"):
                return 200, self.sounds.get_chesscom() if method == "POST" else self.sounds.remove_chesscom()
        except ConnectionError as err:
            raise ApiError(str(err), 503) from err
        except FileNotFoundError as err:
            raise ApiError("no such sound", 404) from err
        raise ApiError("unsupported sounds request", 405)

    def _route_settings(self, method, rest, query, body):
        if rest and rest[0] in self.SECRET_SETTINGS:
            raise ApiError("read and change that through /api/lichess/account", 403)
        if method == "GET" and rest:
            return 200, {"key": rest[0], "value": self.library.setting(rest[0])}
        if method == "PUT" and rest:
            value = str((body or {}).get("value", ""))
            self.library.setting(rest[0], value)
            return 200, {"key": rest[0], "value": value}
        raise ApiError("unsupported settings request", 405)
