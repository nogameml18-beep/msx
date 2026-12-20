import unittest

from catalog_taxonomy import clean_categories


class CatalogTaxonomyTests(unittest.TestCase):
    def test_removes_provider_noise_and_empty_rows_but_keeps_real_groups(self):
        rows=[
            {'id':'1','name':'| Area do Cliente 1','count':10},
            {'id':'2','name':'AGENDA ESPORTIVA DIÁRIA','count':0},
            {'id':'3','name':'===','count':3},
            {'id':'4','name':'Jogos Do Dia 2026','count':8},
            {'id':'5','name':'NBA EVENTOS','count':4},
            {'id':'6','name':'CANAIS | 4K UHD','count':2},
        ]
        cleaned=clean_categories(rows)
        self.assertEqual([row['id'] for row in cleaned],['4','5','6'])

    def test_groups_derived_and_adult_categories_after_primary_rows(self):
        rows=[
            {'id':'1','name':'Shows | Música','count':2},
            {'id':'2','name':'Filmes','count':10},
            {'id':'3','name':'Coletânea | Ação','count':3},
            {'id':'4','name':'Cinema +18','count':4},
        ]
        cleaned=clean_categories(rows)
        self.assertEqual([row['id'] for row in cleaned],['2','3','1','4'])
        self.assertTrue(cleaned[-1]['adult'])

    def test_category_only_unknown_counts_can_be_retained(self):
        self.assertEqual(clean_categories([{'id':'1','name':'Drama','count':None}],keep_unknown=True)[0]['id'],'1')


if __name__=='__main__':
    unittest.main()
