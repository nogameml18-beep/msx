"""Acceptance: same Premium live layout, bounded retries and explicit recovery."""
import json
import unittest
from playwright.sync_api import expect, sync_playwright
from tv_browser_test_setup import select_startup_profile
import test_tv_live_controls as fixtures


class LiveRetryBrowserTests(unittest.TestCase):
    setUp = fixtures.LiveTvControlsTests.setUp
    start_http = fixtures.LiveTvControlsTests.start_http
    exchange = fixtures.LiveTvControlsTests.exchange
    post = fixtures.LiveTvControlsTests.post
    configure_live = fixtures.LiveTvControlsTests.configure_live
    launch = fixtures.LiveTvControlsTests.launch
    decoded = fixtures.LiveTvControlsTests.decoded

    def test_selected_decoder_download_overlaps_authorization(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser=self.launch(pw)
            page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                  viewport={'width':1280,'height':720})
            select_startup_profile(page)
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            pending=[]
            # Hold the authorization result. The local MPEG-TS library must
            # begin loading during this wait, not after the server responds.
            def hold(route):pending.append(route)
            page.route('**/api/device/xtream/play',hold)
            requested=[]
            page.on('request',lambda req:requested.append(req.url) if '/media/mpegts.min.js' in req.url else None)
            page.goto(self.tv_origin+'/msx/cinema')
            with page.expect_request('**/api/device/xtream/play'):
                page.locator('#topNav [data-nav=live]').click()
            for _ in range(100):
                if pending and requested:break
                page.wait_for_timeout(20)
            self.assertEqual(len(pending),1)
            self.assertTrue(requested,'decoder must begin downloading before authorization response')
            pending.pop().continue_()
            self.decoded(page,'#play.wvLiveDocked #video')
            self.assertEqual(len(requested),1,'no second decoder download')
            page.close();browser.close()

    def test_three_reconnections_then_manual_recovery(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            for size, agent in [((1280,720),'SMART-TV Tizen MSX'),((360,800),'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36')]:
                with self.subTest(size=size):
                    page = browser.new_page(ignore_https_errors=True,user_agent=agent,
                        viewport={'width':size[0],'height':size[1]},is_mobile=size[0]<600,has_touch=size[0]<600)
                    select_startup_profile(page)
                    page.set_default_timeout(10000)
                    page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+");localStorage.setItem('wv_device_token',"+json.dumps(self.token)+")")
                    attempts = []
                    def fail(route):
                        attempts.append(route.request.post_data_json)
                        route.fulfill(status=503,content_type='application/json',body='{"error":"unavailable"}')
                    page.route('**/api/device/xtream/play',fail)
                    mobile=size[0]<600
                    page.goto(self.tv_origin+('/tv' if mobile else '/msx/cinema'))
                    page.locator(('#mobileNav' if mobile else '#topNav')+' [data-nav=live]').click()
                    grid=page.locator('.liveCinema')
                    retry=grid.get_by_role('button',name='Tentar novamente',exact=True).last
                    expect(grid.locator('.wvLiveUnavailable')).to_contain_text('3 tentativas',timeout=12000)
                    expect(retry).to_be_visible()
                    self.assertEqual(len(attempts),4)
                    page.wait_for_timeout(1600)
                    self.assertEqual(len(attempts),4)
                    expect(grid.locator('.liveCategories')).to_be_attached()
                    expect(grid.locator('.liveChannels')).to_be_attached()
                    expect(grid.locator('.livePreview')).to_be_attached()
                    page.unroute('**/api/device/xtream/play',fail)
                    retry.click()
                    self.decoded(page,'#play.wvLiveDocked #video')
                    expect(grid.locator('.wvLiveUnavailable')).to_have_count(0)
                    expect(retry).to_be_hidden()
                    if not mobile:
                        # Switching channels from fullscreen must share the same
                        # retry budget and keep the ordinary Premium navigation.
                        grid.locator('.channelButton').first.click()
                        self.decoded(page,'#play:not(.wvLiveDocked) #video')
                        attempts.clear()
                        page.route('**/api/device/xtream/play',fail)
                        page.keyboard.press('ArrowDown')
                        expect(page.locator('#play .wvMediaLoading.wvFailed')).to_be_visible(timeout=12000)
                        expect(page.locator('#play .wvLoadingStatus')).to_contain_text('3 tentativas')
                        self.assertEqual(len(attempts),4)
                        page.unroute('**/api/device/xtream/play',fail)
                        page.locator('#playRetry').click()
                        self.decoded(page,'#play:not(.wvLiveDocked) #video')
                        expect(page.locator('#play .wvMediaLoading')).to_be_hidden()
                    page.close()
            browser.close()

if __name__=='__main__':
    unittest.main()
