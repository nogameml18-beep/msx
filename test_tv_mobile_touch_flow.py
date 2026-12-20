"""First-touch and modal/toolbar geometry for the Android phone web surface."""
import json
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture
import test_tv_mobile_portrait as phone_fixture


class MobileTouchFlowTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home
    phone = phone_fixture.MobilePortraitTests.phone

    def test_first_tap_backdrops_and_touch_only_settings(self):
        for width,height in ((360,800),(390,844)):
            with self.subTest(viewport=(width,height)):
                page=self.phone((width,height))
                page.goto(self.origin+'/tv')
                hero=page.locator('.homeHero')
                expect(hero).to_be_visible()
                button=page.locator('#wvMobileBack')
                expect(button).to_be_hidden()
                # A single real touch opens details, not a TV hover/preview.
                hero.locator('.heroInfoButton').tap()
                detail=page.locator('#detail')
                expect(detail).to_be_visible()
                self.assert_back_target(button,width,height)
                expect(detail.locator('#wvMobileBack')).to_be_visible()
                # The fixed top action stays above the panel, without
                # consuming the bottom-navigation exclusion of the overlay.
                back_box=button.bounding_box()
                panel=detail.locator('.detailCinema').bounding_box()
                nav=page.locator('#mobileNav').bounding_box()
                self.assertLessEqual(back_box['y']+back_box['height'],panel['y'])
                self.assertLessEqual(panel['y']+panel['height'],nav['y'])
                detail.locator('#detailTitle').tap()
                expect(detail).to_be_visible()
                self.tap_backdrop(page,detail,width)
                expect(detail).to_be_hidden()
                expect(button).to_be_hidden()
                page.locator('#searchShortcut').tap()
                expect(page.locator('#search')).to_be_focused()
                self.assert_back_target(button,width,height)
                button.tap()
                expect(page.locator('#search')).to_be_hidden()
                page.locator('#profileShortcut').tap()
                expect(page.locator('.profileScreen h1')).to_be_visible()
                expect(page.locator('.profileScreen .wvLayoutPreference')).to_be_hidden()
                self.assert_back_target(button,width,height)
                button.tap()
                expect(hero).to_be_visible()
                page.locator('#settingsShortcut').tap()
                settings=page.locator('.settingsScreen')
                expect(settings).to_be_visible()
                expect(settings.get_by_role('button',name='Modo da tela',exact=False)).to_have_count(0)
                expect(settings.locator('#wvPerformanceMode')).to_be_hidden()
                player=settings.locator('#wvPlayerSettings')
                expect(player).to_be_visible()
                # Simulate the Android activity injecting its own settings item:
                # unrelated controls, including OTA, must not be filtered out.
                settings.evaluate("""e=>{
                  const section=[...e.querySelectorAll('.settingsSection')]
                    .find(s=>s.querySelector('h3').textContent==='Aplicativo');
                  const b=document.createElement('button');
                  b.textContent='Buscar atualizações';section.appendChild(b)
                }""")
                expect(settings.get_by_role('button',name='Buscar atualizações')).to_be_visible()
                player.tap()
                dialog=page.locator('#settingsModal')
                expect(dialog).to_be_visible()
                self.assert_back_target(button,width,height)
                expect(dialog.locator('#wvMobileBack')).to_be_visible()
                dialog.get_by_role('heading',name='Player e buffer').tap()
                expect(dialog).to_be_visible()
                self.tap_backdrop(page,dialog,width)
                expect(dialog).to_be_hidden()
                expect(settings).to_be_visible()
                self.assert_back_target(button,width,height)
                # No forced D-pad handling, but Tab remains ordinary keyboard use.
                player.focus()
                page.evaluate("""window.addEventListener('keydown',
                  e=>{if(e.key==='ArrowRight')window.wvArrowPrevented=e.defaultPrevented},{once:true})""")
                page.keyboard.press('ArrowRight')
                self.assertFalse(page.evaluate('window.wvArrowPrevented'))
                expect(player).to_be_focused()
                expect(player).to_have_css('outline-style','none')
                page.keyboard.press('Tab')
                self.assertTrue(page.evaluate("document.body.classList.contains('wvTouchKeyboard')"))
                button.tap()
                expect(hero).to_be_visible()
                expect(button).to_be_hidden()
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
                page.close()

    def assert_back_target(self, locator, width, height):
        expect(locator).to_be_visible()
        expect(locator).to_have_accessible_name('Voltar')
        box=locator.bounding_box()
        self.assertGreaterEqual(box['width'],44)
        self.assertGreaterEqual(box['height'],44)
        self.assertTrue(0<=box['x'] and 0<=box['y'] and box['x']+box['width']<=width and box['y']+box['height']<=height,box)

    def tap_backdrop(self,page,layer,width):
        box=layer.bounding_box()
        point={'x':width-2,'y':max(2,box['y']+2)}
        self.assertTrue(layer.evaluate('(node,p)=>document.elementFromPoint(p.x,p.y)===node',point))
        page.touchscreen.tap(point['x'],point['y'])

    def test_720p_and_1080p_keep_tv_dpad_and_settings(self):
        token=json.dumps(self.device['token'])
        for path,ua,key in (('/tv?from=msx','SMART-TV Tizen MSX','wv_native_token'),
                            ('/tv','Mozilla/5.0 Android TV Chrome/120.0.0.0','wv_device_token')):
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(path=path,viewport=(width,height)):
                    page=self.open_page(user_agent=ua)
                    page.set_viewport_size({'width':width,'height':height})
                    page.add_init_script(f'localStorage.setItem({json.dumps(key)},{token})')
                    page.goto(self.origin+path)
                    self.home(page)
                    page.locator('#topNav [data-nav=home]').focus()
                    page.keyboard.press('ArrowDown')
                    hero_control=page.locator('.homeHero .heroActions .primary')
                    expect(hero_control).to_have_attribute('data-tv-focus','true')
                    self.assertTrue(hero_control.evaluate('''node=>{
                      const owner=document.activeElement;
                      return owner===node||(owner===node.closest('.stage')&&node.id&&
                        owner.getAttribute('aria-activedescendant')===node.id);
                    }'''))
                    page.locator('#settingsShortcut').click()
                    settings=page.locator('.settingsScreen')
                    expect(settings.get_by_role('button',name='Modo da tela',exact=False)).to_be_visible()
                    expect(settings.locator('#wvPerformanceMode')).to_be_visible()
                    expect(page.locator('#wvMobileBack')).to_have_count(0)
                    page.close()
