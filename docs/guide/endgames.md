# Endgames

**Train → Endgames** has twenty-one endings to play out, from the queen mate to queen against rook.
Each says whether to win or to hold the draw.

- Every move is checked with the lichess endgame tablebase, which knows the exact result. A move that
  lets the win or the draw slip is taken back so you can look again.
- A win counts at checkmate, or in the other groups once the rest is a basic mate. A draw counts when
  the game ends or after fifteen moves of holding.
- A run with a hint or a slip does not count as solved. Play it again without help for the tick.

Offline, positions you have not seen before are judged by Stockfish instead, which can misread a
drawn position. The page says when that happens.
