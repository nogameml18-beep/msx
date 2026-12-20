"""Pending MAC V3 on low-height landscape TV displays."""
import re
import unittest

from playwright.sync_api import expect
import test_tv_tizen_activation as fixtures


class CompactLinkTests(unittest.TestCase):
    setUp = fixtures.TizenActivationTests.setUp
    tearDown = fixtures.TizenActivationTests.tearDown
    prepare = fixtures.TizenActivationTests.prepare
    activate = fixtures.TizenActivationTests.activate
    assert_home = fixtures.TizenActivationTests.assert_home

    def test_layout_fits_with_identity_status_instructions_and_focus(self):
        for msx in (False, True):
            with self.subTest(msx=msx):
                page, device = self.prepare(msx)
                for width,height in [(640,360),(854,480)]:
                    with self.subTest(viewport=(width,height)):
                        page.set_viewport_size({'width':width,'height':height})
                        mac=page.locator('#code')
                        code=page.locator('#pairing')
                        status=page.locator('#state')
                        button=page.locator('#check')
                        for loc in (mac,code,status,button,page.locator('#activation .entrySteps li').last,
                                    page.locator('#wvCompactLink footer')):
                            expect(loc).to_be_visible()
                            r=loc.bounding_box()
                            self.assertGreaterEqual(r['y'],0)
                            self.assertLessEqual(r['y']+r['height'],height)
                        expect(mac).to_have_text(device['mac'])
                        expect(code).to_have_text(re.compile(r'^\d{8}$'))
                        self.assertLess(code.bounding_box()['x'],status.bounding_box()['x'])
                        self.assertEqual(page.evaluate('document.documentElement.scrollHeight'),height)
                        self.assertEqual(page.evaluate('document.documentElement.scrollWidth'),width)
                        expect(button).to_be_focused()
                # Reversible on resize, with the original fields and check node restored.
                page.evaluate('window.linkButton=document.querySelector("#check")')
                page.set_viewport_size({'width':960,'height':540})
                expect(page.locator('#wvCompactLink')).to_have_count(0)
                expect(page.locator('.wvActivationBrand')).to_be_visible()
                expect(page.locator('#check')).to_be_in_viewport(ratio=1)
                self.assertTrue(page.evaluate('linkButton===document.querySelector("#check")'))
                page.set_viewport_size({'width':640,'height':360})
                expect(page.locator('#wvCompactLink')).to_be_visible()
                self.activate(device)
                page.keyboard.press('Enter')
                self.assert_home(page)
                expect(page.locator('#wvCompactLink')).to_have_count(0)
                page.close()
