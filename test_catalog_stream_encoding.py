"""Streaming compression and truncation coverage without network dependencies."""
import gzip
import io
from pathlib import Path
import tempfile
import unittest
import zlib

from catalog_stream_encoding import CatalogEncodingReader


def raw_deflate(data):
    writer = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    return writer.compress(data)+writer.flush()


class TrackingBody(io.BytesIO):
    def __init__(self, payload, *, network_chunk=None):
        super().__init__(payload)
        self.sizes = []
        self.network_chunk = network_chunk

    def read(self, size=-1):
        if not 0 < size <= CatalogEncodingReader.CHUNK:
            raise AssertionError(f'unbounded HTTP read: {size}')
        self.sizes.append(size)
        return super().read(min(size, self.network_chunk or size))


class CatalogStreamEncodingTests(unittest.TestCase):
    def stream(self, payload, encoding, *, expected=None, byte_limit=2_000_000,
               line_limit=65_536, network_chunk=None, **kwargs):
        body = TrackingBody(payload, network_chunk=network_chunk)
        return CatalogEncodingReader(body, encoding, expected=expected,
                   max_bytes=byte_limit, max_line=line_limit, **kwargs)

    def test_identity_gzip_and_both_deflate_forms_have_correct_byte_counts(self):
        clear = ('#EXTM3U\r\n#EXTINF:-1 group-title="Ação",Filme\n'
                 'https://example.invalid/item.mp4\n').encode()*1_800+'última'.encode()
        for coding, data in [('identity', clear), ('gzip', gzip.compress(clear)),
                             ('deflate', zlib.compress(clear)), ('deflate', raw_deflate(clear))]:
            with self.subTest(coding=coding, compressed_size=len(data)):
                reader = self.stream(data, coding, expected=len(data), network_chunk=71)
                lines = []
                while True:
                    line = reader.readline(65537)
                    if not line:
                        break
                    lines.append(line)
                    self.assertLessEqual(reader.received, len(data))
                self.assertEqual(lines, clear.splitlines(keepends=True))
                self.assertEqual((reader.received, reader.expected, reader.decoded), (len(data), len(data), len(clear)))
                self.assertGreater(len(reader.stream.sizes), 1)

    def test_gzip_members_and_exact_limits_without_newline(self):
        a = b'a'*49_153
        b = b'b\n'
        joined = gzip.compress(a)+gzip.compress(b)
        for network in (1, 5, 2000):
            reader = self.stream(joined, 'gzip', expected=len(joined), byte_limit=len(a+b), network_chunk=network)
            self.assertEqual(reader.readline(70_000), a+b)
            self.assertEqual(reader.readline(70_000), b'')
            self.assertEqual((reader.received, reader.decoded), (len(joined),len(a+b)))

    def test_rejects_truncation_bad_checksum_trailing_data_and_encoded_length_mismatch(self):
        clear = b'#EXTM3U\nx\n'
        gzip_data = gzip.compress(clear)
        deflate = zlib.compress(clear)
        for coding, data, declared in (
            ('gzip', gzip_data[:-2], len(gzip_data)-2),
            ('gzip', gzip_data[:-2], len(gzip_data)),
            ('gzip', gzip_data, len(gzip_data)-2),
            ('gzip', gzip_data[:-6]+bytes([gzip_data[-6]^8])+gzip_data[-5:], len(gzip_data)),
            ('gzip', gzip_data+b'bad', len(gzip_data)+3),
            ('deflate', deflate[:-1], len(deflate)-1),
            ('deflate', deflate+b'x', len(deflate)+1),
            ('identity', clear, len(clear)+1),
        ):
            with self.subTest(coding=coding, declared=declared, actual=len(data)), self.assertRaises(ValueError):
                reader = self.stream(data, coding, expected=declared, network_chunk=3)
                while reader.readline(65537):
                    pass
        with self.assertRaisesRegex(ValueError, 'Codificação'):
            self.stream(b'x', 'gzip, br')

    def test_bomb_is_stopped_and_line_cap_keeps_catalog_parser_guard(self):
        payload = gzip.compress(b'x'*900_000)
        reader = self.stream(payload, 'gzip', expected=len(payload), byte_limit=32_768, line_limit=4000)
        self.assertEqual(len(reader.readline(999_999)), 4001)
        with self.assertRaisesRegex(ValueError, 'Limite'):
            while reader.readline(65537):
                pass
        self.assertLessEqual(reader.decoded, 32_769)
        self.assertLessEqual(len(reader._buffer), 20_384)
        with self.assertRaisesRegex(ValueError, 'Limite'):
            self.stream(payload, 'gzip', expected=len(payload), max_wire_bytes=10)

    def test_valid_lines_from_truncated_import_never_replace_active_catalog(self):
        from catalog_store import CatalogStore

        def playlist(name):
            return f'#EXTM3U\n#EXTINF:-1 group-title="Filmes",{name}\nhttps://example.invalid/movie/1.mp4\n'.encode()

        with tempfile.TemporaryDirectory() as folder:
            store = CatalogStore(Path(folder)/'catalog.db')
            active = store.import_stream('owner', io.BytesIO(playlist('Anterior')))
            source = gzip.compress(playlist('Nova'))[:-1]
            with self.assertRaisesRegex(ValueError, 'incompleto'):
                store.import_stream('owner', self.stream(source, 'gzip', expected=len(source), network_chunk=2))
            self.assertEqual(store.summary('owner')['version'], active['version'])
            self.assertEqual(store.page('owner')['items'][0]['name'], 'Anterior')

    def test_whole_import_deadline_is_checked_after_socket_read(self):
        moments = iter((0, 0, 0, 601))
        reader = self.stream(gzip.compress(b'#EXTM3U\n'), 'gzip', seconds=600, clock=lambda:next(moments))
        with self.assertRaisesRegex(ValueError, 'Tempo limite'):
            reader.readline(65537)


if __name__ == '__main__':
    unittest.main()
