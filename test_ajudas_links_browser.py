"""Geometria e interação reais da ajuda pública e interna em Chromium."""
import os
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

import help_page
import host_routing
from admin_v2_page import render


class HelpBrowserTests(unittest.TestCase):
    def assert_no_horizontal_overflow(self, page):
        self.assertTrue(page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth + 1"))

    def test_public_help_search_filters_and_geometry(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            for width, height in ((320, 640), (390, 844), (1280, 800)):
                with self.subTest(width=width):
                    page = browser.new_page(viewport={"width": width, "height": height})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.set_content(host_routing.landing_html("panel"))
                    expect(page.get_by_role("link", name="Ajudas e Links", exact=True).first).to_be_visible()
                    self.assert_no_horizontal_overflow(page)

                    page.set_content(help_page.help_html(
                        host_routing.PANEL_HOST, host_routing.APP_HOST, "panel"))
                    expect(page.get_by_role("heading", name="Ajudas e Links")).to_be_visible()
                    expect(page.locator("[data-help-card]")).to_have_count(16)
                    page.get_by_label("Buscar na ajuda").fill("MSX não abre")
                    expect(page.locator("[data-help-card]:visible")).to_have_count(1)
                    expect(page.locator("[data-help-card]:visible")).to_contain_text(
                        "tv.whovision.online")
                    page.get_by_label("Buscar na ajuda").fill("")
                    page.get_by_role("button", name="Problemas").click()
                    expect(page.locator("[data-help-card]:visible")).to_have_count(4)
                    for button in page.locator("[data-help-filter]").all():
                        self.assertGreaterEqual(button.bounding_box()["height"], 44)
                    self.assert_no_horizontal_overflow(page)
                    self.assertEqual(errors, [])
                    page.close()
            browser.close()

    def test_internal_help_opens_searches_and_back_restores_home(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            for width, height in ((390, 844), (1280, 800)):
                with self.subTest(width=width):
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        has_touch=width <= 700)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))

                    def serve(route):
                        path = urlsplit(route.request.url).path
                        if path in ("/admin", "/admin/ajuda"):
                            return route.fulfill(content_type="text/html", body=render())
                        return route.fulfill(json={
                            "/api/admin/account": {
                                "role": "admin", "email": "operador@example.test",
                                "username": "operador", "monthly_enabled": True,
                                "group_id": None,
                            },
                            "/api/admin/devices": [],
                            "/api/admin/client-groups": [],
                            "/api/admin/dashboard/summary": {"credits": 0},
                            "/api/admin/monitoring": {"online": [], "generated_at": 0},
                        }.get(path, {}))

                    page.route("http://whovision.invalid/**", serve)
                    page.goto("http://whovision.invalid/admin")
                    expect(page.get_by_role("button", name="Ajudas e Links")).to_be_visible()
                    page.get_by_role("button", name="Ajudas e Links").click()
                    expect(page).to_have_url("http://whovision.invalid/admin/ajuda")
                    expect(page.get_by_role("heading", name="Ajudas e Links")).to_be_visible()
                    page.get_by_label("Buscar na ajuda").fill("login novo")
                    expect(page.locator("[data-help-card]:visible")).to_have_count(1)
                    self.assert_no_horizontal_overflow(page)
                    page.go_back()
                    expect(page).to_have_url("http://whovision.invalid/admin")
                    expect(page.get_by_role("heading", name="Início")).to_be_visible()
                    self.assertEqual(errors, [])
                    page.close()
            browser.close()


if __name__ == "__main__":
    unittest.main()
