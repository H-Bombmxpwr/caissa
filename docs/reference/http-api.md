# HTTP API

Everything the interface does, it does through this API. It is served on
`http://localhost:8000/api/…` by `server.py`, binds to loopback only, and has no
authentication because it has no remote surface to authenticate.

Requests and responses are JSON, except the handful of endpoints that return a file.
Errors come back as `{"error": "…"}` with a 4xx or 5xx status and a message written to be
shown to a person.

## Player scouting

- `GET /api/scouting?player=Name`: exact-name report. Optional `color` (`w`/`b`),
  `collection` (ID), `speed`, `since`, `until` (ISO dates), and `min_games` (2–100).
- `GET /api/scouting/human?fen=...&min_elo=1400&max_elo=1800`: observed moves from
  the local position index, filtered by mover rating.
- `GET /api/scouting/drills?player=Name`: practice queue and progress; omits answers.
- `POST /api/scouting/drills` with `player`, `game_id`, `ply` (zero-based position
  before the mistake): create a Stockfish best-move exercise from a recorded loss.
- `POST /api/scouting/review/{id}` with `move` (SAN or UCI): check a due exercise,
  return `correct`, `solution`, and `due` (Unix seconds), and persist progress.

Reports exclude unsupported or illegal games and list them in `skipped`. Missing
evaluation and clock coverage is explicit. See [Player lab](../guide/player-lab.md).

## Computer play

`POST /api/engine/play` accepts `{"fen":"…","level":5}`. Level must be 1–11.
The response uses the analysis payload (`fen`, `bestmove`, `lines`, `engine`).
This bounded search uses a separate one-thread, 32 MB Stockfish process, with
Skill Level `(level - 1) * 2` and `100 + level * 75` milliseconds. It does not
alter the live-analysis or annotation engines. Invalid levels return 400; an
unavailable engine returns 503.

`GET /api/collections` includes `indexed_games` for each collection, counting
both owned and linked games that have a completed position index.

## Library

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/health` | liveness, paths, and whether the engine is available |
| `GET` | `/api/stats` | game, collection and index counts |
| `GET` | `/api/collections` | every collection with its `kind` and game count |
| `POST` | `/api/collections` | create one — `{name, kind}` where kind is `games`, `studies` or `openings` |
| `GET` | `/api/collections/<id>/pgn` | the whole collection as one PGN download |
| `DELETE` | `/api/collections/<id>` | remove it; `?files=1` also deletes its PGN files |

## Games

`GET /api/games` takes the filters below as query parameters and returns
`{total, games: [...]}`. `limit` defaults to 100 and caps at 500; `offset` pages. Every
game carries `collections`: `[{id, name, kind, owner}]`, the shelves holding it, owner
first.

A `collection` filter matches the games a collection owns *and* the games linked onto it.
Import responses report `linked` alongside `added`, `duplicates` and `skipped`.

**Selecting what is listed**

: `kind` — `games` (the database's default), `studies`, `openings`, or empty for
  everything. `collection` — id or name.

**Who played**

: `q` free text, `player`, `white`, `black`, `min_elo`, `max_elo`, `white_min_elo`,
  `white_max_elo`, `black_min_elo`, `black_max_elo`, `outcome` (`win`/`loss`/`draw`,
  read from the player you named), `result`.

**What was played**

: `eco`, `eco_to`, `opening`, `variation`, `min_length`, `max_length`, `position` (a FEN,
  matched through the position index), `material` (`KRPP v KRP`, same index), `speed`
  (`bullet`, `blitz`, `rapid`, `classical`).

**Where and when**

: `event`, `site`, `round`, `year`, `date_from`, `date_to`, `event_type`,
  `event_date_from`, `event_date_to`.

**ChessBase tags**

: `team`, `title`, `fide_id`, `source_title` — each matching either player where the tag
  is per-side.

**Provenance and your own labels**

: `annotator`, `termination`, `annotated` (`0`/`1`), `source`, `tag`, `category`,
  `added_from`, `added_to`.

**Order**

: `sort` — `added`, `date`, `date_asc`, `event_date`, `event`, `round`, `elo`, `white`,
  `black`, `eco`, `opening`, `result`, `annotator`, `length`. Several may be joined with
  commas, and a leading `-` reverses one: `white,-date`.

**Paging a long list**

: `count=none` skips the total and `count=only` returns nothing else, so the rows need not
  wait for the count.

`GET /api/games/duplicates` groups games saved more than once. `POST /api/games/bulk` acts on
many games, named by `ids`, or by `filters` with an optional `except` list.

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/games/<id>` | one game, with its PGN text |
| `POST` | `/api/games` | import — `{pgn, collection, kind, source}`; returns added / duplicates / skipped |
| `PUT` | `/api/games/<id>` | replace a game's PGN, keeping its id |
| `DELETE` | `/api/games/<id>` | remove one game from the index |
| `GET` | `/api/games/<id>/collections` | the collections holding this game, owner first |
| `POST` | `/api/games/<id>/collections` | `{collection, kind}` — link it onto another shelf, creating the collection if needed |
| `DELETE` | `/api/games/<id>/collections/<name>` | remove a link; a game's own collection cannot be unlinked |
| `POST` | `/api/games/delete-preview` | `{filters}` → a token, the count, and a sample |
| `POST` | `/api/games/delete-confirm` | `{token}` → deletes exactly the rows the preview identified |

## Importing

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/import/status` | progress of the import currently running |
| `GET` | `/api/import/history` | recent batches, with counts and undone state |
| `POST` | `/api/import/undo` | `{batch_id}` — remove exactly what that import added |
| `POST` | `/api/import/source` | `{path, collection}` — a file, folder, archive or URL |
| `POST` | `/api/import/lichess` | `{user, max, token, collection}` |
| `POST` | `/api/import/chesscom` | `{user, max, collection}` |

## Background progress payloads

`GET /api/import/status` returns `running`, `label`, `done`, `total`, `added`,
`duplicates`, `skipped`, `error`, and `batch_id`. `done` counts processed games,
including duplicates and skips, rather than newly added games alone. For
streamed or multi-batch sources it accumulates across batches. `total: 0`
means the total is unknown; clients must not interpret it as a completed job
or calculate a percentage from it. Final result counts are available when
`running` becomes false.

`GET /api/study/index` returns `running`, `collection`, `done`, `total`, and
`errors`, with `error` when the indexing job fails. Its total counts games
still requiring an index, not every game in the collection. A running job
may initially have `total: 0` while that count is being computed. Wait for
`running: false` before treating the index as complete, even if `done == total`.

The workspace polls these endpoints independently of the active tab. Known
totals use native progress bars; unknown totals use a count and activity text.
Successful notifications remain for eight seconds; errors require dismissal.

## The engine

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/engine/info` | engine name, path, threads, hash, and core counts |
| `POST` | `/api/engine/live` | `{fen, multipv}` — start continuous analysis; 1 to 5 lines |
| `GET` | `/api/engine/live` | current lines, search statistics and machine telemetry |
| `DELETE` | `/api/engine/live` | stop it |
| `POST` | `/api/engine/analyze` | `{fen, movetime, depth, multipv}` — one blocking search |
| `POST` | `/api/engine/annotate` | `{game_id, positions, movetime}` — score a whole game in the background |
| `GET` | `/api/engine/annotate` | progress and results |
| `POST` | `/api/engine/stop` | stop the annotation run |

A `GET /api/engine/live` response carries `lines`, plus `depth`, `seldepth`, `nodes`,
`nps`, `hashfull`, `tbhits`, `time`, the engine's own `cpu_percent` and `memory_mb`, and
a `machine` object with `cores`, `cpu_percent`, `cpu_mhz`, memory, `temperature_c` and
`power_w`. Any reading the machine does not publish is `null` rather than estimated.

## Study and positions

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/study/position?fen=…` | games, continuations, decades and pins for a position |
| `POST` | `/api/study/index` | `{collection}` — start indexing positions |
| `GET` | `/api/study/index` | indexing progress |
| `POST` / `DELETE` | `/api/study/pins[/<id>]` | your notes and links on a position |
| `GET` / `POST` / `DELETE` / `PUT` | `/api/study/folders[/<id>]` | study folders on disk, and their category |
| `POST` | `/api/study/assign` | `{folder_id, collection_id}` |
| `GET` / `PUT` | `/api/study/tags` | a game's library labels |

## Repertoires

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/repertoires` | every repertoire, newest first |
| `GET` | `/api/repertoires/<id>` | one, with its lines as JSON |
| `POST` / `PUT` | `/api/repertoires[/<id>]` | create or replace |
| `DELETE` | `/api/repertoires/<id>` | remove one |
| `POST` | `/api/repertoires/import` | `{pgn, name, color, id, max_plies, keep_pgn, collection}` — a PGN tree becomes lines |

## lichess account

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/lichess/account` | who the stored token belongs to, its scopes, and where to make one |
| `PUT` | `/api/lichess/account` | `{token}` — verified with lichess, then stored |
| `DELETE` | `/api/lichess/account` | forget the token |
| `GET` | `/api/lichess/studies` | studies visible to the token (or to `?user=` without one) |
| `POST` | `/api/lichess/studies` | `{studies: [{id, name}], collection, kind, as_repertoire, name, color}` — a blank `collection` files each study under its own name |
| `GET` / `POST` / `PUT` | `/api/lichess/studies/sync` | progress and synced studies / start / `{automatic}` |
| `GET` | `/api/lichess/autoimport` | the game watcher's settings and what it last did |
| `PUT` | `/api/lichess/autoimport` | `{enabled, interval_minutes, collection, max_games, rated_only, index_after}` |
| `POST` | `/api/lichess/autoimport` | check lichess now, whether or not the watcher is running |

The token is never returned by any endpoint. `GET /api/settings/lichess_token` is
refused with `403`.

## The reader

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/me` | today's goals, streak, calendar, path and latest games |
| `GET` / `PUT` | `/api/me/identity`, `/api/me/names` | which players are you — `{names}` |
| `PUT` | `/api/me/goals` | `{daily, counts, rest_days, stage}` |
| `POST` | `/api/me/did` | count practice — `{kind, count}` |
| `GET` | `/api/me/progress` | ratings, accuracy, results, and `standing` on each site — `speed`, `months` |
| `GET` / `PUT` | `/api/positions` | what can be found by position / `{games, studies}` switches for doing it automatically |
| `POST` | `/api/positions`, `/api/positions/new` | read everything or one `{collection}` / read what is new, if that is switched on |
| `GET` | `/api/me/account` | your accounts on lichess and chess.com, and how current each one is |
| `GET` / `PUT` | `/api/me/known` | what is left out of training / `{level}` or `{kind, id, known}`, with `kind` one of `endgames`, `themes`, `concepts` |
| `GET` | `/api/me/week` | one week beside the one before — `back` weeks, 0 for this one |
| `GET` / `POST` | `/api/me/gaps` | replies the repertoires do not answer / `{ignore: id}` or `{restore: true}` |
| `GET` / `POST` | `/api/backup` | progress, backups and any waiting restore / make one |
| `GET` / `DELETE` | `/api/backup/file/<name>`, `/api/backup/<name>` | download / delete a backup |
| `POST` | `/api/backup/restore`, `/api/backup/upload` | check a backup for the next launch — `{name}`, or the zip itself as `application/zip` |
| `DELETE` | `/api/backup/restore` | cancel a waiting restore |
| `GET` / `POST` | `/api/me/index` | your games not in the opening tree yet / add them |
| `GET` | `/api/setup` | what is ready: engine, puzzles, database, position search, account |
| `GET` / `POST` | `/api/setup/engine`, `/api/setup/engine/check` | the engine's version and download / install the latest, or only look for one |
| `GET` / `POST` | `/api/setup/base` | databases in the Downloads folder, and progress / unpack and attach `{path}` |
| `GET` / `PUT` | `/api/plan` | where points go, ratings, suggestions / `{target, minutes, tournament, weekly_games, declined, norms}` |
| `GET` / `PUT` / `POST` | `/api/plan/schedule` | a week of planned sessions, `back` weeks ago / `{slots: [{day, focus, minutes}]}` / `{key, do: move\|skip\|done, to}` |
| `GET` / `POST` | `/api/plan/read` | have Stockfish read slow games that carry no evaluations |
| `POST` / `DELETE` | `/api/plan/rating` | an over-the-board rating — `{rating, kind, day}` / `day`, `kind` |
| `GET` / `POST` / `DELETE` | `/api/plan/session` | the session under way / start one, `{minutes}` or a planned one by `{key}` / stop it |
| `POST` | `/api/plan/session/next` | the next exercise |
| `GET` | `/api/concepts`, `/api/concepts/item` | the sets and what is due / one position, by `id` |
| `POST` | `/api/concepts/result`, `/api/concepts/make` | `{id, won}` / make a set from `{collection}` |
| `DELETE` | `/api/concepts/<id>` | remove a set; the study stays |
| `GET` / `POST` | `/api/me/endgames` | endgame results — `{id, won, moves}` |
| `GET` | `/api/suggest` | field suggestions — `kind`, `q`, and `collection` for players |
| `GET` | `/api/find` | everything matching `q` |
| `GET` / `POST` | `/api/masters/fetch` | progress / fetch a master's games — `{player, opening, color, since, until}` |
| `GET` | `/api/masters/lines`, `/api/masters/compare` | a player's main lines, and where yours leave them |
| `GET` / `POST` | `/api/puzzles/rush` | a run of puzzles / record a score |
| `GET` / `POST` | `/api/puzzles/mine/…` | puzzles from your games: `next`, `scan`, `stop`, `result` |

## Your own openings

The explorer's report. Every route takes the same filters: `collection`, `player`,
`color` (`w`/`b`), `speed` (one or several of `bullet`, `blitz`, `rapid`, `classical`,
`correspondence`, comma-separated), `rated` (`0`/`1`), `since`, `until` (a year, month or
day), `min_opponent_elo`, `max_opponent_elo`, `kind`. With no `player` the report reads
from White's side.

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/tree/position?fen=…` | totals, per-move statistics and a per-year trend, from the player's side; `me=1` for your own names |
| `GET` | `/api/tree/weakest` | the lines that cost the most points — `min_games`, `limit`, `max_ply` |
| `GET` | `/api/tree/players` | the names that actually appear in a collection, for the player box |

Scores are percentages from the report's side of the board: `score_pct`, with `wins`,
`draws`, `losses` and `avg_opponent_elo` beside them. `weakest` entries carry `line` (the
numbered moves) and `moves` (the SAN list, so the line can be replayed), plus
`points_dropped`.

## Reference material

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/book?fen=…` | opening book: bundled, your indexed games, or lichess online |
| `GET` | `/api/explorer?fen=…&db=…` | the lichess explorer, cached in your library |
| `GET` | `/api/tablebase?fen=…` | seven-piece endgame result, cached |
| `GET` | `/api/literature?moves=…` | free study references for a line |
| `GET` | `/api/facts?white=…&black=…` | Wikipedia background for a game |
| `GET` | `/api/openings?q=…` | opening names present in your library, with their ECO span |
| `POST` | `/api/openings/classify` | name the openings of games that carry none |
| `GET` | `/api/masters/*` | master-game search and the crawler |
| `GET` | `/api/network` | whether online services are reachable |

## Books, sounds and settings

| Method | Path | What it does |
| --- | --- | --- |
| `GET` / `POST` | `/api/books/<id>/notes` | notes by page — `{page, note, fen}`; `DELETE …/notes/<note>` removes one |
| `DELETE` | `/api/books/<id>` | remove a book, its notes and the library's copy of the PDF |
| `GET` / `POST` | `/api/books` | list PDFs, or add one as base64 |
| `GET` | `/api/books/<id>/file` | the PDF itself, with range requests |
| `PUT` | `/api/books/<id>` | any of `page`, `pages`, `title`, `author`, `status` |
| `GET` | `/api/sounds` | which sets of recordings are installed, and the events each covers |
| `POST` / `DELETE` | `/api/sounds/chesscom` | fetch chess.com's sounds into the library / remove them |
| `GET` | `/api/sounds/chesscom/<event>.mp3` | one of them |
| `GET` / `PUT` | `/api/settings/<key>` | preferences; secret keys are refused |
