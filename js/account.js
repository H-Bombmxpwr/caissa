/* The linked account in the top corner: whose games these are, and how current they are. */
(function(){
  'use strict';
  let refresh=()=>{};
  const ago=t=>{const m=Math.max(0,Math.round((Date.now()/1000-t)/60));return m<2?'just now':m<90?m+' min ago':m<2880?Math.round(m/60)+' hours ago':Math.round(m/1440)+' days ago';};

  // [state, short words]. The state colours the dot; the words never rely on it.
  const SITE={lichess:'lichess',chesscom:'chess.com'};
  const PROFILE={lichess:'https://lichess.org/@/',chesscom:'https://www.chess.com/member/'};
  function games(d,a){
    if(!a)return ['off',d.linked?'Games not syncing':'Not connected'];
    if(d.syncing===a.id){const p=d.progress||{};return ['busy',p.total&&p.done<=p.total?'Syncing · '+Math.floor(p.done/p.total*100)+'%':p.done?'Syncing · '+p.done.toLocaleString()+' games':'Syncing…'];}
    if(d.waiting===a.id)return ['busy','Waiting to sync'];
    if(a.last_error)return ['error','Sync failed'];
    if(!a.last_synced)return ['off','Not synced yet'];
    const fresh=Date.now()/1000-a.last_synced<Math.max(3600,d.minutes*120);
    return fresh?['good',d.automatic?'Up to date':'Synced '+ago(a.last_synced)]:['off','Synced '+ago(a.last_synced)];
  }
  // With several accounts the top corner speaks for whichever needs attention most.
  function overall(d){
    if(!d.accounts.length)return games(d,null);
    const all=d.accounts.map(r=>[games(d,r.saved),r]),rank=['busy','error','off','good'],[[kind,text],row]=all.sort((a,b)=>rank.indexOf(a[0][0])-rank.indexOf(b[0][0]))[0];
    return [kind,all.length>1&&kind!=='good'?SITE[row.service]+': '+text[0].toLowerCase()+text.slice(1):text];
  }
  // chess.com needs no token: its games are public, so a username is enough.
  function addChesscom(ctx,after){
    const {h,api,button,field,select,modal}=ctx;
    modal('Add your chess.com account',(body,close)=>{
      const name=h('input',{placeholder:'Your chess.com username',autocomplete:'off',spellcheck:'false'}),history=select([['all','Every game'],['year','The last year'],['month','The last month'],['new','Only new games from now on']],'all');
      const save=button('Add and sync',async()=>{if(!name.value.trim())throw new Error('Enter your username.');
        await api('sync',{service:'chesscom',user:name.value.trim(),history:history.value,check:true});close();App.toast('Fetching your chess.com games in the background.');await refresh();await after?.();},'primary');
      name.addEventListener('keydown',e=>{if(e.key==='Enter')save.click();});
      body.append(h('p.muted',{text:'Games on chess.com are public, so there is nothing to sign in to. New ones arrive by themselves from then on.'}),field('Username',name),field('Bring in',history),h('div.dialog-actions',[button('Cancel',close),save]));name.focus();
    });
  }
  function studies(s){
    if(s.waiting&&s.running)return 'Waiting for another import';
    if(s.running)return s.total?'Importing '+s.done+' of '+s.total:'Checking…';
    if(s.error)return 'Last check failed: '+s.error;
    return s.held?s.held+' in Caissa'+(s.last_synced?', checked '+ago(s.last_synced):''):'None imported yet';
  }

  function mount(ctx){
    const {h,api,act,go,state}=ctx;let data=null,rejected=false,timer,asking=false,shape='';
    const dot=h('i.account-dot',{'aria-hidden':'true'}),name=h('b'),words=h('small'),pop=h('div.menu-pop.account-pop',{id:'account-pop',popover:'auto',role:'dialog','aria-label':'Your account'});
    const chip=h('button.account-chip',{type:'button',popovertarget:'account-pop',hidden:true},[dot,h('span',[name,words])]);
    const item=(text,run)=>h('button.menu-item',{type:'button',text,onclick:act(async()=>{pop.hidePopover();await run();await refresh();})});
    const row=(label,text)=>h('p',[h('span.muted',{text:label}),h('span',{text})]);
    function now(){
      if(rejected&&data.linked)return ['error','Reconnect lichess'];
      const [kind,text]=overall(data);
      return data.studies.running&&kind!=='busy'?['busy',data.studies.waiting?'Studies waiting':'Syncing studies'+(data.studies.total?' · '+data.studies.done+' of '+data.studies.total:'')]:[kind,text];
    }
    function menu(){
      const connect=()=>window.Mentor.tokenFirst(ctx,'lichess',null),has=service=>data.accounts.some(r=>r.service===service),any=data.accounts.some(r=>r.saved);
      const one=r=>{const a=r.saved,busy=a&&(data.syncing===a.id||data.waiting===a.id),mine=r.service==='lichess'&&data.linked&&r.user===data.user;
        return [h('div.account-facts',{'data-service':r.service},[h('b',{text:r.user}),h('span.muted',{text:' · '+SITE[r.service]}),
            row('Games',games(data,a)[1]+(a?.last_synced&&!busy&&!a.last_error?' · checked '+ago(a.last_synced):'')),
            ...(a?.last_error&&!busy?[h('p.error-message',{text:a.last_error})]:[]),...(mine?[row('Studies',studies(data.studies))]:[])]),
          ...(a&&!busy?[item('Sync now',async()=>{await api('sync/now',{id:a.id});if(mine&&data.studies.held&&!data.studies.running)await api('lichess/studies/sync',{});})]:[]),
          ...(!a&&mine?[item('Keep my games up to date',async()=>{await api('sync',{service:'lichess',user:data.user,history:'all'});App.toast('Fetching your games in the background. Ones you already have are skipped.');})]:[]),
          h('a.menu-item',{href:PROFILE[r.service]+encodeURIComponent(r.user),target:'_blank',rel:'noopener noreferrer',text:'Open my '+SITE[r.service]+' profile'}),h('hr.menu-rule')];};
      pop.replaceChildren(...(data.accounts.length?data.accounts.flatMap(one):[h('div.account-facts',[h('b',{text:'No account linked'})]),h('hr.menu-rule')]),
        ...(any&&!data.automatic?[h('p.muted.account-note',{text:'Automatic syncing is switched off.'})]:[]),
        ...(rejected&&data.linked?[h('p.error-message.account-note',{text:'lichess no longer accepts the saved token. Connect again to keep private studies arriving.'}),item('Reconnect lichess',()=>go('settings'))]:[]),
        ...(!data.linked?[item('Connect lichess',connect)]:[]),...(!has('chesscom')?[item('Add chess.com',()=>addChesscom(ctx))]:[]),item('Add games',()=>go('imports')));
    }
    function draw(){
      const [kind,text]=now();chip.hidden=false;chip.dataset.state=kind;
      const who=data.user||'Accounts',known=!!data.accounts.length;name.textContent=who;words.textContent=known?text:'Connect';
      chip.setAttribute('aria-label',who+': '+(known?text:'not connected')+'. Account menu');chip.title=who+' · '+text;
      // Redrawing an open menu would take the focus from whoever is in it.
      const next=JSON.stringify([data.accounts.map(r=>[r.user,games(data,r.saved)]),data.linked,rejected,kind,text,studies(data.studies)]);
      if(next!==shape&&!pop.contains(document.activeElement)){shape=next;menu();}
    }
    refresh=async()=>{
      if(asking)return;asking=true;clearTimeout(timer);
      try{if(!document.hidden||!data){data=await api('me/account');draw();
        if(data.syncing)JobProgress.watch('import');if(data.studies.running)JobProgress.watch('studies');if(data.indexing)JobProgress.watch('index');}}
      catch(err){/* The next look will do. */}
      finally{asking=false;timer=setTimeout(refresh,data&&(data.syncing||data.waiting||data.studies.running)?1500:20000);}
    };
    pop.addEventListener('beforetoggle',e=>{chip.setAttribute('aria-expanded',String(e.newState==='open'));if(e.newState==='open'&&data)menu();});
    pop.addEventListener('toggle',e=>{if(e.newState!=='open')return;const at=chip.getBoundingClientRect(),box=pop.getBoundingClientRect();
      pop.style.left=Math.max(8,Math.min(at.right-box.width,innerWidth-box.width-8))+'px';pop.style.top=at.bottom+6+'px';});
    CaissaAccount.watch(chip,a=>{rejected=!!a.rejected;refresh();});
    window.addEventListener('caissa-task-complete',()=>refresh());
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
    refresh();
    return [chip,pop];
  }
  window.AccountChip={mount,refresh:()=>refresh(),addChesscom,SITE};
})();
