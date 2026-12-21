"""Provider Hero grants and strict TMDB fallback through both Cinema entries."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect
from PIL import Image
from artwork_thumbs import ArtworkThumbs, ArtworkFailure

import server
from movie_details import Metadata
import test_tv_home_profile_cache as fixture


class MetadataHeroTests(unittest.TestCase):
    def test_tmdb_uses_only_an_exact_unique_year_match(self):
        exact=dict(id=1,title='Interestelar',original_title='Interstellar',release_date='2014-11-06',
                   backdrop_path='/vista.jpg',poster_path='/retrato.jpg')
        wrong=dict(exact,id=2,release_date='2013-11-06',backdrop_path='/wrong.jpg')
        meta=Metadata()
        with patch.object(meta,'_request',return_value={'results':[wrong,exact]}) as query:
            wanted={'backdrop':'https://image.tmdb.org/t/p/w780/vista.jpg',
                    'poster':'https://image.tmdb.org/t/p/w185/retrato.jpg'}
            self.assertEqual(meta.hero_art('Interestelar 4K [HDR]','2014'),wanted)
            self.assertEqual(meta.hero_art('Interestelar 4K [HDR]','2014'),wanted)
            self.assertEqual(query.call_count,1)
        ambiguous=Metadata()
        with patch.object(ambiguous,'_request',return_value={'results':[exact,dict(exact,id=2)]}):
            self.assertIsNone(ambiguous.hero_art('Interestelar','2014'))


class HomeHeroArtworkBrowserTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page

    def test_provider_backdrop_and_empty_cover_fallback_on_real_entries(self):
        # The provider's public artwork authority is deliberately an external
        # host with a nondefault port. Never issue a network request to it.
        raw='http://images.example.invalid:8080/hero.webp?policy=provider-secret'
        tmdb='https://image.tmdb.org/t/p/w780/verified-hero.jpg'
        seen=[]
        @contextlib.contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            seen.append(action)
            with fixture.public_art_provider(url) as original:
                data=json.load(original)
            if action=='get_vod_streams':
                # One item with provider art and an item with no usable art.
                for item in data:
                    if item['stream_id']==1:
                        item['backdrop_path']=[raw]
                        item['plot']='Uma viagem sob o céu do norte.'
                    elif item['stream_id']==4:
                        item['stream_icon']='https://image.tmdb.org/t/p/w500/broken.jpg'
            if action=='get_vod_info':
                data['info'].pop('backdrop_path',None)
            yield io.BytesIO(json.dumps(data).encode())

        direct=server.CATALOG_V3.direct
        direct.opener=provider
        # Use the authentic API and the real adapter but bypass its already-built
        # fixture snapshot so the deliberately modified provider can be observed.
        direct.snapshot_lookup=None
        direct.invalidate(self.device['code'])
        raw_image=io.BytesIO()
        Image.new('RGB',(1080,608),'#5139a2').save(raw_image,format='WEBP')
        def fetch(target):
            if target.geturl()==raw:return raw_image.getvalue(),'image/webp'
            raise ArtworkFailure(404)
        grants=patch.object(server,'ARTWORK_THUMBS',ArtworkThumbs(fetch=fetch))
        grants.start();self.addCleanup(grants.stop)
        base={'token':self.device['token'],'version':self.revision,
              'kind':'movie','home_fast':True,'artwork_thumbs':True}
        response=self.page.request.post(self.origin+'/api/device/catalog/home',data=base)
        result=response.json()
        if not result.get('items'):
            response=self.page.request.post(self.origin+'/api/device/catalog/home',data=dict(base,home_fast=False))
            result=response.json()
        chosen=next(i for i in result['items'] if i['id']=='1')
        self.assertIn('backdrop_thumb',list(chosen),repr(seen))
        thumb=chosen['backdrop_thumb']
        self.assertRegex(thumb,r'^/api/device/artwork-thumb/[A-Za-z0-9_-]{32}$')
        self.assertNotIn('provider-secret',json.dumps(result))
        old=self.page.request.post(self.origin+'/api/device/catalog/home',data=dict(base,artwork_thumbs=False))
        self.assertNotIn('provider-secret',old.text())
        with patch.object(server.MOVIE_METADATA,'hero_art',return_value={'backdrop':tmdb}) as lookup:
            fallback=self.page.request.post(self.origin+'/api/device/movie/details',data={
                'token':self.device['token'],'version':self.revision,'category':'1','id':'4',
                'parental_filter':True,'artwork_only':True,'hero_artwork':True})
            self.assertEqual(fallback.json(),{'backdrop':tmdb})
            lookup.assert_called_once()
        rejected=self.page.request.post(self.origin+'/api/device/movie/details',data={
            'token':self.device['token'],'version':self.revision,'category':'1','id':'4',
            'hero_artwork':True})
        self.assertEqual(rejected.status,400)

        with patch.object(server.MOVIE_METADATA,'hero_art',
                          side_effect=lambda title,year,**args:{'backdrop':tmdb} if 'Viajante' in title else {}):
            for path,width,height,mobile in (('/msx/cinema?from=msx',960,540,False),('/tv',390,844,True)):
                with self.subTest(path=path):
                    page=self.open_page(has_touch=mobile,user_agent=(
                        'Mozilla/5.0 (Linux; Android 11; Mobile) Chrome/120.0 Safari/537.36'
                        if mobile else 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/59 Safari/537.36 MSX'))
                    if not mobile:
                        page.context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate',{'rate':6})
                    page.set_viewport_size({'width':width,'height':height})
                    value=json.dumps(self.device['token'])
                    page.add_init_script(f'localStorage.setItem("wv_native_token",{value});localStorage.setItem("wv_device_token",{value});')
                    if mobile:page.add_init_script('window.WhoVisionNative={getPlatform:function(){return "android_mobile"}};')
                    page.route(tmdb,lambda route:route.fulfill(content_type='image/webp',body=raw_image.getvalue()))
                    page.goto(self.origin+path)
                    hero=page.locator('.homeHero')
                    expect(hero.locator('h1')).to_have_text('Aurora',timeout=10000)
                    img=hero.locator('.wvHeroBackdrop.wvHeroOn').last
                    expect(img).to_have_attribute('src',thumb)
                    self.assertGreater(img.evaluate('image=>image.naturalWidth'),400)
                    # Trigger the existing selection callback; remote/touch
                    # focus geometry is covered by the Hero controls tests.
                    page.wait_for_function("Array.from(document.querySelector('.homeHero')._wvSlides||[]).some(row=>String(row.id)==='4')",timeout=6000)
                    hero.evaluate('''element=>{
                        const index=element._wvSlides.findIndex(row=>String(row.id)==='4');
                        if(index<0)throw new Error('No authorized fallback title');
                        element.querySelector('.dots').children[index].click();
                    }''')
                    expect(hero.locator('h1')).to_have_text('O Viajante')
                    expect(img).to_have_attribute('src',tmdb,timeout=9000)
                    self.assertGreater(img.evaluate('image=>image.naturalWidth'),400)
                    page.close()

    def test_m3u_grants_provider_backdrop_without_persisting_source_url(self):
        owner=self.device['code']
        store=server.CATALOG_V3.store
        with store.connect() as db:db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        manifest='''#EXTM3U
#EXTINF:-1 group-title="Lançamentos" tvg-logo="https://image.tmdb.org/t/p/w185/capa.jpg" backdrop="http://images.example.invalid:8080/capa.webp?key=transient-signed",Um filme
https://origin.example.invalid/movie/21.mp4
'''
        version=store.import_stream(owner,io.BytesIO(manifest.encode()))['version']
        data=self.page.request.post(self.origin+'/api/device/catalog/home',data={
            'token':self.device['token'],'version':version,'kind':'movie','artwork_thumbs':True}).json()
        self.assertEqual(len(data['items']),1)
        self.assertRegex(data['items'][0]['backdrop_thumb'],r'^/api/device/artwork-thumb/[A-Za-z0-9_-]{32}$')
        self.assertNotIn('transient-signed',json.dumps(data))
        from home_snapshot import snapshot
        record=dict(name='Um filme',kind='movie',seq=1,_relay_backdrop='http://images.example.invalid:8080/capa.webp?key=transient-signed')
        self.assertIn('_relay_backdrop',snapshot([record],'movie')[0])
        self.assertNotIn('_relay_backdrop',snapshot([record],'movie',disk=True)[0])
