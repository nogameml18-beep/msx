"""Catalog classification checks: group marketing names are not VOD evidence."""
import contextlib
import io
import json
import os
import time
import threading
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
import tempfile
import unittest
from unittest.mock import patch

from catalog_store import CatalogStore, KIND_EPOCH, classify
from home_curator import rank

CASES = [
    ('Canais | Filmes e Séries', 'AMC', 'https://provider.example/live/demo/line/1.m3u8', 'live'),
    ('Canais | Filmes e Séries', 'FILM & ARTS', 'https://provider.example/player/2', 'live'),
    ('Cinema', 'Megapix FHD', 'https://provider.example/hls/3.m3u8', 'live'),
    ('Filmes', 'Telecine Premium HD', 'https://provider.example/live/demo/line/4.mp4', 'live'),
    ('Séries', 'HBO 2', 'https://provider.example/tv/5.ts?test=1', 'live'),
    ('Séries', 'Especial sem tipo', 'https://provider.example/06.m3u8', 'live'),
    ('24h • Séries', 'Repetição S01E02', 'https://provider.example/series/demo/line/7.mp4', 'live'),
    ('BR | TV Aberta', 'Exibição 1', 'https://provider.example/movie/demo/line/8.mkv', 'live'),
    ('Esportes', 'Partida', 'https://provider.example/09.avi', 'live'),
    ('Lançamentos', 'Obra', 'https://provider.example/movie/demo/line/10.m3u8', 'movie'),
    ('Mistura', 'Uma comédia', 'https://provider.example/arquivo/a.MP4?ignored=/series/', 'movie'),
    ('Mistura', 'História S01E01', 'https://provider.example/episodio/12.mkv', 'series'),
    ('Mistura', 'História T01E02', 'https://provider.example/episodio/13.avi', 'series'),
    ('Programação', 'Continuação', 'https://provider.example/series/demo/line/14', 'series'),
    ('Adultos', 'Drama +18', 'https://provider.example/movie/demo/line/15.mp4', 'movie'),
    ('Séries | Ao vivo', 'Especial', 'https://provider.example/movie/demo/line/16.mp4', 'live'),
    ('Catálogo misto', 'Seriado', 'https://provider.example/series/demo/line/17.m3u8', 'series'),
    ('Apple TV+', 'A Noite T01E01', 'https://provider.example/releases/noite.mp4', 'series'),
    ('Inéditos', 'Longa integral', 'https://provider.example/movie/noite.ts', 'movie'),
    ('Cinema', 'BR | AMC [FHD]', 'https://provider.example/20.mp4', 'live'),
    ('Canal | Cinema', 'Grade 24/7', 'https://provider.example/movie/21.mp4', 'live'),
    ('BR - TV Paga', 'Grade VIP', 'https://provider.example/series/22.mkv', 'live'),
    ('Catálogo', 'Temporada T02E01', 'https://provider.example/series/user/pass/23.ts', 'series'),
    ('Catálogo', 'Canal Opaco S02E01', 'https://provider.example/24.ts', 'live'),
]


def playlist():
    return io.BytesIO(('#EXTM3U\n'+'\n'.join(
        f'#EXTINF:-1 group-title="{group}" tvg-logo="https://covers.example/{n}.jpg",{name}\n{url}'
        for n,(group,name,url,_) in enumerate(CASES,1))+'\n').encode())


class KindIsolationTests(unittest.TestCase):
    def test_url_and_hard_channel_group_take_priority(self):
        for group,name,url,kind in CASES:
            with self.subTest(group=group,name=name):
                self.assertEqual(classify(group,name,url),kind)

    def test_persisted_rows_reindexed_without_changing_playback_or_parental_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'catalog.sqlite3'
            store=CatalogStore(path)
            # Previous engine trusted the title/group before transport evidence.
            with patch('catalog_store._classify_path',return_value='movie'):
                old=store.import_stream('device',playlist(),scope='https://provider.example:443')
            with store.connect() as db:
                if 'kind_epoch' in {row['name'] for row in db.execute('PRAGMA table_info(catalog_versions)')}:
                    db.execute('ALTER TABLE catalog_versions DROP COLUMN kind_epoch')
            with store.connect() as db:
                # Previous file imported cleanly, then an invalid URI from an old
                # external catalog repair was persisted; even this row is safe.
                db.execute("UPDATE catalog_items SET url='https://[broken/movie/6.mp4',url_prefix_id=NULL WHERE seq=6")
            for _ in range(2):
                store=CatalogStore(path)
                summary=store.summary('device')
                self.assertEqual(summary['version'],old['version'])
                self.assertEqual(summary['count'],len(CASES))
                for kind in ('live','movie','series'):
                    expected=[i for i,v in enumerate(CASES,1) if v[3]==kind]
                    self.assertEqual(sum(g['count'] for g in summary['groups'] if g['kind']==kind),len(expected))
                    self.assertEqual([r['seq'] for r in store.page('device',kind=kind)['items']],expected)
                    if kind!='live':
                        vod=store.vod_browse('device',old['version'],kind,parental_filter=True)
                        self.assertEqual({r['seq'] for r in vod['items']},set(expected)-({13} if kind=='series' else {15}))
                        if kind=='series':
                            self.assertEqual([r['seq'] for r in store.series_episodes('device',old['version'],12)],[12,13])
                self.assertEqual(store.playback_url('device',old['version'],1),CASES[0][2])
                self.assertIsNone(store.playback_url('other',old['version'],1))
                with store.connect() as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                    self.assertEqual(db.execute('SELECT kind_epoch FROM catalog_versions').fetchone()[0],KIND_EPOCH)

    def test_invalid_url_is_conservative(self):
        for url in ('https://[broken/movie/x.mp4','ftp://provider.example/movie/x.mp4',
                    'https://provider.example:bogus/movie/x.mp4','relative/movie/x.mp4'):
            with self.subTest(url=url):
                self.assertEqual(classify('Filmes','Título S01E01',url),'live')

    def test_home_curation_has_no_live_even_if_logo_exists(self):
        rows=[dict(id=n,kind=kind,name=name,category=group,logo='https://covers.example/a.jpg')
            for n,(group,name,url,kind) in enumerate(CASES,1)]
        for kind in ('movie','series'):
            visible=rank(rows,kind,{})
            self.assertEqual({r['id'] for r in visible if r['category']!='Adultos'},
                             {n for n,r in enumerate(CASES,1) if r[3]==kind and r[0]!='Adultos'})
            self.assertFalse({'AMC','FILM & ARTS','Megapix FHD'} & {r['name'] for r in visible})


    def test_xtream_type_is_authoritative_and_series_has_alternate_cover(self):
        from xtream_direct import XtreamDirect, source_from_m3u
        calls=[]
        channel_names=['AMC','FILM & ARTS','Megapix']
        cover='https://covers.example/valid.jpg'
        @contextlib.contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query)['action'][0]
            calls.append(action)
            if action.endswith('_categories'):
                rows=[{'category_id':'1','category_name':'Canais | Filmes e Séries' if action=='get_live_categories' else 'Catálogo misto'},
                      {'category_id':'2','category_name':'Adultos'},
                      {'category_id':'3','category_name':'Canais | Filmes e Séries'}]
            elif action=='get_live_streams':
                rows=[dict(stream_id=str(i),category_id='1',name=name,stream_icon=cover,container_extension='mp4')
                      for i,name in enumerate(channel_names,100)]
            elif action=='get_vod_streams':
                rows=[dict(stream_id='201',category_id='1',name='Filme verdadeiro',stream_icon=cover),
                      dict(stream_id='202',category_id='2',name='Conteúdo restrito',stream_icon=cover),
                      dict(stream_id='203',category_id='3',name='AMC repetido no endpoint incorreto',stream_icon=cover)]
            elif action=='get_series':
                rows=[dict(series_id='301',category_id='1',name='Horizonte',stream_icon='http://invalid',cover=cover),
                      dict(series_id='302',category_id='1',name='Série sem capa'),
                      dict(series_id='303',category_id='3',name='Canal indevido',cover=cover)]
            else:
                raise AssertionError(action)
            yield io.BytesIO(json.dumps(rows).encode())
        api=XtreamDirect(provider)
        source=source_from_m3u('https://provider.example/get.php?username=fixture&password=sample&type=m3u_plus')
        for kind,expected in [('live',channel_names),('movie',['Filme verdadeiro']),('series',['Horizonte','Série sem capa'])]:
            page=api.page('device','revision',source,kind,'1')
            self.assertEqual([r['name'] for r in page['items']],expected)
            self.assertEqual({r['kind'] for r in page['items']},{kind})
        for kind in ('movie','series'):
            self.assertNotIn('3',{r['id'] for r in api.categories('device','revision',source,kind)})
            with self.assertRaises(ValueError):
                api.page('device','revision',source,kind,'3')
        start=len(calls)
        movies=api.home_candidates('device','revision',source,'movie',parental_filter=True)
        series=api.home_candidates('device','revision',source,'series',parental_filter=True)
        self.assertEqual([r['name'] for r in movies],['Filme verdadeiro'])
        self.assertEqual([(r['name'],r['logo']) for r in series],[('Horizonte',cover)])
        self.assertNotIn('get_live_streams',calls[start:])
        self.assertTrue({'get_live_streams','get_vod_streams','get_series'}.issubset(calls))

    def test_chromium_both_entries_reject_legacy_snapshot_and_live_rows(self):
        from playwright.sync_api import expect,sync_playwright
        from tv_browser_test_setup import select_startup_profile
        import server
        from catalog_jobs import CatalogJobs
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            folder=Path(tmp)
            jobs=CatalogJobs(folder/'catalog.sqlite3')
            stack.callback(jobs.close)
            # Cover requests are fetched by the authorized backend proxy in
            # this branch. A browser route alone cannot stub its origin.
            from PIL import Image
            from artwork_thumbs import ArtworkThumbs
            cover=io.BytesIO()
            Image.new('RGB',(160,240),'purple').save(cover,'PNG')
            def fetch_cover(origin):
                return (cover.getvalue(),'image/png') if origin.hostname=='covers.example' else None
            stack.enter_context(patch.multiple(server,DB=folder/'devices.sqlite3',CATALOG_V3=jobs,
                                ARTWORK_THUMBS=ArtworkThumbs(fetch=fetch_cover),
                                PUBLIC='',RAILWAY=False,SESSIONS={},ATTEMPTS={}))
            server.init()
            http=stack.enter_context(server.BoundedHTTPServer(('127.0.0.1',0),server.Handler))
            worker=threading.Thread(target=http.serve_forever,daemon=True);worker.start()
            stack.callback(http.shutdown)
            base='http://127.0.0.1:'+str(http.server_port)
            pw=stack.enter_context(sync_playwright())
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            stack.callback(browser.close)
            device=browser.new_context().request.post(base+'/api/device/register',data={}).json()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,device['code']))
            revision=jobs.store.import_stream(device['code'],playlist(),scope='https://provider.example:443')['version']
            for path,token_key,size in (('/tv?from=msx','wv_native_token',(1280,720)),('/tv','wv_device_token',(390,844))):
                with self.subTest(path=path):
                    page=browser.new_page(viewport={'width':size[0],'height':size[1]},has_touch=size[0]<500)
                    select_startup_profile(page)
                    page.route('https://covers.example/**',lambda route: route.fulfill(
                        content_type='image/svg+xml',body='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="240"><rect width="160" height="240" fill="purple"/></svg>'))
                    stale={'schema':1,'at':int(time.time()*1000),'movie':[
                        {'name':'AMC anterior','kind':'movie','seq':1,'logo':'https://covers.example/stale.jpg'}],
                        'series':[]}
                    key=f'wv_home_snapshot_v1:{device["code"]}:{revision}'
                    page.add_init_script('localStorage.setItem('+json.dumps(token_key)+','+json.dumps(device['token'])+');'
                        +'localStorage.setItem('+json.dumps(key)+','+json.dumps(json.dumps(stale))+');')
                    page.goto(base+path)
                    rank_rails=page.locator('.homeRankings .rankRail')
                    expect(rank_rails).to_have_count(2,timeout=13000)
                    expect(rank_rails.nth(0)).to_contain_text('Obra')
                    expect(rank_rails.nth(1)).to_contain_text('Continuação')
                    self.assertNotRegex(page.locator('.homeRankings').inner_text(),r'AMC|ARTS|Megapix|Telecine|HBO|Drama \+18')
                    # Check the JS fallback directly, without mocking any API result.
                    html=server.ASSETS['msx-tv.html']
                    start=html.index('function wvCatalogLabel')
                    fn=html[start:html.index('\nfunction isSport',start)].strip()
                    actual=page.evaluate('(rows)=>{'+fn+';return rows.map(classify)}',
                        [{'group':g,'name':n,'url':u} for g,n,u,k in CASES])
                    self.assertEqual(actual,[r[3] for r in CASES])
                    page.close()


    def test_slow_reindex_opens_degraded_home_and_recovers_without_losing_session(self):
        from playwright.sync_api import expect,sync_playwright
        from tv_browser_test_setup import select_startup_profile
        import server
        from catalog_jobs import CatalogJobs
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            folder=Path(tmp)
            jobs=CatalogJobs(folder/'catalog.sqlite3')
            stack.callback(jobs.close)
            stack.enter_context(patch.multiple(server,DB=folder/'devices.sqlite3',CATALOG_V3=jobs,
                                PUBLIC='',RAILWAY=False,SESSIONS={},ATTEMPTS={}))
            server.init()
            http=stack.enter_context(server.BoundedHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)
            base='http://127.0.0.1:'+str(http.server_port)
            pw=stack.enter_context(sync_playwright())
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            stack.callback(browser.close)
            device=browser.new_context().request.post(base+'/api/device/register',data={}).json()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+86400,device['code']))
            jobs.store.import_stream(device['code'],playlist(),scope='https://provider.example:443')
            for path,token_key,scenario in (
                ('/tv','wv_device_token','timeout'),
                ('/tv?from=msx','wv_native_token','timeout'),
                ('/tv','wv_device_token','401'),
                ('/tv','wv_device_token','double-timeout')):
                with self.subTest(path=path,scenario=scenario):
                    page=browser.new_page(viewport={'width':1280,'height':720})
                    select_startup_profile(page)
                    page.add_init_script('localStorage.setItem('+json.dumps(token_key)+','+json.dumps(device['token'])+');'
                        +'window.testHistoryGo=0;const realHistoryGo=history.go.bind(history);'
                         'history.go=(n)=>{window.testHistoryGo++;realHistoryGo(n)};')
                    page.clock.install()
                    calls=[]; requests=[]; navs=[]
                    def observe(request):
                        if request.url.endswith('/api/device/catalog/summary'):requests.append(request.url)
                        if request.is_navigation_request() and request.frame==page.main_frame:navs.append(request.url)
                    page.on('request',observe)
                    def summary(route):
                        calls.append(route)
                        if scenario=='401':
                            route.fulfill(status=401,json={'error':'Sessão inválida'})
                        # Held requests are either released after the virtual reindex
                        # or cancelled by the app's own timeout.
                    page.route('**/api/device/catalog/summary',summary)
                    with page.expect_request('**/api/device/catalog/summary'):
                        page.goto(base+path)
                    if scenario=='401':
                        expect(page.locator('#activation')).to_be_visible()
                        expect(page.locator('.wvPremiumGate')).to_have_count(0)
                        self.assertEqual(page.evaluate('(key)=>localStorage.getItem(key)',token_key),device['token'])
                        self.assertEqual(len(requests),1)
                    else:
                        page.clock.run_for(6980)
                        expect(page.locator('.wvPremiumGate')).to_be_visible()
                        expect(page.locator('.wvPremiumGate')).to_contain_text('Conferindo o catálogo completo')
                        expect(page.locator('#activation')).to_be_hidden()
                        expect(page.locator('#providerLoginForm')).to_have_count(0)
                        expect(page.locator('#wvEntryPreview a, #wvEntryPreview .tile')).to_have_count(0)
                        self.assertEqual(len(requests),1)
                        calls[0].fulfill(status=503,body='first request timed out')
                        with page.expect_request('**/api/device/catalog/summary',timeout=3500):
                            page.clock.run_for(2450)
                        # Request event precedes the Playwright route callback.
                        for _ in range(10):
                            if len(calls)==2:break
                            page.wait_for_timeout(20)
                        self.assertEqual(len(calls),2)
                        self.assertEqual(len(requests),2)
                        if scenario=='timeout':
                            calls[1].continue_()
                            expect(page.locator('.wvPremiumGate')).to_have_count(0)
                            expect(page.locator('#catalog')).to_be_visible()
                            expect(page.locator('#activation')).to_be_hidden()
                        else:
                            page.clock.run_for(8120)
                            expect(page.locator('.wvPremiumGate')).to_be_visible()
                            expect(page.locator('#activation')).to_be_hidden()
                            calls[1].fulfill(status=503,body='second request timed out')
                            page.unroute('**/api/device/catalog/summary')
                            page.locator('#wvLinkedRetry').click()
                            expect(page.locator('.wvPremiumGate')).to_have_count(0)
                            expect(page.locator('#catalog')).to_be_visible()
                        self.assertEqual(page.evaluate('window.testHistoryGo'),0)
                        self.assertEqual(page.url,base+path)
                        self.assertEqual(navs,[base+path])
                        self.assertEqual(page.evaluate('(key)=>localStorage.getItem(key)',token_key),device['token'])
                    page.unroute_all(behavior='ignoreErrors')
                    page.close()


if __name__=='__main__':
    unittest.main()
