"""Browser coverage for shared activation artwork and existing controls."""
import base64
import re
import unittest

import server
import test_android_cloud_ui as android
import test_tv_tizen_activation as tizen
from playwright.sync_api import expect


def assert_portal_artwork(test, page, root):
    root.get_by_role('img', name=re.compile('QR Code')).wait_for()
    image = root.get_by_role('img', name=re.compile('QR Code'))
    page.wait_for_function("()=>Array.prototype.some.call(document.images,i=>i.alt.indexOf('QR Code')===0&&i.naturalWidth>0)")
    uri = image.get_attribute('src')
    prefix = 'data:image/svg+xml;base64,'
    test.assertTrue(uri.startswith(prefix))
    test.assertEqual(uri[len(prefix):], server.pix_payload.qr_svg_base64('https://tv.whovision.online/admin'))
    test.assertIn(b'<svg', base64.b64decode(uri[len(prefix):]))
    expect(root.locator('.wvCinemaEntryClock').first).to_have_text(re.compile(r'^\d{2}:\d{2}$'))



class CinemaAndroidActivationTests(unittest.TestCase):
    setUp=android.AndroidCloudUiTests.setUp
    tearDown=android.AndroidCloudUiTests.tearDown
    page=android.AndroidCloudUiTests.page

    def test_android_reuses_native_mac_and_keeps_provider_fallback(self):
        for width,height in ((390,844),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page,url=self.page(width,height,native_mac=android.FIXED_MAC)
                page.goto(url)
                root=page.locator('#wvAndroidEntry')
                assert_portal_artwork(self,page,root)
                expect(root.locator('.wvCinemaSteps li')).to_have_count(3)
                expect(root.locator('#wvAndroidEntryMac')).to_have_text('MAC: '+android.FIXED_MAC)
                expect(root.locator('form input')).to_have_count(3)
                expect(root.locator('#pairing')).to_have_count(0)
                expect(root.get_by_role('button',name='Tentar novamente')).to_be_visible()
                expect(root.get_by_role('button',name='Senha do MAC')).to_have_count(0)
                self.assertEqual(page.evaluate('document.documentElement.scrollWidth'),width)
                page.close()


class CinemaMsxActivationTests(unittest.TestCase):
    setUp=tizen.TizenActivationTests.setUp
    tearDown=tizen.TizenActivationTests.tearDown
    prepare=tizen.TizenActivationTests.prepare

    def test_msx_legacy_remote_and_registered_mac(self):
        page,device=self.prepare(True)
        page.goto(self.origin+'/msx/cinema?from=msx')
        root=page.locator('#activation')
        expect(root.locator('#code')).to_have_text(device['mac'])
        expect(root.locator('#pairing')).to_have_text(re.compile(r'^\d{8}$'))
        assert_portal_artwork(self,page,root)
        expect(root.locator('.entrySteps li')).to_have_count(3)
        verify=root.locator('#check')
        verify.focus()
        expect(verify).to_be_focused()
        expect(root.get_by_role('button',name='Senha do MAC')).to_have_count(0)
        self.assertEqual(page.evaluate('document.documentElement.scrollTop'),0)
        page.close()


if __name__=='__main__':
    unittest.main()
