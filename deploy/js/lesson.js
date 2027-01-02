/* A live lesson: one board shared by a coach and a student. The same file runs inside
   Caissa and on the lesson page of the website, so it relies on nothing but the rules
   engine, the PGN reader and the board. */
window.Lesson=(function(){
  'use strict';
  const SITE='https://caissa.hxr.life',WHO={coach:'coach',student:'student'};
  function h(tag,attrs,children){
    if(window.App&&App.h)return App.h(tag,attrs,children);
    const [name,...classes]=tag.split('.'),e=document.createElement(name);e.className=classes.join(' ');
    if(Array.isArray(attrs)||attrs&&attrs.nodeType||typeof attrs==='string'){children=attrs;attrs=null;}
    for(const [k,v] of Object.entries(attrs||{})){if(v==null||v===false)continue;
      if(k==='text')e.textContent=v;else if(k.startsWith('on'))e.addEventListener(k.slice(2),v);else if(k==='value')e.value=v;else e.setAttribute(k,v===true?'':v);}
    for(const c of [].concat(children??[]))if(c||c===0)e.append(c);
    return e;
  }
  const button=(text,run,kind)=>h('button.btn'+(kind?'.'+kind:''),{type:'button',text,onclick:run});

  async function ask(server,path,token,options={}){
    let response;
    try{response=await fetch(server+'/api/lesson'+path,{...options,headers:{...(token?{Authorization:'Bearer '+token}:{}),...(options.body?{'Content-Type':'application/json'}:{})}});}
    catch(err){if(err.name==='AbortError')throw err;const e=new Error('The lesson service could not be reached.');e.offline=true;throw e;}
    const data=await response.json().catch(()=>null);
    if(!response.ok||!data){const e=new Error(data?.error||'The lesson service is not available at this address.');e.status=response.status;e.offline=!data;throw e;}
    return data;
  }
  const create=(server,role,name)=>ask(server,'',null,{method:'POST',body:JSON.stringify({role,name})});
  const link=(server,id,key)=>server+'/lesson#'+id+'.'+key;

  // A game as the service holds it: [parent, move] pairs, variations included, no comments.
  function pack(pgn,extra){
    const parsed=PGN.parse(pgn),t=parsed.root.headers||{},nodes=[];
    (function walk(node,parent){for(const child of node.children||[]){if(nodes.length>=1900)return;
      const g=new Chess(node.fenAfter),m=g.move(child.san);if(!m)continue;
      nodes.push([parent,m.from+m.to+(m.promotion||'')]);walk(child,nodes.length-1);}})(parsed.root,-1);
    const who=(name,elo)=>name&&name!=='?'?name+(elo&&elo!=='?'?' ('+elo+')':''):'';
    const players=[who(t.White,t.WhiteElo),who(t.Black,t.BlackElo)].filter(Boolean).join(' – ');
    const fen=t.FEN?new Chess(t.FEN).fen():'';
    return {title:t.ChapterName||players||t.Event||'Shared game',sub:[t.ChapterName?'':t.Opening,t.Result&&t.Result!=='*'?t.Result:'',(t.UTCDate||t.Date||'').replace(/\./g,'-').replace(/-?\?+/g,'')].filter(Boolean).join(' · '),fen,nodes,...extra};
  }

  /* ---------- games on lichess, asked for by this page itself ---------- */
  async function lichess(path,accept){
    let r;try{r=await fetch('https://lichess.org'+path,{headers:{Accept:accept}});}catch(err){throw new Error('lichess could not be reached, or that study is private.');}
    if(r.status===404)throw new Error('lichess has nothing under that name.');
    if(r.status===429)throw new Error('lichess asks for a minute’s pause. Try again shortly.');
    if(!r.ok)throw new Error('lichess did not answer. A private study cannot be opened here.');
    return r.text();
  }
  async function find(text){
    text=text.trim();
    const study=text.match(/lichess\.org\/study\/(\w{8})(?:\/(\w{8}))?/);
    if(study){const all=await lichess('/study/'+study[1]+(study[2]?'/'+study[2]:'')+'.pgn?clocks=false&comments=false','application/x-chess-pgn');
      return all.split(/\n\n(?=\[Event )/).filter(t=>t.trim()).slice(0,60).map(pgn=>pack(pgn));}
    const game=text.match(/lichess\.org\/(\w{8})/)||/^(?=.*\d)\w{8}(\w{4})?$/.test(text)&&[0,text.slice(0,8)];
    if(game)try{return [pack(await lichess('/game/export/'+game[1]+'?clocks=false&evals=false','application/x-chess-pgn'))];}catch(err){if(text.includes('/'))throw err;}
    const user=text.match(/^(?:https?:\/\/)?(?:lichess\.org\/)?@?\/?([\w-]{2,30})$/);
    if(!user)throw new Error('Paste a lichess game or study link, or type a username.');
    const pgns=await lichess('/api/games/user/'+encodeURIComponent(user[1])+'?max=15&opening=true&clocks=false&evals=false','application/x-chess-pgn');
    const out=pgns.split(/\n\n(?=\[Event )/).filter(t=>t.trim()&&!/\[Variant "(?!Standard|From Position)/.test(t)).map(pgn=>pack(pgn));
    if(!out.length)throw new Error('No games found for '+user[1]+'.');
    return out;
  }

  /* ---------- the room ---------- */
  function mount(root,opts){
    const server=opts.server,token=opts.id+'.'+opts.key,toast=opts.toast||(()=>{}),stop=new AbortController();
    let state=null,closed=false,tree=[],side='w',turned=false,sending=0,shownGame=null,listed='';
    const holder=h('div.board-holder'),board=new Board(holder,{viewOnly:false,onShapes:shapes=>act({do:'shapes',shapes:shapes.map(s=>s.square?{square:s.square,brand:s.brand}:{from:s.from,to:s.to,brand:s.brand})})});
    const people=h('div.lesson-people',{role:'status'}),banner=h('div.lesson-question',{role:'status',hidden:true}),moves=h('div.lesson-moves'),games=h('div.lesson-games'),chat=h('div.lesson-chat',{role:'log','aria-label':'Messages'}),
      promote=h('div.lesson-promote',{hidden:true}),control=h('div.toolbar'),nav=h('div.toolbar.lesson-nav'),trouble=h('p.lesson-trouble',{role:'alert',hidden:true}),title=h('h2');
    const mine=()=>state.control==='both'||state.control===state.role;

    async function act(body){
      if(!state||closed)return;sending++;
      try{take(await ask(server,'/act',token,{method:'POST',body:JSON.stringify(body)}));}
      catch(err){if(err.status===404)return over(err.message);toast(err.message);paint(true);}
      finally{sending--;}
    }
    function take(next){if(closed||state&&next.rev<state.rev)return;state=next;draw();opts.onState?.(state);}
    async function follow(){
      let pause=800;
      while(!closed)try{
        take(await ask(server,'?after='+(state?state.rev:0),token,{signal:stop.signal}));trouble.hidden=true;pause=800;
      }catch(err){
        if(closed)return;if(err.status===404&&!err.offline)return over(err.message);
        trouble.hidden=false;trouble.textContent=err.message+' Trying again…';
        await new Promise(done=>setTimeout(done,pause));pause=Math.min(15000,pause*1.7);
      }
    }
    function over(message){if(closed)return;close();root.replaceChildren(h('section.card.card-pad.lesson-over',[h('h2',{text:'The lesson is over'}),h('p',{text:message})]));opts.onOver?.();}
    function close(){closed=true;stop.abort();document.removeEventListener('keydown',keys);}

    // Moves are replayed here, and one that is not legal is simply not shown.
    function build(){
      const start=state.game.fen||Chess.DEFAULT_FEN,old=shownGame===state.current+'|'+start?tree:[];
      tree=state.game.nodes.map((n,i)=>{if(!n)return null;const was=old[i];if(was&&was.p===n[0]&&was.uci===n[1])return {...was,children:[]};
        return {p:n[0],uci:n[1],children:[]};});
      tree.forEach((n,i)=>{if(!n)return;const up=n.p<0?null:tree[n.p];if(n.p>=0&&!(up&&up.fen)){n.bad=true;return;}
        if(!n.fen){const g=new Chess(up?up.fen:start),m=g.move(n.uci);if(!m){n.bad=true;return;}n.san=m.san;n.fen=g.fen();n.ply=(up?up.ply:ply(start)-1)+1;}
        if(up)up.children.push(i);});
      shownGame=state.current+'|'+start;
    }
    const ply=fen=>{const p=fen.split(' ');return (Number(p[5]||1)-1)*2+(p[1]==='b'?1:0);};
    const fenAt=i=>i<0?state.game.fen||Chess.DEFAULT_FEN:tree[i]?.fen||Chess.DEFAULT_FEN;
    const roots=()=>tree.flatMap((n,i)=>n&&!n.bad&&n.p<0?[i]:[]);
    const next=i=>(i<0?roots():tree[i].children)[0];
    function last(){let i=state.game.at,n;while((n=next(i))!==undefined)i=n;return i;}

    function text(){
      const out=[];
      const move=(i,fresh)=>{const n=tree[i],white=n.ply%2===0;
        out.push(h('button.lesson-move'+(i===state.game.at?'.active':''),{type:'button',text:(white?n.ply/2+1+'. ':fresh?(n.ply-1)/2+1+'… ':'')+n.san,'aria-current':String(i===state.game.at),onclick:()=>act({do:'goto',at:i})}));};
      function line(list,fresh){
        while(list.length){const [main,...others]=list;move(main,fresh);fresh=false;
          for(const o of others){out.push(h('span.lesson-paren',{text:'('}));move(o,true);line(tree[o].children,false);out.push(h('span.lesson-paren',{text:')'}));fresh=true;}
          list=tree[main].children;}}
      line(roots(),true);
      moves.replaceChildren(...(out.length?out:[h('p.muted',{text:'Moves played on the board appear here.'})]));
      moves.querySelector('.active')?.scrollIntoView({block:'nearest'});
    }
    function paint(force){
      const at=state.game.at,fen=fenAt(at),g=new Chess(fen),n=tree[at];
      if(force||board.positionFen!==g.fen())board.setPosition(g,{animate:!force});
      board.setLastMove(n?[n.uci.slice(0,2),n.uci.slice(2,4)]:null);
      if(!board.drawing)board.setShapes((state.game.shapes[at]||[]).map(s=>({...s})));
      board.setMovable(mine()?{color:g.turnColor(),dests:g.destinationsMap(),onMove:(from,to)=>{
        const piece=g.get(from);if(piece?.type==='p'&&/[18]$/.test(to))pick(from+to);else play(from+to);}}:{color:null,dests:null});
    }
    const play=uci=>{const g=new Chess(fenAt(state.game.at));if(!g.move(uci))return;board.setPosition(g);act({do:'move',at:state.game.at,uci});};
    function pick(uci){promote.hidden=false;promote.replaceChildren(h('span',{text:'Promote to'}),...[['q','Queen'],['r','Rook'],['b','Bishop'],['n','Knight']].map(([k,label])=>button(label,()=>{promote.hidden=true;play(uci+k);})));promote.querySelector('button').focus();}

    function draw(){
      const other=state.role==='coach'?'student':'coach',name=state.names[other]||'Your '+WHO[other],coach=state.role==='coach';
      if(!turned&&shownGame===null&&state.game.fen)side=new Chess(state.game.fen).turnColor();
      build();board.setOrientation(side);paint();text();
      title.textContent=state.games[state.current].title;
      people.dataset.here=state.here[other]?'yes':'no';
      people.replaceChildren(h('i',{'aria-hidden':'true'}),h('span',{text:state.here[other]?name+' is here':state.joined[other]?name+' is away':'Waiting for your '+WHO[other]+' to open the link'}));
      const q=state.question;banner.hidden=!q&&mine();banner.dataset.tone=q?'ask':'wait';
      banner.replaceChildren(...(q?[h('strong',{text:coach?'You asked: '+(q.text||'find the move'):q.text||'Find the move'}),h('p',{text:coach?'The moves after this position are hidden from your student.':'Play your answer on the board. No engine, no peeking.'})]:mine()?[]:[h('p',{text:coach?'Your student has the board.':'Your coach has the board.'})]));
      control.replaceChildren(...(coach?[...(q?[button('Show the moves again',()=>act({do:'question',on:false}),'primary')]:[button('Ask a question here',question,'primary')]),
        ...[['both','Both move'],['coach','Only me'],['student','Only the student']].map(([who,label])=>{const b=button(label,()=>act({do:'control',who}),state.control===who?'active':'quiet');b.setAttribute('aria-pressed',String(state.control===who));return b;})]:[]));
      for(const b of nav.querySelectorAll('[data-steer]'))b.disabled=!mine();
      const all=JSON.stringify([state.games,state.current,mine(),!!q]);
      if(all!==listed){listed=all;const locked=!mine()||!coach&&!!q;games.replaceChildren(...state.games.map((g,i)=>h('button.lesson-game'+(i===state.current?'.active':''),{type:'button',disabled:locked,'aria-current':String(i===state.current),onclick:()=>{turned=false;return act({do:'open',game:i});}},[h('b',{text:g.title}),h('small',{text:g.sub})])));}
      if(chat.childElementCount!==state.chat.length||chat.dataset.last!==String(state.chat.at(-1)?.text)){chat.dataset.last=String(state.chat.at(-1)?.text);chat.replaceChildren(...state.chat.map(m=>h('p'+(m.who===state.role?'.mine':''),[h('b',{text:(m.who===state.role?'You':state.names[m.who]||'Your '+WHO[m.who])+': '}),m.text])));chat.scrollTop=chat.scrollHeight;}
    }
    function question(){const box=h('input',{placeholder:'What should they look for?',maxlength:300,'aria-label':'Your question'}),send=()=>{act({do:'question',on:true,text:box.value});};
      control.replaceChildren(box,button('Ask',send,'primary'),button('Cancel',()=>draw(),'quiet'));box.addEventListener('keydown',e=>{if(e.key==='Enter')send();});box.focus();}

    const step=to=>{if(state&&mine()&&to!==undefined&&to!==state.game.at)act({do:'goto',at:to});};
    const back=()=>state.game.at<0?undefined:tree[state.game.at].p;
    nav.append(...[['⏮','First position',()=>step(-1)],['←','One move back',()=>step(back())],['→','One move on',()=>step(next(state.game.at))],['⏭','Last move',()=>step(last())]].map(([t,label,run])=>{const b=button(t,()=>state&&run());b.setAttribute('aria-label',label);b.title=label;b.dataset.steer='';return b;}),
      button('Flip',()=>{side=side==='w'?'b':'w';turned=true;board.setOrientation(side);paint(true);}),
      (()=>{const b=button('Remove this move',()=>state.game.at>=0&&act({do:'cut',at:state.game.at}),'quiet');b.dataset.steer='';return b;})());
    function keys(e){if(!state||e.ctrlKey||e.metaKey||e.altKey||/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)||document.querySelector('dialog[open]'))return;
      if(e.key==='ArrowLeft'){e.preventDefault();step(back());}else if(e.key==='ArrowRight'){e.preventDefault();step(next(state.game.at));}}
    document.addEventListener('keydown',keys);

    const where=h('input',{placeholder:'Game or study link, or a username','aria-label':'Find on lichess',autocomplete:'off',spellcheck:'false'}),found=h('div.lesson-found');
    const look=async()=>{found.replaceChildren(h('p.muted',{role:'status',text:'Asking lichess…'}));
      try{const list=await find(where.value);if(list.length===1){found.replaceChildren();where.value='';return share(list[0],true);}
        found.replaceChildren(...list.map(g=>h('button.lesson-game',{type:'button',onclick:()=>{found.replaceChildren();share(g,true);}},[h('b',{text:g.title}),h('small',{text:g.sub})])));}
      catch(err){found.replaceChildren(h('p.error-message',{role:'alert',text:err.message}));}};
    where.addEventListener('keydown',e=>{if(e.key==='Enter')look();});
    const share=(game,now)=>{turned=false;shownGame=now&&mine()?null:shownGame;return act({do:now&&mine()?'load':'share',...game});};
    const say=h('input',{placeholder:'Write a message','aria-label':'Message',maxlength:500,autocomplete:'off'}),post=()=>{if(say.value.trim())act({do:'chat',text:say.value});say.value='';};
    say.addEventListener('keydown',e=>{if(e.key==='Enter')post();});
    const part=(name,children)=>h('section.card.lesson-part',[h('div.card-head',[h('h2',{text:name})]),h('div.card-pad',children)]);
    root.replaceChildren(h('div.lesson-grid',[h('div.lesson-board',[people,trouble,banner,holder,promote,nav,control]),
      h('div.section-stack',[h('section.card.lesson-part',[h('div.card-head',[title]),h('div.card-pad',[moves])]),
        part('Games in this lesson',[games,...(opts.share?[h('div.toolbar',[button('Share from my library',()=>opts.share(share))])]:[]),h('div.lesson-add',[where,button('Open from lichess',look)]),found]),
        part('Messages',[chat,h('div.lesson-add',[say,button('Send',post)])])])]));
    if(opts.name)ask(server,'/act',token,{method:'POST',body:JSON.stringify({do:'name',name:opts.name})}).catch(()=>{});
    opts.ready?.(holder,board);follow();
    return {close,share,end:()=>ask(server,'',token,{method:'DELETE'})};
  }
  return {SITE,create,link,mount,pack,find};
})();
