# The game database

## Collections, and what they hold

Every game belongs to exactly one collection, and every collection has a **kind**:

| Kind | Holds | Shown in the database by default |
| --- | --- | --- |
| `games` | games that were played | yes |
| `studies` | saved study positions and analysis | no |
| `openings` | imported opening trees and repertoire PGNs | no |

This is the answer to a problem that grows quietly: a database that mixes twelve
thousand played games with two hundred saved positions and a repertoire tree is no
longer a database of games. So the **Content** dropdown at the top of the database
defaults to **Games**, and the other two kinds stay out of the way.

They are not hidden, only filed. Choose **Study positions**, **Opening trees** or
**Everything in the library** from that dropdown and they are listed like anything else,
with every filter still working. The position index in the analysis board searches all
three regardless of the dropdown, so a position you saved in a study is still found when
you reach it on the board.

A collection's kind is set when it is created and never changes afterwards. Importing
into an existing collection cannot move somebody's games out of the database behind
their back.

## One game, several collections

A game belongs to the collection it was imported into, and can be listed by others as
well. Importing a game the library already holds used to count it as a duplicate and drop
it, which quietly lost the fact that it belonged in both places. Now it is **linked**
instead: the same single row of PGN, shelved twice.

Wherever a game is shown, so are its collections. The database has a **Collections**
column — a game on more than one shelf shows the first name and a `+n`, with the full
list on hover — and the preview panel and the analysis board's **Game tags** panel both
list them.

**Collections…** on the preview, or **Add to another collection** in analysis, opens the
dialog that manages them. Adding links the game; unlinking removes it from that shelf.
The collection a game was imported into is its owner and cannot be unlinked — that is a
move, not a link.

> **Deleting a collection cannot destroy a shared game**
>
> If you delete a collection that owns a game another collection also holds, the game is
> handed to that other collection rather than deleted with the rest. Only games nothing
> else holds go.

An import now reports `linked` alongside `added`, `duplicates` and `skipped`, so
"0 added, 14 linked" tells you the games were already there and are now on this shelf too.

## Renaming a collection

**Study folders → All collections →** the row's ⋯ **→ Rename.** A collection's name is also the name of the
folder its PGN lives in, so renaming moves that folder and rewrites the games' stored
paths together — the games stay readable, and their study folder manifest is rewritten to
match. Nothing else changes: links, position indexes and review history all survive.

A name another collection already uses is refused rather than merging the two. If the
destination folder somehow already exists on disk, the files are left where they are; the
games still read correctly from the old folder and only new imports land under the new
name.

## Searching

The search box matches players, event, opening, ECO, annotator, site, team, source
publication and variation name. Every word you type must match somewhere, so
`karpov najdorf` finds Karpov's Najdorfs rather than everything by either name.

> **On a very large library the box narrows what it reads**
>
> Past about two hundred thousand games, matching a word anywhere inside eleven columns
> means reading every row — around forty seconds on ten million games. So above that
> size the box matches players, tournaments and ECO codes **from the start** of the
> value, while opening names still match anywhere inside. A forename, or a word from
> the middle of a tournament's name, then needs the matching field in **Filters**,
> which always searches anywhere. Below that size nothing changes.

Each filter in force is shown as a chip above the list; click one to drop it.

**Filters** opens the full form. Every field narrows the same search, and they combine:

- **Player**, with colour and outcome read from the player you name. "Fischer, as
  White, who won" is three fields, not a special search.
- **Opening**, which fills in the ECO range that opening covers *in your own library* —
  so it finds the same openings in PGNs that carry no opening name at all.
- **ECO from / through**, rating bounds for either or each player, dates played, dates
  added, game length in plies, tags, annotation status, and import source.
- **Time control**, also beside the search box: bullet, blitz, rapid, classical.
- **Position FEN**, which searches the position index rather than the tags.
- **Material**, such as `KRPP v KRP` or `R+2P vs R`, whichever side has which. It finds games
  where that balance stood on the board, not ones that passed through it in the middle of an
  exchange, and it covers balances of 18 men or fewer. It needs the same position index;
  games indexed before this search existed are read once more by **Position search**.
- The ChessBase tag block: team, player title, FIDE ID, event type, source publication,
  variation name, and the tournament's own date.

### Player names

ChessBase writes `Kasparov,Garry`; lichess writes `Kasparov, Garry`. Both spellings are
searched whichever way you type it, so you do not have to know which program produced
the file you are searching.

## Sorting

Click a column heading to sort by it and again to reverse it. **Shift-click** a second
heading to settle ties: White, then Shift-click Date, lists each player's games in date
order. The list is one continuous scroll, and it is where you left it when you come back
from a game.

| Sort | Order |
| --- | --- |
| Recently added | newest import first |
| Newest / oldest played | by the game's own date |
| Tournament date | by `EventDate`, falling back to the game date |
| Tournament name / Tournament and round | event, then round order |
| Highest rated | by the stronger of the two ratings |
| White player / Black player / Result / ECO / Opening / Annotator | alphabetical |
| Longest games | by ply count |

## Working on many games

Tick games with the box at the left of each row. **Shift-click** takes a range, and the box
in the heading takes every game the filters match, including those not on screen. The bar
that appears can tag them, add them to a collection, move them, export them as one PGN, or
delete them.

**Find duplicates**, in the ⋯ menu, looks for the same game saved more than once and lets
you choose what goes.

## Deleting games

**Delete matching games**, in the ⋯ beside the filters, removes everything the current
filters match. It always shows
a preview first: how many games, a sample of them, and the exact filter set in force.
Confirming deletes only rows whose identity still matches what the preview saw, so a
concurrent import cannot widen the deletion.

The index rows go; the PGN text on disk stays. Deleting a collection is the operation
that offers to remove files.

## Undoing an import

Every import is a batch. **Import & sync → Recent imports** lists them with the count each
added, and **Undo import** removes exactly those games — not duplicates that were
already in your library, and not games another import added to the same collection.

## Position search

**Games → Position search** shows how many of your games can be found by position. Caissa has to read
each game once before it can do that; other programs call it indexing. **Make all my games searchable**
reads everything that is left, and you can carry on working while it runs.

**Do it by itself** has one switch for games and one for studies, both on to begin with. Whatever you
import, sync or edit is then read a moment later, along with anything left over from before. A
collection with more than 20,000 games to read waits until you start it, because that takes a while.

Where games are missing, the database and the opening explorer say so and offer the same button.
**One collection at a time**, at the foot of the page, covers a single collection. An attached
[reference base](reference-base.md) is never included.

## What it does

Importing makes game headers and PGN searchable. Position search needs a separate
job: it reads each game's PGN, starts at its FEN (or the normal starting position),
and legally replays its main line. It records the starting position, every position
after a move, its game and ply, and the next SAN move in SQLite. The position key
uses piece placement, side to move, castling rights and legal en-passant availability;
move counters do not distinguish positions. This connects transpositions.

This powers exact-position search, local opening continuations and result counts,
example games, and the dated History view. It does **not** run Stockfish, evaluate
moves, download games, annotate your PGNs, or index PGN side variations. Repertoire
variation trees are a separate feature.

Indexing includes games owned by or linked into the chosen collection. Already indexed
games are skipped; saving an edited game invalidates its position rows, so the next
run picks it up again. Writes are committed in batches of 25 games. Completed
batches remain available if the app closes; the rest is read the next time it opens.

The first run can take time because every move is parsed and checked for legality.
Long games take longer than short ones. Progress counts games processed in this run,
including errors, rather than moves or seconds remaining. An invalid main line is
reported as an error and is not partially indexed. Original PGNs remain unchanged.

In **Study folders**, collections show **Searchable**, **Partly searchable** or **Not searchable yet**.
