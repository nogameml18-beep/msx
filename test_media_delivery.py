"""Direct delivery must be explicit and never expose reusable credentials."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import server
from media_delivery import EgressBudget, EgressLimit, direct_artwork


class DeliveryPolicyTests(unittest.TestCase):
    def play(self,url,*,relay=True,protected=False):
        handler=SimpleNamespace(origin=lambda:'https://tv.whovision.online',
                                send=lambda code,body,**kw:(code,body),
                                parental_access=lambda *args:server.parental.Access(False,False,True,0),
                                parental_require=lambda policy,adult:None)
        with patch.object(server,'connect'), patch.object(server.parental,'media_permitted',return_value=True):
            return server.Handler.tv_play_result(handler,{'url':url},
            {'tv_relay':relay,'tv_protected':protected},
            {'code':'test-device','force_logout_at':None},'test-owner','test-revision','xtream','session')

    def test_direct_is_only_for_explicit_public_https_namespaces(self):
        with patch.dict(os.environ,{'WV_DIRECT_MEDIA_ORIGINS':'https://videos.example.org/public-media/'}), \
                patch.object(server.TV_MEDIA,'issue',return_value='/api/device/tv-media/opaque/demo.ts') as issue:
            direct='https://videos.example.org/public-media/demo.ts'
            self.assertEqual(self.play(direct),(200,{'url':direct}))
            issue.assert_not_called()
            for restricted in ('https://videos.example.org/live/account/password/demo.ts',
                               'https://videos.example.org/public-media/demo.ts?password=private',
                               'https://videos.example.org/public-media-elsewhere/demo.ts',
                               'https://videos.example.org.attacker.test/public-media/demo.ts',
                               'http://videos.example.org/public-media/demo.ts'):
                code,row=self.play(restricted,relay=False,protected=True)
                self.assertEqual(code,200)
                self.assertEqual(row['url'],'https://tv.whovision.online/api/device/tv-media/opaque/demo.ts')
                self.assertNotIn('videos.example',str(row))
            self.assertEqual(issue.call_count,5)

    def test_strict_mode_preserves_direct_but_never_leaks_private_url(self):
        with patch.dict(os.environ,{'WV_MEDIA_RELAY_FALLBACK':'false',
                                     'WV_DIRECT_MEDIA_ORIGINS':'https://videos.example.org/public/'}), \
                patch.object(server.TV_MEDIA,'issue') as issue:
            asset='https://media.example.org/live/private/account/42.m3u8'
            code,row=self.play(asset)
            self.assertEqual(code,503)
            self.assertNotIn('private',str(row))
            direct='https://videos.example.org/public/example.m3u8'
            self.assertEqual(self.play(direct),(200,{'url':direct}))
            issue.assert_not_called()
            self.assertEqual(self.play(asset,relay=False),(200,{'url':asset}))

    def test_shared_budget_window_and_zero_limit(self):
        now=[5]
        transfer=EgressBudget(clock=lambda:now[0],limit=10)
        transfer.reserve(5)
        transfer.reserve(5)
        with self.assertRaises(EgressLimit):transfer.reserve(1)
        now[0]+=3600
        transfer.reserve(10)
        self.assertFalse(EgressBudget(limit=0).allows(1))

    def test_trusted_artwork_never_emits_proxy_in_strict_mode(self):
        from artwork_thumbs import ArtworkThumbs
        with patch.dict(os.environ,{'WV_ARTWORK_PROXY_FALLBACK':'false',
                                     'WV_DIRECT_ARTWORK_ORIGINS':'https://img.example.org/public/'}):
            asset='https://img.example.org/public/show.jpg'
            svg='https://img.example.org/public/show.svg'
            self.assertEqual(direct_artwork(asset),asset)
            self.assertEqual(direct_artwork(svg),svg)
            self.assertEqual(direct_artwork(svg+'?password=private'),'')
            self.assertEqual(direct_artwork(asset,('show.jpg',)),'')
            self.assertEqual(direct_artwork('https://other.example.org/public/show.svg'),'')
            self.assertEqual(direct_artwork('https://image.tmdb.org/t/p/original/show.jpg',backdrop=True),
                             'https://image.tmdb.org/t/p/w780/show.jpg')
            self.assertEqual(ArtworkThumbs().issue('http://provider.example.org/posters/demo.png',
                                                 ('device','owner','rev')),'')
