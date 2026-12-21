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
        page = self.browser.new_page(
            viewport={"width": width, "height": height}, has_touch=width < 600,
            user_agent=("Mozilla/5.0 (Linux; Android 9; AFTM) AppleWebKit/537.36 "
                        "Chrome/83.0.4103.120 Safari/537.36" if width >= 600 else
                        "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Mobile Chrome/120.0"))
        if width >= 600:
            page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 6})
        self.addCleanup(page.close)
        page.set_content(sync_screen.apply("<!doctype html><html><head></head>"
            "<body><div id='app'><h1>Behind sync</h1><button id='launch'>Sync</button></div></body></html>"))
        page.evaluate("""()=>{
          window.pending=[];window.outcomes=[];window.backs=0;window.presentation={};
          window.overlay=WvSyncScreen.create({pollMs:400,onBack:()=>window.backs++,presentation:()=>window.presentation,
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
                  const r=e.querySelector('[role=heading]').getBoundingClientRect();
                  const card=e.querySelector('.wvCatalogSyncPanel').getBoundingClientRect();
                  const brand=e.querySelector('.wvCatalogSyncBrand').getBoundingClientRect();
                  const n=document.elementFromPoint(1,1);
                  const margin=12;
                  const within=b=>b.left>=card.left+margin&&b.right<=card.right-margin&&
                    b.top>=card.top+margin&&b.bottom<=card.bottom-margin;
                  return e.contains(n)&&
                    parseFloat(getComputedStyle(e.querySelector('.wvCatalogSyncPanel')).borderTopWidth)===1&&
                    within(brand)&&within(r)&&brand.bottom+8<=r.top&&
                    e.querySelector('.wvCatalogSyncCounts').getBoundingClientRect().width<=1
                }"""))
                expect(panel.locator('.wvCatalogSyncAvatar')).to_have_text('W')
                expect(panel.locator('.wvCatalogSyncBrand')).to_have_text('WhoVision')
                expect(panel.locator('.wvCatalogSyncSession')).to_be_hidden()
                expect(panel.get_by_role('button')).to_have_count(0)
                page.keyboard.press('Enter')
                expect(panel).to_be_visible()
                self.reply(page, 1, {"managed": True, "stage": "finalizing", "sync_id": "job",
                                     "sync_revision": 1, "progress": 100, "counts": {"live": 15, "movies": 20, "series": 4}})
                expect(panel.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "99")
                self.reply(page, 2, {"managed": True, "stage": "ready", "sync_id": "job", "sync_revision": 2})
                page.wait_for_function("outcomes.length===1")
                expect(panel).to_have_count(0)
                self.assertEqual(page.evaluate("outcomes[0].outcome"), "ready")
                self.assertEqual(page.evaluate("pending[1].payload"), {"version": "old"})


    def test_provided_profile_session_and_provider_wait(self):
        page = self.page(960, 540)
        page.add_style_tag(content="body h1 { position:fixed; top:0; margin:-20px 0 0 }")
        page.evaluate("""()=>{
          presentation={profileName:'Ana Silva',sessionLabel:'Sessão ativa'};
          void startSync('old')
        }""")
        panel = page.get_by_role('dialog')
        self.reply(page, 0, {'state':'indexing_live','sync_id':'one','progress':25,'counts':{'live':41}})
        expect(panel.locator('.wvCatalogSyncAvatar')).to_have_text('AS')
        expect(panel.locator('.wvCatalogSyncBrand')).to_have_text('Ana Silva')
        expect(panel.locator('.wvCatalogSyncSession')).to_have_text('Sessão ativa')
        self.reply(page, 1, {'state':'waiting_rate_limit','sync_id':'one','retry_after_seconds':9})
        expect(panel.get_by_role('status')).to_have_text(re.compile(r'429.*automaticamente em \d+ s'))
        expect(panel.get_by_role('progressbar')).to_have_attribute('aria-valuenow','25')
        expect(panel.get_by_role('button')).to_have_count(0)
        self.reply(page, 2, {'state':'error','sync_id':'one','retry_after_seconds':9,
                             'error_code':'storage','fallback_revision':'published','fallback_counts':{'live':4}})
        expect(panel.get_by_role('status')).to_contain_text('A lista anterior continua disponível.')
        expect(panel.locator('.wvCatalogSyncCount strong').first).to_have_text('4')
        expect(panel.get_by_role('button',name='Tentar novamente')).to_be_disabled()
        expect(panel.get_by_role('button',name='Voltar')).to_be_focused()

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
        expect(panel).to_be_focused()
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
