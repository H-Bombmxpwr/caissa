/* A master's games in one opening: fetch them, then study, drill or compare. */
(function () {
  'use strict';
  function mentorCard(ctx){
    const {h,api,button,field,select,modal,go,state,openExplorer,refreshMeta,analyzeFen,openGame}=ctx;
    const player=h('input',{'data-suggest':'master',autocomplete:'off',placeholder:'e.g. Carlsen',value:state.mentor?.player||''}),opening=h('input',{'data-suggest':'opening',autocomplete:'off',placeholder:'e.g. Najdorf, or leave empty for all'});
    state.mentor=null;
    const colour=select([['','Either colour'],['w','Played White'],['b','Played Black']],''),since=h('input',{type:'number',min:1475,max:2100,placeholder:'Any'}),until=h('input',{type:'number',min:1475,max:2100,placeholder:'Any'});
    const report=h('div.mentor-report',{role:'status'}),saved=h('div.mentor-saved');let timer;
    const get=button('Get games',async()=>{
      if(!player.value.trim())throw new Error('Choose a player');
      get.disabled=true;
      try{draw(await api('masters/fetch',{player:player.value,opening:opening.value,color:colour.value,since:since.value,until:until.value}));}
      catch(err){get.disabled=false;throw err;}
    },'primary');
    for(const box of [player,opening,since,until])box.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.defaultPrevented&&!get.disabled)get.click();});
    let started=false;
    function draw(job){
      clearTimeout(timer);if(!root.isConnected&&started)return;started=true;get.disabled=!!job.running;
      if(job.running){report.replaceChildren(h('p',{text:job.stage+'…'}),h('progress',{...(job.total?{max:job.total,value:job.done}:{}),'aria-label':'Fetching games'}));
        timer=setTimeout(()=>api('masters/fetch').then(draw).catch(()=>{}),350);watching=true;return;}
      if(job.error){report.replaceChildren(h('p.error-message',{text:job.error}));return;}
      if(!job.result)return;
      const r=job.result;
      report.replaceChildren(h('div.mentor-result',[h('h3',{text:r.games.toLocaleString()+(r.games===1?' game':' games')+' by '+r.title}),h('p.muted',{text:[r.opening||'Every opening',r.white+' as White, '+r.black+' as Black'].join(' · ')}),tools(r)]));
      if(watching){watching=false;refreshMeta().then(list).catch(()=>{});}
    }
    let watching=false;
    const best=r=>r.color||(r.black>r.white?'b':'w');
    const tools=r=>h('div.toolbar',[button('Opening tree',()=>openExplorer({collection:r.collection,player:r.player,color:best(r)}),'primary'),button('Add to my repertoire',()=>keep(r)),button('Compare with my games',()=>compare(r)),
      button('Browse games',()=>{state.filters={collection:String(r.collection)};state.offset=0;return go('database');},'quiet')]);
    const numbered=sans=>sans.map((s,i)=>(i%2===0?(i/2+1)+'. ':'')+s).join(' ');
    const thumb=(fen,side)=>{const holder=h('div.scout-thumb');const b=new Board(holder,{viewOnly:true,draggable:false,animationMs:0,coordinates:false,orientation:side});b.setPosition(fen);return holder;};

    async function keep(r){
      const {repertoires}=await api('repertoires');let side=best(r);
      modal('Add '+r.title+'’s lines to your repertoire',(body,close)=>{
        const colour=select([['w','As White'],['b','As Black']],side),into=select([['','A new repertoire'],...repertoires.map(x=>[String(x.id),x.name+(x.color==='w'?' · White':' · Black')])],''),name=h('input'),lines=h('div.mentor-lines');
        const nameField=field('Name',name);let picks=[];
        const named=()=>{name.value=r.title+' · '+(r.opening||(colour.value==='w'?'White':'Black'));};
        const fit=()=>{for(const o of into.options)o.hidden=!!o.value&&repertoires.find(x=>String(x.id)===o.value).color!==colour.value;into.value='';nameField.hidden=false;};
        async function load(){lines.replaceChildren(h('p.muted',{text:'Reading the games…'}));const want=colour.value,found=await api('masters/lines?'+new URLSearchParams({collection:r.collection,player:r.player,color:want}));if(want!==colour.value)return;
          picks=found.lines.map(line=>({line,box:h('input',{type:'checkbox',checked:true})}));
          lines.replaceChildren(...(picks.length?picks.map(({line,box})=>h('label.mentor-line',[box,h('span',[h('strong',{text:line.name||'Line'}),h('span.muted',{text:numbered(line.moves)}),h('small.muted',{text:line.games+' games · scored '+line.score_pct+'%'})])])):[h('p.muted',{text:'No line was repeated often enough with this colour. Try the other colour, or fetch more games.'})]));}
        colour.addEventListener('change',()=>{fit();named();load().catch(e=>App.toast(e.message));});into.addEventListener('change',()=>{nameField.hidden=!!into.value;});
        fit();named();
        body.append(h('p.muted',{text:'These are the moves they chose most, against each reply worth knowing.'}),field('Colour',colour),lines,field('Add to',into),nameField,h('div.dialog-actions',[button('Cancel',close),button('Add lines',async()=>{
          const chosen=picks.filter(p=>p.box.checked).map(p=>({moves:p.line.moves,fen:Chess.DEFAULT_FEN,due:0,interval:0,successes:0}));if(!chosen.length)throw new Error('Tick at least one line.');
          let added=chosen.length;
          if(into.value){const old=(await api('repertoires/'+into.value)).repertoire,data=JSON.parse(old.data);data.lines=data.lines||[];
            // A line already covered by a longer saved one adds nothing to drill.
            const have=data.lines.filter(l=>(l.fen||Chess.DEFAULT_FEN)===Chess.DEFAULT_FEN).map(l=>l.moves.join(' ')+' '),fresh=chosen.filter(l=>!have.some(x=>x.startsWith(l.moves.join(' ')+' ')));added=fresh.length;data.lines.push(...fresh);
            await api('repertoires/'+old.id,{name:old.name,color:old.color,data},'PUT');}
          else{if(!name.value.trim())throw new Error('Name the repertoire');await api('repertoires',{name:name.value.trim(),color:colour.value,data:{lines:chosen}});}
          close();App.toast(added?added+(added===1?' line':' lines')+' ready to drill':'You already had every one of those lines');await go('repertoire');},'primary')]));
        load().catch(e=>lines.replaceChildren(h('p.error-message',{text:e.message})));
      });
    }
    async function compare(r){
      const me=await api('me/identity');
      modal('You and '+r.title,async(body,close)=>{
        if(!me.names.length){body.append(window.Home.askWho({...ctx,go:v=>{close();return go(v);}},'Caissa compares their games with yours, so it needs to know your name.',async()=>{close();await compare(r);}));return;}
        const box=h('div',[h('p.muted',{text:'Comparing your games…'})]);body.append(box);
        try{
          const d=await api('masters/compare?'+new URLSearchParams({collection:r.collection,player:r.player}));
          box.replaceChildren(h('p',{text:d.departures.length?'Where you most often leave the moves '+r.title+' chooses. '+d.met+' of your '+d.my_games.toLocaleString()+' games shared at least two of their choices.':d.met?'You follow their moves wherever enough games allow a comparison.':'None of your '+d.my_games.toLocaleString()+' games reach this opening with the same colour yet.'}),
            ...d.departures.map(s=>h('article.mentor-departure',[h('button.scout-thumb-button',{type:'button',title:'Open on the analysis board',onclick:()=>{close();analyzeFen(Chess.DEFAULT_FEN,s.moves);}},[thumb(s.fen,s.color)]),
              h('div',[h('h4',{text:(s.name||'Opening')+' · as '+(s.color==='w'?'White':'Black')}),h('p.muted',{text:numbered(s.moves)}),
                h('p',[h('b',{text:'You: '}),s.mine.map(m=>m.san+' ('+m.games+', '+m.score_pct+'%)').join(', ')]),h('p',[h('b',{text:r.title.split(' ').at(-1)+': '}),s.theirs.map(m=>m.san+' ('+m.games+', '+m.score_pct+'%)').join(', ')]),
                h('div.toolbar',s.games.slice(0,3).map((id,i)=>button('Your game '+(i+1),()=>{close();return openGame(id,s.moves.length+1);},'quiet')))])])));
        }catch(err){box.replaceChildren(h('p.error-message',{text:err.message}));}
      }).classList.add('wide-dialog');
    }
    function list(){
      const mine=state.collections.filter(c=>/^Masters \/ [^/]+ \/ /.test(c.name)).slice(0,30);saved.hidden=!mine.length;
      saved.replaceChildren(h('h3',{text:'Fetched already'}),...mine.map(c=>{const [,title,...rest]=c.name.split(' / '),what=rest.join(' / '),surname=title.split(' ').at(-1);
        // The spelling in the games is "Surname,F", which the surname finds.
        const r={collection:c.id,title,player:surname,opening:what,color:/ as White$/.test(what)?'w':/ as Black$/.test(what)?'b':'',white:0,black:0};
        return h('details.mentor-row',[h('summary',[h('b',{text:title}),h('span',{text:what}),h('small.muted',{text:c.games+' games'})]),tools(r)]);}));
    }
    const root=h('section.card.mentor-card',[h('div.card-head',[h('h2',{text:'Get a master’s games'}),h('span.muted',{text:'Free archives from PGN Mentor'})]),h('div.card-pad',[
      h('div.mentor-form',[field('Player',player),field('Opening',opening),field('Colour',colour),field('From year',since),field('To year',until),get]),report,saved])]);
    list();api('masters/fetch').then(job=>{if(job.running||job.result)draw(job);}).catch(()=>{});
    return root;
  }

  // The steps that turn a lichess token into a connection, wherever one is worth having.
  function connectSteps(ctx,label,done){
    const {h,api,button,link}=ctx,token=h('input',{type:'password',autocomplete:'off',spellcheck:'false',placeholder:'lip_…'}),page=h('span');
    api('lichess/account').then(a=>page.replaceChildren(link('Create a token on lichess',a.token_url))).catch(()=>{});
    const connect=button(label,async()=>{if(!token.value.trim())throw new Error('Paste the token from lichess first.');
      const saved=await api('lichess/account',{token:token.value.trim()},'PUT');CaissaAccount.set(saved);await done(saved);},'primary');
    return {connect,steps:h('ol.connect-steps',[h('li',[page,h('span',{text:'. The permissions Caissa needs are already ticked; press Create and copy the token.'})]),h('li',[ctx.field('Paste the token here',token)])]),
      note:h('p.muted',{text:'The token stays in your library on this computer and is only ever sent to lichess.'})};
  }

  // Offers the token before a lichess download, while it can still make that download faster.
  // Without `run` it only connects.
  async function tokenFirst(ctx,service,run){
    if(service!=='lichess')return run();
    const account=await CaissaAccount.get().catch(()=>null);
    if(account?.connected)return run?run():undefined;
    const {h,button,modal}=ctx;
    modal('Connect lichess first?',(body,close)=>{
      const {connect,steps,note}=connectSteps(ctx,run?'Connect and import':'Connect',async()=>{close();App.toast('lichess connected');if(run)await run();});
      body.append(h('p',{text:'lichess sends your own games at up to 60 a second when you are connected, and 25 when you are not. For another player’s games it is 30. Connecting also brings in your private studies.'}),steps,note,
        h('div.dialog-actions',[button('Cancel',close),...(run?[button('Import without connecting',async()=>{close();await run();})]:[]),connect]));
    });
  }

  /* Every lichess study on the connected account, private ones included. */
  function studyCard(ctx){
    const {h,api,button,link,go,state,refreshMeta,savePrefs}=ctx;
    const body=h('div.card-pad'),root=h('section.card.study-sync',[h('div.card-head',[h('h2',{text:'My lichess studies'})]),body]);let timer,was=false;
    const searchable=window.PositionSearch.mention(ctx,'studies','New studies');
    async function start(){draw(await api('lichess/studies/sync',{}));JobProgress.watch('studies');}
    function draw(s){
      clearTimeout(timer);
      if(!s.connected){connect();return;}
      if(s.running){was=true;timer=setTimeout(()=>{if(root.isConnected)api('lichess/studies/sync').then(draw).catch(()=>{});},700);}
      else if(was){was=false;refreshMeta().then(()=>window.dispatchEvent(new Event('caissa-library-changed'))).catch(()=>{});}
      const r=s.result,automatic=h('input',{type:'checkbox',checked:s.automatic,onchange:()=>api('lichess/studies/sync',{automatic:automatic.checked},'PUT').then(draw).catch(e=>App.toast(e.message))});
      const words=r&&[r.studies?r.studies+(r.studies===1?' study':' studies')+' brought up to date':'Everything was already up to date',r.added&&r.added+(r.added===1?' chapter added':' chapters added'),r.updated&&r.updated+' updated',r.kept&&r.kept+' left alone because you edited them here'].filter(Boolean).join(' · ');
      body.replaceChildren(h('p',{text:s.studies.length?s.studies.length+' of your studies are in Caissa. Each is its own collection.':'Bring in every study on your account, private and unlisted ones included. Each becomes its own collection, ready to study offline.'}),
        ...(s.running?[h('p',{role:'status',text:s.waiting?'Waiting for your other import to finish. '+s.total+(s.total===1?' study is':' studies are')+' next, and will start by themselves.':(s.label||'Working')+(s.total?' · '+s.done+' of '+s.total:'')+'…'}),h('progress',{...(s.total&&!s.waiting?{max:s.total,value:s.done}:{}),'aria-label':'Importing studies'})]
          :[h('div.toolbar',[button(s.studies.length?'Check for changes':'Import all my studies',start,'primary'),button('Choose studies…',ctx.lichessStudies,'quiet')])]),
        ...(!s.running&&words?[h('p.muted',{role:'status',text:words})]:[]),...(!s.running&&s.error?[h('p.error-message',{text:s.error})]:[]),
        ...(!s.running&&r?.failed?.length?[h('p.error-message',{text:'Could not read: '+r.failed.map(f=>f.name+' ('+f.error+')').join(', ')})]:[]),
        h('label.toolbar',[automatic,'Keep them in step with lichess, checking every hour']),
        searchable,
        ...(s.studies.length?[h('details',{open:s.studies.length<=8},[h('summary',{text:'Studies in Caissa'}),h('div.study-sync-list',s.studies.map(x=>h('button.linkish',{type:'button',title:'Show its chapters',onclick:async()=>{await refreshMeta();state.filters={kind:'studies',collection:String(x.collection_id)};state.offset=0;await go('database');}},[h('span',{text:x.name}),h('small.muted',{text:x.chapters+(x.chapters===1?' chapter':' chapters')})])))])]:[]));
    }
    function connect(){
      const {connect,steps,note}=connectSteps(ctx,'Connect and import',async saved=>{
        if(saved.can_read_studies===false)throw new Error('This token cannot read studies. Create one that includes study:read.');await start();});
      body.replaceChildren(h('p',{text:'Connect your lichess account to bring in all of your studies at once, private and unlisted ones included.'}),
        steps,h('div.toolbar',[connect]),note);
    }
    const load=()=>api('lichess/studies/sync').then(draw).catch(err=>body.replaceChildren(h('p.error-message',{text:err.message})));
    load();
    // Connecting anywhere else on the page counts here too.
    let linked=null;CaissaAccount.watch(root,a=>{const now=!!a.connected;if(linked!==null&&now!==linked)load();linked=now;});
    return root;
  }
  window.Mentor={mentorCard,studyCard,tokenFirst};
})();
