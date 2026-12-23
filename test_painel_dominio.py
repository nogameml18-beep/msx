import unittest

import host_routing as hr

PANEL = "painel.whovision.online"
APP = "tv.whovision.online"


class HostRoutingTests(unittest.TestCase):
    def test_panel_serves_only_admin(self):
        self.assertIsNone(hr.decision(PANEL, "/admin"))
        self.assertIsNone(hr.decision(PANEL, "/api/admin/settings"))
        self.assertEqual(hr.decision(PANEL, "/tv"), ("redirect", "https://" + APP + "/tv"))
        self.assertEqual(hr.decision(PANEL, "/api/device/status"), ("not_found", None))
        self.assertEqual(hr.decision(PANEL, "/msx/start.json"), ("not_found", None))

    def test_app_unchanged_and_admin_redirects_to_panel(self):
        self.assertIsNone(hr.decision(APP, "/tv"))
        self.assertIsNone(hr.decision(APP, "/msx/start.json"))
        self.assertIsNone(hr.decision(APP, "/api/device/status"))
        self.assertIsNone(hr.decision(APP, "/api/android/version"))
        self.assertIsNone(hr.decision(APP, "/download"))
        self.assertEqual(hr.decision(APP, "/admin"), ("redirect", "https://" + PANEL + "/admin"))
        self.assertEqual(
            hr.decision(APP, "/admin/settings"), ("redirect", "https://" + PANEL + "/admin/settings"))
        self.assertEqual(hr.decision(APP, "/api/admin/login", "POST"), ("not_found", None))

    def test_unknown_host_unrestricted(self):
        for host in ("localhost:8080", "whovision.up.railway.app", "", "evil.example"):
            self.assertIsNone(hr.decision(host, "/admin"))
            self.assertIsNone(hr.decision(host, "/tv"))

    def test_shared_paths_both_hosts(self):
        for host in (PANEL, APP):
            for path in ("/", "/health", "/robots.txt", "/sitemap.xml"):
                self.assertIsNone(hr.decision(host, path))

    def test_host_normalization_and_spoofing(self):
        self.assertEqual(hr.surface("PAINEL.WHOVISION.ONLINE:443"), "panel")
        self.assertIsNone(hr.surface("painel.whovision.online.evil.example"))
        self.assertIsNone(hr.surface("painel.whovision.online@evil.example"))

    def test_security_headers(self):
        admin = hr.security_headers("/admin", https=True)
        self.assertIn("Strict-Transport-Security", admin)
        self.assertIn("frame-ancestors 'none'", admin["Content-Security-Policy"])
        self.assertEqual(admin["X-Frame-Options"], "DENY")
        app = hr.security_headers("/tv", https=True)
        self.assertIn("media-src", app["Content-Security-Policy"])
        self.assertIn("frame-ancestors *", app["Content-Security-Policy"])
        self.assertNotIn("Strict-Transport-Security", hr.security_headers("/tv", https=False))

    def test_landing_has_no_password_form(self):
        for kind in ("panel", "app"):
            page = hr.landing_html(kind)
            self.assertNotIn("password", page.lower())
            self.assertNotIn("<form", page.lower())
            self.assertIn("WhoVision", page)
        self.assertIn("/admin", hr.landing_html("panel"))
        self.assertIn("/download", hr.landing_html("app"))

    def test_robots_and_sitemap(self):
        self.assertIn("Disallow: /admin", hr.ROBOTS)
        self.assertIn("https://painel.whovision.online/admin", hr.sitemap("panel"))
        self.assertIn("https://tv.whovision.online/download", hr.sitemap("app"))


if __name__ == "__main__":
    unittest.main()
