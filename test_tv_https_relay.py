"""Production-shaped HTTPS TV entry, using a local HTTP upstream and fake accounts."""
import contextlib
import http.client
import io
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import catalog_jobs
import server
import tv_media_relay
import xtream_direct

TV_ORIGIN = 'https://tv.whovision.online'


class TvHttpsRelayTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stopped = threading.Event()
        self.ts_started = threading.Event()
        self.ts_connections = []
        self.fixture_requests = []
        self.use_real_media = False
        self.folder = folder
        parent = self

        class Origin(BaseHTTPRequestHandler):
            timeout = 4

            def log_message(self, *args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                parent.fixture_requests.append((path, self.headers.get('Range')))
                if path.endswith('master.m3u8') or path.endswith('/2.m3u8') or path.endswith('/3.m3u8'):
                    payload = b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=400000\n/child.m3u8\n'
                    kind = 'application/vnd.apple.mpegurl'
                elif path == '/child.m3u8':
                    payload = ((folder/'fixture.m3u8').read_bytes() if parent.use_real_media else
                               b'#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n/fixture0.ts\n#EXT-X-ENDLIST\n')
                    kind = 'application/vnd.apple.mpegurl'
                elif path.endswith('.mp4'):
                    payload = ((folder/'video.mp4').read_bytes() if parent.use_real_media else bytes(range(256))*16)
                    kind = 'video/mp4'
                elif path in ('/stream.ts','/live/user/fake/2.ts') or path.endswith('/3.ts'):
                    self.send_response(200)
                    self.send_header('Content-Type','video/mp2t')
                    self.end_headers()
                    stopped = threading.Event()
                    parent.ts_connections.append(stopped)
                    parent.ts_started.set()
                    try:
                        chunk = (folder/'stream.ts').read_bytes() if parent.use_real_media else b'G'*4096
                        self.wfile.write(chunk)
                        # Stay idle after sending data. Cancellation must wake the relay's read,
                        # rather than waiting for another chunk or the origin timeout.
                        self.connection.recv(1)
                    except OSError:
                        pass
                    finally:
                        stopped.set()
                        parent.stopped.set()
                    return
                elif path.startswith('/fixture') and path.endswith('.ts'):
                    payload = (folder/path[1:]).read_bytes() if parent.use_real_media else b'G'*188
                    kind = 'video/mp2t'
                else:
                    return self.send_error(404)
                ran = self.headers.get('Range')
                if ran:
                    match = re.fullmatch(r'bytes=(\d+)-(\d*)',ran)
                    start = int(match[1]); end = min(len(payload)-1,int(match[2])) if match[2] else len(payload)-1
                    if start > end:return self.send_error(416)
                    self.send_response(206)
                    self.send_header('Content-Range',f'bytes {start}-{end}/{len(payload)}')
                    payload = payload[start:end+1]
                else:
                    self.send_response(200)
                self.send_header('Content-Type',kind)
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        fixture = self.start_http(Origin)
        self.source = f'http://media-fixture.invalid:{fixture.server_port}'
        self.stack.enter_context(patch.object(catalog_jobs,'ALLOWED_PORTS',catalog_jobs.ALLOWED_PORTS+(fixture.server_port,)))
        def only_fixture(host,port):
            if host != 'media-fixture.invalid' or port != fixture.server_port:
                raise AssertionError('Unexpected network destination in fixture')
            return '127.0.0.1'
        self.stack.enter_context(patch.object(tv_media_relay,'public_addresses',only_fixture))
        self.m3u = (f'#EXTM3U\n#EXTINF:-1 group-title="TV",HLS local\n{self.source}/master.m3u8\n'
                    f'#EXTINF:-1 group-title="TV",TS local\n{self.source}/stream.ts\n'
                    f'#EXTINF:-1 group-title="Filmes",Filme local\n{self.source}/movie/fixture/video.mp4\n').encode()
        @contextlib.contextmanager
        def catalog(url):
            if urlsplit(url).path!='/player_api.php':yield io.BytesIO(self.m3u);return
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            result=[{'category_id':'1','category_name':'Teste'}] if action.endswith('_categories') else {'user_info':{'auth':1,'status':'Active'}}
            yield io.BytesIO(json.dumps(result).encode())
        self.jobs=catalog_jobs.CatalogJobs(folder/'catalog.db',opener=catalog)
        self.stack.callback(self.jobs.close)
        self.stack.enter_context(patch.multiple(server,DB=folder/'devices.db',CATALOG_V3=self.jobs,
            PUBLIC=TV_ORIGIN,PUBLIC_ORIGINS={},RAILWAY=False,SESSIONS={},ATTEMPTS={},TV_MEDIA=tv_media_relay.HlsSessions()))
        server.init()
        cert,key = folder/'cert.pem',folder/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=tv.whovision.online','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert,key)
        self.http=self.start_http(server.Handler,tls)
        status,self.device = self.post('register',{})
        self.assertEqual(status,200)
        self.token=self.device['token']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,self.device['code']))

    def start_http(self,handler,tls=None):
        http=self.stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),handler))
        if tls:http.socket=tls.wrap_socket(http.socket,server_side=True)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.stack.callback(http.shutdown)
        return http

    def exchange(self,method,path,body=None,extra=None,stream=False):
        conn=http.client.HTTPSConnection('127.0.0.1',self.http.server_port,timeout=5,context=ssl._create_unverified_context())
        headers={'Host':'tv.whovision.online',**(extra or {})}
        if body is not None:
            headers['Content-Type']='application/json'
            body=json.dumps(body)
        conn.request(method,path,body,headers)
        r=conn.getresponse()
        if stream:
            self.addCleanup(conn.close)
            return r
        try:return r.status,r.read(),dict(r.getheaders())
        finally:conn.close()

    def post(self,path,data):
        status,body,_=self.exchange('POST','/api/device/'+path,data)
        return status,json.loads(body)

    def setup_m3u(self):
        owner=self.device['code']
        self.jobs.store.import_stream(owner,io.BytesIO(self.m3u))
        summary=self.jobs.store.summary(owner)
        return summary['version'],self.jobs.store.page(owner,version=summary['version'])['items']

    def play(self,mode,revision,**params):
        status,row=self.post(mode+'/play',dict(token=self.token,version=revision,tv_relay=True,**params))
        self.assertEqual(status,200,row)
        self.assertTrue(row['url'].startswith(TV_ORIGIN+'/api/device/tv-media/'))
        self.assertNotIn('media-fixture',json.dumps(row))
        return urlsplit(row['url']).path

    def test_m3u_streaming_playlist_ranges_and_stop(self):
        version,items=self.setup_m3u()
        self.assertEqual(self.exchange('GET','/tv?from=msx')[0],200)
        paths={i['name']:self.play('catalog',version,seq=i['seq']) for i in items}
        hls=paths['HLS local']
        status,manifest,_=self.exchange('GET',hls)
        self.assertEqual(status,200)
        child=manifest.decode().splitlines()[-1]
        self.assertTrue(child.startswith('/api/device/tv-media/'))
        self.assertNotIn('http:',manifest.decode())
        status,media,_=self.exchange('GET',child)
        self.assertEqual(status,200)
        self.assertEqual(self.exchange('GET',media.decode().splitlines()[-2])[:2],(200,b'G'*188))
        mp4=paths['Filme local']
        status,body,headers=self.exchange('GET',mp4,extra={'Range':'bytes=192-255'})
        self.assertEqual((status,body,headers['Content-Range']),(206,bytes(range(192,256)),'bytes 192-255/4096'))
        self.assertEqual(self.exchange('GET',mp4,extra={'Sec-Fetch-Site':'cross-site'})[0],403)
        ts=paths['TS local']
        r=self.exchange('GET',ts,stream=True)
        self.assertEqual(r.status,200)
        self.assertEqual(r.read(188),b'G'*188)
        self.assertTrue(self.ts_started.wait(1))
        ticket=ts.split('/')[-2]
        self.assertEqual(self.post('tv-media/stop',{'token':'different-device','ticket':ticket})[0],200)
        self.assertFalse(self.stopped.is_set())
        self.assertEqual(self.post('tv-media/stop',{'token':self.token,'ticket':ticket})[0],200)
        self.assertTrue(self.stopped.wait(1),'relay left upstream connected after Stop')
        self.assertEqual(self.exchange('GET',ts)[0],403)

    def test_xtream_payload_no_credentials_and_license_recheck(self):
        owner=self.device['code']
        listing=self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=m3u8'
        def fixture_base(url):
            self.assertEqual(url,self.source)
            return self.source
        self.stack.enter_context(patch.object(xtream_direct,'base_url',fixture_base))
        self.jobs.enqueue(owner,listing)
        self.assertTrue(self.jobs.process_one())
        revision,_=self.jobs.direct_source(owner)
        direct=self.jobs.direct
        channel=direct._token(owner,revision,'live','2')
        movie=direct._token(owner,revision,'movie','1','mp4')
        for item,suffix in [(channel,'.m3u8'),(movie,'.mp4')]:
            with self.subTest(suffix=suffix):
                legacy_status,legacy=self.post('xtream/play',{'token':self.token,'version':revision,'item_token':item})
                self.assertEqual(legacy_status,200)
                self.assertTrue(legacy['url'].startswith(self.source))
                path=self.play('xtream',revision,item_token=item)
                self.assertTrue(path.endswith(suffix))
                self.assertEqual(self.exchange('GET',path)[0],200)
        with server.connect() as db:db.execute('UPDATE devices SET blocked=1 WHERE code=?',(owner,))
        self.assertEqual(self.exchange('GET',path)[0],403)

    def test_browser_msx_plays_http_sources_from_https(self):
        from playwright.sync_api import sync_playwright, expect
        self.setup_m3u()
        self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','6',
                        '-c:v','libx264','-g','15','-pix_fmt','yuv420p','-movflags','faststart',str(self.folder/'video.mp4')],check=True)
        subprocess.run(['ffmpeg','-v','error','-i','video.mp4','-c','copy','-hls_time','1','-hls_list_size','0','fixture.m3u8'],
                       cwd=self.folder,check=True)
        subprocess.run(['ffmpeg','-v','error','-i','video.mp4','-c','copy','stream.ts'],cwd=self.folder,check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            seen=[]
            page.on('request',lambda req:seen.append(req.url) if '/api/device/tv-media/' in req.url else None)
            page.goto(origin+'/tv?from=msx')
            expect(page.locator('#topNav')).to_be_visible()
            page.locator('#topNav [data-nav=live]').click()
            channels=page.locator('.channelButton')
            expect(channels).to_have_count(2)
            def preview(name):
                stage=page.locator('.wvPreviewStage')
                expect(stage.locator('video')).to_have_attribute('aria-label','Prévia: '+name)
                page.wait_for_function("""() => {
                    const v=document.querySelector('.wvPreviewStage video');
                    return v && v.readyState>=2 && v.videoWidth>0 && v.videoHeight>0 && v.currentTime>0.1;
                }""",timeout=12000)
                expect(page.locator('video')).to_have_count(1)
                expect(stage.locator('.wvMediaLoading')).to_be_hidden()
                self.assertTrue(stage.locator('video').evaluate("""v => {
                    const box=v.getBoundingClientRect(), css=getComputedStyle(v);
                    const cleanPlane=[v,v.parentElement,v.parentElement.parentElement].every(node => {
                        const style=getComputedStyle(node);
                        return style.transform==='none' && style.filter==='none' && style.clipPath==='none'
                            && style.backdropFilter==='none' && (node===v || style.overflow==='visible')
                            && style.borderRadius==='0px';
                    });
                    const pixel=document.elementFromPoint(box.left+box.width/2,box.top+box.height/2);
                    const canvas=document.createElement('canvas');
                    canvas.width=16; canvas.height=9;
                    const context=canvas.getContext('2d');
                    context.drawImage(v,0,0,16,9);
                    const frame=context.getImageData(0,0,16,9).data;
                    const hasColor=frame.some((n,index) => index%4!==3 && n>64);
                    return v.hasAttribute('playsinline') && v.hasAttribute('webkit-playsinline')
                      && box.width>0 && box.height>0 && css.opacity==='1' && css.visibility==='visible'
                      && cleanPlane && hasColor && pixel===v;
                }"""),'Preview video must have a visible, unclipped surface above the card')
                # Sentinel on the original element, not just a matching ID on a new node.
                self.assertTrue(stage.locator('video').evaluate('v => v === window.originalVideo'))

            page.evaluate("window.originalVideo=document.querySelector('#video')")
            hls=channels.filter(has_text='HLS local')
            ts=channels.filter(has_text='TS local')
            self.assertTrue(hls.evaluate('''button => {
                button.focus();
                const v=document.querySelector('.wvPreviewStage video');
                const loading=v && v.parentElement.querySelector('.wvMediaLoading');
                return loading && !loading.hidden && getComputedStyle(v).opacity==='1';
            }'''),'the loader must not make the video surface transparent before playing')
            preview('HLS local')
            ts.focus()
            preview('TS local')
            self.assertTrue(self.ts_started.is_set())
            hls.focus()
            preview('HLS local')
            self.assertTrue(self.stopped.wait(1),'switching preview did not close the idle TS origin')
            for name,button in [('HLS local',hls),('TS local',ts)]:
                button.focus()
                preview(name)
                before_full=self.ts_connections[-1] if name=='TS local' else None
                page.keyboard.press('Enter')
                expect(page.locator('#play')).to_be_visible()
                page.wait_for_function("""() => {
                    const v=document.querySelector('#play #video');
                    return v===window.originalVideo && v.readyState>=2 && v.videoWidth>0
                        && v.videoHeight>0 && v.currentTime>0.1;
                }""",timeout=12000)
                expect(page.locator('#playBlocked')).to_be_hidden()
                before_exit=self.ts_connections[-1] if name=='TS local' else None
                page.keyboard.press('Escape')
                expect(page.locator('#play')).to_be_hidden()
                preview(name)
                if name=='TS local':
                    self.assertIsNot(before_full,before_exit)
                    self.assertTrue(before_full.wait(1),'fullscreen did not close the former preview socket')
                    self.assertTrue(before_exit.wait(1),'leaving fullscreen did not close the TS origin')
                    self.assertIsNot(before_exit,self.ts_connections[-1])
            page.locator('#topNav [data-nav=movie]').click(timeout=5000)
            page.get_by_text('Filme local',exact=True).first.click()
            page.locator('#detailPlay').click(timeout=5000)
            page.wait_for_function("document.querySelector('#video').currentTime>0.1",timeout=9000)
            page.locator('#video').evaluate('(v) => {v.currentTime=4}')
            page.wait_for_function("document.querySelector('#video').currentTime>=4",timeout=7000)
            self.assertTrue(any(u.endswith('.m3u8') for u in seen))
            self.assertTrue(any(u.endswith('.ts') for u in seen))
            self.assertTrue(any(u.endswith('.mp4') for u in seen))
            self.assertTrue(all(u.startswith(origin) for u in seen))
            browser.close()
