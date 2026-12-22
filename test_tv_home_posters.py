"""Fast and credential-free poster resolution on the MSX Home."""
import json
import time
import unittest
from playwright.sync_api import expect

import test_tv_home_profile_cache as home_fixture


class HomePosterTests(unittest.TestCase):
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    checkpoint = home_fixture.HomeTvProfileCacheTests.checkpoint
    home = home_fixture.HomeTvProfileCacheTests.home

    def setUp(self):
        home_fixture.HomeTvProfileCacheTests.setUp(self)

    def prior_record(self, page, poster, ident=1):
        checkpoint=self.checkpoint(ident,'Aurora')
        checkpoint['poster']=poster
        storage={'wv_native_token':self.device['token'],
            f'wv_profiles_v1:{self.device["code"]}':json.dumps({'selected':'principal','profiles':[{'id':'principal','name':'Principal','avatar':0}]}),
            f'wv_resume_v1:{self.device["code"]}:principal':json.dumps({
                f'x|{self.revision}|movie|1|{ident}':checkpoint})}
        page.add_init_script(f'Object.entries({json.dumps(storage)}).forEach(([k,v])=>localStorage.setItem(k,v));')

    def test_continue_shows_saved_cover_without_waiting_for_catalog(self):
        for width in (1280,1920):
            with self.subTest(width=width):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':720 if width==1280 else 1080})
                self.prior_record(page,'https://image.tmdb.org/t/p/w500/saved-fixture.jpg')
                held=[]
                page.route('**/api/device/catalog/home',lambda route: held.append(route))
                page.goto(self.origin+'/tv?from=msx')
                poster=page.locator('.continueTile img')
                expect(poster).to_have_attribute('loading','eager')
                expect(poster).to_have_attribute('src','https://image.tmdb.org/t/p/w185/saved-fixture.jpg')
                poster.evaluate('img=>img.decode()')
                expect(page.locator('.continueTile .wvCoverPlaceholder')).to_be_hidden()
                self.assertTrue(held)
                page.close()

    def test_continue_uses_granted_provider_art_then_tmdb_on_image_failure(self):
        for client,status in (('aftm','provider'),('aftm','tmdb'),('aftm','none'),('android','none')):
            with self.subTest(client=client,art=status):
                # Hold the Home feed so legacy checkpoints must hydrate their
                # own art via the authorized route, not a racing Hero cover.
                if client=='aftm':
                    page=self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LMY47O) AppleWebKit/537.36 Chrome/59.0.3071.125 Safari/537.36 MSX')
                    page.set_viewport_size({'width':960,'height':540})
                    session=page.context.new_cdp_session(page)
                    session.send('Emulation.setCPUThrottlingRate',{'rate':6})
                    entry='/msx/cinema?from=msx'
                else:
                    from test_tv_mobile_portrait import MobilePortraitTests
                    page=MobilePortraitTests.phone(self,(390,844))
                    entry='/tv'
                self.prior_record(page,'')
                held=[]; requests=[]
                page.route('**/api/device/catalog/home',lambda route:held.append(route))
                provider='/api/device/artwork-thumb/'+'A'*32
                def resolve(route):
                    req=route.request.post_data_json
                    if req.get('id')!='1':
                        route.continue_()
                        return
                    requests.append('resolve')
                    self.assertTrue(req.get('artwork_thumbs'))
                    self.assertEqual(req.get('version'),self.revision)
                    route.fulfill(json={'id':'1','kind':'movie','name':'Aurora',
                                        'poster_url':provider})
                page.route('**/api/device/xtream/resolve',resolve)
                def proxy(route):
                    requests.append('provider')
                    if status!='provider':
                        route.fulfill(status=502,body='')
                    else:
                        route.fulfill(content_type='image/svg+xml',body=(
                            '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180">'
                            '<rect width="100%" height="100%" fill="#5868a7"/></svg>'))
                page.route('**'+provider,proxy)
                fallback='https://image.tmdb.org/t/p/w500/fallback-fixture.jpg'
                def details(route):
                    req=route.request.post_data_json
                    if not req.get('artwork_only'):
                        route.continue_()
                        return
                    requests.append('tmdb')
                    self.assertEqual(req.get('id'),'1')
                    route.fulfill(json={'poster':fallback} if status=='tmdb' else {})
                page.route('**/api/device/movie/details',details)
                if status=='none':
                    with page.expect_response(lambda response: '/api/device/movie/details' in response.url
                                              and response.request.post_data_json.get('artwork_only')):
                        page.goto(self.origin+entry)
                else:
                    page.goto(self.origin+entry)
                tile=page.locator('.continueTile')
                artwork=tile.locator('.continueArt')
                poster=artwork.locator('img')
                if status=='none':
                    expect(poster).to_have_count(0)
                    expect(tile).to_contain_text('Aurora')
                    expect(tile.get_by_role('progressbar')).to_have_attribute('aria-valuenow','20')
                    card=page.locator('.continueCard')
                    closer=card.get_by_role('button',name='Remover Aurora de Continue assistindo')
                    expect(closer).to_be_visible()
                    # Read the final attached card in one frame: the Cinema
                    # startup can replace a card between Playwright RPCs.
                    bounds=page.wait_for_function("""()=>{
                     const card=document.querySelector('.continueCard');
                     if(!card)return null;
                     const title=card.querySelector('.continueName').getBoundingClientRect(),
                           remove=card.querySelector('.resumeRemove').getBoundingClientRect();
                     return title.height&&remove.height?{titleTop:title.top,
                       removeBottom:remove.bottom,removeWidth:remove.width}:null;
                    }""").json_value()
                    self.assertLessEqual(bounds['removeBottom'],bounds['titleTop'])
                    if client=='android':self.assertGreaterEqual(bounds['removeWidth'],44)
                else:
                    selected='https://image.tmdb.org/t/p/w185/fallback-fixture.jpg' if status=='tmdb' else provider
                    expect(poster).to_have_attribute('src',selected)
                    self.assertGreater(poster.evaluate('img=>img.decode().then(()=>img.naturalWidth)'),0)
                width=page.wait_for_function("""()=>{
                 const art=document.querySelector('.continueTile .continueArt');
                 return art&&art.getBoundingClientRect().width||null;
                }""").json_value()
                self.assertGreater(width,180)
                self.assertEqual(requests[:2],['resolve','provider'])
                if status=='provider':self.assertNotIn('tmdb',requests)
                else:
                    self.assertEqual(requests.count('tmdb'),1)
                    self.assertLess(requests.index('provider'),requests.index('tmdb'))
                for route in held:route.abort()
                page.close()

    def test_warm_catalog_supplies_first_cover_by_id_or_title_before_revalidation(self):
        from urllib.parse import quote
        for width,ident in ((1280,1),(1920,4242)):
            with self.subTest(width=width,ident=ident):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':720 if width==1280 else 1080})
                self.prior_record(page,'',ident)
                snapshot=dict(schema=2,owner=self.device['code'],catalogKinds=1,at=int(time.time()*1000),series=[],movie=[
                    dict(kind='movie',id='1',name='[Lançamento] Aurora [DUB] FHD',category='1',
                         logo='https://image.tmdb.org/t/p/w500/warm-fixture.jpg')])
                key='wv_home_snapshot_v1:'+quote(self.device['code'],safe='')+':'+quote(self.revision,safe='')
                page.add_init_script('localStorage.setItem('+json.dumps(key)+','+json.dumps(json.dumps(snapshot))+');')
                held=[];lookups=[]
                page.route('**/api/device/catalog/home',lambda route: held.append(route))
                page.on('request',lambda req:lookups.append(req.url) if '/xtream/resolve' in req.url else None)
                page.goto(self.origin+'/tv?from=msx')
                poster=page.locator('.continueTile img')
                expect(poster).to_have_attribute('loading','eager')
                expect(poster).to_have_attribute('src','https://image.tmdb.org/t/p/w185/warm-fixture.jpg')
                poster.evaluate('img=>img.decode()')
                self.assertTrue(held)
                self.assertEqual(lookups,[])
                page.close()

    def test_save_actions_persist_art_and_restore_from_catalog_if_record_is_old(self):
        page=self.page
        self.prior_record(page,'https://user:secret@image.tmdb.org/t/p/w500/private.jpg?token=credential')
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        continued=page.locator('.continueTile img')
        expect(continued).to_have_attribute('loading','eager')
        self.assertNotIn('secret',continued.get_attribute('src'))
        self.assertNotIn('credential',continued.get_attribute('src'))
        continued.evaluate('img=>img.decode()')
        expect(page.locator('.homeRankings .rankRail').first.locator('img').first).to_have_attribute('loading','eager')
        rising=page.locator('.homeSection:not(:has(.rankRail))').first
        rising.locator('.tile').first.focus()
        expect(rising.locator('img').first).to_have_attribute('loading','eager')
        page.locator('#topNav [data-nav=home]').focus()
        hero=page.locator('.homeHero')
        hero.get_by_role('button',name='Detalhes').click()
        page.locator('#detailFav').click()
        page.locator('#detailLater').click()
        keys=[f'{k}:{self.device["code"]}:principal' for k in ('wv_favs','wv_later_v1')]
        saved=page.evaluate("""keys=>keys.map(k=>Object.values(JSON.parse(localStorage.getItem(k)||'{}'))[0])""",keys)
        for entry in saved:
            self.assertRegex(entry['poster'],r'^https://image\.tmdb\.org/t/p/')
            self.assertNotIn('token',entry)
            self.assertNotIn('secret',json.dumps(entry))
        page.keyboard.press('Escape')
        page.locator('#wvLaterShortcut').focus()
        page.keyboard.press('Enter')
        visible=page.locator('.laterCard .poster img').first
        expect(visible).to_be_visible()
        visible.evaluate('img=>img.decode()')
        expect(page.locator('.laterCard .wvCoverPlaceholder').first).to_be_hidden()

    def test_initial_posters_drain_bounded_queue_without_a_key(self):
        # Hold requests to assert the first wave fits the global budget, then
        # release them and require eight eager decoded posters per rail.
        for width,height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                catalog={k:[dict(kind=k,id=str(n),name=f'{k} {n}',category='1',
                    logo=f'https://image.tmdb.org/t/p/original/fast-{k}-{n}.jpg')
                    for n in range(1,13)] for k in ('movie','series')}
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                def catalog_route(route):
                    kind=route.request.post_data_json['kind']
                    route.fulfill(json={'version':self.revision,'items':catalog[kind]})
                page.route('**/api/device/catalog/home',catalog_route)
                pending=[]; ready=False
                svg='<svg xmlns="http://www.w3.org/2000/svg" width="185" height="278"><rect width="185" height="278" fill="#5868a7"/></svg>'
                def finish(route):
                    route.fulfill(content_type='image/svg+xml',body=svg)
                def delay(route):
                    if ready:finish(route)
                    else:pending.append(route)
                page.route('https://image.tmdb.org/**/fast-*.jpg',delay)
                page.goto(self.origin+'/tv?from=msx',wait_until='domcontentloaded')
                rails=page.locator('.homeRankings .rankRail')
                expect(rails).to_have_count(2)
                expect(rails.first.locator('img[src][loading=eager]').first).to_be_attached()
                page.wait_for_function("performance.getEntriesByType('resource').some(r=>r.name.includes('/tv?')) || !!document.querySelector('.rankRail img[src]')")
                self.assertLessEqual(len(pending),5)
                self.assertGreaterEqual(len(pending),1)
                ready=True
                for route in pending:finish(route)
                for rail in rails.all():
                    images=rail.locator('img[src][loading=eager]')
                    expect(images.nth(7)).to_be_attached()
                    urls=images.evaluate_all('imgs=>imgs.slice(0,8).map(i=>i.getAttribute("src"))')
                    self.assertEqual(len(urls),8)
                    self.assertTrue(all('/t/p/w185/' in src for src in urls),urls)
                for rail in rails.all():
                    rail.evaluate('rail=>Promise.all([...rail.querySelectorAll("img[src][loading=eager]")].slice(0,8).map(i=>i.decode()))')
                page.close()
