"""Exercise the premium shell through real Chromium with synthetic admin/reseller data."""
import os
import time
import unittest
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from admin_v2_page import render


class AdminPremiumUi(unittest.TestCase):
    def test_four_tabs_real_counts_and_responsive_layout_both_roles(self):
        now = int(time.time())
        devices = [
            dict(code='aaaaaaaaaa', name='Cliente ativo', mac='02:00:00:00:00:01', expires=now+400000, platform='android_tv', last_seen_at=now-60),
            dict(code='bbbbbbbbbb', name='Cliente a vencer', mac='02:00:00:00:00:02', expires=now+10000, platform='android_tv', last_seen_at=now-120),
            dict(code='cccccccccc', name='Cliente vencido', mac='02:00:00:00:00:03', expires=now-100, platform='msx_lg'),
            dict(code='dddddddddd', name='Cliente bloqueado', mac='02:00:00:00:00:04', expires=now+400000, blocked=True, platform='msx_samsung'),
            dict(code='eeeeeeeeee', name='Cliente pendente', mac='02:00:00:00:00:05', expires=0),
            dict(code='ffffffffff', name='Cliente arquivado', archived=True),
        ]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            for role in ('admin','reseller'):
                for width,height in ((320,640),(390,844),(768,1024),(1280,800),(1920,1080)):
                    with self.subTest(role=role,width=width):
                        page=browser.new_page(viewport={'width':width,'height':height},has_touch=width<=700)
                        errors=[]; posts=[]
                        page.on('pageerror',lambda e:errors.append(str(e)))
                        def serve(route):
                            path=urlsplit(route.request.url).path
                            if route.request.method=='POST': posts.append(path)
                            if path=='/admin': return route.fulfill(content_type='text/html',body=render())
                            return route.fulfill(json={
                                '/api/admin/account':dict(role=role,email='operador@example.test',monthly_enabled=True,group_id=2),
                                '/api/admin/devices':devices,'/api/admin/client-groups':[],
                                '/api/admin/dashboard/summary':dict(credits=7),
                                '/api/admin/credits':dict(network=[],wallets=[],monthly_enabled=True),
                                '/api/admin/credits/history':dict(count=0,rows=[],page=1,pages=1),
                            }.get(path,{}))
                        page.route('http://whovision.invalid/**',serve)
                        page.goto('http://whovision.invalid/admin')
                        expect(page.locator('#accountRole')).to_have_text('Administrador' if role=='admin' else 'Revendedor')
                        expect(page.locator('#nav button')).to_have_count(4)
                        def layout():
                            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'),page.locator('#page h1').inner_text())
                            for b in page.locator('#nav button').all():
                                self.assertGreaterEqual(b.bounding_box()['height'],44)
                            if width<=700:
                                nav=page.locator('#nav').bounding_box()
                                self.assertAlmostEqual(nav['y']+nav['height'],height,delta=1)
                            else:
                                self.assertEqual(round(page.locator('#nav').bounding_box()['x']),0)
                        layout()
                        expect(page.locator('.balance strong')).to_have_text('Ilimitado' if role=='admin' else '7')
                        expect(page.locator('.platformRow')).to_have_count(4)
                        self.assertEqual(sum(int(r.get_attribute('data-platform-count')) for r in page.locator('.platformRow').all()),5)
                        expect(page.locator('.platformRow').filter(has_text='Android TV').get_by_role('img')).to_have_attribute('aria-label','Android TV: 40% dos aparelhos')
                        expect(page.locator('.platformRow').filter(has_text='Não identificada')).to_have_count(1)
                        for kind,total in [('all',5),('active',2),('soon',1),('expired',1),('blocked',1),('pending',1)]:
                            metric=page.locator('.metrics [data-filter='+kind+']')
                            expect(metric.locator('strong')).to_have_text(str(total))
                            metric.click()
                            expect(page.locator('.client')).to_have_count(total)
                            expect(page.locator('.filterbar [data-filter='+kind+']')).to_have_attribute('aria-pressed','true')
                            layout()
                            for button in page.locator('.clientActions button').all():
                                self.assertGreaterEqual(button.bounding_box()['height'],44)
                            page.locator('[data-nav=home]').click()
                        page.locator('[data-nav=activate]').click()
                        expect(page.locator('#m3uUrl')).to_have_attribute('required','')
                        expect(page.locator('#activate')).to_have_text('Ativar mensal (30 dias)')
                        layout()
                        page.locator('[data-nav=resellers]').click()
                        expect(page.locator('#newReseller')).to_be_visible()
                        layout()
                        page.locator('[data-finance=history]').click()
                        expect(page.locator('#historyPeriod')).to_be_visible()
                        layout()
                        self.assertEqual(errors,[])
                        self.assertEqual(posts,[], 'Reading metrics or navigating must never modify customer data')
                        if role=='admin' and width in (390,1280) and os.getenv('WV_ADMIN_PREMIUM_SCREENSHOTS'):
                            page.locator('[data-nav=home]').click()
                            page.mouse.move(width-2,2)
                            page.wait_for_timeout(220)  # screenshot after the short visual transition, no hover
                            page.screenshot(path=f"admin-premium-{width}.png",full_page=width>700)
                            if width==1280:
                                for tab in ('clients','activate','resellers'):
                                    page.locator('[data-nav='+tab+']').click()
                                    if tab=='resellers':
                                        page.locator('[data-finance=network]').click()
                                        expect(page.locator('#newReseller')).to_be_visible()
                                    page.mouse.move(width-2,2)
                                    page.wait_for_timeout(220)
                                    page.screenshot(path=f"admin-premium-{tab}.png",full_page=True)
                        page.close()
            browser.close()
