/* Two more ways to solve: a race against the clock, and positions from your own games. */
(function () {
  'use strict';
  const MODES=[['3','3 minutes'],['5','5 minutes'],['survival','Survival']];
  // Plays one puzzle on a board: the opponent's moves, the check on yours, and the outcome.
  function solver(ctx,board,hooks){
    let puzzle=null,game=null,step=0,done=true,ticket=0,timer;
    const side=()=>puzzle.fen.split(' ')[1]==='w'?'b':'w';
    const place=(uci,quiet)=>{const m=game.move(uci);board.setPosition(game,quiet?{sound:false}:undefined);board.setLastMove([m.from,m.to]);return m;};
    const still=()=>board.setMovable({color:null,dests:null});
    function listen(){board.setMovable({color:side(),dests:game.destinationsMap(),onMove:(from,to)=>{
      if(game.get(from)?.type==='p'&&/[18]$/.test(to))ctx.promote(kind=>answer(from+to+kind));else answer(from+to);}});}
    function answer(uci){
      if(done)return;
      const mine=ticket,trial=new Chess(game.fen()),m=trial.move(uci);if(!m)return;
      board.setShapes([],{answer:true});
      if(uci!==puzzle.moves[step]&&!m.san.includes('#')){
        const last=board.lastMove;board.setPosition(trial);board.setLastMove([m.from,m.to]);still();
        if(hooks.wrong(m.san,puzzle)===false)return;
        timer=setTimeout(()=>{if(mine===ticket&&!done){board.setPosition(game,{sound:false});board.setLastMove(last);listen();}},600);return;
      }
      place(uci);step++;
      if(step>=puzzle.moves.length||m.san.includes('#')){done=true;still();hooks.solved(m.san,puzzle);return;}
      still();hooks.good?.(m.san);
      timer=setTimeout(()=>{if(mine===ticket&&!done){place(puzzle.moves[step++]);listen();}},hooks.pace||350);
    }
    return {
      set(next){const mine=++ticket;clearTimeout(timer);puzzle=next;game=new Chess(puzzle.fen);step=0;done=false;
        board.setShapes([],{answer:true});board.setOrientation(side());board.setPosition(game,{animate:false,sound:false});board.setLastMove(null);still();
        timer=setTimeout(()=>{if(mine===ticket){place(puzzle.moves[step++]);listen();}},hooks.pace||400);},
      hint(){if(step&&!done)board.setShapes([{square:puzzle.moves[step].slice(0,2),brand:'green'}],{answer:true});},
      show(){done=true;clearTimeout(timer);const mine=ticket;still();board.setPosition(game,{sound:false});
        (function play(){if(mine!==ticket||step>=puzzle.moves.length)return;place(puzzle.moves[step++]);timer=setTimeout(play,650);})();},
      stop(){ticket++;done=true;clearTimeout(timer);still();},side};
  }

  async function rush(body,ctx,data){
    const {h,api,button,analyzeFen}=ctx,holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false});ctx.setPreview(board);
    const panel=h('section.card.card-pad.puzzle-side');let closed=false,tick,best=data.rush||{};
    body.replaceChildren(h('div.computer-grid.puzzle-grid',[h('div',[holder]),h('div.section-stack',[panel])]));
    ctx.applyPrefs();ctx.resizeBoard(holder,'puzzleBoardSize',()=>360);board.setPosition(new Chess(),{animate:false,sound:false});
    function lobby(){
      panel.replaceChildren(h('h2',{text:'Puzzle Rush'}),h('p',{text:'Solve as many as you can. They start easy and keep getting harder. Three misses and it is over.'}),
        h('div.rush-modes',MODES.map(([id,name])=>h('button.rush-mode',{type:'button',onclick:()=>play(id).catch(e=>App.toast(e.message))},[h('strong',{text:name}),h('span.muted',{text:best[id]!=null?'Best '+best[id]:'No score yet'})]))),
        h('p.muted',{text:'Rush does not change your puzzle rating. Every puzzle you try counts towards today’s goal.'}));
    }
    async function play(mode){
      const {puzzles}=await api('puzzles/rush');if(closed)return;
      let at=0,score=0,top=0,over=false,tried=0;const missed=[],strikes=[];
      const clock=h('strong.rush-clock',{role:'timer'}),points=h('strong.rush-score',{text:'0'}),marks=h('div.rush-marks',{role:'status'}),turn=h('p.muted');
      const run=solver(ctx,board,{pace:260,
        wrong(san,p){tried++;missed.push(p);strikes.push('✗');draw();if(missed.length>=3){end('Three misses.');return false;}next(400);return false;},
        solved(san,p){tried++;score++;top=p.rating;strikes.push('✓');draw();next(180);}});
      const draw=()=>{points.textContent=score;marks.replaceChildren(...strikes.slice(-24).map(s=>h('i'+(s==='✗'?'.bad':''),{text:s})),h('span.visually-hidden',{text:score+' solved, '+missed.length+' missed'}));};
      function next(wait){if(over)return;setTimeout(()=>{if(over||closed)return;if(at>=puzzles.length)return end('You solved every puzzle in this run.');run.set(puzzles[at++]);turn.textContent='Find the best move for '+(run.side()==='w'?'White':'Black')+'.';},wait);}
      const started=Date.now(),limit=mode==='survival'?null:Number(mode)*60000,time=ms=>{const s=Math.max(0,Math.ceil(ms/1000));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');};
      const beat=()=>{const gone=Date.now()-started;clock.textContent=time(limit?limit-gone:gone);clock.classList.toggle('low',!!limit&&limit-gone<20000);if(limit&&gone>=limit)end('Time is up.');};
      async function end(why){if(over)return;over=true;clearInterval(tick);run.stop();
        const out=await api('puzzles/rush',{mode,score,tried,best_rating:top});if(closed)return;best=out.best;
        panel.replaceChildren(h('h2',{text:out.record?'A new best':'Rush over'}),h('p',{text:why}),h('div.rush-final',[h('strong',{text:score}),h('span.muted',{text:'solved'+(top?' · hardest rated '+top:'')+' · best '+(out.best[mode]??score)})]),
          ...(missed.length?[h('h3',{text:'The ones you missed'}),...missed.map(p=>h('div.next-row',[h('span',{text:'Rated '+p.rating}),button('Analyse',()=>analyzeFen(p.fen,p.moves))]))]:[]),
          h('div.toolbar',[button('Play again',()=>play(mode),'primary'),button('Change mode',lobby)]));}
      panel.replaceChildren(h('div.rush-head',[clock,h('div',[points,h('span.muted',{text:'solved'})])]),turn,marks,h('div.toolbar',[button('Stop here',()=>end('You stopped early.'),'quiet')]));
      clearInterval(tick);tick=setInterval(beat,200);beat();draw();next(0);
      stopRun=()=>{over=true;run.stop();};
    }
    let stopRun=()=>{};lobby();
    return ()=>{closed=true;clearInterval(tick);stopRun();};
  }

  async function mine(body,ctx){
    const {h,api,button,select,openGame,analyzeFen}=ctx;let closed=false,poll,status=await api('puzzles/mine'),puzzle=null,failed=false,hinted=false,solvedNow=false;
    const holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false});ctx.setPreview(board);
    const message=h('div.puzzle-message',{role:'status'}),controls=h('div.toolbar'),where=h('p.muted'),scan=h('section.card.card-pad'),boardBox=h('div',[holder]);
    const say=(tone,head,text)=>{message.dataset.tone=tone;message.replaceChildren(h('strong',{text:head}),h('p',{text}));};
    const run=solver(ctx,board,{
      wrong(san){say('bad',san===puzzle.played?san+' is what you played':san+' is not the move','Keep looking, or view the solution.');if(!failed){failed=true;record(false);}},
      good(){say('good','Best move','Keep going.');},
      solved(){solvedNow=true;say('good',failed?'Found it':'Solved',failed?'It comes back tomorrow.':hinted?'You used a hint, so it comes back tomorrow.':'It comes back later to make sure it stuck. In the game you played '+puzzle.played+'.');if(!failed)record(!hinted);buttons();}});
    const record=won=>api('puzzles/mine/result',{id:puzzle.id,won}).then(out=>{if(!closed){data=out;note();}}).catch(e=>App.toast(e.message));
    let data=null;const count=h('p.muted');
    const note=()=>{if(data)count.textContent=data.mine_due+' due · '+data.mine+' in all';};
    function buttons(){controls.replaceChildren(...(solvedNow?[button('Next puzzle',load,'primary')]:[button('Hint',()=>{hinted=true;run.hint();}),button('View the solution',()=>{run.show();if(!failed){failed=true;record(false);}solvedNow=true;say('shown','The solution','It comes back tomorrow.');buttons();},'quiet')]),
      button('Open the game',()=>openGame(puzzle.game_id,puzzle.ply),'quiet'),button('Remove',async()=>{data=await api('puzzles/mine/'+puzzle.id,null,'DELETE');note();await load();},'quiet'));}
    async function load(){
      const found=(await api('puzzles/mine/next?'+new URLSearchParams({exclude:puzzle?.id||''}))).puzzle;if(closed)return;
      puzzle=found;failed=hinted=solvedNow=false;
      if(!found){run.stop();controls.replaceChildren();where.textContent='';board.setPosition(new Chess(),{animate:false,sound:false});board.setLastMove(null);
        const none=!data?.mine;say('good',none?'No puzzles from your games yet':'Nothing due today',none?'Caissa looks for moments where one move was clearly best and you played another.':'Solved puzzles come back after a few days, and missed ones the next day.');return;}
      run.set(found);where.textContent=found.label;say('ask','What should you have played?','Find the best move for '+(run.side()==='w'?'White':'Black')+'.');buttons();
    }
    function drawScan(){
      if(!status.names.length){scan.replaceChildren(window.Home.askWho(ctx,'Caissa needs to know which games are yours before it can look for mistakes in them.',()=>ctx.go('tactics')));return;}
      const many=select([['20','the latest 20'],['50','the latest 50'],['200','the latest 200']],'20');many.setAttribute('aria-label','Games to look through');
      const bar=h('progress',{max:status.total||1,value:status.done||0,'aria-label':'Games looked through'});
      scan.replaceChildren(h('h2',{text:'Find more in your games'}),...(status.running?[h('p',{role:'status',text:status.done+' of '+status.total+' games · '+status.found+' puzzles found'}),bar,h('div.toolbar',[button('Stop',()=>api('puzzles/mine/stop',{}))])]
        :[h('p.muted',{text:(status.waiting?status.waiting.toLocaleString()+' of your games have not been looked through.':'Every game of yours has been looked through.')+(status.total?' Last time: '+status.found+' found in '+status.done+' games.':'')}),
          ...(status.error?[h('p.error-message',{text:status.error})]:[]),
          ...(status.waiting?[h('div.toolbar',[button('Look through',async()=>{status=await api('puzzles/mine/scan',{games:Number(many.value)});drawScan();watch();},'primary'),many]),h('p.muted',{text:'Runs in the background. Games without evaluations take Stockfish longer.'})]:[])]));
    }
    function watch(){clearTimeout(poll);poll=setTimeout(async()=>{try{const before=status.found;status=await api('puzzles/mine');if(closed)return;drawScan();
      if(status.found>before||!status.running){const s=(await api('puzzles'));if(closed)return;data={mine:s.mine,mine_due:s.mine_due};note();if(!puzzle&&data.mine_due)await load();}
      if(status.running)watch();}catch(err){App.toast(err.message);}},900);}
    body.replaceChildren(h('div.computer-grid.puzzle-grid',[boardBox,h('div.section-stack',[h('section.card.card-pad.puzzle-side',[count,where,message,controls]),scan])]));
    const s=await api('puzzles');if(closed)return ()=>{};data={mine:s.mine,mine_due:s.mine_due};note();
    ctx.applyPrefs();ctx.resizeBoard(holder,'puzzleBoardSize',()=>360);drawScan();if(status.running)watch();await load();
    return ()=>{closed=true;clearTimeout(poll);run.stop();};
  }
  window.PuzzleModes={rush,mine};
})();
