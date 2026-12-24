"""Generated provider responses with no remote media or account dependencies."""
import contextlib
import gzip
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs
from playlist_sync_http import catalog_sync
from catalog_limits import CatalogLimitError, budget
from catalog_store import iter_m3u
from catalog_stream_encoding import CatalogEncodingReader
from test_xtream_sync import Fixture
from xtream_index import BATCH, CHUNK, InvalidArray, iter_objects
from xtream_sync import CatalogSyncError, queued_refresh_source


class GeneratedArray:
    """A single minified category that never exists in memory as a list."""

    def __init__(self, count):
        self.count = count
        self.blocks = self.generate()
        self.received = 0

    def generate(self):
        yield b'['
        for index in range(1, self.count+1):
            yield (('%s{"stream_id":%d,"category_id":"1","name":"Filme %07d",'
                    '"year":"2025","container_extension":"mp4","rating":"8.1",'
                    '"stream_icon":"https://images.invalid/posters/%d.jpg"}')
                   % (',' if index > 1 else '', index, index, index)).encode()
        yield b']'

    def readline(self, limit):
        assert 0 < limit <= CHUNK
        block = b''.join(next(self.blocks, b'') for _ in range(256))
        assert len(block) <= limit
        self.received += len(block)
        return block


class LargeCatalogTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.db'
        self.provider = Fixture()
        self.url = queued_refresh_source(self.provider.source)

    def jobs(self, opener=None):
        return CatalogJobs(self.path, opener=opener or self.provider.open, complete_xtream=True)

    def sync(self, jobs):
        job = jobs.enqueue('owner', self.url)
        with patch('xtream_sync.sync_request_gap', return_value=0):
            self.assertTrue(jobs.process_one())
        return jobs.status('owner', job['id'], progress_detail=True)

    def generated_jobs(self, count):
        array = GeneratedArray(count)
        self.provider.answers['get_vod_categories', ''] = [
            dict(category_id='1', category_name='Cinema', stream_count=count)]

        @contextlib.contextmanager
        def opener(url):
            query = parse_qs(urlsplit(url).query)
            if query.get('action') == ['get_vod_streams']:
                self.assertNotIn('category_id', query)
                yield array
            else:
                with self.provider.open(url) as stream:
                    yield stream
        return self.jobs(opener), array

    @unittest.skipUnless(os.getenv('WV_SCALE_TEST') == '1', 'opt-in scale benchmark')
    def test_million_xtream(self):
        count = 1_100_000
        jobs, array = self.generated_jobs(count)
        started = time.monotonic()
        status = self.sync(jobs)
        self.assertTrue(status['ready'], status)
        self.assertEqual(status['counts']['movies'], count)
        revision, source = jobs.direct_source('owner')
        last = jobs.direct.vod_browse('owner', revision, source, 'movie', offset=count-2)
        self.assertEqual([item['id'] for item in last['items']], [str(count-1), str(count)])
        self.assertIsNone(last['next'])
        self.assertEqual(last['catalog_total'], count)
        self.assertEqual(jobs.direct.resolve_item('owner', revision, source, 'movie', '1', str(count))['id'], str(count))
        self.assertGreater(array.received, 64*1024*1024)
        self.assertLess(jobs.direct.used, 100_000)
        print(f'Xtream: {count} movies, {array.received} bytes JSON, '
              f'{self.path.stat().st_size} bytes SQLite, {time.monotonic()-started:.2f}s')

    def test_utf8_short_reads_exact_limit_and_trailing_data(self):
        records = [{'name': 'Ação "[]", índice', 'info': {'a': [1, 2]}}, {'id': 12}]
        body = b'\xef\xbb\xbf' + json.dumps(records, ensure_ascii=False).encode() + b'\n'

        class ShortReader(io.BytesIO):
            def readline(self, limit):
                return super().readline(min(1, limit))

        self.assertEqual(list(iter_objects(ShortReader(body), len(body), 1024)), records)
        for invalid in (b'', b'[{}', b'[{},]', b'[{},{}]!', b'[{}{}]'):
            with self.subTest(body=invalid), self.assertRaises(InvalidArray):
                list(iter_objects(ShortReader(invalid), 1024, 1024))
        # Formas reais de painel: objeto indexado vazio e elemento escalar
        # viram descarte contado, não erro fatal da importação.
        self.assertEqual(list(iter_objects(ShortReader(b'{}'), 1024, 1024)), [])
        self.assertEqual(list(iter_objects(ShortReader(b'[null]'), 1024, 1024)), [None])
        reader = CatalogEncodingReader(io.BytesIO(gzip.compress(body)[:-1]), 'gzip',
                                       max_bytes=1000, max_line=1000, stage='xtream')
        with self.assertRaisesRegex(ValueError, 'incompleto'):
            list(iter_objects(reader, 1000, 1000))

    def assert_limit(self, logs, name, current, ceiling):
        record = json.loads(logs.records[-1].getMessage())
        self.assertEqual(record['event'], 'catalog_sync_limit')
        self.assertEqual(record['level'], 'warning')
        self.assertEqual((record['limit'], record['ceiling']), (name, ceiling))
        if current is not None:
            self.assertEqual(record['current'], current)
        else:
            self.assertGreater(record['current'], ceiling)
        for secret in ('secret', 'fixture', 'password', 'example.invalid', 'https://'):
            self.assertNotIn(secret, str(logs.output))

    def test_configurable_ceilings_and_redacted_warning(self):
        for variable, name, cap, value in (
                ('MAX_ITEMS', 'xtream_items', 8, 9),
                ('XTREAM_MAX_REQUESTS', 'xtream_requests', 6, 7),
                ('XTREAM_MAX_RESPONSE_BYTES', 'xtream_response_bytes', 50, None),
                ('XTREAM_MAX_CATEGORIES', 'xtream_categories', 5, 6),
                ('XTREAM_MAX_CATEGORY_BYTES', 'xtream_category_bytes', 40, None),
                ('XTREAM_MAX_STAGED_BYTES', 'xtream_staged_bytes', 320, None)):
            with self.subTest(variable=variable), patch.dict(os.environ, {'WV_CATALOG_'+variable: str(cap)}):
                with self.assertLogs('whovision.catalog', level='WARNING') as logs:
                    with self.assertRaises(CatalogSyncError) as error:
                        self.provider.run()
                self.assertEqual(error.exception.code, 'capacity')
                self.assert_limit(logs, name, value, cap)
        # Registro acima do limite é descartado por item; se todos estouram,
        # a massa descartada falha como incompleto (preserva o anterior).
        with patch.dict(os.environ, {'WV_CATALOG_XTREAM_MAX_RECORD_BYTES': '28'}):
            with self.assertLogs('whovision.catalog', level='WARNING') as logs:
                with self.assertRaises(CatalogSyncError) as error:
                    self.provider.run()
            self.assertEqual(error.exception.code, 'incomplete')
            self.assert_limit(logs, 'xtream_record_bytes', None, 28)
        for invalid in ('', '-1', 'abc', '0', '9999999999999999999999'):
            with patch.dict(os.environ, WV_CATALOG_MAX_ITEMS=invalid):
                self.assertEqual(budget('MAX_ITEMS'), 3_000_000)

    def test_line_item_wire_and_expanded_limits_are_distinct(self):
        entry = b'#EXTINF:-1,Title\nhttps://example.invalid/movie/fixture/secret/1.mp4\n'
        body = b'#EXTM3U\n'+entry*2
        self.assertEqual(len(list(iter_m3u(io.BytesIO(body), max_bytes=len(body), max_items=2))), 2)
        for variable, name, cap, value in (
                ('M3U_MAX_BYTES','m3u_bytes',len(body)-1,len(body)),
                ('MAX_ITEMS','m3u_items',1,2)):
            with self.subTest(variable=variable), patch.dict(os.environ, {'WV_CATALOG_'+variable:str(cap)}):
                with self.assertLogs('whovision.catalog') as logs, self.assertRaises(CatalogLimitError):
                    list(iter_m3u(io.BytesIO(body)))
                self.assert_limit(logs, name, value, cap)
        # Linha acima do limite descarta a entrada; massa rejeitada falha
        # como integridade, com log do limite e sem vazar a lista.
        from catalog_store import CatalogIntegrityError
        with patch.dict(os.environ, {'WV_CATALOG_M3U_MAX_LINE_BYTES': '12'}):
            with self.assertLogs('whovision.catalog') as logs, \
                    self.assertRaises(CatalogIntegrityError):
                list(iter_m3u(io.BytesIO(body)))
            self.assert_limit(logs, 'm3u_line_bytes', 13, 12)
        data = gzip.compress(body*100)
        with self.assertLogs('whovision.catalog') as logs, self.assertRaises(CatalogLimitError):
            CatalogEncodingReader(io.BytesIO(data), 'gzip', expected=len(data), max_bytes=10, max_line=100)
        self.assert_limit(logs,'m3u_wire_bytes',len(data),10)
        with self.assertLogs('whovision.catalog') as logs, self.assertRaises(CatalogLimitError):
            reader = CatalogEncodingReader(io.BytesIO(data),'gzip',max_bytes=1024,max_line=2000)
            reader.read(2000)
        self.assert_limit(logs,'m3u_bytes',1025,1024)

    def test_stage_limit_and_disk_guard_after_committed_batches_preserve_previous(self):
        for physical in (False, True):
            with self.subTest(physical=physical):
                jobs, _ = self.generated_jobs(4*BATCH)
                old = jobs.store.import_stream('owner', io.BytesIO(
                    b'#EXTM3U\n#EXTINF:-1,Old\nhttps://example.invalid/live/1.ts\n'))['version']
                env = {'WV_CATALOG_DISK_MB':'1'} if physical else {'WV_CATALOG_MAX_ITEMS':str(2*BATCH)}
                with patch.dict(os.environ, env), self.assertLogs('whovision.catalog') as logs:
                    status = self.sync(jobs)
                self.assertEqual(status['error_code'], 'storage' if physical else 'catalog_capacity')
                self.assertEqual(catalog_sync(jobs,'owner')['fallback_revision'], old)
                self.assertEqual(jobs.store.summary('owner')['version'], old)
                with jobs.store.connect() as db:
                    for table in ('xtream_entries','xtream_collections','xtream_sync_meta'):
                        self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0], 0)
                self.assert_limit(logs, 'catalog_disk_bytes' if physical else 'xtream_items',
                                  None if physical else 2*BATCH+1, 1_000_000 if physical else 2*BATCH)

    def test_bulk_rollback_deduplication_and_scoped_fallback(self):
        f = self.provider
        f.answers['get_vod_streams',''] = [
            dict(stream_id=i+1000, category_id='1', name='Only in invalid bulk') for i in range(BATCH+1)]
        f.answers['get_vod_streams','1'].append(f.answers['get_vod_streams','1'][0].copy())
        jobs = self.jobs()
        status = self.sync(jobs)
        self.assertTrue(status['ready'], status)
        rev, source = jobs.direct_source('owner')
        data = jobs.direct.vod_browse('owner', rev, source, 'movie')
        self.assertEqual([x['id'] for x in data['items']], ['1','2','3'])
        self.assertIn(('get_vod_streams','2'), f.calls)
        self.assertEqual(status['counts']['movies'], 3)
        with jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_entries').fetchone()[0],9)
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_sync_pages').fetchone()[0],3)

    def test_index_permissions_queries_and_removal(self):
        f = self.provider
        f.answers['get_vod_categories',''][1]['category_name'] = 'Adultos'
        f.answers['get_vod_streams',''][0].update(name='Árvore Azul',year='2025',rating=8)
        f.answers['get_vod_streams',''][1].update(name='B',year='2026',rating=9)
        jobs = self.jobs()
        self.assertTrue(self.sync(jobs)['ready'])
        rev, source = jobs.direct_source('owner')
        view = jobs.direct
        old_calls = f.calls.copy()
        opts = dict(parental_filter=True,adult_category_open=True)
        data = view.vod_browse('owner',rev,source,'movie',order='rating',**opts)
        self.assertEqual([i['id'] for i in data['items']], ['2','1'])
        self.assertEqual(data['catalog_total'], 2)
        self.assertEqual(view.vod_browse('owner',rev,source,'movie','2',**opts)['total'],1)
        self.assertEqual(view.vod_browse('owner',rev,source,'movie','2',query='Title',**opts)['total'],0)
        self.assertEqual(view.vod_browse('owner',rev,source,'movie',query='arvore',**opts)['total'],1)
        self.assertEqual(view.page('owner',rev,source,'movie','1',offset=1)['items'][0]['id'],'2')
        self.assertEqual(view.resolve_item('owner',rev,source,'movie','1','1')['name'],'Árvore Azul')
        self.assertEqual(old_calls, f.calls)
        rows = view.snapshot_lookup('owner',rev,'get_vod_streams',{})[1]
        with jobs.store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',('owner',))
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_entries').fetchone()[0],0)
        with self.assertRaises(ValueError):
            list(rows)

    def test_retry_forgets_partial_scoped_response_but_keeps_earlier_categories(self):
        f = self.provider
        f.answers['get_vod_categories',''][1].pop('stream_count')
        attempts = []

        class Dropped(GeneratedArray):
            def generate(self):
                yield b'['
                for index in range(BATCH+1000):
                    yield (('%s{"stream_id":%d,"category_id":"2","name":"Dropped"}') %
                          (',' if index else '', 9000+index)).encode()
                raise ConnectionResetError()

        @contextlib.contextmanager
        def flaky(url):
            params = parse_qs(urlsplit(url).query)
            if params.get('action') == ['get_vod_streams'] and params.get('category_id') == ['2']:
                attempts.append(1)
                if len(attempts) == 1:
                    yield Dropped(0)
                    return
            with f.open(url) as stream:
                yield stream

        jobs = self.jobs(flaky)
        status = self.sync(jobs)
        self.assertTrue(status['ready'],status)
        self.assertEqual(len(attempts),2)
        self.assertEqual(status['counts']['movies'],3)
        self.assertEqual(f.calls.count(('get_vod_streams','1')),1)
        rev,source = jobs.direct_source('owner')
        rows = jobs.direct.vod_browse('owner',rev,source,'movie')['items']
        self.assertEqual([r['id'] for r in rows],['1','2','3'])

    def test_oversized_optional_bulk_falls_back_without_publishing_a_prefix(self):
        f = self.provider
        ceiling = 420
        f.answers['get_vod_streams',''] = [
            dict(stream_id=i+1000, category_id='1', name='Only in bulk') for i in range(20)]
        with patch.dict(os.environ,WV_CATALOG_XTREAM_MAX_RESPONSE_BYTES=str(ceiling)):
            with self.assertLogs('whovision.catalog') as logs:
                status = self.sync(self.jobs())
        self.assert_limit(logs,'xtream_response_bytes',None,ceiling)
        self.assertTrue(status['ready'],status)
        self.assertEqual(status['counts']['movies'],3)
        self.assertIn(('get_vod_streams','2'),f.calls)

    def test_alias_counts_and_retirement_of_a_replaced_index(self):
        f = self.provider
        f.answers['get_live_categories',''][1]['stream_count'] = 2
        f.answers['get_live_streams',''][0]['category_ids'] = ['1','2']
        jobs = self.jobs()
        self.assertTrue(self.sync(jobs)['ready'])
        old, source = jobs.direct_source('owner')
        summary = jobs.direct.snapshot_summary('owner',old)
        self.assertEqual(summary['counts']['live'],3)
        self.assertEqual(summary['categories']['live']['2']['count'],2)
        old_rows = jobs.direct.snapshot_lookup('owner',old,'get_live_streams',{'category_id':'2'})[1]
        self.assertEqual([r['stream_id'] for r in old_rows],['1','3'])
        self.assertTrue(self.sync(jobs)['ready'])
        rev = jobs.direct_source('owner')[0]
        self.assertNotEqual(old,rev)
        self.assertIsNone(jobs.direct.snapshot_summary('owner',old))
        self.assertEqual(jobs.direct.page('owner',rev,source,'live','2',offset=1,limit=1)['items'][0]['id'],'3')
        with jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_collections').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_entries').fetchone()[0],10)
        with self.assertRaises(ValueError):
            list(old_rows)

    def test_clone_reads_last_row_after_donor_deletion_and_cleans_orphans(self):
        jobs = self.jobs()
        first = jobs.add_playlist('donor','List A',self.url)['playlist']
        other = jobs.add_playlist('reader','List B',self.url)['playlist']
        with patch('xtream_sync.sync_request_gap', return_value=0):
            self.assertTrue(jobs.process_one())
            self.assertTrue(jobs.process_one())
        jobs.remove_playlist('donor',first)
        revision, source = jobs.direct_source(other)
        self.assertEqual(jobs.direct.resolve_item(other,revision,source,'movie','2','3')['id'],'3')
        self.assertEqual(len(self.provider.calls), 7)
        with jobs.store.connect() as db:
            db.execute("INSERT INTO xtream_collections(owner,revision) VALUES ('x','unfinished')")
        jobs.recover()
        with jobs.store.connect() as db:
            self.assertEqual([row[0] for row in db.execute('SELECT owner FROM xtream_collections')],[other])

    def test_lost_batch_rolls_back_publication_and_keeps_active_index(self):
        import catalog_jobs
        jobs = self.jobs()
        self.assertTrue(self.sync(jobs)['ready'])
        old, source = jobs.direct_source('owner')
        publish = catalog_jobs.save_snapshot

        def lose_batch(db,owner,revision,staged):
            db.execute("DELETE FROM xtream_entries WHERE collection=? AND kind='movie'",(staged.stage.id,))
            publish(db,owner,revision,staged)

        with patch('catalog_jobs.save_snapshot',side_effect=lose_batch):
            failed = self.sync(jobs)
        self.assertEqual(failed['error_code'],'incomplete')
        self.assertEqual(jobs.direct_source('owner')[0],old)
        self.assertEqual(jobs.direct.vod_browse('owner',old,source,'movie')['total'],3)
        with jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_entries').fetchone()[0],9)

    def test_time_budget_and_compressed_xtream_expansion(self):
        with patch.dict(os.environ,WV_CATALOG_SYNC_SECONDS='1'):
            with self.assertLogs('whovision.catalog') as logs, self.assertRaises(CatalogSyncError) as error:
                self.provider.run()
        self.assertEqual(error.exception.code,'temporary')
        self.assert_limit(logs,'xtream_sync_seconds',None,1)
        body = gzip.compress(b'[{"name":"' + b'x'*5000 + b'"}]')
        stream = CatalogEncodingReader(io.BytesIO(body),'gzip',max_bytes=1024,max_line=65536,stage='xtream')
        with self.assertLogs('whovision.catalog') as logs, self.assertRaises(CatalogLimitError):
            list(iter_objects(stream,1024,2048))
        self.assert_limit(logs,'xtream_bytes',1025,1024)
