"""Private OTA HTTP routes and on-disk artifact validation (synthetic bytes only)."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import android_ota
import preview5_ota as ota
import server
import sub_devices

class Preview5OtaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'private';self.root.mkdir()
        self.binary=(b'preview5 signed-release fixture; not a real APK\n'*100)
        self.sha=hashlib.sha256(self.binary).hexdigest();self.signer=ota.STAGE_SIGNER_SHA256
        self.env={'WV_PREVIEW5_OTA_ENABLED':'1','WV_PREVIEW5_OTA_ROOT':str(self.root),
            'WV_PREVIEW5_OTA_VERSION_CODE':'37','WV_PREVIEW5_OTA_VERSION_NAME':'2.0.24-native-preview-debug',
            'WV_PREVIEW5_OTA_SHA256':self.sha,'WV_PREVIEW5_OTA_SIGNER_SHA256':self.signer,
            'WV_PREVIEW5_OTA_SIZE_BYTES':str(len(self.binary)),'WV_PREVIEW5_OTA_DEVICE_CODES':''}
        self.apkdir=self.root/('preview5-37-'+self.sha+'.apk');self.apkdir.write_bytes(self.binary)
        self.patch=patch.dict(os.environ,self.env,clear=True);self.patch.start()
        self.saved=(server.DB,server.PASSWORD,server.PUBLIC,server.RAILWAY,server.PUBLIC_ORIGINS,server.CATALOG_V3)
        server.DB=Path(self.tmp.name)/'db.sqlite';server.PASSWORD='test-password-12345'
        server.PUBLIC='';server.RAILWAY=False;server.PUBLIC_ORIGINS={};server.CATALOG_V3=None
        server.SESSIONS.clear();server.ATTEMPTS.clear();server.init()
        self.http=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.device=self.post('/api/device/register',{})[1]
        self.code=self.device['code'];self.token=self.device['token']
        with server.connect() as db:
            db.execute("UPDATE devices SET platform='android_mobile',expires=? WHERE code=?",(int(time.time())+3600,self.code))
        os.environ['WV_PREVIEW5_OTA_DEVICE_CODES']=self.code
        ota._verified=None

    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        server.DB,server.PASSWORD,server.PUBLIC,server.RAILWAY,server.PUBLIC_ORIGINS,server.CATALOG_V3=self.saved
        self.patch.stop();self.tmp.cleanup()

    def request(self,method,path,body=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            connection.request(method,path,body=body,headers=headers or {})
            response=connection.getresponse();data=response.read()
            return response.status,data,dict(response.getheaders())
        finally:connection.close()
    def post(self,path,body):
        status,data,headers=self.request('POST',path,json.dumps(body),{'Content-Type':'application/json'})
        return status,json.loads(data),headers
    def offer(self,**changes):
        request=dict(token=self.token,packageName=ota.PACKAGE,installedVersionCode=36,signerSha256=self.signer)
        return self.post(ota.VERSION_PATH,dict(request,**changes))
    def headers(self,**changes):
        result={'Authorization':'Bearer '+self.token,'X-WV-Package':ota.PACKAGE,
            'X-WV-Installed-Version-Code':'36','X-WV-Release-SHA256':self.sha,'X-WV-Signer-SHA256':self.signer}
        result.update(changes);return result
    def download(self,**changes):return self.request('GET',ota.DOWNLOAD_PATH,headers=self.headers(**changes))

    def test_authorized_offer_and_exact_authenticated_bytes(self):
        status,data,headers=self.offer()
        self.assertEqual(status,200);self.assertEqual(data['channel'],'native-preview5')
        self.assertEqual(data['packageName'],ota.PACKAGE);self.assertEqual(data['apkUrl'],ota.DOWNLOAD_URL)
        self.assertEqual((data['versionCode'],data['sizeBytes'],data['sha256'],data['signerSha256']),
            (37,len(self.binary),self.sha,self.signer))
        self.assertFalse(data['mandatory']);self.assertTrue(data['available']);self.assertTrue(data['updateAvailable'])
        self.assertIn('no-store',headers['Cache-Control']);self.assertNotIn(str(self.root),json.dumps(data))
        status,body,headers=self.download()
        self.assertEqual((status,body),(200,self.binary))
        self.assertEqual(headers['Content-Length'],str(len(self.binary)))
        self.assertEqual(headers['Content-Type'],'application/vnd.android.package-archive')
        self.assertEqual(headers['Accept-Ranges'],'none')
        self.assertIn('no-store',headers['Cache-Control']);self.assertNotIn('Location',headers)
        self.assertEqual(hashlib.sha256(body).hexdigest(),self.sha)

    def test_entitlement_and_pin_fail_closed(self):
        self.assertEqual(self.offer(token='x'*43)[0],401)
        self.assertEqual(self.request('GET',ota.DOWNLOAD_PATH)[0],401)
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_DEVICE_CODES':''}):
            self.assertEqual(self.offer()[0],403);self.assertEqual(self.download()[0],403)
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_DEVICE_CODES':'*'}):
            self.assertEqual(self.offer()[0],403)
        self.assertEqual(self.offer(packageName=android_ota.NATIVE_PACKAGE)[0],400)
        self.assertEqual(self.offer(signerSha256='b'*64)[0],403)
        self.assertFalse(self.offer(installedVersionCode=37)[1]['updateAvailable'])
        self.assertFalse(self.offer(installedVersionCode=38)[1]['available'])
        self.assertEqual(self.download(**{'X-WV-Release-SHA256':'b'*64})[0],409)
        self.assertEqual(self.download(**{'X-WV-Signer-SHA256':'b'*64})[0],409)
        self.assertEqual(self.download(**{'X-WV-Installed-Version-Code':'37'})[0],409)
        with server.connect() as db:db.execute("UPDATE devices SET blocked=1 WHERE code=?",(self.code,))
        self.assertEqual(self.offer()[0],403);self.assertEqual(self.download()[0],403)

    def test_revoke_or_wrong_platform_blocks_old_session_and_duplicate_json(self):
        with server.connect() as db:db.execute("UPDATE devices SET platform='msx' WHERE code=?",(self.code,))
        self.assertEqual(self.offer()[0],403);self.assertEqual(self.download()[0],403)
        with server.connect() as db:
            db.execute("UPDATE devices SET platform='android_mobile' WHERE code=?",(self.code,))
        message=json.dumps(dict(token=self.token,packageName=ota.PACKAGE,installedVersionCode=36,signerSha256=self.signer))
        duplicate=message[:-1]+',"installedVersionCode":35}'
        self.assertEqual(self.request('POST',ota.VERSION_PATH,duplicate,{'Content-Type':'application/json'})[0],400)
        with server.connect() as db:db.execute('UPDATE devices SET tokenhash=? WHERE code=?',(server.digest('z'*43),self.code))
        self.assertEqual(self.offer()[0],401);self.assertEqual(self.download()[0],401)

    def test_expiry_archive_financial_and_subdevice_own_allowlist(self):
        with server.connect() as db:
            row=db.execute('SELECT force_logout_at FROM devices WHERE code=?',(self.code,)).fetchone()
            sub,token=sub_devices.attach(db,self.code,'12:34:56:78:9A:BC',int(time.time()),platform='android_tv',issued_logout_at=row['force_logout_at'])
        self.assertEqual(self.offer(token=token)[0],403) # primary allowlist never grants sub
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_DEVICE_CODES':'sub:'+sub['id']}):
            self.assertEqual(self.offer(token=token)[0],200)
            self.assertEqual(self.download(**{'Authorization':'Bearer '+token})[0],200)
        with patch.object(ota.credits,'device_financial_blocked',return_value=True):
            self.assertEqual(self.offer()[0],403)
        with server.connect() as db:db.execute('UPDATE devices SET expires=0 WHERE code=?',(self.code,))
        self.assertEqual(self.offer()[0],403)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+1000,self.code))
            db.execute('INSERT OR REPLACE INTO client_meta(code,archived) VALUES (?,1)',(self.code,))
        self.assertEqual(self.offer()[0],403)

    def test_no_query_range_cross_origin_public_link_or_preview4_regression(self):
        self.assertEqual(self.request('GET',ota.DOWNLOAD_PATH+'?token='+self.token,headers=self.headers())[0],400)
        self.assertEqual(self.request('GET',ota.DOWNLOAD_PATH,headers=self.headers(Range='bytes=0-2'))[0],416)
        self.assertEqual(self.request('HEAD',ota.DOWNLOAD_PATH,headers=self.headers())[0],405)
        self.assertEqual(self.request('GET',ota.VERSION_PATH)[0],405)
        self.assertEqual(self.request('GET',ota.DOWNLOAD_PATH,headers=self.headers(Origin='https://evil.invalid'))[0],403)
        status,_,headers=self.request('GET',ota.DOWNLOAD_PATH,headers=self.headers(Host='painel.whovision.online'))
        self.assertEqual(status,404);self.assertNotIn('Location',headers)
        self.assertEqual(self.request('GET','/downloads/native/'+self.apkdir.name)[0],404)
        with patch.dict(os.environ,{'ANDROID_NATIVE_PREVIEW_OTA_ENABLED':'1',
                'ANDROID_NATIVE_PREVIEW_VERSION_CODE':'22','ANDROID_NATIVE_PREVIEW_VERSION_NAME':'2.0.9',
                'ANDROID_NATIVE_PREVIEW_APK_URL':'https://github.com/nogameml18-beep/msx/releases/download/native-preview-v2.0.9-b22/WhoVision-Native-preview.apk',
                'ANDROID_NATIVE_PREVIEW_SHA256':'a'*64}):
            status,data,_=self.request('GET','/api/android/native/version?packageName='+android_ota.NATIVE_PACKAGE+'&versionCode=21')
            self.assertEqual(status,200);self.assertEqual(json.loads(data)['channel'],'native-preview')
            self.assertEqual(self.request('GET','/api/android/native/version?packageName='+ota.PACKAGE+'&versionCode=36')[0],400)

    def test_disabled_corrupt_symlinks_and_no_bytes(self):
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_ENABLED':'0'}):
            self.assertFalse(self.offer()[1]['available']);self.assertEqual(self.download()[0],409)
        self.assertEqual(self.offer()[0],200) # populate cache
        self.apkdir.write_bytes(b'X'*len(self.binary))
        self.assertEqual(self.offer()[0],503);self.assertEqual(self.download()[0],503)
        self.apkdir.unlink();outside=Path(self.tmp.name)/'elsewhere';outside.write_bytes(self.binary)
        self.apkdir.symlink_to(outside)
        self.assertEqual(self.offer()[0],503);self.assertEqual(self.download()[0],503)
        self.apkdir.unlink();self.apkdir.write_bytes(self.binary)
        alias=Path(self.tmp.name)/'alias';alias.symlink_to(self.root,target_is_directory=True)
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_ROOT':str(alias)}):
            self.assertEqual(self.offer()[0],503)
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_ROOT':str(self.root/'..')}):
            self.assertFalse(self.offer()[1]['available'])
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_SIZE_BYTES':str(ota.MAX_SIZE+1)}):
            self.assertFalse(self.offer()[1]['available'])

    def test_operator_staging_is_private_and_does_not_activate_or_replace(self):
        import secrets
        secret=secrets.token_urlsafe(32)
        candidate=b'private fixture for next version'
        sha=hashlib.sha256(candidate).hexdigest()
        env={'WV_PREVIEW5_STAGE_ENABLED':'1','WV_PREVIEW5_STAGE_EXPIRES_UNIX':str(int(time.time())+3600),
             'WV_PREVIEW5_OTA_SIGNER_SHA256':ota.STAGE_SIGNER_SHA256,'WV_PREVIEW5_STAGE_VERSION_CODE':'38',
             'WV_PREVIEW5_STAGE_VERSION_NAME':'2.0.25','WV_PREVIEW5_STAGE_SHA256':sha,
             'WV_PREVIEW5_STAGE_SIZE_BYTES':str(len(candidate)),
             'WV_PREVIEW5_STAGE_TOKEN_SHA256':hashlib.sha256(secret.encode()).hexdigest()}
        self.root.chmod(0o700)
        headers={'Authorization':'Bearer '+secret,'Content-Type':'application/octet-stream'}
        def stage(body=candidate,**changes):
            return self.request('POST',ota.STAGE_PATH,body,dict(headers,**changes))[0]
        self.assertEqual(stage(),404)
        with patch.dict(os.environ,env):
            self.assertEqual(stage(Authorization='Bearer '+self.token),401)
            self.assertEqual(self.request('GET',ota.STAGE_PATH)[0],404)
            self.assertEqual(stage(**{'Origin':'https://evil.invalid'}),403)
            self.assertEqual(stage(candidate[:-1]),400)
            self.assertEqual(stage(b'X'*len(candidate)),422)
            self.assertEqual(stage(),201)
            new=self.root/('preview5-38-'+sha+'.apk')
            self.assertEqual(new.read_bytes(),candidate)
            self.assertEqual(stage(),200)
            self.assertEqual(self.offer()[1]['versionCode'],37)
            self.assertEqual(self.download()[:2],(200,self.binary))
            self.assertEqual(self.request('GET','/downloads/native/'+new.name)[0],404)
            new.write_bytes(b'Z'*len(candidate))
            self.assertEqual(stage(),503)
            self.assertEqual(new.read_bytes(),b'Z'*len(candidate))
            self.assertEqual(self.apkdir.read_bytes(),self.binary)

    def test_stage_requires_short_live_enrollment_and_permanent_signer(self):
        env={'WV_PREVIEW5_STAGE_ENABLED':'1','WV_PREVIEW5_STAGE_VERSION_CODE':'38',
             'WV_PREVIEW5_STAGE_VERSION_NAME':'2.0.25','WV_PREVIEW5_STAGE_SHA256':'a'*64,
             'WV_PREVIEW5_STAGE_SIZE_BYTES':'16','WV_PREVIEW5_STAGE_TOKEN_SHA256':'b'*64}
        now=int(time.time())
        with patch.dict(os.environ,env):
            self.assertIsNone(ota.staging_config())
            for expiry in ('0',str(now-1),str(now+3601),'x'):
                with patch.dict(os.environ,{'WV_PREVIEW5_STAGE_EXPIRES_UNIX':expiry}):
                    self.assertIsNone(ota.staging_config())
            with patch.dict(os.environ,{'WV_PREVIEW5_STAGE_EXPIRES_UNIX':str(now+100)}):
                self.assertIsNotNone(ota.staging_config())
                with patch.dict(os.environ,{'WV_PREVIEW5_OTA_SIGNER_SHA256':'b'*64}):
                    self.assertIsNone(ota.staging_config())
                with patch.object(ota.time,'time',return_value=now+101):
                    self.assertIsNone(ota.staging_config())

    def test_operator_stage_chunks_publish_only_after_full_verified_hash(self):
        import secrets
        secret=secrets.token_urlsafe(32);candidate=b'abcdxyz'
        sha=hashlib.sha256(candidate).hexdigest();self.root.chmod(0o700)
        env={'WV_PREVIEW5_STAGE_ENABLED':'1','WV_PREVIEW5_STAGE_EXPIRES_UNIX':str(int(time.time())+3600),
             'WV_PREVIEW5_OTA_SIGNER_SHA256':ota.STAGE_SIGNER_SHA256,'WV_PREVIEW5_STAGE_VERSION_CODE':'38',
             'WV_PREVIEW5_STAGE_VERSION_NAME':'2.0.25','WV_PREVIEW5_STAGE_SHA256':sha,
             'WV_PREVIEW5_STAGE_SIZE_BYTES':str(len(candidate)),
             'WV_PREVIEW5_STAGE_TOKEN_SHA256':hashlib.sha256(secret.encode()).hexdigest()}
        def send(offset,body):
            return self.request('POST',ota.STAGE_PATH,body,{'Authorization':'Bearer '+secret,
                'Content-Type':'application/octet-stream','X-WV-Stage-Offset':str(offset)})
        with patch.dict(os.environ,env),patch.object(ota,'STAGE_CHUNK',4):
            self.assertEqual(send(4,b'xyz')[0],409)
            status,data,_=send(0,b'abcd')
            self.assertEqual((status,json.loads(data)['staged']),(200,False))
            dest=self.root/('preview5-38-'+sha+'.apk')
            self.assertFalse(dest.exists())
            self.assertEqual(send(0,b'abcd')[0],200)
            self.assertEqual(send(4,b'xyz')[0],201)
            self.assertEqual(dest.read_bytes(),candidate)
            self.assertEqual(send(4,b'xyz')[0],200)

    def test_concurrent_slot_limit_and_stream_recheck(self):
        with ota.download_slot(),ota.download_slot():
            self.assertEqual(self.download()[0],429)
        release=ota.configured()
        large=b'Z'*(4*1024*1024+ota.BLOCK);sha=hashlib.sha256(large).hexdigest()
        with patch.dict(os.environ,{'WV_PREVIEW5_OTA_SHA256':sha,'WV_PREVIEW5_OTA_SIZE_BYTES':str(len(large))}):
            release=ota.configured();(self.root/release.filename).write_bytes(large)
            count=0
            def check():
                nonlocal count
                count+=1
                if count==2:raise ota.Problem(403,'revoked')
            with ota.verified_file(release) as (fd,identity):
                bytes_read=0
                with self.assertRaises(ota.Problem):
                    for chunk in ota.blocks(release,fd,identity,check):bytes_read+=len(chunk)
                self.assertLessEqual(bytes_read,4*1024*1024)
                self.assertGreater(bytes_read,0)

if __name__=='__main__':unittest.main()
