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

    def test_utility_shortcuts_share_one_row_and_both_subpages_take_focus(self):
        page = self.page
        surprise=page.locator('#wvSurpriseShortcut')
        later=page.locator('#wvLaterShortcut')
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(resolution=(width,height)):
                page.set_viewport_size({'width':width,'height':height})
                surprise.focus()
                self.expect_cursor(surprise)
                root=page.locator('.wvHomeView').element_handle()
                page.keyboard.press('ArrowRight')
                self.expect_cursor(later)
                page.keyboard.press('ArrowLeft')
                self.expect_cursor(surprise)
                page.keyboard.press('Enter')
                expect(page.get_by_role('heading', name='Sessão Surpresa')).to_be_visible()
                film=page.get_by_role('button',name='Escolher um filme')
                show=page.get_by_role('button',name='Escolher uma série')
                back=page.get_by_role('button',name='Voltar ao início',exact=True)
                self.expect_cursor(film)
                page.keyboard.press('ArrowRight');self.expect_cursor(show)
                page.keyboard.press('ArrowRight');self.expect_cursor(back)
                page.keyboard.press('ArrowRight');self.expect_cursor(back)
                page.keyboard.press('ArrowLeft');self.expect_cursor(show)
                page.keyboard.press('ArrowLeft');self.expect_cursor(film)
                page.keyboard.press('Enter')
                watch=page.get_by_role('button',name='▶ Assistir agora')
                self.expect_cursor(watch)
                page.keyboard.press('ArrowRight')
                self.expect_cursor(page.get_by_role('button',name='Ver detalhes'))
                page.keyboard.press('Escape')
                self.expect_cursor(surprise)
                self.assertTrue(page.locator('.wvHomeView').evaluate('(now,root)=>now===root',root))
                page.keyboard.press('ArrowRight')
                self.expect_cursor(later)
                page.keyboard.press('Enter')
                expect(page.get_by_role('heading',name='Assistir mais tarde',exact=True)).to_be_visible()
                expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.',exact=True)).to_be_visible()
                self.expect_cursor(back)
                page.keyboard.press('ArrowLeft');self.expect_cursor(back)
                page.keyboard.press('ArrowDown');self.expect_cursor(back)
                page.keyboard.press('Enter')
                self.expect_cursor(later)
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
