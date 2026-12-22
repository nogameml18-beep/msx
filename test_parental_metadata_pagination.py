import io,tempfile,unittest
from pathlib import Path
from catalog_store import CatalogStore

class ParentalPaginationTests(unittest.TestCase):
    def test_mixed_category_family_count_and_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CatalogStore(Path(tmp)/'cat.db')
            data=b"""#EXTM3U
#EXTINF:-1 group-title="Drama" tvg-rating="18+",A restrito
https://media.example.com/movie/a.mp4
#EXTINF:-1 group-title="Drama" rating="8.5",B filme
https://media.example.com/movie/b.mp4
#EXTINF:-1 group-title="Drama" certification="TV-MA",C restrito
https://media.example.com/movie/c.mp4
#EXTINF:-1 group-title="Drama",D filme
https://media.example.com/movie/d.mp4
"""
            rev=store.import_stream('owner',io.BytesIO(data))['version']
            page=store.page('owner',kind='movie',category='Drama',version=rev,parental_filter=True,limit=1)
            self.assertEqual([r['seq'] for r in page['items']],[2])
            self.assertEqual(page['next'],2)
            second=store.page('owner',kind='movie',category='Drama',version=rev,parental_filter=True,after=2,limit=1)
            self.assertEqual([r['seq'] for r in second['items']],[4])
            self.assertIsNone(second['next'])
            for category in (None,'Drama'):
                page=store.vod_browse('owner',rev,'movie',category,parental_filter=True,limit=1)
                self.assertEqual((page['total'],page['catalog_total'],page['next']),(2,2,1))
                self.assertEqual(page['items'][0]['name'],'B filme')
                page=store.vod_browse('owner',rev,'movie',category,parental_filter=True,limit=1,offset=1)
                self.assertEqual(page['items'][0]['name'],'D filme')
            unlocked=store.vod_browse('owner',rev,'movie','Drama',parental_filter=True,adult_category_open=True)
            self.assertEqual(unlocked['total'],4)
            self.assertEqual([r['adult'] for r in unlocked['items']],[True,False,True,False])
            self.assertEqual(store.summary('owner',parental_filter=True)['count'],2)
