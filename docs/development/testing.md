# Testing

Nothing here needs the network, and nothing touches your real library — every suite runs
against a temporary one.

## The Python suite

```powershell
uv run python -m unittest discover -s tests -p "test_*.py"
```

| File | Covers |
| --- | --- |
| `test_backend.py` | the library, importing, search, collections |
| `test_workbench.py` | every API route the workspace calls |
| `test_workspace.py` | filters, sorting, deletion previews, import batches |
| `test_storage.py` | storage relocation and restart persistence |
| `test_chess.py` | the Python rules engine on the five standard perft positions |
| `test_facelift.py` | combined sorts, bulk actions, duplicates, material search, account sync, puzzles |
| `test_training_plan.py` | the plan and its sessions, the week, titles, what is known, chess.com accounts and sounds, concept sets, engine updates, the guided database |
| `test_lessons.py` | live lessons: who may do what, hidden moves, limits, the hosted copies |
| `test_coach.py` | repertoire gaps, the weekly summary, backup and restore |
| `test_training.py` | master games, suggestions, goals and streaks, study sync, books, own puzzles, rush, prep plan |
| `test_library_tools.py` | books, the opening book, position library |
| `test_facts_matching.py` | Wikipedia matching, including what it refuses to claim |
| `test_analysis_quality.py` | annotation judgments |
| `test_progress.py` | cumulative streamed-import counts, unknown totals, and reset for the next finite import |
| `test_scouting.py` | player reports, evaluation and clock extraction, opening transpositions, cache invalidation and retests |
| `test_repertoire_and_kinds.py` | repertoire import, collection kinds, the lichess account, engine and sensor statistics |
| `test_chessbase.py` | ChessBase encodings, tags, filters and sorts |
| `test_collection_links.py` | games shelved in several collections, and the routes that manage them |
| `test_autoimport.py` | the lichess game watcher: settings, windows, failures and teardown |
| `test_openingtree.py` | the explorer: player perspective, filters, trends and weakest-line collapsing |
| `test_kept_counts.py` | trigger-kept player and position-index counts against a fresh recount after every kind of change |
| `test_fetch_stockfish.py` | picking and unpacking the right engine build for each platform |

## The JavaScript rules engine

```powershell
powershell -File tests\run.ps1
```

Runs under Windows Script Host — no Node needed. Perft on the standard positions, SAN
round-trips, and a legality check of every stored opening, endgame and study.

## Browser regressions

These drive a real Edge through Playwright:

Playwright arrives with `uv sync`; the browser itself is the Edge you already have.

```powershell
uv run python tests\workbench_browser.py
uv run python tests\sounds_browser.py
uv run python tests\autoimport_browser.py
uv run python tests\explorer_browser.py
uv run python tests\deploy_browser.py
uv run python tests\analysis_quality_browser.py
uv run python tests\facelift_browser.py
uv run python tests\training_browser.py
uv run python tests\coach_browser.py
uv run python tests\imports_browser.py
uv run python tests\plan_browser.py
uv run python tests\lesson_browser.py
```

`workbench_browser.py` checks board rendering against the rules engine, navigation,
shapes, panel layout and persistence, the live engine and its telemetry grid, the
five-colour line palette, tablebase UI, annotation round-trips, import undo, filtered
deletion, and the two smoke pages.

`imports_browser.py` covers import progress, waiting imports and the token offer.

`plan_browser.py` starts from an empty library: setting up, the short tour, page help, the plan, a session,
concepts, and adding a database from a stand-in Downloads folder.

`lesson_browser.py` holds a whole lesson between Caissa and a second browser on the hosted page.

`coach_browser.py` covers repertoire gaps, the weekly summary, playing from a position, and backups.

`training_browser.py` walks Home, the tour of every page, quick search, master games, the reader's own
opening tree, books, Puzzle Rush, an endgame and study sync.

`facelift_browser.py` checks the scrolling game list, sorts, chips, selection and keyboard,
the evaluation graph and accuracy, learning from mistakes, a puzzle, an account sync with
the network stubbed out, and that every page opens in the same frame.

`workbench_browser.py` also runs `progress_browser_checks.py`: simulated import and indexing jobs
verify unknown-total states, measured percentages, simultaneous corner cards,
continued updates across tab changes, completion, errors, and dismissal.

`uv run python tests/scouting_browser.py` checks Player lab reports, printable
prep sheets, Stockfish practice, keyboard board access and the experimental
visualization rating against a temporary library.

`autoimport_browser.py` drives the auto-import card with lichess stubbed out: the card
appears only once an account is connected, settings persist without a save button, a
check really imports, a second check imports nothing, the run is undoable, and switching
off — or forgetting the token — stops the watcher.

`explorer_browser.py` indexes a small collection and drives the explorer: it opens on
the collection tree, the score follows the named player rather than White, clicking a
move walks the tree and the breadcrumb walks back, the filters narrow it, the trend is
per year, and the weakest list names the line that cost the points.

`deploy_browser.py` starts `deploy/serve.py` as its own process with the repository
kept off the path, so it fails if the download page ever grows a dependency on the
application. It checks that each platform is offered its own build, that the asset names
match what the release workflow produces, and that the folder stays small.

`sounds_browser.py` checks the sound catalogue against what is actually on disk, that
every file it claims is served as audio, that no set borrows from
another, that choosing a set plays it, and that chess.com's set arrives whole or not at all.

## Smoke pages

With `py server.py` running:

- <http://localhost:8000/tests/workspace-smoke.html> — opens every module, plays a move,
  walks the context tabs, reports uncaught errors
- <http://localhost:8000/tests/smoke.html> — mounts every training level and pokes it
- <http://localhost:8000/tests/visual.html> — board renderer preview

Headless:

```powershell
msedge --headless=new --virtual-time-budget=30000 --dump-dom `
  http://localhost:8000/tests/workspace-smoke.html
```

## The built executable

```powershell
uv run python tests\check_bundle.py
```

Starts `dist/Caissa/Caissa.exe` against a temporary library, checks it comes up with an
empty library, and verifies the bundled assets match the sources byte for byte.
