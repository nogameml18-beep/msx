"""Stage 2: authorized Hero artwork and controls in the actual TV/phone UI."""
import contextlib
import io
import json
import re
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from playwright.sync_api import expect

import server
from artwork_thumbs import ArtworkFailure, ArtworkThumbs
import test_tv_home_profile_cache as fixture


class Stage2HomeHeroTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def test_provider_first_and_tmdb_after_real_failure_with_horizontal_info(self):
        good='http://images.example.invalid:8080/available.webp?policy=private-fixture'
        bad='http://images.example.invalid:8080/missing.webp'
        fallback='https://image.tmdb.org/t/p/w780/verified-hero.jpg'
        failed_poster='https://image.tmdb.org/t/p/w185/broken.jpg'
        payload=io.BytesIO()
        Image.new('RGB',(1080,608),'#5139a2').save(payload,format='WEBP')
        jpeg=io.BytesIO()
        Image.new('RGB',(1080,608),'#1d1642').save(jpeg,format='JPEG')
        upstream=[]
        def fetch(target):
            url=target.geturl()
            upstream.append(url)
            if url==good:return payload.getvalue(),'image/webp'
            raise ArtworkFailure(404)

        @contextlib.contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            with fixture.public_art_provider(url) as original:
                data=json.load(original)
            if action=='get_vod_streams':
                for item in data:
                    if item['stream_id']==1:
                        item['backdrop_path']=[good]
                        item['plot']='Uma sinopse longa com duas linhas e espaço até os controles. '*6
                    if item['stream_id']==4:
                        item['backdrop_path']=[bad]
                        item['stream_icon']=failed_poster
            if action=='get_vod_info':
                data['info'].pop('backdrop_path',None)
            yield io.BytesIO(json.dumps(data).encode())

        direct=server.CATALOG_V3.direct
        direct.opener=provider
        direct.snapshot_lookup=None
        direct.invalidate(self.device['code'])
        with patch.object(server,'ARTWORK_THUMBS',ArtworkThumbs(fetch=fetch)), patch.object(
                server.MOVIE_METADATA,'hero_art',
                side_effect=lambda title,year,**args:{'backdrop':fallback} if 'Viajante' in title else {}) as lookup:
            for path,width,height,mobile in (('/msx/cinema?from=msx',960,540,False),('/tv',360,800,True),('/tv',390,844,True)):
                with self.subTest(path=path,width=width):
                    page=self.open_page(has_touch=mobile,user_agent=(
                        'Mozilla/5.0 (Linux; Android 11; Mobile) Chrome/120.0 Safari/537.36'
                        if mobile else 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/59 Safari/537.36 MSX'))
                    if not mobile:
                        page.context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate',{'rate':6})
                    page.set_viewport_size({'width':width,'height':height})
                    value=json.dumps(self.device['token'])
                    page.add_init_script(f'localStorage.setItem("wv_native_token",{value});localStorage.setItem("wv_device_token",{value});')
                    if mobile:page.add_init_script('window.WhoVisionNative={getPlatform:function(){return "android_mobile"}};')
                    page.route(failed_poster,lambda route:route.fulfill(status=404))
                    page.route(fallback,lambda route:route.fulfill(content_type='image/jpeg',body=jpeg.getvalue()))
                    page.goto(self.origin+path)
                    hero=page.locator('.homeHero')
                    expect(hero.locator('h1')).to_have_text('Aurora',timeout=12000)
                    img=hero.locator('.wvHeroBackdrop.wvHeroOn').last
                    self.assertRegex(img.evaluate("i=>i._wvOriginalArtworkSrc||i.getAttribute('src')"),r'^/api/device/artwork-thumb/')
                    self.assertGreater(img.evaluate('image=>image.naturalWidth'),400)
                    self.assertEqual(img.evaluate('image=>getComputedStyle(image).objectFit'),'cover')
                    self.assertEqual(img.evaluate('image=>getComputedStyle(image).objectPosition'),'50% 20%')
                    info=hero.get_by_role('button',name='Detalhes',exact=True)
                    expect(info).to_be_visible()
                    label=info.locator('.wvHeroInfoLabel')
                    expect(label).to_have_text('Info')
                    expect(label).to_be_visible()
                    expect(info.locator('svg')).to_be_visible()
                    geometry=hero.evaluate('''root=>{
                      const get=(s)=>root.querySelector(s),rect=(s)=>get(s).getBoundingClientRect();
                      const info=rect('.heroInfoButton'),main=rect('.heroActions .primary'),fav=rect('.heroFavorite'),
                            dot=rect('.dots .active .wvHeroDot'),dots=rect('.dots'),actions=rect('.heroActions'),
                            label=rect('.wvHeroInfoLabel'),icon=rect('.heroInfoButton svg'),plot=rect('.heroSynopsis');
                      return {info:[info.width,info.height,info.top],main:[main.height,main.top],fav:[fav.height,fav.top],
                              dot:[dot.width,dot.height], dotsGap:dots.top-actions.bottom,
                              textGap:label.left-icon.right,textWidth:label.width,plotGap:plot.height?actions.top-plot.bottom:null,
                              overflow:root.scrollWidth-root.clientWidth};
                    }''')
                    self.assertGreater(geometry['info'][0],geometry['info'][1]*1.3)
                    self.assertAlmostEqual(geometry['info'][1],geometry['main'][0],delta=1)
                    self.assertAlmostEqual(geometry['info'][1],geometry['fav'][0],delta=1)
                    self.assertAlmostEqual(geometry['info'][2],geometry['main'][1],delta=1)
                    self.assertAlmostEqual(geometry['info'][2],geometry['fav'][1],delta=1)
                    self.assertGreater(geometry['dot'][0],geometry['dot'][1])
                    self.assertGreaterEqual(geometry['dotsGap'],3)
                    self.assertGreater(geometry['textGap'],2)
                    self.assertGreater(geometry['textWidth'],16)
                    self.assertLessEqual(geometry['overflow'],1)
                    if geometry['plotGap'] is not None:self.assertGreater(geometry['plotGap'],2)
                    self.assertNotIn('Aurora',[call.args[0] for call in lookup.call_args_list])

                    page.wait_for_function("Array.from(document.querySelector('.homeHero')._wvSlides||[]).some(row=>String(row.id)==='4')",timeout=6000)
                    hero.evaluate('''element=>{
                        const index=element._wvSlides.findIndex(row=>String(row.id)==='4');
                        element.querySelector('.dots').children[index].click();
                    }''')
                    expect(hero.locator('h1')).to_have_text('O Viajante')
                    expect(img).to_have_attribute('src',fallback,timeout=10000)
                    self.assertGreater(img.evaluate('image=>image.naturalWidth'),400)
                    self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
                    page.close()
        self.assertIn(good,upstream)
        self.assertIn(bad,upstream)
