import io
import os
import tempfile
import time
import unittest
from catalog_store import CatalogStore, iter_m3u

class Synthetic:
    def __init__(self,n):self.n=n;self.index=-1;self.pending=None
    def readline(self,limit):
        if self.index==-1:self.index=0;return b'#EXTM3U\n'
        if self.pending is not None:
            b=self.pending;self.pending=None;return b
        if self.index>=self.n:return b''
        i=self.index;self.index+=1
        kind=('live','movie','series')[i%3]
        self.pending=f'https://example.invalid/{kind}/{i}.m3u8\n'.encode()
        return f'#EXTINF:-1 group-title="{kind}",Título {i:07d}\n'.encode()

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=CatalogStore(os.path.join(self.tmp.name,'test.sqlite3'))
    def tearDown(self):self.tmp.cleanup()
    def test_import_page_and_isolation(self):
        a=self.db.import_stream('a',Synthetic(121))
        p=self.db.page('a',limit=60)
        self.assertEqual(len(p['items']),60)
        q=self.db.page('a',after=p['next'],version=a['version'],limit=60)
        self.assertEqual(q['items'][0]['seq'],61)
        self.assertEqual(self.db.summary('a')['count'],121)
        self.assertFalse(self.db.page('b')['items'])
        self.assertIsNone(self.db.playback_url('b',a['version'],1))
        self.assertTrue(self.db.playback_url('a',a['version'],1).startswith('https://'))
        self.assertEqual(len(self.db.page('a',query='titulo 0000001')['items']),1)
    def test_failed_import_preserves_catalog(self):
        a=self.db.import_stream('a',Synthetic(4))
        with self.assertRaises(ValueError):self.db.import_stream('a',io.BytesIO(b'bad\n'))
        self.assertEqual(self.db.summary('a')['version'],a['version'])
    def test_cleanup_preserves_active_devices(self):
        old=self.db.import_stream('a',Synthetic(120))
        other=self.db.import_stream('b',Synthetic(40))
        new=self.db.import_stream('a',Synthetic(80))
        self.assertEqual(self.db.collect_inactive(),120)
        self.assertEqual(self.db.summary('a')['version'],new['version'])
        self.assertEqual(self.db.summary('b')['version'],other['version'])
        self.assertIsNone(self.db.playback_url('a',old['version'],1))
        self.assertIsNotNone(self.db.playback_url('a',new['version'],1))
        self.assertEqual(self.db.collect_inactive(),0)
    def test_cleanup_partial_failure(self):
        old=self.db.import_stream('a',Synthetic(3))
        class Broken(Synthetic):
            def readline(self,limit):
                if self.index>2500:raise ValueError('broken')
                return super().readline(limit)
        with self.assertRaises(ValueError):self.db.import_stream('a',Broken(3000))
        self.assertEqual(self.db.collect_inactive(),2000)
        self.assertEqual(self.db.summary('a')['version'],old['version'])
    def test_limit(self):
        with self.assertRaises(ValueError):list(iter_m3u(Synthetic(3),max_items=2))
    @unittest.skipUnless(os.getenv('WV_SCALE_TEST')=='1','opt-in scale benchmark')
    def test_million(self):
        n=1_100_000;t=time.monotonic()
        a=self.db.import_stream('a',Synthetic(n))
        self.assertEqual(a['count'],n)
        self.assertEqual(sum(g['count'] for g in self.db.summary('a')['groups']),n)
        p=self.db.page('a',after=n-60,limit=60,version=a['version'])
        self.assertEqual(len(p['items']),60)
        self.assertIsNone(p['next'])
        self.assertLess(os.path.getsize(self.db.path),300_000_000)
        print(f'Synthetic catalog: {n} entries; {time.monotonic()-t:.2f}s; DB bytes={os.path.getsize(self.db.path)}')
if __name__=='__main__':unittest.main()
