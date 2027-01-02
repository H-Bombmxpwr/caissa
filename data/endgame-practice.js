/* Endgames to play out against the computer, for players who already have the basics. Every
   goal was checked with the lichess tablebase (tools/check_endgames.py), so "win" and "draw"
   are facts, not opinions. backend/known.py holds the strength each one belongs to. */
window.ENDGAME_PRACTICE = [
  // Pawns
  ['triangle','Pawn endings','Lose a move','2k5/8/p1P5/P2K4/8/8/8/8 w - - 0 1','win','The same position with Black to move is lost for Black. Your king has a triangle to walk in; theirs does not.'],
  ['reti','Pawn endings','Réti: two aims at once','7K/8/k1P5/7p/8/8/8/8 w - - 0 1','draw','You are too late for both jobs, so walk the diagonal that does a little of each.'],
  // Rooks
  ['lucena','Rook endings','Lucena: build a bridge','3K4/3P1k2/8/8/8/8/r7/4R3 w - - 0 1','win','Rook to the fourth rank, walk the king out, and block the checks with the rook.'],
  ['philidor','Rook endings','Philidor: hold the third rank','8/4k3/r7/3KP3/8/8/8/7R b - - 0 1','draw','Keep the rook on the sixth rank until the pawn steps onto it, then check from far behind.'],
  ['back-rank','Rook endings','Passive defence','6k1/8/6K1/6P1/8/8/r7/1R6 b - - 0 1','draw','Against a knight’s pawn the back rank holds. Keep the rook there.'],
  ['short-side','Rook endings','King to the short side','8/4R1k1/3K4/4P3/8/8/8/r7 b - - 0 1','draw','Your king belongs on the short side of the pawn, so that your rook has room to check from the long one.'],
  ['rook-behind','Rook endings','Rook against pawn','8/8/8/8/1kp5/8/6K1/R7 w - - 0 1','win','Time matters: bring the king across and attack the pawn from behind.'],
  ['two-pawns','Rook endings','Two pawns beat a rook','8/8/8/8/5k2/1pp5/8/1R4K1 b - - 0 1','win','Side by side on the sixth, the pawns need no king. Choose which one to push.'],
  ['vancura','Rook endings','Vancura: attack from the side','R7/6k1/P4r2/8/4K3/8/8/8 b - - 0 1','draw','Hit the rook’s pawn from the side so their rook can never leave the corner, and check when the king comes near.'],
  ['frontal','Rook endings','Frontal defence','3r4/8/5k2/8/2KP4/8/8/4R3 b - - 0 1','draw','The pawn is not past the middle, so check from in front before the king finds shelter.'],
  ['f-and-h','Rook endings','Hold against f- and h-pawns','8/5k2/R7/5PKP/8/8/8/1r6 b - - 0 1','draw','Two extra pawns and still a draw. Stay active: check from behind, and do not let your king be shut on the back rank.'],
  // Rook against a piece, and with one
  ['r-vs-b','Rook and minor piece','Bishop holds a rook','k7/8/1K6/8/8/8/3b4/7R b - - 0 1','draw','The safe corner is the one your bishop does not control. There, a pin on the back rank ends in stalemate.'],
  ['r-vs-n','Rook and minor piece','Knight holds a rook','3k4/3n4/3K4/8/8/8/8/7R b - - 0 1','draw','Keep the knight beside the king. The two lose only when they are driven apart.'],
  ['second-rank','Rook and minor piece','Second-rank defence','8/1r4k1/8/5KB1/8/8/8/7R b - - 0 1','draw','Rook and king on the same rank near the edge. Leave it only for a check or to answer a threat of mate.'],
  ['rb-philidor','Rook and minor piece','Philidor’s rook and bishop','3k4/4r3/3K4/3B4/8/8/8/5R2 w - - 0 1','win','Force the rook onto a worse square with checks and waiting moves. Only one first move wins.'],
  // Minor pieces
  ['opposite','Minor pieces','Opposite bishops: blockade','8/2b5/3k4/3P4/3KP3/8/8/5B2 b - - 0 1','draw','Blockade on the squares their bishop can never touch.'],
  ['far-pawns','Minor pieces','Opposite bishops: far apart','8/3k4/8/1bP2K1P/3B4/8/8/8 w - - 0 1','win','King and bishop cannot guard two fronts that are this far apart.'],
  ['same-bishop','Minor pieces','Bishop and pawn against bishop','1K6/1P6/2k5/8/8/8/5B1b/8 w - - 0 1','win','Shut their bishop out of the long diagonal, then find a waiting move.'],
  ['n-vs-p','Minor pieces','Knight holds a pawn','8/2P5/1K6/8/4n3/8/8/6k1 b - - 0 1','draw','The pawn is one step from queening. Find the square from which the knight can still take the new queen.'],
  ['bn-mate','Minor pieces','Bishop and knight mate','4k3/8/8/8/8/8/8/1NB1K3 w - - 0 1','win','Only a corner of the bishop’s colour works. Drive the king to the edge first, then along it.'],
  // Queens
  ['q-vs-r','Queen endings','Queen against rook','8/8/2r5/8/1k6/8/8/1K1Q4 w - - 0 1','win','Push the king to the edge and leave the rook no safe square beside it. A long, hard win.'],
  ['q-pawn','Queen endings','Queen and knight’s pawn','6K1/6P1/8/8/5Q2/8/q7/k7 w - - 0 1','win','Hide from the checks by moving towards their king’s rank or file, so that your queen can answer check with check.'],
];
