"""Live favorites persist per device, profile and active catalog."""
import json
import unittest

import movie_favorites
import server
import test_movie_favorites as fixtures


class LiveFavoriteTests(unittest.TestCase):
    setUp = fixtures.MovieFavoriteTests.setUp
    tearDown = fixtures.MovieFavoriteTests.tearDown
    post = fixtures.MovieFavoriteTests.post
    register = fixtures.MovieFavoriteTests.register
    license = fixtures.MovieFavoriteTests.license
    setup_catalog = fixtures.MovieFavoriteTests.setup_catalog

    def command(self, device, version, kind='live', **changes):
        return movie_favorites.execute(server.connect, server.CATALOG_V3, {
            'token': device['token'], 'version': version, 'profile': 'principal',
            'action': 'list', **changes,
        }, lambda *args: True, kind=kind)

    def test_live_reference_and_device_scope(self):
        device = self.register()
        self.license(device)
        version, rows = self.setup_catalog(device)
        args = dict(action='set', seq=rows['Canal']['seq'], favorite=True)
        saved = self.command(device, version, **args)
        self.assertEqual(saved['item']['kind'], 'live')
        self.assertEqual(saved['item']['name'], 'Canal')
        self.assertNotIn('url', saved['item'])
        self.assertEqual(self.command(device, version)['entries'],
                         [{'item': saved['item'], 'favorite': True}])
        self.assertEqual(self.command(device, version, profile='filho')['entries'], [])
        self.assertEqual(self.command(device, version, kind='movie')['entries'], [])
        with self.assertRaises(movie_favorites.FavoriteProblem) as error:
            self.command(device, version, action='set', seq=rows['O filme']['seq'], favorite=True)
        self.assertEqual(error.exception.status, 404)
        self.command(device, version, **{**args, 'favorite': False})
        self.assertFalse(self.command(device, version)['entries'][0]['favorite'])
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?', (device['code'],))
        with self.assertRaises(movie_favorites.FavoriteProblem) as error:
            self.command(device, version)
        self.assertEqual(error.exception.status, 403)

    def test_legacy_favorite_returns_metadata_only(self):
        device = self.register()
        self.license(device)
        raw = json.dumps([{'name': 'Canal legado', 'group': 'Canais',
                           'url': 'https://example.invalid/live/user/private/21.ts'}])
        with server.connect() as db:
            db.execute('UPDATE devices SET playlist=? WHERE code=?', (raw, device['code']))
        entry = self.command(device, server.digest(raw), action='set', legacy_index=0, favorite=True)
        self.assertEqual(entry['item']['_wvLegacyIndex'], 0)
        self.assertNotIn('private', json.dumps(entry))

    def test_xtream_http_validates_category_and_token(self):
        device = self.register()
        self.license(device)
        admin = fixtures.MovieFavoriteTests.admin(self)
        source = ('https://example.invalid/get.php?username=alice&'
                  'password=private-fixture-password&output=m3u8')
        self.assertEqual(self.post('/api/admin/catalog/import',
            {'code': device['code'], 'url': source, 'apply_on_device': True}, admin)[0], 202)
        self.assertTrue(server.CATALOG_V3.process_one())
        version = server.CATALOG_V3.direct_source(device['code'])[0]
        url = '/api/device/live/favorites'
        body = dict(token=device['token'], version=version, profile='principal',
                    action='set', category='1', id='7', favorite=True)
        status, data, _ = self.post(url, body)
        self.assertEqual(status, 200, data)
        self.assertEqual(data['item']['kind'], 'live')
        self.assertEqual(data['item']['id'], '7')
        self.assertNotIn('https://', json.dumps(data))
        self.assertNotIn('private-fixture-password', json.dumps(data))
        self.assertEqual(self.post(url, {**body, 'category': '2'})[0], 404)
        self.assertEqual(self.post(url, {**body, 'token': 'x' * 43})[0], 401)
