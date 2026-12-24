"""URL handoff using one-time panel authorization; synthetic M3U only."""
import http.client
import json
import time
import unittest
from unittest.mock import patch
import server
import test_catalog_api as fixture
from test_m3u_file_upload import FILE,URL

NATIVE='/api/device/m3u-link/'
PANEL='/api/admin/catalog/file-url'

class NativeUrlTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post
    def account(self):
        _,d,_=self.post('/api/device/register',{})
        _,_,c=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        return d,c.split(';')[0]
    def issue(self,d,c,url=URL):
        return self.post(PANEL,{'code':d['code'],'name':'URL M3U fixture','url':url,'apply_on_device':True},c)
    def native_chunk(self,info,offset,body):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request('POST',NATIVE+'chunk',body=body,headers={
                'Content-Type':'application/octet-stream','X-WV-Upload-Token':info['ticket'],
                'X-WV-Native-Key':info['access'],'X-WV-Upload-Offset':str(offset)})
            r=c.getresponse();return r.status,json.loads(r.read())
        finally:c.close()
    def finish(self,info,n):
        data={'ticket':info['ticket'],'access':info['access'],'received':n}
        st,r,_=self.post(NATIVE+'finish',data)
        self.assertEqual(st,202,r)
        end=time.monotonic()+10
        while time.monotonic()<end:
            st,r,_=self.post(NATIVE+'status',{'ticket':info['ticket'],'access':info['access']})
            self.assertEqual(st,200,r)
            if r['state'] in ('ready','failed'):return r
            time.sleep(.05)
        self.fail('Import did not finish')
    def test_native_url_grant_keeps_exact_http_ts_and_no_file_size(self):
        d,c=self.account()
        url=URL.replace('https://','http://')+'&type=m3u_plus&output=mpegts'
        st,r,_=self.issue(d,c,url)
        self.assertEqual(st,201,r)
        self.assertNotIn('secret-fixture',json.dumps(r))
        g=r['grant']
        st,info,_=self.post(NATIVE+'open',{'grant':g})
        self.assertEqual(st,201,info)
        self.assertEqual(info['url'],url)
        self.assertEqual(self.post(NATIVE+'open',{'grant':g})[0],403)
        with patch.object(server.CATALOG_V3,'opener',side_effect=AssertionError('No provider fetch from server')):
            self.assertEqual(self.native_chunk(info,0,FILE[:41]),(200,{'received':41}))
            self.assertEqual(self.native_chunk(info,41,FILE[41:]),(200,{'received':len(FILE)}))
            self.assertEqual(self.post(NATIVE+'finish',{'ticket':info['ticket'],'access':info['access'],'received':len(FILE)-1})[0],400)
            final=self.finish(info,len(FILE))
        self.assertEqual(final['state'],'ready',final)
        self.assertNotIn('secret-fixture',json.dumps(final))
        self.assertEqual(final['count'],2)
        self.assertEqual(server.CATALOG_V3.playlist_rows(d['code'])[0]['count'],2)
        self.assertNotEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'active')
    def test_hls_url_and_metadata_are_kept_by_shared_parser(self):
        d,c=self.account()
        url=URL+'&type=m3u_plus&output=m3u8'
        data=(b'#EXTM3U url-tvg="https://example.invalid/guide.xml"\n'
              b'#EXTINF:-1 group-title="TV" tvg-id="demo.br" tvg-logo="https://example.invalid/live.jpg",Channel\n'
              b'https://example.invalid/live/u/p/1.m3u8\n'
              b'#EXTINF:-1 group-title="Filmes" plot="Synopsis fixture" year="2025" tvg-logo="https://example.invalid/poster.jpg",Film\n'
              b'https://example.invalid/movie/u/p/2.mp4\n'
              b'#EXTINF:-1 group-title="Series" series-title="Show" season="1" episode="3",Show S01E03\n'
              b'https://example.invalid/series/u/p/3.mp4\n')
        status,r,_=self.issue(d,c,url);self.assertEqual(status,201,r)
        status,info,_=self.post(NATIVE+'open',{'grant':r['grant']})
        self.assertEqual(status,201,info);self.assertEqual(info['url'],url)
        self.assertEqual(self.native_chunk(info,0,data)[0],200)
        done=self.finish(info,len(data));self.assertEqual(done['state'],'ready',done)
        catalog=server.CATALOG_V3
        summary=catalog.store.summary(done['playlist'])
        with catalog.store.connect() as db:
            row=catalog.store._active(db,done['playlist'])
            revision=row['id'];storage=row['storage_id']
            source=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=?',(done['playlist'],)).fetchone()[0]
            self.assertEqual(catalog.vault.open(source,'m3u:'+done['playlist']+':'+revision),url)
            epg=db.execute('SELECT source FROM catalog_epg_sources WHERE version=?',(storage,)).fetchone()[0]
            self.assertIn('https://example.invalid/guide.xml',json.loads(catalog.vault.open(epg,'epg:'+done['playlist']+':'+revision)))
            groups={x['kind'] for x in db.execute('SELECT kind FROM catalog_groups WHERE version=?',(storage,))}
            self.assertEqual(groups,{'live','movie','series'})
            movie=db.execute("SELECT seq,private_logo FROM catalog_items WHERE version=? AND kind='movie'",(storage,)).fetchone()
            self.assertEqual(movie['private_logo'],'https://example.invalid/poster.jpg')
            fields=catalog.store._provider_metadata(db,storage,movie['seq'])
            self.assertEqual(fields['plot'],'Synopsis fixture')
            self.assertEqual(str(fields['year']),'2025')

    def test_native_unknown_length_38_mib_upload(self):
        d,c=self.account()
        st,r,_=self.issue(d,c);self.assertEqual(st,201,r)
        st,info,_=self.post(NATIVE+'open',{'grant':r['grant']});self.assertEqual(st,201,info)
        comment=b'#'+b'x'*4094+b'\n'
        data=FILE+comment*(38*1024*1024//len(comment))
        step=info['chunk_bytes']
        for offset in range(0,len(data),step):
            part=data[offset:offset+step]
            self.assertEqual(self.native_chunk(info,offset,part),(200,{'received':offset+len(part)}))
        result=self.finish(info,len(data))
        self.assertEqual(result['state'],'ready',result)
        self.assertEqual(result['count'],2)

    def test_revoked_panel_grant_and_chunk_access(self):
        d,c=self.account()
        st,r,_=self.issue(d,c);self.assertEqual(st,201,r)
        g=r['grant']
        self.post('/api/admin/logout',{},c)
        self.assertEqual(self.post(NATIVE+'open',{'grant':g})[0],403)
        _,_,c2=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        c2=c2.split(';')[0]
        st,r,_=self.issue(d,c2);self.assertEqual(st,201,r)
        st,info,_=self.post(NATIVE+'open',{'grant':r['grant']});self.assertEqual(st,201,info)
        invalid=dict(info,access='x'*43)
        self.assertEqual(self.native_chunk(invalid,0,FILE)[0],403)
        self.assertEqual(self.native_chunk(info,0,FILE)[0],200)
        self.post('/api/admin/logout',{},c2)
        final=self.finish(info,len(FILE))
        self.assertEqual(final['state'],'failed')
        self.assertEqual(server.CATALOG_V3.playlist_rows(d['code']),[])

    def failed_m3u(self,d,c):
        import contextlib
        from catalog_jobs import TemporaryCatalogError
        url='https://example.invalid/list?username=fixture&password=secret-fixture'
        jobs=server.CATALOG_V3
        @contextlib.contextmanager
        def unavailable(_):
            raise TemporaryCatalogError('fixture provider 406',406)
            yield
        st,job,_=self.post('/api/admin/playlists',{'action':'add','code':d['code'],'name':'Test','url':url},c)
        self.assertEqual(st,202,job)
        with patch.object(jobs,'opener',unavailable):
            self.assertTrue(jobs.process_one())
        st,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(st,200,rows)
        row=next(r for r in rows if r['id']==job['playlist'])
        self.assertEqual(row['failure_http_status'],406,row)
        self.assertTrue(row['can_native_retry'],row)
        self.assertNotIn('secret-fixture',json.dumps(rows))
        return job,url

    def test_failed_url_reimport_reuses_exact_slot(self):
        d,c=self.account()
        job,url=self.failed_m3u(d,c)
        args={'code':d['code'],'playlist':job['playlist'],'job':job['id'],'apply_on_device':True}
        st,r,_=self.post(PANEL,args,c)
        self.assertEqual(st,201,r)
        self.assertNotIn('secret-fixture',json.dumps(r))
        st,info,_=self.post(NATIVE+'open',{'grant':r['grant']})
        self.assertEqual(st,201,info)
        self.assertEqual(info['url'],url)
        self.assertEqual(self.native_chunk(info,0,FILE)[0],200)
        done=self.finish(info,len(FILE))
        self.assertEqual(done['state'],'ready',done)
        self.assertEqual(done['playlist'],job['playlist'])
        st,rows,_=self.post('/api/admin/playlists',{'action':'list','code':d['code']},c)
        self.assertEqual(len(rows),1,rows)
        self.assertTrue(rows[0]['ready'])
        self.assertEqual(rows[0]['state'],'ready')
        self.assertIsNone(rows[0].get('retry_job_id'))
        self.assertEqual(self.post(PANEL,args,c)[0],400)

    def test_failed_url_grant_cannot_move_or_restore_deleted_slot(self):
        d,c=self.account()
        _,other,_=self.post('/api/device/register',{})
        job,_=self.failed_m3u(d,c)
        args={'code':d['code'],'playlist':job['playlist'],'job':job['id']}
        self.assertEqual(self.post(PANEL,dict(args,code=other['code']),c)[0],400)
        st,r,_=self.post(PANEL,args,c)
        self.assertEqual(st,201,r)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':d['code'],'playlist':job['playlist']},c)[0],200)
        self.assertEqual(self.post(NATIVE+'open',{'grant':r['grant']})[0],403)
        self.assertEqual(server.CATALOG_V3.playlist_rows(d['code']),[])

if __name__=='__main__':unittest.main()
