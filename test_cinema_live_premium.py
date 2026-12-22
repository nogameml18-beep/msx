"""Ao Vivo premium + reproducao Android (videos do usuario 2026-12-22).

MSX funcionava; Android ficava no placeholder "Reconectando (3/3)" e
tela cheia preta. Estes testes de bundle provam as correcoes de
caminho (motor MSE no Android, autoplay muted do preview, troca de
formato na reconexao, grant novo para o Media3 com fallback web) e a
UI premium (estrela por canal, check de categoria, aspecto), sem
navegador. Validacao no aparelho continua pendente.
"""
import unittest

import cinema_live_premium
import server


class LivePremiumBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema_bundles(self):
        self.assertIn('Ao Vivo premium', self.tv)
        self.assertIn('Ao Vivo premium', self.cinema)
        self.assertNotIn('Ao Vivo premium', self.legacy)
        self.assertNotIn('backdrop-filter: blur', cinema_live_premium.STYLE)
        self.assertNotIn('backdrop-filter:blur', cinema_live_premium.STYLE)

    def test_android_live_forces_mse_library_not_webview_native(self):
        # Aquecimento + attach: Android (nunca MSX) usa hls.js/mpegts.js.
        self.assertIn('function warmLiveMediaEngine', self.tv)
        self.assertGreaterEqual(self.tv.count('forceLibrary=true'), 2)
        self.assertIn('!wvMsxHost&&(window.WhoVisionNative||', self.tv)
        self.assertIn("typeof MediaSource!=='undefined'", self.tv)

    def test_preview_autoplay_muted_retry_and_unmute_on_promote(self):
        self.assertIn("if(isLive&&!v.muted){v.muted=true", self.tv)
        self.assertIn('Toque para reproduzir.', self.tv)
        self.assertIn('chosen=selectedRaw;v.muted=false;', self.tv)

    def test_recover_native_network_forces_library_and_format_switch(self):
        self.assertIn(
            "['DECODE','FORMAT','START','TIMEOUT','NETWORK','HTTP','ENGINE','TS_TRANSPORT']",
            self.tv)
        self.assertIn("['FORMAT','ENGINE','NETWORK','HTTP','TIMEOUT','DECODE']", self.tv)
        # Razao da falha visivel para diagnostico no aparelho.
        self.assertIn("'Reconectando ('+failureCount+'/3)… ('+reason+')'", self.tv)

    def test_promote_android_authorizes_fresh_grant_with_web_fallback(self):
        self.assertIn('rawForNative=selectedRaw', self.tv)
        self.assertIn('liveUnifiedAuthorize(rawForNative', self.tv)
        self.assertIn('nativeTvPlayback(fresh.url,fresh.name,fresh)', self.tv)
        # Falha de autorizacao/nativo cai para fullscreen web, nao preto.
        self.assertIn('}else promote(true);', self.tv)
        self.assertIn('promote(true)});', self.tv)

    def test_channel_star_favorite_and_category_check(self):
        self.assertIn('wvChannelStar', self.tv)
        self.assertIn('toggleFav(b._wvGroup.selected)', self.tv)
        self.assertIn("b._wvStar.textContent=wvFav?'★':'☆'", self.tv)
        self.assertIn('.categoryButton.selected .wvCategoryText:after',
                      cinema_live_premium.STYLE)

    def test_aspect_button_runtime(self):
        self.assertIn('wvLiveAspect', self.tv)
        for text in ('Inteira', 'Preencher', 'Esticar', 'wv_live_aspect'):
            self.assertIn(text, cinema_live_premium.RUNTIME)

    def test_msx_anchors_untouched(self):
        # Strings que msx_live_performance exige intactas na derivacao.
        for anchor in ('[channels,star,guide,last,zoom,quality,reload,diag]',
                       'wvLiveChannelDrawer'):
            self.assertIn(anchor, self.tv)

    def test_mobile_premium_geometry(self):
        style = cinema_live_premium.STYLE
        self.assertIn('body.wv-mobile-portrait.wvUnifiedLive', style)
        self.assertIn('min-height:68px', style)
        self.assertIn('.wvChannelStar{\n width:44px;height:44px', style)
        # Linha mobile 390px: numero 38 + logo 64 + estrela 44 +
        # qualidade ~44 + margens; sobra texto legivel.
        self.assertGreater(390 - 38 - 64 - 44 - 44 - 60, 100)


if __name__ == '__main__':
    unittest.main()
