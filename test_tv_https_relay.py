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
        self.quality_connections = {}
        self.xtream_channels = {}
        self.day_epg = []
        self.day_epg_override = {}
        self.short_epg_override = {}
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
                if path=='/quality/broken.ts':return self.send_error(404)
                if path=='/multi.m3u8':
                    payload=b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=400000,RESOLUTION=160x90\n/child.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=96x54\n/low.m3u8\n'
                    kind='application/vnd.apple.mpegurl'
                elif path=='/low.m3u8':
                    payload=(folder/'fixture-low.m3u8').read_bytes()
                    kind='application/vnd.apple.mpegurl'
                elif path.endswith('master.m3u8') or path.endswith('/2.m3u8') or path.endswith('/3.m3u8'):
                    payload = b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=400000\n/child.m3u8\n'
                    kind = 'application/vnd.apple.mpegurl'
                elif path == '/child.m3u8':
                    payload = ((folder/'fixture.m3u8').read_bytes() if parent.use_real_media else
                               b'#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n/fixture0.ts\n#EXT-X-ENDLIST\n')
                    kind = 'application/vnd.apple.mpegurl'
                elif path.endswith('.mp4'):
                    payload = ((folder/'video.mp4').read_bytes() if parent.use_real_media else bytes(range(256))*16)
                    kind = 'video/mp4'
                elif path in ('/stream.ts','/live/user/fake/2.ts') or path.endswith('/3.ts') or path.startswith('/quality/') or re.fullmatch(r'/live/user/fake/(?:5[0-9]|1[0-9][0-9])\.ts',path):
                    self.send_response(200)
                    self.send_header('Content-Type','video/mp2t')
                    self.end_headers()
                    stopped = threading.Event()
                    parent.ts_connections.append(stopped)
                    parent.quality_connections.setdefault(path,[]).append(stopped)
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
            args=parse_qs(urlsplit(url).query)
            action=args.get('action',[''])[0]
            if action=='get_live_categories' and self.xtream_channels:
                result=[{'category_id':key,'category_name':'TV '+key} for key in self.xtream_channels]
            elif action=='get_live_streams' and self.xtream_channels:
                result=self.xtream_channels[args['category_id'][0]]
            elif action=='get_short_epg' and self.xtream_channels:
                result={'epg_listings':self.short_epg_override.get(args['stream_id'][0],[])}
            elif action=='get_simple_data_table' and self.xtream_channels:
                result={'epg_listings':self.day_epg_override.get(args['stream_id'][0],self.day_epg)}
            else:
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

    def test_browser_live_remote_focus_geometry_and_daily_guide(self):
        import base64
        from datetime import datetime, timedelta, timezone
        from playwright.sync_api import sync_playwright, expect
        self.xtream_channels={'1':[{'category_id':'1','stream_id':100+n,'name':f'Canal teste {n+1:02d} HD'} for n in range(36)]}
        local_today=datetime.now(timezone(timedelta(hours=-3))).replace(hour=0,minute=0,second=0,microsecond=0)
        self.day_epg=[{'title':base64.b64encode(f'Programa {slot+1}'.encode()).decode(),
                       'description':base64.b64encode('Descrição do programa'.encode()).decode(),
                       'start_timestamp':str(int((local_today+timedelta(hours=slot*6)).timestamp())),
                       'stop_timestamp':str(int((local_today+timedelta(hours=(slot+1)*6)).timestamp()))}
                      for slot in (3,0,2,1)]
        current_slot=datetime.now(timezone(timedelta(hours=-3))).hour//6+1
        self.day_epg_override['134']=[]
        self.short_epg_override['134']=[dict(self.day_epg[[3,0,2,1].index(current_slot-1)],title='Só o programa atual')]
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        self.jobs.enqueue(self.device['code'],self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one());self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15','-f','lavfi',
                        '-i','sine=frequency=440:sample_rate=48000','-t','8','-c:v','libx264','-c:a','aac','-g','15',
                        '-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            for width,height in [(1280,720),(1920,1080)]:
                with self.subTest(viewport=(width,height)):
                    page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                        viewport={'width':width,'height':height},timezone_id='America/Bahia')
                    page.add_init_script('localStorage.setItem(\'wv_native_token\','+json.dumps(self.token)+');'+'''(() => {
                        window.tvPlays=[];window.tvEpG=[];window.tvLastDown=0;window.tvDropped=0;window.holdPlay=false;
                        document.addEventListener('keydown',e=>{if(e.key==='ArrowDown' && e.target.matches('.channelButton'))window.tvLastDown=performance.now()},true);
                        const native=window.fetch.bind(window);window.fetch=(input,options)=>{
                            if(String(typeof input==='string'?input:input.url).endsWith('/api/device/xtream/play')){
                                window.tvPlays.push(performance.now());
                                if(window.holdPlay){window.holdPlay=false;return new Promise((_,reject)=>options.signal.addEventListener('abort',()=>{
                                    window.tvDropped++;reject(new DOMException('aborted','AbortError'));
                                },{once:true}))}
                            }
                            if(String(typeof input==='string'?input:input.url).endsWith('/api/device/xtream/epg'))
                                window.tvEpG.push(JSON.parse(options.body));
                            return native(input,options);
                        };
                    })()''')
                    page.goto(origin+'/tv?from=msx');page.locator('#topNav [data-nav=live]').click()
                    shell=page.locator('.wvUnifiedShell');channels=shell.locator('.liveChannels .liveScroll');rows=channels.locator('.channelButton')
                    expect(rows).to_have_count(36);rows.first.focus()
                    page.wait_for_function("document.querySelector('.wvPreviewStage #video')?.videoWidth>0",timeout=12000)
                    self.assertTrue(shell.evaluate("""s=>{
                        const r=s.getBoundingClientRect(),lists=s.querySelectorAll('.liveCategories .liveScroll,.liveChannels .liveScroll');
                        return Math.abs(r.top)<2 && Math.abs(r.bottom-innerHeight)<2 && Math.abs(r.width-innerWidth)<2
                          && Array.from(lists).every(l=>Math.abs(l.getBoundingClientRect().bottom-innerHeight)<2
                                 && getComputedStyle(l).maxHeight==='none' && parseFloat(getComputedStyle(l).paddingBottom)>=24);
                    }"""))
                    page.keyboard.press('ArrowLeft');expect(shell.locator('.categoryButton.selected')).to_be_focused()
                    page.keyboard.press('ArrowRight');expect(rows.first).to_be_focused()
                    self.assertTrue(rows.first.evaluate("""r=>{
                      const bg=getComputedStyle(r).backgroundColor,n=getComputedStyle(r.querySelector('.channelName')).color;
                      return bg==='rgb(83, 41, 137)' && n==='rgb(255, 255, 255)' && getComputedStyle(r).outlineColor==='rgb(255, 255, 255)';
                    }"""))
                    page.keyboard.press('ArrowRight');expect(shell.locator('.wvUnifiedActions button').first).to_be_focused()
                    self.assertTrue(rows.first.evaluate("""r=>r.classList.contains('selected') && !r.matches(':focus')
                       && getComputedStyle(r).backgroundColor==='rgb(40, 24, 56)'
                       && getComputedStyle(r).outlineStyle==='none'
                       && document.querySelectorAll(':focus').length===1"""))
                    page.keyboard.press('ArrowLeft');expect(rows.first).to_be_focused()
                    page.evaluate('window.tvPlays.length=0; window.tvEpG.length=0')
                    for _ in range(6):page.keyboard.press('ArrowDown')
                    expect(rows.nth(6)).to_be_focused()
                    page.wait_for_function('window.tvPlays.length>0',timeout=10000)
                    timings=page.evaluate('''() => ({requests:window.tvPlays.length,delay:window.tvPlays[0]-window.tvLastDown})''')
                    self.assertEqual(timings['requests'],1)
                    self.assertGreaterEqual(timings['delay'],350,'preview request fired before the remote settled')
                    self.assertEqual(page.evaluate("tvEpG.filter(x=>!x.day).map(x=>String(x.id))"),['106'])
                    page.wait_for_function("document.querySelector('.channelButton.selected .channelName').textContent.includes('07') && document.querySelector('.wvPreviewStage #video')?.videoWidth>0",timeout=12000)
                    page.evaluate('window.holdPlay=true');page.keyboard.press('ArrowDown')
                    page.wait_for_function('!window.holdPlay')
                    page.keyboard.press('ArrowDown')
                    page.wait_for_function('window.tvDropped===1')
                    expect(rows.nth(8)).to_be_focused()
                    # A held key's repeated events are dropped rather than queued.
                    repeated=page.evaluate("""()=>{
                        const siblings=Array.from(document.querySelectorAll('.liveChannels .channelButton'));
                        const before=siblings.indexOf(document.activeElement);
                        for(let n=0;n<20;n++)document.activeElement.dispatchEvent(
                            new KeyboardEvent('keydown',{key:'ArrowDown',repeat:true,bubbles:true,cancelable:true}));
                        return siblings.indexOf(document.activeElement)-before;
                    }""")
                    self.assertIn(repeated,(0,1),'a burst of held keys must not jump multiple rows')
                    rows.last.focus()
                    page.keyboard.press('ArrowUp');page.keyboard.press('ArrowDown')
                    expect(rows.last).to_be_focused()
                    self.assertTrue(rows.last.evaluate('''node=>{
                        const b=node.getBoundingClientRect(),list=node.closest('.liveScroll'),c=list.getBoundingClientRect();
                        return list.scrollTop>0 && b.top>=c.top-1 && b.bottom<=Math.min(innerHeight,c.bottom)+1;
                    }'''))
                    page.wait_for_function("""()=>{const v=document.querySelector('.wvPreviewStage #video');return document.querySelector('.channelButton.selected .channelName').textContent.includes('36')&&v?.videoWidth>0&&v?.videoHeight>0&&getComputedStyle(v).opacity==='1'}""",timeout=12000)
                    page.evaluate("window.beforeGuideVideo=document.querySelector('.wvPreviewStage #video');window.beforeGuideRequests=window.tvPlays.length;window.beforeEpoch=window.beforeGuideVideo._wvMediaEpoch")
                    guide=shell.get_by_role('button',name='Guia do dia',exact=True)
                    page.keyboard.press('ArrowRight');page.keyboard.press('ArrowRight');expect(guide).to_be_focused()
                    page.keyboard.press('Enter')
                    dialog=page.locator('#wvDayGuide');expect(dialog).to_be_visible();expect(dialog).to_have_attribute('role','dialog')
                    programs=dialog.locator('.wvDayProgram');expect(programs).to_have_count(4)
                    self.assertTrue(dialog.evaluate("""d=>{const r=d.getBoundingClientRect();return r.top===0&&r.bottom===innerHeight}"""))
                    for idx in range(4):expect(programs.nth(idx)).to_contain_text(f'Programa {idx+1}')
                    expect(programs.nth(current_slot-1)).to_be_focused()
                    expect(programs.nth(current_slot-1)).to_contain_text('AGORA')
                    if current_slot==4:
                        page.keyboard.press('ArrowUp');expect(programs.nth(2)).to_be_focused()
                    else:
                        page.keyboard.press('ArrowDown');expect(programs.nth(current_slot)).to_be_focused()
                    self.assertEqual(page.evaluate("tvEpG.filter(x=>x.day).map(x=>String(x.id))"),['135'])
                    page.keyboard.press('Escape');expect(dialog).to_have_count(0);expect(guide).to_be_focused()
                    self.assertTrue(page.evaluate("""window.beforeGuideVideo===document.querySelector('.wvPreviewStage #video') &&
                        window.beforeGuideRequests===window.tvPlays.length && window.beforeEpoch===window.beforeGuideVideo._wvMediaEpoch"""))
                    expect(channels.locator('.channelButton.selected')).to_have_count(1)
                    if width==1280:
                        page.keyboard.press('ArrowLeft');page.keyboard.press('ArrowLeft');page.keyboard.press('ArrowUp')
                        expect(rows.nth(34)).to_be_focused()
                        page.wait_for_function("document.querySelector('.channelButton.selected .channelName').textContent.includes('35') && document.querySelector('.wvPreviewStage #video')?.videoWidth>0",timeout=12000)
                        page.keyboard.press('ArrowRight');page.keyboard.press('ArrowRight');page.keyboard.press('Enter')
                        expect(dialog.locator('.wvDayStatus')).to_contain_text('Programação completa indisponível')
                        expect(dialog.locator('.wvDayProgram')).to_have_count(1)
                        expect(dialog.locator('.wvDayProgram')).to_contain_text('Só o programa atual')
                        page.keyboard.press('Escape');expect(guide).to_be_focused()
                    page.close()
            browser.close()

    def test_browser_unified_live_focus_variants_and_return(self):
        from playwright.sync_api import sync_playwright, expect
        rows=[('PREMIERE CLUBES','PREMIERE 01 CLUBES FHD','ufhd'),
              ('PREMIERE CLUBES','PREMIERE 01 CLUBES HD','uhd'),
              ('PREMIERE CLUBES','Premiere 01 H265','uhevc'),
              ('PREMIERE CLUBES','PREMIERE 01 CLUBES SD','usd'),
              ('PREMIERE CLUBES','PREMIERE 2 HD','p2'),
              ('PREMIERE CLUBES','PREMIERE 01 CLUBES 4K','u4k'),
              ('HBO','HBO HD','hbo'),('HBO','HBO 2 HD','hbo2'),('HBO','HBO PLUS HD','hbo-plus')]
        self.m3u=('#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="{group}",{name}\n{self.source}/quality/{key}.ts\n' for group,name,key in rows)).encode()
        self.setup_m3u(); self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','8','-c:v','libx264',
                        '-c:a','aac','-g','15','-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(origin+'/tv?from=msx')
            nav=page.locator('#topNav')
            live_nav=nav.locator('[data-nav=live]')
            live_nav.click()
            grid=page.locator('.liveCinema')
            channels=grid.locator('.channelButton')
            context=page.locator('.wvLiveContext')
            expect(nav).to_be_hidden(); expect(context).to_be_visible()
            grid.locator('.categoryButton').filter(has_text='PREMIERE CLUBES').click()
            expect(channels).to_have_count(2)
            expect(context).to_contain_text('2 canais')
            expect(channels.first.locator('.channelName')).to_have_text(re.compile(r'^PREMIERE 0?1(?: CLUBES)?$',re.I))
            expect(channels.nth(1).locator('.channelName')).to_have_text(re.compile(r'^PREMIERE 0?2(?: CLUBES)?$',re.I))
            def decoded(selector):
                page.wait_for_function('''selector=>{const v=document.querySelector(selector);return v===window.unifiedVideo && v.videoWidth>0 && v.videoHeight>0 && v.readyState>=2 && !v.paused && getComputedStyle(v).opacity==='1'}''',arg=selector,timeout=12000)
            page.evaluate("window.unifiedVideo=document.querySelector('#video');window.unifiedGrid=document.querySelector('.liveCinema')")
            first=channels.first
            first.focus(); decoded('.wvPreviewStage #video')
            expected='/quality/uhd.ts'
            preview_socket=self.quality_connections[expected][-1]
            self.assertFalse(any(self.quality_connections.get('/quality/'+key+'.ts') for key in ('ufhd','uhevc','u4k')))
            expect(first.locator('.wvChannelQuality')).to_have_text('HD')
            page.keyboard.press('ArrowUp'); expect(nav).to_be_visible(); expect(live_nav).to_be_focused()
            expect(context).to_be_hidden()
            page.keyboard.press('ArrowDown'); expect(nav).to_be_hidden(); expect(first).to_be_focused()
            expect(context).to_be_visible()
            page.keyboard.press('Escape'); expect(nav).to_be_visible(); expect(live_nav).to_be_focused()
            page.keyboard.press('Escape'); expect(nav).to_be_hidden(); expect(first).to_be_focused()
            decoded('.wvPreviewStage #video')
            self.assertIs(preview_socket,self.quality_connections[expected][-1])
            self.assertFalse(preview_socket.is_set())
            page.keyboard.press('Enter'); expect(page.locator('#play')).to_be_visible(); decoded('#play #video')
            for label,key in [('FHD','ufhd'),('SD','usd'),('H265','uhevc'),('HD','uhd'),('SD','usd')]:
                old=self.quality_connections[expected][-1]
                page.keyboard.press('Enter')
                page.locator('#wvQualityButton').click()
                dialog=page.get_by_role('dialog',name='Selecionar qualidade')
                expect(dialog.locator('[data-quality-key]')).to_have_count(5)
                expect(dialog.locator('[data-stable=true]')).to_have_text('HD')
                dialog.get_by_role('button',name=label,exact=True).click()
                expect(dialog).to_have_count(0); decoded('#play #video')
                self.assertTrue(old.wait(1),'quality replacement leaked the previous relay socket')
                expected='/quality/'+key+'.ts'
                self.assertIn(expected,self.quality_connections)
            full_socket=self.quality_connections[expected][-1]
            page.keyboard.press('Escape'); expect(page.locator('#play')).to_be_hidden()
            self.assertTrue(page.evaluate("window.unifiedGrid===document.querySelector('.liveCinema')"),'return rebuilt the live grid')
            expect(first).to_be_focused(); expect(first.locator('.wvChannelQuality')).to_have_text('SD')
            expect(grid.get_by_text('Carregando categorias…',exact=True)).to_have_count(0)
            expect(grid.get_by_text('Selecione um canal para visualizar.',exact=True)).to_have_count(0)
            decoded('.wvPreviewStage #video'); self.assertTrue(full_socket.wait(1))
            self.assertIsNot(full_socket,self.quality_connections[expected][-1])
            page.get_by_role('button',name='♡ Favoritar').click()
            grid.locator('.categoryButton').filter(has_text='Favoritos').click()
            expect(channels).to_have_count(1)
            expect(channels.first.locator('.wvChannelQuality')).to_have_text('SD')
            grid.locator('.categoryButton').filter(has_text='Recentes').click()
            expect(channels).to_have_count(1)
            grid.locator('.categoryButton').filter(has_text='Pesquisar').click()
            page.get_by_role('searchbox',name='Nome do canal').fill('premiere')
            page.get_by_role('dialog',name='Pesquisar canais').get_by_role('button',name='Pesquisar').click()
            expect(channels).to_have_count(2)
            grid.locator('.categoryButton').filter(has=page.locator('span',has_text=re.compile(r'^HBO$'))).click()
            expect(channels).to_have_count(3)
            expect(channels.locator('.channelName')).to_have_text(['HBO','HBO 2','HBO PLUS'])
            grid.locator('.categoryButton').filter(has_text='Todos').click()
            expect(channels).to_have_count(5)
            self.assertEqual(errors,[])
            browser.close()

    def test_browser_unified_live_falls_back_from_failed_hd(self):
        from playwright.sync_api import sync_playwright, expect
        self.m3u=('#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="PREMIERE CLUBES",{name}\n{self.source}/quality/{key}.ts\n' for name,key in [('PREMIERE 01 CLUBES HD','broken'),('PREMIERE 01 CLUBES FHD','recover'),('Premiere 01 H265','last')])).encode()
        self.setup_m3u(); self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15','-t','8','-c:v','libx264','-g','15','-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            page.goto(origin+'/tv?from=msx'); page.locator('#topNav [data-nav=live]').click()
            rows=page.locator('.liveCinema .channelButton')
            expect(rows).to_have_count(1); rows.first.focus()
            page.wait_for_function("document.querySelector('.wvPreviewStage #video')?.videoWidth>0",timeout=18000)
            requests=[path for path,_ in self.fixture_requests if path.startswith('/quality/')]
            self.assertEqual(list(dict.fromkeys(requests)),['/quality/broken.ts','/quality/recover.ts'])
            expect(rows.first.locator('.wvChannelQuality')).to_have_text('FHD')
            expect(page.locator('.wvPreviewStage')).not_to_contain_text('Não foi possível')
            page.keyboard.press('Enter')
            page.wait_for_function("document.querySelector('#play #video')?.videoWidth>0",timeout=18000)
            expect(page.locator('#wvQualityButton')).to_have_text('FHD')
            browser.close()

    def test_browser_xtream_quality_finds_exact_sibling_in_other_category(self):
        from playwright.sync_api import sync_playwright, expect
        self.xtream_channels={
            '1':[{'category_id':'1','stream_id':51,'name':'PREMIERE 01 CLUBES FHD'},
                 {'category_id':'1','stream_id':52,'name':'PREMIERE 02 CLUBES HD'}],
            '2':[{'category_id':'2','stream_id':53,'name':'PREMIERE 01 CLUBES (SD)'}],
        }
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        self.jobs.enqueue(self.device['code'],self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one())
        self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15','-f','lavfi',
                        '-i','sine=frequency=440:sample_rate=48000','-t','8','-c:v','libx264','-c:a','aac',
                        '-g','15','-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            page.goto(origin+'/tv?from=msx')
            page.locator('#topNav [data-nav=live]').click()
            channels=page.locator('.channelButton')
            page.get_by_role('button',name='PREMIERE 01 CLUBES',exact=True).focus()
            page.keyboard.press('Enter')
            page.wait_for_function("document.querySelector('#play #video')?.videoWidth>0",timeout=12000)
            page.locator('#wvQualityButton').click()
            menu=page.get_by_role('dialog',name='Selecionar qualidade')
            expect(menu.locator('[data-quality-key]')).to_have_text(['FHD','SD'])
            original=self.quality_connections['/live/user/fake/51.ts'][-1]
            menu.get_by_role('button',name='SD',exact=True).click()
            page.wait_for_function("document.querySelector('#play #video')?.currentTime>0.2",timeout=12000)
            expect(page.locator('#playTitle')).to_have_text('PREMIERE 01 CLUBES (SD)')
            self.assertTrue(original.wait(1))
            page.keyboard.press('Escape')
            expect(page.get_by_role('button',name='PREMIERE 01 CLUBES',exact=True)).to_have_attribute('aria-pressed','true')
            page.wait_for_function("document.querySelector('.wvPreviewStage #video')?.videoWidth>0",timeout=12000)
            browser.close()

    def test_browser_live_quality_keeps_channel_and_video(self):
        from playwright.sync_api import sync_playwright, expect
        names={'fhd':'PREMIERE 01 CLUBES FHD','hd':'PREMIERE 01 CLUBES [HD]',
               'sd':'PREMIERE 01 CLUBES | SD','other':'PREMIERE 02 CLUBES HD','hbo':'HBO HD','hbo2':'HBO 2 SD',
               'external':'CULT FHD','alternate':'CULT SD','broken':'PREMIERE 01 CLUBES 4K'}
        self.m3u=('#EXTM3U\n'+''.join(
            f'#EXTINF:-1 group-title="{("Outros" if key=="alternate" else "TV")}",{name}\n'
            f'{self.source}/quality/{key}.ts\n' for key,name in names.items())+
            f'#EXTINF:-1 group-title="TV",Solo HLS\n{self.source}/multi.m3u8\n').encode()
        self.setup_m3u()
        self.use_real_media=True
        def make_media(w,h,output,formatargs):
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size={w}x{h}:rate=15',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','8','-c:v','libx264','-g','15',
                '-pix_fmt','yuv420p','-c:a','aac',*formatargs,output],cwd=self.folder,check=True)
        make_media(160,90,'stream.ts',[])
        make_media(160,90,'fixture.m3u8',['-hls_time','1','-hls_list_size','0'])
        make_media(96,54,'fixture-low.m3u8',['-hls_time','1','-hls_list_size','0'])
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(origin+'/tv?from=msx')
            page.locator('#topNav [data-nav=live]').click()
            channels=page.locator('.channelButton')
            page.locator('.categoryButton').filter(has_text='TV').click(timeout=7000)
            def check_video(selector):
                page.wait_for_function("""where => {
                    const v=document.querySelector(where);
                    return v===window.originalVideo && v.readyState>=2 && v.videoWidth>0 &&
                      v.videoHeight>0 && v.currentTime>0.1 && !v.paused;
                }""",arg=selector,timeout=12000)
            page.evaluate("window.originalVideo=document.querySelector('#video')")
            page.get_by_role('button',name='PREMIERE 01 CLUBES',exact=True).focus()
            check_video('.wvPreviewStage #video')
            page.keyboard.press('Enter')
            check_video('#play #video')
            playback=page.locator('#play')
            control=page.locator('#wvQualityButton')
            dialog=page.get_by_role('dialog',name='Selecionar qualidade')
            def open_quality():
                page.keyboard.press('Enter')  # video surface -> controls
                for _ in range(30):
                    if control.evaluate('b=>b===document.activeElement'):
                        break
                    page.keyboard.press('Tab')
                expect(control).to_be_focused()
                page.keyboard.press('Enter')
                expect(dialog).to_be_visible()
            def choose(label,active):
                selected=dialog.locator('[aria-current="true"]')
                expect(selected).to_have_text(active)
                expect(selected).to_be_focused()
                options=dialog.locator('[data-quality-key]').all_text_contents()
                direction='ArrowDown' if options.index(label)>options.index(active) else 'ArrowUp'
                for _ in range(abs(options.index(label)-options.index(active))):page.keyboard.press(direction)
                expect(dialog.get_by_role('button',name=label,exact=True)).to_be_focused()
                page.keyboard.press('Enter')
                expect(dialog).to_have_count(0)
                expect(playback).to_be_visible()
            open_quality()
            expect(dialog.locator('[data-quality-key]')).to_have_text(['4K','FHD','HD','SD'])
            page.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            expect(control).to_be_focused()
            expect(playback).to_be_visible()
            page.keyboard.press('Enter')
            first_hd_conn=self.quality_connections['/quality/hd.ts'][-1]
            choose('FHD','HD')
            check_video('#play #video')
            expect(page.locator('#playTitle')).to_have_text(names['fhd'])
            expect(control).to_have_text('FHD')
            self.assertTrue(first_hd_conn.wait(1))
            # A broken source stays in the player and the OSD remains reachable.
            open_quality()
            choose('4K','FHD')
            expect(page.locator('#playMsg')).to_contain_text('Selecione outra qualidade',timeout=12000)
            expect(control).to_be_focused()
            page.keyboard.press('Enter')
            choose('HD','4K')
            check_video('#play #video')
            hd_conn=self.quality_connections['/quality/hd.ts'][-1]
            open_quality()
            choose('SD','HD')
            check_video('#play #video')
            expect(page.locator('#playTitle')).to_have_text(names['sd'])
            expect(control).to_have_text('SD')
            self.assertTrue(hd_conn.wait(1))
            sd_conn=self.quality_connections['/quality/sd.ts'][-1]
            page.keyboard.press('Escape')
            expect(playback).to_be_hidden()
            expect(page.get_by_role('button',name='PREMIERE 01 CLUBES',exact=True)).to_have_attribute('aria-pressed','true')
            check_video('.wvPreviewStage #video')
            self.assertTrue(sd_conn.wait(1))
            # Cross-category match still returns to the selected variant in the grid.
            page.get_by_role('button',name='CULT',exact=True).focus()
            check_video('.wvPreviewStage #video')
            page.keyboard.press('Enter')
            check_video('#play #video')
            open_quality()
            expect(dialog.locator('[data-quality-key]')).to_have_text(['FHD','SD'])
            choose('SD','FHD')
            check_video('#play #video')
            page.keyboard.press('Escape')
            expect(page.get_by_role('button',name='CULT',exact=True)).to_have_attribute('aria-pressed','true')
            check_video('.wvPreviewStage #video')
            page.locator('.categoryButton').filter(has_text='TV').click()
            page.get_by_role('button',name='HBO',exact=True).focus()
            check_video('.wvPreviewStage #video')
            page.keyboard.press('Enter')
            check_video('#play #video')
            open_quality()
            expect(dialog.locator('[data-quality-key]')).to_have_text(['HD'])
            expect(dialog.get_by_role('status')).to_have_text('Única qualidade disponível')
            page.keyboard.press('Escape')
            page.keyboard.press('Escape')
            page.keyboard.press('Escape')
            expect(playback).to_be_hidden()
            channels.filter(has_text='Solo HLS').focus()
            check_video('.wvPreviewStage #video')
            page.keyboard.press('Enter')
            check_video('#play #video')
            open_quality()
            expect(dialog.get_by_role('button',name='Automático',exact=True)).to_have_attribute('aria-current','true')
            initial,initial_url=page.locator('#video').evaluate('v=>[v._wvTvRelay.ticket,v.currentSrc]')
            choose('90p','Automático')
            page.wait_for_function("document.querySelector('#video').videoHeight===90",timeout=12000)
            check_video('#play #video')
            expect(playback).to_be_visible()
            active=page.locator('#video').evaluate('v=>v._wvTvRelay.ticket')
            self.assertNotEqual(initial,active)
            self.assertEqual(page.request.get(initial_url).status,403)
            page.keyboard.press('Escape')
            page.wait_for_function("document.querySelector('.wvPreviewStage #video')?.videoHeight===90",timeout=12000)
            page.keyboard.press('Enter')
            page.wait_for_function("document.querySelector('#play #video')?.videoHeight===90",timeout=12000)
            open_quality()
            choose('54p','90p')
            page.wait_for_function("document.querySelector('#video').videoHeight===54",timeout=12000)
            check_video('#play #video')
            open_quality()
            choose('Automático','54p')
            check_video('#play #video')
            expect(playback).to_be_visible()
            self.assertEqual(errors,[])

            # Force the Hls.js capability path in the same real Chromium engine.
            library=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',viewport={'width':1280,'height':720})
            library.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+");"+
                """const can=HTMLMediaElement.prototype.canPlayType;
                HTMLMediaElement.prototype.canPlayType=function(type){
                    return type==='application/vnd.apple.mpegurl'?'':can.call(this,type);
                };""")
            library.goto(origin+'/tv?from=msx')
            library.locator('#topNav [data-nav=live]').click()
            library.locator('.categoryButton').filter(has_text='TV').click()
            library.locator('.channelButton').filter(has_text='Solo HLS').focus()
            library.keyboard.press('Enter')
            library.wait_for_function("document.querySelector('#video')._wvMediaEngine?.levels?.length===2",timeout=12000)
            library.locator('#wvQualityButton').click()
            menu=library.get_by_role('dialog',name='Selecionar qualidade')
            expect(menu.get_by_role('button',name='Automático',exact=True)).to_have_attribute('aria-current','true')
            menu.get_by_role('button',name='90p',exact=True).click()
            library.wait_for_function("document.querySelector('#video').videoHeight===90",timeout=12000)
            library.locator('#wvQualityButton').click()
            menu.get_by_role('button',name='54p',exact=True).click()
            library.wait_for_function("document.querySelector('#video').videoHeight===54",timeout=12000)
            expect(library.locator('#play')).to_be_visible()
            browser.close()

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
            hls.focus()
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
            page.keyboard.press('Escape')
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
