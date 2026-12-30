/* The bookshelf, and a reader with a board and notes beside the page. */
(function () {
  'use strict';
  const LIMIT=128*1024*1024;
  // A steady colour for each title, so a book looks the same every time.
  const hue=text=>[...text].reduce((n,c)=>(n*31+c.charCodeAt(0))%360,7);
  async function mount(content,ctx){
    const {h,api,button,state,heading}=ctx;
    const readerOnly=new URLSearchParams(location.search).get('reader')==='1';
    document.body.classList.toggle('reader-window',readerOnly);
    if(readerOnly){content.append(LibraryTools.pdfReader().root);return;}
    let books=(await api('books')).books;
    const wanted=state.openBook;state.openBook=null;
    const file=h('input',{type:'file',accept:'application/pdf,.pdf',multiple:true,hidden:true,'aria-label':'Choose PDFs',onchange:()=>add([...file.files]).finally(()=>{file.value='';})});
    const status=h('p.status-message',{role:'status'}),shelf=h('div.shelf-grid'),page=h('div');content.append(page);
    async function add(files){
      const pdfs=files.filter(f=>/\.pdf$/i.test(f.name)||f.type==='application/pdf');
      try{
        if(!pdfs.length)throw new Error('Choose a PDF');
        for(const [i,f] of pdfs.entries()){
          if(f.size>LIMIT)throw new Error(f.name+' is larger than 128 MB');
          status.textContent='Adding '+f.name+(pdfs.length>1?' ('+(i+1)+' of '+pdfs.length+')':'')+'…';
          const data=await new Promise((done,fail)=>{const r=new FileReader();r.onload=()=>done(r.result.split(',')[1]);r.onerror=()=>fail(new Error('Could not read '+f.name));r.readAsDataURL(f);});
          await api('books',{title:f.name.replace(/\.pdf$/i,'').replace(/_/g,' ').trim(),author:'',data});
        }
        status.textContent=pdfs.length===1?'Added to your shelf.':pdfs.length+' books added to your shelf.';
      }catch(err){status.textContent=err.message;}
      books=(await api('books')).books;draw();
    }
    function edit(book){ctx.modal('Edit book',(body,close)=>{
      const title=h('input',{value:book.title}),author=h('input',{value:book.author}),pages=h('input',{type:'number',min:1,value:book.pages||''}),done=h('input',{type:'checkbox',checked:book.status==='finished'});
      body.append(ctx.field('Title',title),ctx.field('Author',author),ctx.field('Number of pages',pages),h('label.toolbar',[done,'I have finished this book']),h('div.dialog-actions',[
        button('Remove from shelf',async()=>{if(!confirm('Remove '+book.title+'?\n\nThis deletes Caissa’s copy of the PDF and your notes in it. The file you added it from is not touched.'))return;await api('books/'+book.id,null,'DELETE');close();await refresh();},'danger'),
        button('Cancel',close),button('Save',async()=>{await api('books/'+book.id,{title:title.value,author:author.value,pages:Number(pages.value)||null,status:done.checked?'finished':'reading'},'PUT');close();await refresh();},'primary')]));});}
    async function refresh(){books=(await api('books')).books;draw();}
    function draw(){
      shelf.replaceChildren(...books.map(b=>{const part=b.status==='finished'?1:b.pages&&b.opened_at?Math.min(1,b.page/b.pages):0;
        return h('article.shelf-book',[h('button.book-cover',{type:'button',style:{'--hue':hue(b.title)},'aria-label':'Read '+b.title,onclick:()=>read(b)},[h('strong',{text:b.title}),h('span',{text:b.author||''})]),
          h('progress',{max:1,value:part,'aria-label':'Read so far'}),
          h('div.book-foot',[h('small.muted',{text:(b.status==='finished'?'Finished':b.opened_at?'Page '+b.page+(b.pages?' of '+b.pages:''):'Not started')+(b.notes?' · '+b.notes+(b.notes===1?' note':' notes'):'')}),button('Edit',()=>edit(b),'quiet')])]);}),
        h('button.book-add',{type:'button',onclick:()=>file.click()},[h('strong',{text:'＋ Add PDFs'}),h('span.muted',{text:'or drop them anywhere in the window'})]));
    }
    function home(){
      page.replaceChildren(heading('Your chess bookshelf','Books','Read your chess PDFs with a board beside the page.',[button('Add PDFs',()=>file.click(),'primary')]),file,status,shelf);draw();}

    async function read(book){
      const frame=h('iframe.pdf-reader',{title:book.title}),number=h('input',{type:'number',min:1,value:book.page,'aria-label':'Page'}),total=h('span.muted',{text:book.pages?'of '+book.pages:''});
      let at=0;
      const turn=async to=>{to=Math.max(1,Math.min(book.pages||100000,Number(to)||1));if(to===at)return;at=to;number.value=to;book.page=to;frame.src='/api/books/'+book.id+'/file#page='+to;await api('books/'+book.id,{page:to},'PUT');};
      number.addEventListener('change',()=>turn(number.value).catch(e=>App.toast(e.message)));
      const holder=h('div.board-holder'),line=h('p.muted.book-line');let game=new Chess(),played=[],start=null;
      const text=h('textarea',{rows:2,placeholder:'A note for this page','aria-label':'Note'}),notes=h('div.book-notes');
      let board=null;
      const drawBoard=quiet=>{board.setPosition(game,quiet?{sound:false}:undefined);const last=game.lastMove();board.setLastMove(last?[last.from,last.to]:null);line.textContent=played.map((s,i)=>(i%2===0&&!start?(i/2+1)+'. ':'')+s).join(' ')||'Set up the position you are reading about.';
        board.setMovable({color:game.turnColor(),dests:game.destinationsMap(),onMove:(from,to)=>{const go=promotion=>{const m=game.move({from,to,promotion});if(m)played.push(m.san);drawBoard();};
          if(game.get(from)?.type==='p'&&/[18]$/.test(to))ctx.promote(go);else go();}});};
      const setUp=fen=>{game=fen?new Chess(fen):new Chess();start=fen||null;played=[];drawBoard(true);};
      function drawNotes(list){book.notes=list.length;notes.replaceChildren(...(list.length?list.map(n=>h('div.book-note',[h('button.linkish',{type:'button',text:'Page '+n.page,onclick:()=>{turn(n.page).catch(e=>App.toast(e.message));if(n.fen)setUp(n.fen);}}),n.fen?h('span.kind-badge',{text:'position'}):'',h('p',{text:n.note}),
        h('button.dialog-close',{type:'button',text:'×','aria-label':'Delete this note',onclick:()=>api('books/'+book.id+'/notes/'+n.id,null,'DELETE').then(d=>drawNotes(d.notes)).catch(e=>App.toast(e.message))})])):[h('p.muted',{text:'Notes and positions you save appear here, by page.'})]));}
      const save=async withBoard=>{const out=await api('books/'+book.id+'/notes',{page:Number(number.value),note:text.value,fen:withBoard?game.fen():null});text.value='';drawNotes(out.notes);};
      const layout=h('div.book-reader',[h('div.book-page',[frame]),h('div.section-stack',[
        h('section.card.card-pad',[holder,line,h('div.toolbar',[button('Back',()=>{if(!played.length)return;game.undo();played.pop();drawBoard(true);},'quiet'),button('Start position',()=>setUp(null),'quiet'),button('Flip',()=>board.toggleOrientation(),'quiet'),
          button('Paste a FEN',()=>ctx.modal('Set up a position',(body,close)=>{const fen=h('input',{placeholder:'FEN'});body.append(ctx.field('FEN',fen),h('div.dialog-actions',[button('Cancel',close),button('Set up',()=>{setUp(ctx.readFen(fen.value));close();},'primary')]));fen.focus();}),'quiet'),button('Analyse',()=>ctx.analyzeFen(game.fen()),'quiet')])]),
        h('section.card.card-pad',[h('h2',{text:'Notes'}),text,h('div.toolbar',[button('Save note',()=>save(false),'primary'),button('Save with this position',()=>save(true))]),notes])])]);
      page.replaceChildren(h('div.book-bar',[button('← Shelf',async()=>{home();await refresh();}),h('h1',{text:book.title}),h('div.toolbar',[button('‹',()=>turn(at-1)),h('label.toolbar',['Page',number,total]),button('›',()=>turn(at+1)),
        button('Mark finished',async()=>{await api('books/'+book.id,{status:'finished'},'PUT');App.toast('Marked as finished');},'quiet'),button('Separate window',()=>LibraryTools.separateBook(book.id),'quiet')])]),layout);
      page.querySelectorAll('.book-bar button')[1].setAttribute('aria-label','Previous page');page.querySelectorAll('.book-bar button')[2].setAttribute('aria-label','Next page');
      board=new Board(holder,{viewOnly:false});ctx.setPreview(board);ctx.applyPrefs();drawBoard(true);
      drawNotes((await api('books/'+book.id+'/notes')).notes);await turn(book.page);
    }
    home();
    // PDFs dropped anywhere in the window arrive here.
    const dropped=state.droppedBooks;state.droppedBooks=null;if(dropped)await add(dropped);
    const chosen=books.find(b=>b.id===wanted);if(chosen)await read(chosen);
  }
  window.BooksView={mount};
})();
