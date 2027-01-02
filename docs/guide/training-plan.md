# Setting up and training

## Set up

**Set up** lists what Caissa needs to be at its best, with one button for each piece. Today links to it
until the essentials are there, and **Help → Set up Caissa** opens it at any time.

| Step | What the button does |
| --- | --- |
| **Your games** | connects lichess, chess.com or both, and keeps new games arriving |
| **Puzzles** | downloads 50,000 rated puzzles, about 16 MB |
| **Stockfish** | says which version you have, and looks for a newer one |
| **Master games database** | walks you through a free database of games between players over 2400 |
| **Position search** | finishes reading any games that cannot be found by position yet |

### Updating Stockfish

Caissa comes with an engine. **Check for an update** asks GitHub for the latest Stockfish release, and
**Update** downloads it. The file must match the checksum published with the release, and the new engine
must answer before Caissa switches to it. Otherwise the one you have stays. It is kept in `engine/` inside
your library, so an update to Caissa does not undo it. An engine chosen with `STOCKFISH_PATH` is left alone.

### The master games database

[Lumbra's GigaBase](https://lumbrasgigabase.com/) is free for personal use, under a licence each person has
to accept. So Caissa opens the page and you download the file:

1. Choose **Show me how**, then **Open the download page**.
2. Under PGN files, choose **OTB Elite, ELO > 2400** and accept the licence.
3. Leave the file in your Downloads folder. It appears in Caissa when it has finished. Choose **Add this one**.

Caissa unpacks it into `reference/` and [attaches](reference-base.md) it. The file in Downloads is not
touched, and you can delete it afterwards. `.7z`, `.zip` and `.pgn` files all work. A `.7z` needs the `tar`
that comes with macOS and Windows 11. On other systems, unpack it first and add the `.pgn`.

## Your week

**Plan my week** on the Training plan page sets the days you train, for how long, and what each session is
about: your weak spots, calculation, openings, endgames, model games, reviewing your games, a long game, or a
lesson. **Start from a typical week** fills in five sessions to adjust.

Today opens with what is planned for the day. **Move** puts a session on another day of the week, and a missed
one can be moved, skipped or marked as done. A session ticks itself off once you have trained, and a planned
long game does when a slow game from that day arrives. Days with nothing planned do not break your streak.

## Your road to a title

Add your rating after each event, US Chess or FIDE. Two ladders show how far the next title is.

| US Chess | Rating | FIDE | Rating |
| --- | --- | --- | --- |
| Expert | 2000 | Candidate Master | 2200 |
| National Master | 2200 | FIDE Master | 2300 |
| Senior Master | 2400 | International Master | 2400 and three norms |
| | | Grandmaster | 2500 and three norms |

Norms are ticked by hand. The ladders show the usual route. Each federation has further rules, and Caissa does
not look your rating up.

**The work on the way** has four stages, for 2000, 2200, 2300 and 2400, with milestones in practice: puzzles,
endings, repertoire lines and games reviewed. They are goals to work with, not a rating estimate.

## What you already know

Choose a level, 2000, 2200 or 2400, and the endings players at that level usually know stay out of your
sessions. Then adjust anything by hand: endings, puzzle themes, and concepts or single positions in them.
**I know this** on the Endgames and Concepts pages does the same. Whatever is left out counts as done on your
path, and one click brings it back. Mates in one are always left out of mixed puzzles.

The levels are Caissa's own judgement of what is usually known, so check the list once.

## Training plan

**Home → Training plan** reads your slow games, rapid and longer, and your over-the-board ones. Blitz and
bullet are left out. It uses the newest sixty.

**Where your points go** adds up the winning chances you gave away, per game, in five areas:

| Area | What counts |
| --- | --- |
| Punishing mistakes | your opponent had just gone wrong, and you let it pass |
| Winning won games | you were already clearly winning |
| Openings | your first ten moves |
| Middlegame decisions | moves 11 to 30 |
| Late-game technique | after move 30 |

Only games with engine evaluations count. **Read them** has Stockfish read the others in the background.
The bars say where points are lost. They are not a rating estimate, and following the plan does not promise
a rating.

### Tournament games

Games in a lichess study have no player names, so Caissa cannot know they are yours. If the same name keeps
coming back in the chapter titles, as in *Robin - Alex* and *Max vs Robin*, the plan asks whether those
studies are your tournaments. **Add a tournament game** takes the moves from a score sheet.

### A session

Say how many minutes you have and choose **Start training**. The costliest area comes first. Then come a
concept that is due, a slow game to review, and your other areas in turn. A bar at the top says which
exercise you are on and why, and counts as you work. **Next** moves on at any time and **Stop** ends it.
What you did still counts for the day.

*Win it this time* puts you back in a position you were winning and did not win, against Stockfish at full
strength. It counts when you win it.

(concepts)=
## Concepts

**Train → Concepts** turns studies into exercises grouped by the idea they teach. **Make a set from a
study** sorts the chapters by what is on the board: pawn endings, endgames, middlegames, openings and whole
games. The study is not changed.

Play the move you would choose. If it is as good as the answer, Caissa says so and asks you to look for the
move that shows the idea. Solved positions come back after 3, 9 and 27 days, and missed ones the next day.
**I know this** leaves out a position or a whole concept.

A set is one JSON file in `packs/` inside your library, so you can write your own groups, questions and notes:

```json
{
  "title": "My ideas",
  "by": "A friend",
  "concepts": [{
    "title": "Trap the piece",
    "idea": "Count its squares instead of chasing it.",
    "items": [{
      "chapter": "https://lichess.org/study/abcdefgh/ijklmnop",
      "ply": 0,
      "title": "The corner",
      "ask": "White to move and win.",
      "task": "move",
      "answers": ["b4c2"],
      "note": "Every square it has runs into a fork."
    }]
  }]
}
```

`chapter` names a lichess chapter you have imported; `game` takes a game number instead. `ply` is how many
half-moves have been played. With no `answers`, Stockfish judges. `"task": "read"` is for a game to play
through. A chapter you do not have is counted and left out.
