"""Focused text/structure checks for the Home monitoring card (no browser)."""
import unittest

from admin_v2_page import SCRIPT, STYLE, render


class AdminMonitoringUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = render()

    def test_card_is_last_on_home(self):
        home = SCRIPT[SCRIPT.index("function drawHome()"):]
        home = home[:home.index("\nfunction visibleClients()")]
        self.assertLess(home.index("dashboardOverview"), home.index("dashboardLower"))
        self.assertLess(home.index("dashboardLower"), home.index("monitoringCard()"))
        self.assertIn("startMonitoring();", home)

    def test_card_markup_total_empty_and_retry(self):
        for text in (
            'id="monitoringCard"',
            ">Monitoramento</h2>",
            'id="monitoringTotal"',
            "clientes online",
            'id="monitoringBody"',
            "Carregando monitoramento…",
            "Nenhum cliente online agora.",
            "Não foi possível atualizar o monitoramento agora.",
            'id="monitoringRetry"',
            "Tentar novamente",
            "Assistindo há",
            "Última atividade",
            "mac_masked",
            "watching_seconds",
            "started_at",
            "last_activity_at",
            "summary?.online",
            "series_title",
            "Ao vivo",
            "Prévia",
            "Tela cheia",
            "surface",
        ):
            self.assertIn(text, SCRIPT)

    def test_polling_contract_pause_and_resume(self):
        # GET /api/admin/monitoring, somente online
        self.assertIn("api('monitoring?status=online&limit=500')", SCRIPT)
        self.assertIn("setInterval(refreshMonitoring,10000)", SCRIPT)
        self.assertIn("document.hidden", SCRIPT)
        self.assertIn("visibilitychange", SCRIPT)
        self.assertIn("if(document.hidden){stopMonitoring();return}", SCRIPT)
        self.assertIn("if(page!=='home')stopMonitoring();", SCRIPT)

    def test_refresh_only_touches_card_interior(self):
        refresh = SCRIPT[SCRIPT.index("async function refreshMonitoring()"):]
        refresh = refresh[:refresh.index("\nfunction stopMonitoring()")]
        self.assertNotIn("$('page').innerHTML", refresh)
        self.assertNotIn("location.reload", SCRIPT)
        render_fn = SCRIPT[SCRIPT.index("function renderMonitoring(data)"):]
        render_fn = render_fn[:render_fn.index("\nfunction monitoringFailed()")]
        self.assertIn("body.innerHTML", render_fn)
        self.assertNotIn("$('page')", render_fn)

    def test_premium_responsive_style(self):
        for selector in (".monitoringCard", ".monitoringRow", ".monitoringMeta",
                         ".monitoringEmpty", ".monitoringError", ".monitoringDot"):
            self.assertIn(selector, STYLE)
        self.assertIn("@media(max-width:700px){.monitoringRow", STYLE)
        self.assertIn("prefers-reduced-motion", STYLE)


if __name__ == "__main__":
    unittest.main()
