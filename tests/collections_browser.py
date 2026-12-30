"""Renaming a collection, and the master search saving what it searched for as its own shelf."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright

KID='[Event "?"]\n[White "Morozevich, A"]\n[Black "X"]\n[Date "1999.05.01"]\n[Result "1-0"]\n\n1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. f3 O-O 1-0'
SICILIAN='[Event "?"]\n[White "Y"]\n[Black "Morozevich, A"]\n[Date "2011.03.02"]\n[Result "0-1"]\n\n1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 0-1'
OLD_KID='[Event "?"]\n[White "Morozevich, A"]\n[Black "Z"]\n[Date "1994.09.09"]\n[Result "1/2-1/2"]\n\n1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O 1/2-1/2'

with tempfile.TemporaryDirectory(prefix='caissa-collections-') as data:
    os.environ['DATA_DIR']=data
    import server
    server.Handler.log_message=lambda *args:None
    httpd=ThreadingHTTPServer(('127.0.0.1',0),partial(server.Handler,directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1000})
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            from playwright.sync_api import expect
            page.goto('http://127.0.0.1:'+str(httpd.server_port))
            page.wait_for_function('window.Caissa')

            # ---- renaming a collection from Study folders ----
            page.evaluate("""async(pgn)=>{
              await Caissa.api('games',{pgn,collection:'Typo colection'});
              await Caissa.go('studies');
            }""",KID)
            page.get_by_text('All collections · export, delete and position indexing',exact=True).click()
            row=page.locator('.context-item').filter(has_text='Typo colection')
            row.get_by_role('button',name='More actions',exact=False).first.click()
            page.get_by_role('menuitem',name='Rename',exact=True).click()
            name=page.get_by_label('Collection name',exact=True)
            expect(name).to_have_value('Typo colection')
            name.fill('Annotated tournament games')
            page.get_by_role('button',name='Save name',exact=True).click()
            page.get_by_text('Collection renamed',exact=True).wait_for()
            page.get_by_text('All collections · export, delete and position indexing',exact=True).click()
            expect(page.get_by_text('Annotated tournament games · 1 games',exact=True)).to_be_visible()
            assert page.get_by_text('Typo colection · 1 games',exact=True).count()==0
            # The PGN folder moved with the name, so the game still reads back.
            game=page.evaluate("()=>Caissa.api('games?collection=Annotated tournament games')")['games'][0]
            assert 'annotated-tournament-games' in game['path'],game['path']

            # ---- a master search keeps what it asked for ----
            fetched=[]
            def mentor(url,*_args,**_kw):
                fetched.append(url)
                if url.endswith('.html'):
                    return b'<a href="players/Morozevich.zip">Morozevich.pgn</a></td><td>Alexander Morozevich, 3 games</td>'
                return '\n\n'.join([KID,SICILIAN,OLD_KID]).encode()
            server.api.masters.get=mentor
            def fetch(opening,since='',until=''):
                page.evaluate("()=>Caissa.go('masters')")
                page.get_by_label('Player',exact=True).fill('Morozevich')
                page.get_by_label('Opening',exact=True).fill(opening)
                page.get_by_label('From year',exact=True).fill(since)
                page.get_by_label('To year',exact=True).fill(until)
                page.keyboard.press('Escape')
                page.get_by_role('button',name='Get games',exact=True).click()
            fetch("King's Indian Defense",'1996','2012')
            page.get_by_role('heading',name='1 game by Alexander Morozevich',exact=True).wait_for()
            shelf="Masters / Alexander Morozevich / King's Indian Defense 1996–2012"
            shelved=page.evaluate("(name)=>Caissa.api('games?'+new URLSearchParams({collection:name}))",shelf)
            assert shelved['total']==1,shelved
            assert shelved['games'][0]['date'].startswith('1999'),shelved['games'][0]['date']
            # A wider search is a shelf of its own. The game in both is linked, not copied,
            # and the archive already downloaded is read again rather than fetched again.
            fetch("King's Indian Defense")
            page.get_by_role('heading',name='2 games by Alexander Morozevich',exact=True).wait_for()
            assert sum(not u.endswith('.html') for u in fetched)==1,fetched
            assert page.evaluate("()=>Caissa.api('games?q=Morozevich')")['total']==2
            page.get_by_role('button',name='Browse games',exact=True).first.click()
            page.wait_for_function("()=>document.querySelector('.desk-body')?.dataset.view==='database'")
            wide=page.evaluate("()=>Caissa.state.collections.find(c=>c.name.endsWith(\"King's Indian Defense\")).id")
            assert page.evaluate('()=>Caissa.state.filters')=={'collection':str(wide)}
            page.locator('table.games tbody tr:not(.loading)').nth(1).wait_for()
            page.screenshot(path=str(ROOT/'tmp'/'masters-shelf.png'))

            # ---- a connected lichess account is not asked for a token again ----
            page.evaluate("()=>Caissa.go('imports')")
            expect(page.locator('.account-note')).to_contain_text('Not connected to lichess')
            page.evaluate("""()=>{
              CaissaAccount.set({connected:true,username:'ExampleUser',scopes:['study:read']});
            }""")
            expect(page.locator('.account-note')).to_contain_text('importing as ExampleUser')
            page.get_by_label('Service',exact=True).select_option('chesscom')
            expect(page.locator('.account-note')).to_be_hidden()
            page.get_by_label('Service',exact=True).select_option('lichess')
            expect(page.locator('.account-note')).to_contain_text('importing as ExampleUser')
            page.evaluate("()=>CaissaAccount.set({connected:false})")
            expect(page.locator('.account-note')).to_contain_text('Not connected to lichess')

            assert not errors,errors
            browser.close()
            print('Collection rename, master shelf and lichess connection checks passed')
    finally:
        httpd.shutdown()
        httpd.server_close()
        server.api.engine.stop()
        server.api.library.close()
