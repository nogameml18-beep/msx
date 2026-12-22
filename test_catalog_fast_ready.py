"""Fast partial metadata must not become an entitlement or a playback grant."""
import contextlib
import io
import json
import tempfile
import threading
import unittest
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch
from catalog_jobs import CatalogJobs
from test_xtream_sync import Fixture

URL='http://example.invalid/get.php?username=fixture&password=secret&type=m3u_plus&output=mpegts'
M3U=lambda title: ('#EXTM3U\n#EXTINF:-1 group-title="Cinema",'+title+'\nhttps://example.invalid/movie/fixture/secret/1.mp4\n').encode()

class FastReadyTests(unittest.TestCase):
    def test_non_adult_vod_preview_precedes_slow_live_index(self):
        fixture=Fixture(); held=threading.Event(); release=threading.Event()
        fixture.answers['get_vod_categories','']=[dict(category_id='9',category_name='Adultos',stream_count=45),dict(category_id='1',category_name='Cinema',stream_count=1)]
        fixture.answers['get_vod_streams','']=[dict(stream_id=i,category_id='9',name='Restrito '+str(i)) for i in range(1,46)]+[dict(stream_id=46,category_id='1',name='Filme permitido')]
        @contextlib.contextmanager
        def opener(url):
            q=parse_qs(urlsplit(url).query)
            if q.get('action')==['get_live_categories']:
                held.set();release.wait(8)
            with fixture.open(url) as r:yield r
        with tempfile.TemporaryDirectory() as d:
            jobs=CatalogJobs(d+'/db.sqlite',opener=opener,complete_xtream=True)
            job=jobs.enqueue('owner',URL)
            with patch('xtream_sync.sync_request_gap',return_value=0):
                worker=threading.Thread(target=jobs.process_one,daemon=True);worker.start()
                try:
                    self.assertTrue(held.wait(5))
                    partial=jobs.bootstrap_snapshot('owner')
                    self.assertIsNotNone(partial)
                    self.assertEqual(partial['items']['movie'][0]['name'],'Filme permitido')
                    self.assertNotIn('Restrito',json.dumps(partial))
                    self.assertFalse(jobs.status('owner',job['id'],progress_detail=True)['ready'])
                    self.assertIsNone(jobs.direct_source('owner'))
                finally:release.set();worker.join(8)
            self.assertTrue(jobs.status('owner',job['id'],progress_detail=True)['ready'])

    def test_admin_replace_running_job_invalidates_partial_without_mixing(self):
        with tempfile.TemporaryDirectory() as d:
            held=threading.Event();release=threading.Event()
            first=M3U('Filme A'); second=M3U('Filme B')
            class Stream(io.BytesIO):
                def readline(self,*args):
                    if self.tell()==len(first):held.set();release.wait(8)
                    return super().readline(*args)
            @contextlib.contextmanager
            def opener(url):
                yield Stream(first) if 'first' in url else io.BytesIO(second)
            jobs=CatalogJobs(d+'/db.sqlite',opener=opener,complete_xtream=True)
            a=jobs.enqueue('owner','https://example.invalid/first')
            worker=threading.Thread(target=jobs.process_one,daemon=True);worker.start()
            try:
                self.assertTrue(held.wait(5)); preview=jobs.bootstrap_snapshot('owner')
                self.assertEqual(preview['items']['movie'][0]['name'],'Filme A')
                with self.assertRaises(ValueError):jobs.enqueue('owner','https://example.invalid/first',replace_pending=True)
                b=jobs.enqueue('owner','https://example.invalid/second',replace_pending=True)
                self.assertIsNone(jobs.bootstrap_snapshot('owner'))
                self.assertNotEqual(a['id'],b['id'])
            finally:release.set();worker.join(8)
            self.assertTrue(jobs.process_one())
            self.assertTrue(jobs.status('owner',b['id'],progress_detail=True)['ready'])
            self.assertEqual(jobs.status('owner',a['id'],progress_detail=True)['error_code'],'superseded')
            self.assertEqual(jobs.store.summary('owner')['count'],1)

class FastReadyApiTests(unittest.TestCase):
    def test_status_bearer_only_and_no_cache_after_removal(self):
        import test_catalog_api, server, http.client, time
        from urllib.parse import urlencode
        harness=test_catalog_api.ApiTests();harness.setUp();self.addCleanup(harness.tearDown)
        _,device,_=harness.post('/api/device/register',{})
        with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        def get(token=None):
            conn=http.client.HTTPConnection('127.0.0.1',harness.http.server_port,timeout=4)
            try:
                conn.request('GET','/api/msx/status?'+urlencode({'mac':device['mac']}),headers={'Authorization':'Bearer '+token} if token else {})
                r=conn.getresponse();return r.status,json.loads(r.read()),r.getheader('Cache-Control','')
            finally:conn.close()
        self.assertEqual(get()[0],401)
        _,other,_=harness.post('/api/device/register',{})
        self.assertEqual(get(other['token'])[0],401)
        self.assertEqual(get(device['token'])[1]['status'],'empty')
        catalog=server.CATALOG_V3
        job=catalog.enqueue(device['code'],'https://example.invalid/test.m3u')
        self.assertEqual(get(device['token'])[1]['status'],'validating')
        held=threading.Event();release=threading.Event();first=M3U('Título parcial')
        class Stream(io.BytesIO):
            def readline(self,*args):
                if self.tell()==len(first):held.set();release.wait(8)
                return super().readline(*args)
        @contextlib.contextmanager
        def opened(_url):yield Stream(first)
        catalog.opener=opened
        worker=threading.Thread(target=catalog.process_one,daemon=True);worker.start()
        try:
            self.assertTrue(held.wait(5))
            code,partial,headers=get(device['token']);self.assertEqual(code,200)
            self.assertEqual(partial['status'],'ready_partial');self.assertGreater(partial['items_count'],0)
            self.assertEqual(partial['playlist_rev'],catalog.bootstrap_snapshot(device['code'])['sync_revision'])
            self.assertEqual(get(other['token'])[0],401)
        finally:release.set();worker.join(8)
        status,payload,cache=get(device['token']);self.assertEqual(status,200);self.assertEqual(payload['status'],'ready_complete');self.assertIn('no-store',cache);self.assertIn('no-cache',cache)
        self.assertTrue(payload['playlist_rev']);self.assertGreater(payload['items_count'],0)
        catalog.remove_playlist(device['code'],device['code'])
        empty=get(device['token'])[1];self.assertEqual(empty['status'],'empty');self.assertNotEqual(empty['playlist_rev'],payload['playlist_rev'])

class FastSourceStrategyTests(unittest.TestCase):
    def test_large_uncounted_category_catalog_uses_authorized_m3u_not_hundreds_of_requests(self):
        fixture=Fixture();fixture.answers['get_vod_categories','']=[{'category_id':str(i),'category_name':'Cinema '+str(i)} for i in range(40)]
        calls=[]
        @contextlib.contextmanager
        def opener(url):
            parsed=urlsplit(url);calls.append((parsed.path,parse_qs(parsed.query).get('action',[''])[0]))
            if parsed.path=='/get.php':
                self.assertEqual(url,URL)
                yield io.BytesIO(M3U('Filme M3U real'))
            else:
                with fixture.open(url) as r:yield r
        with tempfile.TemporaryDirectory() as d:
            jobs=CatalogJobs(d+'/db.sqlite',opener=opener,complete_xtream=True)
            job=jobs.enqueue('owner',URL)
            with patch('xtream_sync.sync_request_gap',return_value=0):jobs.process_one()
            status=jobs.status('owner',job['id'],progress_detail=True)
            self.assertTrue(status['ready'],status)
            self.assertEqual(calls,[('/player_api.php',''),('/player_api.php','get_vod_categories'),('/get.php','')])
            self.assertEqual(jobs.store.summary('owner')['count'],1)

    def test_m3u_header_requires_exact_signature(self):
        from catalog_store import iter_m3u
        with self.assertRaises(ValueError):list(iter_m3u(io.BytesIO(M3U('A').replace(b'#EXTM3U',b'#EXTM3UINVALID'))))
        self.assertEqual(len(list(iter_m3u(io.BytesIO(M3U('A').replace(b'#EXTM3U',b'\xef\xbb\xbf#EXTM3U'))))),1)
