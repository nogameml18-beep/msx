"""Provider-order categories for existing and newly imported catalogues."""
import io
import json
import sqlite3
import contextlib
import tempfile
import unittest
from pathlib import Path

from catalog_store import CatalogStore
from playlist_sync_http import describe_xtream_categories
from test_xtream_sync import Fixture
from xtream_sync import migrate_snapshot, lookup_snapshot, lookup_summary, save_snapshot


class CategoryOrderTests(unittest.TestCase):
    def test_m3u_source_order_without_reimport_or_group_scan(self):
        rows = []
        names = ['| Zulu', 'XXX Adultos', '20', '| Ação | 4K', '3', '| Zulu']
        for kind in ('movie', 'series', 'live'):
            for n, name in enumerate(names, 1):
                ext = 'ts' if kind == 'live' else 'mp4'
                title = f'{kind} {n}' + (' S01E01' if kind == 'series' else '')
                rows.extend((f'#EXTINF:-1 group-title="{name}",{title}',
                             f'https://example.invalid/{kind}/user/pass/{n}.{ext}'))
        content = ('#EXTM3U\n' + '\n'.join(rows) + '\n').encode()
        expected = ['| Zulu','20','| Ação | 4K','3','XXX Adultos']
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.db'
            store=CatalogStore(path)
            version=store.import_stream('tenant',io.BytesIO(content))['version']
            # Reopen the original schema, no reimport, no new order column.
            store=CatalogStore(path)
            summary=store.summary('tenant',parental_filter=True,category_keys=True)
            self.assertEqual(summary['version'],version)
            for kind in ('movie','series','live'):
                groups=[row for row in summary['groups'] if row['kind']==kind]
                self.assertEqual([row['category'] for row in groups],expected)
                self.assertEqual([row['count'] for row in groups],[2,1,1,1,1])
                self.assertTrue(groups[-1]['adult'])
                self.assertEqual(len({row['cat_key'] for row in groups}),5)
                if kind!='live':
                    browse=store.vod_browse('tenant',version,kind,parental_filter=True,category_keys=True)
                    self.assertEqual([row['id'] for row in browse['categories']],expected)
                    # Opaque category keys and counts still identify the real group.
                    entry=browse['categories'][2]
                    selected=store.vod_browse('tenant',version,kind,cat_key=entry['cat_key'],
                                             parental_filter=True,category_keys=True)
                    self.assertEqual(selected['total'],1)
                    self.assertEqual(selected['items'][0]['category'],entry['id'])
            with store.connect() as db:
                plan=db.execute("""EXPLAIN QUERY PLAN SELECT g.category FROM catalog_groups g
                    WHERE g.version=1 ORDER BY (SELECT i.seq FROM catalog_items i
                    WHERE i.version=g.version AND i.kind=g.kind AND i.category=g.category
                    ORDER BY i.seq LIMIT 1)""").fetchall()
                self.assertTrue(any('cat_group' in row[3] and 'SEARCH' in row[3] for row in plan),plan)

    def test_xtream_source_declarations_not_ids_or_item_order(self):
        f=Fixture()
        declared=[('91','| Zulu'),('700','XXX Adultos'),('20','| Ação | 4K'),('3','| Beta')]
        expected=['91','20','3','700']
        actions=[('live','get_live_categories','get_live_streams','stream_id'),
                 ('movie','get_vod_categories','get_vod_streams','stream_id'),
                 ('series','get_series_categories','get_series','series_id')]
        for _kind, cats, items, key in actions:
            f.answers[(cats,'')]=[dict(category_id=i,category_name=n,stream_count=1) for i,n in declared]
            f.answers[(items,'')]=[dict({key:str(offset+1)},category_id=i,name='Título '+i)
                                 for offset,(i,n) in enumerate(reversed(declared))]
        for kind,*_ in actions:
            self.assertEqual([r['id'] for r in f.adapter.categories('legacy','r',f.source,kind,parental_filter=True)],expected)
        prepared=f.run(prioritize_home=True)
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE direct_playlists(owner,revision,source)')
            migrate_snapshot(db)
            @contextlib.contextmanager
            def connect():
                with db:yield db
            save_snapshot(db,'tenant','r1',prepared)
            db.execute("INSERT INTO direct_playlists VALUES ('tenant','r1','protected')")
            db.commit()
            calls=list(f.calls)
            f.adapter.snapshot_lookup=lambda owner,rev,action,params:lookup_snapshot(connect,owner,rev,action,params)
            f.adapter.snapshot_summary=lambda owner,rev:lookup_summary(connect,owner,rev)
            for kind,*_ in actions:
                args=('tenant','r1',f.source,kind)
                cats=f.adapter.categories(*args,parental_filter=True)
                self.assertEqual([r['id'] for r in cats],expected)
                self.assertTrue(cats[-1]['adult'])
                described=describe_xtream_categories(cats,'tenant','r1',kind,lookup_summary(connect,'tenant','r1'))
                self.assertEqual([r['count'] for r in described],[1,1,1,1])
                if kind!='live':
                    self.assertEqual([r['id'] for r in f.adapter.vod_browse(*args,parental_filter=True)['categories']],expected)
            self.assertEqual(f.calls,calls)


if __name__=='__main__':unittest.main()
