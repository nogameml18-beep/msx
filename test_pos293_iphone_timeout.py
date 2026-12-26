"""Regressao pos-#293: canal nao abre (WV-TIME, buffer 0, Reconectando preso)."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).parent

class Pos293Tests(unittest.TestCase):
    def test_stash_e_worker_ios(self):
        for name in ("server.py", "msx_classic.html"):
            src = (ROOT / name).read_text()
            # stash gigante segurava o primeiro dado ate encher (buffer 0.0s)
            self.assertIn("stashInitialSize:512*1024", src, name)
            self.assertIn("stashInitialSize:768*1024", src, name)
            self.assertNotIn("stashInitialSize:2048*1024", src, name)
            self.assertNotIn("stashInitialSize:4096*1024", src, name)
            # worker de transmux fora do iOS/ManagedMediaSource
            self.assertIn("function wvTsWorkerAllowed()", src, name)
            self.assertIn("enableWorker:wvTsWorkerAllowed()", src, name)
            self.assertNotIn("enableWorker:typeof Worker==='function'", src, name)

    def test_fallback_automatico_timeout(self):
        for name in ("server.py", "msx_classic.html"):
            src = (ROOT / name).read_text()
            # TIMEOUT/NETWORK antes do 1o quadro cai no remux HLS nativo
            self.assertIn("!metric.openMs&&['FORMAT','DECODE','ENGINE','TIMEOUT','NETWORK']", src, name)
            # deadline inicial curto, extensao so com progresso real
            self.assertIn("isLive?Math.min(opening&&opening.startupLimit||8000,6500)", src, name)
            self.assertIn("metric._wvStartupExtended", src, name)
            # recover troca formato sozinho, sem exigir buffer manual
            self.assertIn("mediaFormat==='mpegts.js'&&(['TIMEOUT','NETWORK'].indexOf(reason)>=0||(reason==='STALL'&&failureCount>=1)))formatOverride='m3u8'", src, name)
            self.assertIn("troca de motor automaticamente", src, name)
            self.assertNotIn("use o buffer estável", src, name)

    def test_rebuffer_cooldown_contagem_epg_ghosting(self):
        for name in ("server.py", "msx_classic.html"):
            src = (ROOT / name).read_text()
            self.assertIn("Date.now()-(metric._wvRebufferAt||0)>20000", src, name)
            self.assertIn("epgSettled=true;paintSchedule()\n  })", src, name)
        sheet = (ROOT / "cinema_mobile_live_sheet.py").read_text()
        self.assertIn(".wvUnifiedDialog{background:#0b0714!important", sheet)
        self.assertIn(".tile,.poster{contain:layout paint!important", sheet)

if __name__ == "__main__":
    unittest.main()
