"""Chromium contract checks for the shared Android/MSX synchronization overlay."""
import os
import re
import unittest

from playwright.sync_api import expect, sync_playwright

import sync_screen


class SyncScreenTests(unittest.TestCase):
    def setUp(self):
        runner = sync_playwright().start()
        self.addCleanup(runner.stop)
        self.browser = runner.chromium.launch(executable_path=os.environ.get("WV_CHROMIUM_PATH") or None)
        self.addCleanup(self.browser.close)

    def page(self, width=1280, height=720):
        page = self.browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 600)
        self.addCleanup(page.close)
        page.set_content(sync_screen.apply("<!doctype html><html><head></head>"
            "<body><div id='app'><h1>Behind sync</h1><button id='launch'>Sync</button></div></body></html>"))
        page.evaluate("""()=>{
          window.pending=[];window.outcomes=[];window.backs=0;
          window.overlay=WvSyncScreen.create({pollMs:400,onBack:()=>window.backs++,
            request:(kind,payload)=>new Promise((resolve,reject)=>window.pending.push({kind,payload,resolve,reject}))});
          window.startSync=(version)=>window.overlay.start({version}).then(value=>window.outcomes.push(value));
        }""")
        return page

    @staticmethod
    def reply(page, request, body):
        page.wait_for_function("n=>window.pending.length>n", arg=request)
        page.evaluate("([n,body])=>window.pending[n].resolve(body)", [request, body])

    def test_draw_is_opaque_and_keeps_real_counts_under_100_until_ready(self):
        for width, height in ((960, 540), (1280, 720), (1920, 1080), (360, 800), (390, 844)):
            with self.subTest(size=(width, height)):
                page = self.page(width, height)
                page.evaluate("void startSync('old')")
                panel = page.get_by_role("dialog")
                self.reply(page, 0, {"managed": True, "stage": "downloading", "sync_id": "job",
                                     "sync_revision": 1, "progress": 28, "counts": {"live": 12}})
                expect(panel.get_by_role("status")).to_have_text("Baixando a lista…")
                expect(panel.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "28")
                expect(panel.locator(".wvCatalogSyncCount").first.locator("strong")).to_have_text("12")
                expect(panel.locator(".wvCatalogSyncCount").nth(1).locator("strong")).to_have_text("—")
                expect(panel).to_have_css("background-color", "rgb(8, 10, 18)")
                self.assertEqual(panel.bounding_box(), {"x": 0, "y": 0, "width": width, "height": height})
                self.assertTrue(panel.evaluate("""e=>{
                  const r=e.querySelector('button:not([hidden])').getBoundingClientRect();
                  const n=document.elementFromPoint(1,1);
                  return e.contains(n)&&r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight
                }"""))
                self.reply(page, 1, {"managed": True, "stage": "finalizing", "sync_id": "job",
                                     "sync_revision": 1, "progress": 100, "counts": {"live": 15, "movies": 20, "series": 4}})
                expect(panel.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "99")
                self.reply(page, 2, {"managed": True, "stage": "ready", "sync_id": "job", "sync_revision": 2})
                page.wait_for_function("outcomes.length===1")
                expect(panel).to_have_count(0)
                self.assertEqual(page.evaluate("outcomes[0].outcome"), "ready")
                self.assertEqual(page.evaluate("pending[1].payload"), {"version": "old"})

    def test_rate_limit_countdown_and_title_stays_inside_card(self):
        for width, height in ((960, 540), (1280, 720), (1920, 1080), (360, 800), (390, 844)):
            with self.subTest(size=(width, height)):
                page = self.page(width, height)
                # A host heading style must not pull this dialog title out of
                # normal flow. The real MSX and /tv routes share this overlay.
                page.add_style_tag(content="body h1 { position:fixed; top:0; margin:-20px 0 0 }")
                page.evaluate("void startSync('playlist')")
                panel = page.get_by_role("dialog")
                status = panel.get_by_role("status")
                bar = panel.get_by_role("progressbar")
                self.reply(page, 0, {"state": "indexing_live", "sync_id": "same", "progress": 24,
                                     "counts": {"live": 11}})
                self.reply(page, 1, {"state": "waiting_rate_limit", "sync_id": "same",
                                     "retry_after_seconds": 20})
                expect(status).to_have_text(re.compile(r"Provedor ocupado \(429\).*automaticamente em \d+ s"))
                expect(bar).to_have_attribute("aria-valuenow", "24")
                expect(panel.locator(".wvCatalogSyncCount strong").first).to_have_text("11")
                expect(panel.get_by_role("button", name="Tentar novamente")).to_have_count(0)
                title = panel.get_by_role("heading", name="Sincronizando lista").bounding_box()
                card = panel.locator(".wvCatalogSyncPanel").bounding_box()
                self.assertGreaterEqual(title["y"], card["y"] + 14)
                self.assertLessEqual(title["y"] + title["height"], card["y"] + card["height"])
                self.assertGreater(title["x"], card["x"])
                self.assertLessEqual(title["x"] + title["width"], card["x"] + card["width"])
                self.reply(page, 2, {"state": "indexing_movies", "sync_id": "same", "progress": 29})
                expect(status).to_have_text("Organizando os filmes…")
                expect(bar).to_have_attribute("aria-valuenow", "29")
                self.reply(page, 3, {"state": "error", "sync_id": "same", "retry_after_seconds": 10,
                                     "error_message": "Limite do provedor"})
                retry = panel.get_by_role("button", name="Tentar novamente")
                expect(retry).to_be_disabled()
                page.keyboard.press("ArrowRight")
                expect(panel.get_by_role("button", name="Voltar")).to_be_focused()
                retry.evaluate("el=>el.onclick()")
                self.assertEqual(page.evaluate("pending.length"), 4)

    def test_retry_back_and_superseded_legacy_status(self):
        page = self.page()
        page.locator("#launch").focus()
        page.evaluate("void startSync('old')")
        self.reply(page, 0, {"managed": True, "stage": "error", "error_message": "Provedor indisponível"})
        panel = page.get_by_role("dialog")
        expect(panel.get_by_role("status")).to_have_text("Provedor indisponível")
        expect(panel.get_by_role("button", name="Tentar novamente")).to_be_focused()
        page.keyboard.press("Enter")
        page.wait_for_function("pending.length===2")
        self.assertTrue(page.evaluate("pending[1].payload.refresh"))
        expect(panel.get_by_role("button", name="Voltar")).to_be_focused()
        page.evaluate("void startSync('new')")
        self.reply(page, 1, {"managed": True, "stage": "ready", "sync_revision": 1})
        self.reply(page, 2, {"managed": True, "stage": "indexing_series", "sync_id": "new-job", "sync_revision": 3})
        expect(panel.get_by_role("status")).to_have_text("Organizando as séries…")
        self.reply(page, 3, {"managed": True, "stage": "ready", "sync_id": "new-job", "sync_revision": 2})
        expect(panel).to_be_visible()
        page.keyboard.press("Escape")
        page.wait_for_function("outcomes.length===2")
        expect(panel).to_have_count(0)
        expect(page.locator("#launch")).to_be_focused()
        self.assertEqual(page.evaluate("outcomes.map(o=>o.outcome)"), ["superseded", "back"])
        self.assertEqual(page.evaluate("backs"), 1)
        page.evaluate("void startSync('legacy')")
        req = page.evaluate("pending.length") - 1
        self.reply(page, req, {"managed": False, "stage": "idle"})
        self.assertEqual(page.evaluate("outcomes[2].outcome"), "unmanaged")
        expect(panel).to_have_count(0)


    def test_current_selection_can_switch_job_and_reset_progress(self):
        page = self.page()
        page.evaluate("void startSync('old')")
        self.reply(page, 0, {"managed": True, "state": "finalizing", "sync_id": 10,
                             "sync_revision": "revision-a", "progress": 81})
        panel = page.get_by_role("dialog")
        expect(panel.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "81")
        self.reply(page, 1, {"managed": True, "state": "downloading", "sync_id": 11,
                             "sync_revision": "revision-b", "progress": 9})
        expect(panel.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "9")
        self.reply(page, 2, {"managed": True, "state": "ready", "sync_revision": "published-b"})
        page.wait_for_function("outcomes.length===1")
        self.assertEqual(page.evaluate("outcomes[0].status.sync_revision"), "published-b")
        expect(panel).to_have_count(0)


if __name__ == "__main__":
    unittest.main()
