"""The signed item token cannot alter adult classification by supplying another group."""
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import server
import xtream_direct
import test_tv_https_relay as fixtures

class XtreamParentalTests(unittest.TestCase):
    setUp=fixtures.TvHttpsRelayTests.setUp
    start_http=fixtures.TvHttpsRelayTests.start_http
    exchange=fixtures.TvHttpsRelayTests.exchange
    post=fixtures.TvHttpsRelayTests.post

    def test_item_token_and_series_parent_are_authorized_on_server(self):
        owner=self.device['code']
        listing=self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=m3u8'
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda _:self.source))
        self.jobs.enqueue(owner,listing)
        self.assertTrue(self.jobs.process_one())
        revision,_=self.jobs.direct_source(owner)
        direct=self.jobs.direct
        catalogs={
            'get_live_categories':[{'category_id':'1','category_name':'TV'},{'category_id':'2','category_name':'Adultos'}],
            'get_vod_categories':[{'category_id':'1','category_name':'Drama'},{'category_id':'2','category_name':'Adultos'}],
            'get_series_categories':[{'category_id':'1','category_name':'Series'},{'category_id':'2','category_name':'Adultos'}],
            'get_live_streams':[{'stream_id':'2','name':'Canal','category_id':'1','category_ids':['2']}],
            'get_vod_streams':[{'stream_id':'1','name':'Filme','category_id':'1','is_adult':1}],
            'get_series':[{'series_id':'3','name':'Series','category_id':'2'}],
            'get_series_info':{'episodes':{'1':[{'id':'4','title':'Episode','container_extension':'mp4'}]}},
        }
        def cached(owner,revision,config,action,**params):
            return catalogs[action]
        self.stack.enter_context(patch.object(direct,'_cached',cached))
        self.assertEqual(self.post('parental',{'token':self.token,'action':'setup','pin':'1234'})[0],200)
        def play(item,**extra):
            return self.post('xtream/play',dict(token=self.token,version=revision,item_token=item,**extra))
        channel=direct._token(owner,revision,'live','2')
        movie=direct._token(owner,revision,'movie','1','mp4')
        episode=direct._token(owner,revision,'episode','4','mp4',parent='3')
        for item in (channel,movie,episode):
            for fields in ({},{'category':'1','parental_filter':False,'adult_category':True}):
                code,result=play(item,**fields)
                self.assertEqual(code,403,result)
                self.assertEqual(result['error_code'],'parental_locked')
        series=direct._token(owner,revision,'series','3')
        self.assertEqual(self.post('xtream/episodes',dict(token=self.token,version=revision,item_token=series))[0],403)
        status,payload=self.post('parental',dict(token=self.token,action='unlock',pin='1234',version=revision))
        self.assertEqual(status,200,payload)
        status,result=play(movie,parental_grant=payload['grant'])
        self.assertEqual(status,200,result)
        self.assertNotIn(self.source,result['url'])
        self.assertEqual(self.exchange('GET',urlsplit(result['url']).path)[0],200)
