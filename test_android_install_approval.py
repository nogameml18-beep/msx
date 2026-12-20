"""No installation gets access merely by presenting a MAC or sharing a referral."""
import http.client
import json
import secrets
import time
import unittest
from unittest.mock import patch

import server
import test_android_cloud_backend as fixtures

MAC='06:D5:D4:BB:50:70'
APP='/api/android/device/approval'
ADMIN='/api/admin/android-pairing'
PUBLIC='https://tv.example.invalid'


class AndroidInstallApprovalTests(unittest.TestCase):
    setUp=fixtures.AndroidCloudBackendTests.setUp
    tearDown=fixtures.AndroidCloudBackendTests.tearDown
    admin=fixtures.AndroidCloudBackendTests.admin
    get=fixtures.AndroidCloudBackendTests.get
    post=fixtures.AndroidCloudBackendTests.post
    register=fixtures.AndroidCloudBackendTests.register
    bootstrap=fixtures.AndroidCloudBackendTests.bootstrap
    activate=fixtures.AndroidCloudBackendTests.activate

    def exchange(self,path,body,expected,*,cookie=None,origin=PUBLIC):
        con=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={'Content-Type':'application/json'}
        if origin:headers['Origin']=origin
        if cookie:headers['Cookie']=cookie
        try:
            with patch.object(server,'PUBLIC',PUBLIC):
                con.request('POST',path,json.dumps(body),headers)
                response=con.getresponse()
                status,data=response.status,json.loads(response.read())
                self.assertIn('no-store',response.getheader('Cache-Control'))
                self.assertEqual(status,expected,data)
                return data
        finally:con.close()

    def entry(self,action,key,expected=200,mac=MAC,**other):
        return self.exchange(APP,{'action':action,'native_mac':mac,'installation_key':key,**other},expected)

    def panel(self,cookie,action,expected=200,**other):
        return self.exchange(ADMIN,{'action':action,'native_mac':MAC,**other},expected,cookie=cookie)

    def open_request(self,key):
        result=self.entry('request',key)
        self.assertEqual(result['state'],'pending')
        self.assertNotIn('token',result)
        return result['request_id']

    def identify(self,admin,request_id,key,**other):
        selected=self.panel(admin,'identify',request_id=request_id,**other)
        self.assertGreater(selected['identify_until'],0)
        self.assertFalse(selected['identified'])
        self.assertTrue(self.entry('poll',key)['identified'])

    def approve(self,admin,request_id,reconnect=False,**other):
        return self.panel(admin,'approve',request_id=request_id,identified=True,reconnect=reconnect,**other)

    def paid(self,cookie,expect=200):
        status,data,_=self.post('/api/admin/update',{'action':'activate','category':'monthly','days':30,
            'name':'Instalação confirmada','code':MAC,'m3u_url':'https://example.invalid/catalog'},cookie)
        self.assertEqual(status,expect,data)

    def test_new_device_only_after_explicit_visible_approval_and_paid_activation(self):
        admin=self.admin()
        key1,key2=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        one,two=self.open_request(key1),self.open_request(key2)
        self.assertNotEqual(one,two)
        self.assertEqual(self.open_request(key1),one)
        self.assertEqual({r['request_id'] for r in self.panel(admin,'list')['requests']},{one,two})
        self.paid(admin,404)
        self.panel(admin,'approve',409,request_id=one,identified=True,reconnect=False)
        selected=self.panel(admin,'identify',request_id=one)
        self.assertFalse(selected['identified'])
        self.panel(admin,'identify',409,request_id=two)
        self.assertEqual(self.entry('poll',key2)['identify_until'],0)
        self.panel(admin,'approve',409,request_id=one,identified=True,reconnect=False)
        identified=self.entry('poll',key1)
        self.assertTrue(identified['identified'])
        self.panel(admin,'approve',409,request_id=two,identified=True,reconnect=False)
        self.approve(admin,one)
        waiting=self.entry('poll',key1)
        self.assertEqual(waiting['state'],'awaiting_license')
        self.assertNotIn('token',waiting)
        self.paid(admin)
        granted=self.entry('poll',key1)
        self.assertEqual(granted['state'],'approved')
        self.assertEqual(granted['mac'],MAC)
        self.assertEqual(self.entry('poll',key1)['token'],granted['token'])
        self.assertIn(self.entry('poll',key2)['state'],('pending','cancelled'))
        status,bootstrap,_=self.bootstrap(granted,MAC)
        self.assertEqual(status,200,bootstrap)
        self.assertTrue(bootstrap['playlist_ready'])
        self.assertEqual(self.bootstrap(granted,MAC,auth=False)[0],401)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
            sql=' '.join(db.iterdump())
            self.assertNotIn(key1,sql)
            self.assertNotIn(key2,sql)
            self.assertNotIn(granted['token'],sql)
            self.assertNotIn('pairing_pin',granted)

    def test_remote_approval_keeps_background_request_and_exact_installation(self):
        admin=self.admin()
        key=secrets.token_urlsafe(32)
        same_mac=secrets.token_urlsafe(32)
        ident=self.entry('request',key,platform='android_mobile')['request_id']
        other=self.entry('request',same_mac,platform='android_tv')['request_id']
        with server.connect() as db:
            now=int(time.time())
            db.execute('UPDATE android_install_approvals SET last_seen_at=?,created_at=?,expires_at=? WHERE request_id=?',
                (now-660,now-660,now-660+server.android_install.REQUEST_TTL,ident))
        rows={row['request_id']:row for row in self.panel(admin,'list')['requests']}
        self.assertEqual(rows[ident]['platform'],'android_mobile')
        self.assertEqual(rows[other]['platform'],'android_tv')
        self.assertEqual(rows[ident]['request_code'],ident[-8:].upper())
        self.assertFalse(rows[ident]['online'])
        self.panel(admin,'identify',409,request_id=ident)
        self.panel(admin,'approve',409,request_id=ident,reconnect=False)
        self.panel(admin,'approve',409,request_id=ident,identified=True,remote_confirmed=True,reconnect=False)
        self.exchange(ADMIN,{'action':'approve','native_mac':MAC,'request_id':ident,'remote_confirmed':True},401)
        approved=self.panel(admin,'approve',request_id=ident,remote_confirmed=True,reconnect=False)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT platform FROM devices WHERE code=?',
                                        (approved['code'],)).fetchone()['platform'],'android_mobile')
        self.paid(admin)
        self.assertIn('token',self.entry('poll',key))
        self.assertNotIn('token',self.entry('poll',same_mac))
        self.entry('poll',secrets.token_urlsafe(32),401)
        self.assertEqual(self.entry('request',same_mac)['state'],'cancelled')

    def test_existing_requires_reconnect_and_revokes_only_on_confirmation(self):
        admin=self.admin()
        d=self.register()
        self.activate(d,admin)
        self.assertTrue(self.bootstrap(d,MAC)[1]['native_mac_registered'])
        key1,key2=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        first,second=self.open_request(key1),self.open_request(key2)
        self.identify(admin,first,key1)
        self.panel(admin,'approve',409,request_id=first,identified=True,reconnect=False)
        self.assertEqual(self.bootstrap(d,MAC)[0],200)
        self.approve(admin,first,reconnect=True)
        self.assertEqual(self.bootstrap(d,MAC)[0],401)
        approved=self.entry('poll',key1)
        self.assertEqual(approved['code'],d['code'])
        self.assertIn(self.entry('poll',key2)['state'],('pending','cancelled'))
        self.assertFalse(self.panel(admin,'list')['requests'])
        path='/api/admin/devices/'+d['code']+'/actions'
        self.assertEqual(self.post(path,{'action':'force_logout'},admin)[0],200)
        denied=self.entry('poll',key1)
        self.assertEqual(denied['state'],'revoked')
        self.assertNotIn('token',denied)

    def test_mac_only_wrong_key_and_unauthorized_origins_never_return_bearers(self):
        admin=self.admin()
        good=secrets.token_urlsafe(32)
        ident=self.open_request(good)
        self.exchange(APP,{'action':'poll','native_mac':MAC},401)
        self.entry('poll',secrets.token_urlsafe(32),401)
        self.entry('poll',good,401,mac='06:11:22:33:44:55')
        self.exchange(APP,{'action':'poll','native_mac':MAC,'installation_key':good},403,
                      origin='https://other.example.invalid')
        self.exchange(ADMIN,{'action':'list','native_mac':MAC},401)
        self.panel(admin,'cancel',request_id=ident)
        self.assertEqual(self.entry('poll',good)['state'],'cancelled')
        self.panel(admin,'identify',409,request_id=ident)

    def test_scoped_existing_mac_requires_password_for_identification_and_confirmation(self):
        admin=self.admin()
        previous=self.register()
        self.activate(previous,admin)
        self.assertTrue(self.bootstrap(previous,MAC)[1]['native_mac_registered'])
        with server.connect() as db:
            owner=db.execute("INSERT INTO client_groups(name) VALUES ('Titular')").lastrowid
            other=db.execute("INSERT INTO client_groups(name) VALUES ('Fora de escopo')").lastrowid
            db.execute('UPDATE client_meta SET group_id=? WHERE code=?',(owner,previous['code']))
            for group,login in ((owner,'owner'),(other,'other')):
                salt=secrets.token_hex(16)
                db.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',
                    (group,login+'@example.invalid',salt,server.reseller_hash('Fixture reseller password',salt)))
        def reseller(email):
            status,body,cookie=self.post('/api/admin/login',{'email':email+'@example.invalid','password':'Fixture reseller password'})
            self.assertEqual(status,200,body)
            return cookie.split(';',1)[0]
        owner_session,other_session=reseller('owner'),reseller('other')
        secret='Fixture protected Android MAC!'
        self.assertEqual(self.post('/api/admin/clients',{'action':'mac_password','code':MAC,'new_mac_password':secret},owner_session)[0],200)
        key=secrets.token_urlsafe(32)
        request=self.open_request(key)
        self.panel(other_session,'list',403)
        self.panel(other_session,'identify',403,request_id=request,mac_password=secret)
        self.panel(other_session,'approve',403,request_id=request,remote_confirmed=True,reconnect=True,mac_password=secret)
        self.panel(admin,'approve',403,request_id=request,remote_confirmed=True,reconnect=True)
        self.panel(admin,'approve',403,request_id=request,remote_confirmed=True,reconnect=True,mac_password='Wrong fixture passphrase')
        self.panel(admin,'identify',403,request_id=request)
        self.identify(admin,request,key,mac_password=secret)
        self.panel(admin,'approve',403,request_id=request,identified=True,reconnect=True,mac_password='Wrong fixture passphrase')
        another_admin_session=self.admin()
        self.panel(another_admin_session,'approve',409,request_id=request,identified=True,reconnect=True,mac_password=secret)
        self.assertEqual(self.bootstrap(previous,MAC)[0],200)
        self.panel(admin,'approve',request_id=request,remote_confirmed=True,reconnect=True,mac_password=secret)
        result=self.entry('poll',key)
        self.assertEqual(result['state'],'approved')
        self.assertEqual(result['code'],previous['code'])
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT group_id FROM client_meta WHERE code=?',(previous['code'],)).fetchone()[0],owner)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM device_mac_passwords').fetchone()[0],1)

    def test_trial_needs_no_m3u_and_expired_requests_and_list_detach_do_not_restore(self):
        admin=self.admin()
        expired_key=secrets.token_urlsafe(32)
        expired_request=self.open_request(expired_key)
        with server.connect() as db:
            db.execute('UPDATE android_install_approvals SET expires_at=0 WHERE request_id=?',(expired_request,))
        self.assertEqual(self.entry('poll',expired_key)['reason'],'request_expired')
        self.panel(admin,'identify',409,request_id=expired_request)
        self.assertNotEqual(self.open_request(expired_key),expired_request)
        self.panel(admin,'identify',409,request_id=expired_request)
        key=secrets.token_urlsafe(32)
        ident=self.open_request(key)
        self.identify(admin,ident,key)
        self.approve(admin,ident)
        plan={'code':MAC,'name':'Teste grátis Android','request_id':'approval-new-android-trial'}
        status,body,_=self.post('/api/admin/trial',plan,admin)
        self.assertEqual(status,200,body)
        granted=self.entry('poll',key)
        self.assertEqual(granted['state'],'approved')
        bootstrap=self.bootstrap(granted,MAC)[1]
        self.assertEqual(bootstrap['status'],'active')
        self.assertFalse(bootstrap['playlist_ready'])
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())-60,granted['code']))
        expired=self.entry('poll',key)
        self.assertEqual(expired['reason'],'license_expired')
        self.assertNotIn('token',expired)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=?,blocked=1 WHERE code=?',(int(time.time())+600,granted['code']))
        self.assertEqual(self.entry('poll',key)['state'],'blocked')
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0 WHERE code=?',(granted['code'],))
        self.assertEqual(self.post('/api/device/playlists/detach',{'token':granted['token']})[0],200)
        self.assertEqual(self.entry('poll',key)['state'],'revoked')
        self.assertEqual(self.entry('request',key)['state'],'revoked')


if __name__=='__main__':
    unittest.main()
