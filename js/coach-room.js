/* Lessons with a coach, from inside Caissa: start one, send the link, share your games. */
(function(){
  'use strict';
  let open=null;
  const key='caissa-lesson';
  const held=()=>{try{return JSON.parse(sessionStorage.getItem(key));}catch(err){return null;}};
  const hold=v=>{try{v?sessionStorage.setItem(key,JSON.stringify(v)):sessionStorage.removeItem(key);}catch(err){/* kept in memory only */}};
  let room=held();

  async function mount(content,ctx){
    const {h,api,button,field,act,state,heading,modal,resizeBoard,applyPrefs,savePrefs}=ctx;
    const server=()=>(state.prefs.lessonServer||Lesson.SITE).replace(/\/+$/,''),body=h('div');
    content.append(heading('Two people, one board','Lessons','Your coach opens a link in any browser. Moves and arrows show on both boards at once.'),body);
    state.analysisCleanup=()=>{open?.close();open=null;};

    function door(){
      const name=h('input',{placeholder:'Your name',maxlength:40,value:state.prefs.lessonName||'',autocomplete:'off'}),note=h('p.error-message',{role:'alert',hidden:true});
      const start=role=>act(async()=>{
        note.hidden=true;state.prefs.lessonName=name.value.trim();await savePrefs();
        try{const made=await Lesson.create(server(),role,name.value);room={server:server(),id:made.id,key:made.key,invite:made.invite,role};hold(room);enter();}
        catch(err){note.hidden=false;note.textContent=err.offline?err.message+' Lessons need the service at '+server()+' to be running.':err.message;}});
      const address=h('input',{value:state.prefs.lessonServer||'',placeholder:Lesson.SITE,spellcheck:'false'});
      address.addEventListener('change',act(async()=>{const v=address.value.trim();if(v&&!/^https:\/\/|^http:\/\/(localhost|127\.0\.0\.1|192\.168\.|10\.)/.test(v))throw new Error('Use an https address.');state.prefs.lessonServer=v||undefined;await savePrefs();}));
      const joined=h('input',{placeholder:'Paste the link you were sent',autocomplete:'off',spellcheck:'false'});
      const join=act(async()=>{const m=joined.value.trim().match(/^(https?:\/\/[^/#]+)\/lesson#(\w+)\.([\w-]+)$/);if(!m)throw new Error('That is not a lesson link.');
        if(m[1]!==server()&&!confirm('This lesson is at '+m[1]+', not at your usual address. Open it?'))return;
        room={server:m[1],id:m[2],key:m[3]};hold(room);enter();});
      body.replaceChildren(h('div.two-up.lesson-start',[h('section.card',[h('div.card-head',[h('h2',{text:'Start a lesson'})]),h('div.card-pad',[field('Your name',name),h('div.toolbar',[button('I am the student',start('student'),'primary'),button('I am the coach',start('coach'))]),note,
          h('ol.connect-steps',[h('li',{text:'Send the link Caissa gives you. Nobody needs an account.'}),h('li',{text:'Talk on any call you like. The lesson carries the board and messages.'}),h('li',{text:'Share games from your library, or open any public game or study on lichess.'})]),
          h('p.muted',{text:'The other person sees only the games you share, without your comments. Nothing is saved when the lesson ends.'})])]),
        h('section.card',[h('div.card-head',[h('h2',{text:'Join a lesson'})]),h('div.card-pad',[field('Lesson link',joined),h('div.toolbar',[button('Join',join)]),
          h('details',[h('summary',{text:'Lesson service'}),field('Address',address),h('p.muted',{text:'Leave it empty for caissa.hxr.life. A club or coach can run their own.'})])])])]));
    }
    function pick(share){modal('Share a game',(box,close)=>{
      const list=h('div.lesson-found'),find=h('input',{placeholder:'Player, event or opening','aria-label':'Search your library',autocomplete:'off'});let ticket=0,timer;
      const send=(pgn)=>{close();share(Lesson.pack(pgn),true);App.toast('Shared in your lesson');};
      async function look(){const mine=++ticket,{games}=await api('games?'+new URLSearchParams({q:find.value,limit:20,sort:'date',count:'none'}));if(mine!==ticket)return;
        list.replaceChildren(...(games.length?games.map(g=>h('button.lesson-game',{type:'button',onclick:act(async()=>send((await api('games/'+g.id)).game.pgn))},[h('b',{text:g.white+' – '+g.black}),h('small',{text:[g.event,g.opening,(g.date||'').replace(/\./g,'-')].filter(Boolean).join(' · ')})])):[h('p.muted',{text:'No games found.'})]));}
      find.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>look().catch(err=>App.toast(err.message)),250);});
      const board=state.parsed?.root.children.length?button('The game on my analysis board',act(()=>send(ctx.boardPgn()))):null;
      box.append(h('p.muted',{text:'Your coach sees the moves and variations. Comments stay with you.'}),...(board?[h('div.toolbar',[board])]:[]),find,list);look().catch(err=>App.toast(err.message));find.focus();});}
    function enter(){
      const holder=h('div'),link=room.invite?Lesson.link(room.server,room.id,room.invite):null,shown=link&&h('input',{readonly:true,value:link,'aria-label':'Invitation link'});
      const leave=()=>{open?.close();open=null;room=null;hold(null);door();};
      const copy=button('Copy link',async()=>{await navigator.clipboard.writeText(link);App.toast('Link copied');},link?'primary':'quiet');
      const invite=link&&h('div.card.card-pad.lesson-invite',[h('span',{text:'Send this link to your '+(room.role==='student'?'coach':'student')+'. Anyone who has it can join.'}),h('div.toolbar',[shown,copy])]);
      const out=button(link?'End the lesson':'Leave the lesson',act(async()=>{if(link){if(!confirm('End the lesson for both of you? Its board is not saved.'))return;await open.end().catch(()=>{});}leave();}),'quiet');
      body.replaceChildren(...(invite?[invite]:[]),holder,h('div.toolbar.lesson-leave',[...(link?[button('Copy the link again',async()=>{await navigator.clipboard.writeText(link);App.toast('Link copied');},'quiet')]:[]),out]));
      open=Lesson.mount(holder,{...room,name:state.prefs.lessonName||'',toast:text=>App.toast(text,5000),share:pick,onState:x=>{if(invite)invite.hidden=x.joined.coach&&x.joined.student;},onOver:()=>{room=null;hold(null);open=null;body.append(h('div.toolbar',[button('Start another',door,'primary')]));},
        ready:(box,board)=>{ctx.setPreview(board);applyPrefs();}});
    }
    room?enter():door();
  }
  window.CoachRoom={mount,running:()=>!!room};
})();
