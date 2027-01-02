/* What the reader already knows and is never asked to train again: one rating to set the
   floor, and every single thing adjustable by hand. */
(function(){
  'use strict';
  const theme=t=>{const s=t.replace(/([A-Z0-9])/g,' $1').toLowerCase().trim();return s[0].toUpperCase()+s.slice(1);};
  const ending=id=>window.ENDGAME_PRACTICE.find(e=>e[0]===id)?.[2];
  const plural=(v,word)=>v+' '+word+(v===1?'':'s');
  const change=(ctx,kind,id,known)=>ctx.api('me/known',{kind,id,known},'PUT');

  function levels(ctx,data,after){
    const pick=ctx.select([['0','Leave out only the basics'],...data.levels.map(l=>[String(l),'What a '+l+' player knows'])],String(data.level),ctx.act(async()=>after(await ctx.api('me/known',{level:Number(pick.value)},'PUT'))));
    pick.setAttribute('aria-label','Leave out');return pick;
  }
  // Offered once, where it matters, and only when there is a rating to go by.
  function offer(ctx,data,after){
    if(data.level||!data.suggested||ctx.state.prefs.knownAsked)return null;
    const done=async()=>{ctx.state.prefs.knownAsked=true;await ctx.savePrefs();};
    const box=ctx.h('div.explorer-index.known-offer',[ctx.h('p',{text:'Your rating suggests about '+data.suggested+'. Leave out the endings players at that level already know?'}),ctx.h('div.toolbar',[
      ctx.button('Leave them out',async()=>{await done();await after(await ctx.api('me/known',{level:data.suggested},'PUT'));},'primary'),ctx.button('Keep everything',async()=>{await done();box.remove();},'quiet')])]);
    return box;
  }

  async function card(ctx,after){
    const {h,api,button,act,select}=ctx,[first,concepts,puzzles]=await Promise.all([api('me/known'),api('concepts').catch(()=>({packs:[]})),api('puzzles').catch(()=>({themes:[]}))]);
    const body=h('div.card-pad'),open=new Set(),names=new Map();
    for(const p of concepts.packs)for(const c of p.concepts){names.set(c.id,c.title);for(const i of c.items)names.set(i.id,i.title);}
    let data=first;
    const again=async next=>{data=next;draw();await after?.();};
    const chips=(kind,list,label)=>list.length?h('div.toolbar.known-chips',list.map(id=>h('button.filter-chip',{type:'button',title:'Bring it back',onclick:act(async()=>again(await change(ctx,kind,id,false)))},[h('b',{text:label(id)}),h('span',{text:' ×'})]))):h('p.muted',{text:'Nothing left out.'});
    function section(id,title,note,...kids){const box=h('details',{open:open.has(id)},[h('summary',[h('b',{text:title}),h('span.muted',{text:' · '+note})]),...kids]);box.addEventListener('toggle',()=>box.open?open.add(id):open.delete(id));return box;}
    function draw(){
      const groups=[...new Set(window.ENDGAME_PRACTICE.map(e=>e[1]))],known=new Set(data.endgames),mine=data.concepts.filter(id=>names.has(id));
      const add=select([['','Leave out a theme…'],...puzzles.themes.map(t=>t.theme).filter(t=>!data.themes.includes(t)).sort().map(t=>[t,theme(t)])],'',act(async()=>{if(add.value)await again(await change(ctx,'themes',add.value,true));}));add.setAttribute('aria-label','Leave out a theme');
      body.replaceChildren(h('p',{text:'Whatever is here stays out of your sessions and counts as done on your path.'}),h('div.toolbar',[levels(ctx,data,again)]),
        section('endgames','Endgames',known.size+' of '+window.ENDGAME_PRACTICE.length+' left out',...groups.map(g=>h('div.known-group',[h('h3',{text:g}),...window.ENDGAME_PRACTICE.filter(e=>e[1]===g).map(([id,,title])=>{
          const tick=h('input',{type:'checkbox',checked:known.has(id),onchange:act(async()=>again(await change(ctx,'endgames',id,tick.checked)))});return h('label.toolbar',[tick,title]);})]))),
        section('themes','Puzzle themes',plural(data.themes.length,'theme')+' left out',chips('themes',data.themes,theme),...(puzzles.themes.length?[h('div.toolbar',[add])]:[])),
        section('concepts','Concepts',plural(mine.length,'item')+' left out',chips('concepts',mine,id=>names.get(id))));
    }
    draw();return h('section.card.known-card',[h('div.card-head',[h('h2',{text:'What you already know'})]),body]);
  }
  window.Known={card,offer,change,ending};
})();
