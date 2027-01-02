"""A whole lesson: the student in Caissa, the coach in a plain browser on the hosted page."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT / 'deploy')]
from playwright.sync_api import Error, expect, sync_playwright
import serve

GAME = '[Event "Open"]\n[Site "Hall"]\n[White "Learner"]\n[Black "Rival"]\n[Date "2026.12.05"]\n[Result "1-0"]\n\n1. e4 e5 {a private note} 2. Nf3 (2. f4 exf4) 2... Nc6 3. Bb5 1-0\n\n'
LICHESS = '[Event "Rated rapid game"]\n[Site "https://lichess.org/abcdefgh"]\n[White "Coach"]\n[Black "Someone"]\n[WhiteElo "2300"]\n[Result "0-1"]\n\n1. d4 d5 2. c4 0-1\n'


def launch(pw):
    if os.environ.get('BROWSER') == 'webkit':
        return pw.webkit.launch()
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


def host(handler, folder):
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(handler, directory=str(folder)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d' % httpd.server_port


with tempfile.TemporaryDirectory(prefix='caissa-lesson-') as data:
    os.environ['DATA_DIR'] = data
    import server
    server.Handler.log_message = serve.Handler.log_message = lambda *args: None
    server.api.library.add_games(GAME, collection='Mine')
    app, app_url = host(server.Handler, ROOT)
    site, site_url = host(serve.Handler, ROOT / 'deploy')
    server.api.library.setting('appearance', json.dumps({'tour': 'skipped', 'lessonServer': site_url}))
    shots = os.environ.get('SHOTS')
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            errors = []
            # Two people on two computers: nothing is shared between the contexts.
            student, coach = (browser.new_context(viewport={'width': 1440, 'height': 900}).new_page() for _ in range(2))
            for page in (student, coach):
                page.set_default_timeout(8000)
                page.on('pageerror', lambda e: 'ResizeObserver' in str(e) or errors.append(str(e)))
                page.on('console', lambda m: 'Content Security' in m.text and errors.append(m.text))
                page.on('dialog', lambda d: d.accept())
            coach.route('https://lichess.org/**', lambda r: r.fulfill(status=200, content_type='application/x-chess-pgn', headers={'Access-Control-Allow-Origin': '*'}, body=LICHESS))

            def move(page, a, b):
                for key in (a, b):
                    page.locator('.lesson-board .cg-board square[data-key=%s]' % key).click(force=True)

            def moves(page):
                return ' '.join(page.locator('.lesson-moves > *').all_inner_texts())

            student.goto(app_url)
            student.wait_for_function('window.Caissa&&window.CoachRoom')
            student.evaluate("Caissa.go('lesson')")
            student.get_by_label('Your name').fill('Sam')
            student.get_by_role('button', name='I am the student').click()
            link = student.get_by_label('Invitation link').input_value()
            assert link.startswith(site_url + '/lesson#'), link
            student.get_by_text('Waiting for your coach to open the link').wait_for()

            coach.goto(link)
            coach.get_by_placeholder('Your name').fill('Coach Kim')
            coach.get_by_role('button', name='Join the lesson').click()
            student.get_by_text('Coach Kim is here').wait_for()
            coach.get_by_text('Sam is here').wait_for()

            # ---- moves go both ways, and a second answer becomes a variation
            move(coach, 'e2', 'e4')
            expect(student.locator('.lesson-moves')).to_contain_text('e4')
            move(student, 'e7', 'e5')
            expect(coach.locator('.lesson-moves')).to_contain_text('e5')
            coach.keyboard.press('ArrowLeft')
            expect(student.locator('.lesson-move.active')).to_have_text('1. e4')
            move(coach, 'c7', 'c5')
            expect(student.locator('.lesson-moves')).to_contain_text('c5')
            assert moves(student) == '1. e4 e5 ( 1… c5 )', moves(student)

            # ---- the coach draws, the student sees it
            box = coach.locator('.lesson-board .cg-board square[data-key=g1]').bounding_box()
            to = coach.locator('.lesson-board .cg-board square[data-key=f3]').bounding_box()
            coach.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            coach.mouse.down(button='right')
            coach.mouse.move(to['x'] + to['width'] / 2, to['y'] + to['height'] / 2, steps=4)
            coach.mouse.up(button='right')
            student.wait_for_function("document.querySelectorAll('.cg-shapes .shape-green').length>0")

            # ---- a game from the library: its moves, not its comments
            student.get_by_role('button', name='Share from my library').click()
            student.locator('dialog .lesson-game', has_text='Learner – Rival').click()
            expect(coach.locator('.lesson-moves')).to_contain_text('Bb5')
            assert moves(coach) == '1. e4 e5 2. Nf3 ( 2. f4 exf4 ) 2… Nc6 3. Bb5', moves(coach)
            assert 'private' not in coach.content()
            assert 'private' not in str([r.games for r in serve.LESSONS.rooms.values()])

            # ---- a question: the rest of the game is out of reach until it is answered
            coach.locator('.lesson-move', has_text='2. Nf3').click()
            coach.get_by_role('button', name='Ask a question here').click()
            coach.get_by_label('Your question').fill('How does Black defend e5?')
            coach.get_by_role('button', name='Ask', exact=True).click()
            student.get_by_text('How does Black defend e5?').wait_for()
            expect(student.locator('.lesson-moves')).not_to_contain_text('Nc6')
            assert 'Nc6' in moves(coach)
            if shots:
                student.screenshot(path=shots + '-lesson-student.png')
                coach.screenshot(path=shots + '-lesson-coach.png')
            expect(coach.get_by_role('button', name='One move back')).to_be_disabled()
            move(student, 'd7', 'd6')
            expect(coach.locator('.lesson-moves')).to_contain_text('d6')
            coach.get_by_role('button', name='Show the moves again').click()
            expect(student.locator('.lesson-moves')).to_contain_text('Nc6')

            # ---- control, messages, and a game from lichess
            coach.get_by_role('button', name='Only me').click()
            student.get_by_text('Your coach has the board.').wait_for()
            student.get_by_label('Message', exact=True).fill('<b>why?</b>')
            student.get_by_role('button', name='Send').click()
            expect(coach.locator('.lesson-chat')).to_contain_text('Sam: <b>why?</b>')
            coach.get_by_label('Find on lichess').fill('https://lichess.org/abcdefgh/black')
            coach.get_by_role('button', name='Open from lichess').click()
            expect(student.locator('.lesson-game.active')).to_contain_text('Coach (2300) – Someone')
            expect(student.locator('.lesson-moves')).to_contain_text('c4')

            # ---- a reload or a visit elsewhere comes back to the same lesson
            coach.reload()
            coach.get_by_role('button', name='Join the lesson').click()
            expect(coach.locator('.lesson-moves')).to_contain_text('c4')
            student.evaluate("Caissa.go('home')")
            student.evaluate("Caissa.go('lesson')")
            expect(student.locator('.lesson-moves')).to_contain_text('c4')
            coach.set_viewport_size({'width': 390, 'height': 800})
            coach.wait_for_timeout(200)
            assert coach.evaluate('document.documentElement.scrollWidth-innerWidth') <= 1
            if shots:
                coach.screenshot(path=shots + '-lesson-phone.png')
            student.get_by_role('button', name='End the lesson').click()
            coach.get_by_text('The lesson is over').wait_for()
            student.get_by_role('button', name='I am the student').wait_for()

            # ---- a service that is not there says so
            student.evaluate("()=>{Caissa.state.prefs.lessonServer='http://127.0.0.1:9';}")
            student.get_by_role('button', name='I am the coach').click()
            student.get_by_text('The lesson service could not be reached.').wait_for()
            assert not errors, errors
            browser.close()
            print('lesson browser: ok')
    finally:
        for httpd in (app, site):
            httpd.shutdown()
            httpd.server_close()
        server.api.engine.stop()
        server.api.library.close()
