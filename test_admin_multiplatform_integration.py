"""The multiplatform Admin panel uses the real authenticated API."""
import os
import unittest

from playwright.sync_api import expect, sync_playwright

import server
import test_catalog_api as fixture


class AdminMultiplatformIntegration(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown

    def test_devices_dashboard_settings_and_platform_notice_by_real_http(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=1280,height=800))
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            records=[]
            for device_type,build in (('android_tv','2.3.1'),('msx_lg','0.1.158')):
                r=page.request.post(origin+'/api/device/register',data={})
                self.assertEqual(r.status,200)
                d=r.json()
                authorization={'Authorization':'Bearer '+d['token']}
                query=f'mac={d["mac"]}&platform={device_type}&version={build}'
                response=page.request.get(origin+'/api/device/bootstrap?'+query,headers=authorization)
                self.assertEqual(response.status,200,response.text())
                self.assertEqual(response.json()['platform'],device_type)
                self.assertNotIn(d['token'],response.text())
                records.append((d,authorization))
            self.assertIn(page.request.get(origin+'/api/device/bootstrap?mac='+records[0][0]['mac']).status,(401,403))
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.dashboardGrid')).to_be_visible()
            for i,(d,_) in enumerate(records):
                r=page.request.post(origin+'/api/admin/update',data=dict(
                    action='activate',code=d['code'],m3u_url='https://example.invalid/catalog',name=('Android Fixture','LG Fixture')[i],
                    days=(2,30)[i]))
                self.assertEqual(r.status,200,r.text())
            page.reload()
            expect(page.locator('.dashboardGrid')).to_contain_text('Vencendo em 3 dias')
            totals=page.request.get(origin+'/api/admin/dashboard/summary')
            self.assertEqual(totals.status,200)
            self.assertEqual(totals.json()['active_devices'],2)
            self.assertEqual(totals.json()['expiring_devices'],1)
            self.assertEqual(totals.json()['distribution'],{'msx':1,'android':1})

            page.locator('#nav [data-page=clients]').click()
            page.locator('#platformFilter').select_option('android_tv')
            row=page.locator('.clientRows .clientRow')
            expect(row).to_have_count(1)
            expect(row).to_contain_text('Android Fixture')
            expect(row).to_contain_text('2.3.1')
            row.locator('[data-device-action=configure]').click()
            config=page.get_by_role('dialog')
            config.locator('#uiMode').select_option('performance')
            config.locator('#bufferMode').select_option('high')
            config.locator('#androidPlayer').select_option('web')
            config.get_by_role('button',name='Salvar configuração').click()
            expect(config.locator('#configMessage')).to_have_text('Configuração salva.')
            android,android_header=records[0]
            read=page.request.get(origin+'/api/device/bootstrap?mac='+android['mac'],headers=android_header)
            self.assertEqual(read.status,200,read.text())
            info=read.json()
            self.assertEqual(info['ui_mode'],'performance')
            self.assertEqual(info['player_config']['buffer_mode'],'high')
            self.assertEqual(info['player_config']['android_player'],'web')
            config.get_by_role('button',name='Fechar configuração').click()

            page.locator('#nav [data-page=notice]').click()
            page.locator('#noticeActive').check()
            page.locator('#noticeTarget').select_option('android')
            page.locator('#noticeMessage').fill('Manutenção de teste no Android')
            page.get_by_role('button',name='Salvar aviso').click()
            expect(page.locator('#message')).to_have_text('Aviso salvo.')
            for i,(device,headers) in enumerate(records):
                response=page.request.get(origin+'/api/device/bootstrap?mac='+device['mac'],headers=headers)
                self.assertEqual(response.status,200,response.text())
                self.assertEqual(response.json().get('notice_message'), 'Manutenção de teste no Android' if i==0 else None)
            self.assertEqual(errors,[])
            browser.close()

    def test_fixed_android_mac_search_selects_canonical_record_and_updates_playlist(self):
        from urllib.parse import urlencode

        origin=f'http://127.0.0.1:{self.http.server_port}'
        alias='EA:21:67:89:D2:43'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.dashboardGrid')).to_be_visible()
            dup=page.request.post(origin+'/api/device/register',data={}).json()
            for device,name in ((d,'Android por MAC'),(dup,'Outro aparelho')):
                r=page.request.post(origin+'/api/admin/update',data=dict(action='activate',
                    code=device['code'],m3u_url='https://example.invalid/catalog',name=name,days=30))
                self.assertEqual(r.status,200,r.text())
            query=urlencode(dict(mac=d['mac'],platform='android_mobile',native_mac=alias))
            boot_url=origin+'/api/device/bootstrap?'+query
            headers={'Authorization':'Bearer '+d['token']}
            initial=page.request.get(boot_url,headers=headers).json()
            self.assertTrue(initial['native_mac_registered'])
            page.reload()
            page.get_by_role('button',name='Abrir menu').click()
            page.locator('#nav [data-page=clients]').click()
            page.locator('#search').fill(alias.lower().replace(':',''))
            row=page.locator('.clientRows .clientRow')
            expect(row).to_have_count(1)
            expect(row).to_contain_text('Android por MAC')
            expect(row).to_contain_text(alias)
            expect(row).not_to_contain_text(d['mac'])
            row.locator('[data-device-action=configure]').click()
            box=page.get_by_role('dialog')
            playlist=box.locator('#linkedPlaylist')
            expect(playlist.locator('option')).to_have_count(2)
            playlist.select_option(d['code'])
            box.locator('#sourceType').select_option('xtream')
            box.locator('#xtreamServer').fill('https://example.invalid')
            box.locator('#xtreamUser').fill('alice')
            box.locator('#xtreamPass').fill('test-private')
            with page.expect_response(lambda r:r.url.endswith('/api/admin/playlists') and r.status==202) as accepted:
                box.get_by_role('button',name='Atualizar lista no aparelho').click()
            post=accepted.value.request.post_data_json
            self.assertEqual(post['code'],d['code'])
            self.assertTrue(post['apply_on_device'])
            expect(box.locator('#xtreamPass')).to_have_value('')
            self.assertTrue(server.CATALOG_V3.process_one())
            updated=page.request.get(boot_url,headers=headers).json()
            self.assertGreater(updated['playlist_revision'],initial['playlist_revision'])
            self.assertEqual(updated['playlists'][0]['mode'],'xtream')
            self.assertNotIn('test-private',str(updated))
            self.assertEqual(errors,[])
            browser.close()
