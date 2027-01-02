/* The training plan: where the reader's own points go, one Start button, and the bar that
   walks them through a session on whichever page each exercise lives. */
(function () {
  'use strict';
  const n=v=>Number(v).toLocaleString(),plural=(v,word)=>n(v)+' '+word+(v===1?'':'s');
  let refreshBar=()=>{};

  async function openBlock(ctx,block){
    const {go,state,openGame}=ctx,o=block.open;
    if(o.page==='tactics'){state.puzzleMode='rated';state.puzzleSet={theme:o.theme,level:o.level};return go('tactics');}
    if(o.page==='mine'){state.puzzleMode='mine';return go('tactics');}
    if(o.page==='computer'){
      if(ComputerPlay.playing()&&!confirm('Leave the game you are playing against the computer?'))return;
      ComputerPlay.begin(o.fen,o.side,11,true);return go('computer');}
    if(o.page==='concepts'){state.concept=o.concept;return go('concepts');}
    if(o.page==='analysis')return openGame(o.game);
    return go(o.page);
  }
  async function start(ctx,minutes){
    const {session}=await ctx.api('plan/session',{minutes});await refreshBar(session);return openBlock(ctx,session.blocks[0]);
  }
  // One button and how long you have. Used on Today and on the plan itself.
  function starter(ctx,minutes,choices,tone='primary'){
    const {h,button,select,act}=ctx,pick=select(choices.map(m=>[String(m),m+' minutes']),String(minutes));pick.setAttribute('aria-label','How long you have');
    return h('div.toolbar.plan-start',[button('Start training',act(()=>start(ctx,Number(pick.value))),tone),pick]);
  }

  /* ---------- the session bar ---------- */
  function mountBar(ctx){
    const {h,button,act,api}=ctx,root=h('section.session-bar',{hidden:true,'aria-label':'Training session'});let timer,shape='';
    async function look(given){
      clearTimeout(timer);let s=given;
      if(s===undefined)try{s=(await api('plan/session')).session;}catch(err){timer=setTimeout(()=>look(),8000);return;}
      const running=s&&!s.dismissed;root.hidden=!running;if(!running){shape='';return;}
      const next=JSON.stringify(s);if(next!==shape){shape=next;draw(s);}
      if(!s.finished)timer=setTimeout(()=>look(),document.hidden?8000:2500);
    }
    const stop=async()=>{await api('plan/session',null,'DELETE');await look(null);};
    function draw(s){
      if(s.finished){const did=s.blocks.filter(b=>b.done).length;
        root.replaceChildren(h('strong',{text:did?'Session done':'Session ended'}),h('span.session-what',{text:did+' of '+plural(s.blocks.length,'exercise')+' worked on. '+(did?'Today counts towards your streak.':'')}),h('span.action-gap'),button('See my plan',act(async()=>{await stop();return ctx.go('plan');}),'primary'),button('Close',act(stop),'quiet'));return;}
      const b=s.blocks[s.at],done=Math.min(b.done||0,b.target),full=done>=b.target,last=s.at===s.blocks.length-1;
      root.replaceChildren(h('span.session-step',{text:(s.at+1)+' of '+s.blocks.length}),h('div.session-what',[h('strong',{text:b.title}),h('span.muted',{text:b.why})]),
        h('span.session-count',{role:'status',text:full?'✓ Done':done+' of '+b.target}),h('span.action-gap'),
        button('Open exercise',act(()=>openBlock(ctx,b)),'quiet'),button(last?'Finish':'Next',act(async()=>{const out=(await api('plan/session/next',{})).session;await look(out);if(out&&!out.finished)await openBlock(ctx,out.blocks[out.at]);}),full?'primary':''),button('Stop',act(stop),'quiet'));
    }
    refreshBar=look;look();return root;
  }

  /* ---------- the plan ---------- */
  function addGame(ctx,after){
    const {h,api,button,field,select,modal}=ctx;
    modal('Add a tournament game',async(body,close)=>{
      const me=await api('me/identity'),mine=me.listed[0]||me.names[0]||'';
      const name=h('input',{value:mine}),them=h('input',{placeholder:'Your opponent'}),elo=h('input',{type:'number',min:100,max:3000}),side=select([['w','White'],['b','Black']],'w'),result=select([['1','I won'],['½','Draw'],['0','I lost']],'1');
      const date=h('input',{type:'date',value:new Date(Date.now()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,10)}),event=h('input',{placeholder:'e.g. Baltimore Open, round 3'}),moves=h('textarea',{rows:5,placeholder:'1. c4 e5 2. Nc3 …'}),note=h('p.error-message',{role:'status'});
      body.append(h('div.goal-form',[field('You',name),field('Opponent',them),field('I played',side),field('Result',result),field('Opponent’s rating',elo),field('Date',date)]),field('Event',event),field('Moves from your score sheet',moves),note,
        h('div.dialog-actions',[button('Cancel',close),button('Add game',async()=>{
          const clean=t=>String(t).replace(/["\\\r\n\]]/g,' ').trim(),w=side.value==='w';
          if(!clean(name.value))throw new Error('Say who you are, so the game counts as yours.');
          const score=result.value==='½'?'1/2-1/2':(result.value==='1')===w?'1-0':'0-1',opponent=clean(them.value)||'Opponent';
          const tags={Event:clean(event.value)||'Tournament game',Site:'Over the board',Date:(date.value||'????.??.??').replace(/-/g,'.'),White:w?clean(name.value):opponent,Black:w?opponent:clean(name.value),Result:score,...(elo.value?{[w?'BlackElo':'WhiteElo']:String(Number(elo.value))}:{})};
          const text=moves.value.replace(/\s(1-0|0-1|1\/2-1\/2|\*)\s*$/,''),pgn=Object.entries(tags).map(([k,v])=>'['+k+' "'+v+'"]').join('\n')+'\n\n'+text+' '+score+'\n';
          const parsed=PGN.parse(pgn),count=PGN.mainline(parsed.root).length;
          if(parsed.errors.length||!count){note.textContent=count?'Move '+(Math.floor(count/2)+1)+' does not fit the position: '+parsed.errors[0]+'.':'Type at least a few moves.';return;}
          await api('games',{pgn,collection:'Tournament games'});
          if(!me.listed.concat(me.names).some(x=>x.toLowerCase()===clean(name.value).toLowerCase()))await api('me/names',{names:[...me.listed,clean(name.value)]},'PUT');
          close();App.toast('Game added to Tournament games');await after();},'primary')]));
      (mine?them:name).focus();
    });
  }

  async function page(content,ctx){
    const {h,api,button,field,select,act,heading,state,go}=ctx;let closed=false,timer;
    state.analysisCleanup=()=>{closed=true;clearTimeout(timer);};
    const body=h('div.section-stack');content.append(heading('Train what costs you points','Training plan','Made from your slow games, and it changes as they do.'),body);
    const card=(cls,title,note,children)=>h('section.card.'+cls,[h('div.card-head',[h('h2',{text:title}),note?h('span.muted',{text:note}):'']),h('div.card-pad',children)]);
    async function load(given){
      const d=given||await api('plan');if(closed)return;const p=d.profile,o=d.options,put=change=>api('plan',change,'PUT').then(load);
      const most=Math.max(1,...p.areas.map(a=>a.cost)),reading=d.reading.running;
      const facts=[p.gifts>=5&&'You let '+Math.round(100*p.missed/p.gifts)+'% of your opponents’ mistakes pass ('+p.missed+' of '+p.gifts+').',
        p.had_won>=3&&'You were clearly winning in '+plural(p.had_won,'game')+' and let '+n(p.let_go)+' of them go.',
        p.big_per_100!=null&&p.games>=3&&p.big_per_100+' big mistakes in every 100 moves.',
        p.big_clocked>=8&&p.rushed/p.big_clocked>=.15&&p.rushed+' of '+p.big_clocked+' big mistakes were played almost at once, with plenty of time left.'].filter(Boolean);
      const points=card('points-card','Where your points go',p.games?'Your last '+plural(p.games,'slow game')+(p.tournament?', '+p.tournament+' over the board':''):'',p.games?[
        h('div.points-list',p.areas.map((a,i)=>h('div.points-row'+(i?'':'.first'),{title:a.about},[h('span',{text:a.title}),h('i',{'aria-hidden':'true'},[h('b',{style:{width:Math.round(100*a.cost/most)+'%'}})]),h('strong',{text:a.cost.toFixed(1)}),
          h('small.muted',{text:a.now==null||Math.abs(a.now-a.before)<1?'':a.now<a.before?'▼ improving':'▲ costing more'})]))),
        h('p.muted',{text:'Winning chances given away per game, in points out of 100. Sessions start with whatever is at the top.'}),...(facts.length?[h('ul.points-facts',facts.map(text=>h('li',{text})))]:[])]
        :[h('p',{text:p.waiting?'Your slow games have not been read by the engine yet.':'Play some rapid or classical games, or add your tournament games, and this shows where they are lost.'})]);
      if(p.waiting||reading||d.reading.error)points.querySelector('.card-pad').append(h('div.explorer-index',[h('p',{role:'status',text:d.reading.error||(reading?'Reading your games · '+d.reading.done+' of '+d.reading.total+'. You can carry on working.':plural(p.waiting,'more slow game')+' could count too, once Stockfish has read '+(p.waiting===1?'it':'them')+'.')}),...(reading?[]:[button('Read '+(p.waiting===1?'it':'them'),act(async()=>{await api('plan/read',{});await load();}))])]));
      const session=card('start-card','Train now','',[h('p',{text:p.games?'Starts with '+p.areas[0].title.toLowerCase()+', then moves between your other weak spots, ideas from your studies and a game to review.':'A balanced session until there are games to learn from.'}),
        ...(d.puzzles?[]:[h('p.muted',[ 'Most exercises need puzzles. ',h('button.linkish',{type:'button',text:'Get them',onclick:()=>go('setup')}),'.'])]),starter(ctx,o.minutes,d.minutes)]);
      const picks=d.suggestions.map(s=>({id:s.id,box:h('input',{type:'checkbox',checked:true}),text:s.name+' · '+plural(s.games,'game')+' as '+s.player}));
      const ask=picks.length?h('div.explorer-index.tournament-ask',[h('div',[h('p',{text:'Are these your tournament games? The plan always includes them, and picks them first for review.'}),...picks.map(p=>h('label.toolbar',[p.box,p.text]))]),
        h('div.toolbar',[button('Use the ticked ones',act(()=>put({on:true,tournament:[...o.tournament,...picks.filter(p=>p.box.checked).map(p=>p.id)],declined:[...o.declined,...picks.filter(p=>!p.box.checked).map(p=>p.id)]})),'primary'),button('None of them',act(()=>put({declined:[...o.declined,...d.suggestions.map(s=>s.id)]})),'quiet')])]):null;
      const last=d.ratings.at(-1),same=last?d.ratings.filter(r=>r.kind===last.kind):[],value=h('input',{type:'number',min:100,max:3000,'aria-label':'Rating'}),kind=select(d.kinds.map(k=>[k,k]),last?.kind||d.kinds[0]),day=h('input',{type:'date','aria-label':'Date'}),target=h('input',{type:'number',min:600,max:2900,step:50,value:o.target,'aria-label':'Goal',onchange:act(()=>put({target:target.value}))});kind.setAttribute('aria-label','Federation');
      const rating=card('otb-card','Over-the-board rating',last?last.kind:'',[
        last?h('div.otb-now',[h('strong',{text:n(last.rating)}),h('span.muted',{text:last.rating>=o.target?'You have reached your goal.':n(o.target-last.rating)+' to go to '+n(o.target)})]):h('p',{text:'Add your rating after each event and watch it move. Caissa cannot look it up, and never guesses it.'}),
        ...(same.length>1?[Home.lineChart(h,[{name:last.kind,slot:3,points:same.map(r=>({x:Date.parse(r.day+'T12:00'),y:r.rating}))}],{label:last.kind+' rating over time'})]:[]),
        h('div.toolbar.otb-add',[value,kind,day,button('Add rating',act(async()=>load(await api('plan/rating',{rating:value.value,kind:kind.value,day:day.value||null}))))]),h('label.toolbar.otb-goal',['My goal',target]),
        ...(d.ratings.length?[h('details',[h('summary',{text:'Ratings you have added'}),...d.ratings.slice().reverse().map(r=>h('div.next-row',[h('span',{text:r.day+' · '+r.kind+' · '+n(r.rating)}),button('Remove',act(async()=>load(await api('plan/rating?'+new URLSearchParams({day:r.day,kind:r.kind}),null,'DELETE'))),'quiet')]))])]:[])]);
      const weekly=select([0,1,2,3,4,5,7].map(v=>[String(v),v?plural(v,'game')+' a week':'No target']),String(o.weekly_games),act(()=>put({weekly_games:Number(weekly.value)})));weekly.setAttribute('aria-label','Slow games a week');
      const slow=card('slow-card','Slow games','This week',[h('div.otb-now',[h('strong',{text:n(d.slow_games)}),h('span.muted',{text:o.weekly_games?'of '+o.weekly_games:'played'})]),h('p',{text:'Nothing improves over-the-board play like long games you think through and then review. Rapid of 15+10 or longer is a good stand-in.'}),
        h('div.toolbar',[weekly,button('Add a tournament game',()=>addGame(ctx,load)),h('a.btn.quiet',{href:'https://lichess.org/?time=15&increment=10#hook',target:'_blank',rel:'noopener noreferrer',text:'Play on lichess'})])]);
      body.replaceChildren(...(ask?[ask]:[]),h('div.two-up',[h('div.section-stack',[points,slow]),h('div.section-stack',[session,rating])]),Home.pathCard(ctx,(await api('me')).path));
      clearTimeout(timer);if(reading)timer=setTimeout(()=>load().catch(()=>{}),2500);
    }
    await load();
  }
  window.TrainingPlan={page,mountBar,starter,start,openBlock,addGame};
})();
