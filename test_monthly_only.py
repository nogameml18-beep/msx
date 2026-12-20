"""Monthly is the only writable paid plan; historical contracts remain readable."""
import json
import time
import unittest
from unittest.mock import patch

import credits
import server
import test_catalog_api as fixture


class MonthlyOnlyTests(unittest.TestCase):
    post = fixture.ApiTests.post
    tearDown = fixture.ApiTests.tearDown

    def setUp(self):
        fixture.ApiTests.setUp(self)
        st, _, cookie = self.post('/api/admin/login',
                                   {'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(st,200)
        self.admin = cookie.split(';')[0]
        self.dev = self.post('/api/device/register',{})[1]
        self.code = self.dev['code']
        self.expiry = int(time.time()) + 230 * 86400
        with server.connect() as db:
            db.execute("UPDATE devices SET expires=?,name='Legado',playlist=? WHERE code=?",
                       (self.expiry,json.dumps([{'name':'Vídeo','url':'https://example.invalid/1.mp4'}]),self.code))
            db.execute("INSERT INTO client_meta(code,category) VALUES (?,'annual')",(self.code,))
            credits.record_admin_annual(db,None,self.code,'admin',int(time.time()),False)

    def snapshot(self):
        with server.connect() as db:
            return (
                tuple(db.execute('SELECT expires,name,playlist FROM devices WHERE code=?',(self.code,)).fetchone()),
                db.execute('SELECT category FROM client_meta WHERE code=?',(self.code,)).fetchone()[0],
                [tuple(row) for row in db.execute('SELECT * FROM admin_annual_events')],
                [tuple(row) for row in db.execute('SELECT * FROM reseller_credit_ledger')],
                [tuple(row) for row in db.execute('SELECT * FROM monthly_operations')],
            )

    def test_annual_and_nonmonthly_writes_fail_before_import(self):
        before = self.snapshot()
        action = '/api/admin/devices/'+self.dev['mac']+'/actions'
        cases=(
            ('/api/admin/update',{'action':'activate','days':365}),
            ('/api/admin/update',{'action':'activate','days':180}),
            ('/api/admin/update',{'action':'activate','days':30,'category':'annual'}),
            ('/api/admin/credits',{'action':'annual','group_id':1}),
            ('/api/admin/monthly',{'action':'activate','days':365}),
            ('/api/admin/monthly',{'action':'activate','plan':'annual'}),
            (action,{'action':'renew','plan':'annual'}),
        )
        with patch.object(server.CATALOG_V3,'opener',side_effect=AssertionError('não importar')):
            for n,(path,fields) in enumerate(cases):
                with self.subTest(path=path,fields=fields):
                    data=dict(fields,m3u_url='https://example.invalid/catalog',
                              request_id='monthly-only-denied-'+str(n),reason='Tentativa')
                    if path!=action:data['code']=self.dev['mac']
                    status,body,_=self.post(path,data,self.admin)
                    self.assertEqual(status,400,body)
                    self.assertIn('mensal',body['error'].lower())
                    self.assertEqual(self.snapshot(),before)

    def test_historical_expiry_stays_and_default_renewal_adds_only_month(self):
        status = self.post('/api/device/status',{'token':self.dev['token']})[1]
        self.assertEqual((status['status'],status['expires']),('active',self.expiry))
        before=self.snapshot()
        path='/api/admin/devices/'+self.dev['mac']+'/actions'
        request={'action':'renew','request_id':'monthly-only-renew-001'}
        st,body,_=self.post(path,request,self.admin)
        self.assertEqual(st,200,body)
        self.assertEqual(body['expires'],self.expiry+30*86400)
        self.assertTrue(self.post(path,request,self.admin)[1]['replayed'])
        after=self.snapshot()
        self.assertEqual(after[1],'monthly')
        self.assertEqual(after[2:4],before[2:4])
        self.assertEqual(len(after[4]),1)

    def test_metadata_update_preserves_legacy_expiry_and_removes_no_records(self):
        with server.connect() as db:
            db.execute("UPDATE client_meta SET contact='atendimento',notes='registro histórico' WHERE code=?",(self.code,))
        before=self.snapshot()
        status,body,_=self.post('/api/admin/clients',{'action':'edit','code':self.dev['mac'],
            'name':'Nome atualizado','customer_whatsapp':'(71) 99999-0099'},self.admin)
        self.assertEqual(status,200,body)
        after=self.snapshot()
        self.assertEqual(after[0],(self.expiry,'Nome atualizado',before[0][2]))
        self.assertEqual(after[1:],before[1:])
        with server.connect() as db:
            row=db.execute('SELECT contact,notes,customer_whatsapp FROM client_meta WHERE code=?',(self.code,)).fetchone()
            self.assertEqual(tuple(row),('atendimento','registro histórico','5571999990099'))

    def test_monthly_only_resellers_can_move_existing_credit_without_plan_charge(self):
        password='fixture-seller-secret-01'
        path='/api/admin/subresellers'
        st,parent,_=self.post(path,dict(name='Mensal mãe',email='parent@example.invalid',
                                      password=password,monthly=True,annual=False),self.admin)
        self.assertEqual(st,201,parent)
        parent=parent['group_id']
        st,_,cookie=self.post('/api/admin/login',dict(email='parent@example.invalid',password=password))
        self.assertEqual(st,200);cookie=cookie.split(';')[0]
        st,child,_=self.post(path,dict(name='Mensal filha',email='child@example.invalid',
                                     password=password,monthly=True,annual=False),cookie)
        self.assertEqual(st,201,child)
        child=child['group_id']
        path='/api/admin/credits'
        grant=dict(action='transfer',group_id=parent,quantity=3,request_id='monthly-wallet-fixture-01',reason='Saldo inicial')
        self.assertEqual(self.post(path,grant,self.admin)[0],200)
        move=dict(grant,group_id=child,quantity=2,request_id='monthly-wallet-fixture-02')
        st,result,_=self.post(path,move,cookie)
        self.assertEqual(st,200,result)
        self.assertEqual((result['own_balance'],result['balance']),(1,2))
        self.assertTrue(self.post(path,move,cookie)[1]['replayed'])
        with server.connect() as db:
            self.assertEqual((credits.balance(db,parent),credits.balance(db,child)),(1,2))
            self.assertFalse(db.execute('SELECT 1 FROM monthly_operations').fetchone())
