"""Shared Android /tv and MSX HTML consume the registered M3U XMLTV guide."""
import contextlib
import io
import json
import os
import time
import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect,sync_playwright
from tv_browser_test_setup import select_startup_profile

import server
import test_tv_https_relay as relay


class M3ULiveGuideTests(unittest.TestCase):
    setUp=relay.TvHttpsRelayTests.setUp
    start_http=relay.TvHttpsRelayTests.start_http
    exchange=relay.TvHttpsRelayTests.exchange
    post=relay.TvHttpsRelayTests.post

    def test_registered_xmltv_for_selected_channel_and_clean_empty(self):
        now=int(time.time())
        def stamp(value):
            return datetime.fromtimestamp(value,timezone.utc).strftime('%Y%m%d%H%M%S +0000')
        xml=('''<tv><channel id="real"><display-name>TV Ação</display-name></channel>
           <channel id="second"><display-name>TV Segunda</display-name></channel>
           <programme channel="real" start="%s" stop="%s"><title>Notícia real da lista</title></programme>
           <programme channel="real" start="%s" stop="%s"><title>Próximo real da lista</title></programme>
           <programme channel="second" start="%s" stop="%s"><title>Grade real do segundo canal</title></programme>
           </tv>'''%(stamp(now-600),stamp(now+1200),stamp(now+1200),stamp(now+2400),stamp(now-600),stamp(now+1200))).encode()
        raw=(f'#EXTM3U url-tvg="{self.source}/epg.xml?token=guide-private"\n'
             f'#EXTINF:-1 tvg-id="real" tvg-name="TV Ação" group-title="TV",Canal real\n{self.source}/stream.ts\n'
             f'#EXTINF:-1 tvg-id="second" group-title="TV",Canal segundo\n{self.source}/quality/second.ts\n'
             f'#EXTINF:-1 tvg-id="none" group-title="TV",Canal sem grade\n{self.source}/quality/empty.ts\n'
             f'#EXTINF:-1 group-title="Filmes",Filme local\n{self.source}/movie/fixture/video.mp4\n').encode()
        guide_reads=[]
        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path=='/epg.xml':
                guide_reads.append(url);yield io.BytesIO(xml)
            else:yield io.BytesIO(raw)
        self.jobs.opener=opener
        self.jobs.enqueue(self.device['code'],self.source+'/catalog.m3u')
        self.assertTrue(self.jobs.process_one())
        revision=self.jobs.store.summary(self.device['code'])['version']
        self.assertTrue(revision)
        self.tv_origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',self.tv_origin))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                        args=['--no-proxy-server'])
            try:
                for width,height,mobile,msx,ua in (
                    (360,800,True,False,'Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36'),
                    (1280,720,False,False,'Mozilla/5.0 (Linux; Android 12; Android TV) Chrome/120.0.0.0'),
                    (1280,720,False,True,'SMART-TV Tizen MSX'),
                    (1280,720,False,False,'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) AppleWebKit/537.36 Chrome/59.0'),
                    (1920,1080,False,True,'Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 Chrome/53.0')):
                    with self.subTest(viewport=(width,height),ua=ua):
                        page=browser.new_page(ignore_https_errors=True,user_agent=ua,
                            viewport={'width':width,'height':height},has_touch=mobile,is_mobile=mobile,
                            timezone_id='America/Bahia')
                        page.set_default_timeout(9000)
                        select_startup_profile(page)
                        token=json.dumps(self.token)
                        page.add_init_script(f"localStorage.setItem('wv_device_token',{token});localStorage.setItem('wv_native_token',{token})")
                        # Programme data is served by the real Python API and
                        # parser; media is deliberately mocked to isolate the UI.
                        page.route('**/api/device/catalog/play',lambda route:route.fulfill(status=502,json={'error':'Mídia de teste indisponível'}))
                        requests=[]
                        page.on('request',lambda req:requests.append(req.post_data_json) if req.url.endswith('/api/device/catalog/epg') else None)
                        try:
                            page.goto(self.tv_origin+('/tv?from=msx' if msx else '/tv'))
                            nav=page.locator('#mobileNav [data-nav=live]' if mobile else '#topNav [data-nav=live]')
                            expect(nav).to_be_visible()
                            nav.click()
                            grid=page.locator('.liveCinema')
                            expect(grid.locator('.channelButton')).to_have_count(3)
                            expect(grid.locator('.wvGradeNowTitle')).to_have_text('Notícia real da lista')
                            expect(grid.locator('.wvGradeNext')).to_contain_text('Próximo real da lista')
                            self.assertTrue(requests)
                            self.assertTrue(all(req['seq']==1 and req['version']==revision for req in requests if not req.get('cached_only')))
                            expect(grid.locator('.channelButton').filter(has_text='Canal segundo').locator('.wvChannelProgram')).to_contain_text('Grade real do segundo canal')
                            self.assertTrue(any(req['seq']==2 and req.get('cached_only') for req in requests))
                            self.assertNotIn('guide-private',json.dumps(requests))
                            guide=page.locator('.wvUnifiedActions').get_by_role('button',name='Guia do dia')
                            guide.click()
                            panel=page.locator('#wvEpgFull')
                            expect(panel.locator('.wvScheduleProgram')).to_have_count(2)
                            expect(panel.locator('.wvScheduleProgram[aria-current=true]')).to_contain_text('Notícia real da lista')
                            panel.get_by_role('button',name='Fechar programação').click()
                            expect(panel).to_have_count(0)
                            empty=grid.locator('.channelButton').filter(has_text='Canal sem grade')
                            empty.click()
                            expect(grid.locator('.wvPreviewIdentity h2')).to_have_text('Canal sem grade')
                            expect(grid.locator('.wvGradeUnavailable')).to_be_visible()
                            guide.click()
                            expect(panel.locator('.wvSchedulePrograms')).to_have_attribute('aria-busy','false')
                            expect(panel.locator('.wvScheduleProgram')).to_have_count(0)
                            expect(panel.locator('.wvScheduleStatus')).to_contain_text('Programação indisponível')
                            self.assertTrue(any(req['seq']==3 and req['version']==revision for req in requests))
                            self.assertTrue(all(set(req)<={'token','version','seq','day','days','timezone','offset_minutes','cached_only'} for req in requests))
                        finally:page.close()
            finally:browser.close()
        self.assertEqual(len(guide_reads),1,'visible channels and all profiles reuse one guide download')
