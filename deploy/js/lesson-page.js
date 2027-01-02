/* The website's side of a lesson: open an invitation, or start a lesson from a browser. */
(function(){
  'use strict';
  const root=document.getElementById('lesson'),server=location.origin,el=(tag,attrs,...kids)=>{const e=document.createElement(tag);Object.assign(e,attrs);e.append(...kids);return e;};
  function toast(text){document.querySelector('.lesson-toast')?.remove();const t=el('div',{className:'lesson-toast',textContent:text});t.setAttribute('role','alert');document.body.append(t);setTimeout(()=>t.remove(),5000);}
  const nameBox=()=>{let held='';try{held=localStorage.getItem('lesson-name')||'';}catch(err){/* private window */}return el('input',{placeholder:'Your name',maxLength:40,value:held,autocomplete:'name'});};
  const keep=name=>{try{localStorage.setItem('lesson-name',name);}catch(err){/* private window */}};
  const box=(title,text,...kids)=>root.replaceChildren(el('section',{className:'card card-pad lesson-door'},el('h1',{textContent:title}),el('p',{textContent:text}),...kids));
  const btn=(text,run,kind)=>el('button',{type:'button',className:'btn '+(kind||''),textContent:text,onclick:run});

  function enter(id,key,name,invite){
    keep(name);const holder=el('div');root.replaceChildren(...(invite?[el('div',{className:'card card-pad lesson-invite'},el('span',{textContent:'Send this link to the other person. Anyone who has it can join.'}),copy(invite))]:[]),holder);
    Lesson.mount(holder,{server,id,key,name,toast});
  }
  function copy(link){const shown=el('input',{readOnly:true,value:link});shown.setAttribute('aria-label','Invitation link');
    return el('div',{className:'toolbar'},shown,btn('Copy link',async e=>{const b=e.target;try{await navigator.clipboard.writeText(link);b.textContent='Copied';}catch(err){shown.select();b.textContent='Press ⌘C or Ctrl+C';}},'primary'));}
  function start(){
    const name=nameBox(),go=role=>async()=>{try{const made=await Lesson.create(server,role,name.value);
      // Kept in the address bar, so that a reload comes back to the same side of the board.
      history.replaceState(null,'','/lesson#'+made.id+'.'+made.key);enter(made.id,made.key,name.value,Lesson.link(server,made.id,made.invite));}catch(err){toast(err.message);}};
    box('Start a live lesson','One board for two people. No account needed. Talk on any call you like, and share the board here.',name,
      el('div',{className:'toolbar'},btn('I am the coach',go('coach'),'primary'),btn('I am the student',go('student'),'primary')));
  }
  function open(){
    const [id,key]=location.hash.slice(1).split('.');if(!id||!key)return start();
    const name=nameBox(),join=()=>enter(id,key,name.value);name.addEventListener('keydown',e=>{if(e.key==='Enter')join();});
    box('You are invited to a lesson','Moves and arrows appear on both boards as they are made. Right-click and drag to draw.',name,el('div',{className:'toolbar'},btn('Join the lesson',join,'primary')));name.focus();
  }
  window.addEventListener('hashchange',()=>location.reload());open();
})();
