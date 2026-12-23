"""Shared HTML touch Live catalogue: real indexed source and deterministic EPG."""
import contextlib
import io
import json
import re
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import expect
import server
import test_tv_mobile_portrait as fixture


class MobileLivePremiumSheetTests(unittest.TestCase):
    setUp=fixture.MobilePortraitTests.setUp
    open_page=fixture.MobilePortraitTests.open_page
    phone=fixture.MobilePortraitTests.phone

    def test_touch_sheet_progress_favorites_and_playing_channel(self):
        @contextlib.contextmanager
        def provider(url):
            q=parse_qs(urlsplit(url).query)
            action=q.get('action',[''])[0]
            if action=='get_live_categories':
                result=[{'category_id':str(n),'category_name':f'Grupo {n:02d}'} for n in range(1,43)]
            elif action=='get_live_streams':
                rows=[{'stream_id':n,'category_id':'1','name':f'Canal Alpha {n:04d} HD'} for n in range(100,1472)]
                rows += [{'stream_id':n+2000,'category_id':str(n),'name':f'Canal Beta {n:02d} HD'} for n in range(2,43)]
                cat=q.get('category_id',[None])[0]
                result=[r for r in rows if not cat or r['category_id']==cat]
            else:
                with fixture.fixture.public_art_provider(url) as response:yield response
                return
            yield io.BytesIO(json.dumps(result).encode())
        server.CATALOG_V3.direct.opener=provider
        for size in ((320,568),(390,844),(412,915),(844,390)):
            with self.subTest(size=size):
                page=self.phone(size)
                now=int(time.time())
                programs=[dict(title='Programa real do teste',start=now-300,end=now+300,description='Guia local'),
                          dict(title='Próximo programa do teste',start=now+300,end=now+900,description='Guia local')]
                def epg(route):
                    route.fulfill(json={'programs':programs,'status':'available'} if route.request.post_data_json.get('day') else programs)
                page.route('**/api/device/xtream/epg',epg)
                # No provider media needed for layout/state tests.
                page.route('**/api/device/xtream/play',lambda r:r.fulfill(json={'url':self.origin+'/fixture.webm'}))
                page.route('**/fixture.webm',lambda r:None)
                page.goto(self.origin+'/tv')
                page.locator('[data-nav=live]:visible').first.tap()
                shell=page.locator('.wvLiveTouchPremium')
                expect(shell).to_be_visible()
                preview=shell.locator('.wvPreviewStage')
                rows=shell.locator('.liveChannels .liveScroll')
                first=rows.locator('.channelButton').first
                expect(first).to_be_visible()
                expect(shell.locator('.wvGradeNowTitle')).to_have_text('Programa real do teste')
                expect(shell.locator('.wvGradeNext')).to_contain_text('Próximo programa do teste')
                pct=int(shell.locator('.wvGradeProgress').get_attribute('aria-valuenow'))
                self.assertTrue(46<=pct<=65,pct)
                expect(first.locator('.wvLiveRowPercent')).to_have_text(re.compile(r'\d+%'))
                box=preview.bounding_box()
                self.assertAlmostEqual(box['width']/box['height'],16/9,delta=.06)
                identity=shell.locator('.wvPreviewIdentity h2').inner_text()
                title=shell.locator('.wvLiveCurrentFavorite')
                title.tap();expect(title).to_have_attribute('aria-pressed','true')
                expect(first.locator('.wvChannelStar')).to_have_attribute('aria-pressed','true')
                first.locator('.wvChannelStar').tap();expect(title).to_have_attribute('aria-pressed','false')
                trigger=shell.locator('.wvLivePhoneFilters button').first
                trigger.tap();sheet=page.get_by_role('dialog',name='Categorias de canais')
                expect(sheet).to_be_visible()
                expect(sheet.locator('.wvLiveCategoryRows button')).to_have_count(45)
                self.assertEqual(sheet.locator('.wvLiveSheetName').all_text_contents()[:3],['Recentes','Favoritos','Todos'])
                # All already-read indexed channels also provide accurate category counts.
                expect(sheet.locator('[data-category=all] small')).to_have_text('1.413')
                group=sheet.locator('[data-category="cat:1"]');expect(group.locator('small')).to_have_text('1.372');group.tap()
                expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('1.372')
                trigger.tap()
                expect(sheet.locator('[data-category="cat:1"] small')).to_have_text('1.372')
                expect(sheet.locator('[aria-pressed=true]')).to_have_count(1)
                expect(sheet.get_by_text('Mais categorias',exact=False)).to_have_count(0)
                if size==(390,844):
                    page.wait_for_timeout(300)
                    page.screenshot(path='/tmp/wv-premium4-live-sheet.png')
                page.touchscreen.tap(size[0]/2,1);expect(sheet).to_have_count(0)
                trigger.tap();page.keyboard.press('Escape');expect(sheet).to_have_count(0)
                trigger.tap();last=sheet.locator('[data-category="cat:42"]');last.scroll_into_view_if_needed();last.tap()
                expect(sheet).to_have_count(0);expect(trigger).to_contain_text('Grupo 42')
                expect(rows.locator('.channelButton').first).to_have_accessible_name(re.compile('Canal Beta 42'))
                self.assertEqual(shell.locator('.wvPreviewIdentity h2').inner_text(),identity)
                expect(page.locator('#video')).to_have_count(1)
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth-innerWidth'),1)
                if size==(390,844):page.screenshot(path='/tmp/wv-premium4-live-preview.png')
                page.close()
