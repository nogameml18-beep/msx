"""Ao Vivo iPhone pós-#282: reserva materializada e stall sem prender.

Vídeo 25/12 14:11: Buffer 0,0s no MPEG-TS, Reconectando (1/3) STALL
por ~12s, OSD com rótulos sobrepostos, preview cortado no topo.
Causas: chasing desligado não cria reserva (minRemain é só piso),
diagnóstico amostrado na primeira imagem, timeout de reconexão de
12s no Estável, viewport sem viewport-fit=cover (safe-area = 0).
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class AovivoIphoneReservaTests(unittest.TestCase):
    def test_reserve_materializes_preview_and_fullscreen(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            # Perfis com reserva real; Rápido manual segue sem reserva.
            self.assertIn("stallMs:2500,reserve:0", src, name)
            self.assertIn("stallMs:2400,reserve:8", src, name)
            self.assertIn("stallMs:3200,reserve:10", src, name)
            self.assertIn("reserve:auto==='estavel'?10:8", src, name)
            # Pausa acumula reserva antes de liberar o pronto/diagnóstico.
            self.assertIn("function reserveHold()", src, name)
            self.assertIn("Criando reserva de buffer", src, name)
            self.assertIn("pendingLiveReady=liveReady", src, name)
            self.assertIn("metric.reserveAhead=metric.bufferAhead", src, name)
            # Manutenção da reserva nos dois elementos (preview e tela cheia).
            self.assertIn("['video','livePreview']", src, name)
            self.assertNotIn("v.playbackRate=.9", src, name)

    def test_stall_recovers_fast(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            # Watchdog de frames: congelado 4s = STALL, sem nudge.
            self.assertIn("now-moved>=4000", src, name)
            self.assertNotIn("v.currentTime=t+0.3", src, name)
            # Reconexão não fica 12s presa esperando sinal.
            self.assertIn(
                "startupLimit:failureCount?Math.min(profile.timeoutMs,7000)"
                ":profile.timeoutMs", src, name)

    def test_safe_area_real_and_osd_no_overlap(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("viewport-fit=cover", src, name)
            self.assertIn('name="theme-color"', src, name)
        for name in ("cinema_fullscreen_osd.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("Ao Vivo iPhone pos-#282", src, name)
            self.assertIn("flex:0 0 84px!important", src, name)
            self.assertIn("#wvLiveBufferMode button", src, name)
            self.assertIn("padding-top:calc(14px + env(safe-area-inset-top,0px))",
                          src, name)

    def test_epg_kept_for_same_channel(self):
        for name in ("server.py", "msx_classic.html"):
            src = read(name)
            self.assertIn("if(playEPG._wvKey!==key){epg=[];epgSettled=false;playEPG._wvKey=key}",
                          src, name)


if __name__ == "__main__":
    unittest.main()
