import io
import tempfile
import unittest
from pathlib import Path

import catalog_store


class ProviderM3UMetadataTests(unittest.TestCase):
    def test_catalog_keeps_metadata_and_resolves_art_against_playlist(self):
        raw = b"""#EXTM3U
#EXTINF:-1 group-title='Films, Action' poster=' /art/a.webp?k=1,2&b=3 ' year=2021 plot='A, real synopsis' rating=7.4 duration=91 cast='One, Two' backdrop=back/a.jpg,Example (2020)
movie/example.mkv
#EXTINF:-1 group-title=Series tvg-logo=http://cdn.example:8080/p.png?token=foo=bar cover=https://cdn.example/a,Episode S01E02
https://origin.example:8080/series/1.mkv
"""
        with tempfile.TemporaryDirectory() as tmp:
            store = catalog_store.CatalogStore(Path(tmp) / 'catalog.db')
            first = store.import_stream('device', io.BytesIO(raw), source_url='https://origin.example:8080/lists/main.m3u?key=x')['version']
            movie, _ = store.movie_metadata('device', first, 1)
            info = movie['_provider_metadata']
            self.assertEqual(info['plot'], 'A, real synopsis')
            self.assertEqual(info['cast'], 'One, Two')
            self.assertEqual(info['rating'], '7.4')
            self.assertEqual(info['duration'], '91')
            self.assertEqual(info['year'], '2021')
            self.assertEqual(info['backdrop'], 'https://origin.example:8080/lists/back/a.jpg')
            self.assertEqual(movie['category'], 'Films, Action')
            self.assertEqual(movie['_relay_logo'], 'https://origin.example:8080/art/a.webp?k=1,2&b=3')
            self.assertEqual(store.playback_url('device', first, 1),
                             'https://origin.example:8080/lists/movie/example.mkv')
            self.assertNotIn('_relay_backdrop', store.page('device', version=first)['items'][0])
            for item in (store.page('device', version=first, include_relay_art=True)['items'][0],
                         store.vod_browse('device', first, 'movie', relay_art=True)['items'][0]):
                self.assertEqual(item['_relay_backdrop'], info['backdrop'])
                self.assertEqual(item['_relay_logo'], movie['_relay_logo'])
                self.assertNotIn('_art_metadata', item)
            page = store.page('device', version=first, kind='series')
            self.assertEqual(page['items'][0]['logo'], 'http://cdn.example:8080/p.png?token=foo=bar')
            second = store.import_stream('device', io.BytesIO(b'#EXTM3U\n#EXTINF:-1 cover=https://new.example/p.jpg,Example (2020)\nhttps://origin.example/movie/new.mkv\n'))['version']
            self.assertNotEqual(first, second)
            self.assertEqual(store.movie_metadata('device', first, 1), (None, []))
            replacement, _ = store.movie_metadata('device', second, 1)
            self.assertEqual(replacement['_provider_metadata'], {})
            self.assertEqual(replacement['_relay_logo'], 'https://new.example/p.jpg')

    def test_extinf_supports_aliases_and_cleans_invisible_edge_characters(self):
        name, group, art, tvg, fields = catalog_store.parse_extinf(
            "#EXTINF:-1 group-title='Film' stream_icon=//example.org:9090/a.jpg?x=1 "
            "tvg-id=abc genre='Drama' tvg-logo=javascript:alert(1),\ufeff Name \u200b",
            'http://source.example/list.m3u')
        self.assertEqual((name, group, art, tvg), ('Name', 'Film', 'http://example.org:9090/a.jpg?x=1', 'abc'))
        self.assertEqual(fields, {'genre': 'Drama'})
        self.assertEqual(catalog_store.parse_extinf('#EXTINF:4800,Film')[-1], {'duration_secs': '4800'})


if __name__ == '__main__':
    unittest.main()
