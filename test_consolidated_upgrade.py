"""Release gate using synthetic data created by the exact previous production revision."""
import base64,io,json,os,secrets,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import server
import credits
import pix_payload
from catalog_jobs import CatalogJobs

class ConsolidatedUpgradeTests(unittest.TestCase):
    def test_upgrade_preserves_accounts_licenses_catalog_and_ledger(self):
        previous=Path(os.environ["WV_PRODUCTION_CHECKOUT"]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            fixture=r"""
import io,json,os,time
from pathlib import Path
import server,credits
from catalog_jobs import CatalogJobs
root=Path(os.environ['WV_FIXTURE_DIR'])
server.DB=root/'whovision.sqlite3'
server.ADMIN_EMAIL='fixture-admin@example.invalid'
server.init()
now=int(time.time())
salt='1'*32
with server.connect() as db:
    db.execute('BEGIN IMMEDIATE')
    for group,name in ((1,'Fixture parent'),(2,'Fixture child')):
        db.execute('INSERT INTO client_groups VALUES (?,?)',(group,name))
        db.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',(group,'reseller'+str(group)+'@example.invalid',salt,server.reseller_hash('fixture-password',salt)))
        db.execute('INSERT INTO reseller_profiles(group_id,phone,created_at) VALUES (?,?,?)',(group,'',now))
    db.execute('INSERT INTO reseller_parents VALUES (2,1)')
    # Newer source revisions enforce explicit annual access before a transfer.
    if hasattr(credits,'set_modalities'):
        credits.set_modalities(db,1,True,False,now)
        credits.set_modalities(db,2,True,True,now)
    db.execute('INSERT INTO reseller_provider VALUES (?,?)',(2,'fixturechild'))
    db.execute('INSERT INTO reseller_dns(group_id,url,label,position,enabled) VALUES (?,?,?,?,?)',(2,'https://example.invalid','Original DNS',0,1))
    credits.operation(db,{'action':'transfer','group_id':1,'quantity':12,'reason':'Fixture credits','request_id':'upgrade-transfer-0001'},'admin',now)
    credits.operation(db,{'action':'transfer','group_id':2,'quantity':5,'reason':'Fixture credits','request_id':'upgrade-transfer-0002'},'reseller:1',now,1)
    for code,category,blocked,archived in (('AABBCCDDEE','annual',0,0),('AABBCCDDEF','provider',0,0),('AABBCCDD00','annual',1,1)):
        db.execute('INSERT INTO devices(code,tokenhash,name,expires,blocked,seen) VALUES (?,?,?,?,?,?)',(code,server.digest('token-'+code),'Original '+code,now+86400,blocked,now))
        db.execute('INSERT INTO client_meta(code,group_id,category,contact,notes,archived,was_blocked) VALUES (?,?,?,?,?,?,?)',(code,2,category,'fixture contact','fixture note',archived,blocked))
    db.execute('INSERT INTO provider_login_allowed VALUES (?,?)',('AABBCCDDEF',2))
jobs=CatalogJobs(root/'catalog-v3.sqlite3')
owner='AABBCCDDEE'
content=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Fixture film\nhttps://example.invalid/movie/fixture/secret/1.mp4\n'
jobs.store.import_stream(owner,io.BytesIO(content),scope='https://example.invalid:443')
second=jobs.add_playlist(owner,'Fixture second','https://example.invalid/list')['playlist']
jobs.store.import_stream(second,io.BytesIO(content),scope='https://example.invalid:443')
jobs.select_playlist(owner,second)
pending=jobs.add_playlist(owner,'Fixture pending','https://example.invalid/pending')
with server.connect() as db:
    tables=['devices','reseller_accounts','reseller_parents','reseller_credit_ledger','annual_credit_operations','reseller_provider','reseller_dns','provider_login_allowed','admin_identity']
    if hasattr(credits,'set_modalities'):tables.extend(['annual_access','monthly_access'])
    expected={table:[list(r) for r in db.execute('SELECT * FROM '+table+' ORDER BY rowid')] for table in tables}
(root/'expected.json').write_text(json.dumps({'rows':expected,'selected':second,'summary':jobs.store.summary(second),'pending':pending}))
jobs.close()
"""
            env={**os.environ,"WV_FIXTURE_DIR":tmp,"WV_SOURCE_KEY":key}
            compile(fixture, "<migration-fixture>", "exec")
            subprocess.run([sys.executable,"-c",fixture],cwd=previous,env=env,check=True)
            expected=json.loads((root/"expected.json").read_text())
            with patch.object(server,"DB",root/"whovision.sqlite3"),patch.object(server,"ADMIN_EMAIL",""),patch.dict(os.environ,{"WV_SOURCE_KEY":key}):
                server.init()
                server.init()  # migrations must be safe across successive container starts
                with server.connect() as db:
                    for table,rows in expected["rows"].items():
                        self.assertEqual([list(r) for r in db.execute("SELECT * FROM "+table+" ORDER BY rowid")],rows,table)
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
                    categories={r["code"]:r["category"] for r in db.execute("SELECT code,category FROM client_meta")}
                    self.assertEqual(categories,{"AABBCCDDEE":"annual","AABBCCDDEF":"unclassified","AABBCCDD00":"annual"})
                    self.assertEqual(db.execute("SELECT archived,notes FROM client_meta WHERE code='AABBCCDD00'").fetchone()[0],1)
                    self.assertEqual(credits.balance(db,1),7)
                    self.assertEqual(credits.balance(db,2),5)
                    self.assertEqual(credits.parent_of(db,2),1)
                    if 'annual_access' in expected['rows']:
                        self.assertTrue(credits.annual_enabled(db,1))
                        self.assertTrue(credits.annual_enabled(db,2))
                        self.assertFalse(credits.monthly_enabled(db,1))
                        self.assertTrue(credits.monthly_enabled(db,2))
                    self.assertEqual(db.execute("SELECT count(*) FROM billing_device_usage").fetchone()[0],3)
                    self.assertEqual(db.execute("SELECT count(*) FROM billing_device_usage WHERE first_used_at IS NOT NULL").fetchone()[0],0)
                    for table in ("monthly_invoices","invoice_payments","monthly_operations","billing_automation","reseller_pix","billing_manual_blocks","pix_confirmation_contacts"):
                        self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0,table)
                    self.assertFalse(credits.financial_blocked(db,2,int(time.time())))
                jobs=CatalogJobs(root/"catalog-v3.sqlite3")
                try:
                    owner="AABBCCDDEE";second=expected["selected"]
                    self.assertEqual(jobs.selected_owner(owner),second)
                    self.assertEqual(jobs.store.summary(second),expected["summary"])
                    self.assertEqual(jobs.store.playback_url(second,expected["summary"]["version"],1),"https://example.invalid/movie/fixture/secret/1.mp4")
                    self.assertEqual(len(jobs.playlist_rows(owner)),3)
                    pending=expected["pending"]
                    self.assertEqual(jobs.status(pending["playlist"],pending["id"])["state"],"queued")
                    with jobs.store.connect() as db:
                        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
                finally:jobs.close()

if __name__=="__main__":unittest.main(verbosity=2)
