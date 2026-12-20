"""Run actual Android MSX styled page, HTTPS relay and FFmpeg together."""
import json
import os
import subprocess
import unittest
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

if __name__=='__main__':unittest.main()
