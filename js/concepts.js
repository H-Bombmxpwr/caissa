/* Concepts: positions from the reader's own studies, grouped by idea and brought back
   until they stick. */
(function () {
  'use strict';
  const plural=(v,word)=>v+' '+word+(v===1?'':'s');

  async function mount(content,ctx){
    const {h,api,button,select,field,act,state,heading,resizeBoard,applyPrefs,promote,openGame,analyzeFen,modal,empty,go}=ctx;
    let closed=false,pending,ticket=0,data=await api('concepts');const body=h('div');
    const all=()=>data.packs.flatMap(p=>p.concepts.map(c=>({...c,pack:p})));
    content.append(heading('Ideas worth knowing','Concepts','Positions from your studies, grouped by the idea they teach.',[button('Make a set from a study',choose)]),body);
    state.analysisCleanup=()=>{closed=true;ticket++;clearTimeout(pending);};
    function choose(){modal('Make a set from a study',(box,close)=>{
      const list=state.collections.filter(c=>c.kind==='studies'&&c.games),pick=select(list.map(c=>[String(c.id),c.name+' · '+plural(c.games,'chapter')]));
      if(!list.length){box.append(empty('No studies yet','Bring in your lichess studies first.',[button('Add studies',()=>{close();return go('imports');},'primary')]));return;}
      box.append(h('p',{text:'Caissa sorts the chapters by what is on the board: pawn endings, endgames, middlegames, openings and whole games. Your study is not changed.'}),field('Study',pick),
        h('div.dialog-actions',[button('Cancel',close),button('Make the set',act(async()=>{data=await api('concepts/make',{collection:Number(pick.value)});close();overview();}),'primary')]));});}
    const ready=item=>!item.known&&(!item.tried||item.due*1000<=Date.now());

    const left=p=>{const out=p.concepts.filter(c=>c.known&&c.items.length);return out.length?[h('details.known-list',[h('summary',{text:'Already know · '+out.length}),
      ...out.map(c=>h('div.next-row',[h('span',{text:c.title}),button('Train this again',act(async()=>{await Known.change(ctx,'concepts',c.id,false);data=await api('concepts');overview();}),'quiet')]))])]:[];};
    function overview(){
      content.classList.remove('solving');ticket++;clearTimeout(pending);
      if(!data.packs.length){body.replaceChildren(empty('No concepts yet','Pick one of your studies, and its positions become exercises that come back until you know them.',[button('Make a set from a study',choose,'primary')]));return;}
      let first=true;const tone=due=>{if(!due||!first)return '';first=false;return 'primary';};
      body.replaceChildren(...data.packs.map(p=>h('section.concept-pack',[h('div.concept-head',[h('div',[h('h2',{text:p.title}),h('p.muted',{text:[p.by&&'Chosen by '+p.by,p.about].filter(Boolean).join('. ')})]),
          button('Remove set',act(async()=>{if(!confirm('Remove “'+p.title+'”?\n\nOnly the grouping goes. Your studies stay as they are.'))return;data=await api('concepts/'+p.id,null,'DELETE');overview();}),'quiet')]),
        ...(p.error?[h('p.error-message',{text:p.error})]:[]),...(p.missing?[h('p.muted',{text:plural(p.missing,'position')+' in this set '+(p.missing===1?'is':'are')+' in a study that is not here.'})]:[]),
        h('div.concept-grid',p.concepts.filter(c=>c.items.length&&!c.known).map(c=>{const due=c.items.filter(ready).length;
          return h('article.card.card-pad.concept-card',[h('h3',{text:c.title}),h('p',{text:c.idea}),h('progress',{max:c.items.length,value:c.learned,'aria-label':c.title+': solved'}),
            h('div.concept-foot',[h('span.muted',{text:c.learned+' of '+c.items.length+' done'}),button('I know this',act(async()=>{await Known.change(ctx,'concepts',c.id,true);data=await api('concepts');overview();}),'quiet'),button(c.learned===c.items.length&&!due?'Look again':c.learned||c.items.some(i=>i.tried)?'Continue':'Start',()=>train(c),tone(due))])]);})),...left(p)])));
    }

    function train(concept){
      content.classList.add('solving');
      let item=null,game=null,done=false,failed=false,at=-1;const queue=[...concept.items.filter(ready),...concept.items.filter(i=>!ready(i)&&!i.known),...concept.items.filter(i=>i.known)];
      const holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false});ctx.setPreview(board);
      const title=h('h2'),ask=h('p'),message=h('div.puzzle-message',{role:'status'}),controls=h('div.toolbar'),source=h('p.muted',{hidden:true}),index=h('div.endgame-list');
      const say=(tone,head,text)=>{message.hidden=false;message.dataset.tone=tone;message.replaceChildren(h('strong',{text:head}),h('p',{text:text||''}));};
      const place=uci=>{const m=game.move(uci);board.setPosition(game);board.setLastMove([m.from,m.to]);return m;};
      const san=uci=>new Chess(item.fen).move(uci)?.san||uci;
      const listen=()=>board.setMovable(done||item.task==='read'?{color:null,dests:null}:{color:item.side,dests:game.destinationsMap(),onMove:(from,to)=>{
        const go=uci=>answer(uci).catch(err=>App.toast(err.message,5000));if(game.get(from)?.type==='p'&&/[18]$/.test(to))promote(kind=>go(from+to+kind));else go(from+to);}});
      function list(){index.replaceChildren(h('h3',{text:concept.title}),...queue.map((q,i)=>h('button.endgame-item'+(i===at?'.active':'')+(q.solved?'.solved':''),{type:'button','aria-current':String(i===at),onclick:()=>open(i).catch(err=>App.toast(err.message))},[h('i',{text:q.solved?'✓':'','aria-hidden':'true'}),h('span',{text:q.title}),h('small.muted',{text:q.task==='read'?'game':q.goal==='draw'?'draw':'move'})])));}
      function buttons(){
        source.hidden=!(done&&source.textContent);          // a chapter's own title often gives the move away
        const last=at>=queue.length-1,next=button(last?'All concepts':'Next',()=>last?back():open(at+1),'primary');
        const study=button('Open the study',()=>openGame(item.game,item.ply),'quiet');
        const play=button('Play it out',act(()=>{if(ComputerPlay.playing()&&!confirm('Leave the game you are playing against the computer?'))return;ComputerPlay.begin(item.fen,item.side,11);return go('computer');}),'quiet');
        controls.replaceChildren(...(item.task==='read'?[button('Open on the board',()=>openGame(item.game,item.ply),done?'quiet':'primary'),...(done?[next]:[button('I have studied it',act(async()=>{await record(true);done=true;say('good','Studied','It comes back in a few days, to see what stayed.');buttons();}))])]
          :done?[next,play,study]:[button('Show the answer',act(reveal)),button('I know this',act(async()=>{await Known.change(ctx,'concepts',item.id,true);queue[at].known=true;list();return last?back():open(at+1);}),'quiet'),button('Skip',()=>last?back():open(at+1),'quiet')]));
      }
      const back=async()=>{data=await api('concepts');if(!closed)overview();};
      async function record(won){await api('concepts/result',{id:item.id,won});queue[at].tried++;if(won)queue[at].solved++;list();}
      async function best(){if(item.answers.length)return item.answers;const mine=ticket,line=await api('engine/analyze',{fen:item.fen,movetime:1500});if(mine!==ticket||closed)return [];item.answers=[line.bestmove];return item.answers;}
      const why=()=>item.note||item.idea;
      async function open(i){
        const mine=++ticket;clearTimeout(pending);at=i;const found=await api('concepts/item?'+new URLSearchParams({id:queue[i].id}));if(mine!==ticket||closed)return;
        item=found;done=failed=false;game=new Chess(item.fen);title.textContent=item.title;ask.textContent=item.ask||(item.task==='read'?'Play through it with the idea in mind.':(item.side==='w'?'White':'Black')+' to move. Find the move, and say what it is for.');
        source.textContent=item.source&&item.source!==item.title?'From '+item.source:'';message.hidden=true;
        board.setShapes([],{answer:true});board.setOrientation(item.side);board.setLastMove(null);
        if(item.before&&item.task==='move'){board.setPosition(new Chess(item.before),{animate:false,sound:false});board.setMovable({color:null,dests:null});
          pending=setTimeout(()=>{if(mine!==ticket)return;const g=new Chess(item.before),m=g.move(item.lead);board.setPosition(game);board.setLastMove([m.from,m.to]);listen();},500);}
        else{board.setPosition(game,{animate:false,sound:false});listen();}
        list();buttons();
      }
      async function finish(won){done=true;listen();buttons();if(!failed||!won)await record(won&&!failed);}
      async function answer(uci){
        const mine=ticket,trial=new Chess(item.fen),m=trial.move(uci);if(!m||done)return;
        board.setPosition(trial);board.setLastMove([m.from,m.to]);board.setMovable({color:null,dests:null});
        const wanted=await best();if(mine!==ticket||closed)return;
        if(wanted.includes(uci)||m.san.includes('#')){say('good',m.san+' is the move',why());await finish(true);return;}
        // Another move may be as good. Saying it is wrong would teach something false.
        say('wait','Checking '+m.san+'…');let near=false;
        const aim=new Chess(item.fen);aim.move(wanted[0]);
        const [a,b]=await Promise.all([trial,aim].map(g=>g.isGameOver?.()?null:api('engine/analyze',{fen:g.fen(),movetime:600})));if(mine!==ticket||closed)return;
        const chance=r=>r?.lines?.[0]?100-Review.winPercent({cp:r.lines[0].cp,mate:r.lines[0].mate??null}):50;
        if(a&&b)near=chance(b)-chance(a)<4;
        say(near?'ask':'bad',near?m.san+' is playable too':m.san+' is not it',near?'But there is a move that shows the idea better. Look again.':'Look again at what each side wants.');
        if(!near&&!failed){failed=true;await record(false);if(mine!==ticket)return;}
        pending=setTimeout(()=>{if(mine===ticket&&!done){board.setPosition(new Chess(item.fen),{sound:false});board.setLastMove(null);listen();}},900);
      }
      async function reveal(){const wanted=await best();if(!wanted.length||done)return;game=new Chess(item.fen);place(wanted[0]);say('shown','The move is '+san(wanted[0]),why());const first=!failed;failed=true;done=true;listen();buttons();if(first)await record(false);}
      body.replaceChildren(h('div.toolbar.concept-back',[button('‹ All concepts',act(back),'quiet')]),h('p.concept-idea',{text:concept.idea}),h('div.computer-grid.endgame-grid',[h('div',[holder]),h('div.section-stack',[h('section.card.card-pad.puzzle-side',[title,ask,message,controls,source]),h('section.card.card-pad',[index])])]));
      applyPrefs();resizeBoard(holder,'puzzleBoardSize',()=>360);return open(0);
    }
    const wanted=state.concept&&all().find(c=>c.id===state.concept&&c.items.length);state.concept=null;
    if(wanted)await train(wanted);else overview();
  }
  window.ConceptsView={mount};
})();
