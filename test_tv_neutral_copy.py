"""Direct /tv pairing and missing-list copy stays presentation-only."""
import json
import re
import time
import unittest

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


DISCLAIMER = (
    'WhoVision é apenas um reprodutor de mídia. O aplicativo não fornece, '
    'hospeda ou distribui canais, filmes ou qualquer conteúdo audiovisual.'
)
EMPTY = (
    'Nenhuma lista de reprodução encontrada. Adicione sua lista pelo portal '
    'ou conecte suas credenciais para começar.'
)
RESTRICTED = re.compile(r'\b(?:licen[çc]a(?:s)?|vendas?|planos?)\b|ativa[çc][aã]o comercial', re.I)
MOBILE_UA = ('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 '
             'Chrome/120.0.0.0 Mobile Safari/537.36')


class NeutralTvCopyTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def open_pairing(self, width, height, *, mobile=False, active=False, provider=False, msx=False):
        context = self.browser.new_context(
            viewport={'width':width, 'height':height},
            user_agent='SMART-TV Tizen MSX' if msx else MOBILE_UA,
            has_touch=mobile, is_mobile=mobile,
            permissions=['clipboard-read','clipboard-write'],
        )
        self.addCleanup(context.close)
        page = context.new_page()
        d = page.request.post(self.origin+'/api/device/register',data={}).json()
        if active:
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',
                           (int(time.time())+30*86400,d['code']))
        token_key = 'wv_native_token' if msx else 'wv_device_token'
        page.add_init_script("sessionStorage.setItem('wv_opening_animation_20261224','1');"+'localStorage.setItem('+json.dumps(token_key)+','+json.dumps(d['token'])+');')
        if provider:
            def allow(route):
                response=route.fetch()
                route.fulfill(response=response,json=dict(response.json(),provider_login=True))
            page.route('**/api/device/status?*',allow)
        page.goto(self.origin+('/tv?from=msx' if msx else '/tv'))
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#code')).to_have_text(d['mac'])
        return page, d

    def assert_content_fits(self, page):
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))

    def test_direct_pairing_copy_and_copy_feedback(self):
        for w,h,mobile in ((360,800,True),(390,844,True),(412,915,True),
                           (1280,720,False),(1920,1080,False)):
            with self.subTest(viewport=(w,h)):
                page,d=self.open_pairing(w,h,mobile=mobile)
                entry=page.locator('#activation')
                expect(entry.locator('.wvEntryInstructions .entryTag')).to_have_text('CONFIGURAÇÃO DO DISPOSITIVO')
                expect(entry.get_by_role('heading',name='Ativar este aparelho')).to_be_visible()
                expect(entry.locator('#wvActivationHelp')).to_have_text(
                    'Abra Ativar TV em outro aparelho ou passe o MAC e o código de vínculo ao seu revendedor.')
                expect(entry.locator('#state')).to_have_text('Aguardando configuração de lista.')
                expect(entry.locator('.entrySteps li')).to_have_text([
                    '1 Anote o identificador (MAC) e o código temporário exibidos.',
                    '2 Adicione sua lista de reprodução no portal de gerenciamento.',
                    '3 Toque/clique em "Verificar lista" para carregar seu conteúdo.',
                ])
                expect(entry.get_by_role('button',name='Aguardando ativação. Verificar ativação agora',exact=True)).to_be_visible()
                expect(entry.get_by_text(DISCLAIMER,exact=True)).to_be_visible()
                self.assertNotRegex(entry.inner_text(),RESTRICTED)
                self.assert_content_fits(page)
                if mobile:
                    for name,value in (('Copiar MAC',d['mac']),('Copiar código',entry.locator('#pairing').inner_text())):
                        entry.get_by_role('button',name=name,exact=True).tap()
                        expect(entry.locator('#wvMobileCopyStatus')).to_have_text('Copiado.')
                        self.assertEqual(page.evaluate('navigator.clipboard.readText()'),value)
                else:
                    expect(entry.get_by_role('button',name='Copiar MAC',exact=True)).to_have_count(0)
                page.close()

    def test_direct_waiting_for_a_list_and_native_settings_reuse(self):
        for w,h,mobile,provider in ((390,844,True,False),(1280,720,False,True)):
            with self.subTest(viewport=(w,h),provider=provider):
                page,_=self.open_pairing(w,h,mobile=mobile,active=True,provider=provider)
                entry=page.locator('#activation')
                expect(entry.locator('.wvEntryInstructions .entryTag')).to_have_text('Dispositivo pronto')
                expect(entry.get_by_role('heading',name='Bem-vindo ao WhoVision')).to_be_visible()
                expect(entry.locator('#wvActivationHelp')).to_have_text(EMPTY)
                self.assertNotRegex(entry.inner_text(),RESTRICTED)
                self.assert_content_fits(page)
                title=entry.get_by_role('button',name='Aguardando ativação. Verificar ativação agora',exact=True)
                if mobile and not provider:
                    expect(entry.locator('#entryLoginMount')).to_be_hidden()
                    settings=entry.get_by_role('button',name='Configurações',exact=True)
                    self.assertLessEqual(settings.bounding_box()['y']+settings.bounding_box()['height'],h)
                with page.expect_response('**/api/device/status?*'):
                    title.click()
                entry.get_by_role('button',name='Configurações',exact=True).click()
                expect(page.get_by_role('dialog',name='Configurações')).to_be_visible()
                expect(page.get_by_role('button',name='Modo Desempenho')).to_be_visible()
                page.get_by_role('button',name='Fechar',exact=True).click()
                expect(entry).to_be_visible()
                expect(title).to_be_visible()
                page.close()

    def test_msx_pairing_copy_is_unchanged(self):
        page,_=self.open_pairing(1280,720,msx=True)
        entry=page.locator('#activation')
        expect(entry.get_by_role('button',name='Aguardando ativação. Verificar ativação agora',exact=True)).to_be_visible()
        expect(entry.locator('.entrySteps li').first).to_contain_text('exibidos ao lado')
        expect(entry.get_by_text(DISCLAIMER,exact=True)).to_have_count(0)
        expect(entry.get_by_role('button',name='Configurações',exact=True)).to_have_count(0)
