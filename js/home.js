/* The home page: today's plan, the streak, the path, and what to do next. Also the
   progress charts, which read the same games from further away. */
(function () {
  'use strict';
  const GO={puzzles:'tactics',lines:'repertoire',endgames:'endgames',reviews:'games',mistakes:'mine',blindfold:'training'};
  const ACTION={puzzles:'Solve',lines:'Drill',endgames:'Play',reviews:'Review',mistakes:'Replay',blindfold:'Train'};
  const n=v=>Number(v).toLocaleString();
  const plural=(v,word)=>n(v)+' '+word+(v===1?'':'s');

  /* ---------- which player are you ---------- */
  function identityDialog(ctx,after){
    const {h,api,button,field,modal}=ctx;
    modal('Which player are you?',async(body,close)=>{
      const me=await api('me/identity');
      const names=[...me.listed],list=h('div.toolbar'),input=h('input',{'data-suggest':'player',placeholder:'Your name, as it appears in your games'});
      const draw=()=>list.replaceChildren(...me.accounts.map(a=>h('span.tag-chip',{text:a+' · synced account'})),
        ...names.map(name=>h('button.filter-chip',{type:'button','aria-label':'Remove '+name,onclick:()=>{names.splice(names.indexOf(name),1);draw();}},[h('b',{text:name}),h('span',{text:'×'})])));
      const add=()=>{const name=input.value.trim();if(name&&!names.includes(name))names.push(name);input.value='';draw();};
      input.addEventListener('change',add);
      draw();
      body.append(h('p.muted',{text:'Caissa uses this for your progress, your opening tree and puzzles from your games. Accounts you sync are included already; add any other spelling, such as your name in tournament games.'}),
        field('Add a name',input),list,h('div.dialog-actions',[button('Cancel',close),button('Save',async()=>{add();await api('me/names',{names},'PUT');close();if(after)await after();},'primary')]));
      input.focus();
    });
  }
  function askWho(ctx,text,after){
    return ctx.empty('Which player are you?',text,[ctx.button('Tell Caissa',()=>identityDialog(ctx,after),'primary'),ctx.button('Sync an account',()=>ctx.go('imports'))]);
  }

  /* ---------- goals ---------- */
  function goalsDialog(ctx,data,after){
    const {h,api,button,field,select,modal}=ctx;
    modal('Daily goals',(body,close)=>{
      const inputs={},grid=h('div.goal-form');
      for(const [kind,label] of Object.entries(data.kinds)){inputs[kind]=h('input',{type:'number',min:0,max:500,value:data.goals.daily[kind]||0});grid.append(field(label,inputs[kind]));}
      const stage=select([['','Follow my rating'],...data.path.stages.map(s=>[s.id,s.title])],data.path.chosen?data.path.current:'');
      const fill=()=>{const chosen=data.path.stages.find(s=>s.id===(stage.value||data.path.current));for(const kind of Object.keys(inputs))inputs[kind].value=chosen.daily[kind]||0;};
      const counts=select([['any','I do anything on my plan'],['goal','I finish the whole plan']],data.goals.counts);
      const rest=select([['0','No days off'],['1','1 day off a week'],['2','2 days off a week'],['3','3 days off a week']],String(data.goals.rest_days));
      body.append(field('The title I am working towards',stage),h('div.toolbar',[button('Use this stage’s plan',fill)]),
        h('h3',{text:'Every day'}),h('p.muted',{text:'Set anything you don’t want to 0.'}),grid,
        h('h3',{text:'My streak'}),h('div.goal-form',[field('A day counts when',counts),field('Without breaking it, I can take',rest)]),
        h('div.dialog-actions',[button('Cancel',close),button('Save goals',async()=>{
          const daily=Object.fromEntries(Object.entries(inputs).map(([k,el])=>[k,Number(el.value)||0]));
          await api('me/goals',{daily,counts:counts.value,rest_days:Number(rest.value),stage:stage.value||null},'PUT');close();await after();},'primary')]));
    });
  }

  function calendar(h,days){
    const most=Math.max(1,...days.map(d=>d.count));
    const grid=h('div.streak-grid',{role:'img','aria-label':days.filter(d=>d.count).length+' active days in the last '+Math.round(days.length/7)+' weeks'});
    for(const d of days)grid.append(h('i',{'data-level':d.count?Math.max(1,Math.ceil(3*d.count/most)):0,class:d.met?'met':'',
      title:new Date(d.day+'T12:00').toLocaleDateString(undefined,{weekday:'short',day:'numeric',month:'short'})+' · '+(d.count?plural(d.count,'exercise')+(d.met?' · goal met':''):'nothing recorded')}));
    return grid;
  }

  // The stages, with the one you are in open. It is on the plan page, where it is looked for.
  function pathCard(ctx,path){
    const {h}=ctx,at=path.stages.findIndex(x=>x.id===path.current);let shown=at;
    const steps=h('div.path-steps'),stops=h('div.path-stops',{role:'tablist','aria-label':'Path to a title'});
    function draw(){const stage=path.stages[shown];
      stops.replaceChildren(...path.stages.map((x,i)=>h('button.path-stop'+(i===shown?'.shown':'')+(i===at?'.current':'')+(x.done?'.done':''),{type:'button',role:'tab','aria-selected':String(i===shown),onclick:()=>{shown=i;draw();}},
        [h('i',{text:x.done||x.passed?'✓':String(i+1)}),h('span',{text:x.title.replace('Towards ','')})])));
      steps.replaceChildren(h('p',{text:stage.about}),...stage.steps.map(step=>h('div.path-step'+(step.done?'.done':''),[h('div.goal-line',[h('span',{text:step.label}),h('span.muted',{text:step.done?'✓':n(step.value)+' of '+n(step.target)})]),h('progress',{max:step.target,value:step.value,'aria-label':step.label})])));}
    draw();
    return h('section.card.path-card',[h('div.card-head',[h('h2',{text:'The work on the way'}),h('span.muted',{text:'Milestones, not a rating estimate'})]),h('div.card-pad',[stops,steps])]);
  }

  // Today answers one question: where do you want to go? Three doors for the three things
  // people come for, then today's training under them.
  async function mount(content,ctx){
    const {h,api,button,go,state,heading,openGame}=ctx;
    const [data,concepts,plan,setup]=await Promise.all([api('me'),api('concepts').catch(()=>({packs:[],due:0})),api('plan/session').catch(()=>({})),state.prefs.setup==='hidden'?null:api('setup').catch(()=>null)]);
    const again=()=>go('home'),m=data.measures;
    const open=kind=>{if(kind==='mine'){state.puzzleMode='mine';return go('tactics');}
      if(kind==='tactics')state.puzzleMode='rated';
      if(kind==='games'){const next=data.recent.find(g=>!g.has_annotations)||data.recent[0];if(!next)return go('database');return openGame(next.id);}
      return go(kind);};
    const hour=new Date().getHours(),fresh=!data.recent.length;
    content.append(heading('Your day at the board',hour<12?'Good morning':hour<18?'Good afternoon':'Good evening','What would you like to do?'));
    const left=setup?Setup.essential(setup):[];
    if(left.length||!state.prefs.tour){
      const first=!state.prefs.setup&&fresh;
      content.append(h('section.card.card-pad.welcome',{'data-left':left.length},[h('div',[h('h2',{text:left.length?first?'Welcome to Caissa':plural(left.length,'step')+' left to set up':'New here?'}),
          h('p',{text:left.length?first?'For players working towards a title. A few minutes of setting up brings in your games, puzzles and engine.':({you:'Say who you are, and your games fill these pages.',puzzles:'Puzzles are one download away.',engine:'Stockfish is missing, so nothing can be analysed yet.'})[left[0]]:'A one-minute tour shows where everything is.'})]),
        h('div.toolbar',[...(left.length?[button(first?'Get started':'Finish setting up',()=>go('setup'),'primary')]:[]),
          ...(state.prefs.tour?[]:[button(left.length?'Show me around':'Start the tour',()=>Guide.tour(ctx),left.length?'':'primary')]),
          button('Not now',async e=>{if(!state.prefs.tour)state.prefs.tour='skipped';if(left.length)state.prefs.setup='hidden';await ctx.savePrefs();e.target.closest('.welcome').remove();},'quiet')])]));
    }

    /* ---- the doors ---- */
    const row=(title,text,label,fn)=>h('div.next-row',[h('div',[h('strong',{text:title}),h('p.muted',{text})]),button(label,fn)]);
    const door=(id,title,text,rows,...more)=>h('section.card.door',{'data-door':id},[h('div.card-head',[h('h2',{text:title})]),h('div.card-pad',[h('p.door-what',{text}),...rows]),h('div.door-more',more.map(([label,fn])=>button(label,fn,'quiet')))]);
    const games=data.recent.slice(0,3).map(g=>{const won=g.result==='1/2-1/2'?'Drew':(g.result==='1-0')===(g.side==='w')?'Won':'Lost';const them=g.side==='w'?g.black:g.white,elo=g.side==='w'?g.black_elo:g.white_elo;
      return row((/^(1-0|0-1|1\/2-1\/2)$/.test(g.result)?won+' against ':'Against ')+them+(elo?' ('+elo+')':''),[g.opening,g.speed,(g.date||'').replace(/\./g,'-')].filter(Boolean).join(' · '),g.has_annotations?'Open':'Review',()=>openGame(g.id));});
    if(m.mine_due)games.push(row(plural(m.mine_due,'puzzle')+' from your games','Positions you got wrong, ready to try again','Solve',()=>open('mine')));
    if(!games.length)games.push(data.me.names.length?row('No games yet','Bring them in from lichess, chess.com or a file','Add games',()=>go('imports')):row('Which player are you?','Your latest games show up here, ready to review','Tell Caissa',()=>identityDialog(ctx,again)));
    const openings=[m.lines?m.lines_due?row(plural(m.lines_due,'line')+' due','Of '+n(m.lines)+' in your repertoire','Drill',()=>go('repertoire')):row('Your repertoire',plural(m.lines,'line')+', nothing due today','Open',()=>go('repertoire')):row('Start a repertoire','Keep the lines you mean to play, and drill them','Start',()=>go('repertoire')),
      row('Your opening tree','What you play, how it scores, and where points go','Explore',()=>ctx.openExplorer({me:true}))];
    const held=state.collections.filter(c=>c.kind==='studies'&&c.games).length,packs=concepts.packs.filter(p=>p.concepts.length);
    const study=[packs.length?row('Concepts',concepts.due?concepts.due+' ready to solve':'Nothing due today',concepts.due?'Solve':'Open',()=>go('concepts')):row('Concepts','Turn a study into exercises grouped by idea',held?'Make one':'Look',()=>go('concepts')),
      held?row('Your studies',plural(held,'study').replace('studys','studies')+' in Caissa','Open',()=>go('studies')):row('Your lichess studies','Bring them all in at once, private ones too','Add',()=>go('studies'))];
    const doors=h('div.doors',[door('review','Review my games','See where a game turned, and try the moment again.',games,['All games',()=>go('database')],['Progress',()=>go('progress')]),
      door('openings','Work on openings','Know what to play, and why.',openings,['Master games',()=>go('masters')],['Scout an opponent',()=>go('scouting')]),
      door('study','Study','Ideas, annotated games and books.',study,['Books',()=>go('books')],['Analysis board',()=>go('analysis')])]);

    /* ---- training ---- */
    const wanted=Object.entries(data.goals.daily).filter(([,target])=>target>0);
    const goals=wanted.map(([kind,target])=>{const done=Math.min(data.done[kind]||0,target),full=done>=target;
      return h('div.goal'+(full?'.done':''),{'data-kind':kind},[h('span.goal-mark',{'aria-hidden':'true',text:full?'✓':''}),
        h('div.goal-body',[h('div.goal-line',[h('strong',{text:data.kinds[kind]}),h('span.muted',{text:(data.done[kind]||0)+' of '+target})]),
          h('progress',{max:target,value:done,'aria-label':data.kinds[kind]})]),
        button(full?'More':ACTION[kind],()=>open(GO[kind]),full?'quiet':'')]);});
    if(m.to_retry)goals.push(h('div.goal.goal-extra',[h('span'),h('div.goal-body',[h('strong',{text:plural(m.to_retry,'missed puzzle')+' to retry'})]),button('Retry',()=>{state.puzzleMode='retry';return go('tactics');})]));
    const s=data.streak,running=plan.session&&!plan.session.finished,rows=plan.week?.slots.length?TrainingPlan.todayRows(ctx,plan.week,again):[];
    const today=h('section.card.today-card',[h('div.card-head',[h('h2',{text:'Train today'}),h('div.toolbar',[...(plan.week?[button(plan.week.slots.length?'Change my week':'Plan my week',()=>TrainingPlan.editSchedule(ctx,plan.week,again),'quiet')]:[]),button('Set goals',()=>goalsDialog(ctx,data,again),'quiet')])]),
      h('div.card-pad',[...rows,h('div.train-now',[h('p',{text:running?'Your session is under way. The bar at the top carries on where you were.':rows.length?'Or train something else:':plan.week?.slots.length?'Nothing on your schedule today. Train anyway?':'Say how long you have. Caissa picks exercises for your weak spots.'}),
        ...(running?[]:[TrainingPlan.starter(ctx,plan.minutes||30,[15,30,45,60,90,120],fresh||left.length||rows.length?'':'primary')]),button('See my plan',()=>go('plan'),'quiet')]),
        ...(goals.length?plan.week?.slots.length?[h('details.daily-goals',[h('summary',{text:'Daily goals'}),...goals])]:[h('h3',{text:'Daily goals'}),...goals]:[])])]);
    const streak=h('section.card.streak-card',[h('div.card-head',[h('h2',{text:'Streak'}),h('span.muted',{text:'Best '+plural(s.best,'day')})]),
      h('div.card-pad',[h('div.streak-now',[h('strong',{text:n(s.current)}),h('span',{text:(s.current===1?'day':'days')+' in a row'})]),
        h('p.muted',{text:s.today?'Today counts.':s.current?'Do something today to keep it going.':'Do one exercise to start a streak.'}),calendar(h,data.calendar)])]);
    content.append(doors,h('div.home-grid',[today,h('div.section-stack',[streak,Coach.weekCard(ctx)])]));
    // Read afterwards: the first look at a large repertoire takes a moment.
    if(m.lines)api('me/gaps?limit=1').then(g=>{if(g.met)doors.querySelector('[data-door=openings] .card-pad').append(row(n(g.met)+(g.met===1?' gap':' gaps')+' in your repertoire','Replies you have met and have no line for','See them',()=>go('repertoire')));}).catch(()=>{});
  }

  /* ---------- charts ---------- */
  const COLOURS={lichess:1,'chess.com':2,'Over the board':3};
  // One line a series, one scale, and the nearest point read out on hover.
  function lineChart(h,series,opts){
    const W=Math.max(340,Math.min(1390,innerWidth-80)),H=250,L=44,R=14,T=12,B=26,svgNS='http://www.w3.org/2000/svg';
    const el=(tag,attrs)=>{const node=document.createElementNS(svgNS,tag);for(const [k,v] of Object.entries(attrs||{}))node.setAttribute(k,v);return node;};
    const all=series.flatMap(s=>s.points),xs=all.map(p=>p.x),ys=all.map(p=>p.y);
    const x0=Math.min(...xs),x1=Math.max(...xs);let y0=Math.min(...ys),y1=Math.max(...ys);
    const step=[1,2,5,10,20,50,100,200,500].find(v=>(y1-y0)/v<=4)||1000;y0=Math.floor(y0/step)*step;y1=Math.ceil(y1/step)*step;if(y0===y1){y0-=step;y1+=step;}
    const X=v=>L+(W-L-R)*(x1===x0?.5:(v-x0)/(x1-x0)),Y=v=>T+(H-T-B)*(1-(v-y0)/(y1-y0));
    const svg=el('svg',{viewBox:`0 0 ${W} ${H}`,class:'line-chart',role:'img','aria-label':opts.label});
    for(let v=y0;v<=y1;v+=step){svg.append(el('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),class:'grid'}));const t=el('text',{x:L-7,y:Y(v)+4,'text-anchor':'end'});t.textContent=v+(opts.unit||'');svg.append(t);}
    const span=x1-x0,when=v=>new Date(v).toLocaleDateString(undefined,span>400*864e5?{month:'short',year:'numeric'}:{day:'numeric',month:'short'});
    for(const [v,anchor] of span?[[x0,'start'],[x0+span/2,'middle'],[x1,'end']]:[[x0,'middle']]){const t=el('text',{x:X(v),y:H-7,'text-anchor':anchor});t.textContent=when(v);svg.append(t);}
    for(const s of series){const slot='series-'+s.slot;
      if(s.points.length>1)svg.append(el('path',{d:'M'+s.points.map(p=>X(p.x).toFixed(1)+' '+Y(p.y).toFixed(1)).join('L'),class:'line '+slot}));
      const last=s.points.at(-1);svg.append(el('circle',{cx:X(last.x),cy:Y(last.y),r:4,class:'dot '+slot}));}
    const cross=el('line',{y1:T,y2:H-B,class:'cross',visibility:'hidden'}),mark=el('circle',{r:5,class:'dot',visibility:'hidden'});svg.append(cross,mark);
    const tip=h('div.chart-tip',{hidden:true}),box=h('div.chart-box',[svg,tip]);
    svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),px=(e.clientX-r.left)*W/r.width,py=(e.clientY-r.top)*H/r.height;let best=null,gap=Infinity;
      for(const s of series)for(const p of s.points){const d=Math.abs(X(p.x)-px)*3+Math.abs(Y(p.y)-py);if(d<gap){gap=d;best={s,p};}}
      const {s,p}=best;cross.setAttribute('x1',X(p.x));cross.setAttribute('x2',X(p.x));mark.setAttribute('cx',X(p.x));mark.setAttribute('cy',Y(p.y));mark.setAttribute('class','dot series-'+s.slot);cross.setAttribute('visibility','visible');mark.setAttribute('visibility','visible');
      tip.hidden=false;tip.replaceChildren(h('b',{text:p.y+(opts.unit||'')}),h('span',{text:[series.length>1?s.name:'',p.note||new Date(p.x).toLocaleDateString()].filter(Boolean).join(' · ')}));tip.style.left=Math.max(8,Math.min(80,X(p.x)/W*100))+'%';});
    svg.addEventListener('pointerleave',()=>{tip.hidden=true;cross.setAttribute('visibility','hidden');mark.setAttribute('visibility','hidden');});
    return h('div',[...(series.length>1?[h('div.chart-legend',series.map(s=>h('span',[h('i.series-'+s.slot),s.name])))]:[]),box]);
  }
  const results=(h,c)=>h('div.wdl',{title:c.wins+' won · '+c.draws+' drawn · '+c.losses+' lost'},[['wins','won'],['draws','drew'],['losses','lost']].filter(([k])=>c[k]).map(([k,cls])=>h('i.'+cls,{style:{width:100*c[k]/c.games+'%'}})));

  // Both sites side by side. They rate on different scales, so nothing is added up or converted.
  function standingCard(ctx,rows){
    const {h}=ctx,order=['ultraBullet','bullet','blitz','rapid','classical','correspondence'],sites=['lichess','chess.com'].filter(s=>rows.some(r=>r.site===s)),speeds=[...new Set(rows.map(r=>r.speed))].sort((a,b)=>order.indexOf(a)-order.indexOf(b));
    const cell=(site,speed)=>{const r=rows.find(x=>x.site===site&&x.speed===speed);return h('td',r?{title:'Best '+n(r.best)+' · last played '+r.day}:{},r?[h('strong',{text:n(r.rating)}),h('small.muted',{text:plural(r.games,'game')})]:[h('span.muted',{text:'–'})]);};
    return h('section.card.standing-card',[h('div.card-head',[h('h2',{text:'Where you stand'}),h('span.muted',{text:'After your latest game in Caissa'})]),h('div.card-pad',[h('table.standing',[h('thead',[h('tr',[h('th',{text:''}),...sites.map(s=>h('th',{scope:'col',text:s}))])]),
      h('tbody',speeds.map(sp=>h('tr',[h('th',{scope:'row',text:sp[0].toUpperCase()+sp.slice(1)}),...sites.map(s=>cell(s,sp))])))]),...(sites.length>1?[h('p.muted',{text:'The two sites rate on different scales, so their numbers do not compare directly.'})]:[])])]);
  }

  async function progress(content,ctx){
    const {h,api,button,select,state,heading,go}=ctx;let closed=false,timer;
    state.analysisCleanup=()=>{closed=true;clearTimeout(timer);};
    const body=h('div.section-stack'),remembered=state.progress||(state.progress={speed:'',months:''});
    const speed=select([['','Most played']],'',()=>{remembered.speed=speed.value;load();}),months=select([['','All time'],['1','Last month'],['3','Last 3 months'],['12','Last year']],remembered.months,()=>{remembered.months=months.value;load();});
    speed.setAttribute('aria-label','Time control');months.setAttribute('aria-label','Period');
    content.append(heading('How you are getting on','Progress','Your rating, accuracy and results, from the games in your library.',[speed,months,button('Which player am I?',()=>identityDialog(ctx,()=>go('progress')),'quiet')]),body);
    let ticket=0;
    async function load(quiet){
      const mine=++ticket;clearTimeout(timer);if(!quiet)body.style.opacity=.5;
      const data=await api('me/progress?'+new URLSearchParams({speed:remembered.speed,months:remembered.months}));
      if(closed||mine!==ticket)return;body.style.opacity='';
      if(!data.me.names.length||!data.games&&!data.speeds){body.replaceChildren(askWho(ctx,'Name yourself or sync an account, and your charts fill in.',()=>go('progress')));return;}
      const label=s=>s==='all'?'Every time control':s==='unknown'?'Over the board / unknown':s[0].toUpperCase()+s.slice(1);
      speed.replaceChildren(...[...Object.entries(data.speeds).sort((a,b)=>b[1]-a[1]).map(([s,c])=>h('option',{value:s,text:label(s)+' · '+n(c)})),h('option',{value:'all',text:label('all')})]);speed.value=data.speed;
      const card=(title,child,note)=>h('section.card',[h('div.card-head',[h('h2',{text:title}),note?h('span.muted',{text:note}):'' ]),h('div.card-pad',[child])]);
      const day=text=>Date.parse(text+'T12:00');
      const ratings=data.ratings.filter(r=>r.points.length>1).map(r=>({name:r.site,slot:COLOURS[r.site]||1,points:r.points.map(p=>({x:day(p.day),y:p.rating}))})).sort((a,b)=>a.slot-b.slot);
      const accuracy=data.accuracy.map(a=>({x:day(a.month+'-15'),y:a.accuracy,note:new Date(day(a.month+'-15')).toLocaleDateString(undefined,{month:'long',year:'numeric'})+' · '+plural(a.games,'game')}));
      const t=data.totals,first=data.ratings.map(r=>r.points).sort((a,b)=>b.length-a.length)[0];
      const tile=(value,text)=>h('div.stat-tile',[h('strong',{text:value}),h('span.muted',{text})]);
      const gain=first?.length>1?first.at(-1).rating-first[0].rating:null;
      const table=side=>{const rows=data.openings.filter(o=>o.color===side).slice(0,8);return card(side==='w'?'Openings as White':'Openings as Black',rows.length?h('div.opening-results',rows.map(o=>h('button',{type:'button',title:'Walk this in your opening tree',onclick:()=>{state.explorerPrefill={me:true,color:side,moves:o.moves};return go('openingbook');}},[h('span',{text:o.name}),h('span.muted',{text:plural(o.games,'game')}),results(h,o),h('b',{text:o.score_pct+'%'})]))):h('p.muted',{text:'No finished games with this colour.'}));};
      body.replaceChildren(h('div.stat-tiles',[tile(n(data.games),'games'),tile(t.games?t.score_pct+'%':'—','score'),
          tile(first?n(first.at(-1).rating):'—',gain===null?'rating':'rating · '+(gain>=0?'+':'−')+Math.abs(gain)+' in this period'),tile(accuracy.length?accuracy.at(-1).y+'%':'—','accuracy, latest month')]),
        ...(data.standing.length?[standingCard(ctx,data.standing)]:[]),
        ratings.length?card('Rating',lineChart(h,ratings,{label:'Rating over time'})):card('Rating',h('p.muted',{text:data.speed==='all'?'Choose one time control to see its rating.':'Not enough rated games to draw a line.'})),
        accuracy.length>1?card('Accuracy',lineChart(h,[{name:'Accuracy',slot:1,points:accuracy}],{label:'Average accuracy by month',unit:'%'}),data.accuracy_pending?'Still reading '+plural(data.accuracy_pending,'game')+'…':'Average by month, games with evaluations')
          :card('Accuracy',h('p.muted',{text:data.accuracy_pending?'Reading your analysed games…':'Needs evaluated games in at least two months. Lichess games you analysed there bring theirs along; for others, use Analyse this game and save.'})),
        h('div.two-up',[table('w'),table('b')]),
        card('Results by month',data.months.length?h('div.month-results',data.months.slice(-12).reverse().map(m=>h('div',[h('span',{text:new Date(day(m.month+'-15')).toLocaleDateString(undefined,{month:'short',year:'numeric'})}),h('span.muted',{text:plural(m.games,'game')}),results(h,m),h('b',{text:m.score_pct+'%'})]))):h('p.muted',{text:'No dated games.'}),'Won · drawn · lost'));
      // Accuracy is worked out once per game, a second or so at a time.
      if(data.accuracy_pending)timer=setTimeout(()=>load(true).catch(()=>{}),400);
    }
    await load();
  }
  window.Home={mount,progress,identityDialog,askWho,lineChart,pathCard};
})();
