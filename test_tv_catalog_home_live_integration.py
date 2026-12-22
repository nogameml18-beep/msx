"""Cross-tab regression over real HTTP handlers, decoding and MSX terminal exit."""
import contextlib
import io
import json
import re
import subprocess
import time
from tv_browser_test_setup import browser_artwork_namespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tv_browser_test_setup import select_startup_profile

from playwright.sync_api import expect, sync_playwright

import test_tv_live_controls
from test_tv_home_controls import controls_provider


@browser_artwork_namespace()
class IntegratedTvCatalogTests(unittest.TestCase):
    fixture = test_tv_live_controls.LiveTvControlsTests
    setUp = fixture.setUp
    start_http = fixture.start_http
    exchange = fixture.exchange
    post = fixture.post
    configure_live = fixture.configure_live
    launch = fixture.launch
    decoded = fixture.decoded
    remote = staticmethod(fixture.remote)
    button = staticmethod(fixture.button)
    stream = fixture.stream

    def test_home_refresh_movie_episode_live_and_exit(self):
        self.configure_live()
        state = {'name':'Aurora'}
        original = self.jobs.direct.opener
        self.playlist_expiry = str(int(time.time())+7*86400)

        @contextlib.contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query).get('action',[''])[0]
            if action.startswith(('get_vod','get_series')):
                with controls_provider(url) as data:
                    yield io.BytesIO(data.read().replace(b'Aurora',state['name'].encode()))
            else:
                with original(url) as data:
                    yield data

        self.stack.enter_context(patch.multiple(self.jobs.direct,opener=provider,account_opener=provider))
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15',
                        '-t','6','-c:v','libx264','-pix_fmt','yuv420p','-movflags','faststart',
                        str(self.folder/'video.mp4')],check=True)

        with sync_playwright() as pw, self.launch(pw) as browser:
            for n,(w,h) in enumerate(((1280,720),(1920,1080))):
                with self.subTest(viewport=(w,h)):
                    page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                          viewport={'width':w,'height':h},timezone_id='America/Bahia')
                    select_startup_profile(page)
                    page.set_default_timeout(8500)
                    errors=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+
                                         ");window.nativeExit=[];window.TVXInteractionPlugin={executeAction:a=>nativeExit.push(a)}")
                    page.route('https://art.example.org/fixtures/**',self.art)
                    try:
                        page.goto(self.tv_origin+'/tv?from=msx',wait_until='domcontentloaded')
                        self.exercise(page,n,state)
                        self.assertEqual(errors,[])
                    finally:
                        page.close()

    @staticmethod
    def art(route):
        w,h=(1280,720) if 'landscape.svg' in route.request.url else (342,513)
        route.fulfill(content_type='image/svg+xml',body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
                                                       '<rect width="100%" height="100%" fill="purple"/></svg>')

    def exercise(self,page,n,state):
        nav=page.locator('#topNav')
        home=nav.locator('[data-nav=home]')
        hero=page.locator('.homeHero')
        expect(hero.locator('h1')).to_have_text(state['name'],timeout=10000)
        backdrop=hero.locator('img.wvHeroOn')
        expect(backdrop).to_be_visible()
        self.assertTrue(backdrop.evaluate("""n=>{const r=n.getBoundingClientRect(),bar=document.querySelector('.top').getBoundingClientRect();
            const t=document.querySelector('.homeHero h1').getBoundingClientRect();
            return r.left<=0.5&&r.right>=innerWidth-.5&&r.top<=.5&&t.top>=bar.bottom+8}"""))
        state['name']=('Alvorada','Primavera')[n]
        self.playlist_expiry=str(int(time.time())+(4-n)*86400)
        refresh=page.locator('#refresh')
        with page.expect_response('**/api/device/playlists/refresh') as forced:
            self.remote(page,refresh)
        self.assertTrue(forced.value.ok)
        self.assertEqual(forced.value.request.post_data_json['playlist'],self.device['code'])
        expect(page.locator('#wvPlaylistRefreshToast')).to_have_text('Lista atualizada com sucesso')
        expect(page.locator('#expiryNotice')).to_have_text(f'Vence em {4-n} dias',timeout=7500)
        expect(hero.locator('h1')).to_have_text(state['name'],timeout=10000)
        expect(refresh).to_be_focused()
        for kind in ('movie','series'):
            with self.subTest(kind=kind):
                tab=nav.locator(f'[data-nav={kind}]')
                self.remote(page,tab)
                root=page.locator(f'.wvVodCatalog[data-kind={kind}]')
                expect(root.locator('.wvVodRow').nth(1).locator('.wvVodCard')).to_have_count(6)
                category=root.locator('.wvVodCategory[data-vod-category="group:1"]')
                self.remote(page,category)
                order=root.locator('#wvVodOrder')
                self.remote(page,order)
                expect(order).to_have_accessible_name(re.compile(r'Ordenação:\s*Z[–-]A'))
                expect(root.locator('.wvVodViewport')).not_to_have_attribute('aria-busy','true')
                card=root.locator('.wvVodCard[data-vod-index="1"]')
                key=card.get_attribute('data-item-key')
                saved_root=root.element_handle()
                self.remote(page,card)
                expect(page.locator('#detail')).to_be_visible()
                self.remote(page,page.locator('#detailPlay'))
                if kind=='series':
                    self.remote(page,page.get_by_role('button',name='Temporada 2',exact=True))
                    episode=page.locator('.episodeButton').filter(has_text='Temporada 2 estreia')
                    self.remote(page,episode)
                self.decoded(page,'#play #video')
                page.keyboard.press('Escape')
                if kind=='series':
                    expect(episode).to_be_focused()
                    page.keyboard.press('Escape')
                expect(card).to_be_focused()
                expect(card).to_have_attribute('data-item-key',key)
                expect(category).to_have_attribute('aria-pressed','true')
                expect(order).to_have_accessible_name(re.compile(r'Ordenação:\s*Z[–-]A'))
                self.assertTrue(root.evaluate('(now,old)=>now===old',saved_root))
                page.keyboard.press('Escape')
                expect(tab).to_be_focused()
                page.keyboard.press('Escape')
                expect(home).to_be_focused()
        self.remote(page,nav.locator('[data-nav=live]'))
        dock='#play.wvLiveDocked #video'
        self.decoded(page,dock)
        upstream=self.stream(100)
        self.remote(page,page.locator('.liveCinema .channelButton').first)
        expect(page.locator('#play:not(.wvLiveDocked)')).to_be_visible()
        page.keyboard.press('Enter')
        expect(self.button(page,'channels')).to_be_focused()
        guide=self.button(page,'guide')
        self.remote(page,guide)
        schedule=page.locator('#wvEpgFull')
        expect(schedule.locator('.wvScheduleProgram[aria-current=true]')).to_contain_text('Programa atual')
        page.keyboard.press('ArrowRight')
        expect(schedule.locator('.wvScheduleProgram')).to_contain_text('Programa de amanhã')
        page.keyboard.press('Escape')
        expect(guide).to_be_focused()
        page.keyboard.press('Escape')
        page.keyboard.press('Escape')
        self.decoded(page,dock)
        self.assertIs(self.stream(100),upstream)
        page.keyboard.press('Escape')
        expect(nav.locator('[data-nav=live]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(home).to_be_focused()
        self.assertTrue(upstream.wait(3),'duplo Voltar não encerrou o upstream')
        page.keyboard.press('Escape')
        expect(page.locator('#cinemaExitCancel')).to_be_focused()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#cinemaExitConfirm')).to_be_focused()
        page.keyboard.press('Enter')
        page.wait_for_function("nativeExit.join()==='exit'")
        expect(page.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
        page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));dispatchEvent(new Event('online'))")
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(page.evaluate('nativeExit'),['exit'])
