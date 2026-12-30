"""Run with .venv/Scripts/python tests/workbench_browser.py (Playwright + Edge)."""
import os
from pathlib import Path
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from playwright.sync_api import sync_playwright
from browser_util import wait_until, wait_for_index
from progress_browser_checks import check_progress


with tempfile.TemporaryDirectory(prefix='caissa-browser-') as data:
    os.environ['DATA_DIR']=data
    import server
    server.Handler.log_message=lambda *args:None
    httpd=ThreadingHTTPServer(('127.0.0.1',0),partial(server.Handler,directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(httpd.server_port)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1600,'height':1100})
            errors=[]
            page.on('pageerror',lambda e:(errors.append(str(e)),print('Browser error:',e,flush=True)))
            page.on('dialog',lambda d:d.accept())
            page.goto(url+'/#workspace/database')
            page.wait_for_function('window.Caissa && document.querySelector(".games")')
            check_progress(page)
            # The golden rule: a1 dark, h1 light, and the board agreeing with Game.squareColor.
            mismatch=page.evaluate("""()=>{const bad=[];
              for(const f of 'abcdefgh')for(let r=1;r<=8;r++){const key=f+r;
                const el=document.querySelector('.board-holder .cg-board square[data-key="'+key+'"]');
                if(!el){bad.push(key+':missing');continue;}
                const shown=el.classList.contains('light')?'light':'dark';
                if(shown!==Chess.squareColor(key))bad.push(key+':'+shown);}
              return bad;}""")
            assert mismatch==[],mismatch
            page.evaluate('''async()=>{await Caissa.api('games',{pgn:'[Event "Browser test"]\\n[White "Alpha"]\\n[Black "Beta"]\\n[Result "0-1"]\\n\\n1. f3 e5 2. g4 Qh4# 0-1'});await Caissa.go('database');}''')
            page.locator('tbody tr').first.click()
            page.wait_for_selector('.preview .btn.primary')
            assert page.locator('.preview piece.black.queen').count()==1
            assert 'translate(700%, 400%)' in page.locator('.preview piece.black.queen').get_attribute('style')
            page.locator('.preview .btn.primary').click()
            page.wait_for_selector('.analysis-board')
            assert page.get_by_text('Hold to peek',exact=True).count()==0
            page.get_by_role('button',name='Last move',exact=True).click()
            assert 'Qh4#' in page.locator('.move-tree button.current').inner_text()
            page.locator('.analysis-board .cg-wrap').hover()
            page.mouse.wheel(0,-120)
            assert 'g4' in page.locator('.move-tree button.current').inner_text()
            wrap=page.locator('.analysis-board .cg-wrap').bounding_box()
            x,y,w=wrap['x'],wrap['y'],wrap['width']
            page.mouse.move(x+w/16,y+w*15/16)
            page.mouse.down(button='right')
            page.mouse.move(x+w*3/16,y+w*11/16)
            page.mouse.up(button='right')
            assert page.locator('.analysis-board .cg-shapes line').count()==1
            # Drawing the same arrow again removes it; a different colour recolours in place.
            def sweep(mods=None):
                page.mouse.move(x+w/16,y+w*15/16)
                page.keyboard.down(mods) if mods else None
                page.mouse.down(button='right')
                page.mouse.move(x+w*3/16,y+w*11/16,steps=6)
                assert page.locator('.analysis-board .cg-shapes line').count()>=1,'live preview while dragging'
                page.mouse.up(button='right')
                page.keyboard.up(mods) if mods else None
            sweep()
            assert page.locator('.analysis-board .cg-shapes line').count()==0,'redrawing removes'
            sweep('Shift')
            assert page.locator('.analysis-board .cg-shapes line').count()==1
            assert page.locator('.analysis-board .cg-shapes .shape-red').count()>0,'Shift paints red'
            sweep()
            assert page.locator('.analysis-board .cg-shapes .shape-green').count()>0,'recoloured in place'
            assert page.locator('.analysis-board .cg-shapes line').count()==1,'not stacked'
            page.get_by_role('button',name='Clear arrows',exact=True).click()
            assert page.locator('.analysis-board .cg-shapes line').count()==0
            # Right-clicking while a piece is held abandons the move, as on lichess: the
            # piece goes home, no arrow is painted in its place, and the tree is untouched.
            def square(file,rank):
                return x+w*('abcdefgh'.index(file)+.5)/8, y+w*(8-rank+.5)/8
            standing=page.evaluate('Caissa.state.node.san')
            page.mouse.move(*square('a',7))
            page.mouse.down()
            page.mouse.move(*square('a',5),steps=5)
            assert page.locator('.analysis-board piece.dragging').count()==1,'piece follows the cursor'
            page.mouse.down(button='right')
            assert page.locator('.analysis-board piece.dragging').count()==0,'right click drops the piece'
            page.mouse.up(button='right')
            page.mouse.up()
            assert page.evaluate('Caissa.state.node.san')==standing,'a cancelled drag plays no move'
            assert page.locator('.analysis-board .cg-board square.selected').count()==0,'and leaves nothing selected'
            assert page.locator('.analysis-board .cg-shapes line').count()==0,'and draws no arrow'
            assert page.locator('.analysis-board piece.black.pawn').count()==8,'the pawn is still on the board'
            before=page.locator('.analysis-board .cg-wrap').bounding_box()['width']
            page.locator('.board-resize').hover()
            page.mouse.down()
            page.mouse.move(x+before+70,y+before+5)
            page.mouse.up()
            assert page.locator('.analysis-board .cg-wrap').bounding_box()['width']>before
            page.get_by_role('button',name='More actions',exact=False).first.click()
            page.get_by_role('menuitem',name='Board editor',exact=True).click()
            page.get_by_label('FEN',exact=True).fill('8/8/8/8/8/5k2/8/7K w - - 0 1')
            page.get_by_role('button',name='Apply position',exact=True).click()
            page.wait_for_function('Caissa.state.parsed.headers.Event === "Edited position" && !document.querySelector("dialog")')
            page.route('**/api/tablebase?*',lambda r:r.fulfill(json={'category':'draw','dtz':0,'moves':[]}))
            page.get_by_label('Show exact endgame results (online)').check()
            page.get_by_text('White to move: draw',exact=True).wait_for()
            page.get_by_role('button',name='Analyze',exact=True).click()
            page.wait_for_selector('.engine-line',timeout=30000)
            page.get_by_text('Engine & system usage',exact=True).click()
            page.wait_for_function('document.querySelector(".engine-stats")&&document.querySelectorAll(".engine-stat").length>10')
            # The telemetry grid names what it reports, and says so plainly when the
            # machine publishes no sensor rather than printing an invented number.
            labels=[t.title() for t in page.locator('.engine-stats small').all_inner_texts()]
            for wanted in ['Engine','Threads','Cores','Hash','Depth','Nodes','Speed',
                           'Engine Cpu','Engine Memory','Machine Cpu','Cpu Temperature','Power Draw']:
                assert wanted in labels,(wanted,labels)
            cores=page.locator('.engine-stats .engine-stat',has_text='Cores').inner_text()
            assert 'logical' in cores,cores
            for missing in page.locator('.engine-stats .stat-missing b').all_inner_texts():
                assert missing in ('\u2014','not reported'),missing
            # Stop the search first: live analysis rewrites these lines underneath you.
            page.get_by_label('Live analysis',exact=True).uncheck()
            # The line count runs 1 to 5 with nothing skipped, and each of the five
            # ranks paints a colour of its own: a fifth arrow must not look like the first.
            assert [o.strip() for o in page.locator('select[aria-label=Lines] option').all_inner_texts()]==['1','2','3','4','5']
            painted=page.evaluate('''()=>{const svg=document.querySelector('.analysis-board .cg-shapes');
              const ns='http://www.w3.org/2000/svg',seen=[];
              for(const brand of ['green','blue','red','yellow','purple']){
                const probe=document.createElementNS(ns,'line');
                probe.setAttribute('class','shape-'+brand);svg.append(probe);
                seen.push(getComputedStyle(probe).stroke);probe.remove();}
              return seen;}''')
            assert len(set(painted))==5,painted
            assert all(colour and colour!='none' for colour in painted),painted
            # Depth is legible on its own, and a line can be walked in the move tree.
            assert page.locator('.engine-line .line-depth').first.inner_text().startswith('depth')
            pv=page.locator('.engine-line span').nth(2).inner_text().split()
            page.get_by_role('button',name='Add to tree',exact=True).first.click()
            page.wait_for_function('(san)=>Caissa.state.node.san===san',arg=pv[0])
            assert page.locator('.move-tree button.current').inner_text().strip().startswith(pv[0])
            # Annotations land in the game as they are typed - there is no Keep button.
            assert page.get_by_role('button',name='Keep annotation').count()==0
            page.get_by_label('Position comment',exact=True).fill('key idea')
            page.wait_for_function('Caissa.state.node.comment==="key idea"')
            # Panels hide and cross between the two docks, and each tab keeps its own layout.
            assert page.locator('.dock-main [data-panel=notation]').count()==1
            page.locator('[data-panel=tags] .panel-btn[aria-label="Hide Game tags"]').click()
            assert page.locator('[data-panel=tags]').count()==0
            page.locator('[data-panel=notation] .panel-btn[aria-label="Move Notation to the other column"]').click()
            assert page.locator('.dock-side [data-panel=notation]').count()==1
            page.get_by_role('button',name='New analysis board',exact=True).click()
            page.wait_for_function('document.querySelectorAll(".board-tab").length===2')
            # A new tab starts from the remembered arrangement, not the neighbour's edits.
            assert page.locator('.dock-main [data-panel=notation]').count()==1,'new tab uses the saved layout'
            assert page.locator('[data-panel=tags]').count()==1
            page.locator('.board-tab').first.locator('.tab-label').click()
            page.wait_for_function('document.querySelector(".dock-side [data-panel=notation]")!==null')
            assert page.locator('[data-panel=tags]').count()==0,'each tab restores its own layout'
            page.locator('.board-tab').nth(1).locator('.tab-close').click()
            page.wait_for_function('document.querySelectorAll(".board-tab").length===1')
            # Nothing inside the analysis grid should scroll until a panel is given a height,
            # and the grip has to be able to pull a panel past its own content.
            # The move list is the one scroller a panel is meant to have. Anything else
            # scrolling means the inner caps are stacking scrollbars again.
            overflowing=page.evaluate("""()=>{const out=[];
              for(const el of document.querySelectorAll('.analysis-grid *')){
                if(el.classList.contains('move-tree'))continue;
                if(!/auto|scroll/.test(getComputedStyle(el).overflowY))continue;
                if(el.scrollHeight-el.clientHeight>1)out.push((el.dataset.panel||el.className)+':'+(el.scrollHeight-el.clientHeight));}
              return out;}""")
            assert overflowing==[],overflowing
            assert page.evaluate("getComputedStyle(document.querySelector('[data-panel=notation] .panel-body')).overflowY")=='hidden'
            grip=page.locator('[data-panel=engine] .panel-grip')
            grip.hover()
            spot=grip.bounding_box()
            short=page.evaluate("document.querySelector('[data-panel=engine] .panel-body').offsetHeight")
            page.mouse.down()
            page.mouse.move(spot['x']+spot['width']/2,spot['y']+240,steps=10)
            page.mouse.up()
            tall=page.evaluate("document.querySelector('[data-panel=engine] .panel-body').offsetHeight")
            assert tall>short+150,(short,tall)
            assert page.evaluate('Caissa.state.boards[Caissa.state.boardIndex].layout.heights.engine')>short+150
            # Saving offers every collection of the chosen kind outright, not just My games.
            page.evaluate('''async()=>{await Caissa.api('collections',{name:'Model games'});Caissa.state.dirty=false;await Caissa.go('analysis');}''')
            page.get_by_role('button',name='Save game',exact=True).click()
            names=page.locator('dialog select[aria-label="Collection"]')
            assert 'Model games' in names.inner_text(),names.inner_text()
            assert 'My games' in names.inner_text(),names.inner_text()
            # Switching what this is switches which collections can hold it, and a
            # game collection must not be offered as a home for a study position.
            page.locator('dialog select[aria-label="Save as"]').select_option('studies')
            assert 'Model games' not in names.inner_text(),names.inner_text()
            assert 'New collection' in names.inner_text(),names.inner_text()
            # Every dialog closes without the keyboard.
            page.locator('dialog .dialog-close').click()
            page.wait_for_selector('dialog',state='detached')
            # A game on more than one shelf says so in the list, and the dialog can add
            # and remove a shelf without copying the PGN.
            shared_pgn='\n'.join(['[Event "Shared game"]', '[White "Alpha"]', '[Black "Beta"]',
                                  '[Result "1-0"]', '', '1. c4 e5 1-0'])
            page.evaluate('''async(pgn)=>{
              await Caissa.api('games',{pgn,collection:'Shelf one'});
              await Caissa.api('games',{pgn,collection:'Shelf two'});
              Caissa.state.filters={kind:'games',q:'Shared game'};Caissa.state.offset=0;
              await Caissa.go('database');}''',shared_pgn)
            page.wait_for_selector('tbody tr td.multi-collection')
            marker=page.locator('tbody tr td.multi-collection').first
            assert '+1' in marker.inner_text(),marker.inner_text()
            assert 'Shelf one' in marker.inner_text(),marker.inner_text()
            shelves=page.evaluate('''async()=>{
              const found=await Caissa.api('games?'+new URLSearchParams({q:'Shared game',limit:1}));
              const id=found.games[0].id;
              const before=await Caissa.api('games/'+id+'/collections');
              await Caissa.api('games/'+id+'/collections',{collection:'Shelf three'});
              const after=await Caissa.api('games/'+id+'/collections');
              await Caissa.api('games/'+id+'/collections/Shelf%20three',null,'DELETE');
              const back=await Caissa.api('games/'+id+'/collections');
              const total=(await Caissa.api('games?'+new URLSearchParams({q:'Shared game'}))).total;
              return {before:before.collections.map(c=>c.name),after:after.collections.map(c=>c.name),
                      back:back.collections.map(c=>c.name),total};}''')
            assert shelves['before']==['Shelf one','Shelf two'],shelves
            assert shelves['after']==['Shelf one','Shelf three','Shelf two'],shelves
            assert shelves['back']==['Shelf one','Shelf two'],shelves
            assert shelves['total']==1,shelves          # one game, three shelves, never copied
            # A study position saved into a studies collection stays out of the game
            # database, and is still found by asking for study positions.
            page.evaluate('''async()=>{await Caissa.api('games',{pgn:'[Event "Kept aside"]\\n[White "Study"]\\n[Black "Position"]\\n[Result "*"]\\n\\n1. d4 *',collection:'My studies',kind:'studies'});}''')
            listed=page.evaluate('''async()=>{
              const games=await Caissa.api('games?'+new URLSearchParams({kind:'games',limit:200}));
              const studies=await Caissa.api('games?'+new URLSearchParams({kind:'studies',limit:200}));
              const all=await Caissa.api('games?'+new URLSearchParams({limit:200}));
              return {games:games.games.map(g=>g.event),studies:studies.games.map(g=>g.event),total:all.total};}''')
            assert 'Kept aside' not in listed['games'],listed
            assert listed['studies']==['Kept aside'],listed
            assert listed['total']>len(listed['games']),listed
            # PGN comment commands: [%evp from,to,...] is the main line's engine eval per
            # ply. It belongs beside the moves, not in the notes, and must survive a save.
            evp_pgn=('[Event "Evp"]\n[White "Alpha"]\n[Black "Beta"]\n[Result "*"]\n\n'
                     '{[%evp 0,4,10,-20,30,-40,50] Opening note.} '
                     '1. e4 $10 e5 (1... c5 $19 {Sharper.}) 2. Nf3 Nc6 *')
            page.evaluate('''async(pgn)=>{await Caissa.api('games',{pgn,collection:'Evp'});
              const found=await Caissa.api('games?'+new URLSearchParams({collection:'Evp',limit:1}));
              Caissa.state.dirty=false;await Caissa.openGame(found.games[0].id);}''',evp_pgn)
            page.wait_for_selector('.move-tree button')
            assert page.evaluate('Caissa.state.parsed.root.comment')=='Opening note.','prose survives the harvest'
            chips=page.locator('.move-eval').all_inner_texts()
            assert chips==['-0.20','+0.30','-0.40','+0.50'],chips
            # The variation shares a ply with the main line but not its evaluation.
            assert page.evaluate('''(()=>{const v=Caissa.state.parsed.root.children[0].children[1];
              return v.san+':'+(v.eval?'has':'none');})()''')=='c5:none'
            texts=page.evaluate('[...document.querySelectorAll(".move-tree button")].map(b=>b.textContent.trim())')
            assert any(t.startswith('e4') and '=' in t for t in texts),texts
            assert any('c5' in t and '\u2212+' in t for t in texts),texts
            assert '[%evp 0,4,10,-20,30,-40,50]' in page.evaluate('Caissa.serialize(Caissa.state.parsed)')
            # Drawings belong to the move, survive stepping away and back, are marked in
            # the move list, and are written into the PGN as [%cal]/[%csl] like lichess.
            page.evaluate('''async()=>{Caissa.state.dirty=false;await Caissa.go('analysis');}''')
            page.wait_for_selector('.analysis-board .cg-wrap')
            page.get_by_role('button',name='Next move',exact=True).click()
            wrap=page.locator('.analysis-board .cg-wrap').bounding_box()
            bx,by,bw=wrap['x'],wrap['y'],wrap['width']
            page.mouse.move(bx+bw/16,by+bw*15/16)
            page.mouse.down(button='right')
            page.mouse.move(bx+bw*3/16,by+bw*11/16,steps=6)
            page.mouse.up(button='right')
            page.wait_for_function('(Caissa.state.node.shapes||[]).length===1')
            drawn=page.evaluate('Caissa.state.node.shapes[0]')
            assert drawn['from']=='a1' and drawn['to']=='b3' and drawn['brand']=='green',drawn
            assert page.locator('.move-tree .move-drawings').count()>=1,'the move list describes the drawing'
            page.get_by_role('button',name='First position',exact=True).click()
            assert page.locator('.analysis-board .cg-shapes line').count()==0,'other moves keep their own board'
            page.get_by_role('button',name='Next move',exact=True).click()
            page.wait_for_function('document.querySelectorAll(".analysis-board .cg-shapes line").length===1')
            written=page.evaluate('Caissa.serialize(Caissa.state.parsed)')
            assert '[%cal Ga1b3]' in written,written[-260:]
            # And they come back when the game is reopened.
            page.evaluate('''async(pgn)=>{const parsed=PGN.parse(pgn);Caissa.state.parsed=parsed;
              Caissa.state.node=parsed.root;Caissa.state.dirty=false;await Caissa.go('analysis');}''',written)
            page.wait_for_selector('.move-tree button')
            assert page.evaluate('''(()=>{const n=Caissa.state.parsed.root.children[0];
              return (n.shapes||[]).map(s=>s.brand+s.from+s.to).join();})()''')=='greena1b3'
            # The Facts tab reads Wikipedia; the lookup is stubbed so the test stays offline.
            page.route('**/api/facts?*',lambda r:r.fulfill(json={'groups':[{'label':'The players','note':None,
              'items':[{'title':'Alpha','extract':'A player.','url':'https://en.wikipedia.org/wiki/Alpha'}]}],
              'message':None,'query':{}}))
            page.get_by_role('button',name='Facts',exact=True).click()
            page.get_by_text('Background from Wikipedia',exact=True).wait_for()
            assert page.get_by_role('link',name='Alpha',exact=True).count()==1
            assert 'Wikipedia' in page.locator('.context-body').inner_text()
            # Put the library back as it was so the import-history checks below stay honest.
            page.evaluate('''async()=>{const cols=(await Caissa.api('collections')).collections;
              const evp=cols.find(c=>c.name==='Evp');
              if(evp)await Caissa.api('collections/'+evp.id,null,'DELETE');
              Caissa.state.dirty=false;}''')
            page.evaluate('Caissa.go("settings")')
            page.get_by_label('Dark theme',exact=True).check()
            page.wait_for_function('document.body.classList.contains("dark-theme")')
            page.get_by_role('button',name='Merida',exact=True).click()
            page.wait_for_function('document.querySelector(".settings-grid piece").style.backgroundImage.includes("merida")')
            assert 'merida' in page.locator('.piece-swatch.active .piece-pair img').first.get_attribute('src')
            treatment=page.get_by_role('button',name='Warm wood',exact=True)
            assert 'merida' in treatment.locator('img').first.get_attribute('src'),'treatment thumbnails follow the chosen set'
            treatment.click()
            page.wait_for_function('document.body.classList.contains("piece-wood")')
            page.evaluate('''async()=>{
              window.__storageChoice=null;window.__storageSaved=false;window.__revealed=false;
              window.pywebview={api:{storage_info:async()=>({path:'C:/CurrentLibrary'}),
                reveal_storage_folder:async()=>{window.__revealed=true;return {opened:'C:/CurrentLibrary'};},
                choose_storage_folder:async()=>window.__storageChoice,
                use_storage_folder:async()=>{window.__storageSaved=true;return {pending:window.__storageChoice};},
                cancel_storage_change:async()=>({cancelled:true})}};
              await Caissa.go('settings');
            }''')
            page.get_by_role('button',name='Library & storage',exact=True).click()
            page.get_by_role('button',name='Show in folder',exact=True).click()
            assert page.evaluate('window.__revealed'),'Show in folder reaches the native bridge'
            page.get_by_role('button',name='Browse folders…',exact=True).click()
            assert page.get_by_role('button',name='Use selected folder',exact=True).is_disabled()
            page.evaluate('window.__storageChoice="D:/MyChess"')
            page.get_by_role('button',name='Browse folders…',exact=True).click()
            page.get_by_role('button',name='Use selected folder',exact=True).click()
            page.get_by_text('Saved. Close all Caissa windows',exact=False).wait_for()
            assert page.evaluate('window.__storageSaved')
            page.get_by_role('button',name='Cancel pending change',exact=True).click()
            page.get_by_text('Storage change cancelled.',exact=False).wait_for()
            page.evaluate('delete window.pywebview')
            page.evaluate('Caissa.go("imports")')
            undo=page.get_by_role('button',name='Undo import',exact=True)
            undo.first.wait_for()
            # Every batch, not just the first: the library has to end up empty for the
            # count below to mean anything, and each import is its own undoable batch.
            undone=0
            while undo.count():
                undo.first.click()
                undone+=1
                page.wait_for_function('(n)=>(document.querySelector(".import-history").textContent.match(/Undone/g)||[]).length>=n',arg=undone)
            assert page.evaluate('async()=>(await Caissa.api("stats")).games')==0
            for view in ['database','masters','repertoire','studies','tactics','settings']:
                page.evaluate('(view)=>Caissa.go(view)',view)
                assert page.locator('.view-error').count()==0,view
            page.evaluate('''async()=>{await Caissa.api('games',{pgn:'[Event "Delete me"]\\n[White "Match"]\\n[Result "*"]\\n\\n1. e4 e5 *'});Caissa.state.filters={event:'Delete me'};await Caissa.go('database');}''')
            before=page.locator('.library-summary strong').first.inner_text()
            page.get_by_role('button',name='More actions',exact=False).first.click()
            page.get_by_role('menuitem',name='Delete matching games',exact=True).click()
            page.get_by_role('button',name='Delete 1 games',exact=True).click()
            page.wait_for_function('!document.querySelector("table.games tbody tr:not(.loading) td.col-pick")')
            # The library total is a whole-library count, so it has to fall without a reload.
            page.wait_for_function('(was)=>document.querySelector(".library-summary strong").textContent!==was',arg=before)
            assert page.locator('.library-summary strong').first.inner_text()=='0',page.locator(".library-summary").inner_text()
            # An import started in one view has to land in the database without a reload,
            # even when the user walks away from the view that kicked it off.
            page.evaluate('Caissa.go("imports")')
            page.get_by_label('Collection name (required)',exact=True).fill('Fresh import')
            page.locator('#workspace textarea').first.fill('[Event "Fresh"]\n[White "Alpha"]\n[Black "Beta"]\n[Result "1-0"]\n\n1. d4 d5 1-0')
            page.get_by_role('button',name='Import PGN',exact=True).click()
            page.evaluate('Caissa.state.filters={};Caissa.go("database")')
            page.wait_for_function('document.querySelector(".library-summary strong").textContent==="1"',timeout=20000)
            assert page.locator('table.games tbody tr').first.locator('.col-white').inner_text().startswith('Alpha'),'the imported White player is listed straight away'
            assert page.locator('table.games tbody tr').first.locator('.col-black').inner_text().startswith('Beta'),'the imported Black player is listed straight away'
            # Opening names and their ECO span are offered from the library itself.
            page.get_by_role('button',name='Filters',exact=True).click()
            page.get_by_label('Colour',exact=True).select_option('white')
            page.get_by_label('Outcome',exact=True).select_option('win')
            page.get_by_label('Player',exact=True).fill('Alpha')
            page.get_by_role('button',name='Apply',exact=True).click()
            page.wait_for_function('Caissa.state.filters.outcome==="win"')
            matched=page.evaluate('async()=>(await Caissa.api("games?"+new URLSearchParams({...Caissa.state.filters,limit:1,offset:0}))).total')
            assert matched==1,matched
            assert page.evaluate('Caissa.state.filters.white')=='Alpha'
            assert page.evaluate('Caissa.state.filters.outcome')=='win'
            page.get_by_role('button',name='Filters',exact=True).click()
            page.get_by_role('button',name='Clear all fields',exact=True).click()
            page.wait_for_function('Object.keys(Caissa.state.filters).length===0')
            page.evaluate('''async()=>{Caissa.state.dirty=false;await Caissa.go('analysis');}''')
            page.get_by_role('button',name='More actions',exact=False).first.click()
            page.get_by_role('menuitem',name='Reset board',exact=True).click()
            page.wait_for_function('Caissa.state.node.fenAfter === Chess.DEFAULT_FEN')
            page.evaluate('App.stat("persistence-check",{count:7})')
            wait_until(page, 'async()=>JSON.parse((await Caissa.api("settings/trainer")).value).stats["persistence-check"].count===7')
            page.reload()
            page.wait_for_function('window.Caissa && App.store.stats["persistence-check"].count===7')
            assert page.evaluate('Caissa.state.prefs.darkMode')
            # Annotated PGNs retain all comments, including those after the result.
            page.evaluate('''async()=>{
              const text='[Event "Linares"]\\n[White "Karpov"]\\n[Black "Kasparov"]\\n[Annotator "Knaak"]\\n[Result "0-1"]\\n\\n{Introduction} 1. e4! {First note} {Second note} e5; Not a move: Qh9\\n2. Nf3 Nc6 0-1 {White resigned}';
              const parsed=PGN.parse(text),line=PGN.mainline(parsed.root);
              if(parsed.errors.length||!line[0].comment.includes('First note')||!line[0].comment.includes('Second note')||!line[3].comment.includes('White resigned')||line[0].nags[0]!=='$1')throw Error('PGN annotation loss');
              const roundtrip=PGN.parse(Caissa.serialize(parsed));if(!PGN.mainline(roundtrip.root).at(-1).comment.includes('White resigned'))throw Error('Save loses end comment');
              await Caissa.api('games',{pgn:text,collection:'Annotated tests'});Caissa.state.filters={annotator:'Knaak'};await Caissa.go('database');
            }''')
            assert page.locator('table.games tbody tr:not(.loading)').count()==1,'only the annotated game matches its annotator'
            assert 'Karpov' in page.locator('tbody').inner_text()
            page.locator('tbody tr').first.dblclick()
            page.get_by_text('White resigned',exact=True).wait_for()
            assert page.get_by_text('Introduction',exact=True).count()>0
            page.evaluate('Caissa.go("masters")')
            assert page.locator('.desk-body > .page-heading').count()==1
            assert page.locator('.desk-body').evaluate('(el)=>el.firstElementChild.classList.contains("page-heading")')
            server.api.masters.get=lambda url,*a,**k:b'<a href="players/Fischer.zip">Fischer.pgn</a></td><td>Robert James Fischer, 825 games</td>'
            page.get_by_label('Player',exact=True).press_sequentially('Fisc')
            page.locator('[role=option]',has_text='Robert James Fischer').wait_for()
            page.keyboard.press('Escape')
            page.evaluate('Caissa.go("books")')
            pdf=b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF'
            page.get_by_label('Choose PDFs',exact=True).set_input_files({'name':'Reading.pdf','mimeType':'application/pdf','buffer':pdf})
            page.get_by_text('Added to your shelf.',exact=True).wait_for()
            book_id=page.evaluate('async()=>(await Caissa.api("books")).books[0].id')
            response=page.request.get(url+'/api/books/'+str(book_id)+'/file',headers={'Range':'bytes=0-7'})
            assert response.status==206 and response.body()==pdf[:8]
            page.get_by_role('button',name='Read Reading',exact=True).click()
            page.get_by_label('Page',exact=True).fill('2')
            page.get_by_label('Page',exact=True).press('Enter')
            wait_until(page, 'async()=>(await Caissa.api("books")).books[0].page===2')
            page.evaluate('Caissa.go("analysis")')
            page.get_by_role('button',name='Panels',exact=True).click()
            page.get_by_label('Books',exact=True).check()
            page.get_by_label('Opening book',exact=True).check()
            page.get_by_role('button',name='Done',exact=True).click()
            page.locator('[data-panel=books]').get_by_label('Book',exact=True).select_option(str(book_id))
            assert page.locator('[data-panel=books] iframe').is_visible()
            page.evaluate('Caissa.go("openingbook")')
            page.get_by_role('button',name='Resize board',exact=True).wait_for()
            before=page.locator('.opening-grid .board-holder').bounding_box()['width']
            grip=page.get_by_role('button',name='Resize board',exact=True).bounding_box()
            page.mouse.move(grip['x']+12,grip['y']+12)
            page.mouse.down()
            page.mouse.move(grip['x']+112,grip['y']+12,steps=8)
            page.mouse.up()
            page.wait_for_function('Caissa.state.prefs.openingBoardSize>550')
            resized=page.locator('.opening-grid .board-holder').bounding_box()['width']
            assert resized>before+70
            page.evaluate('Caissa.go("database")')
            page.evaluate('Caissa.go("openingbook")')
            page.get_by_role('button',name='Resize board',exact=True).wait_for()
            assert abs(page.locator('.opening-grid .board-holder').bounding_box()['width']-resized)<2
            # The explorer opens on the collection tree now; the reference books are a tab over.
            assert page.locator('.context-tabs button.active').inner_text()=='Collection tree'
            page.get_by_role('button',name='Reference databases',exact=True).click()
            page.get_by_label('Reference database',exact=True).select_option('local')
            page.get_by_text('Add another collection to the tree',exact=True).click()
            page.get_by_label('Collection to index',exact=True).select_option(label='Annotated tests (1)')
            page.get_by_role('button',name='Index positions',exact=True).click()
            wait_until(page, 'async()=>!(await Caissa.api("study/index")).running')
            page.get_by_role('button',name='Refresh opening book',exact=True).click()
            page.locator('.book-move').get_by_role('button',name='e4',exact=True).wait_for()
            page.locator('.book-move').get_by_role('button',name='e4',exact=True).click()
            page.wait_for_function('''()=>document.querySelector('.tree-path')&&
              document.querySelector('.tree-path').textContent.trim().startsWith('1.e4')''')
            page.route('**/api/book?**',lambda r:r.fulfill(json={'source':'masters','total':9000,'cached':True,'moves':[{'san':'e5','games':9000,'white':3000,'draws':4000,'black':2000,'average_elo':2500}],'games':[],'reference_games':[]}))
            page.get_by_label('Reference database',exact=True).select_option('masters')
            page.get_by_text('Lichess Masters · 9,000 games · Saved reference',exact=True).wait_for()
            page.locator('.book-move').get_by_role('button',name='e5',exact=True).click()
            page.wait_for_function('''()=>document.querySelector('.tree-path')&&
              document.querySelector('.tree-path').textContent.includes('e5')''')
            # The breadcrumb walks back to any point in the line.
            page.locator('.tree-path .linkish').first.click()
            page.wait_for_function(r'''()=>document.querySelector('.tree-path')
              .textContent.trim().replace(/\s+/g,' ')==='1.e4' ''')
            page.unroute('**/api/book?**')
            page.evaluate('Caissa.go("repertoire")')
            page.get_by_text('How to use your repertoire',exact=True).wait_for()
            page.route('**/api/network',lambda r:r.fulfill(json={'reachable':False}))
            page.evaluate('Caissa.go("settings")')
            page.get_by_role('button',name='Account & connection',exact=True).click()
            page.get_by_role('button',name='Check online services',exact=True).click()
            page.get_by_text('PGN Mentor is unreachable.',exact=False).wait_for()
            from ui_quality import check
            check(page)
            from sound_boards import check as check_sounds
            check_sounds(page)
            for smoke in ['workspace-smoke.html','smoke.html']:
                page.goto(url+'/tests/'+smoke)
                page.wait_for_function('document.querySelector("#results").textContent.includes("DONE")',timeout=60000)
                result=page.locator('#results').inner_text()
                assert 'FAIL' not in result and 'no uncaught errors' in result,result
            assert not errors,errors
            print('PASS: final preview, navigation, arrows, resize, editor, tablebase, live engine, live annotation, panels, board tabs, appearance, import undo, bulk delete, reset, persistence, workspace and trainer smokes')
            browser.close()
    finally:
        server.api.live.stop()
        server.api.engine.stop()
        server.api.opponent.stop()
        httpd.shutdown()
        httpd.server_close()
        server.api.library.close()
