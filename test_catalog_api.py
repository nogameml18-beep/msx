import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
import server
from catalog_jobs import CatalogJobs

M3U=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Example film\nhttps://example.invalid/movie/1.mp4\n#EXTINF:-1 group-title="TV",Example channel\nhttps://example.invalid/live/2.m3u8\n'
@contextlib.contextmanager
def fake_open(url):
    yield io.BytesIO(M3U if 'bad' not in url else b'invalid\n')

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        server.DB=Path(self.tmp.name)/'legacy.sqlite3'
        server.PASSWORD='test-password-12345'
        server.PUBLIC=''
        server.RAILWAY=False
        server.SESSIONS.clear();server.ATTEMPTS.clear()
        server.init()
        server.CATALOG_V3=CatalogJobs(Path(self.tmp.name)/'catalog.sqlite3',opener=fake_open)
        self.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        server.CATALOG_V3.close();server.CATALOG_V3=None
        self.tmp.cleanup()
    def post(self,path,data,cookie=None):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={'Content-Type':'application/json'}
        if cookie:headers['Cookie']=cookie
        try:
            c.request('POST',path,body=json.dumps(data),headers=headers)
            r=c.getresponse();return r.status,json.loads(r.read()),r.getheader('Set-Cookie')
        finally:c.close()
    def test_mac_and_pending_provider(self):
        _,a,_=self.post('/api/device/register',{})
        self.assertRegex(a['mac'],r'^02(?::[0-9A-F]{2}){5}$')
        self.assertEqual(server.device_code(a['mac']),a['code'])
        _,_,cookie=self.post('/api/admin/login',{'password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        self.assertEqual(self.post('/api/admin/provider',{'action':'add','url':'http://example.invalid'},cookie)[0],200)
        p=server.CATALOG_V3.provider.config()
        status,j,_=self.post('/api/device/provider/connect',{'token':a['token'],'provider':p['code'],'username':'fake','password':'fake'})
        self.assertEqual(status,202)
        self.assertEqual(self.post('/api/device/provider/status',{'token':a['token'],'id':j['id']})[1]['state'],'queued')
        self.assertEqual(self.post('/api/device/catalog/page',{'token':a['token']})[0],403)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':a['mac'],'name':'test','days':365},cookie)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
        self.post('/api/admin/update',{'action':'block','code':a['mac']},cookie)
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':p['code'],'username':'fake','password':'fake'})[0],403)
    def test_multiple_playlists(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        for d in (a,b):
            self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':365},cookie)
        def add(name):
            st,j,_=self.post('/api/admin/playlists',{'action':'add','code':a['code'],'name':name,'url':'https://example.invalid/catalog'},cookie)
            self.assertEqual(st,202)
            self.assertTrue(server.CATALOG_V3.process_one())
            return j['playlist']
        first=add('Principal')
        second=add('Reserva')
        token=a['token']
        st,rows,_=self.post('/api/device/playlists',{'token':token})
        self.assertEqual(st,200);self.assertEqual(len(rows),2)
        self.assertEqual(sum(bool(x['selected']) for x in rows),1)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':b['token'],'playlist':first})[0],400)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':token,'playlist':first})[0],200)
        _,one,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertEqual(self.post('/api/device/playlists/select',{'token':token,'playlist':second})[0],200)
        _,two,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertNotEqual(one['version'],two['version'])
        self.assertEqual(self.post('/api/device/catalog/play',{'token':token,'version':one['version'],'seq':1})[0],404)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':b['code'],'playlist':second},cookie)[0],400)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'rename','code':a['code'],'playlist':first,'name':'Esportes'},cookie)[0],200)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':a['code'],'playlist':second},cookie)[0],200)
        _,fallback,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertEqual(fallback['version'],one['version'])
        self.assertEqual(self.post('/api/device/status',{'token':token})[1]['status'],'active')
    def test_explicit_removal_and_replacement(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        for d in (a,b):
            self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':365},cookie)
            self.assertEqual(self.post('/api/admin/catalog/import',{'code':d['code'],'url':'https://example.invalid/catalog'},cookie)[0],202)
            self.assertTrue(jobs.process_one())
        first=jobs.store.summary(a['code'])['version']
        other=jobs.store.summary(b['code'])['version']
        with jobs.store.connect() as db:
            db.execute("UPDATE catalog_versions SET created=1")
        self.assertEqual(jobs.store.collect_inactive(),0)
        self.assertEqual(jobs.store.summary(a['code'])['version'],first)
        self.assertEqual(jobs.store.summary(b['code'])['version'],other)
        self.post('/api/admin/provider',{'action':'add','url':'http://example.invalid'},cookie)
        provider=jobs.provider.config()['code']
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':provider,'username':'u','password':'p'})[0],400)
        self.assertEqual(jobs.store.summary(a['code'])['version'],first)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'},cookie)[0],202)
        self.assertTrue(jobs.process_one())
        new=jobs.store.summary(a['code'])['version']
        self.assertNotEqual(first,new)
        with jobs.store.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM catalog_versions WHERE id=?',(first,)).fetchone())
        self.assertEqual(self.post('/api/admin/playlists',{'code':a['code'],'action':'remove','playlist':a['code']},cookie)[0],200)
        self.assertTrue(jobs.primary_removed(a['code']))
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':provider,'username':'u','password':'p'})[0],400)
        self.assertEqual(jobs.store.collect_inactive(),2)
        self.assertEqual(jobs.store.summary(a['code'])['count'],0)
        self.assertEqual(jobs.store.summary(b['code'])['version'],other)
        with jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],2)
        self.assertEqual(self.post('/api/device/status',{'token':a['token'],'catalog':True})[1]['items'],[])
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
    def test_end_to_end(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/device/catalog/summary',{'token':a['token']})[0],403)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'})[0],401)
        status,_,cookie=self.post('/api/admin/login',{'password':server.PASSWORD})
        self.assertEqual(status,200);cookie=cookie.split(';')[0]
        for d in (a,b):
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':365},cookie)[0],200)
        status,j,_=self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog?password=fake'},cookie)
        self.assertEqual(status,202)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'},cookie)[0],400)
        self.assertTrue(server.CATALOG_V3.process_one())
        status,job,_=self.post('/api/admin/catalog/status',{'code':a['code'],'id':j['id']},cookie)
        self.assertEqual((status,job['state'],job['count']),(200,'ready',2))
        self.assertNotIn('source',job)
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':a['code'],'id':''},cookie)[1]['id'],j['id'])
        status,info,_=self.post('/api/device/status',{'token':a['token'],'catalog':False,'supports_v3':True})
        self.assertEqual((status,info['catalog_v3'],info['count']),(200,True,2))
        self.assertNotIn('items',info)
        self.assertEqual(self.post('/api/device/status',{'token':a['token'],'catalog':True})[0],409)
        status,info,_=self.post('/api/device/status',{'token':a['token'],'catalog':True,'supports_v3':True})
        self.assertEqual(status,200);self.assertNotIn('items',info)
        status,p,_=self.post('/api/device/catalog/page',{'token':a['token'],'limit':1})
        self.assertEqual(status,200);self.assertEqual(len(p['items']),1);self.assertNotIn('url',p['items'][0])
        status,q,_=self.post('/api/device/catalog/page',{'token':a['token'],'after':p['next'],'version':p['version'],'limit':1})
        self.assertEqual((status,q['items'][0]['seq']),(200,2))
        play={'version':p['version'],'seq':p['items'][0]['seq']}
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=b['token']))[0],404)
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=a['token']))[0],200)
        _,bad,_=self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/bad'},cookie)
        server.CATALOG_V3.process_one()
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':a['code'],'id':bad['id']},cookie)[1]['state'],'failed')
        self.assertEqual(self.post('/api/device/catalog/summary',{'token':a['token']})[1]['version'],p['version'])
        self.post('/api/admin/update',{'action':'block','code':a['code']},cookie)
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=a['token']))[0],403)
if __name__=='__main__':unittest.main()
