/* Rated puzzles from the lichess database, solved offline once downloaded. */
(function () {
  'use strict';
  const GROUPS=[['Motifs',['fork','pin','skewer','discoveredAttack','doubleCheck','discoveredCheck','sacrifice','deflection','attraction','clearance','interference','intermezzo','quietMove','xRayAttack','zugzwang','trappedPiece','hangingPiece','capturingDefender','advancedPawn','promotion','defensiveMove','exposedKing']],
    ['Mates',['mate','mateIn1','mateIn2','mateIn3','mateIn4','mateIn5','backRankMate','smotheredMate','anastasiaMate','arabianMate','bodenMate','doubleBishopMate','dovetailMate','hookMate','operaMate','pillsburysMate','epauletteMate']],
    ['Phase',['opening','middlegame','endgame','rookEndgame','bishopEndgame','pawnEndgame','knightEndgame','queenEndgame','queenRookEndgame']],
    ['Length',['oneMove','short','long','veryLong']]];
  const title=t=>{const s=t.replace(/([A-Z0-9])/g,' $1').toLowerCase().trim();return s[0].toUpperCase()+s.slice(1);};
  const KNOWN=new Set(GROUPS.flatMap(g=>g[1]));

  async function mount(content,ctx){
    const {h,api,button,select,field,act,state,heading,resizeBoard,applyPrefs,promote,analyzeFen,empty}=ctx;
    let closed=false,poll,data=await api('puzzles');
    content.append(heading('Recognise the opportunity','Puzzles','Rated tactics from real games, picked to match your level.'));
    const body=h('div'),tabs=h('div.section-tabs',{'aria-label':'Ways to solve'});content.append(tabs,body);
    let mode=['mine','rush'].includes(state.puzzleMode)?state.puzzleMode:'rated',retryFirst=state.puzzleMode==='retry',leave=()=>{},switching=0;state.puzzleMode=null;
    // A training session asks for one kind of puzzle without touching what you chose.
    const set=state.puzzleSet||null;state.puzzleSet=null;
    async function open(next){
      const mine=++switching;mode=next;leave();leave=()=>{};document.removeEventListener('keydown',keys);clearTimeout(poll);
      tabs.replaceChildren(...[['rated','Rated'],['mine','From my games'],['rush','Puzzle Rush']].map(([id,label])=>{const b=button(label,()=>open(id));b.classList.toggle('active',id===mode);b.setAttribute('aria-pressed',String(id===mode));return b;}));
      if(mode==='rated'||mode==='rush'&&!data.puzzles){data=await api('puzzles');if(mine===switching&&!closed)show();return;}
      const stop=await PuzzleModes[mode](body,ctx,data);if(mine===switching&&!closed)leave=stop;else stop();
    }
    const extra=ctx.extras();content.append(extra);
    state.analysisCleanup=()=>{closed=true;clearTimeout(poll);document.removeEventListener('keydown',keys);leave();};
    let keys=()=>{};

    function downloadCard(more){
      const size=select([['starter','50,000 puzzles · about 16 MB'],['large','300,000 puzzles · about 95 MB'],['huge','1,000,000 puzzles · about 320 MB']],more?'large':'starter');
      const bar=h('progress',{max:100,value:0,hidden:true,'aria-label':'Puzzle download'}),note=h('p.status-message',{role:'status'});
      const start=button(more?'Download more':'Download puzzles',async()=>{start.disabled=true;await api('puzzles/download',{size:size.value});watch();},'primary');
      async function watch(){const s=await api('puzzles/download');if(closed)return;bar.hidden=false;bar.value=s.total?s.done/s.total*100:0;note.textContent=s.error?'Could not download: '+s.error:s.done.toLocaleString()+' of '+s.total.toLocaleString()+' puzzles';
        if(s.running)poll=setTimeout(()=>watch().catch(e=>App.toast(e.message)),400);else{start.disabled=false;if(!s.error){App.toast('Puzzles are ready');data=await api('puzzles');if(!closed)await open(mode);}}}
      if(data.download.running)watch();
      return h('div',[field('How many',size),h('div.toolbar',[start]),bar,note,h('p.muted',{text:'Published by lichess under CC0. Downloading needs a connection; solving does not.'})]);
    }
    function show(){
      document.removeEventListener('keydown',keys);
      if(!data.puzzles){body.replaceChildren(h('section.card.card-pad.puzzle-setup',[h('h2',{text:'Get a puzzle set'}),h('p',{text:'A set covers every theme and level. You can add more at any time without losing your rating.'}),downloadCard()]));return;}
      const holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false});ctx.setPreview(board);
      const prefs=set?{...state.prefs.puzzles,theme:set.theme,level:String(set.level)}:state.prefs.puzzles||{};
      const rating=h('strong'),change=h('span.puzzle-change'),facts=h('p.muted');
      const message=h('div.puzzle-message',{role:'status'}),controls=h('div.toolbar'),about=h('div.puzzle-about');
      const have=new Map(data.themes.map(t=>[t.theme,t.puzzles]));
      const theme=h('select',{onchange:act(()=>{remember();return load();})},[h('option',{value:'',text:'Mixed themes'}),...(set?.theme&&!KNOWN.has(set.theme)&&have.has(set.theme)?[h('option',{value:set.theme,text:title(set.theme)+' · '+have.get(set.theme).toLocaleString()})]:[]),...GROUPS.map(([label,list])=>h('optgroup',{label},list.filter(t=>have.has(t)).map(t=>h('option',{value:t,text:title(t)+' · '+have.get(t).toLocaleString()}))))]);
      theme.value=have.has(prefs.theme)?prefs.theme:'';
      const level=select([['-600','Much easier'],['-300','Easier'],['0','My level'],...(set?.level===100?[['100','A little above my level']]:[]),['300','Harder'],['600','Much harder']],prefs.level||'0',act(()=>{remember();return load();}));
      const auto=h('input',{type:'checkbox',checked:!!prefs.auto,onchange:act(async()=>{state.prefs.puzzles={...state.prefs.puzzles,auto:auto.checked};await ctx.savePrefs();})});
      async function remember(){state.prefs.puzzles={theme:theme.value,level:level.value,auto:auto.checked};await ctx.savePrefs();}
      const themesBox=h('div.theme-table');
      let puzzle=null,game=null,step=0,failed=false,done=false,hinted=false,ticket=0,retrying=false,pending;
      const say=(tone,head,text)=>{message.dataset.tone=tone;message.replaceChildren(h('strong',{text:head}),h('p',{text}));};
      function standing(s,delta){rating.textContent=s.rating;facts.textContent=s.tried?s.solved.toLocaleString()+' of '+s.tried.toLocaleString()+' solved · '+(s.streak>1?s.streak+' in a row':'streak '+s.streak):'Your first puzzles move your rating quickly.';
        change.textContent=delta?(delta>0?'+':'−')+Math.abs(delta):'';change.dataset.tone=delta>0?'good':'bad';data.to_retry=s.to_retry;}
      function table(){const seen=data.themes.filter(t=>t.tried>=3&&KNOWN.has(t.theme)).map(t=>({...t,rate:t.solved/t.tried})).sort((a,b)=>a.rate-b.rate).slice(0,8);
        themesBox.replaceChildren(h('h3',{text:'Your weakest themes'}),...(seen.length?seen.map(t=>h('button.theme-row',{type:'button',title:'Practise '+title(t.theme),onclick:act(()=>{theme.value=t.theme;remember();return load();})},[h('span',{text:title(t.theme)}),h('i',[h('b',{style:{width:Math.round(t.rate*100)+'%'}})]),h('span.muted',{text:Math.round(t.rate*100)+'% of '+t.tried})])):[h('p.muted',{text:'Solve a few puzzles to see which patterns you miss.'})]));}
      function place(uci,quiet){const m=game.move(uci);board.setPosition(game,quiet?{sound:false}:undefined);board.setLastMove([m.from,m.to]);return m;}
      const side=()=>puzzle.fen.split(' ')[1]==='w'?'b':'w';
      function listen(){if(done){board.setMovable({color:null,dests:null});return;}
        board.setMovable({color:side(),dests:game.destinationsMap(),onMove:(from,to)=>{const p=game.get(from);if(p?.type==='p'&&/[18]$/.test(to))promote(kind=>answer(from+to+kind));else answer(from+to);}});}
      async function load(again){
        const mine=++ticket;clearTimeout(pending);retrying=again===true;controls.replaceChildren();about.replaceChildren();
        const found=(await api(retrying?'puzzles/retry':'puzzles/next?'+new URLSearchParams({theme:theme.value,offset:level.value,exclude:puzzle?.id||''}))).puzzle;
        if(mine!==ticket||closed)return;
        if(!found){puzzle=null;done=true;board.setMovable({color:null,dests:null});say('good',retrying?'Nothing left to retry':'You have solved them all',retrying?'Every puzzle you missed has been solved since.':'There are no unsolved puzzles like this near your level. Pick another theme or download more.');
          controls.replaceChildren(button('Next puzzle',()=>load(),'primary'));return;}
        puzzle=found;game=new Chess(puzzle.fen);step=0;failed=done=hinted=false;
        board.setShapes([],{answer:true});board.setOrientation(side());board.setPosition(game,{animate:false,sound:false});board.setLastMove(null);board.setMovable({color:null,dests:null});
        say('ask','Your turn','Find the best move for '+(side()==='w'?'White':'Black')+'.');
        buttons();pending=setTimeout(()=>{if(mine===ticket){place(puzzle.moves[step++]);listen();}},450);
      }
      function buttons(){
        if(done)controls.replaceChildren(button('Next puzzle',()=>load(),'primary'),button('Analyse',()=>analyzeFen(puzzle.fen,puzzle.moves)),...(data.to_retry?[button('Retry a missed one ('+data.to_retry+')',()=>load(true),'quiet')]:[]));
        else controls.replaceChildren(button('Hint',()=>{hinted=true;const m=puzzle.moves[step];if(step)board.setShapes([{square:m.slice(0,2),brand:'green'}],{answer:true});}),button('View the solution',solve,'quiet'));
      }
      async function finish(won){
        if(!failed)await score(won);
        done=true;listen();buttons();
        about.replaceChildren(h('p.muted',{text:'Rated '+puzzle.rating}),h('div.toolbar',puzzle.themes.filter(t=>KNOWN.has(t)).map(t=>h('span.tag-chip',{text:title(t)}))),h('a',{href:puzzle.url,target:'_blank',rel:'noopener noreferrer',text:'The game it came from'}));
      }
      async function score(won){const out=await api('puzzles/result',{id:puzzle.id,won,theme:theme.value,rated:!retrying&&!(won&&hinted)});if(closed)return;standing(out,out.change);
        for(const t of data.themes)if(puzzle.themes.includes(t.theme)){t.tried++;t.solved+=won?1:0;}table();}
      async function answer(uci){
        const mine=ticket,wanted=puzzle.moves[step],trial=new Chess(game.fen()),m=trial.move(uci);if(!m)return;
        board.setShapes([],{answer:true});
        // Any mate is as good as the listed one.
        if(uci!==wanted&&!(m.san.includes('#'))){
          const before=game.fen(),last=board.lastMove;board.setPosition(trial);board.setLastMove([m.from,m.to]);board.setMovable({color:null,dests:null});
          say('bad',m.san+' is not the move','Keep looking, or view the solution.');
          const scoring=failed?null:score(false);failed=true;
          pending=setTimeout(()=>{if(mine===ticket&&!done){board.setPosition(new Chess(before),{sound:false});board.setLastMove(last);listen();}},600);
          await scoring;return;
        }
        place(uci);step++;
        if(step>=puzzle.moves.length||m.san.includes('#')){
          const clean=!failed;say('good',clean?'Solved':'Found it',clean?(hinted?'Solved with a hint, so your rating is unchanged.':'Well played.'):'This one counts as missed, and will come back when you retry.');await finish(true);
          if(auto.checked&&clean)pending=setTimeout(()=>{if(mine===ticket&&!closed)load().catch(e=>App.toast(e.message));},900);return;
        }
        say('good','Best move','Keep going.');board.setMovable({color:null,dests:null});
        pending=setTimeout(()=>{if(mine===ticket&&!done){place(puzzle.moves[step++]);listen();}},400);
      }
      async function solve(){
        const mine=ticket;clearTimeout(pending);say('shown','The solution','Play through it with Analyse to see why.');
        // A wrong try may still be on the board; start from the position that counts.
        board.setPosition(game,{sound:false});await finish(false);failed=true;
        (function play(){if(mine!==ticket||closed||step>=puzzle.moves.length)return;place(puzzle.moves[step++]);pending=setTimeout(play,650);})();
      }
      keys=e=>{if(/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)||document.querySelector('dialog[open]')||e.metaKey||e.ctrlKey||e.altKey)return;
        if(e.key==='f')board.toggleOrientation();else if((e.key==='n'||e.key===' ')&&done){e.preventDefault();act(()=>load())();}};
      document.addEventListener('keydown',keys);
      body.replaceChildren(h('div.computer-grid.puzzle-grid',[h('div',[holder]),h('div.section-stack',[
        h('section.card.card-pad.puzzle-side',[h('div.puzzle-rating',[h('span.muted',{text:'Your puzzle rating'}),h('div',[rating,change]),facts]),message,controls,about]),
        h('section.card.card-pad',[h('div.puzzle-options',[field('Theme',theme),field('Difficulty',level)]),h('label.toolbar',[auto,'Go to the next one automatically'])]),
        h('section.card.card-pad',[themesBox]),
        h('details.card.card-pad',[h('summary',{text:data.puzzles.toLocaleString()+' puzzles on this computer'}),downloadCard(true)])])]));
      applyPrefs();resizeBoard(holder,'puzzleBoardSize',()=>360);standing(data);table();const again=retryFirst;retryFirst=false;load(again).catch(e=>say('bad','Could not load a puzzle',e.message));
    }
    await open(mode);
  }
  window.PuzzlesView={mount,title,known:t=>KNOWN.has(t)};
})();
