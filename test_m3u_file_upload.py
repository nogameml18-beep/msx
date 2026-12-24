"""Real HTTP upload using synthetic M3U; no third-party media."""
import http.client
import json
import time
import unittest
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import server
import test_catalog_api as fixture

PREFIX='/api/admin/catalog/file-'
FILE=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",File sample\nhttps://example.invalid/movie/123.mp4\n#EXTINF:-1 group-title="TV",Live sample\nhttps://example.invalid/live/1.m3u8\n'
URL='https://example.invalid/get.php?username=fixture&password=secret-fixture'

class FileUploadHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def account(self):
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,device['code']))
        return device,cookie.split(';')[0]

    def prepare(self,device,cookie,file=FILE,**extra):
        return self.post(PREFIX+'prepare',dict(code=device['code'],name='Arquivo autorizado',url=URL,size=len(file),**extra),cookie)

    def chunk(self,ticket,offset,body,cookie):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request('POST',PREFIX+'chunk',body=body,headers={'Content-Type':'application/octet-stream',
                      'X-WV-Upload-Token':ticket,'X-WV-Upload-Offset':str(offset),'Cookie':cookie})
            r=c.getresponse()
            return r.status,json.loads(r.read())
        finally:c.close()

    def finish(self,ticket,cookie):
        status,data,_=self.post(PREFIX+'finish',{'ticket':ticket},cookie)
        self.assertEqual(status,202,data)
        till=time.monotonic()+10
        while time.monotonic()<till:
            status,r,_=self.post(PREFIX+'status',{'ticket':ticket},cookie)
            self.assertEqual(status,200,r)
            if r['state'] in ('failed','ready'):return r
            time.sleep(.05)
        self.fail('Upload job did not finish')

    def test_upload_file_publish_without_origin_request(self):
        d,c=self.account()
        status,r,_=self.prepare(d,c)
        self.assertEqual(status,201,r)
        t=r['ticket']
        with patch.object(server.CATALOG_V3,'opener',side_effect=AssertionError('Origin not used')):
            self.assertEqual(self.chunk(t,0,FILE[:25],c),(200,{'received':25}))
            self.assertEqual(self.chunk(t,25,FILE[25:],c),(200,{'received':len(FILE)}))
            done=self.finish(t,c)
        self.assertEqual(done['state'],'ready',done)
        self.assertEqual(done['count'],2)
        self.assertNotIn('secret-fixture',json.dumps(done))
        _,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['count'],2)
        self.assertTrue(rows[0]['ready'])
        self.assertTrue(rows[0]['selected'])

    def test_invalid_file_never_publishes(self):
        d,c=self.account(); file=b'NOT M3U'
        status,r,_=self.prepare(d,c,file);self.assertEqual(status,201,r)
        t=r['ticket'];self.assertEqual(self.chunk(t,0,file,c)[0],200)
        done=self.finish(t,c)
        self.assertEqual(done['state'],'failed')
        _,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(rows,[])

    def test_ticket_requires_same_session_and_exact_offset(self):
        d,c=self.account(); status,r,_=self.prepare(d,c);self.assertEqual(status,201,r)
        t=r['ticket']
        _,_,other=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        other=other.split(';')[0]
        self.assertEqual(self.chunk(t,0,FILE[:20],other)[0],403)
        self.assertEqual(self.chunk(t,1,FILE[:20],c)[0],400)
        self.assertEqual(self.chunk(t,0,FILE[:20],c)[0],200)
        self.assertEqual(self.post(PREFIX+'finish',{'ticket':t},c)[0],400)
        self.assertEqual(self.post(PREFIX+'abort',{'ticket':t},c)[0],200)
        self.assertEqual(self.chunk(t,20,FILE[20:],c)[0],403)

    def test_38_mib_chunks_and_preserve_current_list(self):
        d,c=self.account()
        jobs=server.CATALOG_V3
        old=jobs.add_playlist(d['code'],'Anterior','https://example.invalid/catalog')
        self.assertTrue(jobs.process_one())
        jobs.select_playlist(d['code'],old['playlist'])
        # Real 38 MiB across 10 chunks, with bounded individual lines.
        # Comments exercise transport without inventing thousands of titles.
        comment=b'#'+b'x'*4094+b'\n'
        data=FILE+comment*(38*1024*1024//len(comment))
        status,r,_=self.prepare(d,c,data)
        self.assertEqual(status,201,r)
        t=r['ticket'];step=r['chunk_bytes']
        for offset in range(0,len(data),step):
            block=data[offset:offset+step]
            self.assertEqual(self.chunk(t,offset,block,c),(200,{'received':offset+len(block)}))
            if offset==0: # exact replay after a dropped response
                self.assertEqual(self.chunk(t,offset,block,c),(200,{'received':len(block)}))
        done=self.finish(t,c)
        self.assertEqual(done['state'],'ready',done)
        self.assertEqual(done['count'],2)
        _,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(len(rows),2)
        self.assertEqual(next(x['id'] for x in rows if x['selected']),old['playlist'])

    def test_authorization_rechecked_after_upload(self):
        d,c=self.account()
        status,r,_=self.prepare(d,c)
        self.assertEqual(status,201,r)
        t=r['ticket'];self.assertEqual(self.chunk(t,0,FILE,c)[0],200)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(d['code'],))
        done=self.finish(t,c)
        self.assertEqual(done['state'],'failed')
        _,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(rows,[])

    def test_reject_reseller_outside_registered_origin(self):
        d,admin=self.account()
        st,g,_=self.post('/api/admin/subresellers',{'name':'Local fixture','email':'file-reseller@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201,g)
        group=g['group_id']
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'name':'Fixture','group_id':group,'category':'monthly'},admin)[0],200)
        _,_,reseller=self.post('/api/admin/login',{'email':'file-reseller@example.invalid','password':'fixture-password-123'})
        reseller=reseller.split(';')[0]
        self.assertEqual(self.prepare(d,reseller)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-provider',{'group_id':group,'action':'add','url':'https://example.invalid'},reseller)[0],200)
        bad=FILE.replace(b'example.invalid/movie',b'other.invalid/movie')
        st,r,_=self.prepare(d,reseller,bad)
        self.assertEqual(st,201,r)
        t=r['ticket'];self.assertEqual(self.chunk(t,0,bad,reseller)[0],200)
        done=self.finish(t,reseller)
        self.assertEqual(done['state'],'failed')
        self.assertIn('não autorizado',done['message'])
        self.assertEqual(self.post('/api/admin/playlists',{'action':'list','code':d['code']},reseller)[1],[])

    def test_pre_activation_upload_does_not_grant_license(self):
        _,d,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(self.prepare(d,None)[0],401)
        cookie=cookie.split(';')[0]
        before=self.post('/api/device/status',{'token':d['token']})[1]
        st,r,_=self.prepare(d,cookie)
        self.assertEqual(st,201,r)
        t=r['ticket'];self.assertEqual(self.chunk(t,0,FILE,cookie)[0],200)
        self.assertEqual(self.finish(t,cookie)['state'],'ready')
        after=self.post('/api/device/status',{'token':d['token']})[1]
        self.assertEqual(after['status'],before['status'])
        self.assertNotEqual(after['status'],'active')
        with server.connect() as db:
            self.assertFalse(db.execute('SELECT expires FROM devices WHERE code=?',(d['code'],)).fetchone()[0])

class EncryptedUploadTests(unittest.TestCase):
    def test_ciphertext_and_one_time_publish(self):
        from catalog_file_import import Uploads
        manager=Uploads()
        received=[]
        finished=threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            def consume(stream):
                received.append(stream.read())
                finished.set()
                return {'count':1,'playlist':'fixture'}
            data=b'sensitive fixture password=not-real'
            info=manager.create('session',len(data),Path(directory),consume,lambda:None)
            t=info['ticket']
            manager.append(t,'session',0,data[:8])
            manager.append(t,'session',8,data[8:])
            row=manager.sessions[t]
            row['file'].seek(0)
            self.assertNotIn(data,row['file'].read())
            manager.finish(t,'session')
            self.assertTrue(finished.wait(3))
            deadline=time.monotonic()+3
            while manager.status(t,'session')['state']=='importing' and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertEqual(manager.status(t,'session')['state'],'ready')
            self.assertEqual(received,[data])
            self.assertTrue(row['file'].closed)
            self.assertNotIn('cipher',row)
            manager.finish(t,'session')
            self.assertEqual(received,[data])

if __name__=='__main__':unittest.main()
