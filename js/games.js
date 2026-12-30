/* The game list. Every game a search finds is one continuous scroll, and only the rows on
   screen exist: a page is fetched when it comes into view, so a list of half a million
   games costs the same as a list of fifty. */
(function () {
  'use strict';
  const ROW=34, PAGE=100, OVERSCAN=12;
  // Browsers stop laying out elements somewhere past thirty million pixels, and nobody
  // scrolls four hundred thousand rows. Beyond this the note asks for a filter instead.
  const MAX_ROWS=400000;
  const SPEEDS=[['','Any time control'],['ultrabullet,bullet','Bullet'],['blitz','Blitz'],['rapid','Rapid'],['classical','Classical'],['correspondence','Correspondence']];
  const RESULTS=[['','Any result'],['1-0','White won'],['0-1','Black won'],['1/2-1/2','Draw']];
  const SORT_BY={white:'white',black:'black',result:'result',moves:'length',opening:'opening',event:'event',
    date:'date',round:'round',annotator:'annotator',added:'added',white_elo:'elo'};
  const NEWEST_FIRST=['date','added','length','elo','event_date'];
  const LABELS={player:'Player',white:'White',black:'Black',eco:'ECO from',eco_to:'ECO to',opening:'Opening',min_elo:'Rating ≥',
    max_elo:'Rating ≤',outcome:'Outcome',event:'Event',year:'Year',tag:'Tag',min_length:'Plies ≥',max_length:'Plies ≤',
    added_from:'Added from',added_to:'Added to',position:'Position',material:'Material',date_from:'Played from',date_to:'Played to',
    annotated:'Annotated',site:'Site',round:'Round',annotator:'Annotator',termination:'Termination',source:'Source',category:'Category',
    team:'Team',title:'Title',fide_id:'FIDE ID',event_type:'Event type',source_title:'Publication',variation:'Variation'};
  // The last list shown, so coming back to the database is instant while it is re-read.
  let remembered=null;

  async function mount(content,ctx){
    const {h,api,button,select,field,act,state,modal,actions,heading,openGame,go,savePrefs,empty,kindLabel,KINDS}=ctx;
    const f=state.filters;
    const summary=h('p.library-summary');
    content.append(heading('Your chess, collected','Game database',summary,actions(
      button('＋ Import games',()=>go('imports'),'primary'),
      [button('New study',()=>ctx.newStudy())],
      [['Find duplicates',duplicatesDialog],['Name openings',async()=>{const r=await api('openings/classify',{});App.toast(r.checked?r.named+' of '+r.checked+' unnamed games identified':'Every game already names its opening',5000);if(r.named)await reload();}],
       ['Index positions',()=>indexDialog()],null,
       ['Delete matching games',()=>ctx.deleteMatching(async()=>{await refreshStats();await reload();}),'danger']])));
    let stats={games:0};
    async function refreshStats(){const [fresh,reps]=await Promise.all([api('stats'),api('repertoires')]);stats=fresh;
      const part=(n,one,many)=>[h('strong',{text:Number(n).toLocaleString()}),' '+(n===1?one:many)];
      const parts=[part(fresh.games,'game','games'),part(state.collections.length,'collection','collections'),
        part(reps.repertoires.length,'repertoire','repertoires'),part(state.folders.length,'study folder','study folders')];
      summary.replaceChildren(...parts.flatMap((p,i)=>i?[h('span.sep',{text:' · ','aria-hidden':'true'}),...p]:p));}

    /* ---------- filters ---------- */
    const change=(key,value)=>{if(value)state.filters[key]=value;else delete state.filters[key];return reload();};
    const q=h('input',{placeholder:'Search players, openings, events…',value:f.q||'',type:'search','aria-label':'Search games'});
    const searchNote=h('p.muted.search-note',{hidden:true,
      text:'Names and tournaments match from the start; opening names match anywhere. Use Filters to search inside a name.'});
    let timer;q.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(act(()=>change('q',q.value.trim())),200);});
    const kind=select([...KINDS,['','Everything in the library']],f.kind??'games',act(()=>{
      state.filters.kind=kind.value;
      const chosen=state.collections.find(c=>String(c.id)===state.filters.collection);
      if(chosen&&kind.value&&(chosen.kind||'games')!==kind.value)delete state.filters.collection;
      cols.replaceChildren(...collectionOptions());cols.value=state.filters.collection||'';return reload();}));
    kind.setAttribute('aria-label','What to list');
    const collectionOptions=()=>[h('option',{value:'',text:'All collections'}),
      ...state.collections.filter(c=>!kind.value||(c.kind||'games')===kind.value).map(c=>h('option',{value:String(c.id),text:c.name+(kind.value?'':' · '+kindLabel(c.kind||'games'))}))];
    const cols=select([['','All collections']],'',act(()=>change('collection',cols.value)));
    cols.setAttribute('aria-label','Collection');cols.replaceChildren(...collectionOptions());cols.value=f.collection||'';
    const speed=select(SPEEDS,f.speed||'',act(()=>change('speed',speed.value)));speed.setAttribute('aria-label','Time control');
    const result=select(RESULTS,f.result||'',act(()=>change('result',result.value)));result.setAttribute('aria-label','Result');
    const SORTS=[['added','Recently added'],['date','Newest played'],['date_asc','Oldest played'],['event_date','Tournament date'],
      ['event','Tournament name'],['round','Tournament and round'],['elo','Highest rated'],['white','White player'],['black','Black player'],
      ['eco','ECO code'],['opening','Opening name'],['result','Result'],['annotator','Annotator'],['length','Longest games']];
    const sort=select(SORTS,'',act(()=>{state.filters.sort=sort.value;drawHead();return reload();}));sort.setAttribute('aria-label','Sort by');
    const chips=h('div.filter-chips',{hidden:true});
    function drawChips(){
      const shownElsewhere=['q','kind','collection','speed','result','sort'];
      const active=Object.entries(state.filters).filter(([k,v])=>v!==''&&v!=null&&!shownElsewhere.includes(k));
      chips.replaceChildren(...active.map(([k,v])=>h('button.filter-chip',{type:'button',title:'Remove this filter: '+v,onclick:act(()=>change(k,''))},
        [h('span',{text:(LABELS[k]||k)+' '}),h('b',{text:k==='position'?'on the board':k==='annotated'?(v==='1'?'yes':'no'):v}),h('i',{text:'×','aria-hidden':'true'})])));
      const any=active.length||['q','collection','speed','result'].some(k=>state.filters[k]);
      if(any)chips.append(button('Clear filters',()=>{state.filters=state.filters.sort?{sort:state.filters.sort}:{};return go('database');},'quiet'));
      chips.hidden=!any;
    }

    /* ---------- columns ---------- */
    const columns=[ // id, title, on by default, value, width weight
      ['white','White',true,g=>player(g,'white'),20],['white_elo','Elo W',false,g=>g.white_elo||'—',7],
      ['black','Black',true,g=>player(g,'black'),20],['black_elo','Elo B',false,g=>g.black_elo||'—',7],
      ['result','Result',true,g=>g.result==='1/2-1/2'?'½–½':g.result,7],['moves','Moves',true,g=>Math.ceil(g.ply_count/2),6.5],
      ['opening','ECO / Opening',true,g=>{const o=ctx.openingLabel(g);return [o.eco,o.name,g.variation].filter(Boolean).join(' · ');},22],
      ['event','Tournament',true,g=>[g.event,g.white_team&&g.black_team?g.white_team+' v '+g.black_team:''].filter(Boolean).join(' · ')||'—',16],
      ['date','Date',true,g=>g.date||'Unknown',11],['round','Round',false,g=>g.round||'—',7],
      ['annotator','Annotator',false,g=>g.annotator||'—',12],['notes','Notes',false,g=>g.has_annotations?'Annotated':'',9],
      ['collections','Collections',true,g=>ctx.collectionCell(g),12],['added','Added',false,g=>new Date(g.added_at*1000).toLocaleDateString(),10],
      ['id','Game no.',false,g=>g.id,8]];
    let visible=[];
    const readColumns=()=>{const chosen=state.prefs.gameColumns;visible=columns.filter(c=>Array.isArray(chosen)?chosen.includes(c[0]):c[2]);};
    readColumns();
    function player(g,side){const name=[g[side+'_title'],g[side]].filter(Boolean).join(' '),elo=g[side+'_elo'];
      const inline=elo&&!visible.some(c=>c[0]===side+'_elo');
      return h('td.col-'+side,{title:name+(elo?' ('+elo+')':'')},[h('div.clip',[name,...(inline?[h('span.elo',{text:' '+elo})]:[])])]);}
    const sizes=h('colgroup'),head=h('tr'),all=h('input',{type:'checkbox','aria-label':'Select every matching game',onchange:()=>{all.checked?selectAll():clearSelection();}});
    // Sorting reads "event,-date": the first key leads and each one after settles its ties.
    const sortKeys=()=>(state.filters.sort||'date').split(',').filter(Boolean);
    function drawHead(){
      const total=visible.reduce((n,c)=>n+c[4],0),keys=sortKeys();
      sizes.replaceChildren(h('col',{style:{width:'34px'}}),...visible.map(c=>h('col',{style:{width:(c[4]/total*100)+'%'}})));
      sort.value=keys[0].replace(/^-/,'');
      head.replaceChildren(h('th.col-pick',[all]),...visible.map(c=>{const by=SORT_BY[c[0]];if(!by)return h('th',{text:c[1]});
        const at=keys.findIndex(k=>k.replace(/^-/,'')===by),now=keys[at]||'',down=NEWEST_FIRST.includes(by)!==now.startsWith('-');
        return h('th',{'aria-sort':at<0?'none':down?'descending':'ascending'},[h('button.sort-head',{type:'button',
          title:'Sort by '+c[1]+'. Click again to reverse; Shift-click to sort by this after the others.',
          onclick:act(e=>{
            const next=at<0?by:now.startsWith('-')?by:'-'+by;
            if(e.shiftKey){const list=[...keys];at<0?list.push(next):list.splice(at,1,next);state.filters.sort=list.slice(0,4).join(',');}
            else state.filters.sort=at===0||(at>=0&&keys.length===1)?next:by;
            drawHead();return reload();})},[c[1],...(at>=0&&keys.length>1?[h('sup',{text:String(at+1)})]:[])])]);}));}
    const columnMenu=h('details.column-menu',[h('summary.btn',{text:'Columns'}),h('div.column-menu-list',columns.map(c=>{
      const box=h('input',{type:'checkbox'});box.checked=visible.includes(c);
      box.addEventListener('change',act(async()=>{const keep=new Set(visible.map(s=>s[0]));box.checked?keep.add(c[0]):keep.delete(c[0]);
        state.prefs.gameColumns=columns.filter(x=>keep.has(x[0])).map(x=>x[0]);readColumns();drawHead();redraw();await savePrefs();}));
      return h('label',[box,' '+c[1]]);}))]);
    const closeColumns=e=>{if(columnMenu.open&&!columnMenu.contains(e.target))columnMenu.open=false;};
    document.addEventListener('pointerdown',closeColumns);

    /* ---------- the scrolling list ---------- */
    const rows=h('tbody'),table=h('table.games',[sizes,h('thead',[head]),rows]);
    const sizer=h('div.games-sizer',[table]),scroller=h('div.table-scroll.games-scroll',{tabindex:-1},[sizer]),blank=h('div.games-empty',{hidden:true});
    let pages=new Map(),pending=new Set(),total=null,generation=0,drawn=new Map(),current=null,closed=false,frame=0,pageTimer;
    const at=i=>pages.get(Math.floor(i/PAGE))?.[i%PAGE];
    const length=()=>Math.min(total??0,MAX_ROWS);
    const params=extra=>new URLSearchParams({kind:'games',...state.filters,...extra});
    const isPicked=g=>everything?!spared.has(g.id):picked.has(g.id);
    function buildRow(i){
      const g=at(i);
      if(!g)return h('tr.loading',[h('td',{colspan:visible.length+1},[h('span.skeleton')])]);
      const box=h('input',{type:'checkbox',tabindex:-1,'aria-label':'Select '+g.white+' — '+g.black});box.checked=isPicked(g);
      const row=h('tr'+(current===i?'.selected':'')+(box.checked?'.picked':''),{tabindex:current===i?0:-1,'aria-selected':String(current===i),
        ondblclick:act(e=>{if(!e.target.closest('.col-pick'))return openGame(g.id);}),
        onclick:e=>{if(e.target.closest('.col-pick')||e.metaKey||e.ctrlKey||e.shiftKey){if(e.target!==box)e.preventDefault();pick(i,e.shiftKey);}else focusRow(i);}},
        [h('td.col-pick',[box]),...visible.map(c=>{const value=c[3](g);return value instanceof Node?value:h('td.col-'+c[0],{title:String(value)},[h('div.clip',{text:value})]);})]);
      return row;
    }
    function draw(){
      frame=0;if(closed)return;
      const n=length(),top=scroller.scrollTop,from=Math.max(0,Math.floor(top/ROW)-OVERSCAN),to=Math.min(n,Math.ceil((top+scroller.clientHeight)/ROW)+OVERSCAN);
      table.style.marginTop=from*ROW+'px';
      const next=new Map();for(let i=from;i<to;i++)next.set(i,drawn.get(i)||buildRow(i));
      drawn=next;
      // Rows that stay are left where they are: taking one out and putting it back would
      // drop the keyboard focus sitting on it.
      const focused=rows.contains(document.activeElement),keep=new Set(next.values());
      for(const row of [...rows.children])if(!keep.has(row))row.remove();
      let spot=rows.firstChild;for(const row of next.values()){if(row===spot)spot=spot.nextSibling;else rows.insertBefore(row,spot);}
      if(focused&&!rows.contains(document.activeElement))(next.get(current)||scroller).focus({preventScroll:true});
      const missing=[];for(let p=Math.floor(from/PAGE);p*PAGE<to;p++)if(!pages.has(p)&&!pending.has(p))missing.push(p);
      clearTimeout(pageTimer);
      // Dragging the scrollbar passes through hundreds of pages; only where it rests is read.
      if(missing.length)pageTimer=setTimeout(()=>missing.forEach(p=>fetchPage(p).catch(err=>App.toast(err.message))),pages.size?50:0);
    }
    const schedule=()=>{if(!frame)frame=requestAnimationFrame(draw);};
    function redraw(){drawn=new Map();draw();}
    scroller.addEventListener('scroll',schedule,{passive:true});
    async function fetchPage(p){
      const mine=generation;pending.add(p);
      try{const data=await api('games?'+params({limit:PAGE,offset:p*PAGE,count:'none'}));
        if(mine!==generation||closed)return null;
        pages.set(p,data.games);
        if(pages.size>80)for(const key of pages.keys()){if(Math.abs(key-p)>20){pages.delete(key);if(pages.size<=60)break;}}
        for(let i=p*PAGE;i<(p+1)*PAGE;i++)drawn.delete(i);
        schedule();return data;
      }finally{if(mine===generation)pending.delete(p);}
    }
    function measure(){sizer.style.height=(length()*ROW+34)+'px';}
    // Rows and the count are separate questions. The rows are usually ready first, and the
    // reader should not wait for a count to see them.
    async function reload(keepPlace){
      const mine=++generation;pending=new Set();clearSelection(true);drawChips();
      const place=keepPlace===true?scroller.scrollTop:0;
      const first=Math.floor(place/ROW/PAGE);
      const counting=api('games?'+params({count:'only',limit:1})).then(d=>{if(mine===generation&&!closed){total=d.total;}return d.total;});
      const listing=api('games?'+params({limit:PAGE,offset:first*PAGE,count:'none'}));
      counting.catch(()=>{});
      const data=await listing;if(mine!==generation||closed)return;
      pages=new Map([[first,data.games]]);drawn=new Map();current=null;
      if(data.games.length<PAGE&&(data.games.length||!first))total=first*PAGE+data.games.length;
      else if(total===null||total<(first+1)*PAGE)total=(first+1)*PAGE;
      searchNote.hidden=!(data.narrow_text&&(state.filters.q||'').trim());
      measure();scroller.scrollTop=place;draw();
      const counted=await counting;if(mine!==generation||closed)return;
      total=counted;measure();draw();status();
      blank.hidden=!!total;sizer.hidden=!total;
      if(!total)explainNothing();
      remembered={key:params().toString(),columns:visible.map(c=>c[0]).join(),pages:new Map(pages),total};
      return total;
    }
    function explainNothing(){
      const s=state.filters,byIndex=s.position||s.material;
      blank.replaceChildren(empty(byIndex?'No indexed game reaches this':stats.games?'Nothing here matches':'Make room for your chess',
        byIndex?'Position and material searches read the position index, so only indexed collections are covered. Index a collection to include its games.'
          :stats.games?(kind.value?'This lists '+kindLabel(kind.value).toLowerCase()+' only — switch the content list to look elsewhere.':'Widen or clear the filters.')
          :'Import a PGN or bring in your online games to start your library.',
        [byIndex?button('Index a collection',()=>indexDialog(),'primary'):button('Import games',()=>go('imports'),'primary')]));
    }
    function indexDialog(){modal('Build the position index',(body,close)=>body.append(h('p.muted',{text:'Indexing records every position and material balance in a collection, so both can be searched.'}),ctx.indexControls(),button('Close',close)));}

    /* ---------- moving through it ---------- */
    let previewTimer;
    function focusRow(i,scroll){
      if(i<0||i>=length())return;
      const old=drawn.get(current);if(old){old.classList.remove('selected');old.tabIndex=-1;old.setAttribute('aria-selected','false');}
      current=i;
      if(scroll){const y=i*ROW,view=scroller.clientHeight-34;if(y<scroller.scrollTop)scroller.scrollTop=y;else if(y+ROW>scroller.scrollTop+view)scroller.scrollTop=y+ROW-view;draw();}
      const row=drawn.get(i);if(row){row.classList.add('selected');row.tabIndex=0;row.setAttribute('aria-selected','true');row.focus({preventScroll:true});}
      clearTimeout(previewTimer);const g=at(i);if(g)previewTimer=setTimeout(()=>showPreview(g),scroll?90:0);
    }
    scroller.addEventListener('keydown',act(async e=>{
      if(/BUTTON|SELECT/.test(e.target.tagName))return;
      const page=Math.max(1,Math.floor(scroller.clientHeight/ROW)-2),step={ArrowDown:1,ArrowUp:-1,PageDown:page,PageUp:-page}[e.key];
      if(step){e.preventDefault();focusRow(Math.max(0,Math.min(length()-1,(current??-1)+step)),true);}
      else if(e.key==='Home'||e.key==='End'){e.preventDefault();focusRow(e.key==='Home'?0:length()-1,true);}
      else if(e.key==='Enter'&&at(current)){e.preventDefault();return openGame(at(current).id);}
      else if((e.key===' '||e.key==='x')&&current!==null){e.preventDefault();pick(current);}
      else if(e.key==='Escape')clearSelection();
      else if(e.key==='a'&&(e.metaKey||e.ctrlKey)){e.preventDefault();selectAll();}
    }));

    /* ---------- selecting and acting on many ---------- */
    let picked=new Map(),everything=false,spared=new Set(),anchor=null;
    const pickedCount=()=>everything?(total||0)-spared.size:picked.size;
    function pick(i,range){
      const g=at(i);if(!g)return;const on=!isPicked(g);
      const set=x=>{if(everything){on?spared.delete(x.id):spared.add(x.id);}else on?picked.set(x.id,x):picked.delete(x.id);};
      if(range&&anchor!==null){const [a,b]=[Math.min(anchor,i),Math.max(anchor,i)];let skipped=0;
        for(let k=a;k<=b;k++){const x=at(k);x?set(x):skipped++;}
        if(skipped)App.toast(skipped+' games in that range had not loaded and were left out. Tick the box in the heading to select every match.',6000);}
      else set(g);
      anchor=i;selectionChanged();
    }
    function selectAll(){everything=true;spared=new Set();picked=new Map();selectionChanged();}
    function clearSelection(quiet){everything=false;spared=new Set();picked=new Map();anchor=null;if(quiet!==true)selectionChanged();else status();}
    function selectionChanged(){for(const [i,row] of drawn){const g=at(i);if(!g)continue;const on=isPicked(g);row.classList.toggle('picked',on);const box=row.querySelector('.col-pick input');if(box)box.checked=on;}status();}
    const bulk=(action,extra)=>api('games/bulk',{action,...(everything?{filters:{kind:'games',...state.filters},except:[...spared]}:{ids:[...picked.keys()]}),...extra});
    const bar=h('div.pagination.list-status',{role:'status'});
    function status(){
      const n=pickedCount();all.checked=n>0&&n===total;all.indeterminate=n>0&&n!==total;
      if(!n){bar.classList.remove('selecting');bar.replaceChildren(h('span',{text:total==null?'Counting…':total===1?'1 game':total.toLocaleString()+' games'}),
        h('span.muted',{text:total>MAX_ROWS?'Showing the first '+MAX_ROWS.toLocaleString()+' — filter or reverse the sort to reach the rest':'Double-click opens a game · Shift-click a heading adds a second sort'}));return;}
      bar.classList.add('selecting');
      bar.replaceChildren(h('b',{text:n.toLocaleString()+' selected'}),h('div.toolbar',[
        button('Tag…',tagDialog),button('Add to collection…',()=>shelfDialog('link')),button('Move to…',()=>shelfDialog('move')),
        button('Export PGN',async()=>{const out=await bulk('export');await ctx.download(out.pgn,'caissa-games.pgn');}),
        button('Delete…',deleteDialog,'danger'),
        ...(everything?[]:[button('Select all '+(total||0).toLocaleString(),selectAll,'quiet')]),button('Clear selection',clearSelection,'quiet')]));
    }
    function tagDialog(){modal('Tag '+pickedCount().toLocaleString()+' games',(body,close)=>{
      const input=h('input',{'data-suggest':'tag','data-many':'',autocomplete:'off',placeholder:'model game, tournament prep'});const send=async action=>{const out=await bulk(action,{tags:input.value.split(',')});close();App.toast((action==='tag'?'Tagged ':'Tag removed from ')+out.tagged.toLocaleString()+' games');clearSelection();if(state.filters.tag)await reload(true);};
      body.append(field('Tags, separated by commas',input),h('p.muted',{text:'Find tagged games again with Filters → Tag.'}),
        h('div.dialog-actions',[button('Cancel',close),button('Remove tags',()=>send('untag')),button('Add tags',()=>send('tag'),'primary')]));input.focus();});}
    function shelfDialog(action){const move=action==='move';modal((move?'Move ':'Add ')+pickedCount().toLocaleString()+' games to a collection',(body,close)=>{
      const choice=select([['__new','＋ New collection…'],...state.collections.map(c=>[c.name,c.name])],state.collections[0]?.name||'__new');
      const name=h('input',{placeholder:'e.g. Tournament preparation'}),named=field('New collection name',name);
      const sync=()=>{named.hidden=choice.value!=='__new';};choice.addEventListener('change',sync);sync();
      body.append(field('Collection',choice),named,h('p.muted',{text:move?'The games leave the collection they are in now. Their PGN is not copied or rewritten.':'The games stay where they are and are listed in this collection too. There is still one copy of each.'}),
        h('div.dialog-actions',[button('Cancel',close),button(move?'Move games':'Add games',async()=>{
          const out=await bulk(action,{collection:choice.value==='__new'?name.value:choice.value});close();
          App.toast((move?out.moved:out.linked).toLocaleString()+' games '+(move?'moved to ':'added to ')+out.collection);await changed();},'primary')]));});}
    function deleteDialog(){const n=pickedCount();modal('Delete '+n.toLocaleString()+(n===1?' game?':' games?'),(body,close)=>body.append(
      h('p',{text:'This removes them from your library index. The original PGN text stays on disk.'}),
      ...[...picked.values()].slice(0,6).map(g=>h('p.muted',{text:g.white+' — '+g.black+' · '+(g.date||'undated')})),
      h('div.dialog-actions',[button('Cancel',close),button('Delete '+n.toLocaleString(),async()=>{const out=await bulk('delete',{expected:n});close();App.toast(out.deleted.toLocaleString()+' games removed');await changed();},'danger')])));}
    async function changed(){await ctx.refreshMeta();cols.replaceChildren(...collectionOptions());cols.value=state.filters.collection||'';await Promise.all([refreshStats(),reload(true)]);}
    function duplicatesDialog(){modal('Find duplicate games',async(body,close)=>{
      const out=h('div',[h('p.muted',{text:'Comparing games…'})]);
      body.append(h('p.muted',{text:'Games with the same surnames, year, result, length and opening moves, usually one game from two sources. The annotated or fuller copy is the one kept.'}),out);
      try{const chosen=state.collections.find(c=>String(c.id)===state.filters.collection);
        const data=await api('games/duplicates'+(chosen?'?collection='+chosen.id:''));
        if(!data.total_groups){out.replaceChildren(h('p',{text:'No duplicates found'+(chosen?' in '+chosen.name:'')+'.'}),h('div.dialog-actions',[button('Close',close)]));return;}
        const kept=new Set(data.groups);
        const line=g=>g.white+' — '+g.black+' · '+(g.date||'undated')+' · '+g.collection+(g.has_annotations?' · annotated':'');
        const remove=button('',async()=>{const ids=[...kept].flatMap(g=>g.drop.map(d=>d.id));if(!ids.length)throw new Error('Nothing is ticked.');const r=await api('games/bulk',{action:'delete',ids});close();App.toast(r.deleted+' duplicate games removed');await changed();},'danger');
        const label=()=>{remove.textContent='Remove '+[...kept].reduce((n,g)=>n+g.drop.length,0)+' duplicates';};label();
        out.replaceChildren(h('p',{text:data.total_groups.toLocaleString()+' games appear more than once'+(data.total_groups>data.groups.length?'; the first '+data.groups.length+' are listed.':'.')}),
          h('div.duplicate-list',data.groups.map(g=>h('label.duplicate',[h('input',{type:'checkbox',checked:true,onchange:e=>{e.target.checked?kept.add(g):kept.delete(g);label();}}),
            h('span',[h('b',{text:'Keep: '+line(g.keep)}),...g.drop.map(d=>h('span.muted',{text:'Remove: '+line(d)}))])]))),
          h('div.dialog-actions',[button('Cancel',close),remove]));
      }catch(err){out.replaceChildren(h('p.error-message',{text:err.message}));}});}

    /* ---------- preview ---------- */
    const holder=h('div.board-holder'),details=h('div',[h('p.muted',{text:'Select a game to preview it. Double-click, or press Enter, to analyze.'})]);
    const preview=new Board(holder,{viewOnly:true,animationMs:0});ctx.setPreview(preview);preview.setPosition(new Chess());
    let previewRequest=0;
    async function showPreview(g){const id=++previewRequest;try{const {game}=await api('games/'+g.id);if(id!==previewRequest||closed)return;
      const parsed=PGN.parse(game.pgn),line=[parsed.root,...PGN.mainline(parsed.root)];let ply=line.length-1;
      const shelves=ctx.collectionNames(game.collections?game:g),last=line[line.length-1];
      const where=h('span.muted');const show=(n)=>{ply=Math.max(0,Math.min(line.length-1,n));const node=line[ply];preview.setPosition(node.fenAfter||parsed.startFen,{sound:false});preview.setLastMove(node.move?[node.move.from,node.move.to]:null);where.textContent=ply?Math.ceil(ply/2)+(ply%2?'. ':'… ')+node.san:'Start';};
      const step=(text,label,to)=>{const b=button(text,()=>show(to()));b.setAttribute('aria-label',label);return b;};
      show(ply);
      details.replaceChildren(h('div.preview-steps',[step('⏮','Preview the start',()=>0),step('‹','Preview the previous move',()=>ply-1),where,step('›','Preview the next move',()=>ply+1),step('⏭','Preview the end',()=>line.length)]),
        h('h3',{text:g.white+' — '+g.black}),h('p.muted',{text:[g.event,g.date].filter(Boolean).join(' · ')}),
        h('p',{text:'Result: '+g.result+(game.termination?' · '+game.termination:'')}),
        h('p.muted',{text:shelves.length>1?'In '+shelves.length+' collections: '+shelves.join(', '):'In '+(shelves[0]||'no collection')}),
        ...(last.comment?[h('p',{text:last.comment})]:[]),
        h('div.toolbar',[button('Open analysis →',()=>openGame(g.id),'primary'),button('Collections…',()=>ctx.collectionsDialog(g,()=>reload(true)))]));}catch(err){App.toast(err.message);}}

    /* ---------- assembly ---------- */
    const list=h('section.card.games-card',[h('div.filters',[q,cols,speed,result,sort,button('Filters',()=>ctx.filterDialog(async()=>go('database'))),columnMenu,kind]),chips,searchNote,bar,scroller,blank]);
    content.append(h('div.library-grid',[list,h('div.library-aside',[h('section.card',[h('div.preview',[holder,details])])])]));
    drawHead();ctx.applyPrefs();
    const fit=()=>{scroller.style.height=Math.max(260,innerHeight-scroller.getBoundingClientRect().top-scrollY-18)+'px';schedule();};
    const watcher=new ResizeObserver(fit);watcher.observe(list);window.addEventListener('resize',fit);
    const imported=()=>{changed().catch(()=>{});};window.addEventListener('caissa-library-changed',imported);
    state.analysisCleanup=()=>{closed=true;
      // Coming back shows the rows that were on screen at once, then checks them.
      if(remembered&&total!==null&&pages.size)remembered={key:params().toString(),columns:visible.map(c=>c[0]).join(),pages:new Map(pages),total};
      state.gamesPlace={key:params().toString(),top:scroller.scrollTop};cancelAnimationFrame(frame);clearTimeout(pageTimer);clearTimeout(previewTimer);
      watcher.disconnect();window.removeEventListener('resize',fit);window.removeEventListener('caissa-library-changed',imported);document.removeEventListener('pointerdown',closeColumns);};
    fit();
    const back=state.gamesPlace?.key===params().toString()?state.gamesPlace.top:0;
    if(remembered?.key===params().toString()){pages=new Map(remembered.pages);total=remembered.total;measure();scroller.scrollTop=back;draw();}
    status();
    await Promise.all([refreshStats().then(()=>{if(total===0&&!blank.hidden)explainNothing();}),reload(true)]);
  }
  window.GamesView={mount};
})();
