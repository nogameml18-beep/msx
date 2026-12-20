"""Chromium regression for the Admin-only multiplatform dashboard and actions."""
import ast
import json
import os
import time
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

import customer_whatsapp


class AdminMultiplatformUiTests(unittest.TestCase):
    def test_dashboard_filters_device_actions_config_and_notice(self):
        source = ast.parse(Path(__file__).with_name('server.py').read_text())
        html = next(ast.literal_eval(node.value) for node in source.body if
                    isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "ASSETS['admin.html']")
        html = customer_whatsapp.admin_page(html)
        expires = int(time.time()) + 60000
        devices = [
            dict(code='123456789A', mac='02:12:34:56:78:9A', name='Lúcia Costa',
                 reseller_name='Norte', expires=expires, platform='android_tv',
                 app_version='2.3.1', player_config=dict(mode='balanced', https_required=True, engine='ExoPlayer'),
                 last_seen_at=int(time.time())-120, count=10, has_catalog=True, category='monthly'),
            dict(code='ABCDEF1234', mac='02:AB:CD:EF:12:34', name='Roberto',
                 reseller_name='Sul', expires=expires, platform='msx_lg', blocked=True),
            dict(code='0000000001',mac='02:00:00:00:00:01',name='Cinco dias',
                 expires=expires+4*86400,platform='msx_samsung'),
            dict(code='0000000002',mac='02:00:00:00:00:02',name='Mensal suspenso',
                 expires=expires,platform='msx_generic',blocked=False,financial_blocked=True)]
        summary = dict(active_devices=7, expiring_devices=3, distribution=dict(msx=4, android=3),
                       credits=12, capabilities=dict(renew=True, reset_pin=False, app_notice=True))
        role='admin'
        posts=[]
        def serve(route):
            path=unquote(urlsplit(route.request.url).path)
            method=route.request.method
            payload=route.request.post_data_json if method=='POST' else None
            if payload is not None:
                posts.append((path,payload))
            if path=='/admin':
                route.fulfill(content_type='text/html; charset=utf-8',body=html)
                return
            response={
                '/api/admin/devices':devices,
                '/api/admin/account':dict(role=role,email='operator@example.test',annual_enabled=True,monthly_enabled=True),
                '/api/admin/client-groups':[],
                '/api/admin/reseller-accounts':[],

                '/api/admin/dashboard/summary':summary,
                '/api/admin/playlists':[dict(id='primary',name='Lista principal',state='ready',
                    selected=True,mode='xtream',url='do-not-render-existing-credential')],
                '/api/admin/app-notice':dict(active=False,message='',target='all'),
            }.get(path,dict(ok=True))
            if path=='/api/admin/playlists' and payload.get('action')!='list':
                response=dict(id='new-job',playlist='primary',state='queued')
            if path.endswith('/actions') and payload.get('action')=='force_logout':
                response=dict(ok=True,command_queued=True,requires_client_support=True)
            route.fulfill(json=response)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport={'width':1280,'height':720})
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda dialog:dialog.accept())
            page.route('http://whovision.invalid/**',serve)
            page.goto('http://whovision.invalid/admin')
            expect(page.locator('.dashboardGrid')).to_contain_text('Vencendo em 3 dias')
            self.assertEqual(page.locator('.dashboardGrid .stat strong').all_text_contents(),
                             ['7','3','4','3','12'])
            page.set_viewport_size({'width':360,'height':800})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            expect(page.locator('.recentRow')).to_contain_text('Lúcia Costa')
            page.locator('[data-shortcut="A vencer"]').click()
            expect(page.locator('.clientRow')).to_have_count(1)
            expect(page.locator('[data-filter="A vencer"]')).to_contain_text('Vencendo em 3 dias 1')
            expect(page.locator('.clientRow')).to_contain_text('Lúcia Costa')
            page.locator('#bottomNav [data-page=home]').click()
            page.locator('[data-shortcut=android]').click()
            expect(page.locator('#platformFilter')).to_have_value('android')
            expect(page.locator('.clientRow')).to_have_count(1)
            page.locator('#doSearch').click()
            expect(page.locator('.clientRow')).to_have_count(4)
            expect(page.locator('.clientRow').filter(has_text='Mensal suspenso')).to_contain_text('Bloqueio financeiro')
            page.locator('#bottomNav [data-page=home]').click()
            page.locator('#homeQuery').fill('lucia')
            page.locator('#findClient button').click()
            expect(page.locator('.clientRow')).to_have_count(1)
            page.locator('.clientIdentity').click()
            page.locator('[data-action=backClients]').click()
            expect(page.locator('#search')).to_have_value('lucia')
            page.set_viewport_size({'width':1280,'height':720})
            page.locator('#nav [data-page=clients]').click()
            page.locator('#search').fill('AB-CD-EF-12-34')
            expect(page.locator('.clientRows .clientRow')).to_have_count(1)
            expect(page.locator('.clientRows .clientRow')).to_contain_text('Roberto')
            page.locator('#search').fill('norte')
            expect(page.locator('.clientRows .clientRow')).to_contain_text('Lúcia Costa')
            page.locator('#search').fill('')
            page.locator('#platformFilter').select_option('android_tv')
            expect(page.locator('.clientRows .clientRow')).to_have_count(1)
            row=page.locator('.clientRows .clientRow')
            expect(row).to_contain_text('Android TV')
            expect(row).to_contain_text('2.3.1')
            expect(row).to_contain_text('há 2 minutos')
            expect(row.locator('[data-device-action=renew]')).to_be_enabled()
            row.locator('[data-device-action=renew]').click()
            expect(page.locator('#message')).to_contain_text('Ação concluída')
            renewal=next(data for path,data in posts if path.endswith('/actions') and data.get('action')=='renew')
            self.assertEqual(renewal['plan'],'monthly')
            self.assertRegex(renewal['request_id'],r'^[0-9a-f]{32}$')
            expect(row.locator('[data-device-action=reset_pin]')).to_be_disabled()
            row.locator('[data-device-action=force_logout]').click()
            expect(page.locator('#message')).to_contain_text('Pedido de logout registrado')
            self.assertIn(('/api/admin/devices/02:12:34:56:78:9A/actions',{'action':'force_logout'}),posts)
            row.locator('[data-device-action=configure]').click()
            modal=page.get_by_role('dialog')
            expect(modal).to_be_visible()
            expect(modal.locator('#linkedPlaylist')).to_contain_text('Lista principal')
            self.assertNotIn('do-not-render-existing-credential',modal.inner_html())
            modal.locator('#uiMode').select_option('performance')
            modal.locator('#bufferMode').select_option('high')
            modal.locator('#relayHttps').uncheck()
            modal.locator('#androidPlayer').select_option('web')
            modal.get_by_role('button',name='Salvar configuração').click()
            expect(modal.locator('#configMessage')).to_have_text('Configuração salva.')
            self.assertIn(('/api/admin/devices/02:12:34:56:78:9A/config',
                           dict(ui_mode='performance',player_config=dict(buffer_mode='high',https_relay=False,android_player='web'))),posts)
            modal.locator('#sourceType').select_option('xtream')
            modal.locator('#xtreamServer').fill('https://provider.example/')
            modal.locator('#xtreamUser').fill('fixture')
            modal.locator('#xtreamPass').fill('temporary-only')
            modal.get_by_role('button',name='Atualizar lista no aparelho').click()
            expect(modal.locator('#configMessage')).to_contain_text('O aparelho receberá a atualização')
            self.assertIn(('/api/admin/playlists',dict(code='123456789A',action='refresh',playlist='primary',apply_on_device=True,
                           url='https://provider.example/get.php?username=fixture&password=temporary-only&type=m3u_plus')),posts)
            expect(modal.locator('#xtreamPass')).to_have_value('')
            modal.get_by_role('button',name='Fechar configuração').click()
            page.locator('[data-page=notice]').click()
            page.locator('#noticeActive').check()
            page.locator('#noticeTarget').select_option('android')
            page.locator('#noticeMessage').fill('Manutenção programada')
            page.locator('#noticeVersion').fill('2.3.1')
            page.get_by_role('button',name='Salvar aviso').click()
            expect(page.locator('#message')).to_have_text('Aviso salvo.')
            self.assertIn(('/api/admin/app-notice',{ 'active':True,'message':'Manutenção programada',
                'target':'android','recommended_android_version':'2.3.1'}),posts)
            self.assertEqual(errors,[])
            # Signed-in reseller uses the same scoped devices and controls but
            # the global notice is never rendered or read by their panel.
            role='reseller'
            page.reload()
            expect(page.locator('.dashboardGrid')).to_be_visible()
            expect(page.locator('#nav [data-page=notice]')).to_have_count(0)
            expect(page.locator('#accountRole')).to_have_text('Revendedor')
            browser.close()
