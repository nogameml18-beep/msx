"""End-to-end browser checks against the real WhoVision HTTP server.

Synthetic provider responses and a locally generated video are used so no
external credentials or licensed provider media enter the public CI logs.
"""
import os
import contextlib
import io
from http.client import HTTPConnection
import json
import re
import subprocess
import tempfile
import threading
import sys
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
import server
from catalog_jobs import CatalogJobs
from test_catalog_api import fake_open

class BrowserTests(unittest.TestCase):
    def test_admin_logout_discards_delayed_refresh(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':1280,'height':800})
                    def post(path,data):
                        r=context.request.post(url+path,data=data)
                        self.assertTrue(r.ok,f'{path}: {r.status}')
                        return r.json()
                    post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
                    device=post('/api/device/register',{})
                    post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Private client fixture','days':365})
                    page=context.new_page();page.goto(url+'/admin')
                    expect(page.locator('#app')).to_be_visible()
                    expect(page.locator('#page')).to_contain_text('Private client fixture')
                    # Delay an already-authorized response until after successful logout.
                    page.evaluate("""() => {
                        const original=window.fetch.bind(window);
                        window.fixtureHeld=false;
                        window.fetch=async (...args)=>{
                            const response=await original(...args);
                            if(args[0]==='/api/admin/devices'&&!window.fixtureHeld){
                                window.fixtureHeld=true;
                                await new Promise(resolve=>{window.fixtureRelease=resolve});
                            }
                            return response;
                        };
                    }""")
                    page.locator('#refresh').click()
                    page.wait_for_function('window.fixtureHeld && typeof window.fixtureRelease==="function"')
                    page.locator('#logout').click()
                    expect(page.locator('#login')).to_be_visible()
                    expect(page.locator('#page')).to_be_empty()
                    page.evaluate('window.fixtureRelease()')
                    page.wait_for_function("document.querySelector('#message').textContent.includes('Sessão alterada.')")
                    expect(page.locator('#app')).to_be_hidden()
                    expect(page.locator('#page')).to_be_empty()
                    page.locator('#email').fill('admin@example.invalid')
                    page.locator('#password').fill(server.PASSWORD)
                    page.locator('#loginForm button').click()
                    expect(page.locator('#app')).to_be_visible()
                    expect(page.locator('#page')).to_contain_text('Private client fixture')
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_reseller_manage_lists_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    admin=browser.new_context()
                    def api(context,path,data):
                        r=context.request.post(url+path,data=data)
                        self.assertTrue(r.ok,f'{path}: {r.status}')
                        return r.json()
                    api(admin,'/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
                    admin_page=admin.new_page()
                    admin_page.set_viewport_size({'width':390,'height':844})
                    admin_page.goto(url+'/admin')
                    expect(admin_page.locator('#app')).to_be_visible()
                    expect(admin_page.locator('#menu')).to_have_attribute('aria-expanded','false')
                    expect(admin_page.locator('#side')).to_be_hidden()
                    self.assertTrue(admin_page.locator('#side').evaluate('(e)=>e.inert'))
                    admin_page.locator('#bottomNav button[data-page="more"]').click()
                    expect(admin_page.locator('#menu')).to_have_attribute('aria-expanded','true')
                    expect(admin_page.locator('#nav button[data-page="home"]')).to_be_focused()
                    admin_page.keyboard.press('Escape')
                    expect(admin_page.locator('#side')).to_be_hidden()
                    expect(admin_page.locator('#bottomNav button[data-page="more"]')).to_be_focused()
                    admin_page.locator('#menu').click()
                    expect(admin_page.locator('#menu')).to_have_attribute('aria-expanded','true')
                    expect(admin_page.locator('#nav button[data-page="home"]')).to_be_focused()
                    admin_page.keyboard.press('Escape')
                    expect(admin_page.locator('#menu')).to_be_focused()
                    admin_page.locator('#menu').click()
                    admin_page.locator('#nav button[data-page="diagnostics"]').click()
                    expect(admin_page.get_by_role('heading',name='Diagnóstico operacional')).to_be_visible()
                    expect(admin_page.get_by_text('Leitura disponível',exact=True)).to_have_count(2)
                    admin_page.get_by_role('link',name='Atualizar diagnóstico').click()
                    expect(admin_page.get_by_role('heading',name='Diagnóstico operacional')).to_be_visible()
                    self.assertTrue(admin_page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    admin_page.get_by_role('link',name='Voltar ao painel').click()
                    expect(admin_page.locator('#app')).to_be_visible()
                    admin_page.close()
                    group=api(admin,'/api/admin/subresellers',{'name':'List reseller','email':'list@example.invalid','password':'fixture-password-123'})['group_id']
                    device=api(admin,'/api/device/register',{})
                    api(admin,'/api/admin/update',{'action':'activate','code':device['code'],'name':'List client','days':365})
                    api(admin,'/api/admin/clients',{'action':'edit','code':device['code'],'name':'List client','category':'annual','group_id':group})
                    context=browser.new_context(viewport={'width':390,'height':844})
                    api(context,'/api/admin/login',{'email':'list@example.invalid','password':'fixture-password-123'})
                    api(context,'/api/admin/reseller-provider',{'action':'add','group_id':group,'url':'https://example.invalid'})
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin')
                    expect(page.locator('#app')).to_be_visible()
                    expect(page.locator('#nav button[data-page="diagnostics"]')).to_have_count(0)
                    page.locator('#bottomNav button[data-page="clients"]').click()
                    page.locator('.clientIdentity').click()
                    page.locator('[data-action="list"]').click()
                    page.locator('#listName').fill('Principal')
                    page.locator('#listUrl').fill('https://example.invalid/catalog')
                    with page.expect_response(lambda r:r.url.endswith('/api/admin/playlists') and r.request.post_data_json.get('action')=='add') as response:
                        page.locator('#playlistForm button').click()
                    self.assertEqual(response.value.status,202)
                    self.assertTrue(server.CATALOG_V3.process_one())
                    expect(page.locator('#playlistRows')).to_contain_text('Disponível',timeout=15000)
                    expect(page.locator('#playlistRows')).to_contain_text('Principal')
                    page.once('dialog',lambda d:d.accept('Reserva'))
                    page.locator('[data-pl="rename"]').click()
                    expect(page.locator('#playlistRows')).to_contain_text('Reserva')
                    page.once('dialog',lambda d:d.accept())
                    page.locator('[data-pl="remove"]').click()
                    expect(page.locator('[data-pl="remove"]')).to_have_count(0)
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_authorized_provider_login_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    tv=context.new_page();admin=context.new_page();errors=[]
                    for p in (tv,admin):p.on('pageerror',lambda e:errors.append(str(e)))
                    tv.goto(url+'/tv')
                    expect(tv.locator('#code')).not_to_have_text('— — —')
                    token=tv.evaluate("localStorage.getItem('wv_device_token')")
                    device=context.request.post(url+'/api/device/status',data={'token':token}).json()
                    admin.goto(url+'/admin')
                    admin.locator('#email').fill('admin@example.invalid')
                    admin.locator('#password').fill(server.PASSWORD)
                    admin.locator('#loginForm button').click()
                    expect(admin.locator('#app')).to_be_visible()
                    def api(path,payload):
                        r=context.request.post(url+path,data=payload)
                        self.assertTrue(r.ok,f'{path}: {r.status}')
                        return r.json()
                    api('/api/admin/provider',{'action':'add','url':'https://example.invalid'})
                    api('/api/admin/update',{'action':'activate','code':device['code'],'name':'Browser provider','days':365})
                    admin.locator('#refresh').click()
                    admin.locator('#bottomNav button[data-page="clients"]').click()
                    expect(admin.locator('.clientIdentity')).to_contain_text('Browser provider')
                    admin.locator('.clientIdentity').click()
                    admin.once('dialog',lambda d:d.accept())
                    admin.locator('[data-action="providerLogin"]').click()
                    expect(admin.locator('[data-action="providerLogin"]')).to_have_text('Revogar conexão por provedor')
                    tv.reload()
                    expect(tv.locator('#providerLoginForm')).to_be_visible()
                    tv.locator('#connect-provider').fill('whovision')
                    tv.locator('#connect-username').fill('alice')
                    tv.locator('#connect-password').fill('fixture')
                    with tv.expect_response(lambda r:r.url.endswith('/api/device/provider/connect')) as response:
                        tv.locator('#providerLoginForm button').click()
                    self.assertEqual(response.value.status,202)
                    self.assertTrue(server.CATALOG_V3.process_one())
                    expect(tv.locator('#providerLoginForm')).to_have_count(0,timeout=15000)
                    state=api('/api/device/status',{'token':token})
                    self.assertEqual(state['catalog_mode'],'xtream')
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_annual_navigation_and_client_lists(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':1280,'height':800})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    device=context.request.post(url+'/api/device/register',data={}).json()
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin')
                    expect(page.locator('#nav [data-page="lists"]')).to_have_count(0)
                    expect(page.locator('#nav [data-page="activation"]')).to_contain_text('Ativação anual')
                    page.locator('#nav [data-page="activation"]').click()
                    expect(page.locator('#days')).to_have_value('365')
                    self.assertTrue(page.locator('#days').evaluate('(e)=>e.readOnly'))
                    page.locator('#activationCode').fill(device['code'])
                    page.locator('#customer').fill('Annual fixture')
                    page.once('dialog',lambda d:d.accept())
                    with page.expect_response(lambda r:r.url.endswith('/api/admin/update')) as response:
                        page.locator('#activateForm button').click()
                    self.assertEqual(response.value.status,200)
                    with server.connect() as db:
                        self.assertEqual(db.execute('SELECT category FROM client_meta WHERE code=?',(device['code'],)).fetchone()[0],'annual')
                    page.locator('#nav [data-page="clients"]').click()
                    page.locator('.clientIdentity').click()
                    page.locator('[data-action="list"]').click()
                    expect(page.locator('#playlistForm')).to_be_visible()
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_provider_dns_probe_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    r=context.request.post(url+'/api/admin/subresellers',data={'name':'Probe fixture','email':'probe@example.invalid','password':'fixture-password-123'})
                    self.assertTrue(r.ok)
                    group=r.json()['group_id']
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/reseller-provider?group_id='+str(group))
                    expect(page.locator('#content')).to_be_visible()
                    page.locator('#url').fill('https://example.invalid')
                    page.locator('#save').click()
                    expect(page.locator('#rows')).to_contain_text('https://example.invalid')
                    page.get_by_role('button',name='Testar',exact=True).click()
                    expect(page.locator('#testPanel')).to_be_visible()
                    page.locator('#testUser').fill('alice')
                    page.locator('#testPassword').fill('fixture')
                    page.locator('#testSubmit').click()
                    expect(page.locator('#testStatus')).to_contain_text('Servidor aceitou as credenciais')
                    expect(page.locator('#testPassword')).to_have_value('')
                    page.locator('#testUser').fill('bad')
                    page.locator('#testPassword').fill('fixture')
                    page.locator('#testSubmit').click()
                    expect(page.locator('#testStatus')).to_contain_text('Servidor indisponível ou credenciais não aceitas')
                    page.locator('#testCancel').click()
                    expect(page.locator('#testPanel')).to_be_hidden()
                    page.locator('#url').fill('https://new.example.invalid')
                    page.locator('#save').click()
                    expect(page.locator('#rows')).to_contain_text('https://new.example.invalid')
                    device=context.request.post(url+'/api/device/register',data={}).json()
                    r=context.request.post(url+'/api/admin/clients',data={'action':'edit','code':device['code'],'name':'DNS migration','category':'unclassified','group_id':group})
                    self.assertTrue(r.ok)
                    server.CATALOG_V3.enqueue(device['code'],'https://example.invalid/get.php?username=alice&password=fixture&type=m3u_plus&output=m3u8')
                    self.assertTrue(server.CATALOG_V3.process_one())
                    page.locator('#migrationOld').select_option(label='https://example.invalid')
                    page.locator('#migrationNew').select_option(label='https://new.example.invalid')
                    page.locator('#migrationPreview').click()
                    expect(page.locator('#migrationStatus')).to_contain_text('1 listas encontradas')
                    page.locator('#migrationRows input').check()
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#migrationStart').click()
                    expect(page.locator('#migrationStatus')).to_contain_text('1 listas enfileiradas')
                    self.assertTrue(server.CATALOG_V3.process_one())
                    page.locator('#migrationRefresh').click()
                    expect(page.locator('#migrationJobs')).to_contain_text('Concluída')

                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_monthly_finance_report_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            server.DB=Path(temp)/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':1280,'height':800})
                    def api(path,data):
                        r=context.request.post(url+path,data=data)
                        self.assertTrue(r.ok,f'{path}: {r.status}')
                        return r.json()
                    api('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
                    group=api('/api/admin/subresellers',{'name':'Finance fixture','email':'finance@example.invalid','password':'fixture-password-123','monthly':True})['group_id']
                    device=api('/api/device/register',{})
                    api('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Monthly fixture','group_id':group,'category':'unclassified'})
                    for i in range(2):
                        api('/api/admin/monthly',{'action':'activate','code':device['code'],'request_id':'finance-browser-'+str(i)+'-0000'})
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin')
                    expect(page.locator('#app')).to_be_visible()
                    page.locator('#nav button[data-page="finance"]').click()
                    expect(page.locator('#status')).to_have_text('Extrato atualizado.')
                    expect(page.locator('#totals .metric strong')).to_have_text(['2','1','1','1'])
                    expect(page.locator('#active .metric strong')).to_have_text(['0','1','0','0','1'])
                    expect(page.locator('#groups')).to_contain_text('Finance fixture')
                    period=page.locator('#period').input_value()
                    page.set_viewport_size({'width':390,'height':844})
                    page.locator('#scope').select_option(str(group))
                    page.locator('#apply').click()
                    expect(page.locator('#status')).to_have_text('Extrato atualizado.')
                    expect(page.locator('#scope')).to_have_value(str(group))
                    page.locator('#period').fill('2000-01')
                    page.locator('#apply').click()
                    expect(page.locator('#totals .metric strong')).to_have_text(['0','0','0','0'])
                    expect(page.locator('#history')).to_contain_text('Nenhuma movimentação registrada.')
                    page.locator('#period').fill(period)
                    page.locator('#apply').click()
                    expect(page.locator('#totals .metric strong')).to_have_text(['2','1','1','1'])
                    expect(page.locator('#prev')).to_be_disabled()
                    expect(page.locator('#next')).to_be_disabled()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()

    def test_delegated_modalities_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            server.DB=Path(temp)/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    admin=browser.new_context()
                    r=admin.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    r=admin.request.post(url+'/api/admin/subresellers',data={'name':'Annual parent','email':'annual@example.invalid','password':'fixture-password-123','annual':True,'monthly':False})
                    self.assertTrue(r.ok)
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'annual@example.invalid','password':'fixture-password-123'})
                    self.assertTrue(r.ok)
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/credits')
                    expect(page.locator('#newMode option')).to_have_count(2)
                    page.locator('#newName').fill('Child annual')
                    page.locator('#newEmail').fill('childannual@example.invalid')
                    page.locator('#newPassword').fill('fixture-password-123')
                    page.locator('#newMode').select_option('annual')
                    page.locator('#createButton').click()
                    expect(page.locator('#tree')).to_contain_text('Child annual')
                    page.get_by_role('link',name='Abrir revenda',exact=True).click()
                    page.get_by_role('button',name='Dados',exact=True).click()
                    expect(page.locator('#commercialMode option')).to_have_count(2)
                    expect(page.locator('#commercialMode')).to_have_value('annual')
                    page.locator('#commercialMode').select_option('none')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Salvar modalidades').click()
                    expect(page.locator('#status')).to_have_text('Modalidades salvas.')
                    expect(page.locator('#commercialMode')).to_have_value('none')
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()

    def test_billing_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    self.assertTrue(context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD}).ok)
                    r=context.request.post(url+'/api/admin/subresellers',data={'name':'Billing mobile','email':'billing-mobile@example.invalid','password':'fixture-password-123','monthly':True})
                    self.assertTrue(r.ok);group=r.json()['group_id']
                    from datetime import datetime,timezone,timedelta
                    last=datetime.now(timezone(timedelta(hours=-3))).replace(day=1)-timedelta(days=1)
                    at=int(last.timestamp())
                    with server.connect() as db:
                        db.execute('INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at) VALUES (?,?,?,?,?,?,?,?)',('mobile-billing-fixture','fixture',group,'AABBCCDDEE','admin',0,at+30*86400,at))
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/billing?group_id='+str(group))
                    expect(page.locator('#termsPanel')).to_be_visible()
                    page.locator('#price').fill('10,50')
                    page.locator('#basis').select_option('operations')
                    page.locator('#due').fill('10')
                    page.get_by_role('button',name='Salvar condições').click()
                    expect(page.locator('#status')).to_have_text('Condições salvas.')
                    page.locator('#period').fill(last.strftime('%Y-%m'))
                    page.get_by_role('button',name='Consultar prévia').click()
                    expect(page.locator('#issue')).to_be_visible()
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#issue').click()
                    expect(page.locator('#status')).to_have_text('Fatura emitida.')
                    page.get_by_label('Valor recebido',exact=True).fill('5,25')
                    page.get_by_label('Referência obrigatória',exact=True).fill('Conferido manualmente')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Registrar recebimento').click()
                    expect(page.locator('#status')).to_have_text('Recebimento registrado.')
                    expect(page.locator('#invoices')).to_contain_text('Conferido manualmente')
                    import os
                    from unittest.mock import patch
                    with patch.dict(os.environ,{'WV_PIX_MANUAL_ENABLED':'1','WV_PIX_KEY':'fixture@example.invalid','WV_PIX_NAME':'WhoVision Teste','WV_PIX_CITY':'Salvador'}):
                        page.reload()
                        page.get_by_role('button',name='Pix Copia e Cola',exact=True).click()
                        expect(page.get_by_label('Código Pix')).to_have_value(re.compile('.*54045[.]25.*'))
                        qr=page.get_by_role('img',name='QR Code Pix da fatura')
                        expect(qr).to_be_visible()
                        page.wait_for_function("Array.from(document.images).some(i=>i.alt==='QR Code Pix da fatura'&&i.complete&&i.naturalWidth>0)")
                        self.assertIn('R$ 5,25',page.get_by_label('Mensagem de confirmação').input_value())
                        expect(page.get_by_role('button',name='Copiar mensagem de confirmação',exact=True)).to_be_visible()

                        self.assertTrue(qr.get_attribute('src').startswith('data:image/svg+xml;base64,'))
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        expect(page.locator('#invoices')).to_contain_text('A baixa é manual')
                        expect(page.get_by_role('button',name='Copiar código',exact=True)).to_be_visible()
                        payer=browser.new_context(viewport={'width':390,'height':844})
                        self.assertTrue(payer.request.post(url+'/api/admin/login',data={'email':'billing-mobile@example.invalid','password':'fixture-password-123'}).ok)
                        payer_page=payer.new_page()
                        payer_page.on('pageerror',lambda e:errors.append(str(e)))
                        payer_page.goto(url+'/admin/billing?tab=mine')
                        payer_page.get_by_text('Últimos códigos Pix gerados (não comprovam pagamento)',exact=True).click()
                        payer_page.get_by_role('button',name='Solicitar confirmação deste Pix',exact=True).click()
                        expect(payer_page.get_by_label('Mensagem de confirmação')).to_be_visible()
                        self.assertIn('R$ 5,25',payer_page.get_by_label('Mensagem de confirmação').input_value())
                        expect(payer_page.get_by_role('button',name='Registrar recebimento',exact=True)).to_have_count(0)
                        with server.connect() as db:
                            self.assertEqual(db.execute('SELECT count(*) FROM pix_code_issuances').fetchone()[0],1)
                        payer.close()

                    page.get_by_role('link',name='Faturas das sub-revendas').click()
                    page.locator('#overviewPeriod').fill(last.strftime('%Y-%m'))
                    page.locator('#overviewRefresh').click()
                    expect(page.locator('#overviewRows')).to_contain_text('Billing mobile')
                    page.locator('#overviewSearch').fill('inexistente')
                    expect(page.locator('#overviewRows')).to_contain_text('Nenhuma fatura')
                    page.locator('#overviewSearch').fill('Billing mobile')
                    page.get_by_role('link',name='Cobrança',exact=True).click()
                    expect(page.locator('#overviewRows')).to_contain_text('Billing mobile')
                    expect(page.locator('#overviewExplanation')).to_contain_text('subordinados diretos')
                    expect(page.locator('#overviewRows')).to_contain_text('Credor direto: WhoVision')
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

                    page.goto(url+'/admin/billing?group_id='+str(group))
                    expect(page.locator('#termsPanel')).to_be_visible()
                    page.locator('#basis').select_option('active_network')
                    page.get_by_role('button',name='Salvar condições').click()
                    expect(page.locator('#status')).to_have_text('Condições salvas.')
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#autoToggle').click()
                    expect(page.locator('#autoStatus')).to_contain_text('Ativo')
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#autoToggle').click()
                    expect(page.locator('#autoStatus')).to_contain_text('Desativado')
                    page.get_by_role('link',name='Extrato',exact=True).click()
                    expect(page.locator('#status')).to_have_text('Extrato atualizado.')
                    expect(page.locator('#rows')).to_contain_text('Pagamento registrado')
                    page.locator('#kind').select_option('payments')
                    page.locator('#apply').click()
                    expect(page.locator('#status')).to_have_text('Extrato atualizado.')
                    expect(page.locator('#rows')).to_contain_text('Conferido manualmente')
                    with page.expect_download() as dl:
                        page.locator('#export').click()
                    self.assertTrue(dl.value.suggested_filename.endswith('.csv'))
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_reseller_signup_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            server.DB=base/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            server.CATALOG_V3=CatalogJobs(base/'catalog.sqlite3',opener=fake_open)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/resellers')
                    page.get_by_role('link',name='Pedidos de cadastro').click()
                    page.locator('#invite').click()
                    expect(page.locator('#link')).to_be_visible()
                    link=page.locator('#link').input_value()
                    applicant=browser.new_context(viewport={'width':390,'height':844})
                    form=applicant.new_page()
                    form.on('pageerror',lambda e:errors.append(str(e)))
                    form.goto(link)
                    form.locator('#name').fill('Requested mobile')
                    form.locator('#email').fill('mobile-request@example.invalid')
                    form.locator('#password').fill('fixture-password-123')
                    form.locator('#mode').select_option('both')
                    form.locator('#submit').click()
                    expect(form.locator('#status')).to_contain_text('Solicitação recebida')
                    page.locator('#refresh').click()
                    expect(page.locator('#count')).to_have_text('1 pedidos pendentes')
                    page.get_by_label('Modalidade autorizada').select_option('both')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Aprovar',exact=True).click()
                    expect(page.locator('#status')).to_contain_text('Cadastro aprovado. Código do provedor:')
                    page.locator('#filter').select_option('approved')
                    expect(page.locator('#rows')).to_contain_text('Requested mobile')
                    page.get_by_role('link',name='Abrir revenda').click()
                    expect(page.locator('#name')).to_have_text('Requested mobile')
                    self.assertTrue(applicant.request.post(url+'/api/admin/login',data={'email':'mobile-request@example.invalid','password':'fixture-password-123'}).ok)
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                server.CATALOG_V3.close();server.CATALOG_V3=None

    def test_delegated_session_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            server.DB=Path(temp)/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    r=context.request.post(url+'/api/admin/subresellers',data={'name':'Delegated fixture','email':'delegate@example.invalid','password':'fixture-password-123'})
                    self.assertTrue(r.ok)
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/resellers')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Entrar',exact=True).click()
                    expect(page.locator('#delegatedBanner')).to_be_visible()
                    expect(page.locator('#app')).to_be_visible()
                    self.assertTrue(context.request.get(url+'/api/admin/account').json()['delegated'])
                    page.locator('#bottomNav button[data-page="resellers"]').click()
                    expect(page.locator('#delegatedBanner')).to_be_visible()
                    page.locator('#leaveDelegation').click()
                    expect(page.locator('#delegatedBanner')).to_have_count(0)
                    expect(page.locator('#tree')).to_contain_text('Delegated fixture')
                    self.assertEqual(context.request.get(url+'/api/admin/account').json()['role'],'admin')
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()

    def test_trial_mobile_activation(self):
        with tempfile.TemporaryDirectory() as temp:
            server.DB=Path(temp)/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    device=context.request.post(url+'/api/device/register',data={}).json()
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/trial?code='+device['code'])
                    expect(page.locator('#device')).to_have_value(device['code'])
                    page.locator('#name').fill('Trial mobile')
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#activate').click()
                    expect(page.locator('#status')).to_contain_text('Teste liberado até')
                    expect(page.locator('#activate')).to_be_disabled()
                    with server.connect() as db:
                        self.assertEqual(db.execute('SELECT category FROM client_meta WHERE code=?',(device['code'],)).fetchone()[0],'trial')
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()

    def test_reseller_detail_mobile(self):
        with tempfile.TemporaryDirectory() as temp:
            server.DB=Path(temp)/'devices.sqlite3'
            server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False
            server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={'width':390,'height':844})
                    r=context.request.post(url+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                    self.assertTrue(r.ok)
                    r=context.request.post(url+'/api/admin/subresellers',data={'name':'Mobile revenda','email':'mobile@example.invalid','password':'fixture-password-123'})
                    self.assertTrue(r.ok)
                    group=r.json()['group_id']
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/admin/resellers')
                    expect(page.locator('#pageTitle')).to_have_text('Sub-revendas')
                    expect(page.locator('#tree .resellerCard')).to_have_count(1)
                    expect(page.locator('#tree')).to_contain_text('Anuais ativos')
                    expect(page.locator('#tree')).to_contain_text('Mensais ativos')
                    page.locator('#searchNetwork').fill('inexistente')
                    expect(page.locator('#tree .resellerCard')).to_have_count(0)
                    page.locator('#searchNetwork').fill('Mobile revenda')
                    expect(page.locator('#tree .resellerCard')).to_have_count(1)
                    page.locator('#sortNetwork').select_option('direct')
                    expect(page.locator('#tree .resellerCard')).to_have_count(1)
                    page.locator('#newReseller').click()
                    expect(page.locator('#create')).to_be_visible()
                    page.locator('#cancelCreate').click()
                    expect(page.locator('#create')).to_be_hidden()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    page.get_by_role('link',name='Abrir revenda',exact=True).click()
                    expect(page.locator('#name')).to_have_text('Mobile revenda')
                    page.locator('#transfer').click()
                    page.locator('#qty').fill('10')
                    page.locator('#reason').fill('Compra de créditos')
                    page.locator('#moveSubmit').click()
                    expect(page.locator('#status')).to_have_text('Movimentação registrada.')
                    expect(page.locator('#metrics')).to_contain_text('10')
                    page.get_by_role('button',name='Financeiro',exact=True).click()
                    expect(page.locator('#body')).to_contain_text('Compra de créditos')
                    page.locator('#manualBlockReason').fill('Conferência de pagamento')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Aplicar bloqueio financeiro manual').click()
                    expect(page.locator('#body')).to_contain_text('Ativo · Conferência de pagamento')
                    page.locator('#manualBlockReason').fill('Regularização')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Remover bloqueio financeiro manual').click()
                    expect(page.locator('#body')).to_contain_text('Sem bloqueio financeiro')
                    page.get_by_role('button',name='Histórico',exact=True).click()
                    expect(page.locator('#body')).to_contain_text('Bloqueio financeiro manual removido: Regularização')
                    page.get_by_role('button',name='Dados',exact=True).click()
                    expect(page.locator('#body')).to_contain_text('Redefinir senha')
                    page.locator('#monthlyLimit').fill('100')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Salvar limite mensal').click()
                    expect(page.locator('#status')).to_have_text('Limite mensal salvo.')
                    expect(page.locator('#monthlyLimit')).to_have_value('100')
                    page.get_by_role('button',name='Resumo',exact=True).click()
                    expect(page.locator('#body')).to_contain_text('Limite mensal da rede')
                    page.get_by_role('button',name='Dados',exact=True).click()
                    page.locator('#monthlyLimit').fill('')
                    page.once('dialog',lambda d:d.accept())
                    page.get_by_role('button',name='Salvar limite mensal').click()
                    expect(page.locator('#status')).to_have_text('Limite mensal salvo.')
                    expect(page.locator('#monthlyLimit')).to_have_value('')
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertFalse(errors,errors)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()

    def test_player_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            video=base/'sample.webm'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=purple:s=160x90:r=10','-t','45','-c:v','libvpx','-b:v','50k','-g','10','-y',str(video)],check=True)
            media=video.read_bytes()
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=25','-t','12','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-g','50','-sc_threshold','0','-f','mpegts','-y',str(base/'sample.ts')],check=True)
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(base/'sample.ts'),'-c','copy','-f','hls','-hls_time','2','-hls_playlist_type','vod','-hls_segment_filename',str(base/'segment%03d.ts'),str(base/'sample.m3u8')],check=True)
            format_requests=[]
            transfers=[]
            class Origin(BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_GET(self):
                    if self.path.startswith('/player_api.php'):
                        with fake_open('http://example.invalid'+self.path) as stream:body=stream.read()
                        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
                    if self.path.startswith('/formats/'):
                        name=self.path.split('?',1)[0].rsplit('/',1)[1]
                        if not re.fullmatch(r'sample\.(ts|m3u8)|segment[0-9]{3}\.ts',name):self.send_error(404);return
                        body=(base/name).read_bytes()
                        format_requests.append(name)
                        self.send_response(200)
                        self.send_header('Access-Control-Allow-Origin','*')
                        self.send_header('Content-Type','application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp2t')
                        self.send_header('Content-Length',str(len(body)));self.end_headers()
                        try:self.wfile.write(body)
                        except (BrokenPipeError,ConnectionResetError):pass
                        return
                    if self.path=='/catalog':
                        body=('#EXTM3U\n#EXTINF:-1 group-title="Filmes",Example film\nhttp://127.0.0.1:25461/movie/1.webm\n#EXTINF:-1 group-title="Filmes",Format HLS\nhttp://127.0.0.1:25461/formats/sample.m3u8\n#EXTINF:-1 group-title="Filmes",Format MPEGTS\nhttp://127.0.0.1:25461/formats/sample.ts\n#EXTINF:-1 group-title="TV",Example channel\nhttp://127.0.0.1:25461/live/2.ts\n').encode()
                        self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
                    if not self.path.startswith(('/movie/','/series/')):
                        self.send_error(404);return
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                    start=0;end=len(media)-1
                    if match:
                        start=int(match[1]);end=min(int(match[2]) if match[2] else end,end)
                        if start>end:self.send_error(416);return
                    body=media[start:end+1];transfers.append((start,len(body)))
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type','video/webm');self.send_header('Accept-Ranges','bytes');self.send_header('Cache-Control','no-store')
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(media)}')
                    self.send_header('Content-Length',str(len(body)));self.end_headers()
                    try:self.wfile.write(body)
                    except (BrokenPipeError,ConnectionResetError):pass
            origin=ThreadingHTTPServer(('127.0.0.1',25461),Origin)
            origin_thread=threading.Thread(target=origin.serve_forever,daemon=True);origin_thread.start()
            self.addCleanup(origin.server_close);self.addCleanup(origin_thread.join);self.addCleanup(origin.shutdown)
            @contextlib.contextmanager
            def fixture_http_open(url):
                # Test-only injection: production continues to use public-IP validation.
                u=urlsplit(url)
                if u.scheme!='http' or u.hostname!='127.0.0.1' or u.port!=25461:raise ValueError('Unexpected fixture origin')
                connection=HTTPConnection(u.hostname,u.port,timeout=5)
                try:
                    connection.request('GET',u.path+('?' +u.query if u.query else ''))
                    response=connection.getresponse()
                    if response.status!=200:raise ValueError('Fixture HTTP error')
                    yield response
                finally:connection.close()
            server.DB=base/'devices.sqlite3';server.PASSWORD='synthetic-admin-password'
            server.PUBLIC='';server.RAILWAY=False;server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init()
            jobs=CatalogJobs(base/'catalog.sqlite3',opener=fixture_http_open)
            server.CATALOG_V3=jobs
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url='http://127.0.0.1:'+str(http.server_port)
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
                    context=browser.new_context(viewport={'width':1280,'height':720})
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/tv')
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    mac=page.locator('#code').inner_text()
                    admin=context.new_page();admin.goto(url+'/admin')
                    admin.locator('#email').fill('admin@example.invalid')
                    admin.locator('#password').fill(server.PASSWORD)
                    admin.locator('#loginForm button').click()
                    expect(admin.locator('#app')).to_be_visible()
                    def api(path,payload):
                        response=context.request.post(url+path,data=payload)
                        self.assertTrue(response.ok,f'{path}: {response.status}')
                        return response.json()
                    api('/api/admin/update',{'action':'activate','code':mac,'name':'Browser fixture','days':365})
                    admin.set_viewport_size({'width':390,'height':844})
                    admin.locator('#refresh').click()
                    admin.locator('#bottomNav button[data-page="clients"]').click()
                    expect(admin.locator('.clientRow')).to_have_count(1)
                    expect(admin.locator('.clientRow')).to_contain_text('Browser fixture')
                    admin.locator('#search').fill('inexistente')
                    expect(admin.locator('.clientRow')).to_have_count(0)
                    admin.locator('#search').fill(mac)
                    expect(admin.locator('.clientRow')).to_have_count(1)
                    admin.locator('#bottomNav button[data-page="resellers"]').click()
                    admin.locator('#legacyGroups').click()
                    admin.locator('#groupName').fill('Revenda teste')
                    admin.locator('#groupForm button').click()
                    expect(admin.locator('#page')).to_contain_text('Revenda teste')
                    admin.locator('button[data-group-view]').click()
                    expect(admin.locator('.clientRow')).to_have_count(0)
                    admin.locator('#groupFilter').select_option('')
                    admin.locator('.clientIdentity').click()
                    admin.locator('#editName').fill('Cliente mobile')
                    admin.locator('#editGroup').select_option(label='Revenda teste')
                    admin.locator('#editCategory').select_option('annual')
                    admin.locator('#clientEdit button').click()
                    expect(admin.locator('#message')).to_have_text('Cliente salvo.')
                    admin.locator('[data-action="backClients"]').click()
                    admin.locator('#groupFilter').select_option(label='Revenda teste')
                    expect(admin.locator('.clientRow')).to_contain_text('Cliente mobile')
                    admin.locator('[data-category="annual"]').click()
                    expect(admin.locator('.clientRow')).to_have_count(1)
                    admin.locator('#selectClients').click()
                    admin.locator('#markAll').check()
                    expect(admin.locator('#selectedCount')).to_have_text('1 selecionados')
                    admin.once('dialog',lambda d:d.accept())
                    admin.locator('#bulkAction').click()
                    expect(admin.locator('.clientRow')).to_have_count(0)
                    admin.locator('.clientMenu summary').click()
                    admin.locator('#toggleTrash').click()
                    expect(admin.locator('.clientRow')).to_contain_text('Cliente mobile')
                    admin.locator('.clientIdentity').click()
                    admin.once('dialog',lambda d:d.accept())
                    admin.locator('[data-action="restoreOne"]').click()
                    expect(admin.locator('#message')).to_contain_text('1 cliente(s)')
                    admin.locator('[data-action="backClients"]').click()
                    admin.locator('.clientMenu summary').click()
                    admin.locator('#toggleTrash').click()
                    expect(admin.locator('.clientRow')).to_contain_text('Cliente mobile')
                    self.assertTrue(admin.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
                    # The same authenticated client view must survive resizing in place.
                    for width,height in ((360,800),(390,844),(768,1024),(1280,720),(1920,1080)):
                        with self.subTest(admin_viewport=(width,height)):
                            admin.set_viewport_size({'width':width,'height':height})
                            expect(admin.locator('.clientRow')).to_contain_text('Cliente mobile')
                            self.assertTrue(admin.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),f'Admin horizontal overflow at {width}x{height}')
                            expect(admin.locator('.clientIdentity')).to_be_visible()
                    admin.set_viewport_size({'width':390,'height':844})
                    print('Admin mobile/tablet/desktop: email login, search, groups, category, bulk archive and restore verified')

                    playlists={}
                    for name,source in [('Direct','http://127.0.0.1:25461/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'),('Local','http://127.0.0.1:25461/catalog')]:
                        job=api('/api/admin/playlists',{'action':'add','code':mac,'name':name,'url':source})
                        # Only synthetic data in this fixture; capture the exact exception
                        # swallowed by the production importer's sanitized error handler.
                        failures=[]
                        def trace(frame,event,arg):
                            if event=='exception' and frame.f_code.co_name=='process_one' and frame.f_globals.get('__name__')=='catalog_jobs':
                                failures.append(type(arg[1]).__name__+': '+str(arg[1]))
                            return trace
                        previous=sys.gettrace()
                        try:
                            sys.settrace(trace)
                            self.assertTrue(jobs.process_one())
                        finally:sys.settrace(previous)
                        status=jobs.status(job['playlist'],job['id'])
                        self.assertEqual(status['state'],'ready',f'{name}: {status["message"]}; fixture errors={failures}')
                        playlists[name]=job['playlist']
                    device_token=page.evaluate("localStorage.getItem('wv_device_token')")
                    api('/api/device/playlists/select',{'token':device_token,'playlist':playlists['Direct']})
                    page.locator('#check').click()
                    expect(page.locator('#activation')).to_be_hidden()
                    expect(page.locator('#topNav')).to_be_visible()
                    expect(page.locator('.side')).to_be_hidden()
                    expect(page.locator('#content')).to_contain_text('Filmes em destaque')
                    page.locator('#topNav button').filter(has_text='Filmes').click()
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('button',name='Próxima página →').click()
                    expect(page.locator('.vodGrid .tile')).to_have_count(2)
                    page.locator('.vodGrid .tile').first.click()
                    expect(page.locator('#detail')).to_be_visible()
                    page.locator('#detailFav').click()
                    expect(page.locator('#detailFav')).to_contain_text('Remover')
                    page.locator('#detailPlay').click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                    page.evaluate("document.querySelector('#video').currentTime=18")
                    page.wait_for_function("document.querySelector('#video').currentTime>=18 && !document.querySelector('#video').seeking")
                    page.locator('#back').click()
                    page.locator('#topNav button').filter(has_text='Início').click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    page.locator('.continueTile').first.click()
                    page.wait_for_function("document.querySelector('#video').currentTime>=17 && !document.querySelector('#video').seeking",timeout=20000)
                    page.locator('#back').click()
                    page.locator('#profileShortcut').click()
                    page.get_by_role('button',name=re.compile('Adicionar perfil')).click()
                    page.locator('.profileForm input').fill('Segundo')
                    page.get_by_role('button',name='Salvar',exact=True).click()
                    page.locator('.profileChoice').filter(has_text='Segundo').click()
                    expect(page.locator('.continueSection')).to_have_count(0)
                    page.locator('#profileShortcut').click()
                    page.locator('.profileChoice').filter(has_text='Principal').click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    if not page.locator('#search').is_visible():page.locator('#searchShortcut').click()
                    page.locator('#search').fill('62 item')
                    expect(page.locator('#content')).to_contain_text('Item 62')
                    page.set_viewport_size({'width':800,'height':375})
                    page.locator('#settingsShortcut').click()
                    expect(page.locator('.subscriptionCard')).to_contain_text('Ativo')
                    self.assertEqual(page.locator('#entryForm').count(),0)
                    self.assertEqual(page.locator('#entryPassword').count(),0)
                    selected_before=api('/api/device/playlists',{'token':device_token})
                    self.assertTrue(next(p for p in selected_before if p['selected'])['id']==playlists['Direct'])
                    page.get_by_role('button',name=re.compile('Atualizar lista')).click()
                    expect(page.locator('.settingsNotice')).to_have_text('Lista atualizada com sucesso.')
                    self.assertEqual(next(p['id'] for p in api('/api/device/playlists',{'token':device_token}) if p['selected']),playlists['Direct'])
                    page.get_by_role('button',name=re.compile('Player e buffer')).click()
                    expect(page.locator('#settingsModal')).to_be_visible()
                    page.locator('#settingsModal').get_by_role('button',name=re.compile('Buffer')).click()
                    expect(page.locator('#settingsModal')).to_contain_text('Estável')
                    self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k=>k.startsWith('wv_settings_v1:')))).buffer"),'stable')
                    page.locator('#settingsModal').get_by_role('button',name='Fechar',exact=True).click()
                    page.get_by_role('button',name=re.compile('Modo da tela')).click()
                    page.locator('#settingsModal').get_by_role('button',name='Celular',exact=True).click()
                    expect(page.locator('body')).to_have_class(re.compile('wv-screen-touch'))
                    page.reload()
                    expect(page.locator('#catalog')).to_be_visible()
                    self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k=>k.startsWith('wv_settings_v1:')))).buffer"),'stable')
                    expect(page.locator('body')).to_have_class(re.compile('wv-screen-touch'))
                    page.locator('#settingsShortcut').click()
                    page.get_by_role('button',name=re.compile('Minhas listas')).click()
                    expect(page.locator('#content')).to_contain_text('Minhas listas')
                    page.locator('.emptyCard').filter(has_text='Local').get_by_role('button',name='Selecionar').click()
                    expect(page.locator('#content')).to_contain_text('Example film')
                    expect(page.locator('.continueSection')).to_have_count(0)
                    page.locator('#settingsShortcut').click()
                    old_version=jobs.store.summary(playlists['Local'])['version']
                    with page.expect_response(lambda response: response.url.endswith('/api/device/playlists/refresh')) as refresh_response:
                        page.get_by_role('button',name=re.compile('Atualizar lista')).click()
                    self.assertEqual(refresh_response.value.json()['state'],'queued')
                    expect(page.locator('.settingsNotice')).to_contain_text('Atualizando lista')
                    self.assertTrue(jobs.process_one())
                    expect(page.locator('.settingsNotice')).to_have_text('Lista atualizada com sucesso.',timeout=10000)
                    self.assertNotEqual(jobs.store.summary(playlists['Local'])['version'],old_version)
                    self.assertEqual(next(p['id'] for p in api('/api/device/playlists',{'token':device_token}) if p['selected']),playlists['Local'])
                    server.ATTEMPTS.clear()
                    old=jobs.store.summary(playlists['Local'])
                    old_opener=jobs.opener
                    @contextlib.contextmanager
                    def broken(url):
                        yield io.BytesIO(b'invalid catalog')
                    jobs.opener=broken
                    try:
                        with page.expect_response(lambda response: response.url.endswith('/api/device/playlists/refresh')) as refresh_response:
                            page.get_by_role('button',name=re.compile('Atualizar lista')).click()
                        self.assertEqual(refresh_response.value.json()['state'],'queued')
                        expect(page.locator('.settingsNotice')).to_contain_text('Atualizando lista')
                        self.assertTrue(jobs.process_one())
                        expect(page.locator('.settingsNotice')).to_contain_text('catálogo anterior foi preservado',timeout=10000)
                        self.assertEqual(jobs.store.summary(playlists['Local']),old)
                    finally:jobs.opener=old_opener
                    # Actual M3U media transfer and forced stop when an administrator changes selection.
                    page.locator('#topNav button').filter(has_text='Filmes').click()
                    page.locator('.tile').filter(has_text='Example film').first.click()
                    page.locator('#detailPlay').click()
                    page.wait_for_function("document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                    page.locator('#back').click()
                    for title in ('Format HLS','Format MPEGTS'):
                        page.locator('.tile').filter(has_text=title).first.click()
                        page.locator('#detailPlay').click()
                        page.wait_for_function("document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                        metric=page.evaluate("document.querySelector('#video')._wvMetric")
                        self.assertEqual(metric['mode'],'stable')
                        self.assertFalse(metric['live'])
                        self.assertIsNotNone(metric['maxBufferAhead'])
                        if title=='Format HLS':
                            self.assertIn(metric['format'],('HLS nativo','HLS.js'))
                            if metric['format']=='HLS.js':
                                config=page.evaluate("() => {const c=document.querySelector('#video')._wvMediaEngine.config;return [c.maxBufferLength,c.maxMaxBufferLength,c.maxBufferSize,c.backBufferLength]}")
                                self.assertEqual(config,[30,45,32*1024*1024,15])
                            else:
                                self.assertTrue(page.evaluate("document.querySelector('#video')._wvMediaEngine == null"))
                        else:
                            self.assertEqual(metric['format'],'mpegts.js')
                        page.locator('#back').click()
                        self.assertTrue(page.evaluate("document.querySelector('#video')._wvMediaEngine == null && document.querySelector('#video')._wvBufferCleanup == null"))
                    # Exercise the MSE HLS.js path even when this Chromium supports native HLS.
                    # Override capability detection only in this test browser, never in production.
                    page.evaluate("""() => {
                        window.fixtureCanPlayType=HTMLMediaElement.prototype.canPlayType;
                        HTMLMediaElement.prototype.canPlayType=function(type){
                            if (/mpegurl/i.test(type)) return '';
                            return window.fixtureCanPlayType.call(this,type);
                        };
                    }""")
                    try:
                        page.locator('.tile').filter(has_text='Format HLS').first.click()
                        page.locator('#detailPlay').click()
                        page.wait_for_function("document.querySelector('#video')._wvMetric?.format==='HLS.js' && document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                        config=page.evaluate("() => {const c=document.querySelector('#video')._wvMediaEngine.config;return [c.maxBufferLength,c.maxMaxBufferLength,c.maxBufferSize,c.backBufferLength]}")
                        self.assertEqual(config,[30,45,32*1024*1024,15])
                        page.locator('#back').click()
                        self.assertTrue(page.evaluate("document.querySelector('#video')._wvMediaEngine == null && document.querySelector('#video')._wvBufferCleanup == null"))
                    finally:
                        page.evaluate("HTMLMediaElement.prototype.canPlayType=window.fixtureCanPlayType;delete window.fixtureCanPlayType")
                    self.assertIn('sample.m3u8',format_requests)
                    self.assertIn('sample.ts',format_requests)
                    self.assertTrue(any(x.startswith('segment') for x in format_requests))
                    print('HLS and MPEG-TS requests:',len(format_requests))
                    page.locator('.tile').filter(has_text='Example film').first.click()
                    page.locator('#detailPlay').click()
                    page.wait_for_function("document.querySelector('#video').readyState>=2 && document.querySelector('#video').currentTime>0",timeout=20000)
                    api('/api/device/playlists/select',{'token':device_token,'playlist':playlists['Direct']})
                    page.locator('#refresh').click()
                    expect(page.locator('#play')).to_be_hidden()
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    self.assertTrue(transfers,'No video was transferred by HTTP')
                    page.set_viewport_size({'width':375,'height':800})
                    expect(page.locator('#mobileNav')).to_be_visible()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'))
                    api('/api/admin/update',{'action':'block','code':mac})
                    page.locator('#refresh').click()
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#state')).to_contain_text('bloqueado')
                    self.assertEqual(errors,[])
                    print('HTTP media requests:',len(transfers),'bytes sent:',sum(n for _,n in transfers))
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join();jobs.close();server.CATALOG_V3=None

if __name__=='__main__':unittest.main(verbosity=2)
