/* Ordered variation trees, with notes inside score-sheet cells. */
(function(){
  const folded=new WeakMap();
  window.Notation={render({h,root,current,jump,rows,nags,evalLabel,contextMenu,register}){
    const view=h('div.notation-lines'),path=new Set(PGN.pathTo(current));
    function cell(node,prefix){
      const score=evalLabel(node.eval),drawings=node.shapes||[];
      const move=h('button'+(node===current?'.current':''),{type:'button',text:prefix+node.san+nags(node),onclick:()=>jump(node),'aria-current':node===current?'step':'false'});
      const fields=node.parent.fenAfter.split(' ');
      move.setAttribute('aria-label','Move '+fields[5]+', '+(fields[1]==='w'?'White':'Black')+', '+node.san+(nags(node)?', '+nags(node):''));
      move.addEventListener('contextmenu',event=>{event.preventDefault();contextMenu(node,event);});if(register)register(node,move);
      const mark=node.nags.find(v=>/^\$[1-6]$/.test(v));if(mark)move.dataset.nag=mark.slice(1);
      const item=h('span.move-cell',[h('span.move-token',[move,score?h('small.move-eval',{text:score,title:'Stored evaluation, White perspective'}):null])]);
      if(drawings.length)item.append(h('span.move-drawings',drawings.map(s=>h('span',{text:s.square?'○ '+s.square:'↗ '+s.from+'–'+s.to,style:{color:'var(--shape-'+s.brand+')'},title:s.brand+' '+(s.square?'circle':'arrow')}))));
      if(node.comment)item.append(h('span.move-note',{text:node.comment}));
      return item;
    }
    function line(start,target,depth=0){
      let node=start,row=null,number=null,previousWhite=false;
      while(node){
        const fields=node.parent.fenAfter.split(' '),white=fields[1]==='w',num=fields[5];
        if(rows&&depth===0){
          if(white||!row||num!==number){row=h('div.move-row',[h('span.move-no',{text:num+'.'})]);number=num;target.append(row);if(!white)row.append(h('span.move-skip',{text:'…'}));}
          row.append(cell(node,''));
        }else target.append(cell(node,white?num+'. ':previousWhite?'':num+'… '));
        previousWhite=white;
        if(node===node.parent.children[0])for(const alt of node.parent.children.slice(1)){
          const details=h('details.variation',{open:path.has(alt)||(folded.has(alt)?!folded.get(alt):true)}),branch=h('div.variation-line');
          details.append(h('summary',{title:'Alternative to '+num+(white?'. ':'... ')+node.san,'aria-label':'Toggle variation '+num+(white?'. ':'... ')+alt.san},[h('span.branch-preview',{text:num+(white?'. ':'... ')+alt.san+' ...'})]),branch);
          branch.setAttribute('aria-label','Instead of '+num+(white?'. ':'... ')+node.san);
          details.firstChild.addEventListener('contextmenu',event=>{event.preventDefault();contextMenu(alt,event);});
          details.addEventListener('toggle',()=>folded.set(alt,!details.open));
          line(alt,branch,depth+1);target.append(details);row=null;previousWhite=false;
        }
        node=node.children[0];
      }
    }
    if(root.comment)view.append(h('p.move-note',{text:root.comment}));
    if(root.shapes?.length)view.append(h('p.move-drawings',{text:'Starting position drawings: '+root.shapes.map(s=>s.square||s.from+'–'+s.to).join(', ')}));
    if(root.children.length)line(root.children[0],view);
    return view;
  }};
})();
