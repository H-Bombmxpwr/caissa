/* Window-level progress for imports and indexing, independent of the current view. */
(function () {
  'use strict';
  const jobs=new Map();
  let host;
  const routes={import:'import/status',index:'study/index',studies:'lichess/studies/sync'};
  const NAMES={import:'Importing',index:'Making games searchable',studies:'Importing studies'};
  // What an import is doing, in words. The corner card and the page that started it say the same.
  function describe(s){
    if(s.waiting)return 'Waiting for another import to finish. This one starts by itself.';
    const done=Math.max(0,Number(s.done)||0),n=x=>x.toLocaleString(),total=Number(s.total)||0;
    if(total&&done<=total){
      if(done===total)return n(done)+' of '+n(total)+' games · Saving results…';
      const spent=Date.now()/1000-(s.started||0),left=s.started&&done&&spent>8?(total-done)*spent/done:0;
      return n(done)+' of '+n(total)+' games · '+Math.floor(done/total*100)+'%'+(left?' · about '+(left<50?'a minute':Math.ceil(left/60)<2?'a minute':Math.ceil(left/60)<90?Math.ceil(left/60)+' minutes':Math.round(left/3600)+' hours')+' left':'');
    }
    if(s.parts)return (done?n(done)+' games · ':'')+s.unit+' '+n(s.part)+' of '+n(s.parts);
    return done?n(done)+' games so far':'Asking for the games…';
  }
  function fraction(s){
    if(s.waiting)return null;
    if(s.total&&s.done<=s.total)return s.done/s.total;
    return s.parts?(s.part-1)/s.parts:null;
  }
  // With no end in sight the bar still moves, so work never looks like a standstill.
  function setBar(bar,part){if(part===null)bar.removeAttribute('value');else bar.value=Math.floor(part*100);}
  function bar(s,label){const el=App.h('progress',{max:100,'aria-label':label||'Import progress'});setBar(el,fraction(s));return el;}
  function job(kind){
    if(!jobs.has(kind))jobs.set(kind,{kind,pending:0,revision:0,seen:false,timer:null,polling:false});
    return jobs.get(kind);
  }
  function show(j,s){
    if(!host){host=App.h('aside.job-progress',{'aria-label':'Background tasks'});document.body.append(host);}
    if(!j.card){
      j.title=App.h('strong');j.note=App.h('small',{role:'status'});
      j.bar=App.h('progress',{max:100,value:0,'aria-label':j.kind==='index'?'Position search progress':j.kind==='studies'?'Study import progress':'Import progress'});
      j.close=App.h('button',{type:'button',text:'×','aria-label':'Dismiss task notification',onclick:()=>{j.card.remove();j.card=null;}});
      j.card=App.h('section.job-progress-card',{'data-job':j.kind},[App.h('div.job-progress-heading',[j.title,j.close]),j.bar,j.note]);host.append(j.card);
    }
    clearTimeout(j.dismiss);
    const finished=!s.running;
    const done=Math.max(0,Number(s.done)||0),total=Math.max(0,Number(s.total)||0);
    const percent=total?Math.min(100,Math.floor(done/total*100)):0;
    const name=NAMES[j.kind];
    j.title.textContent=(finished?(s.error?j.kind==='index'?'Could not make games searchable':name+' failed':j.kind==='index'?'Games are searchable':j.kind==='studies'?'Studies imported':'Import complete'):name)+(j.kind==='studies'?'':' · '+(s.collection||s.label||'Your library'));
    j.close.hidden=!finished;
    const part=finished?1:fraction(s);
    j.bar.hidden=!!s.error;setBar(j.bar,part);
    j.card.dataset.state=s.error?'error':finished?'complete':part===null?'waiting':'progress';
    if(s.error)j.note.textContent=s.error;
    else if(j.kind==='studies')j.note.textContent=finished?(s.result&&s.result.studies?s.result.studies+(s.result.studies===1?' study':' studies')+' · '+(s.result.added||0)+' chapters added':'Everything was already up to date.'):
      s.waiting?describe(s):total?(s.label||'Working')+' · '+done+' of '+total:s.label||'Asking lichess for your studies…';
    else if(finished)j.note.textContent=j.kind==='index'?(done?done.toLocaleString()+' games processed'+(s.errors?' · '+s.errors+' could not be read':''):'Every game was already searchable.'):
      (s.added||0).toLocaleString()+' added · '+(s.duplicates||0).toLocaleString()+' duplicates'+(s.skipped?' · '+s.skipped+' skipped':'');
    else if(j.kind==='import')j.note.textContent=describe(s);
    else if(total)j.note.textContent=done.toLocaleString()+' of '+total.toLocaleString()+' games · '+percent+'%'+(done>=total?' · Saving results…':'');
    else j.note.textContent='Counting games to read…';
    if(finished&&!s.error)j.dismiss=setTimeout(()=>{if(j.card){j.card.remove();j.card=null;}},8000);
  }
  function schedule(j){clearTimeout(j.timer);j.timer=setTimeout(()=>poll(j),700);}
  async function poll(j){
    if(j.polling)return;
    j.polling=true;
    const revision=j.revision;
    try{
      const response=await fetch('/api/'+routes[j.kind]);
      if(!response.ok)throw new Error('Could not check task progress');
      const s=await response.json();
      if(revision!==j.revision)return;
      // A handful of games is ready before a card about it could be read.
      const quiet=j.kind==='index'&&!j.card&&!s.error&&(Number(s.total)||0)<50;
      if(s.running){j.seen=true;if(!quiet)show(j,s);schedule(j);}
      else if(j.pending){schedule(j);}
      else if(j.seen){j.seen=false;if(!quiet)show(j,s);window.dispatchEvent(new CustomEvent('caissa-task-complete',{detail:{kind:j.kind,status:s}}));}
    }catch(err){
      if(j.card){j.note.textContent='Progress connection interrupted. Retrying…';schedule(j);}
    }finally{j.polling=false;if(revision!==j.revision&&j.seen)schedule(j);}
  }
  window.JobProgress={describe,bar,
    watch(kind){poll(job(kind));},
    begin(kind,label){const j=job(kind);j.revision++;j.pending++;j.seen=true;show(j,{running:true,label});schedule(j);},
    end(kind,data,error){
      const j=job(kind);j.revision++;j.pending=Math.max(0,j.pending-1);
      if(error){j.seen=false;show(j,{running:false,error:error.message});return;}
      if(kind==='import'){j.seen=false;show(j,{...data,running:false});}
      else {j.seen=true;show(j,data);schedule(j);}
    }
  };
})();
