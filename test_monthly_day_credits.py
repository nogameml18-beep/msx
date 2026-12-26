"""Monthly prepaid days: exact accounting, history and transactional safety."""
import sqlite3
import unittest
from datetime import datetime,timezone,timedelta
import credits

TZ=timezone(timedelta(hours=-3))
NOW=int(datetime(2026,6,1,12,tzinfo=TZ).timestamp())
START=int(datetime(2026,6,30,12,tzinfo=TZ).timestamp())
CODE='AABBCCDDEE'

class MonthlyDayCredits(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        d=self.db
        d.executescript("""
        CREATE TABLE client_groups(id INTEGER PRIMARY KEY,name TEXT);
        CREATE TABLE reseller_accounts(group_id INTEGER PRIMARY KEY,enabled INTEGER);
        CREATE TABLE devices(code TEXT PRIMARY KEY,name TEXT,expires INTEGER,blocked INTEGER DEFAULT 0);
        CREATE TABLE client_meta(code TEXT PRIMARY KEY,group_id INTEGER,category TEXT,archived INTEGER DEFAULT 0);
        CREATE TABLE claimable_devices(code TEXT PRIMARY KEY);
        INSERT INTO client_groups VALUES(1,'Alpha'),(2,'Beta');
        INSERT INTO reseller_accounts VALUES(1,1),(2,1);
        """)
        credits.init(d)
        d.execute('INSERT INTO monthly_access VALUES(1,1),(2,1)')
        d.execute('INSERT INTO devices(code,name,expires) VALUES(?,?,?)',(CODE,'Cliente',START))
        d.execute("INSERT INTO client_meta(code,group_id,category) VALUES(?,1,'monthly')",(CODE,))
        d.commit()
    def tearDown(self):self.db.close()
    def grant(self,n=1,request='grant-monthly-fixture-01',group_id=1):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return credits.monthly_day_grant(self.db,dict(group_id=group_id,quantity=n,request_id=request,reason='Recarga de teste'),'admin',NOW)
    def apply(self,old,new,request,viewer=1):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return credits.monthly_expiry_adjust(self.db,dict(code=CODE,expected_expires=old,date=new,request_id=request),'reseller:1',NOW,viewer)
    def test_exact_one_credit_thirty_single_day_extensions_and_replay(self):
        with self.db:
            credits.adjust(self.db,dict(group_id=1,delta=5,request_id='annual-credit-fixture',reason='Anual intocado'),'admin',NOW)
        self.assertEqual(self.grant()['available_days'],30)
        self.assertTrue(self.grant()['replayed'])
        previous=START
        for i in range(30):
            date=(datetime.fromtimestamp(previous,TZ)+timedelta(days=1)).date().isoformat()
            quote=credits.monthly_expiry_quote(self.db,CODE,previous,date,NOW,1)
            self.assertEqual(quote['added_days'],1)
            self.assertTrue(quote['can_apply'])
            request='expiry-fixture-%03d'%i
            applied=self.apply(previous,date,request)
            self.assertEqual(applied['available_days'],29-i)
            self.assertTrue(self.apply(previous,date,request)['replayed'])
            previous=applied['expires']
        self.assertEqual(credits.monthly_day_wallet(self.db,1)['available_days'],0)
        self.assertEqual(credits.balance(self.db,1),5)
        date=(datetime.fromtimestamp(previous,TZ)+timedelta(days=1)).date().isoformat()
        with self.assertRaises(ValueError):self.apply(previous,date,'insufficient-fixture-1')
        self.assertEqual(self.db.execute('SELECT expires FROM devices WHERE code=?',(CODE,)).fetchone()[0],previous)
        self.assertEqual(self.db.execute("SELECT SUM(delta_days) FROM monthly_day_events WHERE group_id=1").fetchone()[0],0)
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute('DELETE FROM monthly_day_events')
    def test_scope_stale_no_credit_refund_and_renewal(self):
        self.grant(2)
        quote=credits.monthly_expiry_quote(self.db,CODE,START,'2026-06-28',NOW,1)
        self.assertEqual(quote['added_days'],0)
        shorter=self.apply(START,'2026-06-28','shorten-fixture-01')
        self.assertEqual(shorter['available_days'],60)
        with self.assertRaises(ValueError):self.apply(START,'2026-07-01','stale-fixture-001')
        with self.assertRaises(PermissionError):self.apply(shorter['expires'],'2026-07-01','scope-fixture-001',2)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            result=credits.monthly_activate(self.db,dict(code=CODE,request_id='renewal-fixture-001'),'reseller:1',NOW,1)
        self.assertEqual(result['expires'],max(shorter['expires'],NOW+365*86400))
        self.assertEqual(credits.monthly_day_wallet(self.db,1)['available_days'],60)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.assertTrue(credits.monthly_activate(self.db,dict(code=CODE,request_id='renewal-fixture-001'),'reseller:1',NOW,1)['replayed'])
        self.assertEqual(credits.monthly_day_wallet(self.db,1)['available_days'],60)
    def test_invoice_terms_conflict_and_blocked_expiry(self):
        with self.db:
            self.db.execute("INSERT INTO billing_terms VALUES(1,100,'active_network',10,?)",(NOW,))
        with self.assertRaises(ValueError):self.grant()
        with self.db:self.db.execute('DELETE FROM billing_terms')
        self.grant()
        with self.assertRaises(ValueError):
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                credits.billing_change(self.db,None,dict(group_id=1,action='terms',unit_cents=100,basis='devices',due_day=10),NOW)
        with self.db:self.db.execute('UPDATE devices SET blocked=1 WHERE code=?',(CODE,))
        with self.assertRaises(ValueError):self.apply(START,'2026-07-01','blocked-fixture-01')
    def test_quote_requires_wallet_and_legacy_annual_stays_unchanged(self):
        q=credits.monthly_expiry_quote(self.db,CODE,START,'2026-07-01',NOW,1)
        self.assertFalse(q['can_apply'])
        with self.assertRaises(ValueError):self.apply(START,'2026-07-01','no-wallet-fixture')
        with self.db:self.db.execute("UPDATE client_meta SET category='annual' WHERE code=?",(CODE,))
        with self.assertRaises(ValueError):credits.monthly_expiry_quote(self.db,CODE,START,'2026-07-01',NOW,1)

    def test_trial_extension_converts_only_extra_days_to_paid(self):
        self.grant()
        with self.db:self.db.execute("UPDATE client_meta SET category='trial' WHERE code=?",(CODE,))
        shorter=self.apply(START,'2026-06-29','trial-shorten-fixture')
        self.assertEqual(shorter['available_days'],30)
        self.assertEqual(self.db.execute('SELECT category FROM client_meta WHERE code=?',(CODE,)).fetchone()[0],'trial')
        changed=self.apply(shorter['expires'],'2026-07-01','trial-extend-fixture1')
        self.assertEqual((changed['charged_days'],changed['available_days']),(2,28))
        self.assertEqual(self.db.execute('SELECT category FROM client_meta WHERE code=?',(CODE,)).fetchone()[0],'monthly')
        self.assertTrue(self.apply(shorter['expires'],'2026-07-01','trial-extend-fixture1')['replayed'])

    def test_quote_mismatch_cannot_debit_or_change_expiry(self):
        self.grant()
        with self.assertRaises(ValueError):
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                credits.monthly_expiry_adjust(self.db,dict(code=CODE,expected_expires=START,date='2026-07-01',
                    quoted_expires=START+86400,quoted_days=2,request_id='bad-quote-fixture-01'),'admin',NOW)
        self.assertEqual(credits.monthly_day_wallet(self.db,1)['available_days'],30)
        self.assertEqual(self.db.execute('SELECT expires FROM devices WHERE code=?',(CODE,)).fetchone()[0],START)

if __name__=='__main__':unittest.main()
