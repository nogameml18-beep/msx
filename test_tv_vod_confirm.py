from tv_browser_test_setup import expect_catalog_focus
"""Explicit VOD category confirmation with a large list and a delayed category."""
from tv_browser_test_setup import browser_artwork_namespace
import unittest

from playwright.sync_api import expect

import test_tv_vod_parental_cache_ui as fixture


@browser_artwork_namespace()
class VodConfirmTests(unittest.TestCase):
    setUp=fixture.CatalogCacheAndGuardTests.setUp
    configure_catalog=fixture.CatalogCacheAndGuardTests.configure_catalog
    configure_live=fixture.CatalogCacheAndGuardTests.configure_live
    page=fixture.CatalogCacheAndGuardTests.page
    start_http=fixture.CatalogCacheAndGuardTests.start_http
    exchange=fixture.CatalogCacheAndGuardTests.exchange
    post=fixture.CatalogCacheAndGuardTests.post
    launch=fixture.CatalogCacheAndGuardTests.launch
    remote=staticmethod(fixture.CatalogCacheAndGuardTests.remote)
    cat=staticmethod(fixture.CatalogCacheAndGuardTests.cat)

    def test_default_all_explicit_category_and_empty_shortcut(self):
        import io
        import json
        from contextlib import contextmanager
        from urllib.parse import parse_qs, urlsplit
        from playwright.sync_api import sync_playwright

        self.configure_catalog()
        opener=self.jobs.direct.opener
        labels=['4K UHD','Lançamentos','Ação','Animação & Infantil','Adultos XXX']

        @contextmanager
        def provider(url):
            params=parse_qs(urlsplit(url).query)
            action=params.get('action',[''])[0]
            if action not in ('get_vod_categories','get_series_categories','get_vod_streams','get_series'):
                with opener(url) as response:
                    yield response
                return
            if action.endswith('categories'):
                data=[dict(category_id=str(i+11),category_name=label) for i,label in enumerate(labels)]
            else:
                field='series_id' if action=='get_series' else 'stream_id'
                data=[{field:str(i+1),'category_id':str(i%5+11),
                       'name':f'{labels[i%5]} {i+1:05}', 'stream_icon':'https://art.example.org/fixtures/poster.svg',
                       'cover':'https://art.example.org/fixtures/poster.svg','year':'2025'}
                      for i in range(28000)]
                if 'category_id' in params:
                    data=[item for item in data if item['category_id']==params['category_id'][0]]
                for item in data[::7]:
                    item["category_ids"]=[int(item.pop("category_id"))]
            yield io.BytesIO(json.dumps(data).encode())

        self.jobs.direct.opener=provider
        with sync_playwright() as pw,self.launch(pw) as browser:
            for w,h in ((960,540),(1280,720),(1920,1080)):
                for kind in ('movie','series'):
                    with self.subTest(size=(w,h),kind=kind):
                        page=self.page(browser,w,h)
                        try:
                            self.check(page,kind)
                        finally:
                            page.close()

    def check(self,page,kind):
        root=page.locator('.wvVodCatalog[data-kind="'+kind+'"]')
        calls=[];held=[]
        def record(route):
            params=route.request.post_data_json
            calls.append(params.get('category'))
            if params.get('category')=='14':
                held.append(route)
            else:
                route.continue_()
        page.route('**/api/device/catalog/vod-browse',record)
        self.remote(page,page.locator('#topNav [data-nav="'+kind+'"]'))
        all_=self.cat(root,'all')
        expect_catalog_focus(all_)
        expect(all_).to_have_attribute('aria-current','true')
        expect(self.cat(root,'continue')).to_contain_text('0')
        expect(self.cat(root,'favorite')).to_contain_text('0')
        expect(all_).to_contain_text('22.400')
        card=root.locator('[data-vod-index="0"]')
        expect(card).to_be_visible()
        old=card.element_handle()
        initial=len(calls)
        anime=self.cat(root,14)
        # Four distinct remote taps: each focus commit must be observable
        # before delivering the next, not replayed in a single slow frame.
        for group in (11,12,13,14):
            page.keyboard.press('ArrowDown')
            expect_catalog_focus(self.cat(root,group))
        expect_catalog_focus(anime)
        page.wait_for_timeout(300)
        expect(all_).to_have_attribute('aria-current','true')
        self.assertEqual(len(calls),initial)
        self.assertTrue(card.evaluate('(c,old)=>c===old',old))
        page.keyboard.press('ArrowRight')
        expect_catalog_focus(card)
        page.keyboard.press('ArrowLeft')
        expect_catalog_focus(all_)
        anime.focus()
        with page.expect_request('**/api/device/catalog/vod-browse'):
            page.keyboard.press('Enter')
        expect(anime).to_have_attribute('aria-current','true')
        self.assertTrue(card.evaluate('(c,old)=>c===old',old))
        expect(root.locator('.wvVodStatus')).to_be_visible()
        expect(root.locator('.wvVodStatus')).to_contain_text('Animação & Infantil')
        held.pop().continue_()
        expect_catalog_focus(card)
        expect(card).to_contain_text('Animação & Infantil')
        expect(root.locator('[data-vod-index="11"]')).to_be_visible()
        self.assertLessEqual(root.locator('.wvVodCard').count(),42)
        page.keyboard.press('ArrowLeft')
        expect_catalog_focus(anime)
        before=len(calls)
        all_.focus()
        page.keyboard.press('Enter')
        expect_catalog_focus(card)
        expect(card).not_to_contain_text('Adultos')
        self.assertEqual(len(calls),before,'Voltar a Todos deve aproveitar seu cache')
        empty=self.cat(root,'continue')
        self.remote(page,empty)
        expect_catalog_focus(empty)
        expect(root.locator('.wvVodStatus')).to_contain_text('Nenhum')
