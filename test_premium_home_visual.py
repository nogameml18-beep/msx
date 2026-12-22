"""Premium paint is shared by the actual /tv and MSX HTML, not excluded clients.

Fixtures are deliberately synthetic and local; provider artwork is decoded by
Pillow and the browser. Legacy CSS declarations are stripped to emulate the
old layout subset; this doesn't claim an actual physical AFTM test.
"""
import io
import json
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
from test_tv_webos_legacy_css import emulate_legacy_css
import test_tv_home_profile_cache as fixture
import test_tv_mobile_portrait as mobile_fixture
import artwork_thumbs
import server


def fixture_art(target):
    if 'broken' in target.path:
        raise artwork_thumbs.ArtworkFailure(404)
    size=(1100,620) if 'landscape' in target.path or 'wide' in target.path else (340,510)
    img=Image.new('RGB',size,'#8b376a')
    draw=ImageDraw.Draw(img)
    draw.rectangle((size[0]//2,0,size[0],size[1]),fill='#db8b51')
    buf=io.BytesIO();img.save(buf,'JPEG')
    return buf.getvalue(),'image/jpeg'


class PremiumHomeVisualTests(unittest.TestCase):
    open_page=fixture.HomeTvProfileCacheTests.open_page
    checkpoint=fixture.HomeTvProfileCacheTests.checkpoint
    phone=mobile_fixture.MobilePortraitTests.phone

    def setUp(self):
        art=patch.object(server,'ARTWORK_THUMBS',artwork_thumbs.ArtworkThumbs(fetch=fixture_art))
        art.start();self.addCleanup(art.stop)
        fixture.HomeTvProfileCacheTests.setUp(self)

    def assert_premium(self,page,width,touch=False):
        hero=page.locator('.homeHero')
        expect(hero.locator('h1')).to_be_visible(timeout=12000)
        image=hero.locator('.wvHeroBackdrop.wvHeroOn').last
        expect(image).to_be_visible(timeout=12000)
        page.wait_for_function("document.querySelector('.wvHeroBackdrop.wvHeroOn').naturalWidth>0")
        self.assertGreater(image.evaluate('img=>img.naturalWidth'),120)
        box=image.bounding_box()
        self.assertLessEqual(box['x'],1,box)
        self.assertGreaterEqual(box['x']+box['width'],width-1,box)
        expect(image).to_have_css('object-fit','cover')
        expect(page.locator('body')).to_have_css('background-color','rgb(7, 9, 16)')
        expect(hero).to_have_css('background-color','rgb(7, 9, 16)')
        gradient=hero.evaluate("el=>getComputedStyle(el,'::after').backgroundImage")
        self.assertIn('linear-gradient',gradient)
        self.assertIn('7, 9, 16',gradient)
        self.assertEqual(hero.evaluate("el=>getComputedStyle(el).backdropFilter || 'none'"),'none')
        buttons=hero.locator('.heroActions>button')
        expect(buttons).to_have_count(3)
        expect(hero.locator('.primary')).to_contain_text('Assistir')
        expect(hero.locator('.heroFavorite')).to_contain_text('Favoritar')
        expect(hero.locator('.wvHeroInfoLabel')).to_have_text('Info')
        poster=page.locator('.homeRankings .rankRail .tile .poster').first
        expect(poster).to_be_visible()
        expect(poster).to_have_css('background-color','rgb(11, 14, 23)')
        rect=poster.bounding_box()
        self.assertGreater(rect['width'],45,rect)
        self.assertAlmostEqual(rect['height']/rect['width'],1.5,delta=.12,msg=str(rect))
        label=page.locator('.homeRankings .rankRail .tile .name').first
        expect(label).to_have_css('text-overflow','ellipsis')
        expect(label).to_have_css('white-space','nowrap')
        if touch:
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            for button in buttons.all():self.assertGreaterEqual(button.bounding_box()['height'],44)
        else:
            self.assertLessEqual(box['y'],1)
            home=page.locator('#topNav [data-nav=home]')
            home.focus();page.keyboard.press('ArrowDown')
            expect_home_focus(hero.locator('.heroActions .primary'))
            page.keyboard.press('ArrowDown')
            tile=page.locator('.rankRail').first.locator('.tile').first
            expect_home_focus(tile)
            self.assertEqual(tile.locator('.poster').evaluate("el=>getComputedStyle(el,'::after').borderTopWidth"),'4px')
            expect(page.locator('.stage>.top')).to_have_css('background-color','rgb(11, 14, 23)')

    def test_supported_tv_full_bleed_and_legacy_jpeg_card(self):
        for width,height,agent,route,legacy in (
            (960,540,'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/53 Safari/537.36 MSX','/msx/cinema?from=msx',True),
            (1280,720,'Mozilla/5.0 (Web0S; Linux; SmartTV) Chrome/68.0.0.0','/tv?from=msx',True),
            (1920,1080,'SMART-TV Tizen MSX','/tv?from=msx',False)):
            with self.subTest(viewport=(width,height),agent=agent):
                page=self.open_page(user_agent=agent)
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                if legacy:
                    def strip_css(request):
                        resp=request.fetch()
                        request.fulfill(response=resp,body=emulate_legacy_css(resp.text(),53))
                    page.route(self.origin+route,strip_css)
                page.goto(self.origin+route)
                self.assert_premium(page,width)
                page.close()

    def test_android_mobile_full_bleed_and_tappable_buttons(self):
        page=self.phone((360,800))
        page.goto(self.origin+'/tv')
        self.assert_premium(page,360,touch=True)
        page.close()

    def test_excluded_legacy_html_unmodified_by_premium_paint(self):
        self.assertNotIn('wv-premium-home-visual',server.ASSETS['tv-layout-legacy.html'])
        self.assertIn('wv-premium-home-visual',server.ASSETS['msx-tv.html'])
        self.assertIn('wv-premium-home-visual',server.ASSETS['msx-cinema.html'])
