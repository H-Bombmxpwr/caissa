/* What to work on next: replies the repertoire does not answer, and the week in review.
   Also the backup card, which shares nothing with them but is just as small. */
(function () {
  'use strict';
  const n=v=>Number(v).toLocaleString();
  const plural=(v,word)=>n(v)+' '+word+(v===1?'':'s');
  const numbered=sans=>sans.map((s,i)=>(i%2===0?(i/2+1)+'. ':'')+s).join(' ');

  /* ---------- gaps in the repertoire ---------- */
  function gapsCard(ctx){
    const {h,api,button,analyzeFen,go}=ctx,list=h('div'),note=h('span.muted'),foot=h('div.gap-foot');
    const root=h('section.card.gaps-card',{hidden:true},[h('div.card-head',[h('h2',{text:'Gaps in your repertoire'}),note]),h('div.card-pad',[list,foot])]);
    let all=false;
    const thumb=g=>{const holder=h('div.scout-thumb'),b=new Board(holder,{viewOnly:true,draggable:false,animationMs:0,coordinates:false,orientation:g.color});b.setPosition(g.after);return holder;};
    const open=g=>analyzeFen(Chess.DEFAULT_FEN,[...g.moves,g.reply],{atEnd:true,repertoire:g.repertoire.id,orientation:g.color,label:'Gap: '+(g.name||g.reply)});
    function why(g){
      const met=g.games?'You have met this '+(g.games===1?'once':g.games===2?'twice':g.games+' times')+(g.score_pct===null?'':' and scored '+g.score_pct+'%'):'';
      const often=g.often?'about 1 in '+Math.max(1,Math.round(1/g.often))+' games in the opening book':'';
      return (met&&often?met+'. It comes up in '+often:met||'Not met yet, but it comes up in '+often)+'.'+(g.ends?' Your line stops one move earlier.':'');}
    function draw(d){
      root.hidden=!d.positions;note.textContent=[d.met&&plural(d.met,'reply').replace('replys','replies')+' you have met',d.common&&n(d.common)+' common in the opening book'].filter(Boolean).join(' · ');
      const shown=all?d.gaps:d.gaps.slice(0,4);
      list.replaceChildren(...(shown.length?shown.map(g=>h('article.gap',{'data-gap':g.id},[h('button.scout-thumb-button',{type:'button',title:'Open on the analysis board','aria-label':'Open '+g.reply+' on the analysis board',onclick:()=>open(g)},[thumb(g)]),
        h('div',[h('h3',{text:(g.name||'Opening')+' · as '+(g.color==='w'?'White':'Black')}),h('p',[h('span.muted',{text:g.moves.length?numbered(g.moves)+' ':''}),h('b',{text:(g.moves.length%2?'':(g.moves.length/2+1)+'. ')+g.reply})]),h('p.muted',{text:why(g)}),
          h('div.toolbar',[button('Open on the board',()=>open(g)),button('Not worth a line',async()=>draw(await api('me/gaps',{ignore:g.id})),'quiet')])])]))
        :[h('p',{text:'No gaps found. Every reply you have met more than once, and every common one, has a line.'})]));
      foot.replaceChildren(...[
        d.gaps.length>4&&button(all?'Show fewer':'Show all '+d.gaps.length,()=>{all=!all;draw(d);},'quiet'),
        d.ignored&&button('Bring back '+d.ignored+' you set aside',async()=>draw(await api('me/gaps',{restore:true})),'quiet'),
        !d.names.length&&h('p.muted',[ 'These come from the opening book only. ',h('button.linkish',{type:'button',text:'Tell Caissa which player you are',onclick:()=>window.Home.identityDialog(ctx,()=>go('repertoire'))}),' to include the replies you have met.']),
        d.unindexed&&h('p.muted',[plural(d.unindexed,'game')+' of yours not counted yet. ',h('button.linkish',{type:'button',text:'Add them',onclick:async()=>{try{await api('me/index',{});JobProgress.watch('index');App.toast('Adding your games in the background. Reopen this page when it finishes.');}catch(err){App.toast(err.message);}}})]),
      ].filter(Boolean));
    }
    api('me/gaps').then(draw).catch(err=>{root.hidden=false;list.replaceChildren(h('p.error-message',{text:err.message}));});
    return root;
  }

  /* ---------- the week ---------- */
  function weekCard(ctx){
    const {h,api,button,state,go}=ctx,body=h('div.card-pad'),range=h('span.muted');let back=null,ticket=0;
    const older=h('button.btn.quiet',{type:'button','aria-label':'Earlier week',text:'‹',onclick:()=>load(back+1)}),newer=h('button.btn.quiet',{type:'button','aria-label':'Later week',text:'›',onclick:()=>load(back-1)});
    const root=h('section.card.week-card',[h('div.card-head',[h('h2',{text:'Your week'}),h('div.toolbar',[older,range,newer])]),body]);
    const day=(text,opts)=>new Date(text+'T12:00').toLocaleDateString(undefined,opts);
    const shift=(now,was,unit='')=>was===null||was===undefined?'':now===was?'same as the week before':(now>was?'up':'down')+' from '+was+unit;
    const row=(title,text,label,fn)=>h('div.next-row',[h('div',[h('strong',{text:title}),h('p.muted',{text})]),...(fn?[button(label,fn)]:[])]);
    async function load(want){
      const mine=++ticket,d=await api('me/week'+(want===null?'':'?back='+want));if(mine!==ticket)return;
      back=d.back;newer.disabled=back===0;
      range.textContent=back===0?'This week so far':back===1?'Last week':day(d.first,{day:'numeric',month:'short'})+' – '+day(d.last,{day:'numeric',month:'short'});
      const g=d.games,was=d.games_before,done=Object.entries(d.practice);
      if(!g.games&&!done.length&&!d.puzzles.tried){body.replaceChildren(h('p.muted',{text:back?'Nothing was recorded that week.':'Nothing yet this week. Play, solve or drill something and it shows up here.'}));return;}
      const tile=(value,label,extra)=>h('div.stat-tile',[h('strong',{text:value}),h('span.muted',{text:label}),...(extra?[h('span.muted',{text:extra})]:[])]);
      const tiles=[tile(g.games?g.wins+'–'+g.draws+'–'+g.losses:'0',g.games?'won, drawn, lost · '+g.score_pct+'%':'games played',g.games?shift(g.score_pct,was.score_pct,'%'):''),
        ...d.ratings.slice(0,2).map(r=>tile(n(r.rating)+' ',[r.site,r.speed].filter(Boolean).join(' '),r.change?(r.change>0?'+':'−')+Math.abs(r.change)+' this week':'no change')),
        tile(d.days_active+' of 7','days with practice',d.days_met?plural(d.days_met,'day')+' met your goal':back===0&&d.streak.current?'streak: '+plural(d.streak.current,'day'):'')];
      const rows=[],o=d.opening;
      if(o)rows.push(row('Costliest opening: '+o.name+' as '+(o.color==='w'?'White':'Black'),plural(o.games,'game')+', scored '+o.score_pct+'%','Walk it',()=>{state.explorerPrefill={me:true,color:o.color,moves:o.moves};return go('openingbook');}));
      else if(g.games)rows.push(row('No costly opening','No opening you played twice or more scored below half.'));
      const weak=d.puzzles.themes.filter(t=>PuzzlesView.known(t.theme)&&t.tried>=3&&t.solved<t.tried).sort((a,b)=>a.solved/a.tried-b.solved/b.tried||b.tried-a.tried)[0];
      if(weak)rows.push(row('Weakest puzzle theme: '+PuzzlesView.title(weak.theme),weak.solved+' of '+weak.tried+' solved','Practise it',async()=>{state.prefs.puzzles={...state.prefs.puzzles,theme:weak.theme};await ctx.savePrefs();state.puzzleMode='rated';return go('tactics');}));
      else if(d.puzzles.tried)rows.push(row('No weak puzzle theme',d.puzzles.solved+' of '+d.puzzles.tried+' solved. A theme shows up here after three tries and a miss.'));
      const work=Object.keys(d.kinds).filter(k=>d.practice[k]||d.practice_before[k]).map(k=>{const now=d.practice[k]||0,gap=now-(d.practice_before[k]||0);
        return h('li',[h('span',{text:d.kinds[k]}),h('b',{text:n(now)}),h('span.muted',{text:gap?(gap>0?'+':'−')+n(Math.abs(gap)):'='})]);});
      body.replaceChildren(h('div.stat-tiles',tiles),...rows,...(work.length?[h('ul.week-work',{'aria-label':'Practice, and the change from the week before'},work)]:[]));
    }
    load(null).catch(err=>body.replaceChildren(h('p.error-message',{text:err.message})));
    return root;
  }

  /* ---------- backup and restore ---------- */
  const size=b=>b>=1e9?(b/1e9).toFixed(1)+' GB':b>=1e6?Math.round(b/1e6)+' MB':Math.max(1,Math.round(b/1e3))+' KB';
  function backupCard(ctx){
    const {h,api,button}=ctx,out=h('div'),status=h('div',{role:'status'}),file=h('input',{type:'file',accept:'.zip,application/zip',hidden:true,'aria-label':'Choose a backup file'});let timer,shown=false;
    const make=button('Make a backup',async()=>{draw(await api('backup',{}));},'primary');
    const ask=()=>confirm('Restore this backup?\n\nIt replaces the games, repertoires, studies, books and history you have now. Your current library is kept in a folder beside it, and nothing changes until you reopen Caissa.');
    async function save(name){
      const bridge=window.pywebview?.api;
      if(bridge?.save_backup){const r=await bridge.save_backup(name);if(r.error)throw new Error(r.error);if(r.saved)App.toast('Saved to '+r.path);return;}
      const a=h('a',{href:'/api/backup/file/'+name,download:name});document.body.append(a);a.click();a.remove();}
    file.addEventListener('change',async()=>{const chosen=file.files[0];file.value='';if(!chosen||!ask())return;
      pick.disabled=true;status.replaceChildren(h('p.muted',{text:'Checking '+chosen.name+'…'}));
      try{const r=await fetch('/api/backup/upload',{method:'POST',headers:{'Content-Type':'application/zip'},body:chosen}),d=await r.json();if(!r.ok)throw new Error(d.error);draw(d);}
      catch(err){status.replaceChildren(h('p.error-message',{text:err.message}));}finally{pick.disabled=false;}});
    const pick=button('Restore from a file…',()=>file.click());
    const when=t=>new Date(t*1000).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'});
    function draw(d){
      clearTimeout(timer);if(shown&&!root.isConnected)return;
      make.disabled=d.running;
      status.replaceChildren(...(d.running?[h('p',{text:d.stage+'…'}),h('progress',{...(d.total?{max:d.total,value:d.done}:{}),'aria-label':'Making a backup'})]
        :d.error?[h('p.error-message',{text:d.error})]:d.name?[h('p',{text:'Backup made. Save a copy to another disk to be safe.'})]:[]),
        ...(d.pending?[h('div.explorer-index',[h('p',{text:'The backup'+(d.pending.made_at?' from '+when(d.pending.made_at):'')+' is ready'+(d.pending.games!=null?', with '+plural(d.pending.games,'game'):'')+'. Close Caissa and open it again to finish.'}),button('Cancel restore',async()=>draw(await api('backup/restore',null,'DELETE')))])]:[]));
      out.replaceChildren(h('p.muted',{text:'One file with your games, repertoires, studies, books, goals and puzzles, about '+size(d.size)+' before compression. Your lichess token is left out, so you connect again on a new computer.'+(d.references?' Attached reference databases are too large to include: copy those PGN files yourself.':'')}),
        ...d.backups.map(b=>h('div.next-row',[h('div',[h('strong',{text:when(b.made_at)}),h('p.muted',{text:size(b.bytes)})]),h('div.toolbar',[button('Save a copy',()=>save(b.name)),button('Restore',async()=>{if(ask())draw(await api('backup/restore',{name:b.name}));},'quiet'),
          button('Delete',async()=>{if(confirm('Delete the backup from '+when(b.made_at)+'?'))draw(await api('backup/'+b.name,null,'DELETE'));},'quiet')])])));
      if(d.running)timer=setTimeout(()=>api('backup').then(draw).catch(()=>{}),500);
    }
    const root=h('section.card.backup-card',[h('div.card-head',[h('h2',{text:'Backup'})]),h('div.card-pad',[out,status,h('div.toolbar',[make,pick,file])])]);
    api('backup').then(d=>{draw(d);shown=true;}).catch(err=>out.replaceChildren(h('p.error-message',{text:err.message})));
    return root;
  }
  window.Coach={gapsCard,weekCard,backupCard};
})();
