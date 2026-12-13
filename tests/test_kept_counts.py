"""Counts kept by triggers must always equal a recount from scratch.

The player picker and the position-index badges used to be worked out by scanning
every game, every time they were asked for. They are now kept as running totals,
which is only safe if no change the library can make leaves them wrong. Each test
makes one kind of change and compares the kept answer with a fresh count.
"""
import tempfile
import time
import unittest

from backend.api import Api
from backend.chess import Chess


def pgn(white, black, event='Event', result='1-0', moves='1. e4 e5 2. Nf3 Nc6'):
    return '\n'.join(['[Event "%s"]' % event, '[White "%s"]' % white, '[Black "%s"]' % black,
                      '[Result "%s"]' % result, '', moves + ' ' + result])


class KeptCountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.api = Api(self.tmp.name)
        self.lib = self.api.library
        self.lib.add_games('\n\n'.join([
            pgn('Carlsen', 'Caruana', 'A'), pgn('Carlsen', 'Nakamura', 'B'),
            pgn('Caruana', 'Carlsen', 'C'), pgn('?', 'Ding', 'D'),
            pgn('Same', 'Same', 'E'),
        ]), 'First')
        self.lib.add_games('\n\n'.join([pgn('Nakamura', 'So', 'F'), pgn('So', 'Carlsen', 'G')]),
                           'Second')

    def tearDown(self):
        self.lib.close()
        self.tmp.cleanup()

    # ---- helpers ----------------------------------------------------------------

    def recount(self, collection=None):
        db = self.lib.connect()
        where, params = '', []
        if collection:
            where = (' WHERE collection_id = ? OR id IN '
                     '(SELECT game_id FROM game_collections WHERE collection_id = ?)')
            params = [collection, collection]
        rows = db.execute('SELECT name, COUNT(*) FROM (SELECT white AS name FROM games' + where +
                          ' UNION ALL SELECT black FROM games' + where + ") WHERE name IS NOT NULL "
                          "AND name NOT IN ('', '?') GROUP BY name", params + params)
        return dict(rows.fetchall())

    def kept(self, collection=None):
        return {p['name']: p['games'] for p in self.lib.players(collection, limit=1000)}

    def assert_players_exact(self):
        self.assertEqual(self.kept(), self.recount())
        for c in self.lib.collections():
            self.assertEqual(self.kept(c['id']), self.recount(c['id']), c['name'])

    def cid(self, name):
        return self.lib.collection(name)['id']

    def game(self, event):
        return self.lib.connect().execute('SELECT id FROM games WHERE event=?', (event,)).fetchone()[0]

    # ---- players ----------------------------------------------------------------

    def test_players_after_import(self):
        self.assertEqual(self.kept()['Carlsen'], 4)
        self.assertEqual(self.kept()['Same'], 2)          # one game, both sides
        self.assertNotIn('?', self.kept())
        self.assert_players_exact()

    def test_players_after_link_and_unlink(self):
        self.lib.link_game(self.game('A'), 'Second')
        self.assert_players_exact()
        self.assertEqual(self.kept(self.cid('Second'))['Carlsen'], 2)
        self.lib.unlink_game(self.game('A'), 'Second')
        self.assert_players_exact()

    def test_players_after_deleting_a_linked_game(self):
        self.lib.link_game(self.game('A'), 'Second')
        self.lib.delete_game(self.game('A'))
        self.assert_players_exact()

    def test_players_after_editing_names(self):
        self.lib.link_game(self.game('B'), 'Second')
        self.lib.replace_game(self.game('B'), pgn('Firouzja', 'Nakamura', 'B'))
        self.assert_players_exact()
        self.assertEqual(self.kept()['Firouzja'], 1)

    def test_players_after_deleting_a_collection_that_shares_games(self):
        self.lib.link_game(self.game('A'), 'Second')     # rescued into Second
        self.lib.delete_collection('First')
        self.assert_players_exact()
        self.assertEqual(self.kept()['Carlsen'], 2)

    def test_players_after_undoing_an_import(self):
        batch = self.lib.begin_import('more')
        self.lib.add_games(pgn('Gukesh', 'Carlsen', 'H'), 'Second')
        self.lib.end_import(batch)
        self.lib.undo_import(batch)
        self.assert_players_exact()
        self.assertNotIn('Gukesh', self.kept())

    def test_a_library_from_before_the_counts_is_counted_once(self):
        db = self.lib.connect()
        db.execute('DELETE FROM player_totals')
        db.execute('DELETE FROM player_counts')
        db.execute("DELETE FROM settings WHERE key='backfill:player_counts'")
        db.commit()
        self.assertEqual(self.kept(), self.recount())    # the scanning fallback
        self.lib.run_upgrades()
        self.assert_players_exact()

    def test_the_explorer_player_route(self):
        _, data = self.api.handle('GET', '/api/tree/players', {'limit': '2'}, None)
        self.assertEqual(data['players'][0], {'name': 'Carlsen', 'games': 4})

    # ---- recently added ---------------------------------------------------------

    def test_recently_added_has_an_index(self):
        db = self.lib.connect()
        self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='games_added'").fetchone())
        plan = ' '.join(r[3] for r in db.execute(
            'EXPLAIN QUERY PLAN SELECT id FROM games ORDER BY ' + self.lib.SORTS['added'] + ' LIMIT 30'))
        self.assertNotIn('TEMP B-TREE', plan)

    # ---- position index counts --------------------------------------------------

    def index(self, name):
        self.api.study.index(name)
        deadline = time.time() + 30
        while self.api.study.state['running'] and time.time() < deadline:
            time.sleep(0.05)

    def recount_indexed(self):
        db = self.lib.connect()
        total = db.execute('SELECT COUNT(DISTINCT game_id) FROM positions').fetchone()[0]
        per = dict(db.execute('''SELECT collection_id, COUNT(*) FROM (
            SELECT g.collection_id AS collection_id, g.id FROM games g
              WHERE g.id IN (SELECT game_id FROM positions)
            UNION SELECT l.collection_id, l.game_id FROM game_collections l
              WHERE l.game_id IN (SELECT game_id FROM positions)) GROUP BY collection_id'''))
        return total, per

    def assert_indexed_exact(self):
        total, per = self.recount_indexed()
        self.assertEqual(self.lib.indexed_total(), total)
        for c in self.lib.collections():
            self.assertEqual(c['indexed_games'], per.get(c['id'], 0), c['name'])

    def test_indexed_counts_follow_every_change(self):
        self.assert_indexed_exact()
        self.index('First')
        self.assertEqual(self.lib.indexed_total(), 5)
        self.assert_indexed_exact()
        self.lib.link_game(self.game('A'), 'Second')     # an indexed game on a new shelf
        self.assert_indexed_exact()
        self.lib.unlink_game(self.game('A'), 'Second')
        self.assert_indexed_exact()
        self.lib.replace_game(self.game('B'), pgn('Firouzja', 'Nakamura', 'B'))  # drops its index
        self.assert_indexed_exact()
        self.lib.delete_game(self.game('C'))
        self.assert_indexed_exact()
        self.lib.link_game(self.game('D'), 'Second')
        self.lib.delete_collection('First')              # D is rescued into Second
        self.assert_indexed_exact()

    def test_the_position_report_reads_the_kept_total(self):
        self.index('Second')
        _, report = self.api.handle('GET', '/api/tree/position', {'fen': Chess().fen()}, None)
        self.assertEqual(report['indexed_games'], 2)


if __name__ == '__main__':
    unittest.main()
