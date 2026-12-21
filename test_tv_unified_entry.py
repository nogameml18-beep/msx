"""Exercise the APK's unchanged start URL against the MSX HTML player."""
import json
import re
import unittest

from tv_browser_test_setup import select_startup_profile

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as fixture


class UnifiedTvEntryTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def test_same_html_without_redirect(self):
        direct = self.page.request.get(self.origin + '/tv')
        msx = self.page.request.get(self.origin + '/tv?from=msx')
        self.assertTrue(direct.ok)
        self.assertEqual(direct.body(), msx.body())

    def test_new_android_install_keeps_mac_across_reload(self):
        page = self.open_page()
        count = []
        page.on('request', lambda request: count.append(request) if request.url.endswith('/api/device/register') else None)
        page.goto(self.origin + '/tv')
        expect(page.locator('body')).to_have_class(re.compile(r'layout-modern'))
        expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
        expect(page.locator('#pairing')).to_have_text(re.compile(r'^\d{8}$'))
        expect(page.locator('.wvEntryInstructions > .entryTag')).to_have_text('CONFIGURAÇÃO DO DISPOSITIVO')
        expect(page.get_by_role('heading',name='Vincular Lista de Reprodução')).to_be_visible()
        expect(page.locator('#wvActivationHelp')).to_have_text(
            'Use os dados abaixo para associar sua própria lista M3U ou Xtream ao dispositivo.')
        expect(page.locator('#state')).to_have_text('Aguardando configuração de lista.')
        expect(page.locator('.entrySteps li').first).to_contain_text(
            'Anote o identificador (MAC) e o código temporário exibidos.')
        self.assertNotRegex(page.locator('#activation').inner_text().lower(),
                            r'revendedor|licença|venda|ativação comercial')

        expect(page.locator('#check')).to_be_focused()
        mac = page.locator('#code').inner_text()
        self.assertEqual(len(count), 1)
        page.reload()
        expect(page.locator('#code')).to_have_text(mac)
        expect(page.locator('#check')).to_be_focused()
        self.assertEqual(len(count), 1)
        self.assertEqual(page.url, self.origin + '/tv')

    def test_existing_android_license_profile_and_back_are_retained(self):
        page = self.open_page()
        page.add_init_script(f"""localStorage.setItem('wv_device_token',{json.dumps(self.device['token'])});
          localStorage.setItem('wv_native_token','not-this-device');""")
        requests = []
        page.on('request', lambda r: requests.append(r) if r.url.endswith('/api/device/register') else None)
        page.goto(self.origin + '/tv')
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        page.locator('#profileShortcut').focus()
        page.keyboard.press('Enter')
        expect(page.get_by_role('heading', name='Quem vai assistir?')).to_be_visible()
        page.get_by_role('button',name='Adicionar perfil').click()
        page.locator('.profileForm input').fill('Segundo')
        page.get_by_role('button',name='Salvar',exact=True).click()
        page.locator('.profileChoice').filter(has_text='Segundo').focus()
        page.keyboard.press('Enter')
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#profileShortcut')).to_have_attribute('aria-label',re.compile('Segundo'))
        page.reload()
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        expect(page.locator('#profileShortcut')).to_have_attribute('aria-label',re.compile('Segundo'))
        page.locator('#topNav [data-nav=home]').focus()
        page.keyboard.press('ArrowRight')
        expect_home_focus(page.locator('#topNav [data-nav=live]'))
        page.keyboard.press('ArrowRight')
        expect_home_focus(page.locator('#topNav [data-nav=movie]'))
        page.keyboard.press('Enter')
        expect(page.locator('.wvVodCatalog[data-kind=movie]')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('#topNav [data-nav=movie]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(page.locator('.homeHero')).to_be_visible()
        self.assertEqual(page.url,self.origin+'/tv')
        self.assertEqual(requests,[])

    def test_media3_returns_progress_to_same_detail(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Linux; Android 9; AFTM) AppleWebKit/537.36 Chrome/138.0 Safari/537.36')
        page.add_init_script(f"""localStorage.setItem('wv_device_token',{json.dumps(self.device['token'])});
          window.nativeOpened=[];
          window.WhoVisionNative={{hasNativePlayer:()=>true,
            openNativePlayer(json){{nativeOpened.push(JSON.parse(json));return true}}}};""")
        media = self.origin+'/fixture-native.mp4'
        def authorize(route):
            response = route.fetch()
            route.fulfill(response=response, json=dict(response.json(), url=media))
        page.route('**/api/device/xtream/play', authorize)
        def diagnostic(event):
            return lambda r: (r.url.endswith('/api/device/msx/diagnostic') and
                              r.request.post_data_json.get('event') == event)
        with page.expect_response(diagnostic('open')) as opened:
            page.goto(self.origin+'/tv')
        page.locator('#topNav [data-nav=movie]').click()
        page.locator('.wvVodCard').first.click()
        play = page.locator('#detailPlay')
        play.focus()
        with page.expect_response(diagnostic('watch')) as watched:
            page.keyboard.press('Enter')
        page.wait_for_function('nativeOpened.length===1')
        for event in (opened.value, watched.value):
            d = event.request.post_data_json
            self.assertEqual((event.status, d['window_is_top'], d['msx_bridge_status'], d['handoff_mode']),
                             (200, True, 'not_required', 'android_native_bridge'))
        payload = page.evaluate('nativeOpened[0]')
        self.assertEqual((payload['url'], payload['type'], payload['startPositionMs']), (media, 'vod', 0))
        page.evaluate('document.activeElement.blur()')
        page.evaluate('window.__wvOnNativePlayerClosed({positionMs:30000,durationMs:200000,ended:false})')
        page.wait_for_function("""() => {
            const button=document.getElementById('detailPlay'), owner=document.activeElement;
            return button===owner || (owner.id==='wvMovieDetails' && button.classList.contains('wvmdFocused'))
        }""", timeout=5000)
        expect(page.locator('#play')).to_be_hidden()
        self.assertTrue(page.evaluate("""Object.keys(localStorage).some(k=>k.includes('wv_resume_v1') &&
            Object.values(JSON.parse(localStorage[k])).some(i=>i.position===30 && i.duration===200))"""))

        page.keyboard.press('Enter')
        page.wait_for_function('nativeOpened.length===2', timeout=5000)
        self.assertEqual(page.evaluate('nativeOpened[1].startPositionMs'), 30000)
        page.evaluate('window.__wvOnNativePlayerClosed({positionMs:200000,durationMs:200000,ended:true})')

    def test_optional_native_bridge_receives_authorized_media_and_falls_back(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Linux; Android 9; AFTM) AppleWebKit/537.36 Chrome/138.0 Safari/537.36')
        page.add_init_script(f"""localStorage.setItem('wv_device_token',{json.dumps(self.device['token'])});
          window.nativeOpened=[];
          window.WhoVisionNative={{playVideo(url,title){{
            nativeOpened.push([url,title]); if(window.testRefuse)throw new Error('native unavailable');
          }}}};""")
        media = self.origin+'/fixture-native.mp4'
        def authorize(route):
            response=route.fetch()
            self.assertTrue(response.ok,response.text())
            route.fulfill(response=response,json=dict(response.json(),url=media))
        page.route('**/api/device/xtream/play', authorize)
        page.route('**/fixture-native.mp4', lambda route: route.fulfill(status=404))
        page.goto(self.origin+'/tv')
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        page.locator('#topNav [data-nav=movie]').click()
        first=page.locator('.wvVodCard').first
        expect(first).to_be_visible()
        title=first.locator('.wvVodCardTitle').text_content()
        first.click()
        expect(page.locator('#detailTitle')).to_have_text(title)
        page.locator('#detailPlay').focus()
        with page.expect_response('**/api/device/xtream/play'):
            page.keyboard.press('Enter')
        page.wait_for_function('nativeOpened.length===1')
        self.assertEqual(page.evaluate('nativeOpened'),[[media,title]])
        expect(page.locator('#detail')).to_be_hidden()
        expect(page.locator('#play')).to_be_hidden()
        page.evaluate('window.testRefuse=true')
        first.click()
        with page.expect_request('**/fixture-native.mp4'):
            page.locator('#detailPlay').click()
        expect(page.locator('#play')).to_be_visible()
        self.assertEqual(page.evaluate('nativeOpened'),[[media,title],[media,title]])
        page.keyboard.press('Escape')
        expect(page.locator('#play')).to_be_hidden()


class UnifiedTvLiveBridgeTests(unittest.TestCase):
    # End-to-end with the same backed relay/TS fixture as the MSX player tests.
    def test_android_live_preview_stays_web_until_fullscreen_ok(self):
        self.exercise_live_bridge(False)

    def test_media3_live_returns_to_channel(self):
        self.exercise_live_bridge(True)

    def test_live_info_bridge_returns_to_guide(self):
        self.exercise_live_bridge(True, live_info=True)

    def exercise_live_bridge(self, media3, live_info=False):
        import test_tv_live_controls as live
        from playwright.sync_api import sync_playwright
        for helper in ('start_http','exchange','post'):
            setattr(self,helper,getattr(live.LiveTvControlsTests,helper).__get__(self))
        live.LiveTvControlsTests.setUp(self)
        live.LiveTvControlsTests.configure_live(self)
        with sync_playwright() as pw:
            browser=live.LiveTvControlsTests.launch(self,pw)
            page=browser.new_page(ignore_https_errors=True,viewport={'width':1280,'height':720})
            select_startup_profile(page)
            page.add_init_script(f"""localStorage.setItem('wv_device_token',{json.dumps(self.token)});
                window.nativeOpened=[];window.WhoVisionNative={{playVideo(u,t){{nativeOpened.push([u,t])}}}};""")
            if media3:
                page.add_init_script("""window.addEventListener('DOMContentLoaded',()=>{
                  window.WhoVisionNative={hasNativePlayer:()=>true, openNativePlayer(json){
                    window.nativeOpened.push(JSON.parse(json));return true
                  }}
                })""")
            page.goto(self.tv_origin+'/tv')
            if live_info:
                page.evaluate('WhoVisionNative.hasNativeLiveInfo=()=>true')
            page.locator('#topNav [data-nav=live]').click()
            live.LiveTvControlsTests.decoded(self,page,'#play.wvLiveDocked #video')
            self.assertEqual(page.evaluate('nativeOpened'),[])
            row=page.locator('.channelButton.selected')
            expect(row).to_be_visible()
            if live_info:
                expect(page.locator('.wvGradeNowTitle')).to_contain_text('Programa atual')
            row.focus()
            page.keyboard.press('Enter')
            page.wait_for_function('nativeOpened.length===1')
            if media3:
                payload = page.evaluate('nativeOpened[0]')
                self.assertEqual((payload['type'],payload['startPositionMs']),('live',0))
                url,title = payload['url'],payload['title']
                if live_info:
                    self.assertEqual(payload['liveInfo']['now'], 'Programa atual')
                    self.assertEqual(payload['liveInfo']['next'], 'Próximo programa')
                    with page.expect_response(lambda r: r.url.endswith('/api/device/live/favorites') and r.request.post_data_json.get('action') == 'set') as saved:
                        page.evaluate("window.__wvOnNativeLiveAction('favorite')")
                    self.assertTrue(saved.value.ok)
                    self.assertTrue(saved.value.json()['favorite'])
                    page.evaluate("window.__wvOnNativePlayerClosed({reason:'schedule'})")
                    expect(page.locator('#wvEpgFull')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(page.locator('#play.wvLiveDocked')).to_be_visible()
                    self.assertTrue(url.startswith(self.tv_origin+'/api/device/tv-media/'),url)
                    browser.close()
                    return
                page.evaluate('window.__wvOnNativePlayerClosed({positionMs:0,durationMs:0,ended:false})')
                expect(page.locator('.channelButton:focus')).to_contain_text('Canal 01')
            else:
                url,title=page.evaluate('nativeOpened[0]')
            self.assertTrue(url.startswith(self.tv_origin+'/api/device/tv-media/'),url)
            self.assertIn('Canal 01',title)
            expect(page.locator('#play')).to_be_hidden()
            self.assertTrue(page.locator('#video').evaluate('v=>v.paused&&!v.getAttribute("src")'))
            self.assertEqual(page.url,self.tv_origin+'/tv')
            browser.close()
