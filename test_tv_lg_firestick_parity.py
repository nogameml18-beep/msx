"""One HTML entry, capability fallbacks and identical TV controls."""
import json
import re
import subprocess
import unittest
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

import server
import test_tv_home_profile_cache as fixture
import test_tv_live_controls as live_fixture
from tv_browser_test_setup import select_startup_profile
from test_tv_webos_legacy_css import emulate_legacy_css

FIRE = 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F; wv) AppleWebKit/537.36 Chrome/53.0.0.0 Safari/537.36'
LG = 'Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 Chrome/53.0.2785.34 Safari/537.36 WebAppManager'


class LgFireStickParityTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_identical_served_html_on_both_tv_hosts_and_modes(self):
        for path in ('/tv','/tv?from=msx'):
            results=[]
            for ua in (LG,FIRE):
                with urlopen(Request(self.origin+path,headers={'User-Agent':ua})) as response:
                    self.assertEqual(response.status,200)
                    self.assertIn('no-cache',response.headers['Cache-Control'])
                    results.append(response.read())
            self.assertEqual(results[0],results[1])
            self.assertIn(b'id="topNav"',results[0])

    def test_same_home_geometry_catalog_menu_and_remote_on_emulated_chromium_53(self):
        for size in ((960,540),(1280,720),(1920,1080)):
            views=[]
            for ua in (LG,FIRE):
                with self.subTest(viewport=size, ua=ua):
                    page = self.open_page(user_agent=ua)
                    try:
                        page.set_viewport_size(dict(width=size[0],height=size[1]))
                        page.add_init_script('''var support=CSS.supports.bind(CSS);CSS.supports=function(key,value){
                          if(key==='display'&&value==='grid')return false;return support(key,value)
                        };window.IntersectionObserver=undefined;window.ResizeObserver=undefined;
                        window.AbortController=undefined;HTMLImageElement.prototype.decode=undefined;''')
                        token=json.dumps(self.device['token'])
                        page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
                        def legacy(route):
                            response=route.fetch()
                            route.fulfill(response=response,body=emulate_legacy_css(response.text(),53))
                        page.route(self.origin+'/tv?from=msx',legacy)
                        page.goto(self.origin+'/tv?from=msx')
                        expect(page.locator('body')).to_have_class(re.compile(r'\blayout-modern\b'))
                        self.home(page)
                        first=page.locator('.homeRankings .rankRail').first
                        first.locator('.tile').first.focus()
                        page.keyboard.press('ArrowRight')
                        expect(first.locator('.tile').nth(1)).to_have_attribute('data-tv-focus','true')
                        views.append(page.evaluate("""()=>{
                          const rect=s=>{const r=document.querySelector(s).getBoundingClientRect();return [r.width,r.height]};
                          const a=document.querySelector('.rankRail .tile[data-tv-focus] .poster');
                          const title=document.querySelector('.rankRail .tile .name');
                          return {hero:rect('.homeHero'),poster:rect('.rankRail .tile .poster'),
                            nav:[...document.querySelectorAll('#topNav button')].map(n=>n.textContent),
                            focus:a?getComputedStyle(a).outlineWidth:'', title:getComputedStyle(title).textOverflow};
                        }"""))
                        self.assertEqual(views[-1]['title'],'ellipsis')
                        self.assertTrue(views[-1]['focus'] in ('3px','4px'),views[-1])
                        page.locator('#topNav [data-nav=movie]').click()
                        expect(page.locator('.wvVodCatalog[data-kind=movie]')).to_be_visible()
                        # webOS Return is keyCode 461 even when no named key is delivered.
                        page.evaluate("""document.dispatchEvent(new KeyboardEvent('keydown',
                           {key:'Unidentified',keyCode:461,which:461,bubbles:true,cancelable:true}))""")
                        expect(page.locator('.wvVodCatalog')).to_be_visible() # first Back restores its menu
                    finally:
                        page.close()
            self.assertEqual(views[0],views[1])

    def test_served_styles_keep_portable_geometry_and_no_unsafe_legacy_declarations(self):
        css='\n'.join(re.findall(r'<style>(.*?)</style>',server.ASSETS['msx-tv.html'],re.S))
        self.assertNotRegex(css,r'(?:^|[;{])\s*(?:inset|translate|content-visibility|contain-intrinsic-size)\s*:')
        self.assertNotRegex(css,r'color-mix\(|:has\(|rgb\([^,;)]+/')
        self.assertNotRegex(css,r'(?<![\w-])(?:clamp|min|max)\(|aspect-ratio|:(?:is|where)\(|\d(?:dvh|svh|lvh|cqw|cqh)\b')
        self.assertNotRegex(css,r'(?:^|[;{])\s*(?:(?:row|column)-)?gap\s*:|padding-top:\s*150%')
        self.assertNotRegex(css,r'display:flex[^{}]*grid-(?:row-|column-)?gap:')
        self.assertIn('height:198px;min-height:198px;max-height:198px',css)

    def test_msx_start_launches_directly_and_preserves_versioned_plugin(self):
        for path in ('/msx/start.json', '/tv'):
            with urlopen(Request(self.origin+path,headers={'User-Agent':LG})) as response:
                if path.endswith('.json'):
                    # start: cache curto, sem no-store/Pragma.
                    self.assertEqual(response.headers['Cache-Control'],
                                     'private, max-age=60, must-revalidate')
                    self.assertIsNone(response.headers['Pragma'])
                    start=json.load(response)
                else:
                    self.assertEqual(response.headers['Cache-Control'],'no-store, no-cache, must-revalidate, max-age=0')
                    self.assertEqual(response.headers['Pragma'],'no-cache')
        self.assertEqual(set(start),{'name','version','parameter'})
        self.assertRegex(server.MSX_CINEMA_ENTRY,r'^/msx/cinema\?v=[a-f0-9]{10}&from=msx$')
        self.assertEqual(start['parameter'],'content:'+self.origin+'/msx/launch.json')
        self.assertIn("wvModernHost()?'"+server.MSX_CINEMA_ENTRY+"'",server.ASSETS['plugin.html'])

    def test_home_poster_survives_image_error_and_reports_real_size_in_settings(self):
        page = self.open_page(user_agent=LG)
        page.set_viewport_size(dict(width=1280, height=720))
        page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        page.goto(self.origin+server.MSX_CINEMA_ENTRY)
        self.home(page)
        page.wait_for_function("""()=>{
          const img=document.querySelector('.wvPivotTrack .poster img');
          return img && img.complete && img.naturalWidth>0
        }""")
        expect(page.locator('.wvBuildInfo')).to_have_count(0)
        sizes = page.evaluate("""()=>{
          const card=document.querySelector('.wvPivotTrack .tile');
          const poster=card.querySelector('.poster'), badge=card.querySelector('.rank');
          const title=card.querySelector('.name'), img=poster.querySelector('img');
          title.textContent='Vingadores: Guerra Infinita (2018)';
          const r=poster.getBoundingClientRect(), b=badge.getBoundingClientRect();
          return [r.width,r.height,b.right-r.left,b.bottom-r.bottom,
            title.scrollHeight>title.clientHeight||title.scrollWidth>title.clientWidth,title.clientWidth<=card.clientWidth,
            img.getAttribute('loading'),img.hasAttribute('decoding'),img.hasAttribute('crossorigin')]
        }""")
        self.assertAlmostEqual(sizes[0]/sizes[1],2/3,delta=.025)
        self.assertLessEqual(sizes[2],1)  # Independent number is beside the poster.
        self.assertLessEqual(abs(sizes[3]),2)
        self.assertEqual(sizes[4:],[True,True,'eager',False,False])
        page.locator('#settingsShortcut').click()
        expect(page.locator('.settingsScreen .wvBuildInfo')).to_have_text(
            re.compile(r'lg-css-v2-[a-f0-9]{10} · Chrome/53 · Capa: '+str(round(sizes[0]))+'x'+str(round(sizes[1]))+r'px · Carregadas: [1-9]\d*'))

        page.route('https://image.tmdb.org/**',lambda route:route.fulfill(status=404))
        page.reload()
        failed=page.locator('.wvPivotTrack .tile .poster').first
        expect(failed).to_be_visible()
        # The image slot may remain hidden while the shared artwork manager
        # recycles it. No active or visible image may survive a terminal miss.
        expect(failed.locator('img[src]')).to_have_count(0)
        expect(failed.locator('img:visible')).to_have_count(0)
        expect(failed.locator('.wvCoverPlaceholder')).to_be_visible()
        expect(failed.locator('.wvCoverPlaceholder.wvCoverMissing .wvMissingBrand')).to_have_text('WhoVision', timeout=12000)
        self.assertAlmostEqual(failed.bounding_box()['height'],sizes[1],delta=1)

    def test_hardware_key_mapping_and_transport_do_not_require_newer_apis(self):
        html=server.ASSETS['msx-tv.html']
        begin=html.index('// Shared numeric and named keys');end=html.index('var liveExtendedCache=',begin)
        js=html[begin:end]+'''
          const assert=require('node:assert/strict');
          let calls=[],playing=true,active=true,liveUnifiedView=null;
          const window={};function wakeCinema(){}
          const video={paused:false,pause(){this.paused=true;calls.push('pause')},play(){this.paused=false;calls.push('play');return Promise.resolve()}};
          const $=id=>id==='video'?video:{classList:{contains(){return true}},click(){calls.push('back')}};
          const key=code=>normalizedRemoteKey({key:'Unidentified',keyCode:code});
          assert.deepEqual([8,13,27,37,38,39,40,461].map(key),['Backspace','Enter','Escape','ArrowLeft','ArrowUp','ArrowRight','ArrowDown','BrowserBack']);
          wvRemoteTransport({},key(19));wvRemoteTransport({},key(415));wvRemoteTransport({},key(179));
          wvRemoteTransport({},key(413));wvRemoteTransport({repeat:true},key(415));
          assert.equal(wvRemoteTransport({target:{tagName:'INPUT'}},key(415)),false);
          assert.deepEqual(calls,['pause','play','pause','back']);
        '''
        result=subprocess.run(['node','-e',js],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

# Reuse the production HTTPS test harness and a real generated TS stream.
# This verifies actual decoded frames, not a stub <video> or provider account.
class LgFireStickPlaybackTests(unittest.TestCase):
    setUp = live_fixture.LiveTvControlsTests.setUp
    start_http = live_fixture.LiveTvControlsTests.start_http
    exchange = live_fixture.LiveTvControlsTests.exchange
    post = live_fixture.LiveTvControlsTests.post
    configure_live = live_fixture.LiveTvControlsTests.configure_live
    launch = live_fixture.LiveTvControlsTests.launch
    decoded = live_fixture.LiveTvControlsTests.decoded

    def test_https_preview_fullscreen_and_media_keys_on_both_platforms(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser=self.launch(pw)
            for ua in (LG,FIRE):
                with self.subTest(ua=ua):
                    page=browser.new_page(ignore_https_errors=True,user_agent=ua,
                                          viewport={'width':1280,'height':720})
                    try:
                        select_startup_profile(page)
                        page.set_default_timeout(8000)
                        page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.token)+')')
                        page.add_init_script('''window.AbortController=undefined;window.ResizeObserver=undefined;
                          HTMLImageElement.prototype.decode=undefined;''')
                        path=self.tv_origin+'/tv?from=msx'
                        def legacy(route):
                            response=route.fetch()
                            route.fulfill(response=response,body=emulate_legacy_css(response.text(),53))
                        page.route(path,legacy)
                        page.goto(path)
                        page.locator('#topNav [data-nav=live]').click()
                        self.decoded(page,'#play.wvLiveDocked #video')
                        page.locator('.liveCinema .channelButton').first.focus()
                        page.keyboard.press('Enter')
                        self.decoded(page,'#play:not(.wvLiveDocked) #video')
                        expect(page.locator('video')).to_have_count(1)
                        for code,expected in ((19,True),(415,False)):
                            page.evaluate("code=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Unidentified',keyCode:code,which:code,bubbles:true,cancelable:true}))",code)
                            page.wait_for_function('paused=>document.getElementById("video").paused===paused',arg=expected)
                        page.evaluate("""document.body.dispatchEvent(new KeyboardEvent('keydown',
                           {key:'Unidentified',keyCode:413,which:413,bubbles:true,cancelable:true}))""")
                        self.decoded(page,'#play.wvLiveDocked #video')
                    finally:
                        page.close()
            browser.close()
