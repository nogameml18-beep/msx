from tv_browser_test_setup import expect_catalog_focus
"""Selected category, sort and card identity survive real movie and episode playback."""
import re
import subprocess
import unittest

from playwright.sync_api import expect

import test_tv_home_controls as fixture


class VodCatalogPlaybackTests(unittest.TestCase):
    setUp = fixture.HomeTvControlsTests.setUp

    def test_movie_and_episode_return_without_rebuilding_catalog(self):
        page = self.page
        media = self.folder/'vod-return.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=15',
                        '-t','5','-c:v','libx264','-pix_fmt','yuv420p','-movflags','faststart',str(media)],
                       check=True)
        payload = media.read_bytes()
        def movie(route):
            headers={'Accept-Ranges':'bytes'}
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
            if match:
                start=int(match[1]);end=min(len(payload)-1,int(match[2])) if match[2] else len(payload)-1
                headers['Content-Range']=f'bytes {start}-{end}/{len(payload)}'
                route.fulfill(status=206,headers=headers,content_type='video/mp4',body=payload[start:end+1])
            else:
                route.fulfill(status=200,headers=headers,content_type='video/mp4',body=payload)
        page.route('http://example.invalid/movie/**',movie)
        page.route('http://example.invalid/series/**',movie)
        for kind,label,resolution in (('movie','Lançamentos',(1280,720)),('series','Geral',(1920,1080))):
            with self.subTest(kind=kind):
                page.set_viewport_size(dict(zip(('width','height'),resolution)))
                page.locator(f'#topNav [data-nav={kind}]').click()
                root=page.locator('.wvVodCatalog')
                category=root.locator('.wvVodCategory').filter(has_text=label)
                expect(category).to_have_count(1)
                category.click()
                order=root.locator('#wvVodOrder')
                order.focus();page.keyboard.press('Enter')
                expect(order).to_have_accessible_name(re.compile(r'Ordenação:\s*Z[–-]A'))
                expect(root.locator('.wvVodViewport')).not_to_have_attribute('aria-busy','true')
                card=root.locator('.wvVodCard').nth(1)
                expect(card).to_be_visible()
                key=card.get_attribute('data-item-key')
                position=card.get_attribute('data-vod-index')
                title=card.locator('.wvVodCardTitle').inner_text()
                original=root.element_handle()
                card.focus();page.keyboard.press('Enter')
                expect(page.locator('#detailTitle')).to_contain_text(title)
                if kind=='series':
                    back=page.locator('.wvSeriesDetailTop #detailClose')
                    port=page.locator('.wvSeriesDetailPort')
                    expect(back).to_have_accessible_name('Voltar')
                    expect(port).to_be_visible()
                    self.assertLess(back.bounding_box()['y']+back.bounding_box()['height'],port.bounding_box()['y'])
                    back.click()
                    expect_catalog_focus(root.locator(f'.wvVodCard[data-item-key="{key}"][data-vod-index="{position}"]'))
                    page.keyboard.press('Enter')
                    expect(back).to_be_visible()
                page.locator('#detailPlay').click()
                if kind=='series':
                    season=page.get_by_role('button',name='Temporada 2',exact=True)
                    expect(season).to_be_visible()
                    season.click()
                    episode=page.locator('.episodeButton').filter(has_text='Temporada 2 estreia')
                    episode.click()
                page.wait_for_function("""v=>v.videoWidth>0&&v.currentTime>0.1""",
                                       arg=page.locator('#video').element_handle(),timeout=9000)
                page.keyboard.press('Escape')
                if kind=='series':
                    expect(episode).to_be_focused()
                    page.keyboard.press('Escape')
                expect(root).to_be_visible()
                self.assertTrue(root.evaluate('(now,previous)=>now===previous',original))
                expect(category).to_have_attribute('aria-pressed','true')
                expect(order).to_have_accessible_name(re.compile(r'Ordenação:\s*Z[–-]A'))
                expect_catalog_focus(root.locator(f'.wvVodCard[data-item-key="{key}"][data-vod-index="{position}"]'))
                expect(page.locator('.tv-focused')).to_have_count(1)
                page.keyboard.press('Escape')
                page.keyboard.press('Escape')
                expect(page.locator('#topNav [data-nav=home]')).to_be_focused()
        self.assertEqual(self.errors,[])
