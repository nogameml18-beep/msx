"""STALL preso 1/3, diagnostico e fullscreen safe-area (pos-294)."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).parent

class StallDiagFs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {n: (ROOT / n).read_text(errors="ignore") for n in ("server.py", "msx_classic.html")}

    def both(self, marker):
        for name, text in self.files.items():
            self.assertIn(marker, text, name)

    def test_attempt_watchdog_advances(self):
        self.both("attemptTimer=setTimeout(function(){attemptTimer=null;if(current())recover(raw,gen,'TIMEOUT')},7000)")
        self.both("clearTimeout(attemptTimer);attemptTimer=null;clearLiveReconnect()")
        self.both("if(failureCount>3)")
        self.both("retryLive.textContent='Recarregar'")

    def test_unified_state_and_diag(self):
        self.both("healthText=rateDelay?liveRecoveryWaitMessage(reason,rateDelay):'Reconectando ('+failureCount+'/3)… ('+reason+')'")
        self.both("attemptState:function()")
        self.both("Math.min(stateNow.failureCount,3)+'/3'")
        self.both("a.activeMs=(a.activeMs||0)")
        self.both("!(stateNow&&stateNow.reconnecting)")

    def test_fullscreen_css(self):
        self.both("#wvLiveDiagnostics{z-index:30")
        self.both("env(safe-area-inset-top,0px)")
        self.both("#play:has(.player.wvOpening) .wvLivePrograms{visibility:hidden}")
        self.both(".wvManagedReconnecting{top:calc(13% + env(safe-area-inset-top,0px))")
        self.both("text-overflow:ellipsis;white-space:nowrap")
        self.both("-webkit-overflow-scrolling:touch")

if __name__ == "__main__":
    unittest.main()
