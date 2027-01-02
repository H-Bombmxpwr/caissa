/* Move sounds.

   A set is either made here (Wood and Soft tones, which need no files) or a folder of
   recordings: the lichess ones that come with Caissa, and chess.com's if the reader asked
   for them, which then live in their own library. Any single sound can be replaced by a
   file of theirs, kept in library preferences.

   Sets never borrow from each other. A set without a sound for something plays its own
   nearest one, the way lichess plays its move sound for a check, and only if it has
   nothing suitable does a synthesized one step in. */
(function(){
  let context,prefs={},catalog=null,catalogRequest=null,asked=0;
  const events=['move','opponent','capture','castle','promotion','check','end','illegal'];
  const EVENT_LABELS={move:'Your move',opponent:'Opponent’s move',capture:'Capture',castle:'Castling',promotion:'Promotion',check:'Check',end:'Checkmate',illegal:'Move that is not allowed'};
  const GROUPS=[['Moves','Every move, capture and castling',['move','opponent','capture','castle','promotion']],['Checks','A sound of its own',['check']],['Checkmate','When the game ends on the board',['end']],['Not allowed','When a typed or clicked move is illegal',['illegal']]];
  const SYNTH=['wood','digital'];
  const MADE=[['off','Off'],['wood','Wood'],['digital','Soft tones']],MAIN=['standard','piano','chesscom'];
  // What a set plays instead of a sound it does not have, nearest first.
  const NEAREST={opponent:['move'],castle:['move'],promotion:['move'],check:['move'],end:['notify','start','capture'],illegal:[]};
  const cache=new Map();

  function eventFor(move,mine){
    if(!move)return mine===false?'opponent':'move';
    if(move.san?.endsWith('#'))return 'end';
    if(move.san?.endsWith('+'))return 'check';
    if(move.promotion)return 'promotion';
    if(/^O-O/.test(move.san||''))return 'castle';
    if(move.captured)return 'capture';
    return mine===false?'opponent':'move';
  }

  // All board views use this path, including keyboard navigation and trainer replies.
  // Initial positions and silent loads are filtered by Board.setPosition. Repainting
  // the same position (or changing clocks alone) must never replay a sound.
  async function transition(before,after,orientation){
    if((prefs.soundPack||'off')==='off'||Number(prefs.soundVolume??.45)<=0)return;
    if(before.split(' ')[0]===after.split(' ')[0])return;
    const game=new Chess(before),moves=game.generateMoves();
    for(const move of moves){
      game.makeMove(move);
      const matches=game.fen()===after;
      game.undoMove();
      if(matches){
        const verbose=game.makeVerbose(move,moves);
        return window.ChessSounds.play(eventFor(verbose,game.turnColor()===orientation));
      }
    }
    // Backward navigation and jumping along a line get one neutral move sound,
    // rather than announcing a capture/check as though it had just been played.
    return window.ChessSounds.play('move');
  }

  // Which sets are on this computer. chess.com's is optional, so the server is asked.
  async function sets(){
    if(catalog)return catalog;
    if(!catalogRequest)catalogRequest=fetch('/api/sounds').then(r=>r.ok?r.json():{sets:[]})
      .then(data=>{catalog=data.sets||[];return catalog;})
      .catch(()=>{catalog=[];return catalog;});
    return catalogRequest;
  }

  function installed(name){return (catalog||[]).find(s=>s.name===name);}

  // Your own file, then the chosen set's own sound, then the nearest thing that set has.
  function sampleFor(pack,event){
    const custom=prefs.soundFiles?.[pack]?.[event];
    if(custom)return custom;
    const set=installed(pack);if(!set)return null;
    const name=[event,...(NEAREST[event]||[])].find(e=>set.events.includes(e));
    return name?(set.base||'/assets/sound/'+set.name+'/')+name+'.mp3':null;
  }

  /* ---------- the two sets made here ---------- */
  // A piece set down on wood: a few milliseconds of noise for the contact, and two short
  // hollow tones for the board answering. Nothing slides in pitch, which is what made the
  // old ones sound like a toy.
  function knock(at,volume,pitch=1,weight=1){
    const out=context.createGain();out.gain.value=volume;out.connect(context.destination);
    const length=Math.ceil(context.sampleRate*.03),noise=context.createBuffer(1,length,context.sampleRate),data=noise.getChannelData(0);
    for(let i=0;i<length;i++)data[i]=(Math.random()*2-1)*Math.exp(-i/(length*.16));
    const source=context.createBufferSource(),band=context.createBiquadFilter();source.buffer=noise;band.type='bandpass';band.frequency.value=1500*pitch;band.Q.value=.8;
    source.connect(band).connect(out);source.start(at);
    for(const [hz,level,fade] of [[190*pitch,.9*weight,.085],[430*pitch,.45,.05]])tone(at,hz,level,fade,out,.002);
  }
  function tone(at,hz,level,fade,out,attack=.008){
    const osc=context.createOscillator(),gain=context.createGain();osc.type='sine';osc.frequency.value=hz;
    gain.gain.setValueAtTime(0,at);gain.gain.linearRampToValueAtTime(level,at+attack);gain.gain.exponentialRampToValueAtTime(.0001,at+attack+fade);
    osc.connect(gain).connect(out||context.destination);osc.start(at);osc.stop(at+attack+fade+.02);
  }
  async function synthesize(pack,event,volume){
    context=context||new AudioContext();await context.resume();
    const at=context.currentTime+.005,v=volume*(pack==='digital'?.8:.56),notes=(list,level=.45)=>list.forEach(([hz,wait])=>tone(at+wait,hz,v*level,.22));
    if(pack==='digital'){
      const tunes={move:[[440,0]],opponent:[[392,0]],capture:[[330,0],[330,.07]],castle:[[440,0],[440,.11]],promotion:[[440,0],[554,.09],[659,.18]],check:[[587,0],[784,.09]],end:[[523,0],[392,.16],[330,.32]],illegal:[[165,0]]};
      return notes(tunes[event]||tunes.move,.4);
    }
    if(event==='illegal')return knock(at,v*.6,.55,1.2);
    knock(at,v*(event==='capture'?1.15:1),event==='opponent'?.9:event==='capture'?1.12:1);
    if(event==='capture')knock(at+.055,v*.6,.82);
    if(event==='castle')knock(at+.13,v*.9,.94);
    if(event==='check')notes([[659,.05]]);
    if(event==='promotion')notes([[523,.06],[659,.15]]);
    if(event==='end')notes([[523,.08],[392,.26]]);
  }

  async function play(event,preview=false,pack=prefs.soundPack||'off'){
    if(pack==='off'||prefs.soundEvents?.[event]===false&&!preview)return;
    const volume=Number(prefs.soundVolume??.45);
    if(volume<=0)return;
    if(!SYNTH.includes(pack))await sets();
    const sample=sampleFor(pack,event);
    if(sample){
      // One Audio element per sample, cloned per play so quick moves overlap cleanly.
      let base=cache.get(sample);
      if(!base){base=new Audio(sample);base.preload='auto';cache.set(sample,base);}
      const audio=base.cloneNode();
      audio.volume=volume;
      try{await audio.play();return;}catch(err){/* fall through to the synthesized sound */}
    }
    await synthesize(SYNTH.includes(pack)?pack:'wood',event,volume);
  }
  // A short exchange, because one click of a move says little about a set.
  function demo(pack){
    const mine=++asked;['move','opponent','capture','check'].forEach((event,i)=>setTimeout(()=>{if(mine===asked)ChessSounds.play(event,true,pack).catch(()=>{});},i*420));
  }

  /* ---------- the settings card ---------- */
  function settings(ui,preferences,save){
    const {h,button,api}=ui;prefs=preferences;
    const note=h('p.error-message',{role:'alert',hidden:true}),choices=h('div.sound-sets',{role:'radiogroup','aria-label':'Sound set'}),extra=h('div.sound-sets'),more=h('details.sound-more'),files=h('div');
    const now=()=>prefs.soundPack||'off';
    const percent=h('output'),volume=h('input',{type:'range',min:0,max:100,step:5,value:Math.round((prefs.soundVolume??.45)*100),'aria-label':'Volume'});
    const shown=()=>{percent.textContent=volume.value+'%';};
    volume.addEventListener('input',shown);volume.addEventListener('change',async()=>{prefs.soundVolume=Number(volume.value)/100;await save();ChessSounds.play('move',true).catch(()=>{});});shown();
    async function choose(name){prefs.soundPack=name;cache.clear();await save();asked++;draw();if(name!=='off')demo(name);}
    const tile=(name,label)=>{const box=h('input',{type:'radio',name:'sound-set',value:name,checked:now()===name,onchange:()=>choose(name).catch(err=>App.toast(err.message))});
      return h('label.sound-set'+(now()===name?'.active':''),[box,h('span',{text:label})]);};
    async function chesscom(get){
      note.hidden=true;
      try{const r=await fetch('/api/sounds/chesscom',{method:get?'POST':'DELETE'}),d=await r.json();if(!r.ok)throw new Error(d.error);
        catalog=d.sets;cache.clear();if(get)await choose('chesscom');else if(now()==='chesscom')await choose('wood');else draw();}
      catch(err){note.hidden=false;note.textContent=err.message;}
    }
    const switches=h('div.sound-switches',GROUPS.map(([label,about,list])=>{const box=h('input',{type:'checkbox',checked:list.some(e=>prefs.soundEvents?.[e]!==false),onchange:async()=>{
      prefs.soundEvents={...prefs.soundEvents,...Object.fromEntries(list.map(e=>[e,box.checked]))};await save();if(box.checked)ChessSounds.play(list[0],true).catch(()=>{});}});
      return h('label',[box,h('span',[h('b',{text:label}),h('small.muted',{text:about})])]);}));
    function draw(){
      const have=catalog||[],main=MAIN.map(n=>installed(n)).filter(Boolean),fun=have.filter(s=>!MAIN.includes(s.name)),held=installed('chesscom'),focus=document.activeElement?.value;
      choices.replaceChildren(...MADE.map(([name,label])=>tile(name,label)),...main.map(s=>tile(s.name,s.label)),...(now()==='custom'?[tile('custom','My own files')]:[]),
        ...(held?[]:[button('Add chess.com’s sounds',()=>chesscom(true),'quiet')]));
      extra.replaceChildren(...fun.map(s=>tile(s.name,s.label)));
      if(fun.some(s=>s.name===now()))more.open=true;
      const own=prefs.soundFiles?.[now()]||{};
      files.replaceChildren(...(now()==='off'?[h('p.muted',{text:'Choose a set first.'})]:events.map(event=>{
        const file=h('input',{type:'file',accept:'audio/*','aria-label':'Your file for '+EVENT_LABELS[event]});
        file.addEventListener('change',()=>{const f=file.files[0],pack=now();if(!f)return;if(f.size>1024*1024){App.toast('Use a sound file smaller than 1 MB');return;}
          const reader=new FileReader();reader.onload=async()=>{prefs.soundFiles={...prefs.soundFiles,[pack]:{...prefs.soundFiles?.[pack],[event]:reader.result}};cache.clear();await save();draw();ChessSounds.play(event,true).catch(()=>{});};reader.readAsDataURL(f);});
        return h('div.sound-row',[h('span',{text:EVENT_LABELS[event]}),button('Play',()=>ChessSounds.play(event,true),'quiet'),own[event]?button('Use the set’s sound',async()=>{const rest={...own};delete rest[event];prefs.soundFiles={...prefs.soundFiles,[now()]:rest};cache.clear();await save();draw();},'quiet'):file]);})),
        ...(held?.removable?[h('p.muted',{text:'chess.com’s sounds belong to chess.com. They are on this computer only, for your own use, and are left out of backups.'}),h('div.toolbar',[button('Remove chess.com’s sounds',()=>chesscom(false),'quiet')])]:[]));
      if(focus)[...choices.querySelectorAll('input'),...extra.querySelectorAll('input')].find(i=>i.value===focus)?.focus();
    }
    more.append(h('summary',{text:'More sounds'}),h('h3',{text:'Just for fun'}),extra,h('h3',{text:'Use your own files'}),h('p.muted',{text:'Replace any sound in the set you have chosen.'}),files);
    sets().then(draw);draw();
    return h('section.card.card-pad.sound-card',[h('h2',{text:'Move sounds'}),h('p.muted',{text:'Choose one to hear it.'}),choices,note,h('label.sound-volume',[h('span',{text:'Volume'}),volume,percent]),h('h3',{text:'Play a sound for'}),switches,more]);
  }

  window.ChessSounds={configure(p){prefs=p;cache.clear();},play,eventFor,transition,settings,sets,events,sampleFor};
})();
