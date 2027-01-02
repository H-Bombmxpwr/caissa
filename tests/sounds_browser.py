"""Bundled sound sets, end to end. Run with .venv/Scripts/python tests/sounds_browser.py"""
import os
from pathlib import Path
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from playwright.sync_api import sync_playwright
from browser_util import wait_until, wait_for_index

with tempfile.TemporaryDirectory(prefix='caissa-sounds-') as data:
    os.environ['DATA_DIR'] = data
    import server
    server.Handler.log_message = lambda *args: None
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), partial(server.Handler, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:' + str(httpd.server_port)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda e: (errors.append(str(e)), print('Browser error:', e, flush=True)))
            page.goto(url)
            page.wait_for_function('window.ChessSounds && window.Caissa')

            # The catalogue is read from disk, so it lists what was actually fetched.
            catalog = page.evaluate('async()=>await ChessSounds.sets()')
            names = [s['name'] for s in catalog]
            assert 'standard' in names, names
            assert len(names) >= 4, names
            for entry in catalog:
                assert entry['label'], entry
                assert entry['events'], entry

            # Every bundled file the catalogue claims is really served as audio.
            checked = 0
            for entry in catalog:
                for event in entry['events']:
                    got = page.evaluate(
                        '''async(src)=>{const r=await fetch(src);
                           return {ok:r.ok,type:r.headers.get('content-type'),size:(await r.blob()).size};}''',
                        '/assets/sound/%s/%s.mp3' % (entry['name'], event))
                    assert got['ok'], (entry['name'], event, got)
                    assert got['size'] > 200, (entry['name'], event, got)
                    checked += 1
            assert checked >= 40, checked

            # Naming an event from a move: the sound follows what the move did.
            cases = [
                ({'san': 'e4'}, True, 'move'),
                ({'san': 'e4'}, False, 'opponent'),
                ({'san': 'exd5', 'captured': 'p'}, True, 'capture'),
                ({'san': 'O-O'}, True, 'castle'),
                ({'san': 'Qh5+'}, True, 'check'),
                ({'san': 'Qh7#'}, True, 'end'),
                ({'san': 'e8=Q', 'promotion': 'q'}, True, 'promotion'),
            ]
            for move, mine, expected in cases:
                named = page.evaluate('([m,mine])=>ChessSounds.eventFor(m,mine)', [move, mine])
                assert named == expected, (move, mine, named, expected)

            # A set plays its own nearest sound for what it lacks, as lichess itself does,
            # and never one that belongs to another set.
            resolved = page.evaluate('''async()=>{
              const out={};
              for(const set of await ChessSounds.sets()){ChessSounds.configure({soundPack:set.name,soundVolume:0.5});
                out[set.name]=Object.fromEntries(ChessSounds.events.map(e=>[e,ChessSounds.sampleFor(set.name,e)]));}
              return out;}''')
            for name, found in resolved.items():
                for event, src in found.items():
                    assert src is None and event == 'illegal' or src.startswith('/assets/sound/%s/' % name), (name, event, src)
            assert resolved['standard']['check'].endswith('/move.mp3'), resolved['standard']['check']
            assert resolved['standard']['end'].endswith('/notify.mp3'), resolved['standard']['end']
            assert resolved['piano']['check'].endswith('/check.mp3'), resolved['piano']['check']

            # The settings card: pick a set and hear it, one volume, four switches.
            page.evaluate("()=>{window.heard=[];const real=ChessSounds.play;ChessSounds.play=(e,p,k)=>{heard.push([e,k]);return real(e,p,k);};Caissa.go('settings');}")
            page.get_by_role('button', name='Sound', exact=True).click()
            card = page.locator('.sound-card')
            card.get_by_label('Piano', exact=True).check()
            page.wait_for_function('Caissa.state.prefs.soundPack==="piano"')
            page.wait_for_function('heard.length===4')
            assert page.evaluate('heard') == [['move', 'piano'], ['opponent', 'piano'], ['capture', 'piano'], ['check', 'piano']]
            assert card.locator('.sound-switches input').count() == 4
            card.get_by_label('Checks').uncheck()
            page.wait_for_function('Caissa.state.prefs.soundEvents.check===false')
            assert not card.get_by_label('Robot', exact=True).is_visible(), 'novelty sets are tucked away'
            card.get_by_text('More sounds').click()
            assert card.locator('.sound-row').count() == len(page.evaluate('ChessSounds.events'))
            # Every sound the app makes itself can be played without an error.
            page.evaluate("async()=>{for(const k of ['wood','digital'])for(const e of ChessSounds.events)await ChessSounds.play(e,true,k);}")

            # chess.com's set arrives only when asked for, whole, and can be taken away again.
            from unittest import mock
            from backend import sounds
            with mock.patch.object(sounds, '_get', lambda url: b'ID3' + b'x' * 400):
                card.get_by_role('button', name='Add chess.com’s sounds').click()
                page.wait_for_function('Caissa.state.prefs.soundPack==="chesscom"')
            assert card.get_by_label('Chess.com', exact=True).is_checked()
            assert page.evaluate("async()=>{const r=await fetch('/api/sounds/chesscom/move.mp3');return [r.status,r.headers.get('content-type')]}") == [200, 'audio/mpeg']
            if os.environ.get('SHOTS'):
                page.screenshot(path=os.environ['SHOTS'] + '-sounds.png')
            card.get_by_role('button', name='Remove chess.com’s sounds').click()
            page.wait_for_function('Caissa.state.prefs.soundPack==="wood"')
            with mock.patch.object(sounds, '_get', side_effect=OSError('offline')):
                card.get_by_role('button', name='Add chess.com’s sounds').click()
                card.get_by_text('Could not reach chess.com').wait_for()

            assert not errors, errors
            browser.close()
            print('PASS: sound catalogue, bundled files, event naming and the settings card')
    finally:
        httpd.shutdown()
        server.api.library.close()          # Windows will not delete an open sqlite file
