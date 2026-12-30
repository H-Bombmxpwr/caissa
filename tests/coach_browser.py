"""Repertoire gaps, the weekly summary, playing from a position, and backup with restore."""
import json
import os
import sys
import tempfile
import threading
import datetime
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from playwright.sync_api import Error, expect, sync_playwright
from browser_util import wait_until

START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'


def launch(pw):
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


with tempfile.TemporaryDirectory(prefix='caissa-coach-') as data:
    os.environ['DATA_DIR'] = data
    import server
    server.Handler.log_message = lambda *args: None
    api = server.api
    today = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday() + 7)
    api.library.add_games('\n\n'.join(
        '[Event "E"]\n[Site "https://lichess.org/a%d"]\n[White "Learner"]\n[Black "Rival %d"]\n[Date "%s"]\n[Result "%s"]\n[WhiteElo "%d"]\n'
        '[TimeControl "300+0"]\n[Opening "Scandinavian Defense"]\n\n1. e4 d5 2. exd5 Qxd5 3. Nc3 %s' % (
            i, i, (monday + datetime.timedelta(days=i)).strftime('%Y.%m.%d'), result, 1500 + 7 * i, result)
        for i, result in enumerate(['0-1', '0-1', '1-0'])), collection='Mine')
    api.library.save_repertoire('White lines', 'w', json.dumps({'lines': [
        {'moves': ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5'], 'fen': START}]}))
    api.library.setting('my_names', '["Learner"]')
    api.library.setting('appearance', json.dumps({'tour': 'skipped'}))
    db = api.library.connect()
    db.execute('INSERT INTO activity VALUES (?,?,?)', (monday.isoformat(), 'puzzles', 14))
    db.commit()
    now = int(datetime.datetime.combine(monday, datetime.time(12)).timestamp())
    puzzles = api.puzzles.connect()
    puzzles.executemany("INSERT INTO attempts (id, won, rating, themes, at) VALUES ('x',?,1500,'fork short',?)",
                        [(1, now), (0, now), (0, now)])
    puzzles.commit()
    puzzles.close()
    api.study.index(api.library.collection('Mine')['id'])
    # The engine answers at once, so what is being tested is the game and not the machine.
    asked = []

    def reply(fen, level):
        from backend.chess import Chess
        from backend.masters import uci_of
        asked.append((fen, level))
        board = Chess(fen)
        return {'bestmove': uci_of(board, board.san(board.legal()[0]))}
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:' + str(httpd.server_port)
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())

            def answer(route):
                body = json.loads(route.request.post_data)
                route.fulfill(json=reply(body['fen'], body['level']))
            page.route('**/api/engine/play', answer)
            page.goto(url)
            page.wait_for_selector('.home-grid')

            # ---- the week
            week = page.locator('.week-card')
            expect(week).to_contain_text('Last week')
            expect(week).to_contain_text('1–0–2')
            expect(week).to_contain_text('Costliest opening: Scandinavian Defense as White')
            expect(week).to_contain_text('Weakest puzzle theme: Fork')
            expect(week).to_contain_text('1 of 7')
            week.get_by_role('button', name='Later week').click()
            expect(week).to_contain_text('This week so far')
            expect(week.get_by_role('button', name='Later week')).to_be_disabled()
            week.get_by_role('button', name='Earlier week').click()
            week.get_by_role('button', name='Walk it', exact=True).click()
            page.wait_for_selector('.opening-grid')
            expect(page.locator('.tree-path')).to_contain_text('d5')

            # ---- from Home to the gap, to the board, and into the repertoire
            page.evaluate("Caissa.go('home')")
            page.get_by_role('button', name='See them', exact=True).click()
            gap = page.locator('.gap').first
            expect(gap).to_contain_text('Scandinavian Defense · as White')
            expect(gap).to_contain_text('You have met this 3 times and scored 33.3%')
            gap.get_by_role('button', name='Open on the board', exact=True).click()
            page.wait_for_selector('.analysis-board')
            wait_until(page, "()=>Caissa.state.node.san==='d5'")
            page.get_by_label('Move in SAN').fill('exd5')
            page.get_by_label('Move in SAN').press('Enter')
            wait_until(page, "()=>Caissa.state.node.san==='exd5'")
            page.get_by_role('button', name='Add to repertoire', exact=True).click()
            expect(page.locator('dialog select[aria-label=Repertoire] option:checked')).to_have_text('White lines')
            expect(page.get_by_label('New repertoire name')).to_be_hidden()
            page.get_by_role('button', name='Add lines', exact=True).click()
            page.wait_for_selector('dialog', state='detached')
            page.evaluate('Caissa.state.dirty=false')
            page.evaluate("Caissa.go('repertoire')")
            page.wait_for_selector('.gap')
            for width in (420, 1440):
                page.set_viewport_size({'width': width, 'height': 1000})
                sizes = page.evaluate("""()=>[...document.querySelectorAll('.gap')].map(g=>{
                    const box=g.querySelector('.scout-thumb-button').getBoundingClientRect(),
                        far=Math.max(...[...g.querySelectorAll('.scout-thumb *')].map(s=>s.getBoundingClientRect().right));
                    return [box.width-box.height,far-box.right];})""")
                assert sizes and all(abs(a) < 6 and -6 < b < 1 for a, b in sizes), (width, sizes)
            assert page.locator('.gap[data-gap$=":d5"]').count() == 0, 'the gap is closed'
            # The new line is short, and all three games went on past the end of it.
            expect(page.locator('.gap').first).to_contain_text('2. exd5 Qxd5')
            expect(page.locator('.gap').first).to_contain_text('Your line stops one move earlier.')
            first = page.locator('.gap').first.get_attribute('data-gap')
            page.locator('.gap').first.get_by_role('button', name='Not worth a line').click()
            page.wait_for_selector('.gap[data-gap="%s"]' % first, state='detached')
            page.get_by_role('button', name='Bring back 1 you set aside').click()
            page.wait_for_selector('.gap[data-gap="%s"]' % first)

            # ---- a game from a position, with Black to move and the reader playing White
            page.evaluate("()=>{Caissa.state.dirty=false;}")
            fen = '4k3/8/8/8/8/8/4P3/4K3 b - - 0 31'
            page.evaluate("Caissa.go('analysis')")
            page.locator('.fen-input').fill(fen)
            page.locator('.fen-input').press('Enter')
            wait_until(page, "()=>Caissa.state.node.fenAfter.startsWith('4k3')")
            page.get_by_role('button', name='Play from here', exact=True).click()
            assert page.get_by_label('Play as').input_value() == 'b', 'the side to move is offered first'
            page.get_by_label('Play as').select_option('w')
            page.get_by_label('Computer level').select_option('3')
            page.get_by_role('button', name='Start', exact=True).click()
            page.wait_for_function("document.querySelectorAll('.computer-moves span').length===1")
            assert asked[-1] == (fen, 3), asked
            assert page.locator('.computer-moves span').first.inner_text().startswith('31... ')
            page.get_by_label('Your move').fill('e4')
            page.get_by_role('button', name='Play move', exact=True).click()
            page.wait_for_function("document.querySelectorAll('.computer-moves span').length===3")
            assert page.locator('.computer-moves span').nth(1).inner_text() == '32. e4'
            page.get_by_role('button', name='Save to database', exact=True).click()
            wait_until(page, "async()=>(await Caissa.api('games?'+new URLSearchParams({collection:'Computer games'}))).total===1")
            saved = page.evaluate("async()=>{const g=(await Caissa.api('games?'+new URLSearchParams({collection:'Computer games'}))).games[0];return JSON.stringify(await Caissa.api('games/'+g.id));}")
            assert fen in saved and '31... ' in saved and '32. e4' in saved, saved
            page.get_by_role('button', name='Same position again', exact=True).click()
            page.wait_for_function("document.querySelectorAll('.computer-moves span').length===1")
            page.get_by_role('button', name='New game', exact=True).click()
            page.wait_for_function("document.querySelector('.computer-status')?.textContent.startsWith('Your move')")
            expect(page.get_by_role('button', name='Same position again', exact=True)).to_be_hidden()

            # ---- back up, save a copy, and put it back from the file
            page.evaluate("Caissa.go('settings')")
            page.get_by_role('button', name='Library & storage', exact=True).click()
            page.get_by_role('button', name='Make a backup', exact=True).click()
            page.get_by_text('Backup made.', exact=False).wait_for()
            with page.expect_download() as download:
                page.get_by_role('button', name='Save a copy', exact=True).click()
            copy = os.path.join(data, 'copied.zip')
            download.value.save_as(copy)
            assert open(copy, 'rb').read(2) == b'PK'
            page.get_by_label('Choose a backup file').set_input_files({'name': 'x.zip', 'mimeType': 'application/zip', 'buffer': b'nonsense'})
            page.get_by_text('That file is not a Caissa backup').wait_for()
            page.get_by_label('Choose a backup file').set_input_files(copy)
            page.get_by_text('Close Caissa and open it again to finish', exact=False).wait_for()
            assert api.backups.pending()['games'] == 4
            page.get_by_role('button', name='Cancel restore', exact=True).click()
            page.wait_for_function("!document.querySelector('.backup-card .explorer-index')")
            # Another site's page cannot set this type without asking first, so nothing else is let in.
            refused = page.request.post(url + '/api/backup/upload', data=b'PK', headers={'Content-Type': 'text/plain'})
            assert refused.status == 415, refused.status

            for view in ['home', 'repertoire', 'computer', 'settings']:
                for width in (1440, 820, 420):
                    page.set_viewport_size({'width': width, 'height': 900})
                    page.evaluate('v=>Caissa.go(v)', view)
                    page.wait_for_timeout(250)
                    assert page.evaluate('document.documentElement.scrollWidth-innerWidth') <= 0, (view, width)
            assert not errors, errors
            browser.close()
            print('coach browser: ok')
    finally:
        httpd.shutdown()
        httpd.server_close()
        api.engine.stop()
        api.library.close()
