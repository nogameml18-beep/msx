"""The universal TV remote is shared; the phone keyboard is still native."""
import json
import re
import subprocess
import unittest

from playwright.sync_api import expect, sync_playwright

import server
import test_tv_home_profile_cache as fixture
import test_tv_live_controls as live_fixture


class UniversalRemoteKeysTests(unittest.TestCase):
    def test_named_and_numeric_back_media_and_vendor_constants(self):
        html=server.ASSETS['msx-tv.html']
        begin=html.index('var wvKeyNames=');end=html.index('var liveExtendedCache=',begin)
        back=re.search(r'^function cinemaBackKey\(.*$',html,re.M).group(0)
        clock=html[html.index('function wvWebVodPosition('):html.index('function wvWebVodManifest(')]
        js=html[begin:end]+back+'\n'+clock+'''
        const assert=require('node:assert/strict');
        const window={KeyEvent:{VK_BACK:900,VK_LEFT:901,VK_PLAY:902},VK_ENTER:903};
        const code=c=>({key:'Unidentified',keyCode:c});
        for(const n of [4,27,166,461,10009,900])assert.equal(cinemaBackKey(code(n)),true);
        const input={tagName:'INPUT'};
        assert.equal(cinemaBackKey({...code(8),target:input}),false);
        assert.equal(cinemaBackKey({...code(8),target:{tagName:'DIV',isContentEditable:true}}),false);
        assert.equal(cinemaBackKey(code(8)),true);
        assert.equal(cinemaBackKey({...code(461),key:'Backspace',target:input}),true);
        const expected={13:'Enter',37:'ArrowLeft',38:'ArrowUp',39:'ArrowRight',40:'ArrowDown',
          19:'MediaPause',179:'MediaPlayPause',412:'MediaRewind',413:'MediaStop',415:'MediaPlay',
          417:'MediaFastForward',427:'ChannelUp',428:'ChannelDown',10252:'MediaPlayPause',
          901:'ArrowLeft',902:'MediaPlay',903:'Enter'};
        for(const [key,value] of Object.entries(expected))assert.equal(normalizedRemoteKey(code(+key)),value);
        let calls=[],active=true,playing=true,liveUnifiedView=null;
        const video={paused:false,currentTime:25,pause(){this.paused=true;calls.push('pause')},
          play(){this.paused=false;calls.push('play');return Promise.resolve()}};
        const $=id=>id==='video'?video:id==='back'?{click(){calls.push('back')}}:
          {classList:{contains:()=>true}};
        const wakeCinema=()=>{},transportSeekable=()=>true,seekTransport=n=>{calls.push(n);return true};
        for(const n of [19,415,10252,412,417,413])assert.equal(wvRemoteTransport({},normalizedRemoteKey(code(n))),true);
        assert.deepEqual(calls,['pause','play','pause',15,35,'back']);
        video._wvWebVod={offset:240,duration:7200};
        assert.equal(wvRemoteTransport({},'MediaFastForward'),true);
        assert.equal(calls[calls.length-1],275);
        assert.equal(wvRemoteTransport({target:input},'MediaPlay'),false);
        '''
        result=subprocess.run(['node','-e',js],text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)


class UniversalMagicRemoteTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    home=fixture.HomeTvProfileCacheTests.home

    def test_lg_pointer_and_wheel_preserve_dpad_anchor_but_click_still_works(self):
        page=self.open_page(user_agent='Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/53.0.2785.34 Safari/537.36')
        self.addCleanup(page.close)
        token=json.dumps(self.device['token'])
        page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        hero=page.locator('.homeHero .heroActions .primary')
        hero.focus()
        page.keyboard.press('ArrowDown')
        first=page.locator('.wvPivotTrack .tile').first
        expect(first).to_have_attribute('data-tv-focus','true')
        marker=page.evaluate("document.activeElement.getAttribute('aria-activedescendant')")
        self.assertTrue(marker)
        result=page.evaluate("""()=>{
          var cover=document.querySelector('.wvPivotTrack .tile .poster'),
             rail=document.querySelector('.wvPivotTrack'),previous=rail.style.transform;
          cover.dispatchEvent(new PointerEvent('pointermove',{bubbles:true}));
          var wheel=new WheelEvent('wheel',{bubbles:true,cancelable:true,deltaY:100});
          cover.dispatchEvent(wheel);
          var blank=new PointerEvent('pointerdown',{button:0,bubbles:true,cancelable:true,isPrimary:true});
          rail.dispatchEvent(blank);
          return {wheel:wheel.defaultPrevented,blank:blank.defaultPrevented,
           owner:document.activeElement.getAttribute('aria-activedescendant'),same:rail.style.transform===previous};
        }""")
        self.assertEqual(result,dict(wheel=True,blank=True,owner=marker,same=True))
        page.keyboard.press('ArrowRight')
        second=page.locator('.wvPivotTrack .tile').nth(1)
        expect(second).to_have_attribute('data-tv-focus','true')
        second.click()
        expect(page.locator('#detail')).to_be_visible()
        page.evaluate("""document.activeElement.dispatchEvent(new KeyboardEvent('keydown',
            {key:'Unidentified',keyCode:461,which:461,bubbles:true,cancelable:true}))""")
        expect(page.locator('#detail')).to_be_hidden()

    def test_matrix_selects_existing_tv_focus_policy_without_out_of_scope_ua(self):
        for ua in ('Tizen 2.3','Web0S Chrome/53.0','Android TV Android 4.4','Vewd 4.0',
                   'TP Vision Smart TV Alliance','Foxxum','HbbTV/1.5','AFTM Fire TV'):
            with self.subTest(ua=ua):
                page=self.open_page(user_agent=ua)
                try:
                    token=json.dumps(self.device['token'])
                    page.add_init_script(f'localStorage.setItem("wv_device_token",{token});')
                    page.goto(self.origin+'/tv')
                    self.home(page)
                    page.locator('.homeHero .heroActions .primary').focus()
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('.wvPivotTrack .tile').first).to_have_attribute('data-tv-focus','true')
                    self.assertTrue(page.evaluate("!!document.activeElement.getAttribute('aria-activedescendant')"))
                finally:
                    page.close()

class UniversalChannelKeysTests(unittest.TestCase):
    setUp=live_fixture.LiveTvControlsTests.setUp
    start_http=live_fixture.LiveTvControlsTests.start_http
    exchange=live_fixture.LiveTvControlsTests.exchange
    post=live_fixture.LiveTvControlsTests.post
    configure_live=live_fixture.LiveTvControlsTests.configure_live
    launch=live_fixture.LiveTvControlsTests.launch
    live_page=live_fixture.LiveTvControlsTests.live_page
    decoded=live_fixture.LiveTvControlsTests.decoded

    def test_numeric_channel_keys_tune_shared_https_player_in_preview_and_fullscreen(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser=self.launch(pw)
            page=self.live_page(browser,1280,720)
            try:
                buttons=page.locator('.liveCinema .channelButton')
                for code,index in ((427,1),(428,0)):
                    page.evaluate("""n=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',
                        {key:'Unidentified',keyCode:n,which:n,bubbles:true,cancelable:true}))""",code)
                    expect(buttons.nth(index)).to_have_attribute('aria-pressed','true')
                    self.decoded(page,'#play.wvLiveDocked #video')
                buttons.first.focus()
                page.keyboard.press('Enter')
                self.decoded(page,'#play:not(.wvLiveDocked) #video')
                page.evaluate("""document.activeElement.dispatchEvent(new KeyboardEvent('keydown',
                       {key:'Unidentified',keyCode:427,which:427,bubbles:true,cancelable:true}))""")
                expect(page.locator('#playTitle')).to_have_text(re.compile(r'Canal 02'))
                self.decoded(page,'#play:not(.wvLiveDocked) #video')
            finally:
                page.close()
                browser.close()
