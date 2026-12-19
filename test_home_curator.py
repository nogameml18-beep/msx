import unittest
from home_curator import rank, title_key


class HomeCuratorTests(unittest.TestCase):
    def test_rank_only_real_distinct_vod_with_https_art(self):
        def movie(n,title,**more):
            return dict(id=n,kind='movie',name=title,logo='https://images.example/p.jpg',**more)
        rows=[movie(1,'Duna [DUB] HD',rating=7),
              movie(2,'Duna [4K] [LEG]',rating=8),movie(3,'Duna 2 [HD]',rating=8),
              movie(4,'Drama',rating=9.2),movie(5,'Interstellar',year='2014'),
              {'id':6,'kind':'live','name':'Interestelar','logo':'https://images.example/p.jpg'},
              {'id':7,'kind':'movie','name':'Interestelar','logo':'http://images.example/p.jpg'}]
        result=rank(rows,'movie',{'duna':[(100,'')]},now=1_800_000_000)
        self.assertEqual([r['id'] for r in result[:2]],[2,5])
        self.assertEqual({r['id'] for r in result},{2,3,4,5})
        self.assertEqual(rows[1]['name'],'Duna [4K] [LEG]')
        self.assertEqual(title_key('Duna 2 [HD]'),'duna 2')
