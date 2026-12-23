"""Real Chromium mobile layout and real local channels; no production device data."""
import json
import os
import re
import subprocess
import unittest
from unittest.mock import patch
from playwright.sync_api import expect, sync_playwright
from tv_browser_test_setup import browser_artwork_namespace, select_startup_profile
import server
import xtream_direct
import test_tv_home_profile_cache as home_fixture
import test_tv_mobile_portrait as portrait_fixture
import test_tv_live_controls as live_fixture


@browser_artwork_namespace()
class CompactHome(unittest.TestCase):
    setUp = home_fixture.HomeTvProfileCacheTests.setUp
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    phone = portrait_fixture.MobilePortraitTests.phone

    def test_posters_with_separate_visible_rank(self):
        for width,height in ((360,800),(390,844),(412,915)):
            with self.subTest(width=width):
                page=self.phone((width,height));page.goto(self.origin+'/tv')
                rail=page.locator('.homeRankings .rankRail').first
                expect(rail.locator('.tile').first).to_be_visible(timeout=15000)
                poster=rail.locator('.tile .poster').first
                rank=rail.locator('.tile>.rank').first
                expect(rank).to_have_text('1')
                expect(rank).to_be_visible()
                self.assertLessEqual(rank.bounding_box()['x']+rank.bounding_box()['width'],poster.bounding_box()['x']+1)
                bounds=poster.bounding_box()
                self.assertAlmostEqual(bounds['width']/bounds['height'],2/3,delta=.05)
                self.assertTrue(3.2 < width/bounds['width'] < 4.2)
                label=rail.locator('.tile .name').first
                self.assertAlmostEqual(label.bounding_box()['height'],34,delta=2)
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                page.close()


class TouchGuide(unittest.TestCase):
    setUp=live_fixture.LiveTvControlsTests.setUp
    start_http=live_fixture.LiveTvControlsTests.start_http
    exchange=live_fixture.LiveTvControlsTests.exchange
    post=live_fixture.LiveTvControlsTests.post

    def test_real_category_arrows_and_tap_video_to_close(self):
        self.xtream_channels={
            '1':[{'category_id':'1','stream_id':100+n,'name':f'ALFA {n+1} HD'} for n in range(8)],
            '2':[{'category_id':'2','stream_id':120+n,'name':f'BETA {n+1} HD'} for n in range(9)]
        }
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        self.jobs.enqueue(self.device['code'],self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one())
        self.use_real_media=True; self.media_idle_timeout=60
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=12',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','40','-c:v','libx264','-preset','ultrafast','-c:a','aac','-g','12','-pix_fmt','yuv420p',
                        str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=browser.new_page(ignore_https_errors=True,is_mobile=True,has_touch=True,
                viewport={'width':390,'height':844},device_scale_factor=1,
                user_agent='Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36')
            page.set_default_timeout(12000)
            select_startup_profile(page)
            page.add_init_script("localStorage.setItem('wv_device_token',"+json.dumps(self.token)+");localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            page.goto(origin+'/tv')
            expect(page.locator('body')).to_have_class(re.compile('wv-mobile-portrait'))
            page.locator('#mobileNav [data-nav=live]').tap()
            expect(page.locator('.wvUnifiedShell .channelButton').first).to_be_visible()
            trigger=page.locator('.wvLivePhoneFilters button').first
            expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
            trigger.tap()
            sheet=page.locator('.wvLiveCategorySheet')
            expect(sheet.locator('.wvLiveCategoryRows small').filter(has_text='17')).to_be_visible()
            sheet.locator('.wvLiveCategoryRows button').filter(has_text='TV 1').tap()
            expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('TV 1')
            expect(page.locator('.channelButton').filter(has_text='ALFA 1').first).to_be_visible()
            trigger.tap()
            expect(sheet.locator('.wvLiveCategoryRows button').filter(has_text='TV 1').locator('small')).to_have_text('8')
            sheet.get_by_role('button',name='Fechar',exact=True).tap()
            expect(page.locator('.wvPreviewExpand')).to_be_visible()
            page.evaluate("window.__immersive=[]; window.WhoVisionNative={setLiveFullscreen:v=>{window.__immersive.push(v);return true}}")
            page.locator('.wvPreviewExpand').tap()
            expect(page.locator('#play.wvFsTarget')).to_be_visible()
            page.set_viewport_size({'width':844,'height':390})
            expect(page.locator('#play')).not_to_have_class(re.compile('wvFsLandscape'))
            expect(page.locator('#wvLiveChannels')).to_be_visible()
            page.locator('#wvLiveChannels').tap()
            drawer=page.locator('#wvLiveChannelDrawer')
            expect(drawer).to_be_visible()
            expect(drawer.get_by_role('button',name='Próxima categoria')).to_be_visible()
            expect(drawer.get_by_role('button',name='Categoria anterior')).to_be_visible()
            drawer.get_by_role('button',name='Próxima categoria').tap()
            expect(drawer.locator('.wvGuideCategoryCount')).to_have_text('9 canais')
            expect(drawer.locator('.wvQuickChannel').first).to_contain_text('BETA')
            drawer.get_by_role('button',name='Categoria anterior').tap()
            expect(drawer.locator('.wvGuideCategoryCount')).to_have_text('8 canais')
            expect(drawer.locator('.wvQuickChannel').first).to_contain_text('ALFA')
            # Tap the unobstructed left-hand video area, never the channel.
            page.touchscreen.tap(120,180)
            expect(drawer).to_have_count(0)
            expect(page.locator('#play.wvFsTarget')).to_be_visible()
            self.assertEqual(page.evaluate('window.__immersive'),[True])
            page.touchscreen.tap(120,180)
            page.locator('#play .wvLiveFullBack').tap()
            page.wait_for_function('window.__immersive.length===2')
            self.assertEqual(page.evaluate('window.__immersive'),[True,False])
            page.set_viewport_size({'width':390,'height':844})
            expect(page.locator('#play.wvLiveDocked')).to_be_visible()
            browser.close()
