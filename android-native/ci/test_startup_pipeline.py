"""Regression guards for real-device startup handoff; UI assertions live in NativeUiSmokeTest."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "app/src/main/java/online/whovision/tv/nativeapp"


class StartupPipeline(unittest.TestCase):
    def test_cold_gate_has_no_second_wordmark(self):
        main = (JAVA / "NativeMainActivity.java").read_text()
        gate = main.split("private void showStartupGate(){", 1)[1].split("\n    }", 1)[0]
        self.assertNotIn("brand(", gate)
        intro = (JAVA / "NativeStartupIntro.java").read_text()
        self.assertNotIn("new Dialog(", intro)
        self.assertIn("setUseController(false)", intro)
        self.assertIn("onRenderedFirstFrame", intro)

    def test_authorized_prefetch_starts_before_intro_finishes(self):
        main = (JAVA / "NativeMainActivity.java").read_text()
        self.assertIn("if(startupChecking)connect(false)", main)
        entry = main.split("private void beginEntrySync(NativeApi.Session s){", 1)[1].split("private void renderEntrySync()", 1)[0]
        self.assertIn("prepareEntryPages(complete,epoch)", entry)
        self.assertNotIn("openPreparedEntry()", entry)
        self.assertIn("if(!entryGateReady)", main)
        self.assertIn("if(completed.get()!=6", main)
        for method in ("showActivation(String state)", "showAuthenticatedWait(String note)",
                       "renderEntrySync()", "showProfilePicker()"):
            body = main.split("private void " + method + "{", 1)[1].split("\n    }", 1)[0]
            self.assertIn("deferStartupScreen(", body, method)


if __name__ == "__main__":
    unittest.main()
