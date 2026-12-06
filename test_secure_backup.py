import contextlib,http.client,io,json,re,sqlite3,tempfile,threading,unittest
from pathlib import Path
from urllib.parse import urlencode
from http.server import ThreadingHTTPServer
from cryptography.exceptions import InvalidTag
import server
from catalog_jobs import CatalogJobs
from secure_backup import restore_backup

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
