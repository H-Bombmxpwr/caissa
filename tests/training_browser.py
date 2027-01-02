"""Home, the tour, quick search, master games, own openings, books, rush, endgames and study sync."""
import base64
import io
import json
import os
import sys
import tempfile
import threading
import zipfile
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from playwright.sync_api import Error, sync_playwright

NAJDORF = '1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 '


def launch(pw):
    try:
        return pw.chromium.launch(channel='msedge', headless=True)
    except Error:
        return pw.chromium.launch(headless=True)


def game(white, black, moves, result='1-0', date='2024.02.03', extra=''):
    return '[Event "E"]\n[White "%s"]\n[Black "%s"]\n[Date "%s"]\n[Result "%s"]\n%s\n%s%s\n\n' % (
        white, black, date, result, extra, moves, result)


# A tablebase for one ending, king and rook against king. It calls Rh7 a mistake.
def tablebase(url, *_args, **_kw):
    from urllib.parse import parse_qs, urlparse
    from backend.chess import Chess
    fen = parse_qs(urlparse(url).query)['fen'][0]
    board = Chess(fen)
    white = board.turn == 'w'
    moves = []
    for move in board.legal():
        name = board.san(move)
        moves.append({'san': name, 'uci': masters.uci_of(board, name), 'category':
                      ('draw' if name == 'Rh7' else 'loss') if white else 'win'})
    moves.sort(key=lambda m: '#' not in m['san'])
    return json.dumps({'category': 'win' if white else 'draw' if fen.startswith('k7/7R/') else 'loss', 'moves': moves})


with tempfile.TemporaryDirectory(prefix='caissa-training-') as data:
    os.environ['DATA_DIR'] = data
    import server
    from backend import lichess, masters
    server.Handler.log_message = lambda *args: None
    api = server.api
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w') as z:
        z.writestr('Tal.pgn', ''.join(game('Tal,M', 'Rival,%s' % c, NAJDORF + '6. Bg5 e6 7. f4 Be7 ', date='19%d.01.01' % (60 + i))
                                     for i, c in enumerate('ABCDE')))
    api.masters.get = lambda url, *a, **k: (b'<a href="players/Tal.zip">Tal.pgn</a></td><td>Mikhail Tal, 5 games</td>'
                                            if url.endswith('.html') else packed.getvalue())
    api.library.add_games(''.join(game('Learner', 'Friend %d' % i, NAJDORF + '6. h3 e5 ', ('1-0', '0-1')[i % 2],
                                       '2024.%02d.03' % (i + 1), '[WhiteElo "%d"]\n[TimeControl "300+0"]\n' % (1500 + i * 9))
                                  for i in range(6)), collection='My club games')
    api.puzzles.load(io.StringIO(
        'PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n' + ''.join(
            'm%d,6k1/5ppp/8/8/8/8/r4PPP/1R4K1 b - - 0 1,a2a3 b1b8,%d,80,95,900,mate mateIn1,https://lichess.org/x,\n' % (i, 700 + i * 60)
            for i in range(8))), 8)
    source = mock.Mock()
    source.account.return_value = {'username': 'learner'}
    source.studies.return_value = [{'id': 's1', 'name': 'Secret prep', 'updated_at': 5}]
    source.study_pgn.return_value = game('?', '?', '1. e4 e5 ', '*', extra='[ChapterURL "https://lichess.org/study/s1/c1"]\n[Orientation "black"]\n')
    api.study_sync.source = source
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw, mock.patch.object(lichess, '_request', side_effect=tablebase), \
                mock.patch.object(lichess, 'account', return_value={'username': 'learner', 'scopes': ['study:read'], 'can_read_studies': True}):
            browser = launch(pw)
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())
            page.goto('http://127.0.0.1:%d' % httpd.server_port)
            go = lambda view: page.evaluate('v=>Caissa.go(v)', view)
            click = lambda name: page.get_by_role('button', name=name, exact=True).first.click()
            square = lambda n: page.evaluate('''n=>{const b=document.querySelector('.board-holder cg-board,.board-holder .cg-board').getBoundingClientRect();
              const s=b.width/8,f=n.charCodeAt(0)-97,r=8-Number(n[1]);return [b.x+(f+.5)*s,b.y+(r+.5)*s];}''', n)

            def move(a, b):
                page.mouse.click(*square(a))
                page.mouse.click(*square(b))

            # ---- the app opens on today, and saying who you are fills it in
            page.wait_for_selector('.home-grid')
            assert page.locator('.group-nav button.active').inner_text() == 'Home'
            click('Tell Caissa')
            page.fill('dialog input', 'lear')
            page.locator('.autocomplete-popup [role=option], [role=listbox] [role=option]').first.click()
            click('Save')
            page.locator('.next-row', has_text='Friend 5').wait_for()

            # ---- goals change the plan
            click('Set goals')
            page.fill('dialog input[aria-label="Puzzles"]', '3')
            click('Save goals')
            page.locator('.goal[data-kind=puzzles]', has_text='0 of 3').wait_for()

            # ---- the tour reaches every stop it promises, and is offered once
            go('help')
            click('Tour every page')
            page.wait_for_selector('.tour-card h2')
            seen = []
            for _ in range(60):
                if not page.locator('.tour-card').count():
                    break
                title = page.locator('.tour-card h2').inner_text()
                seen.append(title)
                spot, card = page.locator('.tour-spot').bounding_box(), page.locator('.tour-card').bounding_box()
                assert spot['width'] > 20 and spot['height'] > 10, title
                assert card['x'] >= 0 and card['y'] >= 0 and card['x'] + card['width'] <= 1440 and card['y'] + card['height'] <= 900, title
                page.locator('.tour-card .primary').click()
                page.wait_for_function('t=>document.querySelector(".tour-card h2")?.textContent!==t', arg=title)
            expected = page.evaluate('Guide.TOPICS.flatMap(t=>t.steps.map(s=>s[1]))')
            assert seen == expected, [t for t in expected if t not in seen]
            assert page.evaluate('Caissa.state.prefs.tour') == 'done'
            go('home')
            page.wait_for_selector('.home-grid')
            assert not page.locator('.welcome').count()
            go('help')
            page.fill('input[aria-label="Search help"]', 'streak')
            assert page.locator('.help-topic').count() == 1

            # ---- the last of a list of tags completes, and leaves the others alone
            api.library.connect().execute("INSERT OR IGNORE INTO game_tags (game_id, tag) SELECT id, 'model game' FROM games LIMIT 1")
            api.library.connect().commit()
            go('database')
            page.locator('table.games tbody tr:not(.loading) .col-pick input').first.click()
            click('Tag…')
            page.fill('dialog input', 'prep, mod')
            page.locator('[role=option]', has_text='model game').click()
            assert page.input_value('dialog input') == 'prep, model game'
            page.keyboard.press('Escape')

            # ---- find anything, from the keyboard
            page.keyboard.press('Control+k')
            page.keyboard.type('friend 3')
            page.locator('.find-row', has_text='Learner — Friend 3').wait_for()
            page.keyboard.press('Escape')
            page.keyboard.press('Control+k')
            page.keyboard.type('endg')
            page.locator('.find-row[aria-selected=true]', has_text='Endgames').wait_for()
            page.keyboard.press('Enter')
            page.wait_for_selector('.endgame-list')

            # ---- an endgame: a slip is caught, a clean run is recorded
            page.evaluate('''()=>{ENDGAME_PRACTICE.unshift(['test','Mates','Test mate','k7/8/1K6/8/8/8/8/7R w - - 0 1','win','Mate.']);return Caissa.go('home')}''')
            go('endgames')
            page.locator('.endgame-title h2', has_text='Test mate').wait_for()
            move('h1', 'h7')
            page.locator('.puzzle-message[data-tone=bad]', has_text='lets the win slip').wait_for()
            page.wait_for_timeout(1000)
            click('Start again')
            move('h1', 'h2')
            page.locator('.puzzle-message', has_text='Still winning').wait_for()
            move('h2', 'h8')
            page.locator('.puzzle-message[data-tone=good]', has_text='Checkmate').wait_for()
            page.locator('.endgame-item.solved', has_text='best 2 moves').wait_for()

            # ---- a master's games in one opening, chosen by typing a little of each
            go('masters')
            page.wait_for_selector('.mentor-card')
            page.fill('.mentor-form input[aria-label="Player"]', 'tal')
            page.locator('[role=option]', has_text='Mikhail Tal').click()
            page.fill('.mentor-form input[aria-label="Opening"]', 'najdorf')
            page.locator('[role=option]', has_text='Sicilian Defense: Najdorf Variation').first.click()
            click('Get games')
            page.locator('.mentor-result', has_text='5 games by Mikhail Tal').wait_for()
            click('Compare with my games')
            page.locator('.mentor-departure', has_text='h3 (6').wait_for()
            assert 'Bg5 (5' in page.locator('.mentor-departure').inner_text()
            page.keyboard.press('Escape')
            click('Add to my repertoire')
            page.locator('.mentor-line', has_text='Bg5').first.wait_for()
            click('Add lines')
            page.locator('.study-card', has_text='Mikhail Tal').wait_for()
            assert json.loads(api.library.repertoire(api.library.repertoires()[0]['id'])['data'])['lines'][0]['moves'][10] == 'Bg5'
            go('masters')
            page.wait_for_selector('.mentor-result')
            click('Opening tree')
            page.locator('.context-tabs button.active', has_text='Collection tree').wait_for()
            page.locator('.tree-move', has_text='5 games').wait_for()

            # ---- the explorer opens on my own games, once they are in the tree
            go('openingbook')
            page.locator('.context-tabs button.active', has_text='My openings').wait_for()
            page.evaluate("Caissa.api('positions',{})")
            page.wait_for_function("fetch('/api/me/index').then(r=>r.json()).then(d=>d.games===0)")
            go('openingbook')
            page.locator('.tree-score', has_text='your score').wait_for()
            go('progress')
            page.wait_for_selector('.line-chart')
            page.locator('.opening-results button', has_text='Sicilian').first.click()
            page.locator('.tree-path', has_text='c5').wait_for()

            # ---- books: a note keeps its page and its position
            go('books')
            pdf = b'%PDF-1.4\n<</Type/Pages/Count 90>>\n%%EOF'
            page.set_input_files('input[type=file]', [{'name': 'My_System.pdf', 'mimeType': 'application/pdf', 'buffer': pdf}])
            page.locator('.book-cover', has_text='My System').click()
            page.wait_for_selector('.book-reader')
            page.fill('.book-bar input', '12')
            page.locator('.book-bar input').press('Enter')
            move('e2', 'e4')
            page.locator('.book-line', has_text='1. e4').wait_for()
            page.fill('.book-reader textarea', 'Control the centre')
            click('Save with this position')
            page.locator('.book-note', has_text='Control the centre').wait_for()
            click('Start position')
            click('Page 12')
            click('← Shelf')
            page.locator('.shelf-book', has_text='Page 12 of 90 · 1 note').wait_for()

            # ---- a rush scores, and counts towards today
            go('tactics')
            click('Puzzle Rush')
            page.locator('.rush-mode', has_text='Survival').click()
            for n in range(2):
                page.locator('p', has_text='Find the best move for White').wait_for()
                page.wait_for_function('document.querySelector(".board-holder .cg-board")')
                page.wait_for_timeout(700)
                move('b1', 'b8')
                page.locator('.rush-score', has_text=str(n + 1)).wait_for()
            click('Stop here')
            page.locator('.rush-final', has_text='best 2').wait_for()
            assert api.me.overview()['done']['puzzles'] == 2
            click('From my games')
            page.get_by_text('Find more in your games').wait_for()

            # ---- every study arrives from one button, and opens the way it was written
            go('studies')
            page.fill('.study-sync input[type=password]', 'lip_test')
            click('Connect and import')
            page.locator('.study-sync', has_text='1 chapter added').wait_for()
            page.locator('.study-sync-list button', has_text='Secret prep').click()
            page.wait_for_selector('table.games tbody tr:not(.loading)')
            page.evaluate('id=>Caissa.openGame(id)', api.library.connect().execute('SELECT game_id FROM lichess_chapters').fetchone()[0])
            page.wait_for_selector('.analysis-grid')
            assert page.evaluate('Caissa.state.boards[Caissa.state.boardIndex].orientation') == 'b'
            assert not errors, errors
            browser.close()
    finally:
        httpd.shutdown()
        for part in (api.sync, api.mine, api.study_sync, api.autoimport, api.live):
            part.stop()
        api.library.close()
print('training browser: ok')
