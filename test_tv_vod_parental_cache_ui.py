"""Local fixture browser checks for guarded catalog landing and instant cache restore."""
import contextlib
import io
import json
import re
import time
from tv_browser_test_setup import browser_artwork_namespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit

from tv_browser_test_setup import expect_catalog_focus, select_startup_profile

from playwright.sync_api import expect,sync_playwright

import test_tv_live_controls


ADULT = {'13':'Adultos Brasileirinhas XXX','14':'Adultos | Onlyfans & Privacy'}
EXCLUDED = re.compile(r'Luar no jardim|Luar na cozinha')
HEIGHTS = ((960,540),(1280,720),(1920,1080))


@browser_artwork_namespace()
class CatalogCacheAndGuardTests(unittest.TestCase):
    fixture = test_tv_live_controls.LiveTvControlsTests
    setUp = fixture.setUp
    start_http = fixture.start_http
    exchange = fixture.exchange
    post = fixture.post
    configure_live = fixture.configure_live
    launch = fixture.launch
    remote = staticmethod(fixture.remote)

    def configure_catalog(self):
        self.configure_live()
        original = self.jobs.direct.opener
        now = int(time.time())
        @contextlib.contextmanager
        def provider(url):
            q = parse_qs(urlsplit(url).query)
            action = q.get('action',[''])[0]
            if action in ('get_vod_categories','get_series_categories'):
                rows = [{'category_id':str(cid),'category_name':name} for cid,name in
                        [(11,'Aventura'),(12,'Documentários'),*ADULT.items()]]
            elif action in ('get_vod_streams','get_series'):
                kind = 'Filme' if action=='get_vod_streams' else 'Série'
                field = 'stream_id' if action=='get_vod_streams' else 'series_id'
                rows=[]
                for cid,titles in [
                    (11,[f'{kind} Aventura {i:02}' for i in range(1,51)]+['Luar na varanda']),
                    (12,[f'{kind} Arquivo {i:02}' for i in range(1,27)]),
                    (13,['Luar no jardim']),(14,['Luar na cozinha'])]:
                    for n,title in enumerate(titles,1):
                        rows.append({field:cid*100+n,'category_id':str(cid),'name':title,
                                     'added':str(now-n),'year':'2025',
                                     'stream_icon':f'https://art.example.org/fixtures/{cid}-{n}.svg',
                                     'cover':f'https://art.example.org/fixtures/{cid}-{n}.svg',
                                     'rating':'10' if cid in (13,14) else '6.8'})
                requested = q.get('category_id',[''])[0]
                if requested:
                    rows = [r for r in rows if r['category_id']==requested]
            elif action in ('get_vod_info','get_series_info'):
                rows = {'info':{'plot':'Uma visita em família.', 'releasedate':'2025-09-05',
                                'backdrop_path':['https://art.example.org/fixtures/landscape.svg']}}
            else:
                with original(url) as data:
                    yield data
                return
            yield io.BytesIO(json.dumps(rows).encode())
        self.stack.enter_context(patch.multiple(self.jobs.direct,opener=provider,account_opener=provider))

    def page(self,browser,width,height):
        page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                              viewport={'width':width,'height':height},timezone_id='America/Bahia')
        select_startup_profile(page)
        page.set_default_timeout(7500)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
        def art(route):
            w,h=(1280,720) if 'landscape.svg' in route.request.url else (340,510)
            route.fulfill(content_type='image/svg+xml',body=
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
                '<rect width="100%" height="100%" fill="#452573"/></svg>')
        page.route('https://art.example.org/fixtures/**',art)
        page.goto(self.tv_origin+'/tv?from=msx',wait_until='domcontentloaded')
        expect(page.locator('.homeHero h1')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0, timeout=5500)
        return page

    @staticmethod
    def cat(root,key):
        selector=f'.wvVodCategory[data-vod-category="{key}"]'
        if str(key).isdigit():
            selector+=f',.wvVodCategory[data-vod-category="group:{key}"]'
        return root.locator(selector)

    def test_guard_committed_sidebar_and_tab_cache_at_tv_resolutions(self):
        self.configure_catalog()
        with sync_playwright() as pw,self.launch(pw) as browser:
            for width,height in HEIGHTS:
                with self.subTest(viewport=(width,height)):
                    page=self.page(browser,width,height)
                    try:
                        self.check_catalog(page)
                    finally:
                        page.close()

    def check_catalog(self,page):
        bar=page.locator('.stage>.top')
        nav=page.locator('#topNav')
        movie=nav.locator('[data-nav=movie]')
        series=nav.locator('[data-nav=series]')
        live=nav.locator('[data-nav=live]')
        home=nav.locator('[data-nav=home]')
        movie_root=page.locator('.wvVodCatalog[data-kind=movie]')
        series_root=page.locator('.wvVodCatalog[data-kind=series]')
        body=page.locator('#content')
        expect(body.locator('.homeHero')).to_be_visible()
        for rail in body.locator('.homeRankings .rankRail').all():
            expect(rail.locator('.tile').first).to_be_visible()
            expect(rail).not_to_contain_text(EXCLUDED)
        expect(body.locator('.homeHero')).not_to_contain_text(EXCLUDED)

        held=[]
        captures=[]
        def catalog_request(route):
            req=route.request.post_data_json
            captures.append(req)
            held.append(route)
        page.route('**/api/device/catalog/vod-browse',catalog_request)
        with page.expect_request('**/api/device/catalog/vod-browse'):
            self.remote(page,movie)
        expect(movie_root).to_be_visible()
        expect(movie_root.locator('.wvVodCard')).to_have_count(0)
        expect(movie_root.locator('.wvVodStatus')).to_contain_text(re.compile('carregando',re.I))
        held.pop().continue_()
        page.unroute('**/api/device/catalog/vod-browse',catalog_request)

        cards=movie_root.locator('.wvVodCard')
        def card(index):
            return movie_root.locator(f'.wvVodCard[data-vod-index="{index}"]')
        all_cat=self.cat(movie_root,'all')
        expect(card(0)).to_be_visible()
        expect(all_cat.locator('.wvVodCategoryCount')).to_have_text('77')
        expect(movie_root.locator('.wvVodCardTitle').filter(has_text=EXCLUDED)).to_have_count(0)
        expect(self.cat(movie_root,13)).to_have_attribute('aria-current','false')
        expect(self.cat(movie_root,14)).to_have_attribute('aria-current','false')
        expect(self.cat(movie_root,13)).to_have_attribute('data-vod-locked','true')
        expect(self.cat(movie_root,14)).to_have_attribute('data-vod-locked','true')
        self.assertLessEqual(cards.count(),48)
        self.assertEqual(movie_root.locator('.wvVodViewport').evaluate("""v=>{
          const box=v.getBoundingClientRect(), rows=new Map();
          v.querySelectorAll('.wvVodCard').forEach(c=>{
            const r=c.getBoundingClientRect(), y=Math.round(r.top);
            if(r.top>=box.top-2&&r.bottom<=box.bottom+2)rows.set(y,(rows.get(y)||0)+1);
          });
          return [...rows.values()];
        }"""),[6,6])

        # Moving focus and Right must leave Todos active. OK alone selects.
        archive=self.cat(movie_root,12)
        archive.focus()
        page.wait_for_timeout(300)
        expect(archive).to_have_attribute('aria-current','false')
        page.keyboard.press('ArrowRight')
        expect_catalog_focus(card(0))
        expect(all_cat).to_have_attribute('aria-current','true')
        page.keyboard.press('ArrowLeft')
        expect_catalog_focus(all_cat)
        self.remote(page,archive)
        expect(archive).to_have_attribute('aria-current','true')
        expect_catalog_focus(card(0))
        expect(card(0).locator('.wvVodCardTitle')).to_contain_text('Arquivo')
        page.keyboard.press('ArrowLeft')
        expect_catalog_focus(archive)
        adventure=self.cat(movie_root,11)
        self.remote(page,adventure)
        expect(adventure).to_have_attribute('aria-current','true')

        # Adult-label categories exist only as intentional actions. Waiting or
        # moving RIGHT must never expose their harmless fixture entries.
        guarded=self.cat(movie_root,13)
        guarded.focus()
        guarded.hover()
        page.wait_for_timeout(420)
        expect(guarded).to_have_attribute('aria-current','false')
        page.keyboard.press('ArrowRight')
        expect_catalog_focus(card(0))
        expect(guarded).to_have_attribute('aria-current','false')
        expect(movie_root.locator('.wvVodCardTitle').filter(has_text=EXCLUDED)).to_have_count(0)
        self.remote(page,guarded)
        expect(guarded).to_have_attribute('aria-current','true')
        expect(cards).to_have_count(1)
        expect(cards.first.locator('.wvVodCardTitle')).to_have_text('Luar no jardim')

        self.remote(page,self.cat(movie_root,'recent'))
        expect(card(0)).to_be_visible()
        expect(movie_root.locator('.wvVodCardTitle').filter(has_text=EXCLUDED)).to_have_count(0)
        self.remote(page,self.cat(movie_root,'search'))
        search=page.get_by_role('searchbox',name='Título')
        expect_catalog_focus(search)
        search.fill('Luar')
        page.keyboard.press('Enter')
        expect(cards).to_have_count(1)
        expect(cards.first.locator('.wvVodCardTitle')).to_have_text('Luar na varanda')

        self.remote(page,archive)
        order=movie_root.locator('#wvVodOrder')
        self.remote(page,order)
        expect(order).to_have_accessible_name(re.compile('Z[–-]A'))
        expect(movie_root.locator('.wvVodViewport')).not_to_have_attribute('aria-busy','true')
        card(0).focus()
        page.keyboard.press('ArrowRight')
        expect_catalog_focus(card(1))
        page.keyboard.press('ArrowDown')
        expect_catalog_focus(card(7))
        # Beyond the two visible rows, the mounted buffer is also eager;
        # wait for the idle warm to give the next six covers their real src.
        buffered=movie_root.locator('.wvVodRow[data-vod-row="2"] .wvVodCard img')
        expect(buffered).to_have_count(6)
        page.wait_for_function("""()=>[...document.querySelectorAll('.wvVodCatalog[data-kind=movie] .wvVodRow[data-vod-row="2"] img')]
          .filter(i=>i.src&&i.loading!=='lazy'&&i.complete&&i.naturalWidth>0).length===6""")
        self.assertLessEqual(cards.count(),42)

        page.keyboard.press('Escape')
        expect(movie).to_be_focused()
        expect(movie_root.locator('.wvVodBrand')).to_be_hidden()
        self.assertTrue(bar.evaluate("""e=>{const c=getComputedStyle(e),m=c.backgroundColor.match(/rgba?\\((.*)\\)/);
          return m&&m[1].split(',').length===3&&c.opacity==='1'&&c.backdropFilter==='none'}"""))
        page.keyboard.press('ArrowDown')
        expect_catalog_focus(card(7))
        page.keyboard.press('Escape')
        self.remote(page,series)
        expect(series_root.locator('.wvVodCard').first).to_be_visible()
        page.keyboard.press('Escape')
        expect(series).to_be_focused()
        self.remote(page,live)
        expect(page.locator('.liveCinema .channelButton').first).to_be_visible()
        page.keyboard.press('Escape')
        expect(live).to_be_focused()
        expect(page.locator('.wvLiveContext')).to_be_hidden()
        expect(bar).to_have_css('background-color','rgb(11, 11, 16)')

        cache_calls=[]
        def record(req):
            if req.url.endswith('/catalog/vod-browse') and req.post_data_json.get('kind')=='movie':
                cache_calls.append(req.post_data_json)
        page.on('request',record)
        movie.focus()
        movie.evaluate("""tab=>{
          window.__catalogReturn=new Promise(done=>tab.addEventListener('click',()=>{
            const begin=performance.now();
            requestAnimationFrame(()=>setTimeout(()=>{
              const root=document.querySelector('.wvVodCatalog[data-kind=movie]');
              const focused=document.activeElement;
              done({elapsed:performance.now()-begin,category:focused&&focused.dataset.vodCategory,
                    cards:root&&root.querySelectorAll('.wvVodCard').length});
            },0));
          },{once:true,capture:true}));
        }""")
        page.keyboard.press('Enter')
        frame=page.evaluate('window.__catalogReturn')
        # Use a generous CI bound for a single-frame goal; absence of network
        # makes waiting on a rebuilt/uncached catalog fail independently.
        self.assertEqual(frame['category'],'all',frame)
        self.assertGreaterEqual(frame['cards'],12,frame)
        self.assertLess(frame['elapsed'],85,frame)
        expect_catalog_focus(all_cat)
        expect(all_cat).to_have_attribute('aria-current','true')
        expect(order).to_have_accessible_name(re.compile('A[–-]Z'))
        self.assertEqual(cache_calls,[])
        page.keyboard.press('Escape')
        expect(movie).to_be_focused()
        page.keyboard.press('Escape')
        expect(home).to_be_focused()
        expect(page.locator('.homeHero')).to_be_visible()
