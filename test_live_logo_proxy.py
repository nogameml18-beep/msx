"""Live logos may opt into provider artwork without relaxing other callers."""
from email.message import Message
import io
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

import artwork_thumbs as thumbs


def reply(status, location=None, body=None):
    obj=MagicMock()
    obj.status=status
    obj.__enter__.return_value=obj
    obj.headers=Message()
    obj.headers['Content-Type']='image/webp'
    if location:obj.headers['Location']=location
    obj.getheader.side_effect=obj.headers.get
    obj.read1.side_effect=(body,b'') if body is not None else (b'',)
    return obj


class LiveLogoProxyTests(unittest.TestCase):
    def test_only_explicit_live_grants_accept_custom_port_query_and_redirects(self):
        scope=('device','owner','revision')
        url='http://covers.example.org:8080/channel.webp?size=160'
        cache=thumbs.ArtworkThumbs()
        self.assertEqual(cache.issue(url,scope),'')
        path=cache.issue(url,scope,live=True)
        self.assertRegex(path,r'^/api/device/artwork-thumb/[A-Za-z0-9_-]{32}$')
        self.assertNotIn('covers.example.org',path)
        grant=cache.grant(path.removeprefix(thumbs.PREFIX))
        self.assertEqual(len(grant),3)
        self.assertEqual(grant[2],scope)
        png=io.BytesIO()
        Image.new('RGB',(120,80),'#934aff').save(png,'WEBP')
        origin,cdn=MagicMock(),MagicMock()
        origin.getresponse.return_value=reply(307,'https://assets.example.org:8443/c.webp?size=160')
        cdn.getresponse.return_value=reply(200,body=png.getvalue())
        for conn,port in ((origin,8080),(cdn,8443)):
            conn.request.side_effect=lambda *args,conn=conn,port=port,**kwargs:conn._create_connection(('unused',port))
        with patch.object(thumbs,'public_addresses',side_effect=('93.184.216.34','1.1.1.1')) as dns, \
                patch.object(thumbs.http.client,'HTTPConnection',return_value=origin), \
                patch.object(thumbs.http.client,'HTTPSConnection',return_value=cdn) as secure, \
                patch.object(thumbs.socket,'create_connection') as dial:
            jpeg=cache.render(grant)
        self.assertEqual(dns.call_args_list[0].args,('covers.example.org',8080))
        self.assertEqual(dns.call_args_list[1].args,('assets.example.org',8443))
        self.assertEqual([call.args[0] for call in dial.call_args_list],
                         [('93.184.216.34',8080),('1.1.1.1',8443)])
        self.assertTrue(secure.call_args.kwargs['context'].check_hostname)
        for http,request in ((origin,'/channel.webp?size=160'),(cdn,'/c.webp?size=160')):
            self.assertEqual(http.request.call_args.args,('GET',request))
            self.assertNotIn('Authorization',http.request.call_args.kwargs['headers'])
            self.assertNotIn('Cookie',http.request.call_args.kwargs['headers'])
        with Image.open(io.BytesIO(jpeg)) as converted:self.assertEqual(converted.format,'JPEG')

    def test_redirects_never_fetch_private_addresses_or_forward_provider_credentials(self):
        cache=thumbs.ArtworkThumbs()
        scope=('device','owner','revision')
        url='https://covers.example.org:8443/c.webp?size=160'
        for location,resolver_calls in (
                ('https://cdn.example.org:8181/c.webp?name=secretProvider',1),
                ('https://cdn.example.org:8181/c.webp',2)):
            with self.subTest(location=location):
                grant=cache.grant(cache.issue(url,scope,live=True,
                                  credentials=('secretProvider',)).removeprefix(thumbs.PREFIX))
                origin=MagicMock()
                origin.getresponse.return_value=reply(302,location)
                responses=[[(2,1,6,'',('93.184.216.34',8443))],[(2,1,6,'',('10.0.0.1',8181))]]
                with patch.object(thumbs.socket,'getaddrinfo',side_effect=responses) as dns, \
                        patch.object(thumbs.http.client,'HTTPSConnection',return_value=origin) as tls:
                    self.assertIsNone(cache.render(grant))
                tls.assert_called_once()
                self.assertEqual(dns.call_count,resolver_calls)
        self.assertEqual(cache.issue('http://169.254.169.254:8080/c.webp?size=1',scope,live=True),'')
        self.assertEqual(cache.issue(url+'&key=secretProvider',scope,live=True,credentials=('secretProvider',)),'')
