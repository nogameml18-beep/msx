"""Fast production import paths retain the original validation and full publication."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urljoin, urlsplit

from catalog_store import CatalogStore, clean_provider_text, provider_url, iter_m3u, classify
from catalog_jobs import CatalogJobs
from test_xtream_sync import Fixture


class FastM3UParsingTests(unittest.TestCase):
    def reference(self, raw, source=None, limit=4000):
        import re
        value=clean_provider_text(raw)
        if not value or len(value)>limit or re.search(r'[\s\x00-\x1f\\]',value):
            return ''
        try:
            if source and not value.startswith(('http://','https://')):
                value=urljoin(source,value)
            u=urlsplit(value);port=u.port
            if len(value)<=limit and u.scheme in ('http','https') and u.hostname and not u.username and not u.password and port!=0:
                return value
        except ValueError:
            pass
        return ''

    def test_fast_url_path_matches_standard_parser(self):
        # Public URL strings only: no provider requests are made.
        values=[
            'http://origin.example/movie/account/42.mp4?token=local%2Fvalue#x',
            'https://ORIGIN.example:443/series/Episode01.mp4', 'http://origin.example:00080/live/a',
            'https://origin.example:65535/live/a', 'http://origin.example',
            'http://origin.example?type=movie', 'https://origin.example#movie',
            'http://origin.example/movie/?', 'http://origin.example/movie/#',
            'http://origin.example:0/a','http://origin.example:65536/a',
            'http://origin.example:port/a','http://origin.example:80extra/a',
            'http://user:pass@origin.example/movie/a','http://@origin.example/movie/a',
            'http://[2001:db8::1]:8080/movie/a','http://[::1/a',
            'https://münchen.example/filme/á.mp4','http://origin.example/path#\tbad',
            'http://origin.example/a\\b','http://origin.example/space name',
            'HTTPS://origin.example/live/a','/movie/1.mp4','relative/1.mp4',
            '//cdn.example/series/13.mp4','https://a.example/movie/1.mp4\u200b',
        ]
        for source in (None,'https://origin.example/relative/list.m3u'):
            for raw in values:
                with self.subTest(raw=raw,source=source):
                    expected=self.reference(raw,source)
                    self.assertEqual(provider_url(raw,source),expected)
                    if expected:
                        playlist=('#EXTM3U\n#EXTINF:-1 group-title="Cinema",Título\n'+raw+'\n').encode()
                        row=list(iter_m3u(io.BytesIO(playlist),source_url=source))[0]
                        self.assertEqual(row[7],expected)
                        self.assertEqual(row[1],classify('Cinema','Título',expected))

    def test_utf8_relative_metadata_and_private_cover_are_preserved(self):
        raw=b"""#EXTM3U x-tvg-url="guide.xml"
#EXTINF:-1 tvg-id="id1" tvg-logo="https://cdn.example:443/images/1.jpg" tvg-name="Programa" group-title="Cinema" year="2025",Film
https://origin.example/movie/account/1.mp4?token=demo
#EXTINF:-1 tvg-logo="https://origin.example/images/2.jpg?token=private" group-title="Series" season-number="1" episode-number="2" series-title="Serie",Serie S01E02
/series/account/2.mp4?token=demo
#EXTINF:-1 tvg-logo="https://cdn.example:443" group-title="Cinema",Empty path
https://origin.example/movie/account/3.mp4
"""
        with tempfile.TemporaryDirectory() as root:
            db=CatalogStore(os.path.join(root,'catalog.sqlite'))
            result=db.import_stream('device',io.BytesIO(raw),scope='https://origin.example:443',
                                    source_url='https://origin.example/catalog/index.m3u')
            self.assertEqual(result['count'],3)
            self.assertEqual(db.playback_url('device',result['version'],2),
                             'https://origin.example/series/account/2.mp4?token=demo')
            with db.connect() as connection:
                metadata=connection.execute('SELECT logo FROM shared_metadata ORDER BY id').fetchall()
                self.assertEqual([r[0] for r in metadata],['https://cdn.example:443/images/1.jpg','','https://cdn.example:443'])
                item=connection.execute('SELECT private_logo FROM catalog_items WHERE seq=2').fetchone()
                self.assertEqual(item[0],'https://origin.example/images/2.jpg?token=private')


class ExpensiveXtreamStrategyTests(unittest.TestCase):
    URL='https://origin.example/get.php?username=fixture&password=private&type=m3u_plus&output=mpegts'
    PAYLOAD=(b'#EXTM3U\n#EXTINF:-1 group-title="Cinema",Filme real\n'
             b'https://origin.example/movie/fixture/private/1.mp4\n')

    def run_job(self, fixture, route, *, earlier=False):
        calls=[];old_revision=None
        @contextlib.contextmanager
        def opener(url):
            parsed=urlsplit(url);params=parse_qs(parsed.query)
            calls.append((parsed.path,params.get('action',[''])[0],params.get('category_id',[''])[0]))
            if parsed.path=='/get.php':
                self.assertEqual(url,self.URL)
                if earlier:
                    self.assertEqual(jobs.store.summary('device')['version'],old_revision)
                    self.assertNotEqual(jobs.store.summary('device')['count'],0)
                yield io.BytesIO(self.PAYLOAD)
            else:
                with fixture.open(url) as response:yield response
        with tempfile.TemporaryDirectory() as root:
            jobs=CatalogJobs(os.path.join(root,'catalog.sqlite'),opener=opener,complete_xtream=True)
            if earlier:
                old_revision=jobs.store.import_stream('device',io.BytesIO(self.PAYLOAD))['version']
            job=jobs.enqueue('device',self.URL)
            with patch('xtream_sync.sync_request_gap',return_value=0):
                self.assertTrue(jobs.process_one())
            self.assertTrue(jobs.status('device',job['id'],progress_detail=True)['ready'])
            self.assertEqual(jobs.store.summary('device')['count'],1)
            self.assertIsNone(jobs.direct_source('device'))
            with jobs.store.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM xtream_collections').fetchone()[0],0)
            self.assertEqual(calls[-1],('/get.php','',''))
            self.assertNotIn(route,[call[1] for call in calls if call[2]])
        return calls

    def test_large_later_kind_switches_to_single_authorized_m3u(self):
        fixture=Fixture()
        fixture.answers['get_live_categories','']=[
            {'category_id':str(i),'category_name':'Canal '+str(i)} for i in range(1,51)]
        for i in range(1,51):
            fixture.answers['get_live_streams',str(i)]=[
                {'stream_id':i,'category_id':str(i),'name':'Canal '+str(i)}]
        calls=self.run_job(fixture,'get_live_streams')
        self.assertIn(('/player_api.php','get_live_categories',''),calls)

    def test_existing_catalog_allows_fast_path_without_retiring_old_stage_early(self):
        fixture=Fixture()
        fixture.answers['get_live_categories','']=[
            {'category_id':str(i),'category_name':'Canal '+str(i)} for i in range(1,51)]
        for i in range(1,51):
            fixture.answers['get_live_streams',str(i)]=[
                {'stream_id':i,'category_id':str(i),'name':'Canal '+str(i)}]
        self.run_job(fixture,'get_live_streams',earlier=True)


    def test_bulk_mismatch_over_many_known_categories_uses_original_m3u(self):
        fixture=Fixture()
        fixture.answers['get_vod_categories','']=[
            {'category_id':str(i),'category_name':'Cinema '+str(i),'stream_count':1} for i in range(1,31)]
        fixture.answers['get_vod_streams','']=[
            {'stream_id':1,'category_id':'1','name':'Incomplete bulk'}]
        for i in range(1,31):
            fixture.answers['get_vod_streams',str(i)]=[
                {'stream_id':i,'category_id':str(i),'name':'Filme '+str(i)}]
        calls=self.run_job(fixture,'get_vod_streams')
        self.assertIn(('/player_api.php','get_vod_streams',''),calls)

    def test_nonexplicit_xtream_preserves_scoped_authoritative_rows(self):
        fixture=Fixture()
        fixture.answers['get_vod_categories','']=[
            {'category_id':str(i),'category_name':'Cinema '+str(i)} for i in range(1,31)]
        for i in range(1,31):
            fixture.answers['get_vod_streams',str(i)]=[
                {'stream_id':i,'category_id':str(i),'name':'Filme '+str(i)}]
        prepared=fixture.run()
        try:
            self.assertEqual(prepared.counts['movie'],30)
            self.assertEqual(sum(action=='get_vod_streams' and bool(category) for action,category in fixture.calls),30)
        finally:prepared.stage.close()

    def test_success_timing_log_contains_only_redacted_numeric_diagnostics(self):
        with tempfile.TemporaryDirectory() as root:
            @contextlib.contextmanager
            def opener(_url):
                yield io.BytesIO(self.PAYLOAD)
            jobs=CatalogJobs(os.path.join(root,'catalog.sqlite'),opener=opener)
            job=jobs.enqueue('private-device','https://origin.example/list.m3u?token=secret-value')
            log=io.StringIO()
            with contextlib.redirect_stdout(log):
                self.assertTrue(jobs.process_one())
            events=[json.loads(line) for line in log.getvalue().splitlines()]
            event=next(e for e in events if e.get('event')=='catalog_sync_complete')
            self.assertEqual(event['items'],1)
            self.assertEqual(event['wire_bytes'],len(self.PAYLOAD))
            self.assertEqual(event['route'],'m3u')
            self.assertEqual(set(event),{'event','level','route','items','elapsed_ms','queue_wait_ms',
                'wire_bytes','cooldown_ms','strategy_ms','connect_ms','read_parse_ms','staging_ms','verify_publish_ms'})
            self.assertTrue(all(type(value) is int and value>=0 for key,value in event.items()
                                if key not in ('event','level','route')))
            for private in ('secret-value','origin.example','private','private-device',job['id']):
                self.assertNotIn(private,log.getvalue())

    def test_compressed_import_timing_reports_wire_bytes_not_expanded(self):
        import gzip
        from catalog_stream_encoding import CatalogEncodingReader
        clear=self.PAYLOAD+(
            b'#EXTINF:-1 group-title="Cinema",Outro filme\n'
            b'https://origin.example/movie/fixture/private/2.mp4\n')*25
        compressed=gzip.compress(clear)
        with tempfile.TemporaryDirectory() as root:
            @contextlib.contextmanager
            def opener(_url):
                yield CatalogEncodingReader(io.BytesIO(compressed),'gzip',expected=len(compressed),
                                            max_bytes=10000,max_line=1000)
            jobs=CatalogJobs(os.path.join(root,'catalog.sqlite'),opener=opener)
            job=jobs.enqueue('device','https://origin.example/compressed.m3u')
            out=io.StringIO()
            with contextlib.redirect_stdout(out):
                jobs.process_one()
            self.assertTrue(jobs.status('device',job['id'],progress_detail=True)['ready'])
            event=next(json.loads(line) for line in out.getvalue().splitlines()
                       if '"event":"catalog_sync_complete"' in line)
            self.assertEqual(event['items'],26)
            self.assertEqual(event['wire_bytes'],len(compressed))
            self.assertLess(event['wire_bytes'],len(clear))

    def test_legacy_preview_counts_advance_without_rewriting_full_rail(self):
        import threading
        from test_catalog_full_import_progress import GeneratedM3U
        from catalog_store import BATCH
        entered,release=threading.Event(),threading.Event()
        generated=GeneratedM3U(BATCH+1,entered,release)
        with tempfile.TemporaryDirectory() as root:
            @contextlib.contextmanager
            def opener(_url):
                yield generated
            jobs=CatalogJobs(os.path.join(root,'catalog.sqlite'),opener=opener)
            job=jobs.enqueue('device','https://origin.example/list.m3u')
            worker=threading.Thread(target=jobs.process_one)
            worker.start()
            try:
                self.assertTrue(entered.wait(10))
                snapshot=jobs.bootstrap_snapshot('device')
                self.assertIsNotNone(snapshot)
                self.assertEqual(sum(snapshot['counts'][k] for k in ('live','movies','series')),BATCH)
                self.assertFalse(jobs.status('device',job['id'],progress_detail=True)['ready'])
                with jobs.store.connect() as db:
                    stored=json.loads(db.execute('SELECT payload FROM catalog_import_bootstrap WHERE job=?',(job['id'],)).fetchone()[0])
                self.assertLess(sum(stored['counts'][k] for k in ('live','movies','series')),BATCH)
            finally:
                release.set();worker.join(12)
            self.assertFalse(worker.is_alive())
            self.assertTrue(jobs.status('device',job['id'],progress_detail=True)['ready'])
