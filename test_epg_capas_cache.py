"""EPG BR (Band/SBT/Record), capa de serie agrupada e cache instantaneo.

Fixtures realistas de lista brasileira: tvg-id 'Band.br'/'band-sp',
nomes 'Band SP HD'/'SBT SP'/'Record RJ', display-name nacional ou com
cidade, xmltv.php derivado de get.php sem url-tvg. EPG 100% da lista:
ambiguidade real e regiao errada continuam vazias.
"""
import contextlib
import datetime
import io
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from xmltv_guide import XmltvGuide, day_schedule, parse_stream, viewer_zone


def _stamp(t):
    return datetime.datetime.fromtimestamp(
        t, datetime.timezone.utc).strftime('%Y%m%d%H%M%S +0000')


def feed(now, channels, programmes):
    xml = ['<?xml version="1.0"?><tv>']
    for cid, names in channels:
        xml.append('<channel id="%s">%s</channel>' % (
            cid, ''.join('<display-name>%s</display-name>' % n for n in names)))
    for cid, title, start, stop in programmes:
        xml.append('<programme start="%s" stop="%s" channel="%s">'
                   '<title>%s</title></programme>'
                   % (_stamp(start), _stamp(stop), cid, title))
    xml.append('</tv>')
    return ''.join(xml).encode()


class EpgBrMatch(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(start=self.now - 86400, end=self.now + 86400)

    def parse(self, channels, programmes, tvg_id, names):
        data = feed(self.now, channels,
                    [(cid, title, self.now - 600, self.now + 3600)
                     for cid, title in programmes])
        return parse_stream(io.BytesIO(data), tvg_id, names,
                            with_match=True, **self.window)

    def test_open_channels_br_shapes(self):
        cases = [
            # tvg-id com pais, feed nacional, nome regional da lista.
            ([('band', ['Band'])], [('band', 'Jornal da Band')],
             'Band.br', ('Band SP HD',), 'Jornal da Band'),
            ([('Band.br', ['Band'])], [('Band.br', 'Jornal da Band')],
             'band-sp', ('Band SP',), 'Jornal da Band'),
            # display-name com cidade por extenso == UF da lista.
            ([('bandsp', ['Band São Paulo'])], [('bandsp', 'Jornal da Band')],
             '', ('Band SP HD',), 'Jornal da Band'),
            ([('sbt', ['SBT'])], [('sbt', 'Programa do Ratinho')],
             '', ('SBT SP HD',), 'Programa do Ratinho'),
            ([('recordrj', ['RecordTV RJ', 'Record Rio'])],
             [('recordrj', 'Cidade Alerta RJ')],
             '', ('Record RJ HD',), 'Cidade Alerta RJ'),
            ([('rec', ['Record RJ'])], [('rec', 'Cidade Alerta')],
             '', ('Record TV RJ',), 'Cidade Alerta'),
            ([('globo', ['TV Globo São Paulo'])], [('globo', 'Jornal Nacional')],
             'Globo.br', ('Globo SP HD',), 'Jornal Nacional'),
            # Duplicado declarado sem programas nao suprime o ativo.
            ([('band-sp', ['Band']), ('band-rj', ['Band'])],
             [('band-sp', 'Prog SP')], '', ('Band',), 'Prog SP'),
            # Display ambiguo, mas o id do feed resolve a regiao pedida.
            ([('band-sp', ['Band']), ('band-rj', ['Band'])],
             [('band-sp', 'Prog SP'), ('band-rj', 'Prog RJ')],
             '', ('Band SP',), 'Prog SP'),
        ]
        for channels, programmes, tvg_id, names, title in cases:
            with self.subTest(tvg_id=tvg_id, names=names):
                rows, rank = self.parse(channels, programmes, tvg_id, names)
                self.assertEqual([r['title'] for r in rows], [title])
                self.assertGreater(rank, 0)

    def test_real_ambiguity_and_wrong_region_stay_empty(self):
        # Dois feeds ativos distintos com o mesmo nome: nao adivinha.
        rows, _ = self.parse(
            [('a1', ['Duplicado']), ('a2', ['Duplicado'])],
            [('a1', 'Um'), ('a2', 'Outro')], '', ('Duplicado',))
        self.assertEqual(rows, [])
        # Pediu SP, so RJ tem programacao: afiliada errada nao aparece.
        rows, _ = self.parse(
            [('band-sp', ['Band']), ('band-rj', ['Band'])],
            [('band-rj', 'Prog RJ')], '', ('Band SP',))
        self.assertEqual(rows, [])
        # Numerado continua distinto (HBO != HBO 2).
        rows, _ = self.parse(
            [('hbo2', ['HBO 2'])], [('hbo2', 'Filme')], '', ('HBO',))
        self.assertEqual(rows, [])

    def test_identical_duplicate_schedule_is_real_programming(self):
        rows, _ = self.parse(
            [('band-sp', ['Band']), ('band-rj', ['Band'])],
            [('band-sp', 'Jornal da Band'), ('band-rj', 'Jornal da Band')],
            '', ('Band',))
        self.assertEqual([r['title'] for r in rows], ['Jornal da Band'])

    def test_indexed_guide_now_next_and_diagnostics(self):
        now = self.now
        data = feed(now, [('band', ['Band']), ('sbt', ['SBT'])], [
            ('band', 'Jornal da Band', now - 600, now + 1800),
            ('band', 'Brasil Urgente', now + 1800, now + 5400),
            ('sbt', 'Ratinho', now - 600, now + 3600),
        ])
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(data)

        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        diagnostics = {}
        rows = guide.get('owner', 'rev', ['https://guide.example/epg.xml'],
                         'Band.br', ('Band SP HD',),
                         now - 86400, now + 86400, diagnostics=diagnostics)
        self.assertEqual([r['title'] for r in rows],
                         ['Jornal da Band', 'Brasil Urgente'])
        self.assertEqual(diagnostics['feeds'], 1)
        self.assertTrue(diagnostics['tvg_id'])
        self.assertGreater(diagnostics['rank'], 0)
        # Segundo canal reusa o indice do feed, sem novo download.
        rows = guide.get('owner', 'rev', ['https://guide.example/epg.xml'],
                         '', ('SBT SP',), now - 86400, now + 86400)
        self.assertEqual([r['title'] for r in rows], ['Ratinho'])
        self.assertEqual(len(calls), 1)
        # Guia do dia: agora/a seguir a partir das linhas reais.
        schedule = day_schedule(
            guide.get('owner', 'rev', ['https://guide.example/epg.xml'],
                      'Band.br', ('Band SP HD',), now - 86400, now + 86400),
            now, viewer_zone('America/Sao_Paulo'), 1)
        self.assertEqual(schedule['status'], 'available')
        self.assertEqual(schedule['source'], 'xmltv')
        titles = [p['title'] for p in schedule['programs']]
        self.assertIn('Jornal da Band', titles)


class EpgSourceDerivation(unittest.TestCase):
    def test_xtream_get_php_derives_own_xmltv(self):
        from catalog_store import m3u_epg_sources, xtream_xmltv_source
        source = ('https://provedor.example:8080/get.php?username=u1'
                  '&password=p1&type=m3u_plus&output=ts')
        derived = xtream_xmltv_source(source)
        self.assertTrue(derived.startswith(
            'https://provedor.example:8080/xmltv.php?'))
        self.assertIn('username=u1', derived)
        self.assertIn('password=p1', derived)
        self.assertNotIn('type=', derived)
        # Header sem url-tvg: a fonte derivada entra como guia da lista.
        self.assertEqual(m3u_epg_sources('#EXTM3U', source), [derived])
        # Header com guia real continua primeiro; derivada e fallback.
        header = '#EXTM3U url-tvg="https://guia.example/epg.xml"'
        self.assertEqual(m3u_epg_sources(header, source),
                         ['https://guia.example/epg.xml', derived])
        # Lista comum nao ganha fonte inventada.
        self.assertEqual(xtream_xmltv_source('https://x.example/list.m3u'), '')
        self.assertEqual(m3u_epg_sources('#EXTM3U', 'https://x.example/list.m3u'), [])

    def test_legacy_empty_marker_recovers_derived_guide(self):
        from catalog_jobs import CatalogJobs
        now = int(time.time())
        m3u = (b'#EXTM3U\n#EXTINF:-1 tvg-id="Band.br" group-title="Abertos",'
               b'Band SP HD\nhttps://provedor.example/live/u1/p1/1.ts\n')
        xml = feed(now, [('band', ['Band'])],
                   [('band', 'Jornal da Band', now - 600, now + 3600)])
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(xml if 'xmltv.php' in url else m3u)

        source = ('https://provedor.example/get.php?username=u1'
                  '&password=p1&type=m3u_plus')
        with tempfile.TemporaryDirectory() as temp:
            jobs = CatalogJobs(Path(temp) / 'catalog.db', opener=opener)
            try:
                # Lista ja importada antes da derivacao existir, com o
                # marcador vazio de fontes e a fonte de refresh guardada.
                rev = jobs.store.import_stream('device', io.BytesIO(m3u))['version']
                with jobs.store.connect() as db:
                    storage = jobs.store._active(db, 'device')['storage_id']
                    db.execute('INSERT INTO catalog_epg_sources VALUES (?,?)',
                               (storage, jobs.vault.seal(
                                   json.dumps([]), 'epg:device:' + rev)))
                    db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?)',
                               ('device', rev, jobs.vault.seal(
                                   source, 'm3u:device:' + rev)))
                rows = jobs.m3u_epg('device', rev, 1, now=now)
                self.assertEqual([r['title'] for r in rows], ['Jornal da Band'])
                # A lista nao foi rebaixada para recuperar o guia.
                self.assertEqual(calls.count(source), 0)
                self.assertEqual(len(calls), 1)
                self.assertIn('xmltv.php', calls[0])
            finally:
                jobs.close()


class SeriesGroupPoster(unittest.TestCase):
    def cards(self, rows):
        from catalog_store import CatalogStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = CatalogStore(Path(tmp.name) / 'db.sqlite')
        data = io.BytesIO(('#EXTM3U\n' + ''.join(
            '#EXTINF:-1 group-title="Series" %s,%s\n'
            'https://example.invalid/series/%d.mp4\n' % (attrs, name, n)
            for n, (name, attrs) in enumerate(rows, 1))).encode())
        rev = store.import_stream('device', data)['version']
        result = store.vod_browse('device', rev, 'series', 'Series',
                                  relay_art=True, limit=96)
        return {r['name']: r for r in result['items']}

    def test_episode_stills_never_become_group_poster(self):
        cards = self.cards([
            ('Cidade Exemplo S01E01', 'tvg-logo="https://art.invalid/still1.jpg"'),
            ('Cidade Exemplo S01E02', 'tvg-logo="https://art.invalid/still2.jpg"'),
            ('Cidade Exemplo S01E03', 'tvg-logo="https://art.invalid/still3.jpg"'),
            ('Outra Serie S01E01', 'tvg-logo="https://art.invalid/poster.jpg"'),
            ('Outra Serie S01E02', 'tvg-logo="https://art.invalid/poster.jpg"'),
        ])
        # Sem capa real do grupo: vazio (TMDB/placeholder), nunca still.
        self.assertEqual(cards['Cidade Exemplo']['_relay_logo'], '')
        self.assertEqual(cards['Outra Serie']['_relay_logo'],
                         'https://art.invalid/poster.jpg')

    def test_most_repeated_logo_wins_not_lexicographic(self):
        cards = self.cards([
            ('Show S01E01', 'tvg-logo="https://art.invalid/aaa-still.jpg"'),
            ('Show S01E02', 'tvg-logo="https://art.invalid/aaa-still.jpg"'),
            ('Show S01E03', 'tvg-logo="https://art.invalid/zzz-poster.jpg"'),
            ('Show S01E04', 'tvg-logo="https://art.invalid/zzz-poster.jpg"'),
            ('Show S01E05', 'tvg-logo="https://art.invalid/zzz-poster.jpg"'),
            ('Vizinho S01E01', 'series-cover="https://art.invalid/vizinho.jpg" '
                               'tvg-logo="https://art.invalid/ep.jpg"'),
            ('Vizinho S01E02', 'tvg-logo="https://art.invalid/ep2.jpg"'),
        ])
        self.assertEqual(cards['Show']['_relay_logo'],
                         'https://art.invalid/zzz-poster.jpg')
        # Identidade do grupo: capa explicita nao vaza para outra serie.
        self.assertEqual(cards['Vizinho']['_relay_logo'],
                         'https://art.invalid/vizinho.jpg')


class InstantCacheClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema(self):
        for marker in ('wvCatCacheKey', 'naturalHeight*1.08', '100663296'):
            self.assertIn(marker, self.tv)
            self.assertIn(marker, self.cinema)
            self.assertNotIn(marker, self.legacy)
        import cinema_epg_capas_cache
        self.assertNotIn('backdrop-filter', cinema_epg_capas_cache.RUNTIME)

    def test_artwork_cache_covers_category_tiles(self):
        from catalog_artwork_ui import ARTWORK_QUEUE_SCRIPT
        self.assertIn('Number(rank)>=2', ARTWORK_QUEUE_SCRIPT)
        # Escopo da Cache API nao exige mais estar na Home.
        self.assertIn('if(!active||!token||!v3||', self.tv)
        self.assertNotIn('if(!active||!token||!homeView()||!v3||', self.tv)

    def test_category_cache_key_read_write_invalidation(self):
        import cinema_epg_capas_cache
        script = cinema_epg_capas_cache.RUNTIME
        script = script.replace('<script>', '').replace('</script>', '')
        harness = r"""
var APP_VERSION='tv-3.1.0',profileDevice='dev1',rev='revA';
var store={};
global.window={localStorage:{
 getItem:function(k){return k in store?store[k]:null},
 setItem:function(k,v){store[k]=String(v)},
 removeItem:function(k){delete store[k]},
 key:function(n){return Object.keys(store)[n]},
 get length(){return Object.keys(store).length}
}};
""" + script + r"""
var key=wvCatCacheKey('categories',{kind:'series'});
if(!key||key.indexOf('dev1:revA:tv-3.1.0:categories:series')<0)throw Error('key '+key);
wvCatCacheWrite(key,[{id:'1',name:'Series BR'}]);
var read=wvCatCacheRead(key);
if(!read||read[0].name!=='Series BR')throw Error('read');
// Revisao nova: chave muda e escrita poda a revisao antiga.
rev='revB';
var key2=wvCatCacheKey('categories',{kind:'series'});
if(wvCatCacheRead(key2)!==null)throw Error('stale read');
wvCatCacheWrite(key2,[{id:'2',name:'Nova'}]);
if(store[key]!==undefined)throw Error('old revision kept');
// Pagina adulta/busca nunca entra no cache persistente.
if(wvCatCacheKey('page',{kind:'series',category:'9',after:0,adult_category:true}))throw Error('adult key');
var pageKey=wvCatCacheKey('page',{kind:'series',category:'3',after:0,order:'az'});
wvCatCacheWrite(pageKey,{items:[{name:'X',adult:true}]});
if(wvCatCacheRead(pageKey)!==null)throw Error('adult stored');
// Janela de frescor: recem-gravado nao revalida; velho revalida em fundo.
if(!wvCatCacheFresh(key2))throw Error('fresh window');
var entry=JSON.parse(store[key2]);entry.at=Date.now()-901000;
store[key2]=JSON.stringify(entry);
if(wvCatCacheFresh(key2))throw Error('stale must revalidate');
if(!wvCatCacheRead(key2))throw Error('stale still paints');
// Escopo MSX (filtro parental) nunca mistura com o escopo web.
var msxKey=wvCatCacheKey('page',{kind:'live',category:'',after:0,order:'msx-family'});
var webKey=wvCatCacheKey('page',{kind:'live',category:'',after:0,order:'provider'});
if(!msxKey||msxKey===webKey)throw Error('msx scope key');
console.log('ok');
"""
        result = subprocess.run(['node', '-e', harness],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
