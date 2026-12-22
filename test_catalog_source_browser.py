"""Catalog provider artwork takes precedence in both supported web entries."""
import base64
import json
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture

PIXEL = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX9sAAAAASUVORK5CYII=')
ORIGIN_ART = '/api/device/artwork-thumb/' + 'a'*32
BROKEN_ART = '/api/device/artwork-thumb/' + 'b'*32
STALLED_ART = '/api/device/artwork-thumb/' + 'c'*32
FALLBACK = 'https://image.tmdb.org/t/p/w185/verified.jpg'


class CatalogSourceBrowserTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    auto_profile = True

    def test_grid_paints_provider_then_fallback_in_msx_and_android(self):
        matrix = [
            ('/msx/cinema', 'wv_native_token', 960, 540, False),
            ('/msx/cinema', 'wv_native_token', 1280, 720, False),
            ('/tv', 'wv_device_token', 1920, 1080, False),
            ('/tv', 'wv_device_token', 360, 800, True),
            ('/tv', 'wv_device_token', 390, 844, True),
        ]
        for path, token_key, width, height, mobile in matrix:
            with self.subTest(path=path,width=width):
                page = self.open_page(has_touch=mobile, user_agent=(
                    'Mozilla/5.0 (Linux; Android 11; Mobile) Chrome/120.0 Safari/537.36'
                    if mobile else 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/59 Safari/537.36 MSX'
                    if width==960 else 'SMART-TV Tizen MSX' if path.startswith('/msx')
                    else 'Mozilla/5.0 (Linux; Android 11; Android TV) Chrome/120.0 Safari/537.36'))
                if width == 960:
                    page.context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate', {'rate':6})
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script(f'localStorage.setItem({json.dumps(token_key)},{json.dumps(self.device["token"])});')
                if path == '/tv':
                    platform = 'android_mobile' if mobile else 'android_tv'
                    page.add_init_script(f'window.WhoVisionNative={{getPlatform:function(){{return "{platform}"}}}};')
                page.route('**'+ORIGIN_ART, lambda rt: rt.fulfill(content_type='image/png', body=PIXEL))
                page.route('**'+BROKEN_ART, lambda rt: rt.fulfill(status=404))
                # Accelerate only application image deadlines; leave real browser
                # requests open so this exercises the timeout, not HTTP 404.
                page.add_init_script("""(function(){
                  var original=window.setTimeout;
                  window.setTimeout=function(fn,ms){
                    return original.apply(window,[fn,ms===8500?600:ms].concat([].slice.call(arguments,2)))
                  }
                })();""")
                held=[]
                page.route('**'+STALLED_ART,lambda rt:held.append(rt))

                # Modern Android uses the sharper bounded TMDB rendition;
                # legacy AFTM/Tizen retains the smaller JPEG-compatible one.
                expected_fallback=FALLBACK.replace('/w185/','/w342/') if path=='/tv' else FALLBACK
                page.route(expected_fallback, lambda rt: rt.fulfill(content_type='image/png', body=PIXEL))
                seen = []
                def artwork(rt):
                    args = rt.request.post_data_json
                    if args.get('artwork_only'):
                        seen.append(args['id'])
                        rt.fulfill(json={'poster':FALLBACK} if args['id'] in ('402','403','405') else {})
                    else:
                        rt.fulfill(json={})
                page.route('**/api/device/movie/details', artwork)
                rows = [dict(id=str(401 + n), kind='movie', name=name,
                             category='801', **({'thumb':thumb} if thumb else {}))
                        for n, (name, thumb) in enumerate([
                            ('A Capa do provedor',ORIGIN_ART), ('B Capa quebrada',BROKEN_ART),
                            ('C Sem capa no provedor',''), ('D Sem arte em nenhuma fonte',''),
                            ('E Capa sem resposta',STALLED_ART), ('F Capa definitivamente indisponível',BROKEN_ART)])]
                def browse(rt):
                    args = rt.request.post_data_json
                    table = rows if args.get('category') == '801' else []
                    rt.fulfill(json={'version':self.revision,'total':len(table),'catalog_total':0,
                        'partial_all':True,'items':table,
                        'categories':[{'id':'801','name':'Em Alta','count':len(rows)}]})
                page.route('**/api/device/catalog/vod-browse', browse)
                if mobile:
                    page.route('**/api/device/xtream/categories', lambda r:r.fulfill(
                        json=[{'id':'801','name':'Em Alta'}]))
                    page.route('**/api/device/xtream/page', lambda r:r.fulfill(
                        json={'version':self.revision,'items':rows,'count':len(rows),'next':None}))
                page.goto(self.origin + path)
                expect(page.locator('#wvHomePreload')).to_have_count(0, timeout=9000)
                tab = page.locator(f'{"#mobileNav" if mobile else "#topNav"} [data-nav=movie]')
                tab.click()
                if not mobile:
                    category = page.locator('[data-vod-category="group:801"]')
                    expect(category).to_be_visible(timeout=9000)
                    category.click()
                def image(title):
                    return page.get_by_role('button',name=title,exact=True).locator('img.wvVodPoster, .poster img')
                for title, src in [(rows[0]['name'],ORIGIN_ART), (rows[1]['name'],expected_fallback), (rows[2]['name'],expected_fallback),(rows[4]['name'],expected_fallback)]:
                    img = image(title)
                    expect(img).to_have_attribute('src',src,timeout=9000)
                    expect(img).to_be_visible()
                    geom = img.evaluate('node=>[node.naturalWidth,node.getBoundingClientRect().width,node.getBoundingClientRect().height]')
                    self.assertGreater(geom[0],0)
                    if not mobile:
                        self.assertAlmostEqual(geom[2]/geom[1],1.5,delta=.04)
                self.assertNotIn('401',seen)
                self.assertEqual(seen.count('405'),1)
                self.assertEqual(len(held),1)
                held.pop().fulfill(content_type='image/png',body=PIXEL)
                expect(image(rows[4]['name'])).to_have_attribute('src',expected_fallback)
                expect(page.get_by_text('Lista geral indisponível. Escolha uma categoria.')).not_to_be_visible()
                expect(page.get_by_text('O provedor não fornece a lista completa.',exact=False)).not_to_be_visible()
                for item in (rows[3], rows[5]):
                    card=page.get_by_role('button',name=item['name'],exact=True)
                    placeholder=card.locator('.wvCoverPlaceholder.wvCoverMissing')
                    expect(placeholder).to_be_visible(timeout=9000)
                    expect(placeholder.locator('.wvMissingBrand')).to_have_text('WhoVision')
                    self.assertFalse(image(item['name']).is_visible())
                    geom=placeholder.evaluate('node=>[node.getBoundingClientRect().width,node.getBoundingClientRect().height]')
                    self.assertGreater(geom[0],30)
                    self.assertAlmostEqual(geom[1]/geom[0],1.5,delta=.10)
                for item in (rows[0],rows[1],rows[2],rows[4]):
                    expect(page.get_by_role('button',name=item['name'],exact=True).locator('.wvCoverPlaceholder')).not_to_be_visible()

    def test_series_missing_and_valid_poster_on_msx_and_mobile(self):
        for path, token_key, width, height, mobile in (
            ('/msx/cinema','wv_native_token',1280,720,False),
            ('/tv','wv_device_token',360,800,True),
        ):
            with self.subTest(path=path):
                page=self.open_page(has_touch=mobile,user_agent=(
                    'Mozilla/5.0 (Linux; Android 11; Mobile) Chrome/120.0 Safari/537.36'
                    if mobile else 'SMART-TV Tizen MSX'))
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script(f'localStorage.setItem({json.dumps(token_key)},{json.dumps(self.device["token"])});')
                if mobile:
                    page.add_init_script('window.WhoVisionNative={getPlatform:function(){return "android_mobile"}};')
                page.route('**'+ORIGIN_ART, lambda rt:rt.fulfill(content_type='image/png',body=PIXEL))
                page.route('**'+BROKEN_ART, lambda rt:rt.fulfill(status=404))
                rows=[
                    {'id':'501','kind':'series','name':'A Série com capa','category':'802','thumb':ORIGIN_ART},
                    {'id':'502','kind':'series','name':'B Série sem capa','category':'802'},
                    {'id':'503','kind':'series','name':'C Série capa inválida','category':'802','thumb':BROKEN_ART},
                ]
                def browse(rt):
                    args=rt.request.post_data_json
                    table=rows if args.get('category')=='802' else []
                    rt.fulfill(json={'version':self.revision,'total':len(table),'catalog_total':0,
                        'partial_all':True,'items':table,
                        'categories':[{'id':'802','name':'Séries','count':len(rows)}]})
                page.route('**/api/device/catalog/vod-browse',browse)
                requests=[]
                def fallback(rt):
                    data=rt.request.post_data_json
                    if data.get('artwork_only'):requests.append(data.get('id'))
                    rt.fulfill(json={})
                page.route('**/api/device/msx/series/details',fallback)
                if mobile:
                    page.route('**/api/device/xtream/categories',lambda rt:rt.fulfill(json=[{'id':'802','name':'Séries'}]))
                    page.route('**/api/device/xtream/page',lambda rt:rt.fulfill(json={'version':self.revision,'items':rows,'count':len(rows),'next':None}))
                try:
                    page.goto(self.origin+path)
                    expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=9000)
                    page.locator(f'{"#mobileNav" if mobile else "#topNav"} [data-nav=series]').click()
                    if not mobile:
                        page.locator('[data-vod-category="group:802"]').click()
                    good=page.get_by_role('button',name=rows[0]['name'],exact=True)
                    expect(good.locator('img')).to_be_visible()
                    expect(good.locator('.wvCoverPlaceholder')).not_to_be_visible()
                    for row in rows[1:]:
                        card=page.get_by_role('button',name=row['name'],exact=True)
                        expect(card.locator('.wvCoverMissing .wvMissingBrand')).to_have_text('WhoVision')
                        expect(card.locator('img')).not_to_be_visible()
                    self.assertNotIn('501',requests)
                finally:
                    page.close()

    def test_home_missing_logo_without_replacing_titles_or_artwork(self):
        page=self.open_page(user_agent='SMART-TV Tizen MSX')
        page.add_init_script(f'localStorage.setItem("wv_native_token",{json.dumps(self.device["token"])});')
        page.route('https://image.tmdb.org/**',lambda rt:rt.fulfill(status=404))
        # Only the artwork requests are controlled, not the real authenticated
        # catalog, Home composition or navigation. All surviving titles remain real.
        page.route('**/api/device/artwork-thumb/**',lambda rt:rt.fulfill(status=404))
        def fallback(rt):
            if rt.request.post_data_json.get('artwork_only'):
                rt.fulfill(json={})
            else:
                rt.continue_()
        page.route('**/api/device/movie/details',fallback)
        page.route('**/api/device/msx/series/details',fallback)
        page.goto(self.origin+'/msx/cinema')
        expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=9000)
        tile=page.locator('.homeRankings .tile').first
        expect(tile).to_be_visible()
        title=tile.locator('.name').inner_text()
        expect(tile.locator('.wvCoverMissing .wvMissingBrand')).to_have_text('WhoVision',timeout=15000)
        expect(tile.locator('.name')).to_have_text(title)
        expect(tile.locator('img')).not_to_be_visible()
