"""Authenticated M3U browse keeps source categories, series cards and episode identity."""
import contextlib
import io
import json
import time
import unittest
from unittest.mock import patch

import server
import test_catalog_api as fixture
from artwork_thumbs import PREFIX, ArtworkThumbs


def playlist():
    # Deliberately not alphabetic; adult group appears in the middle of the
    # input, but the client must place locked categories at the end.
    entries=[
        ('Z | Séries','Série Azul S02E03 - Terceiro','series/1.mp4','https://art.example.org/stills/azul-3.jpg','https://art.example.org/posters/azul.jpg'),
        ('Adultos XXX','Restrita S01E01','series/2.mp4','https://art.example.org/stills/xxx.jpg',''),
        ('Z | Séries','Série Azul S01E02 - Segundo','series/3.mp4','https://art.example.org/stills/azul-2.jpg','https://art.example.org/posters/azul.jpg'),
        ('Z | Séries','Série Azul S01E01 - Piloto','series/4.mp4','https://art.example.org/stills/azul-1.jpg','https://art.example.org/posters/azul.jpg'),
        ('A | Séries','Série Rubi S01E01','series/5.mp4','https://art.example.org/stills/rubi-1.jpg',''),
        ('Z | Séries','Série Verde S01E01','series/6.mp4','https://art.example.org/posters/verde.jpg',''),
        ('Z | Séries','Série Verde S01E02','series/7.mp4','https://art.example.org/posters/verde.jpg',''),
        ('Z | Filmes','Filme Primeiro','movie/8.mp4','',''),
        ('A | Filmes','Filme Segundo','movie/9.mp4','',''),
        ('Z | Canais','Canal Primeiro','live/10.ts','',''),
        ('A | Canais','Canal Segundo','live/11.ts','',''),
        ('A | Séries','Série Azul S01E02 - Segundo [4K]','series/12.mkv','https://art.example.org/stills/azul-2-4k.jpg','https://art.example.org/posters/azul.jpg'),
    ]
    lines=['#EXTM3U']
    for group,name,segment,logo,series_cover in entries:
        art=f' tvg-logo="{logo}"' if logo else ''
        if series_cover:art+=f' series-cover="{series_cover}"'
        lines.extend((f'#EXTINF:-1 group-title="{group}"{art},{name}', 'https://example.invalid/'+segment))
    return ('\n'.join(lines)+'\n').encode()


class OrganizedCatalogIntegration(unittest.TestCase):
    def setUp(self):
        self.harness=fixture.ApiTests();self.harness.setUp();self.addCleanup(self.harness.tearDown)
        status,self.device,_=self.harness.post('/api/device/register',{})
        self.assertEqual(status,200)
        with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,self.device['code']))
        # Use the real import job and original M3U parser; never fetch a provider.
        @contextlib.contextmanager
        def opener(_url):yield io.BytesIO(playlist())
        self.catalog=server.CATALOG_V3;self.catalog.opener=opener
        job=self.catalog.enqueue(self.device['code'],'https://example.invalid/grouped.m3u')
        self.assertTrue(self.catalog.process_one())
        result=self.catalog.status(self.device['code'],job['id'],progress_detail=True)
        self.assertTrue(result['ready'])
        self.revision=self.catalog.store.summary(self.device['code'])['version']

    def api(self,path,**args):
        status,body,_=self.harness.post('/api/device/catalog/'+path,dict(
            token=self.device['token'],version=self.revision,**args))
        self.assertEqual(status,200,body)
        self.assertNotIn('example.invalid',json.dumps(body))
        return body

    def test_category_order_and_grouped_series_browse(self):
        summary=self.api('summary',parental_filter=True,category_keys=True)
        for kind,order in [('live',['Z | Canais','A | Canais']),('movie',['Z | Filmes','A | Filmes']),
                           ('series',['Z | Séries','A | Séries','Adultos XXX'])]:
            self.assertEqual([row['category'] for row in summary['groups'] if row['kind']==kind],order)
        browse=self.api('vod-browse',kind='series',parental_filter=True,category_keys=True,artwork_thumbs=True)
        self.assertEqual([g['name'] for g in browse['categories']],['Z | Séries','A | Séries','Adultos XXX'])
        self.assertEqual(browse['total'],3)
        self.assertEqual({item['name'] for item in browse['items']},{'Série Azul','Série Verde','Série Rubi'})
        self.assertEqual(len(browse['items']),3)
        # A duplicate membership in another category stays available there,
        # but cannot duplicate the series in Todos or the episode list.
        other=self.api('vod-browse',kind='series',category='A | Séries',parental_filter=True,artwork_thumbs=True)
        self.assertEqual({row['name'] for row in other['items']},{'Série Azul','Série Rubi'})
        # Verify pagination counts logical series, never episode rows.
        first=self.api('vod-browse',kind='series',category='Z | Séries',parental_filter=True,limit=1,artwork_thumbs=True)
        second=self.api('vod-browse',kind='series',category='Z | Séries',parental_filter=True,limit=1,offset=1,artwork_thumbs=True)
        self.assertEqual(first['total'],2)
        self.assertEqual(second['total'],2)
        self.assertNotEqual(first['items'][0]['name'],second['items'][0]['name'])
        self.assertIsNone(second['next'])

    def test_android_mobile_series_grid_and_episode_navigation(self):
        import os
        from PIL import Image
        from playwright.sync_api import expect, sync_playwright
        from tv_browser_test_setup import select_startup_profile
        picture=io.BytesIO()
        Image.new('RGB',(140,210),(48,32,78)).save(picture,format='JPEG')
        origin='http://127.0.0.1:'+str(self.harness.http.server_port)
        with patch.dict('os.environ',{'WV_DIRECT_ARTWORK_ORIGINS':'','WV_ARTWORK_PROXY_FALLBACK':'true'}), \
             patch.object(server,'ARTWORK_THUMBS',ArtworkThumbs(fetch=lambda _: (picture.getvalue(),'image/jpeg'))), \
             patch.object(server.MOVIE_METADATA,'series',return_value=None), \
             patch.object(server.MOVIE_METADATA,'poster',return_value=None), \
             sync_playwright() as play, play.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None) as browser:
            ctx=browser.new_context(viewport={'width':360,'height':800},
                user_agent='Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36',has_touch=True)
            page=ctx.new_page()
            page.set_default_timeout(8000)
            select_startup_profile(page)
            token=json.dumps(self.device['token'])
            page.add_init_script(f"localStorage.setItem('wv_native_token',{token});localStorage.setItem('wv_device_token',{token});")
            page.route('**/api/device/artwork-thumb/**',lambda route:route.fulfill(body=picture.getvalue(),content_type='image/jpeg'))
            page.goto(origin+'/tv',wait_until='domcontentloaded')
            expect(page.locator('#catalog')).to_be_visible(timeout=7500)
            expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=7500)
            page.locator('#mobileNav [data-nav=series]').tap()
            cards=page.locator('#content .grid .tile')
            expect(cards).to_have_count(3,timeout=8000)
            self.assertEqual(set(cards.evaluate_all("rows=>rows.map(r=>r.getAttribute('aria-label'))")),
                             {'Série Azul','Série Verde','Série Rubi'})
            for title in ('Série Azul','Série Verde'):
                art=cards.filter(has_text=title).locator('img')
                expect(art).to_be_visible()
                expect(art).to_have_js_property('naturalWidth',140)
            cards.filter(has_text='Série Azul').first.tap()
            expect(page.locator('#detail')).to_be_visible()
            show_seasons=page.locator('#detail').get_by_role('button',name='Ver temporadas',exact=True)
            show_seasons.tap()
            section=page.locator('#detail .wvM3uSeriesSection,#detail .wvParityEpisodeSection')
            expect(section.get_by_role('button',name='Temporada 1',exact=True)).to_be_visible()
            expect(section.get_by_role('button',name='Temporada 2',exact=True)).to_be_visible()
            section.get_by_role('button',name='Temporada 1',exact=True).tap()
            expect(section.get_by_role('button',name='E01',exact=False)).to_have_count(1)
            expect(section.get_by_role('button',name='E02',exact=False)).to_have_count(1)
            section.get_by_role('button',name='Temporada 2',exact=True).tap()
            expect(section.get_by_role('button',name='E03',exact=False)).to_contain_text('Terceiro')
            ctx.close()

    def test_episode_stills_and_series_posters_keep_separate_identity(self):
        # Approved direct artwork namespace is disabled in this fixture: the
        # API must issue opaque thumbnail grants, not expose the upstream.
        with patch.dict('os.environ',{'WV_DIRECT_ARTWORK_ORIGINS':'','WV_ARTWORK_PROXY_FALLBACK':'true'}):
            data=self.api('vod-browse',kind='series',category='Z | Séries',parental_filter=True,artwork_thumbs=True)
            cards={row['name']:row for row in data['items']}
            self.assertEqual(set(cards),{'Série Azul','Série Verde'})
            for name,expected in [('Série Azul','https://art.example.org/posters/azul.jpg'),('Série Verde','https://art.example.org/posters/verde.jpg')]:
                thumb=cards[name].get('thumb','')
                self.assertTrue(thumb.startswith(PREFIX),cards[name])
                grant=server.ARTWORK_THUMBS.grant(thumb[len(PREFIX):])
                self.assertEqual(grant[0],expected)
            episodes=self.api('episodes',seq=cards['Série Azul']['seq'],artwork_thumbs=True)
            self.assertEqual([(row['season'],row['episode'],row['seq']) for row in episodes['items']],
                             [('1','1',4),('1','2',3),('2','3',1)])
            first_episode=episodes['items'][0]
            self.assertEqual(server.ARTWORK_THUMBS.grant(first_episode['thumb'][len(PREFIX):])[0],
                             'https://art.example.org/stills/azul-1.jpg')
            # Playback keeps the real authorized item IDs, not a fabricated series URL.
            self.assertEqual(self.catalog.store.playback_url(self.device['code'],self.revision,4),
                             'https://example.invalid/series/4.mp4')
            # A saved episode sequence may open series details. It must use
            # the series identity/art rather than its particular episode still.
            with patch.object(server.MOVIE_METADATA,'series',return_value=None) as fallback:
                code,details,_=self.harness.post('/api/device/msx/series/details',{
                    'token':self.device['token'],'version':self.revision,'seq':3})
                self.assertEqual(code,200,details)
                poster=details.get('poster','')
                self.assertTrue(poster.startswith(PREFIX),details)
                self.assertEqual(server.ARTWORK_THUMBS.grant(poster[len(PREFIX):])[0],
                                 'https://art.example.org/posters/azul.jpg')
                self.assertEqual(details.get('poster_source'),'playlist')
                fallback.assert_not_called()
