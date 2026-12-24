"""Audit coverage for the reseller credit ledger and the strict history view."""
import json
from http.client import HTTPConnection
import threading
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import credits
import server


class CreditHistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.multiple(server, DB=Path(folder.name) / 'synthetic.sqlite3', ADMIN_EMAIL='root@example.invalid',
                             PASSWORD='synthetic-fixture-password', PUBLIC='', RAILWAY=False, SESSIONS={}, ATTEMPTS={})
        env.start()
        self.addCleanup(env.stop)
        server.init()
        now = self.now = 1_800_000_000
        with server.connect() as db:
            db.executemany('INSERT INTO client_groups VALUES (?,?)', [(1, 'Alpha'), (2, 'Beta')])
            db.executemany('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',
                           [(1,'a@example.invalid','0123456789abcdef0123456789abcdef',server.reseller_hash('synthetic-reseller-123','0123456789abcdef0123456789abcdef')),
                            (2,'b@example.invalid','0123456789abcdef0123456789abcdef',server.reseller_hash('synthetic-reseller-123','0123456789abcdef0123456789abcdef'))])
            db.execute('INSERT INTO reseller_parents VALUES (2,1)')
            db.execute('INSERT INTO annual_access VALUES (1,1)')
            db.execute('INSERT INTO monthly_access VALUES (1,1)')
            for code, name in [('AABBCCDDEE','Cliente anual'),('AABBCCDDEF','Cliente mensal')]:
                db.execute('INSERT INTO devices(code,tokenhash,name,expires,seen) VALUES (?,?,?,?,?)',(code,server.digest(code),name,0,now))
                db.execute("INSERT INTO client_meta(code,group_id,category) VALUES (?,1,'unclassified')",(code,))

    def exercise(self):
        n = self.now
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            credits.operation(db,dict(action='transfer', group_id=1, quantity=10, request_id='test-credit-history-1', reason='Recarga local'),'admin:opaque',n)
            credits.operation(db,dict(action='collect', group_id=1, quantity=2, request_id='test-credit-history-2', reason='Retirada local'),'admin:opaque',n+1)
            annual=dict(action='annual', code='AABBCCDDEE', group_id=1, request_id='test-credit-history-3', reason='Primeira ativação')
            credits.operation(db,annual,'reseller:1',n+2,1)
            self.assertTrue(credits.operation(db,annual,'reseller:1',n+2,1)['replayed'])
            credits.operation(db,dict(annual,request_id='test-credit-history-4',reason='Renovação anual'),'reseller:1',n+3,1)
            monthly=dict(code='AABBCCDDEF', request_id='test-credit-history-5')
            credits.monthly_activate(db,monthly,'reseller:1',n+4,1)
            credits.monthly_activate(db,dict(monthly,request_id='test-credit-history-6'),'reseller:1',n+5,1)
            credits.operation(db,dict(action='transfer', group_id=2, quantity=30, request_id='test-credit-history-7', reason='Confidencial Beta'),'admin:opaque',n)
            db.execute("UPDATE devices SET name='Outro nome' WHERE code='AABBCCDDEE'")

    def test_atomic_movements_exact_balances_snapshot_and_restart(self):
        self.exercise()
        server.init()
        server.init()
        with server.connect() as db:
            data=credits.credit_history(db,1,None,'all','all',1,self.now+6)
            self.assertEqual(data['balance'],6)
            self.assertEqual([r['type'] for r in data['rows']],
                             ['renewal','activation_monthly','renewal','activation_annual','credit_remove','credit_add'])
            self.assertEqual([(r['amount'],r['balance_after']) for r in data['rows']],
                             [(0,6),(0,6),(-1,6),(-1,7),(-2,8),(10,10)])
            annual=data['rows'][3]
            self.assertEqual((annual['device_mac'],annual['customer_name'],annual['note']),
                             ('02:AA:BB:CC:DD:EE','Cliente anual','Primeira ativação'))
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('UPDATE reseller_credit_ledger SET delta=99')
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('DELETE FROM monthly_operations')

    def test_strict_scope_filters_and_rollback(self):
        self.exercise()
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            credits.adjust(db,dict(group_id=1,delta=1,request_id='rolled-back-credit-1234',reason='should roll back'),'admin',self.now+7)
            db.rollback()
            with self.assertRaises(PermissionError):
                credits.credit_history(db,1,2,'all','all',1,self.now+8)
            own=credits.credit_history(db,1,None,'credit_add','7d',1,self.now+8)
            self.assertEqual(len(own['rows']),1)
            self.assertNotIn('Confidencial Beta',json.dumps(own))
            self.assertNotIn('admin:opaque',json.dumps(own))
            admin=credits.credit_history(db,None,2,'credit_add','30d',1,self.now+8)
            self.assertEqual(admin['rows'][0]['amount'],30)
            expired=credits.credit_history(db,None,2,'all','7d',1,self.now+8*86400)
            self.assertEqual(expired['rows'],[])

    def test_authenticated_http_scope_rejects_parent_filter_and_exposes_ui(self):
        self.exercise()
        http=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler)
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        def request(path,cookie=None,body=None):
            connection=HTTPConnection('127.0.0.1',http.server_port,timeout=3)
            headers={'Content-Type':'application/json'}
            if cookie:headers['Cookie']=cookie
            try:
                connection.request('GET' if body is None else 'POST',path,body=None if body is None else json.dumps(body),headers=headers)
                response=connection.getresponse()
                return response.status,response.read(),response.getheader('Set-Cookie')
            finally:
                connection.close()
        try:
            api='/api/admin/credits/history'
            self.assertEqual(request(api)[0],401)
            status,body,session=request('/api/admin/login',body={'email':'a@example.invalid','password':'synthetic-reseller-123'})
            self.assertEqual(status,200,body)
            cookie=session.split(';',1)[0]
            self.assertEqual(request(api+'?reseller_id=2',cookie)[0],403)
            self.assertEqual(request(api+'?type=renewal&type=credit_add',cookie)[0],400)
            status,data,_=request(api+'?type=renewal&period=all',cookie)
            self.assertEqual(status,200)
            self.assertEqual([r['reseller_id'] for r in json.loads(data)['rows']],[1,1])
            status,page,_=request('/admin/credits/history',cookie)
            self.assertEqual(status,200)
            self.assertIn('Extrato de créditos'.encode(),page)
            status,body,session=request('/api/admin/login',body={'email':'root@example.invalid','password':server.PASSWORD})
            self.assertEqual(status,200,body)
            status,data,_=request(api+'?reseller_id=2&type=credit_add&period=all',session.split(';',1)[0])
            self.assertEqual(status,200)
            self.assertEqual(json.loads(data)['rows'][0]['amount'],30)
            from playwright.sync_api import sync_playwright,expect
            base='http://127.0.0.1:'+str(http.server_port)
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                context=browser.new_context(viewport={'width':390,'height':844})
                context.add_cookies([{'name':cookie.split('=',1)[0],'value':cookie.split('=',1)[1],'url':base}])
                page=context.new_page()
                page.goto(base+'/admin/credits')
                page.get_by_role('button',name='Extrato',exact=True).click()
                expect(page.get_by_role('heading',name='Extrato',exact=True)).to_be_visible()
                page.locator('#historyPeriod').select_option('all')
                page.locator('#historyKind').select_option('renewal')
                expect(page.locator('#funds article')).to_have_count(2)
                expect(page.locator('#historyOwner')).to_have_count(0)
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                page.get_by_role('link',name='Abrir extrato completo e opções de exportação').click()
                expect(page.get_by_role('heading',name='Extrato de créditos')).to_be_visible()
                page.locator('#period').select_option('all')
                page.locator('#kind').select_option('renewal')
                page.get_by_role('button',name='Filtrar').click()
                expect(page.locator('#entries article')).to_have_count(2)
                expect(page.locator('#balance')).to_have_text('Créditos mensais: 6 · Pré-pago mensal: Não habilitado')
                expect(page.locator('#walletFilter')).to_be_hidden()
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                browser.close()
        finally:
            http.shutdown();http.server_close();thread.join()


if __name__ == '__main__':
    unittest.main()
