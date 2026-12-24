import gzip
import hashlib
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import test_catalog_api as fixture
import server
import http_delivery

class HttpDeliveryTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    def get(self,path,headers=None,method='GET'):
        c=HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request(method,path,headers=headers or {})
            r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def test_static_immutable_only_matching_content_version(self):
        with TemporaryDirectory() as tmp, patch.object(server,'BASE',Path(tmp)):
            vendor=Path(tmp)/'vendor';vendor.mkdir();payload=b'var x=1;'
            (vendor/'hls.min.js').write_bytes(payload)
            version=hashlib.sha256(payload).hexdigest()[:12]
            url='/media/hls.min.js?v='+version
            status,h,body=self.get(url)
            self.assertEqual((status,body),(200,payload))
            self.assertEqual(h['Cache-Control'],'public, max-age=31536000, immutable')
            status,h,body=self.get(url,{'If-None-Match':h['ETag']})
            self.assertEqual((status,body),(304,b''))
            self.assertIn('immutable',h['Cache-Control'])
            self.assertEqual(self.get('/media/hls.min.js?v=old')[1]['Cache-Control'],'no-store')
            self.assertEqual(self.get(url,method='HEAD')[0],200)
    def test_health_and_private_entries(self):
        self.assertEqual(self.get('/health')[0],200)
        self.assertEqual(self.get('/msx/start.json')[1]['Cache-Control'],
                         'private, max-age=60, must-revalidate')
        self.assertIn('no-store',self.get('/api/admin/dashboard/summary')[1]['Cache-Control'])
    def test_gzip_catalog_only_and_quality(self):
        body=b'x'*5000
        self.assertEqual(gzip.decompress(http_delivery.compress_catalog('/api/device/catalog/page',200,'application/json',body,'gzip')[0]),body)
        for accept in ('gzip;q=0','*;q=0','br','gzip;q=0,*;q=1'):
            self.assertEqual(http_delivery.compress_catalog('/api/device/catalog/page',200,'application/json',body,accept),(body,False))
        self.assertEqual(http_delivery.compress_catalog('/api/device/status',200,'application/json',body,'gzip'),(body,False))
        self.assertEqual(http_delivery.compress_catalog('/api/device/catalog/page',401,'application/json',body,'gzip'),(body,False))
