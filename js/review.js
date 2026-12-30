/* What an analysed game says about how it was played: accuracy, mistakes, the shape of the
   game, and a second try at every move that went wrong. The arithmetic follows lichess'
   published formulas, so the numbers here can be compared with the ones there. */
(function () {
  'use strict';
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  // A score as White's winning chances out of a hundred. A pawn matters in a level game
  // and hardly at all in a won one, which centipawns cannot say and this does.
  function winPercent(e){
    if(!e)return null;
    if(e.mate!=null)return e.mate>0||Object.is(e.mate,0)&&e.won==='w'?100:0;
    return 50+50*(2/(1+Math.exp(-0.00368208*clamp(e.cp,-1000,1000)))-1);
  }
  function moveAccuracy(before,after){return before<=after?100:clamp(103.1668100711649*Math.exp(-0.04354415386753951*(before-after))-3.166924740191411+1,0,100);}
  function judge(before,after){const lost=before-after;return lost>=15?'blunder':lost>=10?'mistake':lost>=5?'inaccuracy':null;}
  const GLYPH={blunder:'$4',mistake:'$2',inaccuracy:'$6'},SYMBOL={blunder:'??',mistake:'?',inaccuracy:'?!'};
  const mover=node=>node.parent.fenAfter.split(' ')[1];
  function evalOf(node){
    if(node.eval)return node.eval;
    // The engine has nothing to say about a finished game, and the start needs no search.
    if(node.san&&node.san.includes('#'))return {mate:0,won:mover(node)};
    if(!node.parent&&/^rnbqkbnr\/p{8}\/8\/8\/8\/8\/P{8}\/RNBQKBNR w/.test(node.fenAfter))return {cp:15};
    return null;
  }
  /* One entry per move that has a score on both sides of it. */
  function read(nodes){
    const moves=[];
    for(let i=1;i<nodes.length;i++){
      const a=winPercent(evalOf(nodes[i-1])),b=winPercent(evalOf(nodes[i]));
      if(a===null||b===null)continue;
      const color=mover(nodes[i]),before=color==='w'?a:100-a,after=color==='w'?b:100-b;
      const cp=n=>{const e=evalOf(n);return e.mate!=null?(winPercent(e)>50?1000:-1000):clamp(e.cp,-1000,1000);};
      const loss=Math.max(0,(cp(nodes[i-1])-cp(nodes[i]))*(color==='w'?1:-1));
      moves.push({index:i,node:nodes[i],color,before,after,loss,accuracy:moveAccuracy(before,after),judgment:judge(before,after)});
    }
    return moves;
  }
  function summary(nodes){
    const moves=read(nodes),out={};
    const wins=nodes.map(n=>winPercent(evalOf(n))),size=clamp(Math.floor(nodes.length/10),2,8);
    // Moves in the sharp part of a game count for more than moves in a dead one.
    const weight=i=>{const from=clamp(i-size+1,0,Math.max(0,nodes.length-size)),part=wins.slice(from,from+size).filter(w=>w!==null);
      const mean=part.reduce((a,b)=>a+b,0)/part.length;return clamp(Math.sqrt(part.reduce((a,b)=>a+(b-mean)**2,0)/part.length),0.5,12);};
    for(const color of ['w','b']){
      const mine=moves.filter(m=>m.color===color),count=k=>mine.filter(m=>m.judgment===k).length;
      if(!mine.length){out[color]=null;continue;}
      let sum=0,total=0,inverse=0;
      for(const m of mine){const w=weight(m.index);sum+=m.accuracy*w;total+=w;inverse+=1/Math.max(1,m.accuracy);}
      out[color]={accuracy:Math.round((sum/total+mine.length/inverse)/2),acpl:Math.round(mine.reduce((n,m)=>n+m.loss,0)/mine.length),
        inaccuracy:count('inaccuracy'),mistake:count('mistake'),blunder:count('blunder'),moves:mine.length};
    }
    out.covered=nodes.length>1?moves.length/(nodes.length-1):0;
    return out;
  }
  const label=e=>!e?'':e.mate!=null?(e.mate===0?'Checkmate':'Mate in '+Math.abs(e.mate)+' for '+(winPercent(e)>50?'White':'Black')):(e.cp>0?'+':e.cp<0?'−':'')+Math.abs(e.cp/100).toFixed(1);
  const numbered=node=>{const f=node.parent.fenAfter.split(' ');return f[5]+(f[1]==='w'?'. ':'… ')+node.san;};

  /* The advantage over the game: White's share of the board from the bottom, as on the bar. */
  function chart({h,nodes,onpick}){
    const NS='http://www.w3.org/2000/svg',W=1000,H=120,n=Math.max(1,nodes.length-1);
    const make=(tag,attrs)=>{const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);return e;};
    const svg=make('svg',{viewBox:`0 0 ${W} ${H}`,preserveAspectRatio:'none','aria-hidden':'true'});
    const x=i=>i/n*W,y=w=>H-w/100*H,points=[];
    nodes.forEach((node,i)=>{const w=winPercent(evalOf(node));if(w!==null)points.push([x(i),y(w),i]);});
    if(points.length>1){
      const line=points.map(p=>p[0].toFixed(1)+','+p[1].toFixed(1)).join(' L');
      svg.append(make('path',{class:'graph-white',d:`M${points[0][0]},${H} L${line} L${points.at(-1)[0]},${H} Z`}),
        make('path',{class:'graph-line',d:'M'+line,'vector-effect':'non-scaling-stroke'}));
    }
    svg.append(make('line',{class:'graph-even',x1:0,x2:W,y1:H/2,y2:H/2,'vector-effect':'non-scaling-stroke'}));
    const here=h('i.graph-here'),hover=h('i.graph-hover',{hidden:true}),tip=h('div.graph-tip',{hidden:true});
    const marks=read(nodes).filter(m=>m.judgment&&m.judgment!=='inaccuracy').map(m=>h('i.graph-mark.'+m.judgment,{style:{left:m.index/n*100+'%',top:(100-winPercent(evalOf(m.node)))+'%'}}));
    const root=h('div.advantage-graph',{role:'slider',tabindex:0,'aria-label':'Advantage through the game','aria-valuemin':0,'aria-valuemax':n},[svg,here,hover,...marks,tip]);
    const pointed=e=>{const b=root.getBoundingClientRect();return clamp(Math.round((e.clientX-b.left)/b.width*n),0,n);};
    root.addEventListener('pointermove',e=>{const i=pointed(e),node=nodes[i],m=node.parent&&read([node.parent,node])[0];hover.hidden=tip.hidden=false;hover.style.left=i/n*100+'%';
      tip.replaceChildren(h('b',{text:label(evalOf(node))||'Not analysed'}),h('span',{text:node.parent?numbered(node):'Start'}),...(m?.judgment?[h('span',{text:m.judgment[0].toUpperCase()+m.judgment.slice(1)})]:[]));
      tip.style.left=clamp(i/n*100,8,92)+'%';if(e.buttons)onpick(node);});
    root.addEventListener('pointerleave',()=>{hover.hidden=tip.hidden=true;});
    root.addEventListener('pointerdown',e=>onpick(nodes[pointed(e)]));
    return {root,show(node){const i=nodes.indexOf(node);here.hidden=i<0;if(i>=0){here.style.left=i/n*100+'%';root.setAttribute('aria-valuenow',i);root.setAttribute('aria-valuetext',(node.parent?numbered(node):'Start')+' '+label(evalOf(node)));}}};
  }

  /* Graph, accuracy and mistakes for one game, kept beside the board. */
  function panel(ctx){
    const {h,button,root:gameRoot,headers,jump,learn}=ctx;
    const box=h('div.review');let graph=null,key='';
    function draw(current){
      const nodes=[gameRoot,...PGN.mainline(gameRoot)],now=nodes.map(n=>n.san+'/'+(n.eval?n.eval.mate??n.eval.cp:'')).join();
      if(now!==key){
        key=now;graph=null;
        const s=summary(nodes),scored=nodes.filter(n=>n.eval).length;
        if(scored<2||s.covered<0.5){
          box.replaceChildren(h('div.review-empty',[h('p.muted',{text:nodes.length<3?'Play or open a game, then analyse it to see its accuracy, mistakes and turning points.':'Not analysed yet. Stockfish checks every move, then shows accuracy, mistakes and the turning points.'}),
            ...(nodes.length<3?[]:[button('Analyse this game',ctx.annotate,'primary')])]));
        }else{
          graph=chart({h,nodes,onpick:jump});
          const side=(color,name)=>{const d=s[color];if(!d)return h('div');
            const wrong=read(nodes).filter(m=>m.color===color&&m.judgment);let next={};
            const tally=(k,one,many)=>h('button.tally.'+k,{type:'button',disabled:!d[k],title:'Go to the next one',onclick:()=>{const list=wrong.filter(m=>m.judgment===k);const at=next[k]=((next[k]??-1)+1)%list.length;jump(list[at].node);}},[h('b',{text:d[k]}),' '+(d[k]===1?one:many)]);
            return h('section.review-side',[h('div.review-name',[h('i.side-'+color),h('span',{text:name})]),
              h('div.review-accuracy',[h('strong',{text:d.accuracy+'%'}),h('span',{text:'accuracy · '+d.acpl+' average centipawn loss'})]),
              h('div.review-tallies',[tally('inaccuracy','inaccuracy','inaccuracies'),tally('mistake','mistake','mistakes'),tally('blunder','blunder','blunders')]),
              ...(wrong.length?[button('Learn from '+(wrong.length===1?'this mistake':'these mistakes'),()=>learn(color))]:[h('p.muted',{text:'Nothing to correct.'})])]);};
          box.replaceChildren(graph.root,h('div.review-sides',[side('w',headers.White||'White'),side('b',headers.Black||'Black')]));
        }
      }
      if(graph)graph.show(current);
    }
    return {root:box,draw};
  }

  /* Replay each mistake from the position before it, until a better move is found. */
  function lessons(ctx){
    const {h,button,api,board,jump,color,finish}=ctx;
    const nodes=[ctx.root,...PGN.mainline(ctx.root)],list=read(nodes).filter(m=>m.color===color&&m.judgment);
    const box=h('section.card.learn-card',{role:'region','aria-label':'Learn from your mistakes'});
    let at=0,solved=0,phase='ask',ticket=0,best=null;
    const name=color==='w'?'White':'Black',item=()=>list[at];
    const bestMove=async()=>{if(best)return best;const mine=ticket,node=item().node.parent;
      const uci=node.best||(await api('engine/analyze',{fen:node.fenAfter,movetime:700})).bestmove;if(mine!==ticket)return null;
      const g=new Chess(node.fenAfter),moved=g.move(uci);best={uci,san:moved?.san,fen:g.fen(),move:moved};return best;};
    function draw(tone,title,text,controls){box.dataset.tone=tone;box.replaceChildren(
      h('div.learn-head',[h('b',{text:'Learn from your mistakes'}),h('span.muted',{text:Math.min(at+1,list.length)+' / '+list.length}),h('button.dialog-close',{type:'button',text:'×','aria-label':'Stop learning',onclick:finish})]),
      h('div.learn-body',{role:'status'},[h('strong',{text:title}),h('p',{text})]),h('div.toolbar',controls));}
    const did=()=>api('me/did',{kind:'mistakes'}).catch(()=>{});
    function ask(){ticket++;best=null;phase='ask';const m=item();jump(m.node.parent);board.setShapes([],{answer:true});
      draw('ask',numbered(m.node)+SYMBOL[m.judgment]+' was played',"Find a better move for "+name+'.',[button('Show the solution',reveal),button('Skip',next,'quiet')]);}
    function next(){at++;if(at<list.length)return ask();phase='done';ticket++;
      draw('good','Done',solved+' of '+list.length+' found without help.',[button('Go again',()=>{at=0;solved=0;ask();},'primary'),button('Close',finish)]);}
    async function reveal(){phase='shown';const b=await bestMove();if(!b||phase!=='shown')return;
      board.setPosition(b.fen);board.setLastMove([b.move.from,b.move.to]);board.setMovable({color:null,dests:null});
      draw('shown','Best was '+b.san,'It keeps '+Math.round(item().before)+'% winning chances; '+item().node.san+' left '+Math.round(item().after)+'%.',[button('Next',next,'primary'),button('Try it again',ask,'quiet')]);}
    /* Returns true when the move was an answer here rather than a move on the board. */
    async function attempt(input){
      if(phase!=='ask')return phase!=='done';
      const m=item(),mine=ticket,g=new Chess(m.node.parent.fenAfter),moved=g.move(input);if(!moved)return true;
      phase='check';board.setPosition(g);board.setLastMove([moved.from,moved.to]);
      const wrong=()=>{phase='ask';draw('bad',moved.san+' is not it','Look for something better.',[button('Show the solution',reveal),button('Skip',next,'quiet')]);setTimeout(()=>{if(mine===ticket&&phase==='ask'){jump(m.node.parent);ctx.redraw();}},700);};
      if(moved.san===m.node.san){wrong();return true;}
      draw('wait','Checking '+moved.san+'…','Stockfish is looking at your move.',[]);
      let good=moved.san.includes('#');
      try{
        if(!good){const b=await bestMove();if(mine!==ticket)return true;good=b?.san===moved.san;}
        if(!good){const line=(await api('engine/analyze',{fen:g.fen(),movetime:500})).lines[0];if(mine!==ticket)return true;
          // The engine scores it for the side to move, which is now the other one.
          if(line)good=m.before-(100-winPercent({cp:line.cp,mate:line.mate??null}))<5;}
      }catch(err){phase='ask';throw err;}
      if(!good){wrong();return true;}
      phase='shown';solved++;did();board.setMovable({color:null,dests:null});
      draw('good',moved.san+' is good',best&&best.san!==moved.san?'Stockfish slightly prefers '+best.san+'.':'That is the move Stockfish would play.',[button('Next',next,'primary')]);
      return true;
    }
    return {root:box,start:ask,attempt,count:list.length};
  }
  window.Review={winPercent,moveAccuracy,judge,read,summary,evalOf,label,numbered,panel,lessons,GLYPH,SYMBOL};
})();
