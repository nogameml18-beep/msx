"""Native-only MSX VOD tickets over the same bounded relay used by the browser."""
import io
import json
import re
import shutil
import subprocess
import time
import unittest
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch
from urllib.parse import urlsplit

import catalog_jobs
import server
import tv_media_relay as relay
import xtream_direct
import test_tv_https_relay as fixture


class NativeVodTests(unittest.TestCase):
    setUp=fixture.TvHttpsRelayTests.setUp
    start_http=fixture.TvHttpsRelayTests.start_http
    exchange=fixture.TvHttpsRelayTests.exchange
    post=fixture.TvHttpsRelayTests.post

    def native_fixture(self,payload=None,provider_limit=None):
        calls=[]
        if payload is None:payload=bytes(range(256))*16
        class Origin(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_HEAD(self):self.do_GET()
            def do_GET(self):
                path=urlsplit(self.path).path
                ran=self.headers.get('Range')
                calls.append((self.command,path,ran))
                if path.endswith(('/provider-busy.mkv','/provider-busy.m3u8')) or (provider_limit and provider_limit.is_set()):
                    self.send_response(429)
                    self.send_header('Retry-After','27')
                    self.send_header('Content-Length','0')
                    self.end_headers()
                    return
                redirect=re.search(r'/r(301|302|307|308)\.mkv$',path)
                if redirect:
                    self.send_response(int(redirect[1]))
                    self.send_header('Location','/storage/file.mkv')
                    self.end_headers()
                    return
                if path.endswith('/unsafe.mkv'):
                    self.send_response(302)
                    self.send_header('Location','http://localhost:8787/video.mkv')
                    self.end_headers()
                    return
                if ran and not path.endswith('/ignores.mkv'):
                    match=re.fullmatch(r'bytes=(\d*)-(\d*)',ran)
                    a,b=match.groups()
                    start=int(a) if a else max(0,len(payload)-int(b))
                    end=min(len(payload)-1,int(b)) if a and b else len(payload)-1
                    if start>=len(payload):
                        self.send_response(416)
                        self.send_header('Content-Range',f'bytes */{len(payload)}')
                        self.send_header('Content-Length','0')
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header('Content-Range',f'bytes {start}-{end}/{len(payload)}')
                    data=payload[start:end+1]
                else:
                    self.send_response(200)
                    data=payload
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                if self.command!='HEAD':self.wfile.write(data)
        origin=self.start_http(Origin)
        self.stack.enter_context(patch.object(catalog_jobs,'ALLOWED_PORTS',catalog_jobs.ALLOWED_PORTS+(origin.server_port,)))
        valid_port=origin.server_port
        def resolve(host,port):
            if (host,port)!=('native-fixture.invalid',valid_port):raise ValueError('forbidden fixture destination')
            return '127.0.0.1'
        self.stack.enter_context(patch.object(relay,'public_addresses',resolve))
        return f'http://native-fixture.invalid:{origin.server_port}',payload,calls

    def m3u_items(self,origin,files):
        owner=self.device['code']
        data='#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="{group}",{title}\n{origin}/{path}\n' for path,title,group in files)
        self.jobs.store.import_stream(owner,io.BytesIO(data.encode()))
        version=self.jobs.store.summary(owner)['version']
        return version,{i['name']:i for i in self.jobs.store.page(owner,version=version)['items']}

    def play(self,mode,version,**params):
        status,result=self.post(mode+'/play',dict(token=self.token,version=version,msx_native=True,tv_relay=True,**params))
        self.assertEqual(status,200,result)
        return result

    def capability(self,result,ext):
        url=result['native_video_url']
        self.assertRegex(url,rf'^https://tv\.whovision\.online/api/device/tv-media/native/[A-Za-z0-9_-]{{43}}/[a-f0-9]{{32}}\.{ext}$')
        self.assertNotIn('fixture.invalid',url)
        self.assertNotIn('username',url)
        self.assertNotIn('password',url)
        self.assertEqual(result['container_extension'],ext)
        return urlsplit(url).path

    def test_mkv_handoff_is_scoped_and_atomic(self):
        from concurrent.futures import ThreadPoolExecutor
        from urllib.parse import quote
        origin,payload,_=self.native_fixture()
        version,rows=self.m3u_items(origin,[('movie/fixture/video.mkv','HDR','Filmes')])
        result=self.play('catalog',version,seq=rows['HDR']['seq'])
        url=result['native_video_url']
        request=dict(token=self.token,launch='test-launch-1')
        key='wvhtml-vod:'+quote(json.dumps([self.device['code'],'kids','m|'+version+'|1'],separators=(',',':')),safe='')
        data=dict(request,native_video_url=url,title='HDR',profile='kids',resumeKey=key,seconds=73)
        create='msx/native-handoff'
        consume=create+'/consume'
        self.assertEqual(self.post(create,dict(data,profile='principal'))[0],400)
        self.assertEqual(self.post(create,dict(data,native_video_url=origin+'/movie.mkv'))[0],400)
        self.assertEqual(self.post(create,dict(data,token='X'*43))[0],403)
        self.assertEqual(self.post(create,data)[0],200)
        self.assertFalse(self.post(consume,dict(request,token='X'*43))[1]['pending'])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.post(consume,request)[1],range(2)))
        plays=[r for r in results if r['pending']]
        self.assertEqual(len(plays),1)
        self.assertEqual(plays[0]['action'],'video:'+url)
        props=plays[0]['data']['properties']
        self.assertEqual((props['resume:key'],props['resume:position']),(key,'73'))
        path=urlsplit(url).path
        headers={'Sec-Fetch-Site':'cross-site','Origin':'https://msx.benzac.de','Range':'bytes=10-25'}
        self.assertEqual(self.exchange('GET',path,extra=headers)[:2],(206,payload[10:26]))
        self.assertEqual(self.exchange('GET',path,extra=dict(headers,Origin='https://msx.benzac.de.invalid'))[0],403)
        self.assertEqual(self.post(create,data)[0],200)
        with server.connect() as db:db.execute('UPDATE devices SET blocked=1 WHERE code=?',(self.device['code'],))
        self.assertEqual(self.post(consume,request)[0],403)
        self.assertFalse(self.post(consume,request)[1]['pending'])

    def test_diagnostics_never_log_query_or_credentials(self):
        body=dict(event='watch',msx_bridge_status='missing_parent',window_is_top=True,
                  handoff_mode='backend_msx_return',referrer='https://msx.benzac.de/movie/user/secret?password=hidden')
        with self.assertLogs('whovision',level='INFO') as log:
            status,_,_=self.exchange('POST','/api/device/msx/diagnostic',body,extra={
                'User-Agent':'Mozilla/5.0 (AFTMM) Chrome/108.0 https://provider.invalid/movie/user/secret'})
        self.assertEqual(status,200)
        value=' '.join(log.output)
        self.assertIn('fire_tv',value)
        self.assertIn('missing_parent',value)
        for text in ('provider.invalid','hidden','password','secret'):self.assertNotIn(text,value)

    def test_web_remux_telemetry_does_not_require_parent(self):
        body=dict(event='watch',msx_bridge_status='not_required',window_is_top=True,handoff_mode='web_remux')
        with self.assertLogs('whovision',level='INFO') as log:
            self.assertEqual(self.post('msx/diagnostic',body)[0],200)
            self.assertEqual(self.post('msx/diagnostic',dict(body,handoff_mode='backend_msx_return'))[0],400)
        self.assertIn('not_required',' '.join(log.output))

    def test_android_native_telemetry_does_not_require_tvx_parent(self):
        body = dict(event='open', msx_bridge_status='not_required', window_is_top=True,
                    handoff_mode='android_native_bridge')
        with self.assertLogs('whovision',level='INFO') as log:
            self.assertEqual(self.post('msx/diagnostic', body)[0], 200)
            self.assertEqual(self.post('msx/diagnostic', dict(body, handoff_mode='direct_tvx_plugin'))[0], 400)
        self.assertIn('android_native_bridge', ' '.join(log.output))

    def test_m3u_direct_redirect_and_range_status_without_cookie(self):
        origin,payload,calls=self.native_fixture()
        files=[(f'movie/user/fake/r{status}.mkv',str(status),'Filmes UHD') for status in (301,302,307,308)]
        files.extend((('movie/user/fake/sd.mp4','Filme HD','Filmes'),('movie/user/fake/ignores.mkv','Ignora','Filmes'),
                      ('movie/user/fake/unsafe.mkv','Destino inválido','Filmes')))
        version,rows=self.m3u_items(origin,files)
        for code in (301,302,307,308):
            row=self.play('catalog',version,seq=rows[str(code)]['seq'])
            self.assertTrue(row['prefer_native_player'] and row['is_4k'])
            path=self.capability(row,'mkv')
            status,body,headers=self.exchange('GET',path,extra={'Range':'bytes=11-41'})
            self.assertEqual((status,body),(206,payload[11:42]))
            self.assertEqual((headers['Accept-Ranges'],headers['Content-Range'],headers['Content-Length'],headers['Content-Type']),
                             ('bytes','bytes 11-41/4096','31','video/x-matroska'))
            self.assertEqual(calls[-2:],[('GET',f'/movie/user/fake/r{code}.mkv','bytes=11-41'),('GET','/storage/file.mkv','bytes=11-41')])
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=-16'})[:2],(206,payload[-16:]))
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=4000-'})[:2],(206,payload[4000:]))
        status,body,headers=self.exchange('GET',path,extra={'Range':'bytes=8000-'})
        self.assertEqual((status,body,headers['Content-Range']),(416,b'','bytes */4096'))
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=0-3,12-20'})[0],416)
        status,body,headers=self.exchange('HEAD',path)
        self.assertEqual((status,body,headers['Content-Length'],headers['Content-Type']),(200,b'','4096','video/x-matroska'))
        self.assertEqual(calls[-2:], [('HEAD','/movie/user/fake/r308.mkv',None),('HEAD','/storage/file.mkv',None)])
        row=self.play('catalog',version,seq=rows['Filme HD']['seq'])
        self.assertFalse(row['prefer_native_player'] or row['is_4k'])
        video=self.capability(row,'mp4')
        status,body,headers=self.exchange('GET',video,extra={'Range':'bytes=1-2'})
        self.assertEqual((status,body,headers['Content-Type']),(206,payload[1:3],'video/mp4'))
        path=self.capability(self.play('catalog',version,seq=rows['Ignora']['seq']),'mkv')
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=0-9'})[0],502)  # not a fabricated 206
        path=self.capability(self.play('catalog',version,seq=rows['Destino inválido']['seq']),'mkv')
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=0-9'})[0],502)

    def test_4k_main10_eac3_survives_redirect_range_and_software_decode(self):
        ffmpeg,probe=shutil.which('ffmpeg'),shutil.which('ffprobe')
        if not ffmpeg or not probe:self.skipTest('FFmpeg e ffprobe são necessários para a mídia sintética')
        encoders=subprocess.check_output([ffmpeg,'-hide_banner','-encoders'],text=True,timeout=15)
        if 'libx265' not in encoders or 'eac3' not in encoders:self.skipTest('Codificadores HEVC/E-AC-3 indisponíveis')
        source=self.folder/'synthetic-uhd.mkv'
        subprocess.run([ffmpeg,'-y','-v','error','-f','lavfi','-i','smptebars=size=3840x2160:rate=4',
            '-f','lavfi','-i','sine=frequency=700:sample_rate=48000','-t','0.75','-c:v','libx265',
            '-pix_fmt','yuv420p10le','-preset','ultrafast','-threads','1',
            '-x265-params','pools=none:frame-threads=1:log-level=error','-c:a','eac3','-ac','2',str(source)],
            check=True,capture_output=True,timeout=45)
        raw=source.read_bytes()
        origin,_,requests=self.native_fixture(raw)
        version,rows=self.m3u_items(origin,[('movie/fixture/test/r307.mkv','UHD teste','4K')])
        result=self.play('catalog',version,seq=rows['UHD teste']['seq'])
        self.assertTrue(result['is_4k'] and result['prefer_native_player'])
        self.assertNotIn('url',result)
        path=self.capability(result,'mkv')
        self.assertGreater(len(raw),10000)
        one,two=len(raw)//3,len(raw)*2//3
        blocks=[]
        for start,end in ((0,one-1),(one,two-1),(two,len(raw)-1)):
            status,piece,headers=self.exchange('GET',path,extra={'Range':f'bytes={start}-{end}'})
            self.assertEqual(status,206)
            self.assertEqual(headers['Content-Range'],f'bytes {start}-{end}/{len(raw)}')
            self.assertEqual(headers['Content-Type'],'video/x-matroska')
            self.assertEqual(requests[-1],('GET','/storage/file.mkv',f'bytes={start}-{end}'))
            blocks.append(piece)
        self.assertEqual(b''.join(blocks),raw)
        copy=self.folder/'relayed-uhd.mkv'
        copy.write_bytes(b''.join(blocks))
        tracks=json.loads(subprocess.check_output([probe,'-v','error','-show_streams','-of','json',str(copy)],
                                                timeout=20))['streams']
        picture=next(t for t in tracks if t['codec_type']=='video')
        sound=next(t for t in tracks if t['codec_type']=='audio')
        self.assertEqual((picture['codec_name'],picture['profile'],picture['width'],picture['height']),
                         ('hevc','Main 10',3840,2160))
        self.assertEqual(sound['codec_name'],'eac3')
        # This decodes both tracks in software, not on TV silicon. FFmpeg
        # only generates/checks this fixture; the deployed relay never transcodes.
        subprocess.run([ffmpeg,'-v','error','-xerror','-threads','1','-i',str(copy),'-map','0:v','-map','0:a','-f','null','-'],
                       check=True,capture_output=True,timeout=30)

    def test_web_stop_does_not_close_native_but_logout_and_revision_do(self):
        origin,payload,_=self.native_fixture()
        version,rows=self.m3u_items(origin,[('movie/user/fake/sd.mp4','Filme HD','Filmes')])
        seq=rows['Filme HD']['seq']
        row=self.play('catalog',version,seq=seq)
        self.assertFalse(row['prefer_native_player'] or row['is_4k'])
        native=self.capability(row,'mp4')
        web=urlsplit(row['url']).path
        self.assertNotEqual(web.split('/')[-2],native.split('/')[-2])
        self.assertEqual(self.post('tv-media/stop',{'token':self.token,'ticket':web.split('/')[-2]})[0],200)
        self.assertEqual(self.exchange('GET',web)[0],403)
        self.assertEqual(self.post('tv-media/stop',{'token':self.token,'ticket':native.split('/')[-2]})[0],200)
        self.assertEqual(self.exchange('GET',native,extra={'Range':'bytes=0-9'})[:2],(206,payload[:10]))
        self.assertEqual(self.exchange('GET',native.replace('/native/','/'))[0],403)
        self.assertEqual(self.exchange('GET',native,extra={'Sec-Fetch-Site':'cross-site'})[0],403)
        with server.connect() as db:
            db.execute('UPDATE devices SET force_logout_at=? WHERE code=?',(int(time.time()),self.device['code']))
        self.assertEqual(self.exchange('GET',native)[0],403)
        fresh=self.capability(self.play('catalog',version,seq=seq),'mp4')
        self.m3u_items(origin,[('movie/user/fake/changed.mkv','Outra fonte','Filmes')])
        self.assertEqual(self.exchange('GET',fresh)[0],403)

    def test_preferred_vod_does_not_reserve_or_require_a_web_ticket(self):
        origin,_,_=self.native_fixture()
        version,rows=self.m3u_items(origin,[('movie/user/fake/a.mkv','Filme MKV','Filmes')])
        seq=rows['Filme MKV']['seq']
        with patch.object(relay,'MAX_SESSIONS',1):
            row=self.play('catalog',version,seq=seq)
            self.assertTrue(row['prefer_native_player'])
            self.assertNotIn('url',row)
            self.assertEqual(len(server.TV_MEDIA.sessions),1)
            self.capability(row,'mkv')
        with patch.object(server.TV_MEDIA,'issue',side_effect=RuntimeError('busy')):
            status,body=self.post('catalog/play',{'token':self.token,'version':version,'seq':seq,
                                                'msx_native':True,'tv_relay':True})
        self.assertEqual(status,503)
        self.assertNotIn('url',body)

    def test_native_ticket_not_issued_after_concurrent_catalog_change(self):
        origin,_,_=self.native_fixture()
        version,rows=self.m3u_items(origin,[('movie/user/fake/a.mkv','Filme MKV','Filmes')])
        original=self.jobs.store.playback_item
        def change(owner,revision,seq):
            stale=original(owner,revision,seq)
            self.m3u_items(origin,[('movie/user/fake/new.mkv','Outra lista','Filmes')])
            return stale
        with patch.object(self.jobs.store,'playback_item',side_effect=change):
            status,result=self.post('catalog/play',{'token':self.token,'version':version,'msx_native':True,
                'tv_relay':True,'seq':rows['Filme MKV']['seq']})
        self.assertEqual(status,409)
        self.assertNotIn('url',result)
        self.assertNotIn('native_video_url',result)
        self.assertFalse(server.TV_MEDIA.sessions)

    def test_legacy_inline_playlist_is_indexed_authorized_and_revision_bound(self):
        origin,payload,_=self.native_fixture()
        items=[{'name':'Filme 4K','group':'Filmes','url':origin+'/movie/private/fake/direct.mkv'},
               {'name':'Linear','group':'TV','url':origin+'/live/private/fake/live.ts'}]
        with server.connect() as db:
            db.execute('UPDATE devices SET playlist=? WHERE code=?',(json.dumps(items),self.device['code']))
        status,d=self.post('status',{'token':self.token,'catalog':True,'supports_v3':True})
        self.assertEqual(status,200)
        self.assertEqual(d['items'],items)
        args={'token':self.token,'version':d['revision'],'msx_native':True,'tv_relay':True,'legacy_index':0}
        for invalid in ({'legacy_index':1},{'legacy_index':-1},{'legacy_index':True},{'url':'https://private.invalid/forged.mkv'}):
            self.assertEqual(self.post('catalog/play',{**args,**invalid})[0],400)
        status,reply=self.post('catalog/play',args)
        self.assertEqual(status,200,reply)
        cap=self.capability(reply,'mkv')
        self.assertTrue(reply['is_4k'] and reply['prefer_native_player'])
        self.assertEqual(self.exchange('GET',cap,extra={'Range':'bytes=2-4'})[:2],(206,payload[2:5]))
        with server.connect() as db:
            items[0]['url']=origin+'/movie/private/fake/replacement.mkv'
            db.execute('UPDATE devices SET playlist=? WHERE code=?',(json.dumps(items),self.device['code']))
        self.assertEqual(self.exchange('GET',cap)[0],403)
        self.assertEqual(self.post('catalog/play',args)[0],409)
        status,d=self.post('status',{'token':self.token,'catalog':True,'supports_v3':True})
        self.assertEqual(status,200)
        args['version']=d['revision']
        self.m3u_items(origin,[('movie/private/fake/new.mkv','Catálogo V3','Filmes')])
        self.assertEqual(self.post('catalog/play',args)[0],409)

    def test_xtream_movie_category_and_episode_format(self):
        owner=self.device['code']
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        self.jobs.enqueue(owner,self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=m3u8')
        self.assertTrue(self.jobs.process_one())
        version,_=self.jobs.direct_source(owner)
        direct=self.jobs.direct
        def metadata(owner,version,source,action,**unused):
            return {
                'get_vod_categories':[{'category_id':'1','category_name':'Cinema UHD'}],
                'get_vod_streams':[{'stream_id':'41','category_id':'1','name':'Filme','container_extension':'mp4'}],
                'get_series_categories':[{'category_id':'2','category_name':'Séries'}],
                'get_series':[{'series_id':'31','category_id':'2','name':'Série da lista'}],
                'get_series_info':{'episodes':{'1':[{'id':'58','title':'Episódio 2160p','container_extension':'mkv'}]}},
            }[action]
        self.stack.enter_context(patch.object(direct,'_cached',metadata))
        base={'token':self.token,'version':version,'msx_native':True}
        status,film=self.post('xtream/resolve',{**base,'category':'1','kind':'movie','id':'41'})
        self.assertEqual(status,200,film)
        self.capability(film,'mp4')
        self.assertTrue(film['prefer_native_player'] and film['is_4k'])
        self.assertNotIn('url',film)
        film=self.play('xtream',version,category='1',item_token=film['token'])
        self.assertTrue(film['prefer_native_player'] and film['is_4k'])
        movie=self.capability(film,'mp4')
        self.assertEqual(self.exchange('GET',movie,extra={'Range':'bytes=1-2'})[0],206)
        item=direct._token(owner,version,'episode','58','mkv',parent='31')
        episode=self.play('xtream',version,category='2',item_token=item)
        self.assertTrue(episode['prefer_native_player'] and episode['is_4k'])
        self.capability(episode,'mkv')
        session=dict(token=self.token,launch='episode-launch')
        self.assertEqual(self.post('msx/native-handoff',dict(session,profile='extra',
            native_video_url=episode['native_video_url'],title='Episódio 2160p'))[0],200)
        status,play=self.post('msx/native-handoff/consume',session)
        self.assertEqual((status,play['action']),(200,'video:'+episode['native_video_url']))
        self.assertFalse(self.post('msx/native-handoff/consume',session)[1]['pending'])
        live=direct._token(owner,version,'live','2')
        reply=self.play('xtream',version,item_token=live)
        self.assertEqual(set(reply),{'url'})
        self.assertNotIn('/native/',reply['url'])

    def test_large_native_budget_is_bounded_and_does_not_raise_web_quota(self):
        now=[0]
        manager=relay.HlsSessions(clock=lambda:now[0])
        args=('a','b','c','d','m3u','https://example.org/movie/a.mkv')
        a=manager.issue(*args,native_ext='mkv')
        b=manager.issue(*args,kind='mkv')
        for path,native in ((a,True),(b,False)):
            with manager.lease(*path.split('/')[-2:],lambda _:True,native=native) as (row,_,__):
                row.used=64*1024**3
                if native:
                    manager.charge(row,1)
                    row.used=relay.NATIVE_SESSION_BYTES
                with self.assertRaises(relay.MediaLimit):manager.charge(row,1)
        now[0]=relay.SESSION_SECONDS
        with self.assertRaises(PermissionError):
            with manager.lease(*a.split('/')[-2:],lambda _:True,native=True):pass
