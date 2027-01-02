# Puzzles

**Train → Puzzles** serves positions from real games out of the open lichess puzzle
database. The first visit offers a download of 50,000, 300,000 or a million puzzles. After
that everything runs offline.

- Puzzles are picked near **your rating**, which starts at 1800, or at the level you
  chose under [what you already know](training-plan.md#what-you-already-know), and moves quickly at first.
  **Difficulty** shifts the pick up or down.
- **Theme** limits them to one idea, such as forks, pins or rook endings.
- Mates in one, and themes you have left out, appear only when you choose them here.
- Only your first answer counts. After a miss you can keep trying, ask for the solution, or
  come back later with **Retry a missed one**. Solving
  with a hint leaves your rating where it was.
- **Your weakest themes** lists the ideas you miss most, once there are enough attempts to say.
- **Analyse** opens the puzzle on the analysis board with its solution.

## From my games

Caissa looks through your own games for moments where one move was clearly best and you played
another, and turns each into a puzzle. Choose how many games to look through. Games with evaluations
are quick; Stockfish reads the rest in the background. A solved puzzle comes back after 3, 9 and 27
days, and a missed one the next day.

## Puzzle Rush

As many puzzles as you can solve in three minutes, five minutes, or with no clock at all. They start
easy and get steadily harder, and three misses end the run. Rush does not change your puzzle rating.
The ones you missed are listed at the end.

## Elsewhere

Chess Tempo and your own problem sets are further down the same page.

The puzzles are kept in `puzzles.sqlite3` in your library folder. The file can be deleted to
free the space, but your puzzle rating and history are in it too.
