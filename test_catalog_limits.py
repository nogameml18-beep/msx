"""Catalogue limit diagnostics, atomic fallback and environment configuration."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from catalog_jobs import CatalogJobs
from catalog_store import iter_m3u
from catalog_stream_encoding import CatalogEncodingReader
from playlist_sync_http import catalog_sync
from test_xtream_sync import Fixture
from xtream_sync import CatalogSyncError, queued_refresh_source

M3U=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Filme A\nhttps://example.invalid/movie/fixture/secret/1.mp4\n#EXTINF:-1 group-title="Live",Canal B\nhttps://example.invalid/live/fixture/secret/2.ts\n'

class Limits(unittest.TestCase):
    def assert_limit(self, function, limit, current, ceiling):
        with self.assertLogs('whovision.catalog.limits','WARNING') as log:
            with self.assertRaises(ValueError):function()
        records=[json.loads(line.split('catalog_limit ',1)[1]) for line in log.output]
        self.assertEqual(records[-1]['limit'],limit)
        self.assertEqual(records[-1]['current'],current)
        self.assertEqual(records[-1]['ceiling'],ceiling)
        self.assertNotIn('secret',str(records))
        self.assertNotIn('example.invalid',str(records))

    def test_m3u_entry_limit_configurable_and_logged(self):
        with patch.dict(os.environ,{'WV_CATALOG_M3U_MAX_ITEMS':'1'}):
            self.assert_limit(lambda:list(iter_m3u(io.BytesIO(M3U))),'m3u_items',2,1)
        with patch.dict(os.environ,{'WV_CATALOG_M3U_MAX_ITEMS':'2'}):
            self.assertEqual(len(list(iter_m3u(io.BytesIO(M3U)))),2)

    def test_wire_and_parser_caps_are_explicit(self):
        self.assert_limit(lambda:CatalogEncodingReader(io.BytesIO(b'1234'),'gzip',expected=4,max_bytes=3,max_line=50),
                          'catalog_wire_bytes',4,3)
        self.assert_limit(lambda:list(iter_m3u(io.BytesIO(M3U),max_bytes=1)),'m3u_decoded_bytes',8,1)

    def test_xtream_caps_report_exact_limits(self):
        f=Fixture()
        self.assert_limit(lambda:f.run(max_items=2),'xtream_items',3,2)
        f=Fixture()
        with patch.dict(os.environ,{'WV_CATALOG_XTREAM_MAX_REQUESTS':'1'}):
            self.assert_limit(f.run,'xtream_requests',2,1)
        f=Fixture()
        with patch.dict(os.environ,{'WV_CATALOG_XTREAM_MAX_STAGED_BYTES':'1'}):
            with self.assertLogs('whovision.catalog.limits','WARNING') as log:
                with self.assertRaises(CatalogSyncError):f.run()
            record=json.loads(log.output[-1].split('catalog_limit ',1)[1])
            self.assertEqual(record['limit'],'xtream_staged_bytes')
            self.assertGreater(record['current'],record['ceiling'])
            self.assertEqual(record['ceiling'],1)

    def test_large_xtream_switches_to_authorized_m3u_once(self):
        provider=Fixture(); requests=[]
        @contextlib.contextmanager
        def opener(url, **kwargs):
            requests.append(url)
            if urlsplit(url).path=='/get.php':yield io.BytesIO(M3U+b'#EXTINF:-1 group-title="Live",Canal C\nhttps://example.invalid/live/fixture/secret/3.ts\n#EXTINF:-1 group-title="Live",Canal D\nhttps://example.invalid/live/fixture/secret/4.ts\n')
            else:
                with provider.open(url) as src:yield src
        with tempfile.TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.sqlite',opener=opener,complete_xtream=True)
            self.addCleanup(jobs.close)
            source=queued_refresh_source(provider.source)
            with patch.dict(os.environ,{'WV_CATALOG_XTREAM_MAX_ITEMS':'2','WV_CATALOG_SYNC_INTERVAL_MS':'350'}):
                jobs.enqueue('owner',source)
                with self.assertLogs('whovision.catalog.limits','WARNING') as log:
                    self.assertTrue(jobs.process_one())
                result=catalog_sync(jobs,'owner')
            self.assertEqual((result['state'],result['counts']['movies'],result['counts']['live']),('ready',1,3))
            self.assertIsNone(jobs.direct_source('owner'))
            self.assertEqual([url for url in requests if urlsplit(url).path=='/get.php'],[source])
            self.assertNotIn('secret',str(log.output))
            self.assertEqual(jobs.store.summary('owner')['count'],4)
            self.assertIn('xtream_items',str(log.output))

    def test_incomplete_m3u_fallback_preserves_previous_revision(self):
        provider=Fixture()
        @contextlib.contextmanager
        def opener(url, **kwargs):
            if urlsplit(url).path in ('/get.php','/old.m3u'):yield io.BytesIO(M3U)
            else:
                with provider.open(url) as src:yield src
        with tempfile.TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.sqlite',opener=opener,complete_xtream=True)
            self.addCleanup(jobs.close)
            jobs.enqueue('owner','https://example.invalid/old.m3u')
            self.assertTrue(jobs.process_one())
            old=catalog_sync(jobs,'owner')['sync_revision']
            with patch.dict(os.environ,{'WV_CATALOG_XTREAM_MAX_ITEMS':'2','WV_CATALOG_SYNC_INTERVAL_MS':'350'}):
                job=jobs.enqueue('owner',queued_refresh_source(provider.source))
                self.assertTrue(jobs.process_one())
            state=catalog_sync(jobs,'owner')
            self.assertEqual((state['state'],state['error_code']),('error','incomplete'))
            self.assertEqual(jobs.store.summary('owner')['version'],old)
            self.assertEqual(jobs.status('owner',job['id'],progress_detail=True)['error_code'],'incomplete')

    def test_disk_budget_keeps_distinct_structured_reason(self):
        from catalog_jobs import CatalogStoragePressure, MIN_FREE_BYTES
        with tempfile.TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.sqlite')
            with patch.object(jobs,'_catalog_storage_sample',return_value=(500,100,101,MIN_FREE_BYTES+1)):
                self.assert_limit(jobs.check_space,'catalog_disk_budget_bytes',101,100)
                with self.assertRaises(CatalogStoragePressure):jobs.check_space()

    @unittest.skipUnless(os.getenv('WV_SCALE_TEST')=='1','opt-in scale benchmark')
    def test_million_via_capacity_fallback_streams_whole_catalog(self):
        import time
        from test_catalog_store import Synthetic
        provider=Fixture(); n=1_100_000
        @contextlib.contextmanager
        def opener(url, **kwargs):
            if urlsplit(url).path=='/get.php':yield Synthetic(n)
            else:
                with provider.open(url) as src:yield src
        with tempfile.TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.sqlite',opener=opener,complete_xtream=True)
            t=time.monotonic()
            with patch.dict(os.environ,{'WV_CATALOG_XTREAM_MAX_ITEMS':'2','WV_CATALOG_M3U_MAX_ITEMS':'1200000','WV_CATALOG_DISK_MB':'2000','WV_CATALOG_SYNC_INTERVAL_MS':'350'}):
                jobs.enqueue('owner',queued_refresh_source(provider.source))
                self.assertTrue(jobs.process_one())
            ready=catalog_sync(jobs,'owner')
            self.assertEqual((ready['state'],jobs.store.summary('owner')['count']),('ready',n))
            self.assertEqual(sum(ready['counts'][k] for k in ('live','movies','series')),n)
            final=jobs.store.page('owner',after=n-60,limit=60,version=ready['sync_revision'])
            self.assertEqual(len(final['items']),60)
            self.assertIsNone(final['next'])
            print('Xtream capacity fallback: %s rows in %.2fs; db=%s bytes'%(n,time.monotonic()-t,os.path.getsize(jobs.store.path)))
