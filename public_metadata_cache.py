"""Optional Redis for public TMDB poster URLs, never session or provider data."""
import os
import re
import threading
import time
from urllib.parse import urlsplit


class PublicMetadataCache:
    def __init__(self, clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.client=None
        self.disabled_until=0
        self.url=''

    def _connect(self):
        url=os.environ.get('REDIS_URL','')
        if not url:return None
        try:
            parts=urlsplit(url)
            if parts.scheme not in ('redis','rediss') or not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.railway\.internal',parts.hostname or ''):
                return None
        except ValueError:return None
        with self.lock:
            if self.url!=url:self.url=url;self.client=None;self.disabled_until=0
            if self.clock()<self.disabled_until:return None
            if self.client is None:
                try:
                    import redis
                    self.client=redis.Redis.from_url(url,socket_connect_timeout=0.15,socket_timeout=0.15,
                        retry_on_timeout=False,decode_responses=True,max_connections=4)
                except Exception:self.disabled_until=self.clock()+30;return None
            return self.client

    @staticmethod
    def _key(key):
        if re.fullmatch(r'[a-f0-9]{64}',key):return 'wv:public:tmdb:poster:v1:'+key
        raise ValueError('invalid public cache key')

    def _failed(self):
        with self.lock:self.disabled_until=self.clock()+30

    def get(self,key):
        client=self._connect()
        if client is None:return None
        try:
            value=client.get(self._key(key))
            return value if isinstance(value,str) and len(value)<=240 else None
        except Exception:self._failed();return None

    def put(self,key,value):
        if not isinstance(value,str) or not re.fullmatch(r'https://image\.tmdb\.org/t/p/w185/[a-zA-Z0-9_-]{1,100}\.(?:jpe?g|png|webp|avif)',value,re.I):return
        client=self._connect()
        if client is None:return
        try:
            ttl=max(60,min(3600,int(os.environ.get('WV_REDIS_ART_TTL_SECONDS','600'))))
        except ValueError:ttl=600
        try:client.setex(self._key(key),ttl,value)
        except Exception:self._failed()

PUBLIC_METADATA=PublicMetadataCache()
