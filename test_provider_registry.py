import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from catalog_jobs import CatalogJobs
from provider_registry import base_url

class ProviderTests(unittest.TestCase):
    def test_scoped_dns_fallback_and_persistent_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'catalog.sqlite3'
            calls=[]
            @contextlib.contextmanager
            def fake(url):
                u=urlsplit(url);calls.append((u.hostname,u.path))
                self.assertEqual(parse_qs(u.query)['username'],['fake+user'])
                self.assertEqual(parse_qs(u.query)['password'],['fake&pass'])
                if u.path=='/player_api.php':
                    action=parse_qs(u.query).get('action',[''])[0]
                    if action:
                        self.assertEqual(u.hostname,'second.example')
                        self.assertTrue(action.endswith('_categories'))
                        yield io.BytesIO(b'[{"category_id":"1","category_name":"TV"}]')
                    else:yield io.BytesIO(b'{"user_info":{"auth":0}}' if u.hostname=='first.example' else b'{"user_info":{"auth":1,"status":"Active"}}')
                else:
                    self.assertEqual(u.hostname,'second.example')
                    yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="TV",Synthetic channel\nhttps://example.invalid/live/1.m3u8\n')
            j=CatalogJobs(path,opener=fake)
            p=j.provider;p.change({'action':'add','url':'http://first.example','label':'First'})
            p.change({'action':'add','url':'http://second.example','label':'Second'})
            cfg=p.config();code=cfg['code']
            self.assertRegex(code,r'^\d{6}$')
            self.assertEqual(CatalogJobs(path,opener=fake).provider.config()['code'],code)
            with self.assertRaises(ValueError):j.enqueue_provider('tv','wrong','fake+user','fake&pass','mpegts')
            # Código do provedor tenta as DNS ativas DELE em ordem: a
            # primeira recusa, a segunda aceita e a busca para nela.
            job=j.enqueue_provider('tv',code,'fake+user','fake&pass','mpegts')
            self.assertTrue(j.process_one())
            state=j.status('tv',job['id'])
            self.assertEqual(state['state'],'ready')
            self.assertEqual(calls[0],('first.example','/player_api.php'))
            self.assertTrue(all(host=='second.example' for host,_ in calls[1:]))
            self.assertNotIn('source',state)
            # DNS desativada no painel sai do escopo das próximas tentativas.
            calls.clear()
            p.change({'action':'toggle','id':cfg['servers'][0]['id']})
            job=j.enqueue_provider('tv2',code,'fake+user','fake&pass','mpegts')
            self.assertTrue(j.process_one())
            state=j.status('tv2',job['id'])
            self.assertEqual((state['state'],state['count']),('ready',0))
            self.assertEqual(calls,[('second.example','/player_api.php')]*5)
            self.assertIn('Xtream',state['message'])
            self.assertEqual(j.store.summary('tv2')['count'],0)
            self.assertEqual(j.direct_source('tv2')[1]['base'],'http://second.example')
            p.change({'action':'alias','alias':'newvision'})
            self.assertEqual(p.request('newvision','u','p','m3u8')['urls'],['http://second.example'])
            p.change({'action':'move','id':cfg['servers'][1]['id'],'direction':'up'})
            self.assertEqual(p.config()['servers'][0]['url'],'http://second.example')
    def test_dns_validation(self):
        for url in ('file:///etc/passwd','http://x.test/path','http://u:p@x.test','http://x.test?x=1'):
            with self.assertRaises(ValueError):base_url(url)
        self.assertEqual(base_url('http://EXAMPLE.test:8080/'),'http://example.test:8080')

if __name__=='__main__':unittest.main()
