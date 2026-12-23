"""Frente C: fatais de servidor/boot e catálogo (regressão)."""
import contextlib
import inspect
import io
import json
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs
from catalog_store import CatalogStore, classify, iter_m3u
from xtream_index import iter_objects
from test_xtream_sync import Fixture
from xtream_sync import queued_refresh_source
import server


def m3u(rows):
    lines = ['#EXTM3U']
    for name, url in rows:
        lines += [f'#EXTINF:-1 group-title="Filmes",{name}', url]
    return ('\n'.join(lines) + '\n').encode()


class BootFatalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'catalog.db'

    def test_corrupted_or_rotated_sources_do_not_crash_boot(self):
        jobs = CatalogJobs(self.path)
        with jobs.store.connect() as db:
            db.execute("INSERT INTO import_jobs VALUES ('j1','owner','enc:v1:lixo','queued',0,'',1,1)")
            db.execute("INSERT INTO direct_playlists VALUES ('owner','rev1','enc:v1:lixo')")
            db.execute("INSERT INTO m3u_refresh_sources VALUES ('owner2','rev2','enc:v1:lixo')")
        reopened = CatalogJobs(self.path)  # chave rotacionada/corrompida: sem crash-loop
        self.assertGreaterEqual(reopened.quarantined_sources, 3)
        with reopened.store.connect() as db:
            self.assertEqual(db.execute("SELECT state,source FROM import_jobs WHERE id='j1'").fetchone()[:], ('failed', ''))
            self.assertIsNone(db.execute("SELECT 1 FROM m3u_refresh_sources WHERE owner='owner2'").fetchone())
            # Catálogo publicado não é apagado: linha direta preservada p/ diagnóstico/reparo.
            self.assertIsNotNone(db.execute("SELECT 1 FROM direct_playlists WHERE owner='owner'").fetchone())

    def test_legacy_duplicate_pending_jobs_deduped_before_unique_index(self):
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TABLE import_jobs (id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                source TEXT NOT NULL, state TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, updated INTEGER NOT NULL)""")
            db.execute("INSERT INTO import_jobs VALUES ('a','owner','','queued',0,'',1,1)")
            db.execute("INSERT INTO import_jobs VALUES ('b','owner','','running',0,'',2,2)")
        jobs = CatalogJobs(self.path)
        with jobs.store.connect() as db:
            pending = db.execute("SELECT id FROM import_jobs WHERE owner='owner' AND state IN ('queued','running')").fetchall()
            self.assertEqual(len(pending), 1)
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='index' AND name='one_pending_per_owner'").fetchone())

    def test_legacy_duplicate_pending_reseller_email_deduped(self):
        db_path = Path(self.tmp.name) / 'account.db'
        with sqlite3.connect(db_path) as db:
            db.execute("""CREATE TABLE reseller_requests (id INTEGER PRIMARY KEY, parent_id INTEGER,
                name TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE, phone TEXT NOT NULL,
                salt TEXT NOT NULL, password_hash TEXT NOT NULL, annual INTEGER NOT NULL,
                monthly INTEGER NOT NULL, created_at INTEGER NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','rejected')),
                decided_at INTEGER, decided_by TEXT, group_id INTEGER)""")
            for i in (1, 2):
                db.execute("INSERT INTO reseller_requests VALUES (?,?, 'N','a@b.c','1','s','h',0,1,?,'pending',NULL,NULL,NULL)", (i, None, i))
        with patch.object(server, 'DB', db_path):
            server.init()
            with server.connect() as c:
                self.assertEqual(c.execute(
                    "SELECT count(*) FROM reseller_requests WHERE state='pending'").fetchone()[0], 1)

    def test_health_is_truthful_and_boot_gate(self):
        original = dict(server.BOOT_STATE)
        self.addCleanup(server.BOOT_STATE.update, original)
        server.BOOT_STATE.update(state='starting', stage='catalog_schema')
        status, payload = server.health_payload()
        self.assertEqual(status, 503)
        self.assertFalse(payload['ok'])
        self.assertIsNotNone(server.boot_gate('/api/admin/devices'))
        self.assertIsNone(server.boot_gate('/health'))
        server.BOOT_STATE.update(state='failed', stage='catalog_schema')
        self.assertEqual(server.health_payload()[0], 503)
        # Banco de contas corrompido não pode virar ok=True.
        bad = Path(self.tmp.name) / 'bad.db'
        bad.write_bytes(b'not sqlite at all' * 64)
        server.BOOT_STATE.update(state='ready', stage='ready')
        with patch.object(server, 'DB', bad), patch.object(server, 'CATALOG_V3', None):
            self.assertEqual(server.health_payload()[0], 503)

    def test_boot_failure_is_contained_not_crash_loop(self):
        original = dict(server.BOOT_STATE)
        self.addCleanup(server.BOOT_STATE.update, original)
        with patch.object(server, 'init', side_effect=RuntimeError('boom')):
            self.assertFalse(server.boot_sequence())
        self.assertEqual(server.BOOT_STATE['state'], 'failed')

    def test_post_import_maintenance_is_bounded_by_default(self):
        default = inspect.signature(CatalogStore.collect_inactive).parameters['max_batches'].default
        self.assertIsNotNone(default)
        source = Path('catalog_jobs.py').read_text()
        self.assertNotIn('collect_inactive()', source)

    def test_panel_scope_does_not_load_playlists_into_ram(self):
        db_path = Path(self.tmp.name) / 'account.db'
        with patch.object(server, 'DB', db_path):
            server.init()
            big = json.dumps([{'name': 'x' * 1000}] * 200)
            with server.connect() as c:
                c.execute("INSERT INTO devices(code,tokenhash,name,expires,blocked,playlist,seen) VALUES ('dev','h','',0,0,?,0)", (big,))
                _config, devices = server.migration_scope(c, {'role': 'admin'}, 0) \
                    if server.CATALOG_V3 else (None, None)
            if devices is not None:
                self.assertNotIn('playlist', devices['dev'])
                self.assertTrue(devices['dev']['has_legacy_playlist'])
        source = inspect.getsource(server.migration_scope)
        self.assertNotIn('d.playlist,', source)
        self.assertNotIn('d.playlist FROM', source)

    def test_slowloris_header_drip_has_total_deadline(self):
        http = server.BoundedHTTPServer(('127.0.0.1', 0), server.Handler, max_connections=2)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (http.shutdown(), http.server_close()))
        with patch.object(server.Handler, 'HEADER_DEADLINE', 0.7):
            started = time.monotonic()
            with socket.create_connection(('127.0.0.1', http.server_port), timeout=3) as sock:
                sock.settimeout(3)
                try:
                    for byte in b'GET /health HTTP/1.1\r\nHost: x\r\n':
                        sock.sendall(bytes([byte]))
                        time.sleep(0.15)
                        if sock.recv(4096, socket.MSG_DONTWAIT):
                            break
                except OSError:
                    pass
                # Servidor encerra a conexão lenta perto do deadline total,
                # não 20s de inatividade por byte.
                sock.settimeout(2)
                try:
                    while sock.recv(4096):
                        pass
                except OSError:
                    pass
            self.assertLess(time.monotonic() - started, 3.5)


class CatalogFatalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'catalog.db'

    def test_latin1_and_utf16_m3u_import(self):
        text = '#EXTM3U\n#EXTINF:-1 group-title="Ação",Coração Valente\nhttps://example.invalid/movie/1.mp4\n'
        for encoding in ('latin-1', 'utf-16', 'utf-16-be'):
            with self.subTest(encoding=encoding):
                rows = list(iter_m3u(io.BytesIO(text.encode(encoding))))
                self.assertEqual(rows[0][3], 'Coração Valente')
        # UTF-16 sem BOM (LE) também.
        rows = list(iter_m3u(io.BytesIO(text.encode('utf-16-le'))))
        self.assertEqual(rows[0][3], 'Coração Valente')

    def test_latin1_and_utf16_xtream_json(self):
        body = '[{"stream_id":1,"name":"Coração"}]'
        for encoding in ('latin-1', 'utf-16'):
            with self.subTest(encoding=encoding):
                rows = list(iter_objects(io.BytesIO(body.encode(encoding)), 100000, 10000))
                self.assertEqual(rows[0]['name'], 'Coração')

    def test_one_invalid_m3u_item_does_not_kill_catalog(self):
        rows = [(f'Filme {i}', f'https://example.invalid/movie/{i}.mp4') for i in range(50)]
        data = m3u(rows) + b'#EXTINF:-1,Quebrado\nfile:///tmp/x\n'
        self.assertEqual(len(list(iter_m3u(io.BytesIO(data)))), 50)

    def test_vod_structural_evidence_not_classified_live(self):
        cases = [
            ('Filmes', 'Obra', 'https://example.invalid/vod/u/p/1.ts', 'movie'),
            ('Filmes', 'Obra', 'https://example.invalid/arquivo/1.mov', 'movie'),
            ('Filmes', 'Obra', 'https://example.invalid/arquivo/1.webm', 'movie'),
            ('Séries', 'Obra S01E01', 'https://example.invalid/arquivo/1.m4v', 'series'),
        ]
        for group, name, url, kind in cases:
            self.assertEqual(classify(group, name, url), kind, url)
        # Duração positiva / tvg-type são evidência estrutural de VOD.
        data = (b'#EXTM3U\n#EXTINF:5400 group-title="Cat\xc3\xa1logo",Longa\n'
                b'https://example.invalid/play/9.ts\n'
                b'#EXTINF:-1 tvg-type="movie" group-title="Cat\xc3\xa1logo",Outro\n'
                b'https://example.invalid/play/10.ts\n')
        self.assertEqual([r[1] for r in iter_m3u(io.BytesIO(data))], ['movie', 'movie'])

    def _xtream_jobs(self, provider):
        return CatalogJobs(self.path, opener=provider.open, complete_xtream=True)

    def _sync(self, jobs, url):
        job = jobs.enqueue('owner', url)
        with patch('xtream_sync.sync_request_gap', return_value=0):
            self.assertTrue(jobs.process_one())
        return jobs.status('owner', job['id'], progress_detail=True)

    def test_xtream_empty_or_shrink_preserves_good_catalog(self):
        provider = Fixture()
        # Catálogo bom: 60 filmes.
        provider.answers[('get_vod_categories', '')] = [
            {'category_id': '1', 'category_name': 'Cinema', 'stream_count': 60}]
        provider.answers[('get_vod_streams', '')] = [
            {'stream_id': i, 'category_id': '1', 'name': f'Filme {i}'} for i in range(1, 61)]
        provider.answers[('get_vod_streams', '1')] = provider.answers[('get_vod_streams', '')]
        url = queued_refresh_source(provider.source)
        jobs = self._xtream_jobs(provider)
        status = self._sync(jobs, url)
        self.assertTrue(status['ready'], status)
        good_revision = jobs.direct_source('owner')[0]
        # Provedor passa a responder vazio (glitch): não apaga o bom.
        for categories, items, _key in [('get_live_categories', 'get_live_streams', ''),
                                        ('get_vod_categories', 'get_vod_streams', ''),
                                        ('get_series_categories', 'get_series', '')]:
            provider.answers[(categories, '')] = []
            provider.answers[(items, '')] = []
        # get.php (fallback M3U) também vazio neste fixture via player_api;
        # o opener do Fixture só conhece player_api, então o fallback falha
        # e o catálogo anterior tem de continuar publicado.
        status = self._sync(jobs, url)
        self.assertFalse(status['ready'], status)
        self.assertEqual(jobs.direct_source('owner')[0], good_revision)

    def test_xtream_one_invalid_item_skipped_not_fatal(self):
        provider = Fixture()
        rows = [{'stream_id': i, 'category_id': '1', 'name': f'Filme {i}'} for i in range(1, 41)]
        rows.append({'stream_id': '!!', 'category_id': '1', 'name': 'Quebrado'})
        provider.answers[('get_vod_categories', '')] = [
            {'category_id': '1', 'category_name': 'Cinema', 'stream_count': 41}]
        provider.answers[('get_vod_streams', '')] = rows
        provider.answers[('get_vod_streams', '1')] = rows
        jobs = self._xtream_jobs(provider)
        status = self._sync(jobs, queued_refresh_source(provider.source))
        self.assertTrue(status['ready'], status)
        self.assertEqual(status['counts']['movies'], 40)

    def test_search_has_deadline(self):
        store = CatalogStore(self.path)
        store.import_stream('owner', io.BytesIO(m3u(
            [(f'Filme {i}', f'https://example.invalid/movie/{i}.mp4') for i in range(200)])))
        with patch('catalog_store.SEARCH_DEADLINE', 0.0):
            with self.assertRaises(ValueError):
                store.page('owner', query='filme')

    def test_xtream_series_browse_does_not_hold_all_members(self):
        # Inspeção estrutural + comportamento: agrupar sem lista de membros.
        source = Path('xtream_index.py').read_text()
        self.assertNotIn("'members':[]", source)
        self.assertNotIn("entry['members']", source)


if __name__ == '__main__':
    unittest.main()
