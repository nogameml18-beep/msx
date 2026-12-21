"""An inline catalogue is paged by its authorized revision, even on legacy HTML clients."""
import io
import json
import unittest

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as browser_fixture
import test_tv_https_relay as http_fixture


def records():
    return [{'name': f'Filme {i:03}', 'group': '| Filmes',
             'url': f'https://provider.example/movie/fixture/password/{i}.mp4'}
            for i in range(90)] + [
        {'name': 'Aurora', 'group': 'Ação', 'url': 'https://provider.example/movie/a.mp4'},
        {'name': 'Canal da família', 'group': 'Ao vivo', 'url': 'https://provider.example/live/x.m3u8'},
        {'name': 'Restrito', 'group': '+18', 'url': 'https://provider.example/movie/z.mp4'}
    ]


def install(code, rows):
    raw = json.dumps(rows, ensure_ascii=False)
    with server.connect() as db:
        db.execute('UPDATE devices SET playlist=? WHERE code=?', (raw, code))
    return server.digest(raw)


class LegacyPageTests(unittest.TestCase):
    setUp = http_fixture.TvHttpsRelayTests.setUp
    start_http = http_fixture.TvHttpsRelayTests.start_http
    exchange = http_fixture.TvHttpsRelayTests.exchange
    post = http_fixture.TvHttpsRelayTests.post

    def test_bounded_page_and_authorized_playback(self):
        version = install(self.device['code'], records())
        request = {'token': self.token, 'version': version, 'kind': 'movie',
                   'parental_filter': True, 'include_categories': True}
        status, page = self.post('catalog/legacy-page', request)
        self.assertEqual(status, 200, page)
        self.assertEqual(len(page['items']), 36)
        self.assertEqual(page['next'], 36)
        self.assertIn('| Filmes', page['categories'])
        self.assertNotIn('+18', page['categories'])
        self.assertNotIn('password', json.dumps(page))
        self.assertNotIn('url', page['items'][0])
        status, second = self.post('catalog/legacy-page', dict(request, after=page['next']))
        self.assertEqual((status, second['items'][0]['legacy_index']), (200, 36))
        status, search = self.post('catalog/legacy-page', dict(request, query='ACAO'))
        self.assertEqual((status, [item['name'] for item in search['items']]), (200, ['Aurora']))
        playback = dict(token=self.token, version=version, legacy_index=0, legacy_paged=True)
        status, opened = self.post('catalog/play', playback)
        self.assertEqual(status, 200, opened)
        self.assertTrue(opened['url'].endswith('/0.mp4'))
        self.assertEqual(self.post('catalog/legacy-page', dict(request, limit=41))[0], 400)
        self.assertEqual(self.post('catalog/legacy-page', dict(request, token='X'*43))[0], 401)
        self.jobs.remove_playlist(self.device['code'], self.device['code'], allow_legacy=True)
        self.assertEqual(self.post('catalog/legacy-page', request)[0], 409)
        self.assertEqual(self.post('catalog/play', playback)[0], 409)


class LegacyPageBrowserTests(unittest.TestCase):
    setUp = browser_fixture.HomeTvProfileCacheTests.setUp
    open_page = browser_fixture.HomeTvProfileCacheTests.open_page

    def test_supported_html_entries_do_not_fetch_inline_dump(self):
        with server.connect() as db:
            # The existing fixture has an Xtream list; use a newly linked
            # inline device to exercise the exact fallback path instead.
            code = 'D5D4BB5070'
            token = 'G'*43
            expiry = db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0]
            db.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES (?,?,?,0)',
                       (code,server.digest(token),expiry))
        install(code, records())
        for path, agent, width, height in (
                ('/tv', 'Mozilla/5.0 (Linux; Android 13) Mobile Chrome/122.0', 390, 844),
                ('/msx/cinema?from=msx', 'Mozilla/5.0 (Linux; Android 9; AFTM) Chrome/138.0', 960, 540)):
            with self.subTest(path=path):
                page = self.open_page(user_agent=agent, has_touch=width<500, is_mobile=width<500)
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script(f'''localStorage.setItem('wv_device_token',{json.dumps(token)});
                    localStorage.setItem('wv_native_token',{json.dumps(token)});''')
                bulk, sizes = [], []
                def observe(req):
                    if req.url.endswith('/api/device/status') and req.post_data_json.get('catalog'):
                        bulk.append(req.url)
                    if req.url.endswith('/api/device/catalog/legacy-page'):
                        sizes.append(req.post_data_json['limit'])
                page.on('request', observe)
                with page.expect_response(lambda res: res.url.endswith('/api/device/catalog/legacy-page')):
                    page.goto(self.origin+path)
                page.locator("[data-nav=movie]:visible").first.click()
                expect(page.locator('#content .tile')).to_have_count(36, timeout=8000)
                page.get_by_role('button',name='Próxima página →').click()
                expect(page.locator('#content .tile').first).to_have_attribute('aria-label','Filme 036')
                self.assertEqual(bulk, [])
                self.assertTrue(sizes and all(24<=size<=40 for size in sizes))
                page.close()

    def test_live_requests_only_visible_page_until_next(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Linux; Android 9; AFTM) Chrome/138.0')
        device = page.request.post(self.origin+'/api/device/register',data={}).json()
        code, token = device['code'], device['token']
        with server.connect() as db:
            expiry=db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0]
            db.execute('UPDATE devices SET expires=? WHERE code=?',(expiry,code))
        m3u='#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="Grupo A",Canal {i+1:03} HD\n'
                                   f'https://provider.example/live/fixture/{i}.m3u8\n' for i in range(90))
        server.CATALOG_V3.store.import_stream(code,io.BytesIO(m3u.encode()))
        page.add_init_script(f"localStorage.setItem('wv_native_token',{json.dumps(token)})")
        page.route('**/api/device/catalog/play',lambda route:route.fulfill(status=404,json={'error':'Fixture sem mídia'}))
        requested=[]
        def observe(req):
            if req.url.endswith('/api/device/catalog/page') and req.post_data_json.get('kind')=='live':
                requested.append(req.post_data_json)
        page.on('request',observe)
        page.goto(self.origin+'/tv?from=msx')
        page.locator('#topNav [data-nav=live]').click()
        channels=page.locator('.liveCinema .channelButton')
        expect(channels).to_have_count(36)
        page.locator('.wvUnifiedShell .categoryButton[data-category="cat:Grupo A"]').click()
        expect(channels).to_have_count(36)
        self.assertEqual([(r['after'],r['limit']) for r in requested],[(0,36)])
        page.get_by_role('button',name='Mais canais',exact=True).click()
        expect(channels.first).to_contain_text('Canal 037')
        expect(channels).to_have_count(36)
        self.assertEqual([(r['after'],r['limit']) for r in requested],[(0,36),(36,36)])
        page.get_by_role('button',name='← Página anterior',exact=True).click()
        expect(channels.first).to_contain_text('Canal 001')
        page.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
