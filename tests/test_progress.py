import io
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from backend.api import Api


class ProgressTests(unittest.TestCase):
    def test_stream_batches_accumulate_without_fake_totals(self):
        with tempfile.TemporaryDirectory() as directory:
            api=Api(directory)
            samples=[]
            def stream(*args, **kwargs):
                # These are Library.add_games callbacks across two batches.
                for done,total in [(0,200),(100,200),(200,200),(0,50),(25,50),(50,50)]:
                    api.library.on_progress(done,total)
                    samples.append((api.import_status['done'],api.import_status['total']))
                return {'added':250,'duplicates':0,'skipped':0}
            try:
                with patch('backend.importers.import_source',side_effect=stream):
                    api.handle('POST','/api/import/source',{},dict(path='games.zip'))
                self.assertEqual(samples,[(0,0),(100,0),(200,0),(200,0),(225,0),(250,0)])
                self.assertFalse(api.import_status['running'])
                self.assertEqual(api.import_status['added'],250)
                # A subsequent finite import must reset the offset and expose its total.
                api.handle('POST','/api/games',{},dict(pgn='[Event "Test"]\n\n1. e4 e5 *'))
                self.assertEqual(api.import_status['done'],1)
                self.assertEqual(api.import_status['total'],1)
            finally:
                api.library.close()


def games(n, start=0):
    return ''.join('[Event "E"]\n[Site "https://lichess.org/g%06d"]\n[White "me"]\n[Black "you%d"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n\n'
                   % (i, i) for i in range(start, start + n))


def until(check, seconds=10):
    end = time.time() + seconds
    while not check():
        if time.time() > end:
            raise AssertionError('timed out')
        time.sleep(.01)


class Lichess(unittest.TestCase):
    """The account's size gives the bar an end, and the count moves as games arrive."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.api = Api(self.tmp.name)
        self.addCleanup(self.api.library.close)
        self.addCleanup(self.api.sync.stop)
        self.api.library.setting('sync_options', '{"index": false, "automatic": false}')
        self.seen, self.urls, self.held = [], [], 25
        test = self

        class Slow(io.BytesIO):
            def __iter__(self):
                for line in self.getvalue().splitlines(True):
                    s = test.status()
                    test.seen.append((s['done'], s['total'], s['running']))
                    yield line

        def fetch(request, timeout=None):
            self.urls.append(request.full_url)
            if '/api/user/' in request.full_url:
                return io.BytesIO(json.dumps({'count': {'all': self.held}}).encode())
            return Slow(games(25).encode())
        for target in (patch('backend.lichess.urllib.request.urlopen', fetch), patch('backend.lichess.Throttle.wait')):
            target.start()
            self.addCleanup(target.stop)

    def status(self):
        return self.api.handle('GET', '/api/import/status', {}, None)[1]

    def ask(self, **body):
        return self.api.handle('POST', '/api/import/lichess', {}, dict(user='me', **body))[1]

    def test_a_whole_account_counts_up_to_its_own_size(self):
        self.assertEqual(self.ask(all=True)['added'], 25)
        self.assertIn((10, 25, True), self.seen)
        self.assertIn((20, 25, True), self.seen)
        self.assertEqual(self.status()['done'], 25)

    def test_a_smaller_request_ends_where_it_asked_to(self):
        self.held = 900
        self.ask(max=40)
        self.assertEqual({t for _, t, _ in self.seen}, {40})
        self.assertIn('max=40', self.urls[-1])

    def test_a_narrowed_import_does_not_borrow_the_accounts_size(self):
        self.ask(all=True, perf='blitz')
        self.assertEqual({t for _, t, _ in self.seen}, {0})
        self.assertEqual(len(self.urls), 1)

    def sync(self):
        with patch.object(self.api.sync, 'sync'):
            self.api.handle('POST', '/api/sync', {}, {'service': 'lichess', 'user': 'me'})
        self.api.sync.run()

    def test_a_saved_account_reports_even_after_another_import(self):
        self.api.handle('POST', '/api/games', {}, {'pgn': games(1, 900)})
        self.sync()
        self.assertIn((10, 25, True), self.seen)
        after = self.status()
        self.assertEqual((after['running'], after['added'], after['label']), (False, 25, 'me'))

    def test_an_import_refused_for_being_second_leaves_the_first_on_show(self):
        self.api.import_status = {'running': True, 'started': time.time(), 'label': 'first', 'done': 7, 'total': 9}
        with self.api.import_lock, self.assertRaises(Exception):
            self.ask(all=True)
        self.assertEqual((self.status()['label'], self.status()['done']), ('first', 7))

    def test_a_sync_waits_its_turn_and_says_so(self):
        with patch.object(self.api.sync, 'sync'):
            self.api.handle('POST', '/api/sync', {}, {'service': 'lichess', 'user': 'me'})
        self.api.import_lock.acquire()
        worker = threading.Thread(target=self.api.sync.run)
        worker.start()
        until(lambda: self.api.sync.status()['waiting'])
        self.api.import_lock.release()
        worker.join(10)
        self.assertIsNone(self.api.sync.status()['waiting'])
        self.assertEqual(self.api.sync.accounts()[0]['last_added'], 25)


if __name__ == '__main__':
    unittest.main()
