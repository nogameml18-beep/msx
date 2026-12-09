"""Exercise the actual HLS HTTP handler using only synthetic private fixtures."""
import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch,Mock
from urllib.parse import urlsplit
import cinema_homologation as h
import hls_http_transport as media
import server

class Reply(io.BytesIO):
    def __init__(self,data,kind):
        super().__init__(data)
        self.status=200
        self.headers={'Content-Length':str(len(data)),'Content-Type':kind}
    def getheader(self,key,default=None):return self.headers.get(key,default)

class HlsEndpointTests(unittest.TestCase):
    def test_manifest_segment_revocation_and_host_boundary(self):
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            catalog=Mock()
            catalog.selected_owner.return_value='fixture-owner'
            catalog.direct_source.return_value=('revision',{'fixture':True})
            catalog.direct.playback.return_value='http://provider.invalid/movie/test/fake/1.m3u8'
            catalog.direct.view_ticket_for_play.return_value='fixture-view'
            env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','WV_HTTP_HLS_PILOT':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
            stack.enter_context(patch.dict(os.environ,env))
            sessions=media.HlsSessions()
            stack.enter_context(patch.multiple(server,DB=Path(tmp)/'legacy.sqlite3',RAILWAY=True,PUBLIC='',PUBLIC_ORIGINS={h.SHORT_HOST:h.SHORT_ORIGIN,'app.whovision.online':'https://app.whovision.online'},HLS_PILOT=sessions,CATALOG_V3=catalog))
            server.init()
            token='fixture-hls-device-token';now=int(time.time())
            with server.connect() as c:
                c.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES(?,?,?,?)',('HLSFIXTURE',server.digest(token),now+3600,now))
            @contextlib.contextmanager
            def upstream(url,header):
                self.assertIsNone(header)
                if url==catalog.direct.playback.return_value:
                    yield Reply(b'#EXTM3U\n#EXTINF:4,\nsegment.ts?secret=fixture\n#EXT-X-ENDLIST\n','application/vnd.apple.mpegurl'),url
                elif url=='http://provider.invalid/movie/test/fake/segment.ts?secret=fixture':
                    yield Reply(b'synthetic-segment','video/mp2t'),url
                else:raise AssertionError('Unexpected source')
            opened=stack.enter_context(patch.object(media,'upstream',side_effect=upstream))
            listener=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=listener.serve_forever,daemon=True);thread.start()
            stack.callback(listener.server_close);stack.callback(thread.join,2);stack.callback(listener.shutdown)
            def req(path,host=h.SHORT_HOST,headers=None,data=None):
                conn=http.client.HTTPConnection('127.0.0.1',listener.server_port,timeout=5)
                try:
                    hdr={'Host':host,**(headers or {})}
                    if data is not None:hdr['Content-Type']='application/json'
                    conn.request('POST' if data is not None else 'GET',path,body=json.dumps(data) if data is not None else None,headers=hdr)
                    reply=conn.getresponse()
                    return reply.status,reply.read(),dict(reply.getheaders())
                finally:conn.close()
            def issue():
                status,body,_=req('/api/device/xtream/play',data={'token':token,'version':'revision','item_token':'fixture-item','category':'1','relay_hls':True})
                self.assertEqual(status,200)
                self.assertNotIn(b'provider.invalid',body)
                return urlsplit(json.loads(body)['url']).path
            path=issue()
            self.assertTrue(path.startswith(media.PREFIX))
            self.assertEqual(req(path,host='app.whovision.online')[0],404)
            self.assertEqual(req(path,headers={'Origin':'https://other.invalid'})[0],403)
            self.assertEqual(req(path+'?url=http://other.invalid')[0],400)
            self.assertEqual(req(path,headers={'Range':'bytes=0-3'})[0],416)
            opened.assert_not_called()
            status,body,hdr=req(path)
            self.assertEqual(status,200)
            self.assertNotIn(b'provider.invalid',body)
            self.assertNotIn(b'secret=fixture',body)
            self.assertIn('no-store',hdr['Cache-Control'])
            segment=next(line for line in body.decode().splitlines() if line.startswith(media.PREFIX))
            status,body,hdr=req(segment)
            self.assertEqual((status,body),(200,b'synthetic-segment'))
            self.assertEqual(hdr['Content-Type'],'video/mp2t')
            self.assertIn('no-store',hdr['Cache-Control'])
            with server.connect() as c:c.execute('UPDATE devices SET blocked=1 WHERE code=?',('HLSFIXTURE',))
            self.assertEqual(req(segment)[0],403)
            with server.connect() as c:c.execute('UPDATE devices SET blocked=0 WHERE code=?',('HLSFIXTURE',))
            catalog.direct_source.return_value=('changed',{'fixture':True})
            self.assertEqual(req(segment)[0],403)
            catalog.direct_source.return_value=('revision',{'fixture':True})
            second=issue()
            self.assertNotEqual(second,path)
            self.assertEqual(req(segment)[0],403)
            self.assertEqual(req(second)[0],200)
            with patch.dict(os.environ,{'WV_HTTP_HLS_PILOT':'0'}):
                self.assertEqual(req(second)[0],404)
            self.assertEqual(sessions.inflight,0)
            self.assertEqual(opened.call_count,3)
            print('WV_HLS_RELAY_ENDPOINT PASS',flush=True)

if __name__=='__main__':unittest.main()
