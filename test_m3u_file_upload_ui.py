"""Physical-size responsive Chromium browser through real local HTTP endpoints."""
import os
import unittest
from playwright.sync_api import sync_playwright,expect
import server
import test_catalog_api as fixture
from test_m3u_file_upload import FILE,URL

class FileUploadPanelUI(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    def test_mobile_file_picker_publishes_real_catalog(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':390,'height':844},has_touch=True)
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(server.time.time())+86400,d['code']))
            page.reload()
            page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            page.locator('#detailAddPlaylist').click()
            dialog=page.locator('#operation')
            dialog.locator('#addedListName').fill('Arquivo M3U fixture')
            dialog.locator('#addedListUrl').fill(URL)
            dialog.locator('#addedListOptions summary').click()
            dialog.locator('#addedListFile').set_input_files({'name':'synthetic.m3u','mimeType':'application/x-mpegurl','buffer':FILE})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            dialog.get_by_role('button',name='Adicionar lista').click()
            expect(dialog).to_be_hidden(timeout=15000)
            expect(page.locator('#detailPlaylists')).to_contain_text('Arquivo M3U fixture',timeout=15000)
            self.assertEqual(server.CATALOG_V3.playlist_rows(d['code'])[0]['count'],2)
            self.assertNotIn('secret-fixture',page.locator('body').inner_html())
            browser.close()
    def test_panel_url_form_sends_server_import_only(self):
        import contextlib
        from unittest.mock import patch
        from catalog_jobs import TemporaryCatalogError
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':390,'height':844},has_touch=True)
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            page.locator('#detailAddPlaylist').click()
            dialog=page.locator('#operation')
            dialog.locator('#addedListName').fill('URL do painel')
            dialog.locator('#addedListUrl').fill('https://example.invalid/list?username=fixture&password=secret-fixture')
            expect(dialog.locator('#addedListMode')).to_have_count(0)
            expect(dialog).to_contain_text('Importação pelo painel')
            with page.expect_response(lambda r:'/api/admin/playlists' in r.url and r.request.method=='POST' and (r.request.post_data_json or {}).get('action')=='add') as response:
                dialog.get_by_role('button',name='Adicionar lista').click()
            self.assertEqual(response.value.status,202)
            @contextlib.contextmanager
            def unavailable(_):
                raise TemporaryCatalogError('fixture provider 406',406)
                yield
            jobs=server.CATALOG_V3
            with patch.object(jobs,'opener',unavailable):
                self.assertTrue(jobs.process_one())
            row=page.locator('#detailPlaylists')
            expect(row).to_contain_text('HTTP 406',timeout=15000)
            expect(row).to_contain_text('Origem recusou a solicitação')
            expect(row.get_by_role('button',name='Substituir URL')).to_be_visible()
            expect(row.locator('[data-import-diagnostic] summary')).to_be_visible()
            self.assertNotIn('secret-fixture',page.locator('body').inner_html())
            self.assertNotIn('intent://m3u-import',page.locator('body').inner_html())
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            browser.close()

if __name__=='__main__':unittest.main()
