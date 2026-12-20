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


if __name__=='__main__':unittest.main()
