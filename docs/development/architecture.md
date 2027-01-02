# Architecture

## The shape of it

```{mermaid}
flowchart LR
    W[desktop.py<br/>pywebview window] --> S
    B[browser] --> S[server.py<br/>static files + JSON API]
    S --> A[backend.api<br/>routes]
    A --> L[backend.store<br/>PGN files + SQLite index]
    A --> E[backend.engine<br/>Stockfish over UCI]
    A --> St[backend.study<br/>position index]
    A --> Li[backend.lichess<br/>throttled client]
    L --> D[(library.db)]
    L --> P[(collections/*.pgn)]
```

Two entry points, one server. `desktop.py` opens a native Edge WebView2 window;
`server.py` serves the same application over plain HTTP. There is no build step, no
bundler and no framework: the browser loads the files as they are written.

## Where the chess rules live

Twice, on purpose.

- **`js/engine.js`** is the real one. It runs in the browser, does legality, SAN,
  variations and the move tree, and is perft-verified on the five standard positions.
- **`backend/chess.py`** is a second implementation for the things the server must do
  alone: hashing positions for the index, validating a FEN, and replaying a repertoire
  PGN. It is perft-verified against the same positions.

Splitting PGN, reading tags and pulling out the main line are text operations. The server
needs the rules during an import only to name the opening of a game whose file does not, so
`Chess.move` looks up the one move a SAN names instead of listing every legal move.

## Concurrency

- **One write lock** over the library. SQLite handles readers; the lock serialises the
  writers.
- **One connection per thread**, through `threading.local`.
- **Two engine processes**: a long-lived one for batch annotation, and a dedicated one
  for live analysis, so annotating a game cannot stall the arrows on the board.
- **One throttled queue** for lichess, with a shared cooldown after a `429`. The browser
  can ask as often as it likes.
- **Background threads** for indexing, annotation, the masters crawler and sensor
  polling. Each publishes progress through a status endpoint rather than holding a
  request open.

## The front end

`js/workspace.js` is the workbench: modules, the analysis board, panels, dialogs. It is
plain DOM built through a small `h()` helper, with no virtual DOM and no reactivity
system — state changes call a render function.

| File | What it is |
| --- | --- |
| `board.js` | the board: transforms, dragging, shapes, blindfold modes |
| `engine.js` | chess rules in the browser |
| `pgn.js` | PGN reading with variations |
| `notation.js` | the two notation layouts |
| `games.js` | the game list: only the visible rows exist, pages are fetched as they come near |
| `review.js` | evaluation graph, accuracy, learning from mistakes |
| `puzzles.js`, `rush.js` | rated puzzles, and the rush and own-games modes |
| `endgames.js` | endgame practice, judged by the tablebase |
| `home.js` | Today, goals, streak and the progress charts |
| `setup.js` | Set up: the engine, puzzles, the master database and your account |
| `plan.js` | the week, the title ladders, the training plan, and the bar that walks through a session |
| `concepts.js` | concept sets and the board that trains them |
| `positions.js` | Position search: its page, and the strip other pages show when games are missing |
| `known.js` | what the reader already knows and is not asked to train |
| `lesson.js` | the live lesson board; `tools/sync_lesson.py` copies it to `deploy/` |
| `coach-room.js` | the Lessons page: start, invite, share from the library |
| `account.js` | your accounts and their sync status in the top bar |
| `coach.js` | repertoire gaps, the weekly summary and the backup card |
| `mentor.js` | the master-games and lichess-studies cards |
| `books.js` | the bookshelf and reader |
| `guide.js` | the tours, help for each page, the Help page and quick search |
| `library-tools.js` | PDF reader, opening book, position library |
| `sounds.js` | sets of recordings, the two synthesized sets, and the sound settings |
| `app.js`, `drills/l1..l7.js` | the blindfold trainer |

## Live lessons

`deploy/lessons.py` holds the rooms, and `deploy/serve.py` serves them beside the download page. A room has two
keys, one for the coach and one for the student. The server decides what each may do and, during a question,
what the student is sent. It checks the shape of moves but not the rules; each browser does that. Pages wait on
a long poll, so a change shows at once. Everything is in memory, so there must be exactly one process.

The lesson page is a copy of files in `js/` and `css/`. After changing one, run `python tools/sync_lesson.py`.
`test_lessons.py` fails when the copies are out of date.

## Design rules worth keeping

**PGN is the format, not an export.** Games are stored as the text they arrived as. The
database is an index over that text and can be rebuilt from it.

**A missing reading is reported as missing.** The telemetry panel labels a sensor the
machine will not publish rather than estimating it. The same rule applies to Wikipedia
facts and to opening names.

**Destructive things preview first.** Bulk deletion shows the count, a sample and the
filters, and confirms against row identity so a concurrent import cannot widen it.

**Network work happens on the server.** One process, one queue, one place to handle rate
limiting, and one place where a token can be kept out of the page.
