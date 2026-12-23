import io
import os
import tempfile
import unittest
from catalog_store import CatalogStore
from live_station_index import station_meta

class LiveStationIndexTests(unittest.TestCase):
    def test_all_and_category_pages_split_stations_not_quality_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CatalogStore(os.path.join(tmp,'catalog.sqlite'))
            lines=['#EXTM3U']
            entries=[('Premiere','Premiere %d %s'%(i,q)) for i in range(1,48) for q in ('HD1 *','HD2','FHD','SD')]
            entries.extend([('Abertos','RedeTV SD *'),('Abertos','RedeTV HD¹'),('Abertos','RedeTV HD2 *'),('Adultos','Canal restrito HD'),('Abertos','RedeTV RJ HD')])
            for i,(cat,name) in enumerate(entries):
                lines.extend(['#EXTINF:-1 group-title="%s",%s'%(cat,name),'https://example.invalid/live/%d.ts'%i])
            store.import_stream('owner',io.BytesIO(('\n'.join(lines)+'\n').encode()))
            rev=store.summary('owner')['version']
            first=store.live_station_page('owner',rev,category='Premiere')
            self.assertEqual((first['count'],first['source_count'],first['next']), (47,188,36))
            self.assertEqual(len(first['items']),144)
            second=store.live_station_page('owner',rev,category='Premiere',after=first['next'])
            self.assertEqual(len(second['items']),44)
            self.assertIsNone(second['next'])
            self.assertFalse({r['station_key'] for r in first['items']}&{r['station_key'] for r in second['items']})
            all_rows=store.live_station_page('owner',rev,parental_filter=True,after=36)
            self.assertEqual(all_rows['count'],49)
            self.assertEqual(all_rows['source_count'],192)
            self.assertFalse(any(r['adult'] for r in all_rows['items']))
            self.assertEqual(sum(r['station_key']=='REDETV' for r in all_rows['items']),3)

    def test_identity_technical_suffixes_not_regional_stations(self):
        self.assertEqual(station_meta('RedeTV SD *')[0],station_meta('RedeTV HD²')[0])
        self.assertNotEqual(station_meta('RedeTV RJ HD')[0],station_meta('RedeTV SP HD')[0])
        self.assertNotEqual(station_meta('Premiere 1 HD')[0],station_meta('Premiere 2 HD')[0])


    def test_direct_fallback_counts_distinct_stations_all_categories(self):
        from live_station_index import list_window
        names={'1':'Abertos','2':'Notícias','3':'Adultos','4':'Vazio'}
        rows=[{'stream_id':'1','category_id':'1','category_ids':['2'],'name':'RedeTV HD'},
              {'stream_id':'2','category_id':'1','category_ids':['2'],'name':'RedeTV FHD'},
              {'stream_id':'3','category_id':'2','name':'Canal Noticias HD'},
              {'stream_id':'4','category_id':'3','name':'Bloqueado HD'}]
        counts={}
        _,total,sources,_=list_window(rows,names,None,True,0,36,counts)
        self.assertEqual((total,sources),(2,3))
        self.assertEqual(counts,{'1':1,'2':2,'4':0})

    def test_xtream_published_snapshot_uses_same_station_paging_without_provider_calls(self):
        import contextlib
        import sqlite3
        from test_xtream_sync import Fixture
        from xtream_sync import lookup_live_station_window,migrate_snapshot,save_snapshot
        f=Fixture()
        f.answers[('get_live_streams','')][0]['name']='Canal HD1 *'
        f.answers[('get_live_streams','')][1]['name']='Canal HD²'
        staged=f.run()
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE direct_playlists(owner,revision,source)')
            migrate_snapshot(db)
            save_snapshot(db,'owner','r1',staged)
            db.execute("INSERT INTO direct_playlists VALUES ('owner','r1','protected')")
            db.commit()
            @contextlib.contextmanager
            def connect():
                with db:yield db
            calls=list(f.calls)
            f.adapter.snapshot_live_index=lambda owner,rev,category,offset,limit,parental:lookup_live_station_window(connect,owner,rev,category,offset,limit,parental)
            first=f.adapter.page('owner','r1',f.source,'live',None,limit=1,live_index=True)
            self.assertEqual((first['count'],first['source_count'],first['next']),(2,3,1))
            self.assertEqual({r['id'] for r in first['items']},{'1','2'})
            second=f.adapter.page('owner','r1',f.source,'live',None,offset=1,limit=1,live_index=True)
            self.assertEqual([r['id'] for r in second['items']],['3'])
            self.assertIsNone(second['next'])
            self.assertEqual(f.calls,calls)
