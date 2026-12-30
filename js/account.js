/* The linked account in the top corner: whose games these are, and how current they are. */
(function(){
  'use strict';
  let refresh=()=>{};
  const ago=t=>{const m=Math.max(0,Math.round((Date.now()/1000-t)/60));return m<2?'just now':m<90?m+' min ago':m<2880?Math.round(m/60)+' hours ago':Math.round(m/1440)+' days ago';};

  // [state, short words]. The state colours the dot; the words never rely on it.
  function games(d){
    const a=d.saved;
    if(!a)return ['off',d.linked?'Games not syncing':'Not connected'];
    if(d.syncing===a.id){const p=d.progress||{};return ['busy',p.total&&p.done<=p.total?'Syncing · '+Math.floor(p.done/p.total*100)+'%':p.done?'Syncing · '+p.done.toLocaleString()+' games':'Syncing…'];}
    if(d.waiting===a.id)return ['busy','Waiting to sync'];
    if(a.last_error)return ['error','Sync failed'];
    if(!a.last_synced)return ['off','Not synced yet'];
    const fresh=Date.now()/1000-a.last_synced<Math.max(3600,d.minutes*120);
    return fresh?['good',d.automatic?'Up to date':'Synced '+ago(a.last_synced)]:['off','Synced '+ago(a.last_synced)];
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
      const [kind,text]=games(data);
      return data.studies.running&&kind!=='busy'?['busy',data.studies.waiting?'Studies waiting':'Syncing studies'+(data.studies.total?' · '+data.studies.done+' of '+data.studies.total:'')]:[kind,text];
    }
    function menu(){
      const a=data.saved,busy=data.syncing||data.waiting;
      const connect=()=>window.Mentor.tokenFirst(ctx,'lichess',null);
      pop.replaceChildren(h('div.account-facts',[h('b',{text:data.user||'No account linked'}),
          row('Games',games(data)[1]+(a?.last_synced&&!busy&&!a.last_error?' · checked '+ago(a.last_synced):'')),
          ...(a?.last_error&&!busy?[h('p.error-message',{text:a.last_error})]:[]),
          ...(data.linked?[row('Studies',studies(data.studies))]:[]),
          ...(a&&!data.automatic?[h('p.muted',{text:'Automatic syncing is switched off.'})]:[]),
          ...(rejected&&data.linked?[h('p.error-message',{text:'lichess no longer accepts the saved token. Connect again to keep private studies arriving.'})]:[])]),
        h('hr.menu-rule'),
        ...(a&&!busy?[item('Sync now',async()=>{await api('sync/now',{id:a.id});if(data.linked&&data.studies.held&&!data.studies.running)await api('lichess/studies/sync',{});})]:[]),
        ...(!a&&data.linked&&data.user?[item('Keep my games up to date',async()=>{await api('sync',{service:'lichess',user:data.user,history:'all'});App.toast('Fetching your games in the background. Ones you already have are skipped.');})]:[]),
        ...(!data.linked?[item('Connect lichess',connect)]:rejected?[item('Reconnect lichess',()=>go('settings'))]:[]),
        item('Import & sync',()=>go('imports')),
        ...(data.linked&&data.user?[h('a.menu-item',{href:'https://lichess.org/@/'+encodeURIComponent(data.user),target:'_blank',rel:'noopener noreferrer',text:'Open my lichess profile'})]:[]));
    }
    function draw(){
      const [kind,text]=now();chip.hidden=false;chip.dataset.state=kind;
      name.textContent=data.user||'lichess';words.textContent=data.user?text:'Connect';
      chip.setAttribute('aria-label',(data.user||'lichess')+': '+(data.user?text:'not connected')+'. Account menu');chip.title=(data.user||'lichess')+' · '+text;
      // Redrawing an open menu would take the focus from whoever is in it.
      const next=JSON.stringify([data.user,data.linked,rejected,kind,text,studies(data.studies)]);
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
  window.AccountChip={mount,refresh:()=>refresh()};
})();
