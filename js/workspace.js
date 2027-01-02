/* Caissa desktop workspace. No framework and no build step. */
(function () {
  'use strict';
  const h = App.h;
  const state = {view:'database', collections:[], folders:[], assignments:[], offset:0, filters:{},
    selected:null, parsed:null, node:null, dirty:false, context:'Library', route:0, prefs:{}, rep:null,
    boards:[], boardIndex:0};
  // Light squares first, then dark. The last four are dark palettes; they stay light enough
  // that the black pieces' outlines still read against the dark squares.
  const themes = {Sage:['#ecebd9','#73917c'], Walnut:['#f0d9b5','#b58863'], Slate:['#e3e7eb','#8293a2'],
    Sand:['#f5e9d0','#b7a17b'], Forest:['#e1e4cd','#4e7560'], Rose:['#f1e0da','#ae8584'],
    Ocean:['#dbe6f0','#5a7fa3'], Maple:['#f6e0bf','#c08a4e'], Lilac:['#e9e5f2','#8a7cae'],
    Coral:['#f7e3d8','#c07f66'], Midnight:['#6b7a91','#3a4759'], Graphite:['#787b7e','#474b4f'],
    Pine:['#5c7767','#334739'], Espresso:['#7d6155','#4a362e']};
  // A collection holds one of these. The game database lists games; saved study
  // positions and imported opening trees live in their own collections so they do
  // not pad out the game list, and stay searchable by choosing them here.
  const KINDS=[['games','Games'],['studies','Study positions'],['openings','Opening trees']];
  // A game lives in the collection it was imported into and can be linked into others.
  // Wherever a game is shown, so is the set of shelves holding it, because "this is
  // also in my repertoire folder" is the sort of thing you want to see before you edit.
  function collectionNames(game){return (game.collections||[]).map(c=>c.name);}
  function collectionCell(game){
    const names=collectionNames(game);
    if(!names.length)return h('td',{text:'—'});
    return h('td'+(names.length>1?'.multi-collection':''),{title:names.join('\n')},
      [h('span',{text:names[0]}),...(names.length>1?[h('b.collection-more',{text:' +'+(names.length-1)})]:[])]);
  }
  // Adding a game to a second collection links it rather than copying the PGN: one
  // game, many shelves, so an edit made in one place is the same game everywhere.
  function collectionsDialog(game,refresh){
    modal('Collections holding this game',(body,close)=>{
      const list=h('div');
      const chooser=select([['__new','＋ New collection…'],...state.collections.map(c=>[c.name,c.name+' · '+kindLabel(c.kind||'games')])],'__new');
      const fresh=h('input',{placeholder:'e.g. Tournament preparation'});
      const freshField=field('New collection name',fresh);
      const kind=select(KINDS,'games');
      const kindField=field('Kind of the new collection',kind);
      function sync(){freshField.hidden=kindField.hidden=chooser.value!=='__new';}
      chooser.addEventListener('change',sync);
      async function render(){
        const data=await api('games/'+game.id+'/collections');
        list.replaceChildren(...data.collections.map(c=>h('div.context-item',[
          h('b',{text:c.name}),
          h('span.muted',{text:' · '+kindLabel(c.kind||'games')+(c.owner?' · imported here':' · linked')}),
          ...(c.owner?[]:[button('Unlink',async()=>{
            await api('games/'+game.id+'/collections/'+encodeURIComponent(c.name),null,'DELETE');
            await render();await refreshMeta();if(refresh)await refresh();})])])));
        if(data.collections.length<2)list.append(h('p.muted',{text:'This game is in one collection. Add it to another and both will list it — there is still only one copy of the PGN.'}));
      }
      body.append(h('p.muted',{text:'Linking does not copy the game. The same PGN is listed by every collection here, and deleting one of them hands the game to the others rather than destroying it.'}),
        list,h('div.divider'),field('Add to',chooser),freshField,kindField,
        h('div.dialog-actions',[button('Close',close),button('Add to collection',async()=>{
          const name=(chooser.value==='__new'?fresh.value:chooser.value).trim();
          if(!name)throw new Error('Name the collection to add this game to.');
          const out=await api('games/'+game.id+'/collections',{collection:name,kind:kind.value});
          App.toast(out.linked?'Added to '+name:'That game is already in '+name);
          fresh.value='';await render();await refreshMeta();if(refresh)await refresh();
        },'primary')]));
      sync();render();
    });
  }
  const kindLabel=k=>(KINDS.find(([id])=>id===k)||[,'Games'])[1];
  // [view, title, group]. The bar across the top holds the groups; the row under it holds
  // the pages of the group you are in, so everything related is one click away.
  const modules = [
    ['home','Today','Home'],['plan','Training plan','Home'],['progress','Progress','Home'],['help','Help','Home'],
    ['database','All games','Games'],['studies','Studies','Games'],['masters','Master games','Games'],['positions','Position search','Games'],['imports','Add games','Games'],
    ['analysis','Analysis board','Analysis'],['openingbook','Opening explorer','Analysis'],['repertoire','Repertoire','Analysis'],
    ['scouting','Scout a player','Analysis'],['lesson','Lessons','Analysis'],['books','Books','Analysis'],
    ['tactics','Puzzles','Train'],['concepts','Concepts','Train'],['endgames','Endgames','Train'],['training','Blindfold','Train'],['computer','Play computer','Train'],
    ['settings','Settings',''],['setup','Set up','']];
  const groupOf=view=>(modules.find(m=>m[0]===view)||modules[0])[2];
  let content, nav, groups, board, preview, poll, liveTimer;
  let engineQueue=Promise.resolve();
  async function api(path, body, method) {
    if(path==='engine/live'&&(body||method==='DELETE')){
      engineQueue=engineQueue.catch(()=>{}).then(()=>rawApi(path,body,method));
      return engineQueue;
    }
    return rawApi(path,body,method);
  }
  async function rawApi(path, body, method) {
    const verb=method||(body?'POST':'GET');
    const task=verb==='POST'?(path==='study/index'?'index':((path==='games'&&(body?.pgn||'').length>20000)||(path.startsWith('import/')&&path!=='import/undo')||path==='lichess/studies')?'import':null):null;
    if(task)JobProgress.begin(task,body?.collection);
    // One game saved needs no progress card, but open pages still have to hear about it.
    const saved=path==='games'&&verb==='POST'&&!task;
    try{
    const response = await fetch('/api/' + path, {method:method || (body ? 'POST' : 'GET'),
      headers:body ? {'Content-Type':'application/json'} : {}, body:body ? JSON.stringify(body) : undefined});
    const data = await response.json();
    if(data.batch_id&&state.view==='imports')await importHistory();
    if (!response.ok) throw new Error(data.error || 'Request failed');
    if(saved)setTimeout(()=>window.dispatchEvent(new CustomEvent('caissa-task-complete',{detail:{kind:'import',status:data}})),700);
    if(task)JobProgress.end(task,data);
    // What arrived or changed is read for position search, unless that is switched off.
    if(task==='import'||saved||verb==='PUT'&&/^games\/\d+$/.test(path))fetch('/api/positions/new',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(()=>window.dispatchEvent(new Event('caissa-positions-changed'))).catch(()=>{});
    return data;
    }catch(err){if(task)JobProgress.end(task,null,err);throw err;}
  }
  function act(fn) { return async function (event) {try {await fn(event);} catch(err) {App.toast(err.message,5000);}}; }
  function button(text, fn, cls) {return h('button.btn' + (cls ? '.' + cls : ''), {type:'button',text,onclick:act(fn)});}
  function link(text,url) {return h('a',{text,href:url,target:'_blank',rel:'noopener noreferrer'});}
  function field(label, control) {if(/INPUT|SELECT|TEXTAREA/.test(control.tagName)&&!control.hasAttribute('aria-label'))control.setAttribute('aria-label',label);return h('label.field',[h('span',{text:label}),control]);}
  function select(options,value,onchange) {const el=h('select',{onchange},options.map(o=>h('option',{value:Array.isArray(o)?o[0]:o,text:Array.isArray(o)?o[1]:o})));el.value=value;return el;}
  /* ---------- imports in flight ---------- */
  // An import finishes on the server whether or not the view that started it is still on
  // screen, so the progress and the refresh that follows it live outside any one view.
  function watchImport(){JobProgress.watch('import');}
  // Opening suggestions come from the library's own games, and carry the ECO span each
  // name covers so the range fields can fill themselves in.
  function openingPicker(onPick,initial){
    const id='openings-'+Math.random().toString(36).slice(2,9);
    const list=h('datalist',{id});
    const input=h('input',{list:id,value:initial||'',autocomplete:'off',placeholder:'Start typing: Sicilian, King’s Indian…'});
    let known=[],timer;
    async function load(){
      const data=await api('openings?'+new URLSearchParams({q:input.value.trim()}));
      known=data.openings;
      list.replaceChildren(...known.map(o=>h('option',{value:o.name,
        label:(o.eco_from?(o.eco_from===o.eco_to?o.eco_from:o.eco_from+'–'+o.eco_to)+' · ':'')+o.games+' games'})));
    }
    input.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(act(async()=>{
      await load();const hit=known.find(o=>o.name===input.value);if(hit&&onPick)onPick(hit);}),220);});
    load().catch(()=>{});
    return {input,list,match:()=>known.find(o=>o.name===input.value)||null};
  }
  function colourSelect(current){return select([['','Either colour'],['white','Played White'],['black','Played Black']],current||'');}
  function outcomeSelect(current){return select([['','Any outcome'],['win','Won'],['loss','Lost'],['draw','Drew']],current||'');}
  // lichess and ChessBase hide machine data inside comments as {[%name body]} commands.
  // The big one is [%evp from,to,cp,cp,...]: a centipawn score for every ply in that
  // range. Left alone it reads as noise in the notes, so the commands are lifted out of
  // the comment text, shown beside the moves they belong to, and put back by serialize().
  const PGN_COMMAND=/\[%(\w+)\s*([^\]]*)\]/g;
  // chessground's own colour letters, the same ones lichess writes into [%cal]/[%csl].
  const SHAPE_BRAND={G:'green',R:'red',Y:'yellow',B:'blue'};
  const SHAPE_LETTER={green:'G',red:'R',yellow:'Y',blue:'B'};
  function shapeCommands(node){
    const shapes=node.shapes||[];
    const arrows=shapes.filter(s=>s.from&&s.to).map(s=>(SHAPE_LETTER[s.brand]||'G')+s.from+s.to);
    const circles=shapes.filter(s=>s.square).map(s=>(SHAPE_LETTER[s.brand]||'G')+s.square);
    const out=[];
    if(arrows.length)out.push('[%cal '+arrows.join(',')+']');
    if(circles.length)out.push('[%csl '+circles.join(',')+']');
    return out;
  }
  const NAG_SYMBOLS={$1:'!',$2:'?',$3:'!!',$4:'??',$5:'!?',$6:'?!',$7:'□',$10:'=',$11:'=',$12:'=',
    $13:'∞',$14:'⩲',$15:'⩱',$16:'±',$17:'∓',$18:'+−',$19:'−+',
    $22:'⊙',$23:'⊙',$32:'⟳',$33:'⟳',$36:'→',$37:'→',$40:'↑',$41:'↑',
    $44:'=∞',$132:'⇆',$133:'⇆',$140:'∆',$141:'∇',$142:'⌓',$145:'RR'};
  function allNodes(root){const out=[];(function walk(n){out.push(n);n.children.forEach(walk);})(root);return out;}
  function harvestCommands(parsed){

    const evals={};
    for(const node of allNodes(parsed.root)){
      if(!node.comment)continue;
      const kept=[];
      const text=node.comment.replace(PGN_COMMAND,(whole,name,body)=>{
        const lower=name.toLowerCase();
        if(lower!=='cal'&&lower!=='csl')kept.push(whole);
        if(lower==='evp'){
          const numbers=body.split(',').map(v=>parseInt(v,10));
          const from=numbers[0],to=numbers[1];
          if(Number.isFinite(from)&&Number.isFinite(to))
            for(let i=2;i<numbers.length&&from+i-2<=to;i++)
              if(Number.isFinite(numbers[i]))evals[from+i-2]={cp:numbers[i]};
        } else if(lower==='cal'||lower==='csl'){
          // Held as shapes rather than text, so editing them rewrites the command.
          const arrow=lower==='cal';
          const found=body.split(',').map(token=>{
            const match=(arrow?/^([GRYB])([a-h][1-8])([a-h][1-8])$/:/^([GRYB])([a-h][1-8])$/).exec(token.trim());
            if(!match)return null;
            return arrow?{from:match[2],to:match[3],brand:SHAPE_BRAND[match[1]]}:{square:match[2],brand:SHAPE_BRAND[match[1]]};
          }).filter(Boolean);
          if(found.length)node.shapes=(node.shapes||[]).concat(found);
          return ' ';                        // not kept in commands: shapeCommands rebuilds it
        } else if(lower==='eval'){
          const mate=/^#(-?\d+)/.exec(body.trim());
          // A per-move [%eval] belongs to this node wherever it sits, variations included.
          if(mate)node.eval={mate:parseInt(mate[1],10)};
          else if(Number.isFinite(parseFloat(body)))node.eval={cp:Math.round(parseFloat(body)*100)};
        }
        return ' ';
      }).replace(/[ \t]+/g,' ').trim();
      if(kept.length)node.commands=[...new Set((node.commands||[]).concat(kept))];node.comment=text||null;
    }
    // evp is a list for the game's main line, so only the main line takes those scores:
    // a variation move at the same ply is a different position and borrows nothing.
    for(const node of [parsed.root,...PGN.mainline(parsed.root)])
      if(!node.eval&&evals[node.ply])node.eval=evals[node.ply];
    parsed.harvested=true;
    return parsed;
  }
  function evalLabel(entry){
    if(!entry)return '';
    if(entry.mate!=null)return (entry.mate<0?'-#':'#')+Math.abs(entry.mate);
    return (entry.cp>0?'+':entry.cp<0?'-':'')+Math.abs(entry.cp/100).toFixed(2);
  }
  // Nobody remembers 500 ECO codes. Show the PGN's own opening name when it has one,
  // and otherwise the volume the code belongs to, with the code itself always in view.
  const ECO_VOLUMES = {A:'Flank openings', B:'Semi-open games', C:'Open games and the French',
    D:'Closed and semi-closed games', E:'Indian defences'};
  function openingLabel(game){
    const eco=(game.eco||'').trim().toUpperCase(), name=(game.opening||'').trim();
    return {name:name||ECO_VOLUMES[eco[0]]||'Unclassified', eco:/^[A-E]\d\d$/.test(eco)?eco:''};
  }
  // A row of labelled thumbnails, used where a <select> cannot show what it is offering.
  function thumbPicker(label,items,current,onpick){
    const group=h('div.swatches',{role:'group','aria-label':label});
    for(const [value,text,art] of items){
      const choice=h('button.swatch.piece-swatch'+(current===value?'.active':''),{type:'button',title:text,'aria-pressed':String(current===value),
        onclick:act(async()=>{group.querySelectorAll('button').forEach(b=>{b.classList.toggle('active',b===choice);b.setAttribute('aria-pressed',String(b===choice));});await onpick(value);})},[art,h('small',{text})]);
      group.append(choice);
    }
    return group;
  }
  /* ---------- ranked actions ---------- */
  // Buttons look alike only when they matter alike, and they rarely do. A row of seven
  // identical ones gives a reader no order to read them in, so a card ends up being
  // mostly controls. A row here is ranked instead: the thing you came to do is filled,
  // the few you might do next sit beside it without boxes, and the housekeeping waits
  // behind the ⋯. Destructive actions are never left in the open row.
  let menuSeq = 0;
  function menu(items, label) {
    const name = label || 'More actions', id = 'menu-' + (++menuSeq);
    const pop = h('div.menu-pop', {id, role:'menu', popover:'auto'});
    const trigger = h('button.btn.btn-menu', {type:'button', text:'⋯', title:name,
      'aria-label':name, 'aria-haspopup':'menu', 'aria-expanded':'false', popovertarget:id});
    for (const item of items) {
      if (!item) {pop.append(h('hr.menu-rule')); continue;}
      // A download is a link, not a command, and stays one inside the menu.
      if (item.nodeType) {
        item.classList.remove('btn'); item.classList.add('menu-item');
        item.setAttribute('role','menuitem');
        item.addEventListener('click',()=>pop.hidePopover());
        pop.append(item); continue;
      }
      const [text, run, kind] = item;
      pop.append(h('button.menu-item' + (kind ? '.' + kind : ''), {type:'button', role:'menuitem',
        text, onclick:act(async()=>{pop.hidePopover(); await run();})}));
    }
    // The menu is drawn in the top layer, because the card it belongs to clips its own
    // overflow. That puts placing it back in our hands: right edge against the trigger,
    // flipped above when the bottom of the window is closer than the menu is tall.
    function place() {
      const at = trigger.getBoundingClientRect(), box = pop.getBoundingClientRect();
      const below = at.bottom + 6, above = at.top - box.height - 6;
      // Hanging from the trigger's left edge keeps a menu beside the row it belongs to;
      // a ⋯ in a card's corner has no room that way and swings to its right edge instead.
      const left = at.left + box.width <= innerWidth - 8 ? at.left : at.right - box.width;
      pop.style.left = Math.max(8, Math.min(left, innerWidth - box.width - 8)) + 'px';
      pop.style.top = (below + box.height <= innerHeight - 8 || above < 8 ? below : above) + 'px';
      pop.style.visibility = '';
    }
    pop.addEventListener('beforetoggle', event => {
      trigger.setAttribute('aria-expanded', event.newState === 'open' ? 'true' : 'false');
      if (event.newState === 'open') pop.style.visibility = 'hidden';
    });
    pop.addEventListener('toggle', event => {
      if (event.newState === 'open') {place(); pop.querySelector('.menu-item')?.focus();}
      else if (pop.contains(document.activeElement) || document.activeElement === document.body) trigger.focus();
    });
    pop.addEventListener('keydown', event => {
      const rows = [...pop.querySelectorAll('.menu-item')], at = rows.indexOf(document.activeElement);
      const to = i => {event.preventDefault(); rows[(i + rows.length) % rows.length].focus();};
      if (event.key === 'ArrowDown') to(at + 1);
      else if (event.key === 'ArrowUp') to(at - 1);
      else if (event.key === 'Home') to(0);
      else if (event.key === 'End') to(rows.length - 1);
      // Escape and Tab: the popover itself handles Escape for a real keypress, but not
      // every caller of this menu is a real keypress, and a menu never holds the tab order.
      else if (event.key === 'Escape' || event.key === 'Tab') pop.hidePopover();
    });
    return [trigger, pop];
  }
  // The pieces of a ranked row, for a heading or a card head that wants them loose.
  function actions(primary, quiet, more) {
    // null is a rule between groups and survives; anything else falsy was a condition
    // that did not hold, so it drops out along with the rule it would have needed.
    const rest = (more || []).filter(item => item === null || Boolean(item));
    while (rest[0] === null) rest.shift();
    while (rest[rest.length - 1] === null) rest.pop();
    return [primary, ...(quiet || []).filter(Boolean), ...(rest.length ? menu(rest) : [])].filter(Boolean);
  }
  const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
  function actionRow(primary, quiet, more) {
    return h('div.toolbar.action-row', actions(primary, quiet, more));
  }
  // One compact row: the title, a line about the page, and the page's actions. The
  // kicker used to sit above as its own line; on a laptop screen the heading alone
  // took a sixth of the height, which is board and game list that could not be seen.
  // It is kept as the row's tooltip. `description` may be text or a ready-made node.
  function heading(kicker,title,description,actions) {
    const about=description instanceof Node?description:h('p',{text:description||''});
    return h('div.page-heading',{title:kicker||''},[h('div.page-title',[h('h1',{text:title}),about]),h('div.toolbar',actions||[])]);}
  function card(title,body,actions) {return h('section.card',[h('div.card-head',[h('h2',{text:title}),h('div.toolbar',actions||[])]),body]);}
  function empty(title,text,actions) {return h('div.empty',[h('h3',{text:title}),h('p',{text}),h('div.toolbar',{style:{justifyContent:'center'}},actions||[])]);}
  async function download(text,name,type) {if(window.pywebview?.api?.export_pgn){const result=await window.pywebview.api.export_pgn(text,name);if(result.saved)App.toast('PGN exported to '+result.path);return;}const url=URL.createObjectURL(new Blob([text],{type:type||'application/x-chess-pgn'}));const a=h('a',{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);}
  // Every dialog gets a close control of its own. A long form (the game filters run
  // past a screenful) used to leave Escape as the only way out, which is not a way out
  // a reader can see; the header stays put while the body scrolls under it.
  // File.text() always assumes UTF-8. ChessBase exports its PGN in the Windows code
  // page instead, so a strict UTF-8 read of one throws and a lenient one silently
  // replaces every accented name. Decode strictly first and fall back for the whole
  // file, the same rule the server applies to files it reads from disk.
  async function pgnText(file){
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(bytes[0]===0xff&&bytes[1]===0xfe)return new TextDecoder('utf-16le').decode(bytes);
    if(bytes[0]===0xfe&&bytes[1]===0xff)return new TextDecoder('utf-16be').decode(bytes);
    for(const encoding of ['utf-8','windows-1252']){
      try{return new TextDecoder(encoding,{fatal:true}).decode(bytes);}catch(err){/* try the next one */}
    }
    return new TextDecoder('utf-8').decode(bytes);
  }
  // PGN files dropped anywhere on the window are imported, after asking which
  // collection they belong in. Archives need the server to read them from disk, which a
  // dropped file cannot offer, so those are pointed at the Imports page instead.
  function enableDropImport(){
    const overlay=h('div.drop-overlay',{hidden:true},[h('div',[h('strong',{text:'Drop PGN files or PDF books'}),h('span',{text:'Games go to a collection you choose. Books go on your shelf.'})])]);
    document.body.append(overlay);
    const carriesFiles=e=>[...(e.dataTransfer?.types||[])].includes('Files');
    let depth=0;
    window.addEventListener('dragenter',e=>{if(!carriesFiles(e))return;depth++;overlay.hidden=false;});
    window.addEventListener('dragleave',e=>{if(!carriesFiles(e))return;depth=Math.max(0,depth-1);if(!depth)overlay.hidden=true;});
    window.addEventListener('dragover',e=>{if(carriesFiles(e))e.preventDefault();});
    window.addEventListener('drop',e=>{if(!carriesFiles(e))return;e.preventDefault();depth=0;overlay.hidden=true;
      const all=[...e.dataTransfer.files],pgns=all.filter(f=>/\.pgn$/i.test(f.name));
      const pdfs=all.filter(f=>/\.pdf$/i.test(f.name));
      if(pdfs.length&&!pgns.length){state.droppedBooks=pdfs;act(()=>go('books'))();return;}
      if(!pgns.length){App.toast(all.length?'Only .pgn and .pdf files can be dropped. For ZIP, GZ, BZ2 or ZST archives use Import & sync → Archives.':'Nothing to import',6000);return;}
      if(state.view==='training')return;
      modal('Import '+(pgns.length===1?pgns[0].name:pgns.length+' PGN files'),(body,close)=>{
        const existing=h('datalist',{id:'drop-collections'},state.collections.filter(c=>(c.kind||'games')==='games').map(c=>h('option',{value:c.name})));
        const name=h('input',{list:'drop-collections',value:pgns[0].name.replace(/\.[^.]*$/,'').trim()||'Imported games'});
        const status=h('p.status-message');
        const go_=button('Import',async()=>{if(!name.value.trim())throw new Error('Name the collection these games should go into.');
          go_.disabled=true;status.textContent='Importing…';watchImport();const totals={added:0,duplicates:0,skipped:0};
          try{for(const f of pgns){const result=await api('games',{pgn:await pgnText(f),collection:name.value.trim()});for(const k of Object.keys(totals))totals[k]+=result[k]||0;}}
          finally{go_.disabled=false;}
          close();App.toast(`Added ${totals.added} games · ${totals.duplicates} duplicates · ${totals.skipped} skipped`,5000);
          await refreshMeta();if(state.view==='database'||state.view==='imports')await go(state.view);},'primary');
        body.append(existing,field('Collection (new or existing)',name),h('p.muted',{text:pgns.map(f=>f.name).join(', ')}),status,h('div.dialog-actions',[button('Cancel',close),go_]));
        setTimeout(()=>{name.focus();name.select();},0);});});
  }
  function modal(title,build) {
    const dialog=h('dialog.dialog-backdrop');
    const shut=h('button.dialog-close',{type:'button','aria-label':'Close this dialog',title:'Close (Esc)',text:'×',onclick:()=>dialog.close()});
    const body=h('div.dialog-content',[h('div.dialog-head',[h('h2',{text:title}),shut])]);
    dialog.append(body);document.body.append(dialog);build(body,()=>dialog.close());
    dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();return dialog;
  }
  async function refreshMeta() {
    const [c,f]=await Promise.all([api('collections'),api('study/folders')]);
    state.collections=c.collections;state.folders=f.folders;state.assignments=f.assignments;state.studyRoot=f.root;
  }
  async function storageSettings(){
    const bridge=window.pywebview?.api;
    const info=bridge?.storage_info?await bridge.storage_info():{path:(await api('stats')).data_dir};
    const path=h('input',{value:info.path,readonly:true,'aria-label':'Current storage folder'});
    const status=h('p.status-message',{text:info.error?'The storage change could not be completed: '+info.error:info.pending?'Next launch: '+info.pending:''});
    const selection=h('p.muted');
    const use=button('Use selected folder',async()=>{
      const result=await window.pywebview.api.use_storage_folder();
      if(result.error)throw new Error(result.error);
      status.textContent='Saved. Close all Caissa windows and reopen the app to copy your library to '+result.pending+'. The current library stays active until then.';
      use.disabled=true;cancel.hidden=false;selection.textContent='';
    },'primary');use.disabled=true;
    const choose=button('Browse folders…',async()=>{
      if(!window.pywebview?.api?.choose_storage_folder)throw new Error('Open the desktop app (desktop.py or Caissa.exe) to use the native folder picker.');
      const selected=await window.pywebview.api.choose_storage_folder();
      selection.textContent=selected?'Selected: '+selected:'';use.disabled=!selected;
    });
    const reveal=button('Show in folder',async()=>{
      if(!window.pywebview?.api?.reveal_storage_folder)throw new Error('Open the desktop app (desktop.py or Caissa.exe) to open the folder from here.');
      const result=await window.pywebview.api.reveal_storage_folder();
      if(result.error)throw new Error(result.error);
    });reveal.disabled=!bridge?.reveal_storage_folder;
    const cancel=button('Cancel pending change',async()=>{await window.pywebview.api.cancel_storage_change();status.textContent='Storage change cancelled. Your current folder is unchanged.';cancel.hidden=true;selection.textContent='';use.disabled=true;});cancel.hidden=!info.pending;
    if(info.overridden){choose.disabled=true;use.disabled=true;status.textContent='DATA_DIR controls this launch. Remove that override to choose a folder here.';}
    content.append(h('div',{style:{marginBottom:'25px'}},[card('Storage location',h('div.card-pad',[field('Current storage folder',path),h('p.muted',{text:'Games, studies, repertoires, settings, trainer progress, and cached data stay together in this folder. Choose an empty folder; Caissa copies everything on the next launch and retains the original as a backup.'}),
      ...(!bridge?.storage_info?[h('p.muted',{text:'The native folder picker is available in the desktop app. Browser launches use the saved folder too.'})]:[]),
      h('div.toolbar',[reveal,choose,use,cancel]),selection,status])),Coach.backupCard(shared())]));
  }
  async function deleteMatching(reload){
    const data=await api('games/delete-preview',{filters:state.filters});
    if(!data.total){App.toast('No games match these filters.');return;}
    modal('Delete '+data.total.toLocaleString()+' matching games?',(body,close)=>{
      body.append(h('p',{text:'All active filters are combined. This removes the matching games from your library index; original PGN text stays on disk.'}),
        h('pre',{text:JSON.stringify(state.filters,null,2)}),
        ...data.sample.map(g=>h('p',{text:g.white+' — '+g.black+' · '+g.date})),
        h('div.dialog-actions',[button('Cancel',close),button('Delete '+data.total+' games',async()=>{const r=await api('games/delete-confirm',{token:data.token});close();App.toast(r.deleted+' games removed');state.offset=0;await reload();},'danger')]));
    });
  }
  async function importHistory(){
    if(state.view!=='imports')return;
    const data=await api('import/history');
    let panel=content.querySelector('.import-history');
    if(!panel){panel=h('section.card.card-pad.import-history');}content.append(panel);
    panel.replaceChildren(h('h2',{text:'Recent imports'}),h('p.muted',{text:'Undo removes only games added by that import, including partially completed imports. Duplicates already in your library are preserved.'}),
      ...data.batches.filter(b=>b.games||b.undone).map(b=>h('div.context-item',[h('span',{text:b.label+' · '+new Date(b.created_at*1000).toLocaleString()+' · '+b.games+' games'}),
        ...(b.games?[button('Undo import',async()=>{if(!confirm('Remove the '+b.games+' games added by this import?'))return;await api('import/undo',{batch_id:b.id});await importHistory();})]:[h('span',{text:' · Undone'})])])),button('Refresh import history',importHistory));
  }
  /* reserve() is the room the rest of the row needs, so the board can never be dragged
     wide enough to squeeze its own side panels off the screen. */
  function resizeBoard(holder,preference='boardSize',reserve){
    const handle=h('button.board-resize',{type:'button',text:'◢',title:'Drag to resize board','aria-label':'Resize board'});
    holder.append(handle);holder.style.position='relative';
    const room=reserve||(()=>window.innerWidth>1400?550:window.innerWidth>950?300:0);
    const gridOf=()=>holder.closest('.analysis-grid,.opening-grid,.computer-grid');
    /* Measure and store the grid column, not the holder: where the board sits inside a
       padded card the two differ, and saving the inner width shrinks it on every visit. */
    const column=()=>{const grid=gridOf();return (grid&&parseFloat(getComputedStyle(grid).gridTemplateColumns))||holder.getBoundingClientRect().width;};
    let applied=0;
    const apply=width=>{const grid=gridOf();if(!grid)return;const max=Math.max(260,Math.min(1000,grid.getBoundingClientRect().width-room()));applied=Math.max(260,Math.min(max,width));grid.style.setProperty('--board-size',applied+'px');};
    if(state.prefs[preference])apply(state.prefs[preference]);
    handle.addEventListener('pointerdown',e=>{e.preventDefault();handle.setPointerCapture(e.pointerId);const x=e.clientX,width=column();
      const move=e=>apply(width+e.clientX-x);
      const end=act(async()=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',end);handle.removeEventListener('pointercancel',end);state.prefs[preference]=applied||column();await savePrefs();});
      handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',end);handle.addEventListener('pointercancel',end);
    });
  }
  function boardEditor(){modal('Board editor',(body,close)=>{
    let map=new Chess(state.node.fenAfter).piecesMap();
    const holder=h('div.board-holder',{style:{width:'min(400px,100%)',margin:'auto'}}),b=new Board(holder,{viewOnly:true});
    const piece=select([['','Erase'],...['w','b'].flatMap(c=>['k','q','r','b','n','p'].map(t=>[c+t,(c==='w'?'White ':'Black ')+({k:'king',q:'queen',r:'rook',b:'bishop',n:'knight',p:'pawn'}[t])]))],'wk');
    const fenInput=h('input',{value:state.node.fenAfter}),turn=select([['w','White'],['b','Black']],state.node.fenAfter.split(' ')[1]),castling=h('input',{value:state.node.fenAfter.split(' ')[2]}),ep=h('input',{value:state.node.fenAfter.split(' ')[3]});
    function sync(){const ranks=[];for(let r=8;r>=1;r--){let row='',empty=0;for(const f of 'abcdefgh'){const p=map[f+r];if(!p){empty++;continue;}if(empty){row+=empty;empty=0;}row+=p.color==='w'?p.type.toUpperCase():p.type;}if(empty)row+=empty;ranks.push(row);}fenInput.value=ranks.join('/')+' '+turn.value+' '+(castling.value||'-')+' '+(ep.value||'-')+' 0 1';b.setPieces(map);}
    holder.addEventListener('click',e=>{const square=b._keyAt(e);if(!square)return;if(piece.value)map[square]={color:piece.value[0],type:piece.value[1]};else delete map[square];sync();});
    for(const control of [turn,castling,ep])control.addEventListener('change',sync);
    body.append(h('p',{text:'Choose a piece and click squares, or paste a FEN. Applying creates a new study.'}),field('Piece',piece),holder,field('Side to move',turn),field('Castling rights (KQkq or -)',castling),field('En passant square (or -)',ep),field('FEN',fenInput),
      h('div.toolbar',[button('Clear board',()=>{map={};castling.value='-';ep.value='-';sync();}),button('Starting position',()=>{map=new Chess().piecesMap();turn.value='w';castling.value='KQkq';ep.value='-';sync();})]),
      h('div.dialog-actions',[button('Cancel',close),button('Apply position',()=>{
        const fen=readFen(fenInput.value);
        if(state.dirty&&!confirm('Discard unsaved analysis and use this position?'))return;
        state.selected=null;state.parsed=PGN.parse('[Event "Edited position"]\n[White "White"]\n[Black "Black"]\n[SetUp "1"]\n[FEN "'+fen+'"]\n[Result "*"]\n\n*');state.node=state.parsed.root;state.dirty=true;close();go('analysis');
      },'primary')]));b.setPieces(map);
  });}
  // A FEN as people actually paste it: copied from a site that drops the two move
  // counters, with stray spaces, or with castling rights the pieces no longer allow.
  // Those are repaired; a position that cannot arise at all is refused with the reason.
  function readFen(text){
    const parts=String(text||'').trim().split(/\s+/),ranks=(parts[0]||'').split('/');
    if(parts.length<2||parts.length>6||ranks.length!==8||ranks.some(r=>!/^[prnbqkPRNBQK1-8]+$/.test(r)||[...r].reduce((n,c)=>n+(Number(c)||1),0)!==8)||!/^[wb]$/.test(parts[1]))
      throw new Error('That is not a FEN. It should look like: rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1');
    let [placement,turn,castling='-',ep='-',half='0',full='1']=parts;
    if((placement.match(/K/g)||[]).length!==1||(placement.match(/k/g)||[]).length!==1)throw new Error('A position needs exactly one king of each colour.');
    if(/[pP]/.test(ranks[0]+ranks[7]))throw new Error('Pawns cannot stand on the first or eighth rank.');
    if(!/^(-|[KQkq]{1,4})$/.test(castling))throw new Error('Castling rights should be some of KQkq, or -.');
    const pieces=new Chess(placement+' w - - 0 1').piecesMap(),at=(sq,code)=>{const p=pieces[sq];return !!p&&p.color+p.type===code;};
    // A right the pieces no longer allow would have the engine castle through thin air.
    const allowed={K:at('e1','wk')&&at('h1','wr'),Q:at('e1','wk')&&at('a1','wr'),k:at('e8','bk')&&at('h8','br'),q:at('e8','bk')&&at('a8','br')};
    castling=['K','Q','k','q'].filter(c=>castling.includes(c)&&allowed[c]).join('')||'-';
    if(!/^(-|[a-h][36])$/.test(ep)||(ep!=='-'&&ep[1]!==(turn==='w'?'6':'3')))ep='-';
    if(!/^\d+$/.test(half))half='0';
    if(!/^[1-9]\d*$/.test(full))full='1';
    const fen=[placement,turn,castling,ep,half,full].join(' '),g=new Chess(fen);
    if(g.kingAttacked(turn==='w'?'b':'w'))throw new Error('The side that just moved is in check, so this position cannot arise.');
    return fen;
  }
  function filterDialog(reload){modal('Find the games that matter',(body,close)=>{
    const f=state.filters,inputs={};
    function text(key,label,extra){const hint={white:'player',black:'player',event:'event',site:'site',annotator:'annotator',team:'team',source_title:'source_title',variation:'variation',tag:'tag'}[key];
      const el=h('input',Object.assign({value:f[key]||''},hint?{'data-suggest':hint,autocomplete:'off'}:{},extra||{}));inputs[key]=el;return field(label,el);}
    const player=h('input',{value:f.player||f.white||f.black||'',placeholder:'Fischer','data-suggest':'player',autocomplete:'off'});
    const colour=colourSelect(f.white?'white':f.black?'black':'');
    const outcome=outcomeSelect(f.outcome);
    const result=select([['','Any result'],'1-0','0-1','1/2-1/2','*'],f.result||'');
    const eco=h('input',{value:f.eco||'',placeholder:'E60','aria-label':'ECO from'}),ecoEnd=h('input',{value:f.eco_to||'',placeholder:'E99','aria-label':'ECO through'});
    const picker=openingPicker(hit=>{if(hit.eco_from){eco.value=hit.eco_from;ecoEnd.value=hit.eco_to||hit.eco_from;}},f.opening);
    body.append(h('p.muted',{text:'Every field narrows the same search. Colour and outcome are read from the player you name, and choosing an opening fills in the ECO range it covers in your library.'}),
      field('Player',player),h('div.toolbar',[field('Colour',colour),field('Outcome',outcome),field('Result',result)]),
      field('Opening',picker.input),picker.list,
      h('div.toolbar',[field('ECO from',eco),field('ECO through',ecoEnd)]),
      h('div.toolbar',[text('min_elo','Minimum rating',{type:'number',min:0}),text('max_elo','Maximum rating',{type:'number',min:0})]),
      text('white','White player (independent)'),text('black','Black player (independent)'),
      text('event','Tournament / event'),text('site','Site / city'),text('round','Round'),text('annotator','Annotator'),text('termination','Termination'),text('source','Import source'),text('year','Year'),
      h('div.eyebrow',{text:'ChessBase tags'}),
      h('p.muted',{text:'Written by ChessBase and other database software. Team, title and FIDE ID match either player. Games from files without these tags are simply not matched by them.'}),
      h('div.toolbar',[text('team','Team / club'),text('title','Player title, e.g. GM'),text('fide_id','FIDE ID')]),
      h('div.toolbar',[text('event_type','Event type, e.g. swiss'),text('source_title','Source publication')]),
      text('variation','Variation name'),
      h('div.toolbar',[text('event_date_from','Tournament began on or after',{type:'date'}),text('event_date_to','Tournament began on or before',{type:'date'})]),
      h('div.toolbar',[text('date_from','Played on or after',{type:'date'}),text('date_to','Played on or before',{type:'date'})]),
      h('div.toolbar',[text('white_min_elo','White rating minimum',{type:'number',min:0}),text('white_max_elo','White rating maximum',{type:'number',min:0}),text('black_min_elo','Black rating minimum',{type:'number',min:0}),text('black_max_elo','Black rating maximum',{type:'number',min:0})]),
      field('Annotations',inputs.annotated=select([['','Any game'],['1','Annotated games'],['0','Unannotated games']],f.annotated||'')),
      field('Study category',inputs.category=select([['','Any category'],...LibraryTools.categories],f.category||'')),
      h('div.toolbar',[text('min_length','Minimum plies',{type:'number',min:0}),text('max_length','Maximum plies',{type:'number',min:0})]),
      text('tag','Tag'),
      h('div.toolbar',[text('added_from','Added on or after',{type:'date'}),text('added_to','Added on or before',{type:'date'})]),
      text('position','Position FEN (indexed positions)'),
      text('material','Material, e.g. KRPP v KRP (indexed games, either colour)'),
      field('Time control',inputs.speed=select([['','Any time control'],['ultrabullet,bullet','Bullet'],['blitz','Blitz'],['rapid','Rapid'],['classical','Classical'],['correspondence','Correspondence']],f.speed||'')),
      h('div.dialog-actions',[
        button('Clear all fields',()=>{state.filters={};state.offset=0;close();go('database');}),
        button('Cancel',close),
        button('Apply',()=>{
          const next={};
          for(const [key,el] of Object.entries(inputs))if(String(el.value).trim())next[key]=String(el.value).trim();
          if(player.value.trim())next[colour.value||'player']=player.value.trim();
          if(picker.input.value.trim())next.opening=picker.input.value.trim();
          if(eco.value.trim())next.eco=eco.value.trim().toUpperCase();
          if(ecoEnd.value.trim())next.eco_to=ecoEnd.value.trim().toUpperCase();
          if(result.value)next.result=result.value;
          if(outcome.value)next.outcome=outcome.value;
          for(const keep of ['collection','q','sort','kind'])if(f[keep]!==undefined)next[keep]=f[keep];
          state.filters=next;state.offset=0;close();return reload();},'primary')]));
  });}
  function applyPrefs() {
    Board.setPieceSet(state.prefs.pieceSet||'cburnett');
    for(const b of [board,preview,App.board])if(b)b.refreshPieceArt();
    document.body.classList.toggle('dark-theme',state.prefs.darkMode===true);
    document.body.classList.toggle('color-lines',state.prefs.colorLines===true);
    const p=state.prefs, colors=themes[p.theme]||themes.Sage;
    document.documentElement.style.setProperty('--light-sq',p.light||colors[0]);
    document.documentElement.style.setProperty('--dark-sq',p.dark||colors[1]);
    ['wood','slate','outline'].forEach(v=>document.body.classList.toggle('piece-'+v,p.pieces===v));
    document.body.classList.toggle('theme-coordinates-off',p.coordinates===false);
    const duration=p.animate===false?0:Math.max(80,Math.min(600,Number(p.animationMs)||200));document.documentElement.style.setProperty('--anim',duration+'ms');
    for(const b of [board,preview,App.board])if(b){b.setOrientation(b===board?(activeBoard().orientation||p.orientation||'w'):(p.orientation||'w'));b.opts.animationMs=duration;b.container.querySelector('.cg-wrap').style.setProperty('--anim',b.opts.animationMs+'ms');}
  }
  async function savePrefs() {ChessSounds.configure(state.prefs);applyPrefs();await api('settings/appearance',{value:JSON.stringify(state.prefs)},'PUT');}
  function serialize(parsed) {harvestCommands(parsed);
    // Harvested commands ride back into the same comment they were lifted from.
    function comment(n){const body=[...shapeCommands(n),...(n.commands||[]),n.comment||''].join(' ').trim();
      return (n.nags.length?' '+n.nags.join(' '):'')+(body?' {'+body.replace(/[{}]/g,'')+'}':'');}
    function token(n){const fen=n.parent.fenAfter.split(' ');return fen[5]+(fen[1]==='w'?'. ':'... ')+n.san+comment(n);}
    function branch(parent){if(!parent.children.length)return '';const first=parent.children[0];return token(first)+' '+parent.children.slice(1).map(n=>'('+token(n)+' '+branch(n)+')').join(' ')+' '+branch(first);}
    const esc=s=>String(s).replace(/\\/g,'\\\\').replace(/"/g,'\\"');
    return Object.entries(parsed.headers).map(([k,v])=>'['+k+' "'+esc(v)+'"]').join('\n')+'\n\n'+comment(parsed.root)+' '+branch(parsed.root)+' '+(parsed.headers.Result||'*')+'\n';
  }
  function newGame() {state.selected=null;state.parsed=PGN.parse('[Event "Study"]\n[White "White"]\n[Black "Black"]\n[Result "*"]\n\n*');state.node=state.parsed.root;state.dirty=false;activeBoard();}
  // A fresh board holding one position, for a line that belongs to no saved game.
  function analyzeFen(fen,moves,opts={}){
    stashBoard();state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);
    state.parsed=PGN.parse('[Event "Opening exploration"]\n[White "White"]\n[Black "Black"]\n[SetUp "1"]\n[FEN "'+fen+'"]\n[Result "*"]\n\n*');
    const g=new Chess(fen);let at=state.parsed.root;
    for(const text of moves||[]){const moved=g.move(text);if(!moved)break;const n={san:moved.san,move:moved,parent:at,children:[],fenAfter:g.fen(),comment:null,nags:[],ply:at.ply+1};at.children.push(n);at=n;}
    const tab=activeBoard();if(opts.repertoire)tab.repertoire=opts.repertoire;if(opts.orientation)tab.orientation=opts.orientation;if(opts.label)tab.label=opts.label;
    state.node=opts.atEnd?at:state.parsed.root;state.selected=null;state.dirty=true;stashBoard();return go('analysis');
  }
  // Any position can be a game against Stockfish: a line to test, or a lost one to defend.
  function sparFrom(fen){
    const g=new Chess(fen);if(g.isCheckmate()||g.isDraw())throw new Error('The game is already over in this position.');
    modal('Play from this position',(body,close)=>{
      const side=select([['w','White'],['b','Black']],fen.split(' ')[1]),level=select(Array.from({length:11},(_,i)=>[String(i+1),'Level '+(i+1)]),String(ComputerPlay.level()));
      body.append(h('p.muted',{text:(fen.split(' ')[1]==='w'?'White':'Black')+' is to move. Stockfish plays the other side, and you can start again from here as often as you like.'}),field('Play as',side),field('Computer level',level),
        h('div.dialog-actions',[button('Cancel',close),button('Start',()=>{
          if(ComputerPlay.playing()&&!confirm('This replaces the game you are playing against the computer. Save that one first if you want to keep it.'))return;
          ComputerPlay.begin(fen,side.value,Number(level.value));close();return go('computer');},'primary')]));});
  }
  // A pasted FEN. Like opening a game, it takes over a tab with nothing in it and
  // leaves one holding work alone. A bare position has nothing to lose, so it is not
  // marked unsaved until a move is made from it.
  function pasteFen(text){
    const fen=readFen(text),current=activeBoard();stashBoard();
    if(current.selected||current.dirty||current.parsed?.root.children.length){state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);}
    state.parsed=PGN.parse('[Event "Position analysis"]\n[White "White"]\n[Black "Black"]\n[SetUp "1"]\n[FEN "'+fen+'"]\n[Result "*"]\n\n*');
    state.node=state.parsed.root;state.selected=null;state.dirty=false;stashBoard();return go('analysis');
  }
  const looksLikeFen=text=>/^\s*[pnbrqkPNBRQK1-8]{1,8}(\/[pnbrqkPNBRQK1-8]{1,8}){7}\s+[wb]\b/.test(text||'');
  async function openGame(id,ply) {
    const {game}=await api('games/'+id);const parsed=PGN.parse(game.pgn);
    if(parsed.errors.length)throw new Error('This PGN contains unrecognized moves: '+parsed.errors.slice(0,5).join(', '));
    // A tab already holding work of its own steps aside; an untouched one is reused.
    const current=activeBoard();stashBoard();
    if(current.selected||current.dirty||current.parsed?.root.children.length)state.boards.splice(++state.boardIndex,0,makeBoard());
    // The opening is named in the library index; the PGN on disk often has no tag for it,
    // and without this the analysis board would believe the game has no opening at all.
    if(!parsed.headers.Opening&&game.opening)parsed.headers.Opening=game.opening;
    if(!parsed.headers.ECO&&game.eco)parsed.headers.ECO=game.eco;
    state.selected=game;state.parsed=parsed;state.dirty=false;
    // A report points at one position in the game. Landing on move one and asking the
    // reader to find it again would waste the only thing the report knew.
    if(/^(white|black)$/i.test(parsed.headers.Orientation||''))activeBoard().orientation=parsed.headers.Orientation[0].toLowerCase()==='b'?'b':'w';
    state.node=parsed.root;
    if(ply>0){let node=parsed.root;for(let i=0;i<ply&&node.children.length;i++)node=node.children[0];state.node=node;}
    stashBoard();
    await go('analysis');
  }
  /* ---------- analysis boards ---------- */
  // Every analysis tab owns its game and its own panel arrangement. Only one arrangement
  // is remembered for new tabs: the board closed last, or board one when the app exits
  // with several open.
  const PANELS=[['notation','Notation'],['engine','Engine'],['tags','Game tags'],
    ['context','Position context'],['tablebase','Endgame tablebase'],['books','Books'],['openingbook','Opening book']];
  const DEFAULT_LAYOUT={main:['engine','notation'],side:['context','tablebase','tags','books','openingbook'],hidden:['books','openingbook']};
  let boardSeq=0;
  function normalizeLayout(saved){
    const source=saved&&typeof saved==='object'?saved:DEFAULT_LAYOUT;
    const layout={main:[],side:[],hidden:[],wide:[...(source.wide||[])].filter(id=>PANELS.some(p=>p[0]===id)),heights:{...(source.heights||{})},cols:{...(source.cols||{})}},placed=new Set();
    for(const dock of ['main','side'])for(const id of Array.isArray(source[dock])?source[dock]:[])
      if(PANELS.some(p=>p[0]===id)&&!placed.has(id)){placed.add(id);layout[dock].push(id);}
    // A panel a later version adds joins the dock it was designed for rather than vanishing.
    for(const [id] of PANELS)if(!placed.has(id))layout[DEFAULT_LAYOUT.main.includes(id)?'main':'side'].push(id);
    layout.hidden=(Array.isArray(source.hidden)?source.hidden:[]).filter(id=>PANELS.some(p=>p[0]===id));
    for(const id of ['books','openingbook'])if(!placed.has(id)&&!layout.hidden.includes(id))layout.hidden.push(id);
    return layout;
  }
  function makeBoard(){return {id:++boardSeq,parsed:null,node:null,selected:null,dirty:false,orientation:state.prefs.orientation||'w',layout:normalizeLayout(state.prefs.analysisLayout)};}
  function activeBoard(){if(!state.boards.length){state.boards.push(makeBoard());state.boardIndex=0;}
    state.boardIndex=Math.max(0,Math.min(state.boardIndex,state.boards.length-1));return state.boards[state.boardIndex];}
  function stashBoard(){const b=activeBoard();b.parsed=state.parsed;b.node=state.node;b.selected=state.selected;b.dirty=state.dirty;}
  function adoptBoard(index){state.boardIndex=index;const b=activeBoard();
    state.selected=b.selected;state.dirty=b.dirty;
    if(b.parsed){state.parsed=b.parsed;state.node=b.node||b.parsed.root;}else newGame();}
  function boardTitle(b){if(b.label)return b.label;const white=b.parsed?.headers?.White,black=b.parsed?.headers?.Black;
    return white&&white!=='White'?white+' — '+black:'New study';}
  async function closeBoard(index){
    if(index===state.boardIndex)stashBoard();
    const b=state.boards[index];
    if(b.dirty&&!confirm('Discard unsaved changes to '+boardTitle(b)+'?'))return;
    state.prefs.analysisLayout=b.layout;                 // the board closed last is the one remembered
    state.boards.splice(index,1);
    if(!state.boards.length)state.boards.push(makeBoard());
    adoptBoard(index<state.boardIndex?state.boardIndex-1:Math.min(state.boardIndex,state.boards.length-1));
    await savePrefs();
    await go('analysis');
  }
  function boardTabs(){
    const strip=h('div.board-tabs',{role:'tablist','aria-label':'Analysis boards'});
    state.boards.forEach((b,index)=>{
      const title=boardTitle(b);
      const label=h('button.tab-label',{type:'button',role:'tab','aria-selected':String(index===state.boardIndex),text:title+(b.dirty?' *':''),
          title:'Double-click to rename',
          onclick:act(async()=>{if(index===state.boardIndex)return;stashBoard();adoptBoard(index);await go('analysis');}),
          ondblclick:e=>{e.preventDefault();renameTab(strip,index);}});
      const tab=h('div.board-tab'+(index===state.boardIndex?'.active':''),[label]);
      if(state.boards.length>1)tab.append(h('button.tab-close',{type:'button',text:'✕',title:'Close this board','aria-label':'Close '+title,onclick:act(()=>closeBoard(index))}));
      strip.append(tab);
    });
    strip.append(h('button.tab-new',{type:'button',text:'＋',title:'Open another analysis board','aria-label':'New analysis board',onclick:act(newBoard)}));
    return strip;
  }
  // The name is the tab's own: it outlives the game in it being saved or renamed, and
  // clearing it hands the tab back to naming itself after the players.
  function renameTab(strip,index){
    const b=state.boards[index],label=strip.querySelectorAll('.tab-label')[index];
    if(!b||!label)return;
    let done=false;
    const input=h('input.tab-rename',{value:b.label||boardTitle(b),'aria-label':'Board name',maxlength:60,spellcheck:'false'});
    const finish=keep=>{if(done)return;done=true;
      if(keep){const name=input.value.trim();if(name)b.label=name;else delete b.label;}
      const fresh=boardTabs();(input.isConnected?input.closest('.board-tabs'):strip).replaceWith(fresh);
      fresh.querySelectorAll('.tab-label')[index]?.focus();};
    input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();finish(true);}else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();finish(false);}});
    input.addEventListener('blur',()=>finish(true));
    label.replaceWith(input);input.focus();input.select();
  }
  function renameActiveTab(){const strip=content.querySelector('.board-tabs');if(strip)renameTab(strip,state.boardIndex);}
  function newBoard(){stashBoard();state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);return go('analysis');}
  const lastIn={};
  function showNav(view){
    const group=groupOf(view);lastIn[group]=view;
    groups.querySelectorAll('button').forEach(b=>{const on=b.dataset.group===group;b.classList.toggle('active',on);b.setAttribute('aria-current',on?'true':'false');});
    nav.replaceChildren(...modules.filter(m=>group&&m[2]===group).map(([id,title])=>{const b=h('button'+(id===view?'.active':''),{type:'button',text:title,'aria-current':id===view?'page':'false',onclick:act(()=>go(id))});b.dataset.view=id;return b;}));
    nav.hidden=!group;
  }
  // Every page gets an element of its own, so one still waiting for the server after you
  // have moved on finishes in a page nobody is looking at.
  function freshPage(view){const next=h('div.desk-body');next.dataset.view=view;content.replaceWith(next);content=next;}
  async function go(view) {
    if(state.analysisCleanup){state.analysisCleanup();state.analysisCleanup=null;}
    clearInterval(poll);clearTimeout(liveTimer);const ticket=++state.route;state.view=view;
    document.body.classList.toggle('training',view==='training');if(view!=='books')document.body.classList.remove('reader-window');document.getElementById('trainer').hidden=view!=='training';
    showNav(view);
    if(view==='training'){App.go(App.current?App.current.id:App.levels[0].id);return;}
    if(App.cleanup){App.cleanup();App.cleanup=null;App.peek.end();}
    location.hash='workspace/'+view;
    // The board needs nothing from the server to be drawn, so changing boards is immediate.
    if(view==='analysis'&&state.studyRoot!==undefined){
      refreshMeta().catch(()=>{});freshPage(view);
      try{await analysis();Guide.arrived(view);}catch(err){content.replaceChildren(h('div.view-error',[h('h2',{text:'Could not open this board'}),h('p.error-message',{text:err.message}),button('Try again',()=>go(view))]));}
      return;
    }
    // The old view stays up until the new one can be drawn, but it is no longer live: its
    // controls belong to a page being left. A loading line appears only if this is slow.
    content.inert=true;
    const slow=setTimeout(()=>{if(ticket===state.route)content.replaceChildren(h('p.muted',{text:'Opening your workspace…'}));},200);
    try {try{await refreshMeta();}finally{clearTimeout(slow);}if(ticket!==state.route)return;freshPage(view);
      await ({computer:()=>{state.analysisCleanup=ComputerPlay.mount(content,{h,button,field,select,api,heading,resizeBoard,promote:choose=>modal('Promote pawn',(body,close)=>body.append(h('div.toolbar',['q','r','b','n'].map(p=>button(p.toUpperCase(),()=>{close();choose(p);}))))),analyze:pgn=>{stashBoard();state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);state.parsed=PGN.parse(pgn);state.node=state.parsed.root;state.selected=null;state.dirty=true;stashBoard();return go('analysis');}});},scouting:()=>ScoutingView(content,{h,button,field,select,api,heading,openGame,go,card,empty,analyzeFen,
        // Hand the freshly built prep collection to the explorer instead of making
        // the reader find it in a drop-down again.
        openExplorer}),database:database,analysis:analysis,repertoire:repertoires,masters:masters,imports:imports,studies:studies,tactics:tactics,settings:settings,books:()=>BooksView.mount(content,shared()),home:()=>Home.mount(content,shared()),progress:()=>Home.progress(content,shared()),help:()=>Guide.help(content),positions:()=>PositionSearch.page(content,shared()),setup:()=>Setup.page(content,shared()),lesson:()=>CoachRoom.mount(content,shared()),plan:()=>TrainingPlan.page(content,shared()),concepts:()=>ConceptsView.mount(content,shared()),endgames:()=>EndgamesView.mount(content,shared()),openingbook:()=>LibraryTools.openingView(content)}[view]||(()=>Home.mount(content,shared())))();
    }catch(err){if(ticket===state.route)content.inert=false;if(ticket===state.route)content.replaceChildren(h('div.view-error',[h('h2',{text:'Could not open this view'}),h('p.error-message',{text:err.message}),button('Try again',()=>go(view))]));}
    if(ticket===state.route)Guide.arrived(view);
  }
  // What a page in a file of its own needs from here.
  const openExplorer=prefill=>{state.explorerPrefill=prefill||null;return go('openingbook');};
  function openPgn(pgn){stashBoard();const b=activeBoard();if(b.selected||b.dirty||b.parsed?.root.children.length)state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);
    state.parsed=PGN.parse(pgn);state.node=state.parsed.root;state.selected=null;state.dirty=false;stashBoard();return go('analysis');}
  const shared=()=>({h,api,button,select,field,act,state,modal,heading,link,card,empty,openGame,openExplorer,openPgn,analyzeFen,readFen,go,savePrefs,applyPrefs,refreshMeta,resizeBoard,modules,
    boardPgn:()=>serialize(state.parsed),promote:choosePromotion,lichessStudies,setPreview:b=>{preview=b;}});
  const database=()=>GamesView.mount(content,{h,api,button,select,field,act,state,modal,actions,heading,openGame,go,savePrefs,empty,kindLabel,KINDS,
    openingLabel,collectionCell,collectionNames,collectionsDialog,deleteMatching,refreshMeta,filterDialog,applyPrefs,download,
    setPreview:b=>{preview=b;},
    newStudy:()=>{if(state.dirty&&!confirm('Discard unsaved analysis?'))return;newGame();return go('analysis');}});
  // Back to where the game was played. Only the two sites themselves, whatever a file claims.
  function gameLink(t){
    for(const value of [t.ChapterURL,t.Link,t.Site,t.GameURL]){let url;try{url=new URL(value);}catch(err){continue;}
      const site=/^(www\.)?chess\.com$/.test(url.hostname)?'chess.com':/^(www\.)?lichess\.org$/.test(url.hostname)?'lichess':null;
      if(site&&url.protocol==='https:'&&url.pathname.length>1)return h('a.btn',{href:url.href,target:'_blank',rel:'noopener noreferrer',text:'Open on '+site});}
    return null;
  }
  async function analysis() {
    if(!state.parsed)newGame();
    stashBoard();
    const parsed=state.parsed, layout=activeBoard().layout;
    harvestCommands(parsed);
    const saveBtn=button(state.dirty?'Save changes *':'Save game',saveGame,'primary');
    const head=heading('','',[parsed.headers.White,parsed.headers.Black].join(' — '),[
      ...actions(saveBtn,[button('Add to repertoire',addToRepertoire,'quiet'),button('Panels',panelDialog,'quiet')],
        [['Board editor',boardEditor],['Rename board',renameActiveTab],['Export PGN',()=>download(serialize(parsed),'caissa-study.pgn')],...(gameLink(parsed.headers)?[gameLink(parsed.headers)]:[]),...(CoachRoom.running()?[['Open my lesson',()=>go('lesson')]]:[]),['Keyboard shortcuts',shortcuts],null,
         ['Reset board',()=>{if(state.dirty&&!confirm('Discard unsaved analysis and reset to the starting position?'))return;newGame();return go('analysis');},'danger']])]);
    // The tabs name the games, so they are the heading.
    head.classList.add('board-heading');head.firstChild.replaceWith(boardTabs());content.append(head);
    const holder=h('div.board-holder'),moves=h('div.move-tree'),engineBody=h('div',[h('p.muted',{style:{padding:'16px'},text:'Switch on Live analysis for the best lines here.'})]),contextBody=h('div.context-body');
    // Annotations belong to the game the moment they are typed; there is nothing to press.
    let commentTimer;
    const comment=h('textarea',{rows:3,placeholder:'What is the idea in this position?','aria-label':'Position comment',
      oninput:()=>{const target=state.node,text=comment.value.trim();if((target.comment||'')===text)return;target.comment=text||null;markDirty();renderMoves();},onblur:()=>{harvestCommands(parsed);comment.value=state.node.comment||'';renderMoves();board.setShapes(state.node.shapes||[]);}});
    const nag=select([['','No annotation'],['$1','! Good move'],['$2','? Mistake'],['$3','!! Brilliant'],['$4','?? Blunder'],['$5','!? Interesting'],['$6','?! Inaccuracy']],'',
      ()=>{state.node.nags=nag.value?[nag.value]:[];markDirty();renderMoves();});
    let contextTimer=null,contextDrawn=false;
    let live=false,evalRequest=0,contextRequest=0,liveId=null,livePoll=null,closed=false,latestLines=[],tbRequest=0;
    const resources=h('p.muted',{text:'Search and machine statistics appear during live analysis.'});
    const stats=h('div.engine-stats',{hidden:true});
    const arrows=h('input',{type:'checkbox',checked:state.prefs.bestArrows!==false,onchange:act(async()=>{state.prefs.bestArrows=arrows.checked;drawBest();await savePrefs();})});
    const colorLines=h('input',{type:'checkbox',checked:!!state.prefs.colorLines,onchange:act(async()=>{state.prefs.colorLines=colorLines.checked;await savePrefs();})});
    const liveBox=h('input',{type:'checkbox',onchange:()=>{live=liveBox.checked;if(live)evaluate();else stopLive();}});
    const pv=select(['1','2','3','4','5'],'3');
    const rowsBox=h('input',{type:'checkbox',checked:state.prefs.moveRows!==false,onchange:act(async()=>{state.prefs.moveRows=rowsBox.checked;renderMoves();await savePrefs();})});
    const contextTabs=h('div.context-tabs');['Library','Study','History','Facts'].forEach(t=>contextTabs.append(h('button',{text:t,onclick:()=>{state.context=t;renderContext();}})));
    const branches=h('div.branch-picker',{'aria-label':'Available continuations'});let branchIndex=0;
    const controls=h('div.board-navigation',[button('⏮',()=>jump(parsed.root)),button('←',()=>jump(state.node.parent||state.node)),button('→',()=>jump(state.node.children[branchIndex]||state.node)),button('⏭',()=>{let n=state.node;while(n.children.length)n=n.children[0];jump(n);}),button('Flip',flip)]);
    controls.querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-label',['First position','Previous move','Next move','Last move','Flip board'][i]));
    // The position's FEN, and the place to paste one: Enter analyzes what is typed here.
    const fen=h('input.fen-input',{spellcheck:'false',autocomplete:'off','aria-label':'Position FEN. Paste a FEN and press Enter to analyze it.',
      placeholder:'Paste a FEN and press Enter',onfocus:()=>fen.select(),
      onkeydown:e=>{if(e.key==='Escape'){fen.value=state.node.fenAfter;fen.blur();}},
      onblur:()=>{if(!fen.value.trim())fen.value=state.node.fenAfter;}});
    const fenForm=h('form.fen-form',{onsubmit:act(e=>{e.preventDefault();if(fen.value.trim()===state.node.fenAfter)return;return pasteFen(fen.value);})},
      [fen,h('button.btn',{type:'submit',text:'Analyze FEN',title:'Analyze the position in the FEN box'})]);
    const sanInput=h('input',{placeholder:'Enter a move, e.g. Nf3','aria-label':'Move in SAN'});
    const moveForm=h('form.toolbar',{onsubmit:act(e=>{e.preventDefault();play(sanInput.value);sanInput.value='';})},[sanInput,h('button.btn',{text:'Play move',type:'submit'})]);
    // Lichess' bar: White's share of the board, filled from White's side of it.
    const barFill=h('i'),barText=h('b'),evalBar=h('div.eval-bar',{role:'img','aria-label':'Evaluation'},[barFill,barText]);
    const headline=h('strong.engine-score',{text:'–'}),depthNote=h('span.muted.engine-depth');
    const progress=h('p.status-message.review-progress',{hidden:true,role:'status'});
    let lesson=null,treeDirty=true;const moveButtons=new Map();
    const review=Review.panel({h,button,root:parsed.root,headers:parsed.headers,jump:n=>jump(n),annotate:()=>annotate(),learn:color=>startLesson(color)});
    const tablebaseBody=h('div.card-pad');const tablebaseToggle=h('input',{type:'checkbox',onchange:()=>renderTablebase()});

    /* ---------- dockable panels ---------- */
    const built={};
    function panel(id,title,body,actions){
      const head=h('div.card-head',[h('h2',{text:title}),h('div.toolbar.panel-actions',actions||[])]);
      const box=h('div.panel-body',[body]);
      const handle=h('button.panel-grip',{type:'button',title:'Drag to set the height','aria-label':'Resize '+title});
      built[id]={id,title,head,box,handle,node:h('section.card.panel',{'data-panel':id},[head,box,handle])};
    }
    panel('notation','Notation',h('div',[moves,branches,h('div.editor',[h('div.tool-group',[h('b',{text:'This move'}),nag]),field('Position comment',comment),h('div.toolbar.tool-group',[h('b',{text:'Variations'}),
      ...actions(button('Make main line',()=>{const n=state.node;if(!n.parent)return;const list=n.parent.children;list.splice(list.indexOf(n),1);list.unshift(n);markDirty();renderMoves();},'quiet'),
        [button('Expand all',()=>moves.querySelectorAll('details.variation').forEach(d=>d.open=true),'quiet'),
         button('Collapse all',()=>moves.querySelectorAll('details.variation').forEach(d=>d.open=false),'quiet')],
        [['Remove branch',()=>{const n=state.node;if(!n.parent)return;if(!confirm('Remove this move and everything following it in this branch?'))return;n.parent.children=n.parent.children.filter(c=>c!==n);state.node=n.parent;markDirty();render();},'danger']])])])]),[h('label.toolbar',[rowsBox,'Score sheet rows'])]);
    panel('engine','Engine',h('div',[h('div.engine-head',[h('label.live-switch',{title:'Keyboard: L'},[liveBox,h('span.switch-track',{'aria-hidden':'true'}),h('strong',{text:'Live analysis'})]),headline,depthNote]),
      engineBody,
      h('div.engine-options',[field('Lines',pv),h('label.toolbar',[arrows,'Best move arrows']),h('label.toolbar',[colorLines,'Color variations']),button('Analyze this position',evaluate,'quiet')]),
      h('details.engine-usage',[h('summary',{text:'Engine & system usage'}),stats,resources])]),[button('Annotate game',annotate)]);
    const tagsBody=h('div.tags-list');
    panel('tags','Game tags',h('div.card-pad',[tagsBody,h('div.toolbar',[button('Edit tags',editTags),button('Delete game',deleteGame,'danger')])]));
    panel('context','Position context',h('div',[contextTabs,contextBody]));
    panel('tablebase','Endgame tablebase',h('div',[h('label.toolbar.card-pad',[tablebaseToggle,'Show exact endgame results (online)']),tablebaseBody]));
    const reader=LibraryTools.pdfReader();panel('books','Books',reader.root);
    // Popularity arrows are the book's, drawn dashed so they never read as engine output.
    const openingBook=LibraryTools.openingPanel(()=>state.node.fenAfter,play,
      // The panel is built before the board is, and asks to clear its arrows as the
      // layout is applied; there is nothing to clear until the board exists.
      shapes=>{if(board)board.setShapes(layout.hidden.includes('openingbook')?[]:shapes,{book:true});});
    panel('openingbook','Opening book',h('div',[openingBook.root,PositionSearch.strip(shared(),'My games covers only the ones that can.')]));
    const tablebaseCard=built.tablebase.node;
    const dockMain=h('div.dock.dock-main'),dockSide=h('div.dock.dock-side'),dockWide=h('div.dock.dock-wide');
    const splitter=h('div.dock-splitter',{title:'Drag to divide the two columns'});
    const strip=(color)=>h('div.player-strip',{'data-side':color},[h('i.side-'+color),h('b',{text:parsed.headers[color==='w'?'White':'Black']||(color==='w'?'White':'Black')}),h('span.muted',{text:parsed.headers[color==='w'?'WhiteElo':'BlackElo']||''}),h('span.strip-clock')]);
    const strips={w:strip('w'),b:strip('b')},above=h('div'),below=h('div');
    const grid=h('div.analysis-grid',[h('div.analysis-board',[above,h('div.board-and-bar',[evalBar,holder]),below,controls,review.root,progress,
      h('details.board-tools',{open:true},[h('summary',{text:'Position tools'}),h('div.toolbar',[moveForm,button('Games with this position',()=>{state.filters={position:state.node.fenAfter,kind:''};return go('database');}),button('Play from here',()=>sparFrom(state.node.fenAfter)),button('Copy FEN',async()=>{await navigator.clipboard.writeText(state.node.fenAfter);App.toast('FEN copied');}),button('Clear arrows',()=>{board.setShapes([]);if(state.node.shapes){state.node.shapes=undefined;markDirty();renderMoves();}})]),fenForm])]),
      h('div.analysis-panels',[dockWide,h('div.dock-columns',[dockMain,splitter,dockSide])])]);
    content.append(grid);
    function panelControls(id){
      const where=layout.main.includes(id)?'main':'side',list=layout.wide.includes(id)?layout.wide:layout[where],at=list.indexOf(id),title=built[id].title;
      const step=delta=>{const to=at+delta;if(to<0||to>=list.length)return;list.splice(at,1);list.splice(to,0,id);applyLayout();};
      return h('div.toolbar.panel-controls',[h('button.panel-btn',{type:'button',text:layout.wide.includes(id)?'↙':'↔',title:'Toggle full width','aria-label':'Span '+title+' across both columns',onclick:()=>{layout.wide=layout.wide.includes(id)?layout.wide.filter(x=>x!==id):[...layout.wide,id];applyLayout();}}),
        h('button.panel-btn',{type:'button',text:'▲',title:'Move up','aria-label':'Move '+title+' up',onclick:()=>step(-1)}),
        h('button.panel-btn',{type:'button',text:'▼',title:'Move down','aria-label':'Move '+title+' down',onclick:()=>step(1)}),
        h('button.panel-btn',{type:'button',text:where==='main'?'▶':'◀',title:where==='main'?'Send to the right column':'Send to the left column','aria-label':'Move '+title+' to the other column',
          onclick:()=>{layout.wide=layout.wide.filter(x=>x!==id);layout[where]=layout[where].filter(x=>x!==id);layout[where==='main'?'side':'main'].push(id);applyLayout();}}),
        h('button.panel-btn',{type:'button',text:'✕',title:'Hide this panel','aria-label':'Hide '+title,
          onclick:()=>{if(!layout.hidden.includes(id))layout.hidden.push(id);applyLayout();}})]);
    }
    function applyLayout(){if(!layout.hidden.includes('openingbook'))openingBook.refresh();else openingBook.clearArrows();dockWide.replaceChildren(...layout.wide.filter(id=>!layout.hidden.includes(id)).map(id=>built[id].node));
      for(const where of ['main','side']){
        const dock=where==='main'?dockMain:dockSide;
        dock.replaceChildren(...layout[where].filter(id=>!layout.hidden.includes(id)&&!layout.wide.includes(id)).map(id=>built[id].node));
      }
      for(const [id] of PANELS){
        const spot=built[id];
        spot.box.style.height=layout.heights[id]?layout.heights[id]+'px':'';
        const stale=spot.head.querySelector('.panel-controls');if(stale)stale.remove();
        if(!layout.hidden.includes(id))spot.head.append(panelControls(id));
      }
      // An emptied column collapses rather than leaving a gap the board cannot use.
      grid.style.setProperty('--dock-main',dockMain.children.length?(layout.cols.main||0.85)+'fr':'0fr');
      grid.style.setProperty('--dock-side',dockSide.children.length?(layout.cols.side||0.65)+'fr':'0fr');
      splitter.hidden=!(dockMain.children.length&&dockSide.children.length);
      const columns=splitter.parentElement;
      columns.dataset.columns=dockMain.children.length&&dockSide.children.length?'both':dockMain.children.length?'main':'side';
    }
    function panelDialog(){modal('Analysis panels',(body,close)=>{
      body.append(h('p.muted',{text:'Choose what this board shows. The arrows in each panel head reorder it or send it across to the other column, and the grip along its bottom edge sets its height. Every tab keeps its own arrangement; the tab you close last is the one remembered for new boards.'}));
      for(const [id,title] of PANELS){
        const box=h('input',{type:'checkbox',checked:!layout.hidden.includes(id),onchange:()=>{
          if(box.checked)layout.hidden=layout.hidden.filter(x=>x!==id);
          else if(!layout.hidden.includes(id))layout.hidden.push(id);
          applyLayout();if(id==='context')renderContext();}});
        body.append(field(title,box));
      }
      body.append(h('div.dialog-actions',[button('Reset arrangement',()=>{Object.assign(layout,normalizeLayout(null));applyLayout();close();}),button('Done',close,'primary')]));
    });}
    function bindGrip(id){
      const spot=built[id];
      spot.handle.addEventListener('pointerdown',event=>{event.preventDefault();spot.handle.setPointerCapture(event.pointerId);
        const startY=event.clientY,startHeight=spot.box.getBoundingClientRect().height;
        const move=ev=>{const next=Math.max(90,Math.round(startHeight+ev.clientY-startY));layout.heights[id]=next;spot.box.style.height=next+'px';};
        const end=()=>{spot.handle.removeEventListener('pointermove',move);spot.handle.removeEventListener('pointerup',end);spot.handle.removeEventListener('pointercancel',end);};
        spot.handle.addEventListener('pointermove',move);spot.handle.addEventListener('pointerup',end);spot.handle.addEventListener('pointercancel',end);});
    }
    for(const [id] of PANELS)bindGrip(id);
    splitter.addEventListener('pointerdown',event=>{event.preventDefault();splitter.setPointerCapture(event.pointerId);
      const startX=event.clientX,mainWidth=dockMain.getBoundingClientRect().width,total=mainWidth+dockSide.getBoundingClientRect().width;
      const move=ev=>{const next=Math.max(150,Math.min(total-150,mainWidth+ev.clientX-startX));
        layout.cols.main=Number((next/total*1.5).toFixed(3));layout.cols.side=Number(((total-next)/total*1.5).toFixed(3));
        grid.style.setProperty('--dock-main',layout.cols.main+'fr');grid.style.setProperty('--dock-side',layout.cols.side+'fr');};
      const end=()=>{splitter.removeEventListener('pointermove',move);splitter.removeEventListener('pointerup',end);splitter.removeEventListener('pointercancel',end);};
      splitter.addEventListener('pointermove',move);splitter.addEventListener('pointerup',end);splitter.addEventListener('pointercancel',end);});
    applyLayout();
    board=new Board(holder,{viewOnly:false,onShapes:shapes=>{
      const node=state.node;
      if(JSON.stringify(node.shapes||[])===JSON.stringify(shapes))return;
      node.shapes=shapes.length?shapes:undefined;
      markDirty();renderMoves();
    }});applyPrefs();resizeBoard(holder);placeStrips();
    let wheelAt=0;holder.addEventListener('wheel',e=>{e.preventDefault();if(!e.deltaY||Date.now()-wheelAt<100)return;wheelAt=Date.now();jump(e.deltaY>0?(state.node.children[0]||state.node):(state.node.parent||state.node));},{passive:false});
    pv.addEventListener('change',()=>{if(live)evaluate();});
    function markDirty(){treeDirty=true;state.dirty=true;activeBoard().dirty=true;saveBtn.textContent='Save changes *';}
    function placeStrips(){const top=board.opts.orientation==='w'?'b':'w';above.replaceChildren(strips[top]);below.replaceChildren(strips[top==='w'?'b':'w']);evalBar.classList.toggle('flipped',top==='w');}
    function flip(){board.toggleOrientation();activeBoard().orientation=board.opts.orientation;placeStrips();}
    function stopLive(){live=false;liveBox.checked=false;clearTimeout(liveTimer);clearTimeout(livePoll);++evalRequest;liveId=null;api('engine/live',null,'DELETE').catch(()=>{});}
    function shortcuts(){modal('Keyboard shortcuts',(body,close)=>body.append(h('dl.shortcut-list',[
      ['← →  or  J K','Previous and next move'],['↑ ↓','Choose between variations'],['Home End  or  0 $','Start and end of the game'],['Space','Play the engine’s best move'],
      ['L','Live analysis on or off'],['A','Best move arrows on or off'],['F','Flip the board'],['C','Write a comment'],['?','This list'],['Wheel on the board','Step through moves'],
      ['Right-drag  or  Shift-drag','Draw an arrow · Shift or Ctrl red · Alt blue · both yellow'],['Right-click a move','Promote, annotate, copy or delete it'],['Ctrl+V','Analyze a copied FEN']]
      .flatMap(([k,v])=>[h('dt',{text:k}),h('dd',{text:v})])),h('div.dialog-actions',[button('Close',close,'primary')])));}
    // The engine's view of this position: live if it is looking, stored if it has looked.
    function drawScore(){
      const node=state.node,line=latestLines[0],sign=node.fenAfter.split(' ')[1]==='w'?1:-1;
      const e=lesson?null:line?(line.mate!=null?{mate:line.mate*sign}:{cp:(line.cp||0)*sign}):Review.evalOf(node),win=Review.winPercent(e);
      evalBar.classList.toggle('unknown',win===null);
      if(win!==null){barFill.style.height=win+'%';evalBar.classList.toggle('black-ahead',win<50);barText.textContent=e.mate!=null?(e.mate===0?'#':'M'+Math.abs(e.mate)):Math.abs(e.cp/100).toFixed(1);}
      const text=e?evalLabel(e).replace('-','−'):'–';headline.textContent=e?.mate===0?'#':text;evalBar.setAttribute('aria-label',e?'Evaluation '+(Review.label(e)||'even'):'Not evaluated');
      depthNote.textContent=lesson?'':line?'depth '+line.depth:e?'stored':'';
      engineBody.classList.toggle('stale',!line&&!!engineBody.querySelector('.engine-line'));
    }
    function startLesson(color){
      if(live)stopLive();
      const back=state.node;
      const made=Review.lessons({h,button,api,board,root:parsed.root,color,jump:goTo,redraw:render,finish:()=>endLesson(back)});
      if(!made.count){App.toast('No mistakes to learn from');return;}
      lesson=made;grid.classList.add('learning');dockWide.before(made.root);
      board.setOrientation(color);placeStrips();made.start();
    }
    function endLesson(node){if(!lesson)return;lesson.root.remove();lesson=null;grid.classList.remove('learning');board.setOrientation(activeBoard().orientation||'w');placeStrips();state.node=node||state.node;render();}
    const PV_PLIES=20;                       // ten moves of it, or the whole line if shorter
    function addEngineLine(fromFen,sans,toEnd){
      const start=allNodes(parsed.root).find(n=>n.fenAfter===fromFen);
      if(!start)throw new Error('That position has left the board; analyze again to add this line.');
      const game=new Chess(fromFen);
      let node=start,first=null,added=0;
      for(const san of sans.slice(0,PV_PLIES)){
        const moved=game.move(san);
        if(!moved)break;
        let child=node.children.find(c=>c.san===moved.san);
        if(!child){child={san:moved.san,move:moved,parent:node,children:[],fenAfter:game.fen(),comment:null,nags:[],ply:node.ply+1};node.children.push(child);added++;}
        node=child;
        if(!first)first=child;
      }
      if(!first)throw new Error('This line has no moves to add.');
      if(added)markDirty();
      glance.hidden=true;
      if(toEnd)return jump(node);            // a move in the line was clicked: go where it leads
      App.toast(added?added+' moves added as a variation':'That line was already on the board');
      jump(first);                           // land on its first move so the arrows walk it
    }
    function jump(n){if(lesson)endLesson(n);if(n===state.node)return;goTo(n);}
    function goTo(n){state.node=n;branchIndex=0;render();}
    // Only the list scrolls: scrollIntoView would drag the page along with it.
    function keepInSight(el){if(!el)return;const a=el.getBoundingClientRect(),b=moves.getBoundingClientRect();if(a.top<b.top+30)moves.scrollTop-=b.top+30-a.top;else if(a.bottom>b.bottom-30)moves.scrollTop+=a.bottom-b.bottom+30;}
    // Stepping changes which move is current, not the moves. Redrawing a long, annotated
    // tree for that on every key press is what made it feel slow.
    function markCurrent(){
      moves.querySelector('button.current')?.classList.remove('current');moves.querySelector('[aria-current=step]')?.setAttribute('aria-current','false');
      const b=moveButtons.get(state.node);if(!b)return;
      for(let d=b.closest('details');d&&moves.contains(d);d=d.parentElement.closest('details'))d.open=true;
      b.classList.add('current');b.setAttribute('aria-current','step');keepInSight(b);
    }
    function play(input){if(lesson){lesson.attempt(input).catch(err=>App.toast(err.message));return;}const g=new Chess(state.node.fenAfter);const moved=g.move(input);if(!moved){ChessSounds.play('illegal').catch(()=>{});throw new Error('That move is not legal in this position.');}let n=state.node.children.find(c=>c.san===moved.san);if(!n){n={san:moved.san,move:moved,parent:state.node,children:[],fenAfter:g.fen(),comment:null,nags:[],ply:state.node.ply+1};state.node.children.push(n);markDirty();}jump(n);}
    // Two notations over the same tree: a running paragraph, or one row per move
    // number with the variations broken out between the rows. ctx carries the row
    // a line is currently filling; clearing it starts the next move on a fresh row.
    function renderBranches(){branches.replaceChildren(...state.node.children.map((n,i)=>h('button'+(i===branchIndex?'.active':''),{type:'button',text:(i===0?'Main · ':'Variation · ')+n.san,'aria-pressed':String(i===branchIndex),onclick:()=>jump(n)})));branches.hidden=!state.node.children.length;}
    function renderMoves(){renderBranches();treeDirty=false;moveButtons.clear();const rows=state.prefs.moveRows!==false,scroll=moves.scrollTop;moves.classList.toggle('by-move',rows);
      moves.replaceChildren(Notation.render({h,root:parsed.root,current:state.node,jump,rows,contextMenu:moveMenu,register:(n,b)=>{moveButtons.set(n,b);},nags:n=>n.nags.map(v=>NAG_SYMBOLS[v]||v).join(''),evalLabel}));
      moves.append(h('div.game-ending',[h('b',{text:parsed.headers.Result||'*'}),h('span.muted',{text:parsed.headers.Termination||''})]));
      if(!parsed.root.children.length)moves.append(h('p.muted',{text:'Move a piece or enter SAN to begin. Alternative moves become saved variations.'}));moves.scrollTop=scroll;keepInSight(moveButtons.get(state.node));}
    let openMenu=null;
    function moveMenu(node,event){
      openMenu?.remove();
      const label=Review.numbered(node);let variation=node;
      while(variation.parent&&variation.parent.children[0]===variation)variation=variation.parent;
      const menu=openMenu=h('div.move-menu',{popover:'manual',role:'dialog','aria-label':'Actions for '+label});
      const item=(text,run,cls)=>menu.append(h('button.menu-item'+(cls?'.'+cls:''),{type:'button',text,onclick:act(async()=>{menu.hidePopover();await run();})}));
      function remove(nodes,parent){
        const removed=new Set(nodes.flatMap(allNodes));
        parent.children=parent.children.filter(n=>!nodes.includes(n));
        if(removed.has(state.node))state.node=parent;
        markDirty();render();
      }
      menu.append(h('div.move-menu-title',{text:label}),h('div.glyph-row',[['$1','!','Good move'],['$2','?','Mistake'],['$3','!!','Brilliant'],['$4','??','Blunder'],['$5','!?','Interesting'],['$6','?!','Dubious']].map(([code,sign,name])=>
        h('button'+(node.nags.includes(code)?'.active':''),{type:'button',text:sign,title:name,'aria-label':name,onclick:()=>{menu.hidePopover();node.nags=node.nags.includes(code)?node.nags.filter(n=>n!==code):[code,...node.nags.filter(n=>!/^\$[1-6]$/.test(n))];markDirty();render();}}))));
      if(variation.parent){
        const list=variation.parent.children,to=(at)=>{list.splice(list.indexOf(variation),1);list.splice(at,0,variation);markDirty();render();};
        item('Promote variation',()=>to(list.indexOf(variation)-1));
        // The main line all the way up, not merely the first branch of a side line.
        item('Make this the main line',()=>{for(let n=node;n.parent;n=n.parent){const c=n.parent.children;c.splice(c.indexOf(n),1);c.unshift(n);}markDirty();render();});
      }
      item('Copy moves to here',async()=>{const path=PGN.pathTo(node);await navigator.clipboard.writeText(path.map((n,k)=>{const f=n.parent.fenAfter.split(' ');return (f[1]==='w'?f[5]+'. ':k?'':f[5]+'... ')+n.san;}).join(' '));App.toast('Moves copied');});
      menu.append(h('hr.menu-rule'));
      item('Delete move and continuation ('+allNodes(node).length+' moves)',()=>remove([node],node.parent),'danger');
      if(node.children.length)item('Delete following moves only ('+node.children.reduce((total,n)=>total+allNodes(n).length,0)+' moves)',()=>remove([...node.children],node),'danger');
      if(variation.parent)item('Delete entire variation ('+allNodes(variation).length+' moves)',()=>remove([variation],variation.parent),'danger');
      item('Cancel',()=>{});
      // Closed by hand: a Mac opens this on the press, and an automatic popover would take
      // the release of that same press as a click elsewhere and shut at once.
      const outside=e=>{if(e.type==='keydown'?e.key==='Escape':!menu.contains(e.target))menu.hidePopover();};
      document.addEventListener('pointerdown',outside,true);document.addEventListener('keydown',outside,true);
      menu.addEventListener('toggle',e=>{if(e.newState==='closed'){document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',outside,true);menu.remove();}});
      document.body.append(menu);menu.showPopover();
      const box=menu.getBoundingClientRect(),target=moveButtons.get(node)?.getBoundingClientRect(),x=event?.clientX||target?.left||0,y=event?.clientY||target?.bottom||0;
      menu.style.left=Math.max(8,Math.min(x,innerWidth-box.width-8))+'px';menu.style.top=Math.max(8,Math.min(y,innerHeight-box.height-8))+'px';
      menu.querySelector('.menu-item')?.focus();
    }
    function drawGlyph(){const n=state.node,code=n.nags.find(v=>/^\$[1-6]$/.test(v));board.setGlyph(n.move&&code&&!lesson?n.move.to:null,NAG_SYMBOLS[code],code&&{$1:'good',$2:'mistake',$3:'good',$4:'blunder',$5:'interesting',$6:'inaccuracy'}[code]);}
    function render(){if(!layout.hidden.includes('openingbook'))openingBook.refresh();const g=new Chess(state.node.fenAfter);board.setPosition(g);board.setLastMove(state.node.move?[state.node.move.from,state.node.move.to]:null);board.setMovable({color:g.turnColor(),dests:g.destinationsMap(),onMove:(from,to)=>{const p=g.get(from);if(p?.type==='p'&&/[18]$/.test(to)){modal('Promote pawn',(body,close)=>body.append(h('div.toolbar',['q','r','b','n'].map(promo=>button({q:'Queen',r:'Rook',b:'Bishop',n:'Knight'}[promo],()=>{close();play({from,to,promotion:promo});})))));}else play({from,to});}});comment.value=state.node.comment||'';nag.value=state.node.nags[0]||'';if(document.activeElement!==fen)fen.value=state.node.fenAfter;board.setShapes(state.node.shapes||[]);board.setShapes([],{book:true});
      // A position looked at before shows what was found then while the search starts again.
      latestLines=[];if(live&&state.node.ceval)showEvaluation(state.node.ceval,state.node.fenAfter,true);else drawBest();
      drawScore();drawGlyph();renderTablebase();if(treeDirty||state.node!==parsed.root&&!moveButtons.has(state.node))renderMoves();else{renderBranches();markCurrent();}review.draw(state.node);
      // Holding an arrow key asked the library about every position passed on the way.
      // Only the one you stop on is looked up.
      clearTimeout(contextTimer);if(contextDrawn){++contextRequest;contextTimer=setTimeout(()=>{if(!closed)renderContext();},140);}else{contextDrawn=true;renderContext();}
      clearTimeout(liveTimer);if(live)liveTimer=setTimeout(evaluate,90);}
    // One brand per engine line, so a line's arrow, its border and its score all
    // carry the same colour. Map before filtering: a line with no PV still owns its slot.
    function brandFor(i){return ['green','blue','red','yellow','purple'][i%5];}
    function drawBest(){board.setShapes(arrows.checked&&!lesson?latestLines.map((l,i)=>l.pv?.[0]?{from:l.pv[0].slice(0,2),to:l.pv[0].slice(2,4),brand:brandFor(i),label:String(i+1)}:null).filter(Boolean):[],{answer:true});}
    function showEvaluation(data,position,quiet){
      latestLines=data.lines||[];drawBest();drawScore();
      const sign=position.split(' ')[1]==='w'?1:-1;
      engineBody.replaceChildren(...latestLines.map((l,i)=>{
        const g=new Chess(position),sans=[];
        for(const m of (l.pv||[]).slice(0,PV_PLIES)){const before=g.fen().split(' '),done=g.move(m);if(!done)break;sans.push(Object.assign(done,{after:g.fen(),number:before[1]==='w'?before[5]+'.':sans.length?'':before[5]+'…'}));}
        const score=l.mate!=null?'M'+l.mate*sign:(sign*(l.cp||0)/100).toFixed(2),names=sans.map(m=>m.san);
        return h('div.engine-line',{style:{'--line-color':'var(--shape-'+brandFor(i)+')'}},[h('span.line-rank',{text:String(i+1)}),h('strong',{text:score,title:'White perspective'}),h('span.line-depth',{text:'depth '+l.depth,title:'Search depth reached'}),
          h('span.line-moves',sans.flatMap((m,k)=>[h('button.pv-move',{type:'button',text:m.san,'data-number':m.number,'data-fen':m.after,'data-from':m.from,'data-to':m.to,title:'Play the line to here',onclick:act(()=>addEngineLine(position,names.slice(0,k+1),true))}),' '])),
          button('Add to tree',()=>addEngineLine(position,names),'line-add')]);}));
      if(!quiet)showStats(data);
    }
    // Pointing at a move in a line shows the board it leads to.
    const glance=h('div.pv-glance',{hidden:true}),glanceHolder=h('div.board-holder');glance.append(glanceHolder);let glanceBoard=null;
    engineBody.addEventListener('pointerover',e=>{const b=e.target.closest('.pv-move');if(!b){glance.hidden=true;return;}
      if(!glance.isConnected)content.append(glance);glance.hidden=false;
      glanceBoard=glanceBoard||new Board(glanceHolder,{viewOnly:true,animationMs:0,coordinates:false,sound:false});
      glanceBoard.setOrientation(board.opts.orientation);glanceBoard.setPosition(b.dataset.fen,{sound:false});glanceBoard.setLastMove([b.dataset.from,b.dataset.to]);
      const at=b.getBoundingClientRect();glance.style.left=Math.max(8,Math.min(at.left-90,innerWidth-248))+'px';glance.style.top=(at.bottom+250<innerHeight?at.bottom+8:at.top-248)+'px';});
    engineBody.addEventListener('pointerleave',()=>{glance.hidden=true;});
    // Everything the search and the machine will actually say. A reading the machine
    // does not publish is labelled as missing rather than filled in with a guess:
    // CPU temperature and package watts need a sensor most Windows desktops keep to
    // themselves unless LibreHardwareMonitor is running.
    function compact(n){return n>=1e9?(n/1e9).toFixed(2)+'G':n>=1e6?(n/1e6).toFixed(1)+'M':n>=1e3?(n/1e3).toFixed(1)+'k':String(n);}
    function showStats(data){
      const machine=data.machine||{},cores=machine.cores||{};
      const logical=cores.logical||null;
      const tile=(label,value,title)=>h('div.engine-stat'+(value==='—'||value==='not reported'?'.stat-missing':''),{title:title||''},
        [h('small',{text:label}),h('b',{text:value})]);
      const rows=[
        tile('Engine',data.engine||'Stockfish','The UCI engine answering this search'),
        tile('Threads',data.threads==null?'—':data.threads+' of '+(logical||'?'),
          'Search threads out of the logical cores this machine has'+(cores.physical?'; '+cores.physical+' physical cores':'')),
        tile('Cores',logical?logical+' logical'+(cores.physical?' · '+cores.physical+' physical':''):'—',
          'Reported by the operating system'),
        tile('Hash',data.hash_mb==null?'—':data.hash_mb+' MB'+(data.hashfull!=null?' · '+Math.round(data.hashfull/10)+'% used':''),
          'Transposition table size, and how full the search has made it'),
        tile('Depth',data.depth==null?'—':String(data.depth)+(data.seldepth?' / '+data.seldepth+' sel':''),
          'Full-width depth reached, and the deepest line searched'),
        tile('Nodes',data.nodes==null?'—':compact(data.nodes),'Positions examined in this search'),
        tile('Speed',data.nps==null?'—':compact(data.nps)+'/s','Positions examined per second'),
        tile('Tablebase hits',data.tbhits==null?'—':compact(data.tbhits),'Endgame tablebase probes that found an answer'),
        tile('Engine CPU',data.cpu_percent==null?'—':data.cpu_percent.toFixed(0)+'%'+(logical?' of '+logical*100+'%':''),
          'This engine process only. One fully busy core reads as 100%.'),
        tile('Engine memory',data.memory_mb==null?'—':data.memory_mb+' MB','Resident memory held by the engine process'),
        tile('Machine CPU',machine.cpu_percent==null?'—':machine.cpu_percent+'%'+(machine.cpu_mhz?' · '+(machine.cpu_mhz/1000).toFixed(2)+' GHz':''),
          'The whole machine, all cores averaged'),
        tile('Memory in use',machine.memory_total_mb==null?'—':(machine.memory_used_mb/1024).toFixed(1)+' / '+(machine.memory_total_mb/1024).toFixed(1)+' GB',
          'Whole machine'),
        tile('CPU temperature',machine.temperature_c==null?'not reported':machine.temperature_c+' °C',
          machine.temperature_source?'Read from '+machine.temperature_source:'This machine publishes no CPU thermal sensor to Windows'),
        tile('Power draw',machine.power_w==null?'not reported':machine.power_w+' W'+(machine.power_source?' ('+machine.power_source+')':''),
          machine.power_w==null?'No sensor is publishing watts. Desktops on mains power usually report none.':'Read from the machine’s own sensor'),
      ];
      stats.replaceChildren(...rows);
      stats.hidden=false;
      const missing=[];
      if(machine.psutil===false)missing.push('Install psutil for CPU, memory and battery readings.');
      if(machine.temperature_c==null&&machine.power_w==null&&machine.psutil!==false)
        missing.push('CPU temperature and wattage need a sensor this machine does not publish. Running LibreHardwareMonitor in the background makes both readable here.');
      resources.textContent=missing.join(' ');
      resources.hidden=!missing.length;
    }
    async function evaluate(){clearTimeout(livePoll);const id=++evalRequest,position=state.node.fenAfter;
      try{const data=await api('engine/live',{fen:position,multipv:Number(pv.value)});if(closed||id!==evalRequest)return;liveId=data.id;
        async function update(){try{const result=await api('engine/live');if(closed||id!==evalRequest||result.id!==liveId||state.node.fenAfter!==position)return;if(result.lines.length){state.node.ceval=result;showEvaluation(result,position);}if(result.error)throw new Error(result.error);if(result.running)livePoll=setTimeout(update,result.lines.length?250:60);}catch(err){if(!closed&&id===evalRequest){resources.textContent=err.message;engineBody.replaceChildren(h('p.error-message',{text:err.message,style:{padding:'16px'}}));}}}
        live=true;liveBox.checked=true;await update();
      }catch(err){if(!closed&&id===evalRequest){resources.textContent=err.message;engineBody.replaceChildren(h('p.error-message',{text:err.message,style:{padding:'16px'}}));}}}
    // The lichess tablebase stops at seven pieces, so above that the card has nothing
    // to offer and stays out of the way entirely.
    async function renderTablebase(){const id=++tbRequest,position=state.node.fenAfter;tablebaseBody.replaceChildren();
      tablebaseCard.hidden=Object.keys(new Chess(position).piecesMap()).length>7;
      if(tablebaseCard.hidden||!tablebaseToggle.checked)return;
      tablebaseBody.textContent='Looking up the endgame…';try{const data=await api('tablebase?'+new URLSearchParams({fen:position}));if(id!==tbRequest||closed)return;
        const invert={win:'loss',loss:'win',draw:'draw','cursed-win':'blessed-loss','blessed-loss':'cursed-win','maybe-win':'maybe-loss','maybe-loss':'maybe-win','syzygy-win':'syzygy-loss','syzygy-loss':'syzygy-win'};
        tablebaseBody.replaceChildren(h('b',{text:(position.split(' ')[1]==='w'?'White':'Black')+' to move: '+data.category}),h('p.muted',{text:'DTZ '+(data.dtz??'unknown')+' · Cursed wins and blessed losses draw under the 50-move rule.'}),...(data.moves||[]).map(m=>button(m.san+' · '+(invert[m.category]||m.category)+' · DTZ '+(m.dtz??'?'),()=>play(m.uci))));
      }catch(err){if(id===tbRequest&&!closed)tablebaseBody.textContent=err.message;}}
    // Background reading about the game itself: who played, where, and whether the game
    // is famous enough to have been written about. Every entry is a Wikipedia page the
    // lookup actually found; nothing here is generated.
    async function renderFacts(id){
      contextBody.replaceChildren(LibraryTools.localFacts(parsed),h('p.muted',{text:'Looking this game up\u2026'}));
      const head=parsed.headers;
      try{
        const data=await api('facts?'+new URLSearchParams({white:head.White||'',black:head.Black||'',
          event:head.Event||'',site:head.Site||'',date:head.Date||''}));
        if(id!==contextRequest||state.view!=='analysis')return;
        contextBody.replaceChildren(LibraryTools.localFacts(parsed),h('div.eyebrow',{text:'Background from Wikipedia'}));
        for(const group of data.groups){
          contextBody.append(h('h3',{text:group.label}));
          if(group.note)contextBody.append(h('p.muted',{text:group.note}));
          for(const item of group.items)
            contextBody.append(h('div.context-item',[link(item.title,item.url),h('p.muted',{text:item.extract})]));
        }
        if(data.message)contextBody.append(h('p',{text:data.message}));
        if(data.note)contextBody.append(h('div.ai-note',[
          h('div.eyebrow',{text:'AI note \u00b7 '+data.note.model}),
          h('p',{text:data.note.text}),
          h('p.muted',{text:'Written by a language model from this game\u2019s tags. Unlike the links above it is not a source, and it can be wrong \u2014 check anything you mean to rely on.'})]));
        contextBody.append(h('p.muted',{text:data.cached
          ?'Kept from an earlier lookup, so this reads offline too.'
          :'Summaries are Wikipedia\u2019s words, matched from this game\u2019s tags. Follow a link before relying on it.'}));
      }catch(err){if(id===contextRequest)contextBody.replaceChildren(LibraryTools.localFacts(parsed),h('p.error-message',{text:err.message}));}
    }

    async function renderContext(){if(layout.hidden.includes('context'))return;const id=++contextRequest,position=state.node.fenAfter;contextTabs.querySelectorAll('button').forEach(b=>b.classList.toggle('active',b.textContent===state.context));if(state.context==='Facts')return renderFacts(id);contextBody.replaceChildren(h('p.muted',{text:'Finding connections…'}));try{const data=await api('study/position?'+new URLSearchParams({fen:position}));if(id!==contextRequest||state.view!=='analysis')return;contextBody.replaceChildren();
      if(state.context==='Library')contextBody.append(LibraryTools.positionLibrary(position,data,play));
      if(!data.indexed_games&&(state.context==='History'||state.context==='Library')){
        contextBody.append(h('div.eyebrow',{text:'Not searchable yet'}),
          PositionSearch.strip(shared(),'Library and History need that.'));
        return;
      }
      if(state.context==='History'){const earliest=data.games.find(g=>g.date&&!g.date.startsWith('0000'));contextBody.append(h('div.eyebrow',{text:'First seen in your library'}),h('h3',{text:earliest?earliest.white+' — '+earliest.black:'No dated games found'}),h('p.muted',{text:earliest?earliest.event+' · '+earliest.date:'Import historical games and index their collection to discover provenance.'}));if(earliest)contextBody.append(button('Open earliest game',()=>openGame(earliest.id)));const max=Math.max(1,...data.decades.map(d=>d.games));for(const d of data.decades)contextBody.append(h('div.timeline-bar',[h('span',{text:d.decade+'s'}),h('i',{style:{width:(d.games/max*110)+'px'}}),h('span',{text:d.games})]));contextBody.append(h('p.muted',{text:'Dates and counts come from your indexed PGNs; this is not a claim of the first game ever played.'}));}
      if(state.context==='History'&&data.games.length){contextBody.append(h('h3',{text:'Games reaching this position'}),h('p.muted',{text:'Up to 100 games, oldest first. Open any game to compare its continuation.'}),...data.games.map(g=>h('div.history-game',[h('span',{text:g.date||'Undated'}),button(g.white+' — '+g.black,()=>openGame(g.id)),h('small',{text:[g.event,g.result,g.opening].filter(Boolean).join(' · ')})])));}
      if(state.context==='Study'){contextBody.append(h('div.eyebrow',{text:'Your position notebook'}),button('＋ Pin a link or note',()=>pinDialog(position,renderContext)));for(const pin of data.pins)contextBody.append(h('div.context-item',[pin.url?link(pin.title,pin.url):h('b',{text:pin.title}),h('p.muted',{text:pin.note}),button('Remove',async()=>{await api('study/pins/'+pin.id,null,'DELETE');renderContext();})]));const opening=parsed.headers.Opening;contextBody.append(h('div.divider'),h('h3',{text:'Free study material'}));if(opening)contextBody.append(link('Wikipedia: '+opening,'https://en.wikipedia.org/wiki/'+encodeURIComponent(opening.split(':')[0].replace(/ /g,'_'))));const path=PGN.pathTo(state.node).map((n,i)=>((i%2===0?Math.floor(i/2)+1+'.':Math.floor(i/2)+1+'...')+n.san));contextBody.append(button('Find opening references',async()=>{const refs=await api('literature?'+new URLSearchParams({moves:JSON.stringify(PGN.pathTo(state.node).map(n=>n.san)),opening:opening||'',eco:parsed.headers.ECO||''}));const box=h('div');for(const ref of refs.links)box.append(h('div.context-item',[link(ref.title,ref.url)]));if(refs.message)box.append(h('p.muted',{text:refs.message}));contextBody.append(box);}));contextBody.append(h('p.muted',{text:'Online references need a connection. Your saved notes and PGNs are available offline.'}));}
    }catch(err){contextBody.replaceChildren(h('p.error-message',{text:err.message}));}}
    async function annotate(){
      harvestCommands(parsed);const nodes=[parsed.root,...PGN.mainline(parsed.root)];
      if(lesson)endLesson();stopLive();
      await api('engine/live',null,'DELETE');
      await api('engine/annotate',{game_id:state.selected?.id,positions:nodes.map(n=>({ply:n.ply,fen:n.fenAfter,san:n.san})),movetime:200});
      state.annotating={parsed,nodes};followAnnotation();
    }
    // The run belongs to the server, so leaving the board and coming back finds it again.
    function followAnnotation(){
      clearInterval(poll);
      const say=(text,...rest)=>{engineBody.replaceChildren(h('p.muted.engine-note',{text}),...rest);progress.hidden=false;progress.textContent=text;};
      poll=setInterval(act(async()=>{
        const status=await api('engine/annotate');if(closed)return;
        if(status.running){say(`Annotating ${status.done} / ${status.total} positions…`,button('Stop annotation',()=>api('engine/stop',{})));return;}
        clearInterval(poll);const {nodes}=state.annotating||{nodes:[]};state.annotating=null;
        if(status.error){say('The analysis stopped: '+status.error);return;}
        status.results.forEach((result,i)=>{const n=nodes[i];if(!n)return;
          const mate=result.mate==null?null:result.mate*(n.fenAfter.split(' ')[1]==='w'?1:-1);
          const value=mate!=null?'#'+mate:result.cp!=null?(result.cp/100).toFixed(2):null;
          if(result.best)n.best=result.best;
          if(value!==null){n.eval=mate!=null?{mate}:{cp:result.cp};n.commands=(n.commands||[]).filter(c=>!/^\[%eval\b/i.test(c));n.commands.push('[%eval '+value+']');}});
        // Judged by how much of the win a move gave away, so a slip in a decided game is
        // not called a blunder. A glyph somebody chose is left alone.
        for(const m of Review.read(nodes))if(m.judgment&&!m.node.nags.length)m.node.nags=[Review.GLYPH[m.judgment]];
        api('me/did',{kind:'reviews'}).catch(()=>{});
        markDirty();render();say('Annotation complete. Save changes to keep these evaluations in your PGN.');
      }),500);
    }
    async function renderTags(){
      const headers=h('dl.pgn-tags',Object.entries(parsed.headers).flatMap(([key,value])=>[h('dt',{text:key}),h('dd',{text:value})]));
      if(!state.selected){tagsBody.replaceChildren(headers,h('p.muted',{text:'Save this game to add library labels.'}));return;}
      try{const [data,shelves]=await Promise.all([api('study/tags?game_id='+state.selected.id),
                                                  api('games/'+state.selected.id+'/collections')]);
        tagsBody.replaceChildren(headers,
          h('h3',{text:'Collections'}),
          ...shelves.collections.map(c=>h('div.context-item',[h('b',{text:c.name}),
            h('span.muted',{text:' · '+kindLabel(c.kind||'games')+(c.owner?' · imported here':' · linked')})])),
          button('Add to another collection',()=>collectionsDialog(state.selected,renderTags)),
          h('h3',{text:'Library labels'}),...(data.tags.length?data.tags.map(t=>h('span.tag-chip',{text:t})):[h('p.muted',{text:'No tags yet.'})]));
      }catch(err){tagsBody.replaceChildren(h('p.error-message',{text:err.message}));}
    }
    async function editTags(){if(!state.selected)throw new Error('Save this game first.');const data=await api('study/tags?game_id='+state.selected.id);modal('Organize this game',(body,close)=>{const input=h('input',{'data-suggest':'tag','data-many':'',autocomplete:'off',value:data.tags.join(', '),placeholder:'model game, tournament prep, endgame'});body.append(field('Tags, separated by commas',input),h('div.dialog-actions',[button('Cancel',close),button('Save tags',async()=>{const saved=input.value.split(',').map(t=>t.trim()).filter(Boolean);await api('study/tags',{game_id:state.selected.id,tags:saved},'PUT');close();App.toast(saved.length?'Tags saved: '+saved.join(', '):'Tags cleared');await renderTags();},'primary')]));});}
    async function deleteGame(){if(!state.selected)throw new Error('This game has not been saved.');if(confirm('Remove this game from your library index?')){await api('games/'+state.selected.id,null,'DELETE');newGame();go('database');}}
    render();renderTags();if(state.annotating?.parsed===parsed)followAnnotation();
    const key=e=>{if(state.view!=='analysis'||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.target.isContentEditable||document.querySelector('dialog[open]')||e.ctrlKey||e.altKey||e.metaKey)return;
      let next;if(e.key==='ArrowLeft')next=state.node.parent||state.node;if(e.key==='ArrowRight')next=state.node.children[branchIndex]||state.node;
      if(e.key==='Home')next=parsed.root;if(e.key==='End'){next=state.node;while(next.children[0])next=next.children[0];}
      if(e.key==='ArrowUp'||e.key==='ArrowDown'){if(state.node.children.length>1){e.preventDefault();branchIndex=(branchIndex+(e.key==='ArrowDown'?1:-1)+state.node.children.length)%state.node.children.length;renderBranches();return;}const siblings=state.node.parent?.children||[];next=siblings[Math.max(0,Math.min(siblings.length-1,siblings.indexOf(state.node)+(e.key==='ArrowDown'?1:-1)))]||state.node;}
      const letter=e.key.toLowerCase();
      if(letter==='k')next=state.node.parent||state.node;if(letter==='j')next=state.node.children[branchIndex]||state.node;
      if(e.key==='0')next=parsed.root;if(e.key==='$'){next=state.node;while(next.children[0])next=next.children[0];}
      if(letter==='l'&&!lesson)liveBox.click();else if(letter==='a')arrows.click();else if(letter==='f')flip();else if(e.key==='?')shortcuts();
      else if(letter==='c'&&!lesson){e.preventDefault();comment.focus();}
      else if(e.key===' '&&e.target.tagName!=='BUTTON'){e.preventDefault();const best=latestLines[0]?.pv?.[0];if(best&&!lesson)play(best);}
      if(next){e.preventDefault();jump(next);}};
    // Ctrl+V anywhere on the board page analyzes a copied FEN. A paste into a text box
    // is that box's business, and anything that is not a FEN is left alone.
    const paste=e=>{if(state.view!=='analysis'||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.target.isContentEditable||document.querySelector('dialog[open]'))return;
      const text=e.clipboardData?.getData('text/plain')||'';if(!looksLikeFen(text))return;
      e.preventDefault();act(()=>pasteFen(text))();};
    const taskCompleted=event=>{if(event.detail.kind==='index'&&!closed)renderContext();};
    window.addEventListener('caissa-task-complete',taskCompleted);
    document.addEventListener('keydown',key);document.addEventListener('paste',paste);const oldGoCleanup=()=>{closed=true;openMenu?.remove();++evalRequest;++tbRequest;clearTimeout(livePoll);clearTimeout(contextTimer);window.removeEventListener('caissa-task-complete',taskCompleted);document.removeEventListener('keydown',key);document.removeEventListener('paste',paste);api('engine/live',null,'DELETE').catch(()=>{});};state.analysisCleanup=oldGoCleanup;
  }
  async function saveGame(){if(state.selected){await api('games/'+state.selected.id,{pgn:serialize(state.parsed)},'PUT');state.dirty=false;App.toast('Annotations saved to PGN');return go('analysis');}
    // A datalist only suggests once the box is empty, so every collection is listed outright.
    modal('Save to your library',(body,close)=>{
      // What this is decides where it goes. A study position saved into a studies
      // collection stays out of the game database while staying fully searchable.
      const kind=select(KINDS,'games');
      const choices=select([['__new','＋ New collection…']],'__new');
      const fresh=h('input',{placeholder:'e.g. Autumn tournament preparation'});
      const freshField=field('New collection name',fresh);
      const event=h('input',{value:state.parsed.headers.Event||'Study'});
      const note=h('p.muted');
      const defaults={games:'My games',studies:'My studies',openings:'Opening trees'};
      function sync(){
        const matching=state.collections.filter(c=>(c.kind||'games')===kind.value);
        const previous=choices.value;
        choices.replaceChildren(...matching.map(c=>h('option',{value:c.name,text:c.name+' · '+c.games.toLocaleString()+' games'})),
          h('option',{value:'__new',text:'＋ New collection…'}));
        const preferred=matching.some(c=>c.name===defaults[kind.value])?defaults[kind.value]:(matching[0]||{}).name;
        choices.value=matching.some(c=>c.name===previous)?previous:(preferred||'__new');
        if(!fresh.value||Object.values(defaults).includes(fresh.value))fresh.value=defaults[kind.value];
        freshField.hidden=choices.value!=='__new';
        note.textContent=kind.value==='games'?'Listed in the game database.'
          :kind.value==='studies'?'Kept out of the game database. Find it by choosing Study positions there, or by position on the analysis board.'
          :'Kept out of the game database. Opening trees are searchable under Opening trees and feed the opening book.';
      }
      kind.addEventListener('change',sync);
      choices.addEventListener('change',()=>{freshField.hidden=choices.value!=='__new';});
      body.append(field('Study title / event',event),field('Save as',kind),note,field('Collection',choices),freshField,
        h('div.dialog-actions',[button('Cancel',close),button('Save',async()=>{
          const name=(choices.value==='__new'?fresh.value:choices.value).trim();
          if(!name)throw new Error('Name the collection to save into.');
          state.parsed.headers.Event=event.value;
          const data=await api('games',{pgn:serialize(state.parsed),collection:name,kind:kind.value});
          state.dirty=false;close();
          App.toast(data.added?'Saved to '+name:'This game is already in your library');
          await refreshMeta();
          // Adopt the saved game into this same tab; opening it would spawn another.
          const found=await api('games?'+new URLSearchParams({collection:name,sort:'added',limit:1,kind:''}));
          if(found.games.length)state.selected=found.games[0];
          stashBoard();await go('analysis');
        },'primary')]));
      sync();
    });}
  function pinDialog(fen,refresh){modal('Keep this idea',(body,close)=>{const title=h('input',{placeholder:'Why this position matters'}),url=h('input',{placeholder:'https://… (optional)'}),note=h('textarea',{rows:4,placeholder:'Your notes, available offline'});body.append(field('Title',title),field('Link',url),field('Note',note),h('div.dialog-actions',[button('Cancel',close),button('Save to position',async()=>{await api('study/pins',{fen,title:title.value,url:url.value,note:note.value});close();refresh();},'primary')]));});}
  async function addToRepertoire(){
    const parsed=state.parsed;
    if(!parsed.root.children.length)throw new Error('Add some moves before saving a repertoire.');
    const main=PGN.mainline(parsed.root).map(n=>n.san),all=[];
    const pending=[{node:parsed.root,moves:[]}];
    while(pending.length){
      const {node,moves}=pending.pop();
      if(!node.children.length){if(moves.length)all.push(moves);continue;}
      for(const child of [...node.children].reverse())pending.push({node:child,moves:[...moves,child.san]});
    }
    const list=await api('repertoires');
    modal('Add to repertoire',(body,close)=>{
      // Opened from a gap, the board remembers which repertoire it is a gap in.
      const from=String(activeBoard().repertoire||''),choices=select([['','Create a repertoire'],...list.repertoires.map(r=>[String(r.id),r.name])],list.repertoires.some(r=>String(r.id)===from)?from:'');
      const scope=select([['all','All variations ('+all.length+' lines)'],['main','Main line only']],'all');
      const title=h('input',{value:'My White repertoire'}),side=select([['w','White'],['b','Black']],'w');
      const newFields=h('div',[field('New repertoire name',title),field('Play as',side)]);
      newFields.hidden=!!choices.value;choices.addEventListener('change',()=>{newFields.hidden=!!choices.value;});
      const preview=h('p.muted');
      const describe=()=>{preview.textContent=scope.value==='all'
        ?'Add every complete line from the starting position, including all nested variations. Lines already covered by this repertoire are skipped.'
        :'Add the complete main line from the starting position to its end, regardless of the selected move. Existing lines are skipped.';};
      scope.addEventListener('change',describe);describe();
      body.append(field('Repertoire',choices),newFields,field('Include',scope),preview,h('div.dialog-actions',[
        button('Cancel',close),button('Add lines',async()=>{
          let rep={name:title.value.trim(),color:side.value,data:{lines:[]}};
          if(choices.value){rep=(await api('repertoires/'+choices.value)).repertoire;rep.data=JSON.parse(rep.data);}
          if(!rep.name)throw new Error('Enter a repertoire name.');
          rep.data.lines=rep.data.lines||[];
          const fen=parsed.startFen;
          let added=0,skipped=0;
          for(const moves of scope.value==='all'?all:[main]){
            const covered=rep.data.lines.some(line=>(line.fen||Chess.DEFAULT_FEN)===fen
              &&line.moves.length>=moves.length&&moves.every((move,index)=>line.moves[index]===move));
            if(covered){skipped++;continue;}
            rep.data.lines.push({moves,fen,due:0,interval:0,successes:0});added++;
          }
          if(added)await api('repertoires'+(choices.value?'/'+choices.value:''),rep,choices.value?'PUT':'POST');
          close();App.toast(added+' lines added'+(skipped?' - '+skipped+' already covered, skipped':''));
        },'primary')
      ]));
    });
  }
  // Lichess exports an opening study as a PGN tree: one chapter per idea, with the
  // alternatives written as variations. The server walks that tree into flat lines;
  // this only has to ask which repertoire they belong to and how deep to read.
  async function importRepertoire(refresh){
    const list=await api('repertoires');
    modal('Import an opening repertoire',(body,close)=>{
      const files=h('input',{type:'file',accept:'.pgn,application/x-chess-pgn',multiple:true});
      const pasted=h('textarea',{rows:6,placeholder:'…or paste the PGN of your study here'});
      const target=select([['','Create a new repertoire'],...list.repertoires.map(r=>[String(r.id),r.name+' · '+(r.color==='b'?'Black':'White')])],'');
      const name=h('input',{placeholder:'e.g. My White repertoire'});
      const colour=select([['w','White'],['b','Black']],'w');
      const depth=select([['20','10 moves'],['30','15 moves'],['40','20 moves (default)'],['60','30 moves'],['120','As deep as the file goes']],'40');
      const keep=h('input',{type:'checkbox',checked:true});
      const collection=h('input',{'data-suggest':'collection',autocomplete:'off',value:'Opening trees'});
      const newFields=h('div',[field('Repertoire name',name),field('You play',colour)]);
      const status=h('p.status-message');
      files.addEventListener('change',()=>{if(files.files.length&&!name.value)name.value=files.files[0].name.replace(/\.[^.]*$/,'');});
      target.addEventListener('change',()=>{newFields.hidden=!!target.value;});
      body.append(
        h('p.muted',{text:'Export a study from lichess (Study menu → Download all chapters) and choose the file here. Variations become separate lines, and each line is trimmed to end on a move you have to find.'}),
        field('PGN files',files),field('Paste PGN',pasted),
        field('Add to',target),newFields,field('Read lines to a depth of',depth),
        h('label.toolbar',[keep,'Also keep the PGN in your library']),
        field('Opening-tree collection',collection),
        h('p.muted',{text:'The PGN is filed under Opening trees, not in the game database, and stays searchable there.'}),
        status,
        h('div.dialog-actions',[button('Cancel',close),button('Import repertoire',async()=>{
          const texts=[...await Promise.all([...files.files].map(pgnText)),pasted.value].filter(t=>t.trim());
          if(!texts.length)throw new Error('Choose a PGN file or paste one in.');
          if(!target.value&&!name.value.trim())throw new Error('Name the repertoire these lines belong to.');
          let id=target.value||null,lines=0,added=0,chapters=0,skipped=0,truncated=false,stored=0;
          for(const pgn of texts){
            status.textContent='Reading '+(chapters+1)+' of '+texts.length+'…';
            const result=await api('repertoires/import',{pgn,id,name:name.value.trim(),color:colour.value,
              max_plies:Number(depth.value),keep_pgn:keep.checked,collection:collection.value.trim()});
            id=String(result.id);lines=result.lines;added+=result.added;chapters+=result.chapters;
            skipped+=result.skipped_chapters;truncated=truncated||result.truncated;stored+=result.games_added||0;
          }
          close();
          App.toast(added+' lines added from '+chapters+' chapters · '+lines+' lines in the repertoire'
            +(stored?' · '+stored+' PGN chapters filed under '+collection.value.trim():'')
            +(skipped?' · '+skipped+' chapters could not be replayed':'')
            +(truncated?' · some lines were cut at the chosen depth':''),8000);
          await refreshMeta();
          if(refresh)await refresh();
        },'primary')]));
      newFields.hidden=!!target.value;
    });
  }
  async function repertoires(){const data=await api('repertoires');content.append(heading('Prepare with purpose','Repertoire','The lines you mean to play, drilled until they stick.',[button('Import repertoire PGN',()=>importRepertoire(()=>go('repertoire'))),button('Build on the board',()=>go('analysis'),data.repertoires.length?'primary':'')]));content.append(h('details.card.card-pad',[h('summary',{text:'How to use your repertoire'}),h('ol',[
      h('li',{text:'Open a game or build your preparation on the analysis board, including any alternative lines you want to learn.'}),
      h('li',{text:'Choose Add to repertoire, then All variations or Main line only. Both start at the initial position and include complete lines. Choose an existing repertoire or create one; already-covered lines are skipped.'}),
      h('li',{text:'Return here and use Browse lines to study, or Drill due lines to practise on a full-size board. Drag pieces or click a square and its destination; the opponent’s moves are played for you. Drill all lines practises the whole repertoire instead of only what is due.'}),
      h('li',{text:'When a session holds several lines, playing a different saved move switches you to that branch, and the board jumps back to each remaining branch in turn. Save review schedules every line you completed, so a part-finished session is still worth saving.'}),
      h('li',{text:'The drill names the opening you have reached as you play it. Hint takes two presses: the first marks the piece to move, the second marks the square it goes to. A hinted line comes back tomorrow, the same as a wrong move.'}),
      h('li',{text:'View repertoire merges shared moves into one study tree per starting position. Different starting positions open as separate labelled boards.'}),
      h('li',{text:'The ⋯ in a card’s corner holds the rest: Drill all lines, Rename, Change side to swap the colour you drill, and Export PGN for a portable copy. Browse lines, beside the drill button, selects and deletes saved lines.'})])]));
    if(data.repertoires.length)content.append(Coach.gapsCard(shared()));
    const grid=h('div.cards-grid');content.append(grid);if(!data.repertoires.length)grid.append(empty('Start with one good line','Open a game or build a line on the analysis board, then choose Add to repertoire.',[button('Open analysis board',()=>go('analysis'),'primary')]));for(const meta of data.repertoires){const rep=(await api('repertoires/'+meta.id)).repertoire;const data=JSON.parse(rep.data),lines=data.lines||[],due=lines.filter(l=>(l.due||0)<=Date.now());
      const drillDue=()=>{if(!due.length)throw new Error('All lines reviewed. Come back when they are due.');drillLine(due[0].moves,due[0].fen,rep,due[0],due);};
      const drillAll=()=>{if(!lines.length)throw new Error('Add some lines first.');drillLine(lines[0].moves,lines[0].fen,rep,lines[0],lines);};
      const exportLines=()=>{const pgn=lines.map(l=>'[Event "'+meta.name.replace(/"/g,'')+'"]\n[SetUp "1"]\n[FEN "'+l.fen+'"]\n[Result "*"]\n\n'+l.moves.map((m,i)=>(i%2===0?(Math.floor(i/2)+1)+'. ':'')+m).join(' ')+' *').join('\n\n');return download(pgn,'repertoire.pgn');};
      // With nothing due, drilling the due lines can only produce an error, so the
      // whole repertoire takes the primary slot and the card says why.
      grid.append(h('section.card.study-card',[
        h('div.card-top',[h('div.eyebrow',{text:meta.color==='w'?'White repertoire':'Black repertoire'}),
          // Drilling everything is a variant of the primary action, so it heads the menu
          // rather than competing with it in the row.
          ...menu([due.length&&['Drill all lines',drillAll],due.length&&null,
            ['Rename',()=>renameRepertoire(rep)],['Change side',()=>renameRepertoire(rep,true)],
            ['Export PGN',exportLines]],'More actions for '+meta.name)]),
        h('h3',{text:meta.name}),
        h('p.muted',{text:plural(lines.length,'line')+' · '+(due.length?due.length+' due for review':'all reviewed')}),
        actionRow(due.length?button('Drill due lines',drillDue,'primary'):button('Drill all lines',drillAll,'primary'),
          [button('View repertoire',()=>viewRepertoire(rep),'quiet'),
           button('Browse lines',()=>browseRepertoire(rep),'quiet')])]));}}
  function viewRepertoire(rep){
    const groups=new Map();
    for(const line of JSON.parse(rep.data).lines||[]){const fen=line.fen||new Chess().fen();if(!groups.has(fen))groups.set(fen,[]);groups.get(fen).push(line);}
    if(!groups.size)throw new Error('This repertoire has no lines yet.');
    stashBoard();
    for(const [fen,lines] of groups){
      state.boards.splice(++state.boardIndex,0,makeBoard());adoptBoard(state.boardIndex);
      activeBoard().label=rep.name+(groups.size>1?' - starting position '+([...groups.keys()].indexOf(fen)+1):'');
      const parsed=PGN.parse('[Event "'+rep.name.replace(/"/g,'')+'"]\n[White "White"]\n[Black "Black"]\n[SetUp "1"]\n[FEN "'+fen+'"]\n[Result "*"]\n\n*');
      for(const line of lines){let node=parsed.root;const game=new Chess(fen);for(const san of line.moves){const move=game.move(san);if(!move)break;let next=node.children.find(n=>n.san===move.san);if(!next){next={san:move.san,move,parent:node,children:[],fenAfter:game.fen(),ply:node.ply+1,nags:[],comment:null};node.children.push(next);}node=next;}}
      state.parsed=parsed;state.node=parsed.root;state.selected=null;state.dirty=true;stashBoard();
    }
    return go('analysis');
  }
  function renameRepertoire(rep,editSide=false){
    modal(editSide?'Change repertoire side':'Rename repertoire',(body,close)=>{
      const name=h('input',{value:rep.name}),color=select([['w','White'],['b','Black']],rep.color||'w');
      body.append(field('Repertoire name',name),field('Repertoire color',color),h('div.dialog-actions',[
        button('Cancel',close),button(editSide?'Save side':'Save name',async()=>{
          if(!name.value.trim())throw new Error('Enter a repertoire name.');
          const latest=(await api('repertoires/'+rep.id)).repertoire;
          const renamed=name.value.trim()!==rep.name,recoloured=color.value!==(rep.color||'w');
          await api('repertoires/'+rep.id,{name:name.value.trim(),color:color.value,data:JSON.parse(latest.data)},'PUT');
          close();await go('repertoire');
          App.toast(renamed&&recoloured?'Repertoire renamed and side changed'
            :recoloured?'Repertoire side changed to '+(color.value==='w'?'White':'Black')
            :renamed?'Repertoire renamed':'Repertoire unchanged');
        },'primary')
      ]));name.focus();name.select();
    });
  }
  function browseRepertoire(rep){const data=JSON.parse(rep.data);modal(rep.name,(body,close)=>{const selected=new Set();const remove=button('Delete selected lines',async()=>{if(!selected.size)throw new Error('Select the lines to delete first.');const latest=(await api('repertoires/'+rep.id)).repertoire;if(latest.data!==rep.data)throw new Error('This repertoire changed. Close and reopen Browse lines before deleting.');const updated=JSON.parse(latest.data);updated.lines=updated.lines.filter((_,index)=>!selected.has(index));await api('repertoires/'+rep.id,{name:latest.name,color:latest.color,data:updated},'PUT');close();await go('repertoire');App.toast(selected.size+' lines deleted');},'danger');remove.disabled=true;body.append(h('p.muted',{text:'Select complete saved lines to remove. Shared moves in other lines and imported source games are kept.'}));if(!(data.lines||[]).length)body.append(h('p',{text:'No saved lines. Add a line from analysis or import a repertoire PGN.'}));for(const [index,l] of (data.lines||[]).entries())body.append(h('div.context-item',[h('label.toolbar',[h('input',{type:'checkbox','aria-label':'Select line '+(index+1),onchange:e=>{if(e.target.checked)selected.add(index);else selected.delete(index);remove.disabled=!selected.size;remove.textContent=selected.size?'Delete '+selected.size+' selected lines':'Delete selected lines';}}),'Line '+(index+1)]),h('p',{text:l.moves.join(' ')}),button('Study line',()=>{if(state.dirty&&!confirm('Discard unsaved analysis?'))return;state.selected=null;state.parsed=PGN.parse('[Event "Repertoire study"]\n[White "White"]\n[Black "Black"]\n[SetUp "1"]\n[FEN "'+l.fen+'"]\n[Result "*"]\n\n'+l.moves.join(' ')+' *');state.node=state.parsed.root;state.dirty=false;close();go('analysis');}),button('Drill',()=>{close();drillLine(l.moves,l.fen,rep,l);})]));body.append(h('div.dialog-actions',[button('Close',close),remove]));});}
  function drillLine(nodes,fen,rep,line,sessionLines){
    let sans=nodes.map(n=>typeof n==='string'?n:n.san);
    if(!sans.length)throw new Error('This line has no moves yet.');
    const key=l=>(l.fen||Chess.DEFAULT_FEN)+'|'+l.moves.join(' ');
    const seen=new Set(),queue=(sessionLines||[line||{moves:sans,fen}]).filter(l=>{const id=key(l);if(seen.has(id))return false;seen.add(id);return true;});
    const total=queue.length,results=[];
    let currentLine=queue.shift();sans=currentLine.moves;fen=currentLine.fen||Chess.DEFAULT_FEN;
    modal('Practise '+(rep?.name||'this line'),(body,close)=>{
      const dialog=body.closest('dialog');dialog.classList.add('repertoire-drill-dialog');
      const holder=h('div.board-holder.repertoire-drill-board'),prompt=h('h3'),feedback=h('p',{role:'status'});
      const history=h('div.drill-history',{'aria-label':'Moves played','aria-live':'polite'});
      const progress=h('p.drill-progress',{'aria-live':'polite'});
      const promotion=h('div.toolbar');
      const named=h('p.drill-opening',{'aria-live':'polite'});
      const owner=rep?.color||new Chess(fen).turnColor();
      const openings=new Map();   // line key -> the plies at which its opening is renamed
      let index=0,mistakes=0,hints=0,stage=0,g=new Chess(fen),completed=false,waiting=false,saved=false,timer;
      const b=new Board(holder,{orientation:owner,blindfold:'off',animationMs:state.prefs.animate===false?0:state.prefs.animationMs||200});
      const blind=h('input',{type:'checkbox',checked:false,onchange:()=>{b.setBlindfold(blind.checked&&!completed?'pieces':'off');peek.hidden=!blind.checked;}});
      const peek=button('Peek',()=>{});peek.hidden=true;
      peek.addEventListener('pointerdown',()=>{b.setPeeking(true);App.stat('repertoire-peeks',{count:1});});
      ['pointerup','pointerleave','pointercancel'].forEach(event=>peek.addEventListener(event,()=>b.setPeeking(false)));
      dialog.addEventListener('close',()=>clearTimeout(timer));
      /* The opening is named for the position actually reached, so it follows the player
         into the line without telling them where the line is going. */
      function showOpening(){
        const stages=openings.get(key(currentLine));
        if(!stages)return;
        const reached=stages.filter(entry=>entry.ply<=index).pop();
        named.textContent=reached?reached.eco+' · '+reached.opening:'';
      }
      async function loadOpening(){
        const id=key(currentLine);
        named.textContent=openings.has(id)?named.textContent:'';
        if(!openings.has(id)){
          const moves=currentLine.moves.map(move=>typeof move==='string'?move:move.san);
          openings.set(id,(await api('openings/name',{moves,fen:currentLine.fen||null})).names||[]);
          if(key(currentLine)!==id)return;   // the player branched while this was in flight
        }
        showOpening();
      }
      function record(san){
        const fields=g.fen().split(' '),move=g.move(san);
        if(!move)throw new Error('This saved line contains an illegal move: '+san);
        index++;history.append(h('span',{text:fields[5]+(fields[1]==='w'?'. ':'... ')+move.san+' '}));
        b.setLastMove([move.from,move.to]);showOpening();
      }
      function submit(move){
        if(waiting||completed)return;
        const test=new Chess(g.fen()),played=test.move(move);
        promotion.replaceChildren();
        if(played&&played.san!==sans[index]){
          const alternative=queue.findIndex(l=>(l.fen||Chess.DEFAULT_FEN)===fen&&l.moves[index]===played.san&&sans.slice(0,index).every((m,i)=>l.moves[i]===m));
          if(alternative>=0){const next=queue.splice(alternative,1,currentLine)[0];currentLine=next;sans=next.moves;loadOpening();}
          else if((sessionLines||[]).some(l=>(l.fen||Chess.DEFAULT_FEN)===fen&&l.moves[index]===played.san&&sans.slice(0,index).every((m,i)=>l.moves[i]===m))){
            feedback.textContent='That is a repertoire move already covered. Try a different continuation for this branch.';b.setPosition(g,{sound:false});return;
          }
        }
        if(!played||played.san!==sans[index]){
          mistakes++;feedback.textContent='That is not the saved move. Try again.';b.setPosition(g,{sound:false});return;
        }
        record(played.san);clearHint();feedback.textContent='Correct.';waiting=true;
        b.setPosition(g);b.setMovable({color:null});timer=setTimeout(advance,350);
      }
      function onMove(from,to){
        if(g.get(from)?.type==='p'&&/[18]$/.test(to)){
          b.setMovable({color:null});
          promotion.replaceChildren(h('span',{text:'Promote to:'}),...['q','r','b','n'].map(piece=>button(
            {q:'Queen',r:'Rook',b:'Bishop',n:'Knight'}[piece],()=>{submit({from,to,promotion:piece});if(!waiting)renderBoard();})));
        }else submit({from,to});
      }
      function renderBoard(){
        b.setPosition(g);b.setMovable({color:completed||waiting?null:owner,dests:g.destinationsMap(),onMove});
        hint.disabled=completed||waiting;
      }
      function clearHint(){
        stage=0;b.setHighlights({},{answer:true});hint.textContent='Hint';
      }
      const hint=button('Hint',()=>{
        if(completed||waiting)throw new Error('There is no move to hint at right now.');
        const test=new Chess(g.fen()),move=test.move(sans[index]);
        if(!move)throw new Error('This saved line contains an illegal move: '+sans[index]);
        if(!stage){
          stage=1;hints++;App.stat('repertoire-hints',{count:1});
          b.setHighlights({[move.from]:'hl-blue'},{answer:true});
          hint.textContent='Show the square';
          feedback.textContent='Move the highlighted piece. Press again for the square it goes to.';
        }else{
          stage=2;b.setHighlights({[move.from]:'hl-blue',[move.to]:'hl-yellow'},{answer:true});
          hint.textContent='Hint shown';hint.disabled=true;
          feedback.textContent='Play '+move.from+'–'+move.to+'. A hinted line comes back tomorrow.';
        }
      });
      const finish=button('Save review',async()=>{
        if(!results.length)throw new Error('Finish at least one line before saving a review.');
        if(rep){
          const latest=(await api('repertoires/'+rep.id)).repertoire,data=JSON.parse(latest.data);
          for(const review of results){
            const item=data.lines.find(l=>key(l)===key(review.line));
            if(!item)continue;
            const clean=!review.mistakes&&!review.hints;
            item.successes=(item.successes||0)+(clean?1:0);
            item.interval=clean?Math.max(1,Math.round((item.interval||.4)*2.5)):1;item.due=Date.now()+item.interval*86400000;
          }
          await api('repertoires/'+rep.id,{name:latest.name,color:latest.color,data},'PUT');
        }
        api('me/did',{kind:'lines',count:results.length}).catch(()=>{});
        App.stat('repertoire',{reviews:results.length,mistakes:results.reduce((sum,r)=>sum+r.mistakes,0),hints:results.reduce((sum,r)=>sum+r.hints,0)});
        saved=true;close();App.toast(results.length+(results.length===1?' line':' lines')+' scheduled for review');
        if(state.view==='repertoire')go('repertoire');
      },'primary');finish.disabled=true;
      function sharedPrefix(next){
        if((next.fen||Chess.DEFAULT_FEN)!==fen)return 0;
        let shared=0;while(shared<Math.min(sans.length,next.moves.length)&&sans[shared]===next.moves[shared])shared++;
        return shared;
      }
      function nextBranch(){
        let chosen=0;
        for(let i=1;i<queue.length;i++)if(sharedPrefix(queue[i])>sharedPrefix(queue[chosen]))chosen=i;
        const next=queue.splice(chosen,1)[0],shared=sharedPrefix(next);
        currentLine=next;sans=next.moves;fen=next.fen||Chess.DEFAULT_FEN;
        index=0;mistakes=0;hints=0;completed=false;waiting=false;g=new Chess(fen);history.replaceChildren();b.setLastMove(null);
        clearHint();loadOpening();
        while(index<shared)record(sans[index]);
        b.setPosition(g,{animate:false,sound:false});
        feedback.textContent=shared?'Jumped back to the next branch after '+shared+' moves. Find the other continuation.':'Starting the next line from its initial position.';
        b.setBlindfold(blind.checked?'pieces':'off');advance();
      }
      function advance(){
        waiting=false;
        while(index<sans.length&&g.turnColor()!==owner)record(sans[index]);
        completed=index===sans.length;
        if(completed){
          results.push({line:currentLine,mistakes,hints});
          if(queue.length){
            waiting=true;prompt.textContent='Branch complete';feedback.textContent='Correct — branch complete. Moving to the next variation…';
            timer=setTimeout(nextBranch,1100);
          }else{
            prompt.textContent=total>1?'Repertoire session complete':'Line complete';
            b.setBlindfold('off');feedback.textContent=results.reduce((sum,r)=>sum+r.mistakes,0)+' retries. Save this review to schedule your next practice.';
          }
        }else prompt.textContent=(owner==='w'?'White':'Black')+' to move';
        progress.textContent=results.length+' / '+total+' lines completed';
        renderBoard();finish.disabled=!results.length||waiting;
        history.lastElementChild?.scrollIntoView({block:'nearest'});
      }
      const size=h('input',{type:'range',min:320,max:720,value:560,'aria-label':'Drill board size',oninput:e=>holder.style.width='min(100%, '+e.target.value+'px)'});
      body.append(h('div.repertoire-drill-layout',[
        h('div.drill-board-column',[holder,field('Board size',size)]),
        h('div.drill-sidebar',[h('p',{text:'You play '+(owner==='w'?'White':'Black')+'. Drag pieces or click a piece and its destination. Opponent moves play automatically.'}),
          progress,prompt,named,h('h4',{text:'Moves played'}),history,promotion,feedback,h('label.toolbar',[blind,'Blindfold mode (optional)']),h('div.toolbar',[hint,peek]),
          h('div.dialog-actions',[button('Close',()=>{
            if(results.length&&!saved&&!confirm(results.length+(results.length===1?' completed line has':' completed lines have')+' not been saved. Close anyway?'))return;
            close();
          }),finish])])
      ]));advance();loadOpening();
    });
  }
  async function studies(){const lichessCard=Mentor.studyCard(shared());content.append(heading('A place for your ideas','Studies','Your lichess studies, and folders for everything you prepare.',[button('Create collection',collectionDialog),button('＋ Study folder',()=>folderDialog(),'primary')]),lichessCard);content.append(h('h2.section-title',{text:'Folders'}),h('p.muted',{text:'Real folders on your computer, in '+state.studyRoot}));const grid=h('div.cards-grid');content.append(grid);if(!state.folders.length)grid.append(empty('Build your study space','Create a folder such as Tournament preparation, then add White repertoire, Black repertoire, Model games, and Endgames beneath it.',[button('Create study structure',async()=>{const root=await api('study/folders',{name:'Chess study'});for(const name of ['White repertoire','Black repertoire','Annotated games','Model games','Endgames','Tactics'])await api('study/folders',{name,parent_id:root.id});await go('studies');},'primary')]));
    grid.className='study-overview';grid.append(LibraryTools.studyTree(state,{browse:c=>{state.filters={collection:String(c.id),kind:c.kind||'games'};state.offset=0;go('database');},assign:assignDialog,create:folderDialog,remove:deleteFolderDialog,repertoire:()=>go('repertoire')}));
    const collections=h('div.card-pad');for(const c of state.collections)collections.append(h('div.context-item',[h('b',{text:c.name+' · '+c.games+' games'}),
      actionRow(button('Browse',()=>{state.filters={collection:String(c.id),kind:c.kind||'games'};state.offset=0;return go('database');},'quiet'),[],
        [['Make searchable by position',()=>PositionSearch.read(shared(),c.id)],
         ['Rename',()=>collectionRenameDialog(c)],
         h('a.btn',{href:'/api/collections/'+c.id+'/pgn',download:c.name+'.pgn',text:'Export PGN'}),null,
         ['Delete',()=>collectionDeleteDialog(c),'danger']])]));content.append(h('div',{style:{marginTop:'24px'}},[h('details.card',[h('summary.card-pad',{text:'All collections · export, rename and delete'}),collections])]));}

  function folderDialog(parent){modal('Create a study folder',(body,close)=>{const category=select(LibraryTools.categories,'Games to study');body.append(field('Study category',category));const name=h('input',{placeholder:'e.g. Autumn tournament preparation'}),parents=select([['','Top level'],...state.folders.map(f=>[String(f.id),f.path])],parent?String(parent):'');body.append(field('Folder name',name),field('Inside',parents),h('div.dialog-actions',[button('Cancel',close),button('Create folder',async()=>{await api('study/folders',{name:name.value,category:category.value,parent_id:parents.value?Number(parents.value):null});close();go('studies');},'primary')]));});}
  function deleteFolderDialog(folder){
    const nested=state.folders.filter(f=>f.path===folder.path||f.path.startsWith(folder.path+'/'));
    const ids=new Set(nested.map(f=>f.id));
    const released=state.assignments.filter(a=>ids.has(a.folder_id)).map(a=>state.collections.find(c=>c.id===a.collection_id)).filter(Boolean);
    modal('Delete '+folder.name+'?',(body,close)=>{
      body.append(h('p',{text:nested.length>1?'This removes the folder and the '+(nested.length-1)+' folders nested inside it:':'This removes the folder:'}),
        ...nested.map(f=>h('p.muted',{text:f.path})),
        h('p',{text:released.length?'These collections stay in your library — they simply stop belonging to a folder:':'No collections are filed here.'}),
        ...released.map(c=>h('p.muted',{text:c.name+' · '+c.games+' games'})),
        h('p.muted',{text:'Games and PGN files are never touched, and any file you put in the folder yourself is left on disk.'}),
        h('div.dialog-actions',[button('Cancel',close),button('Delete folder',async()=>{
          const result=await api('study/folders/'+folder.id,null,'DELETE');close();
          App.toast(result.kept.length?result.deleted+' removed · '+result.kept.length+' kept on disk because they still hold your own files':result.deleted+(result.deleted===1?' folder removed':' folders removed'));
          await go('studies');},'danger')]));
    });
  }
  function collectionDialog(){modal('Create a collection',(body,close)=>{const name=h('input',{placeholder:'e.g. My annotated tournament games'});body.append(field('Collection name',name),h('div.dialog-actions',[button('Cancel',close),button('Create',async()=>{await api('collections',{name:name.value});close();go('studies');},'primary')]));});}
  function collectionRenameDialog(c){modal('Rename collection',(body,close)=>{
    const name=h('input',{value:c.name});
    body.append(field('Collection name',name),
      h('p.muted',{text:'The folder holding this collection’s PGN is renamed with it, so its games stay readable and its study folder manifest is rewritten. A name another collection already uses is refused.'}),
      h('div.dialog-actions',[button('Cancel',close),button('Save name',async()=>{
        if(!name.value.trim())throw new Error('Enter a collection name.');
        await api('collections/'+c.id,{name:name.value.trim()},'PUT');
        close();await refreshMeta();await go('studies');App.toast('Collection renamed');
      },'primary')]));name.focus();name.select();
  });}
  function collectionDeleteDialog(c){
    modal('Delete '+c.name+'?',(body,close)=>{
      const files=h('input',{type:'checkbox'});
      body.append(h('p',{text:c.games?'This removes '+c.games.toLocaleString()+' games from your library index, the collection itself, and its place in position search.':'This collection holds no games.'}),
        field('Also delete this collection\u2019s PGN files on disk',files),
        h('p.muted',{text:'Left unticked, the original PGN text stays in your library folder and only the index entries go. Study folders that referenced this collection are rewritten either way.'}),
        h('div.dialog-actions',[button('Cancel',close),button('Delete collection',async()=>{
          await api('collections/'+c.id+(files.checked?'?files=1':''),null,'DELETE');close();
          App.toast(c.name+' deleted');await go('studies');},'danger')]));
    });
  }
  function assignDialog(folder){modal('Add a collection to '+folder.name,(body,close)=>{const choices=select(state.collections.map(c=>[String(c.id),c.name]),String(state.collections[0]?.id||''));body.append(field('Collection',choices),h('p.muted',{text:'A collection belongs to one study folder. Its PGN remains in the library’s collections directory; the folder manifest records its location.'}),h('div.dialog-actions',[button('Cancel',close),button('Save',async()=>{if(!choices.value)throw new Error('Create a collection first.');await api('study/assign',{folder_id:folder.id,collection_id:Number(choices.value)});close();go('studies');},'primary')]));});}
  // Accounts that keep themselves current: the first sync brings in the history chosen
  // here, and every one after it asks only for what has been played since.
  function syncCard(){
    const list=h('div.sync-list'),site=select([['lichess','lichess'],['chesscom','chess.com']],'lichess'),name=h('input',{placeholder:'Username',autocomplete:'off',spellcheck:'false'});
    const history=select([['all','Every game'],['year','The last year'],['month','The last month'],['new','Only new games from now on']],'all');
    const automatic=h('input',{type:'checkbox',onchange:save}),minutes=select([['15','every 15 minutes'],['30','every half hour'],['60','every hour'],['360','every six hours'],['1440','once a day']],'30',save);
    let timer,wasBusy=false,lastFinished=null;
    CaissaAccount.fill(name,()=>site.value==='lichess');
    async function save(){try{draw(await api('sync/options',{automatic:automatic.checked,minutes:Number(minutes.value)},'PUT'));}catch(err){App.toast(err.message);}}
    const when=t=>{if(!t)return 'not synced yet';const m=Math.round((Date.now()/1000-t)/60);return m<2?'synced just now':m<90?'synced '+m+' minutes ago':m<2880?'synced '+Math.round(m/60)+' hours ago':'synced '+Math.round(m/1440)+' days ago';};
    function draw(data){
      if(!root.isConnected&&wasBusy)return;
      automatic.checked=data.options.automatic;minutes.value=String(data.options.minutes);minutes.disabled=!automatic.checked;
      list.replaceChildren(...data.accounts.map(a=>{const busy=data.syncing===a.id,waits=data.waiting===a.id;return h('div.sync-account',[h('div',[h('b',{text:a.user}),h('span.muted',{text:' · '+(a.service==='chesscom'?'chess.com':'lichess')+' → '+a.collection}),
        ...(busy||waits?[JobProgress.bar(busy?data.progress||{}:{},'Importing '+a.user)]:[]),
        h('p'+(a.last_error&&!busy&&!waits?'.error-message':'.muted'),{text:busy||waits?JobProgress.describe(waits?{waiting:true}:data.progress||{}):a.last_error?'Last sync failed: '+a.last_error:when(a.last_synced)+(a.last_synced?' · '+plural(a.last_added,'new game'):'')})]),
        h('div.toolbar',[button('Open games',async()=>{await refreshMeta();const c=state.collections.find(x=>x.name===a.collection);if(!c)throw new Error('No games have arrived yet.');state.filters={collection:String(c.id)};return go('database');},'quiet'),
          button('Sync now',()=>start(()=>api('sync/now',{id:a.id}))),button('Remove',async()=>{if(confirm('Stop syncing '+a.user+'? The games already imported stay.'))draw(await api('sync/'+a.id,null,'DELETE'));},'quiet')])]);}));
      list.hidden=!data.accounts.length;clearTimeout(timer);
      // A short sync can be over before it is ever seen running, so its finish is what counts.
      const finished=data.accounts.map(a=>a.id+':'+(a.last_synced||0)).join();if(lastFinished!==null&&finished!==lastFinished){wasBusy=true;AccountChip.refresh();}lastFinished=finished;
      if(data.syncing){wasBusy=true;JobProgress.watch('import');}
      if(data.syncing||data.waiting||expecting>Date.now())timer=setTimeout(()=>{if(root.isConnected)api('sync').then(draw).catch(()=>{});},700);
      else if(wasBusy){wasBusy=false;refreshMeta().then(importHistory).catch(()=>{});}
    }
    // The sync begins on its own thread a moment after it is asked for.
    let expecting=0;const start=async work=>{expecting=Date.now()+2500;draw(await work());};
    const add=button('Add and sync',async()=>{const wanted={service:site.value,user:name.value.trim(),history:history.value};if(!wanted.user)throw new Error('Enter the account’s username.');
      await Mentor.tokenFirst(shared(),wanted.service,async()=>{await start(()=>api('sync',wanted));name.value='';App.toast('Fetching games in the background. You can carry on working.');});},'primary');
    const root=h('section.card.sync-card',[h('div.card-head',[h('h2',{text:'My accounts'})]),h('div.card-pad',[h('p.muted',{text:'Save an account once and its new games keep arriving. Only games played since the last sync are downloaded.'}),list,
      h('div.sync-add',[field('Site',site),field('Account name',name),field('Bring in',history),add]),
      h('div.toolbar.sync-options',[h('label.toolbar',[automatic,'Sync automatically']),minutes]),PositionSearch.mention(shared(),'games','New games')])]);
    minutes.setAttribute('aria-label','How often to sync');
    api('sync').then(draw).catch(err=>{list.textContent=err.message;});
    return root;
  }
  async function imports(){await importHistory();content.append(heading('Bring your chess home','Add games','Your online games, anyone else’s, or files you already have.'),syncCard());const collection=h('input',{'data-suggest':'collection',autocomplete:'off',placeholder:'e.g. Tournament games'}),status=h('div.status-message'),pgn=h('textarea',{rows:9,placeholder:'Paste one game or an entire collection in PGN format…'}),files=h('input',{type:'file',accept:'.pgn',multiple:true});
    // The file names itself; a name you typed yourself is never overwritten.
    let namedByHand=false;collection.addEventListener('input',()=>{namedByHand=true;});
    files.addEventListener('change',()=>{if(!files.files.length)return;
      if(!namedByHand||!collection.value.trim())collection.value=files.files[0].name.replace(/\.[^.]*$/,'').trim()||'Imported games';});
    async function imported(data){status.textContent=`Added ${data.added} games · ${data.duplicates} duplicates · ${data.skipped||0} skipped`;await refreshMeta();await importHistory();}
    const paste=card('From a file or the clipboard',h('div.card-pad',[field('Collection name (required)',collection),field('Choose PGN files',files),pgn,h('div.toolbar',{style:{marginTop:'12px'}},[button('Import PGN',async()=>{if(!collection.value.trim())throw new Error('Name the collection these games should go into.');status.textContent='Importing…';watchImport();if(files.files.length){let totals={added:0,duplicates:0,skipped:0};for(const f of files.files){const result=await api('games',{pgn:await pgnText(f),collection:collection.value});for(const k of Object.keys(totals))totals[k]+=result[k]||0;}await imported(totals);}else await imported(await api('games',{pgn:pgn.value,collection:collection.value}));},'primary')]),status]));
    const source=select([['lichess','lichess'],['chesscom','chess.com']],'lichess'),online_collection=h('input',{'data-suggest':'collection',autocomplete:'off',value:'lichess imports'}),user=h('input',{placeholder:'Username'}),max=h('input',{type:'number',value:100,min:1}),onlineStatus=h('p.status-message');
    // Asking for everything means not knowing how many are coming, so the server
    // streams the export and writes it in batches instead of holding it in memory.
    const everything=h('input',{type:'checkbox'});
    const maxField=field('Maximum games',max);
    everything.addEventListener('change',()=>{maxField.hidden=everything.checked;});
    const fillOnlineUser=CaissaAccount.fill(user,()=>source.value==='lichess');
    source.addEventListener('change',fillOnlineUser);
    // The server already falls back to the token stored in Settings, so a connected
    // account should never be asked to paste one again.
    const tokenNote=h('p.account-note');
    const showToken=CaissaAccount.watch(tokenNote,data=>{
      tokenNote.hidden=source.value!=='lichess';
      tokenNote.replaceChildren(...(data.connected?[h('b',{text:'lichess connected'}),
        h('span',{text:' · importing as '+data.username+'. The token saved in Settings is used, so there is nothing to paste.'})]
        :[h('span',{text:'Not connected to lichess. Your own games arrive more than twice as fast once you are. '}),h('button.linkish',{type:'button',text:'Connect first',onclick:act(()=>Mentor.tokenFirst(shared(),'lichess',null))})]));
    });
    source.addEventListener('change',showToken);
    let onlineNamedByHand=false;online_collection.addEventListener('input',()=>{onlineNamedByHand=true;});
    source.addEventListener('change',()=>{if(!onlineNamedByHand)online_collection.value=source.value==='lichess'?'lichess imports':'chess.com imports';});
    const online=card('Another player’s games',h('div.card-pad',[field('Service',source),field('Collection name',online_collection),field('Username',user),
      h('label.toolbar',[everything,'Import every game on the account']),maxField,tokenNote,
      button('Import account games',async()=>{
        if(!online_collection.value.trim())throw new Error('Name the collection these games should go into.');
        if(!user.value.trim())throw new Error('Enter a username.');
        await Mentor.tokenFirst(shared(),source.value,async()=>{
        onlineStatus.textContent=everything.checked?'Downloading every game — this can take a while for a large account…':'Downloading games…';
        watchImport();
        const result=await api('import/'+source.value,{user:user.value,all:everything.checked,
          max:everything.checked?0:Number(max.value),collection:online_collection.value.trim()});
        onlineStatus.textContent=`Added ${result.added} games · ${result.duplicates} duplicates`
          +(result.linked?` · ${result.linked} linked from other collections`:'');
        });
      },'primary'),onlineStatus,
      h('p.muted',{text:'Downloads need a connection. Imported games stay available offline. Every game on a busy account can be tens of thousands of games and several minutes of download; progress is shown in the corner and the import can be undone afterwards.'})]));
    const path=h('input',{placeholder:'C:\\Chess\\TWIC or https://…/games.zip'}),pathStatus=h('p.status-message');const bulk=card('A folder, an archive or a web address',h('div.card-pad',[field('Local path or URL',path),h('p.muted',{text:'Stream PGN, ZIP, GZ, BZ2 or optional ZST archives. A folder is scanned recursively. For CBH, CBV and SI4, export to PGN in the originating application.'}),button('Import source',async()=>{pathStatus.textContent='Reading source…';watchImport();const result=await api('import/source',{path:path.value,collection:collection.value});pathStatus.textContent=`Added ${result.added} games · ${result.duplicates} duplicates`;},'primary'),pathStatus]));
    const studyCard=card('Something else?',h('div.card-pad.elsewhere',[
      h('div.next-row',[h('div',[h('strong',{text:'Lichess studies'}),h('p.muted',{text:'All of yours, private ones too'})]),button('Studies',()=>go('studies'))]),
      h('div.next-row',[h('div',[h('strong',{text:'A master’s games'}),h('p.muted',{text:'By player and opening'})]),button('Master games',()=>go('masters'))])]));
    const repertoireCard=card('Opening repertoire',h('div.card-pad',[
      h('p.muted',{text:'A lichess study exported as PGN becomes drillable lines. Chapters and variations are read as separate lines; the file itself is filed under Opening trees rather than the game database.'}),
      h('div.toolbar',[button('Import repertoire PGN',()=>importRepertoire(),'primary'),button('Open your repertoires',()=>go('repertoire'))])]));
    content.append(h('div.settings-grid',[paste,h('div.section-stack',[online,bulk,repertoireCard,studyCard])]));await importHistory();}
  // A gigabase changes what this module is for. With ten million games attached there
  // is no browsing: you come here to find one game, or to cut a few hundred out of the
  // ten million and study those. So the search leads, the acquisition cards move to the
  // bottom, and everything that makes a collection hands it straight to the indexer —
  // because the explorer and the Player Lab read indexed collections, never the base.
  const bytesLabel=n=>n>=1e9?(n/1e9).toFixed(1)+' GB':n>=1e6?Math.round(n/1e6)+' MB':Math.round(n/1e3)+' KB';
  async function masters(){
    const data=await api('masters/references');
    const base=data.references[0]||null;
    content.append(heading('Learn from the great games','Master games',
      'Fetch a master’s games in your opening, then study, drill or compare them.',
      []));
    content.append(Mentor.mentorCard(shared()));
    if(base)content.append(referenceStrip(base,data));
    else content.append(attachOffer(data));
    if(base)await baseSearch(base);
    content.append(h('details.card',{open:!base},[h('summary.card-pad',{text:'This week’s tournaments'}),
      h('div.card-pad',[await acquisitionCards()])]));
  }
  // What is attached, how big it is, and whether its file is still where it should be.
  function referenceStrip(base,data){
    const rest=data.references.slice(1);
    const body=h('div.card-pad',[
      h('div.reference-head',[
        h('div',[h('div.eyebrow',{text:base.complete?'Reference base':'Reference base · unfinished'}),
          h('h3',{text:base.name}),
          h('p.muted',{text:base.games.toLocaleString()+' games · '+bytesLabel(base.bytes)+' · read in place from '+base.path})]),
        ...menu([['Browse in the database',()=>{state.filters={collection:String(base.id)};state.offset=0;return go('database');}],
          ['Attach another base',()=>go('imports')],null,
          ['Detach this base',async()=>{
            if(!confirm('Forget '+base.games.toLocaleString()+' games from '+base.name+'?\n\nThe PGN on disk is not touched.'))return;
            try{await api('masters/detach',{collection:base.id});}
            catch(err){
              // Collections carved out of the base link to its games, so they go too.
              if(!confirm(err.message+'\n\nDetach anyway?'))return;
              await api('masters/detach',{collection:base.id,force:true});
            }
            App.toast('Base detached');await refreshMeta();return go('masters');}],'More actions for this base'])]),
      ...(base.missing?[h('p.error-message',{text:'The PGN this base points at is no longer at '+base.path+'. Put it back, or detach the base and attach it again from its new home.'})]:[]),
      // A scan that did not reach the end left some unknown fraction of the file
      // indexed. Saying "149,383 games" without saying "so far" would be a lie.
      ...(base.complete?[]:[h('div.card-pad.reference-unfinished',[
        h('p',{text:'This scan did not finish, so only the '+base.games.toLocaleString()+' games it reached are searchable. Attaching again starts it over and replaces them.'}),
        h('div.toolbar',[button('Finish attaching '+base.name,async()=>{
          watchImport();
          const out=await api('import/reference',{path:base.path,collection:base.name});
          App.toast(out.added.toLocaleString()+' games attached',6000);
          await refreshMeta();return go('masters');},'primary')])])]),
      ...rest.map(r=>h('p.muted',{text:'Also attached: '+r.name+' · '+r.games.toLocaleString()+' games'+(r.missing?' · file missing':'')}))]);
    return h('section.card',[body]);
  }
  // No base yet: offer the one already sitting in the library before offering a picker.
  function attachOffer(data){
    const ready=data.attachable[0];
    const status=h('p.status-message');
    const path=h('input',{value:ready?ready.path:'',placeholder:data.folder+'/YourBase.pgn'});
    async function attach(){
      if(!path.value.trim())throw new Error('Give the PGN’s path inside your library folder.');
      const name=path.value.trim().split(/[\\/]/).pop().replace(/\.pgn$/i,'');
      status.textContent='Scanning the base. This reads the file once and copies nothing…';
      watchImport();
      try{
        const out=await api('import/reference',{path:path.value.trim(),collection:'Reference / '+name});
        status.textContent=out.added.toLocaleString()+' games attached.';
      }catch(err){status.textContent='';throw err;}
      await refreshMeta();await go('masters');
    }
    return h('div.section-stack',[...(ready?[]:[h('section.card.card-pad.get-base',[h('div',[h('h2',{text:'Search games between the best players'}),
        h('p.muted',{text:'Hundreds of thousands of over-the-board games between players over 2400. Caissa walks you through the download and does the rest.'})]),button('Get the database',()=>{state.setupStep='base';return go('setup');},'primary')])]),
      h(ready?'section.card.card-pad':'details.card.card-pad',[ready?h('div.eyebrow',{text:'Reference base'}):h('summary',{text:'Use a database you already have'}),
      ...(ready?[h('h3',{text:'A base is ready to attach'})]:[]),
      h('p.muted',{text:ready
        ?ready.name+' · '+bytesLabel(ready.bytes)+' is sitting in your '+data.folder+' folder. Attaching scans it once and records where each game starts; the PGN is read where it lies and never copied.'
        :'Put a large PGN — Lumbras GigaBase, a ChessBase export, any archive you have the right to use — in the '+data.folder+' folder inside your library, then attach it here. It is read in place, so a ten-gigabyte base costs ten gigabytes, not twenty.'}),
      field('PGN inside your library',path),
      h('div.toolbar',[button(ready?'Attach '+ready.name:'Attach this base',attach,ready?'primary':''),
        button('Where is my library?',()=>go('settings'))]),status])]);
  }
  // Searching ten million games is a database query, so it asks the database. Results
  // are a sample you can open; the two buttons under them are what the module is for.
  async function baseSearch(base){
    const player=h('input',{placeholder:'Surname, e.g. Carlsen',list:'master-player-names',autocomplete:'off'});
    const names=h('datalist',{id:'master-player-names'});let nameTimer,nameRequest=0;
    async function suggest(){const id=++nameRequest;
      try{const found=await api('masters/players?'+new URLSearchParams({q:player.value.trim()}));
        if(id===nameRequest)names.replaceChildren(...found.players.map(p=>h('option',{value:p.name,label:p.source})));}
      catch(err){/* typing still works */}}
    player.addEventListener('input',()=>{clearTimeout(nameTimer);nameTimer=setTimeout(suggest,220);});
    const colour=colourSelect(''),outcome=outcomeSelect('');
    const opponent=h('input',{placeholder:'Any opponent','data-suggest':'player',autocomplete:'off'});
    const event=h('input',{placeholder:'Name it starts with, e.g. Tata Steel','data-suggest':'event',autocomplete:'off'});
    const picker=openingPicker(hit=>{if(hit.eco_from){eco.value=hit.eco_from;ecoEnd.value=hit.eco_to||hit.eco_from;}});
    const eco=h('input',{placeholder:'B90','aria-label':'ECO from'}),ecoEnd=h('input',{placeholder:'B99','aria-label':'ECO through'});
    const yearFrom=h('input',{type:'number',min:1475,max:2100,placeholder:'From year','aria-label':'Year from'});
    const yearTo=h('input',{type:'number',min:1475,max:2100,placeholder:'Through year','aria-label':'Year through'});
    const minElo=h('input',{type:'number',min:0,max:3500,placeholder:'e.g. 2500'});
    const results=h('div.masters-results'),summary=h('p.status-message');
    let lastFilters=null,lastTotal=0,lastOpening='';
    function filters(){
      const next={collection:String(base.id)};
      // The field asks for a surname, and a surname is a prefix an index can answer.
      // "%Carlsen%" cannot use one, and on ten million games that is half a minute.
      if(player.value.trim())next[(colour.value||'player')+'_prefix']=player.value.trim();
      if(opponent.value.trim())next.query=opponent.value.trim();
      if(event.value.trim())next.event_prefix=event.value.trim();
      if(outcome.value)next.outcome=outcome.value;
      if(eco.value.trim())next.eco=eco.value.trim().toUpperCase();
      if(ecoEnd.value.trim())next.eco_to=ecoEnd.value.trim().toUpperCase();
      if(!eco.value.trim()&&picker.input.value.trim())next.opening=picker.input.value.trim();
      if(minElo.value)next.min_elo=minElo.value;
      if(yearFrom.value.trim())next.date_from=yearFrom.value.trim()+'-01-01';
      if(yearTo.value.trim())next.date_to=yearTo.value.trim()+'-12-31';
      return next;
    }
    async function search(){
      const chosen=filters();
      if(Object.keys(chosen).length<2)throw new Error('Name a player, event, opening or year first: the whole base is not a search.');
      // Naming a person or an event lets the search read an index. Everything else —
      // a rating floor, a year range, free text — has to consider most of the base, and
      // on ten million games that is seconds rather than milliseconds. Say so.
      const narrowed=chosen.player_prefix||chosen.white_prefix||chosen.black_prefix||chosen.event_prefix;
      results.replaceChildren(h('p.muted',{text:narrowed
        ?'Searching '+base.games.toLocaleString()+' games…'
        :'Reading most of the base — a search with no player or tournament takes a few seconds…'}));
      const found=await api('games?'+new URLSearchParams({...chosen,limit:40,sort:'elo'}));
      lastFilters=chosen;lastTotal=found.total;
      // What these games are actually called. An ECO range is how the search is made,
      // not what it is: nobody files a collection under "B90–B99" when the games in it
      // are the Najdorf. The commonest opening among the matches is that name, and it
      // comes from the games themselves rather than a lookup table.
      const named={};
      for(const g of found.games)if(g.opening)named[g.opening]=(named[g.opening]||0)+1;
      lastOpening=Object.keys(named).sort((a,b)=>named[b]-named[a])[0]||'';
      summary.textContent=found.total.toLocaleString()+' games match'+(found.total>40?' · the 40 highest rated are shown':'');
      results.replaceChildren(...found.games.map(g=>h('div.masters-hit',[
        h('button.linkish',{type:'button',text:(g.white||'?')+' — '+(g.black||'?'),
          title:'Open this game on the analysis board',onclick:act(()=>openGame(g.id))}),
        h('small',{text:[g.white_elo&&g.black_elo?g.white_elo+'/'+g.black_elo:'',g.event,
          (g.date||'').replace(/\./g,'-').replace(/-00/g,''),g.result,
          g.eco?g.eco+(g.opening?' · '+g.opening:''):g.opening,
          Math.ceil((g.ply_count||0)/2)+' moves'].filter(Boolean).join(' · ')})])));
      if(!found.games.length)results.replaceChildren(h('p',{text:'Nothing in the base matches. Names are stored as “Surname, First” — a surname on its own is the surest search.'}));
    }
    async function collect(){
      if(!lastFilters)throw new Error('Search first, then save what you found.');
      if(!lastTotal)throw new Error('That search matched nothing, so there is nothing to save.');
      // Masters / player / opening, the way the rest of the library nests. A player
      // ends up with one shelf carrying a collection per line you looked up, rather
      // than a flat list of long names that all begin the same way.
      const from=eco.value.trim().toUpperCase(),to=ecoEnd.value.trim().toUpperCase();
      const line=picker.input.value.trim()||lastOpening
        ||(from&&to&&from!==to?'ECO '+from+'–'+to:from||to||'');
      const span=yearFrom.value.trim()&&yearTo.value.trim()
        ?yearFrom.value.trim()+'–'+yearTo.value.trim():yearFrom.value.trim()||yearTo.value.trim();
      const won={win:'wins',loss:'losses',draw:'draws'}[outcome.value]||'';
      const detail=[line,won,event.value.trim(),span].filter(Boolean).join(' ');
      const suggested=['Masters',player.value.trim()||'Selection',detail].filter(Boolean).join(' / ');
      modal('Save this search as a collection',(body,close)=>{
        const name=h('input',{value:suggested});
        const index=h('input',{type:'checkbox',checked:true});
        body.append(h('p.muted',{text:lastTotal.toLocaleString()+' games will be shelved into a collection of their own, named for the search that found them. The games are not copied — the collection points at the same PGN the base does.'}),
          field('Collection name',name),
          h('label.toolbar',[index,'Make it searchable by position, so the opening explorer and Player Lab can read it']),
          h('p.muted',{text:'The base itself stays out of position search: ten million games would be hundreds of millions of positions.'}),
          h('div.dialog-actions',[button('Cancel',close),button('Save collection',async()=>{
            const out=await api('collections/link',{name:name.value.trim(),filters:lastFilters});
            close();
            if(!out.matched){App.toast('Nothing matched, so no collection was made.',5000);return;}
            await refreshMeta();
            if(index.checked){JobProgress.watch('index');await api('study/index',{collection:out.id});
              App.toast(out.matched.toLocaleString()+' games saved as '+out.collection+' · making them searchable now',6000);}
            else App.toast(out.matched.toLocaleString()+' games saved as '+out.collection,5000);
            state.filters={collection:String(out.id)};state.offset=0;await go('database');
          },'primary')]));
      });
    }
    const form=h('section.card.masters-search',[h('div.card-pad',[
      h('h2',{text:'Find a game'}),
      h('p.muted',{text:'Every field narrows the same search. A surname alone finds a career; add an opening or a year range and you have a study collection.'}),
      h('div.filters',[field('Player',player),field('Colour',colour),field('Outcome',outcome)]),names,
      h('div.filters',[field('Opponent or free text',opponent),field('Tournament',event),field('Minimum rating',minElo)]),
      h('div.filters',[field('Opening name',picker.input),field('ECO from',eco),field('ECO through',ecoEnd)]),picker.list,
      h('div.filters',[field('Year from',yearFrom),field('Year through',yearTo)]),
      actionRow(button('Search',search,'primary'),
        [button('Save as a collection',collect,'quiet'),
         button('Open in the database',()=>{if(!lastFilters)throw new Error('Search first.');
           state.filters={...lastFilters};state.offset=0;return go('database');},'quiet'),
         button('Clear',()=>{for(const box of [player,opponent,event,eco,ecoEnd,minElo,yearFrom,yearTo,picker.input])box.value='';
           colour.value='';outcome.value='';results.replaceChildren();summary.textContent='';
           lastFilters=null;lastOpening='';},'quiet')]),
      summary,results])]);
    content.append(form);
    for(const box of [player,opponent,event,eco,ecoEnd,minElo,yearFrom,yearTo])
      box.addEventListener('keydown',e=>{if(e.key==='Enter')act(search)(e);});
    suggest();
  }
  // Ways to get games when there is no base, kept together and out of the way when
  // there is one.
  async function acquisitionCards(){
    const week=h('input',{type:'number',placeholder:'TWIC issue number',min:1}),status=h('p.status-message');
    return h('div',[
      h('div.cards-grid',[
        h('section.card.study-card',[h('div.eyebrow',{text:'Weekly tournament games'}),h('h3',{text:'The Week in Chess'}),
          h('p.muted',{text:'A base is a snapshot. TWIC keeps it current: each issue is the week just played.'}),
          field('Issue number',week),
          button('Import issue',async()=>{if(!Number(week.value))throw new Error('Enter a TWIC issue number.');
            status.textContent='Downloading and importing…';watchImport();
            const r=await api('import/source',{path:'https://theweekinchess.com/zips/twic'+Number(week.value)+'g.zip',collection:'Masters / TWIC'});
            status.textContent=`${r.added} games added · ${r.duplicates} duplicates`;await refreshMeta();},'primary'),
          status,link('Browse TWIC issues','https://theweekinchess.com/twic')]),
        ])]);
  }
  const tactics=()=>PuzzlesView.mount(content,{...shared(),extras:tacticsExtras});
  function choosePromotion(choose){modal('Promote pawn',(body,close)=>body.append(h('div.toolbar',[['q','Queen'],['r','Rook'],['b','Bishop'],['n','Knight']].map(([p,name])=>button(name,()=>{close();choose(p);})))));}
  function tacticsExtras(){const grid=h('div.cards-grid.puzzle-extras');grid.append(h('section.card.study-card',[h('div.eyebrow',{text:'Chess Tempo'}),h('h3',{text:'Your tactics trainer'}),h('p.muted',{text:'We recommend Chess Tempo as the best place to train tactics. Use your own account and training history. The native app opens the trainer in its own embedded window.'}),button('Open Chess Tempo',async()=>{if(window.pywebview?.api?.open_tactics)await window.pywebview.api.open_tactics();else window.open('https://chesstempo.com/chess-tactics/','_blank','noopener');},'primary')]));const puzzles=state.collections.filter(c=>c.kind==='puzzles'||/tactic|puzzle|problem/i.test(c.name));grid.append(h('section.card.study-card',[h('div.eyebrow',{text:'Offline problem sets'}),h('h3',{text:'Train your own positions'}),h('p.muted',{text:'Import your authorized PGN exports into a collection named Tactics. Open a problem and choose Train blindfolded to recall its solution.'}),button('Import problem set',()=>go('imports')),...puzzles.map(c=>button(c.name+' · '+c.games,()=>{state.filters={collection:String(c.id),kind:c.kind||'games'};go('database');}))]));return grid;}
  // A lichess personal access token, kept in the local library and never handed back
  // out to the page. It is what makes private studies reachable: without study:read
  // lichess will not even admit an unlisted study exists.
  // Games arrive on their own once this is on: the server asks lichess every so often
  // what has been played since it last looked, and files the answer. Switching it on
  // starts from now — nobody wants a decade of blitz for ticking a box — so the manual
  // importer is still how you bring in history.
  function autoImportControls(){
    const enabled=h('input',{type:'checkbox'});
    const every=select([['5','Every 5 minutes'],['15','Every 15 minutes'],['30','Every half hour'],
                        ['60','Every hour'],['180','Every three hours'],['720','Twice a day']],'15');
    const collection=h('input',{'data-suggest':'collection',autocomplete:'off',value:'My lichess games'});
    const most=select([['10','10'],['50','50'],['100','100'],['300','300']],'50');
    const rated=h('input',{type:'checkbox'});
    const indexAfter=h('input',{type:'checkbox'});
    const report=h('p.status-message',{role:'status'});
    const options=h('div',{hidden:true},[
      h('div.toolbar',[field('How often',every),field('Most games per check',most)]),
      field('Collection',collection),
      h('label.toolbar',[rated,'Rated games only']),
      h('label.toolbar',[indexAfter,'Make new games searchable by position after each import']),
    ]);
    const checkNow=button('Check lichess now',async()=>{
      report.textContent='Asking lichess…';
      const out=await api('lichess/autoimport',{},'POST');
      App.toast(out.added?(out.added===1?'1 new game imported':out.added+' new games imported')
                         :'Nothing new since the last check');
      show(out.status);
    });
    const root=h('div.autoimport',[
      h('div.divider'),h('div.eyebrow',{text:'Automatic imports'}),
      h('label.toolbar',[enabled,'Import my games as they are played']),
      options,h('div.toolbar',[checkNow]),report]);
    function ago(stamp){
      if(!stamp)return 'not yet';
      const seconds=Math.max(0,Math.round(Date.now()/1000-stamp));
      if(seconds<90)return 'just now';
      if(seconds<5400)return Math.round(seconds/60)+' minutes ago';
      return Math.round(seconds/3600)+' hours ago';
    }
    // Controls are only filled from the server on the first read. Echoing every
    // response back into them makes a second change race the first one's reply and
    // lose it — and makes the inputs jump under the reader's hands.
    function show(data,initial){
      if(initial){
        enabled.checked=!!data.enabled;every.value=String(data.interval_minutes);
        collection.value=data.collection;most.value=String(data.max_games);
        rated.checked=!!data.rated_only;indexAfter.checked=!!data.index_after;
      }
      options.hidden=!enabled.checked;
      const brought=data.total_added===1?'1 game':data.total_added+' games';
      report.textContent=data.last_error?'Last check failed: '+data.last_error
        :data.enabled?'Watching '+(data.user||'your account')+' · last checked '+ago(data.last_checked)
          +' · '+brought+' imported since this app started'
        :'Off. Your games arrive only when you import them by hand.';
    }
    // Send the whole form on any change, so two quick edits cannot overwrite each other.
    async function save(){
      show(await api('lichess/autoimport',{
        enabled:enabled.checked,interval_minutes:Number(every.value),
        collection:collection.value,max_games:Number(most.value),
        rated_only:rated.checked,index_after:indexAfter.checked},'PUT'));
    }
    for(const control of [enabled,every,most,collection,rated,indexAfter])
      control.addEventListener('change',act(save));
    api('lichess/autoimport').then(data=>show(data,true)).catch(err=>{report.textContent=err.message;});
    return root;
  }
  async function lichessAccount(){
    const status=h('p.status-message',{role:'status'});
    const badge=h('p.account-badge',{'aria-live':'polite'});
    const detail=h('p.muted');
    const token=h('input',{type:'password',placeholder:'lip_… paste your token here',autocomplete:'off',spellcheck:false});
    const tokenField=field('Personal access token',token);
    const actions=h('div.toolbar');
    const watcher=h('div');
    const body=h('div.card-pad',[
      badge,
      h('p.muted',{text:'Connect your lichess account to import your own games and your private or unlisted studies. The token is stored in your local library and is never sent anywhere but lichess. Once it is connected, your username fills itself in across Caissa and no import asks for the token again.'}),
      detail,tokenField,actions,status,watcher]);
    async function refresh(){
      const data=await api('lichess/account');CaissaAccount.set(data);
      actions.replaceChildren();
      badge.dataset.state=data.connected?'connected':'off';
      badge.textContent=data.connected?'Connected as '+(data.title?data.title+' ':'')+data.username:'Not connected';
      tokenField.hidden=false;
      if(data.connected){
        const scopes=(data.scopes||[]).join(', ')||'no scopes reported';
        detail.replaceChildren(h('span',{text:'Token permissions: '+scopes}));
        status.textContent=data.can_read_studies===false
          ?'This token cannot read studies. Create a new one including study:read to import private studies.':'';
        token.value='';token.placeholder='Stored — paste a new token to replace it';
        actions.append(button('Import all my studies',async()=>{await api('lichess/studies/sync',{});await go('imports');document.querySelector('.study-sync')?.scrollIntoView({block:'center'});}),button('Choose studies',()=>lichessStudies(),'quiet'),
          button('Import my games',()=>go('imports')),
          button('Forget this token',async()=>{CaissaAccount.set(await api('lichess/account',null,'DELETE'));await refresh();App.toast('The lichess token was removed from your library.');},'danger'));
        watcher.replaceChildren(autoImportControls());
      }else{
        watcher.replaceChildren();
        detail.replaceChildren(link('Create a token with the right permissions',data.token_url));
        status.textContent=data.error?'The stored token was rejected: '+data.error:'';
        actions.append(button('Connect account',async()=>{
          if(!token.value.trim())throw new Error('Paste the token from lichess first.');
          status.textContent='Checking the token with lichess…';
          const saved=await api('lichess/account',{token:token.value.trim()},'PUT');
          CaissaAccount.set(saved);
          App.toast('Connected to lichess as '+saved.username);
          await refresh();
        },'primary'));
      }
      actions.append(h('a.btn',{href:data.token_url,target:'_blank',rel:'noopener',text:'Open lichess token page'}));
    }
    await refresh().catch(err=>{status.textContent=err.message;});
    return card('lichess account',body);
  }
  // Studies are reference material rather than games played, so they are filed under
  // their own collection kind and stay out of the game database.
  async function lichessStudies(){
    const data=await api('lichess/studies');
    if(!data.studies.length)throw new Error('lichess lists no studies for '+data.user+'. A private study needs a token carrying study:read.');
    modal('Import lichess studies',(body,close)=>{
      const boxes=data.studies.map(s=>{
        const box=h('input',{type:'checkbox'});
        return {study:s,box,row:h('label.context-item.study-pick',[box,h('b',{text:s.name}),
          h('span.muted',{text:s.updated_at?' · updated '+new Date(s.updated_at).toLocaleDateString():''})])};
      });
      // Naming the collection after the study is what someone who just picked
      // "john games" will go looking for afterwards.
      const filing=select([['each','A collection per study, named after it'],
                           ['one','One collection for all of them']],'each');
      const collection=h('input',{'data-suggest':'collection',autocomplete:'off',value:'Lichess studies'});
      const collectionField=field('Collection name',collection);
      filing.addEventListener('change',()=>{collectionField.hidden=filing.value!=='one';});
      const asRepertoire=h('input',{type:'checkbox'});
      const repName=h('input',{value:'Lichess repertoire'});
      const colour=select([['w','White'],['b','Black']],'w');
      const repFields=h('div',{hidden:true},[field('Repertoire name',repName),field('You play',colour)]);
      const status=h('p.status-message');
      asRepertoire.addEventListener('change',()=>{repFields.hidden=!asRepertoire.checked;});
      body.append(h('p.muted',{text:data.authenticated
        ?'Signed in as '+data.user+'. Private and unlisted studies are listed here too.'
        :'Not signed in, so only public studies are listed. Connect your account in Settings to reach private ones.'}),
        h('div.toolbar',[button('Select all',()=>boxes.forEach(b=>{b.box.checked=true;})),
          button('Select none',()=>boxes.forEach(b=>{b.box.checked=false;}))]),
        h('div.study-picker',boxes.map(b=>b.row)),
        field('Save chapters into',filing),collectionField,
        h('label.toolbar',[asRepertoire,'Also build drillable repertoire lines from these studies']),repFields,
        h('p.muted',{text:'Studies are filed under their own kind, not the game database. After importing, the database opens on them; to find them later choose Study positions in its Content list.'}),
        status,
        h('div.dialog-actions',[button('Cancel',close),button('Import selected',async()=>{
          const picked=boxes.filter(b=>b.box.checked).map(b=>({id:b.study.id,name:b.study.name}));
          if(!picked.length)throw new Error('Choose at least one study.');
          if(filing.value==='one'&&!collection.value.trim())throw new Error('Name the collection these studies should go into.');
          status.textContent='Downloading '+picked.length+' studies from lichess…';
          watchImport();
          const result=await api('lichess/studies',{studies:picked,
            collection:filing.value==='one'?collection.value.trim():'',
            as_repertoire:asRepertoire.checked,name:repName.value.trim(),color:colour.value});
          close();
          const where=(result.collections||[]).join(', ')||'your library';
          App.toast(result.added+' chapters saved to '+where
            +(result.linked?' · '+result.linked+' linked from other collections':'')
            +(result.duplicates?' · '+result.duplicates+' already present':'')
            +(result.repertoire_lines?' · '+result.repertoire_lines+' repertoire lines added':'')
            +(result.failures.length?' · '+result.failures.length+' studies failed: '
              +result.failures.map(f=>(f.name||f.id)+' ('+f.error+')').join('; '):''),10000);
          await refreshMeta();
          // Studies are filed under their own kind, so the game database would not show
          // them by default. Land on them instead of leaving the reader to guess.
          const landed=state.collections.find(c=>c.name===(result.collections||[])[0]);
          if(landed){state.filters={kind:result.kind||'studies',collection:String(landed.id)};
            state.offset=0;await go('database');}
        },'primary')]));
      collectionField.hidden=true;          // per-study naming is the default
    });
  }
  async function settings(){content.append(heading('Make Caissa yours','Settings','Choose where your library lives and how your board looks.'));const holder=h('div.board-holder',{style:{maxWidth:'460px',margin:'auto'}});preview=new Board(holder,{viewOnly:true});preview.setPosition(new Chess());
    const swatches=h('div.swatches');Object.entries(themes).forEach(([name,colors])=>{const b=h('button.swatch'+((state.prefs.theme||'Sage')===name?'.active':''),{title:name,onclick:act(async()=>{state.prefs.theme=name;delete state.prefs.light;delete state.prefs.dark;await savePrefs();swatches.querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));light.value=colors[0];dark.value=colors[1];})},[h('span',{style:{background:`conic-gradient(${colors[1]} 25%,${colors[0]} 0 50%,${colors[1]} 0 75%,${colors[0]} 0)`,backgroundSize:'31px 22px'}}),h('small',{text:name})]);swatches.append(b);});
    const colors=themes[state.prefs.theme]||themes.Sage,light=h('input',{type:'color',value:state.prefs.light||colors[0],oninput:act(async()=>{state.prefs.light=light.value;await savePrefs();})}),dark=h('input',{type:'color',value:state.prefs.dark||colors[1],oninput:act(async()=>{state.prefs.dark=dark.value;await savePrefs();})});
    // Both pickers preview real artwork: the set on a light/dark square pair, the
    // treatment on whichever set is currently chosen.
    const pieceSetName=()=>state.prefs.pieceSet||'cburnett';
    const pair=(set,extra)=>h('span.piece-pair'+(extra||''),[h('img',{src:Board.pieceArt(set,'w','k'),alt:'','data-piece':'wk',loading:'lazy'}),h('img',{src:Board.pieceArt(set,'b','q'),alt:'','data-piece':'bq',loading:'lazy'})]);
    const treatments=thumbPicker('Piece treatment',[['classic','Natural'],['outline','Crisp contrast'],['wood','Warm wood'],['slate','Soft graphite']]
      .map(([value,text])=>[value,text,pair(pieceSetName(),'.treat-'+value)]),state.prefs.pieces||'classic',async value=>{state.prefs.pieces=value;await savePrefs();});
    const pieceSet=thumbPicker('Piece set',Board.PIECE_SETS.map(([value,text])=>[value,text,pair(value)]),pieceSetName(),async value=>{
      state.prefs.pieceSet=value;
      treatments.querySelectorAll('img[data-piece]').forEach(img=>{img.src=Board.pieceArt(value,img.dataset.piece[0],img.dataset.piece[1]);});
      await savePrefs();});
    content.append(LibraryTools.networkStatus(),await lichessAccount(),ChessSounds.settings({h,button,api},state.prefs,savePrefs));await storageSettings();
    const orientation=select([['w','White at the bottom'],['b','Black at the bottom']],state.prefs.orientation||'w',act(async()=>{state.prefs.orientation=orientation.value;await savePrefs();}));
    const coordinates=h('input',{type:'checkbox',checked:state.prefs.coordinates!==false,onchange:act(async()=>{state.prefs.coordinates=coordinates.checked;await savePrefs();})}),animate=h('input',{type:'checkbox',checked:state.prefs.animate!==false,onchange:act(async()=>{state.prefs.animate=animate.checked;await savePrefs();})});
    content.append(h('div.settings-grid',[card('Board & pieces',h('div.card-pad',[field('Board palette',swatches),h('div.toolbar',[field('Light squares',light),field('Dark squares',dark)]),field('Dark theme',h('input',{type:'checkbox',checked:!!state.prefs.darkMode,onchange:act(async e=>{state.prefs.darkMode=e.target.checked;await savePrefs();})})),field('Piece set',pieceSet),field('Piece treatment',treatments),field('Default orientation',orientation),field('Coordinates',coordinates),field('Animate moves and captures',animate),field('Animation duration',select([['100','Fast · 100 ms'],['200','Normal · 200 ms'],['350','Smooth · 350 ms'],['500','Slow · 500 ms']],String(state.prefs.animationMs||200),act(async e=>{state.prefs.animationMs=Number(e.target.value);await savePrefs();})))])),card('Preview',h('div.card-pad',[holder,h('p.muted',{style:{marginTop:'20px'},text:'Your palette applies to analysis, previews, and all seven blindfold exercises.'})]))]));
    const sections=[...content.children].slice(1),tabs=h('div.section-tabs',{'aria-label':'Settings sections'}),pane=h('div.settings-pane');
    const groups=[['Appearance',[sections.at(-1)]],['Sound',[sections[2]]],['Account & connection',sections.slice(0,2)],['Library & storage',sections.slice(3,-1)]];
    function show(label,nodes){pane.replaceChildren(...nodes.filter(Boolean));tabs.querySelectorAll('button').forEach(b=>{b.classList.toggle('active',b.dataset.section===label);b.setAttribute('aria-pressed',String(b.dataset.section===label));});}
    groups.forEach(([label,nodes])=>{const tab=button(label,()=>show(label,nodes));tab.dataset.section=label;tabs.append(tab);});
    // The lichess connection lives behind a tab, so the tab itself says whether there is one.
    const accountTab=tabs.querySelector('[data-section="Account & connection"]');
    CaissaAccount.watch(accountTab,data=>{
      accountTab.dataset.account=data.connected?'on':'off';
      accountTab.title=data.connected?'lichess connected as '+data.username:'No lichess account connected';
    });
    sections.forEach(n=>n.remove());content.append(tabs,pane);show(...groups[0]);applyPrefs();}
  document.addEventListener('DOMContentLoaded',async()=>{
    await App.persistenceReady;
    LibraryTools.init({positionStrip:why=>PositionSearch.strip(shared(),why),askWho:text=>Home.askWho(shared(),text,()=>go('openingbook')),h,api,button,field,select,heading,openGame,resizeBoard,actions,actionRow,menu,
      // From a node in the tree to the games that made it, without retyping a FEN.
      sparFrom,browsePosition:fen=>{state.filters={position:fen,kind:''};state.offset=0;return go('database');},
      // The explorer keeps its own orientation, separate from the analysis board's.
      explorerOrientation:()=>state.prefs.explorerOrientation||state.prefs.orientation||'w',
      saveExplorerOrientation:act(async side=>{state.prefs.explorerOrientation=side;await savePrefs();}),
      // Read once and cleared: a prefill belongs to the trip that carried it.
      explorerPrefill:()=>{const carried=state.explorerPrefill;state.explorerPrefill=null;return carried;},
      analyzeFen});
    const initial=location.hash;const originalGo=go; // App boots first so the original trainer stays intact.
    const root=document.getElementById('workspace');
    nav=h('nav.module-nav',{'aria-label':'Pages in this section'});
    groups=h('nav.group-nav',{'aria-label':'Sections'},['Home','Games','Analysis','Train'].map(group=>{
      const b=h('button',{type:'button',text:group,onclick:act(()=>go(lastIn[group]||modules.find(m=>m[2]===group)[0]))});b.dataset.group=group;return b;}));
    const settingsButton=h('button',{type:'button',text:'Settings',onclick:act(()=>go('settings'))});settingsButton.dataset.group='';
    groups.append(settingsButton);
    content=h('div.desk-body');
    root.append(h('header.topbar',[h('div.topbar-row',[h('button.topbar-brand',{type:'button','aria-label':'Caissa, home',onclick:act(()=>go('home'))},[
        h('img',{src:'assets/caissa-128.png',alt:'',width:30,height:30}),h('span',{text:'Caissa'})]),groups,h('button.topbar-find',{type:'button','aria-label':'Find anything',onclick:()=>Guide.find()},[h('span',{text:'Find…'}),h('kbd',{text:/Mac/.test(navigator.platform)?'⌘K':'Ctrl K'})]),Guide.helpButton(),...AccountChip.mount(shared())]),nav,TrainingPlan.mountBar(shared())]),
      h('div.desk',{role:'main'},[content]));
    try{const pref=await api('settings/appearance');state.prefs=JSON.parse(pref.value||'{}');}catch(err){/* Defaults remain usable if settings are unavailable. */}
    // The board page was rearranged: engine above the moves, as on lichess. An arrangement
    // saved for the old page would hide that, so it is let go once.
    if(state.prefs.layoutVersion!==2){delete state.prefs.analysisLayout;state.prefs.layoutVersion=2;}applyPrefs();ChessSounds.configure(state.prefs);
    Guide.init(shared());
    window.Caissa={state,api,go,serialize,openGame};window.addEventListener('beforeunload',e=>{
      if(state.boards.length){stashBoard();state.prefs.analysisLayout=state.boards[0].layout;
        fetch('/api/settings/appearance',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({value:JSON.stringify(state.prefs)}),keepalive:true}).catch(()=>{});}
      if(state.dirty||state.boards.some(b=>b.dirty)){e.preventDefault();e.returnValue='';}});
    watchImport();enableDropImport();
    JobProgress.watch('index');JobProgress.watch('studies');
    // Once the app has settled: games from before this existed, or from an import cut short.
    setTimeout(()=>{fetch('/api/positions/new',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(()=>{JobProgress.watch('index');window.dispatchEvent(new Event('caissa-positions-changed'));}).catch(()=>{});},4000);
    window.addEventListener('caissa-task-complete',()=>refreshMeta().then(()=>window.dispatchEvent(new Event('caissa-library-changed'))).catch(()=>{}));
    // Account syncs start on the server's own clock. The account in the top corner notices
    // them, puts their progress on show, and so gets the list refreshed once they finish.
    await go(initial.startsWith('#workspace/')?initial.split('/')[1]:new URLSearchParams(location.search).get('reader')==='1'?'books':'home');
  });
})();
