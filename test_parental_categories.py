"""Neutral fixtures prove metadata-based exclusion, not title filtering."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from urllib.parse import parse_qs,urlsplit

from catalog_store import CatalogStore
from home_snapshot import HomeCache
from parental_categories import adult_category
from server import home_candidates
from types import SimpleNamespace
from xtream_direct import XtreamDirect,source_from_m3u


class ParentalCategoryTests(unittest.TestCase):
    def test_explicit_markers_and_title_lookalikes(self):
        for label in ('Filmes • Adultos','XXX','XXXX HD','Cinema [18+]','Listas +18','OnlyFans','Only Fans','Brasileirinhas','Erótico','Pornô','SEX'):
            with self.subTest(label=label):self.assertTrue(adult_category(label))
        for label in ('Oeste 2018','Adultério e drama','Sessão adulta de teatro'.replace('adulta','alterna'),'Os Incríveis','Sexofo­nia','X-Men'):
            with self.subTest(label=label):self.assertFalse(adult_category(label))

    def test_xtream_aggregate_cursors_and_explicit_category(self):
        labels={'1':'Adultos','2':'Filmes'}
        entries=[
            {'stream_id':1,'category_id':'1','name':'A ponte','stream_icon':'https://art.example.org/images/1.jpg'},
            {'stream_id':2,'category_id':'2','name':'O mapa','stream_icon':'https://art.example.org/images/2.jpg'},
            {'stream_id':3,'category_id':'2','name':'Zoologia','stream_icon':'https://art.example.org/images/3.jpg'},
        ]
        for row in entries:row['added']=str(int(time.time()))
        @contextlib.contextmanager
        def opener(url):
            query=parse_qs(urlsplit(url).query); action=query.get('action',[''])[0]
            if action=='get_vod_categories':data=[{'category_id':k,'category_name':v} for k,v in labels.items()]
            elif action=='get_vod_streams':data=[row for row in entries if row['category_id'] in query.get('category_id',labels)]
            else:data=[]
            yield io.BytesIO(json.dumps(data).encode())
        direct=XtreamDirect(opener)
        source=source_from_m3u('https://example.invalid/get.php?username=fixture&password=not-secret&type=m3u_plus')
        args=('device','r1',source,'movie')
        restricted=direct.vod_browse(*args,parental_filter=True,limit=1)
        self.assertEqual((restricted['total'],restricted['catalog_total'],restricted['recent_total'],restricted['next']),(2,2,2,1))
        self.assertEqual([r['name'] for r in restricted['items']],['O mapa'])
        self.assertEqual({c['id']:c.get('adult') for c in restricted['categories']},{'1':True,'2':False})
        recent=direct.vod_browse(*args,parental_filter=True,recent_only=True,offset=1,limit=1)
        self.assertEqual([r['name'] for r in recent['items']],['Zoologia'])
        explicit=direct.vod_browse(*args,'1',parental_filter=True,adult_category_open=True)
        self.assertEqual((explicit['total'],explicit['catalog_total'],explicit['items'][0]['adult']),(1,2,True))
        self.assertEqual(direct.vod_browse(*args)['catalog_total'],3)
        found=direct.search(*args[:3],'ponte',parental_filter=True)
        self.assertFalse(found['items'])
        self.assertEqual(found['scanned'],'Filmes')
        chosen=direct.home_candidates(*args,parental_filter=True)
        self.assertEqual({r['name'] for r in chosen},{'O mapa','Zoologia'})

    def test_m3u_filters_before_cursor_recent_and_home_ranking(self):
        fixture=[('Adultos','A ponte'),('Drama','O mapa'),('Adultos','Bússola'),('Drama','Zoologia')]
        with tempfile.TemporaryDirectory() as tmp:
            store=CatalogStore(Path(tmp)/'catalog.db')
            text=['#EXTM3U']
            for seq,(category,title) in enumerate(fixture,1):
                text.extend([f'#EXTINF:-1 group-title="{category}" tvg-logo="https://art.example.org/images/{seq}.jpg",{title}',f'https://fixture.invalid/movie/{seq}.mp4'])
            version=store.import_stream('device',io.BytesIO(('\n'.join(text)+'\n').encode()))['version']
            args=('device',version,'movie')
            safe=store.vod_browse(*args,parental_filter=True,limit=1)
            self.assertEqual((safe['total'],safe['catalog_total'],safe['next']),(2,2,1))
            self.assertEqual(safe['items'][0]['name'],'O mapa')
            self.assertEqual(store.vod_browse(*args,parental_filter=True,recent_only=True,order='recent')['items'][0]['name'],'Zoologia')
            self.assertEqual(store.vod_browse(*args,'Adultos',parental_filter=True,adult_category_open=True)['total'],2)
            self.assertEqual(store.vod_browse(*args,'Adultos',parental_filter=True)['total'],0)
            self.assertEqual(store.vod_browse(*args)['catalog_total'],4)
            self.assertEqual(store.summary('device',parental_filter=True)['count'],2)
            self.assertFalse(store.page('device',query='ponte',parental_filter=True)['items'])
            cursor=store.page('device',limit=1,parental_filter=True)
            self.assertEqual(cursor['next'],2)
            self.assertEqual(store.page('device',after=2,parental_filter=True)['items'][0]['seq'],4)
            home=home_candidates(SimpleNamespace(store=store),'device',version,'m3u','movie',parental_filter=True)
            self.assertEqual({r['name'] for r in home},{'O mapa','Zoologia'})

    def test_filtered_home_partition_and_invalidation(self):
        cache=HomeCache()
        self.addCleanup(cache.workers.shutdown)
        unlocked=('device','revision','xtream','movie')
        family=('device','revision','xtream:family','movie')
        def row(title):return [{'kind':'movie','id':'1','name':title}],None
        for key,title in ((unlocked,'Geral'),(family,'Filtrado')):
            cache.request(key,lambda t=title:row(t),wait=1)
        self.assertEqual(cache.request(family,lambda:row('Sem uso'))[0][0]['name'],'Filtrado')
        self.assertEqual(cache.request(unlocked,lambda:row('Sem uso'))[0][0]['name'],'Geral')
        cache.invalidate('device','revision','xtream')
        with cache.lock:self.assertEqual((cache.rows[family][2],cache.rows[unlocked][2]),(0,0))
