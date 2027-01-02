/* The guided tour, the Help page behind it, and the search box that reaches everything. */
(function () {
  'use strict';
  const SAMPLE='[Event "A night at the opera"]\n[Site "Paris"]\n[Date "1858.??.??"]\n[White "Paul Morphy"]\n[Black "Duke Karl / Count Isouard"]\n[Result "1-0"]\n[ECO "C41"]\n[Opening "Philidor Defense"]\n\n1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0';
  // id, page, title, what it is for, things to know, and the stops of its tour:
  // [selector, title, text]. A stop whose target is not on the page is skipped.
  const TOPICS=[
    {id:'home',view:'home',title:'Today',about:'The three places people go most, and today’s training under them.',
      tips:['Set goals decides what counts each day and how many days off your streak allows.','Work is counted as you do it, on any page.','Start training builds a session from your weak spots. Training plan shows how it chooses.','Your week compares results, ratings and practice with the week before, and names your costliest opening and weakest puzzle theme.'],
      steps:[['.doors','Where to?','Review a game, work on your openings, or study. Each button goes straight to the work that is waiting.'],
        ['.today-card','Train today','Choose how long you have and start, or pick a goal. Progress is counted for you.'],
        ['.streak-card','Your streak','Every active day fills a square. You choose how many days off it allows.'],
        ['.week-card','Your week','Results, rating and practice beside the week before, with the opening and the puzzle theme that cost you most.'],
        ['.account-chip','Your account','Your linked account and whether its games are up to date, on every page. Open it to sync now.'],
        ['.topbar-find','Find anything','Press ⌘K or Ctrl+K on any page to jump to a player, opening, collection, game or page.']]},
    {id:'setup',view:'setup',title:'Set up',about:'What Caissa needs to be at its best, and one button to get each piece.',
      tips:['Every step is optional.','Stockfish comes with the app. Updates come straight from its authors and are checked before they are used.','The master games database has its own licence, so you download that file yourself. Caissa finds it in your Downloads folder and does the rest.'],
      steps:[['.setup-list','One list','A tick means it is ready. Anything else has a button beside it. Come back here from Settings or Help.']]},
    {id:'plan',view:'plan',title:'Training plan',about:'Your week, your road to a title, and sessions built on where your slow games lose points.',
      tips:['It reads your rapid, classical and tournament games. Blitz and bullet are left out.','The bars show winning chances given away per game. They are not a rating estimate.','Add your rating after each tournament to see how far the next title is.','A session can be stopped at any time. What you did still counts.'],
      steps:[['.week-plan','Your week','Choose your days and what each session is about. Today opens with it, and a missed one can be moved.'],['.points-card','Where your points go','The longest bar costs you most. Sessions start there.'],['.start-card','Start training','Say how many minutes you have. A bar at the top then takes you from one exercise to the next.'],
        ['.otb-card','Your road to a title','Add your rating after each event to see how far the next US Chess and FIDE titles are.'],['.known-card','What you already know','Set your level once, and endings, themes and concepts below it stay out of your way.'],['.slow-card','Slow games','Long games, reviewed afterwards, teach the most. Type in your score sheets here.'],['.path-stops','The work on the way','Four stages, from Expert to International Master. Click any stage to see what it asks for.']]},
    {id:'imports',view:'imports',title:'Add games',about:'Bring in your games from lichess, chess.com or PGN files.',
      tips:['An account you add here keeps its new games arriving.','Drop a PGN file anywhere in the window to import it.','Your lichess studies are on the Studies page.','Undo an import from the import history.'],
      steps:[['.sync-card','Your accounts','Add your lichess or chess.com name once. Only new games are downloaded after that.']]},
    {id:'database',view:'database',title:'All games',about:'Every game you have, with filters, sorting and tools for many games at once.',
      tips:['Click a column heading to sort.','Shift-click selects a range; ⌘ or Ctrl-click adds one game.','Double-click a game, or press Enter, to open it.','Filters suggest names as you type.'],
      steps:[['.games','Your games','Double-click a game to open it. Click a heading to sort. Select several to tag, file, export or delete them together.'],
        ['.library-aside','Preview','The selected game plays here without leaving the list.']]},
    {id:'positions',view:'positions',title:'Position search',about:'Find every game that reached a position. It also feeds your opening tree and repertoire gaps. Some programs call this indexing.',
      tips:['Each game is read once. Nothing in it changes.','New games and studies are read by themselves unless you switch that off.','On the analysis board, Games with this position lists the games that reached it.','A game with an illegal move in its file cannot be read, and is left out.'],
      steps:[['.position-card','Position search','Caissa reads each game once, so it can find any position in it. The bar shows how many are ready, and one button does the rest.'],
        ['.position-auto','Let it run by itself','With these on, whatever you import can be found by position a moment later. You never have to think about it again.'],
        ['.position-uses','Where you will notice it','Your opening tree, the games behind any position, and the gaps in your repertoire all come from this.']]},
    {id:'masters',view:'masters',title:'Master games',about:'Download a master’s games in any opening and turn them into preparation.',
      tips:['Start typing a name or an opening and choose from the list.','Fetched games can become an opening tree, repertoire lines, or a comparison with your own games.','Player archives come from PGN Mentor and are kept, so a second opening is instant.'],
      steps:[['.mentor-card','Pick a master and an opening','Type a few letters of each. Caissa downloads the games, keeps the ones in that opening, and builds a tree from them.']]},
    {id:'analysis',view:'analysis',title:'Analysis board',about:'Look at any game or position with Stockfish, notes, variations and a full game review.',sample:true,
      tips:['L turns the engine on and off, F flips the board, and the arrow keys walk the game.','Right-click a move for its variations menu; right-click and drag to draw arrows.','After Analyse this game, Learn from your mistakes replays every slip as a question.','Open as many boards as you like in tabs.'],
      steps:[['.board-tabs','Boards in tabs','This is Morphy’s Opera Game, opened so you have something to look at. Each game gets its own tab.'],
        ['.review','Game review','One press has Stockfish read the whole game: accuracy, mistakes and a graph. Then Learn from your mistakes asks you to find better moves.'],
        ['[data-panel=engine]','Live engine','Switch it on for the best lines and a bar showing who is ahead.'],
        ['[data-panel=notation]','Moves and notes','Click a move to go there. Play a different one to start a variation. Comments save with the game.']]},
    {id:'openingbook',view:'openingbook',title:'Opening explorer',about:'Your own opening tree, any player’s, or a reference database, move by move.',
      tips:['My openings covers every name and account you said is yours.','← and → walk the line; ↑ and ↓ choose a move.','Where the points go lists the lines that cost you most.'],
      steps:[['.opening-grid .context-tabs','Three trees','My openings is built from your games. Collection tree reads anybody’s. Reference databases are the wider world.'],
        ['.opening-grid .board-holder','Walk it','Play a move on the board or click one in the list. The arrows show what is played most.']]},
    {id:'repertoire',view:'repertoire',title:'Repertoire',about:'The lines you mean to play, drilled on a schedule until they stick.',
      tips:['Add lines from the analysis board or from a master’s games.','A clean run comes back later each time; a miss comes back tomorrow.','Gaps lists replies you have met, or are likely to meet, that no line of yours answers.'],
      steps:[['.page-heading','Your repertoire','Lines you save appear here. Drill due lines plays the opponent for you and checks your answers. Once you have lines, Gaps lists the replies they do not cover.']]},
    {id:'scouting',view:'scouting',title:'Scout a player',about:'A report on any player: what they open with, where they lose, and what to play against them.',
      tips:['Fetch an opponent’s latest games straight from lichess or chess.com.','The game plan at the top says what to expect with each colour.','Print prep sheet gives you one page to take along.'],
      steps:[['.desk-body .filters','Prepare for someone','Enter a name, choose where their games come from, and build the report. It starts with a game plan for each colour.']]},
    {id:'books',view:'books',title:'Books',about:'Your chess PDFs, with notes, saved positions and a board beside the page.',
      tips:['Drop PDFs on the shelf to add them.','The board beside the page saves a position to that page.','Separate window puts the book on another monitor.'],
      steps:[['.shelf-grid','Your shelf','Drop PDFs here. Open one to read with a board beside it, and save notes and positions page by page.']]},
    {id:'tactics',view:'tactics',title:'Puzzles',about:'Rated puzzles at your level, positions from your own games, and a race against the clock.',
      tips:['N or Space goes to the next puzzle once this one is done.','A missed puzzle comes back when you choose Retry.','From my games finds moments where one move was clearly best and you played another.'],
      steps:[['.desk-body > .section-tabs','Three ways to solve','Rated puzzles match your level. From my games uses your own mistakes. Puzzle Rush is as many as you can before three misses.']]},
    {id:'lesson',view:'lesson',title:'Lessons',about:'One board shared live with a coach, who only needs a browser.',
      tips:['Start a lesson, then send the link. Talk on any call you like.','Your coach sees only the games you share, and never your comments.','When your coach asks a question, the moves after it are hidden from you.','Nothing is saved when a lesson ends.'],steps:[['.page-heading','Work with a coach','Start a lesson here and send the link. Moves and arrows show on both boards at once.']]},
    {id:'concepts',view:'concepts',title:'Concepts',about:'Positions from your own studies, grouped by the idea they teach.',
      tips:['Make a set from any study. The study itself is not changed.','Solved positions come back after 3, 9 and 27 days, and missed ones the next day.','If your move is as good as the answer, Caissa says so and asks you to look for the one that shows the idea.'],
      steps:[['.page-heading','Ideas, one at a time','Each card is one idea with a few positions. Solve them, read why, and they come back until they stick.']]},
    {id:'endgames',view:'endgames',title:'Endgames',about:'Theoretical endings that decide title games, played against perfect defence.',
      tips:['Every move is checked against the tablebase, so you hear about a slip at once.','A draw counts once you have held it for 15 moves.','A run with a hint or a taken-back slip does not count as solved.'],
      steps:[['.endgame-list','Twenty-two endings','From Lucena to queen and pawn against queen. A tick means you did it without help. I know this leaves one out.']]},
    {id:'progress',view:'progress',title:'Progress',about:'Your rating, accuracy and results over time.',
      tips:['Each time control has its own rating line.','Accuracy needs games with evaluations.','Click an opening to walk it in your tree.'],
      steps:[['.page-heading','How you are getting on','Ratings, accuracy by month and results by opening, from the games in your library.']]},
    {id:'training',view:'training',title:'Blindfold',about:'Seven levels of seeing the board without looking at it.',tips:['Hold Space to peek. Peeks are counted.'],steps:[]},
    {id:'computer',view:'computer',title:'Play computer',about:'A game against Stockfish at eleven levels.',tips:['Level 11 is full strength. Levels are practice settings, not ratings.','Play from here, on the analysis board or in the opening explorer, starts a game from that position.','Analyze game takes it to the analysis board.'],steps:[['.computer-grid .section-stack','Set up a game','Choose a level and a side, then New game. Everything about the game is kept here.']]},
    {id:'studies',view:'studies',title:'Studies',about:'Your lichess studies, and folders for keeping preparation tidy.',tips:['With lichess connected, every study arrives at once, private ones too.','Chapters you edit here are never overwritten.','Every collection exports as one PGN.'],
      steps:[['.study-sync','Your lichess studies','Connect lichess and bring in every study, including private ones. Chapters you edit here are never overwritten.']]},
    {id:'settings',view:'settings',title:'Settings',about:'Boards, pieces, sound, dark theme, accounts and where your library lives.',tips:['Library & storage makes a backup of everything in one file, and restores it.'],steps:[]}];
  const KEYS=[['⌘K / Ctrl+K','Find anything'],['← →','Previous and next move'],['↑ ↓','Previous and next variation, or choose a move in the explorer'],['L','Engine on or off (analysis board)'],['F','Flip the board'],['N or Space','Next puzzle'],['Enter','Open the selected game'],['Esc','Close a dialog, menu or the tour']];
  // The first tour is only this: enough to find the way. Each page explains itself later.
  const INTRO=[['.group-nav','Four places','Home is your day. Games is your library. Analysis is where you study. Train is where you practise.'],
    ['.doors','Start here','Review a game, work on your openings, or study. Each button goes straight to the work that is waiting.'],
    ['.today-card','Train today','Say how long you have, and Caissa picks exercises for your weak spots.'],
    ['.topbar-find','Find anything','Press ⌘K or Ctrl+K on any page to jump to a player, opening, collection, game or page.'],
    ['.topbar-help','Help, wherever you are','This opens help for the page you are on, beside your work. Pages offer a short tour the first time you visit.']];
  let ctx=null,running=null;

  /* ---------- the tour ---------- */
  async function tour(_,only){
    if(running)running.close();
    const {h,go,state,savePrefs}=ctx;
    const home=TOPICS[0],topics=only==='all'?TOPICS.filter(t=>t.steps.length):only?[TOPICS.find(t=>t.id===only)]:[{...home,title:'Caissa',steps:INTRO}];
    const stops=topics.flatMap(t=>t.steps.map(([target,title,text])=>({topic:t,target,title,text})));
    let at=-1,ticket=0,closed=false;const back=document.activeElement;
    const spot=h('div.tour-spot',{'aria-hidden':'true'}),card=h('section.tour-card',{role:'dialog','aria-label':'Tour of Caissa',tabindex:'-1'});
    document.body.append(spot,card);
    const place=()=>{
      const el=closed?null:document.querySelector(stops[at]?.target);if(!el)return;
      const r=el.getBoundingClientRect(),pad=6,top=Math.max(4,r.top-pad),left=Math.max(4,r.left-pad),bottom=Math.min(innerHeight-4,r.bottom+pad),right=Math.min(innerWidth-4,r.right+pad);
      Object.assign(spot.style,{top:top+'px',left:left+'px',width:Math.max(0,right-left)+'px',height:Math.max(0,bottom-top)+'px'});
      const c=card.getBoundingClientRect(),gap=14;let x=Math.min(Math.max(12,left),innerWidth-c.width-12),y=bottom+gap;
      if(y+c.height>innerHeight-12)y=top-gap-c.height;
      if(y<12){y=Math.min(Math.max(12,top),innerHeight-c.height-12);x=right+gap+c.width<innerWidth?right+gap:left-gap-c.width>0?left-gap-c.width:innerWidth-c.width-20;if(x===innerWidth-c.width-20)y=innerHeight-c.height-20;}
      card.style.left=x+'px';card.style.top=y+'px';};
    async function show(index,step){
      const mine=++ticket;if(index<0)return;if(index>=stops.length)return close('done');
      const stop=stops[index];
      if(state.view!==stop.topic.view){
        if(stop.topic.sample&&!state.parsed?.root.children.length)await ctx.openPgn(SAMPLE);else await go(stop.topic.view);
        // Moving on by hand while the page was loading wins.
        if(mine!==ticket||closed)return;}
      let el=null;for(let i=0;i<25&&!el;i++){el=document.querySelector(stop.target);if(!el||!el.getClientRects().length){el=null;await new Promise(r=>setTimeout(r,80));if(mine!==ticket||closed)return;}}
      if(!el){return show(index+(step||1),step);}
      at=index;const last=at===stops.length-1;
      el.scrollIntoView({block:'center',behavior:'instant'});
      card.replaceChildren(h('div.tour-count.muted',{text:stop.topic.title+' · '+(at+1)+' of '+stops.length}),h('h2',{text:stop.title}),h('p',{text:stop.text}),
        h('div.toolbar',[ctx.button(only&&only!=='all'?'Close':'Skip the tour',()=>close('done'),'quiet'),h('span.action-gap'),...(at?[ctx.button('Back',()=>show(at-1,-1))]:[]),ctx.button(last?'Finish':'Next',()=>show(at+1,1),'primary')]));
      place();requestAnimationFrame(place);card.querySelector('.primary').focus({preventScroll:true});
    }
    const keys=e=>{if(document.querySelector('dialog[open]'))return;
      if(e.key==='Escape'){e.preventDefault();close('done');}else if(e.key==='ArrowRight'){e.preventDefault();e.stopPropagation();show(at+1,1);}else if(e.key==='ArrowLeft'){e.preventDefault();e.stopPropagation();show(at-1,-1);}};
    function close(why){if(closed)return;closed=true;running=null;spot.remove();card.remove();document.removeEventListener('keydown',keys,true);removeEventListener('resize',place);removeEventListener('scroll',place,true);
      if(why&&(!only||only==='all')&&state.prefs.tour!=='done'){state.prefs.tour='done';savePrefs().catch(()=>{});const w=document.querySelector('.welcome');if(w?.dataset.left==='0')w.remove();else w?.querySelectorAll('button').forEach(b=>{if(b.textContent==='Show me around')b.remove();});}
      if(back?.isConnected)back.focus();}
    document.addEventListener('keydown',keys,true);addEventListener('resize',place);addEventListener('scroll',place,true);
    running={close};
    await show(0,1);
  }

  /* ---------- help ---------- */
  function help(content){
    const {h,button,go,heading}=ctx;
    const search=h('input',{type:'search',placeholder:'Search help: streak, studies, repertoire…','aria-label':'Search help'}),list=h('div.help-list');
    const showMe=t=>t.steps.length?tour(null,t.id):go(t.view);
    function draw(){
      const words=search.value.toLowerCase().split(/\s+/).filter(Boolean),has=text=>words.every(w=>text.toLowerCase().includes(w));
      const found=TOPICS.filter(t=>has([t.title,t.about,...t.tips,...t.steps.flat()].join(' '))),keys=KEYS.filter(k=>has(k.join(' ')+' keyboard shortcuts'));
      list.replaceChildren(...found.map(t=>h('section.card.card-pad.help-topic',{'data-topic':t.id},[h('div.help-head',[h('div',[h('h2',{text:t.title}),h('p',{text:t.about})]),h('div.toolbar',[button(t.steps.length?'Show me':'Open',()=>showMe(t))])]),h('ul',t.tips.map(text=>h('li',{text})))])),
        ...(keys.length?[h('section.card.card-pad.help-topic',[h('h2',{text:'Keyboard'}),h('dl.help-keys',keys.flatMap(([k,text])=>[h('dt',[h('kbd',{text:k})]),h('dd',{text})]))])]:[]),
        ...(!found.length&&!keys.length?[ctx.empty('Nothing matches that','Try a shorter word, or the name of a page.')]:[]));
    }
    search.addEventListener('input',draw);
    content.append(heading('How everything works','Help','What each page does, with a tour that points at the real buttons.',[button('Take the short tour',()=>tour(),'primary'),button('Tour every page',()=>tour(null,'all')),button('Set up Caissa',()=>go('setup'))]),h('div.help-search',[search]),list);draw();
  }

  /* ---------- help beside the work ---------- */
  let panel=null,offering=null;
  const topicOf=view=>TOPICS.find(t=>t.view===view);
  function fillPanel(){
    const {h,button,go,state}=ctx,t=topicOf(state.view)||TOPICS[0];
    panel.replaceChildren(h('div.help-panel-head',[h('h2',{text:t.title}),h('button.dialog-close',{type:'button','aria-label':'Close help',text:'×',onclick:()=>toggle(false)})]),
      h('p',{text:t.about}),...(t.steps.length?[h('div.toolbar',[button('Show me on the page',()=>{if(innerWidth<1100)toggle(false);return tour(null,t.id);},'primary')])]:[]),
      h('h3',{text:'Good to know'}),h('ul',t.tips.map(text=>h('li',{text}))),
      h('h3',{text:'Keyboard'}),h('dl.help-keys',KEYS.filter(([k])=>t.id==='analysis'||/K|Esc/.test(k)||t.id==='tactics'&&/Next|N or/.test(k)).flatMap(([k,text])=>[h('dt',[h('kbd',{text:k})]),h('dd',{text})])),
      h('div.toolbar.help-panel-foot',[button('All help',()=>go('help'),'quiet'),button('Short tour of Caissa',()=>{if(innerWidth<1100)toggle(false);return tour();},'quiet')]));
  }
  function toggle(on=!panel){
    const b=document.querySelector('.topbar-help');
    if(on&&!panel){panel=App.h('aside.help-panel',{id:'help-panel','aria-label':'Help for this page'});document.body.append(panel);fillPanel();panel.querySelector('.dialog-close').focus();}
    else if(!on&&panel){const held=panel.contains(document.activeElement);panel.remove();panel=null;if(held)b?.focus();}
    document.body.classList.toggle('help-open',!!panel);b?.setAttribute('aria-expanded',String(!!panel));
    // Boards size themselves to the room they have, which has just changed.
    dispatchEvent(new Event('resize'));
  }
  const helpButton=()=>App.h('button.topbar-help',{type:'button','aria-label':'Help for this page','aria-expanded':'false','aria-controls':'help-panel',title:'Help for this page',text:'?',onclick:()=>toggle()});
  // A page offers its own tour the first time it is opened, once the short tour is behind you.
  function arrived(view){
    if(!ctx)return;const {h,button,state,savePrefs}=ctx;if(panel)fillPanel();
    const seen=state.prefs.seen||{},mark=v=>{state.prefs.seen={...state.prefs.seen,[v]:1};savePrefs().catch(()=>{});};
    if(offering&&offering!==view){mark(offering);offering=null;}
    const t=topicOf(view);if(state.prefs.tour!=='done'||running||seen[view]||!t?.steps.length||['home','help','setup'].includes(view)||document.querySelector('.session-bar:not([hidden])'))return;
    offering=view;const done=()=>{offering=null;mark(view);strip.remove();};
    const strip=h('div.page-offer',{role:'note'},[h('span',{text:'New to '+t.title+'? '+t.about}),h('div.toolbar',[button('Show me around',()=>{done();return tour(null,t.id);}),button('No thanks',done,'quiet')])]);
    document.querySelector('.desk-body')?.prepend(strip);
  }

  /* ---------- find anything ---------- */
  function find(){
    const {h,api,go,state,openGame,openExplorer,modules}=ctx;
    if(document.querySelector('dialog[open]'))return;
    const input=h('input',{type:'text',role:'combobox','aria-expanded':'true','aria-controls':'find-results','aria-label':'Find a player, opening, collection, game or page',placeholder:'Find a player, opening, collection, game or page',autocomplete:'off',spellcheck:'false'});
    const results=h('div.find-results',{id:'find-results',role:'listbox'}),dialog=h('dialog.find-dialog',{'aria-label':'Find anything'},[input,results]);
    let rows=[],at=0,ticket=0,timer;
    const close=()=>{dialog.close();};
    dialog.addEventListener('close',()=>{clearTimeout(timer);ticket++;dialog.remove();});
    dialog.addEventListener('click',e=>{if(e.target===dialog)close();});
    const run=async i=>{const row=rows[i];if(!row)return;close();try{await row.go();}catch(err){App.toast(err.message,5000);}};
    const mark=()=>[...results.querySelectorAll('[role=option]')].forEach((el,i)=>{el.setAttribute('aria-selected',String(i===at));if(i===at){el.scrollIntoView({block:'nearest'});input.setAttribute('aria-activedescendant',el.id);}});
    const browse=filters=>{state.filters=filters;state.offset=0;return go('database');};
    function draw(groups){
      rows=groups.flatMap(g=>g[1]);at=0;let n=0;
      results.replaceChildren(...groups.filter(g=>g[1].length).flatMap(([label,items])=>[h('div.find-group',{text:label}),...items.map(item=>{const i=n++;return h('div.find-row',{role:'option',id:'find-'+i,onmousedown:e=>{e.preventDefault();run(i);},onmousemove:()=>{if(at!==i){at=i;mark();}}},[h('span',{text:item.text}),h('small.muted',{text:item.note||''})]);})]));
      if(!rows.length)results.replaceChildren(h('p.muted',{text:input.value.trim()?'Nothing found.':''}));mark();
    }
    const pages=term=>modules.filter(m=>m[1].toLowerCase().includes(term.toLowerCase())).slice(0,term?4:20).map(m=>({text:m[1],note:m[2]||'',go:()=>go(m[0])}));
    async function look(){
      const term=input.value.trim(),mine=++ticket;if(!term)return draw([['Go to',pages('')]]);
      const data=await api('find?'+new URLSearchParams({q:term}));if(mine!==ticket)return;
      draw([['Go to',pages(term)],['Players',data.players.map(p=>({text:p.value,note:p.label,go:()=>browse({player:p.value})}))],
        ['Openings',data.openings.map(o=>({text:o.name,note:o.eco,go:()=>browse({opening:o.name})}))],
        ['Collections',data.collections.map(c=>({text:c.name,note:c.kind==='studies'?'Study':'Collection',go:()=>browse({collection:String(c.id),kind:c.kind||'games'})}))],
        ['Games',data.games.map(g=>({text:g.white+' — '+g.black,note:[g.event,(g.date||'').slice(0,4),g.result].filter(Boolean).join(' · '),go:()=>openGame(g.id)}))],
        ['Books',data.books.map(b=>({text:b.title,note:b.author,go:()=>{state.openBook=b.id;return go('books');}}))],
        ['Get a master’s games',data.masters.map(m=>({text:m.name,note:m.games.toLocaleString()+' games to download',go:()=>{state.mentor={player:m.name};return go('masters');}}))],
        ['Help',TOPICS.filter(t=>(t.title+' '+t.about+' '+t.tips.join(' ')).toLowerCase().includes(term.toLowerCase())).slice(0,3).map(t=>({text:t.title+': how it works',go:()=>go('help').then(()=>document.querySelector('[data-topic="'+t.id+'"]')?.scrollIntoView({block:'start'}))}))]]);
    }
    input.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>look().catch(err=>draw([])),120);});
    input.addEventListener('keydown',e=>{const n=rows.length;
      if(e.key==='ArrowDown'&&n){e.preventDefault();at=(at+1)%n;mark();}else if(e.key==='ArrowUp'&&n){e.preventDefault();at=(at-1+n)%n;mark();}
      else if(e.key==='Enter'){e.preventDefault();run(at);}});
    document.body.append(dialog);dialog.showModal();input.focus();look();
  }
  window.Guide={TOPICS,INTRO,tour,help,find,helpButton,arrived,toggle,
    init(value){ctx=value;document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='k'){e.preventDefault();if(running)running.close();find();}
      else if(e.key==='Escape'&&panel&&!running&&!document.querySelector('dialog[open]')&&panel.contains(document.activeElement))toggle(false);});}};
})();
