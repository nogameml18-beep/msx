"""Browser contract for the new monthly dashboard, including Android access."""
import os
import re
import time
import unittest
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from admin_v2_page import render


class AdminMultiplatformUiTests(unittest.TestCase):
    def test_four_tabs_filters_secure_actions_and_finance_on_mobile_and_desktop(self):
        now = int(time.time())
        android = dict(code='123456789A', mac='02:12:34:56:78:9A', native_mac='06:D5:D4:BB:50:70',
                       name='Lúcia Costa', group_id=2, expires=now+60000, has_catalog=True, category='annual',
                       platform='android_tv', last_seen_at=now-120)
        devices = [android,
                   dict(code='ABCDEF1234', mac='02:AB:CD:EF:12:34', name='Roberto', expires=now+86400,
                        group_id=3, platform='msx_lg', blocked=True),
                   dict(code='0000000001', mac='02:00:00:00:00:01', name='Cliente vencido',
                        expires=now-86400, platform='msx_samsung')]
        calls = []
        def serve(route):
            path = urlsplit(route.request.url).path
            body = route.request.post_data_json if route.request.method == 'POST' else None
            if body is not None:
                calls.append((path,body))
            if path == '/admin':
                return route.fulfill(content_type='text/html; charset=utf-8', body=render())
            if path == '/api/admin/playlists' and body and body.get('action')=='list':
                rows=[dict(id='primary',name='Principal <roteiro>',selected=True,count=20,
                           url='https://private.invalid/password')]
                if not any(data.get('action')=='remove' for _,data in calls):
                    rows.append(dict(id='reserve',name='Reserva',ready=True,count=5))
                if not any(data.get('action')=='retry' for _,data in calls):
                    rows.append(dict(id='failed-list',name='Lista com falha',state='failed',
                        failure_reason='Provedor limitou acesso (HTTP 429)',retry_after_seconds=1,retry_job_id='a'*32,
                        message='https://private.invalid/password?token=secret'))
                return route.fulfill(json=rows)
            result = {
                '/api/admin/devices': devices,
                '/api/admin/account': dict(role='admin',email='operator@example.test',monthly_enabled=True),
                '/api/admin/client-groups': [dict(id=2,name='Norte'),dict(id=3,name='Sul')],
                '/api/admin/dashboard/summary': dict(credits=8),
                '/api/admin/credits': dict(network=[dict(group_id=2,name='Norte',balance=8,enabled=True)]),
                '/api/admin/credits/history': dict(count=1,page=1,pages=1,wallets=[dict(id=2,name='Norte')],
                    rows=[dict(type='activation_annual',amount=-1,reseller_name='Norte',created_at=now)]),
                '/api/admin/playlists': [dict(id='primary', selected=True, url='https://private.invalid/password')],
            }.get(path,dict(ok=True,expires=now+30*86400))
            return route.fulfill(json=result)

        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport={'width':360,'height':800},has_touch=True)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://whovision.invalid/**',serve)
            page.goto('http://whovision.invalid/admin')
            expect(page.get_by_role('navigation').get_by_role('button')).to_have_count(4)
            expect(page.get_by_role('heading',name='Saldo de créditos')).to_be_visible()
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            expect(page.locator('.recent')).to_contain_text('Android TV')
            expect(page.locator('.recent')).to_contain_text(android['native_mac'])
            self.assertEqual(round(page.locator('#nav').bounding_box()['y']+
                                   page.locator('#nav').bounding_box()['height']),800)
            page.locator('[data-filter="soon"]').click()
            expect(page.locator('.client')).to_have_count(1)
            expect(page.locator('.client')).to_contain_text('Lúcia Costa')
            page.locator('.filterbar [data-filter=all]').click()
            search=page.get_by_label('Buscar cliente',exact=True)
            search.fill('06-d5-d4-bb-50-70')
            expect(page.locator('.client')).to_have_count(1)
            search.fill('norte')
            expect(page.locator('.client')).to_have_count(1)
            row=page.locator('.client')
            row.get_by_role('button',name='Renovar (+30d)').click()
            modal=page.get_by_role('dialog')
            modal.get_by_role('button',name='Confirmar renovação').click()
            expect(page.locator('#toast')).to_contain_text('Renovação registrada')
            sent=next(body for path,body in calls if path.endswith('/actions'))
            self.assertEqual(sent['plan'],'monthly')
            self.assertRegex(sent['request_id'],r'^[a-f0-9]{32}$')
            row.get_by_role('button',name='M3U',exact=True).click()
            expect(modal.get_by_label('Nova URL M3U')).to_have_value('')
            self.assertNotIn('private.invalid',modal.inner_html())
            modal.get_by_label('Nova URL M3U').fill('https://provider.invalid/get.php?type=m3u_plus')
            modal.get_by_role('button',name='Salvar lista').click()
            expect(page.locator('#toast')).to_contain_text('Lista enviada')
            self.assertIn(('/api/admin/playlists',dict(code=android['code'],action='refresh',playlist='primary',
                url='https://provider.invalid/get.php?type=m3u_plus',apply_on_device=True)),calls)
            row.get_by_role('button',name='Opções do cliente').click()
            expect(modal.get_by_role('button',name='Gerenciar vínculo Android')).to_have_count(0)
            expect(modal.get_by_role('button',name=re.compile('Aprovar|Identificar|Buscar pedidos'))).to_have_count(0)
            expect(modal.get_by_text('Forçar logout')).to_have_count(0)
            modal.get_by_role('button',name='Gerenciar listas').click()
            expect(modal.get_by_role('heading',name='Listas do cliente')).to_be_visible()
            expect(modal.get_by_text('Principal <roteiro>',exact=True)).to_be_visible()
            expect(modal.get_by_text('Em uso · 20 itens')).to_be_visible()
            self.assertNotIn('private.invalid',modal.inner_html())
            failed=modal.locator('.entry').filter(has_text='Lista com falha')
            expect(failed).to_contain_text('Falha na importação')
            expect(failed).to_contain_text('Provedor limitou acesso (HTTP 429)')
            expect(failed.get_by_role('button',name='Reimportar')).to_be_disabled()
            expect(failed.get_by_role('button',name='Reimportar')).to_be_enabled()
            failed.get_by_role('button',name='Reimportar').click()
            expect(page.locator('#toast')).to_contain_text('Lista enfileirada para reimportação')
            self.assertIn(('/api/admin/playlists',dict(action='retry',code=android['code'],playlist='failed-list',job='a'*32)),calls)
            modal.get_by_role('button',name='Excluir Reserva').click()
            expect(modal.get_by_role('heading',name='Excluir lista permanentemente')).to_be_visible()
            self.assertFalse(any(data.get('action')=='remove' for _,data in calls))
            modal.get_by_role('button',name='Excluir permanentemente').click()
            expect(page.locator('#toast')).to_contain_text('Lista excluída permanentemente')
            self.assertIn(('/api/admin/playlists',dict(action='remove',code=android['code'],playlist='reserve')),calls)
            row.get_by_role('button',name='Opções do cliente').click()
            modal.get_by_role('button',name='Gerenciar listas').click()
            expect(modal.get_by_role('button',name='Excluir Reserva')).to_have_count(0)
            modal.get_by_role('button',name='Adicionar lista').click()
            modal.get_by_label('Nome da lista').fill('Lista nova')
            modal.get_by_label('URL M3U').fill('https://example.invalid/nova.m3u')
            modal.get_by_role('button',name='Adicionar lista').click()
            expect(page.locator('#toast')).to_contain_text('Lista adicionada')
            self.assertIn(('/api/admin/playlists',dict(action='add',code=android['code'],name='Lista nova',
                url='https://example.invalid/nova.m3u')),calls)
            row.get_by_role('button',name='Opções do cliente').click()
            modal.get_by_role('button',name='Cancelar').click()
            page.get_by_role('button',name='Ativar',exact=True).click()
            expect(page.get_by_role('heading',name='Ativação mensal')).to_be_visible()
            expect(page.locator('#m3uUrl')).to_have_attribute('required','')
            expect(page.locator('#installationHelp')).to_have_count(0)
            expect(page.get_by_role('button',name=re.compile('Aprovar|Identificar|Buscar pedidos'))).to_have_count(0)
            page.get_by_role('button',name='Revendas',exact=True).click()
            expect(page.get_by_role('button',name='+ Nova revenda')).to_be_visible()
            page.get_by_role('button',name='Extrato',exact=True).click()
            expect(page.locator('#historyKind')).to_be_visible()
            expect(page.locator('#funds')).to_contain_text('Ativação (histórico)')
            expect(page.get_by_text('Ativação anual',exact=True)).to_have_count(0)
            page.set_viewport_size({'width':1280,'height':720})
            self.assertEqual(round(page.locator('#nav').bounding_box()['x']),0)
            self.assertEqual(errors,[])
            screenshot=os.getenv('WV_ADMIN_SCREENSHOT')
            if screenshot:
                page.locator('[data-nav=home]').click()
                page.set_viewport_size({'width':390,'height':844})
                page.screenshot(path=screenshot)
            browser.close()
