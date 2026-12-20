"""Confirmed MSX exits must never revive the HTML boot path."""
import re
import json
import unittest
from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
import test_tv_home_profile_cache as cache_fixture


class MsxExitTests(unittest.TestCase):
    open_page = cache_fixture.HomeTvProfileCacheTests.open_page
    home = cache_fixture.HomeTvProfileCacheTests.home

    def setUp(self):
        cache_fixture.HomeTvProfileCacheTests.setUp(self)
        self.storage = self.page.context.storage_state()

    def load_tv(self, width, setup, path='/tv?from=msx'):
        p = self.open_page(storage_state=self.storage)
        p.set_viewport_size({'width':width,'height':1080 if width==1920 else 720})
        p.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        p.add_init_script('window.exitCalls=[];'+setup)
        p.clock.install()
        p.goto(self.origin+path)
        self.home(p)
        return p

    def open_exit(self, page):
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        home=page.locator('#topNav [data-nav=home]')
        home.focus()
        page.keyboard.press('Escape')
        expect(page.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
        expect(page.locator('#cinemaExitCancel')).to_be_focused()
        return home,page.locator('#cinemaExitCancel'),page.locator('#cinemaExitConfirm')

    def test_exit_dialog_and_immediate_bridge_action_without_relaunch(self):
        for width in (1280,1920):
            with self.subTest(width=width):
                page=self.load_tv(width,"window.TVXInteractionPlugin={executeAction:a=>exitCalls.push(a)}")
                home,cancel,yes=self.open_exit(page)
                page.keyboard.press('ArrowRight')
                expect(yes).to_be_focused()
                expect(yes).to_have_css('outline-width','4px')
                expect(yes).to_have_css('outline-color','rgb(255, 255, 255)')
                expect(cancel).to_have_css('color','rgb(255, 255, 255)')
                expect(cancel).to_have_css('background-image','none')
                expect(cancel).not_to_have_css('background-color','rgb(255, 255, 255)')
                page.keyboard.press('ArrowLeft')
                expect(cancel).to_be_focused()
                page.keyboard.press('Enter')
                expect(home).to_be_focused()
                expect(page.locator('#settingsModal')).to_be_hidden()
                self.assertEqual(page.evaluate('exitCalls'),[])
                self.open_exit(page)
                page.keyboard.press('Escape')
                expect(home).to_be_focused()
                expect(page.locator('#settingsModal')).to_be_hidden()
                self.assertEqual(page.evaluate('exitCalls'),[])
                self.open_exit(page)
                releases=[]
                def stopped(route):
                    releases.append(route.request.post_data_json)
                    route.fulfill(json={})
                page.route('**/api/device/tv-media/stop',stopped)
                page.evaluate("""() => {
                    const video=document.getElementById('video');
                    window.mediaStopped=0;
                    video._wvTvRelay={ticket:'fixture-relay',token:'fixture-token'};
                    video._wvMediaEngine={destroy:()=>mediaStopped++};
                    video._wvBufferCleanup=()=>mediaStopped++;
                }""")
                page.keyboard.press('ArrowRight')
                page.keyboard.press('Enter')
                page.wait_for_function("exitCalls.join() === 'exit'",timeout=500)
                requests=[]
                page.on('request',lambda request:requests.append(request.url))
                page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));dispatchEvent(new Event('online'))")
                page.clock.fast_forward(18000)
                expect(page.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
                expect(page.get_by_text(re.compile('Carregando conteúdos|Conectando ao WhoVision|Acesso liberado')).filter(visible=True)).to_have_count(0)
                expect(page.locator('#catalog')).to_be_hidden()
                self.assertFalse(any('/api/device/status' in url or '/tv?from=msx' in url for url in requests),requests)
                self.assertEqual(page.evaluate('exitCalls'),['exit'])
                self.assertEqual(page.evaluate('mediaStopped'),2)
                self.assertEqual(releases,[{'ticket':'fixture-relay','token':'fixture-token'}])
                self.assertIsNone(page.locator('#video').get_attribute('src'))

    def test_native_hook_and_unsupported_window_do_not_resume(self):
        for width,script,expected in [
            (1280,"window.TVXHost={exit:()=>exitCalls.push('host')}",'host'),
            (1920,"window.close=()=>exitCalls.push('blocked')",'blocked'),
        ]:
            with self.subTest(width=width):
                page=self.load_tv(width,script)
                self.open_exit(page)
                page.keyboard.press('ArrowRight')
                page.keyboard.press('Enter')
                page.wait_for_function("value=>exitCalls.join()===value",arg=expected,timeout=500)
                page.reload()
                expect(page.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
                expect(page.get_by_text(re.compile('Carregando conteúdos|Conectando ao WhoVision|Acesso liberado')).filter(visible=True)).to_have_count(0)
                expect(page.locator('#catalog')).to_be_hidden()

    def test_live_to_scrolled_home_and_terminal_exit(self):
        for width in (1280,1920):
            with self.subTest(width=width):
                page=self.load_tv(width,"window.TVXInteractionPlugin={executeAction:a=>exitCalls.push(a)}")
                # The live fixture serves its catalog; this case tests how the
                # interfaces compose, while the relay suite verifies real streams.
                page.route('**/api/device/xtream/play',lambda r:r.fulfill(status=503,json={}))
                nav=page.locator('#topNav')
                home=nav.locator('[data-nav=home]')
                live=nav.locator('[data-nav=live]')
                track=page.locator('.wvHomeView')
                track.evaluate("node=>window.cachedHome=node")
                live.click()
                channels=page.locator('.liveChannels .channelButton')
                expect(channels).to_have_count(2)
                channels.first.focus()
                page.keyboard.press('ArrowDown')
                expect(channels.last).to_be_focused()
                page.keyboard.press('Escape')
                expect(live).to_be_focused()
                page.keyboard.press('Escape')
                expect(home).to_be_focused()
                expect(page.locator('.liveChannels')).to_have_count(0)
                self.assertTrue(track.evaluate("el=>el===window.cachedHome"))
                for target in [page.locator('.homeHero .heroActions .primary'),
                               page.locator('.rankRail').first.locator('.tile').first,
                               page.locator('.rankRail').last.locator('.tile').first]:
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(target)
                page.wait_for_function("""() => new DOMMatrix(getComputedStyle(
                    document.querySelector('.wvHomeView')).transform).m42<0""")
                page.keyboard.press('Escape')
                expect(home).to_be_focused()
                page.wait_for_function("""() => new DOMMatrix(getComputedStyle(
                    document.querySelector('.wvHomeView')).transform).m42===0""")
                expect(page.locator('.tv-focused')).to_have_count(1)
                expect(home).to_have_css('outline-width','4px')
                page.keyboard.press('Escape')
                expect(page.locator('#cinemaExitCancel')).to_be_focused()
                page.keyboard.press('ArrowRight')
                expect(page.locator('#cinemaExitConfirm')).to_be_focused()
                expect(page.locator('#cinemaExitCancel')).not_to_have_css('background-color','rgb(255, 255, 255)')
                page.keyboard.press('Enter')
                page.wait_for_function("exitCalls.join()==='exit'")
                expect(page.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
                expect(page.locator('body')).not_to_have_class(re.compile(r'\bwvHomeTrack\b'))
                page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));dispatchEvent(new Event('online'))")
                page.clock.fast_forward(31000)
                expect(page.locator('#catalog')).to_be_hidden()
                self.assertEqual(page.evaluate('exitCalls'),['exit'])
                page.close()

    def test_full_page_link_handoff_and_renewed_launch(self):
        context=self.page.context
        host=context.new_page()
        def stub_route(route):
            route.fulfill(content_type='application/javascript',body="""
                var hostActions=[];
                var TVXPluginTools={onReady:run=>run()};
                var TVXInteractionPlugin={setupHandler(h){window.handler=h;},
                    init(){},executeAction(action){hostActions.push(action)}};
                function simulateLaunch(){return new Promise(r=>handler.handleRequest('launch',{},r))}
                """)
        context.route('https://msx.benzac.de/js/tvx-plugin.min.js',stub_route)
        host.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        host.goto(self.origin+'/msx/plugin.html')
        host.evaluate('simulateLaunch()')
        host.wait_for_function("hostActions.some(action=>action.startsWith('link:'))")
        target=host.evaluate("hostActions.find(action=>action.startsWith('link:')).slice(5)")
        self.assertRegex(target,r'/msx/cinema\?v=[a-f0-9]{10}&from=msx&mac=[0-9A-F]{2}(?:%3A[0-9A-F]{2}){5}#wv-msx-launch=[a-z0-9-]{8,80}$')
        tv=context.new_page()
        tv.route('https://image.tmdb.org/**',lambda route:route.fulfill(content_type='image/svg+xml',body=
            '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="100%" height="100%"/></svg>'))
        tv.add_init_script('window.close=()=>{}')
        tv.goto(target)
        expect(tv.locator('#wvEntryProfiles button').first).to_be_focused()
        tv.keyboard.press('Enter')
        expect(tv.locator('#catalog')).to_be_visible()
        self.open_exit(tv)
        tv.keyboard.press('ArrowRight')
        tv.keyboard.press('Enter')
        expect(tv.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
        host.wait_for_function("hostActions.includes('exit')",timeout=1500)
        self.assertEqual(host.evaluate("hostActions.filter(x=>x==='exit').length"),1)
        # Recreated interaction plugin does not automatically launch the just-ended link.
        host.reload()
        stopped=host.evaluate('simulateLaunch()')
        self.assertEqual(stopped['headline'],'WhoVision encerrado')
        # The storage event already dispatched exit. Don't issue it again while the host rebuilds.
        self.assertEqual(host.evaluate('hostActions'),[])
        self.assertTrue(any('launchAfterExit' in item.get('action','') for item in stopped['items']))
        reopened=context.new_page()
        reopened.goto(target)
        expect(reopened.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
        # A genuine fresh boot is not permanently disabled by that terminal link.
        host.evaluate("""()=>{const key='wv_msx_exit_v2', r=JSON.parse(localStorage.getItem(key));
                               r.at=Date.now()-6000;localStorage.setItem(key,JSON.stringify(r));}""")
        host.reload()
        still_closed=host.evaluate('simulateLaunch()')
        self.assertEqual(still_closed['headline'],'WhoVision encerrado')
        self.assertEqual(host.evaluate('hostActions'),[])
        fresh_host=context.new_page()
        fresh_host.goto(self.origin+'/msx/plugin.html')
        fresh_host.evaluate('simulateLaunch()')
        fresh_host.wait_for_function("hostActions.some(action=>action.startsWith('link:'))")
        fresh=fresh_host.evaluate("hostActions.find(action=>action.startsWith('link:')).slice(5)")
        self.assertNotEqual(fresh,target)
        reopened=context.new_page()
        reopened.goto(fresh)
        expect(reopened.locator('#catalog')).to_be_visible()
        # A webview that cannot actually close can explicitly reopen without
        # throwing away its existing MSX session or waiting for the bounce guard.
        host.evaluate("new Promise(r=>handler.handleRequest('launchAfterExit',{},r))")
        host.wait_for_function("hostActions.some(action=>action.startsWith('link:'))")
        reopened_link=host.evaluate("hostActions.find(action=>action.startsWith('link:')).slice(5)")
        self.assertNotIn(reopened_link,(target,fresh))
        explicit=context.new_page()
        explicit.goto(reopened_link)
        expect(explicit.locator('#catalog')).to_be_visible()
