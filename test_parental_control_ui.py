"""Authenticated end-to-end parental settings and guarded adult catalogue (local fixture)."""
import json
import unittest
from playwright.sync_api import expect, sync_playwright
import test_tv_vod_parental_cache_ui as catalog


class ParentalControlUiTests(unittest.TestCase):
    fixture = catalog.CatalogCacheAndGuardTests
    setUp = fixture.setUp
    configure_live = fixture.configure_live
    configure_catalog = fixture.configure_catalog
    start_http = fixture.start_http
    exchange = fixture.exchange
    post = fixture.post
    launch = fixture.launch
    page = fixture.page
    cat = staticmethod(fixture.cat)
    remote = staticmethod(fixture.remote)

    def test_setup_unlock_wrong_pin_change_and_disable(self):
        self.configure_catalog()
        with sync_playwright() as pw, self.launch(pw) as browser:
            page = self.page(browser, 1280, 720)
            modal = page.locator('#settingsModal')
            def settings():
                self.remote(page, page.locator('#settingsShortcut'))
                page.get_by_role('button', name='Controle dos pais').click()
                expect(modal.get_by_role('heading', name='Controle dos pais')).to_be_visible()
            def numbers(value, done='Confirmar'):
                for n in value:
                    modal.get_by_role('button', name='Número '+n, exact=True).click()
                modal.get_by_role('button', name=done, exact=True).click()
            settings()
            modal.get_by_role('button', name='Criar senha e ativar proteção').click()
            numbers('4719', 'Continuar')
            numbers('4719')
            expect(modal.get_by_text('Proteção ativada')).to_be_visible()
            modal.get_by_role('button',name='Desbloquear temporariamente').click()
            numbers('4719')
            expect(modal.get_by_text('Proteção ativada')).to_be_visible()
            expect(modal.get_by_role('button',name='Desbloquear temporariamente')).to_have_count(0)
            modal.get_by_role('button',name='Bloquear agora').click()
            expect(modal.get_by_role('button',name='Desbloquear temporariamente')).to_be_visible()
            modal.get_by_role('button',name='Fechar',exact=True).click()
            self.remote(page,page.locator('#topNav [data-nav=movie]'))
            root=page.locator('.wvVodCatalog[data-kind=movie]')
            guarded=self.cat(root,13)
            expect(guarded).to_be_visible()
            self.remote(page, guarded)
            expect(modal.get_by_role('heading',name='Conteúdo protegido')).to_be_visible()
            expect(guarded).to_have_attribute('aria-current','false')
            numbers('1111')
            expect(modal.get_by_text('Senha incorreta.',exact=False)).to_be_visible()
            numbers('4719')
            expect(guarded).to_have_attribute('aria-current','true')
            expect(root.locator('.wvVodCardTitle')).to_have_text(['Luar no jardim'])
            expect(modal).not_to_be_visible()
            # PINs and lease must not escape in any persistent browser storage.
            self.assertFalse(page.evaluate("""()=>Object.keys(localStorage).some(k=>/parental_grant|4719/.test(k+' '+localStorage.getItem(k)))"""))
            page.keyboard.press('Escape')
            page.locator('#settingsShortcut').click()
            page.get_by_role('button',name='Controle dos pais').click()
            modal.get_by_role('button',name='Alterar senha').click()
            numbers('4719','Continuar')
            numbers('8263','Continuar')
            numbers('8263')
            expect(modal.get_by_text('Proteção ativada')).to_be_visible()
            modal.get_by_role('button',name='Desativar proteção').click()
            numbers('8263')
            expect(modal.get_by_text('Proteção desativada')).to_be_visible()
            self.assertFalse(page.evaluate("""()=>Object.keys(localStorage).some(k=>/parental_grant|8263/.test(k+' '+localStorage.getItem(k)))"""))
            page.close()

    def test_m3u_registered_adult_category_requires_pin(self):
        import contextlib
        import io
        from unittest.mock import patch
        import server
        raw=(f'#EXTM3U\n'
             f'#EXTINF:-1 group-title="Filmes",Filme família\n{self.source}/movie/family.mp4\n'
             f'#EXTINF:-1 group-title="Adultos",Título protegido\n{self.source}/movie/adult.mp4\n').encode()
        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(raw)
        self.jobs.opener=opener
        self.jobs.enqueue(self.device['code'], self.source+'/catalog.m3u')
        self.assertTrue(self.jobs.process_one())
        self.tv_origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',self.tv_origin))
        status,_=self.post('parental',{'token':self.token,'action':'setup','pin':'3184'})
        self.assertEqual(status,200)
        with sync_playwright() as pw, self.launch(pw) as browser:
            page=self.page(browser,1280,720)
            self.remote(page,page.locator('#topNav [data-nav=movie]'))
            view=page.locator('.wvVodCatalog[data-kind=movie]')
            guarded=view.locator('[data-vod-locked=true]')
            expect(guarded).to_be_visible()
            expect(view.locator('.wvVodCardTitle')).not_to_contain_text('Título protegido')
            self.remote(page,guarded)
            modal=page.locator('#settingsModal')
            expect(modal.get_by_role('heading',name='Conteúdo protegido')).to_be_visible()
            for digit in '3184':
                modal.get_by_role('button',name='Número '+digit,exact=True).click()
            modal.get_by_role('button',name='Confirmar',exact=True).click()
            expect(guarded).to_have_attribute('aria-current','true')
            expect(view.locator('.wvVodCardTitle')).to_have_text(['Título protegido'])
            page.keyboard.press('Escape')
            page.locator('#topNav [data-nav=home]').click()
            expect(page.locator('body')).to_have_class(__import__('re').compile('wvHome'))
            expect(page.locator('#content')).not_to_contain_text('Título protegido')
            page.close()
