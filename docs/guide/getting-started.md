# Getting started

## Install and run

The built app comes with Stockfish. Running from source, fetch it first. It is about 80 MB and is deliberately not stored in git:

```powershell
py tools\fetch_stockfish.py
```

Then install the dependencies and start the app. Caissa uses
[uv](https://docs.astral.sh/uv/); `uv sync` creates `.venv` and installs the exact
versions recorded in `uv.lock`, so you never create or activate an environment yourself:

```powershell
uv sync
uv run desktop.py
```

`uv sync --no-dev` installs only the two packages the application needs, without the
test, build and documentation tooling. If you would rather not install uv,
`py -m venv .venv` followed by `.venv\Scripts\python -m pip install pywebview psutil`
gets you the same runtime by hand.

`desktop.py` opens a native window (Edge WebView2 through pywebview). Other ways in:

| Command | What it does |
| --- | --- |
| `py desktop.py` | the app in its own window |
| `py desktop.py --browser` | the same app in your default browser |
| `py desktop.py --smoke` | start, check health, print paths, exit — useful in CI |
| `py server.py` | plain HTTP server on <http://localhost:8000>, no window |

Two optional fetches round out the install:

```powershell
py tools\fetch_sounds.py      # bundled lichess move sounds
py tools\fetch_pieces.py      # the alternative SVG piece sets
```

## Where your library lives

On Windows the library is `%APPDATA%\Caissa\library`, whether you launched from source
or from the built executable. It sits outside the application folder on purpose: you can
delete the app, download it again, and your games and settings are still there.

```
library/
  library.db          the SQLite index
  collections/        one folder per collection, each holding games.pgn
  reference/          large PGNs attached in place, never copied
  studies/            study folders, with a study.json manifest each
  books/              PDFs you have added
  master-archives/    player archives already downloaded; safe to delete
  packs/              concept sets
  engine/             a newer Stockfish, if you updated it in the app
  backups/            backups you have made
```

A good starting setup is your own games imported from Lichess, a large reference base
attached in `reference/`, and small collections cut out of that base for the openings you
actually study. [A reference base](reference-base.md) walks through it.

> **Important**
>
> `library.db` is an *index*, not the library. Every game is a run of bytes inside a
> `games.pgn` file, and the database only records where. If the index is lost you have
> lost search, not chess — re-import the PGN files and everything comes back.

Move the library somewhere else from **Settings → Storage folder**. The change takes
effect at the next launch, and the current library stays active until then.

## Backing up

**Settings → Library & storage → Make a backup** packs your games, repertoires, studies, books, goals and
puzzles into one file. **Save a copy** puts it wherever you like. Another disk is safest, because the
original stays in `backups` inside the library.

**Restore** checks a backup first and changes nothing until you close Caissa and open it again. The library
it replaces is kept beside it in a `before-restore-…` folder, which you can delete once you are happy.

Two things are left out: your lichess token, so a new computer has to connect again, and attached
reference databases. Copy those PGN files into `reference/` yourself.

## Your first session

Caissa opens on **Today** with **Get started**, which leads to [Set up](training-plan.md). To find your way
round by hand instead:

1. **Import something.** Go to **Games → Add games** and either choose a PGN file or paste
   one in. Name the collection first — it is required, because an unnamed pile of games
   is what makes a database hard to use later.
2. **Look at the list.** **All games** shows what you imported. Sort it,
   search it, and use **Filters** for anything more specific than the search box.
3. **Open a game.** Double-click a row. The analysis board opens with the moves, the
   engine panel and the context tabs.
4. **Turn on the engine.** Switch on **Live analysis**, or press `L`. Stockfish runs locally and the board
   draws an arrow per line, each in its own colour.
5. **Keep something.** Select the move you care about and choose **Add to repertoire**,
   or pin a note to the position from the **Study** tab.

## The pages

The bar at the top has four sections, **Home**, **Games**, **Analysis** and **Train**, with
**Settings** and **Find** (`⌘K` or `Ctrl+K`) at the right. The row beneath it lists the pages of the section you are in.

| Page | What it is for |
| --- | --- |
| **Today** | review your games, work on openings, study, and today's training |
| **Training plan** | where your slow games lose points, and sessions to win them back |
| **Progress** | rating, accuracy and results over time |
| **Help** | what every page does, and the guided tours |
| **All games** | every game, with search, filters, sorting and tools for many games at once |
| **Analysis board** | one game at a time: moves, engine, notes, context, panels |
| **Repertoire** | your opening lines, and the drills that rehearse them |
| **Master games** | one master's games in one opening, and large reference databases |
| **Opening explorer** | your own opening tree, any player's, or a reference database |
| **Scout a player** | a report on any player, with a game plan against them |
| **Add games** | accounts that stay up to date, other players' games, PGN, archives and web addresses |
| **Studies** | your lichess studies, and folders on disk for your collections |
| **Puzzles** | rated lichess puzzles, puzzles from your own games, and Puzzle Rush |
| **Concepts** | positions from your studies, grouped by the idea they teach |
| **Endgames** | theoretical endings played against perfect defence |
| **Lessons** | one live board shared with a coach |
| **Books** | your PDFs, with a board and notes beside the page |
| **Blindfold** | the seven-level visualisation trainer |
| **Settings** | board, pieces, sounds, storage, and your accounts |

## Working offline

Everything that matters works with no connection: your games, the engine, the bundled
opening book, your PDFs, and every blindfold exercise. Only these need the network, and
each says so when it cannot reach it:

- importing or syncing from lichess or chess.com
- downloading the puzzle set (once; solving is offline), a newer Stockfish or the master games database
- fetching a master's games
- the online opening explorer (Masters and rated games)
- the seven-piece endgame tablebase
- Wikipedia background on the **Facts** tab

Lookups you have already made are cached in your library, so yesterday's tablebase
answer is still there today.
