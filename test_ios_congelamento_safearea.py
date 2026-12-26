import pathlib, unittest
ROOT = pathlib.Path(__file__).parent

class IosCongelamentoSafeArea(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srcs = {n: (ROOT / n).read_text() for n in ('server.py', 'msx_classic.html')}
        cls.mod = (ROOT / 'cinema_fullscreen_osd.py').read_text()
    def both(self, marker):
        for name, src in self.srcs.items():
            self.assertIn(marker, src, name)
    def test_ios_auto_hls_nativo(self):
        self.both("function liveRequestedOutput(override)")
        self.both("return 'm3u8'")
        self.both("liveFormatArgs({seq:i.seq,relay_hls:true},override)")
        self.both("liveFormatArgs({seq:item.seq,relay_hls:true})")
    def test_watchdog_frames_4s_sem_nudge(self):
        self.both('getVideoPlaybackQuality')
        self.both('now-moved>=4000')
        self.both('setInterval(check,1000)')
        self.both('now-healthySince>=10000')
        for src in self.srcs.values():
            self.assertNotIn('nudged', src)
    def test_detach_limpo_e_cachebust(self):
        self.both('engine.unload&&engine.unload()')
        self.both('engine.detachMediaElement&&engine.detachMediaElement()')
        self.both("cacheBust:failureCount>0")
        self.both("'_wv='+Date.now()")
    def test_contadores_fonte_unica(self):
        self.both('lastReason:lastReason')
        self.both('lastReason=reason;failureCount++')
        self.both("managed&&stateNow?Math.min(stateNow.failureCount,3)+'/3'")
        self.both('stateNow&&stateNow.lastReason')
        self.both('var advanced=a._lastTime!=null')
        for src in self.srcs.values():
            self.assertNotIn('Date.now()-recentHealthy>15000', src)
    def test_rota_alternativa_1_falha(self):
        self.both("reason==='STALL'&&failureCount>=1")
        self.both('delete session.choices[selected.key]')
    def test_listas_hls_fallback_e_reserva_ts(self):
        # listas reais: TS em rajadas c/ silencios 3-5.2s; HLS existe
        # (segmentos ~10s) mas pode dar 404 de borda -> TS sem loop
        self.both("requested==='auto'&&/HLS/.test(mediaFormat)")
        self.both('reserve:8')
        self.both('reserve:10')
    def test_safearea_girado_e_duplicado(self):
        for src in list(self.srcs.values()) + [self.mod]:
            self.assertIn('max(54px,calc(20px + env(safe-area-inset-top,0px)))', src)
            self.assertIn('max(34px,calc(20px + env(safe-area-inset-bottom,0px)))', src)
        self.both('#play:has(.player.wvOpening) #playMsg.wvManagedReconnecting')
        # correcoes pos-295 preservadas
        self.both('#wvLiveDiagnostics{z-index:30')
        self.both('#play:has(.player.wvOpening) .wvLivePrograms{visibility:hidden}')

if __name__ == '__main__':
    unittest.main()
