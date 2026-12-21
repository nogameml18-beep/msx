"""Owned live HLS wraps exactly one authorized, continuous TS origin."""
import re
import select
import shutil
import subprocess
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import server
import test_tv_native_vod_relay as fixture


@unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg fixture')
class LiveTsRemuxTests(unittest.TestCase):
    setUp=fixture.NativeVodTests.setUp
    start_http=fixture.NativeVodTests.start_http
    exchange=fixture.NativeVodTests.exchange
    post=fixture.NativeVodTests.post
    m3u_items=fixture.NativeVodTests.m3u_items

    def fixture(self,limited=False,stall=False):
        self.origin_calls=[]
        release=threading.Event()
        self.origin_open=threading.Event()
        self.origin_closed=threading.Event()
        opened,closed=self.origin_open,self.origin_closed
        self.addCleanup(release.set)
        data=self.folder/'live.ts'
        if not limited:
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i',
                'testsrc2=size=96x64:rate=8','-f','lavfi','-i','sine=sample_rate=48000','-t','26',
                '-threads','1','-c:v','libx264','-g','8','-pix_fmt','yuv420p','-c:a','aac',str(data)],
                check=True,timeout=12)
        calls=self.origin_calls
        class Origin(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                calls.append(self.path)
                if limited:
                    self.send_response(429)
                    self.send_header('Retry-After','27')
                    self.send_header('Content-Length','0')
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type','video/mp2t')
                self.end_headers()
                try:
                    opened.set()
                    if stall:
                        # No data to trigger a broken pipe on the relay. Only
                        # active disconnect tracking should terminate the read.
                        until=time.monotonic()+6
                        while not release.is_set() and time.monotonic()<until:
                            if select.select([self.connection],[],[],.05)[0] and not self.connection.recv(1):
                                closed.set()
                                return
                        return
                    with data.open('rb') as media:
                        while chunk:=media.read(188*16):
                            self.wfile.write(chunk)
                            if release.wait(.04):return
                    release.wait(12)
                except (BrokenPipeError,ConnectionResetError):pass
        from unittest.mock import patch
        import catalog_jobs
        import tv_media_relay
        origin=self.start_http(Origin)
        port=origin.server_port
        self.stack.enter_context(patch.object(catalog_jobs,'ALLOWED_PORTS',catalog_jobs.ALLOWED_PORTS+(port,)))
        def resolve(host,target_port):
            if (host,target_port)==('live-fixture.invalid',port):return '127.0.0.1'
            raise ValueError('forbidden fixture destination')
        self.stack.enter_context(patch.object(tv_media_relay,'public_addresses',resolve))
        revision,items=self.m3u_items(f'http://live-fixture.invalid:{port}',[('live/test/provider.ts','Canal de teste','Ao Vivo')])
        result=self.post('catalog/play',{'token':self.token,'version':revision,'seq':items['Canal de teste']['seq'],'tv_relay':True})
        self.assertEqual(result[0],200,result)
        return {'relay_url':result[1]['url'],'token':self.token,'attempt':'a'*32}

    def cleanup_service(self):
        service=getattr(self.http,'wv_remux',None)
        if service:service.close()

    def test_one_origin_copy_bounded_rolling_segments_and_revocation(self):
        args=self.fixture()
        self.addCleanup(self.cleanup_service)
        route='vod/remux/live'
        self.assertEqual(self.post(route,dict(args,relay_url='http://live-fixture.invalid/live.ts'))[0],400)
        self.assertEqual(self.post(route,dict(args,token='Q'*43))[0],403)
        self.assertEqual(self.exchange('GET',urlsplit(args['relay_url']).path,extra={'X-WV-Remux-Input':'fake'})[0],403)
        self.assertEqual(self.origin_calls,[])
        service=self.http.wv_remux
        from unittest.mock import patch
        with patch.object(service.engine,'probe',side_effect=AssertionError('no extra origin read')):
            status,job=self.post(route,args)
            self.assertEqual(status,200,job)
            self.assertEqual(job['transport'],'mpegts')
            first=job['session']
            self.assertEqual(self.post(route,args)[1]['session'],first)
            path=urlsplit(job['url']).path
            now=time.monotonic()
            while True:
                code,manifest,_=self.exchange('GET',path)
                self.assertEqual(code,200,manifest)
                seq=re.search(rb'#EXT-X-MEDIA-SEQUENCE:(\d+)',manifest)
                self.assertIsNotNone(seq)
                files=[line for line in manifest.splitlines() if line.startswith(b'seg-')]
                self.assertTrue(1<=len(files)<=6)
                if int(seq[1])>0:break
                if time.monotonic()-now>12:self.fail('HLS window did not move')
                time.sleep(.15)
            self.assertNotIn(b'provider',manifest)
            self.assertNotIn(b'ENDLIST',manifest)
            code,ts,_=self.exchange('GET',path.rsplit('/',1)[0]+'/'+files[-1].decode())
            self.assertEqual(code,200)
            self.assertEqual(ts[:188*3:188],b'\x47'*3)
            self.assertEqual(len(self.origin_calls),1)
            with server.connect() as conn:
                conn.execute('UPDATE devices SET blocked=1 WHERE code=?',(self.device['code'],))
            self.assertEqual(self.exchange('GET',path)[0],403)
            self.assertFalse(service.engine._sessions)
            self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':args['attempt']})[0],200)

    def test_unconsumed_job_is_reaped_without_refreshing_lease_on_status(self):
        args=self.fixture(stall=True)
        self.addCleanup(self.cleanup_service)
        code,job=self.post('vod/remux/live',args)
        self.assertEqual(code,200,job)
        service=self.http.wv_remux
        self.assertTrue(self.origin_open.wait(2),'origin did not open')
        with service.engine._lock:
            running=service.engine._sessions[job['session']]
            # Simulate the client killing the app without sending stop.
            running.touched-=26
        state=self.post('vod/remux/status',{'token':self.token,'session':job['session']})[1]['state']
        self.assertEqual(state,'missing')
        self.assertIsNotNone(running.process.poll())
        self.assertFalse(running.path.exists())
        self.assertTrue(self.origin_closed.wait(1),'stalled origin remained open after FFmpeg exited')
        self.assertEqual(self.exchange('GET',urlsplit(job['url']).path)[0],404)

    def test_stop_before_start_and_status_reports_shared_429(self):
        args=self.fixture(limited=True)
        self.addCleanup(self.cleanup_service)
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':'c'*32})[0],200)
        self.assertEqual(self.post('vod/remux/live',dict(args,attempt='c'*32))[0],409)
        self.assertEqual(self.origin_calls,[])
        status,job=self.post('vod/remux/live',args)
        self.assertEqual(status,200,job)
        until=time.monotonic()+5
        result=None
        while time.monotonic()<until:
            status,result=self.post('vod/remux/status',{'token':self.token,'session':job['session']})
            self.assertEqual(status,200,result)
            if result.get('diagnostic')=='upstream_rate_limited':break
            time.sleep(.05)
        self.assertEqual(result.get('diagnostic'),'upstream_rate_limited',result)
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':args['attempt']})[0],200)
        self.assertEqual(self.post('vod/remux/status',{'token':self.token,'session':job['session']})[1]['state'],'missing')
        self.assertEqual(self.post('vod/remux/live',dict(args,attempt='b'*32))[0],429)
        self.assertEqual(len(self.origin_calls),1)
