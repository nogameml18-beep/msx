import unittest
from vod_catalog_fallback import find_equivalent, identify


def row(name, seq, **extras):
    return {'kind':'movie', 'name':name, 'seq':seq, **extras}


class VodCatalogFallbackTests(unittest.TestCase):
    def test_precise_title_resolution_language_and_reference_only(self):
        source = row('Filme: Parte 2 (2024) 4K UHD [HDR10] [LEG]', 1)
        data = [row('Filme Parte 1 FHD [LEG]', 2), row('Filme Parte 2 1080p [DUB]', 3),
                row('Filme Parte 2 2160p [LEG]', 4), row('Filme Parte 2 HD [LEG]', 5),
                row('Filme Parte 2 (2024) 1080p [LEG]', 6, url='https://secret.invalid/token'),
                row('Filme Parte 2 (1998) 1080p [LEG]', 7)]
        def fetch(query, cursor):
            self.assertEqual(query, 'filme parte 2')
            self.assertIsNone(cursor)
            return {'items':data}
        self.assertEqual(find_equivalent(source,fetch), {'seq':6,'quality':'Full HD'})

    def test_required_language_never_falls_to_unmarked_or_other_language(self):
        source = row('Lenda 4K [L]', 1)
        self.assertIsNone(find_equivalent(source,lambda *args:
            {'items':[row('Lenda FHD',2),row('Lenda FHD [Dublado]',3)]}))
        self.assertEqual(identify(row('1917 4K [Dolby Vision]',1)).title,'1917')

    def test_bounded_lookup_and_xtream_reference(self):
        source = {'kind':'movie','name':'Aurora 4K','id':'1','category':'1'}
        records = []
        def fetch(query, cursor):
            records.append(cursor)
            return {'items':[{'kind':'movie','name':'Aurora','id':'2','category':'2','category_name':'Full HD'}],
                    'next': {'offset':len(records)}}
        self.assertEqual(find_equivalent(source,fetch,max_pages=20),{'category':'2','id':'2','quality':'Full HD'})
        self.assertEqual(len(records),3)
