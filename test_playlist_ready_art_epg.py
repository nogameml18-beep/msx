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

if __name__=='__main__':unittest.main()
