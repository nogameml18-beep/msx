"""Capability selection and D-pad integration through the actual MSX HTML route."""
import json
import unittest
from playwright.sync_api import expect
import test_tv_home_profile_cache as fixture


def assert_action_contrast(test, locator):
    rgb = locator.evaluate("""b=>{
        const s=getComputedStyle(b),r=b.getBoundingClientRect();
        return [s.color,s.backgroundColor,s.backgroundImage,s.opacity,s.outlineStyle,
            parseFloat(s.outlineWidth),r.width,r.height]
    }""")
    thumb = lambda n: n/12.92 if n<=.04045 else ((n+.055)/1.055)**2.4
    def luminance(color):
        # Computed sRGB values, not hand-picked design swatches. The
        # surface must be fully opaque with no gradient/image blend.
        test.assertTrue(color.startswith('rgb('), color)
        return sum(k*thumb(int(c)/255) for c,k in zip(color[4:-1].split(', '),(.2126,.7152,.0722)))
    fg,bg = sorted([luminance(rgb[0]),luminance(rgb[1])])
    test.assertGreaterEqual((bg+.05)/(fg+.05),7,rgb)
    test.assertEqual(rgb[2:4],['none','1'])
    test.assertGreater(rgb[6]*rgb[7],0)
    return rgb[4:6]


class MsxEntryLayoutTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def entry(self, ua, width=1280, height=720, *, mode='auto', script='', authorized=False,
              reduced_motion='no-preference'):
        ctx = self.browser.new_context(user_agent=ua, viewport={'width':width,'height':height},
                                       reduced_motion=reduced_motion)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        device = page.request.post(self.origin+'/api/device/register', data={}).json()
        page.add_init_script(f"""
          sessionStorage.setItem('wv_opening_animation_20261224','1');
          localStorage.setItem('wv_native_token',{json.dumps(device['token'])});
          if({json.dumps(mode)}===null)localStorage.removeItem('whovision_layout_mode');
          else localStorage.setItem('whovision_layout_mode',{json.dumps(mode)});
          Object.defineProperty(navigator,'hardwareConcurrency',{{value:8,configurable:true}});
          Object.defineProperty(navigator,'deviceMemory',{{value:4,configurable:true}});
          {script}
        """)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        if authorized:
            def status(route):
                data = route.fetch().json()
                data.update(status='active', provider_login=True, catalog_v3=False)
                route.fulfill(json=data)
            page.route('**/api/device/status?*', status)
        page.goto(self.origin+'/tv?from=msx')
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#code')).to_have_text(device['mac'])
        status_data=page.request.post(self.origin+'/api/device/status',data={'token':device['token']}).json()
        expect(page.locator('#pairing')).to_have_text(status_data['pairing_pin'])
        expect(page.locator('#check')).to_be_focused()
        self.assertFalse(errors, errors)
        return page

    def test_auto_capability_fallbacks(self):
        modern_ua = 'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) Chrome/87.0'
        scenarios = [
            (modern_ua, '', 'no-preference', 'modern'),
            ('Mozilla/5.0 (webOS; SmartTV) Chrome/94.0', '', 'no-preference', 'modern'),
            ('Mozilla/5.0 (Android 11; TV; wv) Chrome/96.0', '', 'no-preference', 'modern'),
            (modern_ua.replace('6.0','5.0'), '', 'no-preference', 'modern'),
            (modern_ua.replace('6.0','2.0'), '', 'no-preference', 'classic'),
            ('Mozilla/5.0 (Web0S; SmartTV) Chrome/79.0', '', 'no-preference', 'modern'),
            ('Mozilla/5.0 (Web0S; SmartTV) Chrome/53.0', '', 'no-preference', 'modern'),
            ('Mozilla/5.0 (Android 9; TV; wv) Chrome/80.0', '', 'no-preference', 'modern'),
            ('Mozilla/5.0 (Android 5; TV; wv) Chrome/59.0', '', 'no-preference', 'classic'),
            (modern_ua, '', 'reduce', 'modern'),
            (modern_ua, "Object.defineProperty(navigator,'deviceMemory',{value:1});", 'no-preference', 'modern'),
            (modern_ua, "Object.defineProperty(navigator,'hardwareConcurrency',{value:2});", 'no-preference', 'modern'),
            (modern_ua, "const supports=CSS.supports;CSS.supports=(k,v)=>k.indexOf('backdrop-filter')!==-1?false:supports(k,v);", 'no-preference', 'modern'),
            (modern_ua, "const supports=CSS.supports;CSS.supports=(k,v)=>k==='animation-name'?false:supports(k,v);", 'no-preference', 'classic'),
        ]
        for ua, script, motion, layout in scenarios:
            with self.subTest(ua=ua, script=script, motion=motion):
                page = self.entry(ua, script=script, reduced_motion=motion)
                expect(page.locator('body.layout-'+layout)).to_have_count(1)
                self.assertEqual(page.locator('#activation .entryGrid > .entryLogin #entryLoginMount').count(), 1)
                card=page.locator('.entryRight')
                expect(card).to_have_css('backdrop-filter','none')
                expect(card).to_have_css('filter','none')
                expect(card).to_have_css('animation-name','wvEntryCard' if layout=='modern' and motion!='reduce' else 'none')
                expect(page.locator('#entryLoginMount button')).to_be_disabled()
                expect(page.locator('#entryExitMsx')).to_have_count(0)
                page.close()

    def test_unsaved_and_auto_defaults_on_tv_engines_with_and_without_motion(self):
        platforms = (
            'Mozilla/5.0 (Android 11; TV projector; wv) Chrome/98.0',
            'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) Chrome/87.0',
            'Mozilla/5.0 (webOS; SmartTV) Chrome/94.0',
        )
        for width,height in ((960,540),(1280,720),(1920,1080)):
            for ua in platforms:
                for mode in (None,'auto'):
                    with self.subTest(size=(width,height),ua=ua,mode=mode):
                        lite=mode=='auto'
                        script="localStorage.setItem('wv_performance_mode_v1','1');" if lite else ''
                        page=self.entry(ua,width,height,mode=mode,script=script)
                        expect(page.locator('body.layout-modern')).to_have_count(1)
                        expect(page.locator('.wvActivationBrand')).to_be_visible()
                        card=page.locator('.entryRight')
                        expect(card).to_have_css('animation-name','none' if lite else 'wvEntryCard')
                        expect(page.locator('.wvActivationBrand')).to_have_css('animation-name','none' if lite else 'wvEntryFloat')
                        expect(card).to_have_css('backdrop-filter','none')
                        expect(card).to_have_css('filter','none')
                        expect(page.locator('#check')).to_be_focused()
                        self.assertEqual(assert_action_contrast(self,page.locator('#check')),['solid',3])
                        page.emulate_media(reduced_motion='reduce')
                        expect(page.locator('body.layout-modern')).to_have_count(1)
                        expect(card).to_have_css('animation-name','none')
                        page.close()

    def test_remote_form_and_activation_geometry_in_both_modes(self):
        for mode in ('modern','classic'):
            for width,height in ((960,540),(1280,720),(1920,1080)):
                with self.subTest(mode=mode,size=(width,height)):
                    page=self.entry('Android TV; wv; Chrome/110.0',width,height,mode=mode,authorized=True)
                    expect(page.locator('body.layout-'+mode)).to_have_count(1)
                    form=page.locator('#providerLoginForm')
                    form_button=form.get_by_role('button',name='Entrar',exact=True)
                    expect(form).to_be_visible()
                    page.wait_for_function("""()=>Array.from(document.querySelector('.entryRight').getAnimations())
                        .every(a=>a.playState==='finished')""")
                    check=page.locator('#check')
                    for loc in [check,form,page.locator('#entryClock')]:
                        box=loc.bounding_box()
                        self.assertGreaterEqual(box['x'],0,box)
                        self.assertGreaterEqual(box['y'],0,box)
                        self.assertLessEqual(box['x']+box['width'],width,box)
                        self.assertLessEqual(box['y']+box['height'],height,box)
                    if mode=='modern':
                        brand=page.locator('.wvActivationBrand')
                        expect(brand).to_be_visible()
                        self.assertLess(brand.bounding_box()['x'],page.locator('.entryRight').bounding_box()['x'])
                    page.keyboard.press('ArrowDown')
                    expect(check).to_be_focused()
                    page.keyboard.press('ArrowUp')
                    expect(form_button).to_be_focused()
                    for field in ('password','username','provider'):
                        page.keyboard.press('ArrowUp')
                        focused=page.locator('#connect-'+field)
                        expect(focused).to_be_focused()
                        expect(focused).to_have_css('outline-color','rgb(209, 162, 255)')
                        focused.fill('fake-'+field)
                    for _ in range(3):
                        page.keyboard.press('ArrowDown')
                    expect(form_button).to_be_focused()
                    sent=[]
                    def reject(route):
                        sent.append(route.request.post_data_json)
                        route.fulfill(status=401,json={'error':'Credenciais de teste inválidas'})
                    page.route('**/api/device/provider/connect',reject)
                    page.keyboard.press('Enter')
                    # Credencial recusada (401): mensagem verdadeira, senha
                    # limpa com foco nela; provedor/usuário preservados.
                    expect(form.get_by_role('status')).to_contain_text('O provedor recusou o usuário ou a senha')
                    self.assertEqual(len(sent),1)
                    self.assertEqual(sent[0]['provider'],'fake-provider')
                    self.assertEqual(sent[0]['username'],'fake-username')
                    expect(page.locator('#connect-provider')).to_have_value('fake-provider')
                    expect(page.locator('#connect-username')).to_have_value('fake-username')
                    expect(page.locator('#connect-password')).to_have_value('')
                    expect(page.locator('#connect-password')).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(check).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(page.locator('#cinemaExitCancel')).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(check).to_be_focused()
                    with page.expect_response('**/api/device/status?*'):
                        page.keyboard.press('Enter')
                    expect(check).to_be_focused()
                    page.close()

    def test_entry_button_contrast_focused_and_idle_in_all_modes(self):
        for mode in ('modern','classic'):
            for lite in (False,True):
                for width,height in ((960,540),(1280,720),(1920,1080)):
                    with self.subTest(mode=mode,lite=lite,resolution=(width,height)):
                        page=self.entry('Android TV; wv; Chrome/110.0',width,height,mode=mode,authorized=True,
                            script="localStorage.setItem('wv_performance_mode_v1',"+json.dumps('1' if lite else '0')+");")
                        self.assertEqual(page.locator('body.perf-lite').count(),int(lite))
                        check=page.locator('#check')
                        login=page.get_by_role('button',name='Entrar',exact=True)
                        expect(check).to_be_focused()
                        self.assertEqual(assert_action_contrast(self,check),['solid',3])
                        assert_action_contrast(self,login)
                        page.keyboard.press('ArrowUp')
                        expect(login).to_be_focused()
                        self.assertEqual(assert_action_contrast(self,login),['solid',3])
                        assert_action_contrast(self,check)
                        page.keyboard.press('ArrowDown')
                        expect(check).to_be_focused()
                        page.close()

    def test_profile_live_choice_and_persistence(self):
        page=self.page
        page.add_init_script(f"""sessionStorage.setItem('wv_opening_animation_20261224','1');
          localStorage.setItem('wv_native_token',{json.dumps(self.device['token'])});
          const supports=CSS.supports;CSS.supports=(k,v)=>k==='animation-name'?false:supports(k,v);
        """)
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        selector=page.locator('#profileShortcut')
        selector.focus()
        page.keyboard.press('Enter')
        group=page.get_by_role('group',name='Estilo da Tela')
        auto=group.get_by_role('button',name='Automático',exact=True)
        modern=group.get_by_role('button',name='Novo',exact=True)
        classic=group.get_by_role('button',name='Clássico',exact=True)
        expect(page.locator('#wvLayoutHint')).to_contain_text('Clássico leve')
        expect(auto).to_have_attribute('aria-pressed','true')
        auto.focus()
        page.keyboard.press('ArrowRight')
        expect(modern).to_be_focused()
        expect(modern).to_have_css('outline-color','rgb(209, 162, 255)')
        page.keyboard.press('Enter')
        expect(modern).to_be_focused()
        expect(modern).to_have_attribute('aria-pressed','true')
        expect(page.locator('body.layout-modern')).to_have_count(1)
        self.assertEqual(page.evaluate("localStorage.getItem('whovision_layout_mode')"),'modern')
        page.reload()
        self.home(page)
        expect(page.locator('body.layout-modern')).to_have_count(1)
        selector.focus()
        page.keyboard.press('Enter')
        expect(modern).to_have_attribute('aria-pressed','true')
        modern.focus()
        page.keyboard.press('ArrowRight')
        expect(classic).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('body.layout-classic')).to_have_count(1)
        page.keyboard.press('ArrowLeft')
        page.keyboard.press('ArrowLeft')
        expect(auto).to_be_focused()
        page.keyboard.press('Enter')
        self.assertEqual(page.evaluate("localStorage.getItem('whovision_layout_mode')"),'auto')
        expect(page.locator('body.layout-classic')).to_have_count(1)
        page.keyboard.press('Escape')
        self.home(page)
