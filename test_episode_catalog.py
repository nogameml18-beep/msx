import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from catalog_store import CatalogStore
from xtream_direct import XtreamDirect


class EpisodeCatalogTests(unittest.TestCase):
    def test_m3u_membership_deduplicates_cross_category_variants_not_sequels(self):
        rows = [
            ('Origem', '1 Contra Todos - S01E01 - A Justiça é Cega [4K]', '1.mkv', ''),
            ('Outra', '1 Contra Todos - S01E01 - A Justiça é Cega [FHD]', '2.mp4', ''),
            ('Outra', '1 Contra Todos - S01E01 - A Justiça é Cega [FHD]', '2.mp4', ''),
            ('Outra', '1 Contra Todos - S01E02 - E02 · A Lei Vem do Rei', '3.mp4', ''),
            ('Origem', '1 Contra Todos - S02E01', '4.mp4', ''),
            ('Origem', '2 Contra Todos - S01E01 - Outra série', '5.mp4', ''),
            ('XXX', '1 Contra Todos - S01E03 - Protegido', '6.mp4', ''),
            ('Origem', '1 Contra Todos - Especial de Natal', '7.mp4',
             'series-title="1 Contra Todos" season-number="0" episode-number="9" episode-title="Especial de Natal"'),
        ]
        text = '#EXTM3U\n' + ''.join(
            f'#EXTINF:-1 group-title="{group}" {fields},{name}\nhttps://example.invalid/series/{url}\n'
            for group, name, url, fields in rows
        )
        with tempfile.TemporaryDirectory() as folder:
            store = CatalogStore(Path(folder) / 'catalog.db')
            revision = store.import_stream('device', io.BytesIO(text.encode()))['version']
            result = store.series_episodes('device', revision, 1)
            self.assertEqual([(r['season'], r['episode'], r['seq'], r['name']) for r in result],
                [('0', '9', 8, 'Especial de Natal'), ('1', '1', 2, 'A Justiça é Cega'),
                 ('1', '2', 4, 'A Lei Vem do Rei'), ('2', '1', 5, '1 Contra Todos - S02E01')])
            self.assertNotIn('url', result[0])
            self.assertTrue(store.playback_item('device', revision, 1)['url'].endswith('1.mkv'))
            self.assertIsNone(store.series_episodes('other', revision, 1))
            self.assertIsNone(store.series_episodes('device', revision, 7))
            with store.connect() as db:
                plan=db.execute('''EXPLAIN QUERY PLAN
                    SELECT seq FROM catalog_provider_metadata
                    WHERE version=1 AND json_valid(info)
                      AND json_extract(info,'$.series_key') IS NOT NULL
                      AND json_extract(info,'$.series_key')='1 contra todos' ''').fetchall()
                self.assertTrue(any('cat_episode_series' in row['detail'] for row in plan),list(map(tuple,plan)))
                # Existing revisions without indexed episode keys still
                # restore the same entries; imports need not be repeated.
                db.execute("UPDATE catalog_provider_metadata SET info=json_remove(info,'$.series_key')")
            self.assertEqual(store.series_episodes('device',revision,1),result)

    def test_xtream_uses_one_principal_and_keeps_signed_playback_for_saved_variant(self):
        @contextlib.contextmanager
        def opener(_url):
            data = {'info': {'name': '1 Contra Todos'}, 'episodes': {
                '01': [
                    {'id': '10', 'episode_num': '01', 'title': '1 Contra Todos - S01E01 - Piloto [4K]', 'container_extension': 'mkv'},
                    {'id': '11', 'episode_num': 1, 'title': '1 Contra Todos - S01E01 - Piloto [FHD]'},
                    {'id': '12', 'episode_num': 1028, 'title': '1 Contra Todos - S01E1028'},
                    {'id': '13', 'title': 'Extra A'},
                    {'id': '14', 'title': 'Extra B'},
                ],
                '1': [{'id': '11', 'episode_num': 1, 'title': '1 Contra Todos - S01E01 - Piloto [FHD]'}],
                '2': [{'id': '20', 'episode_num': 1, 'title': 'Outro piloto'}],
            }}
            yield io.BytesIO(json.dumps(data).encode())
        direct = XtreamDirect(opener)
        source = {'base': 'https://example.invalid', 'auth': {'username': 'alice', 'password': 'example'}, 'output': 'ts'}
        series = direct._token('device', 'current', 'series', '5', 'mp4')
        rows = direct.episodes('device', 'current', source, series)
        self.assertEqual([(r['season'], r['episode'], r['id'], r['name']) for r in rows],
            [('1', '1', '11', 'Piloto'), ('1', '1028', '12', '1 Contra Todos - S01E1028'),
             ('1', '', '13', 'Extra A'), ('1', '', '14', 'Extra B'), ('2', '1', '20', 'Outro piloto')])
        selected = direct.episodes('device', 'current', source, series, episode_id='10')
        self.assertEqual([r['id'] for r in selected], ['10'])
        self.assertTrue(direct.playback('device', 'current', source, selected[0]['token']).endswith('/10.mkv'))
        self.assertEqual(direct.episodes('device', 'current', source, series, episode_id='999'), [])

    def test_long_coordinate_bounds_and_distinct_title(self):
        from movie_details import episode_metadata
        for code,season,num in [('S01E1027',1,1027),('T21 E1002',21,1002),
                                ('21x1001',21,1001),('S00E999999',0,999999),
                                ('Temporada 2 Episódio 12345',2,12345)]:
            self.assertEqual(episode_metadata('One Piece '+code)[:3],('One Piece',season,num))
        self.assertIsNone(episode_metadata('One Piece S01E1234567')[2])
        self.assertIsNone(episode_metadata('One Piece S01E1001A')[2])
        self.assertIsNone(episode_metadata('One Piece',{'episode_number':'1234567'})[2])

    def test_episode_original_arts_are_retained_only_for_authorized_grant_path(self):
        original='http://covers.example.org:8080/episode.webp?signature=private'
        source=('#EXTM3U\n#EXTINF:-1 group-title="Series" tvg-logo="'+original+'",Show - S01E01 - Piloto\n'
                'https://example.invalid/series/1.mp4\n')
        with tempfile.TemporaryDirectory() as folder:
            store=CatalogStore(Path(folder)/'epg.db')
            rev=store.import_stream('device',io.BytesIO(source.encode()))['version']
            self.assertNotIn(original,str(store.series_episodes('device',rev,1)))
            item=store.series_episodes('device',rev,1,relay_art=True)[0]
            self.assertEqual(item['_relay_logo'],original)
        @contextlib.contextmanager
        def opener(_url):
            yield io.BytesIO(json.dumps({'info':{'name':'Show'},'episodes':{'1':[
                {'id':'2','title':'Show - S01E01 - Piloto','episode_num':1,'info':{'movie_image':original}}
            ]}}).encode())
        direct=XtreamDirect(opener)
        provider={'base':'https://example.invalid','auth':{'username':'u','password':'p'},'output':'ts'}
        token=direct._token('device','current','series','1','mp4')
        self.assertNotIn(original,str(direct.episodes('device','current',provider,token)))
        self.assertEqual(direct.episodes('device','current',provider,token,relay_art=True)[0]['_relay_logo'],original)
