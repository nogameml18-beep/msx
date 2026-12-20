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
        self.assertIn('display:flex;flex-wrap:wrap;align-items:flex-start;gap:0',css)
        self.assertIn('height:var(--wvLegacyPosterH)',css)
        self.assertIn('padding-top:150%',css)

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
