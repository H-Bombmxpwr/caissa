/* Endgames to play out against the computer. Every goal was checked with the lichess
   tablebase (tools/check_endgames.py), so "win" and "draw" are facts, not opinions. */
window.ENDGAME_PRACTICE = [
  // Mates
  ['q-mate','Mates','Queen and king','4k3/8/8/8/8/8/3Q4/4K3 w - - 0 1','win','Take squares away with the queen a knight’s move from the king, then bring your own king. Beware of stalemate.'],
  ['r-mate','Mates','Rook and king','8/8/8/4k3/8/8/8/R3K3 w - - 0 1','win','Cut the king off along a rank or file, walk your king opposite it, and check when they face each other.'],
  ['2r-mate','Mates','Two rooks','4k3/8/8/8/8/8/8/RR2K3 w - - 0 1','win','One rook holds a rank while the other checks. When the king comes near, swing to the far side.'],
  ['bb-mate','Mates','Two bishops','4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1','win','Side by side, the bishops build a wall. Your king helps push the other into any corner.'],
  ['bn-mate','Mates','Bishop and knight','4k3/8/8/8/8/8/8/1NB1K3 w - - 0 1','win','Only a corner of the bishop’s colour works. Drive the king to the edge first, then along it.'],
  // Pawns
  ['opposition','Pawn endings','Take the opposition','4k3/8/4K3/4P3/8/8/8/8 w - - 0 1','win','With your king on the sixth rank ahead of the pawn, the pawn gets through whoever is to move.'],
  ['king-first','Pawn endings','The king leads','4k3/8/8/8/8/4K3/4P3/8 w - - 0 1','win','Bring the king in front of the pawn before the pawn moves. Take the opposition when you can.'],
  ['hold-pawn','Pawn endings','Hold against a pawn','4k3/8/8/3KP3/8/8/8/8 b - - 0 1','draw','Stay in front of the pawn. When you must step back, step straight back.'],
  ['square','Pawn endings','Catch the pawn','8/8/8/7P/3k4/8/8/K7 b - - 0 1','draw','Draw the square from the pawn to its last rank. Step inside it and you catch the pawn.'],
  ['outside','Pawn endings','Outside passed pawn','8/8/4kp2/6p1/P5P1/4KP2/8/8 w - - 0 1','win','The far pawn drags their king away while yours collects the others.'],
  // Rooks
  ['lucena','Rook endings','Lucena: build a bridge','3K4/3P1k2/8/8/8/8/r7/4R3 w - - 0 1','win','Rook to the fourth rank, walk the king out, and block the checks with the rook.'],
  ['philidor','Rook endings','Philidor: hold the third rank','8/4k3/r7/3KP3/8/8/8/7R b - - 0 1','draw','Keep the rook on the sixth rank until the pawn steps onto it, then check from far behind.'],
  ['rook-behind','Rook endings','Rook against pawn','8/8/8/8/1kp5/8/6K1/R7 w - - 0 1','win','Time matters: bring the king across and attack the pawn from behind.'],
  ['back-rank','Rook endings','Passive defence','6k1/8/6K1/6P1/8/8/r7/1R6 b - - 0 1','draw','Against a knight’s pawn the back rank holds. Keep the rook there.'],
  ['vancura','Rook endings','Vancura: attack from the side','R7/6k1/P4r2/8/4K3/8/8/8 b - - 0 1','draw','Hit the rook’s pawn from the side so their rook can never leave the corner, and check when the king comes near.'],
  // Queens
  ['q-vs-p','Queen endings','Stop the central pawn','7K/8/8/8/8/8/3pk3/6Q1 w - - 0 1','win','Check until the king must stand in front of its pawn, then bring your king one step closer. Repeat.'],
  ['q-rookpawn','Queen endings','Draw with the rook’s pawn','7K/8/8/8/1Q6/8/p7/1k6 b - - 0 1','draw','Go into the corner in front of your own pawn: if they take your last move away, it is stalemate.'],
  ['q-vs-r','Queen endings','Queen against rook','8/8/2r5/8/1k6/8/8/1K1Q4 w - - 0 1','win','Push the king to the edge and leave the rook no safe square beside it. A long, hard win.'],
  // Minor pieces
  ['wrong-bishop','Minor pieces','The wrong bishop','7k/8/8/8/8/5B2/7P/7K b - - 0 1','draw','The bishop cannot cover the corner the pawn queens on. Reach it and stay.'],
  ['opposite','Minor pieces','Opposite bishops','8/2b5/3k4/3P4/3KP3/8/8/5B2 b - - 0 1','draw','Blockade on the squares their bishop can never touch.'],
  ['n-vs-p','Minor pieces','Knight holds a pawn','8/2P5/1K6/8/4n3/8/8/6k1 b - - 0 1','draw','The pawn is one step from queening. Find the square from which the knight can still take the new queen.'],
];
