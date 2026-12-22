"""Chromium contract for the Home utility row and its TV subpages."""
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_controls as fixtures


class HomeUtilityNavigationTests(unittest.TestCase):
    setUp = fixtures.HomeTvControlsTests.setUp

    def expect_cursor(self, target):
        page = self.page
        expect_home_focus(target)
        expect(page.locator('.tv-focused')).to_have_count(1)
        page.wait_for_function("""button => {
            const rect=button.getBoundingClientRect(), bar=document.querySelector('.top').getBoundingClientRect();
            return rect.top>=Math.max(0,bar.bottom-1) && rect.bottom<=innerHeight+1 &&
                rect.left>=0 && rect.right<=innerWidth+1 &&
                getComputedStyle(button).outlineWidth==='4px';
        }""", arg=target.element_handle(), timeout=3500)

    def test_compact_my_list_route_removes_giant_utility_blocks(self):
        page=self.page
        later=page.locator('#wvLaterShortcut')
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(resolution=(width,height)):
                page.set_viewport_size({'width':width,'height':height})
                expect(page.locator('.homeUtilities')).to_have_count(0)
                expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
                expect(page.locator('[data-personal=later]')).to_contain_text('Minha Lista')
                later.focus()
                root=page.locator('.wvHomeView').element_handle()
                page.keyboard.press('Enter')
                expect(page.get_by_role('heading',name='Assistir mais tarde',exact=True)).to_be_visible()
                expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.',exact=True)).to_be_visible()
                back=page.get_by_role('button',name='Voltar ao início',exact=True)
                self.expect_cursor(back)
                page.keyboard.press('Enter')
                expect_home_focus(later)
                self.assertTrue(page.locator('.wvHomeView').evaluate('(now,root)=>now===root',root))
        self.assertEqual(self.errors,[])

    def test_watch_later_saved_card_removal_keeps_remote_in_subpage(self):
        page=self.page
        page.locator('.homeHero .heroInfoButton').click()
        page.locator('#detailLater').click()
        page.keyboard.press('Escape')
        later=page.locator('#wvLaterShortcut')
        later.focus()
        page.keyboard.press('Enter')
        card=page.locator('.laterCard .tile').first
        remove=page.locator('.laterCard .seeAll').first
        back=page.locator('#wvLaterBack')
        self.expect_cursor(card)
        page.keyboard.press('ArrowDown');self.expect_cursor(remove)
        page.keyboard.press('ArrowDown');self.expect_cursor(back)
        page.keyboard.press('ArrowUp');self.expect_cursor(remove)
        page.keyboard.press('Enter')
        expect(page.locator('.laterCard')).to_have_count(0)
        self.expect_cursor(back)
        page.keyboard.press('Backspace')
        self.expect_cursor(later)
        self.assertEqual(self.errors,[])
