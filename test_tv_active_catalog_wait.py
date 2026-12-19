"""Verify the standalone active-device waiting state with a real licensed device."""
import json
import re
import time
import unittest

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class ActiveCatalogWaitTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def open_pending(self,width,height,*,reduced_motion='no-preference',provider=False,virtual_clock=False):
        context=self.browser.new_context(viewport={'width':width,'height':height},
                                         device_scale_factor=2,reduced_motion=reduced_motion,
                                         user_agent='Mozilla/5.0 (Linux; Android 11; TV; wv) Chrome/108.0')
        self.addCleanup(context.close)
        page=context.new_page()
        page.set_default_timeout(7000)
        if virtual_clock:
            page.clock.install()
        device=page.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time())+30*86400,device['code']))
        page.add_init_script("localStorage.setItem('wv_device_token',"+json.dumps(device['token'])+");")
        if provider:
            def allow(route):
                response=route.fetch()
                route.fulfill(response=response,json=dict(response.json(),provider_login=True))
            page.route('**/api/device/status',allow)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(self.origin+'/tv')
        expect(page.locator('#catalog')).to_be_visible()
        return page,device,errors

    def test_landscape_buttons_mac_and_navbar_fit_at_high_dpi(self):
        for w,h in ((640,360),(960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(w,h)):
                page,device,errors=self.open_pending(w,h)
                card=page.locator('.wvAwaitingCard')
                expect(card.get_by_role('heading')).to_have_text('Bem-vindo ao WhoVision')
                expect(card.locator('.wvAwaitingBadge')).to_have_text('Dispositivo ativo')
                expect(card.locator('.wvAwaitingCopy')).to_have_text(
                    'Seu acesso já está liberado. Assim que o revendedor vincular sua lista no painel, '
                    'seu catálogo aparecerá aqui automaticamente.')
                expect(card.locator('dt')).to_have_text('MAC DO DISPOSITIVO')
                expect(card.locator('dd')).to_have_text(device['mac'])
                expect(card.locator('dd')).to_have_css('font-family',re.compile('monospace'))
                expect(card).to_have_css('border-radius','16px')
                expect(card).to_have_css('backdrop-filter','none')
                expect(card).to_have_css('background-image',re.compile('radial-gradient'))
                expect(card.locator('.wvAwaitingDot')).to_have_css('animation-name','wvAwaitingPulse')
                expect(card.locator('.wvAwaitingActions')).to_have_css('gap','16px')
                verify=card.get_by_role('button',name='↻ Verificar catálogo')
                settings=card.get_by_role('button',name='Configurações')
                expect(verify).to_be_focused()
                page.keyboard.press('ArrowRight')
                expect(settings).to_be_focused()
                page.keyboard.press('ArrowLeft')
                expect(verify).to_be_focused()
                self.assert_navbar(page)
                metrics=card.evaluate("""n=>{
                  const c=n.getBoundingClientRect(),top=document.querySelector('.top').getBoundingClientRect();
                  const m=document.querySelector('.main').getBoundingClientRect();
                  return {width:c.width,x:c.x,y:c.y,bottom:c.bottom,
                          centerX:c.x+c.width/2,centerY:c.y+c.height/2,top:top.bottom,
                          targetY:m.y+m.height/2,scrollHeight:document.documentElement.scrollHeight};
                }""")
                self.assertLessEqual(metrics['width'],720)
                self.assertAlmostEqual(metrics['centerX'],w/2,delta=2)
                self.assertAlmostEqual(metrics['centerY'],metrics['targetY'],delta=2)
                self.assertGreater(metrics['y'],metrics['top'])
                self.assertLessEqual(metrics['bottom'],h+1)
                self.assertLessEqual(metrics['scrollHeight'],h+1)
                page.keyboard.press('ArrowRight')
                page.keyboard.press('Enter')
                expect(page.locator('#content').get_by_role('heading',name='Configurações',exact=True)).to_be_visible()
                expect(card).to_have_count(0)
                self.assertEqual(errors,[])
                page.close()

    def assert_navbar(self,page):
        nav=page.locator('#topNav')
        for data in ('home','live','movie','series','sport','fav'):
            expect(nav.locator(f'[data-nav="{data}"]')).to_be_visible()
        expect(page.get_by_role('textbox',name='Buscar conteúdo')).to_be_visible()
        self.assertEqual(nav.evaluate("""nav=>{
          const viewport=document.querySelector('.top').getBoundingClientRect();
          const controls=[...nav.children,document.querySelector('#search'),
                          document.querySelector('#refresh'),document.querySelector('#profileShortcut')];
          return controls.flatMap((b,i)=>{
            const r=b.getBoundingClientRect(),name=b.getAttribute('aria-label')||b.textContent||b.id;
            const collision=controls.slice(i+1).some(c=>{
              const n=c.getBoundingClientRect();
              return Math.min(r.right,n.right)-Math.max(r.left,n.left)>.8&&
                     Math.min(r.bottom,n.bottom)-Math.max(r.top,n.top)>.8;
            });
            const label=b.querySelector('span:last-child');
            const content=label&&label.getBoundingClientRect();
            return !r.width||r.left<-.5||r.right>innerWidth+.5||r.top<viewport.top||
              r.bottom>viewport.bottom+.5||collision||content&&(content.left<r.left-.5||content.right>r.right+.5)
              ? [name] : [];
          });
        }"""),[])

    def test_manual_verify_and_automatic_poll_show_linked_catalog(self):
        page,device,errors=self.open_pending(960,540,reduced_motion='reduce',virtual_clock=True)
        card=page.locator('.wvAwaitingCard')
        verify=card.get_by_role('button',name='↻ Verificar catálogo')
        expect(card.locator('.wvAwaitingDot')).to_have_css('animation-name','none')
        with page.expect_response('**/api/device/status') as active:
            page.keyboard.press('Enter')
        self.assertEqual(active.value.json()['status'],'active')
        expect(verify).to_be_focused()
        expect(card).to_be_visible()

        # Attach the list through the real catalog job, not a mocked status.
        jobs=server.CATALOG_V3
        jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        # Virtual time accelerates the same pre-existing 15s browser interval.
        with page.expect_response('**/api/device/status',timeout=10000) as polled:
            page.clock.run_for(15050)
        self.assertTrue(polled.value.json()['catalog_v3'])
        expect(card).to_have_count(0)
        expect(page.locator('.homeHero')).to_be_visible()
        self.assertEqual(errors,[])


    def test_authorized_provider_form_fits_along_with_single_line_navbar(self):
        for w,h in ((640,360),(960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(w,h)):
                page,device,errors=self.open_pending(w,h,provider=True)
                self.assert_navbar(page)
                card=page.locator('.wvAwaitingProvider')
                expect(card.get_by_role('heading',name='Bem-vindo ao WhoVision')).to_be_visible(timeout=1500)
                form=card.locator('#providerLoginForm')
                expect(card.get_by_text(device['mac'],exact=True)).to_be_visible()
                expect(form.get_by_role('heading',name='Conectar ao provedor')).to_be_visible()
                expect(page.get_by_text('Conecte a primeira lista autorizada pelo painel.')).to_be_visible()
                values=['#connect-provider','#connect-username','#connect-password']
                fields=[form.locator(x) for x in values]
                for field in fields:
                    expect(field).to_have_css('background-color','rgb(20, 18, 34)')
                labels=form.locator('.wvProviderFields label')
                expect(labels).to_have_count(3)
                rect=lambda x:x.bounding_box()
                highest=rect(fields[0])['y']
                for n,field in enumerate(fields):
                    self.assertAlmostEqual(rect(field)['y'],highest,delta=1)
                    self.assertAlmostEqual(rect(field)['width'],rect(fields[0])['width'],delta=1)
                    if n:
                        self.assertGreater(rect(field)['x'],rect(fields[n-1])['x'])
                sign=form.get_by_role('button',name='Conectar',exact=True)
                verify=card.get_by_role('button',name='↻ Verificar catálogo')
                settings=card.get_by_role('button',name='Configurações',exact=True)
                for action in (verify,settings):
                    self.assertAlmostEqual(rect(action)['y'],rect(sign)['y'],delta=1)
                self.assertLess(rect(sign)['x'],rect(verify)['x'])
                self.assertLess(rect(verify)['x'],rect(settings)['x'])
                self.assertGreater(rect(card)['y'],rect(page.locator('.top'))['height'])
                self.assertLessEqual(page.evaluate('document.scrollingElement.scrollHeight'),h+1)
                self.assertLessEqual(rect(card)['y']+rect(card)['height'],h)
                nav=page.locator('#topNav')
                expect(nav).to_have_css('flex-wrap','nowrap')
                expect(nav).to_have_css('white-space','nowrap')
                self.assertEqual(nav.evaluate("""nav=>{
                    const bs=[...nav.children];const navTop=bs[0].getBoundingClientRect().top;
                    return bs.filter(b=>Math.abs(b.getBoundingClientRect().top-navTop)>1 ||
                        b.lastElementChild.getBoundingClientRect().height>1+parseFloat(getComputedStyle(b.lastElementChild).lineHeight)).map(b=>b.textContent)
                }"""),[])
                search=page.locator('#search')
                self.assertTrue(search.evaluate("""node=>{
                    const ctx=document.createElement('canvas').getContext('2d'),s=getComputedStyle(node);
                    ctx.font=s.fontSize+' '+s.fontFamily;
                    return node.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight) >
                        ctx.measureText(node.placeholder).width
                }"""))
                fields[0].focus()
                expect(fields[0]).to_have_css('border-top-color','rgb(209, 148, 255)')
                page.keyboard.press('Tab')
                expect(fields[1]).to_be_focused()
                page.keyboard.press('Tab')
                expect(fields[2]).to_be_focused()
                seen=[]
                def connect(route):
                    seen.append(route.request.post_data_json)
                    route.fulfill(status=401,json={'error':'Provedor de teste recusado'})
                page.route('**/api/device/provider/connect',connect)
                for field,value in zip(fields,('provedor-de-teste','cliente-de-teste','senha-ficticia')):
                    field.fill(value)
                sign.focus()
                page.keyboard.press('Enter')
                expect(form.get_by_role('status')).to_have_text('Provedor de teste recusado')
                self.assertEqual(seen,[dict(token=device['token'],provider='provedor-de-teste',
                                            username='cliente-de-teste',password='senha-ficticia')])
                expect(fields[2]).to_have_value('')
                verify.focus()
                with page.expect_response('**/api/device/status'):
                    page.keyboard.press('Enter')
                expect(verify).to_be_focused()
                # Neither secondary button may submit the provider form.
                page.keyboard.press('ArrowRight')
                expect(settings).to_be_focused()
                page.keyboard.press('Enter')
                expect(page.locator('#content').get_by_role('heading',name='Configurações',exact=True)).to_be_visible()
                self.assertEqual(len(seen),1)
                self.assertEqual(errors,[])
                page.close()
