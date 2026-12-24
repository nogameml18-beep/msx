"""Authorized per-list credentials and duplicate MAC ownership."""
import contextlib
import http.client
import json
import unittest
from urllib.parse import parse_qs,urlsplit
import server
import test_catalog_api as fixture

ROUTE='/api/admin/playlist-access'
URL='https://example.invalid/list?username=fixture%2Buser&password=fixture%26secret'
class PlaylistAccessTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post
    def login(self,email,password):
        st,_,c=self.post('/api/admin/login',{'email':email,'password':password})
        self.assertEqual(st,200);return c.split(';')[0]
    def account(self):
        d=self.post('/api/device/register',{})[1]
        return d,self.login('admin@example.invalid',server.PASSWORD)
    def test_exact_url_and_protected_fields_no_bulk_exposure(self):
        d,c=self.account();jobs=server.CATALOG_V3
        job=jobs.add_playlist(d['code'],'Lista fixture',URL)
        self.assertTrue(jobs.process_one())
        args={'code':d['code'],'playlist':job['playlist']}
        st,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertNotIn('fixture%26secret',json.dumps(rows))
        self.assertEqual(self.post(ROUTE,args)[0],401)
        st,r,_=self.post(ROUTE,args,c);self.assertEqual(st,200,r)
        self.assertEqual((r['url'],r['dns'],r['username'],r['password']),
                         (URL,'https://example.invalid','fixture+user','fixture&secret'))
        # Credentials response is explicitly non-cacheable.
        h=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            h.request('POST',ROUTE,json.dumps(args),{'Content-Type':'application/json','Cookie':c})
            response=h.getresponse();self.assertEqual(response.status,200)
            self.assertIn('no-store',response.getheader('Cache-Control'));response.read()
        finally:h.close()
        st,g,_=self.post('/api/admin/subresellers',{'name':'Titular','email':'fixture-owner@example.invalid','password':'fixture-password-123','monthly':True},c)
        self.assertEqual(st,201,g);group=g['group_id']
        own=self.login('fixture-owner@example.invalid','fixture-password-123')
        with server.connect() as db:
            db.execute("INSERT INTO client_meta(code,group_id,category) VALUES(?,?,'unclassified') ON CONFLICT(code) DO UPDATE SET group_id=excluded.group_id",(d['code'],group))
            db.execute("INSERT INTO reseller_dns(group_id,url,label,position) VALUES(?,?,?,?)",(group,'https://example.invalid','Fixture',1))
        st,_,_=self.post('/api/admin/clients',{'action':'mac_password','code':d['code'],'new_mac_password':'fixture-pass-000'},own)
        self.assertEqual(st,200)
        self.assertEqual(self.post(ROUTE,args,own)[0],200)
        st,r,_=self.post(ROUTE,args,c);self.assertEqual(st,403);self.assertEqual(r['error_code'],'mac_password_required')
        self.assertEqual(self.post(ROUTE,dict(args,mac_password='fixture-pass-000'),c)[0],200)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':d['code'],'playlist':job['playlist'],'mac_password':'fixture-pass-000'},c)[0],200)
        self.assertNotEqual(self.post(ROUTE,dict(args,mac_password='fixture-pass-000'),c)[0],200)
    def test_pending_source_and_other_reseller_cannot_access_or_register_same_mac(self):
        d,c=self.account()
        def reseller(name):
            email=name+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','monthly':True},c)
            self.assertEqual(st,201,g)
            return g['group_id'],self.login(email,'fixture-password-123')
        group,own=reseller('fixture-a');_,other=reseller('fixture-b')
        with server.connect() as db:
            db.execute("INSERT INTO client_meta(code,group_id,category) VALUES(?,?,'unclassified') ON CONFLICT(code) DO UPDATE SET group_id=excluded.group_id",(d['code'],group))
            db.execute("UPDATE android_device_cloud SET native_mac=? WHERE device=?",('06:AA:BB:CC:DD:EE',d['code']))
            db.execute("INSERT INTO reseller_dns(group_id,url,label,position) VALUES(?,?,?,?)",(group,'https://example.invalid','Fixture',1))
        # Scope check happens before resolving any secrets or contacting the provider.
        job=server.CATALOG_V3.add_playlist(d['code'],'Pendente fixture',URL)
        args={'code':d['code'],'playlist':job['playlist']}
        self.assertEqual(self.post(ROUTE,args,other)[0],403)
        self.assertEqual(self.post(ROUTE,args,own)[0],200)
        r=self.post('/api/admin/monthly',{'action':'activate','code':'06:AA:BB:CC:DD:EE','m3u_url':URL,'request_id':'fixture-duplicate-mac-123','server_first':True},other)
        self.assertEqual(r[0],403,r[1]);self.assertIn('MAC já cadastrado por outro usuário',r[1]['error'])
        st,result,_=self.post('/api/admin/clients',{'action':'claim','code':'06:AA:BB:CC:DD:EE','pin':'12345678','name':'Tentativa'},other)
        self.assertEqual(st,403,result);self.assertIn('MAC já cadastrado por outro usuário',result['error'])
        # Owner retains exactly the same slot and saved source.
        st,info,_=self.post(ROUTE,args,c);self.assertEqual(st,200,info);self.assertEqual(info['url'],URL)
        self.assertEqual(info['source_kind'],'pending')
        self.assertEqual(server.CATALOG_V3.playlist_rows(d['code'])[0]['id'],job['playlist'])
    def test_xtream_url_is_labeled_reconstructed(self):
        d,c=self.account();jobs=server.CATALOG_V3
        owner=d['code'];revision='1'*32
        config={'base':'https://example.invalid','auth':{'username':'fixture','password':'test&pass'},'output':'m3u8'}
        with jobs.store.connect() as db:
            db.execute('INSERT INTO direct_playlists VALUES (?,?,?)',(owner,revision,jobs.vault.seal(json.dumps(config),'direct:'+owner+':'+revision)))
        st,r,_=self.post(ROUTE,{'code':owner,'playlist':owner},c)
        self.assertEqual(st,200,r);self.assertEqual(r['source_kind'],'xtream')
        self.assertEqual(r['password'],'test&pass')
        query=parse_qs(urlsplit(r['url']).query)
        self.assertEqual(query['output'],['m3u8'])

if __name__=='__main__':unittest.main()
