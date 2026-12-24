"""Migração de DNS por cliente: mesmo usuário/senha, só o DNS muda.

Validação antes de enfileirar, staging com reimportação completa, troca
atômica (falha = lista anterior intacta) e favoritos/progresso
preservados por identidade de conteúdo.
"""
import contextlib
import io
import json
import time
import unittest
from urllib.parse import parse_qs, urlsplit

import admin_v2_page
import credits_page
import profile_cloud
import server
import test_catalog_api as fixture

OLD = 'https://old.example.invalid'
NEW = 'https://new.example.invalid'
BAD = 'https://bad.example.invalid'
GET = '/get.php?username=alice&password=fixture-pass&type=m3u_plus&output=m3u8'


class ClientMigrationApiTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def admin(self):
        status, _data, cookie = self.post(
            '/api/admin/login', {'email': 'admin@example.invalid', 'password': server.PASSWORD})
        self.assertEqual(status, 200)
        return cookie.split(';')[0]

    def add_dns(self, admin, url):
        status, config, _ = self.post('/api/admin/provider', {'action': 'add', 'url': url}, admin)
        self.assertEqual(status, 200, config)
        return next(r['id'] for r in config['servers'] if r['url'] == url)

    def device_with_list(self, base=OLD):
        _status, device, _ = self.post('/api/device/register', {})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) + 86400, device['code']))
        server.CATALOG_V3.enqueue(device['code'], base + GET)
        self.assertTrue(server.CATALOG_V3.process_one())
        return device

    def test_client_flow_validates_then_migrates_same_credentials(self):
        admin = self.admin()
        old_id = self.add_dns(admin, OLD)
        new_id = self.add_dns(admin, NEW)
        device = self.device_with_list()
        code = device['code']
        path = '/api/admin/dns-migration'

        status, info, _ = self.post(path, {'action': 'client', 'group_id': 0, 'code': code}, admin)
        self.assertEqual(status, 200, info)
        self.assertEqual(info['lists'][0]['current'], OLD)
        self.assertNotIn('fixture-pass', json.dumps(info))
        self.assertNotIn('alice', json.dumps(info))

        status, preview, _ = self.post(
            path, {'action': 'preview', 'group_id': 0, 'code': code, 'new_id': new_id}, admin)
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview['eligible'], 1)
        self.assertEqual(preview['rows'][0]['current'], OLD)
        self.assertNotIn('fixture-pass', json.dumps(preview))

        # Mesmo DNS de destino não é elegível.
        status, same, _ = self.post(
            path, {'action': 'preview', 'group_id': 0, 'code': code, 'new_id': old_id}, admin)
        self.assertEqual(status, 200, same)
        self.assertEqual(same['eligible'], 0)
        self.assertTrue(same['rows'][0]['same_dns'])

        selected = [{'owner': preview['rows'][0]['owner'],
                     'revision': preview['rows'][0]['revision']}]
        status, batch, _ = self.post(
            path, {'action': 'enqueue', 'group_id': 0, 'code': code,
                   'new_id': new_id, 'selected': selected}, admin)
        self.assertEqual(status, 202, batch)
        self.assertTrue(batch['validated'])
        self.assertNotIn('fixture-pass', json.dumps(batch))

        self.assertTrue(server.CATALOG_V3.process_one())
        status, result, _ = self.post(
            path, {'action': 'status', 'group_id': 0, 'jobs': batch['jobs']}, admin)
        self.assertEqual(status, 200, result)
        job = result['jobs'][0]
        self.assertEqual(job['state'], 'ready')
        self.assertEqual(job['phase'], 'ready')

        _revision, config = server.CATALOG_V3.direct_source(code)
        self.assertEqual(config['base'], NEW)
        self.assertEqual(config['auth'], {'username': 'alice', 'password': 'fixture-pass'})

    def test_destination_rejecting_credentials_never_enqueues(self):
        admin = self.admin()
        self.add_dns(admin, OLD)
        bad_id = self.add_dns(admin, BAD)
        device = self.device_with_list()
        code = device['code']
        before = server.CATALOG_V3.direct_source(code)

        @contextlib.contextmanager
        def rejecting(url):
            if urlsplit(url).hostname == 'bad.example.invalid':
                yield io.BytesIO(json.dumps(
                    {'user_info': {'auth': 0, 'status': 'Active'}}).encode())
            else:
                with fixture.fake_open(url) as stream:
                    yield stream

        server.CATALOG_V3.opener = rejecting
        path = '/api/admin/dns-migration'
        status, preview, _ = self.post(
            path, {'action': 'preview', 'group_id': 0, 'code': code, 'new_id': bad_id}, admin)
        self.assertEqual(status, 200, preview)
        selected = [{'owner': preview['rows'][0]['owner'],
                     'revision': preview['rows'][0]['revision']}]
        status, batch, _ = self.post(
            path, {'action': 'enqueue', 'group_id': 0, 'code': code,
                   'new_id': bad_id, 'selected': selected}, admin)
        self.assertEqual(status, 400, batch)
        self.assertFalse(batch['validated'])
        self.assertNotIn('fixture-pass', json.dumps(batch))
        # Nada enfileirado, nada trocado.
        self.assertFalse(server.CATALOG_V3.process_one())
        self.assertEqual(server.CATALOG_V3.direct_source(code), before)


    def test_complete_xtream_reimport_and_rollback_on_import_failure(self):
        from catalog_jobs import CatalogJobs
        from pathlib import Path as _P
        server.CATALOG_V3.close()
        server.CATALOG_V3 = CatalogJobs(_P(self.tmp.name) / 'catalog-complete.sqlite3',
                                       opener=fixture.fake_open, complete_xtream=True)
        admin = self.admin()
        self.add_dns(admin, OLD)
        new_id = self.add_dns(admin, NEW)
        bad_id = self.add_dns(admin, BAD)
        device = self.device_with_list()
        code = device['code']
        path = '/api/admin/dns-migration'

        def migrate(new):
            status, preview, _ = self.post(
                path, {'action': 'preview', 'group_id': 0, 'code': code, 'new_id': new}, admin)
            self.assertEqual(status, 200, preview)
            selected = [{'owner': preview['rows'][0]['owner'],
                         'revision': preview['rows'][0]['revision']}]
            return self.post(path, {'action': 'enqueue', 'group_id': 0, 'code': code,
                                    'new_id': new, 'selected': selected}, admin)

        status, batch, _ = migrate(new_id)
        self.assertEqual(status, 202, batch)
        self.assertTrue(server.CATALOG_V3.process_one())
        status, result, _ = self.post(
            path, {'action': 'status', 'group_id': 0, 'jobs': batch['jobs']}, admin)
        job = result['jobs'][0]
        self.assertEqual(job['state'], 'ready', job)
        self.assertTrue(job['counts']['live'] > 0, job)
        self.assertTrue(job['counts']['movies'] > 0, job)
        self.assertTrue(job['counts']['series'] > 0, job)
        before = server.CATALOG_V3.direct_source(code)
        self.assertEqual(before[1]['base'], NEW)

        # Destino valida o login mas quebra na importação: rollback total.
        @contextlib.contextmanager
        def broken(url):
            host = urlsplit(url).hostname
            if host == 'bad.example.invalid':
                q = parse_qs(urlsplit(url).query)
                if urlsplit(url).path == '/player_api.php' and not q.get('action'):
                    yield io.BytesIO(json.dumps(
                        {'user_info': {'auth': 1, 'status': 'Active'}}).encode())
                    return
                raise ValueError('Fixture import failure')
            with fixture.fake_open(url) as stream:
                yield stream

        server.CATALOG_V3.opener = broken
        server.CATALOG_V3.direct.opener = broken
        status, batch, _ = migrate(bad_id)
        self.assertEqual(status, 202, batch)
        self.assertTrue(server.CATALOG_V3.process_one())
        status, result, _ = self.post(
            path, {'action': 'status', 'group_id': 0, 'jobs': batch['jobs']}, admin)
        self.assertEqual(result['jobs'][0]['state'], 'failed', result)
        self.assertEqual(server.CATALOG_V3.direct_source(code), before)

    def test_unregistered_destination_is_refused(self):
        admin = self.admin()
        self.add_dns(admin, OLD)
        device = self.device_with_list()
        status, data, _ = self.post(
            '/api/admin/dns-migration',
            {'action': 'preview', 'group_id': 0, 'code': device['code'], 'new_id': 999999}, admin)
        self.assertEqual(status, 400, data)

    def test_panel_has_client_migration_flow(self):
        html = admin_v2_page.render()
        for marker in ('Migrar de servidor (DNS)', 'dnsMigrationBody',
                       'bindDnsMigration', "action:'client'", "action:'preview'",
                       "action:'enqueue'", "action:'status'",
                       'mesmo usuário e senha', 'Favoritos e progresso são preservados'):
            self.assertIn(marker, html, marker)
        self.assertIn('validado antes de enfileirar', credits_page.PROVIDER_HTML)


CATALOG = b'''#EXTM3U x-tvg-url="https://old.example.invalid/epg.xml"
#EXTINF:-1 tvg-id="filme1" group-title="Filmes",O filme
https://old.example.invalid/movie/alice/fixture-pass/1.mkv
#EXTINF:-1 group-title="Canais",Canal Um
https://old.example.invalid/live/alice/fixture-pass/2.ts
'''


class PreservationTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def device(self):
        _status, device, _ = self.post('/api/device/register', {})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) + 86400, device['code']))
        return device

    def import_catalog(self, code, scope):
        server.CATALOG_V3.store.import_stream(code, io.BytesIO(CATALOG), scope=scope)
        return server.CATALOG_V3.store.summary(code)['version']

    def test_favorite_and_progress_survive_dns_change_m3u(self):
        device = self.device()
        code = device['code']
        version = self.import_catalog(code, 'https://old.example.invalid:443')
        rows = {r['name']: r for r in
                server.CATALOG_V3.store.page(code, version=version)['items']}
        seq = rows['O filme']['seq']

        status, saved, _ = self.post('/api/device/movie/favorites', {
            'token': device['token'], 'version': version, 'profile': 'principal',
            'action': 'set', 'seq': seq, 'favorite': True})
        self.assertEqual(status, 200, saved)

        rate = lambda *_a: True
        state = profile_cloud.execute(server.connect, server.CATALOG_V3,
                                      device['token'], version, rate)
        account = state['account']
        profile_cloud.execute(server.connect, server.CATALOG_V3, device['token'], version, rate, {
            'version': version, 'account': account, 'changes': [{
                'kind': 'progress', 'profile': 'principal', 'key': '',
                'value': {'position': 61, 'duration': 120}, 'base_updated_at': None,
                'item': {'kind': 'movie', 'seq': seq}}]})

        # Migração: mesmo conteúdo, novo DNS/escopo, revisão nova.
        new_version = self.import_catalog(code, 'https://new.example.invalid:443')
        self.assertNotEqual(new_version, version)

        status, listed, _ = self.post('/api/device/movie/favorites', {
            'token': device['token'], 'version': new_version,
            'profile': 'principal', 'action': 'list'})
        self.assertEqual(status, 200, listed)
        self.assertEqual([e['item']['name'] for e in listed['entries'] if e['favorite']],
                         ['O filme'])
        self.assertEqual(listed['entries'][0]['item']['version'], new_version)

        state = profile_cloud.execute(server.connect, server.CATALOG_V3,
                                      device['token'], new_version, rate)
        progress = [r for r in state['records'] if r['kind'] == 'progress']
        self.assertEqual(len(progress), 1, state)
        self.assertEqual(progress[0]['value']['position'], 61)
        self.assertEqual(progress[0]['item']['name'], 'O filme')
        self.assertEqual(progress[0]['item']['version'], new_version)


class InventoryUnitTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def test_m3u_source_keeps_path_and_query_only_dns_changes(self):
        _status, device, _ = self.post('/api/device/register', {})
        code = device['code']
        server.CATALOG_V3.enqueue(
            code, OLD + '/lista.m3u?username=alice&password=fixture-pass&output=m3u8')
        self.assertTrue(server.CATALOG_V3.process_one())
        rows, unknown = server.CATALOG_V3.client_migration_inventory(code, NEW)
        self.assertEqual(unknown, 0)
        self.assertEqual(len(rows), 1)
        parsed = urlsplit(rows[0]['source'])
        self.assertEqual((parsed.scheme, parsed.hostname, parsed.path),
                         ('https', 'new.example.invalid', '/lista.m3u'))
        self.assertEqual(parse_qs(parsed.query)['username'], ['alice'])
        self.assertEqual(parse_qs(parsed.query)['password'], ['fixture-pass'])
        self.assertEqual(rows[0]['current'], OLD)
        # Validação M3U: destino devolve lista de verdade.
        result = server.CATALOG_V3.validate_migration_destination(
            {'source': rows[0]['source'], 'destination': NEW})
        self.assertTrue(result['validated'])


if __name__ == '__main__':
    unittest.main()
