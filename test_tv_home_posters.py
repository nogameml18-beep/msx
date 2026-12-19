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
                expect(poster).to_have_attribute('src','https://image.tmdb.org/t/p/w342/saved-fixture.jpg')
                poster.evaluate('img=>img.decode()')
                expect(page.locator('.continueTile .wvCoverPlaceholder')).to_be_hidden()
                self.assertTrue(held)
                page.close()

    def test_warm_catalog_supplies_first_cover_by_id_or_title_before_revalidation(self):
        from urllib.parse import quote
        for width,ident in ((1280,1),(1920,4242)):
            with self.subTest(width=width,ident=ident):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':720 if width==1280 else 1080})
                self.prior_record(page,'',ident)
                snapshot=dict(schema=1,at=int(time.time()*1000),series=[],movie=[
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
                expect(poster).to_have_attribute('src','https://image.tmdb.org/t/p/w342/warm-fixture.jpg')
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
        expect(page.locator('.homeSection:not(:has(.rankRail)) img').first).to_have_attribute('loading','eager')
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
