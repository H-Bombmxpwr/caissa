/* Everything Caissa needs to be at its best, in one list: what it is for, whether it is
   there, and one button to get it. */
(function () {
  'use strict';
  const n=v=>Number(v).toLocaleString(),size=b=>b>=1e9?(b/1e9).toFixed(1)+' GB':Math.max(1,Math.round(b/1e6))+' MB';
  // What is still missing, in the order it is worth doing.
  function missing(d){return [!d.names.length&&!d.account.accounts.length&&'you',!d.puzzles.puzzles&&'puzzles',!d.engine.installed&&'engine',!d.base.attached.length&&'base'].filter(Boolean);}
  const essential=d=>missing(d).filter(k=>k!=='base');

  function page(content,ctx){
    const {h,button,api,go,heading,act,link,savePrefs,state}=ctx;let timer,closed=false,baseOpen=state.setupStep==='base',files=[],shape='';state.setupStep=null;
    const list=h('div.setup-list'),foot=h('div.toolbar.setup-foot');
    content.append(heading('Get ready','Set up Caissa','Each step is optional, and you can come back at any time.'),h('section.card.setup-card',[list]),foot);
    state.analysisCleanup=()=>{closed=true;clearTimeout(timer);};
    const row=(id,done,title,text,extra,...buttons)=>h('article.setup-row',{'data-step':id,'data-done':done?'yes':'no'},[h('span.setup-mark',{'aria-hidden':'true',text:done?'✓':''}),
      h('div',[h('h2',{text:title}),h('p',{text}),...(extra||[])]),h('div.toolbar',buttons.filter(Boolean))]);
    const bar=(done,total,label)=>h('progress',{...(total?{max:total,value:done}:{}),'aria-label':label});
    const fail=text=>text?[h('p.error-message',{text})]:[];
    const post=(path,body)=>act(async()=>{await api(path,body||{});await load();});

    function engine(e){
      const busy=e.running,text=!e.installed?'Reviews your games, judges positions and plays against you. An 82 MB download.':e.custom?'Using the engine you chose yourself.':'Version '+(e.version||'unknown')+' is ready.'+(e.latest?e.newer?' Version '+e.latest+' is out.':' That is the latest.':'');
      return row('engine',e.installed,'Stockfish',text,[...(busy?[h('p.muted',{role:'status',text:e.total?'Downloading · '+size(e.done)+' of '+size(e.total):'Asking for the latest version…'}),bar(e.done,e.total,'Engine download')]:[]),...fail(e.error)],
        !busy&&!e.custom&&(e.newer||!e.installed)&&button(e.installed?'Update to '+e.latest:'Get Stockfish',post('setup/engine'),'primary'),
        !busy&&!e.custom&&e.installed&&!e.newer&&button('Check for an update',post('setup/engine/check'),'quiet'));
    }
    function base(b){
      const held=b.attached[0],busy=b.running;
      if(held&&!busy&&!baseOpen)return row('base',true,'Master games database',held.name+' · '+n(held.games)+' games.',[],button('Search it',()=>go('masters')));
      const path=h('input',{placeholder:'/path/to/the/file.7z','aria-label':'Path to the file'});
      const ready=files.filter(f=>f.likely),others=files.filter(f=>!f.likely);
      const file=f=>h('div.next-row',[h('div',[h('strong',{text:f.name}),h('p.muted',{text:size(f.bytes)+(f.ready?'':' · still downloading')})]),...(f.ready?[button('Add this one',post('setup/base',{path:f.path}),f.likely?'primary':'quiet')]:[])]);
      const steps=baseOpen&&!busy?[h('ol.connect-steps',[
          h('li',[link('Open the download page',b.page),h('span',{text:'. Under PGN files, choose OTB Elite, ELO > 2400, and accept its licence. It is free for personal use.'})]),
          h('li',[h('span',{text:'Leave it in your Downloads folder. It appears here when it has finished:'}),
            h('div.setup-files',ready.length?ready.map(file):[h('p.muted',{role:'status',text:'Waiting for the download…'})]),
            h('details',[h('summary',{text:'It is somewhere else'}),...others.map(file),h('div.toolbar',[path,button('Use this file',()=>post('setup/base',{path:path.value})())])])])])]:[];
      return row('base',false,'Master games database','Hundreds of thousands of games between players rated over 2400, to search and learn from. A 206 MB download, and about three times that on disk or more.',
        [...(busy?[h('p.muted',{role:'status',text:b.stage+(b.total?' · '+size(b.done)+' of '+size(b.total):'…')}),bar(b.done,b.total,'Adding the database')]:[]),...fail(b.error),...steps],
        !busy&&button(baseOpen?'Close':'Show me how',()=>{baseOpen=!baseOpen;shape='';return load();},baseOpen?'quiet':''));
    }
    function draw(d){
      const a=d.account,p=d.puzzles,pos=d.positions,busyPuzzles=p.download.running,has=service=>a.accounts.some(r=>r.service===service),synced=a.accounts.some(r=>r.service==='lichess'&&r.saved);
      list.replaceChildren(
        row('you',!!(d.names.length||a.accounts.length),'Your games',a.accounts.length?a.accounts.map(r=>r.user+' on '+AccountChip.SITE[r.service]+(r.saved?'':', not syncing yet')).join('. ')+'. '+(a.accounts.some(r=>r.saved)?'New games arrive by themselves.':''):d.names.length?'Caissa knows you as '+d.names.join(', ')+'.':'Connect lichess, chess.com or both, and your games arrive by themselves.',[],
          a.linked&&a.user&&!synced&&button('Keep my lichess games up to date',act(async()=>{await api('sync',{service:'lichess',user:a.user,history:'all'});App.toast('Fetching your games in the background.');AccountChip.refresh();await load();}),'primary'),
          !a.linked&&!has('lichess')&&button('Connect lichess',()=>Mentor.tokenFirst(ctx,'lichess',()=>{AccountChip.refresh();return load();}),a.accounts.length||d.names.length?'':'primary'),
          !has('chesscom')&&button('Add chess.com',()=>AccountChip.addChesscom(ctx,load)),button('Accounts',()=>go('imports'),'quiet')),
        row('puzzles',!!p.puzzles,'Puzzles',p.puzzles?n(p.puzzles)+' puzzles, ready to solve offline.':'50,000 rated puzzles covering every theme. About 16 MB, and no account needed.',[...(busyPuzzles?[h('p.muted',{role:'status',text:n(p.download.done)+' of '+n(p.download.total)}),bar(p.download.done,p.download.total,'Puzzle download')]:[]),...fail(p.download.error)],
          !busyPuzzles&&(p.puzzles?button('Solve',()=>go('tactics'),'quiet'):button('Get puzzles',post('puzzles/download',{size:'starter'}),'primary'))),
        engine(d.engine),base(d.base),
        row('positions',!!pos.games&&!pos.missing,'Position search',!pos.games?'Starts by itself once you have games.':pos.missing?n(pos.games-pos.missing)+' of '+n(pos.games)+' games can be found by position so far.':'Every game can be found by position.',[],pos.missing&&!pos.state.running?button('Finish it',act(async()=>{await PositionSearch.read(ctx);await load();}),'primary'):button('Open',()=>go('positions'),'quiet')));
      const left=essential(d).length;
      foot.replaceChildren(button(left?'Go to Today':'You are ready. Go to Today',act(async()=>{state.prefs.setup='done';await savePrefs();return go('home');}),left?'':'primary'));
    }
    async function load(){
      clearTimeout(timer);if(closed)return;
      const d=await api('setup');if(baseOpen&&!d.base.running)files=(await api('setup/base')).files;if(closed)return;
      if(d.base.added!=null&&!d.base.running&&d.base.attached.length)baseOpen=false;
      // Redrawing under someone's hands would take the field they are typing in.
      const next=JSON.stringify([d,files,baseOpen]);if(next!==shape&&!(list.contains(document.activeElement)&&document.activeElement.tagName==='INPUT')){shape=next;draw(d);}
      const busy=d.engine.running||d.base.running||d.puzzles.download.running||d.positions.state.running;
      if(busy||baseOpen)timer=setTimeout(()=>load().catch(()=>{}),busy?700:2500);
    }
    return load();
  }
  window.Setup={page,missing,essential};
})();
