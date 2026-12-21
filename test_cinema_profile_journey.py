"""Real authenticated presence + Chromium entry via the shared app routes."""
import json
import os
import unittest

from playwright.sync_api import expect, sync_playwright

import test_profile_presence as fixtures


class CinemaProfileJourneyTests(unittest.TestCase):
    setUp=fixtures.ProfilePresenceTests.setUp
    setup_admin=fixtures.ProfilePresenceTests.setup_admin
    authorize=fixtures.ProfilePresenceTests.authorize
    scope=fixtures.ProfilePresenceTests.scope
    post=fixtures.ProfilePresenceTests.post
    link=fixtures.ProfilePresenceTests.link
    request_presence=fixtures.ProfilePresenceTests.request_presence

    def test_conflict_choice_welcome_and_dpad_in_real_msx_and_android(self):
        host='http://127.0.0.1:'+str(self.http.server_port)
        a,b=self.authorize(self.admin),self.authorize(self.admin)
        self.link(b,a)
        self.assertEqual(self.request_presence(a,'claim')[0],200)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            for path,width,height,ua in (
                ('/msx/cinema',1280,720,'Mozilla/5.0 (Linux; Android; AFTM) Chrome/56.0 MSX'),
                ('/tv',390,844,'Mozilla/5.0 (Linux; Android 14; Pixel) Chrome/120.0 Mobile'),
            ):
                with self.subTest(path=path):
                    context=browser.new_context(viewport={'width':width,'height':height},
                                                has_touch=width<600,user_agent=ua)
                    page=context.new_page()
                    if width>=600:
                        context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate',{'rate':6})
                    entry='wv_profiles_v1:'+b['code']
                    seed={'wv_device_token':b['token'],'wv_native_token':b['token'],
                          entry:json.dumps({'selected':'principal','profiles':[
                            {'id':'principal','name':'Principal','avatar':0},
                            {'id':'filmes','name':'Cinema','avatar':2}]})}
                    native=('window.WhoVisionNative={getDeviceMac:function(){return '+json.dumps(b['mac'])+
                            ';},getPlatform:function(){return "android_mobile"}};') if width<600 else ''
                    page.add_init_script(native+'Object.entries('+json.dumps(seed)+
                                         ').forEach(function(p){localStorage.setItem(p[0],p[1])})')
                    page.route('https://image.tmdb.org/**',lambda route:route.abort())
                    page.goto(host+path)
                    picker=page.get_by_role('dialog',name='Quem está assistindo?')
                    expect(picker).to_be_visible(timeout=12000)
                    expect(picker.get_by_role('button',name='Gerenciar perfis')).to_be_visible()
                    expect(picker.get_by_text('Sessão ativa')).to_be_visible()
                    choice=picker.get_by_role('button',name='Principal',exact=True)
                    choice.focus()
                    page.keyboard.press('Enter') if width>=600 else choice.tap()
                    alert=page.get_by_role('dialog',name='Este perfil está em uso em outra TV')
                    expect(alert).to_be_visible()
                    other=alert.get_by_role('button',name='Escolher outro')
                    expect(other).to_be_focused()
                    page.keyboard.press('Enter') if width>=600 else other.tap()
                    expect(alert).to_have_count(0)
                    expect(picker).to_be_visible()
                    expect(choice).to_be_focused()
                    page.keyboard.press('Enter') if width>=600 else choice.tap()
                    expect(alert).to_be_visible()
                    accept=alert.get_by_role('button',name='Usar mesmo assim')
                    if width>=600:
                        page.keyboard.press('ArrowRight')
                        expect(accept).to_be_focused()
                        page.keyboard.press('Enter')
                    else:accept.tap()
                    expect(alert).to_have_count(0)
                    expect(picker).to_have_count(0)
                    expect(page.locator('#catalog')).to_be_visible()
                    toast=page.locator('#wvProfileWelcome')
                    expect(toast).to_have_text('Olá, Principal!',timeout=7500)
                    expect(toast).to_be_visible()
                    self.assertFalse(toast.evaluate('(e)=>e===document.activeElement'))
                    if width>=600:self.assertEqual(page.evaluate('document.scrollingElement.scrollTop'),0)
                    expect(toast).to_be_hidden(timeout=4000)
                    context.close()
            browser.close()


if __name__=='__main__':
    unittest.main()
