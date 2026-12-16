"""Release candidate guard regressions: no network or public deployment."""
import ast
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import cinema_candidate as candidate

class CandidateGuard(unittest.TestCase):
    def test_fail_closed_environment(self):
        def handler(bind='127.0.0.1',client='127.0.0.1'):
            return SimpleNamespace(server=SimpleNamespace(server_address=(bind,8080)),client_address=(client,10000))
        with patch.dict(os.environ,{'WV_CINEMA_TS_CANDIDATE':'1'}):
            self.assertTrue(candidate.allowed(handler(),False,'',{}))
            self.assertTrue(candidate.allowed(handler('::1','::1'),False,'',{}))
            self.assertFalse(candidate.allowed(handler('0.0.0.0'),False,'',{}))
            self.assertFalse(candidate.allowed(handler(client='192.168.1.10'),False,'',{}))
            self.assertFalse(candidate.allowed(handler(),True,'',{}))
            self.assertFalse(candidate.allowed(handler(),False,'https://example.invalid',{}))
            self.assertFalse(candidate.allowed(handler(),False,'',{'example.invalid':'https://example.invalid'}))
            self.assertFalse(candidate.allowed(handler('invalid'),False,'',{}))
        with patch.dict(os.environ,{'WV_CINEMA_TS_CANDIDATE':'0'}):
            self.assertFalse(candidate.allowed(handler(),False,'',{}))

    def test_standard_local_cinema_mode(self):
        handler=SimpleNamespace(server=SimpleNamespace(server_address=('127.0.0.1',8080)),client_address=('127.0.0.1',10000))
        env={'WV_CINEMA_ONLY':'1','WV_MEDIABUNNY_BUNDLE':'/fixture/bundle.mjs'}
        with patch.dict(os.environ,env,clear=True):
            self.assertTrue(candidate.allowed(handler,False,'',{}))
            self.assertFalse(candidate.allowed(handler,True,'',{}))
            self.assertFalse(candidate.allowed(handler,False,'https://example.invalid',{}))
            self.assertFalse(candidate.allowed(handler,False,'',{'example.invalid':'https://example.invalid'}))
        with tempfile.TemporaryDirectory() as tmp:
            for override in ({'WV_CINEMA_TS_CANDIDATE':'0'},{'WV_CINEMA_ONLY':'0'},{'WV_MEDIABUNNY_BUNDLE':''}):
                with patch.dict(os.environ,{**env,**override},clear=True):
                    self.assertFalse(candidate.allowed(handler,False,'',{},base=tmp))

    def test_packaged_default_without_laboratory_flags(self):
        handler=SimpleNamespace(server=SimpleNamespace(server_address=('127.0.0.1',8080)),client_address=('127.0.0.1',10000))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundle=root/'vendor'/'cinema-ts'/'mediabunny.mjs'
            bundle.parent.mkdir(parents=True)
            with patch.dict(os.environ,{},clear=True):
                self.assertFalse(candidate.allowed(handler,False,'',{},base=root))
                bundle.write_text('export {};')
                self.assertTrue(candidate.allowed(handler,False,'',{},base=root))
                self.assertFalse(candidate.allowed(handler,True,'',{},base=root))
                self.assertFalse(candidate.allowed(handler,False,'https://example.invalid',{},base=root))
                self.assertFalse(candidate.allowed(handler,False,'',{'example.invalid':'https://example.invalid'},base=root))
                for bind,client in (('0.0.0.0','127.0.0.1'),('127.0.0.1','192.168.1.10')):
                    other=SimpleNamespace(server=SimpleNamespace(server_address=(bind,8080)),client_address=(client,10000))
                    self.assertFalse(candidate.allowed(other,False,'',{},base=root))
                with patch.dict(os.environ,{'WV_MEDIABUNNY_BUNDLE':str(bundle)}):
                    self.assertFalse(candidate.allowed(handler,False,'',{},base=root))
                self.assertEqual(candidate.response('/lab-ts/mediabunny.mjs','',root)[1],b'export {};')
                self.assertEqual(candidate.response('/tv',candidate.MARKER,root)[0],503)
                with patch.dict(os.environ,{'WV_CINEMA_TS_CANDIDATE':'0'}):
                    self.assertFalse(candidate.allowed(handler,False,'',{},base=root))
                with patch.dict(os.environ,{'WV_CINEMA_ONLY':'0'}):
                    self.assertFalse(candidate.allowed(handler,False,'',{},base=root))
                bundle.write_text('')
                self.assertEqual(candidate.response('/lab-ts/mediabunny.mjs','',root)[0],503)
                bundle.unlink()
                self.assertFalse(candidate.allowed(handler,False,'',{},base=root))

    def test_actual_entry_anchor_precedes_initial_sync(self):
        # Check the actual HTML asset, not just an artificial marker string.
        source=(Path(__file__).resolve().parent/'server.py').read_text(encoding='utf-8')
        prefix="ASSETS['tv.html'] = "
        lines=[line for line in source.splitlines() if line.startswith(prefix)]
        self.assertEqual(len(lines),1)
        html=ast.literal_eval(lines[0][len(prefix):])
        self.assertEqual(html.count(candidate.MARKER),1)
        self.assertIn(candidate.MARKER+'nav();sync(true);',html)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            lab=root/'experimental';lab.mkdir()
            bundle=root/'mediabunny.mjs';bundle.write_text('export {};')
            (lab/'cinema_ts_bridge.js').write_text('/* FIXTURE BRIDGE */')
            for module in candidate.MODULES:
                (lab/module).write_text('export {};')
            status,rendered,_=candidate.response('/tv',html,root,verified_bundle=bundle)
            self.assertEqual(status,200)
            self.assertEqual(rendered.count('/* FIXTURE BRIDGE */'),1)
            self.assertLess(rendered.index('/* FIXTURE BRIDGE */'),rendered.index('nav();sync(true);'))
            self.assertEqual(rendered.count(candidate.MARKER),1)
            for bad in (html.replace(candidate.MARKER,''),html.replace(candidate.MARKER,candidate.MARKER*2)):
                self.assertEqual(candidate.response('/tv',bad,root,verified_bundle=bundle)[0],503)

    def test_asset_and_html_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lab=root/'experimental';lab.mkdir()
            bundle=root/'mediabunny.mjs';bundle.write_text('export {};')
            (lab/'cinema_ts_bridge.js').write_text('/* BRIDGE */')
            for module in candidate.MODULES:
                (lab/module).write_text('export {};')
            (lab/'private.mjs').write_text('secret')
            with patch.dict(os.environ,{'WV_MEDIABUNNY_BUNDLE':str(bundle)}):
                html=candidate.MARKER
                self.assertEqual(candidate.response('/tv',html,root)[0],200)
                self.assertIn('/* BRIDGE */',candidate.response('/tv',html,root)[1])
                self.assertEqual(candidate.response('/tv','missing',root)[0],503)
                self.assertEqual(candidate.response('/tv',html+html,root)[0],503)
                self.assertEqual(candidate.response('/lab-ts/mediabunny.mjs',html,root)[1],b'export {};')
                self.assertEqual(candidate.response('/lab-ts/ts_controls.mjs',html,root)[0],200)
                transport=lab/'ts_transport.mjs'
                transport.unlink()
                self.assertEqual(candidate.response('/lab-ts/ts_transport.mjs',html,root)[0],503)
                self.assertEqual(candidate.response('/tv',html,root)[0],503)
                transport.write_text('')
                self.assertEqual(candidate.response('/tv',html,root)[0],503)
                transport.write_text('export {};')
                bridge=lab/'cinema_ts_bridge.js'
                bridge.unlink()
                self.assertEqual(candidate.response('/tv',html,root)[0],503)
                bridge.write_bytes(b'\xff')
                self.assertEqual(candidate.response('/tv',html,root)[0],503)
                bridge.write_text('/* BRIDGE */')
                self.assertEqual(candidate.response('/tv',html,root)[0],200)
                for path in ('/lab-ts/private.mjs','/lab-ts/../private.mjs','/lab-ts/%2e%2e/private.mjs','/lab-ts//ts_controls.mjs','/admin'):
                    self.assertIsNone(candidate.response(path,html,root))
            with patch.dict(os.environ,{'WV_MEDIABUNNY_BUNDLE':str(root/'absent')}):
                self.assertEqual(candidate.response('/tv',html,root)[0],503)
                self.assertIsNone(candidate.response('/lab-ts/private.mjs',html,root))
            bundle.write_text('')
            with patch.dict(os.environ,{'WV_MEDIABUNNY_BUNDLE':str(bundle)}):
                self.assertEqual(candidate.response('/tv',html,root)[0],503)

class HomologationGuard(unittest.TestCase):
    def test_exact_target_and_host(self):
        import cinema_homologation as h
        env={**h._EXPECTED,'WV_CINEMA_TS_HOMOLOGATION':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
        origins={h.HOST:h.ORIGIN}
        self.assertTrue(h.eligible(env,origins,[h.HOST]))
        self.assertTrue(h.eligible(env,origins,[h.HOST.upper()+':443']))
        for key in env:
            with self.subTest(key=key):
                self.assertFalse(h.eligible({**env,key:'wrong'},origins,[h.HOST]))
                self.assertFalse(h.eligible({k:v for k,v in env.items() if k!=key},origins,[h.HOST]))
        for hosts in ([],[h.HOST,h.HOST],['app.whovision.online'],[h.HOST+':80'],['localhost'],[h.HOST+'.invalid'],None):
            self.assertFalse(h.eligible(env,origins,hosts))
        for wrong in ({},{h.HOST:'http://'+h.HOST},{h.HOST:'https://app.whovision.online'},None):
            self.assertFalse(h.eligible(env,wrong,[h.HOST]))

    def test_short_domain_opt_in_preserves_origins_and_isolates_hosts(self):
        import cinema_homologation as h
        env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
        original={h.HOST:h.ORIGIN,'app.whovision.online':'https://app.whovision.online'}
        origins=h.extend_origins(env,original)
        self.assertEqual(origins,{**original,h.SHORT_HOST:h.SHORT_ORIGIN})
        self.assertNotIn(h.SHORT_HOST,original)
        self.assertEqual(h.extend_origins(env,{}),{})
        for host in (h.SHORT_HOST,h.SHORT_HOST.upper()+':443'):
            self.assertTrue(h.short_request(env,origins,[host]))
            self.assertTrue(h.eligible(env,origins,[host]))
        for host in ('app.whovision.online',h.HOST,h.SHORT_HOST+':80',h.SHORT_HOST+'.invalid','localhost'):
            self.assertFalse(h.short_request(env,origins,[host]))
        self.assertFalse(h.eligible(env,origins,['app.whovision.online']))
        for key in (*h._EXPECTED,'WV_SHORT_TEST_HOST'):
            wrong={**env,key:'wrong'}
            self.assertEqual(h.extend_origins(wrong,original),original)
            self.assertFalse(h.short_request(wrong,origins,[h.SHORT_HOST]))
            self.assertFalse(h.eligible(wrong,origins,[h.SHORT_HOST]))
        self.assertFalse(h.short_request(env,origins,[h.SHORT_HOST,h.SHORT_HOST]))
        self.assertFalse(h.short_request(env,original,[h.SHORT_HOST]))
        self.assertFalse(h.eligible({**env,'WV_CINEMA_TS_HOMOLOGATION':'0'},origins,[h.SHORT_HOST]))

    def test_distribution_asset_allowlist(self):
        import cinema_homologation as h
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lab=root/'experimental';lab.mkdir()
            vendor=root/'vendor'/'cinema-ts';vendor.mkdir(parents=True)
            (lab/'cinema_ts_bridge.js').write_text('/* BRIDGE */')
            for module in candidate.MODULES:
                (lab/module).write_text('export {};')
            (vendor/'mediabunny.mjs').write_text('/* verified fixture */')
            (vendor/'private.txt').write_text('private')
            for name in h.PUBLIC_FILES:
                (vendor/name).write_bytes(b'fixture')
            with patch.dict(os.environ,{'WV_MEDIABUNNY_BUNDLE':'/untrusted/path'}):
                html=h.response('/tv',candidate.MARKER,root)
                self.assertEqual(html[0],200)
                self.assertIn('Código-fonte original',html[1])
                self.assertIn('MPL-2.0',html[1])
                self.assertEqual(h.response('/lab-ts/mediabunny.mjs','',root)[1],b'/* verified fixture */')
                for name,mime in h.PUBLIC_FILES.items():
                    self.assertEqual(h.response('/lab-ts/'+name,'',root),(200,b'fixture',mime))
                for path in ('/lab-ts/private.txt','/lab-ts/../server.py','/lab-ts/%2e%2e/server.py','/admin'):
                    self.assertIsNone(h.response(path,'',root))
                (vendor/'NOTICE.txt').unlink()
                self.assertEqual(h.response('/tv',candidate.MARKER,root)[0],503)
                self.assertEqual(h.response('/lab-ts/mediabunny.mjs','',root)[0],503)
                self.assertIsNone(h.response('/lab-ts/private.txt','',root))

if __name__=='__main__':
    unittest.main()
