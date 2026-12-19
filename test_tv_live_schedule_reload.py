"""Chromium acceptance of Live Programação and in-place manual reconnect."""
import base64
import json
import re
import unittest

from tv_browser_test_setup import select_startup_profile

from playwright.sync_api import expect, sync_playwright

import test_tv_live_controls


class LiveScheduleReloadTests(unittest.TestCase):
    setUp = test_tv_live_controls.LiveTvControlsTests.setUp
    start_http = test_tv_live_controls.LiveTvControlsTests.start_http
    exchange = test_tv_live_controls.LiveTvControlsTests.exchange
    post = test_tv_live_controls.LiveTvControlsTests.post
    configure_live = test_tv_live_controls.LiveTvControlsTests.configure_live
    launch = test_tv_live_controls.LiveTvControlsTests.launch
    live_page = test_tv_live_controls.LiveTvControlsTests.live_page
    decoded = test_tv_live_controls.LiveTvControlsTests.decoded
    remote = staticmethod(test_tv_live_controls.LiveTvControlsTests.remote)
    button = staticmethod(test_tv_live_controls.LiveTvControlsTests.button)
    stream = test_tv_live_controls.LiveTvControlsTests.stream
    expect_live_title = test_tv_live_controls.LiveTvControlsTests.expect_live_title

    def test_remote_foreground_daily_epg_and_manual_reconnect(self):
        self.configure_live()
        # Short source intentionally omits the last two programmes, proving that
        # the drawer is not just displaying the Now/Next EPG used by the grid.
        first, second, tomorrow = self.day_epg
        late = dict(second, title='Sessão estendida à noite', description='Edição inédita — ação',
                    start_timestamp=second['stop_timestamp'],
                    stop_timestamp=str(int(second['stop_timestamp']) + 900))
        def encoded(row):
            return {**row, **{k:base64.b64encode(row[k].encode('utf-8')).decode('ascii')
                              for k in ('title','description')}}
        self.day_epg_override['100'] = [encoded(row) for row in (first,second,late,tomorrow)]
        with sync_playwright() as pw:
            browser = self.launch(pw)
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(viewport=(width,height)):
                    page = browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                            viewport={'width':width,'height':height},timezone_id='America/Bahia')
                    select_startup_profile(page)
                    page.set_default_timeout(8500)
                    page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
                    held_day = []
                    def schedule_route(route):
                        payload=route.request.post_data_json
                        if payload.get('day') and str(payload.get('id'))=='100':
                            held_day.append(route)
                        else:
                            route.continue_()
                    page.route('**/api/device/xtream/epg',schedule_route)
                    page.goto(self.tv_origin+'/tv?from=msx')
                    with page.expect_request(lambda req:req.url.endswith('/xtream/epg') and
                                             req.post_data_json.get('day') and str(req.post_data_json.get('id'))=='100'):
                        page.locator('#topNav [data-nav=live]').click()
                    self.decoded(page,'#play.wvLiveDocked #video')
                    try:
                        self.exercise(page,held_day,schedule_route)
                    finally:
                        page.close()
            browser.close()

    def exercise(self,page,held_day,schedule_route):
        grid = page.locator('.liveCinema')
        dock = page.locator('#play.wvLiveDocked')
        full = page.locator('#play:not(.wvLiveDocked)')
        video = page.locator('#video')
        channel = self.button(page,'channels')
        guide = self.button(page,'guide')
        reload = self.button(page,'reload')
        panel = page.locator('#wvEpgFull')
        original_connection = self.stream(100)
        saved = video.evaluate('v=>{window.originalLiveVideo=v;return v._wvTvRelay.ticket}')
        self.remote(page,grid.locator('.channelButton').first)
        expect(full).to_be_visible()
        page.keyboard.press('Enter')
        expect(channel).to_be_focused()
        icon = channel.locator('.wvLiveControlIcon')
        expect(icon.locator('svg')).to_be_visible()
        expect(icon).to_have_css('background-color','rgb(255, 255, 255)')
        self.assertTrue(icon.evaluate("""el=>{
          const svg=el.querySelector('svg'), shape=svg.querySelector('path,rect,line,polygon,circle');
          if(!shape)return false;
          const ink=getComputedStyle(shape);
          return [ink.fill,ink.stroke].some(c=>{const a=c.match(/rgba?\\((\\d+), (\\d+), (\\d+)/);return a && +a[1]+ +a[2]+ +a[3]<210;})
        }"""),'focused Ao vivo needs a visible dark SVG on a white circle')

        page.keyboard.press('ArrowRight')
        page.keyboard.press('ArrowRight')
        expect(guide).to_be_focused()
        page.keyboard.press('Enter')
        expect(panel).to_be_visible(timeout=750)
        expect(panel.locator('.wvScheduleStatus')).to_contain_text('Carregando')
        self.assertTrue(panel.get_by_role('heading',name='Programação',exact=True).evaluate("""el=>{
          const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))
        }"""),'dialog must occlude the full-screen player')
        held_day.pop().continue_()
        page.unroute('**/api/device/xtream/epg',schedule_route)
        current = panel.locator('.wvScheduleProgram[aria-current=true]')
        expect(current).to_contain_text('Programa atual')
        expect(current).to_contain_text('AGORA')
        expect(panel.locator('.wvScheduleProgram')).to_have_count(3)
        expect(panel.locator('.wvScheduleProgram').last).to_contain_text('Edição inédita — ação')
        expect(current).to_be_focused()
        page.keyboard.press('ArrowDown')
        expect(panel.locator('.wvScheduleProgram').nth(1)).to_be_focused()
        page.keyboard.press('ArrowRight')
        expect(panel.locator('.wvScheduleProgram')).to_have_count(1)
        expect(panel.locator('.wvScheduleProgram')).to_contain_text('Programa de amanhã')
        page.keyboard.press('ArrowLeft')
        expect(panel.locator('.wvScheduleProgram')).to_have_count(3)
        page.keyboard.press('Escape')
        expect(panel).to_have_count(0)
        expect(guide).to_be_focused()
        self.assertEqual(video.evaluate('v=>v._wvTvRelay.ticket'),saved)
        self.assertIs(original_connection,self.stream(100))

        page.keyboard.press('Escape')
        page.keyboard.press('Escape')
        expect(dock).to_be_visible()
        expect(grid.locator('.wvGradeNowTitle')).to_contain_text('Programa atual')
        expect(grid.locator('.wvGradeNext')).to_contain_text('Próximo programa')
        grade_guide = grid.get_by_role('button',name='Guia do dia')
        self.remote(page,grade_guide)
        expect(panel.locator('.wvScheduleProgram').last).to_contain_text('Sessão estendida à noite')
        page.keyboard.press('Escape')
        expect(grade_guide).to_be_focused()
        self.assertEqual(video.evaluate('v=>v._wvTvRelay.ticket'),saved)

        self.remote(page,grid.locator('.channelButton').first)
        expect(full).to_be_visible()
        page.keyboard.press('Enter')
        expect(channel).to_be_focused()
        quality = self.button(page,'quality')
        self.remote(page,quality)
        self.remote(page,page.locator('#wvQualityDialog').get_by_role('button',name='FHD',exact=True))
        expect(quality.locator('.wvLiveControlValue')).to_have_text('FHD')
        self.decoded(page,'#play:not(.wvLiveDocked) #video')
        original_connection = self.stream(170)
        saved = video.evaluate('v=>v._wvTvRelay.ticket')
        if not reload.is_visible():
            page.keyboard.press('Enter')
        observed, held_play = [], []
        def request(req):
            if re.search(r'/(?:xtream/(?:epg|categories|page|search|top|details)|catalog/)\b',req.url):
                observed.append(req.url)
        def pause_play(route):
            held_play.append((route,route.fetch()))
        page.on('request',request)
        page.route('**/api/device/tv-media/renew',pause_play)
        with page.expect_request('**/api/device/tv-media/renew'):
            self.remote(page,reload)
        badge = page.locator('#wvLiveReconnect')
        expect(badge).to_be_visible()
        expect(badge).to_contain_text(re.compile(r'Reconectando.{1,3}.*Canal 0?1',re.I|re.S))
        expect(full).to_be_visible()
        self.assertTrue(video.evaluate('v=>v===window.originalLiveVideo'))
        self.assertTrue(original_connection.wait(2),'manual reload leaves old origin request alive')
        expect(channel).to_be_hidden(timeout=750)
        route,response = held_play.pop()
        route.fulfill(response=response)
        page.unroute('**/api/device/tv-media/renew',pause_play)
        self.decoded(page,'#play:not(.wvLiveDocked) #video')
        expect(badge).to_be_hidden()
        self.expect_live_title(page,1)
        self.assertTrue(video.evaluate('v=>v===window.originalLiveVideo'))
        self.assertNotEqual(video.evaluate('v=>v._wvTvRelay.ticket'),saved)
        expect(self.button(page,"quality").locator(".wvLiveControlValue")).to_have_text("FHD",use_inner_text=False)
        self.assertIsNot(original_connection,self.stream(170))
        self.assertEqual(observed,[],'manual reload must not recatalog or fetch programme data')

        # A second held reconnect verifies Back is never trapped by the badge.
        page.keyboard.press('Enter')
        expect(channel).to_be_focused()
        page.route('**/api/device/tv-media/renew',pause_play)
        with page.expect_request('**/api/device/tv-media/renew'):
            self.remote(page,reload)
        expect(badge).to_be_visible()
        page.keyboard.press('Escape')
        expect(dock).to_be_visible(timeout=1000)
        expect(badge).to_be_hidden(timeout=1000)
        self.assertTrue(video.evaluate('v=>v===window.originalLiveVideo'))
