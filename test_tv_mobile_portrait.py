"""Touch-only portrait mode on the shared /tv HTML, never on the MSX route."""
import contextlib
import io
import json
import re
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class MobilePortraitTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    checkpoint = fixture.HomeTvProfileCacheTests.checkpoint
    WIDTHS = ((360,800),(390,844),(412,915))

    def phone(self, size, *, touch=True, stored=True):
        context = self.browser.new_context(
            viewport=dict(zip(('width','height'),size)), has_touch=touch,
            is_mobile=touch, device_scale_factor=2,
            user_agent='Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36',
            permissions=['clipboard-read','clipboard-write'])
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(8000)
        if stored:
            token=json.dumps(self.device['token'])
            page.add_init_script(f"localStorage.setItem('wv_device_token',{token});localStorage.setItem('wv_native_token',{token})")
        def art(route):
            w,h=(1280,720) if 'landscape' in route.request.url else (340,500)
            route.fulfill(content_type='image/svg+xml',body=
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"><rect width="100%" height="100%" fill="#623b84"/></svg>')
        page.route('https://image.tmdb.org/**',art)
        page.route('https://art.example.invalid/**',art)
        return page

    def assert_no_overflow(self,page):
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))

    def test_five_touch_tabs_and_isolated_rotation(self):
        for size in self.WIDTHS:
            with self.subTest(size=size):
                page=self.phone(size)
                page.goto(self.origin+'/tv')
                expect(page.locator('body')).to_have_class(re.compile('wv-mobile-portrait'))
                expect(page.locator('.homeHero h1')).to_be_visible()
                expect(page.locator('#wvHomePreload')).to_have_count(0)
                expect(page.locator('#wvEntryProfiles')).to_have_count(0)
                nav=page.locator('#mobileNav')
                expect(nav.get_by_role('button')).to_have_count(5)
                labels=('Início','Ao vivo','Filmes','Séries','Futebol')
                for i,label in enumerate(labels):
                    expect(nav.get_by_role('button').nth(i)).to_have_accessible_name(label)
                expect(nav.locator('[aria-current=page]')).to_have_accessible_name('Início')
                expect(nav).to_have_css('position','fixed')
                bar=nav.bounding_box()
                self.assertAlmostEqual(bar['y']+bar['height'],size[1],delta=2)
                self.assert_no_overflow(page)
                for key in ('searchShortcut','profileShortcut'):
                    box=page.locator('#'+key).bounding_box()
                    self.assertGreaterEqual(box['width'],40)
                    self.assertGreaterEqual(box['height'],40)
                page.set_viewport_size({'width':size[1],'height':size[0]})
                expect(page.locator('body')).not_to_have_class(re.compile('wv-mobile-portrait'))
                expect(nav).to_be_hidden()
                page.close()

    def test_scope_excludes_msx_and_mouse(self):
        msx=self.phone(self.WIDTHS[1])
        msx.goto(self.origin+'/tv?from=msx')
        expect(msx.locator('.homeHero')).to_be_visible()
        expect(msx.locator('body')).not_to_have_class(re.compile('wv-mobile-portrait'))
        desktop=self.phone(self.WIDTHS[1],touch=False)
        desktop.goto(self.origin+'/tv')
        expect(desktop.locator('.homeHero')).to_be_visible()
        expect(desktop.locator('body')).not_to_have_class(re.compile('wv-mobile-portrait'))

    def test_pending_device_copy_mac_and_pin_does_not_reregister(self):
        page=self.phone(self.WIDTHS[0],stored=False)
        requests=[]
        page.on('request',lambda r: requests.append(r) if r.url.endswith('/api/device/register') else None)
        page.goto(self.origin+'/tv')
        expect(page.get_by_role('heading',name='Vincular Lista de Reprodução')).to_be_visible()
        for node,name,pattern in (('code','Copiar MAC',r'^02(?::[0-9A-F]{2}){5}$'),
                                  ('pairing','Copiar código',r'^\d{8}$')):
            value=page.locator('#'+node)
            expect(value).to_have_text(re.compile(pattern))
            page.get_by_role('button',name=name,exact=True).tap()
            self.assertEqual(page.evaluate('navigator.clipboard.readText()'),value.inner_text())
        self.assertEqual(len(requests),1)
        self.assert_no_overflow(page)

    def test_immersive_hero_swipe_and_shelf_geometry(self):
        for width,height in self.WIDTHS:
            with self.subTest(width=width):
                page=self.phone((width,height))
                key=f'wv_resume_v1:{self.device["code"]}:principal'
                rows={f'x|{self.revision}|movie|1|{n}':self.checkpoint(n,title)
                      for n,title in ((1,'Aurora'),(4,'O Viajante'))}
                profiles=f'wv_profiles_v1:{self.device["code"]}'
                page.add_init_script(f"localStorage.setItem({json.dumps(key)},JSON.stringify({json.dumps(rows)}));"
                    f"localStorage.setItem({json.dumps(profiles)}, JSON.stringify({{selected:'principal',profiles:[{{id:'principal',name:'Principal',avatar:0}}]}}))")
                page.goto(self.origin+'/tv')
                hero=page.locator('.homeHero')
                expect(hero.locator('h1')).to_be_visible()
                expect(hero.locator('.wvHeroBackdrop.wvHeroOn')).to_be_visible()
                expect(page.locator('.wvGranted,#wvHomePreload')).to_have_count(0)
                self.assertAlmostEqual(hero.bounding_box()['y'],0,delta=1)
                self.assertAlmostEqual(hero.bounding_box()['height']/height,.68,delta=.035)
                actions=hero.locator('.heroActions')
                expect(actions.get_by_role('button')).to_have_count(3)
                main,info,heart=actions.locator('.primary'),actions.locator('.heroInfoButton'),actions.locator('.heroFavorite')
                for control in (main,info,heart):
                    self.assertAlmostEqual(control.bounding_box()['height'],46,delta=1)
                self.assertEqual(sorted([main,info,heart],key=lambda x:x.bounding_box()['x']),[main,info,heart])
                self.assertAlmostEqual(heart.bounding_box()['width'],46,delta=1)
                expect(hero.locator('.wvMobileHeroRank')).to_have_text('TOP 1 DA SEMANA')
                hero_dots=hero.locator('.dots button[aria-pressed="true"]')
                self.assertAlmostEqual(hero_dots.bounding_box()['width'],23,delta=1)
                continue_card=page.locator('.continueRail .continueArt').first
                expect(continue_card).to_be_visible()
                box=continue_card.bounding_box()
                self.assertAlmostEqual(box['width']/box['height'],16/9,delta=.05)
                rail=page.locator('.homeRankings .rankRail').first
                expect(rail.locator('.tile')).to_have_count(10)
                self.assertTrue(rail.evaluate('el=>el.scrollWidth>el.clientWidth'))
                expect(rail).to_have_css('scroll-snap-type','x')
                poster=rail.locator('.tile .poster').first
                b=poster.bounding_box()
                self.assertAlmostEqual(b['width']/b['height'],2/3,delta=.05)
                self.assertTrue(2.5<width/b['width']<3.25)
                partial=page.locator('.continueRail .continueCard').nth(1).bounding_box()
                self.assertLess(partial['x'],width)
                self.assertGreater(partial['x']+partial['width'],width)
                self.assert_no_overflow(page)
                if width==390:
                    # Hit the real mobile layout with a browser-dispatched touch gesture.
                    old=hero_dots.get_attribute('aria-label')
                    cdp=page.context.new_cdp_session(page)
                    for event,points in [('touchStart',[{'x':310,'y':215}]),
                                         ('touchMove',[{'x':230,'y':216}]),
                                         ('touchMove',[{'x':140,'y':216}]),('touchEnd',[])]:
                        cdp.send('Input.dispatchTouchEvent',{'type':event,'touchPoints':points})
                    expect(hero_dots).not_to_have_attribute('aria-label',old)
                    info.tap()
                    expect(page.locator('#detail')).to_be_visible()
                    page.locator('#detailClose').tap()
                    expect(page.locator('#detail')).to_be_hidden()
                page.close()

    def test_catalog_search_sports_and_live_use_same_touch_surface(self):
        @contextlib.contextmanager
        def mobile_provider(url):
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            if action=='get_live_categories':
                yield io.BytesIO(json.dumps([{'category_id':'1','category_name':'Esportes'}]).encode())
            else:
                with fixture.public_art_provider(url) as response:
                    yield response
        server.CATALOG_V3.direct.opener=mobile_provider
        for size in self.WIDTHS:
            with self.subTest(size=size):
                page=self.phone(size)
                page.goto(self.origin+'/tv')
                expect(page.locator('.homeHero h1')).to_be_visible()
                expect(page.locator('#wvHomePreload')).to_have_count(0)
                nav=page.locator('#mobileNav')
                for key in ('movie','series'):
                    nav.locator(f'[data-nav={key}]').tap()
                    expect(nav.locator(f'[data-nav={key}]')).to_have_attribute('aria-current','page')
                    grid=page.locator('.vodGrid')
                    expect(grid.locator('.tile').first).to_be_visible()
                    self.assertEqual(len(grid.evaluate("e=>getComputedStyle(e).gridTemplateColumns").split()),3)
                    self.assert_no_overflow(page)
                nav.locator('[data-nav=home]').tap()
                page.locator('#searchShortcut').tap()
                page.get_by_role('textbox',name='Buscar conteúdo').fill('Aurora')
                group=page.locator('.searchGroup[data-result-kind=movie] .grid')
                expect(group.locator('.tile').first).to_be_visible()
                self.assertEqual(len(group.evaluate("e=>getComputedStyle(e).gridTemplateColumns").split()),3)
                self.assert_no_overflow(page)
                nav.locator('[data-nav=live]').tap()
                expect(page.locator('.wvUnifiedShell .channelButton').first).to_be_visible()
                stage=page.locator('.wvPreviewStage')
                box=stage.bounding_box()
                self.assertAlmostEqual(box['width']/box['height'],16/9,delta=.06)
                self.assertLess(box['y'],100)
                expect(page.locator('#video')).to_have_count(1)
                expect(page.locator('.wvUnifiedShell .liveCategories .liveScroll')).to_have_css('overflow-x','auto')
                expect(nav).to_be_visible()
                self.assert_no_overflow(page)
                nav.locator('[data-nav=sport]').tap()
                sports=page.locator('.liveCinema .liveChannels .liveScroll')
                expect(sports.locator('.channelButton').first).to_be_visible()
                self.assertEqual(len(sports.evaluate("e=>getComputedStyle(e).gridTemplateColumns").split()),3)
                self.assert_no_overflow(page)
                page.close()
