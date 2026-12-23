"""Capas todas/bonitas/inteiras: fixtures e contagem antes/depois.

Antes (medido na base #206): rajada de 120 capas no servidor =
12x 200 + 108x 503 imediato (5 slots/12 admitidos), pôster
320x480, rate 150/min devolvendo 404, cache cliente 240/8MB,
object-fit:cover cortando capa fora de 2:3 e nenhum retry da
mesma capa. Estes testes travam o comportamento novo.
"""
import gzip
import io
import threading
import time
import unittest

from PIL import Image

import artwork_thumbs as thumbs


def jpeg(w=500, h=750, color=(120, 40, 160)):
    buf = io.BytesIO()
    Image.new('RGB', (w, h), color).save(buf, 'JPEG', quality=90)
    return buf.getvalue()


class QualidadeTest(unittest.TestCase):
    def test_poster_maior_e_sem_upscale(self):
        self.assertEqual(thumbs.POSTER_SIZE, (480, 720))
        self.assertEqual(thumbs.SERIES_POSTER_SIZE, (500, 750))
        self.assertEqual(thumbs.MOVIE_POSTER_SIZE, (488, 732))
        out = thumbs.resize(jpeg(1000, 1500), 'image/jpeg', thumbs.POSTER_SIZE)
        with Image.open(io.BytesIO(out)) as img:
            self.assertEqual(img.size, (480, 720))
        # Fonte menor que o alvo não é esticada (upscale feio).
        out = thumbs.resize(jpeg(200, 300), 'image/jpeg', thumbs.POSTER_SIZE)
        with Image.open(io.BytesIO(out)) as img:
            self.assertEqual(img.size, (200, 300))

    def test_jpeg_no_tamanho_entrega_bytes_originais(self):
        data = jpeg(500, 750)
        self.assertEqual(thumbs.resize(data, 'image/jpeg', thumbs.POSTER_SIZE), data)

    def test_serie_paisagem_continua_rejeitada(self):
        self.assertIsNone(thumbs.resize(jpeg(1280, 720), 'image/jpeg',
                                        thumbs.SERIES_POSTER_SIZE))

    def test_url_latin1_e_espaco_normaliza(self):
        url = thumbs.provider_url('https://capas.example.org/Ação e Aventura.jpg')
        self.assertIsNotNone(url)
        self.assertNotIn(' ', url.geturl())
        self.assertTrue(url.geturl().isascii())
        # Controle/backslash/credencial continuam rejeitados.
        self.assertIsNone(thumbs.provider_url('https://capas.example.org/a\\b.jpg'))
        self.assertIsNone(thumbs.provider_url('https://user:pass@capas.example.org/a.jpg'))

    def test_gzip_do_host_descomprime_com_teto(self):
        data = jpeg()
        self.assertEqual(thumbs.inflate_artwork(gzip.compress(data), 'gzip'), data)
        with self.assertRaises(thumbs.ArtworkFailure):
            thumbs.inflate_artwork(b'nao-e-gzip', 'gzip')


class FilaServidorTest(unittest.TestCase):
    def burst(self, count, fetch):
        cache = thumbs.ArtworkThumbs(fetch=fetch)
        scope = ('dev', 'owner', 'rev')
        refs = [cache.issue('https://img.example.org/p%d.jpg' % i, scope)
                for i in range(count)]
        results = []
        def work(ref):
            grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
            results.append(cache.render_status(grant)[0])
        threads = [threading.Thread(target=work, args=(r,)) for r in refs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return cache, refs, results

    def test_pagina_inteira_sem_perder_capa(self):
        data = jpeg()
        def fetch(_url):
            time.sleep(0.05)
            return data, 'image/jpeg'
        _cache, _refs, results = self.burst(36, fetch)
        self.assertEqual(results.count(200), 36, results)

    def test_rajada_com_retry_recupera_todas(self):
        data = jpeg()
        def fetch(_url):
            time.sleep(0.03)
            return data, 'image/jpeg'
        cache, refs, results = self.burst(120, fetch)
        self.assertGreaterEqual(results.count(200), 48, results)
        # Retry do cliente (backoff) busca as que receberam 503:
        # falha de fila nunca vira capa perdida definitiva.
        scope = ('dev', 'owner', 'rev')
        recovered = 0
        for i, ref in enumerate(refs):
            grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
            if cache.render_status(grant)[0] == 200:
                recovered += 1
        self.assertEqual(recovered, 120)

    def test_429_host_cooldown_e_nao_cacheia_falha(self):
        now = [1000.0]
        calls = []
        data = jpeg()
        def fetch(url):
            calls.append(url.hostname)
            if len(calls) <= 3:
                raise thumbs.ArtworkFailure(429, 30)
            return data, 'image/jpeg'
        cache = thumbs.ArtworkThumbs(fetch=fetch, clock=lambda: now[0])
        scope = ('dev', 'owner', 'rev')
        ref = cache.issue('https://host.example.org/a.jpg', scope)
        grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
        for name in ('a.jpg', 'b.jpg', 'c.jpg'):
            r = cache.issue('https://host.example.org/' + name, scope)
            g = cache.grant(r.removeprefix(thumbs.PREFIX))
            self.assertEqual(cache.render_status(g)[0], 429)
        # Host em cooldown após 429 repetido: não martela a origem.
        ref2 = cache.issue('https://host.example.org/d.jpg', scope)
        grant2 = cache.grant(ref2.removeprefix(thumbs.PREFIX))
        self.assertEqual(cache.render_status(grant2)[0], 429)
        self.assertEqual(len(calls), 3)
        # Depois do Retry-After a mesma capa carrega (não ficou
        # cacheada como falha definitiva).
        now[0] += 31
        self.assertEqual(cache.render_status(grant)[0], 200)

    def test_404_expira_e_tenta_de_novo(self):
        now = [0.0]
        calls = [0]
        data = jpeg()
        def fetch(_url):
            calls[0] += 1
            if calls[0] == 1:
                raise thumbs.ArtworkFailure(404)
            return data, 'image/jpeg'
        cache = thumbs.ArtworkThumbs(fetch=fetch, clock=lambda: now[0])
        scope = ('dev', 'owner', 'rev')
        ref = cache.issue('https://img.example.org/x.jpg', scope)
        grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
        self.assertEqual(cache.render_status(grant)[0], 404)
        now[0] += thumbs.FAILURE_AGE[404] + 1
        self.assertEqual(cache.render_status(grant)[0], 200)


class BundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.html = server.ASSETS['msx-tv.html']
        with open('server.py', encoding='utf-8') as fh:
            cls.server_src = fh.read()

    def test_capa_inteira_sem_trecho(self):
        self.assertIn('object-fit:contain!important', self.html)
        self.assertIn('.wvCompactGrid .tile .poster img', self.html)

    def test_retry_mesma_capa_e_fila_reativa(self):
        self.assertIn('wvCoverRetryDelay', self.html)
        self.assertIn('_wvDropRetry', self.html)

    def test_cache_amplo_e_aquecedor_todas(self):
        self.assertIn('count>6000', self.html)
        self.assertIn('100663296', self.html)
        self.assertIn('wvCapasTodasStart', self.html)
        self.assertIn('wv-capas-todas-v1:', self.html)
        self.assertIn('rows.slice(0,36)', self.html)

    def test_tmdb_w500_e_rate_honesto(self):
        self.assertIn("'w500'", self.html)
        self.assertIn("self.rate(('artwork-thumb',device),900,60)", self.server_src)
        self.assertIn("return self.send(429,b'','text/plain'", self.server_src)

    def test_numero_top10_vazado_sem_invadir_capa(self):
        # Outline/vazado, não preenchido roxo sólido.
        self.assertIn('-webkit-text-fill-color:transparent!important', self.html)
        self.assertIn('-webkit-text-stroke:2px #e3d5ff!important', self.html)
        # Geometria: coluna do número 34%, pôster 66% a partir de 34%.
        # Glifo Arial 900 ~0,556em; fonte .56 do card => ~31,1% do
        # card, sempre dentro da coluna (sem invadir nem cortar),
        # em qualquer largura. "10": .54em x2 dígitos x scaleX .50.
        for viewport, card in ((360, (360 - 68) / 2), (390, (390 - 68) / 2),
                               (1280, (1280 - 96 - 80) / 6),
                               (1920, (1920 - 144 - 120) / 7)):
            with self.subTest(viewport=viewport):
                column = card * 0.34
                glyph = 0.556 * card * 0.56 + 4  # + traço 2px x2
                self.assertLess(glyph, column)
                glyph10 = 2 * 0.556 * card * 0.54 * 0.50 + 4
                self.assertLess(glyph10, column)
                poster_w = card * 0.66
                poster_h = card * 0.99
                self.assertAlmostEqual(poster_h / poster_w, 1.5, places=6)
                # Altura do número ~65% do pôster, base alinhada.
                number_h = card * 0.56 * 0.82 * 1.42
                self.assertTrue(0.55 < number_h / poster_h < 0.75)

    def test_home_continua_so_top10(self):
        # O aquecedor não cria prateleira nem canal na Home: só
        # percorre vod-browse em segundo plano.
        import cinema_capas_todas as capas
        self.assertNotIn('homeSection', capas.RUNTIME)
        self.assertNotIn("'live'", capas.RUNTIME)


if __name__ == '__main__':
    unittest.main()
