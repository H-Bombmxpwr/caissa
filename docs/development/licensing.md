# Licensing and credits

Bundling Stockfish (GPLv3) and the cburnett piece set (GPLv2+) makes this application
**GPLv3**.

## Bundled software

- [Stockfish](https://github.com/official-stockfish/Stockfish) — the engine, GPLv3.
- [lichess](https://lichess.org) — piece sets, sound sets, the game export API and the
  endgame tablebase. Board interaction is informed by
  [Chessground](https://github.com/lichess-org/chessground).
- Opening names and lines from
  [lichess chess-openings](https://github.com/lichess-org/chess-openings), CC0.

## Piece sets

Credited one by one in `assets/piece/CREDITS.md`, alongside the upstream
`assets/piece/LICHESS-COPYING.md` and the bundled licence texts. `py tools/fetch_pieces.py`
refreshes them.

Two carry conditions worth knowing before you redistribute this repository:

- **Alpha** (Eric Bentzen) — free for personal, non-commercial use only.
- **Maestro** (sadsnake1) — CC BY-NC-SA 4.0.

Cburnett, Merida, Chessnut, Fantasy, Celtic, Spatial and Rhos are free software or
public domain.

## Sound sets

Credited in `assets/sound/CREDITS.md`, taken from lila's own `COPYING.md`.

| Set | Author | Licence |
| --- | --- | --- |
| standard, robot, woodland | the lila authors | AGPLv3+ |
| piano, sfx, futuristic, nes | Enigmahack | AGPLv3+ |
| lisp | EdinburghCollective | CC BY-NC-SA 4.0 |

> **Take care**
>
> **chess.com's sounds are not redistributable.** They are proprietary, and nothing in this
> repository ships them. **Settings → Sound → Add chess.com's sounds** fetches them into the reader's own
> library, for their own use. They are left out of backups. Do not pass them on.

The **Wood** and **Soft tones** sets are synthesized in `js/sounds.js` and are part of this project.

## The lesson page

`deploy/` serves copies of Caissa's own GPLv3 files to the browser, unminified, along with the Cburnett pieces.
The source is this repository.

## Master games

Player archives are downloaded on request from [PGN Mentor](https://www.pgnmentor.com/files.html), which
offers them free of charge. Caissa does not include or redistribute them.

## Puzzles

The puzzle set is downloaded on request from the [lichess open database](https://database.lichess.org/#puzzles),
released under CC0. It is not part of the repository or of any build.

## Services used, not copied

- **Chess Tempo** — tactics, used through their own site in an embedded window.
- **Wikipedia** — summaries on the Facts tab, quoted with links to the source.
- **The Week in Chess** and **PGN Mentor** — freely published PGN collections, downloaded
  on request.

## Exercises

The blindfold curriculum follows AdviceCabinet's *7 Levels of Blindfold Chess Exercises
for Everyone*.
