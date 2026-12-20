"""Real /tv playback wiring; the media service is a small HTTP fixture."""
import io
import json
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect

import server
import test_android_cloud_ui as tls
import test_tv_bootstrap as bootstrap


class MsxWebVodUiTests(unittest.TestCase):
    setUp = bootstrap.TvBootstrapTests.setUp
    tearDown = bootstrap.TvBootstrapTests.tearDown
    https = tls.AndroidCloudUiTests.https

    def test_supported_mkv_plays_inside_msx_and_stops_remux_on_back(self):
        self.exercise(True)

    def test_unsupported_hevc_stays_in_details_without_native_handoff(self):
        self.exercise(False)

    def test_remux_manifest_failure_uses_original_and_reports_native_media_error(self):
        self.check_original_fallback('/tv?from=msx')

    def test_dedicated_msx_cinema_remux_manifest_failure_uses_original(self):
        self.check_original_fallback(server.MSX_CINEMA_ENTRY)

    def test_msx_upstream_429_blocks_original_and_reports_provider(self):
        server.CATALOG_V3.store.import_stream(self.code, io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Filme HDR 4K\n'
            b'https://example.invalid/movie/1.mp4\n'))
        self.https()
        page=self.browser.new_page(ignore_https_errors=True,
            user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) MSX Chrome/138.0',
            viewport={'width':1280,'height':720})
        self.addCleanup(page.close)
        page.set_default_timeout(10000)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.device['token'])+");")
        native=self.origin+'/api/device/tv-media/native/'+'A'*43+'/'+'b'*32+'.mp4'
        page.route('**/api/device/catalog/play',lambda r:r.fulfill(json={
            'prefer_native_player':True,'native_video_url':native,'container_extension':'mp4'}))
        calls=[]
        def limit(route):
            calls.append(route.request.url)
            route.fulfill(status=429,json={'diagnostic':'upstream_rate_limited','upstream_status':429,
                'retry_after_ms':15000,'error':'https://origin.invalid/must-not-copy?token=private'})
        page.route('**/api/device/vod/remux/probe',limit)
        requests=[]
        page.on('request',lambda r:requests.append(r.url))
        page.goto(self.origin+server.MSX_CINEMA_ENTRY)
        page.locator('#wvEntryProfiles button').first.click()
        page.locator('#topNav [data-nav=movie]').click()
        page.locator('#content .wvVodCard, #content .tile').get_by_text('Filme HDR 4K',exact=True).first.click()
        page.locator('#detailPlay').click()
        expect(page.locator('#playBlocked')).to_contain_text('provedor limitou a reprodução (HTTP 429)')
        page.locator('#playRetry').click()
        page.get_by_role('button',name='Original').click()
        self.assertEqual(len(calls),1)
        self.assertNotIn(native,requests)
        self.assertFalse(any(url.endswith('/remux/compat') for url in requests))
        page.get_by_role('button',name='Diagnóstico').click()
        report=page.get_by_role('textbox',name='Relatório técnico sem credenciais').input_value()
        self.assertIn('upstream_rate_limited',report)
        self.assertIn('WV-429',report)
        self.assertIn('retry_after_ms: 15000',report)
        for forbidden in ('origin.invalid','must-not-copy','token=private','WV-4K-DECODER'):
            self.assertNotIn(forbidden,report)

    def check_original_fallback(self, entry):
        server.CATALOG_V3.store.import_stream(self.code, io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Filme HDR 4K\n'
            b'https://example.invalid/movie/1.mp4\n'))
        self.https()
        native=self.origin+'/api/device/tv-media/native/'+'A'*43+'/'+'b'*32+'.mp4'
        sid='R'*28
        output=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-threads','1',
            '-f','lavfi','-i','testsrc2=s=160x90:r=15','-t','5','-c:v','libx264','-threads','1',
            '-movflags','frag_keyframe+empty_moov','-f','mp4','-'])
        page=self.browser.new_page(ignore_https_errors=True,user_agent='Mozilla/5.0 Android 9 AFTMM MSX Chrome/138.0',
                                  viewport={'width':1280,'height':720})
        self.addCleanup(page.close)
        page.set_default_timeout(10000)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.device['token'])+");")
        page.route('**/api/device/catalog/play',lambda r:r.fulfill(json={
            'prefer_native_player':True,'native_video_url':native,'container_extension':'mp4'}))
        page.route('**/api/device/vod/remux/probe',lambda r:r.fulfill(json={
            'video_codec':'h264','video_codec_string':'avc1.640028','remux_video_codec_string':'avc1.640028',
            'needs_remux':True,'audio_codec':'','duration':1200}))
        page.route('**/api/device/vod/remux/start',lambda r:r.fulfill(json={
            'url':self.origin+'/api/device/vod/remux/'+sid+'/index.m3u8','session':sid,'offset':0,'duration':1200}))
        page.route('**/api/device/vod/remux/status',lambda r:r.fulfill(json={
            'state':'failed','diagnostic':'first_segment_empty'}))
        stopped=[]; stopping=[]; originals=[]
        def stop(r):
            stopped.append(r.request.post_data_json.get('session','tentativa'))
            if len(stopped)==1:stopping.append(r)
            else:r.fulfill(json={'ok':True})
        page.route('**/api/device/vod/remux/stop',stop)
        def original(r):
            originals.append(r.request.url)
            r.fulfill(status=206,content_type='video/mp4',body=output,
                headers={'Content-Range':f'bytes 0-{len(output)-1}/{len(output)}','Accept-Ranges':'bytes','Cache-Control':'no-store'})
        page.route(native,original)
        initial=self.origin+entry
        page.goto(initial)
        page.locator('#wvEntryProfiles button').first.click()
        page.locator('#topNav [data-nav=movie]').click()
        page.locator('#content .wvVodCard, #content .tile').get_by_text('Filme HDR 4K',exact=True).first.click()
        with page.expect_request('**/api/device/vod/remux/stop'):
            page.locator('#detailPlay').click()
        page.wait_for_timeout(120)
        self.assertEqual(originals,[],'não disputa conexão com FFmpeg ainda em encerramento')
        stopping.pop(0).fulfill(json={'ok':True})
        page.wait_for_function("document.getElementById('video').currentTime>.2")
        self.assertEqual(stopped,[sid])
        compat_calls=[]
        def compat_busy(route):
            compat_calls.append(route.request.post_data_json)
            route.fulfill(status=429,json={'diagnostic':'compat_busy','catalog_match':'no_match','error':'Modo compatível ocupado'})
        page.route('**/api/device/vod/remux/compat',compat_busy)
        page.locator('#video').evaluate("""v=>{
          for (const [name,value] of [['videoWidth',3824],['videoHeight',1584],['buffered',{length:1,start:()=>0,end:()=>v.currentTime+1.3}]])
            Object.defineProperty(v,name,{configurable:true,value});
          delete v._wvMetric.firstFrameMs;
          Object.defineProperty(v,'error',{configurable:true,value:{code:3,
             message:'PIPELINE_ERROR_DECODE https://origin.invalid/private?token=do-not-copy'}});
          v.dispatchEvent(new Event('error'));
        }""")
        expect(page.locator('#playBlocked')).to_contain_text('media.error.code 3')
        expect(page.locator('#playBlocked')).to_contain_text('Full HD (1080p)')
        expect(page.locator('#playBlocked')).to_contain_text('Modo compatível ocupado')
        self.assertEqual(len(compat_calls),1)
        expect(page.locator('#playRetry')).to_be_enabled()
        expect(page.get_by_role('button',name='Original')).to_be_enabled()
        page.get_by_role('button',name='Diagnóstico').click()
        report=page.get_by_role('textbox',name='Relatório técnico sem credenciais').input_value()
        for expected in ('Rota VOD: Original','first_segment_empty','media.error.code 3','PIPELINE_ERROR_DECODE','WV-4K-DECODER','WV-COMPAT-BUSY','nenhuma versão Full HD/HD equivalente'):
            self.assertIn(expected,report)
        self.assertNotIn('origin.invalid',report)
        self.assertNotIn('do-not-copy',report)
        page.get_by_role('button',name='Fechar',exact=True).click()
        page.locator('#video').evaluate("v=>{for(const key of ['error','videoWidth','videoHeight','buffered'])delete v[key]}")
        page.get_by_role('button',name='Original').click()
        expect(page.locator('#playBlocked')).to_be_hidden()
        page.wait_for_function("document.getElementById('video').currentTime>.2")
        page.keyboard.press('Escape')
        expect(page.locator('#play')).to_be_hidden()
        self.assertEqual(page.url,initial)

    def exercise(self, playable):
        server.CATALOG_V3.store.import_stream(self.code, io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Filme HDR 4K\n'
            b'https://example.invalid/movie/1.mkv\n'))
        self.https()
        media_root = Path(self.tmp.name)/'fixture'
        media_root.mkdir()
        if playable:
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-threads','1','-f','lavfi','-i',
                'testsrc2=s=160x90:r=15','-t','7','-c:v','libx264','-threads','1','-g','15','-pix_fmt','yuv420p',
                '-f','hls','-hls_time','2','-hls_segment_type','fmp4','-hls_list_size','0',str(media_root/'index.m3u8')],check=True)
        native=self.origin+'/api/device/tv-media/native/'+'A'*43+'/'+'b'*32+'.mkv'
        sessions=('Z'*28,'Y'*28)
        page=self.browser.new_page(ignore_https_errors=True,
            user_agent='Mozilla/5.0 Linux Android 9 MSX Chrome/138.0',viewport={'width':1280,'height':720})
        self.addCleanup(page.close)
        page.set_default_timeout(12000)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.device['token'])+");")
        page.add_init_script("""window.nativeActions=[];window.TVXInteractionPlugin={
            isReady:function(){return true;},executeAction:function(){nativeActions.push(arguments[0]);}
        };""")
        if not playable:
            page.add_init_script("""HTMLMediaElement.prototype.canPlayType=function(){return '';};
                if(window.MediaSource)MediaSource.isTypeSupported=function(){return false;};
            """)
        stops=[]; starts=[]; requests=[]; watches=[]; probes=[]
        def record(request):
            requests.append(request.url)
            if request.url.endswith('/msx/diagnostic') and request.post_data_json.get('event')=='watch':
                watches.append(request.url)
        page.on('request',record)
        page.route('**/api/device/catalog/play',lambda r:r.fulfill(json={
            'prefer_native_player':True,'native_video_url':native,'container_extension':'mkv'}))
        def probe(r):
            probes.append(r)
            if not playable:
                r.fulfill(json={'video_codec':'hevc','audio_codec':'','video_codec_string':'hvc1.2.4.L153.B0',
                    'remux_video_codec_string':'hvc1.2.4.L153.B0','needs_remux':True,'duration':1200})
        page.route('**/api/device/vod/remux/probe',probe)
        def start(r):
            start_args=r.request.post_data_json
            starts.append(start_args)
            session=sessions[len(starts)-1]
            path='/api/device/vod/remux/'+session+'/index.m3u8'
            r.fulfill(json=dict(url=self.origin+path,session=session,offset=start_args['offset'],duration=1200))
        def stop(r):
            stops.append(r.request.post_data_json)
            r.fulfill(json={'success':True})
        def serve(r):
            name=urlsplit(r.request.url).path.rsplit('/',1)[-1]
            file=media_root/name
            if not file.is_file():
                r.fulfill(status=404)
            else:
                r.fulfill(path=file,content_type='application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp4')
        page.route('**/api/device/vod/remux/start',start)
        page.route('**/api/device/vod/remux/stop',stop)
        page.route('**/api/device/vod/remux/status',lambda r:r.fulfill(json={'state':'ready'}))
        for session in sessions:
            page.route('**/api/device/vod/remux/'+session+'/*',serve)
        initial=self.origin+'/tv?from=msx'
        page.goto(initial)
        page.locator('#wvEntryProfiles button').first.click()
        page.locator('#topNav [data-nav=movie]').click()
        page.locator('#content .wvVodCard, #content .tile').get_by_text('Filme HDR 4K',exact=True).first.click()
        expect(page.locator('#detail')).to_be_visible()
        if playable:
            with page.expect_request('**/api/device/vod/remux/probe'):
                page.locator('#detailPlay').click()
            page.locator('#detailPlay').click()
            page.wait_for_timeout(120)
            self.assertEqual(len(watches),1)
            self.assertEqual(len(probes),1)
            self.assertEqual(len([url for url in requests if url.endswith('/catalog/play')]),1)
            self.assertNotIn(native,requests)
            probes[0].fulfill(json={'video_codec':'h264','audio_codec':'','video_codec_string':'avc1.640028',
                'remux_video_codec_string':'avc1.640028','needs_remux':True,'duration':1200})
            # A seek may probe again after releasing the previous job.
            page.unroute('**/api/device/vod/remux/probe',probe)
            page.route('**/api/device/vod/remux/probe',lambda r:r.fulfill(json={
                'video_codec':'h264','audio_codec':'','video_codec_string':'avc1.640028',
                'remux_video_codec_string':'avc1.640028','needs_remux':True,'duration':1200}))
            expect(page.locator('#play')).to_be_visible()
            page.wait_for_function("document.getElementById('video').currentTime>.2",timeout=14000)
            self.assertEqual(starts[0]['native_video_url'],native)
            expect(page.locator('#mediaDuration')).to_have_text('20:00')
            self.assertFalse(page.evaluate("!!window.location.pathname.match(/msx\\/plugin/)"))
            # The fMP4 window cannot seek to minute four. Restart at the
            # absolute position and release the previous job.
            with page.expect_response('**/api/device/vod/remux/start'):
                with page.expect_response('**/api/device/vod/remux/stop'):
                    page.locator('#mediaSeek').evaluate("s=>{s.value='240';s.dispatchEvent(new Event('change',{bubbles:true}));}")
            self.assertEqual(starts[1]['offset'],240)
            self.assertEqual(stops[0]['session'],sessions[0])
            expect(page.locator('#mediaElapsed')).to_have_text(re.compile(r'^4:0[0-6]$'))
            with page.expect_response('**/api/device/vod/remux/stop'):
                page.keyboard.press('Escape')
            self.assertEqual(stops[1]['session'],sessions[1])
            expect(page.locator('#play')).to_be_hidden()
        else:
            page.locator('#detailPlay').click()
            expect(page.locator('#detail')).to_contain_text('HEVC')
            self.assertFalse(starts)
        self.assertEqual(page.url,initial)
        self.assertFalse(page.evaluate('nativeActions.length'))
        self.assertFalse(any('/native-handoff' in u for u in requests))


if __name__=='__main__':
    unittest.main()
