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
            dialog.locator('#addedListFile').set_input_files({'name':'synthetic.m3u','mimeType':'application/x-mpegurl','buffer':FILE})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            dialog.get_by_role('button',name='Adicionar lista').click()
            expect(dialog).to_be_hidden(timeout=15000)
            expect(page.locator('#detailPlaylists')).to_contain_text('Arquivo M3U fixture',timeout=15000)
            self.assertEqual(server.CATALOG_V3.playlist_rows(d['code'])[0]['count'],2)
            self.assertNotIn('secret-fixture',page.locator('body').inner_html())
            browser.close()
    def test_panel_url_mode_handoff_contains_capability_only(self):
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
            dialog.locator('#addedListName').fill('URL nativa')
            dialog.locator('#addedListUrl').fill(URL.replace('https://','http://'))
            dialog.locator('#addedListMode').select_option('native')
            dialog.get_by_role('button',name='Adicionar lista').click()
            link=dialog.locator('#nativeUrlIntent')
            expect(link).to_be_visible(timeout=10000)
            href=link.get_attribute('href')
            self.assertRegex(href,r'^intent://m3u-import\?grant=[A-Za-z0-9_-]{43}#Intent;scheme=whovision;package=online.whovision.tv;end$')
            self.assertNotIn('secret-fixture',href)
            self.assertNotIn('secret-fixture',dialog.inner_html())
            browser.close()


    def test_failed_row_native_retry_uses_saved_url_without_retyping(self):
        import contextlib
        from catalog_jobs import TemporaryCatalogError
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':390,'height':844},has_touch=True)
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            jobs=server.CATALOG_V3
            url='https://example.invalid/list?username=fixture&password=secret-fixture'
            job=jobs.add_playlist(d['code'],'Test',url)
            @contextlib.contextmanager
            def unavailable(_):
                raise TemporaryCatalogError('fixture provider 406',406)
                yield
            from unittest.mock import patch
            with patch.object(jobs,'opener',unavailable):self.assertTrue(jobs.process_one())
            page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            retry=page.get_by_role('button',name='Reimportar pelo Android')
            expect(retry).to_be_visible(timeout=10000)
            retry.click()
            dialog=page.locator('#operation')
            link=dialog.locator('#nativeUrlIntent')
            expect(link).to_be_visible(timeout=10000)
            self.assertRegex(link.get_attribute('href'),r'^intent://m3u-import\?grant=[A-Za-z0-9_-]{43}#Intent;scheme=whovision;package=online.whovision.tv;end$')
            self.assertNotIn('secret-fixture',dialog.inner_html())
            browser.close()

if __name__=='__main__':unittest.main()

