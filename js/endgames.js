/* Endgames played out against best defence. The lichess tablebase knows the exact result
   of every position here, so it judges each move; Stockfish stands in when offline. */
(function () {
  'use strict';
  const VALUE={p:1,n:3,b:3,r:5,q:9};
  const HOLD=15;                     // moves a draw must be held before it counts
  async function mount(content,ctx){
    const {h,api,button,state,heading,resizeBoard,applyPrefs,promote,analyzeFen}=ctx;
    const list=window.ENDGAME_PRACTICE.map(([id,group,title,fen,goal,tip])=>({id,group,title,fen,goal,tip}));
    let {results}=await api('me/endgames'),closed=false,ticket=0,pending;
    let known=await api('me/known'),skip=new Set(known.endgames);
    content.append(heading('Theory you can prove','Endgames','Theoretical endings that decide title games, against the best defence.'));
    const tell=h('div'),learn=next=>{known=next;skip=new Set(known.endgames);tell.replaceChildren();draw();};content.append(tell);
    const holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false});ctx.setPreview(board);
    const title=h('h2'),goal=h('span.goal-chip'),tip=h('p'),message=h('div.puzzle-message',{role:'status'}),controls=h('div.toolbar'),index=h('div.endgame-list');
    let item=null,game=null,clean=true,over=false,moves=0,offline=false,seen=[],startLead=0,first=true;
    const say=(tone,head,text)=>{message.dataset.tone=tone;message.replaceChildren(h('strong',{text:head}),h('p',{text}));};
    const side=()=>item.fen.split(' ')[1];
    const lead=fen=>[...fen.split(' ')[0]].reduce((n,c)=>{const v=VALUE[c.toLowerCase()];return v?n+((c<'a')===(side()==='w')?v:-v):n;},0);
    function draw(){
      const row=e=>{const r=results[e.id];
        return h('button.endgame-item'+(e===item?'.active':'')+(r?.solved?'.solved':''),{type:'button','aria-current':e===item?'true':'false',onclick:()=>{first=false;start(e);}},
          [h('i',{text:r?.solved?'✓':'','aria-hidden':'true'}),h('span',{text:e.title}),h('small.muted',{text:r?.solved?(r.best?'best '+r.best+' moves':'done'):r?'tried':e.goal==='win'?'win':'draw'})]);};
      const left=list.filter(e=>!skip.has(e.id)),out=list.filter(e=>skip.has(e.id)),open=index.querySelector('details')?.open;
      index.replaceChildren(...[...new Set(left.map(e=>e.group))].flatMap(g=>[h('h3',{text:g}),...left.filter(e=>e.group===g).map(row)]),
        ...(out.length?[h('details.known-list',{open:!!open},[h('summary',{text:'Already know · '+out.length}),...out.map(row)])]:[]));
    }
    // What to play next: unproved ones first, then the one left alone the longest.
    const following=after=>{const left=list.filter(e=>!skip.has(e.id)),pool=left.length?left:list,from=after?pool.slice(pool.indexOf(after)+1).concat(pool.slice(0,pool.indexOf(after)+1)):pool;
      return from.find(e=>e!==after&&!results[e.id]?.solved)||pool.slice().sort((a,b)=>(results[a.id]?.last_at||0)-(results[b.id]?.last_at||0)).find(e=>e!==after)||pool[0];};
    // The verdict on a position for the side to move: win, loss, draw, or null if unknown.
    async function look(fen){
      if(!offline)try{const t=await api('tablebase?'+new URLSearchParams({fen}));
        const plain=c=>/win/.test(c)&&!/cursed/.test(c)?'win':/loss/.test(c)&&!/blessed/.test(c)?'loss':c==='unknown'?null:'draw';
        return {verdict:plain(t.category),moves:t.moves.map(m=>({uci:m.uci,san:m.san,verdict:plain(m.category)}))};
      }catch(err){offline=true;}
      const line=(await api('engine/analyze',{fen,movetime:400})).lines[0];
      if(!line)return {verdict:null,moves:[]};
      const score=line.mate!=null?(line.mate>0?9999:-9999):line.cp;
      return {verdict:score>250?'win':score<-250?'loss':'draw',moves:line.pv?.length?[{uci:line.pv[0],verdict:null}]:[]};
    }
    const opposite={win:'loss',loss:'win',draw:'draw'};
    const kept=theirs=>theirs===null||(item.goal==='win'?theirs==='loss':theirs!=='win');
    function place(uci){const m=game.move(uci);board.setPosition(game);board.setLastMove([m.from,m.to]);seen.push(game.fen().split(' ').slice(0,4).join(' '));return m;}
    function listen(){
      const mine=!over&&game.turnColor()===side();
      board.setMovable({color:mine?side():null,dests:mine?game.destinationsMap():null,onMove:(from,to)=>{
        if(game.get(from)?.type==='p'&&/[18]$/.test(to))promote(kind=>answer(from+to+kind));else answer(from+to);}});
    }
    function buttons(extra){
      controls.replaceChildren(...(extra||[]),...(over?[button('Play again',()=>start(item)),button('Next endgame',()=>start(following(item)),'primary')]
        :[button('Hint',hint),button('Start again',()=>start(item),'quiet')]),skip.has(item.id)?button('Train this again',async()=>{learn(await Known.change(ctx,'endgames',item.id,false));buttons();},'quiet'):button('I know this',async()=>{const e=item;learn(await Known.change(ctx,'endgames',e.id,true));App.toast(e.title+' is left out from now on');start(following(e));},'quiet'),button('Analyse',()=>analyzeFen(game.fen()),'quiet'));
    }
    async function hint(){const mine=ticket,found=await look(game.fen());if(mine!==ticket||over)return;
      const move=found.moves.find(m=>m.verdict&&kept(m.verdict))||found.moves[0];if(!move)throw new Error('No hint for this position.');
      clean=false;board.setShapes([{square:move.uci.slice(0,2),brand:'green'}],{answer:true});say('ask','Move the marked piece','A hint means this run will not count as solved.');}
    function start(e){
      const mine=++ticket;clearTimeout(pending);item=e;game=new Chess(e.fen);clean=true;over=false;moves=0;seen=[];startLead=lead(e.fen);
      title.textContent=e.title;goal.textContent=e.goal==='win'?'Win this':'Hold the draw';goal.dataset.goal=e.goal;tip.textContent=e.tip;
      board.setShapes([],{answer:true});board.setOrientation(side());board.setPosition(game,{animate:false,sound:false});board.setLastMove(null);
      say('ask','Your move',(side()==='w'?'White':'Black')+' to play and '+(e.goal==='win'?'win.':'draw. Hold for '+HOLD+' moves.'));
      listen();buttons();draw();if(!first)holder.scrollIntoView({block:'nearest'});return mine;
    }
    async function finish(won,head,text){
      over=true;listen();const solved=won&&clean;
      say(won?'good':'bad',head,text+(won&&!clean?' You had help this time, so try it once more on your own.':''));buttons();
      results=(await api('me/endgames',{id:item.id,won:solved,moves})).results;if(!closed)draw();
    }
    // Games end by rule, or once the technique being practised is plainly complete.
    async function ended(){
      if(game.isCheckmate()){const mine=game.turnColor()!==side();await finish(mine,mine?'Checkmate':'You were mated',mine?'Done in '+moves+' moves.':'Start again and look for the drawing setup.');return true;}
      const repeated=seen.filter(f=>f===seen.at(-1)).length>=3,drawn=game.isDraw()||repeated;
      if(drawn){const why=repeated?'The position came up three times.':game.destinationsMap().size?'Neither side can win.':'Stalemate.';await finish(item.goal==='draw',item.goal==='draw'?'Draw held':'It ended in a draw',why);return true;}
      if(item.goal==='draw'&&moves>=HOLD){await finish(true,'Draw held','You held for '+HOLD+' moves against best play.');return true;}
      if(item.goal==='win'&&item.group!=='Mates'&&game.turnColor()===side()&&lead(game.fen())>=startLead+(/[qrbnp]/i.test(game.fen().split(' ')[0].replace(side()==='w'?/[A-Z]/g:/[a-z]/g,''))?8:1)&&(await look(game.fen())).verdict==='win'){
        await finish(true,'Won','The rest is a basic mate. '+moves+' moves.');return true;}
      return false;
    }
    async function answer(uci){
      const mine=ticket,before=game.fen(),last=board.lastMove;
      const m=new Chess(before).move(uci);if(!m)return;
      board.setShapes([],{answer:true});place(uci);moves++;board.setMovable({color:null,dests:null});
      try{
        if(!(game.isCheckmate()||game.isDraw())){
          const after=await look(game.fen());if(mine!==ticket||closed)return;
          if(!kept(after.verdict)){
            clean=false;moves--;seen.pop();
            say('bad',m.san+(item.goal==='win'?after.verdict==='win'?' loses':' lets the win slip':' loses'),'Take another look. The position before it is back on the board.');
            pending=setTimeout(()=>{if(mine!==ticket)return;game=new Chess(before);board.setPosition(game,{sound:false});board.setLastMove(last);listen();},900);return;
          }
          if(await ended()||mine!==ticket)return;
          await reply(mine,after);
        }else await ended();
      }catch(err){if(mine===ticket){moves--;seen.pop();game=new Chess(before);board.setPosition(game,{sound:false});board.setLastMove(last);listen();}throw err;}
    }
    async function reply(mine,found){
      let uci=found.moves[0]?.uci;
      // In a drawn position every tablebase move is equal, so Stockfish picks the trickiest.
      if(found.verdict==='draw'||!uci)try{const best=(await api('engine/play',{fen:game.fen(),level:11})).bestmove;
        if(best&&(!found.moves.length||found.moves.some(m=>m.uci===best&&m.verdict!=='win')||found.moves.length===1))uci=best;}catch(err){if(!uci)throw err;}
      if(mine!==ticket||closed)return;
      await new Promise(done=>{pending=setTimeout(done,250);});if(mine!==ticket||closed)return;
      place(uci);if(await ended()||mine!==ticket)return;
      say('ask','Your move',offline?'Offline, so Stockfish is judging. It can misread a drawn position.':item.goal==='win'?'Still winning.':'Still a draw. '+Math.max(0,HOLD-moves)+' moves to go.');listen();
    }
    const guard=answer;answer=uci=>guard(uci).catch(err=>App.toast(err.message,5000));
    content.append(h('div.computer-grid.endgame-grid',[h('div',[holder]),h('div.section-stack',[
      h('section.card.card-pad.puzzle-side',[h('div.endgame-title',[title,goal]),tip,message,controls]),h('section.card.card-pad',[index])])]));
    state.analysisCleanup=()=>{closed=true;ticket++;clearTimeout(pending);};
    applyPrefs();resizeBoard(holder,'puzzleBoardSize',()=>360);
    const ask=Known.offer(ctx,known,next=>{learn(next);if(skip.has(item.id))start(following());});if(ask)tell.append(ask);
    start(following());
  }
  window.EndgamesView={mount};
})();
