/* Shared, keyboard-accessible suggestions. A field asks for them in one of two ways:
   list="id" reads a <datalist> already on the page, and data-suggest="player" asks the
   server as you type (player, master, opening, event, site, annotator, team, tag, collection).
   data-many completes the last item of a comma-separated list. */
(function () {
  let serial=0;const attached=new Map();
  function attach(input) {
    const source=input.getAttribute('list'),remote=input.dataset.suggest,many=input.hasAttribute('data-many');
    if(!(source||remote)||input.dataset.suggestions)return;
    input.dataset.suggestions=source||remote;input.removeAttribute('list');input.autocomplete='off';
    input.setAttribute('role','combobox');input.setAttribute('aria-autocomplete','list');
    input.setAttribute('aria-expanded','false');
    const popup=document.createElement('div');popup.className='suggestions';popup.id='suggestions-'+(++serial);
    popup.setAttribute('role','listbox');popup.hidden=true;(input.closest('dialog')||document.body).append(popup);
    input.setAttribute('aria-controls',popup.id);
    let active=-1,options=[],chosen=false,timer,asked=0;const known=new Map();
    const typed=()=>many?input.value.split(',').pop().trim():input.value;
    function close(){popup.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');}
    function choose(i){if(!options[i])return;input.value=many?[...input.value.split(',').slice(0,-1).map(t=>t.trim()),options[i].value].filter(Boolean).join(', '):options[i].value;chosen=true;input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));close();queueMicrotask(()=>{chosen=false;});}
    function highlight(i){active=i;[...popup.children].forEach((el,n)=>{el.setAttribute('aria-selected',String(n===i));});if(popup.children[i]){input.setAttribute('aria-activedescendant',popup.children[i].id);popup.children[i].scrollIntoView({block:'nearest'});}}
    async function ask(){
      const term=typed().trim(),scope=input.suggestScope?.()||'',id=++asked,key=scope+'|'+term;
      if(!known.has(key)){
        try{const answer=await fetch('/api/suggest?'+new URLSearchParams({kind:remote,q:term,...(scope?{collection:scope}:{})}));
          if(!answer.ok)throw new Error();known.set(key,(await answer.json()).options);}
        catch(err){return close();}          // typing still works without suggestions
      }
      if(id===asked)show(known.get(key));
    }
    function show(found){
      if(document.activeElement!==input||chosen)return;
      options=(found||[...(document.getElementById(source)?.options||[])].filter(o=>o.value.toLowerCase().includes(input.value.toLowerCase()))).slice(0,12);
      popup.replaceChildren();active=-1;
      options.forEach((o,i)=>{const row=document.createElement('div');row.id=popup.id+'-'+i;row.setAttribute('role','option');row.setAttribute('aria-selected','false');
        const name=document.createElement('strong');name.textContent=o.value;row.append(name);
        if(o.label&&o.label!==o.value){const detail=document.createElement('small');detail.textContent=o.label;row.append(detail);}
        row.addEventListener('pointerdown',e=>{e.preventDefault();choose(i);});popup.append(row);});
      const rect=input.getBoundingClientRect();popup.style.left=rect.left+'px';popup.style.top=rect.bottom+5+'px';popup.style.width=rect.width+'px';
      popup.hidden=!options.length;input.setAttribute('aria-expanded',String(!!options.length));
    }
    const refresh=e=>{
      // Choosing writes the value and says so; that is not somebody typing.
      if(chosen&&e?.type==='input'){return;}
      chosen=false;if(!remote)return show();clearTimeout(timer);timer=setTimeout(ask,known.has((input.suggestScope?.()||'')+'|'+typed().trim())?0:110);};
    input.addEventListener('focus',refresh);input.addEventListener('input',refresh);input.addEventListener('blur',()=>{++asked;clearTimeout(timer);close();});
    input.addEventListener('keydown',e=>{
      if(e.key==='Escape'){close();return;}
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();chosen=false;if(popup.hidden){if(remote)ask();else show();}highlight(Math.max(0,Math.min(options.length-1,active+(e.key==='ArrowDown'?1:-1))));}
      if(e.key==='Enter'&&!popup.hidden&&active>=0){e.preventDefault();e.stopPropagation();choose(active);}
    });
    const watch=new MutationObserver(()=>show());
    const sourceList=source&&document.getElementById(source);
    if(sourceList)watch.observe(sourceList,{childList:true});
    attached.set(input,()=>{watch.disconnect();popup.remove();});
  }
  new MutationObserver(()=>{
    document.querySelectorAll('input[list],input[data-suggest]').forEach(attach);
    for(const [input,dispose] of attached)if(!input.isConnected){dispose();attached.delete(input);}
  }).observe(document.documentElement,{childList:true,subtree:true});
  document.addEventListener('scroll',e=>{if(e.target.closest?.('.suggestions'))return;document.querySelectorAll('input[role=combobox]').forEach(i=>{i.setAttribute('aria-expanded','false');const p=document.getElementById(i.getAttribute('aria-controls'));if(p)p.hidden=true;});},true);
})();
