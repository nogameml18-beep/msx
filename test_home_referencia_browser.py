"""Geometria real da nova home pública em Chromium."""
import os
import unittest

from playwright.sync_api import expect, sync_playwright

import help_page
import host_routing


class HomeReferenceBrowserTests(unittest.TestCase):
    def assert_no_horizontal_overflow(self, page):
        self.assertTrue(page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth + 1"))

    def test_home_header_ctas_and_geometry(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            for kind in ("panel", "app"):
                for width, height in ((320, 640), (390, 844), (1280, 900)):
                    with self.subTest(kind=kind, width=width):
                        page = browser.new_page(
                            viewport={"width": width, "height": height})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.set_content(host_routing.landing_html(kind))

                        reseller = page.get_by_role("link", name="Área de revenda").first
                        help_link = page.get_by_role("link", name="Ajudas e Links", exact=True).first
                        expect(reseller).to_be_visible()
                        expect(help_link).to_be_visible()
                        expect(page.get_by_role(
                            "heading",
                            name="Sua lista M3U ou Xtream, em qualquer tela.",
                        )).to_be_visible()
                        expect(page.get_by_role(
                            "link", name="Abrir o aplicativo").first).to_be_visible()
                        expect(page.get_by_role(
                            "heading", name="Comece em três passos")).to_be_attached()
                        expect(page.get_by_role(
                            "heading", name="Escolha o seu aparelho")).to_be_attached()
                        expect(page.get_by_role(
                            "heading", name="Revende o WhoVision?")).to_be_attached()

                        header_box = page.locator("header").bounding_box()
                        reseller_box = reseller.bounding_box()
                        help_box = help_link.bounding_box()
                        self.assertLessEqual(reseller_box["height"], 44)
                        self.assertLessEqual(help_box["height"], 44)
                        self.assertGreaterEqual(reseller_box["y"], header_box["y"])
                        self.assertLessEqual(
                            reseller_box["y"] + reseller_box["height"],
                            header_box["y"] + header_box["height"] + 1,
                        )
                        self.assert_no_horizontal_overflow(page)
                        self.assertEqual(errors, [])
                        page.close()
            browser.close()

    def test_help_query_opens_matching_tutorial(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            page = browser.new_page(viewport={"width": 390, "height": 844})

            def serve(route):
                route.fulfill(
                    content_type="text/html",
                    body=help_page.help_html(
                        host_routing.PANEL_HOST, host_routing.APP_HOST, "panel"),
                )

            page.route("http://whovision.invalid/**", serve)
            page.goto("http://whovision.invalid/ajuda?tutorial=media-station-x")
            target = page.locator('[data-help-id="media-station-x"]')
            expect(target).to_contain_text("tv.whovision.online")
            self.assertTrue(target.evaluate("card => card.open"))
            self.assert_no_horizontal_overflow(page)
            browser.close()

    def test_device_selector_changes_mockup_steps_and_cta(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_content(host_routing.landing_html("panel"))
                page.locator("#onde-funciona").scroll_into_view_if_needed()
                page.wait_for_timeout(750)
                self.assertEqual(page.locator("[data-device-title]").inner_text(),
                                 "Android TV e TV Box")
                page.get_by_role("tab", name="Celular", exact=True).click()
                self.assertEqual(page.locator("[data-device-title]").inner_text(),
                                 "Celular Android")
                self.assertEqual(
                    page.locator("[data-device-mock]").get_attribute("data-device"),
                    "celular")
                self.assertIn("celular", page.locator("[data-device-steps]").inner_text())
                self.assertEqual(page.locator("[data-device-panel-cta]").inner_text(),
                                 "Baixar o aplicativo")
                page.get_by_role("tab", name="Celular", exact=True).press("ArrowRight")
                self.assertEqual(page.locator("[data-device-title]").inner_text(),
                                 "Smart TV LG via MSX")
                self.assertIn("tv.whovision.online",
                              page.locator("[data-device-steps]").inner_text())
                page.get_by_role("tab", name="Navegador", exact=True).click()
                self.assertEqual(page.locator("[data-device-panel-cta]").get_attribute("href"),
                                 "https://tv.whovision.online/tv")
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_reduced_motion_reveal_is_visible(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    reduced_motion="reduce")
                page = context.new_page()
                page.set_content(host_routing.landing_html("panel"))
                self.assertFalse(page.evaluate(
                    "document.body.classList.contains('js-reveal')"))
                self.assertEqual(page.evaluate(
                    "getComputedStyle(document.querySelector('#onde-funciona')).opacity"),
                    "1")
            finally:
                browser.close()

    def test_carousel_arrows_dots_keyboard_swipe_and_cta(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_content(host_routing.landing_html("panel"))
                carousel = page.locator("[data-carousel]")
                dots = page.locator("[data-carousel-dot]")
                self.assertEqual(dots.nth(0).get_attribute("aria-current"), "true")
                page.get_by_role("button", name="Próximo slide").click()
                self.assertEqual(dots.nth(1).get_attribute("aria-current"), "true")
                page.get_by_role("button", name="Slide anterior").click()
                self.assertEqual(dots.nth(0).get_attribute("aria-current"), "true")
                page.get_by_role("button", name="Ir para o slide 4").click()
                self.assertEqual(dots.nth(3).get_attribute("aria-current"), "true")
                carousel.focus()
                page.keyboard.press("ArrowRight")
                self.assertEqual(dots.nth(4).get_attribute("aria-current"), "true")
                page.keyboard.press("Home")
                self.assertEqual(dots.nth(0).get_attribute("aria-current"), "true")
                page.keyboard.press("End")
                self.assertEqual(dots.nth(5).get_attribute("aria-current"), "true")
                box = carousel.bounding_box()
                page.mouse.move(box["x"] + box["width"] * .8,
                                box["y"] + box["height"] * .45)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] * .25,
                                box["y"] + box["height"] * .45)
                page.mouse.up()
                self.assertEqual(dots.nth(0).get_attribute("aria-current"), "true")
                cta = page.locator(".deviceCta")
                expect(cta).to_be_visible()
                self.assertEqual(cta.inner_text(), "Escolha um dispositivo")
                self.assertEqual(cta.get_attribute("href"), "#onde-funciona")
                self.assertEqual(cta.evaluate(
                    "el => getComputedStyle(el).position"), "fixed")
                self.assert_no_horizontal_overflow(page)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_carousel_reduced_motion_does_not_autoplay(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    reduced_motion="reduce")
                page = context.new_page()
                page.set_content(host_routing.landing_html("panel"))
                page.wait_for_timeout(6500)
                self.assertEqual(
                    page.locator("[data-carousel-dot]").nth(0)
                    .get_attribute("aria-current"), "true")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
