"""Contratos da nova tela inicial pública WhoVision."""
import unittest
from pathlib import Path

import help_page
import host_routing as hr

PANEL = "painel.whovision.online"
APP = "tv.whovision.online"


class HomeReferenceTests(unittest.TestCase):
    def test_both_domains_share_reference_structure_with_own_brand(self):
        for kind in ("panel", "app"):
            page = hr.landing_html(kind)
            for text in (
                "Área de revenda",
                'aria-label="Ajudas e Links"',
                "Aviso importante",
                "O WhoVision é um tocador de mídia.",
                "Sua lista M3U ou Xtream, em qualquer tela.",
                "Abrir o aplicativo",
                "Baixar o aplicativo",
                "Uso responsável",
                "Comece em três passos",
                "Instale ou abra",
                "Informe seu acesso",
                "Entre e assista",
                "Android TV, TV Box e Fire TV",
                "Controle total no celular",
                "Ajustes e soluções",
                "Experiência LG via MSX",
                "Experiência Samsung via MSX",
                "Login novo e sub-dispositivos",
                "Acesse agora",
                "Escolha um dispositivo",
                "O que é o WhoVision",
                "Escolha o seu aparelho",
                "Android TV",
                "Fire TV",
                "Celular",
                "LG",
                "Samsung",
                "Navegador",
                "Portal WhoVision",
                "Por dentro do aplicativo",
                "M3U e Xtream",
                "Canais da sua lista",
                "Filmes e séries da sua lista",
                "Continuar assistindo",
                "Perfis da família",
                "Sua lista protegida",
                "Plataforma otimizada",
                "Disponível em todo lugar",
                "Diferenciais WhoVision",
                "Gestão para Master e Revenda",
                "Plano simples",
                "Mensal, sem complicação",
                "Até 4 sub-dispositivos",
                "Até 4 perfis",
                "FAQ rápida",
                "Preciso de uma lista para usar?",
                "Direitos autorais",
                "Revende o WhoVision?",
                "Entrar no painel",
                "plano",
                "30 dias",
            ):
                self.assertIn(text, page)
            self.assertIn('class="btn resellerBtn"', page)
            self.assertIn('class="mockup"', page)
            self.assertNotIn("<form", page.lower())
            self.assertNotIn("password", page.lower())
            self.assertNotIn("Max Pro", page)
            self.assertNotIn("appmax", page.lower())
            self.assertNotIn("Windows", page)
            self.assertNotIn("Roku", page)
            self.assertNotIn("7 dias", page)
            self.assertNotIn("grátis", page.lower())
            self.assertNotIn("@gmail.com", page)
            self.assertNotIn("YouTube", page)
            self.assertNotIn("indicação", page.lower())
            self.assertNotIn("desconto", page.lower())
            self.assertNotIn("depoimento", page.lower())
            self.assertEqual(page.count("data-carousel-slide role="), 6)
            self.assertEqual(page.count("data-carousel-dot aria-label="), 6)
            self.assertEqual(page.count("data-device-option=\""), 6)
            self.assertIn('role="tablist" aria-label="Escolha um dispositivo"', page)
            self.assertIn("data-device-panel", page)
            self.assertIn("js-reveal", page)
            self.assertIn("--parallax", page)
            order = (
                "Android TV, TV Box e Fire TV",
                "O WhoVision é um tocador de mídia.",
                "O que é o WhoVision",
                "Comece em três passos",
                "Escolha o seu aparelho",
                "Por dentro do aplicativo",
                "Plataforma otimizada",
                "Plano simples",
                "FAQ rápida",
                "Uso responsável",
                "Revende o WhoVision?",
            )
            positions = [page.index(text) for text in order]
            self.assertEqual(positions, sorted(positions))

    def test_ctas_are_real_and_adapted_by_domain(self):
        panel = hr.landing_html("panel")
        self.assertIn('href="/admin">Área de revenda</a>', panel)
        self.assertIn(f'href="https://{APP}/tv">Abrir o aplicativo</a>', panel)
        self.assertIn(f'href="https://{APP}/download">Baixar o aplicativo</a>', panel)
        self.assertIn('href="/admin">Entrar no painel</a>', panel)

        app = hr.landing_html("app")
        self.assertIn(f'href="https://{PANEL}/admin">Área de revenda</a>', app)
        self.assertIn('href="/tv">Abrir o aplicativo</a>', app)
        self.assertIn('href="/download">Baixar o aplicativo</a>', app)
        self.assertIn(f'href="https://{PANEL}/admin">Entrar no painel</a>', app)

        for href in (
            "/ajuda?tutorial=android-android-tv-e-fire-tv",
            "/ajuda?tutorial=media-station-x",
            "/ajuda?tutorial=proteja-o-acesso",
            "/ajuda?tutorial=login-tradicional-e-login-novo",
            "/ajuda?tutorial=entrar-no-aplicativo",
            "/ajuda?tutorial=clientes-e-sub-dispositivos",
            "/ajuda?tutorial=capas-ou-epg-nao-aparecem",
        ):
            self.assertIn(f'href="{href}"', panel)
            self.assertIn(f'href="{href}"', app)

    def test_help_accepts_initial_search_from_device_cards(self):
        page = help_page.help_html(PANEL, APP, "panel")
        self.assertIn("params.get('busca')", page)
        self.assertIn("first.open=true", page)

    def test_home_module_is_copied_to_production_image(self):
        dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
        self.assertIn("host_routing.py home_page.py help_page.py", dockerfile)


if __name__ == "__main__":
    unittest.main()
