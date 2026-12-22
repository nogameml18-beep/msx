"""Transient provider failures cannot become generic HTTP 400 during live authorization."""
import json
import unittest
from unittest.mock import patch
from catalog_jobs import TemporaryCatalogError
import test_tv_live_controls as fixture

class LiveRetryHTTPTests(unittest.TestCase):
    setUp=fixture.LiveTvControlsTests.setUp
    start_http=fixture.LiveTvControlsTests.start_http
    exchange=fixture.LiveTvControlsTests.exchange
    post=fixture.LiveTvControlsTests.post
    configure_live=fixture.LiveTvControlsTests.configure_live
    def test_resolve_and_play_keep_retry_after(self):
        self.configure_live()
        owner=self.device['code'];revision,_=self.jobs.direct_source(owner)
        signed=self.jobs.direct._token(owner,revision,'live','100')
        for method,endpoint,extra in [
                ('resolve_item','resolve',{'kind':'live','category':'1','id':'100'}),
                ('playback','play',{'item_token':signed,'category':'1','live_open':True})]:
            for status in (429,503):
                with self.subTest(endpoint=endpoint,status=status),patch.object(self.jobs.direct,method,side_effect=TemporaryCatalogError('credential PRIVATE',status,12)):
                    result,body,headers=self.exchange('POST','/api/device/xtream/'+endpoint,
                        {'token':self.token,'version':revision,**extra})
                    self.assertEqual(result,status)
                    self.assertEqual(headers.get('Retry-After'),'12')
                    self.assertEqual(json.loads(body)['retry_after_ms'],12000)
                    self.assertNotIn(b'PRIVATE',body)

if __name__=='__main__': unittest.main()
