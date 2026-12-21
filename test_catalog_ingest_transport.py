"""Provider-neutral compressed catalogue fixture and exact publication tests."""
import gzip
import json
from contextlib import contextmanager
import io
import tempfile
import unittest
import zlib

from catalog_store import BATCH, MAX_LINE, CatalogStore
from catalog_stream_encoding import CatalogEncodingReader


def catalogue(rounds):
    yield b'\xef\xbb\xbf#EXTM3U\r\n'
    for i in range(rounds):
        yield ('#EXTINF:-1 tvg-logo="/logos/live.png" tvg-name="Ao Vivo" tvg-id="news" ,Canal Real\r\n'
               '#EXTVLCOPT:http-user-agent=X\n#EXTGRP:| Notícias\r\n'
               f'https://origin.invalid/live/id/pass/{i}.ts\n'
               '#EXTINF:-1 group-title="Cinema | Dublados" tvg-id="film" tvg-name="Aventura",\r\n'
               '#KODIPROP:inputstream=inputstream.adaptive\r\n#EXTGRP:Ignorar preferência\n'
               f'../movie/id/pass/{i}.mp4\n'
               '#EXTINF:-1 tvg-name="Série Original",Série Original 1x02 - Episódio\r\n'
               '#EXTGRP:Séries | Drama\n'
               f'https://origin.invalid/playback/{i}.ts?auth=opaque\r\n'
               '#EXTINF:-1,=== SEPARADOR ===\n#EXTGRP:Não publicar\n'
               '#EXTINF:-1 group-title="Adultos",Canal real permitido\r\n'
               f'https://origin.invalid/live/adult/{i}.m3u8\r\n'
               '#EXTINF:-1,Aviso\r\nnot-a-valid-uri with spaces\n').encode()


class CatalogIngestTransportTests(unittest.TestCase):
    def test_compressed_records_keep_every_stream_and_publish_once(self):
        rounds = 6000
        for encoding in ('gzip', 'deflate'):
            with self.subTest(encoding=encoding), tempfile.TemporaryDirectory() as directory:
                compressor = (gzip.compress if encoding == 'gzip' else zlib.compress)
                fixture = compressor(b''.join(catalogue(rounds)))
                read_sizes = []

                class Source(io.BytesIO):
                    def read(self, size):
                        read_sizes.append(size)
                        return super().read(min(size, 1013))

                store = CatalogStore(f'{directory}/catalog.db')
                batches = []
                with store.connect() as db:
                    self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
                reader = CatalogEncodingReader(Source(fixture), encoding, expected=len(fixture),
                                               max_bytes=20_000_000, max_line=MAX_LINE)
                result = store.import_stream('subscriber', reader, source_url='https://origin.invalid/lists/v1/from.m3u',
                                             progress=batches.append)
                version = result['version']
                self.assertEqual(result['count'], rounds * 4)
                self.assertGreaterEqual(BATCH, 5000)
                self.assertLessEqual(BATCH, 10000)
                self.assertEqual(batches, list(range(BATCH, rounds * 4, BATCH)) + [rounds * 4])
                self.assertLessEqual(max(read_sizes), CatalogEncodingReader.CHUNK)
                self.assertEqual(reader.received, len(fixture))
                groups = {(g['kind'], g['category']): g['count'] for g in store.summary('subscriber')['groups']}
                self.assertEqual(groups, {('live', '| Notícias'): rounds, ('movie', 'Cinema | Dublados'): rounds,
                                          ('series', 'Séries | Drama'): rounds, ('live', 'Adultos'): rounds})
                series = store.page('subscriber', kind='series', limit=2)['items']
                self.assertEqual([(p['name'], p['seq']) for p in series],
                                 [('Série Original 1x02 - Episódio', 3), ('Série Original 1x02 - Episódio', 7)])
                with store.connect() as db:
                    rows = db.execute('SELECT info FROM catalog_provider_metadata WHERE seq=3').fetchall()
                    self.assertEqual(len(rows), 1)
                    meta = json.loads(rows[0][0])
                    self.assertEqual((meta['series_title'], meta['season_number'], meta['episode_number']),
                                     ('Série Original', 1, 2))
                self.assertEqual(store.playback_url('subscriber', version, 2), 'https://origin.invalid/lists/movie/id/pass/0.mp4')
                self.assertEqual(store.playback_url('subscriber', version, 3), 'https://origin.invalid/playback/0.ts?auth=opaque')

    def test_xtream_validation_does_not_retain_duplicate_wire_copy(self):
        from xtream_direct import XtreamDirect
        raw = b'[{"stream_id":1}]'

        @contextmanager
        def opener(url):
            self.assertNotIn('retain_raw', url)
            yield io.BytesIO(raw)

        direct = XtreamDirect(opener)
        source = {'base': 'https://origin.invalid', 'auth': {'username':'local', 'password':'fixture'}}
        self.assertEqual(direct._request(source, 'get_live_streams'), (raw, [{'stream_id':1}]))
        self.assertEqual(direct._request(source, 'get_live_streams', retain_raw=False),
                         (None, [{'stream_id':1}]))

    def test_separator_name_does_not_remove_a_real_channel(self):
        from catalog_store import iter_m3u
        data = b'#EXTM3U\n#EXTINF:-1,Aviso\nhttps://origin.invalid/live/1.ts\n'
        self.assertEqual(list(iter_m3u(io.BytesIO(data)))[0][3], 'Aviso')


if __name__ == '__main__':
    unittest.main()
