"""Real HTTP handler integration with a temporary DB and synthetic media bytes.
No live provider, no customer credentials, no external connections.
"""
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
from unittest.mock import patch, Mock
import cinema_homologation as h
import cinema_http_transport as media
import server

class RelayEndpointTests(unittest.TestCase):
    def test_authorized_range_and_denials(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            grants=media.PilotGrants()
            catalog=Mock()
            catalog.selected_owner.return_value='fixture-owner'
            catalog.direct_source.return_value=('revision',{'fixture':True})
            catalog.direct.playback.return_value='http://fixture.invalid/movie/user/fake/1.ts'
            catalog.direct.view_ticket_for_play.return_value='fixture-view'
            env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','WV_HTTP_TS_PILOT':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
            stack.enter_context(patch.dict(os.environ,env))
            stack.enter_context(patch.multiple(server,DB=Path(tmp)/'legacy.sqlite3',RAILWAY=True,PUBLIC='',PUBLIC_ORIGINS={h.SHORT_HOST:h.SHORT_ORIGIN,'app.whovision.online':'https://app.whovision.online'},TS_PILOT=grants,CATALOG_V3=catalog))
            server.init()
            token='fixture-device-token'
            now=int(time.time())
            with server.connect() as c:
                c.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES(?,?,?,?)',('FIXTURE',server.digest(token),now+3600,now))
            @contextlib.contextmanager
            def upstream(url,range_header):
                self.assertEqual(url,catalog.direct.playback.return_value)
                self.assertEqual(range_header,'bytes=0-3')
                class Reply(io.BytesIO):
                    def getheaders(self):return [('ETag','"fixture-origin-validator"')]
                yield Reply(b'test'),(0,3,4)
            open_mock=stack.enter_context(patch.object(media,'open_range',side_effect=upstream))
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
            path='/api/device/cinema-range.ts'
            status,body,_=req('/api/device/xtream/play',data={'token':token,'version':'revision','item_token':'fixture-item','category':'1','relay_ts':True})
            self.assertEqual(status,200,body)
            result=json.loads(body)
            self.assertEqual(result['url'],h.SHORT_ORIGIN+path)
            self.assertNotIn('fixture.invalid',body.decode())
            ticket=result['relay_ticket']
            headers={'Range':'bytes=0-3','X-WV-Media-Grant':ticket}
            self.assertEqual(req(path,host='app.whovision.online',headers=headers)[0],404)
            self.assertEqual(req(path)[0],403)
            self.assertEqual(req(path,headers={**headers,'Origin':'https://other.invalid'})[0],403)
            self.assertEqual(req(path,headers={**headers,'Range':'bytes=0-'})[0],416)
            self.assertEqual(req(path+'?url=http://other.invalid',headers=headers)[0],400)
            open_mock.assert_not_called()
            status,body,hdr=req(path,headers=headers)
            self.assertEqual((status,body),(206,b'test'))
            self.assertEqual(hdr['Content-Range'],'bytes 0-3/4')
            self.assertEqual(hdr['Cache-Control'],'private, no-store')
            self.assertRegex(hdr['ETag'],r'^"[a-f0-9]{64}"$')
            self.assertNotIn('fixture-origin-validator',hdr['ETag'])
            open_mock.assert_called_once()
            with server.connect() as c:c.execute('UPDATE devices SET blocked=1 WHERE code=?',('FIXTURE',))
            self.assertEqual(req(path,headers=headers)[0],403)
            with server.connect() as c:c.execute('UPDATE devices SET blocked=0 WHERE code=?',('FIXTURE',))
            catalog.direct_source.return_value=('changed',{'fixture':True})
            self.assertEqual(req(path,headers=headers)[0],403)
            open_mock.assert_called_once()
            with patch.dict(os.environ,{'WV_HTTP_TS_PILOT':'0'}):
                self.assertEqual(req(path,headers=headers)[0],404)
            self.assertEqual(grants.inflight,0)
            print('WV_TS_RELAY_ENDPOINT PASS',flush=True)

if __name__=='__main__':unittest.main()
