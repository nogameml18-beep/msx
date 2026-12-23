"""List-first prewarming: no real provider, credentials, or production data."""
import contextlib
import io
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from xmltv_guide import XmltvGuide
from catalog_store import iter_m3u
from catalog_jobs import CatalogJobs
from home_snapshot import snapshot
from home_curator import HomeHeroWarmup


def guide(now,idx):
    from datetime import datetime,timezone
    def stamp(value):return datetime.fromtimestamp(value,timezone.utc).strftime('%Y%m%d%H%M%S +0000')
    return (f'<tv><channel id="ch{idx}"><display-name>Canal {idx}</display-name></channel>'
            f'<programme channel="ch{idx}" start="{stamp(now-600)}" stop="{stamp(now+1800)}">'
            f'<title>Programa real {idx}</title></programme></tv>').encode()


class ListWarmTests(unittest.TestCase):
    def test_all_declared_feeds_warm_once_and_revision_isolated(self):
        now=int(time.time());start=(now//86400-1)*86400
        urls=[f'https://epg.example/{n}.xml' for n in range(1,5)]
        calls=[]
        @contextlib.contextmanager
        def opener(url):
            calls.append(url);yield io.BytesIO(guide(now,urls.index(url)+1))
        cache=XmltvGuide(opener);self.addCleanup(cache.close)
        cache.prefetch('owner','rev',urls,start,start+10*86400)
        self.assertEqual(calls,urls)
        for n in range(1,5):
            result=cache.get('owner','rev',urls,f'ch{n}',(f'Canal {n}',),start,start+10*86400,cached_only=True)
            self.assertEqual([r['title'] for r in result],[f'Programa real {n}'])
        self.assertEqual(calls,urls)
        cache.invalidate('owner','new')
        self.assertEqual(cache.get('owner','rev',urls,'ch1',('Canal 1',),start,start+10*86400,cached_only=True),[])

    def test_failed_refresh_keeps_real_last_guide(self):
        from unittest.mock import patch
        import xmltv_guide as mod
        now=int(time.time());start=(now//86400-1)*86400;clock=[100.]
        calls=[]
        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            if len(calls)>1:raise OSError('fixture origin offline')
            yield io.BytesIO(guide(now,1))
        cache=XmltvGuide(opener);self.addCleanup(cache.close)
        feeds=['https://epg.example/guide.xml']
        with patch.object(mod.time,'monotonic',side_effect=lambda:clock[0]):
            cache.prefetch('owner','rev',feeds,start,start+10*86400)
            clock[0]+=mod.FEED_FRESH_SECONDS+1
            cache.prefetch('owner','rev',feeds,start,start+10*86400)
            rows=cache.get('owner','rev',feeds,'ch1',('Canal 1',),start,start+10*86400,cached_only=True)
            self.assertEqual(rows[0]['title'],'Programa real 1')
            self.assertEqual(len(calls),2)

    def test_m3u_status_warm_is_nonblocking_and_deduplicated(self):
        now=int(time.time());entered=Event();release=Event();calls=[]
        url='https://provider.example/list.m3u';epg='https://epg.example/one.xml'
        data=(f'#EXTM3U url-tvg="{epg}"\n#EXTINF:-1 tvg-id="ch1" group-title="TV",Canal 1\n'
              'https://provider.example/live/1.ts\n').encode()
        @contextlib.contextmanager
        def opener(source):
            calls.append(source)
            if source==epg:
                entered.set();release.wait(3);yield io.BytesIO(guide(now,1))
            else:yield io.BytesIO(data)
        with TemporaryDirectory() as d:
            jobs=CatalogJobs(Path(d)/'catalog.db',opener=opener)
            try:
                jobs.enqueue('OWNER',url);self.assertTrue(jobs.process_one())
                rev=jobs.store.summary('OWNER')['version']
                began=time.monotonic();jobs.warm_playlist_guide('OWNER',rev)
                self.assertLess(time.monotonic()-began,.2)
                self.assertTrue(entered.wait(2))
                jobs.warm_playlist_guide('OWNER',rev);release.set()
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    if jobs.m3u_epg('OWNER',rev,1,cached_only=True,now=now):break
                    time.sleep(.02)
                self.assertEqual(jobs.m3u_epg('OWNER',rev,1,cached_only=True,now=now)[0]['title'],'Programa real 1')
                self.assertEqual(calls.count(epg),1)
            finally: release.set();jobs.close()


    def test_xtream_optimized_m3u_retains_encrypted_original_guide_and_avoids_per_channel_http(self):
        import json
        from unittest.mock import patch
        from xtream_direct import source_from_m3u
        from catalog_store import m3u_epg_sources
        now=int(time.time());calls=[]
        original='https://provider.example/get.php?username=demo&password=private&type=m3u_plus'
        declared='https://epg.example/guide.xml'
        config=source_from_m3u(original)
        self.assertIn(declared,m3u_epg_sources(f'#EXTM3U xmltv-url="{declared}"',original))
        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            if url==original:yield io.BytesIO(f'#EXTM3U x-tvg-url="{declared}"\n'.encode())
            elif url==declared:yield io.BytesIO(guide(now,1))
            else:yield io.BytesIO(b'<tv></tv>')
        with TemporaryDirectory() as d:
            jobs=CatalogJobs(Path(d)/'catalog.db',opener=opener)
            try:
                with jobs.store.connect() as db:
                    db.execute('INSERT INTO direct_playlists VALUES (?,?,?)',
                        ('OWNER','rev',jobs.vault.seal(json.dumps(config),'direct:OWNER:rev')))
                    jobs._remember_direct_guide(db,'OWNER','rev',original)
                    row=db.execute('SELECT source FROM catalog_direct_epg').fetchone()
                    self.assertNotIn('private',str(row[0]))
                jobs.warm_playlist_guide('OWNER','rev')
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    with jobs._guide_warm_lock:running=bool(jobs._guide_warming)
                    if not running:break
                    time.sleep(.02)
                self.assertIn(declared,jobs._direct_guide_feeds('OWNER','rev',config))
                self.assertEqual(calls.count(original),1)
                self.assertEqual(calls.count(declared),1)
                # Simulate a converted catalogue from before the new metadata
                # table. Reconstruct only the already-authorized get.php header.
                with jobs.store.connect() as db:
                    db.execute('DELETE FROM catalog_direct_epg WHERE owner=?',('OWNER',))
                original=original+'&output=mpegts'
                self.assertIn(declared,jobs._warm_direct_sources('OWNER','rev',config,lambda:True))
                self.assertEqual(calls.count(original),1)
                item={'id':'1','name':'Canal 1','category_name':'TV','_provider_metadata':{'tvg_id':'ch1'}}
                with patch.object(jobs.direct,'resolve_item',return_value=item),patch.object(jobs.direct,'_cached') as api:
                    result=jobs.direct.epg('OWNER','rev',config,'1','1',now=now)
                    self.assertEqual(result[0]['title'],'Programa real 1')
                    api.assert_not_called()
            finally:jobs.close()

    def test_playlist_art_aliases_and_ram_backdrop_survive_without_private_disk_url(self):
        data=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes" cover-big="/art/poster.jpg?key=secret" tvg-backdrop="/art/hero.jpg?key=secret",Filme\nhttps://origin.example/movie/1.mp4\n'
        row=list(iter_m3u(io.BytesIO(data),source_url='https://origin.example/list.m3u',provider_metadata=True))[0]
        self.assertEqual(row[5],'https://origin.example/art/poster.jpg?key=secret')
        self.assertEqual(row[-1]['backdrop'],'https://origin.example/art/hero.jpg?key=secret')
        item={'kind':'movie','seq':1,'name':'Filme','backdrop':row[-1]['backdrop']}
        self.assertEqual(snapshot([item],'movie')[0]['_relay_backdrop'],item['backdrop'])
        self.assertNotIn('secret',str(snapshot([item],'movie',disk=True)))

    def test_home_warmup_prepares_all_top_ten_real_posters(self):
        from artwork_thumbs import ArtworkThumbs
        from PIL import Image
        calls=[]
        img=io.BytesIO();Image.new('RGB',(320,480),'navy').save(img,'PNG')
        cache=ArtworkThumbs(fetch=lambda u:(calls.append(u.geturl()) or (img.getvalue(),'image/png')))
        warm=HomeHeroWarmup()
        try:
            rows=[{'kind':'movie','seq':n,'name':f'Filme {n}','logo':f'https://art.example/posters/{n}.png'} for n in range(1,11)]
            scope=('device','owner','rev')
            warm.request_posters(cache,scope,'movie',rows,valid=lambda:True)
            deadline=time.monotonic()+5
            while len(calls)<10 and time.monotonic()<deadline:time.sleep(.02)
            warm.poster_workers.shutdown(wait=True)
            self.assertEqual(len(set(calls)),10)
            warm.request_posters(cache,scope,'movie',rows,valid=lambda:True)
            self.assertEqual(len(calls),10)
        finally:
            warm.poster_workers.shutdown(wait=True)
            warm.workers.shutdown(wait=True)


class OpeningIntegration(unittest.TestCase):
    import test_catalog_api as fixture
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_authorized_status_prepares_original_art_and_full_guide_before_live(self):
        from PIL import Image
        from unittest.mock import patch
        from artwork_thumbs import ArtworkThumbs
        from home_snapshot import HomeCache
        from home_curator import HomeHeroWarmup
        import server,home_curator
        now=int(time.time());url='https://provider.example/opening.m3u'
        epg='https://epg.example/opening.xml';poster='https://art.example/posters/real.png'
        raw=(f'#EXTM3U url-tvg="{epg}"\n'
             f'#EXTINF:-1 group-title="Filmes" tvg-logo="{poster}",Filme original\n'
             'https://provider.example/movie/1.mp4\n'
             '#EXTINF:-1 group-title="TV" tvg-id="ch1",Canal 1\n'
             'https://provider.example/live/1.ts\n').encode()
        guides=[];images=[];image=io.BytesIO();Image.new('RGB',(320,480),'navy').save(image,'PNG')
        @contextlib.contextmanager
        def opener(source):
            if source==epg:guides.append(source);yield io.BytesIO(guide(now,1))
            else:yield io.BytesIO(raw)
        jobs=server.CATALOG_V3;jobs.opener=opener
        status,device,_=self.post('/api/device/register',{})
        self.assertEqual(status,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(now+3600,device['code']))
        jobs.enqueue(device['code'],url);self.assertTrue(jobs.process_one())
        rev=jobs.store.summary(device['code'])['version']
        warm=HomeHeroWarmup();home=HomeCache()
        cache=ArtworkThumbs(fetch=lambda u:(images.append(u.geturl()) or (image.getvalue(),'image/png')))
        try:
            with patch.object(server,'HOME_CACHE',home),patch.object(home_curator,'HOME_HERO_WARMUP',warm),patch.object(server,'ARTWORK_THUMBS',cache):
                code,data,_=self.post('/api/device/status',{'token':device['token'],'home_warmup':True,'supports_v3':True,'supports_xtream':True})
                self.assertEqual(code,200);self.assertEqual(data['revision'],rev)
                deadline=time.monotonic()+4
                while time.monotonic()<deadline:
                    if poster in images and guides:break
                    time.sleep(.02)
                self.assertIn(poster,images)
                code,rows,_=self.post('/api/device/catalog/epg',{'token':device['token'],'version':rev,'seq':2,'cached_only':True})
                self.assertEqual(code,200)
                self.assertEqual(rows[0]['title'],'Programa real 1')
                self.assertEqual(guides,[epg])
        finally:
            home.workers.shutdown(wait=True);warm.poster_workers.shutdown(wait=True);warm.workers.shutdown(wait=True)

    def test_all_paged_movie_and_series_artwork_and_multiple_feeds(self):
        import http.client
        from unittest.mock import patch
        from PIL import Image
        from artwork_thumbs import ArtworkThumbs
        from home_snapshot import HomeCache
        import server,home_curator
        now=int(time.time());url='https://provider.example/full.m3u';feeds=[f'https://epg.example/feed{i}.xml' for i in range(1,4)]
        rows=[f'#EXTM3U x-tvg-url="{",".join(feeds)}"']
        expected={}
        for kind,group in [('movie','Filmes'),('series','Séries')]:
            for n in range(1,27):
                title=f'Fixture {kind} {n:02d}'+(' S01E01' if kind=='series' else '')
                poster=f'https://art.example/{kind}/{n}.png';expected[(kind,n)]=poster
                attrs=f'series-poster="{poster}"' if kind=='series' else f'tvg-logo="{poster}"'
                rows.extend([f'#EXTINF:-1 group-title="{group}" {attrs},{title}',f'https://provider.example/{kind}/{n}.mp4'])
        for n in range(1,4):
            rows.extend([f'#EXTINF:-1 tvg-id="ch{n}" group-title="TV",Canal {n}',f'https://provider.example/live/{n}.ts'])
        raw=('\n'.join(rows)+'\n').encode();guides=[];images=[];image=io.BytesIO();Image.new('RGB',(320,480),'navy').save(image,'PNG')
        @contextlib.contextmanager
        def opener(source):
            if source in feeds:guides.append(source);yield io.BytesIO(guide(now,feeds.index(source)+1))
            else:yield io.BytesIO(raw)
        jobs=server.CATALOG_V3;jobs.opener=opener
        st,device,_=self.post('/api/device/register',{});self.assertEqual(st,200)
        with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(now+3600,device['code']))
        jobs.enqueue(device['code'],url);self.assertTrue(jobs.process_one())
        rev=jobs.store.summary(device['code'])['version'];warm=HomeHeroWarmup();home=HomeCache()
        cache=ArtworkThumbs(fetch=lambda u:(images.append(u.geturl()) or (image.getvalue(),'image/png')))
        def get(path):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path);r=c.getresponse();return r.status,r.getheader('Content-Type'),r.read()
            finally:c.close()
        try:
            with patch.object(server,'HOME_CACHE',home),patch.object(home_curator,'HOME_HERO_WARMUP',warm),patch.object(server,'ARTWORK_THUMBS',cache):
                st, data,_=self.post('/api/device/status',{'token':device['token'],'home_warmup':True,'supports_v3':True,'supports_xtream':True})
                self.assertEqual((st,data['revision']),(200,rev))
                deadline=time.monotonic()+6
                while time.monotonic()<deadline:
                    if all(jobs.m3u_epg(device['code'],rev,52+n,cached_only=True,now=now) for n in range(1,4)):break
                    time.sleep(.025)
                for n in range(1,4):
                    st,items,_=self.post('/api/device/catalog/epg',{'token':device['token'],'version':rev,'seq':52+n,'cached_only':True})
                    self.assertEqual(st,200);self.assertEqual(items[0]['title'],f'Programa real {n}')
                self.assertEqual(sorted(guides),sorted(feeds))
                prior_ticket=None
                for kind in ('movie','series'):
                    after=0;seen=[]
                    while True:
                        st,body,_=self.post('/api/device/catalog/page',{'token':device['token'],'version':rev,'kind':kind,'limit':12,'after':after,'artwork_thumbs':True})
                        self.assertEqual(st,200,body)
                        for item in body['items']:
                            self.assertTrue(item.get('thumb'),item)
                            ticket=item['thumb'];st,mime,payload=get(ticket)
                            self.assertEqual((st,mime),(200,'image/jpeg'))
                            self.assertTrue(payload.startswith(b'\xff\xd8'))
                            seen.append(item['name']);prior_ticket=ticket
                        after=body.get('next')
                        if not after:break
                    self.assertEqual(len(set(seen)),26,(kind,seen))
                self.assertEqual(set(images),set(expected.values()))
                # Actual old artwork capability is invalid after a new catalogue.
                replacement=jobs.store.import_stream(device['code'],io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",New revision\nhttps://example.invalid/movie/new.mp4\n'))
                self.assertNotEqual(replacement['version'],rev);self.assertEqual(get(prior_ticket)[0],404)
                self.assertIn(self.post('/api/device/catalog/epg',{'token':device['token'],'version':rev,'seq':53,'cached_only':True})[0],(400,409))
        finally:
            home.workers.shutdown(wait=True);warm.poster_workers.shutdown(wait=True);warm.workers.shutdown(wait=True)

if __name__=='__main__':unittest.main()

