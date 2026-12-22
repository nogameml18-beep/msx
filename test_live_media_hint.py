"""Safe format hints reduce player startup without revealing playlist URLs."""
import io
import tempfile
import unittest
from pathlib import Path
from catalog_store import CatalogStore
import test_xtream_direct


class LiveMediaHintTests(unittest.TestCase):
    def test_m3u_hint_is_enum_only(self):
        with tempfile.TemporaryDirectory() as folder:
            store=CatalogStore(str(Path(folder)/'cat.db'))
            store.import_stream('a',io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="Live",One\nhttps://origin.example/live/secret/1.ts?fake=.m3u8\n#EXTINF:-1 group-title="Live",Two\nhttps://origin.example/live/secret/2.m3u8\n#EXTINF:-1 group-title="Live",Three\nhttps://origin.example/live/secret/3\n'))
            rows=store.page('a',kind='live')['items']
            self.assertEqual([row.get('media_format','') for row in rows],['ts','m3u8',''])
            self.assertNotIn('secret',str(rows))
    def test_xtream_hint_matches_authorized_default_format(self):
        fixture=test_xtream_direct.DirectTests()
        fixture.setUp()
        for output in ('ts','m3u8'):
            source=dict(fixture.a,output=output)
            row=fixture.direct.page('a','v1',source,'live','1',limit=1)['items'][0]
            self.assertEqual(row.get('media_format'),output)
            resolved=fixture.direct.resolve_item('a','v1',source,'live','1',row['id'])
            self.assertEqual(resolved.get('media_format'),output)
            self.assertNotIn('secret',str(row))

if __name__=='__main__': unittest.main()
