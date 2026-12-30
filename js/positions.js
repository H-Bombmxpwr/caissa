/* Position search: one figure, one button, and one switch for doing it by itself. */
(function(){
  'use strict';
  const n=x=>Number(x).toLocaleString(),games=x=>n(x)+(x===1?' game':' games');
  const changed=()=>window.dispatchEvent(new Event('caissa-positions-changed'));

  // Everything here redraws itself while games are being read, and stops when it leaves the page.
  function follow(ctx,root,draw){
    let timer,seen=false,ticket=0;
    async function look(){
      clearTimeout(timer);if(root.isConnected)seen=true;else if(seen)return stop();
      const mine=++ticket;let d=null;try{d=await ctx.api('positions');}catch(err){/* The next look will do. */}
      if(mine!==ticket)return;
      if(d){draw(d);if(d.state.running){JobProgress.watch('index');timer=setTimeout(look,900);}}
    }
    const events=['caissa-positions-changed','caissa-task-complete','caissa-library-changed'];
    function stop(){events.forEach(e=>window.removeEventListener(e,look));clearTimeout(timer);}
    events.forEach(e=>window.addEventListener(e,look));look();
  }
  async function read(ctx,collection){await ctx.api('positions',collection?{collection}:{});JobProgress.watch('index');changed();}
  // A bar for what is ready, counting the games being read this minute.
  function reading(d){const s=d.state;return s.running?(s.total?'Reading '+(s.collection||'games')+': '+n(s.done)+' of '+n(s.total):'Counting what is left…'):'';}

  function page(content,ctx){
    const {h,button,heading,act,api,go}=ctx,main=h('div.card-pad'),list=h('div.position-list'),each=h('section.card',{hidden:true},[h('details',[h('summary.card-pad',{text:'One collection at a time'}),list])]);
    const toggle=(key,label)=>{const box=h('input',{type:'checkbox',onchange:act(async()=>{await api('positions',{[key]:box.checked},'PUT');JobProgress.watch('index');changed();})});return {key,box,row:h('label.toolbar',[box,label])};};
    const own=toggle('games','Games'),studies=toggle('studies','Studies');
    const auto=h('section.card.position-auto',[h('div.card-head',[h('h2',{text:'Do it by itself'})]),h('div.card-pad',[h('p.muted',{text:'Reads whatever you import or edit, a moment after it arrives.'}),own.row,studies.row,h('p.muted',{hidden:true})])]);
    const card=h('section.card.position-card',[h('div.card-head',[h('h2',{text:'Your games'}),h('span.muted',{text:'also called indexing'})]),main]);
    content.append(heading('Find any position','Position search','Set up a position and see every game that reached it.'),
      h('div.two-up',[card,h('div.section-stack',[auto,h('section.card',[h('div.card-head',[h('h2',{text:'What it gives you'})]),h('div.card-pad.position-uses',[
        ['Your opening tree','What you play in each position, and how it scores.','openingbook','Open the explorer'],
        ['Games with this position','On the analysis board, choose Games with this position.','analysis','Open the board'],
        ['Repertoire gaps','Replies you keep meeting and have no line for.','repertoire','Open repertoire']].map(([title,text,view,label])=>h('div.next-row',[h('div',[h('b',{text:title}),h('p.muted',{text})]),button(label,()=>go(view))])))])])]),each);
    follow(ctx,card,d=>{
      const left=d.missing,ready=d.games-left-d.unreadable,busy=d.state.running;
      for(const t of [own,studies])t.box.checked=d.automatic[t.key];
      const large=d.collections.filter(c=>c.missing>d.limit),note=auto.querySelector('.card-pad').lastChild;note.hidden=!large.length;note.textContent=large.length?'Collections with more than '+n(d.limit)+' games to read wait for you to start them: '+large.map(c=>c.name).join(', ')+'.':'';
      main.replaceChildren(...(d.games?[
        h('p.position-count',[h('strong',{text:n(ready)}),' of '+games(d.games)+' can be found by position']),
        h('progress',{max:d.games,value:ready,'aria-label':'Games that can be found by position'}),
        h('p',{role:'status',text:busy?reading(d)+'. You can carry on working.':left?'Caissa has to read each game once before it can find a position in it. Nothing in your games changes.':'Everything is ready.'}),
        ...(left&&!busy?[h('div.toolbar',[button('Make all my games searchable',()=>read(ctx),'primary')])]:[]),
        ...(d.unreadable?[h('p.muted',{text:games(d.unreadable)+' could not be read, usually because of an illegal move in the file.'})]:[])]
        :[h('p',{text:'There are no games in your library yet.'}),h('div.toolbar',[button('Import games',()=>go('imports'),'primary')])]));
      each.hidden=d.collections.length<2;
      if(!list.contains(document.activeElement))list.replaceChildren(...d.collections.map(c=>h('div.position-row',[h('b',{text:c.name}),h('span.muted',{text:c.missing?n(c.ready)+' of '+n(c.games):'✓ '+games(c.games)}),
        c.missing&&!busy?button('Make searchable',()=>read(ctx,c.id),'quiet'):h('span')])));
    });
  }

  // The same thing in one line, for the pages that need it. Silent once everything is ready.
  function strip(ctx,why,options={}){
    const {h,button,go,state,savePrefs}=ctx,root=h('div.explorer-index.position-strip',{hidden:true});
    follow(ctx,root,d=>{
      const busy=d.state.running;root.hidden=!(busy||d.missing)||!!options.later&&!busy&&!!state.prefs.positionsLater;
      if(root.hidden||root.contains(document.activeElement)&&!busy)return;
      root.replaceChildren(h('p',{role:'status',text:busy?reading(d):games(d.missing)+' can’t be found by position yet. '+why}),h('div.toolbar',[
        ...(busy?[]:[button('Make searchable',()=>read(ctx),'primary')]),button('What is this?',()=>go('positions'),'quiet'),
        ...(options.later&&!busy?[button('Not now',async()=>{state.prefs.positionsLater=true;root.hidden=true;await savePrefs();},'quiet')]:[])]));
    });
    return root;
  }
  // Says where the switch is, on the cards whose games it covers.
  function mention(ctx,key,what){
    const {h,go}=ctx,text=h('span'),root=h('p.muted.position-mention',{hidden:true},[text,' ',h('button.linkish',{type:'button',text:'Change',onclick:()=>go('positions')})]);
    follow(ctx,root,d=>{root.hidden=false;text.textContent=d.automatic[key]?what+' can be found by position as soon as they arrive.':what+' are not made searchable by position by themselves.';});
    return root;
  }
  window.PositionSearch={page,strip,mention,read};
})();
