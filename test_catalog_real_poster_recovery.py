"""Verified catalog portraits: actual local HTTP routes and synthetic origins."""
import contextlib
import http.client
import io
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from PIL import Image
import artwork_thumbs as art
import movie_details as metadata
import server
import test_catalog_api as fixture


def jpeg(width,height,color='navy'):
    stream=io.BytesIO()
    Image.new('RGB',(width,height),color).save(stream,'JPEG')
    return stream.getvalue(),'image/jpeg'


class CoverRoleTests(unittest.TestCase):
    def test_invalid_legacy_poster_key_is_not_reused_for_movie_cover(self):
        from tempfile import TemporaryDirectory
        calls=[]
        with TemporaryDirectory() as folder:
            options=dict(fetch=lambda u:(calls.append(u.geturl()) or jpeg(1280,720)),
                         persistent_path=Path(folder)/'art.sqlite',stamp=lambda scope:'authorized-session')
            cache=art.ArtworkThumbs(**options)
            self.assertIsNotNone(cache.disk)
            source='https://covers.example/frame.jpg';scope=('d','o','r')
            legacy=cache.issue(source,scope)
            self.assertEqual(cache.render_status(cache.grant(legacy.removeprefix(art.PREFIX)))[0],200)
            # Reconstruct the service from old durable bytes, as on Railway
            # update. The movie-specific grant must use a distinct cache key.
            cache=art.ArtworkThumbs(**options)
            self.assertEqual(cache.issue(source,scope),legacy)
            movie=cache.issue(source,scope,movie_poster=True)
            self.assertNotEqual(movie,legacy)
            self.assertEqual(cache.render_status(cache.grant(movie.removeprefix(art.PREFIX))),(502,None))
            self.assertEqual(cache.render_status(cache.grant(movie.removeprefix(art.PREFIX))),(502,None))
            self.assertEqual(len(calls),2)
            self.assertEqual(cache.render_status(cache.grant(legacy.removeprefix(art.PREFIX)))[0],200)
        self.assertIsNone(art.resize(*jpeg(32,48),art.MOVIE_POSTER_SIZE))
        self.assertTrue(art.resize(*jpeg(300,296),art.MOVIE_POSTER_SIZE))
        self.assertTrue(art.resize(*jpeg(300,450),art.MOVIE_POSTER_SIZE))

    def test_detail_identity_rejects_conflicting_year_name_or_id(self):
        item={'id':'12','kind':'movie','name':'[DUB] Example (2013)','_provider_metadata':{'year':'2013','original_title':'Original'}}
        self.assertTrue(metadata.artwork_detail_matches(item,{'name':'Original','year':'2013','cover_big':'x'}))
        self.assertTrue(metadata.artwork_detail_matches(item,{'cover_big':'x'}))
        for other in ({'title':'Different'},{'name':'Example','year':'2021'},{'stream_id':99}):
            self.assertFalse(metadata.artwork_detail_matches(item,other))


class CatalogRecoveryHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def device(self):
        status,device,_=self.post('/api/device/register',{})
        self.assertEqual(status,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,device['code']))
        return device

    def get(self,path):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=6)
        try:
            c.request('GET',path)
            r=c.getresponse();return r.status,r.getheader('Content-Type'),r.read()
        finally:c.close()

    def test_m3u_wide_cover_is_rejected_then_exact_year_tmdb_fallback(self):
        device=self.device()
        manifest=b'''#EXTM3U
#EXTINF:-1 group-title="Filmes" tvg-logo="https://covers.example/still.jpg?secret=signed" year=2013,Fixture Movie 2013
https://provider.example/movie/1.mp4
#EXTINF:-1 group-title="Filmes" tvg-logo="https://covers.example/real.jpg",Fixture Valid
https://provider.example/movie/2.mp4
'''
        rev=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest))['version']
        seen=[]
        def fetch(url):
            seen.append(url.path)
            return jpeg(1280,720) if url.path=='/still.jpg' else jpeg(320,480)
        cache=art.ArtworkThumbs(fetch=fetch,persistent_path=Path(self.tmp.name)/'art.sqlite',
                                stamp=server.artwork_session_stamp)
        meta=metadata.Metadata();matches=[]
        def lookup(path,args,deadline):
            matches.append((path,args))
            return {'results':[{'id':1,'title':'Fixture Movie','release_date':'2013-04-04','poster_path':'/exact-2013.jpg'},
                               {'id':2,'title':'Fixture Movie','release_date':'2021-04-04','poster_path':'/wrong-remake.jpg'}]}
        with patch.multiple(server,ARTWORK_THUMBS=cache,MOVIE_METADATA=meta),patch.object(meta,'_request',side_effect=lookup):
            args=dict(token=device['token'],version=rev,kind='movie',artwork_thumbs=True)
            status,data,_=self.post('/api/device/catalog/vod-browse',args)
            self.assertEqual(status,200,data);self.assertNotIn('secret=signed',str(data))
            rows={r['name']:r for r in data['items']}
            bad=rows['Fixture Movie 2013'];good=rows['Fixture Valid']
            self.assertEqual(self.get(bad['thumb'])[0],502)
            code,mime,body=self.get(good['thumb'])
            self.assertEqual((code,mime),(200,'image/jpeg'))
            with Image.open(io.BytesIO(body)) as image:self.assertLess(image.width,image.height)
            request=dict(token=device['token'],version=rev,seq=bad['seq'],artwork_only=True)
            status,fallback,_=self.post('/api/device/movie/details',request)
            self.assertEqual(status,200)
            self.assertEqual(fallback['poster_source'],'tmdb_fallback');self.assertIn('/exact-2013.jpg',fallback['poster'])
            self.assertNotIn('wrong-remake',str(fallback));self.assertEqual(seen.count('/still.jpg'),1)
            self.assertEqual(matches[0][1]['year'],'2013')
            self.post('/api/device/movie/details',request)
            self.assertEqual(len(matches),1)

    def test_xtream_recovery_reads_exact_authorized_detail_once(self):
        dev=self.device();calls=[]
        @contextlib.contextmanager
        def provider(url):
            args=parse_qs(urlsplit(url).query);action=args.get('action',[''])[0]
            if not action:payload={'user_info':{'auth':1,'status':'Active'}}
            elif action.endswith('_categories'):payload=[{'category_id':'1','category_name':'Filmes'}]
            elif action=='get_vod_streams':payload=[
                {'stream_id':12,'category_id':'1','name':'Fixture direct (2013)','stream_icon':'https://covers.example/wide.jpg','container_extension':'mp4'},
                {'stream_id':13,'category_id':'1','name':'Fixture no art (2013)','stream_icon':'https://covers.example/notfound.jpg','container_extension':'mp4'}]
            elif action=='get_series':payload=[]
            elif action=='get_live_streams':payload=[]
            elif action=='get_vod_info':
                ident=args['vod_id'][0];calls.append(ident)
                payload={'info':{'name':'Fixture direct' if ident=='12' else 'Other unrelated',
                    'year':'2013','cover_big':'https://covers.example/true.jpg' if ident=='12' else 'https://covers.example/wrong.jpg'}}
            else:raise AssertionError(action)
            yield io.BytesIO(json.dumps(payload).encode())
        jobs=server.CATALOG_V3;jobs.opener=provider;jobs.direct.opener=provider
        jobs.enqueue(dev['code'],'https://provider.example/get.php?username=fixture&password=sample&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        rev,source=jobs.direct_source(dev['code'])
        seen=[]
        def fetch(url):
            seen.append(url.path)
            if url.path=='/notfound.jpg':raise art.ArtworkFailure(404)
            return jpeg(1280,720) if url.path=='/wide.jpg' else jpeg(320,480)
        cache=art.ArtworkThumbs(fetch=fetch)
        with patch.object(server,'ARTWORK_THUMBS',cache),patch.object(server.MOVIE_METADATA,'poster',return_value=None) as tmdb:
            args=dict(token=dev['token'],version=rev,kind='movie',artwork_thumbs=True)
            status,body,_=self.post('/api/device/catalog/vod-browse',args)
            self.assertEqual(status,200,body);self.assertEqual(calls,[])
            first=next(r for r in body['items'] if str(r['id'])=='12')
            self.assertEqual(self.get(first['thumb'])[0],502)
            req=dict(token=dev['token'],version=rev,category='1',id='12',artwork_only=True)
            a=self.post('/api/device/movie/details',req)
            self.assertEqual(a[0],200,a[1]);self.assertEqual(a[1]['poster_source'],'playlist')
            self.assertEqual(self.get(a[1]['poster'])[0],200)
            b=self.post('/api/device/movie/details',req)
            self.assertEqual(a[1]['poster'],b[1]['poster'])
            self.assertEqual(calls,['12']);self.assertEqual(seen.count('/true.jpg'),1)
            tmdb.assert_not_called()
            c=self.post('/api/device/movie/details',dict(req,id='13'))
            self.assertEqual(c[0],200,c[1]);self.assertNotIn('poster',c[1])
            self.assertNotIn('/wrong.jpg',seen)
            self.assertEqual(calls,['12','13'])


class BrowserPosterRetryTests(unittest.TestCase):
    setUp=CatalogRecoveryHttpTests.setUp
    tearDown=CatalogRecoveryHttpTests.tearDown
    post=CatalogRecoveryHttpTests.post
    device=CatalogRecoveryHttpTests.device

    def test_mobile_and_msx_visible_card_recovers_pending_same_grant(self):
        import os,re
        from playwright.sync_api import sync_playwright,expect
        from tv_browser_test_setup import select_startup_profile
        dev=self.device()
        rows=['#EXTM3U']
        for n in range(1,25):
            rows += [f'#EXTINF:-1 group-title="Gerais" tvg-logo="https://covers.example/real-{n}.jpg",A Title {n:02d}',
                     f'https://provider.example/movie/{n}.mp4']
        rows += ['#EXTINF:-1 group-title="Recuperação" tvg-logo="https://covers.example/still.jpg" year=2013,ZZ Retry (2013)',
                 'https://provider.example/movie/25.mp4',
                 '#EXTINF:-1 group-title="Séries" series-poster="https://covers.example/series.jpg",Series S01E01',
                 'https://provider.example/series/26.mp4']
        rev=server.CATALOG_V3.store.import_stream(dev['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))['version']
        cache=art.ArtworkThumbs(fetch=lambda url:jpeg(1280,720) if url.path=='/still.jpg' else jpeg(320,480))
        origin=f'http://127.0.0.1:{self.http.server_port}'
        exact='https://image.tmdb.org/t/p/w185/recovered-2013.jpg'
        with patch.object(server,'ARTWORK_THUMBS',cache),patch.object(server.MOVIE_METADATA,'poster',return_value=exact):
            # A legitimate but currently unvalidated provider reference was
            # sent on a pending response; it is NOT a usable portrait.
            bad=cache.issue('https://covers.example/still.jpg',(dev['code'],dev['code'],rev),movie_poster=True)
            with sync_playwright() as play:
                browser=play.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
                try:
                    for touch,path in ((True,'/tv'),(False,'/msx/cinema')):
                        context=browser.new_context(viewport={'width':390 if touch else 1280,'height':844 if touch else 720},
                            is_mobile=touch,has_touch=touch,user_agent='Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/138.0.0.0 Mobile Safari/537.36' if touch else 'SMART-TV Tizen MSX')
                        try:
                            page=context.new_page();page.set_default_timeout(10000)
                            tok=json.dumps(dev['token'])
                            page.add_init_script(f"localStorage.setItem('wv_device_token',{tok});localStorage.setItem('wv_native_token',{tok});")
                            select_startup_profile(page)
                            page.route('https://image.tmdb.org/**',lambda req:req.fulfill(content_type='image/jpeg',body=jpeg(320,480,'green')[0]))
                            page.goto(origin+path)
                            nav=page.locator('#mobileNav [data-nav=movie]:visible,#topNav [data-nav=movie]:visible').first
                            expect(nav).to_be_visible()
                            expect(page.locator("#wvHomePreload")).to_have_count(0,timeout=7000)
                            # Only the target's first artwork-only response is
                            # pending. Subsequent response comes from real HTTP
                            # fallback logic and only the valid image is painted.
                            requests=[]
                            def pending(req):
                                payload=req.request.post_data_json
                                if payload.get('artwork_only') and payload.get('seq')==25:
                                    requests.append(payload)
                                    if len(requests)==1:
                                        req.fulfill(json={'poster_source':'playlist','poster':bad,'artwork_pending':True})
                                        return
                                req.continue_()
                            page.route('**/api/device/movie/details',pending)
                            nav.click()
                            if touch:page.locator('.wvCompactCategoryTrigger').click()
                            category=page.get_by_role('button',name=re.compile('Recuperação')).first
                            expect(category).to_be_attached();category.scroll_into_view_if_needed();category.click()
                            card=page.get_by_role('button',name='ZZ Retry (2013)',exact=False).first
                            expect(card).to_be_visible()
                            image=card.locator('img').first
                            page.wait_for_function("""image=>image.naturalWidth>0&&image.naturalHeight>image.naturalWidth&&
                               image.style.visibility==='visible'&&image.getAttribute('src').includes('recovered-2013.jpg')
                               """,arg=image.element_handle(),timeout=15000)
                            self.assertGreaterEqual(len(requests),2)
                            print('PASS real catalog pending -> exact portrait',path,flush=True)
                        finally:context.close()
                finally:browser.close()
