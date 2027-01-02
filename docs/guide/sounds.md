# Move sounds

**Settings → Sound.** Choose a set and it plays you a short sample: a move, a reply, a capture and a check.

| Set | Where it comes from |
| --- | --- |
| **Off** | silence |
| **Wood**, **Soft tones** | made by Caissa as it plays, so there are no files |
| **Lichess**, **Piano** | recordings from lichess, included |
| **Chess.com** | fetched from chess.com when you ask for it |

**Volume** is one slider for everything. Four switches say what makes a sound: moves, checks, checkmate, and
moves that are not allowed.

The same settings apply to every moving board: analysis, the explorer, drills, the computer, lessons and
blindfold exercises. Going back through a game, or jumping around in it, plays the plain move sound.

Sets never borrow from each other. Lichess has no recording for a check, so a check there sounds like a move,
as it does on lichess. Only when a set has nothing suitable does Caissa make the sound itself.

## Chess.com's sounds

**Add chess.com's sounds** downloads them from chess.com to your library, in `sounds/chesscom/`. They belong
to chess.com. They are not part of Caissa, and they are left out of backups and of every build.
**Remove chess.com's sounds** deletes them.

## More sounds

**More sounds** holds lichess's novelty sets, and **Use your own files**, which replaces any single sound in
the set you have chosen. A file can be up to 1 MB. **Use the set's sound** puts the original back.

## Running from source

`python tools/fetch_sounds.py` fetches the lichess sets into `assets/sound/`, and `--only piano standard`
limits it. Authors and licences are in `assets/sound/CREDITS.md`.
