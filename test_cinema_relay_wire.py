"""Real MPEG-TS bytes over two HTTP sockets in a hermetic fixture.
Only DNS pin resolution is substituted to permit the isolated loopback origin.
No live service, no actual credentials, no TLS/browser or decoding claim.
"""
import contextlib
import hashlib
import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch
import catalog_jobs
import cinema_homologation as h
import cinema_http_transport as media
import server

class RelayWireTests(unittest.TestCase):
    def test_real_ts_ranges_and_transfer(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            file=Path(tmp)/'fixture.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','30','-c:v','mpeg2video','-b:v','900k','-c:a','mp2','-b:a','96k','-f','mpegts',str(file)],check=True)
            payload=file.read_bytes()
            self.assertGreater(len(payload),512*1024)
            self.assertEqual(payload[0],0x47)
            sent=[];source_tag=['"fixture-version-1"']
            class Origin(BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_GET(self):
                    if self.path!='/movie/fixture/fixture/1.ts':
                        self.send_error(404);return
                    value=self.headers.get('Range','')
                    match=re.fullmatch(r'bytes=(\d+)-(\d+)',value)
                    if not match:self.send_error(416);return
                    a,b=map(int,match.groups());b=min(b,len(payload)-1)
                    if a>b:self.send_error(416);return
                    chunk=payload[a:b+1]
                    self.send_response(206)
                    self.send_header('Content-Length',str(len(chunk)))
                    self.send_header('ETag',source_tag[0])
                    self.send_header('Content-Range',f'bytes {a}-{b}/{len(payload)}')
                    self.end_headers()
                    self.wfile.write(chunk)
                    sent.append((a,b,len(chunk)))
            def listen(cls):
                instance=ThreadingHTTPServer(('127.0.0.1',0),cls)
                thread=threading.Thread(target=instance.serve_forever,daemon=True);thread.start()
                stack.callback(instance.server_close);stack.callback(thread.join,3);stack.callback(instance.shutdown)
                return instance
            origin=listen(Origin)
            # Permit only this ephemeral fixture port, in this test process.
            # Production URL validation and the public-address policy are unchanged.
            stack.enter_context(patch.object(catalog_jobs,'ALLOWED_PORTS',catalog_jobs.ALLOWED_PORTS+(origin.server_port,)))
            grants=media.PilotGrants()
            catalog=Mock()
            catalog.selected_owner.return_value='fixture-owner'
            catalog.direct_source.return_value=('revision',{'fixture':True})
            catalog.direct.playback.return_value=f'http://fixture.invalid:{origin.server_port}/movie/fixture/fixture/1.ts'
            catalog.direct.view_ticket_for_play.return_value='fixture-view'
            env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','WV_HTTP_TS_PILOT':'1','WV_HTTP_HLS_PILOT':'0','RAILWAY_PUBLIC_DOMAIN':h.HOST}
            stack.enter_context(patch.dict(os.environ,env))
            stack.enter_context(patch.multiple(server,DB=Path(tmp)/'legacy.sqlite3',RAILWAY=True,PUBLIC='',PUBLIC_ORIGINS={h.SHORT_HOST:h.SHORT_ORIGIN},TS_PILOT=grants,CATALOG_V3=catalog))
            def fixture_pin(host,port):
                self.assertEqual((host,port),('fixture.invalid',origin.server_port))
                return '127.0.0.1'
            stack.enter_context(patch.object(media,'public_addresses',side_effect=fixture_pin))
            server.init()
            token='fixture-token';now=int(time.time())
            with server.connect() as c:
                c.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES(?,?,?,?)',('FIXTURE',server.digest(token),now+3600,now))
            relay=listen(server.Handler)
            def req(path,headers=None,data=None):
                conn=http.client.HTTPConnection('127.0.0.1',relay.server_port,timeout=10)
                try:
                    hdr={'Host':h.SHORT_HOST,**(headers or {})}
                    if data is not None:hdr['Content-Type']='application/json'
                    conn.request('POST' if data is not None else 'GET',path,body=json.dumps(data) if data is not None else None,headers=hdr)
                    response=conn.getresponse()
                    return response.status,response.read(),dict(response.getheaders())
                finally:conn.close()
            status,body,_=req('/api/device/xtream/play',data={'token':token,'version':'revision','item_token':'fixture-item','category':'1','relay_ts':True})
            self.assertEqual(status,200,body)
            result=json.loads(body);self.assertEqual(result['url'],h.SHORT_ORIGIN+'/api/device/cinema-range.ts')
            self.assertNotIn('fixture.invalid',body.decode())
            ticket=result['relay_ticket']
            offsets=[(0,0),(0,131071),(len(payload)//2,len(payload)//2+65535),(188*10,188*10+65535),(len(payload)-4096,len(payload)-1)]
            elapsed=[];received=0;validator=None
            for a,b in offsets:
                start=time.perf_counter()
                status,part,headers=req('/api/device/cinema-range.ts',headers={'Range':f'bytes={a}-{b}','X-WV-Media-Grant':ticket})
                elapsed.append(round((time.perf_counter()-start)*1000,2))
                self.assertEqual(status,206)
                self.assertEqual(headers['Content-Range'],f'bytes {a}-{b}/{len(payload)}')
                self.assertRegex(headers['ETag'],r'^"[a-f0-9]{64}"$')
                if validator is None:validator=headers['ETag']
                self.assertEqual(headers['ETag'],validator)
                self.assertEqual(hashlib.sha256(part).digest(),hashlib.sha256(payload[a:b+1]).digest())
                received+=len(part)
            self.assertEqual(received,sum(x[2] for x in sent))
            self.assertLess(received,len(payload))
            self.assertEqual(len(sent),len(offsets))
            self.assertEqual(grants.inflight,0)
            print('WV_TS_RELAY_WIRE '+json.dumps({'fixtureBytes':len(payload),'originBytes':sum(x[2] for x in sent),'clientBytes':received,'requests':len(sent),'rangeLatencyMs':elapsed,'byteIntegrity':True,'wholeFileFetched':False,'loopbackOnly':True,'dnsFixture':True}),flush=True)
            source_tag[0]='"fixture-version-2"'
            status,body,_=req('/api/device/cinema-range.ts',headers={'Range':'bytes=0-0','X-WV-Media-Grant':ticket})
            self.assertEqual(status,502)
            self.assertNotIn(b'fixture-version',body)
            self.assertEqual(grants.inflight,0)
            print('WV_TS_RESOURCE_CHANGE_DENIED PASS',flush=True)
if __name__=='__main__':unittest.main()
