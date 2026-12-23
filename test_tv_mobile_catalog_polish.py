"""Touch catalog and details geometry on the /tv phone surface."""
import contextlib
import io
import json
import re
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

import server
import test_tv_mobile_portrait as portrait


class MobileCatalogPolishTests(unittest.TestCase):
    setUp = portrait.MobilePortraitTests.setUp
    open_page = portrait.MobilePortraitTests.open_page
    phone = portrait.MobilePortraitTests.phone
    assert_no_overflow = portrait.MobilePortraitTests.assert_no_overflow

    def test_catalog_and_dialog_are_touch_sized_and_clear_of_navigation(self):
        for size in portrait.MobilePortraitTests.WIDTHS:
            with self.subTest(size=size):
                page = self.phone(size)
                page.goto(self.origin + '/tv')
                nav = page.locator('#mobileNav')
                for tab in ('movie', 'series'):
                    nav.locator(f'[data-nav={tab}]').tap()
                    categories = page.locator('.vodCategories .liveScroll')
                    grid = page.locator('.vodGrid')
                    card = grid.locator('.tile').first
                    expect(card).to_be_visible()
                    trigger=page.locator('.wvCompactCategoryTrigger');expect(trigger).to_have_attribute('aria-expanded','false');trigger.tap()
                    expect(categories).to_have_css('overflow-y', 'auto')
                    page.get_by_role('dialog',name='Categorias do catálogo').get_by_role('button',name='Fechar categorias').tap()
                    expect(page.locator('select[aria-label=Categoria]:visible')).to_have_count(0)
                    expect(grid).to_have_css('gap', '11px')
                    self.assertEqual(len(grid.evaluate('e=>getComputedStyle(e).gridTemplateColumns').split()), 3)
                    box = card.locator('.poster').bounding_box()
                    self.assertAlmostEqual(box['height'], 1.5 * box['width'], delta=1)
                    card.tap()
                    expect(page.locator('#detail')).to_be_visible()
                    container=page.locator('#detail > #wvMovieDetails:visible, #detail > .detailCinema:visible')
                    expect(container).to_have_count(1)
                    rect=container.bounding_box()
                    # Both premium detail views are immersive on phones.
                    expect(nav).to_be_hidden()
                    self.assertAlmostEqual(rect['y'],0,delta=1)
                    self.assertAlmostEqual(rect['height'],size[1],delta=2)
                    # Details can replace the action while loading. Measure the
                    # visible button in the same frame, not a detached element.
                    height = page.wait_for_function('''() => {
                        const play = document.querySelector('#detailPlay')
                        if (!play || getComputedStyle(play).visibility !== 'visible') return false
                        return play.getBoundingClientRect().height || false
                    }''').json_value()
                    self.assertGreaterEqual(height, 48)
                    page.locator('#detailClose').tap()
                    expect(page.locator('#detail')).to_be_hidden()
                    self.assert_no_overflow(page)
                page.close()

    def test_series_details_opens_vertical_seasons_and_episodes(self):
        @contextlib.contextmanager
        def provider(url):
            action = parse_qs(urlsplit(url).query).get('action', [''])[0]
            if action == 'get_series_info':
                yield io.BytesIO(json.dumps({'episodes': {
                    '1': [{'id': '81', 'title': 'Piloto', 'episode_num': 1, 'container_extension': 'mp4'}],
                    '2': [{'id': '82', 'title': 'Estreia', 'episode_num': 1, 'container_extension': 'mp4'}],
                }}).encode())
            else:
                with portrait.fixture.public_art_provider(url) as response:
                    yield response
        server.CATALOG_V3.direct.opener = provider
        for size in portrait.MobilePortraitTests.WIDTHS:
            with self.subTest(size=size):
                page = self.phone(size)
                page.goto(self.origin + '/tv')
                page.locator('#mobileNav [data-nav=series]').tap()
                page.locator('.vodGrid .tile').first.tap()
                show_seasons = page.locator('#detailPlay')
                expect(show_seasons).to_have_text('Ver temporadas')
                show_seasons.tap()
                expect(page.locator('#detail')).to_be_hidden()
                tabs = page.locator('.episodeCinema .seasonTabs')
                expect(tabs).to_have_css('flex-direction', 'column')
                season = tabs.get_by_role('button', name='Temporada 2')
                self.assertGreaterEqual(season.bounding_box()['height'], 48)
                season.tap()
                expect(season).to_have_attribute('aria-pressed', 'true')
                episode = page.locator('.episodeList .episodeButton')
                expect(episode).to_contain_text('Estreia')
                self.assertGreaterEqual(episode.bounding_box()['height'], 48)
                episode.scroll_into_view_if_needed()
                box = episode.bounding_box()
                self.assertLessEqual(box['y'] + box['height'], page.locator('#mobileNav').bounding_box()['y'])
                self.assert_no_overflow(page)
                page.close()

    def test_recent_search_can_be_reopened_by_touch(self):
        for size in portrait.MobilePortraitTests.WIDTHS:
            with self.subTest(size=size):
                page = self.phone(size)
                page.goto(self.origin + '/tv')
                shortcut = page.locator('#searchShortcut')
                field = page.locator('#search')
                shortcut.tap()
                expect(field).to_be_focused()
                expect(page.get_by_text('Buscas recentes', exact=True)).to_be_visible()
                # Headless Chromium has no OS keyboard. Simulate its real
                # VisualViewport resize event while the search input is focused.
                page.evaluate('''() => {
                  Object.defineProperty(visualViewport, 'height', {configurable:true, value:innerHeight-240});
                  visualViewport.dispatchEvent(new Event('resize'));
                }''')
                expect(page.locator('#mobileNav')).to_have_css('bottom','240px')
                self.assertLessEqual(page.locator('#mobileNav').bounding_box()['y']+
                                     page.locator('#mobileNav').bounding_box()['height'],size[1]-240+1)
                page.evaluate('''() => {
                  delete visualViewport.height;
                  visualViewport.dispatchEvent(new Event('resize'));
                }''')
                expect(page.locator('#mobileNav')).to_have_css('bottom','0px')
                field.fill('Aurora')
                field.press('Enter')
                expect(page.locator('.searchGroup[data-result-kind=movie] .tile').first).to_be_visible()
                expect(page.locator('#wvMobileSearchRecent')).to_be_hidden()
                page.reload()
                shortcut.tap()
                page.locator('#wvMobileSearchRecent').get_by_role('button', name=re.compile('aurora', re.I)).tap()
                expect(field).to_have_value(re.compile('aurora', re.I))
                expect(page.locator('.searchGroup[data-result-kind=movie] .tile').first).to_be_visible()
                self.assert_no_overflow(page)
                page.reload()
                shortcut.tap()
                recent = page.locator('#wvMobileSearchRecent')
                expect(recent).to_be_visible()
                page.set_viewport_size(dict(width=size[1], height=size[0]))
                expect(recent).to_be_hidden()
                self.assertEqual(page.evaluate("document.body.style.getPropertyValue('--wv-phone-keyboard')"), '')
                page.close()

    def test_live_preview_stays_pinned_when_channels_scroll_and_sports_uses_grid(self):
        @contextlib.contextmanager
        def provider(url):
            action = parse_qs(urlsplit(url).query).get('action', [''])[0]
            if action == 'get_live_categories':
                result = [{'category_id': str(n), 'category_name': f'Esportes {n}'}
                          for n in range(1, 8)]
            elif action == 'get_live_streams':
                result = [{'stream_id': n, 'category_id': '1', 'name': f'Canal Esportivo {n:02d}',
                           'stream_icon': 'https://image.tmdb.org/t/p/w185/live.jpg'}
                          for n in range(20, 40)]
            else:
                with portrait.fixture.public_art_provider(url) as response:
                    yield response
                return
            yield io.BytesIO(json.dumps(result).encode())
        server.CATALOG_V3.direct.opener = provider
        for size in portrait.MobilePortraitTests.WIDTHS:
            with self.subTest(size=size):
                page = self.phone(size)
                page.goto(self.origin + '/tv')
                nav = page.locator('#mobileNav')
                nav.locator('[data-nav=live]').tap()
                preview = page.locator('.wvPreviewStage')
                channel_list = page.locator('.wvUnifiedShell .liveChannels .liveScroll')
                expect(channel_list.locator('.channelButton').first).to_be_visible()
                box = preview.bounding_box()
                self.assertAlmostEqual(box['width'] / box['height'], 16/9, delta=.06)
                self.assertGreaterEqual(page.locator('#wvMobileLiveFull').bounding_box()['height'], 48)
                categories = page.locator('.wvUnifiedShell .liveCategories .liveScroll')
                expect(categories).to_be_hidden()
                filters = page.locator('.wvLivePhoneFilters')
                filters.locator('button').first.tap()
                category_sheet = page.get_by_role('dialog', name='Categorias de canais')
                expect(category_sheet).to_be_visible()
                expect(category_sheet.locator('[aria-pressed=true]')).to_be_visible()
                category_sheet.get_by_role('button', name='Fechar').tap()
                expect(category_sheet).to_have_count(0)
                filters.get_by_role('button', name='Pesquisar canais').tap()
                search = page.get_by_role('dialog', name='Pesquisar canais')
                search.get_by_role('searchbox').fill('Canal Esportivo 02')
                results = channel_list.locator('.channelButton')
                expect(results).to_have_count(1)
                expect(preview).to_be_hidden()
                results.first.tap()
                expect(search).to_have_count(0)
                expect(results.first).to_have_attribute('aria-pressed','true')
                expect(filters.locator('button').first).to_contain_text('Pesquisa')
                filters.locator('button').first.tap()
                page.get_by_role('dialog', name='Categorias de canais').get_by_role('button',name=re.compile(r'^Todos')).tap()
                expect(results).to_have_count(20)
                self.assertGreater(channel_list.evaluate('e=>{e.scrollTop=e.scrollHeight;return e.scrollTop}'), 0)
                self.assertAlmostEqual(preview.bounding_box()['y'], box['y'], delta=1)
                last = channel_list.locator('.channelButton').last.bounding_box()
                self.assertLessEqual(last['y'] + last['height'], nav.bounding_box()['y'])
                expect(page.locator('#video')).to_have_count(1)
                nav.locator('[data-nav=sport]').tap()
                sports = page.locator('.liveCinema .liveChannels .liveScroll')
                expect(sports.locator('.channelButton').first).to_be_visible()
                expect(sports).to_have_css('gap', '10px')
                self.assertEqual(len(sports.evaluate('e=>getComputedStyle(e).gridTemplateColumns').split()), 3)
                self.assert_no_overflow(page)
                page.close()
