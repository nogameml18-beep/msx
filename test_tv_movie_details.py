"""Movie detail, related catalog and playback through the real TV pages."""
import base64
import json
import os
import re
import subprocess
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture
import test_tv_mobile_portrait as phone_fixture


ART = 'https://image.tmdb.org/t/p/w500/poster.jpg'
RELATED = {'id':'4', 'category':'1', 'kind':'movie', 'name':'O Viajante',
           'direct':True, 'logo':ART, 'year':'2025'}
MAIN = {'title':'Aurora', 'original_title':'Aurora Borealis', 'release_date':'2025-09-05',
        'year':'2025', 'genres':['Aventura','Drama'], 'runtime_minutes':102,
        'certification':'12', 'rating':8.4, 'vote_count':87, 'countries':['United Kingdom','United States'],
        'studios':['Estúdio Norte'], 'tagline':'O céu guarda um segredo.',
        'overview':'Uma viagem sob o céu do norte.',
        'directors':['Lúcia Norte'], 'writers':['João Neves'],
        'cast':[{'id':7,'name':'Ana Luz','character':'Capitã Sol','photo':ART},
                {'id':8,'name':'Davi Serra','character':'O guia','photo':''}],
        'backdrop':ART,'category':'1','category_name':'Lançamentos',
        'related_category':[RELATED], 'related_year':[RELATED]}


class MovieDetailBrowserTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    phone=phone_fixture.MobilePortraitTests.phone

    def film_page(self, mobile=False, *, hold=False):
        page=self.phone((390,844)) if mobile else (
            self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F) Chrome/59.0 Safari/537.36 MSX')
            if os.environ.get('WV_DETAIL_THROTTLE')=='1' else self.page)
        if mobile:
            page.add_init_script("window.WhoVisionNative={getPlatform(){return 'android_mobile'}}")
        else:
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.device["token"])+");")
        self.detail_calls=[]
        self.detail_held=[]
        self.related=dict(RELATED,version=self.revision,thumb='/api/device/artwork-thumb/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
        self.missing=dict(RELATED, id='18', name='Vitória (2025) [DUB]', logo='')
        picture=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX9sAAAAASUVORK5CYII=')
        page.route('**/api/device/artwork-thumb/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',lambda r:r.fulfill(content_type='image/png',body=picture))
        self.main=dict(MAIN,related_category=[self.related,self.missing],related_year=[self.related])
        def enrich(route):
            params=route.request.post_data_json
            self.detail_calls.append(params)
            if params.get('actor'):
                route.fulfill(json={'actor_results':[self.related] if str(params['actor'])=='7' else []})
            elif params.get('id')=='4':
                route.fulfill(json=dict(MAIN,title='O Viajante',cast=[],related_category=[],related_year=[]))
            elif hold:
                self.detail_held.append(route)
                page.evaluate("window.detailFixturePending=true")
            else:
                route.fulfill(json=self.main)
        page.route('**/api/device/movie/details',enrich)
        page.goto(self.origin+('/tv' if mobile else '/tv?from=msx'))
        expect(page.locator('.homeHero h1')).to_have_text('Aurora')
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        return page

    def open_detail(self,page,mobile):
        opener=page.locator('.homeHero .heroInfoButton')
        expect(opener).to_be_visible()
        if mobile:
            opener.tap()
        else:
            opener.focus()
            page.keyboard.press('Enter')
        detail=page.locator('#detail')
        expect(detail).to_be_visible()
        expect(detail.locator('#detailTitle')).to_contain_text('Aurora')
        return detail

    def code(self,page,code):
        page.evaluate("""code=>{const event=new KeyboardEvent('keydown',{key:'Unidentified',bubbles:true,cancelable:true});
            Object.defineProperty(event,'keyCode',{value:code});
            (document.activeElement||document.body).dispatchEvent(event);
        }""",code)

    def active(self,page):
        return page.evaluate("""()=>{const active=document.activeElement;
         const target=document.getElementById(active.getAttribute('aria-activedescendant'))||active;
         return {id:target.id,inside:!!target.closest('#detail'),painted:target.matches('.wvmdFocused,.tv-focused,[data-tv-focus=true]')};
        }""")

    def test_msx_rich_details_remote_actor_search_and_actual_vod(self):
        page=self.film_page()
        if os.environ.get('WV_DETAIL_THROTTLE')=='1':
            session=page.context.new_cdp_session(page)
            session.send('Emulation.setCPUThrottlingRate',{'rate':6})
            page.set_default_timeout(15000)
        bar=page.locator('.stage > .top')
        expect(bar).to_be_visible()
        detail=self.open_detail(page,False)
        expect(bar).to_be_hidden()
        expect(page.locator('#catalog #content')).to_have_css('visibility','hidden')
        expect(detail).to_have_css('background-color','rgb(7, 9, 19)')
        rect=detail.bounding_box()
        self.assertEqual((rect['x'],rect['y']),(0,0))
        actions=detail.locator('.wvmdActions')
        expect(actions).to_have_css('flex-wrap','nowrap')
        expect(detail.locator('.wvmdPortrait img').first).to_have_css('object-position','50% 20%')
        expect(detail.get_by_role('heading',name='Elenco',exact=True)).to_be_visible()
        expect(detail.get_by_role('heading',name=re.compile(r'^Mais em.+Lançamentos',re.I))).to_be_visible()
        expect(detail.get_by_role('heading',name=re.compile(r'^Lançados em.+2025',re.I))).to_be_visible()
        expect(detail.get_by_role('heading',name='Sobre o filme',exact=True)).to_be_visible()
        expect(detail.locator('#detailSynopsis')).to_contain_text(MAIN['overview'])
        expect(detail).to_contain_text('Aurora Borealis')
        expect(detail).to_contain_text('Estúdio Norte')
        expect(detail).to_contain_text('Lúcia Norte')
        expect(detail).to_contain_text('Reino Unido, Estados Unidos')
        expect(detail.locator('.wvmdRelated .wvmdLoaded')).to_have_count(2)
        expect(detail.locator('.wvmdRelated .wvmdPoster').nth(1)).to_have_text('VI')
        self.assertTrue(detail.locator('.wvmdBelow .wvmdSection').evaluate_all(
            '(sections)=>sections.every((s,i)=>!i||sections[i-1].getBoundingClientRect().bottom<=s.getBoundingClientRect().top)'))
        self.assertEqual(self.detail_calls[0]['version'],self.revision)
        focus_owner=detail.locator('#wvMovieDetails')
        expect(focus_owner).to_have_attribute('aria-activedescendant','detailPlay')
        initial=self.active(page)
        self.assertTrue(initial['inside'],initial)
        self.assertTrue(initial['painted'],initial)
        self.assertEqual(initial['id'],'detailPlay')
        self.assertEqual(focus_owner.evaluate('el=>el.scrollTop'),0)
        page.keyboard.press('ArrowUp')
        expect(focus_owner).to_have_attribute('aria-activedescendant','detailClose')
        page.keyboard.press('Enter')
        expect(bar).to_be_visible()
        expect(detail).to_be_hidden()
        self.open_detail(page,False)
        self.assertEqual(focus_owner.evaluate('el=>getComputedStyle(el).backdropFilter'),'none')
        page.keyboard.press('ArrowRight')
        expect(focus_owner).not_to_have_attribute('aria-activedescendant',initial['id'])
        self.assertTrue(self.active(page)['inside'])
        self.assertNotEqual(self.active(page)['id'],initial['id'])
        actor=detail.get_by_role('button',name=re.compile('Ana Luz'))
        expect(actor).to_contain_text('Capitã Sol')
        page.keyboard.press('ArrowDown')
        expect(focus_owner).to_have_attribute('aria-activedescendant',actor.get_attribute('id'))
        page.keyboard.press('Enter')
        cast_search=page.locator('#wvMovieActorSearch')
        expect(cast_search.get_by_role('heading',name='Buscar filmes por elenco')).to_be_visible()
        expect(cast_search.locator('#wvMovieActorName')).to_have_value('Ana Luz')
        result=cast_search.get_by_role('button',name='O Viajante',exact=True)
        expect(result).to_be_visible()
        result.click()
        expect(detail.locator('#detailTitle')).to_have_text('O Viajante')
        self.code(page,10009)  # Samsung Voltar from the related film.
        expect(cast_search).to_be_visible()
        self.code(page,461)  # LG Voltar from the actor results.
        expect(cast_search).to_be_hidden()
        expect(detail).to_be_visible()

        # The borrowed fixture does not provide its temporary path; ffmpeg
        # pipes the real H.264 clip, with moov for progressive decoding.
        payload=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i',
          'testsrc2=size=160x90:rate=15','-t','5','-c:v','libx264','-pix_fmt','yuv420p',
          '-movflags','frag_keyframe+empty_moov','-f','mp4','-'])
        def media(route):
            headers={'Accept-Ranges':'bytes'}
            byte_range=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
            if byte_range:
                lo=int(byte_range[1]);hi=min(len(payload)-1,int(byte_range[2])) if byte_range[2] else len(payload)-1
                headers['Content-Range']=f'bytes {lo}-{hi}/{len(payload)}'
                route.fulfill(status=206,headers=headers,content_type='video/mp4',body=payload[lo:hi+1])
            else:
                route.fulfill(status=200,headers=headers,content_type='video/mp4',body=payload)
        page.route('http://example.invalid/movie/**',media)
        page.keyboard.press('ArrowUp')
        page.keyboard.press('ArrowLeft')
        expect(focus_owner).to_have_attribute('aria-activedescendant','detailPlay')
        page.keyboard.press('Enter')
        page.wait_for_function("""()=>{const v=document.getElementById('video');
          return v.videoWidth>0&&v.currentTime>0.1;}""",timeout=12000)
        page.keyboard.press('Escape')
        expect(page.locator('#play')).to_be_hidden()
        expect(page.locator('.homeHero')).to_be_visible()

    def test_mobile_details_first_paint_when_enrichment_is_pending_and_category_route(self):
        page=self.film_page(mobile=True,hold=True)
        detail=self.open_detail(page,True)
        # A delayed metadata source does not block opening/closing or playback.
        expect(detail.locator('#detailPlay')).to_be_enabled()
        expect(detail.locator('#detailClose')).to_be_visible()
        expect(detail.locator('#detailSynopsis')).not_to_contain_text('Sem sinopse para este título.')
        expect(detail.locator('#detailTitle')).not_to_contain_text('(2025)')
        self.assertTrue(detail.evaluate('node=>node.scrollWidth<=node.clientWidth+1'))
        with page.expect_response('**/api/device/movie/details') as response:
            page.wait_for_function('window.detailFixturePending===true')
            self.detail_held.pop(0).fulfill(json=self.main)
        self.assertTrue(response.value.ok)
        heading=detail.get_by_role('heading',name=re.compile(r'^Mais em.+Lançamentos',re.I))
        expect(heading).to_be_visible()
        category=detail.locator('#wvMovieCategory')
        expect(category).to_contain_text('Lançamentos')
        category.tap()
        expect(detail).to_be_hidden()
        expect(page.locator('#mobileNav [data-nav=movie]')).to_have_attribute('aria-current','page')
        expect(page.locator('.vodCategories .categoryButton[aria-pressed=true]')).to_contain_text('Lançamentos')
        first=page.locator('.vodGrid .tile').first
        expect(first).to_be_visible()
        first.tap()
        expect(detail).to_be_visible()
        self.code(page,4)  # Android physical back key.
        expect(detail).to_be_hidden()
        expect(page.locator('.vodCategories .categoryButton[aria-pressed=true]')).to_contain_text('Lançamentos')
        page.close()
