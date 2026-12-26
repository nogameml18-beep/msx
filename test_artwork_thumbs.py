import io
from email.message import Message
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image
import artwork_thumbs as thumbs


def artwork(fmt='PNG'):
    b=io.BytesIO()
    Image.new('RGB',(1024,1536),'#663399').save(b,fmt)
    return b.getvalue()


class ArtworkThumbTests(unittest.TestCase):
    def test_opaque_scoped_reference_sizes_and_expiry(self):
        now=[17]
        fetch=MagicMock(return_value=(artwork(),'image/png'))
        cache=thumbs.ArtworkThumbs(fetch=fetch,clock=lambda:now[0])
        scope=('device','catalog','r1')
        url='https://covers.example.org/posters/public.png'
        first=cache.issue(url,scope)
        self.assertTrue(first.startswith(thumbs.PREFIX))
        self.assertNotIn('example.org',first)
        self.assertEqual(cache.issue(url,scope),first)
        self.assertNotEqual(cache.issue(url,('another','catalog','r1')),first)
        ticket=first.removeprefix(thumbs.PREFIX)
        grant=cache.grant(ticket)
        self.assertEqual(grant[2],scope)
        payload=cache.render(grant)
        with Image.open(io.BytesIO(payload)) as converted:
            self.assertEqual(converted.format,'JPEG')
            self.assertLessEqual(converted.width,480)
            self.assertLessEqual(converted.height,720)
            self.assertGreater(converted.width,320)
        self.assertEqual(cache.render(grant),payload)
        fetch.assert_called_once()
        now[0]+=thumbs.TICKET_AGE+1
        self.assertIsNone(cache.grant(ticket))

    def test_static_asset_and_credentials_validation(self):
        for raw in ('file:///logo.png','https://covers.example.org/logo.png',
                'https://covers.example.org/images/logo.png?token=foo',
                'http://covers.example.org:8080/images/logo.png',
                'https://name:password@covers.example.org/images/logo.png',
                'https://covers.example.org/images/logo.png#x',
                'https://image.tmdb.org/t/p/original/example.jpg'):
            with self.subTest(raw=raw):self.assertIsNone(thumbs.static_url(raw))
        self.assertIsNone(thumbs.static_url('https://covers.example.org/images/accounts/token1234/logo.png',('token1234',)))
        self.assertIsNotNone(thumbs.static_url('http://covers.example.org/images/logo.png'))

    def test_verified_tls_hostname_and_dns_pin_no_redirect(self):
        response=MagicMock()
        response.__enter__.return_value=response
        response.status=302
        response.headers=Message()
        response.headers['Content-Type']='image/jpeg'
        conn=MagicMock()
        conn.getresponse.return_value=response
        made=MagicMock()
        conn.request.side_effect=lambda *_args,**_kw:conn._create_connection(('never-used',443))
        url=thumbs.static_url('https://covers.example.org/images/logo.jpg')
        with patch.object(thumbs,'public_addresses',return_value='93.184.216.34') as dns, \
             patch.object(thumbs.http.client,'HTTPSConnection',return_value=conn) as tls, \
             patch.object(thumbs.socket,'create_connection',return_value=made) as dial:
            self.assertIsNone(thumbs.download(url))
            dns.assert_called_once_with('covers.example.org',443)
            self.assertEqual(tls.call_args.args,('covers.example.org',443))
            self.assertTrue(tls.call_args.kwargs['context'].check_hostname)
            dial.assert_called_once_with(('93.184.216.34',443),timeout=3,source_address=None)
            conn.request.assert_called_once()
            self.assertEqual(conn.request.call_args.args,('GET','/images/logo.jpg'))
            self.assertNotIn('Authorization',conn.request.call_args.kwargs['headers'])
            self.assertNotIn('Cookie',conn.request.call_args.kwargs['headers'])

    def test_non_public_destinations_do_not_open_network_connection(self):
        scope=('device','catalog','revision')
        for address in ('127.0.0.1','169.254.169.254','10.0.0.1'):
            with self.subTest(address=address):
                cache=thumbs.ArtworkThumbs()
                # Both numeric URL input and a public-looking DNS alias that
                # resolves to a private IP must be rejected. No real DNS or dial.
                self.assertEqual(cache.issue(f'http://{address}/images/logo.jpg',scope),'')
                path=cache.issue('https://poster.example.org/images/logo.jpg',scope)
                grant=cache.grant(path.removeprefix(thumbs.PREFIX))
                self.assertIsNotNone(grant)
                answer=[(2,1,6,'',(address,443))]
                with patch.object(thumbs.socket,'getaddrinfo',return_value=answer), \
                     patch.object(thumbs.socket,'create_connection') as dial:
                    self.assertIsNone(cache.render(grant))
                    dial.assert_not_called()
                self.assertEqual(cache.used,0)

    def test_missing_optional_decoder_or_failed_fetch_is_a_clean_miss(self):
        cache=thumbs.ArtworkThumbs(fetch=lambda _: (artwork(),'image/png'))
        path=cache.issue('https://poster.example.org/images/logo.png',('device','catalog','revision'))
        grant=cache.grant(path.removeprefix(thumbs.PREFIX))
        with patch.object(thumbs,'resize',side_effect=ImportError('Pillow')):
            self.assertIsNone(cache.render(grant))
        self.assertEqual(cache.used,0)
        self.assertTrue(cache.render(grant))  # an optional decoder miss is not cached

    def test_rejects_wrong_image_type_and_pixel_limit(self):
        data=artwork()
        fetch=MagicMock(return_value=(data,'image/jpeg'))
        cache=thumbs.ArtworkThumbs(fetch=fetch)
        grant=cache.grant(cache.issue('https://x.example.org/images/a.png',('d','o','r')).removeprefix(thumbs.PREFIX))
        self.assertIsNone(cache.render(grant))
        fetch.return_value=(data,'image/png')
        with patch.object(thumbs,'MAX_PIXELS',1000):self.assertIsNone(cache.render(grant))
        self.assertEqual(cache.used,0)

    def test_cached_alternate_beats_pending_primary_without_fallback(self):
        primary='https://covers.example.org/images/primary.png'
        alternate='https://covers.example.org/images/alternate.png'
        def fetch(target):
            if target.geturl()==primary:raise thumbs.ArtworkFailure(429)
            return artwork(),'image/png'
        cache=thumbs.ArtworkThumbs(fetch=fetch)
        scope=('d','o','rev')
        ref,status=thumbs.select_playlist_art(cache,[primary,alternate],scope,verify=True)
        self.assertEqual(status,'playlist')
        self.assertEqual(thumbs.select_playlist_art(cache,[primary,alternate],scope),(ref,'playlist'))
        self.assertTrue(thumbs.playlist_art_available(cache,[primary,alternate],scope))
        self.assertFalse(thumbs.playlist_art_available(cache,[primary,alternate],('d','o','other')))

    def test_explicit_429_cooldown_is_per_source_and_respects_retry_after(self):
        now=[100.]
        calls=[]
        primary='https://covers.example.org/images/primary.png'
        alternate='https://covers.example.org/images/alternate.png'
        def fetch(target):
            calls.append(target.geturl())
            if target.geturl()==primary and now[0]<160:raise thumbs.ArtworkFailure(429,retry_after=60)
            return artwork(),'image/png'
        cache=thumbs.ArtworkThumbs(fetch=fetch,clock=lambda:now[0])
        scope=('d','o','rev')
        self.assertEqual(thumbs.select_playlist_art(cache,[primary],scope,verify=True)[1],'pending')
        now[0]=130.
        self.assertEqual(thumbs.select_playlist_art(cache,[primary],scope,verify=True)[1],'pending')
        self.assertEqual(calls,[primary])
        self.assertEqual(thumbs.select_playlist_art(cache,[primary,alternate],scope,verify=True)[1],'playlist')
        self.assertEqual(calls,[primary,alternate])
        now[0]=161.
        self.assertEqual(thumbs.select_playlist_art(cache,[primary],scope,verify=True)[1],'playlist')
        self.assertEqual(calls,[primary,alternate,primary])

    def test_zero_proxy_does_not_treat_policy_as_provider_failure(self):
        original='https://covers.example.org/images/artwork.webp'
        cache=thumbs.ArtworkThumbs(fetch=MagicMock(side_effect=AssertionError('no proxy')))
        with patch.dict('os.environ',{'WV_ARTWORK_PROXY_FALLBACK':'false'}):
            self.assertEqual(thumbs.select_playlist_art(cache,[original],('d','o','rev'),verify=True),('','pending'))
        with patch.dict('os.environ',{'WV_ARTWORK_PROXY_FALLBACK':'false','WV_DIRECT_ARTWORK_ORIGINS':'https://covers.example.org/images/'}):
            self.assertEqual(thumbs.select_playlist_art(cache,[original],('d','o','rev'),verify=True),(original,'pending'))
        cache.fetch.assert_not_called()


if __name__=='__main__':unittest.main()
