"""Seekable fixture VOD on the real shared /tv page, without a physical TV."""
import re
import subprocess
import unittest
from playwright.sync_api import expect
import test_tv_home_controls as fixture


class VodPremiumPlayerTests(unittest.TestCase):
    setUp = fixture.HomeTvControlsTests.setUp

    def test_controls_and_seek_on_tv_and_mobile(self):
        page=self.page
        media=self.folder/'vod-controls.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10',
                        '-t','60','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p',
                        '-movflags','faststart',str(media)],check=True)
        payload=media.read_bytes()
        pending=[]
        def movie(route):
            if not pending:
                pending.append(route)
                return
            send_movie(route)
        def send_movie(route):
            headers={'Accept-Ranges':'bytes'}
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
            if match:
                start=int(match[1]);end=min(len(payload)-1,int(match[2])) if match[2] else len(payload)-1
                headers['Content-Range']=f'bytes {start}-{end}/{len(payload)}'
                route.fulfill(status=206,headers=headers,content_type='video/mp4',body=payload[start:end+1])
            else:
                route.fulfill(status=200,headers=headers,content_type='video/mp4',body=payload)
        page.route('http://example.invalid/movie/**',movie)
        page.locator('#topNav [data-nav=movie]').click()
        card=page.locator('.wvVodCard').first
        card.click()
        page.locator('#detailPlay').click()
        for _ in range(100):
            if pending:break
            page.wait_for_timeout(20)
        self.assertTrue(pending)
        expect(page.locator('#play .wvFullLoading')).to_be_visible()
        expect(page.locator('#back')).to_be_visible()
        expect(page.locator('#premiumTransport')).to_be_hidden()
        self.assertTrue(page.locator('#play .wvFullLoading').evaluate("n=>getComputedStyle(n).backgroundImage.indexOf('radial-gradient')>=0"))
        send_movie(pending[0])
        page.wait_for_function("document.querySelector('#video').currentTime>.1&&document.querySelector('#video').videoWidth>0",timeout=12000)
        page.wait_for_function("!document.getElementById('mediaSeek').disabled")
        video=page.locator('#video')
        player=page.locator('#play')
        video.evaluate('v=>v.pause()')
        page.wait_for_function("document.querySelector('#video').paused")
        before=video.evaluate('v=>v.currentTime')
        toggle=page.locator('#mediaToggle')
        toggle.focus()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#mediaForward10')).to_be_focused()
        self.assertAlmostEqual(video.evaluate('v=>v.currentTime'),before,delta=.2)
        page.keyboard.press('ArrowRight')
        expect(page.locator('#mediaMore')).to_be_focused()
        self.assertAlmostEqual(video.evaluate('v=>v.currentTime'),before,delta=.2)
        page.keyboard.press('ArrowLeft')
        expect(page.locator('#mediaForward10')).to_be_focused()
        page.keyboard.press('Enter')
        page.wait_for_function('(before)=>document.querySelector("#video").currentTime>before+8',arg=before)
        page.keyboard.press('ArrowLeft')
        expect(toggle).to_be_focused()
        page.keyboard.press('Enter')
        page.wait_for_function("!document.querySelector('#video').paused")
        page.keyboard.press('Enter')
        page.wait_for_function("document.querySelector('#video').paused")
        page.keyboard.press('ArrowUp')
        expect(page.locator('#mediaSeek')).to_be_focused()
        at=video.evaluate('v=>v.currentTime')
        page.keyboard.press('ArrowRight')
        page.wait_for_function('(at)=>document.querySelector("#video").currentTime>at+8',arg=at)
        page.keyboard.press('ArrowDown')
        expect(toggle).to_be_focused()

        for width,height in ((960,540),(1280,720),(1920,1080),(360,800)):
            with self.subTest(size=(width,height)):
                page.set_viewport_size({'width':width,'height':height})
                for selector in ('#mediaBack10','#mediaToggle','#mediaForward10','#mediaMore'):
                    control=page.locator(selector)
                    expect(control).to_be_visible()
                    box=control.bounding_box()
                    self.assertGreaterEqual(box['x'],-1)
                    self.assertGreaterEqual(box['y'],-1)
                    self.assertLessEqual(box['x']+box['width'],width+1)
                    self.assertLessEqual(box['y']+box['height'],height+1)
                expect(page.locator('#playDiagnostics')).to_be_hidden()
                expect(page.locator('#mediaTracks')).to_be_hidden()
                page.locator('#mediaMore').click()
                expect(page.get_by_role('heading',name='Opções de reprodução')).to_be_visible()
                expect(page.get_by_role('button',name='Áudio e legendas',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='Informações técnicas',exact=True)).to_be_visible()
                timer=page.get_by_role('button',name=re.compile('Temporizador:'))
                expect(timer).to_be_visible()
                timer.click()
                self.assertNotEqual(timer.inner_text(),'Temporizador: Desativado')
                page.get_by_role('button',name='Fechar',exact=True).click()
        page.set_viewport_size({'width':1280,'height':720})
        page.locator('#back').focus()
        page.keyboard.press('Enter')
        expect(player).to_be_hidden()
        expect(page.locator('#catalog')).to_be_visible()
        self.assertEqual(self.errors,[])


if __name__=='__main__':
    unittest.main()
