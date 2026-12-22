"""PIN protects live station selection in TV and Android touch UI using the real API."""
import json
import re
import subprocess
import unittest
from unittest.mock import patch
from playwright.sync_api import expect, sync_playwright
from tv_browser_test_setup import select_startup_profile
import server
import test_parental_protection_integration as fixture


class ParentalLiveBrowserTests(unittest.TestCase):
    setUp=fixture.ParentalProtectionIntegrationTests.setUp
    start_http=fixture.ParentalProtectionIntegrationTests.start_http
    exchange=fixture.ParentalProtectionIntegrationTests.exchange
    post=fixture.ParentalProtectionIntegrationTests.post
    prepare=fixture.ParentalProtectionIntegrationTests.prepare
    operation=fixture.ParentalProtectionIntegrationTests.operation

    def test_live_category_requires_pin_and_real_play_grant(self):
        self.prepare()
        self.assertEqual(self.operation('setup',pin='7138')[0],200)
        self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=12',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','10',
                        '-c:v','libx264','-preset','ultrafast','-c:a','aac','-g','12',
                        '-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=__import__('os').environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            for mobile in (False,True):
                with self.subTest(mobile=mobile):
                    size=(360,800) if mobile else (1280,720)
                    ua=('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36'
                        if mobile else 'SMART-TV Tizen MSX')
                    page=browser.new_page(ignore_https_errors=True,viewport=dict(zip(('width','height'),size)),has_touch=mobile,is_mobile=mobile,user_agent=ua)
                    select_startup_profile(page)
                    token=json.dumps(self.token)
                    page.add_init_script(f"localStorage.setItem('wv_native_token',{token});localStorage.setItem('wv_device_token',{token})")
                    page.set_default_timeout(10000)
                    page.goto(origin+('/tv' if mobile else '/msx/cinema'))
                    page.locator(('#mobileNav' if mobile else '#topNav')+' [data-nav=live]').click()
                    grid=page.locator('.liveCinema')
                    expect(grid.locator('.channelButton').filter(has_text='Canal seguro')).to_be_visible()
                    expect(grid.locator('.channelButton').filter(has_text='Canal restrito')).to_have_count(0)
                    if mobile:
                        grid.locator('.wvLivePhoneFilters button').first.click()
                        category=page.get_by_role('dialog',name='Categorias de canais').get_by_role('button',name=re.compile('Adultos'))
                    else:
                        category=grid.locator('.liveCategories .categoryButton').filter(has_text='Adultos')
                    expect(category).to_be_visible()
                    category.click()
                    modal=page.locator('#settingsModal')
                    expect(modal.get_by_role('heading',name='Conteúdo protegido')).to_be_visible()
                    expect(grid.locator('.channelButton').filter(has_text='Canal restrito')).to_have_count(0)
                    self.assertTrue(modal.locator('.wvPinKeys button').evaluate_all('buttons=>buttons.every(b=>{const r=b.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1})'))
                    for n in '7138':
                        modal.get_by_role('button',name='Número '+n,exact=True).click()
                    # A real server authorization is emitted after the PIN.
                    with page.expect_request(lambda req:req.url.endswith('/api/device/catalog/play') and
                             req.post_data_json.get('seq')==2,timeout=16000) as pending:
                        modal.get_by_role('button',name='Confirmar',exact=True).click()
                        restricted=grid.locator('.channelButton').filter(has_text='Canal restrito')
                        expect(restricted).to_be_visible()
                        restricted.click()
                    response=pending.value.response()
                    self.assertIsNotNone(response)
                    self.assertEqual(response.status,200)
                    page.wait_for_function("()=>{var v=document.querySelector('#video');return v&&v.videoWidth>0&&v.videoHeight>0&&v.currentTime>0.05}",timeout=12000)
                    body=pending.value.post_data_json
                    self.assertIsInstance(body.get('parental_grant'),str)
                    self.assertNotIn('7138',json.dumps(body))
                    self.assertFalse(page.evaluate("()=>Object.keys(localStorage).some(k=>/parental_grant|7138/.test(k+' '+localStorage.getItem(k)))"))
                    page.close()
            browser.close()

if __name__=='__main__':unittest.main()
