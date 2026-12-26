"""Client workspace: responsive UI, safe actions and real API contracts."""
import os
import re
import time
import unittest
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from admin_v2_page import render
import server
import test_catalog_api as fixture


class ClientDetailUi(unittest.TestCase):
    def test_responsive_full_client_workspace_and_safe_playlist_operations(self):
        now=int(time.time())
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            for width,height in ((320,720),(390,844),(1280,850)):
                with self.subTest(width=width):
                    d=dict(code='aaaaaaaaaa',name='Cliente demonstração',native_mac='02:00:00:00:12:34',platform='android_tv',platform_observed_at=now-120,
                           category='monthly',expires=now+86400*15,last_seen_at=now-120,group_id=2,
                           customer_whatsapp='5511999990000',notes='Revisar renovação',mac_password_protected=True,has_catalog=True)
                    other=dict(code='bbbbbbbbbb',name='Outro cliente',native_mac='02:00:00:00:12:35',expires=0,group_id=2)
                    rows=[dict(id=d['code'],name='Lista principal',state='ready',ready=True,selected=True,count=460,mode='m3u',
                               url='https://private.invalid/secret'),dict(id='reserve',name='Reserva',state='ready',ready=True,selected=False,count=50,mode='xtream'),
                          dict(id='failed',name='Lista com falha',state='failed',failure_reason='Limite HTTP 429',retry_after_seconds=0,retry_job_id='a'*32)]
                    calls=[];errors=[]
                    page=browser.new_page(viewport=dict(width=width,height=height),has_touch=width<700)
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    def serve(route):
                        path=urlsplit(route.request.url).path
                        if path=='/admin':return route.fulfill(content_type='text/html',body=render())
                        data=route.request.post_data_json if route.request.method=='POST' else None
                        if data is not None: calls.append((path,data))
                        if path=='/api/admin/clients' and data:
                            d.update(name=data['name'],customer_whatsapp=data['customer_whatsapp'],notes=data['notes'])
                            return route.fulfill(json=dict(ok=True))
                        if path=='/api/admin/devices/'+d['code']+'/config' and data:
                            for r in rows:r['selected']=r['id']==data['playlist_id']
                            return route.fulfill(json=dict(ok=True))
                        if path=='/api/admin/playlists':
                            act=data['action']
                            if act=='list':return route.fulfill(json=rows if data['code']==d['code'] else [])
                            if act=='rename':next(r for r in rows if r['id']==data['playlist'])['name']=data['name']
                            if act=='add': rows.append(dict(id='new',name=data['name'],state='ready',ready=True,count=10))
                            if act=='remove':rows[:]=[r for r in rows if r['id']!=data['playlist']]
                            if act=='retry':next(r for r in rows if r['id']==data['playlist']).update(state='ready',ready=True,count=9)
                            return route.fulfill(json=dict(ok=True,state='ready'))
                        return route.fulfill(json={
                            '/api/admin/account':dict(role='admin',email='operator@example.test'),
                            '/api/admin/devices':[d,other],'/api/admin/client-groups':[dict(id=2,name='Revenda teste')],
                            '/api/admin/dashboard/summary':dict(credits=7)
                        }.get(path,dict(ok=True)))
                    page.route('http://whovision.invalid/**',serve)
                    page.goto('http://whovision.invalid/admin')
                    page.locator('[data-nav=clients]').click()
                    page.locator('#search').fill('demonstração')
                    expect(page.locator('.client')).to_have_count(1)
                    page.locator('[data-client-action=detail]').click()
                    expect(page.locator('#page h1')).to_have_text(d['name'])
                    expect(page.locator('#nav button')).to_have_count(4)
                    expect(page.locator('#detailIdentity')).to_contain_text(d['native_mac'])
                    expect(page.locator('#detailIdentity')).to_contain_text('Android TV')
                    expect(page.locator('#detailIdentity')).to_contain_text('Mensal · 30 dias')
                    expect(page.locator('#detailSecurity')).to_contain_text('MAC protegido')
                    expect(page.locator('#detailPlaylistCount')).to_have_text('3')
                    expect(page.locator('#detailPlaylists .entry')).to_have_count(3)
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertNotIn('private.invalid',page.locator('body').inner_html())
                    self.assertFalse(any(p!='/api/admin/playlists' or data['action']!='list' for p,data in calls))
                    # Existing enrolled Android: administrative authorization
                    # is explicit, never runs on viewing the record or cancel.
                    reconnect=page.get_by_role('button',name='Reconectar aplicativo')
                    expect(reconnect).to_be_visible()
                    reconnect.click()
                    modal=page.locator('#operation')
                    expect(modal).to_contain_text('sessão anterior')
                    modal.get_by_role('button',name='Cancelar').click()
                    self.assertFalse(any(data.get('action')=='force_logout' for p,data in calls))
                    reconnect.click()
                    modal.get_by_role('button',name='Confirmar reconexão').click()
                    expect(modal).to_be_hidden()
                    self.assertIn(('/api/admin/devices/'+d['code']+'/actions',{'action':'force_logout','restore_playlist':True}),calls)
                    if width==1280 and os.getenv('WV_CLIENT_DETAIL_SCREENSHOTS'):
                        page.mouse.move(width-2,2);page.wait_for_timeout(200)
                        page.screenshot(path='client-detail-desktop.png',full_page=True)
                    if width==390 and os.getenv('WV_CLIENT_DETAIL_SCREENSHOTS'):
                        page.mouse.move(width-2,2);page.wait_for_timeout(200)
                        page.screenshot(path='client-detail-mobile.png')
                        page.locator('#detailPlaylists').scroll_into_view_if_needed()
                        page.mouse.move(width-2,2);page.wait_for_timeout(150)
                        page.screenshot(path='client-detail-mobile-listas.png')
                    page.locator('#detailName').fill('Cliente atualizado')
                    page.locator('#detailNotes').fill('Nota interna')
                    page.locator('#detailSave').click()
                    expect(page.locator('#detailSaveStatus')).to_have_text('Dados salvos.')
                    expect(page.locator('#page h1')).to_have_text('Cliente atualizado')
                    self.assertIn(('/api/admin/clients',dict(action='edit',code=d['code'],name='Cliente atualizado',customer_whatsapp=d['customer_whatsapp'],notes='Nota interna')),calls)
                    reserved=page.locator('.playlistEntry').filter(has_text='Reserva')
                    reserved.get_by_role('button',name='Usar lista').click()
                    modal.get_by_role('button',name='Cancelar').click()
                    self.assertFalse(any(path.endswith('/config') for path,data in calls))
                    reserved.get_by_role('button',name='Usar lista').click()
                    modal.get_by_role('button',name='Confirmar seleção').click()
                    expect(reserved).to_contain_text('Em uso')
                    self.assertIn(('/api/admin/devices/'+d['code']+'/config',{'playlist_id':'reserve'}),calls)
                    # Restore primary for the existing alternate list replacement assertions.
                    primary=page.locator('.playlistEntry').filter(has_text='Lista principal')
                    primary.get_by_role('button',name='Usar lista').click()
                    modal.get_by_role('button',name='Confirmar seleção').click()
                    expect(primary).to_contain_text('Em uso')
                    reserved.get_by_role('button',name='Renomear').click()
                    modal=page.locator('#operation')
                    modal.locator('#detailPlaylistName').fill('Lista reserva')
                    modal.get_by_role('button',name='Salvar nome').click()
                    expect(page.locator('#detailPlaylists')).to_contain_text('Lista reserva')
                    reserved=page.locator('.playlistEntry').filter(has_text='Lista reserva')
                    reserved.get_by_role('button',name='Substituir URL').click()
                    expect(modal.locator('#detailSourceUrl')).to_have_value('')
                    modal.locator('#detailSourceUrl').fill('https://provider.invalid/nova.m3u')
                    modal.get_by_role('button',name='Salvar nova origem').click()
                    expect(modal).to_be_hidden()
                    self.assertIn(('/api/admin/playlists',dict(action='refresh',code=d['code'],playlist='reserve',url='https://provider.invalid/nova.m3u',apply_on_device=False)),calls)
                    self.assertNotIn('provider.invalid',page.locator('body').inner_html())
                    page.locator('.playlistEntry').filter(has_text='Lista com falha').get_by_role('button',name='Reimportar').click()
                    expect(page.locator('.playlistEntry').filter(has_text='Lista com falha')).to_contain_text('Disponível')
                    page.locator('#detailAddPlaylist').click()
                    modal.locator('#addedListName').fill('Adicional')
                    modal.locator('#addedListUrl').fill('https://provider.invalid/adicional')
                    modal.get_by_role('button',name='Adicionar lista').click()
                    expect(page.locator('#detailPlaylistCount')).to_have_text('4')
                    page.locator('#detailPlaylists').get_by_role('button',name='Excluir Adicional').click()
                    expect(modal).to_contain_text('Excluir lista permanentemente')
                    self.assertFalse(any(data['action']=='remove' for path,data in calls if path.endswith('/playlists')))
                    modal.get_by_role('button',name='Excluir permanentemente').click()
                    expect(page.locator('#detailPlaylistCount')).to_have_text('3')
                    page.locator('#detailBack').click()
                    expect(page.locator('#search')).to_have_value('demonstração')
                    page.locator('#search').fill('Outro')
                    page.locator('[data-client-action=detail]').click()
                    expect(page.locator('#page h1')).to_have_text('Outro cliente')
                    expect(page.locator('#detailPlaylistCount')).to_have_text('0')
                    expect(page.locator('#detailPlaylists')).to_contain_text('Nenhuma lista cadastrada.')
                    self.assertEqual(errors,[])
                    page.close()
            browser.close()


class PremiumResellerUi(unittest.TestCase):
    def test_reseller_summary_real_wallet_values_and_mobile_layout(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=320,height=720))
            def serve(route):
                path=urlsplit(route.request.url).path
                if path=='/admin':return route.fulfill(content_type='text/html',body=render())
                data={
                    '/api/admin/account':dict(role='admin',email='operator@example.test'),
                    '/api/admin/devices':[], '/api/admin/client-groups':[],
                    '/api/admin/dashboard/summary':dict(credits=0),
                    '/api/admin/credits':dict(network=[
                        dict(group_id=11,name='Revenda A',enabled=True,balance=100,monthly_enabled=False),
                        dict(group_id=12,name='Revenda B',enabled=False,balance=21,monthly_enabled=True,
                             monthly_day_wallet=dict(enabled=True,available_days=45))
                    ],wallets=[])
                }
                return route.fulfill(json=data.get(path,dict(ok=True)))
            page.route('http://whovision.invalid/**',serve)
            page.goto('http://whovision.invalid/admin')
            page.locator('[data-nav=resellers]').click()
            cards=page.locator('.resellerPremium')
            expect(cards).to_have_count(2)
            first=cards.filter(has_text='Revenda A')
            second=cards.filter(has_text='Revenda B')
            expect(first).to_contain_text('100')
            expect(first).not_to_contain_text('Não habilitada')
            expect(first.get_by_role('button',name='Entrar')).to_be_visible()
            expect(second).to_contain_text('45 dias')
            expect(second).to_contain_text('Suspensa')
            expect(second.get_by_role('button',name='Entrar')).to_have_count(0)
            expect(second.get_by_role('link',name='Gerenciar')).to_have_attribute('href','/admin/reseller?group_id=12')
            for width in (320,390,1280):
                page.set_viewport_size(dict(width=width,height=844))
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            browser.close()


class ClientDetailRealApi(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    def test_reconnect_native_appliance_keeps_catalog_and_requires_confirmation(self):
        import http.client,json
        origin=f'http://127.0.0.1:{self.http.server_port}'
        mac='02:12:34:56:78:9A'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            response=page.request.post(origin+'/api/admin/update',data=dict(action='activate',code=mac,
                m3u_url='https://example.invalid/catalog',name='Reconexão teste',days=30))
            self.assertEqual(response.status,200,response.text())
            with server.connect() as db:
                code=db.execute('SELECT device FROM android_device_cloud WHERE native_mac=?',(mac,)).fetchone()[0]
                original=tuple(db.execute('SELECT expires,playlist FROM devices WHERE code=?',(code,)).fetchone())
            def session_open():
                server.PUBLIC='https://tv.whovision.invalid'
                con=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
                try:
                    con.request('POST','/api/android/device/session',body=json.dumps({'native_mac':mac,'action':'open'}),
                        headers={'Content-Type':'application/json','Origin':server.PUBLIC})
                    res=con.getresponse();return res.status,json.loads(res.read())
                finally:con.close();server.PUBLIC=''
            status, first=session_open();self.assertEqual(status,200)
            detached=page.request.post(origin+'/api/device/playlists/detach',data={'token':first['token']})
            self.assertEqual(detached.status,200,detached.text())
            self.assertFalse(server.CATALOG_V3.playlist_rows(code)[0]['selected'])
            page.reload();page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            btn=page.get_by_role('button',name='Reconectar aplicativo');expect(btn).to_be_visible()
            btn.click();modal=page.locator('#operation');modal.get_by_role('button',name='Cancelar').click()
            self.assertEqual(session_open()[0],409)
            btn.click();modal.get_by_role('button',name='Confirmar reconexão').click()
            expect(modal).to_be_hidden()
            status, second=session_open();self.assertEqual(status,200)
            self.assertEqual(second['code'],code);self.assertNotEqual(first['token'],second['token'])
            self.assertTrue(server.CATALOG_V3.playlist_rows(code)[0]['selected'])
            self.assertEqual(session_open()[0],409)
            with server.connect() as db:
                self.assertEqual(tuple(db.execute('SELECT expires,playlist FROM devices WHERE code=?',(code,)).fetchone()),original)
            browser.close()

    def test_authenticated_version_refreshes_open_detail_without_losing_draft(self):
        import http.client,json
        origin=f'http://127.0.0.1:{self.http.server_port}'
        mac='02:12:34:56:78:9A'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            response=page.request.post(origin+'/api/admin/update',data=dict(action='activate',code=mac,
                m3u_url='https://example.invalid/catalog',name='Versão teste',days=30))
            self.assertEqual(response.status,200,response.text())
            server.PUBLIC='https://tv.whovision.invalid'
            con=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                con.request('POST','/api/android/device/session',body=json.dumps({'native_mac':mac,'action':'open'}),
                    headers={'Content-Type':'application/json','Origin':server.PUBLIC})
                res=con.getresponse();opened=json.loads(res.read());self.assertEqual(res.status,200)
            finally:con.close();server.PUBLIC=''
            page.reload();page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            expect(page.locator('#detailInstalledVersion')).to_have_text('Não informada')
            page.locator('#detailNotes').fill('Rascunho não salvo')
            response=page.request.post(origin+'/api/device/status',data=dict(token=opened['token'],native_mac=mac,
                platform='android_mobile',app_version='2.0.18-native-preview-debug',supports_v3=True,supports_xtream=True))
            self.assertEqual(response.status,200,response.text())
            expect(page.locator('#detailInstalledVersion')).to_have_text('2.0.18-native-preview-debug',timeout=12000)
            expect(page.locator('#detailPlatformValue')).to_have_text('Android Mobile')
            expect(page.locator('#detailNotes')).to_have_value('Rascunho não salvo')
            expect(page.locator('#detailNotes')).to_be_focused()
            browser.close()

    def test_auto_monthly_appears_in_open_panel_without_reload(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            response=page.request.post(origin+'/api/admin/provider',data=dict(action='add',url='http://good.example.invalid'))
            self.assertEqual(response.status,200,response.text())
            page.locator('[data-nav=clients]').click()
            device=page.request.post(origin+'/api/device/register',data={}).json()
            provider=server.CATALOG_V3.provider.config()['code']
            response=page.request.post(origin+'/api/device/provider/connect',data=dict(token=device['token'],
                provider=provider,username='alice',password='fixture'))
            self.assertEqual(response.status,202,response.text())
            card=page.locator('.client').filter(has_text=device['mac'])
            expect(card).to_contain_text('Mensal',timeout=10000)
            expect(card.locator('.clientStatus')).to_have_text('Ativo')
            card.get_by_role('button',name='Editar cliente').click()
            expect(page.locator('#detailIdentity')).to_contain_text('Mensal')
            expect(page.locator('#detailIdentity').get_by_role('button',name='Alterar vencimento')).to_be_visible()
            browser.close()

    def test_contact_and_catalog_form_preserve_license_and_use_existing_api(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            response=page.request.post(origin+'/api/admin/update',data=dict(action='activate',code=d['code'],
                m3u_url='https://example.invalid/catalog',name='Registro de teste',days=30))
            self.assertEqual(response.status,200,response.text())
            with server.connect() as db:
                old=tuple(db.execute('SELECT expires,blocked,playlist FROM devices WHERE code=?',(d['code'],)).fetchone())
            page.reload();page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            expect(page.locator('#page h1')).to_have_text('Registro de teste')
            page.locator('#detailName').fill('Registro atualizado')
            page.locator('#detailNotes').fill('Teste de integração')
            page.locator('#detailSave').click()
            expect(page.locator('#detailSaveStatus')).to_have_text('Dados salvos.')
            with server.connect() as db:
                self.assertEqual(tuple(db.execute('SELECT expires,blocked,playlist FROM devices WHERE code=?',(d['code'],)).fetchone()),old)
                self.assertEqual(db.execute('SELECT name FROM devices WHERE code=?',(d['code'],)).fetchone()[0],'Registro atualizado')
                self.assertEqual(db.execute('SELECT notes FROM client_meta WHERE code=?',(d['code'],)).fetchone()[0],'Teste de integração')
            page.locator('#detailAddPlaylist').click()
            modal=page.locator('#operation')
            modal.locator('#addedListName').fill('Reserva de teste')
            modal.locator('#addedListUrl').fill('https://example.invalid/reserva')
            with page.expect_response(lambda r:r.url.endswith('/api/admin/playlists') and r.status==202):
                modal.get_by_role('button',name='Adicionar lista').click()
            expect(modal).to_be_hidden()
            expect(page.locator('#syncCenter')).to_be_visible()
            expect(page.locator('#syncCenter')).to_contain_text('Reserva de teste')
            expect(page.locator('#syncCenter')).to_have_attribute('data-expanded','false',timeout=6000)
            self.assertTrue(server.CATALOG_V3.process_one())
            expect(page.locator('#syncCenter .syncJob')).to_have_attribute('data-state','ready',timeout=10000)
            page.locator('[data-sync-dismiss]').click()
            expect(page.locator('#detailPlaylists')).to_contain_text('Reserva de teste')
            ready=page.locator('.playlistEntry').filter(has_text='Reserva de teste')
            expect(ready).to_contain_text(re.compile('Disponível|Em uso'),timeout=10000)
            self.assertNotIn('example.invalid/reserva',page.locator('body').inner_html())
            ready.get_by_role('button',name='Renomear').click()
            modal.locator('#detailPlaylistName').fill('Reserva renomeada')
            modal.get_by_role('button',name='Salvar nome').click()
            expect(page.locator('#detailPlaylists')).to_contain_text('Reserva renomeada')
            self.assertTrue(any(r['name']=='Reserva renomeada' for r in server.CATALOG_V3.playlist_rows(d['code'])))
            with server.connect() as db:
                self.assertEqual(tuple(db.execute('SELECT expires,blocked,playlist FROM devices WHERE code=?',(d['code'],)).fetchone()),old)
            browser.close()

    def test_premium_card_real_list_counts_and_reversible_trash(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            a=page.request.post(origin+'/api/device/register',data={}).json()
            b=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            activated=page.request.post(origin+'/api/admin/update',data=dict(action='activate',code=a['code'],
                m3u_url='https://example.invalid/catalog',name='Cliente ativo',days=30))
            self.assertEqual(activated.status,200,activated.text())
            jobs=server.CATALOG_V3
            job=jobs.add_playlist(a['code'],'Adicional','https://example.invalid/extra')
            # Registration/admin activation alone must not invent an MSX platform.
            initial=page.request.get(origin+'/api/admin/devices').json()
            self.assertIsNone(next(x for x in initial if x['code']==a['code'])['platform_observed_at'])
            self.assertIsNone(next(x for x in initial if x['code']==b['code'])['platform_observed_at'])
            boot=page.request.get(origin+'/api/device/bootstrap?mac='+a['mac']+'&platform=android_mobile',
                                  headers={'Authorization':'Bearer '+a['token']})
            self.assertEqual(boot.status,200,boot.text())
            with server.connect() as db:
                db.execute("UPDATE devices SET name='Cliente bloqueado',blocked=1 WHERE code=?",(b['code'],))
            response=page.request.get(origin+'/api/admin/devices')
            devices=response.json()
            record=next(x for x in devices if x['code']==a['code'])
            self.assertEqual(record['lists_count'],2)
            self.assertEqual(next(x for x in devices if x['code']==b['code'])['lists_count'],0)
            page.reload();page.locator('[data-nav=clients]').click()
            card=page.locator('.client').filter(has_text='Cliente ativo')
            other=page.locator('.client').filter(has_text='Cliente bloqueado')
            expect(card.locator('[data-status=active]')).to_have_text('Ativo')
            expect(card).to_contain_text(record['mac'])
            expect(card).to_contain_text('Android Mobile')
            expect(card.locator('[data-client-lists]')).to_have_text('2')
            expect(other.locator('[data-status=blocked]')).to_have_text('Bloqueado')
            expect(other).to_contain_text('Não identificado')
            expect(card.get_by_role('button',name='Editar cliente')).to_be_visible()
            expect(card.get_by_role('button',name='Excluir cliente')).to_be_visible()
            for width in (320,390,1280):
                page.set_viewport_size(dict(width=width,height=844))
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            page.set_viewport_size(dict(width=390,height=844))
            card.get_by_role('button',name='Excluir cliente').click()
            dialog=page.locator('#operation')
            expect(dialog).to_contain_text('Cliente ativo')
            dialog.get_by_role('button',name='Cancelar').click()
            expect(card).to_be_visible()
            card.get_by_role('button',name='Excluir cliente').click()
            dialog.get_by_role('button',name='Mover para lixeira').click()
            expect(card).to_have_count(0)
            with server.connect() as db:
                self.assertEqual(db.execute('SELECT archived FROM client_meta WHERE code=?',(a['code'],)).fetchone()[0],1)
                self.assertEqual(db.execute('SELECT blocked FROM devices WHERE code=?',(a['code'],)).fetchone()[0],1)
            self.assertTrue(any(x['id']==job['playlist'] for x in jobs.playlist_rows(a['code'])))
            page.locator('#clientTrash').click()
            expect(dialog).to_contain_text('Cliente ativo')
            dialog.get_by_role('button',name='Restaurar cliente').click()
            dialog.get_by_role('button',name='Restaurar acesso').click()
            expect(card).to_be_visible()
            with server.connect() as db:
                self.assertEqual(db.execute('SELECT archived FROM client_meta WHERE code=?',(a['code'],)).fetchone()[0],0)
                self.assertEqual(db.execute('SELECT blocked FROM devices WHERE code=?',(a['code'],)).fetchone()[0],0)
            browser.close()

    def test_monthly_expiry_preview_debit_and_replay(self):
        from datetime import datetime,timezone,timedelta
        import credits
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            d=page.request.post(origin+'/api/device/register',data={}).json()
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            now=int(time.time());old=now+30*86400
            with server.connect() as db:
                db.execute("INSERT INTO client_groups(id,name) VALUES(77,'Revenda fixture')")
                salt='0123456789abcdef0123456789abcdef'
                db.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES(?,?,?,?)',
                           (77,'fixture-days@example.invalid',salt,server.reseller_hash('fixture-password-123',salt)))
                db.execute('INSERT INTO monthly_access VALUES(77,1)')
                db.execute("UPDATE devices SET expires=?,name='Vencimento de teste' WHERE code=?",(old,d['code']))
                db.execute("""INSERT INTO client_meta(code,group_id,category) VALUES(?,77,'monthly')
                           ON CONFLICT(code) DO UPDATE SET group_id=77,category='monthly'""",(d['code'],))
            grant=page.request.post(origin+'/api/admin/monthly',data=dict(action='credit_grant',group_id=77,quantity=1,
                reason='Crédito de teste',request_id='test-days-http-grant-01'))
            self.assertEqual(grant.status,200,grant.text())
            self.assertEqual(grant.json()['available_days'],30)
            page.reload();page.locator('[data-nav=clients]').click()
            page.locator('[data-client-action=detail]').click()
            page.get_by_role('button',name='Alterar vencimento').click()
            dialog=page.locator('#operation')
            date=(datetime.fromtimestamp(old,timezone(timedelta(hours=-3)))+timedelta(days=1)).date().isoformat()
            dialog.locator('#expiryDate').fill(date)
            dialog.get_by_role('button',name='Calcular ajuste').click()
            expect(dialog.locator('#expiryQuote')).to_contain_text('0,033333 crédito',timeout=10000)
            with server.connect() as db:
                self.assertEqual(credits.monthly_day_wallet(db,77)['available_days'],30)
            with page.expect_response(lambda r:r.url.endswith('/api/admin/clients') and r.request.method=='POST' and
                (r.request.post_data_json or {}).get('action')=='expiry_adjust') as event:
                dialog.get_by_role('button',name='Confirmar alteração').click()
            result=event.value
            self.assertEqual(result.status,200,result.text())
            expect(dialog).to_be_hidden()
            self.assertEqual(result.json()['available_days'],29)
            replay=page.request.post(origin+'/api/admin/clients',data=result.request.post_data_json)
            self.assertEqual(replay.status,200,replay.text())
            self.assertTrue(replay.json()['replayed'])
            with server.connect() as db:
                self.assertEqual(credits.monthly_day_wallet(db,77)['available_days'],29)
                self.assertEqual(db.execute('SELECT expires FROM devices WHERE code=?',(d['code'],)).fetchone()[0],old+86400)
                self.assertEqual(credits.balance(db,77),0)
            history=page.request.get(origin+'/api/admin/credits/history?type=monthly_expiry_adjust&period=all&reseller_id=77').json()
            self.assertEqual(len(history['rows']),1)
            self.assertEqual(history['rows'][0]['amount_days'],-1)
            browser.close()

    def test_lists_opens_manager_and_reveals_authorized_fields(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        url='https://example.invalid/list?username=fixture%2Buser&password=fixture%26secret'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport=dict(width=390,height=844))
            d=page.request.post(origin+'/api/device/register',data={}).json()
            jobs=server.CATALOG_V3
            job=jobs.add_playlist(d['code'],'Lista fixture',url)
            self.assertTrue(jobs.process_one())
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('.metrics')).to_be_visible()
            page.locator('[data-nav=clients]').click()
            row=page.locator('.client')
            self.assertNotIn('fixture&secret',page.locator('body').inner_text())
            row.get_by_role('button',name='Listas',exact=True).click()
            modal=page.get_by_role('dialog',name='Gerenciamento de listas')
            expect(modal).to_be_visible()
            expect(modal.locator('#newListUrl')).to_have_count(0)
            expect(modal.locator('#clientPlaylists')).to_contain_text('Lista fixture')
            source=modal.locator('[data-access-body]')
            expect(source).to_contain_text(url,timeout=10000)
            expect(source).to_contain_text('fixture+user')
            expect(source).to_contain_text('fixture&secret')
            expect(source).to_contain_text('https://example.invalid')
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            modal.get_by_role('button',name='Cancelar').click()
            self.assertNotIn('fixture&secret',page.locator('body').inner_text())
            self.assertNotIn('fixture&amp;secret',page.locator('body').inner_html())
            browser.close()
