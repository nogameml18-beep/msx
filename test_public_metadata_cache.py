import os
import unittest
from unittest.mock import patch, Mock
from public_metadata_cache import PublicMetadataCache

class RedisPublicMetadataTests(unittest.TestCase):
    def test_private_host_only_and_fallback(self):
        cache=PublicMetadataCache()
        with patch.dict(os.environ,{'REDIS_URL':'redis://example.com:6379'}):
            self.assertIsNone(cache.get('a'*64))
        fake=Mock();fake.get.return_value='https://image.tmdb.org/t/p/w185/test.jpg'
        with patch.dict(os.environ,{'REDIS_URL':'redis://redis.railway.internal:6379','WV_REDIS_ART_TTL_SECONDS':'600'}),patch('redis.Redis.from_url',return_value=fake):
            self.assertEqual(cache.get('a'*64),fake.get.return_value)
            cache.put('a'*64,fake.get.return_value)
            fake.setex.assert_called_once_with('wv:public:tmdb:poster:v1:'+'a'*64,600,fake.get.return_value)
            cache.put('a'*64,'https://provider.example/u/p/1.jpg')
            self.assertEqual(fake.setex.call_count,1)
            fake.get.side_effect=OSError('internal')
            self.assertIsNone(cache.get('a'*64))
            self.assertIsNone(cache.get('a'*64))
            self.assertEqual(fake.get.call_count,2)
