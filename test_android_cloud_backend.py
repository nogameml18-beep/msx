"""End-to-end Android cloud revisions without weakening V3 ownership."""
import contextlib
import http.client
import io
import json
import time
import unittest
from urllib.parse import urlencode

import server
from catalog_jobs import CatalogJobs
import test_catalog_api as fixtures


@contextlib.contextmanager
def sources(url):
    if url.endswith('/new'):
        yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Replacement movie\nhttps://example.invalid/movie/9.mp4\n')
    else:
        with fixtures.fake_open(url) as result:
            yield result


class AndroidCloudBackendTests(unittest.TestCase):
    setUp=fixtures.ApiTests.setUp
    tearDown=fixtures.ApiTests.tearDown
    post=fixtures.ApiTests.post
    FIXED_MAC='06:D5:D4:BB:50:70'

    def android_session(self,action,mac,token=None):
        # The native session endpoint deliberately requires the served HTTPS origin.
        origin='https://tv.whovision.online'
        server.PUBLIC=origin
        con=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        payload={'action':action,'native_mac':mac}
        if token is not None:payload['token']=token
        try:
            con.request('POST','/api/android/device/session',body=json.dumps(payload),headers={
                'Content-Type':'application/json','Origin':origin})
            res=con.getresponse();body=json.loads(res.read())
            return res.status,body,res.getheader('Cache-Control')
        finally:con.close()

    def activate_fixed_mac(self,cookie):
        server.CATALOG_V3.opener=sources
        status,body,_=self.post('/api/admin/monthly',{
            'action':'activate','plan':'monthly','days':30,'category':'monthly',
            'code':self.FIXED_MAC,'request_id':'fixed-mac-activation-0001',
            'name':'Android MAC fixo','m3u_url':'https://example.invalid/catalog'},cookie)
        self.assertEqual(status,200,body)
        return body

    def get(self,path,headers=None):
        con=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            con.request('GET',path,headers=headers or {})
            res=con.getresponse()
            return res.status,json.loads(res.read()),res.getheader('Cache-Control')
        finally:con.close()

    def register(self):
        status,d,_=self.post('/api/device/register',{})
        self.assertEqual(status,200)
        return d

    def bootstrap(self,d,alias=None,platform='android_tv',auth=True,mac=None):
        query=dict(mac=mac or d['mac'],platform=platform)
        if alias is not None:query['native_mac']=alias
        return self.get('/api/device/bootstrap?'+urlencode(query),
                        {'Authorization':'Bearer '+d['token']} if auth else None)

    def admin(self):
        status,_,cookie=self.post('/api/admin/login',dict(email='admin@example.invalid',password=server.PASSWORD))
        self.assertEqual(status,200)
        return cookie.split(';')[0]

    def activate(self,d,cookie):
        status,body,_=self.post('/api/admin/update',dict(code=d['code'],action='activate',days=30,
                              category='monthly',name='Android Authenticated',
                              m3u_url='https://example.invalid/catalog'),cookie)
        self.assertEqual(status,200,body)

    def test_alias_cannot_claim_a_device_or_expose_its_catalog(self):
        alias='6A:23:45:67:89:10'
        a,b=self.register(),self.register()
        cookie=self.admin()
        pending=self.bootstrap(b,alias)[1]
        self.assertFalse(pending['native_mac_registered'])
        self.assertFalse(pending['playlist_ready'])
        self.activate(a,cookie)
        status,cloud,cache=self.bootstrap(a,alias)
        self.assertEqual(status,200,cloud)
        self.assertTrue(cloud['native_mac_registered'])
        self.assertTrue(cloud['playlist_ready'])
        self.assertIn('no-store',cache)
        self.assertNotIn(alias,str(cloud))
        self.assertEqual(self.bootstrap(a,alias,auth=False)[0],401)
        self.assertEqual(self.bootstrap(b,alias,mac=a['mac'])[0],401)
        self.assertEqual(self.bootstrap(a,alias,mac=alias)[0],200) # verified alias, same bearer
        self.assertEqual(self.bootstrap(b,alias,mac=alias)[0],401)
        self.assertEqual(self.bootstrap(a,alias,platform='msx_generic')[0],400)
        self.activate(b,cookie)
        self.assertFalse(self.bootstrap(b,alias)[1]['native_mac_registered'])
        self.assertFalse(self.bootstrap(a,'66:23:45:67:89:11')[1]['native_mac_registered'])
        status,rows,_=self.get('/api/admin/devices',{'Cookie':cookie})
        self.assertEqual(status,200)
        data={r['code']:r for r in rows}
        self.assertEqual(data[a['code']]['native_mac'],alias)
        self.assertIsNone(data[b['code']]['native_mac'])

    def test_remote_m3u_and_xtream_publish_revisions_not_queue_or_failure(self):
        server.CATALOG_V3.opener=sources
        d=self.register()
        cookie=self.admin()
        self.activate(d,cookie)
        a=self.bootstrap(d)[1]
        self.assertEqual(a['catalog_revision'],self.post('/api/device/status',dict(token=d['token']))[1]['revision'])
        self.assertNotIn('playlist_revision',self.bootstrap(d,platform='msx_generic')[1])
        def stage(url):
            status,job,_=self.post('/api/admin/playlists',
                dict(code=d['code'],action='refresh',playlist=d['code'],url=url,apply_on_device=True),cookie)
            self.assertEqual(status,202,job)
            return job
        bad=stage('https://example.invalid/bad')
        self.assertEqual(self.bootstrap(d)[1]['playlist_revision'],a['playlist_revision'])
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(server.CATALOG_V3.status(d['code'],bad['id'])['state'],'failed')
        self.assertEqual(self.bootstrap(d)[1]['playlist_revision'],a['playlist_revision'])
        for url,mode in [('https://example.invalid/new','m3u'),
                         ('https://example.invalid/get.php?username=alice&password=private&output=m3u8','xtream')]:
            job=stage(url)
            self.assertEqual(self.bootstrap(d)[1]['playlist_revision'],a['playlist_revision'])
            self.assertTrue(server.CATALOG_V3.process_one())
            self.assertEqual(server.CATALOG_V3.status(d['code'],job['id'])['state'],'ready')
            new=self.bootstrap(d)[1]
            self.assertGreater(new['playlist_revision'],a['playlist_revision'])
            self.assertEqual(new['playlists'][0]['mode'],mode)
            self.assertEqual(new['playlist_id'],d['code'])
            self.assertNotIn('private',json.dumps(new))
            self.assertNotIn('example.invalid',json.dumps(new))
            status,response,_=self.post('/api/device/status',dict(token=d['token']))
            self.assertEqual((status,response['revision']),(200,new['catalog_revision']))
            if mode=='m3u':
                status,page,_=self.post('/api/device/catalog/page',dict(token=d['token'],version=new['catalog_revision']))
                self.assertEqual(status,200,page)
                self.assertEqual(page['items'][0]['name'],'Replacement movie')
            a=new

    def test_config_revision_is_idempotent_and_later_logout_wins(self):
        server.CATALOG_V3.opener=sources
        d=self.register()
        cookie=self.admin()
        self.activate(d,cookie)
        alias='6A:23:45:67:89:12'
        a=self.bootstrap(d,alias)[1]
        path='/api/admin/devices/'+d['code']+'/config'
        self.assertEqual(self.post(path,{'ui_mode':'performance'},cookie)[0],200)
        b=self.bootstrap(d,alias)[1]
        self.assertGreater(b['config_revision'],a['config_revision'])
        self.assertEqual(b['playlist_revision'],a['playlist_revision'])
        self.assertEqual(self.post(path,{'ui_mode':'performance'},cookie)[0],200)
        self.assertEqual(self.bootstrap(d,alias)[1]['config_revision'],b['config_revision'])
        self.assertEqual(self.post(path,{'status':'blocked'},cookie)[0],200)
        blocked=self.bootstrap(d,alias)[1]
        self.assertEqual(blocked['playlist_revision'],b['playlist_revision'])
        self.assertFalse(blocked['playlist_ready'])
        self.assertEqual(blocked['playlists'],[])
        self.assertEqual(self.post(path,{'status':'unblocked'},cookie)[0],200)
        status,job,_=self.post('/api/admin/playlists',dict(code=d['code'],action='add',name='Alternate',
                           url='https://example.invalid/new',apply_on_device=True),cookie)
        self.assertEqual(status,202,job)
        self.assertEqual(self.post('/api/device/playlists/detach',dict(token=d['token']))[0],200)
        self.assertTrue(server.CATALOG_V3.process_one())
        detached=self.bootstrap(d,alias)[1]
        self.assertTrue(detached['playlist_detached'])
        self.assertFalse(detached['playlist_ready'])
        status,job,_=self.post('/api/admin/playlists',dict(code=d['code'],action='refresh',playlist=job['playlist'],
                           url='https://example.invalid/new',apply_on_device=True),cookie)
        self.assertEqual(status,202,job)
        self.assertTrue(server.CATALOG_V3.process_one())
        selected=self.bootstrap(d,alias)[1]
        self.assertEqual(selected['playlist_id'],job['playlist'])
        self.assertGreater(selected['playlist_revision'],detached['playlist_revision'])
        self.assertTrue(selected['playlist_ready'])
        # Restart both schema initializers without losing alias/revisions.
        old=server.CATALOG_V3
        restarted=CatalogJobs(old.store.path,opener=sources)
        try:
            server.CATALOG_V3=restarted
            server.init()
            self.assertEqual(self.bootstrap(d,alias)[1],selected)
        finally:
            server.CATALOG_V3=old
            restarted.close()

    def test_panel_bound_fixed_mac_opens_once_and_never_rotates_by_mac_alone(self):
        cookie=self.admin()
        self.activate_fixed_mac(cookie)
        first_status,first,cache=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(first_status,200,first)
        self.assertEqual(first['mac'],self.FIXED_MAC)
        self.assertEqual(len(first['token']),43)
        self.assertIn('no-store',cache)
        self.assertEqual(self.post('/api/device/status',{'token':first['token']})[1]['status'],'active')

        # The MAC is an identifier, not proof of possession: opening again by
        # MAC alone must not rotate the token or drop the legitimate session.
        second_status,second,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(second_status,409,second)
        self.assertEqual(second['state'],'session_active')
        self.assertEqual(self.post('/api/device/status',{'token':first['token']})[1]['status'],'active')
        with server.connect() as db:
            alias=db.execute('SELECT native_mac FROM android_device_cloud WHERE device=?',(first['code'],)).fetchone()
            self.assertEqual(alias['native_mac'],self.FIXED_MAC)

    def test_fixed_mac_entry_denies_unbound_pending_expired_and_blocked_devices(self):
        self.assertEqual(self.android_session('open',self.FIXED_MAC)[0],404)
        cookie=self.admin()
        self.activate_fixed_mac(cookie)
        with server.connect() as db:
            code=db.execute('SELECT device FROM android_device_cloud WHERE native_mac=?',(self.FIXED_MAC,)).fetchone()[0]
            db.execute('UPDATE devices SET expires=0 WHERE code=?',(code,))
        status,pending,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual((status,pending['state']),(403,'pending'))
        with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())-1,code))
        status,expired,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual((status,expired['state']),(403,'expired'))
        with server.connect() as db:db.execute('UPDATE devices SET expires=?,blocked=1 WHERE code=?',(int(time.time())+86400,code))
        status,blocked,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual((status,blocked['state']),(403,'blocked'))
        self.assertEqual(self.post('/api/android/device/approval',{'action':'request'})[0],404)

    def test_confirmed_reconnect_reselects_only_ready_owned_list(self):
        cookie=self.admin()
        self.activate_fixed_mac(cookie)
        status,first,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(status,200,first)
        code=first['code']
        catalog=server.CATALOG_V3
        # Same state as panel "Disponível", not "Em uso".
        self.assertEqual(self.post('/api/device/playlists/detach',{'token':first['token']})[0],200)
        rows=catalog.playlist_rows(code)
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]['ready'])
        self.assertFalse(rows[0]['selected'])
        before=catalog.android_playlist_snapshot(code)[1]
        path='/api/admin/devices/'+code+'/actions'
        status,body,_=self.post(path,{'action':'force_logout'},cookie)
        self.assertEqual(status,200,body)
        self.assertEqual(self.android_session('check',self.FIXED_MAC)[0],403)
        # Only explicit operator reconnect may undo detachment.
        status,body,_=self.post(path,{'action':'force_logout','restore_playlist':True},cookie)
        self.assertEqual(status,200,body)
        rows2=catalog.playlist_rows(code)
        self.assertEqual([(r['id'],r['count'],r['selected']) for r in rows2],[(rows[0]['id'],rows[0]['count'],True)])
        self.assertGreater(catalog.android_playlist_snapshot(code)[1],before)
        self.assertEqual(self.android_session('check',self.FIXED_MAC)[0],200)
        status,new,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(status,200,new)
        self.assertNotEqual(first['token'],new['token'])
        self.assertEqual(self.android_session('open',self.FIXED_MAC)[0],409)

    def test_confirmed_reconnect_requires_list_choice_when_ambiguous(self):
        cookie=self.admin()
        self.activate_fixed_mac(cookie)
        status,first,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(status,200,first)
        code=first['code']
        status,job,_=self.post('/api/admin/playlists',dict(code=code,action='add',name='Outra',
                             url='https://example.invalid/new'),cookie)
        self.assertEqual(status,202,job)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.post('/api/device/playlists/detach',{'token':first['token']})[0],200)
        status,body,_=self.post('/api/admin/devices/'+code+'/actions',
                                {'action':'force_logout','restore_playlist':True},cookie)
        self.assertEqual(status,409,body)
        self.assertTrue(all(not r['selected'] for r in server.CATALOG_V3.playlist_rows(code)))
        self.assertEqual(self.post('/api/device/status',{'token':first['token']})[0],200)

    def test_reconnect_restore_preserves_detachment_for_blocked_or_expired_device(self):
        cookie=self.admin()
        self.activate_fixed_mac(cookie)
        status,first,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(status,200,first)
        code=first['code']
        self.assertEqual(self.post('/api/device/playlists/detach',{'token':first['token']})[0],200)
        with server.connect() as db:
            original=tuple(db.execute('SELECT tokenhash,force_logout_at,expires FROM devices WHERE code=?',(code,)).fetchone())
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(code,))
        path='/api/admin/devices/'+code+'/actions'
        self.assertEqual(self.post(path,{'action':'force_logout','restore_playlist':True},cookie)[0],403)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0,expires=0 WHERE code=?',(code,))
        self.assertEqual(self.post(path,{'action':'force_logout','restore_playlist':True},cookie)[0],403)
        self.assertFalse(server.CATALOG_V3.playlist_rows(code)[0]['selected'])
        with server.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT tokenhash,force_logout_at FROM devices WHERE code=?',(code,)).fetchone()),original[:2])

    def test_missing_or_detached_playlist_does_not_rotate_session(self):
        cookie=self.admin()
        status,body,_=self.post('/api/admin/trial',dict(code=self.FIXED_MAC,
            name='Teste Android',request_id='trial-native-mac-06'),cookie)
        self.assertEqual(status,200,body)
        self.assertEqual(self.android_session('open',self.FIXED_MAC)[0],403)
        self.activate_fixed_mac(cookie)
        status,session,_=self.android_session('open',self.FIXED_MAC)
        self.assertEqual(status,200,session)
        server.CATALOG_V3.detach_playlist(session['code'])
        # Claimed session: MAC alone cannot reopen/rotate it either.
        self.assertEqual(self.android_session('open',self.FIXED_MAC)[0],409)
        self.assertEqual(self.post('/api/device/status',dict(token=session['token']))[0],200)
