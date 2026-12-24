"""Backend de capas em capacidade máxima (pós-#236).

Achados que estes testes travam:
- aquecimento competia com capa visível nos mesmos 8 slots FIFO;
- cliente desistia em 4-8,5s, servidor podia levar 13s;
- cache RAM expulsava em 256 itens e disco em 256MB;
- pausas fixas somavam 16,3min em 29.274 títulos (páginas de 36);
- ticket/status por capa = 2 transações SQLite por item da página.
"""
import io
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from PIL import Image

import artwork_thumbs as thumbs


def jpeg(w=500, h=750, color=(120, 40, 160)):
    buf = io.BytesIO()
    Image.new('RGB', (w, h), color).save(buf, 'JPEG', quality=90)
    return buf.getvalue()


SCOPE = ('dev', 'owner', 'rev')


def grant_of(cache, name):
    ref = cache.issue('https://img.example.org/%s.jpg' % name, SCOPE)
    assert ref, name
    return cache.grant(ref.removeprefix(thumbs.PREFIX))


class ReservaSlotsTest(unittest.TestCase):
    def test_visivel_nao_espera_aquecimento(self):
        data = jpeg()
        release = threading.Event()
        started = []

        def fetch(url):
            started.append(url.path)
            if 'warm' in url.path:
                release.wait(5)
            return data, 'image/jpeg'

        cache = thumbs.ArtworkThumbs(fetch=fetch)
        warm = [threading.Thread(
            target=lambda i=i: cache.render_status(
                grant_of(cache, 'warm%d' % i), priority='warm'))
            for i in range(thumbs.WARM_SLOTS + 4)]
        for thread in warm:
            thread.start()
        deadline = time.monotonic() + 5
        while cache.metrics()['active']['warm'] < thumbs.WARM_SLOTS:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        # Aquecimento saturado e enfileirado; capa visível entra já.
        while cache.metrics()['waiting']['warm'] < 4:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        began = time.monotonic()
        status, payload = cache.render_status(grant_of(cache, 'tela'))
        self.assertEqual(status, 200)
        self.assertTrue(payload)
        self.assertLess(time.monotonic() - began, 2)
        self.assertLessEqual(cache.metrics()['active']['warm'],
                             thumbs.WARM_SLOTS)
        release.set()
        for thread in warm:
            thread.join(5)
        metrics = cache.metrics()
        self.assertEqual(metrics['warm_ok'], thumbs.WARM_SLOTS + 4)
        self.assertEqual(metrics['visible_ok'], 1)
        self.assertEqual(metrics['slots']['visible_reserved'],
                         thumbs.TOTAL_SLOTS - thumbs.WARM_SLOTS)

    def test_carga_mista_todas_com_retry_e_metricas(self):
        data = jpeg()

        def fetch(_url):
            time.sleep(0.02)
            return data, 'image/jpeg'

        cache = thumbs.ArtworkThumbs(fetch=fetch)
        jobs = []
        for i in range(240):
            lane = 'warm' if i % 2 else 'visible'
            jobs.append((grant_of(cache, 'carga%d' % i), lane))
        results = {}
        began = time.monotonic()

        def work(index, grant, lane):
            results[index] = cache.render_status(grant, priority=lane)[0]

        threads = [threading.Thread(target=work, args=(i, g, lane))
                   for i, (g, lane) in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # 503 de admissão/fila nunca é capa perdida: retry recupera
        # (em paralelo, como o backoff do cliente).
        for _round in range(6):
            retry = [threading.Thread(target=work, args=(i, grant, lane))
                     for i, (grant, lane) in enumerate(jobs)
                     if results[i] != 200]
            if not retry:
                break
            for thread in retry:
                thread.start()
            for thread in retry:
                thread.join()
        elapsed = time.monotonic() - began
        self.assertEqual(list(results.values()).count(200), 240, results)
        metrics = cache.metrics()
        print('\n[carga capas] 240 capas mistas em %.2fs; métricas=%s'
              % (elapsed, metrics))
        self.assertEqual(metrics['visible_ok'] + metrics['warm_ok'], 240)
        self.assertEqual(metrics['status'].get(200), 240)
        self.assertGreater(metrics['ram_items'], 200)


class CacheTest(unittest.TestCase):
    def test_ram_segura_mais_que_256_capas(self):
        data = jpeg()
        cache = thumbs.ArtworkThumbs(fetch=lambda _u: (data, 'image/jpeg'))
        for i in range(300):
            status, _ = cache.render_status(grant_of(cache, 'ram%d' % i))
            self.assertEqual(status, 200)
        metrics = cache.metrics()
        self.assertEqual(metrics['ram_items'], 300)
        self.assertEqual(metrics['evictions'], 0)
        self.assertGreaterEqual(metrics['ram_limit_bytes'], 64 * 1024 * 1024)

    def test_tickets_e_status_em_lote_uma_transacao(self):
        data = jpeg()
        with TemporaryDirectory() as folder:
            cache = thumbs.ArtworkThumbs(
                fetch=lambda _u: (data, 'image/jpeg'),
                persistent_path=Path(folder) / 'art.sqlite',
                stamp=lambda _scope: 'stamp')
            self.assertIsNotNone(cache.disk)
            rows = [{'kind': 'movie',
                     'logo': 'https://img.example.org/lote%d.jpg' % i,
                     'backdrop': 'https://img.example.org/fundo%d.jpg' % i}
                    for i in range(100)]
            connects = [0]
            original = cache.disk.connect

            def counting():
                connects[0] += 1
                return original()

            cache.disk.connect = counting
            prepared = cache.prepare_page(rows, SCOPE)
            self.assertEqual(prepared, 200)
            # Página inteira (100 pôsteres + 100 backdrops) em poucas
            # conexões, não 200 transações.
            self.assertLessEqual(connects[0], 3, connects)
            ref = cache.issue(rows[0]['logo'], SCOPE, movie_poster=True)
            self.assertTrue(ref.startswith(thumbs.PREFIX))
            self.assertEqual(
                cache.issue(rows[0]['logo'], SCOPE, movie_poster=True), ref)
            grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
            self.assertEqual(cache.render_status(grant)[0], 200)
            from urllib.parse import urlsplit
            self.assertEqual(cache.source_status(
                urlsplit(rows[0]['logo']), SCOPE, movie_poster=True), 200)
            metrics = cache.metrics()
            self.assertEqual(metrics['batch_pages'], 1)
            self.assertGreaterEqual(metrics['batch_tickets'], 200)
            self.assertEqual(metrics['disk_items'], 200)

    def test_limites_disco_e_pagina_100(self):
        self.assertGreaterEqual(thumbs.artwork_disk_limit(),
                                1024 * 1024 * 1024)
        for name in ('catalog_store.py', 'xtream_direct.py'):
            src = Path(name).read_text(encoding='utf-8')
            self.assertIn('min(100,int(limit))', src, name)
            self.assertNotIn('min(96,int(limit))', src, name)


class TimeoutEOrdemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.html = server.ASSETS['msx-tv.html']

    def test_timeout_alinhado_cliente_servidor(self):
        self.assertEqual(thumbs.RENDER_BUDGET, 12.0)
        self.assertEqual(thumbs.CLIENT_TICKET_WAIT_MS, 14000)
        self.assertGreater(thumbs.CLIENT_TICKET_WAIT_MS / 1000,
                           thumbs.RENDER_BUDGET)
        self.assertNotIn('8500', self.html)
        self.assertNotIn('7900', self.html)
        self.assertIn('13500', self.html)
        self.assertIn('X-WV-Artwork-Lane', self.html)

    def test_aquecedor_ordem_pagina_e_pausa_adaptativa(self):
        import cinema_capas_todas as capas
        runtime = capas.RUNTIME
        self.assertLess(runtime.index('warmTop10'),
                        runtime.index('warmCategories'))
        self.assertLess(runtime.index('warmCategories(state.movie)'),
                        runtime.index('step(state.movie)'))
        self.assertEqual(runtime.count('limit:100'), 3)
        self.assertNotIn('limit:36', runtime)
        self.assertNotIn('wait(1200)', runtime)
        self.assertIn('pagePause', runtime)
        # Pausa fixa antiga: 29.274/36 páginas x 1,2s = 16,3min.
        old_pause_min = (29274 / 36 * 1.2) / 60
        self.assertAlmostEqual(old_pause_min, 16.3, places=1)
        # Nova: 293 páginas, pausa saudável <=500ms (teto do código).
        self.assertLess(293 * 0.5 / 60, 2.5)

    def test_qualidade_inteira_sem_ficticia(self):
        self.assertEqual(thumbs.POSTER_SIZE, (480, 720))
        self.assertIn('object-fit:contain!important', self.html)
        self.assertIn("'w500'", self.html)


if __name__ == '__main__':
    unittest.main()
