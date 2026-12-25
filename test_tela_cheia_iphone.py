"""Tela cheia iPhone: sem faixa da barra de status cortando o OSD.

Video de Kauan (2026-12-25): Ao Vivo em tela cheia horizontal com
barra de notificacoes visivel numa faixa preta e home indicator
sobre a reproducao. iOS web/PWA nao esconde a barra fora do player
nativo (que perderia guia/OSD); o caminho e fundo preto continuo,
geometria pela area visivel real (dvh/visualViewport, nao 100vh)
e OSD fora da safe-area nos dois caminhos (overlay girado e
paisagem real, eixos trocados no girado).
"""
import unittest

import brand_assets
import cinema_fullscreen_osd


class TelaCheiaIphoneTests(unittest.TestCase):
    def test_overlay_uses_visible_viewport_not_100vh(self):
        style = cinema_fullscreen_osd.STYLE
        self.assertIn('width:var(--wvFsW,100dvh)', style)
        self.assertIn('height:var(--wvFsH,100dvw)', style)
        self.assertIn('height:100dvh', style)
        runtime = cinema_fullscreen_osd.RUNTIME
        self.assertIn('visualViewport', runtime)
        self.assertIn("setProperty('--wvFsW'", runtime)
        self.assertIn("setProperty('--wvFsH'", runtime)

    def test_osd_respects_safe_area_both_paths(self):
        style = cinema_fullscreen_osd.STYLE
        # Paisagem real: insets fisicos.
        self.assertIn(
            'padding-top:calc(12px + env(safe-area-inset-top,0px))',
            style)
        self.assertIn(
            'padding-bottom:calc(10px + env(safe-area-inset-bottom,0px))',
            style)
        # Overlay girado: esquerda local = topo fisico (status/notch).
        self.assertIn(
            '#play.wvFsLandscape .wvLiveFullHead', style)
        self.assertIn(
            'padding-left:calc(20px + env(safe-area-inset-top,0px))',
            style)
        self.assertIn(
            'padding-right:calc(20px + env(safe-area-inset-bottom,0px))',
            style)

    def test_continuous_black_background(self):
        style = cinema_fullscreen_osd.STYLE
        self.assertIn('body.wvPhoneDevice.wvFsActive{overflow:hidden;'
                      'background:#000', style)
        self.assertIn('overscroll-behavior:none', style)

    def test_ios_native_metas_present(self):
        head = brand_assets.APP_HEAD
        self.assertIn('apple-mobile-web-app-capable', head)
        self.assertIn(
            'apple-mobile-web-app-status-bar-style" '
            'content="black-translucent"', head)
        self.assertIn('/tv/manifest.webmanifest', head)

    def test_manifest_prefers_fullscreen(self):
        with open('server.py', encoding='utf-8') as fh:
            server = fh.read()
        self.assertIn(
            "'display_override':['fullscreen','standalone','minimal-ui']",
            server)


if __name__ == '__main__':
    unittest.main()
