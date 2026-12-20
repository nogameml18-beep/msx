"""Run actual Android MSX styled page, HTTPS relay and FFmpeg together."""
import json
import os
import ssl
import subprocess
import unittest
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

import server
import test_tv_native_vod_relay as fixture

class ActualMsxRemux(unittest.TestCase):
    setUp=fixture.NativeVodTests.setUp
    start_http=fixture.NativeVodTests.start_http
    exchange=fixture.NativeVodTests.exchange
    post=fixture.NativeVodTests.post
    native_fixture=fixture.NativeVodTests.native_fixture
    m3u_items=fixture.NativeVodTests.m3u_items

    def test_chromium_decodes_real_aac_remux_and_back_releases(self):
        path=self.folder/'actual.mkv'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i',
            'testsrc2=size=160x90:rate=12','-f','lavfi','-i','sine=sample_rate=48000',
            '-t','7','-threads','1','-c:v','libx264','-g','12','-pix_fmt','yuv420p','-c:a','ac3',str(path)],check=True)
        upstream,_,calls=self.native_fixture(path.read_bytes())
        self.m3u_items(upstream,[('movie/test/actual.mkv','Filme HDR 4K','Filmes')])
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,
                user_agent='Mozilla/5.0 Linux Android 9 MSX Chrome/138.0',viewport={'width':1280,'height':720})
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+");")
            page.set_default_timeout(14000)
            requests=[];page.on('request',lambda r:requests.append(r.url))
            initial=origin+'/tv?from=msx'
            page.goto(initial)
            page.locator('#wvEntryProfiles button').first.click()
            page.locator('#topNav [data-nav=movie]').click()
            page.locator('#content .wvVodCard, #content .tile').get_by_text('Filme HDR 4K',exact=True).first.click()
            with page.expect_response('**/api/device/vod/remux/start',timeout=17000) as opening:
                page.locator('#detailPlay').click()
            self.assertEqual(opening.value.status,200,opening.value.text())
            media=opening.value.json()
            native=opening.value.request.post_data_json['native_video_url']
            self.assertTrue(native.endswith('.mkv'))
            page.wait_for_function("document.getElementById('video').currentTime>.2",timeout=17000)
            self.assertEqual(160,page.locator('#video').evaluate('v=>v.videoWidth'))
            self.assertGreater(len(calls),0)
            self.assertTrue(any('/vod/remux/' in u and u.endswith('.m4s') for u in requests))
            with page.expect_response('**/api/device/vod/remux/stop') as stop:
                page.keyboard.press('Escape')
            self.assertEqual(stop.value.request.post_data_json['session'],media['session'])
            self.assertEqual(page.request.get(media['url']).status,404)
            expect(page.locator('#play')).to_be_hidden()
            self.assertEqual(page.url,initial)
            self.assertFalse(any('/native-handoff' in u for u in requests))
            browser.close()

    def test_cinema_iframe_reports_web_remux_without_parent_bridge(self):
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        # Different HTTPS origins on the local IP space. Do not disable
        # Chromium's local-network protections or the application's headers.
        class Parent(BaseHTTPRequestHandler):
            def do_GET(self):
                body=('<!doctype html><iframe id="cinema" src="'+
                      origin+server.MSX_CINEMA_ENTRY+'"></iframe>').encode()
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self,*args):
                pass

        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.folder/'cert.pem',self.folder/'key.pem')
        host=self.start_http(Parent,tls)
        parent=f'https://127.0.0.1:{host.server_port}/'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,
                                       args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,
                user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) AppleWebKit/537.36 Chrome/100.0 MSX')
            with page.expect_response('**/api/device/msx/diagnostic',timeout=10000) as trace:
                page.goto(parent)
            self.assertEqual(trace.value.status,200)
            report=trace.value.request.post_data_json
            self.assertEqual((report['event'],report['handoff_mode'],report['msx_bridge_status']),
                             ('open','web_remux','not_required'))
            self.assertIs(report['window_is_top'],False)
            frame=page.frame_locator('#cinema')
            self.assertTrue(frame.locator('body').evaluate("""
                () => { try { window.parent.document; return false; }
                        catch (e) { return e.name==='SecurityError'; } }
            """))
            browser.close()

    def test_actual_legacy_firetv_uses_720p_h264_ts_after_probe(self):
        title='Teste HDR 4K'
        path=self.folder/'synthetic.mkv'
        try:
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i',
                'color=c=blue:s=3824x1584:r=2,format=yuv420p10le','-f','lavfi','-i',
                'sine=frequency=440:sample_rate=48000','-t','7','-c:v','libx265','-preset','ultrafast',
                '-threads','1','-x265-params','frame-threads=1:pools=1:keyint=2:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc',
                '-color_trc','smpte2084','-color_primaries','bt2020','-colorspace','bt2020nc',
                '-c:a','eac3',str(path)],check=True,timeout=20,capture_output=True)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            self.skipTest('synthetic x265 HDR fixture unavailable')
        upstream,_,_=self.native_fixture(path.read_bytes())
        self.m3u_items(upstream,[('movie/test/synthetic.mkv',title,'Filmes')])
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,
                user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) AppleWebKit/537.36 Chrome/100.0 MSX')
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+");"+"""
              const can=HTMLMediaElement.prototype.canPlayType;
              HTMLMediaElement.prototype.canPlayType=function(mime){
                if(/hvc1|hev1|mpegurl/i.test(mime))return '';
                return can.call(this,mime);
              };
              const mse=MediaSource.isTypeSupported;
              MediaSource.isTypeSupported=function(mime){return !/hvc1|hev1/i.test(mime)&&mse.call(this,mime)};
            """)
            page.set_default_timeout(15000)
            page.goto(origin+server.MSX_CINEMA_ENTRY)
            page.locator('#wvEntryProfiles button').first.click()
            page.locator('#topNav [data-nav=movie]').click()
            page.locator('#content .wvVodCard, #content .tile').get_by_text(title,exact=True).first.click()
            with page.expect_response('**/api/device/vod/remux/compat',timeout=20000) as opening:
                page.locator('#detailPlay').click()
            self.assertEqual(opening.value.status,200,opening.value.text())
            media=opening.value.json()
            self.assertEqual(media['transport'],'mpegts')
            page.wait_for_function("document.getElementById('video').currentTime>.2",timeout=22000)
            manifest=page.request.get(media['url']).text()
            segment=next(line for line in manifest.splitlines() if line.endswith('.ts'))
            data=page.request.get(media['url'].rsplit('/',1)[0]+'/'+segment,headers={'Range':'bytes=0-187'})
            self.assertEqual((data.status,data.headers['content-type'],data.body()[0]),(206,'video/mp2t',0x47))
            width,height=page.locator('#video').evaluate('v=>[v.videoWidth,v.videoHeight]')
            self.assertEqual(width,1280)
            self.assertLessEqual(height,720)
            self.assertAlmostEqual(width/height,3824/1584,places=2)
            status=page.request.post(origin+'/api/device/vod/remux/status',data={'token':self.token,'session':media['session']}).json()
            self.assertEqual(status['package'],'validated')
            self.assertGreaterEqual(status['progress']['segments'],1)
            with page.expect_response('**/api/device/vod/remux/stop'):
                page.keyboard.press('Escape')
            expect(page.locator('#play')).to_be_hidden()
            browser.close()


if __name__=='__main__':unittest.main()
