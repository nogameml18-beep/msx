"""The shared TV startup asks for a profile before revealing the Home."""
import json
import time
import unittest

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class ProfileEntryTests(unittest.TestCase):
    auto_profile = False
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    checkpoint = fixture.HomeTvProfileCacheTests.checkpoint

    def test_saved_session_waits_for_profile_on_both_routes(self):
        for path in ('/tv', '/tv?from=msx'):
            for width, height in ((960, 540), (1280, 720), (1920, 1080)):
                with self.subTest(path=path, width=width):
                    page = self.open_page(user_agent='SMART-TV Tizen MSX' if 'from=msx' in path else
                                          'Mozilla/5.0 (Linux; Android 12; Android TV) Chrome/120.0.0.0')
                    page.set_viewport_size({'width': width, 'height': height})
                    token = json.dumps(self.device['token'])
                    page.add_init_script(f'''localStorage.setItem('wv_native_token',{token});
                        localStorage.setItem('wv_device_token',{token});
                        localStorage.setItem('wv_profiles_v1:{self.device["code"]}',
                            JSON.stringify({{selected:"principal",profiles:[
                            {{id:"principal",name:"Principal",avatar:0}},
                            {{id:"second",name:"Família",avatar:1}}]}}));''')
                    if width != 1280:
                        page.add_init_script("localStorage.setItem('wv_performance_mode_v1','1')")
                    held = []
                    page.route('**/api/device/status?*', lambda r: held.append(r) if not held else r.continue_())
                    page.goto(self.origin + path, wait_until='domcontentloaded')
                    expect(page.locator('#entryChecking')).to_be_visible()
                    expect(page.locator('#entryChecking')).to_contain_text('Preparando sua experiência')
                    self.assertEqual(page.locator('#entryChecking .wvHomePreloadFill').evaluate(
                        'el=>getComputedStyle(el).animationName'), 'wvBootProgress' if width==1280 else 'none')
                    page.wait_for_function("document.querySelector('#catalog').classList.contains('hidden')")
                    while not held:
                        page.wait_for_timeout(10)
                    held[0].continue_()
                    gate = page.locator('#wvEntryProfiles')
                    expect(gate.get_by_role('heading', name='Quem está assistindo?')).to_be_visible()
                    first = gate.get_by_role('button', name='Principal')
                    expect(first).to_be_focused()
                    self.assertTrue(first.evaluate('''el=>{
                       const css=getComputedStyle(el), r=el.getBoundingClientRect();
                       return css.outlineColor==='rgb(255, 255, 255)' && parseFloat(css.outlineWidth)>=3
                           && css.visibility==='visible' && r.left>=6 && r.right<=innerWidth-6;
                    }'''))
                    expect(page.locator('.homeRankings .rankRail')).to_have_count(2)
                    page.wait_for_function("""() => document.querySelector('#wvHomePreload .wvHomePreloadFill')
                        .style.transform === 'scaleX(1)'""")
                    page.evaluate("""() => {
                        window.initialRails=[...document.querySelectorAll('.homeRankings .rankRail')];
                    }""")
                    expect(page.locator('#catalog')).to_have_attribute('inert', '')
                    page.keyboard.press('ArrowRight')
                    expect(gate.get_by_role('button', name='Família')).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(gate).to_have_count(0)
                    expect(page.locator('#wvHomePreload')).to_have_count(0, timeout=800)
                    expect(page.locator('.homeHero h1')).to_have_text('Aurora')
                    expect(page.locator('.wvHomeLoading')).to_have_count(0)
                    expect(page.locator('#profileShortcut')).to_have_attribute('title', 'Família')
                    expect(page.locator('.wvHomeLaunchFocus')).to_be_focused()
                    self.assertTrue(page.evaluate('''() => [...document.querySelectorAll('.homeRankings .rankRail')]
                        .every((rail,i)=>rail===window.initialRails[i])'''))
                    expect(page.locator('#play')).to_be_hidden()
                    page.close()

    def test_mac_verification_stops_at_profile_before_opening_home(self):
        for path in ('/tv', '/tv?from=msx'):
            with self.subTest(path=path):
                page = self.open_page()
                token = json.dumps(self.device['token'])
                page.add_init_script(f"localStorage.setItem('wv_native_token',{token});"
                                     f"localStorage.setItem('wv_device_token',{token});")
                with server.connect() as db:
                    db.execute('UPDATE devices SET expires=0 WHERE code=?', (self.device['code'],))
                page.goto(self.origin + path)
                expect(page.locator('#activation')).to_be_visible()
                with server.connect() as db:
                    db.execute('UPDATE devices SET expires=? WHERE code=?',
                               (int(time.time()) + 30 * 86400, self.device['code']))
                page.locator('#check').click()
                profile = page.locator('#wvEntryProfiles').get_by_role('button', name='Principal')
                expect(profile).to_be_focused()
                page.keyboard.press('Enter')
                expect(page.locator('.homeHero h1')).to_have_text('Aurora')
                expect(page.locator('.wvHomeLaunchFocus')).to_be_focused()
                page.close()
