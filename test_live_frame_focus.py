"""Fullscreen media surfaces keep logical remote focus without visual frames."""
import json
import unittest
from playwright.sync_api import expect, sync_playwright
from tv_browser_test_setup import select_startup_profile
import test_tv_live_controls as fixtures


class LiveFrameFocusBrowserTests(unittest.TestCase):
    setUp = fixtures.LiveTvControlsTests.setUp
    start_http = fixtures.LiveTvControlsTests.start_http
    exchange = fixtures.LiveTvControlsTests.exchange
    post = fixtures.LiveTvControlsTests.post
    configure_live = fixtures.LiveTvControlsTests.configure_live
    launch = fixtures.LiveTvControlsTests.launch
    decoded = fixtures.LiveTvControlsTests.decoded

    def test_remote_controls_painted_not_fullscreen_video(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            for width, height in [(1280,720),(1920,1080)]:
                with self.subTest(size=(width,height)):
                    page = browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                            viewport={'width':width,'height':height})
                    select_startup_profile(page)
                    page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
                    page.goto(self.tv_origin+'/msx/cinema')
                    nav = page.locator('#topNav [data-nav=live]')
                    # Force the low-performance profile from legacy TV engines.
                    page.evaluate("document.body.classList.add('perf-lite')")
                    nav.click()
                    self.decoded(page,'#play.wvLiveDocked #video')
                    page.locator('.liveCinema .channelButton').first.click()
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    video = page.locator('#video')
                    page.wait_for_function("document.getElementById('video')._wvMetric.firstFrameMs>=0")
                    expect(page.locator('#play .wvMediaLoading')).to_be_hidden()
                    video.focus()
                    expect(video).to_be_focused()
                    self.assertTrue(video.evaluate("""v=>{
                        const css=getComputedStyle(v);
                        return !v.classList.contains('tv-focused')&&css.outlineStyle==='none'&&css.boxShadow==='none';
                    }"""))
                    # The selected video still accepts the remote and opens its controls.
                    page.keyboard.press('Enter')
                    control=page.locator('.wvLiveControl[data-live-action="channels"]')
                    expect(control).to_be_visible()
                    control.focus()
                    expect(control).to_be_focused()
                    self.assertTrue(control.locator(".wvLiveControlIcon").evaluate("v=>getComputedStyle(v).outlineStyle!=='none'||getComputedStyle(v).boxShadow!=='none'||getComputedStyle(v).backgroundColor==='rgb(255, 255, 255)'"))
                    page.close()
            browser.close()


if __name__ == '__main__':
    unittest.main()
