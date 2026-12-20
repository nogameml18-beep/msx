"""Exercise the shipped MSX HTML, real VOD API and HTTPS Range relay together."""
import json
import os
import re
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

import server
import test_tv_https_relay as fixture


class Msx4kPipelineTests(unittest.TestCase):
    # Use the existing authenticated HTTPS harness and pinned local source.
    setUp = fixture.TvHttpsRelayTests.setUp
    start_http = fixture.TvHttpsRelayTests.start_http
    exchange = fixture.TvHttpsRelayTests.exchange
    post = fixture.TvHttpsRelayTests.post
    setup_m3u = fixture.TvHttpsRelayTests.setup_m3u

    def test_m3u_4k_additional_profile_never_loads_web_player_and_native_can_seek(self):
        self.assert_native_m3u(legacy=False)

    def test_inline_m3u_legacy_4k_uses_authorized_index_and_the_same_player(self):
        self.assert_native_m3u(legacy=True)

    def assert_native_m3u(self, *, legacy):
        name = 'Filme UHD de homologação'
        self.m3u = (f'#EXTM3U\n#EXTINF:-1 group-title="Filmes 4K",{name}\n'
                    f'{self.source}/movie/fixture/video.mp4\n').encode()
        if legacy:
            with server.connect() as db:
                db.execute('UPDATE devices SET playlist=? WHERE code=?',
                           (json.dumps(server.parse_m3u(self.m3u.decode())),self.device['code']))
        else:
            self.setup_m3u()
        origin = f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server, 'PUBLIC', origin))
        registry = {'selected': 'cinema', 'profiles': [
            {'id':'principal','name':'Principal','avatar':0},
            {'id':'cinema','name':'Cinema 4K','avatar':1},
        ]}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,
                                         args=['--no-proxy-server'])
            page = browser.new_page(ignore_https_errors=True,
                user_agent='Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) Chrome/87.0 MSX',
                viewport={'width':1280,'height':720})
            page.set_default_timeout(12000)
            page.add_init_script(f'''
              localStorage.setItem('wv_native_token',{json.dumps(self.token)});
              localStorage.setItem({json.dumps('wv_profiles_v1:'+self.device['code'])},{json.dumps(json.dumps(registry))});
              window.nativePlays=[];
              window.TVXInteractionPlugin={{isReady:()=>true,executeAction:(action,data)=>window.nativePlays.push({{action,data}})}};
            ''')
            requests=[]
            page.on('request',lambda req:requests.append(req.url))
            page.goto(origin+'/tv?from=msx')
            page.locator('#wvEntryProfiles').get_by_role('button',name=re.compile('Cinema 4K')).click()
            expect(page.locator('#catalog')).to_be_visible()
            # Use the public search to reach the M3U item rather than internal
            # hook injection or intercepting the request with a fake JSON.
            page.locator('#searchShortcut').click()
            page.locator('#search').fill(name)
            page.locator('.grid .tile').filter(has_text=name).first.click()
            expect(page.locator('#detail')).to_be_visible()
            with page.expect_response(re.compile(r'/api/device/catalog/play(?:\?|$)')) as authorized:
                page.locator('#detailPlay').click()
            self.assertEqual(authorized.value.status,200)
            reply=authorized.value.json()
            payload=authorized.value.request.post_data_json
            self.assertIs(payload.get('msx_native'),True)
            if legacy:
                self.assertEqual(payload.get('legacy_index'),0)
                self.assertNotIn('url',payload)
            self.assertTrue(reply['prefer_native_player'])
            self.assertTrue(reply['is_4k'])
            self.assertEqual(reply['container_extension'],'mp4')
            page.wait_for_function("nativePlays.some(p=>p.action.indexOf('video:')===0)")
            action=page.evaluate("nativePlays.find(p=>p.action.indexOf('video:')===0).action")
            self.assertEqual(action,'video:'+reply['native_video_url'])
            native=urlsplit(reply['native_video_url']).path
            expect(page.locator('#detail')).to_be_visible()
            self.assertFalse(page.evaluate("Boolean(document.getElementById('video').getAttribute('src'))"))
            self.assertFalse(any('/media/hls.min.js' in url or '/media/mpegts.min.js' in url for url in requests))
            self.assertFalse(any('/tv-media/stop' in url for url in requests))
            self.assertNotIn(self.token,reply['native_video_url'])
            self.assertNotIn('media-fixture',reply['native_video_url'])
            self.assertTrue(native.endswith('.mp4'))
            # Native player requests send only a Range (and the ordinary host).
            status, body, headers=self.exchange('GET',native,extra={'Range':'bytes=192-255'})
            self.assertEqual((status,body),(206,bytes(range(192,256))))
            self.assertEqual(headers['Content-Range'],'bytes 192-255/4096')
            self.assertEqual(headers['Content-Type'],'video/mp4')
            self.assertEqual(headers['Accept-Ranges'],'bytes')
            # Even an authorized web Stop must not revoke the separate native ticket.
            self.post('tv-media/stop',{'token':self.token,'ticket':native.split('/')[-2]})
            self.assertEqual(self.exchange('GET',native,extra={'Range':'bytes=0-15'})[0],206)
            browser.close()
