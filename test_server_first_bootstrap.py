"""The staged Home preview is available only behind the existing device session."""
import contextlib
import http.client
import json
import io
import threading
import time
import unittest
from unittest.mock import patch

import server
import test_catalog_api


class ServerFirstBootstrapTests(unittest.TestCase):
    def setUp(self):
        harness=test_catalog_api.ApiTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        self.post=harness.post
        self.port=harness.http.server_port
        status,self.device,_=self.post('/api/device/register',{})
        self.assertEqual(status,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time())+3600,self.device['code']))
        self.catalog=server.CATALOG_V3
        self.preview=dict(sync_id='job',sync_revision='staging',
                          counts=dict(live=0,movies=1,series=0,categories=1),
                          categories={'movie':[{'id':'drama','name':'Drama'}],'series':[]},
                          items={'movie':[{'name':'Título da lista','category':'Drama','kind':'movie'}],'series':[]})

    def request(self, **extra):
        return self.post('/api/device/status',dict(token=self.device['token'],**extra))

    def test_preview_does_not_become_playable_or_replace_published_revision(self):
        with patch.object(self.catalog,'bootstrap_snapshot',return_value=self.preview,create=True) as preview:
            result,partial,_=self.request(entry_diagnostics=True,bootstrap_preview=True)
            self.assertEqual(result,200)
            self.assertEqual(partial['bootstrap_snapshot'],self.preview)
            self.assertNotEqual(partial['revision'],self.preview['sync_revision'])
            self.assertFalse(partial.get('catalog_v3'))
            self.assertNotIn('bootstrap_ready_revision',partial)
            self.assertEqual(preview.call_args.args,(self.device['code'],))
            self.assertIn('db',preview.call_args.kwargs)
            self.assertNotIn('bootstrap_snapshot',self.request(entry_diagnostics=True)[1])
            self.assertNotIn('bootstrap_snapshot',self.request(bootstrap_preview=True)[1])
            self.catalog.enqueue(self.device['code'],'https://example.invalid/published.m3u')
            self.assertTrue(self.catalog.process_one())
            published=self.request(entry_diagnostics=True,bootstrap_preview=True)[1]
            self.assertTrue(published['catalog_v3'])
            self.assertTrue(published['revision'])
            self.assertEqual(published['bootstrap_ready_revision'],published['revision'])
            self.assertNotIn('bootstrap_snapshot',published)
            self.assertEqual(preview.call_count,1)

    def test_real_stream_publishes_partial_manifest_before_final_revision(self):
        first=b'#EXTM3U\n#EXTINF:-1 group-title="Cinema | Drama",Filme real\nhttps://example.invalid/movie/fixture/hidden/1.mp4\n'
        second=b'#EXTINF:-1 group-title="Series",Serie S01E01\nhttps://example.invalid/series/fixture/hidden/2.mp4\n'
        staged=threading.Event()
        resume=threading.Event()
        class Stream(io.BytesIO):
            def readline(self,*args):
                if self.tell()==len(first):
                    staged.set()
                    if not resume.wait(8):
                        raise TimeoutError('fixture blocked')
                return super().readline(*args)
        @contextlib.contextmanager
        def opened(_url):
            yield Stream(first+second)
        self.catalog.opener=opened
        queued=self.catalog.add_playlist(self.device['code'],'Lista parcial','https://example.invalid/test.m3u')
        results=[]
        worker=threading.Thread(target=lambda:results.append(self.catalog.process_one()),daemon=True)
        worker.start()
        try:
            self.assertTrue(staged.wait(5))
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)) as conn:
                conn.request('POST','/api/device/status',
                             body=json.dumps(dict(token=self.device['token'],entry_diagnostics=True,bootstrap_preview=True)),
                             headers={'Content-Type':'application/json'})
                response=conn.getresponse()
                self.assertEqual(response.status,200)
                self.assertIn('no-store',response.getheader('Cache-Control',''))
                body=json.loads(response.read())
            self.assertEqual(body['status'],'active')
            self.assertEqual(body['catalog_state'],'loading')
            self.assertEqual(body['bootstrap_snapshot']['sync_id'],queued['id'])
            self.assertTrue(body['bootstrap_snapshot']['partial'])
            self.assertEqual(body['bootstrap_snapshot']['items']['movie'][0]['name'],'Filme real')
            self.assertNotIn('example.invalid',str(body['bootstrap_snapshot']))
            self.assertNotIn('bootstrap_ready_revision',body)
        finally:
            resume.set();worker.join(8)
        self.assertEqual(results,[True])
        code,body,_=self.request(entry_diagnostics=True,bootstrap_preview=True)
        self.assertEqual(code,200)
        self.assertEqual(body['revision'],body['bootstrap_ready_revision'])
        self.assertNotIn('bootstrap_snapshot',body)

    def test_revoked_and_detached_devices_never_receive_preview(self):
        with patch.object(self.catalog,'bootstrap_snapshot',return_value=self.preview,create=True) as preview:
            code=self.device['code']
            with server.connect() as db:
                db.execute('UPDATE devices SET blocked=1 WHERE code=?',(code,))
            blocked=self.request(entry_diagnostics=True,bootstrap_preview=True)[1]
            self.assertEqual(blocked['status'],'blocked')
            self.assertNotIn('bootstrap_snapshot',blocked)
            with server.connect() as db:
                db.execute('UPDATE devices SET blocked=0 WHERE code=?',(code,))
            with self.catalog.store.connect() as db:
                db.execute('INSERT INTO device_playlist_choice VALUES (?,?)',(code,'!tv-detached'))
            detached=self.request(entry_diagnostics=True,bootstrap_preview=True)[1]
            self.assertTrue(detached['playlist_detached'])
            self.assertNotIn('bootstrap_snapshot',detached)
            denied,_,_=self.post('/api/device/status',{'token':'untrusted','entry_diagnostics':True,'bootstrap_preview':True})
            self.assertEqual(denied,401)
            preview.assert_not_called()


if __name__=='__main__':
    unittest.main()
