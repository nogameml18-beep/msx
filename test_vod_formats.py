"""Real media-format browser tests against an isolated WhoVision backend.
No provider accounts, public URLs, production or physical-device claims.
"""
import contextlib
import http.client as http_client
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
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright, expect
from catalog_jobs import CatalogJobs
from test_browser_player import provider, audit_home_hero_remote
import server


def generate(folder):
    for label,size in (('low','160x90'),('high','320x180')):
        mp4=folder/(label+'.mp4')
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size={size}:rate=10',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                        '-t','36','-c:v','libx264','-profile:v','baseline','-pix_fmt','yuv420p',
                        '-g','20','-keyint_min','20','-sc_threshold','0','-preset','ultrafast',
                        '-c:a','aac','-b:a','64k','-movflags','+faststart',str(mp4)],check=True)
        subprocess.run(['ffmpeg','-v','error','-i',str(mp4),'-c','copy','-hls_time','2',
                        '-hls_playlist_type','vod','-hls_segment_filename',str(folder/(label+'-%03d.ts')),
                        str(folder/(label+'.m3u8'))],check=True)
    (folder/'master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=160x90\nlow.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=320x180\nhigh.m3u8\n')
    # A bounded synthetic live window, without VOD type or ENDLIST.
    lines=(folder/'high.m3u8').read_text().splitlines()
    (folder/'live.m3u8').write_text('\n'.join(line for line in lines if not line.startswith(('#EXT-X-PLAYLIST-TYPE:','#EXT-X-ENDLIST')))+'\n')
    subprocess.run(['ffmpeg','-v','error','-i',str(folder/'high.mp4'),'-c','copy','-f','mpegts',str(folder/'direct.ts')],check=True)


class FixtureTLSHTTPServer(ThreadingHTTPServer):
    """Negotiate TLS in each worker, not in the accept loop of the fixture."""
    request_queue_size=64

    def __init__(self,address,handler,context):
        self.tls_context=context
        super().__init__(address,handler)

    def process_request_thread(self,request,client_address):
        try:
            request.settimeout(5)
            secured=self.tls_context.wrap_socket(request,server_side=True)
        except (OSError,ssl.SSLError):
            request.close()
            return
        secured.settimeout(None)
        super().process_request_thread(secured,client_address)


class VODFormats(unittest.TestCase):
    def test_real_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            generate(folder)
            from cinema_candidate import requested, bundle_path, MARKER
            packaged=(server.BASE/'vendor'/'cinema-ts'/'mediabunny.mjs').is_file()
            implicit=packaged and os.environ.get('WV_CINEMA_TS_CANDIDATE') is None and requested(os.environ,server.BASE)
            experimental=implicit or os.environ.get('WV_TS_E2E')=='1'
            bounded=implicit or (experimental and os.environ.get('WV_TS_BOUNDED')=='1')
            dvb_menu=implicit or (bounded and os.environ.get('WV_TS_DVB_MENU')=='1')
            candidate=bounded and requested(os.environ,server.BASE)
            standard_local=candidate and os.environ.get('WV_CINEMA_TS_CANDIDATE') is None
            tls=candidate and os.environ.get('WV_TS_TLS')=='1'
            seek_chunk=524288 if implicit else (int(os.environ.get('WV_TS_SEEK_CHUNK','0')) if bounded else 0)
            panel_recovery=os.environ.get('WV_MSX_PANEL_RECOVERY')=='1'
            if panel_recovery:self.assertTrue(standard_local,'Recovery must exercise the actual packaged Cinema route')
            if candidate and not panel_recovery:
                # Real UHD SDR sample; no HDR output claim from headless Chromium.
                subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=3840x2160:r=5','-t','4','-c:v','libx264','-threads','2','-preset','ultrafast','-profile:v','high','-level:v','5.1','-pix_fmt','yuv420p','-movflags','+faststart',str(folder/'uhd.mp4')],check=True,timeout=60)
                # A real HLS UHD variant exercises the configured HLS.js path.
                subprocess.run(['ffmpeg','-v','error','-i',str(folder/'uhd.mp4'),'-c','copy','-hls_time','2','-hls_playlist_type','vod','-hls_segment_filename',str(folder/'uhd-%03d.ts'),str(folder/'uhd.m3u8')],check=True,timeout=30)
                (folder/'uhd-master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=3840x2160,VIDEO-RANGE=SDR\nuhd.m3u8\n')
                # HDR10 / PQ source with real 10-bit HEVC samples and static metadata.
                subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=gray:s=3840x2160:r=2,format=yuv420p10le','-t','4','-c:v','libx265','-preset','ultrafast','-profile:v','main10','-threads','2','-x265-params','pools=2:frame-threads=1:level-idc=5.1:hdr10=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):max-cll=1000,400:log-level=error','-tag:v','hvc1','-movflags','+faststart',str(folder/'hdr10.mp4')],check=True,timeout=90)
                hdr=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-show_frames','-read_intervals','%+#1','-of','json',str(folder/'hdr10.mp4')],timeout=20))
                stream=hdr['streams'][0]
                self.assertEqual((stream['codec_name'],stream['profile'],stream['pix_fmt'],stream['width'],stream['height'],stream['color_primaries'],stream['color_transfer'],stream['color_space']),('hevc','Main 10','yuv420p10le',3840,2160,'bt2020','smpte2084','bt2020nc'))
                side={item['side_data_type'] for frame in hdr.get('frames',[]) for item in frame.get('side_data_list',[])}
                self.assertIn('Mastering display metadata',side)
                self.assertIn('Content light level metadata',side)
                print('WV_HDR10_SOURCE_METADATA PASS '+json.dumps({'codec':'HEVC Main 10','width':3840,'height':2160,'transfer':'PQ','primaries':'BT.2020','outputVerified':False}),flush=True)
            if bounded and not panel_recovery:
                subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10','-f','lavfi','-i',r'aevalsrc=0.1*sin(2*PI*(440*t+220*max(t-30\,0))):s=44100','-f','lavfi','-i','sine=frequency=880:sample_rate=44100','-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=por','-metadata:s:a:1','language=eng','-t','90','-c:v','libx264','-profile:v','baseline','-preset','ultrafast','-g','20','-sc_threshold','0','-pix_fmt','yuv420p','-c:a','aac','-muxrate','1200k','-f','mpegts',str(folder/'active.ts')],check=True,timeout=45)
                if dvb_menu:
                    from experimental.dvb_ts_fixture import make_dvb_fixture
                    multiplexed,_=make_dvb_fixture((folder/'active.ts').read_bytes())
                    (folder/'active.ts').write_bytes(multiplexed)
                self.assertGreater((folder/'active.ts').stat().st_size,8*1024*1024)
            active_fault={'offline':False,'blocked':0,'authorizations':0,'http_only':False,'no_ranges':False,'no_range_calls':0}
            active_lock=threading.Lock()
            if experimental:
                bundle=bundle_path(os.environ,server.BASE)
                self.assertTrue(bundle.is_file())
                lab=Path(__file__).resolve().parent/'experimental'
                html=server.ASSETS['tv.html']
                marker=MARKER
                self.assertEqual(html.count(marker),1)
                lab_html=html.replace(marker,(f'window.__wvLabBoundedSource=true;window.__wvLabSeekChunk={seek_chunk};\n' if bounded else '')+('window.__wvLabDvbMenu=true;\n' if dvb_menu else '')+(lab/'cinema_ts_bridge.js').read_text()+"\n"+marker,1)
            if tls:
                # Use the actual homologation response renderer with the pinned
                # distribution package, on an isolated TLS listener only.
                homol_root=folder/'homologation-renderer'
                homol_root.mkdir()
                (homol_root/'experimental').symlink_to(lab,target_is_directory=True)
                (homol_root/'vendor').mkdir()
                (homol_root/'vendor'/'cinema-ts').symlink_to(bundle.parent,target_is_directory=True)
            class Handler(server.Handler):
                def origin(self):
                    origin=super().origin()
                    # Test-only TLS listener; do not change production origin handling.
                    return 'https://'+origin.removeprefix('http://') if tls else origin
                def do_GET(self):
                    path=urlsplit(self.path).path
                    if tls and ((path=='/tv' and parse_qs(urlsplit(self.path).query).get('qualification')==['homologation']) or path in ('/lab-ts/NOTICE.txt','/lab-ts/mediabunny.LICENSE')):
                        from cinema_homologation import response
                        rendered=response(path,server.ASSETS['tv.html'],homol_root)
                        if rendered is not None:return self.send(*rendered)
                    if experimental and not candidate and path=='/tv':
                        return self.send(200,lab_html,'text/html; charset=utf-8')
                    if dvb_menu and not candidate and path in tuple('/lab-ts/'+name+'.mjs' for name in ('ts_dvb_auto_observer','ts_subtitle_preferences','ts_subtitle_menu','ts_dvb_cache_discovery','ts_dvb_seek_locator','ts_video_pts','dvb_subtitle_pipeline','ts_subtitle_cache_reader','dvb_subtitle_overlay','ts_subtitle_pes','dvb_subtitle_page','dvb_subtitle_segments','dvb_subtitle_clut','dvb_subtitle_region','dvb_subtitle_pixels','ts_subtitle_timeline')):
                        return self.send(200,(lab/path.rsplit('/',1)[1]).read_bytes(),'application/javascript; charset=utf-8')
                    if experimental and not candidate and path in ('/lab-ts/mediabunny.mjs','/lab-ts/ts_transport.mjs','/lab-ts/ts_controls.mjs','/lab-ts/ts_runtime_loader.mjs','/lab-ts/ts_range_source.mjs','/lab-ts/ts_languages.mjs','/lab-ts/ts_seek_probe.mjs'):
                        file=bundle if path.endswith('mediabunny.mjs') else lab/path.rsplit('/',1)[1]
                        return self.send(200,file.read_bytes(),'application/javascript; charset=utf-8')
                    if not path.startswith('/vod-fixture/'):
                        return super().do_GET()
                    name=path.split('/')[-1]
                    if not re.fullmatch(r'(?:master|low|high|direct|active|live|uhd|uhd-master|hdr10)(?:-\d{3})?\.(?:m3u8|mp4|ts)',name):
                        self.send_error(404);return
                    if bounded and name=='active.ts':
                        with active_lock:
                            offline=active_fault['offline']
                            if offline:active_fault['blocked']+=1
                        if offline:
                            self.close_connection=True
                            try:self.connection.shutdown(socket.SHUT_RDWR)
                            except OSError:pass
                            return
                    p=folder/name
                    if not p.is_file():
                        self.send_error(404);return
                    data=p.read_bytes()
                    start,end=0,len(data)-1
                    r=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                    if name=='direct.ts' and active_fault['no_ranges']:
                        with active_lock:active_fault['no_range_calls']+=1
                        r=None
                    if r:
                        start=int(r[1]);end=min(end,int(r[2]) if r[2] else end)
                        if start>end:
                            self.send_response(416);self.send_header('Content-Range',f'bytes */{len(data)}');self.end_headers();return
                    self.send_response(206 if r else 200)
                    self.send_header('Content-Type',{'.mp4':'video/mp4','.ts':'video/mp2t','.m3u8':'application/vnd.apple.mpegurl'}[p.suffix])
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(end-start+1))
                    if r:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                    self.end_headers()
                    try:self.wfile.write(data[start:end+1])
                    except (BrokenPipeError,ConnectionResetError):pass
            server.DB=folder/'legacy.sqlite3';server.PASSWORD='vod-fixture-only'
            server.PUBLIC='';server.RAILWAY=False;server.SESSIONS.clear();server.ATTEMPTS.clear();server.init()
            @contextlib.contextmanager
            def variants(url):
                with provider(url) as stream:
                    data=json.load(stream)
                if parse_qs(urlsplit(url).query).get('action')==['get_vod_streams']:
                    data=[row for row in data if row['stream_id']!=4]+[
                        {'stream_id':4,'category_id':'1','name':'Filme 4','container_extension':'ts'},
                        {'stream_id':4,'category_id':'1','name':'Filme 4','container_extension':'mp4'}]
                    if bounded:
                        for row in data:
                            if row['stream_id']==5:row['container_extension']='ts'
                            if candidate and row['stream_id'] in (6,7):row['container_extension']='mp4'
                            if candidate and row['stream_id']==8:row['container_extension']='m3u8'
                    data.sort(key=lambda row:row['stream_id'])
                if experimental and parse_qs(urlsplit(url).query).get('action')==['get_series_info']:
                    for episodes in data['episodes'].values():
                        for ep in episodes:ep['container_extension']='ts'
                yield io.BytesIO(json.dumps(data).encode())
            jobs=CatalogJobs(folder/'catalog.sqlite3',opener=variants);server.CATALOG_V3=jobs
            if tls:
                cert,key=folder/'tls-cert.pem',folder/'tls-key.pem'
                subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
                context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version=ssl.TLSVersion.TLSv1_2
                context.load_cert_chain(cert,key)
                http=FixtureTLSHTTPServer(('127.0.0.1',0),Handler,context)
            else:
                http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            base=f'{"https" if tls else "http"}://127.0.0.1:{http.server_port}'
            original=jobs.direct.playback
            def fixture(owner,revision,source,token):
                original(owner,revision,source,token)
                kind,ident,ext=jobs.direct._verify(owner,revision,token)
                if kind=='live':
                    return base+'/vod-fixture/'+('live.m3u8' if ident=='2' else 'direct.ts')
                if bounded and kind=='movie' and ident=='5':
                    with active_lock:
                        if active_fault['offline']:
                            active_fault['authorizations']+=1
                            active_fault['offline']=False
                    return base+'/vod-fixture/active.ts'
                if tls and kind=='movie' and ident=='2' and active_fault['http_only']:
                    return 'http://http-only.example.invalid/vod-fixture/direct.ts'
                if experimental and kind=='episode':return base+'/vod-fixture/direct.ts'
                if candidate and kind=='movie' and ident=='6':return base+'/vod-fixture/uhd.mp4'
                if candidate and kind=='movie' and ident=='7':return base+'/vod-fixture/hdr10.mp4'
                if candidate and kind=='movie' and ident=='8':return base+'/vod-fixture/uhd-master.m3u8'
                if ident=='4':return base+'/vod-fixture/'+('direct.ts' if ext=='ts' else 'high.mp4')
                return base+'/vod-fixture/'+{'1':'master.m3u8','2':'direct.ts','3':'high.mp4'}.get(ident,'high.mp4')
            jobs.direct.playback=fixture
            try:
                if tls:
                    # A preconnected socket with no ClientHello must not prevent a
                    # second, certificate-verified client from reaching the fixture.
                    with socket.create_connection(('127.0.0.1',http.server_port),timeout=3):
                        probe=http_client.HTTPSConnection('127.0.0.1',http.server_port,timeout=3,context=ssl.create_default_context(cafile=str(cert)))
                        try:
                            probe.request('GET','/health')
                            reply=probe.getresponse()
                            self.assertEqual(reply.status,200)
                            self.assertTrue(json.loads(reply.read())['ok'])
                        finally:probe.close()
                    print('WV_TLS_ACCEPT_ISOLATION PASS',flush=True)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chromium')
                    ctx=browser.new_context(viewport={'width':1280,'height':720},ignore_https_errors=tls)
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    evidence=[];range_evidence=[]
                    def record(response):
                        path=urlsplit(response.url).path
                        if path.startswith('/vod-fixture/') or path in ('/media/hls.min.js','/media/mpegts.min.js'):
                            evidence.append((path,response.status))
                        if path=='/vod-fixture/active.ts' and response.status==206:
                            content_range=response.headers.get('content-range','')
                            if re.fullmatch(r'bytes \d+-\d+/\d+',content_range):range_evidence.append(content_range)
                    page.on('response',record)
                    page.route('https://covers.example.invalid/**',lambda r:r.fulfill(status=404,body=''))
                    registrations=[]
                    if panel_recovery:
                        # The native MSX interaction handler normally issues this
                        # registration before the Cinema page opens.
                        registered=ctx.request.post(base+'/api/device/register',data={})
                        self.assertEqual(registered.status,200)
                        device=registered.json()
                        page.goto(base+'/health')
                        page.evaluate('token=>localStorage.setItem("wv_native_token",token)',device['token'])
                        page.on('request',lambda r:registrations.append(r.url) if urlsplit(r.url).path=='/api/device/register' else None)
                    initial=page.goto(base+('/tv?from=msx' if panel_recovery else '/tv'))
                    if standard_local:
                        self.assertEqual(initial.status,200)
                        self.assertIn('var cinemaOnly=true;',initial.text())
                        self.assertIn('window.__wvLabBoundedSource=true;',initial.text())
                        native_plugin=ctx.request.get(base+'/msx/plugin.html').text()
                        self.assertNotIn('var cinemaOnly=true;',native_plugin)
                        self.assertIn('nativeHome(cb)',native_plugin)
                        self.assertNotIn('/tv?from=msx',native_plugin)
                        self.assertTrue(page.evaluate('window.isSecureContext && typeof VideoDecoder===\'function\''))
                        print('WV_STANDARD_LOCAL_CINEMA_ROUTE PASS',flush=True)
                    if tls:
                        self.assertTrue(page.evaluate("location.protocol==='https:' && window.isSecureContext && typeof VideoDecoder==='function'"))
                        print('WV_CINEMA_TLS_CONTEXT PASS',flush=True)
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    mac=page.locator('#code').inner_text()
                    response=ctx.request.post(base+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertEqual(response.status,200)
                    if tls:self.assertIn('; Secure',response.headers['set-cookie'])
                    cookie=response.headers['set-cookie'].split(';')[0]
                    def admin(path,data):
                        r=ctx.request.post(base+'/api/admin/'+path,data=data,headers={'Cookie':cookie})
                        self.assertIn(r.status,(200,202))
                    admin('update',{'action':'activate','code':mac,'name':'VOD fixture','days':30})
                    admin('playlists',{'action':'add','code':mac,'name':'VOD fixture','url':'http://example.invalid/get.php?username=fixture&password=test&type=m3u_plus&output=mpegts'})
                    self.assertTrue(jobs.process_one())
                    if not panel_recovery:page.locator('#check').click()
                    expect(page.locator('#catalog')).to_be_visible(timeout=25000)
                    if panel_recovery:
                        expect(page.locator('#activation')).to_be_hidden()
                        expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                        self.assertEqual(mac,device['mac'])
                        self.assertEqual(registrations,[])
                        print('WV_MSX_APP_PANEL_AUTO_HOME PASS',flush=True)
                        audit_home_hero_remote(self,page,'packaged-msx-after-activation')
                    audited_details=set()
                    def audit_geometry(label,selectors):
                        for width,height in ((854,400),(1280,720),(1920,1080)):
                            page.set_viewport_size({'width':width,'height':height})
                            result=page.evaluate("""selectors=>{
                                const rects=selectors.map(selector=>{
                                    const e=document.querySelector(selector),r=e?.getBoundingClientRect();
                                    return {selector,visible:!!r&&r.width>0&&r.height>0,left:r?.left,right:r?.right};
                                });
                                return {width:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,rects};
                            }""",selectors)
                            print('WV_CINEMA_GEOMETRY '+json.dumps({'screen':label,'height':height,**result}),flush=True)
                            self.assertLessEqual(result['overflow'],1,label)
                            for rect in result['rects']:
                                self.assertTrue(rect['visible'],f"{label} {rect}")
                                self.assertGreaterEqual(rect['left'],-1,f"{label} {rect}")
                                self.assertLessEqual(rect['right'],width+1,f"{label} {rect}")
                        page.set_viewport_size({'width':1280,'height':720})
                    def start(n):
                        page.locator('#topNav').get_by_role('button',name='Filmes',exact=True).click()
                        tile=page.locator('.vodGrid .tile').filter(has=page.get_by_text('Filme '+str(n),exact=True))
                        tile.first.click()
                        if candidate and n in (1,2,3) and n not in audited_details:
                            audit_geometry('details-'+str(n),['.detailCinema','#detailTitle','#detailPlay','#detailClose'])
                            audited_details.add(n)
                        page.locator('#detailPlay').click()
                        expect(page.locator('#play')).to_be_visible()
                    def opened(fmt):
                        try:
                            page.wait_for_function("document.getElementById('video').currentTime>0.3 && !document.getElementById('video').paused",timeout=35000)
                        except Exception:
                            state=page.locator('#video').evaluate("""v=>({metric:v._wvMetric?{format:v._wvMetric.format,failure:v._wvMetric.failure,openMs:v._wvMetric.openMs}:null,ready:v.readyState,paused:v.paused,error:v.error&&v.error.code,position:v.currentTime,h264:v.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"'),hls:!!window.Hls&&Hls.isSupported(),ts:!!window.mpegts&&mpegts.isSupported(),message:document.getElementById('playMsg').textContent})""")
                            print('WV_VOD_FAILURE '+json.dumps({'state':state,'requests':evidence[-30:]}),flush=True)
                            raise
                        metric=page.locator('#video').evaluate('(v)=>({format:v._wvMetric.format,openMs:v._wvMetric.openMs,linear:!!v._wvMetric.linearOnly})')
                        self.assertIn(metric['format'],fmt)
                        self.assertIsInstance(metric['openMs'],(int,float))
                        print('WV_VOD_TIMING '+json.dumps(metric),flush=True)
                        return metric
                    def seek_and_pause():
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.getElementById('video').paused")
                        expect(page.locator('#mediaSeek')).to_be_enabled()
                        page.locator('#mediaForward10').click()
                        page.wait_for_function("document.getElementById('video').currentTime>=10 && !document.getElementById('video').seeking",timeout=15000)
                        old=page.locator('#video').evaluate('(v)=>v.currentTime')
                        page.locator('#mediaBack10').click()
                        page.wait_for_function("(old)=>Math.abs(document.getElementById('video').currentTime-(old-10))<1",arg=old,timeout=15000)
                        page.locator('#mediaForward10').click()
                        page.wait_for_function("document.getElementById('video').currentTime>=10 && !document.getElementById('video').seeking",timeout=15000)
                    if panel_recovery:
                        # Use the real profile selection and the real VOD UI, not
                        # a seeded checkpoint or a simulated player.
                        page.locator('#profileShortcut').click()
                        page.get_by_role('button',name=re.compile('Adicionar perfil')).click()
                        page.locator('.profileForm input').fill('Perfil MSX fixture')
                        page.get_by_role('button',name='Salvar',exact=True).click()
                        page.get_by_role('button',name=re.compile('Perfil MSX fixture')).click()
                        registry_key='wv_profiles_v1:'+device['code']
                        profile=page.evaluate('k=>JSON.parse(localStorage.getItem(k)).selected',registry_key)
                        self.assertNotEqual(profile,'principal')
                        status=ctx.request.post(base+'/api/device/status',data={'token':device['token']}).json()
                        self.assertEqual(status['status'],'active')
                        self.assertTrue(status['catalog_ready'])
                        resume_key='wv_resume_v1:'+device['code']+':'+profile
                        start(2)
                        canvas=page.locator('#experimentalTsCanvas')
                        expect(canvas).to_be_visible(timeout=35000)
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='24';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("Math.abs(document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition-24)<.3&&!document.getElementById('mediaToggle').disabled",timeout=20000)
                        page.wait_for_function("k=>Object.values(JSON.parse(localStorage.getItem(k)||'{}')).some(r=>r.name==='Filme 2'&&Math.abs(r.position-24)<.3)",arg=resume_key,timeout=10000)
                        saved=page.evaluate("k=>Object.values(JSON.parse(localStorage.getItem(k))).find(r=>r.name==='Filme 2').position",resume_key)
                        old_principal=page.evaluate("k=>localStorage.getItem(k)",'wv_resume_v1:'+device['code']+':principal')
                        # Block while the actual canvas/player is still open.
                        admin('update',{'action':'block','code':mac})
                        expect(page.locator('#state')).to_contain_text('Dispositivo bloqueado',timeout=30000)
                        expect(canvas).to_have_count(0)
                        expect(page.locator('#play')).to_be_hidden()
                        expect(page.locator('#catalog')).to_be_hidden()
                        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
                        self.assertEqual(registrations,[])
                        self.assertAlmostEqual(page.evaluate("k=>Object.values(JSON.parse(localStorage.getItem(k))).find(r=>r.name==='Filme 2').position",resume_key),saved,delta=.3)
                        print('WV_MSX_APP_BLOCK_STOPS_REAL_CINEMA PASS',flush=True)
                        admin('update',{'action':'unblock','code':mac})
                        expect(page.locator('#activation')).to_be_hidden(timeout=30000)
                        expect(page.locator('#catalog')).to_be_visible()
                        expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                        restored=ctx.request.post(base+'/api/device/status',data={'token':device['token']}).json()
                        for k in ('code','revision','playlist_id','catalog_mode','expires'):
                            self.assertEqual(restored[k],status[k],k)
                        self.assertEqual(page.evaluate('k=>JSON.parse(localStorage.getItem(k)).selected',registry_key),profile)
                        resume=page.locator('.continueTile').filter(has_text='Filme 2')
                        expect(resume).to_have_count(1)
                        expect(resume).to_be_visible()
                        audit_home_hero_remote(self,page,'packaged-msx-after-unblock')
                        resume.click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        page.wait_for_function("p=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>2&&e.confirmedPosition>=p-.3&&e.confirmedPosition<p+3}",arg=saved,timeout=35000)
                        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
                        self.assertEqual(page.evaluate("k=>localStorage.getItem(k)",'wv_resume_v1:'+device['code']+':principal'),old_principal)
                        self.assertEqual(registrations,[])
                        with server.connect() as db:
                            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
                        print('WV_MSX_APP_UNBLOCK_HOME_RESUME_SAME_PROFILE PASS',flush=True)
                        # Exercise the real packaged page's Back handler, not a
                        # native OS exit mock. Legacy key codes represent MSX D-pad inputs.
                        remote_back="""code=>{
                            const event=new KeyboardEvent('keydown',{key:'Unidentified',bubbles:true,cancelable:true});
                            Object.defineProperty(event,'keyCode',{value:code});
                            document.activeElement.dispatchEvent(event);
                            return event.defaultPrevented;
                        }"""
                        self.assertTrue(page.evaluate(remote_back,4))
                        expect(page.locator('#play')).to_be_hidden()
                        expect(resume).to_be_visible()
                        expect(resume).to_be_focused()
                        self.assertTrue(page.evaluate(remote_back,461))
                        expect(page.locator('#topNav [data-nav=home]')).to_be_focused()
                        page.wait_for_function("""[document.scrollingElement,document.documentElement,document.body,document.getElementById('catalog'),document.getElementById('content')].every(n=>!n||Math.abs(n.scrollTop)<=2) &&
                            Array.from(document.querySelectorAll('#content .rail,#content .continueRail')).every(n=>Math.abs(n.scrollLeft)<=2)""")
                        dialog=page.get_by_role('dialog',name='Deseja sair?')
                        expect(dialog).to_be_hidden()
                        self.assertTrue(page.evaluate(remote_back,4))
                        expect(dialog).to_be_visible()
                        expect(page.locator('#cinemaExitCancel')).to_be_focused()
                        page.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        expect(page.locator('#topNav [data-nav=home]')).to_be_focused()
                        print('WV_PACKAGED_MSX_REMOTE_BACK_RETURN_AND_CANCEL PASS',flush=True)
                        # The loopback /health page is the earlier real browser history
                        # entry. Confirming exit must return there; no external host is needed.
                        checkpoint=page.evaluate("k=>Object.values(JSON.parse(localStorage.getItem(k))).find(r=>r.name==='Filme 2').position",resume_key)
                        self.assertGreaterEqual(checkpoint,saved-.3)
                        self.assertTrue(page.evaluate(remote_back,4))
                        expect(dialog).to_be_visible()
                        page.keyboard.press('ArrowRight')
                        expect(page.locator('#cinemaExitConfirm')).to_be_focused()
                        with page.expect_navigation(wait_until='domcontentloaded'):
                            page.keyboard.press('Enter')
                        expect(page).to_have_url(base+'/health')
                        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
                        # Also exercise the real light-motion preference branch on
                        # reopening, without claiming to simulate old TV hardware.
                        page.emulate_media(reduced_motion='reduce')
                        page.goto(base+'/tv?from=msx')
                        expect(page.locator('#catalog')).to_be_visible(timeout=25000)
                        expect(page.locator('#activation')).to_be_hidden()
                        expect(page.locator('body')).to_have_class(re.compile('wv-light-motion'))
                        expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                        expect(resume).to_have_count(1)
                        expect(resume).to_be_visible()
                        self.assertEqual(page.evaluate('k=>JSON.parse(localStorage.getItem(k)).selected',registry_key),profile)
                        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
                        self.assertAlmostEqual(page.evaluate("k=>Object.values(JSON.parse(localStorage.getItem(k))).find(r=>r.name==='Filme 2').position",resume_key),checkpoint,delta=.3)
                        self.assertEqual(registrations,[])
                        audit_home_hero_remote(self,page,'packaged-msx-reopen-reduced-motion')
                        print('WV_PACKAGED_MSX_CONFIRMED_EXIT_REOPEN_SESSION PASS',flush=True)
                        self.assertEqual(errors,[])
                        ctx.close();browser.close()
                        return
                    if experimental:
                        start(2)
                        canvas=page.locator('#experimentalTsCanvas')
                        expect(canvas).to_be_visible(timeout=35000)
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs?.confirmedPosition>1",timeout=35000)
                        expect(page.locator('#mediaSeek')).to_be_enabled()
                        self.assertGreater(canvas.evaluate("(c)=>c._wvTs.drawn"),0)
                        expect(page.locator('.wvFullLoading:visible')).to_have_count(0)
                        print('WV_TS_FIRST_FRAME_AND_LOADING_RELEASE PASS',flush=True)
                        if candidate:
                            audit_geometry('direct-ts-player',['#experimentalTsCanvas','#mediaSeek','#mediaBack10','#mediaForward10','#mediaToggle','#mediaTracks'])
                            self.assertEqual(ctx.request.get(base+'/lab-ts/unknown.mjs').status,404)
                            page.locator('#playDiagnostics').click()
                            report=page.locator('.diagnosticReport').input_value()
                            self.assertIn('Motor: MPEG-TS · WebCodecs',report)
                            self.assertIn('Estado: Reprodução iniciada',report)
                            if standard_local:
                                self.assertTrue(canvas.evaluate("c=>c._wvTs.url.startsWith(location.origin+'/vod-fixture/direct.ts')"))
                                self.assertTrue(any(p=='/vod-fixture/direct.ts' and status==206 for p,status in evidence))
                                print('WV_STANDARD_LOCAL_TS_BYTES PASS',flush=True)
                            self.assertRegex(report,r'Pico de cache externo: [0-9]+\.[0-9]+ MiB')
                            self.assertRegex(report,r'Pico de leituras simultâneas: [1-8]')
                            for forbidden in (base,'/vod-fixture/','Filme 2','http://','https://'):
                                self.assertNotIn(forbidden,report)
                            page.keyboard.press('Escape')
                            print('WV_TS_DIAGNOSTIC '+json.dumps({'engine':True,'cache':True,'concurrency':True,'privacy':True}),flush=True)
                            # Cinema mode must consult the TS engine, not the hidden HTML video.
                            cinema=page.locator('#cinemaToggle')
                            if standard_local:
                                expect(cinema).to_be_hidden()
                                expect(cinema).to_have_attribute('aria-pressed','true')
                            elif cinema.get_attribute('aria-pressed')!='true':
                                cinema.click()
                            page.wait_for_function("document.querySelector('#play').classList.contains('cinemaIdle')",timeout=8000)
                            expect(canvas).to_be_focused()
                            if standard_local:
                                before=canvas.evaluate("c=>{const e=c._wvTs;window.__wvIdleEngine=e;return [e.currentTime,e.drawn]}")
                                page.keyboard.press('ArrowRight')
                                expect(page.locator('#play')).not_to_have_class(re.compile(r'\bcinemaIdle\b'))
                                expect(page.locator('#mediaSeek')).to_be_focused()
                                page.wait_for_function("""([p,d])=>{const e=window.__wvIdleEngine;
                                    return e===document.querySelector('#experimentalTsCanvas')._wvTs&&e.drawn>d&&
                                    e.confirmedPosition>=p+9.5&&e.confirmedPosition<p+12&&!document.getElementById('mediaToggle').disabled;
                                }""",arg=before,timeout=15000)
                                # A vertical command moves focus, never starts another decoder session.
                                page.evaluate("window.__wvIdleSession=window.__wvIdleEngine.session")
                                page.keyboard.press('ArrowDown')
                                expect(page.locator('#mediaToggle')).to_be_focused()
                                page.keyboard.press('ArrowUp')
                                expect(page.locator('#mediaSeek')).to_be_focused()
                                self.assertTrue(page.evaluate("window.__wvIdleEngine.session===window.__wvIdleSession"))
                                page.keyboard.press('Enter')
                                page.wait_for_function("window.__wvIdleEngine.paused&&!document.getElementById('mediaToggle').disabled")
                                expect(page.locator('#mediaToggle')).to_be_focused()
                                page.keyboard.press('Enter')
                                page.wait_for_function("!window.__wvIdleEngine.paused&&!document.getElementById('mediaToggle').disabled")
                                page.evaluate("delete window.__wvIdleEngine;delete window.__wvIdleSession")
                                print('WV_STANDARD_LOCAL_TS_IDLE_REMOTE PASS',flush=True)
                            else:
                                page.keyboard.press('ArrowRight')
                                expect(page.locator('#play')).not_to_have_class(re.compile(r'\bcinemaIdle\b'))
                                expect(page.locator('#back')).to_be_focused()
                                # Only the non-Cinema-only fixture has a visible mode switch.
                                cinema.click()
                                expect(cinema).to_have_attribute('aria-pressed','false')
                            print('WV_TS_CINEMA_IDLE '+json.dumps({'autoHide':True,'visibleCanvasFocus':True,'remoteWake':True}),flush=True)
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='17';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("Math.abs(document.querySelector('#experimentalTsCanvas')._wvTs.currentTime-17)<.15 && !document.getElementById('mediaSeek').disabled")
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition>=18",timeout=15000)
                        checkpoint=canvas.evaluate("(c)=>c._wvTs.confirmedPosition")
                        if bounded:
                            traffic=canvas.evaluate("(c)=>c._wvTs.rangeMetrics")
                            self.assertGreater(traffic['bytes'],0)
                            self.assertLessEqual(traffic['peakCacheBytes'],7*1024*1024)
                            print('WV_TS_CINEMA_RANGE '+json.dumps({'phase':'first-open-and-seek','bytes':traffic['bytes'],'sourceBytes':(folder/'direct.ts').stat().st_size,'calls':traffic['calls'],'peakCacheBytes':traffic['peakCacheBytes']}),flush=True)
                        page.keyboard.press('Escape')
                        expect(canvas).to_have_count(0)
                        page.reload()
                        resume=page.locator('.continueTile').filter(has_text='Filme 2')
                        expect(resume).to_be_visible()
                        media_faults=[];status_faults=[];authorized=[]
                        def drop_ts(route):
                            if not status_faults:
                                media_faults.append(time.monotonic());route.abort('connectionreset')
                            else:route.continue_()
                        def fail_status_once(route):
                            if media_faults and not status_faults:
                                status_faults.append(time.monotonic())
                                route.fulfill(status=503,content_type='application/json',body='{"error":"fixture unavailable"}')
                            else:route.continue_()
                        def watch_authorization(route):
                            if media_faults:authorized.append(time.monotonic())
                            route.continue_()
                        page.route('**/vod-fixture/direct.ts',drop_ts)
                        page.route('**/api/device/status',fail_status_once)
                        page.route('**/api/device/xtream/play',watch_authorization)
                        resume.click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        page.wait_for_function("(p)=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>3&&e.confirmedPosition>=p-.3&&e.confirmedPosition<p+3}",arg=checkpoint,timeout=45000)
                        resumed=canvas.evaluate("(c)=>c._wvTs.confirmedPosition")
                        self.assertGreater(len(media_faults),0)
                        self.assertEqual(len(status_faults),1)
                        self.assertGreater(len(authorized),0)
                        recovery_ms=round((time.monotonic()-media_faults[0])*1000)
                        print('WV_TS_CINEMA_RECONNECT '+json.dumps({'mode':'automatic-reopen-after-initial-media-reset-and-status-503','checkpoint':checkpoint,'resumed':resumed,'elapsedMs':recovery_ms,'mediaFaults':len(media_faults),'freshPlayAuthorizations':len(authorized)}),flush=True)
                        page.unroute('**/vod-fixture/direct.ts')
                        page.unroute('**/api/device/status')
                        page.unroute('**/api/device/xtream/play')
                        if standard_local:
                            page.wait_for_function("!document.getElementById('mediaToggle').disabled")
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused&&!document.getElementById('mediaToggle').disabled")
                            page.locator('#mediaSeek').evaluate("(e)=>{e.value='25';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                            page.wait_for_function("Math.abs(document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition-25)<.2&&!document.getElementById('mediaToggle').disabled")
                            page.keyboard.press('Escape')
                            expect(canvas).to_have_count(0)
                            expect(resume).to_be_focused()
                            self.assertGreater(float(resume.locator('.continueFill').evaluate("e=>parseFloat(e.style.width)")),65)
                            resume.click()
                            page.wait_for_function("()=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>2&&e.confirmedPosition>=24.8&&e.confirmedPosition<28}",timeout=35000)
                            print('WV_TS_HISTORY_FRESH_RESUME_NO_RELOAD PASS',flush=True)
                        page.keyboard.press('Escape')
                        if standard_local:
                            # The full history grid must also rebuild its captured
                            # checkpoint and preserve the title's logical focus.
                            page.locator('.continueSection').get_by_role('button',name='Ver todos →',exact=True).click()
                            recent_tile=page.locator('.recentHistoryTile').filter(has=page.get_by_text('Filme 2',exact=True))
                            expect(recent_tile).to_be_visible()
                            recent_tile.click()
                            page.wait_for_function("()=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>2&&e.confirmedPosition>=24.8&&e.confirmedPosition<29&&!document.getElementById('mediaToggle').disabled}",timeout=35000)
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused&&!document.getElementById('mediaToggle').disabled")
                            page.locator('#mediaSeek').evaluate("(e)=>{e.value='12';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                            page.wait_for_function("Math.abs(document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition-12)<.2&&!document.getElementById('mediaToggle').disabled")
                            page.keyboard.press('Escape')
                            expect(canvas).to_have_count(0)
                            expect(recent_tile).to_be_focused()
                            recent_tile.click()
                            page.wait_for_function("()=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>2&&e.confirmedPosition>=11.8&&e.confirmedPosition<15}",timeout=35000)
                            page.keyboard.press('Escape')
                            expect(recent_tile).to_be_focused()
                            page.locator('#topNav [data-nav=home]').click()
                            expect(resume).to_be_visible()
                            print('WV_TS_FULL_HISTORY_FRESH_RESUME PASS',flush=True)
                        # A failed open schedules recovery; leaving before the
                        # delay must cancel it, not reopen a title in another profile.
                        canceled_faults=[];late_authorizations=[]
                        def cancel_media(route):
                            canceled_faults.append(time.monotonic());route.abort('connectionreset')
                        def cancel_authorization(route):
                            if canceled_faults:late_authorizations.append(time.monotonic())
                            route.continue_()
                        page.route('**/vod-fixture/direct.ts',cancel_media)
                        page.route('**/api/device/xtream/play',cancel_authorization)
                        page.locator('.continueTile').filter(has_text='Filme 2').click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        expect(page.locator('#playMsg')).to_contain_text('Reconectando',timeout=15000)
                        page.keyboard.press('Escape')
                        expect(canvas).to_have_count(0)
                        page.locator('#profileShortcut').click()
                        page.wait_for_timeout(3400)
                        self.assertTrue(canceled_faults)
                        self.assertEqual(late_authorizations,[])
                        expect(canvas).to_have_count(0)
                        page.unroute('**/vod-fixture/direct.ts')
                        page.unroute('**/api/device/xtream/play')
                        print('WV_TS_CANCEL_RETRY '+json.dumps({'mediaFaults':len(canceled_faults),'lateAuthorizations':len(late_authorizations),'playerClosed':True}),flush=True)
                        page.get_by_role('button',name=re.compile('Adicionar perfil')).click()
                        page.locator('.profileForm input').fill('Perfil fixture B')
                        page.get_by_role('button',name='Salvar',exact=True).click()
                        page.get_by_role('button',name=re.compile('Perfil fixture B')).click()
                        expect(page.locator('.continueTile').filter(has_text='Filme 2')).to_have_count(0)
                        start(2)
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                        second=canvas.evaluate("(c)=>c._wvTs.confirmedPosition")
                        self.assertLess(second,5)
                        page.keyboard.press('Escape')
                        page.locator('#profileShortcut').click()
                        page.get_by_role('button',name=re.compile('Principal')).click()
                        expect(page.locator('.continueTile').filter(has_text='Filme 2')).to_be_visible()
                        page.locator('#topNav').get_by_role('button',name='Séries',exact=True).click()
                        page.locator('.vodGrid .tile').first.click()
                        page.locator('#detailPlay').click()
                        page.get_by_role('button',name=re.compile('Piloto')).click()
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                        if page.locator('#marathonToggle').get_attribute('aria-pressed')!='true':
                            page.locator('#marathonToggle').click()
                        # Real seek then natural end; do not manufacture a media ended event.
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='34';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        expect(page.locator('#marathonPanel')).to_be_visible(timeout=15000)
                        expect(page.locator('#marathonTitle')).to_contain_text('Segundo episódio')
                        # A real seek while the countdown is visible must cancel it.
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='28';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        expect(page.locator('#marathonPanel')).to_be_hidden()
                        page.wait_for_function("Math.abs(document.querySelector('#experimentalTsCanvas')._wvTs.currentTime-28)<.15 && !document.getElementById('mediaSeek').disabled")
                        expect(page.locator('#playTitle')).to_contain_text('Piloto')
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition>=28 && document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition<32")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='34';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        expect(page.locator('#marathonPanel')).to_be_visible(timeout=15000)
                        expect(page.locator('#marathonTitle')).to_contain_text('Segundo episódio')
                        countdown_start=time.monotonic()
                        # No click: exercise the existing ten-second countdown.
                        expect(page.locator('#playTitle')).to_contain_text('Segundo episódio',timeout=35000)
                        countdown_ms=round((time.monotonic()-countdown_start)*1000)
                        self.assertGreaterEqual(countdown_ms,8500)
                        page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                        nextPosition=canvas.evaluate("(c)=>c._wvTs.confirmedPosition")
                        self.assertLess(nextPosition,5)
                        page.keyboard.press('Escape')
                        if bounded:
                            start(5)
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                            page.locator('#mediaTracks').click()
                            # ISO-639 must come from the actual PMT/PID mapping, not track order.
                            audio_tracks=canvas.evaluate('(c)=>c._wvTs.audioTracks')
                            self.assertEqual(len(audio_tracks),2)
                            self.assertEqual([t['language'] for t in audio_tracks],['por','eng'])
                            self.assertEqual(len({t['pid'] for t in audio_tracks}),2)
                            self.assertTrue(all(isinstance(t['pid'],int) for t in audio_tracks))
                            print('WV_TS_AUDIO_METADATA '+json.dumps({'tracks':audio_tracks,'languageMetadataSupported':audio_tracks[1]['language']=='eng'}),flush=True)
                            english=page.get_by_role('button',name=re.compile('Faixa 2.*Inglês'))
                            expect(english).to_be_enabled()
                            english.click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.track===1")
                            expect(english).to_have_attribute('aria-pressed','true')
                            page.keyboard.press('Escape')
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>=12",timeout=40000)
                            page.evaluate("window.__wvPreviousEngine=document.querySelector('#experimentalTsCanvas')._wvTs")
                            before=canvas.evaluate("(c)=>c._wvTs.confirmedPosition")
                            with active_lock:active_fault['offline']=True
                            # No transport commands. The origin drops actual sockets
                            # on the next range read; the normal authorized retry restores it.
                            page.wait_for_function("""()=>{
                                const old=window.__wvPreviousEngine,e=document.querySelector('#experimentalTsCanvas')?._wvTs;
                                return old&&old.closed&&e&&e!==old&&e.drawn>3&&e.confirmedPosition>=old.confirmedPosition+.5
                            }""",timeout=60000)
                            result=page.evaluate("""()=>({checkpoint:window.__wvPreviousEngine.confirmedPosition,
                                resumed:document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition})""")
                            self.assertGreaterEqual(result['checkpoint'],before)
                            self.assertLess(result['resumed'],result['checkpoint']+3)
                            self.assertGreater(active_fault['blocked'],0)
                            self.assertEqual(active_fault['authorizations'],1)
                            self.assertEqual(canvas.evaluate('(c)=>c._wvTs.track'),1)
                            self.assertEqual(canvas.evaluate('(c)=>c._wvTs.audioTracks[1].language'),'eng')
                            print('WV_TS_CINEMA_ACTIVE '+json.dumps({**result,'before':before,'blockedRequests':active_fault['blocked'],'freshAuthorizations':active_fault['authorizations'],'restoredAudioTrack':1,'language':audio_tracks[1]['language']}),flush=True)
                            page.evaluate("delete window.__wvPreviousEngine")
                            page.keyboard.press('Escape')
                        if bounded and seek_chunk:
                            start(5)
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')?._wvTs?.confirmedPosition>0.5",timeout=35000)
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused")
                            range_before=len(range_evidence);authorizations=[]
                            def observe_authorization(req):
                                if urlsplit(req.url).path in ('/api/device/xtream/play','/api/device/catalog/play'):authorizations.append(1)
                            page.on('request',observe_authorization)
                            page.evaluate("""()=>{const e=document.querySelector('#experimentalTsCanvas')._wvTs;
                                window.__wvSeekEngine=e;
                                const analyser=e.audio.createAnalyser();analyser.fftSize=2048;
                                analyser.connect(e.audio.destination);e.destination=analyser;
                                window.__wvSeekAnalyser=analyser;}""")
                            try:
                                for target in (65,15,45):
                                    drawn=canvas.evaluate('(c)=>c._wvTs.drawn')
                                    page.locator('#mediaSeek').evaluate("(e,t)=>{e.value=String(t);e.dispatchEvent(new Event('change',{bubbles:true}))}",target)
                                    page.wait_for_function("([t,drawn])=>{const e=document.querySelector('#experimentalTsCanvas')._wvTs;return e===window.__wvSeekEngine&&e.paused&&e.drawn>drawn&&Math.abs(e.confirmedPosition-t)<.2&&!document.getElementById('mediaForward10').disabled}",arg=[target,drawn],timeout=20000)
                                    if target==65 and candidate:
                                        # Actual paused decoder reaches bounded backpressure without
                                        # repeatedly waking either producer or increasing its queues.
                                        page.wait_for_function("()=>{const s=window.__wvSeekEngine.session;return s.waiters.video&&s.waiters.audio}",timeout=10000)
                                        queues=page.evaluate("()=>{const s=window.__wvSeekEngine.session;return [s.queueWaits.video,s.queueWaits.audio,s.frames.length,s.nodes.size]}")
                                        page.wait_for_timeout(500)
                                        self.assertEqual(page.evaluate("()=>{const s=window.__wvSeekEngine.session;return [s.queueWaits.video,s.queueWaits.audio,s.frames.length,s.nodes.size]}"),queues)
                                        print('WV_TS_PAUSED_QUEUE_STABLE_REAL PASS '+json.dumps({'frames':queues[2],'audioNodes':queues[3],'producerWakeupsDuringPause':0}),flush=True)
                                    # Time-coded audio: the first track is 440 Hz before 30s and
                                    # 660 Hz after 30s. Observe the decoded PCM from the actual
                                    # Web Audio graph, rather than trusting the timeline or metadata.
                                    if target in (15,45):
                                        page.locator('#mediaToggle').click()
                                        page.wait_for_function("""([target,hz])=>{const e=window.__wvSeekEngine,a=window.__wvSeekAnalyser;
                                            if(e.paused||e.confirmedPosition<target+.3||e.confirmedPosition>target+3)return false;
                                            const pcm=new Float32Array(a.fftSize);a.getFloatTimeDomainData(pcm);
                                            const rms=Math.sqrt(pcm.reduce((s,x)=>s+x*x,0)/pcm.length);
                                            const bins=new Float32Array(a.frequencyBinCount);a.getFloatFrequencyData(bins);
                                            const step=e.audio.sampleRate/a.fftSize;
                                            let peak=Math.ceil(200/step);
                                            for(let i=peak+1;i<=Math.floor(1200/step);i++)if(bins[i]>bins[peak])peak=i;
                                            return rms>.005&&Math.abs(peak*step-hz)<35;
                                        }""",arg=[target,440 if target==15 else 660],timeout=10000)
                                        page.locator('#mediaToggle').click()
                                        page.wait_for_function('window.__wvSeekEngine.paused')
                                        print('WV_TS_SEEK_DECODED_AUDIO PASS '+json.dumps({'target':target,'expectedHz':440 if target==15 else 660}),flush=True)
                                self.assertGreater(len(range_evidence),range_before,'At least one real HTTP 206 range must arrive during distant seeks')
                                self.assertEqual(authorizations,[],'Distant seek must keep the existing authorization')
                                print('WV_TS_DISTANT_SEEK_CONFIRMED PASS '+json.dumps({'targets':[65,15,45],'newRanges':len(range_evidence)-range_before,'newAuthorizations':0,'sameEngine':True}),flush=True)
                            finally:
                                page.remove_listener('request',observe_authorization)
                                page.evaluate("delete window.__wvSeekEngine;delete window.__wvSeekAnalyser")
                            traffic=canvas.evaluate('(c)=>c._wvTs.rangeMetrics')
                            size=(folder/'active.ts').stat().st_size
                            print('WV_TS_CINEMA_SEEK_BANDWIDTH '+json.dumps({'seekChunk':seek_chunk,'bytes':traffic['bytes'],'sourceBytes':size,'calls':traffic['calls'],'peakCacheBytes':traffic['peakCacheBytes']}),flush=True)
                            self.assertLessEqual(traffic['bytes'],size)
                            self.assertLessEqual(traffic['peakCacheBytes'],7*1024*1024)
                            # Regression: reconnect after a failed distant seek must
                            # restore the last rendered early frame, not the old
                            # persistent checkpoint (45s) or the failed target.
                            page.evaluate("window.__wvEarlyEngine=document.querySelector('#experimentalTsCanvas')._wvTs")
                            try:
                                drawn=canvas.evaluate('(c)=>c._wvTs.drawn')
                                page.locator('#mediaSeek').evaluate("(e)=>{e.value='4';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                                page.wait_for_function("drawn=>{const e=document.querySelector('#experimentalTsCanvas')._wvTs;return e===window.__wvEarlyEngine&&e.paused&&e.drawn>drawn&&Math.abs(e.confirmedPosition-4)<.2&&!document.getElementById('mediaForward10').disabled}",arg=drawn,timeout=20000)
                                early=canvas.evaluate('(c)=>c._wvTs.confirmedPosition')
                                # A delayed event from the hidden HTML5 element must never
                                # overwrite the genuine TS checkpoint or retry position.
                                record="""()=>Object.keys(localStorage).filter(k=>k.includes('wv_resume_v1')).flatMap(k=>Object.values(JSON.parse(localStorage.getItem(k)||'{}')).filter(r=>r.name==='Filme 5').map(r=>r.position))"""
                                saved_before=page.evaluate(record)
                                self.assertEqual(len(saved_before),1)
                                self.assertAlmostEqual(saved_before[0],early,delta=.2)
                                page.locator('#video').evaluate("""v=>{
                                    if(!v.classList.contains('hidden'))throw Error('Unexpected active HTML5 element');
                                    const stale={readyState:2,currentTime:70,duration:90,seeking:false,ended:false,paused:true,error:null};
                                    const descriptors=Object.fromEntries(Object.keys(stale).map(k=>[k,Object.getOwnPropertyDescriptor(v,k)]));
                                    try{
                                        for(const [k,value] of Object.entries(stale))Object.defineProperty(v,k,{value,configurable:true});
                                        for(const event of ['loadedmetadata','seeked','timeupdate','pause'])v.dispatchEvent(new Event(event));
                                    }finally{for(const k of Object.keys(stale)){if(descriptors[k])Object.defineProperty(v,k,descriptors[k]);else delete v[k]}}
                                }""")
                                self.assertEqual(page.evaluate(record),saved_before)
                                print('WV_TS_HIDDEN_NATIVE_CHECKPOINT_ISOLATION PASS',flush=True)
                                with active_lock:
                                    blocked_before=active_fault['blocked']
                                    auth_before=active_fault['authorizations']
                                    active_fault['offline']=True
                                page.locator('#mediaSeek').evaluate("(e)=>{e.value='80';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                                page.wait_for_function("""early=>{
                                    const old=window.__wvEarlyEngine,e=document.querySelector('#experimentalTsCanvas')?._wvTs;
                                    return old&&old.closed&&e&&e!==old&&e.drawn>3&&e.confirmedPosition>=early+.3
                                }""",arg=early,timeout=60000)
                                recovery=page.evaluate("""()=>({checkpoint:window.__wvEarlyEngine.confirmedPosition,
                                    resumed:document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition})""")
                                self.assertAlmostEqual(recovery['checkpoint'],early,delta=.2)
                                self.assertLess(recovery['resumed'],early+3)
                                with active_lock:
                                    blocked=active_fault['blocked']-blocked_before
                                    authorized=active_fault['authorizations']-auth_before
                                self.assertGreater(blocked,0)
                                self.assertEqual(authorized,1)
                                print('WV_TS_EARLY_RETRY_REAL PASS '+json.dumps({**recovery,'early':early,'failedTarget':80,'blockedRequests':blocked,'freshAuthorizations':authorized}),flush=True)
                            finally:
                                with active_lock:active_fault['offline']=False
                                page.evaluate('delete window.__wvEarlyEngine')
                            # Pause at a genuinely rendered frame before leaving.
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused")
                            early_saved=canvas.evaluate('(c)=>c._wvTs.confirmedPosition')
                            self.assertGreaterEqual(early_saved,4)
                            self.assertLess(early_saved,10)
                            page.keyboard.press('Escape')
                            expect(canvas).to_have_count(0)
                            page.reload()
                            resume_early=page.locator('.continueTile').filter(has_text='Filme 5')
                            expect(resume_early).to_have_count(1)
                            expect(resume_early).to_be_visible()
                            resume_early.click()
                            if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                            page.wait_for_function("(p)=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>3&&e.confirmedPosition>=p-.3&&e.confirmedPosition<p+3}",arg=early_saved,timeout=35000)
                            early_reopened=canvas.evaluate('(c)=>c._wvTs.confirmedPosition')
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs.paused")
                            drawn=canvas.evaluate('(c)=>c._wvTs.drawn')
                            page.locator('#mediaSeek').evaluate("(e)=>{e.value='0';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                            page.wait_for_function("drawn=>{const e=document.querySelector('#experimentalTsCanvas')._wvTs;return e.paused&&e.drawn>drawn&&e.confirmedPosition<.2&&!document.getElementById('mediaForward10').disabled}",arg=drawn,timeout=20000)
                            page.keyboard.press('Escape')
                            expect(canvas).to_have_count(0)
                            page.reload()
                            resume_zero=page.locator('.continueTile').filter(has_text='Filme 5')
                            expect(resume_zero).to_have_count(1)
                            expect(resume_zero).to_be_visible()
                            resume_zero.click()
                            if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                            page.wait_for_function("()=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e&&e.drawn>3&&e.confirmedPosition>=.3&&e.confirmedPosition<3}",timeout=35000)
                            zero_reopened=canvas.evaluate('(c)=>c._wvTs.confirmedPosition')
                            print('WV_TS_EARLY_REOPEN_REAL PASS '+json.dumps({'saved':early_saved,'reopened':early_reopened,'resetToZero':True,'zeroReopened':zero_reopened,'sameProfile':True,'uniqueHistoryCard':True}),flush=True)
                            page.keyboard.press('Escape')
                        if dvb_menu:
                            overlay=page.locator('#experimentalTsSubtitleCanvas')
                            state="document.querySelector('#experimentalTsCanvas')._wvTs"
                            visible="(()=>{const c=document.querySelector('#experimentalTsSubtitleCanvas');return !!c&&c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)})()"
                            def paused_dvb():
                                start(5)
                                expect(overlay).to_be_visible(timeout=35000)
                                page.wait_for_function(state+"?.confirmedPosition>0.5",timeout=35000)
                                page.locator('#mediaToggle').click()
                                page.wait_for_function(state+".paused")
                                # The shared UI range uses step=1; 2s lies inside the 1–3s DVB cue.
                                page.locator('#mediaSeek').evaluate("(e)=>{e.value='2';if(e.value!=='2')throw Error('Unexpected range quantization');e.dispatchEvent(new Event('change',{bubbles:true}))}")
                                try:
                                    page.wait_for_function("Math.abs("+state+".confirmedPosition-2)<.15 && !document.getElementById('mediaSeek').disabled",timeout=20000)
                                except Exception:
                                    print('WV_TS_DVB_MENU_SEEK_FAILURE '+json.dumps(page.evaluate("""()=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs,b=document.querySelector('#mediaSeek');return {position:e?.currentTime,confirmed:e?.confirmedPosition,paused:e?.paused,error:e?.error?.message,step:b.step,value:b.value,disabled:b.disabled}}""")),flush=True)
                                    raise
                                page.locator('#mediaTracks').click()
                                return page.get_by_role('button',name=re.compile('Português · DVB'))
                            portuguese=paused_dvb()
                            off=page.get_by_role('button',name=re.compile('Desativadas'))
                            expect(portuguese).to_be_enabled()
                            expect(off).to_have_attribute('aria-pressed','true')
                            page.evaluate("window.__wvDvbSession=document.querySelector('#experimentalTsCanvas')._wvTs.session")
                            portuguese.focus();page.keyboard.press('Enter')
                            expect(portuguese).to_have_attribute('aria-pressed','true')
                            page.wait_for_function(visible,timeout=15000)
                            self.assertTrue(page.evaluate(state+".session===window.__wvDvbSession && "+state+".paused"))
                            off.click()
                            expect(off).to_have_attribute('aria-pressed','true')
                            page.wait_for_function("!("+visible+")")
                            portuguese.click()
                            page.wait_for_function(visible,timeout=15000)
                            page.keyboard.press('Escape')
                            page.keyboard.press('Escape')
                            expect(overlay).to_have_count(0)
                            page.reload();expect(page.locator('#catalog')).to_be_visible()
                            portuguese=paused_dvb()
                            expect(portuguese).to_have_attribute('aria-pressed','true')
                            page.wait_for_function(visible,timeout=15000)
                            page.keyboard.press('Escape');page.keyboard.press('Escape')
                            page.locator('#profileShortcut').click()
                            page.get_by_role('button',name=re.compile('Perfil fixture B')).click()
                            portuguese=paused_dvb()
                            expect(off).to_have_attribute('aria-pressed','true')
                            self.assertFalse(page.evaluate(visible))
                            page.keyboard.press('Escape');page.keyboard.press('Escape')
                            page.locator('#profileShortcut').click()
                            page.get_by_role('button',name=re.compile('Principal')).click()
                            portuguese=paused_dvb()
                            expect(portuguese).to_have_attribute('aria-pressed','true')
                            page.wait_for_function(visible,timeout=15000)
                            self.assertEqual(page.evaluate(state+".subtitleErrors"),0)
                            page.keyboard.press('Escape');page.keyboard.press('Escape')
                            expect(overlay).to_have_count(0)
                            print('WV_TS_DVB_MENU_E2E '+json.dumps({'keyboardSelection':True,'realPixels':True,'offCleared':True,'sameSession':True,'reloadPreserved':True,'profileIsolation':True,'overlayRemoved':True}),flush=True)
                        self.assertTrue(any(p=='/vod-fixture/direct.ts' for p,status in evidence))
                        self.assertFalse(any(p.endswith('.mp4') or p.endswith('.m3u8') for p,status in evidence))
                        if candidate:
                            # All three formats use the actual /tv server route and shared controls.
                            for ident,formats in ((1,('HLS.js','HLS nativo')),(3,('HTML5',))):
                                start(ident)
                                opened(formats)
                                audit_geometry('player-'+str(ident),['#video','#mediaSeek','#mediaBack10','#mediaForward10','#mediaToggle','#mediaTracks'])
                                for control in ('#mediaSeek','#mediaBack10','#mediaForward10','#mediaToggle','#mediaTracks'):
                                    expect(page.locator(control)).to_be_visible()
                                    expect(page.locator(control)).to_be_enabled()
                                seek_and_pause()
                                position=page.locator('#video').evaluate('(v)=>v.currentTime')
                                page.keyboard.press('Escape')
                                page.reload()
                                tile=page.locator('.continueTile').filter(has_text='Filme '+str(ident))
                                expect(tile).to_be_visible(timeout=15000)
                                tile.click()
                                if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                                page.wait_for_function("(p)=>document.getElementById('video').currentTime>=p-1 && !document.getElementById('video').seeking",arg=position,timeout=35000)
                                page.keyboard.press('Escape')
                                print('WV_CANDIDATE_RESUME '+json.dumps({'id':ident,'checkpoint':position,'resume':True}),flush=True)
                            print('WV_CANDIDATE_THREE_FORMATS '+json.dumps({'hls':True,'directTs':True,'mp4':True,'sharedControls':True,'actualServerRoute':True}),flush=True)
                            start(6)
                            opened(('HTML5',))
                            self.assertEqual(page.locator('#video').evaluate('(v)=>[v.videoWidth,v.videoHeight]'),[3840,2160])
                            self.assertTrue(any(p=='/vod-fixture/uhd.mp4' and status in (200,206) for p,status in evidence))
                            page.keyboard.press('Escape')
                            print('WV_UHD_SDR_DECODE PASS '+json.dumps({'width':3840,'height':2160,'hdrOutputVerified':False}),flush=True)
                            declared=page.locator('#video').evaluate('v=>v.canPlayType(\'video/mp4; codecs="hvc1.2.4.L153.B0"\')')
                            if declared in ('maybe','probably'):
                                start(7)
                                opened(('HTML5',))
                                self.assertEqual(page.locator('#video').evaluate('(v)=>[v.videoWidth,v.videoHeight]'),[3840,2160])
                                self.assertTrue(any(p=='/vod-fixture/hdr10.mp4' and status in (200,206) for p,status in evidence))
                                page.keyboard.press('Escape')
                                print('WV_HDR10_DECODE PASS '+json.dumps({'codec':'HEVC Main 10','resolution':'3840x2160','physicalHdrOutputVerified':False}),flush=True)
                            else:
                                print('WV_HDR10_DECODE UNVERIFIED: browser does not declare HEVC Main 10 support; physical HDR qualification remains required',flush=True)
                            # Use the actual profile setting, then verify HLS.js configuration and decoded dimensions.
                            page.locator('#settingsShortcut').click()
                            page.get_by_role('button',name=re.compile('Player e buffer')).click()
                            quality=page.get_by_role('button',name=re.compile('Qualidade dos filmes e séries'))
                            expect(quality).to_contain_text('Automática')
                            quality.click()
                            expect(quality).to_contain_text('4K / HDR')
                            page.keyboard.press('Escape')
                            # Native HLS is a valid production choice. Test it when declared,
                            # then isolate the library branch without altering app behavior.
                            native=page.locator('#video').evaluate("v=>v.canPlayType('application/vnd.apple.mpegurl')")
                            if native:
                                start(8)
                                opened(('HLS nativo',))
                                self.assertEqual(page.locator('#video').evaluate('(v)=>[v.videoWidth,v.videoHeight]'),[3840,2160])
                                page.keyboard.press('Escape')
                                print('WV_UHD_NATIVE_HLS_DECODE PASS',flush=True)
                            before=len(evidence)
                            page.evaluate("""()=>{const v=document.getElementById('video');const original=v.canPlayType;v.canPlayType=function(type){if(type==='application/vnd.apple.mpegurl')return '';return original.call(this,type)}}""")
                            try:
                                start(8)
                                opened(('HLS.js',))
                                self.assertEqual(page.locator('#video').evaluate('(v)=>[v.videoWidth,v.videoHeight]'),[3840,2160])
                                self.assertTrue(page.locator('#video').evaluate('(v)=>v._wvMediaEngine.autoLevelEnabled && v._wvMediaEngine.config.capLevelToPlayerSize===false'))
                                self.assertTrue(any(p.startswith('/vod-fixture/uhd-') and p.endswith('.ts') and status in (200,206) for p,status in evidence[before:]))
                                page.keyboard.press('Escape')
                            finally:
                                page.locator('#video').evaluate('v=>{delete v.canPlayType}')
                            page.locator('#settingsShortcut').click()
                            page.get_by_role('button',name=re.compile('Player e buffer')).click()
                            expect(quality).to_contain_text('4K / HDR')
                            quality.click()
                            expect(quality).to_contain_text('Automática')
                            page.keyboard.press('Escape')
                            print('WV_UHD_HLS_DECODE PASS '+json.dumps({'width':3840,'height':2160,'adaptive':True,'profileSetting':True,'hdrOutputVerified':False}),flush=True)
                            # Exercise the web Cinema route used by MSX, with the
                            # same already activated synthetic device token.
                            # This tests the route, not a physical MSX WebView.
                            page.evaluate("""()=>{const t=localStorage.getItem('wv_device_token');if(!t)throw Error('Missing activated fixture token');localStorage.setItem('wv_native_token',t)}""")
                            page.goto(base+'/tv?from=msx')
                            expect(page.locator('#catalog')).to_be_visible(timeout=15000)
                            expect(page.locator('#exitMsx')).to_be_visible()
                            start(2)
                            expect(canvas).to_be_visible(timeout=35000)
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs?.confirmedPosition>1",timeout=35000)
                            page.locator('#mediaToggle').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs?.paused")
                            page.locator('#mediaForward10').click()
                            page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs?.confirmedPosition>=10",timeout=15000)
                            page.keyboard.press('Escape')
                            print('WV_MSX_CINEMA_ROUTE '+json.dumps({'fromMsx':True,'activatedDevice':True,'directTs':True,'seek':True,'browserOnly':True}),flush=True)
                            page.goto(base+'/tv')
                            expect(page.locator('#catalog')).to_be_visible(timeout=15000)
                            if tls:
                                # An HTTP-only source cannot be silently upgraded or
                                # substituted by another format. Never send credentials.
                                insecure_requests=[]
                                def reject_insecure(route):
                                    insecure_requests.append(True)
                                    route.abort()
                                page.route('**://http-only.example.invalid/**',reject_insecure)
                                active_fault['http_only']=True
                                try:
                                    start(2)
                                    expect(page.locator('#playBlocked')).to_be_visible()
                                    expect(canvas).to_have_count(0)
                                    expect(page.locator('#mediaSeek')).to_be_disabled()
                                    expect(page.locator('#playRetry')).to_be_hidden()
                                    page.locator('#playDiagnostics').click()
                                    self.assertIn('WV-HTTPS',page.locator('.diagnosticReport').input_value())
                                    page.keyboard.press('Escape')
                                    page.wait_for_timeout(1000)
                                    self.assertEqual(insecure_requests,[])
                                    page.keyboard.press('Escape')
                                finally:
                                    active_fault['http_only']=False
                                    page.unroute('**://http-only.example.invalid/**',reject_insecure)
                                print('WV_TS_HTTP_ONLY '+json.dumps({'blocked':True,'noNetwork':True,'diagnostic':True,'noSilentUpgrade':True}),flush=True)
                            # A real source that ignores Range must not trigger repeated authorizations.
                            active_fault['no_ranges']=True
                            try:
                                start(2)
                                expect(page.locator('#playMsg')).to_contain_text('intervalos de bytes',timeout=15000)
                                expect(page.locator('#mediaSeek')).to_be_disabled()
                                expect(page.locator('#playRetry')).to_be_hidden()
                                page.locator('#playDiagnostics').click()
                                self.assertIn('WV-TS-RANGE',page.locator('.diagnosticReport').input_value())
                                page.keyboard.press('Escape')
                                page.wait_for_timeout(3500)
                                self.assertEqual(active_fault['no_range_calls'],1)
                                expect(page.locator('#playRetry')).to_be_hidden()
                                page.keyboard.press('Escape')
                                print('WV_TS_NO_RANGE_REAL PASS',flush=True)
                            finally:active_fault['no_ranges']=False
                            # Exercise the actual live-player route with synthetic
                            # HLS and MPEG-TS media, not the Cinema VOD engine.
                            page.locator('#topNav').get_by_role('button',name='Ao vivo',exact=True).click()
                            expect(page.locator('.channelButton')).to_have_count(3)
                            for channel,formats in ((0,('HLS.js','HLS nativo')),(1,('mpegts.js','TS nativo'))):
                                page.locator('.channelButton').nth(channel).click()
                                page.wait_for_function("()=>{const v=document.querySelector('.previewVideo');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                                metric=page.locator('.previewVideo').evaluate("v=>({format:v._wvMetric.format,live:v._wvMetric.live})")
                                self.assertIn(metric['format'],formats)
                                self.assertTrue(metric['live'])
                                expect(page.locator('.epgGuide .onAir')).to_contain_text('Notícias')
                                if standard_local:
                                    expect(page.get_by_role('button',name='▶ Tela cheia',exact=True)).to_have_count(0)
                                    selected=page.locator('.channelButton').nth(channel)
                                    expect(selected).to_have_class(re.compile(r'\bselected\b'))
                                    selected.focus()
                                    page.keyboard.press('Enter')
                                else:
                                    page.get_by_role('button',name='▶ Tela cheia',exact=True).click()
                                opened(formats)
                                if standard_local:
                                    expect(page.locator('#wvLiveInfo')).to_be_visible()
                                    # Fresh authorization and preview handoff may enter
                                    # fullscreen with different initial control states.
                                    # Explicitly open controls before testing Back.
                                    if not page.locator('#play').evaluate("e=>e.classList.contains('wvLiveControlMode')"):
                                        page.locator('#video').focus()
                                        page.keyboard.press('Enter')
                                    expect(page.locator('#play')).to_have_class(re.compile(r'\bwvLiveControlMode\b'))
                                    page.keyboard.press('Escape')
                                    expect(page.locator('#play')).to_be_visible()
                                    expect(page.locator('#video')).to_be_focused()
                                    page.evaluate("window.__wvLiveEpoch=document.getElementById('video')._wvMediaEpoch")
                                    for key in ('ArrowLeft','ArrowRight'):
                                        page.keyboard.press(key)
                                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                                        page.keyboard.press('ArrowDown')
                                        page.keyboard.press('ArrowUp')
                                        self.assertTrue(page.evaluate("document.getElementById('video')._wvMediaEpoch===window.__wvLiveEpoch"))
                                        page.keyboard.press('Escape')
                                        expect(page.locator('#wvQuickGuide')).to_have_count(0)
                                        expect(page.locator('#video')).to_be_focused()
                                    page.evaluate("delete window.__wvLiveEpoch")
                                    print('WV_STANDARD_LOCAL_LIVE_REMOTE PASS',flush=True)
                                expect(canvas).to_have_count(0)
                                self.assertTrue(page.locator('#video').evaluate("v=>v._wvMetric.live"))
                                page.keyboard.press('Escape')
                                page.locator('#topNav').get_by_role('button',name='Ao vivo',exact=True).click()
                                expect(page.locator('.channelButton')).to_have_count(3)
                            print('WV_LIVE_FORMATS '+json.dumps({'hls':True,'mpegts':True,'preview':True,'fullscreen':True,'epg':True,'vodEngineExcluded':True,'syntheticSources':True}),flush=True)
                            if tls:
                                page.goto(base+'/tv?qualification=homologation')
                                expect(page.locator('#catalog')).to_be_visible(timeout=15000)
                                start(2)
                                expect(canvas).to_be_visible(timeout=35000)
                                page.wait_for_function("document.querySelector('#experimentalTsCanvas')._wvTs?.confirmedPosition>1",timeout=35000)
                                page.locator('#playDiagnostics').click()
                                report=page.locator('.diagnosticReport').input_value()
                                self.assertIn('Motor: MPEG-TS · WebCodecs',report)
                                for label,name in (('Licença','mediabunny.LICENSE'),('Código-fonte original','mediabunny-1.66.5.tgz'),('Avisos','NOTICE.txt')):
                                    link=page.locator('#settingsModal').get_by_role('link',name=label,exact=True)
                                    expect(link).to_be_visible()
                                    expect(link).to_have_attribute('href','/lab-ts/'+name)
                                self.assertIn('MPL-2.0',ctx.request.get(base+'/lab-ts/NOTICE.txt').text())
                                self.assertEqual(ctx.request.get(base+'/lab-ts/mediabunny.LICENSE').status,200)
                                page.keyboard.press('Escape')
                                page.keyboard.press('Escape')
                                print('WV_HOMOLOGATION_RENDERER_BROWSER '+json.dumps({'diagnostics':True,'licenseLinks':True,'playback':True,'tls':True,'localSimulation':True}),flush=True)
                                page.goto(base+'/tv')
                                expect(page.locator('#catalog')).to_be_visible(timeout=15000)
                            # A missing decoder is permanent, not a transient network fault.
                            page.evaluate("Object.defineProperty(window,'VideoDecoder',{value:undefined,configurable:true})")
                            before=len([p for p,status in evidence if p=='/vod-fixture/direct.ts'])
                            start(2)
                            expect(page.locator('#playMsg')).to_contain_text('Este dispositivo não oferece os recursos necessários')
                            # The hidden HTML5 element is not the active TS engine.
                            # A late event must not clear the permanent capability error.
                            page.locator('#video').evaluate("v=>v.dispatchEvent(new Event('playing'))")
                            expect(page.locator('#playMsg')).to_contain_text('Este dispositivo não oferece os recursos necessários')
                            expect(canvas).to_have_count(0)
                            expect(page.locator('#mediaSeek')).to_be_disabled()
                            expect(page.locator('#mediaTracks')).to_be_disabled()
                            expect(page.locator('#back')).to_be_focused()
                            expect(page.locator('#playRetry')).to_be_hidden()
                            page.locator('#playDiagnostics').click()
                            report=page.locator('.diagnosticReport').input_value()
                            self.assertIn('Estado: Dispositivo incompatível',report)
                            self.assertIn('APIs de decodificação: Indisponíveis',report)
                            page.keyboard.press('Escape')
                            page.wait_for_timeout(3500)
                            self.assertEqual(len([p for p,status in evidence if p=='/vod-fixture/direct.ts']),before)
                            page.keyboard.press('Escape')
                            # The same browser must still open formats using the native video.
                            start(3)
                            opened(('HTML5',))
                            expect(page.locator('#mediaTracks')).to_be_enabled()
                            page.keyboard.press('Escape')
                            print('WV_TS_UNSUPPORTED_DEVICE '+json.dumps({'noRetry':True,'noMediaRequest':True,'controlsSafe':True,'mp4Unaffected':True}),flush=True)
                        self.assertEqual(errors,[])
                        print('WV_TS_CINEMA_E2E '+json.dumps({'checkpoint':checkpoint,'resumed':resumed,'secondProfilePosition':second,'originalFormat':'MPEG-TS','profileIsolation':True,'nextEpisodePosition':nextPosition,'countdownMs':countdown_ms,'seekCanceledCountdown':True}),flush=True)
                        ctx.close();browser.close();return
                    # Independently test each format even if one scenario fails.
                    with self.subTest(format='HLS'):
                        start(1)
                        hls=opened(('HLS.js','HLS nativo'))
                        if hls['format']=='HLS.js':
                            self.assertTrue(page.locator('#video').evaluate('(v)=>v._wvMediaEngine.autoLevelEnabled && v._wvMediaEngine.levels.length===2'))
                        seek_and_pause()
                        position=page.locator('#video').evaluate('(v)=>v.currentTime')
                        page.keyboard.press('Escape')
                        page.reload()
                        expect(page.locator('.continueTile').filter(has_text='Filme 1')).to_be_visible()
                        page.locator('.continueTile').filter(has_text='Filme 1').click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        page.wait_for_function("(p)=>document.getElementById('video').currentTime>=p-1 && !document.getElementById('video').seeking",arg=position,timeout=35000)
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    with self.subTest(format='direct TS'):
                        start(2)
                        ts=opened(('mpegts.js','TS nativo'))
                        if ts['linear']:
                            expect(page.locator('#mediaSeek')).to_be_disabled()
                            expect(page.locator('#mediaForward10')).to_be_disabled()
                            expect(page.locator('#playMsg')).to_contain_text('reprodução linear')
                            for control in ('#mediaSeek','#mediaBack10','#mediaForward10'):
                                expect(page.locator(control)).to_be_visible()
                            print('WV_VOD_PARITY '+json.dumps({'format':'TS direto','play':True,'seek':False,'resume':False,'releaseGate':'FAIL'}),flush=True)
                            self.fail('TS direct parity gate: decoded video is not enough; random seek and resume are required')
                        else:
                            seek_and_pause()
                            position=page.locator('#video').evaluate('(v)=>v.currentTime')
                            page.keyboard.press('Escape')
                            page.reload()
                            resume=page.locator('.continueTile').filter(has_text='Filme 2')
                            expect(resume).to_be_visible()
                            resume.click()
                            if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                            page.wait_for_function("(p)=>document.getElementById('video').currentTime>=p-1 && !document.getElementById('video').seeking",arg=position,timeout=35000)
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    with self.subTest(format='MP4'):
                        start(3)
                        opened(('HTML5',))
                        seek_and_pause()
                        page.keyboard.press('Escape')
                        expect(page.locator('.vodGrid .tile').filter(has=page.get_by_text('Filme 3',exact=True))).to_be_focused()
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    with self.subTest(format='TS identity with advertised MP4'):
                        start(4)
                        ts=opened(('mpegts.js','TS nativo'))
                        self.assertTrue(page.locator('#video').evaluate("(v)=>v._wvMetric.format!=='HTML5'"))
                        if ts['linear']:
                            for control in ('#mediaSeek','#mediaBack10','#mediaForward10'):
                                expect(page.locator(control)).to_be_visible()
                                expect(page.locator(control)).to_be_disabled()
                        else:
                            seek_and_pause()
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    # Force only the feature-detection result in this disposable
                    # browser page to exercise HLS.js even on browsers with native HLS.
                    with self.subTest(format='HLS.js adaptive'):
                        page.evaluate("""() => {
                            const original=HTMLMediaElement.prototype.canPlayType;
                            HTMLMediaElement.prototype.canPlayType=function(type){
                                return /mpegurl/i.test(type)?'':original.call(this,type);
                            };
                        }""")
                        start(1)
                        opened(('HLS.js',))
                        self.assertTrue(page.locator('#video').evaluate('(v)=>v._wvMediaEngine.autoLevelEnabled && v._wvMediaEngine.levels.length===2'))
                        seek_and_pause()
                        page.keyboard.press('Escape')
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    # A separate fault-injection run: one segment connection reset.
                    with self.subTest(format='HLS connection loss'):
                        interrupted=[]
                        def interrupt_once(route):
                            if not interrupted:
                                interrupted.append(True);route.abort('connectionreset')
                            else:route.continue_()
                        page.route(re.compile(r'/vod-fixture/(?:low|high)-\d{3}\.ts$'),interrupt_once)
                        start(1)
                        opened(('HLS.js','HLS nativo'))
                        self.assertTrue(interrupted)
                        seek_and_pause()
                        page.unroute(re.compile(r'/vod-fixture/(?:low|high)-\d{3}\.ts$'))
                        page.keyboard.press('Escape')
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    # A loss after playback has started, not just on initial open.
                    with self.subTest(format='HLS.js mid-playback network loss'):
                        page.locator('#settingsShortcut').click()
                        page.get_by_role('button',name=re.compile('Player e buffer')).click()
                        buffer=page.locator('#settingsModal .settingsButton').filter(has=page.get_by_text('Buffer',exact=True))
                        for _ in range(3):
                            if 'Rápido' in buffer.inner_text():break
                            buffer.click()
                        expect(buffer).to_contain_text('Rápido')
                        page.get_by_role('button',name='Fechar',exact=True).click()
                        page.evaluate("""() => {
                            
                            const original=HTMLMediaElement.prototype.canPlayType;
                            HTMLMediaElement.prototype.canPlayType=function(type){
                                return /mpegurl/i.test(type)?'':original.call(this,type);
                            };
                        }""")
                        start(1)
                        opened(('HLS.js',))
                        page.wait_for_function("document.getElementById('video').currentTime>1.0")
                        interrupted=[]
                        def drop_next_segment(route):
                            if not interrupted:
                                interrupted.append(time.monotonic())
                                route.abort('connectionreset')
                            else:route.continue_()
                        page.route(re.compile(r'/vod-fixture/(?:low|high)-\d{3}\.ts$'),drop_next_segment)
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='26';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("""() => {
                            const v=document.getElementById('video');
                            return v.currentTime>26.5 && !v.seeking && !v.paused;
                        }""",timeout=35000)
                        self.assertTrue(interrupted,'Fault must hit an actual segment request after playback started')
                        print('WV_VOD_RECOVERY '+json.dumps({'format':'HLS.js','targetSeconds':26,'elapsedMs':round((time.monotonic()-interrupted[0])*1000),'position':page.locator('#video').evaluate('(v)=>v.currentTime')}),flush=True)
                        page.unroute(re.compile(r'/vod-fixture/(?:low|high)-\d{3}\.ts$'))
                        page.keyboard.press('Escape')
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    with self.subTest(format='MP4 resume after reload'):
                        start(3)
                        opened(('HTML5',))
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.getElementById('video').paused")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='17';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("Math.abs(document.getElementById('video').currentTime-17)<0.5 && !document.getElementById('video').seeking")
                        page.keyboard.press('Escape')
                        page.reload()
                        resume=page.locator('.continueTile').filter(has_text='Filme 3')
                        expect(resume).to_be_visible()
                        resume.click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        page.wait_for_function("""() => {
                            const v=document.getElementById('video');
                            return v.currentTime>=16.5 && v.currentTime<22 && !v.seeking && !v.paused;
                        }""",timeout=35000)
                        page.keyboard.press('Escape')
                    page.reload();expect(page.locator('#catalog')).to_be_visible()
                    with self.subTest(format='MP4 reauthorization after transport loss'):
                        # Save a real position in a playable title first.
                        start(3)
                        opened(('HTML5',))
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.getElementById('video').paused")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='17';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("Math.abs(document.getElementById('video').currentTime-17)<0.5 && !document.getElementById('video').seeking")
                        page.keyboard.press('Escape')
                        page.reload()
                        media_faults=[]
                        def unavailable_media(route):
                            media_faults.append(time.monotonic())
                            route.abort('connectionreset')
                        page.route('**/vod-fixture/high.mp4',unavailable_media)
                        resume=page.locator('.continueTile').filter(has_text='Filme 3')
                        expect(resume).to_be_visible()
                        resume.click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        expect(page.locator('#playRetry')).to_be_visible(timeout=35000)
                        self.assertTrue(media_faults)
                        page.unroute('**/vod-fixture/high.mp4')
                        api_faults=[]
                        checks=[]
                        def unavailable_status(route):
                            if not api_faults:
                                api_faults.append(time.monotonic())
                                route.fulfill(status=503,content_type='application/json',body='{"error":"fixture unavailable"}')
                            else:
                                checks.append(time.monotonic())
                                route.continue_()
                        page.route('**/api/device/status',unavailable_status)
                        page.locator('#playRetry').click()
                        page.wait_for_function("""() => {
                            const v=document.getElementById('video');
                            return v.currentTime>=17 && v.currentTime<23 && !v.seeking && !v.paused && v.readyState>=2;
                        }""",timeout=35000)
                        self.assertTrue(api_faults);self.assertTrue(checks)
                        print('WV_VOD_MP4_RECONNECT '+json.dumps({'mode':'manual-media-reopen-with-automatic-api-retry',
                              'position':page.locator('#video').evaluate('(v)=>v.currentTime'),
                              'elapsedMs':round((time.monotonic()-api_faults[0])*1000),
                              'mediaFaults':len(media_faults),'statusRetries':len(checks)}),flush=True)
                        page.unroute('**/api/device/status')
                        page.keyboard.press('Escape')
                    self.assertEqual(errors,[])
                    ctx.close();browser.close()
            finally:
                http.shutdown();http.server_close();thread.join();jobs.close();server.CATALOG_V3=None
