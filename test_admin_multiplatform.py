import io
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import admin_multiplatform as multi
import credits
import server
from catalog_jobs import CatalogJobs


class MultiplatformTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        self.db=self.root/'devices.sqlite3'
        context=patch.multiple(server,DB=self.db,PASSWORD='test-admin-credential',CATALOG_V3=None,ADMIN_EMAIL='admin@example.test',PUBLIC='',PUBLIC_ORIGINS={},
                               SESSIONS={},ATTEMPTS={})
        context.start()
        self.addCleanup(context.stop)

    def test_migration_populated_and_idempotent(self):
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY, tokenhash TEXT NOT NULL UNIQUE, name TEXT NOT NULL DEFAULT "", expires INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0, playlist TEXT NOT NULL DEFAULT "[]", seen INTEGER NOT NULL)')
            db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?)',('AABBCCDDEE','old-hash','Projetor',1234,0,'[]',1000))
        server.init()
        server.init()
        with server.connect() as db:
            row=db.execute('SELECT * FROM devices').fetchone()
            self.assertEqual((row['code'],row['tokenhash'],row['name'],row['expires']),('AABBCCDDEE','old-hash','Projetor',1234))
            self.assertEqual(multi.device_fields(row,1001),dict(platform='msx_generic',app_version=None,
                ui_mode='auto',player_config=multi.PLAYER_DEFAULT,last_seen_at=1000,force_logout_at=None,status='active',expires_at=1234,parental_pin_enabled=False,parental_pin_configured=False))

    def start_http(self):
        server.init(); server.init()
        http=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler)
        self.addCleanup(http.server_close)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.shutdown)
        self.port=http.server_port

    def request(self,method,path,body=None,*,cookie=None,bearer=None):
        headers={}
        if body is not None:headers['Content-Type']='application/json'
        if cookie:headers['Cookie']=cookie
        if bearer:headers['Authorization']='Bearer '+bearer
        client=http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            client.request(method,path,json.dumps(body) if body is not None else None,headers)
            response=client.getresponse()
            return response.status,json.loads(response.read()),response.getheader('Set-Cookie')
        finally:client.close()

    def test_auth_metadata_scopes_notices_and_actions(self):
        self.start_http()
        _,device,_=self.request('POST','/api/device/register',{})
        _,other,_=self.request('POST','/api/device/register',{})
        token=device['token'];code=device['code'];mac=device['mac']
        endpoint=f'/api/device/bootstrap?mac={mac}&platform=android_tv&version=1.2.3'
        self.assertEqual(self.request('GET',endpoint)[0],401)
        self.assertEqual(self.request('GET',endpoint,bearer=other['token'])[0],401)
        with server.connect() as db:
            row=db.execute('SELECT platform,app_version,last_seen_at,platform_observed_at FROM devices WHERE code=?',(code,)).fetchone()
            self.assertEqual(tuple(row),('msx_generic',None,None,None))
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,code))
        status,boot,_=self.request('GET',endpoint,bearer=token)
        self.assertEqual((status,boot['platform'],boot['app_version'],boot['status']),(200,'android_tv','1.2.3','active'))
        self.assertNotIn(token,json.dumps(boot))
        self.assertFalse(boot['parental_pin_enabled'])
        self.assertEqual(boot['expires_at'],boot['expires'])
        with server.connect() as db:
            observed=db.execute('SELECT platform_observed_at FROM devices WHERE code=?',(code,)).fetchone()[0]
            self.assertIsInstance(observed,int)
        _,retained,_=self.request('GET',f'/api/device/bootstrap?mac={mac}',bearer=token)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT platform_observed_at FROM devices WHERE code=?',(code,)).fetchone()[0],observed)
        self.assertEqual((retained['platform'],retained['app_version']),('android_tv','1.2.3'))
        self.assertEqual(retained['player_config'],multi.PLAYER_DEFAULT)
        self.assertEqual(boot['playlists'],[])

        route=f'/api/admin/devices/{mac}/config'
        self.assertEqual(self.request('POST',route,{'ui_mode':'animated'})[0],401)
        self.assertEqual(self.request('GET','/api/admin/dashboard/summary')[0],401)
        self.assertEqual(self.request('GET','/api/admin/app-notice')[0],401)
        _,_,session=self.request('POST','/api/admin/login',{'email':'admin@example.test','password':server.PASSWORD})
        cookie=session.split(';')[0]
        self.assertEqual(self.request('POST',route,{'expires':1},cookie=cookie)[0],400)
        _,cfg,_=self.request('POST',route,{'ui_mode':'performance','player_config':{'mode':'stable'}},cookie=cookie)
        self.assertEqual(cfg['player_config'],dict(multi.PLAYER_DEFAULT,buffer_mode='high'))
        action=f'/api/admin/devices/{mac}/actions'
        self.assertEqual(self.request('POST',action,{'action':'renew','plan':'annual','reason':'Solicitação anual','request_id':'year-fixture-00001'},cookie=cookie)[0],400)
        status,reset,_=self.request('POST',action,{'action':'reset_pin'},cookie=cookie)
        self.assertEqual((status,reset['parental_pin_reset'],reset['parental_pin_configured'],
                          reset['parental_pin_enabled']),(200,False,False,False))
        self.assertEqual(self.request('POST',action,{'action':'block'},cookie=cookie)[1]['status'],'blocked')
        self.assertEqual(self.request('POST',action,{'action':'unblock'},cookie=cookie)[1]['status'],'active')
        notice={'message':'Nova versão disponível','target':'android','active':True,'recommended_android_version':'2.0.0'}
        self.assertEqual(self.request('POST','/api/admin/app-notice',notice,cookie=cookie)[0],200)
        self.assertEqual(self.request('GET',endpoint,bearer=token)[1]['notice_message'],notice['message'])
        tv=f'/api/device/bootstrap?mac={mac}&platform=msx_lg'
        self.assertIsNone(self.request('GET',tv,bearer=token)[1]['app_notice'])
        _,summary,_=self.request('GET','/api/admin/dashboard/summary',cookie=cookie)
        self.assertEqual((summary['total_devices'],summary['active_devices'],summary['expiring_devices']),(2,1,1))
        self.assertTrue(summary['capabilities']['reset_pin'])
        self.assertTrue(summary['capabilities']['app_notice'])
        self.assertIsNone(summary['credits'])
        legacy=self.request('POST','/api/device/status',{'token':token})[1]
        self.assertEqual(set(legacy),{'code','mac','status','expires','revision','brand_name',
                                      'catalog_state','max_sub_devices','max_profiles'})
        self.assertEqual(legacy['brand_name'],'WhoVision')
        self.assertEqual((legacy['max_sub_devices'],legacy['max_profiles']),(4,4))
        _,logout,_=self.request('POST',action,{'action':'force_logout'},cookie=cookie)
        self.assertIsInstance(logout['force_logout_at'],int)
        self.assertTrue(logout['requires_client_support'])
        # Remote logout now revokes the bearer; it cannot be reused for telemetry.
        self.assertEqual(self.request('GET',endpoint,bearer=token)[0],401)

    def test_bootstrap_and_selection_use_only_same_device_ready_lists(self):
        self.start_http()
        jobs=CatalogJobs(self.root/'catalog.db')
        self.addCleanup(jobs.close)
        server.CATALOG_V3=jobs
        _,device,_=self.request('POST','/api/device/register',{})
        _,other,_=self.request('POST','/api/device/register',{})
        code=device['code'];other_code=other['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=?',(int(time.time())+86400,))
        m3u=b'#EXTM3U\n#EXTINF:-1,Canal\nhttps://fixture.invalid/live/provider-password/1.ts\n'
        for owner in (code,other_code):jobs.store.import_stream(owner,io.BytesIO(m3u))
        endpoint=f'/api/device/bootstrap?mac={device["mac"]}&platform=android_mobile'
        _,boot,_=self.request('GET',endpoint,bearer=device['token'])
        self.assertEqual(boot['playlists'],[{'id':code,'name':'Lista principal','count':1,'mode':'m3u','selected':True}])
        self.assertNotIn('provider-password',json.dumps(boot))
        _,_,session=self.request('POST','/api/admin/login',{'email':'admin@example.test','password':server.PASSWORD})
        cookie=session.split(';')[0]
        route=f'/api/admin/devices/{device["mac"]}/config'
        self.assertEqual(self.request('POST',route,{'playlist_id':other_code},cookie=cookie)[0],400)
        self.assertEqual(self.request('POST',route,{'playlist_id':code},cookie=cookie)[0],200)


    def test_cached_preview_requires_current_owner_license_and_published_selection(self):
        self.start_http()
        jobs=CatalogJobs(self.root/'catalog.db')
        self.addCleanup(jobs.close)
        server.CATALOG_V3=jobs
        _,device,_=self.request('POST','/api/device/register',{})
        _,foreign,_=self.request('POST','/api/device/register',{})
        mac,code,token=(device[k] for k in ('mac','code','token'))
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,code))
        queued=jobs.enqueue(code,'https://fixture.invalid/list.m3u')
        def set_manifest(name):
            data={'partial':True,'items':{'movie':[{'kind':'movie','name':name}], 'series':[]}}
            with jobs.store.connect() as db:
                db.execute('INSERT OR REPLACE INTO catalog_import_bootstrap VALUES (?,?,?)',
                           (queued['id'],'same-version',json.dumps(data)))
        def status(t=token):
            return self.request('POST','/api/device/status',{'token':t,'entry_diagnostics':True,'bootstrap_preview':True})
        def boot(t=token):
            return self.request('GET',f'/api/device/bootstrap?mac={mac}&platform=android_tv',bearer=t)
        set_manifest('Primeira versão')
        for _ in range(2):
            self.assertEqual(status()[1]['bootstrap_snapshot']['items']['movie'][0]['name'],'Primeira versão')
        self.assertEqual(len(jobs._bootstrap_manifests.entries),1)
        self.assertNotIn('bootstrap_snapshot',status(foreign['token'])[1])
        self.assertEqual(boot(foreign['token'])[0],401)
        set_manifest('Nova versão')
        self.assertEqual(status()[1]['bootstrap_snapshot']['items']['movie'][0]['name'],'Nova versão')
        _,_,session=self.request('POST','/api/admin/login',{'email':'admin@example.test','password':server.PASSWORD})
        route=f'/api/admin/devices/{mac}/actions'
        cookie=session.split(';')[0]
        self.assertEqual(self.request('POST',route,{'action':'block'},cookie=cookie)[0],200)
        self.assertEqual((status()[1]['status'],boot()[1]['status']),('blocked','blocked'))
        self.assertNotIn('bootstrap_snapshot',status()[1])
        self.assertEqual(self.request('POST',route,{'action':'unblock'},cookie=cookie)[0],200)
        self.assertIn('bootstrap_snapshot',status()[1])
        jobs.detach_playlist(code)
        self.assertNotIn('bootstrap_snapshot',status()[1])
        self.assertTrue(boot()[1]['playlist_detached'])
        with server.connect() as db:
            db.execute('DELETE FROM devices WHERE code=?',(code,))
        self.assertEqual((status()[0],boot()[0]),(401,401))

    def test_ready_only_snapshot_tracks_rename_switch_and_removal(self):
        jobs=CatalogJobs(self.root/'catalog.db')
        self.addCleanup(jobs.close)
        code='AB0123CDEF'
        m3u=b'#EXTM3U\n#EXTINF:-1,Canal\nhttps://fixture.invalid/live/1.ts\n'
        jobs.store.import_stream(code,io.BytesIO(m3u))
        second=jobs.add_playlist(code,'Outra','https://fixture.invalid/list.m3u')['playlist']
        jobs.store.import_stream(second,io.BytesIO(m3u))
        def matches():
            actual=jobs.android_playlist_snapshot(code,ready_only=True)
            expected=jobs.android_playlist_snapshot(code)
            def public(rows):
                return [tuple(row[key] for key in ('id','name','count','mode','selected')) for row in rows if row['ready']]
            self.assertEqual(public(actual[0]),public(expected[0]))
            self.assertEqual(actual[1:],expected[1:])
            return actual
        self.assertEqual(matches()[2],code)
        jobs.select_playlist(code,second)
        self.assertEqual(matches()[2],second)
        with jobs.store.connect() as db:
            db.execute('UPDATE device_playlists SET name=? WHERE id=?',('Renomeada',second))
        self.assertIn('Renomeada',[r['name'] for r in matches()[0]])
        jobs.remove_playlist(code,second)
        self.assertEqual(matches()[2],code)
        jobs.detach_playlist(code)
        self.assertIsNone(matches()[2])

    def test_reseller_renewal_is_owner_scoped_and_idempotent(self):
        self.start_http()
        _,owned,_=self.request('POST','/api/device/register',{})
        _,foreign,_=self.request('POST','/api/device/register',{})
        password='test-reseller-credential'
        now=int(time.time())
        with server.connect() as db:
            db.execute("INSERT INTO client_groups(id,name) VALUES (1,'Própria'),(2,'Outra')")
            for group,email in ((1,'seller@example.test'),(2,'other@example.test')):
                salt=f'{group:032x}'
                db.execute("INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)",
                           (group,email,salt,server.reseller_hash(password,salt)))
                db.execute('INSERT INTO monthly_access(group_id,enabled) VALUES (?,1)',(group,))
            db.executemany("INSERT INTO client_meta(code,group_id,category) VALUES (?,?,'annual')",
                           ((owned['code'],1),(foreign['code'],2)))
            db.execute('UPDATE devices SET expires=?,playlist=?',(now+86400,json.dumps([{'name':'Fixture','url':'https://example.invalid/1.ts'}])))
            credits.adjust(db,{'group_id':1,'delta':1,'request_id':'fixture-wallet-0001','reason':'Saldo de teste'},'admin',now)
        _,_,session=self.request('POST','/api/admin/login',{'email':'seller@example.test','password':password})
        cookie=session.split(';')[0]
        _,summary,_=self.request('GET','/api/admin/dashboard/summary',cookie=cookie)
        self.assertEqual((summary['total_devices'],summary['groups'],summary['credits']),(1,1,1))
        self.assertEqual(self.request('GET','/api/admin/app-notice',cookie=cookie)[0],403)
        action=lambda device:f'/api/admin/devices/{device["mac"]}/actions'
        data={'action':'renew','plan':'monthly','reason':'Renovação confirmada','request_id':'renew-request-0001'}
        self.assertEqual(self.request('POST',action(foreign),data,cookie=cookie)[0],403)
        status,first,_=self.request('POST',action(owned),data,cookie=cookie)
        self.assertEqual((status,first['credits'],first['expires'],first['replayed']),(200,1,now+31*86400,False))
        status,replay,_=self.request('POST',action(owned),data,cookie=cookie)
        self.assertEqual((status,replay['credits'],replay['expires'],replay['replayed']),(200,1,first['expires'],True))
        data['request_id']='renew-request-0002'
        self.assertEqual(self.request('POST',action(owned),dict(data,plan='annual'),cookie=cookie)[0],400)
        rows=self.request('GET','/api/admin/devices',cookie=cookie)[1]
        self.assertEqual([r['code'] for r in rows],[owned['code']])

        # List and dashboard agree on financial holds without changing the manual block.
        with server.connect() as db:
            db.execute("UPDATE client_meta SET category='monthly' WHERE code=?",(owned['code'],))
            db.execute('UPDATE devices SET expires=? WHERE code=?',(now+86400,owned['code']))
            credits.set_manual_financial_block(db,1,None,True,'Teste do painel',now)
        for held in (True,False):
            with self.subTest(held=held):
                rows=self.request('GET','/api/admin/devices',cookie=cookie)[1]
                summary=self.request('GET','/api/admin/dashboard/summary',cookie=cookie)[1]
                self.assertEqual([r['code'] for r in rows],[owned['code']])
                self.assertFalse(rows[0]['blocked'])
                self.assertEqual(rows[0]['financial_blocked'],held)
                self.assertEqual(summary['active_devices'],int(not held))
                self.assertEqual(summary['expiring_devices'],int(not held))
            if held:
                with server.connect() as db:
                    credits.set_manual_financial_block(db,1,None,False,'Teste do painel',now)
