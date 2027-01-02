"""First launch, the short tour, help on every page, the plan, a session, concepts and the guided database."""
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from playwright.sync_api import Error, sync_playwright

MOVES = '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d3 d6 6. O-O O-O 7. Re1 a6 8. Bb3 Ba7 9. h3 h6 10. Nbd2 Re8 '
CHAPTER = '[Event "Ideas: %s"]\n[ChapterName "%s"]\n[Result "*"]\n%s\n%s *\n\n'


def launch(pw):
    if os.environ.get('BROWSER') == 'webkit':
        return pw.webkit.launch()
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


def evaluated(text, scores):
    """The same moves, each followed by an evaluation, as lichess writes them."""
    sans = [t for t in text.split() if not t.endswith('.')]
    out = []
    for i, san in enumerate(sans):
        out.append(('%d. ' % (i // 2 + 1) if i % 2 == 0 else '%d... ' % (i // 2 + 1)) + san + ' { [%%eval %.2f] }' % scores[i])
    return ' '.join(out)


with tempfile.TemporaryDirectory(prefix='caissa-plan-') as data, tempfile.TemporaryDirectory(prefix='caissa-downloads-') as downloads:
    os.environ['DATA_DIR'] = data
    import server
    server.Handler.log_message = lambda *args: None
    from backend import basefetch
    basefetch.SMALLEST = 100                                # a real one is hundreds of megabytes
    api = server.api
    api.base_fetch.downloads = downloads
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    shots = os.environ.get('SHOTS')
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: 'ResizeObserver' in str(e) or errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())
            page.goto('http://127.0.0.1:%d' % httpd.server_port)
            go = lambda view: page.evaluate('v=>Caissa.go(v)', view)
            click = lambda name: page.get_by_role('button', name=name, exact=True).first.click()
            heading = lambda text: page.locator('.page-title h1', has_text=text).wait_for()

            def shot(name):
                if shots:
                    page.wait_for_timeout(350)
                    page.screenshot(path='%s-%s.png' % (shots, name))
            square = lambda n: page.evaluate('''n=>{const el=document.querySelector('.board-holder cg-board,.board-holder .cg-board'),b=el.getBoundingClientRect();
              const black=!!document.querySelector('.board-holder .orientation-black'),s=b.width/8,f=n.charCodeAt(0)-97,r=8-Number(n[1]);
              return [b.x+((black?7-f:f)+.5)*s,b.y+((black?7-r:r)+.5)*s];}''', n)

            def move(a, b):
                page.mouse.click(*square(a))
                page.mouse.click(*square(b))

            # ---- the first screen has one main button, and it leads to setting up
            page.wait_for_selector('.doors')
            assert page.locator('.door').count() == 3
            assert page.locator('.desk-body .btn.primary').all_inner_texts() == ['Get started'], \
                page.locator('.desk-body .btn.primary').all_inner_texts()
            shot('first')
            click('Get started')
            heading('Set up Caissa')
            assert page.locator('.setup-row').count() == 5
            assert page.locator('.setup-row[data-step=puzzles]').get_attribute('data-done') == 'no'

            # ---- the guided database: nothing there, then a download that is finished
            page.locator('.setup-row[data-step=base]').get_by_role('button', name='Show me how').click()
            page.get_by_text('Waiting for the download…').wait_for()
            link = page.get_by_role('link', name='Open the download page')
            assert link.get_attribute('href').startswith('https://lumbrasgigabase.com/')
            games = ''.join('[Event "Elite %d"]\n[White "Carlsen, M"]\n[Black "Player %d"]\n[Date "2025.01.%02d"]\n[Result "1-0"]\n\n%s1-0\n\n'
                            % (i, i, i, MOVES) for i in range(1, 6))
            packed = io.BytesIO()
            with zipfile.ZipFile(packed, 'w') as archive:
                archive.writestr('LumbrasGigaBase_OTB_Elite_2400.pgn', games)
            target = Path(downloads) / 'LumbrasGigaBase_OTB_Elite_2400.zip'
            target.write_bytes(packed.getvalue())
            old = time.time() - 3600
            os.utime(target, (old, old))
            shot('setup')
            click('Add this one')
            page.locator('.setup-row[data-step=base][data-done=yes]').wait_for(timeout=20000)
            assert '5 games' in page.locator('.setup-row[data-step=base]').inner_text()
            assert target.exists(), 'the download itself is left alone'

            # ---- somebody with games, puzzles and a study
            api.puzzles.load(io.StringIO(
                'PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n' + ''.join(
                    'm%d,6k1/5ppp/8/8/8/8/r4PPP/1R4K1 b - - 0 1,a2a3 b1b8,%d,80,95,900,mate mateIn2,https://lichess.org/x,\n' % (i, 700 + i * 60)
                    for i in range(8))), 8)
            scores = [.2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, 3.5, .3, .3, .2, .2]
            api.library.add_games(''.join(
                '[Event "Rapid"]\n[Site "https://lichess.org/abcdefg%d"]\n[White "Learner"]\n[Black "Friend %d"]\n[Date "2026.12.%02d"]\n[Result "0-1"]\n'
                '[TimeControl "900+10"]\n\n%s 0-1\n\n' % (i, i, i + 1, evaluated(MOVES, scores)) for i in range(4)), collection='My games')
            api.me.set_names(['Learner']) if hasattr(api.me, 'set_names') else page.evaluate("()=>Caissa.api('me/names',{names:['Learner']},'PUT')")
            study = api.library.add_games(
                CHAPTER % ('Mate', 'Back rank', '[FEN "6k1/5ppp/8/8/8/8/5PPP/1R4K1 w - - 0 1"]\n[SetUp "1"]\n', '1. Rb8#')
                + CHAPTER % ('Reply', 'The reply', '', '1. e4 e5 2. Nf3'), collection='Ideas')
            ident = next(c['id'] for c in api.library.collections() if c['name'] == 'Ideas')
            ids = [r[0] for r in api.library.connect().execute('SELECT id FROM games WHERE collection_id=? ORDER BY id', (ident,))]
            os.makedirs(os.path.join(data, 'packs'), exist_ok=True)
            pack = {'title': 'A friend’s ideas', 'by': 'A friend', 'concepts': [
                {'title': 'The back rank', 'idea': 'A king with no way out.', 'items': [
                    {'game': ids[0], 'ply': 0, 'title': 'Finish it', 'answers': ['b1b8'], 'note': 'Nothing can come between.'},
                    {'game': ids[1], 'ply': 2, 'title': 'The natural move', 'answers': ['g1f3'], 'note': 'It attacks the pawn.'}]},
                {'title': 'Read', 'idea': 'Guess the next one.', 'items': [{'game': ids[1], 'ply': 0, 'title': 'A short game', 'task': 'read'}]}]}
            Path(data, 'packs', 'friend.json').write_text(json.dumps(pack), encoding='utf-8')

            # ---- Today: the short tour is five stops and is offered once
            click('Go to Today')
            page.wait_for_selector('.doors')
            click('Start the tour')
            seen = []
            for _ in range(8):
                if not page.locator('.tour-card').count():
                    break
                seen.append(page.locator('.tour-card h2').inner_text())
                spot = page.locator('.tour-spot').bounding_box()
                assert spot['width'] > 20 and spot['height'] > 10, seen
                page.locator('.tour-card .primary').click()
                page.wait_for_function('t=>document.querySelector(".tour-card h2")?.textContent!==t', arg=seen[-1])
            assert seen == page.evaluate('Guide.INTRO.map(s=>s[1])') and len(seen) == 5, seen
            assert not page.locator('.welcome').count()
            shot('today')

            # ---- each page offers its own tour once, and ? explains the page beside the work
            go('tactics')
            page.locator('.page-offer', has_text='New to Puzzles?').wait_for()
            page.locator('.page-offer').get_by_role('button', name='No thanks').click()
            go('repertoire')
            go('tactics')
            heading('Puzzles')
            assert not page.locator('.page-offer').count()
            page.get_by_role('button', name='Help for this page').click()
            assert page.locator('.help-panel h2').inner_text() == 'Puzzles'
            box, work = page.locator('.help-panel').bounding_box(), page.locator('.desk-body').bounding_box()
            assert work['x'] + work['width'] <= box['x'] + 1, 'help must not cover the page'
            shot('help')
            go('database')
            page.wait_for_function('()=>document.querySelector(".help-panel h2").textContent==="All games"')
            page.locator('.help-panel').get_by_role('button', name='Close help').click()
            assert not page.locator('.help-panel').count()

            # ---- the plan reads the evaluated games, and finds the let-off on move 8
            go('plan')
            page.locator('.points-row').first.wait_for()
            assert page.locator('.points-row.first span').first.inner_text() == 'Punishing mistakes'
            click('No thanks')
            page.locator('.otb-add input[type=number]').fill('1900')
            click('Add rating')
            page.locator('.ladder li[data-state=next]', has_text='Expert').get_by_text('100 to go').wait_for()
            click('Add a tournament game')
            page.locator('dialog textarea').fill('1. e4 e5 2. Nf6')
            page.get_by_role('button', name='Add game', exact=True).click()
            page.locator('dialog .error-message', has_text='Move').wait_for()
            page.locator('dialog textarea').fill('1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0')
            page.get_by_role('button', name='Add game', exact=True).click()
            page.wait_for_function('()=>!document.querySelector("dialog[open]")')
            assert api.library.connect().execute("SELECT white, result FROM games WHERE site='Over the board'").fetchone()['white'] == 'Learner'
            shot('plan')

            # ---- a week of their own: planned, moved, and waiting on Today
            click('Plan my week')
            click('Start from a typical week')
            assert page.locator('.schedule-row').count() == 5
            weekday = page.evaluate('(new Date().getDay()+6)%7')
            for i in range(5):
                page.locator('.schedule-row').nth(0).get_by_role('button', name='Remove').click()
            click('Add a session')
            page.get_by_label('Day', exact=True).select_option(str(weekday))
            page.get_by_label('What to work on').select_option('calculation')
            page.get_by_label('How long', exact=True).select_option('30')
            click('Save my week')
            page.locator('.week-day.now .week-slot', has_text='Calculation').wait_for()
            shot('week')
            go('home')
            page.locator('.slot-row[data-state=today]', has_text='Calculation · 30 min').wait_for()
            shot('today')
            page.locator('.slot-row').get_by_role('button', name='Start').click()
            page.locator('.session-bar', has_text='Calculation · 1 of').wait_for()
            page.locator('.session-bar').get_by_role('button', name='Stop').click()
            assert api.plan.week_plan()['days'][weekday]['sessions'][0]['state'] == 'today', 'stopping at once is not doing it'
            go('plan')
            page.locator('.slot-row').get_by_role('button', name='Move').click()
            page.get_by_label('New day').select_option(index=3)
            click('Move it')
            page.locator('.slot-row').wait_for(state='detached')

            # ---- what they know already stays out of the way
            page.get_by_label('Leave out', exact=True).select_option('2000')
            page.locator('.known-card summary', has_text='4 of 22 left out').click()
            page.get_by_label('Lucena: build a bridge').uncheck()
            page.locator('.known-card summary', has_text='3 of 22 left out').wait_for()
            shot('known')
            go('endgames')
            page.locator('.endgame-item.active').wait_for()
            assert page.locator('.known-list .endgame-item').count() == 3
            title = page.locator('.endgame-title h2').inner_text()
            click('I know this')
            page.wait_for_function('t=>document.querySelector(".endgame-title h2").textContent!==t', arg=title)
            assert page.locator('.known-list .endgame-item').count() == 4
            go('plan')
            page.locator('.points-row').first.wait_for()

            # ---- a session walks from one exercise to the next, and ends
            page.select_option('.plan-start select', '30')
            click('Start training')
            bar = page.locator('.session-bar')
            bar.get_by_text('1 of 3').wait_for()
            heading('Puzzles')
            assert page.evaluate('Caissa.state.prefs.puzzles') in (None, {}), 'a session leaves your own choices alone'
            page.wait_for_timeout(900)
            shot('session')
            bar.get_by_role('button', name='Next').click()
            bar.get_by_text('2 of 3').wait_for()
            page.locator('.endgame-item.active', has_text='Finish it').wait_for()
            held = page.locator('.desk-body .board-holder').bounding_box()
            assert held['y'] + held['height'] <= 900, 'the whole board fits under the session bar'
            move('b1', 'b8')
            page.locator('.puzzle-message[data-tone=good]', has_text='Rb8# is the move').wait_for()
            bar.get_by_text('1 of 2').wait_for(timeout=8000)
            shot('concept')
            bar.get_by_role('button', name='Stop').click()
            bar.wait_for(state='hidden')

            # ---- a worse move is refused, an equal one is not called wrong, and giving up shows the idea
            page.locator('.puzzle-side').get_by_role('button', name='Next').click()
            page.locator('.endgame-item.active', has_text='The natural move').wait_for()
            score = {'w': 20, 'b': 20}

            def analyze(fen, **_):
                # As the side to move sees it: bad for White after the queen comes out, level otherwise.
                worse = fen.startswith('rnbqkbnr/pppp1ppp/8/4p2Q')
                return {'bestmove': 'e7e6', 'lines': [{'cp': 250 if worse else -20, 'mate': None, 'pv': [], 'depth': 12}]}
            with mock.patch.object(api.engine, 'analyze', side_effect=analyze):
                page.wait_for_timeout(700)
                move('d1', 'h5')
                page.locator('.puzzle-message[data-tone=bad]', has_text='Qh5 is not it').wait_for()
                page.wait_for_timeout(1100)
                move('b1', 'c3')
                page.locator('.puzzle-message[data-tone=ask]', has_text='Nc3 is playable too').wait_for()
                page.wait_for_timeout(1100)
                click('Show the answer')
                page.locator('.puzzle-message[data-tone=shown]', has_text='Nf3').wait_for()
            click('All concepts')
            page.locator('.concept-card', has_text='1 of 2 done').wait_for()

            # ---- a set can be made from any study, and removed without touching it
            page.locator('.concept-card', has_text='Read').get_by_role('button', name='Start').click()
            click('I have studied it')
            click('All concepts')
            click('Remove set')
            page.get_by_text('No concepts yet').wait_for()
            assert api.library.connect().execute('SELECT COUNT(*) FROM games WHERE collection_id=?', (ident,)).fetchone()[0] == 2

            # ---- nothing runs off the side of a phone
            page.set_viewport_size({'width': 390, 'height': 800})
            for view in ('home', 'setup', 'plan', 'concepts', 'lesson', 'endgames', 'progress'):
                go(view)
                page.wait_for_timeout(250)
                wide = page.evaluate('document.documentElement.scrollWidth-innerWidth')
                assert wide <= 1, (view, wide, page.evaluate('[...document.querySelectorAll("body *")].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,8).map(e=>e.tagName+"."+e.className+" "+Math.round(e.getBoundingClientRect().right))'))
                shot('narrow-' + view)
            assert not errors, errors
            browser.close()
    finally:
        httpd.shutdown()
print('Setup, tour, help, plan, session, concepts and database browser checks passed')
