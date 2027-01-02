"""Imports always show what they are doing, and lichess downloads offer the token first."""
import os
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import Error, expect, sync_playwright


def launch(pw):
    if os.environ.get('BROWSER') == 'webkit':               # what the Mac app draws with
        return pw.webkit.launch(headless=True)
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


def game(i, extra=''):
    return '[Event "E"]\n[Site "https://lichess.org/x%06d"]\n[White "me"]\n[Black "r%d"]\n[Result "1-0"]\n%s\n1. e4 e5 1-0' % (i, i, extra)


with tempfile.TemporaryDirectory(prefix='caissa-imports-') as data:
    os.environ['DATA_DIR'] = data
    import server
    from backend import lichess
    server.Handler.log_message = lambda *args: None
    api = server.api
    api.library.setting('appearance', '{"tour": "skipped"}')
    api.library.setting('sync_options', '{"index": false, "automatic": false}')
    gate = threading.Event()
    asked = []

    def download(library, user, collection, token=None, progress=None, **rest):
        asked.append((user, token))
        for done in (0, 120, 300):
            progress(done)
            time.sleep(.3)
        gate.wait(60)
        return library.add_games('\n\n'.join(game(i) for i in range(5)), collection)

    def account(token):
        if token != 'lip_good':
            raise PermissionError('lichess does not recognise that token')
        return {'username': 'me', 'scopes': ['study:read'], 'can_read_studies': True}
    shots = os.environ.get('SHOTS')
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with patch.object(lichess, 'import_all_user_games', download), patch.object(lichess, 'account', account), \
                patch.object(lichess, 'count_user_games', lambda *a: 1200), \
                patch.object(lichess, 'studies', lambda *a: [{'id': 's%d' % i, 'name': 'Study %d' % i, 'updated_at': 5} for i in range(3)]), \
                patch.object(lichess, 'study_pgn', lambda sid, token=None: game(900 + int(sid[1]), '[ChapterURL "https://lichess.org/study/%s/c"]\n' % sid)), \
                sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page(viewport={'width': 1300, 'height': 1000})
            errors = []
            # WebKit reports a harmless notice of its own when a page is resized.
            page.on('pageerror', lambda e: 'ResizeObserver loop' in str(e) or errors.append(str(e)))
            page.goto('http://127.0.0.1:%d' % httpd.server_port)
            page.wait_for_selector('.home-grid')
            chip = page.locator('.account-chip')
            expect(chip).to_contain_text('Connect')
            page.evaluate("Caissa.go('imports')")

            # ---- the token comes before the download
            page.get_by_label('Account name', exact=True).fill('me')
            page.get_by_role('button', name='Add and sync', exact=True).click()
            dialog = page.locator('dialog')
            expect(dialog).to_contain_text('60 a second')
            if shots:
                page.wait_for_timeout(300)
                page.screenshot(path=shots + '-token.png')
            assert not asked and not api.sync.accounts(), 'nothing starts while the question is open'
            dialog.get_by_label('Paste the token here').fill('lip_bad')
            dialog.get_by_role('button', name='Connect and import', exact=True).click()
            page.get_by_text('does not recognise that token').wait_for()
            dialog.get_by_label('Paste the token here').fill('lip_good')
            dialog.get_by_role('button', name='Connect and import', exact=True).click()
            page.wait_for_selector('dialog', state='detached')

            # ---- the page and the corner both count
            row, corner = page.locator('.sync-account'), page.locator('.job-progress-card[data-job=import]')
            for place in (row, corner):
                expect(place).to_contain_text('300 of 1,200 games · 25%')
                assert place.locator('progress').evaluate('b=>b.value') == 25
            assert asked == [('me', 'lip_good')], asked
            expect(chip).to_contain_text('Syncing · 25%')

            # ---- studies asked for meanwhile say what they are waiting for, and then run
            page.evaluate("Caissa.go('studies')")
            studies = page.locator('.study-sync')
            studies.get_by_role('button', name='Import all my studies', exact=True).click()
            expect(studies).to_contain_text('Waiting for your other import to finish. 3 studies are next')
            waiting = page.locator('.job-progress-card[data-job=studies]')
            expect(waiting).to_contain_text('Waiting for another import')
            assert waiting.locator('progress').evaluate("b=>b.matches(':indeterminate')&&b.getBoundingClientRect().width>100")
            if shots:
                page.wait_for_timeout(500)
                page.screenshot(path=shots + '-running.png')
            page.evaluate("Caissa.go('home')")
            expect(corner).to_contain_text('300 of 1,200')
            gate.set()
            expect(corner).to_contain_text('5 added')
            expect(waiting).to_contain_text('3 studies · 3 chapters added')
            page.evaluate("Caissa.go('imports')")
            expect(page.locator('.sync-account')).to_contain_text('synced just now · 5 new games')
            expect(chip).to_contain_text('Synced just now')
            page.evaluate("Caissa.api('sync/options',{automatic:true},'PUT').then(AccountChip.refresh)")
            expect(chip).to_contain_text('Up to date')
            chip.click()
            menu = page.locator('.account-pop')
            expect(menu).to_contain_text('3 in Caissa')
            if shots:
                page.wait_for_timeout(300)
                page.screenshot(path=shots + '-chip.png', clip={'x': 700, 'y': 0, 'width': 600, 'height': 300})
            menu.get_by_role('button', name='Sync now', exact=True).click()
            expect(menu).to_be_hidden()
            page.wait_for_function("async()=>!(await Caissa.api('me/account')).syncing")

            # ---- linked, but nothing keeps the games coming: that is said, and mended from here
            page.evaluate("Caissa.api('sync').then(s=>Caissa.api('sync/'+s.accounts[0].id,null,'DELETE')).then(AccountChip.refresh)")
            expect(chip).to_contain_text('Games not syncing')
            chip.click()
            menu.get_by_role('button', name='Keep my games up to date', exact=True).click()
            expect(chip).to_contain_text('Up to date')
            for width in (820, 420):
                page.set_viewport_size({'width': width, 'height': 900})
                assert page.evaluate('document.documentElement.scrollWidth-innerWidth') <= 0, width
                expect(chip).to_be_visible()
                if shots:
                    page.screenshot(path=shots + '-chip%d.png' % width, clip={'x': 0, 'y': 0, 'width': width, 'height': 120})
            page.set_viewport_size({'width': 1300, 'height': 1000})

            # ---- connected, so nobody is asked again; and any player can be fetched
            gate.clear()
            page.get_by_label('Username', exact=True).fill('other')
            page.get_by_label('Import every game on the account').check()
            page.get_by_role('button', name='Import account games', exact=True).click()
            expect(corner).to_contain_text('300 of 1,200 games')
            assert page.locator('dialog').count() == 0
            gate.set()
            page.get_by_text('Added 0 games', exact=False).wait_for()
            # ---- one page, one figure, one button; and every strip that points at it goes quiet
            page.evaluate("Caissa.go('positions')")
            card = page.locator('.position-card')
            expect(card).to_contain_text('3 of 8 games can be found by position')     # studies look after themselves
            expect(page.get_by_label('Studies', exact=True)).to_be_checked()
            expect(page.get_by_label('Games', exact=True)).not_to_be_checked()
            if shots:
                page.wait_for_timeout(300)
                page.screenshot(path=shots + '-positions.png')
            page.evaluate("Caissa.go('database')")
            strip = page.locator('.position-strip')
            expect(strip).to_contain_text('5 games can’t be found by position yet')
            if shots:
                page.screenshot(path=shots + '-strip.png')
            strip.get_by_role('button', name='What is this?', exact=True).click()
            card.get_by_role('button', name='Make all my games searchable', exact=True).click()
            expect(card).to_contain_text('8 of 8 games')
            expect(card).to_contain_text('Everything is ready.')
            page.evaluate("Caissa.go('openingbook')")
            page.wait_for_selector('.opening-grid')
            page.wait_for_timeout(400)
            expect(strip).to_be_hidden()

            # ---- switched on, a pasted game is ready without another click
            page.evaluate("Caissa.go('positions')")
            page.get_by_label('Games', exact=True).check()
            page.wait_for_function("async()=>(await Caissa.api('positions')).automatic.games")
            page.evaluate("Caissa.api('games',{pgn:'[White \"P\"]\\n[Black \"Q\"]\\n\\n1. b3 e5 *',collection:'Pasted'})")
            expect(card).to_contain_text('9 of 9 games')
            expect(page.locator('.position-row')).to_have_count(6)
            for width in (820, 420):
                page.set_viewport_size({'width': width, 'height': 900})
                assert page.evaluate('document.documentElement.scrollWidth-innerWidth') <= 0, width
            # ---- two accounts: one corner, one menu, ratings beside each other, links back to the site
            game = ('[Event "R"]\n[Site "%s"]\n[Link "%s"]\n[White "Duo"]\n[Black "%s"]\n[Date "2026.12.0%d"]\n[TimeControl "600"]\n[WhiteElo "%d"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 1-0\n\n')
            server.api.library.add_games(game % ('https://lichess.org/abcdefgh', '', 'Ann', 1, 2150) + game % ('Chess.com', 'https://www.chess.com/game/live/77', 'Ben', 2, 2010), collection='Duo games')
            server.api.me.set_names(['Duo'])
            from unittest import mock
            from backend import importers
            with mock.patch.object(importers.lichess, '_request', return_value='{"url": "https://www.chess.com/member/Duo"}'), mock.patch.object(server.api.sync, 'sync'):
                server.api.handle('POST', '/api/sync', {}, {'service': 'chesscom', 'user': 'duo', 'check': True})
                server.api.handle('POST', '/api/sync', {}, {'service': 'lichess', 'user': 'duo_l'})
                page.evaluate('AccountChip.refresh()')
                page.evaluate("Caissa.go('progress')")
                row = page.locator('.standing tbody tr', has_text='Rapid')
                row.get_by_text('2,150').wait_for()
                assert row.locator('strong').all_inner_texts() == ['2,150', '2,010'], row.inner_text()
                page.locator('.account-chip').click()
                page.locator('.account-facts[data-service=chesscom]').wait_for()
                assert page.locator('.account-facts').count() >= 2
                assert page.get_by_role('link', name='Open my chess.com profile').get_attribute('href') == 'https://www.chess.com/member/Duo'
                if os.environ.get('SHOTS'):
                    page.screenshot(path=os.environ['SHOTS'] + '-accounts.png')
                page.keyboard.press('Escape')
            links = (('Link', 'https://www.chess.com/game/live/78', 'Open on chess.com'), ('Site', 'https://lichess.org/abcdefgi', 'Open on lichess'),
                     ('Site', 'https://lichess.org.evil.example/x', None), ('Link', 'javascript:alert(1)', None))
            for i, (tag, value, where) in enumerate(links):
                server.api.library.add_games('[Event "Link %d"]\n[%s "%s"]\n[White "L%d"]\n[Black "M"]\n[Result "*"]\n\n1. e4 *\n\n' % (i, tag, value, i), collection='Links')
                ident = server.api.library.connect().execute('SELECT id FROM games WHERE white=?', ('L%d' % i,)).fetchone()[0]
                page.evaluate('id=>Caissa.openGame(id)', ident)
                page.wait_for_function('w=>Caissa.state.parsed.headers.White===w&&document.querySelector(".analysis-board")', arg='L%d' % i)
                found = page.locator('.desk-body a', has_text='Open on ')
                assert found.evaluate_all('a=>a.map(x=>x.textContent)') == ([where] if where else []), (value, where)
            assert not errors, errors
            browser.close()
            print('imports browser: ok')
    finally:
        gate.set()
        httpd.shutdown()
        httpd.server_close()
        api.engine.stop()
        api.library.close()
