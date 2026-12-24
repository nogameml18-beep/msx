"""Janela de sincronização premium: vidro fosco, movimento suave, progresso real."""
import unittest

from admin_v2_page import SCRIPT, STYLE, render


class SyncPremiumUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = render()

    def test_glass_gradient_and_soft_entry_exit(self):
        for text in (
            "backdrop-filter:blur(18px) saturate(1.5)",
            "linear-gradient(150deg,#3a2563d9",
            "@keyframes syncIn",
            'data-leaving="true"',
            "cubic-bezier(.22,1,.36,1)",
        ):
            self.assertIn(text, STYLE)
        self.assertIn("node.dataset.leaving='true'", SCRIPT)

    def test_shimmer_bar_real_percent_and_indeterminate(self):
        for text in ("@keyframes syncShimmer", "@keyframes syncSlide",
                     'data-indeterminate="true"', ".syncBarFill"):
            self.assertIn(text, STYLE)
        # Percentual só quando o servidor informa o total; sem total, indeterminado.
        self.assertIn("j.total>0?Math.min(100", SCRIPT)
        self.assertIn("aria-valuenow", SCRIPT)
        self.assertNotIn("<progress", SCRIPT[SCRIPT.index("function renderSync()"):SCRIPT.index("function trackSync")])

    def test_collapse_details_and_safe_area(self):
        for text in ("env(safe-area-inset-bottom", "env(safe-area-inset-right",
                     'data-collapsed="true"', "border-radius:999px"):
            self.assertIn(text, STYLE)
        for text in ("id=\"syncCollapse\"", "Recolher", "Expandir",
                     "syncCollapsed=false", "'Minimizar':'Detalhes'"):
            self.assertIn(text, SCRIPT)

    def test_reduced_motion_and_pulse(self):
        self.assertIn("prefers-reduced-motion:reduce", STYLE)
        reduced = STYLE[STYLE.index("prefers-reduced-motion:reduce"):]
        self.assertIn(".syncPulse,.syncBarFill,.syncBarFill::after{animation:none", reduced)
        self.assertIn("@keyframes syncPulse", STYLE)

    def test_mobile_above_bottom_nav(self):
        mobile = STYLE[STYLE.index("@media(max-width:700px){#syncCenter"):]
        self.assertIn("84px + env(safe-area-inset-bottom", mobile)


if __name__ == "__main__":
    unittest.main()
