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
        'cast':[{'id':7,'tmdb_person_id':7,'name':'Ana Luz','character':'Capitã Sol','photo':ART},
                {'id':8,'name':'Davi Serra','character':'O guia','photo':''}],
        'backdrop':ART,'category':'1','category_name':'Lançamentos',
        'related_category':[RELATED], 'related_year':[RELATED]}


class MovieDetailBrowserTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    phone=phone_fixture.MobilePortraitTests.phone

    def film_page(self, mobile=False, *, hold=False, size=None, ua=None, android_tv=False, rich=False, actor_state='complete', actor_art_cases=False, msx_entry=None, missing_title='Vitória (2025) [DUB]'):
        page=self.phone((390,844)) if mobile else (
            self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F) Chrome/59.0 Safari/537.36 MSX')
            if os.environ.get('WV_DETAIL_THROTTLE')=='1' else self.page)
        if ua:
            page=self.open_page(user_agent=ua)
        if size:
            page.set_viewport_size({'width':size[0],'height':size[1]})
        if mobile:
            page.add_init_script("window.WhoVisionNative={getPlatform(){return 'android_mobile'}}")
        else:
            key='wv_device_token' if android_tv else 'wv_native_token'
            page.add_init_script(f'localStorage.setItem({json.dumps(key)},{json.dumps(self.device["token"])});')
        self.detail_calls=[]
        self.detail_held=[]
        self.related=dict(RELATED,version=self.revision,thumb='/api/device/artwork-thumb/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
        self.missing=dict(RELATED, id='18', name=missing_title, logo='')
        picture=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX9sAAAAASUVORK5CYII=')
        page.route('**/api/device/artwork-thumb/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',lambda r:r.fulfill(content_type='image/png',body=picture))
        self.main=dict(MAIN,related_category=[self.related,self.missing],related_year=[self.related])
        if rich:
            self.main.update(cast=[{'id':n,'name':f'Integrante do Elenco {n}','character':f'Personagem {n}',
                                    'photo':ART if n%2 else ''} for n in range(1,13)],
                             related_category=[dict(self.related,id=str(n),name=f'Título relacionado {n}')
                                               for n in range(4,16)])
        actor_rows=[self.related]
        if actor_art_cases:
            self.main['cast']=[dict(MAIN['cast'][0]),dict(MAIN['cast'][1],photo=ART)]
            actor_rows.extend([
                dict(self.missing,thumb='/api/device/artwork-thumb/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                     poster_alternates=['/api/device/artwork-thumb/cccccccccccccccccccccccccccccccc'],
                     tmdb_poster='https://image.tmdb.org/t/p/w185/filmography.jpg'),
                dict(self.missing,id='19',name='Palhaço (2025) [DUB]',logo='https://art.example.net/broken.jpg'),
                dict(self.missing,id='20',name='Casa Antiga (2025)',
                     tmdb_poster='https://image.tmdb.org/t/p/w185/filmography.jpg'),
            ])
            page.route('**/api/device/artwork-thumb/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',lambda r:r.fulfill(status=404))
            page.route('**/api/device/artwork-thumb/cccccccccccccccccccccccccccccccc',lambda r:r.fulfill(content_type='image/png',body=picture))
            page.route('**/t/p/w185/filmography.jpg',lambda r:r.fulfill(content_type='image/png',body=picture))
            page.route('https://art.example.net/broken.jpg',lambda r:r.fulfill(status=404))
        def enrich(route):
            params=route.request.post_data_json
            self.detail_calls.append(params)
            if params.get('artwork_only'):
                route.fulfill(json={})
            elif params.get('actor') or params.get('actor_name'):
                route.fulfill(json={'actor_search_state':actor_state,
                                    'actor_results':actor_rows if str(params.get('actor'))=='7' and actor_state=='complete' else []})
            elif params.get('id')=='4':
                route.fulfill(json=dict(MAIN,title='O Viajante',cast=[],related_category=[],related_year=[]))
            elif hold:
                self.detail_held.append(route)
                page.evaluate("window.detailFixturePending=true")
            else:
                route.fulfill(json=self.main)
        page.route('**/api/device/movie/details',enrich)
        page.goto(self.origin+('/tv' if mobile or android_tv else (msx_entry or '/tv?from=msx')))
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
        expect(detail).to_have_css('background-color','rgb(8, 10, 18)')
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

    def test_related_poster_sources_paint_and_keep_portrait_ratio(self):
        for mobile,size in ((False,(1280,720)),(False,(1920,1080)),(True,(360,800)),(True,(390,844))):
            with self.subTest(mobile=mobile,size=size):
                android_tv=not mobile and size[0]==1920
                ua=('Mozilla/5.0 Android TV Chrome/120.0' if android_tv else
                    'Mozilla/5.0 Web0S LG SmartTV Chrome/53.0 MSX' if not mobile else None)
                page=self.film_page(mobile,size=size,hold=True,ua=ua,android_tv=android_tv)
                detail=self.open_detail(page,mobile)
                page.wait_for_function('window.detailFixturePending===true')
                self.main['related_category'][1]['tmdb_poster']='https://image.tmdb.org/t/p/w185/fallback.jpg'
                self.detail_held.pop(0).fulfill(json=self.main)
                cards=detail.locator('.wvmdMore .wvmdRelated')
                expect(cards).to_have_count(2)
                for row in range(2):
                    card=cards.nth(row)
                    image=card.locator('img.wvmdLoaded')
                    expect(image).to_be_visible()
                    self.assertGreater(image.evaluate('img=>img.naturalWidth'),0)
                    dimensions=card.locator('.wvmdPoster').bounding_box()
                    self.assertAlmostEqual(dimensions['height']/dimensions['width'],1.5,places=2)
                    expect(card.locator('.wvmdCardName')).to_have_css('text-overflow','ellipsis')
                expect(cards.nth(1).locator('img')).to_have_attribute('src',re.compile('fallback.jpg$'))
                if not mobile:
                    for _ in range(2):page.keyboard.press('ArrowDown')
                    poster=cards.first.locator('.wvmdPoster')
                    expect(poster).to_have_css('outline-width','4px')
                page.close()

    def test_legacy_series_back_and_content_fit_portrait_without_hiding_seasons(self):
        for size in ((360,800),(390,844)):
            with self.subTest(size=size):
                page=self.phone(size)
                page.add_init_script("window.WhoVisionNative={getPlatform(){return 'android_mobile'}}")
                page.route('**/api/device/xtream/episodes',lambda r:r.fulfill(json=[
                    {'id':'82','series_id':'1','season':'2','episode':'1','name':'Estreia','kind':'episode','token':'fixture'}]))
                page.goto(self.origin+'/tv')
                expect(page.locator('.homeHero h1')).to_be_visible()
                expect(page.locator('#wvHomePreload')).to_have_count(0)
                page.locator('#mobileNav [data-nav=series]').tap()
                card=page.locator('.vodGrid .tile').first
                expect(card).to_be_visible()
                card.tap()
                modal=page.locator('#detail')
                port=modal.locator('.wvSeriesDetailPort')
                back=modal.locator('.wvSeriesDetailTop #detailClose')
                expect(back).to_have_accessible_name('Voltar')
                expect(page.locator('#wvMobileBack')).to_be_hidden()
                for node in (modal.locator('.detailCinema'),port,port.locator('.detailBody')):
                    self.assertTrue(node.evaluate("""el=>{
                      const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&
                        el.scrollWidth<=el.clientWidth+1;}"""))
                self.assertLess(back.bounding_box()['y']+back.bounding_box()['height'],port.bounding_box()['y'])
                back.tap()
                expect(modal).to_be_hidden()
                card.tap()
                modal.locator('#detailPlay').tap()
                expect(page.get_by_role('button',name='Temporada 2',exact=True)).to_be_visible()
                page.close()

    def test_cinema_v2_fold_in_msx_and_android_tv(self):
        cases=[
            ((960,540),'Mozilla/5.0 Android 5.1.1 AFTM Chrome/59.0 MSX',False,True),
            ((1280,720),'Mozilla/5.0 Web0S LG SmartTV Chrome/53.0 MSX',False,False),
            ((1920,1080),'Mozilla/5.0 SMART-TV Tizen/2.3 Chrome/47.0 MSX',False,False),
            ((1280,720),'Mozilla/5.0 Android TV Chrome/120.0',True,False),
            ((1920,1080),'Mozilla/5.0 Android TV Chrome/120.0',True,False),
        ]
        for size,ua,android_tv,throttle in cases:
            with self.subTest(size=size,ua=ua):
                page=self.film_page(size=size,ua=ua,android_tv=android_tv,rich=True)
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                if throttle:
                    session=page.context.new_cdp_session(page)
                    session.send('Emulation.setCPUThrottlingRate',{'rate':6})
                detail=self.open_detail(page,False)
                root=detail.locator('#wvMovieDetails')
                expect(root).to_have_attribute('aria-activedescendant','detailPlay')
                expect(detail.locator('.wvmdActor')).to_have_count(12)
                expect(detail.locator('.wvmdMore .wvmdPoster img')).to_have_count(12)
                expect(detail.locator('.wvmdMore .wvmdPoster img.wvmdLoaded')).to_have_count(12)
                numbers=root.evaluate("""r=>{
                  const rect=s=>r.querySelector(s).getBoundingClientRect();
                  const cast=rect('.wvmdCast .wvmdRailViewport'), more=rect('.wvmdMore .wvmdRailViewport');
                  const fitting=(s,viewport)=>[...r.querySelectorAll(s)].filter(b=>{
                    const bdr=b.getBoundingClientRect();
                    return bdr.left>=viewport.left-.1&&bdr.right<=viewport.right+.1;
                  });
                  const cover=rect('.wvmdMore .wvmdPoster');
                  return {actors:fitting('.wvmdActor',cast).filter(b=>b.getBoundingClientRect().bottom<=innerHeight).length,
                    cards:fitting('.wvmdMore .wvmdPoster',more).length, heading:rect('.wvmdMore h2').top,
                    peek:Math.round(innerHeight-cover.top), cover:cover.height, scroll:r.scrollTop};
                }""")
                print(f'CINEMA_V2_HOST {"Android" if android_tv else "MSX"} {size[0]}x{size[1]} {numbers}',flush=True)
                self.assertGreaterEqual(numbers['actors'],8,numbers)
                self.assertIn(numbers['cards'],(6,7),numbers)
                self.assertGreater(numbers['peek'],24,numbers)
                self.assertLess(numbers['peek'],numbers['cover'],numbers)
                self.assertEqual(numbers['scroll'],0)
                expect(page.locator('.stage > .top')).to_be_hidden()
                for focus in ['wvmd-actor-0','wvmd-related-category-0','wvmd-related-year-0','wvMovieCategory']:
                    page.keyboard.press('ArrowDown')
                    expect(root).to_have_attribute('aria-activedescendant',focus)
                page.wait_for_function("""()=>{const r=document.querySelector('#wvMovieDetails');
                  const a=r.querySelector('.wvmdAbout').getBoundingClientRect();
                  const rows=[...r.querySelectorAll('.wvmdSection')].map(e=>e.getBoundingClientRect());
                  return !r.scrollTop&&a.top>=0&&a.bottom<=innerHeight&&rows.every((b,i)=>!i||rows[i-1].bottom<=b.top);
                }""")
                self.code(page,166)  # Vewd/HbbTV physical Back.
                expect(detail).to_be_hidden()
                expect(page.locator('.stage > .top')).to_be_visible()
                self.assertFalse(errors)
                page.close()

    def test_actor_overlay_has_opaque_surface_and_virtual_remote(self):
        ua='Mozilla/5.0 Android 5.1.1 AFTM Chrome/59.0 MSX'
        for android_tv in (False,True):
            with self.subTest(android_tv=android_tv):
                page=self.film_page(size=(1280,720),ua='Mozilla/5.0 Android TV Chrome/120.0' if android_tv else ua,
                                    android_tv=android_tv)
                if not android_tv:
                    cpu=page.context.new_cdp_session(page)
                    cpu.send('Emulation.setCPUThrottlingRate',{'rate':6})
                detail=self.open_detail(page,False)
                root=detail.locator('#wvMovieDetails')
                actor=detail.get_by_role('button',name=re.compile('Ana Luz'))
                expect(actor).to_be_visible()
                page.keyboard.press('ArrowDown')
                expect(root).to_have_attribute('aria-activedescendant',actor.get_attribute('id'))
                page.keyboard.press('Enter')
                overlay=detail.locator('#wvMovieActorSearch')
                expect(overlay).to_have_css('background-color','rgb(8, 10, 18)')
                expect(overlay).to_have_css('opacity','1')
                expect(root).to_be_hidden()
                expect(overlay).to_be_focused()
                expect(overlay).to_have_attribute('aria-activedescendant','wvActorBack')
                self.assertEqual(overlay.bounding_box(),{'x':0,'y':0,'width':1280,'height':720})
                match=overlay.get_by_role('button',name='O Viajante',exact=True)
                expect(match.locator('img')).to_be_visible()
                page.wait_for_function("document.querySelector('#wvActorResult0 img').naturalWidth > 0")
                expect(match.locator('img')).to_have_attribute('src',re.compile('/api/device/artwork-thumb/'))
                self.assertEqual(self.detail_calls[-1]['actor_name'],'Ana Luz')
                page.keyboard.press('ArrowDown')
                expect(overlay).to_have_attribute('aria-activedescendant',match.get_attribute('id'))
                expect(overlay).to_be_focused()
                page.keyboard.press('Enter')
                expect(detail.locator('#detailTitle')).to_have_text('O Viajante')
                self.code(page,461)
                overlay=detail.locator('#wvMovieActorSearch')
                expect(overlay).to_have_attribute('aria-activedescendant',match.get_attribute('id'))
                self.code(page,166)
                expect(actor).to_be_visible()
                expect(root).to_have_attribute('aria-activedescendant',actor.get_attribute('id'))
                page.close()

    def test_actor_covers_cut_and_avatar_survive_real_navigation(self):
        for mode in ('aftm','android_tv','mobile'):
            with self.subTest(mode=mode):
                mobile=mode=='mobile'
                ua='Mozilla/5.0 Android 5.1.1 AFTM Chrome/59.0 MSX' if mode=='aftm' else None
                page=self.film_page(
                    mobile,ua=ua,android_tv=mode=='android_tv',actor_art_cases=True,
                    msx_entry='/msx/cinema?from=msx' if mode=='aftm' else None)
                if mode=='aftm':
                    cpu=page.context.new_cdp_session(page)
                    cpu.send('Emulation.setCPUThrottlingRate',{'rate':6})
                detail=self.open_detail(page,mobile)
                root=detail.locator('#wvMovieDetails')
                actor=root.get_by_role('button',name=re.compile('Ana Luz'))
                expect(actor.locator('img.wvmdLoaded')).to_have_count(1)
                second=root.get_by_role('button',name=re.compile('Davi Serra'))
                expect(second.locator('img.wvmdLoaded')).to_have_count(1)
                actor.evaluate("b=>{window.beforeCast=b.querySelector('img');window.castSrc=window.beforeCast.getAttribute('src')}")
                second.evaluate("b=>{window.secondCast=b.querySelector('img')}")
                if mobile:actor.tap()
                else:
                    page.keyboard.press('ArrowDown')
                    expect(root).to_have_attribute('aria-activedescendant','wvmd-actor-0')
                    page.keyboard.press('Enter')
                overlay=detail.locator('#wvMovieActorSearch')
                def assert_surface(actor_mode):
                    surface=overlay if actor_mode else root
                    expect(surface).to_be_visible()
                    expect(root if actor_mode else overlay).to_be_hidden()
                    for element in (detail,surface):
                        expect(element).to_have_css('background-color','rgb(8, 10, 18)')
                        expect(element).to_have_css('opacity','1')
                        expect(element).to_have_css('transition-property','none')
                        expect(element).to_have_css('animation-name','none')
                assert_surface(True)
                first=overlay.locator('#wvActorResult0')
                expect(first.locator('img')).to_have_attribute('src',re.compile('artwork-thumb/'))
                page.wait_for_function("document.querySelector('#wvActorResult0 img').naturalWidth > 0")
                backup=overlay.locator('#wvActorResult1 img')
                expect(backup).to_have_attribute('src',re.compile('/cccccccccccccccccccccccccccccccc$'))
                expect(backup).to_be_visible()
                page.wait_for_function("document.querySelector('#wvActorResult1 img').naturalWidth > 0")
                expect(overlay.locator('#wvActorResult2 .wvActorInitials')).to_have_text('PA')
                expect(overlay.locator('#wvActorResult3 img')).to_have_attribute('src',re.compile('filmography.jpg$'))
                page.wait_for_function("document.querySelector('#wvActorResult3 img').naturalWidth > 0")
                if mobile:first.tap()
                else:
                    page.keyboard.press('ArrowDown')
                    page.keyboard.press('Enter')
                expect(root.locator('#detailTitle')).to_have_text('O Viajante')
                assert_surface(False)
                self.code(page,4 if mobile else 461)
                assert_surface(True)
                self.code(page,4 if mobile else 461)
                assert_surface(False)
                self.assertTrue(actor.locator('img').evaluate(
                    "img=>img===window.beforeCast&&img.getAttribute('src')===window.castSrc&&img.naturalWidth>0&&getComputedStyle(img).visibility==='visible'"))
                self.assertTrue(second.locator('img').evaluate(
                    "img=>img===window.secondCast&&img.naturalWidth>0&&getComputedStyle(img).visibility==='visible'"))
                if not mobile:expect(root).to_have_attribute('aria-activedescendant','wvmd-actor-0')
                page.close()

    def test_actor_overlay_mobile_unavailable_does_not_claim_no_matches(self):
        page=self.film_page(mobile=True,actor_state='unavailable')
        detail=self.open_detail(page,True)
        actor=detail.get_by_role('button',name=re.compile('Ana Luz'))
        actor.tap()
        overlay=detail.locator('#wvMovieActorSearch')
        expect(overlay).to_be_visible()
        expect(overlay).to_have_css('background-color','rgb(8, 10, 18)')
        expect(overlay.get_by_role('status')).to_contain_text(re.compile('não foi possível confirmar',re.I))
        expect(overlay.get_by_role('button',name='Tentar novamente')).to_be_visible()
        self.assertNotIn('Nenhum outro título',overlay.inner_text())
        overlay.get_by_role('button',name=re.compile('Voltar')).tap()
        expect(actor).to_be_visible()
        page.close()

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
