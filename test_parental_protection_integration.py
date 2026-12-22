"""End-to-end authenticated parental policy, not a front-end hiding flag."""
import io
import json
import time
import unittest
from urllib.parse import urlsplit

import server
import test_tv_https_relay as fixtures


class ParentalProtectionIntegrationTests(unittest.TestCase):
    setUp=fixtures.TvHttpsRelayTests.setUp
    start_http=fixtures.TvHttpsRelayTests.start_http
    exchange=fixtures.TvHttpsRelayTests.exchange
    post=fixtures.TvHttpsRelayTests.post

    def prepare(self):
        self.m3u=(f'#EXTM3U\n'
                  f'#EXTINF:-1 group-title="Abertos",Canal seguro\n{self.source}/stream.ts\n'
                  f'#EXTINF:-1 group-title="Adultos",Canal restrito\n{self.source}/quality/secret.ts\n'
                  f'#EXTINF:-1 group-title="Filmes Adultos",Filme restrito\n{self.source}/movie/fixture/adult.mp4\n'
                  f'#EXTINF:-1 group-title="Series Adultos",Serie restrita S01E01\n{self.source}/series/fixture/adult.mp4\n'
                  f'#EXTINF:-1 group-title="Drama" tvg-rating="18+",Filme certificado\n{self.source}/movie/fixture/rated.mp4\n').encode()
        self.revision,self.rows=fixtures.TvHttpsRelayTests.setup_m3u(self)

    def operation(self,action,**extra):
        status,data=self.post('parental',{'token':self.token,'action':action,**extra})
        return status,data

    def playback(self,seq,**extra):
        return self.post('catalog/play',{'token':self.token,'version':self.revision,
                                        'seq':seq,**extra})

    def test_pin_protects_all_kinds_and_cannot_be_bypassed_by_client_flags(self):
        self.prepare()
        def live_total():
            status,page=self.post('catalog/page',{'token':self.token,'version':self.revision,'kind':'live','live_index':True,'parental_filter':True})
            self.assertEqual(status,200,page)
            return page['count']
        self.assertEqual(live_total(),2)
        status,policy=self.operation('setup',pin='3947')
        self.assertEqual(status,200,policy)
        self.assertTrue(policy['enabled'])
        self.assertEqual(live_total(),1)
        self.assertNotIn('3947',json.dumps(policy))
        status,safe=self.playback(1,tv_relay=True)
        self.assertEqual(status,200,safe)
        for seq in (2,3,4,5):
            with self.subTest(seq=seq):
                for flags in ({'parental_filter':False,'adult_category':True},
                              {'tv_protected':False,'tv_relay':False}):
                    code,body=self.playback(seq,**flags)
                    self.assertEqual(code,403,body)
                    self.assertEqual(body.get('error_code'),'parental_locked')
                    self.assertNotIn('url',body)
        code,page=self.post('catalog/page',{'token':self.token,'version':self.revision,
                      'kind':'movie','category':'Drama','parental_filter':False,'adult_category':True})
        if code==200:
            self.assertFalse(any(row.get('seq')==5 for row in page['items']))
        else:
            self.assertEqual(code,403,page)
        code,body=self.operation('unlock',pin='1234',version=self.revision)
        self.assertEqual(code,403,body)
        self.assertNotIn('grant',body)
        code,body=self.operation('unlock',pin='3947',version=self.revision)
        self.assertEqual(code,200,body)
        grant=body['grant']
        self.assertTrue(grant)
        code,mixed=self.post('catalog/vod-browse',{'token':self.token,'version':self.revision,'kind':'movie',
            'category':'Drama','parental_filter':True,'parental_grant':grant,'limit':36})
        self.assertEqual(code,200,mixed)
        self.assertEqual([row['seq'] for row in mixed['items']],[5])
        self.assertTrue(mixed['items'][0]['adult'])
        code,home=self.post('catalog/home',{'token':self.token,'version':self.revision,'kind':'movie',
            'parental_filter':False,'parental_grant':grant})
        self.assertEqual(code,200,home)
        self.assertNotIn('Filme certificado',json.dumps(home,ensure_ascii=False))
        code,media=self.playback(3,parental_grant=grant,tv_relay=False,tv_protected=False)
        self.assertEqual(code,200,media)
        self.assertNotIn('media-fixture.invalid',json.dumps(media))
        path=urlsplit(media['url']).path
        self.assertTrue(path.startswith('/api/device/tv-media/'))
        self.assertEqual(self.exchange('GET',path)[0],200)
        self.assertEqual(self.operation('lock')[0],200)
        self.assertIn(self.exchange('GET',path)[0],(401,403,404,410))
        code,body=self.playback(3,parental_grant=grant,tv_relay=True)
        self.assertEqual(code,403,body)
        self.assertEqual(self.operation('disable',pin='1234')[0],403)
        self.assertEqual(self.operation('change',pin='3947',new_pin='6785')[0],200)
        self.assertEqual(self.operation('unlock',pin='3947',version=self.revision)[0],403)
        self.assertEqual(self.operation('disable',pin='6785')[0],200)
        self.assertEqual(live_total(),2)
        self.assertEqual(self.playback(3,tv_relay=True)[0],200)
        self.assertEqual(self.operation('enable',pin='6785')[0],200)
        self.assertEqual(self.playback(3,tv_relay=True)[0],403)

if __name__=='__main__':
    unittest.main()
