import contextlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from catalog_store import CatalogStore
from xtream_direct import XtreamDirect


class CatalogCountSnapshotTests(unittest.TestCase):
    def test_provider_incomplete_bulk_keeps_one_atomic_snapshot(self):
        entered = threading.Event()
        release = threading.Event()
        calls = []
        @contextlib.contextmanager
        def opener(url):
            query = parse_qs(urlsplit(url).query)
            kind = query['action'][0]
            category = query.get('category_id', [''])[0]
            calls.append((kind, category))
            if kind.endswith('_categories'):
                payload = [{'category_id': '1', 'category_name': '| HBO'},
                           {'category_id': '2', 'category_name': 'CANAIS | 4K UHD'}]
            elif not category:
                payload = [{'stream_id': '7', 'category_id': '1', 'name': 'Primeiro'}]
            elif category == '1':
                row = {'stream_id': '7', 'category_id': '1', 'name': 'Primeiro FHD'}
                payload = [row, row, {'stream_id': '9', 'category_id': '1', 'name': 'Primeiro HD'}]
            else:
                entered.set()
                if not release.wait(5):
                    raise OSError('Fixture did not release upstream')
                payload = [{'stream_id': '8', 'category_id': '2', 'name': 'Segundo'}]
            yield io.BytesIO(json.dumps(payload).encode())
        direct = XtreamDirect(opener)
        source = {'base': 'https://origin.example', 'auth': {'username': 'fixture', 'password': 'not-public'}}
        revision = 'first'
        def snapshot():
            return direct.catalog_counts('owner', revision, source, 'live')
        try:
            result = snapshot()
            self.assertEqual(result['counts_state'], 'syncing')
            self.assertIsNone(result['catalog_total'])
            self.assertTrue(all(cat['count'] is None for cat in result['categories']))
            self.assertTrue(entered.wait(5))
            self.assertFalse(snapshot()['counts_ready'])
            self.assertEqual(calls.count(('get_live_streams', '2')), 1)
        finally:
            release.set()
        with direct.lock:
            ticket = next(iter(direct.count_flights.values()), None)
        if ticket:
            self.assertTrue(ticket.wait(5))
        done = snapshot()
        self.assertTrue(done['counts_ready'])
        self.assertEqual(done['catalog_total'], 3)
        # Exact repeats never count twice. Distinct source versions remain
        # separate availability even if players group them into one channel.
        self.assertEqual({row['id']: row['count'] for row in done['categories']}, {'1': 2, '2': 1})
        self.assertEqual(result['playlist_revision_hash'], done['playlist_revision_hash'])
        self.assertNotIn('not-public', repr(done))
        newer = direct.catalog_counts('owner', 'second', source, 'live')
        self.assertNotEqual(newer['playlist_revision_hash'], done['playlist_revision_hash'])
        self.assertFalse(newer['counts_ready'])

    def test_vod_counts_never_use_partial_category_list_as_catalog_total(self):
        @contextlib.contextmanager
        def opener(url):
            q = parse_qs(urlsplit(url).query)
            act = q['action'][0]
            cat = q.get('category_id', [''])[0]
            if act.endswith('_categories'):
                rows = [{'category_id': '1', 'category_name': '| Filmes Legendados'},
                        {'category_id': '2', 'category_name': 'Cinema / Ação + Drama & Suspense'}]
            elif cat == '2':
                raise OSError('temporarily unavailable')
            else:
                rows = [{'stream_id': '5', 'category_id': '1', 'name': 'Título válido'}]
            yield io.BytesIO(json.dumps(rows).encode())
        direct = XtreamDirect(opener)
        source = {'base': 'https://origin.example', 'auth': {}}
        first = direct.vod_browse('owner', 'one', source, 'movie', '1', catalog_counts=True)
        self.assertEqual(first['total'], 1)
        self.assertIsNone(first['catalog_total'])
        self.assertFalse(first['counts_ready'])
        with direct.lock:
            ticket = next(iter(direct.count_flights.values()), None)
        if ticket:
            self.assertTrue(ticket.wait(5))
        final = direct.vod_browse('owner', 'one', source, 'movie', '1', catalog_counts=True)
        self.assertEqual(final['counts_state'], 'unavailable')
        self.assertEqual(final['items'][0]['category'], '1')
        self.assertIsNone(final['catalog_total'])
        self.assertTrue(all(row['count'] is None for row in final['categories']))

    def test_m3u_atomic_count_switch_without_exposing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CatalogStore(Path(tmp) / 'catalog.db')
            def put(category):
                text = '#EXTM3U\n#EXTINF:-1 group-title="'+category+'",Filme\nhttps://origin.example/movie/u/p/1.mp4\n'
                return store.import_stream('fixture', io.BytesIO(text.encode()))['version']
            u = put('Filmes | Ação')
            legacy = store.summary('fixture')
            self.assertEqual(set(legacy),{'version','count','groups'})
            old = store.summary('fixture',catalog_counts=True)
            self.assertEqual({k:old[k] for k in legacy},legacy)
            self.assertEqual(old['count'], 1)
            self.assertTrue(old['counts_ready'])
            self.assertEqual(store.summary('fixture',catalog_counts=True)['playlist_revision_hash'], old['playlist_revision_hash'])
            v = put('| Filmes Legendados')
            new = store.vod_browse('fixture', v, 'movie')
            self.assertNotEqual(u, v)
            self.assertNotEqual(old['playlist_revision_hash'], new['playlist_revision_hash'])
            self.assertEqual(new['catalog_total'], 1)
            self.assertTrue(new['counts_ready'])
            self.assertEqual(new['categories'][0]['id'], '| Filmes Legendados')
            self.assertNotIn('origin.example', repr(new))

    def test_m3u_live_pipe_category_preserves_raw_membership_and_exact_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CatalogStore(Path(tmp) / 'catalog.db')
            groups = ('| HBO / + &', '| Filmes Legendados', 'CANAIS | 4K UHD')
            source = '#EXTM3U\n' + ''.join(
                f'#EXTINF:-1 group-title="{group}",Canal Real {i}\nhttps://origin.example/live/{i}.m3u8\n'
                for i, group in enumerate(groups, 1))
            rev=store.import_stream('fixture', io.BytesIO(source.encode()))['version']
            counts = {g['category']:g['count'] for g in store.summary('fixture')['groups']}
            self.assertEqual(counts,dict.fromkeys(groups,1))
            for raw in groups:
                with self.subTest(raw=raw):
                    results=store.page('fixture',kind='live',category=raw,version=rev)
                    self.assertEqual(len(results['items']),1)
                    self.assertEqual(results['items'][0]['category'],raw)
