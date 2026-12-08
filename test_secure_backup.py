import contextlib,http.client,io,json,re,sqlite3,tempfile,threading,unittest
from pathlib import Path
from urllib.parse import urlencode
from http.server import ThreadingHTTPServer
from cryptography.exceptions import InvalidTag
import server
from catalog_jobs import CatalogJobs
from secure_backup import restore_backup, verify_backup

class BackupTests(unittest.TestCase):
    def test_download_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);server.DB=root/'whovision.sqlite3';server.PASSWORD='synthetic-admin-password';server.PUBLIC='';server.RAILWAY=False;server.SESSIONS.clear();server.ATTEMPTS.clear()
            server.init();jobs=CatalogJobs(root/'catalog-v3.sqlite3');server.CATALOG_V3=jobs
            owner='AABBCCDDEE'
            with contextlib.closing(sqlite3.connect(server.DB)) as c:
                c.execute("INSERT INTO devices(code,tokenhash,name,expires,seen) VALUES(?,?,?,?,?)",(owner,server.digest('test-device-token'),'Fixture',4000000000,1));c.commit()
            data=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Fixture movie\nhttp://example.invalid/movie/demo/secret/1.mp4\n#EXTINF:-1 group-title="Filmes",Fixture movie\nhttp://example.invalid/movie/demo/secret/1.mp4\n'
            jobs.store.import_stream(owner,io.BytesIO(data))
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
            origin='http://127.0.0.1:'+str(http.server_port)
            def req(method,path,body=None,headers=None):
                c=http_client=http_module.HTTPConnection('127.0.0.1',http.server_port,timeout=20)
                try:
                    c.request(method,path,body,headers or {});r=c.getresponse();return r.status,r.read(),dict(r.getheaders())
                finally:c.close()
            try:
                self.assertEqual(req('GET','/admin/backup')[0],401)
                form=urlencode({'admin':server.PASSWORD,'passphrase':'synthetic backup passphrase','confirmation':'synthetic backup passphrase'})
                headers={'Origin':origin,'Content-Type':'application/x-www-form-urlencoded'}
                self.assertEqual(req('POST','/api/admin/backup',form,headers)[0],401)
                st,_,h=req('POST','/api/admin/login',json.dumps({'email':'admin@example.invalid','password':server.PASSWORD}),{'Content-Type':'application/json'})
                self.assertEqual(st,200);headers['Cookie']=h['Set-Cookie'].split(';')[0]
                st,html,_=req('GET','/admin/backup',headers=headers);self.assertEqual(st,200)
                csrf=re.search(rb'name="csrf" value="([0-9a-f]{64})"',html).group(1).decode()
                self.assertEqual(req('POST','/api/admin/backup',form,headers)[0],403)
                self.assertEqual(req('POST','/api/admin/backup',form+'&csrf='+urlencode({'x':'é'}).split('=',1)[1],headers)[0],403)
                server.ATTEMPTS.clear()
                duplicate=urlencode([('admin',server.PASSWORD),('passphrase','synthetic backup passphrase'),('passphrase','other'),('csrf',csrf)])
                self.assertEqual(req('POST','/api/admin/backup',duplicate,headers)[0],400)
                self.assertEqual(req('POST','/api/admin/backup',form+'&csrf='+csrf,{**headers,'Content-Type':'application/x-www-form-urlencodedx'})[0],415)
                server.ATTEMPTS.clear()
                form+='&csrf='+csrf
                self.assertEqual(req('POST','/api/admin/backup',form,{**headers,'Origin':'https://invalid.example'})[0],403)
                self.assertEqual(req('POST','/api/admin/backup',form,{**headers,'Origin':'null','Sec-Fetch-Site':'cross-site'})[0],403)
                # Reset fixture-only rate limit so rejected test submissions do not mask subsequent checks.
                server.ATTEMPTS.clear()
                jobs.guard.acquire()
                try:self.assertEqual(req('POST','/api/admin/backup',form,headers)[0],503)
                finally:jobs.guard.release()
                st,body,h=req('POST','/api/admin/backup',form,{**headers,'Origin':'null','Sec-Fetch-Site':'same-origin'});self.assertEqual(st,200)
                self.assertIn('attachment',h['Content-Disposition']);self.assertEqual(int(h['Content-Length']),len(body))
                self.assertNotIn(b'Fixture movie',body);self.assertNotIn(b'demo/secret',body)
                backup=root/'snapshot.wvbackup';backup.write_bytes(body)
                with self.assertRaises(InvalidTag):restore_backup(backup,'wrong backup passphrase',root/'wrong')
                self.assertFalse((root/'wrong').exists())
                damaged=root/'damaged';damaged.write_bytes(body[:-20]+bytes([body[-20]^1])+body[-19:])
                with self.assertRaises(InvalidTag):restore_backup(damaged,'synthetic backup passphrase',root/'tampered')
                self.assertFalse((root/'tampered').exists())
                # Verification-only must leave the encrypted file untouched and no plaintext directory behind.
                from unittest.mock import patch
                verification_root=root/'verify-scratch';verification_root.mkdir()
                with patch.object(tempfile,'tempdir',str(verification_root)):
                    self.assertTrue(verify_backup(backup,'synthetic backup passphrase'))
                    self.assertEqual(list(verification_root.iterdir()),[])
                    with self.assertRaises(InvalidTag):verify_backup(backup,'wrong backup passphrase')
                    self.assertEqual(list(verification_root.iterdir()),[])
                    with self.assertRaises(InvalidTag):verify_backup(damaged,'synthetic backup passphrase')
                    self.assertEqual(list(verification_root.iterdir()),[])
                self.assertEqual(backup.read_bytes(),body)
                dest=root/'restored';restore_backup(backup,'synthetic backup passphrase',dest)
                with contextlib.closing(sqlite3.connect(dest/'whovision.sqlite3')) as db:
                    self.assertEqual(db.execute('SELECT name,expires FROM devices WHERE code=?',(owner,)).fetchone(),('Fixture',4000000000))
                from catalog_store import CatalogStore
                store=CatalogStore(dest/'catalog-v3.sqlite3')
                self.assertEqual(store.summary(owner)['count'],2)
                self.assertEqual(store.playback_url(owner,store.summary(owner)['version'],2),'http://example.invalid/movie/demo/secret/1.mp4')
                self.assertEqual(jobs.store.summary(owner)['count'],2)
                self.assertFalse(server.BACKUP_GATE.exporting)
                print('Authenticated encrypted HTTP download, wrong password, tampering, restored license and duplicate catalog verified')
            finally:http.shutdown();http.server_close();t.join();jobs.close();server.CATALOG_V3=None

    def test_reject_authenticated_archive_with_wrong_database_schema(self):
        import zipfile
        from unittest.mock import patch
        from secure_backup import encrypt_archive, NAMES
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            main=root/NAMES[0]
            with patch.object(server,'DB',main):
                server.init()
            jobs=CatalogJobs(root/NAMES[1]);jobs.close()
            password='synthetic backup passphrase'
            scratch=root/'verification';scratch.mkdir()
            empty=root/'empty.sqlite3'
            with contextlib.closing(sqlite3.connect(empty)) as db:
                db.execute('CREATE TABLE unrelated(id INTEGER)');db.commit()
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
            incomplete=root/'incomplete.sqlite3'
            with contextlib.closing(sqlite3.connect(incomplete)) as db:
                with contextlib.closing(sqlite3.connect(main)) as source:source.backup(db)
                db.execute('DROP TABLE devices')
                db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY)')
                db.commit()
            def make_encrypted(label,first,second):
                z=root/(label+'.zip')
                with zipfile.ZipFile(z,'w') as archive:
                    for source,name in zip((first,second),NAMES):archive.write(source,name)
                out=root/(label+'.wvbackup')
                with out.open('wb') as handle:encrypt_archive(z,password,handle)
                return out
            good=make_encrypted('good',main,root/NAMES[1])
            with patch.object(tempfile,'tempdir',str(scratch)):
                self.assertTrue(verify_backup(good,password))
                for label,first,second in (
                    ('swapped',root/NAMES[1],main),
                    ('empty_main',empty,root/NAMES[1]),
                    ('incomplete_main',incomplete,root/NAMES[1]),
                    ('empty_catalog',main,empty),
                ):
                    archive=make_encrypted(label,first,second)
                    original=archive.read_bytes()
                    target=root/('restore_'+label)
                    with self.subTest(label=label):
                        with self.assertRaisesRegex(ValueError,'Estrutura incompatível'):
                            verify_backup(archive,password)
                        with self.assertRaisesRegex(ValueError,'Estrutura incompatível'):
                            restore_backup(archive,password,target)
                        self.assertFalse(target.exists())
                        self.assertEqual(list(scratch.iterdir()),[])
                        self.assertEqual(archive.read_bytes(),original)
                self.assertEqual(list(scratch.iterdir()),[])

    def test_financial_backup_gate_and_restore(self):
        from unittest.mock import patch
        from secure_backup import make_archive,encrypt_archive,BackupGate
        from datetime import datetime,timedelta
        import time
        import credits
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'whovision.sqlite3'
            with patch.object(server,'DB',db),patch.object(server,'BACKUP_GATE',BackupGate()):
                server.init()
                jobs=CatalogJobs(root/'catalog-v3.sqlite3')
                try:
                    now=int(time.time());due=(datetime.fromtimestamp(now,credits.BILLING_TZ).date()-timedelta(days=1)).isoformat()
                    with server.connect() as c:
                        for group,name in ((1,'Credor teste'),(2,'Revenda teste')):
                            c.execute("INSERT INTO client_groups VALUES (?,?)",(group,name))
                            c.execute("INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)",(group,'fixture'+str(group)+'@example.invalid','fixture-salt','fixture-hash'))
                        c.execute("INSERT INTO reseller_parents VALUES (2,1)")
                        c.execute("INSERT INTO reseller_pix VALUES (?,?,?,?,?,?)",(1,1,'fixture@example.invalid','Credor teste','Salvador',now))
                        c.execute("INSERT INTO pix_confirmation_contacts VALUES (?,?,?)",(1,'5571999990000',now))
                        ident=c.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(2,due[:7],'active_network',5,200,1000,due,now)).lastrowid
                        c.execute("INSERT INTO invoice_payments(invoice_id,request_id,amount_cents,method,reference,created_at) VALUES (?,?,?,?,?,?)",(ident,'backup-fixture-payment',1000,'pix','Conferido manualmente',now))
                        c.execute("INSERT INTO billing_closures VALUES (?,?,?,?,?,?)",(2,due[:7],due,'closed',ident,now))
                        credits.set_manual_financial_block(c,2,1,True,'Conferência pendente',now)
                        tables=('reseller_accounts','reseller_parents','reseller_pix','pix_confirmation_contacts','monthly_invoices','invoice_payments','billing_closures','billing_manual_blocks','reseller_audit')
                        expected={name:[tuple(r) for r in c.execute('SELECT * FROM '+name+' ORDER BY rowid')] for name in tables}
                        self.assertTrue(credits.financial_blocked(c,2,now))
                    # A financial cycle must not begin during a backup, and a backup cannot
                    # begin in the middle of a financial cycle. Errors release the gate.
                    with patch.object(credits,'billing_tick') as tick:
                        self.assertTrue(server.BACKUP_GATE.begin())
                        try:
                            self.assertFalse(server.billing_cycle())
                            tick.assert_not_called()
                        finally:server.BACKUP_GATE.end()
                        def check_gate(*args):
                            self.assertFalse(server.BACKUP_GATE.begin())
                            raise RuntimeError('synthetic closing error')
                        tick.side_effect=check_gate
                        with self.assertRaises(RuntimeError):server.billing_cycle()
                        self.assertEqual(server.BACKUP_GATE.active,0)
                    out=root/'financial.wvbackup'
                    with make_archive(db,jobs.store.path,server.BACKUP_GATE,jobs.guard) as archive:
                        with out.open('wb') as f:encrypt_archive(archive,'synthetic backup passphrase',f)
                    dest=root/'restored';restore_backup(out,'synthetic backup passphrase',dest)
                    with patch.object(server,'DB',dest/'whovision.sqlite3'):
                        server.init();server.init()
                        with server.connect() as c:
                            for table,rows in expected.items():
                                self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM '+table+' ORDER BY rowid')],rows,table)
                            self.assertTrue(credits.financial_blocked(c,2,now))
                            self.assertEqual(credits.billing_snapshot(c,2,2,now)['invoices'][0]['status'],'paid')
                            credits.set_manual_financial_block(c,2,1,False,'Liberado após restauração',now)
                            self.assertFalse(credits.financial_blocked(c,2,now))
                    with server.connect() as c:
                        self.assertTrue(credits.financial_blocked(c,2,now))
                finally:jobs.close()

    def test_encrypted_xtream_restore_requires_original_key(self):
        import base64,secrets,os
        from unittest.mock import patch
        from test_catalog_api import fake_open
        from secure_backup import make_archive,encrypt_archive,BackupGate
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'whovision.sqlite3';server.DB=db;server.init()
            key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            other=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            with patch.dict(os.environ,{'WV_SOURCE_KEY':key}):
                jobs=CatalogJobs(root/'catalog-v3.sqlite3',opener=fake_open)
                try:
                    owner='AABBCCDDEE';job=jobs.enqueue(owner,'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts')
                    self.assertTrue(jobs.process_one())
                    self.assertEqual(jobs.status(owner,job['id'])['state'],'ready')
                    expected=jobs.direct_source(owner)
                    out=root/'direct.wvbackup'
                    with make_archive(db,jobs.store.path,BackupGate(),jobs.guard) as archive:
                        with out.open('wb') as f:encrypt_archive(archive,'synthetic backup passphrase',f)
                    dest=root/'restored'
                    restore_backup(out,'synthetic backup passphrase',dest)
                    restored=CatalogJobs(dest/'catalog-v3.sqlite3',opener=fake_open)
                    try:self.assertEqual(restored.direct_source(owner),expected)
                    finally:restored.close()
                    self.assertFalse((dest/'catalog-v3.sqlite3.key').exists())
                finally:jobs.close()
            with patch.dict(os.environ,{'WV_SOURCE_KEY':other}):
                with self.assertRaisesRegex(ValueError,'Não foi possível abrir a origem protegida'):
                    CatalogJobs(dest/'catalog-v3.sqlite3',opener=fake_open)
            # The refused startup must not modify the encrypted source.
            with patch.dict(os.environ,{'WV_SOURCE_KEY':key}):
                recovered=CatalogJobs(dest/'catalog-v3.sqlite3',opener=fake_open)
                try:self.assertEqual(recovered.direct_source(owner),expected)
                finally:recovered.close()
            print('Xtream backup restored with original encryption key; incorrect key rejected')

# Alias avoids shadowing by the fixture HTTP server.
import http.client as http_module
if __name__=='__main__':unittest.main(verbosity=2)
