"""Provider metadata is display-only; real stream membership is authoritative."""
import io
import unittest

from catalog_store import CatalogIntegrityError, iter_m3u


def playlist(*records):
    return io.BytesIO(('#EXTM3U\n'+'\n'.join(records)+'\n').encode())


class CatalogTaxonomyTests(unittest.TestCase):
    def test_display_pipe_cleanup_never_removes_internal_separator_or_qualifier(self):
        from catalog_taxonomy import category_label
        for provider,label in (
            ('| HBO','HBO'), ('| Filmes Legendados','Filmes Legendados'),
            ('  || HBO  ','HBO'), ('CANAIS | 4K UHD','CANAIS | 4K UHD'),
            ('Variedades + Shows & Música','Variedades + Shows & Música'),
            ('Paramount+','Paramount+'), ('4k (HDR)','4k (HDR)')):
            with self.subTest(provider=provider):self.assertEqual(category_label(provider),label)

    def test_primary_derived_and_adult_categories_have_distinct_stable_bands(self):
        from catalog_taxonomy import category_order
        groups=['+18','Coletania | Heróis','Jogos Do Dia 2026','| XXX',
                'Shows | Rock','CANAIS | 4K UHD','Coletânea | Outro','Adulto',
                'Lançamentos','Apple TV','PrimeVideo','Paramount+','Variedades']
        self.assertEqual(sorted(groups,key=category_order),[
            'Jogos Do Dia 2026','CANAIS | 4K UHD','Lançamentos','Apple TV','PrimeVideo',
            'Paramount+','Variedades','Coletania | Heróis','Shows | Rock','Coletânea | Outro',
            '+18','| XXX','Adulto'])

    def test_decorative_rows_without_playback_do_not_hide_actual_sports_or_channels(self):
        samples=['Jogos Do Dia 2026','Jogos do Dia - Ao Vivo','NBA EVENTOS',
                 'PPV Esportes','CANAIS | 4K UHD','4k (HDR)','Variedades',
                 'Lançamentos','PrimeVideo','Paramount+','Apple TV']
        rows=['#EXTINF:-1 group-title="| Area do Cliente*",| Área do Cliente*',
              'https://provider.example/cliente.html',
              '#EXTINF:-1,LISTAS DE JOGOS DE FUTEBOL*','https://provider.example/agenda.png',
              '#EXTINF:-1,AGENDA ESPORTIVA DIÁRIA*',
              '#EXTINF:-1,===','---','***']
        for idx,sample in enumerate(samples):
            rows.extend([f'#EXTINF:-1 group-title="{sample}",{sample}',f'https://provider.example/watch/{idx}'])
        records=list(iter_m3u(playlist(*rows)))
        self.assertEqual([row[2] for row in records],samples)
        self.assertEqual([row[0] for row in records],list(range(1,len(samples)+1)))

    def test_a_decorative_label_does_not_override_a_plausible_stream(self):
        records=list(iter_m3u(playlist(
            '#EXTINF:-1 group-title="LISTAS DE JOGOS DE FUTEBOL*",LISTAS DE JOGOS DE FUTEBOL*',
            'https://provider.example/live/agenda.m3u8',
            '#EXTINF:-1 group-title="| Area do Cliente*",Actual active channel',
            'https://provider.example/channel/extensionless',
            '#EXTINF:-1 group-title="CANAIS | 4K UHD",Actual channel',
            'https://provider.example:8080/live/play.php?format=hls')))
        self.assertEqual([record[7] for record in records],[
            'https://provider.example/live/agenda.m3u8','https://provider.example/channel/extensionless',
            'https://provider.example:8080/live/play.php?format=hls'])

    def test_legacy_inline_parser_keeps_real_playback_and_hides_notice(self):
        from server import parse_m3u
        result=parse_m3u(playlist(
            '#EXTINF:-1 group-title="| Area do Cliente*",| Área do Cliente*',
            'https://provider.example/cliente.html',
            '#EXTINF:-1 group-title="NBA EVENTOS",Game',
            'https://provider.example/live/nba').getvalue().decode())
        self.assertEqual([(row['group'],row['name']) for row in result],[('NBA EVENTOS','Game')])

    def test_bad_entry_in_a_real_category_still_fails_integrity(self):
        with self.assertRaises(CatalogIntegrityError) as failure:
            list(iter_m3u(playlist('#EXTINF:-1,===','#EXTINF:-1,Actual channel',
                                   'file:///not-a-playback-source')))
        self.assertEqual((failure.exception.received,failure.exception.rejected),(1,1))

    def test_delimiter_rows_still_count_towards_import_safety_cap(self):
        with self.assertRaisesRegex(ValueError,'limite integral'):
            list(iter_m3u(playlist('#EXTINF:-1,===','#EXTINF:-1,---',
                                    '#EXTINF:-1,Actual channel','https://provider.example/live/one'),max_items=2))


from catalog_taxonomy import clean_categories


class CatalogProjectionTests(unittest.TestCase):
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



    def test_keeps_verified_or_unknown_group_even_with_notice_like_label(self):
        rows=[{'id':'1','name':'| Área do Cliente','count':2},
              {'id':'2','name':'| Programação HD','count':None},
              {'id':'3','name':'| Avisos','count':0}]
        self.assertEqual(clean_categories(rows,keep_unknown=True,preserve_verified=True),rows[:2])

class PublishedCatalogTaxonomyTests(unittest.TestCase):
    def test_m3u_counts_and_keys_come_from_same_publish(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from catalog_store import CatalogStore
        names=['Coletânea | Clássicos','| HBO / + &','CANAIS | 4K UHD','Shows | Rock',
               '| Adulto','Lançamentos']
        with TemporaryDirectory() as temp:
            db=CatalogStore(Path(temp)/'catalog.sqlite')
            records=['#EXTINF:-1,===','---']
            for j,name in enumerate(names,1):
                # Video extension and explicit source path keep classification deterministic.
                kind='live' if name.startswith('CANAIS') else 'movie'
                records.extend([f'#EXTINF:-1 group-title="{name}",Título {j}',f'https://provider.example/{kind}/{j}.mp4'])
            db.import_stream('owner',playlist(*records))
            summary=db.summary('owner',parental_filter=True,category_keys=True)
            self.assertEqual(summary['count'],5)
            revision=summary['version']
            data=db.vod_browse('owner',revision,'movie',parental_filter=True,category_keys=True)
            self.assertEqual(data['catalog_total'],4)
            groups=data['categories']
            self.assertEqual([g['id'] for g in groups][-1],'| Adulto')
            order=[g['id'] for g in groups]
            self.assertLess(order.index('| HBO / + &'),order.index('Coletânea | Clássicos'))
            hbo=next(g for g in groups if g['id']=='| HBO / + &')
            picked=db.vod_browse('owner',revision,'movie',cat_key=hbo['cat_key'],
                                 parental_filter=True,category_keys=True)
            self.assertEqual((picked['total'],picked['items'][0]['category']),(1,'| HBO / + &'))
            live=next(g for g in summary['groups'] if g['kind']=='live')
            self.assertEqual((live['category'],live['count']),('CANAIS | 4K UHD',1))

    def test_xtream_drops_only_empty_indexed_groups_and_keeps_raw_authority(self):
        from playlist_sync_http import describe_xtream_categories,xtream_category
        names=['+18','Coletania | Heróis','| HBO / + &','| Área do Cliente','ESPN','Shows | Jazz']
        rows=[dict(id=str(n),name=name) for n,name in enumerate(names,1)]
        # Unknown data is not reported as zero. A notice-like label with a proven
        # channel is likewise not treated as proof that the category is empty.
        snapshot={'categories':{'movie':{str(n):{'count':0 if n==5 else 1} for n in range(1,6)}}}
        result=describe_xtream_categories(rows,'owner','rev','movie',snapshot)
        self.assertEqual([r['id'] for r in result],['3','4','2','6','1'])
        self.assertEqual((result[0]['name'],result[0]['display_name']),('| HBO / + &','HBO / + &'))
        self.assertNotIn('count',result[3])
        self.assertEqual(xtream_category('owner','rev','movie',None,result[0]['cat_key'],snapshot),'3')


if __name__=='__main__':unittest.main()
