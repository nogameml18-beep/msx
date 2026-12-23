import contextlib
import gzip
import io
import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, parse_qs

from catalog_store import m3u_epg_sources
from xmltv_guide import parse_stream, XmltvGuide, day_schedule
from xtream_direct import XtreamDirect, source_from_m3u
import server
import test_catalog_api as fixture


def xml(now):
    start=datetime.fromtimestamp(now-120,timezone.utc).strftime('%Y%m%d%H%M%S +0000')
    end=datetime.fromtimestamp(now+1200,timezone.utc).strftime('%Y%m%d%H%M%S +0000')
    return f'''<?xml version="1.0" encoding="UTF-8"?>
    <!DOCTYPE tv SYSTEM "xmltv.dtd">
    <tv><channel id="preferred"><display-name>Unrelated</display-name></channel>
    <channel id="name-only"><display-name>TV Ação</display-name></channel>
    <channel id="ambiguous-1"><display-name>Duplicado</display-name></channel>
    <channel id="ambiguous-2"><display-name>Duplicado</display-name></channel>
    <programme channel="preferred" start="{start}" stop="{end}"><title>Notícia real</title><desc>Descrição real</desc></programme>
    <programme channel="name-only" start="{start}" stop="{end}"><title>Outro programa real</title></programme>
    <programme channel="ambiguous-1" start="{start}" stop="{end}"><title>Não atribuir</title></programme>
    <programme channel="preferred" start="{start}" stop="{end}"><desc>Sem título</desc></programme></tv>'''.encode()


class XmltvTests(unittest.TestCase):
    def test_headers_and_actual_source(self):
        self.assertEqual(m3u_epg_sources('#EXTM3U standalone url-tvg="guide.xml,https://epg.example/other.xml" x-tvg-url="guide.xml"',
            'https://origin.example/list/index.m3u'),['https://origin.example/list/guide.xml','https://epg.example/other.xml'])
    def test_id_precedes_normalized_name_and_ambiguous_name_is_empty(self):
        now=int(time.time()); kwargs=dict(start=now-600,end=now+7200)
        for compressed in (False,True):
            data=gzip.compress(xml(now)) if compressed else xml(now)
            rows=parse_stream(io.BytesIO(data),'preferred',('tv ACAO',),**kwargs)
            self.assertEqual([r['title'] for r in rows],['Notícia real'])
            self.assertEqual(rows[0]['description'],'Descrição real')
            rows=parse_stream(io.BytesIO(data),'absent',('tv ACAO',),**kwargs)
            self.assertEqual([r['title'] for r in rows],['Outro programa real'])
            # Duplicado declarado sem programas nao suprime o unico ativo;
            # ambiguidade real (dois ativos distintos) continua vazia.
            rows=parse_stream(io.BytesIO(data),'',('Duplicado',),**kwargs)
            self.assertEqual([r['title'] for r in rows],['Não atribuir'])
            self.assertEqual(parse_stream(io.BytesIO(data),'',('Inexistente',),**kwargs),[])
    def test_exact_id_across_feeds_outranks_name_only_feed(self):
        now=int(time.time());data=xml(now)
        first=data.replace(b'preferred',b'not-preferred')
        @contextlib.contextmanager
        def opener(url):yield io.BytesIO(first if url.endswith('/first') else data)
        guide=XmltvGuide(opener)
        rows=guide.get('owner','rev',['https://guide.example/first','https://guide.example/second'],
            'preferred',('TV Ação',),now-600,now+7200)
        self.assertEqual([r['title'] for r in rows],['Notícia real'])

    def test_concurrent_channels_share_one_feed_and_quality_aliases(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        now=int(time.time());calls=[];entered=Event();release=Event()
        @contextlib.contextmanager
        def opener(url):
            calls.append(url);entered.set();release.wait(2)
            yield io.BytesIO(gzip.compress(xml(now)))
        guide=XmltvGuide(opener);self.addCleanup(guide.close)
        feed=['https://guide.example/private.xml.gz']
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(guide.get,'o','rev',feed,'preferred',('different',),now-600,now+7200)
            self.assertTrue(entered.wait(2))
            second=pool.submit(guide.get,'o','rev',feed,'missing',('[BR] TV Acao FHD',),now-600,now+7200)
            release.set()
            self.assertEqual(first.result()[0]['title'],'Notícia real')
            self.assertEqual(second.result()[0]['title'],'Outro programa real')
        rows=guide.get('o','rev',feed,'',('Duplicado 4K',),now-600,now+7200)
        self.assertEqual([r['title'] for r in rows],['Não atribuir'])
        self.assertEqual(calls,feed)
        guide.invalidate('o','new')
        self.assertEqual(guide.feeds,{})

    def test_visible_channel_lookup_never_downloads_feed(self):
        now=int(time.time());calls=[]
        @contextlib.contextmanager
        def opener(url):
            calls.append(url);yield io.BytesIO(xml(now))
        guide=XmltvGuide(opener);self.addCleanup(guide.close)
        args=('owner','rev',['https://guide.example/feed.xml'],'name-only',('TV Ação',),now-600,now+7200)
        self.assertEqual(guide.get(*args,cached_only=True),[])
        self.assertEqual(calls,[])
        guide.get('owner','rev',args[2],'preferred',('Different',),args[-2],args[-1])
        self.assertEqual(guide.get(*args,cached_only=True)[0]['title'],'Outro programa real')
        self.assertEqual(calls,args[2])
        guide.invalidate('owner')
        self.assertEqual(guide.get(*args,cached_only=True),[])
        self.assertEqual(calls,args[2])

    def test_quality_number_and_inflight_revision_invalidation(self):
        from xmltv_guide import variant_name
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        for name in ('TV Ação HD1','TV Ação HD2','TV Ação HD¹','★ TV Ação FHD²'):
            self.assertEqual(variant_name(name),'tv acao')
        self.assertEqual(variant_name('HBO 2 HD1'),'hbo 2')
        self.assertEqual(variant_name('Globo SP HD2'),'globo sp')
        now=int(time.time());entered=Event();release=Event()
        @contextlib.contextmanager
        def opener(url):
            entered.set();release.wait(2);yield io.BytesIO(xml(now))
        guide=XmltvGuide(opener);self.addCleanup(guide.close)
        with ThreadPoolExecutor(1) as pool:
            pending=pool.submit(guide.get,'o','old',['https://guide.example/epg.xml'],
                'preferred',('TV Ação HD1',),now-600,now+7200)
            self.assertTrue(entered.wait(2))
            guide.invalidate('o','new')
            release.set()
            self.assertEqual(pending.result(),[])
        self.assertEqual(guide.feeds,{})
        self.assertEqual(guide.cache,{})
        self.assertFalse(guide.revoked_flights)

    def test_empty_header_marker_revalidates_with_cooldown(self):
        from catalog_jobs import CatalogJobs
        from pathlib import Path
        from tempfile import TemporaryDirectory
        source='https://origin.example/list.m3u';calls=[]
        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1,Channel\nhttps://origin.example/live/1.ts\n')
        with TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.db',opener=opener)
            try:
                jobs.enqueue('device',source);self.assertTrue(jobs.process_one())
                rev=jobs.store.summary('device')['version']
                # Marcador [] legado revalida so a linha do header
                # uma vez por cooldown (nao perpetua sem guia, nao
                # rele a lista a cada pedido).
                self.assertEqual(jobs.m3u_epg('device',rev,1),[])
                self.assertEqual(calls,[source,source])
                self.assertEqual(jobs.m3u_epg('device',rev,1),[])
                self.assertEqual(calls,[source,source])
                with jobs.store.connect() as db:db.execute('DELETE FROM catalog_epg_sources')
                self.assertEqual(jobs.m3u_epg('device',rev,1),[])
                self.assertEqual(jobs.m3u_epg('device',rev,1),[])
                self.assertEqual(calls,[source,source])
            finally:jobs.close()

    def test_entities_and_truncation_rejected(self):
        bad=b'<!DOCTYPE tv [<!ENTITY x SYSTEM "file:///etc/passwd">]><tv>&x;</tv>'
        with self.assertRaises(ValueError):parse_stream(io.BytesIO(bad),'a',(),start=0,end=4102444800)
        with self.assertRaises(ValueError):parse_stream(io.BytesIO(b'<tv><channel>'),'a',(),start=0,end=4102444800)
        with self.assertRaises(ValueError):parse_stream(io.BytesIO(gzip.compress(xml(int(time.time())))[:-4]),'a',(),start=0,end=4102444800)
    def test_m3u_clone_reseals_guide_and_deletion_removes_private_url(self):
        from catalog_jobs import CatalogJobs
        from pathlib import Path
        from tempfile import TemporaryDirectory
        source='https://origin.example/list.m3u'; now=int(time.time()); calls=[]
        data=b'#EXTM3U url-tvg="https://guide.example/guide.xml.gz?token=private"\n#EXTINF:-1 tvg-id="preferred",Canal\nhttps://origin.example/live/1.ts\n'
        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(data if url==source else gzip.compress(xml(now)))
        with TemporaryDirectory() as temp:
            jobs=CatalogJobs(Path(temp)/'catalog.db',opener=opener)
            try:
                a=jobs.add_playlist('AABBCCDDEE','A',source)['playlist']
                b=jobs.add_playlist('AABBCCDDEF','B',source)['playlist']
                self.assertTrue(jobs.process_one());self.assertTrue(jobs.process_one())
                self.assertEqual(calls,[source])
                va,vb=(jobs.store.summary(i)['version'] for i in (a,b))
                self.assertNotEqual(va,vb)
                rows=jobs.m3u_epg(b,vb,1,now=now)
                self.assertEqual(rows[0]['title'],'Notícia real')
                jobs.remove_playlist('AABBCCDDEE',a);jobs.store.collect_inactive()
                with jobs.store.connect() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM catalog_epg_sources').fetchone()[0],1)
                with self.assertRaises(ValueError):jobs.m3u_epg(a,va,1,now=now)
                self.assertEqual(jobs.m3u_epg(b,vb,1,now=now)[0]['title'],'Notícia real')
            finally:jobs.close()

    def test_xtream_xmltv_real_fallback_and_no_fiction(self):
        now=int(time.time()); calls=[]
        @contextlib.contextmanager
        def opener(url):
            p=urlsplit(url);q=parse_qs(p.query); calls.append((p.path,q.get('action',[None])[0]))
            self.assertEqual(q['username'],['fixture']);self.assertEqual(q['password'],['secret'])
            if p.path=='/xmltv.php':yield io.BytesIO(xml(now));return
            action=q.get('action',[None])[0]
            if action=='get_live_categories':payload=[{'category_id':'1','category_name':'TV'}]
            elif action=='get_live_streams':payload=[{'stream_id':i,'category_id':'1','name':name,'epg_channel_id':eid}
                for i,name,eid in [(1,'TV Ação','preferred'),(2,'TV Ação','absent'),(3,'Nada','nothing')]]
            else:payload={'epg_listings':[]}
            yield io.BytesIO(json.dumps(payload).encode())
        x=XtreamDirect(opener);source=source_from_m3u('https://origin.example/get.php?username=fixture&password=secret&type=m3u_plus')
        self.assertEqual(x.epg('o','r',source,'1','1')[0]['title'],'Notícia real')
        self.assertEqual(x.epg('o','r',source,'1','2')[0]['title'],'Outro programa real')
        self.assertEqual(x.epg('o','r',source,'1','3'),[])
        day=x.day_epg('o','r',source,'1','1',now=now,day_count=1)
        self.assertEqual(day['source'],'xmltv')
        self.assertEqual(day['programs'][0]['title'],'Notícia real')
        self.assertNotIn('secret',json.dumps(day));self.assertIn(('/xmltv.php',None),calls)
        with self.assertRaises(ValueError):x.epg('o','r',source,'1','999')


class M3UApiTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post
    legacy_playlist=fixture.ApiTests.legacy_playlist

    def test_registered_guide_scope_and_commit(self):
        now=int(time.time());calls=[]
        m3u=b'''#EXTM3U x-tvg-url="https://guide.example/epg.xml?token=private"
#EXTINF:-1 tvg-id="preferred" tvg-name="TV Acao" group-title="TV",Canal A
https://origin.example/live/a.ts
#EXTINF:-1 tvg-name="Nome incorreto" group-title="TV",[BR] TV Acao FHD
https://origin.example/live/b.ts
#EXTINF:-1 tvg-name="Nada" group-title="TV",Canal sem programacao
https://origin.example/live/c.ts
#EXTINF:-1 tvg-id="preferred" group-title="Filmes",Filme
https://origin.example/movie/d.mp4
'''
        @contextlib.contextmanager
        def opener(url):
            calls.append(urlsplit(url).hostname)
            if urlsplit(url).hostname=='guide.example':self.assertEqual(urlsplit(url).query,'token=private')
            yield io.BytesIO(xml(now) if urlsplit(url).hostname=='guide.example' else m3u)
        jobs=server.CATALOG_V3; jobs.opener=opener
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        _,device,_=self.post('/api/device/register',{})
        self.legacy_playlist(device)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'EPG','days':30},cookie)[0],200)
        jobs.enqueue(device['code'],'https://origin.example/list.m3u'); self.assertTrue(jobs.process_one())
        rev=jobs.store.summary(device['code'])['version']; self.assertIsNotNone(rev)
        with jobs.store.connect() as db:
            row=db.execute('SELECT source FROM catalog_epg_sources').fetchone()
            self.assertTrue(row[0].startswith('enc:v1:'));self.assertNotIn('private',row[0]);self.assertNotIn('guide.example',row[0])
        # Simulate a published revision indexed before EPG header metadata.
        with jobs.store.connect() as db:db.execute('DELETE FROM catalog_epg_sources')
        path='/api/device/catalog/epg'; q={'token':device['token'],'version':rev,'seq':1}
        status,data,_=self.post(path,q)
        self.assertEqual(status,200);self.assertEqual(data[0]['title'],'Notícia real');self.assertNotIn('private',json.dumps(data))
        status,data,_=self.post(path,dict(q,seq=2,day=True,timezone='America/Bahia',days=2))
        self.assertEqual(status,200);self.assertEqual(data['programs'][0]['title'],'Outro programa real')
        self.assertEqual(self.post(path,dict(q,seq=3))[:2],(200,[]))
        self.assertNotEqual(self.post(path,dict(q,seq=4))[0],200)
        self.assertEqual(self.post(path,dict(q,token='bad'))[0],401)
        self.assertNotEqual(self.post(path,dict(q,version='bad'))[0],200)
        self.assertEqual(self.post('/api/admin/update',{'action':'block','code':device['code']},cookie)[0],200)
        self.assertEqual(self.post(path,q)[0],403)
        self.assertEqual(calls.count('guide.example'),1)
        self.assertEqual(calls.count('origin.example'),2)  # initial import + one header repair
