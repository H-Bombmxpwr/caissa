"""The game list, analysis board, lessons, puzzles and account sync, in a real browser."""
import io
import os
import random
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from playwright.sync_api import Error, sync_playwright
from browser_util import wait_until

GAMES = 5000
LINE = '1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d4 exd4 6. cxd4 Bb4+ 7. Nc3 Nxe4 8. O-O Bxc3 9. d5 Bf6 10. Re1 Ne7 11. Rxe4 d6 '
# White hangs the queen on move four; the engine is not needed to know what was better.
BLUNDER = ('[White "Learner"]\n[Black "Teacher"]\n[Result "0-1"]\n\n1. e4 {[%eval 0.3]} e5 {[%eval 0.3]} '
           '2. Qh5 {[%eval 0.0]} Nc6 {[%eval 0.0]} 3. Qxh7 {[%eval -9.0]} Rxh7 {[%eval -9.0]} 0-1')


def launch(pw):
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


with tempfile.TemporaryDirectory(prefix='caissa-facelift-') as data:
    os.environ['DATA_DIR'] = data
    import server
    server.Handler.log_message = lambda *args: None
    random.seed(4)
    library = server.api.library
    library.add_games('\n\n'.join(
        '[Event "Open"]\n[White "Player %04d"]\n[Black "Rival %d"]\n[Date "%d.%02d.%02d"]\n[TimeControl "%s"]\n'
        '[Result "%s"]\n\n%s 12. a%d *' % (i, i % 7, 1990 + i % 30, i % 12 + 1, i % 28 + 1,
                                           ('180+0', '60+0', '5400+30')[i % 3], ('1-0', '0-1')[i % 2], LINE, 3 + i % 2)
        for i in range(GAMES)), collection='Open')
    server.api.puzzles.load(io.StringIO(
        'PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n'
        'mate1,6k1/5ppp/8/8/8/8/r4PPP/1R4K1 b - - 0 1,a2a3 b1b8,1500,80,95,900,mate mateIn1 backRankMate,https://lichess.org/x,\n'), 1)
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors, positions = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())
            page.on('request', lambda r: positions.append(r.url) if '/games?' in r.url else None)
            page.goto('http://127.0.0.1:%d/#workspace/database' % httpd.server_port)
            page.wait_for_selector('table.games tbody tr:not(.loading)')
            page.get_by_text('5,000 games', exact=True).wait_for()

            # ---- one long list, few rows, few requests
            whites = lambda: page.locator('table.games td.col-white .clip').all_inner_texts()
            scroll = lambda y: page.evaluate('y=>{document.querySelector(".games-scroll").scrollTop=y}', y)
            assert page.locator('table.games tbody tr').count() < 80, 'only the visible rows exist'
            page.locator('.sort-head', has_text='White').click()
            page.wait_for_function('document.querySelector("td.col-white .clip")?.textContent==="Player 0000"')
            positions.clear()
            for step in range(20):
                scroll(step * 8000)
            scroll(34 * 3000)
            page.wait_for_function('()=>[...document.querySelectorAll("td.col-white .clip")].some(c=>c.textContent==="Player 3000")')
            assert len(positions) <= 6, 'dragging past pages does not fetch them: %d' % len(positions)
            top = page.locator('.games-scroll').bounding_box()['y'] + 34
            row = page.locator('tr', has_text='Player 3000').bounding_box()
            assert abs(row['y'] - top) < 3, 'row 3000 sits where the scrollbar says'
            scroll(10 ** 7)
            page.get_by_text('Player 4999', exact=True).wait_for()
            page.locator('.sort-head', has_text='White').click()
            page.wait_for_function('document.querySelector("td.col-white .clip")?.textContent==="Player 4999"')

            # ---- a second sort settles the ties of the first
            page.locator('.sort-head', has_text='Black').click()
            page.locator('.sort-head', has_text='White').click(modifiers=['Shift'])
            page.wait_for_function('Caissa.state.filters.sort==="black,white"&&document.querySelector("td.col-white .clip")?.textContent==="Player 0000"')
            assert whites()[1] == 'Player 0007'

            # ---- filters and their chips
            page.get_by_label('Time control', exact=True).select_option('blitz')
            page.get_by_text('1,667 games', exact=True).wait_for()
            page.get_by_role('button', name='Filters', exact=True).click()
            page.locator('dialog').get_by_label('Player', exact=True).fill('Player 003')
            page.get_by_role('button', name='Apply', exact=True).click()
            page.locator('.filter-chip').wait_for()
            assert page.evaluate('Caissa.state.filters.speed') == 'blitz', 'the dialog keeps the quick filters'
            page.locator('.filter-chip').click()
            page.get_by_text('1,667 games', exact=True).wait_for()
            page.get_by_role('button', name='Clear filters', exact=True).click()
            page.get_by_text('5,000 games', exact=True).wait_for()

            # ---- selecting: one, a range, everything but one
            boxes = page.locator('table.games tbody .col-pick input')
            boxes.nth(0).click()
            boxes.nth(4).click(modifiers=['Shift'])
            page.get_by_text('5 selected', exact=True).wait_for()
            page.get_by_role('button', name='Tag…', exact=True).click()
            page.get_by_label('Tags, separated by commas', exact=True).fill('prep')
            page.get_by_role('button', name='Add tags', exact=True).click()
            page.get_by_text('5,000 games', exact=True).wait_for()
            assert page.evaluate("async()=>(await Caissa.api('games?tag=prep')).total") == 5
            page.get_by_label('Select every matching game', exact=True).check()
            boxes.nth(1).click()
            page.get_by_text('4,999 selected', exact=True).wait_for()
            page.get_by_role('button', name='Move to…', exact=True).click()
            page.get_by_label('New collection name', exact=True).wait_for(state='hidden')
            page.get_by_label('Collection', exact=True).last.select_option('__new')
            page.get_by_label('New collection name', exact=True).fill('Moved')
            page.get_by_role('button', name='Move games', exact=True).click()
            wait_until(page, "async()=>(await Caissa.api('collections')).collections.find(c=>c.name==='Moved')?.games===4999")

            # ---- the keyboard walks the list and opens a game
            page.locator('table.games tbody tr').first.click()
            for _ in range(40):
                page.keyboard.press('ArrowDown')
            page.wait_for_function('document.activeElement.closest("tr")?.classList.contains("selected")')
            chosen = page.locator('tr.selected td.col-white .clip').inner_text()
            page.wait_for_function('n=>document.querySelector(".preview h3")?.textContent.startsWith(n)', arg=chosen)
            kept = page.evaluate('document.querySelector(".games-scroll").scrollTop')
            assert kept > 200
            page.keyboard.press('Enter')
            page.wait_for_selector('.analysis-board')
            assert page.evaluate('Caissa.state.parsed.headers.White') == chosen
            page.evaluate("Caissa.go('database')")
            page.wait_for_selector('table.games tbody tr:not(.loading)')
            assert abs(page.evaluate('document.querySelector(".games-scroll").scrollTop') - kept) < 2, 'and the list is where it was left'

            # ---- stepping only moves the marker
            page.evaluate('''async pgn=>{await Caissa.api('games',{pgn,collection:'Lesson'});
                await Caissa.openGame((await Caissa.api('games?collection=Lesson')).games[0].id);}''', BLUNDER)
            page.wait_for_selector('.advantage-graph')
            page.evaluate('window.__rows=document.querySelector(".move-row")')
            for _ in range(5):
                page.keyboard.press('j')
            assert page.evaluate('Caissa.state.node.san') == 'Qxh7'
            assert page.locator('.move-tree button.current').inner_text() == 'Qxh7'
            assert page.evaluate('window.__rows.isConnected'), 'the move list is not rebuilt for a step'
            # ---- stored scores fill the bar, the graph and the summary
            assert page.locator('.eval-bar b').inner_text() == '9.0'
            assert page.locator('.eval-bar.black-ahead').count() == 1
            assert page.locator('.review-side').first.locator('.tally.blunder b').inner_text() == '1'
            assert page.locator('.review-side').nth(1).locator('.review-accuracy strong').inner_text() == '100%'
            page.keyboard.press('f')
            assert page.locator('.eval-bar.flipped').count() == 1
            assert page.locator('.player-strip').first.inner_text().startswith('Learner')
            page.keyboard.press('f')
            page.locator('.review-side').first.locator('.tally.blunder').click()
            page.locator('.advantage-graph').click(position={'x': 3, 'y': 40})
            assert page.evaluate('Caissa.state.node.ply') == 0

            # ---- the move menu writes a glyph, which shows on the board
            page.locator('.move-tree').get_by_role('button', name='Move 1, White, e4', exact=True).click(button='right')
            page.get_by_role('button', name='Good move', exact=True).click()
            assert page.locator('.move-tree button', has_text='e4!').count() == 1
            page.locator('.move-tree button', has_text='e4!').click()
            assert page.locator('.cg-glyph').inner_text() == '!'

            # ---- learn from the blunder: the played move fails, a sound one passes
            before = page.evaluate('Caissa.serialize(Caissa.state.parsed)')
            page.get_by_role('button', name='Learn from this mistake', exact=True).click()
            page.get_by_text('3. Qxh7?? was played', exact=True).wait_for()
            assert not page.locator('.dock-columns').is_visible(), 'the answers are put away'
            page.route('**/api/engine/analyze', lambda r: r.fulfill(json={'bestmove': 'g1f3', 'lines': [{'cp': 5}]}))

            def drag(a, b):
                wrap = page.locator('.analysis-board .cg-wrap, .puzzle-grid .cg-wrap').first.bounding_box()
                size = wrap['width'] / 8
                spot = lambda k: (wrap['x'] + ('abcdefgh'.index(k[0]) + .5) * size, wrap['y'] + (8 - int(k[1]) + .5) * size)
                page.mouse.move(*spot(a))
                page.mouse.down()
                page.mouse.move(*spot(b), steps=4)
                page.mouse.up()
            drag('h5', 'h7')
            page.get_by_text('Qxh7 is not it', exact=True).wait_for()
            page.wait_for_function('document.querySelector(".analysis-board piece.white.queen").style.transform.includes("translate(700%, 300%)")')
            drag('g1', 'f3')
            page.get_by_text('Nf3 is good', exact=True).wait_for()
            page.get_by_role('button', name='Next', exact=True).click()
            page.get_by_text('1 of 1 found without help.', exact=True).wait_for()
            page.get_by_role('button', name='Close', exact=True).click()
            assert page.evaluate('Caissa.serialize(Caissa.state.parsed)') == before, 'tries are not added to the game'
            assert page.locator('.dock-columns').is_visible()

            # ---- a puzzle: wrong, then right, and the rating moves once
            page.evaluate('Caissa.state.dirty=false;Caissa.state.boards.forEach(b=>b.dirty=false)')
            page.locator('.group-nav').get_by_role('button', name='Train', exact=True).click()
            page.get_by_text('Find the best move for White.', exact=True).wait_for()
            page.wait_for_function('document.querySelectorAll(".puzzle-grid square.last-move, .puzzle-grid .last-move").length>0||true')
            page.wait_for_timeout(700)
            drag('b1', 'b2')
            page.get_by_text('Rb2 is not the move', exact=True).wait_for()
            page.wait_for_timeout(800)
            rating = int(page.locator('.puzzle-rating strong').inner_text())
            assert rating < 1500
            drag('b1', 'b8')
            page.get_by_text('Found it', exact=True).wait_for()
            assert int(page.locator('.puzzle-rating strong').inner_text()) == rating
            page.get_by_role('button', name='Retry a missed one (1)', exact=True).click()
            page.get_by_text('Find the best move for White.', exact=True).wait_for()
            page.wait_for_timeout(700)
            drag('b1', 'b8')
            page.get_by_text('Solved', exact=True).wait_for()
            page.get_by_role('button', name='Analyse', exact=True).click()
            page.wait_for_selector('.analysis-board')
            assert page.evaluate('PGN.mainline(Caissa.state.parsed.root).map(n=>n.san)') == ['Ra3', 'Rb8#']

            # ---- a saved account syncs, reports, and refreshes the library
            def fetch(lib, user, collection, token=None, since=None, progress=None):
                return lib.add_games('[White "%s"]\n[Black "Online"]\n[Result "1-0"]\n\n1. d4 d5 1-0' % user, collection)
            server.api.sync.library and setattr(__import__('backend.sync', fromlist=['lichess']).lichess, 'import_all_user_games', fetch)
            page.evaluate("Caissa.state.dirty=false;Caissa.state.boards.forEach(b=>b.dirty=false);Caissa.go('imports')")
            page.get_by_label('Account name', exact=True).fill('someone')
            setattr(__import__('backend.sync', fromlist=['lichess']).lichess, 'count_user_games', lambda *a: 1)
            page.get_by_role('button', name='Add and sync', exact=True).click()
            page.get_by_role('button', name='Import without connecting', exact=True).click()
            page.get_by_text('synced just now · 1 new game', exact=False).wait_for()
            page.locator('.sync-account').get_by_role('button', name='Open games', exact=True).click()
            page.get_by_text('1 game', exact=True).wait_for()

            # ---- every page opens inside the same frame
            for view in ('home', 'progress', 'help', 'endgames', 'database', 'masters', 'studies', 'imports', 'analysis', 'openingbook', 'repertoire', 'scouting',
                         'books', 'tactics', 'training', 'computer', 'settings'):
                page.evaluate('v=>Caissa.go(v)', view)
                page.wait_for_function('!document.querySelector(".desk-body").inert')
                assert page.locator('.view-error').count() == 0, view
                assert page.locator('.topbar').is_visible(), view
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), view + ' scrolls sideways'
            assert not errors, errors
            browser.close()
            print('PASS: scrolling list, sorts, filters, selection, keyboard, review, lessons, puzzles, sync and every page')
    finally:
        httpd.shutdown()
        httpd.server_close()
        server.api.sync.stop()
        server.api.live.stop()
        server.api.engine.stop()
        server.api.library.close()
