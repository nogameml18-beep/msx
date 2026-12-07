import io
import os
import tempfile
import time
import unittest
from catalog_store import CatalogStore, iter_m3u, BATCH, CatalogIntegrityError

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
    def test_connection_closed_if_initialization_fails(self):
        from unittest.mock import MagicMock,patch
        import sqlite3
        db=MagicMock()
        for failing in ('create_function','execute'):
            db.reset_mock()
            db.create_function.side_effect=None;db.execute.side_effect=None
            getattr(db,failing).side_effect=sqlite3.OperationalError('synthetic initialization failure')
            with patch('catalog_store.sqlite3.connect',return_value=db):
                with self.assertRaises(sqlite3.OperationalError):
                    with self.db.connect():
                        self.fail('connection must not be yielded')
            db.close.assert_called_once_with()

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
    def test_keyword_search(self):
        self.db.import_stream('a',io.BytesIO('#EXTM3U\n#EXTINF:-1 group-title="Ação e aventura",O Herói\nhttps://example.invalid/movie/1.mp4\n'.encode()))
        for q in ('heroi acao','aventura','ROI','ção herói'):
            self.assertEqual(len(self.db.page('a',query=q)['items']),1,q)
        self.assertEqual(self.db.page('a',query='heroi romance')['items'],[])
        self.assertEqual(self.db.page('b',query='heroi')['items'],[])
    def test_search_category_normalization_bounded_per_connection(self):
        from unittest.mock import patch
        from catalog_store import normalize
        self.db.import_stream('a',Synthetic(900))
        # A missing search term forces a scan across all rows. Only the
        # three distinct short categories should need normalization.
        with patch('catalog_store.normalize',wraps=normalize) as spy:
            self.assertEqual(self.db.page('a',query='zzzz')['items'],[])
            self.assertEqual(spy.call_count,4)
            self.assertEqual(self.db.page('a',query='zzzz')['items'],[])
            self.assertEqual(spy.call_count,8)
        # Ensure large categories bypass the cache without changing results.
        category='Ação '+('x'*300)
        raw=('#EXTM3U\n#EXTINF:-1 group-title="'+category+'",Primeiro\nhttps://example.invalid/movie/1.mp4\n#EXTINF:-1 group-title="'+category+'",Segundo\nhttps://example.invalid/movie/2.mp4\n').encode()
        self.db.import_stream('b',io.BytesIO(raw))
        self.assertEqual([i['name'] for i in self.db.page('b',query='acao')['items']],['Primeiro','Segundo'])
        self.assertEqual(self.db.page('a',query='acao')['items'],[])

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
                if self.index>BATCH+500:raise ValueError('broken')
                return super().readline(limit)
        with self.assertRaises(ValueError):self.db.import_stream('a',Broken(BATCH+1000))
        self.assertEqual(self.db.collect_inactive(),BATCH)
        self.assertEqual(self.db.summary('a')['version'],old['version'])
    def test_shared_metadata_private_permissions(self):
        def stream(rows,client):
            lines=['#EXTM3U']
            for n,logo in rows:
                lines.extend([f'#EXTINF:-1 group-title="Filmes" tvg-logo="{logo}",Filme {n}',f'https://origin.example/movie/{client}/secret/{n}.mp4'])
            return io.BytesIO(('\n'.join(lines)+'\n').encode())
        scope='https://origin.example:443'
        public='https://covers.example/poster.jpg'
        a=self.db.import_stream('a',stream([(1,public),(2,'https://origin.example/logo?token=a')],'alice'),scope=scope)
        b=self.db.import_stream('b',stream([(2,'https://origin.example/logo?token=b'),(3,public)],'bob'),scope=scope)
        self.assertEqual([i['name'] for i in self.db.page('a')['items']],['Filme 1','Filme 2'])
        self.assertEqual([i['name'] for i in self.db.page('b')['items']],['Filme 2','Filme 3'])
        self.assertEqual(self.db.page('a',query='filme 3')['items'],[])
        self.assertEqual(self.db.page('b')['items'][0]['logo'],'https://origin.example/logo?token=b')
        self.assertEqual(self.db.page('a')['items'][1]['logo'],'https://origin.example/logo?token=a')
        self.assertIn('/alice/',self.db.playback_url('a',a['version'],2))
        self.assertIn('/bob/',self.db.playback_url('b',b['version'],1))
        self.assertIsNone(self.db.playback_url('b',a['version'],1))
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],3)
            self.assertEqual(db.execute('SELECT count(*) FROM catalog_items').fetchone()[0],4)
            self.assertEqual(db.execute("SELECT count(*) FROM shared_metadata WHERE logo LIKE '%token=%'").fetchone()[0],0)
        self.db.import_stream('c',stream([(1,public)],'charlie'),scope='https://other.example:443')
        with self.db.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],4)
        self.db.import_stream('a',stream([(3,public)],'alice2'),scope=scope)
        self.db.collect_inactive()
        self.assertEqual([i['name'] for i in self.db.page('b')['items']],['Filme 2','Filme 3'])
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],3)
    def test_shared_repeated_catalog_storage(self):
        n=5000
        a=self.db.import_stream('a',Synthetic(n),scope='https://example.invalid:443')
        b=self.db.import_stream('b',Synthetic(n),scope='https://example.invalid:443')
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],n)
            self.assertEqual(db.execute('SELECT count(*) FROM catalog_items').fetchone()[0],2*n)
        self.assertEqual(self.db.summary('a')['count'],n)
        self.assertEqual(self.db.summary('b')['count'],n)
        self.assertIsNone(self.db.playback_url('b',a['version'],1))
    def test_private_url_prefixes(self):
        def stream(user):
            lines=['#EXTM3U']
            for i in range(4):
                lines.extend([f'#EXTINF:-1 group-title="Filmes",Filme {i}',f'https://origin.example/movie/{user}/password/{i}.mp4?token=abc%2Fdef'])
            lines.extend(['#EXTINF:-1,Especial','https://origin.example/single?x=one'])
            return io.BytesIO(('\n'.join(lines)+'\n').encode())
        scope='https://origin.example:443'
        a=self.db.import_stream('a',stream('alice'),scope=scope)
        b=self.db.import_stream('b',stream('bob'),scope=scope)
        for owner,ver,user in [('a',a,'alice'),('b',b,'bob')]:
            for i in range(4):
                self.assertEqual(self.db.playback_url(owner,ver['version'],i+1),f'https://origin.example/movie/{user}/password/{i}.mp4?token=abc%2Fdef')
            self.assertEqual(self.db.playback_url(owner,ver['version'],5),'https://origin.example/single?x=one')
        self.assertIsNone(self.db.playback_url('b',a['version'],1))
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM private_url_prefixes').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM catalog_items WHERE url_prefix_id IS NOT NULL').fetchone()[0],8)
            self.assertEqual(db.execute("SELECT count(*) FROM shared_metadata WHERE name LIKE '%password%'").fetchone()[0],0)
        self.db.import_stream('a',Synthetic(2),scope=scope)
        self.db.collect_inactive()
        self.assertIn('/bob/',self.db.playback_url('b',b['version'],1))
        with self.db.connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM private_url_prefixes WHERE prefix LIKE '%alice%'").fetchone()[0],0)
    @unittest.skipUnless(os.getenv('WV_SCALE_TEST')=='1','opt-in scale benchmark')
    def test_two_million_catalogs(self):
        class AccountSynthetic(Synthetic):
            def __init__(self,n,account):super().__init__(n);self.account=account
            def readline(self,limit):
                result=super().readline(limit)
                if result.startswith(b'https://example.invalid/'):
                    return result.replace(b'https://example.invalid/',b'https://example.invalid/'+self.account+b'/unique-password/',1)
                return result
        n=1_100_000;scope='https://example.invalid:443'
        def disk():
            return sum(os.path.getsize(self.db.path+x) for x in ('','-wal','-shm') if os.path.exists(self.db.path+x))
        peak=[0]
        def progress(_):peak[0]=max(peak[0],disk())
        t=time.monotonic()
        a=self.db.import_stream('a',AccountSynthetic(n,b'alice'),progress,scope=scope)
        first=disk()
        b=self.db.import_stream('b',AccountSynthetic(n,b'bob'),progress,scope=scope)
        total=disk()
        with self.db.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],n)
            self.assertEqual(db.execute('SELECT count(*) FROM catalog_items').fetchone()[0],2*n)
        self.assertIn('/alice/',self.db.playback_url('a',a['version'],1))
        self.assertIn('/bob/',self.db.playback_url('b',b['version'],1))
        self.assertIsNone(self.db.playback_url('b',a['version'],1))
        print(f'Shared benchmark: {2*n} memberships; {n} metadata; first bytes={first}; total bytes={total}; sampled peak bytes={peak[0]}; {time.monotonic()-t:.2f}s')
    def test_integral_import_duplicates_and_long_titles(self):
        name='Título '+('a'*250)
        raw=('#EXTM3U\n#EXTINF:-1 group-title="Filmes",'+name+'\nhttps://origin.example/movie/u/p/1.mp4\n#EXTINF:-1 group-title="Filmes",'+name+'\nhttps://origin.example/movie/u/p/2.mp4\n').encode()
        ver=self.db.import_stream('a',io.BytesIO(raw))
        rows=self.db.page('a')['items']
        self.assertEqual(ver['count'],2)
        self.assertEqual([x['name'] for x in rows],[name,name])
        self.assertNotEqual(self.db.playback_url('a',ver['version'],1),self.db.playback_url('a',ver['version'],2))
    def test_invalid_entries_reject_whole_update(self):
        old=self.db.import_stream('a',Synthetic(2))
        raw=b'#EXTM3U\n#EXTINF:-1,Valid\nhttps://origin.example/1\n#EXTINF:-1,Missing URL\n#EXTINF:-1,Invalid URL\nfile:///tmp/one\n#EXTINF:-1,Missing final URL\n'
        with self.assertRaises(CatalogIntegrityError) as ctx:
            self.db.import_stream('a',io.BytesIO(raw))
        self.assertEqual((ctx.exception.received,ctx.exception.accepted,ctx.exception.rejected),(4,1,3))
        self.assertEqual(self.db.summary('a')['version'],old['version'])
        self.assertEqual(self.db.summary('a')['count'],2)
    def test_truncated_http_transfer(self):
        from catalog_jobs import TimedReader
        class Response(io.BytesIO):
            length=100
        reader=TimedReader(Response(b'#EXTM3U\n'))
        self.assertEqual(reader.readline(100),b'#EXTM3U\n')
        with self.assertRaisesRegex(ValueError,'Transferência HTTP incompleta'):reader.readline(100)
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
