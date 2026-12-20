"""Authenticated HTTP surface for on-demand VOD audio remux."""
import contextlib
import hashlib
import math
import os
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from tv_media_relay import NATIVE_PREFIX, native_range
from vod_remux import RemuxEngine, RemuxError

PREFIX='/api/device/vod/remux/'
TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
SESSION=re.compile(r'[A-Za-z0-9_-]{20,64}')
NATIVE_RESOURCE=re.compile(r'[a-f0-9]{32}\.(?:mkv|mp4|m4v|webm|avi|mov|mpg|mpeg|ts)')
FILES={'index.m3u8':'application/vnd.apple.mpegurl','init.mp4':'video/mp4'}
SEGMENT=re.compile(r'seg-\d{6}\.m4s')
CONFIG_LOCK=threading.Lock()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class RemuxHttp:
    def __init__(self,port,*,engine_factory=RemuxEngine):
        self.loopback_power=secrets.token_urlsafe(32)
        self.loopback_host='127.0.0.1:'+str(port)
        self.loopback='http://'+self.loopback_host
        self.engine=engine_factory(self.loopback,request_secret=self.loopback_power)
        self.lock=threading.Lock()
        self.sessions={}  # opaque output capability -> (device token digest, input ticket, resource)
        self.input_http=None

    def close(self):
        self.engine.close()
        if self.input_http is not None:
            self.input_http.shutdown();self.input_http.server_close()

    def internal_allowed(self,h,headers):
        hosts=h.headers.get_all('Host',[])
        return (h.client_address[0]=='127.0.0.1' and hosts==[self.loopback_host] and len(headers)==1
                and headers[0].isascii() and secrets.compare_digest(headers[0],self.loopback_power))

    @staticmethod
    def allowed(h,origin):
        origins=h.headers.get_all('Origin',[])
        sites=h.headers.get_all('Sec-Fetch-Site',[])
        return origin.startswith('https://') and len(origins)<=1 and len(sites)<=1 and (
            not origins or origins[0]==origin) and not any(x.lower()=='cross-site' for x in sites)

    @staticmethod
    def answer_probe(info):
        return {'video_codec':info.video_codec,'audio_codec':info.audio_codec,
                'container':info.container,'duration':info.duration,'needs_remux':info.needs_remux,
                'video_codec_string':info.video_codec_string,
                'remux_video_codec_string':info.remux_video_codec_string,
                'audio_codec_string':info.audio_codec_string,
                'codec_strings':[c for c in (info.video_codec_string,info.audio_codec_string) if c]}

    @staticmethod
    @contextlib.contextmanager
    def grant(h,tickets,input_ref,owner):
        ticket,filename=input_ref
        with tickets.lease(ticket,filename,h.authorized_tv_media,native=True) as (row,upstream,is_manifest):
            if row.root!=filename or is_manifest or not secrets.compare_digest(row.tokenhash,owner):
                raise PermissionError('Sessão de vídeo inválida')
            yield row,upstream

    def stop_for_ticket(self,ticket,owner):
        with self.lock:
            expired=[ident for ident,entry in self.sessions.items() if entry[0]==owner and entry[1]==ticket]
            for ident in expired:
                self.sessions.pop(ident,None);self.engine.stop(ident,owner=owner)

    def post(self,h,path,data,tickets):
        try:origin=h.origin()
        except (PermissionError,ValueError):return h.send(403,{'error':'Origem não autorizada'})
        if not self.allowed(h,origin):return h.send(403,{'error':'Origem não autorizada'})
        token=data.get('token')
        if not isinstance(token,str) or not TOKEN.fullmatch(token):
            return h.send(403,{'error':'Sessão de vídeo inválida'})
        owner=digest(token)
        action=path.removeprefix(PREFIX)
        if action=='stop':
            sid=data.get('session')
            if set(data)!={'token','session'} or not isinstance(sid,str) or not SESSION.fullmatch(sid):
                return h.send(400,{'error':'Sessão de vídeo inválida'})
            with self.lock:
                record=self.sessions.get(sid)
                if record and secrets.compare_digest(record[0],owner):
                    self.sessions.pop(sid,None);self.engine.stop(sid,owner=owner)
            return h.send(200,{'ok':True})
        if action not in ('probe','start'):return h.send(404,{'error':'Não encontrado'})
        fields={'token','native_video_url'}|({'offset'} if action=='start' else set())
        raw=data.get('native_video_url')
        if set(data)-fields or not isinstance(raw,str) or len(raw)>400 or not raw.startswith(origin+NATIVE_PREFIX):
            return h.send(400,{'error':'Referência de vídeo inválida'})
        ref=raw[len(origin+NATIVE_PREFIX):].split('/')
        if len(ref)!=2 or not TOKEN.fullmatch(ref[0]) or not NATIVE_RESOURCE.fullmatch(ref[1]):
            return h.send(400,{'error':'Referência de vídeo inválida'})
        offset=data.get('offset',0)
        if type(offset) not in (int,float) or not 0<=offset<=172800 or not math.isfinite(offset):
            return h.send(400,{'error':'Posição inválida'})
        if not h.rate(('vod-remux',owner),24,60) or not h.rate('vod-remux-global',180,60):
            return h.send(429,{'error':'Aguarde antes de tentar novamente'})
        try:
            with self.grant(h,tickets,ref,owner) as (row,upstream):
                # Credentials never enter argv/manifest/diagnostic. The cached
                # identity changes when a new authorized catalog is published.
                cache=digest(row.owner+'|'+row.revision+'|'+upstream)
            address=self.loopback+NATIVE_PREFIX+'/'.join(ref)
            info=self.engine.probe(address,cache_key=cache)
            with self.grant(h,tickets,ref,owner):
                pass
            if action=='probe':return h.send(200,self.answer_probe(info))
            if offset and (not info.duration or offset>=info.duration):
                return h.send(400,{'error':'Posição inválida'})
            with self.lock:
                for stale,entry in tuple(self.sessions.items()):
                    if self.engine.status(stale,owner=entry[0]) in ('missing','failed'):
                        self.sessions.pop(stale,None)
                    elif entry[0]==owner:
                        # One active process per device; a new seek replaces it.
                        self.sessions.pop(stale,None);self.engine.stop(stale,owner=owner)
                sid=self.engine.start(address,info,offset=offset,owner=owner)
                self.sessions[sid]=(owner,*ref)
            return h.send(200,{'url':origin+PREFIX+sid+'/index.m3u8','session':sid,
                               'offset':offset,'duration':info.duration})
        except PermissionError:return h.send(403,{'error':'Sessão de vídeo inválida'})
        except RemuxError as e:
            code=e.code if isinstance(getattr(e,'code',None),str) else 'REMUX_FAILED'
            capacity=code in ('busy','probe_busy','storage')
            return h.send(429 if capacity else 502,{'error':'Não foi possível preparar este formato','diagnostic':code})
        except (OSError,RuntimeError,ValueError):
            return h.send(503,{'error':'Preparação de vídeo temporariamente indisponível'})

    def serve(self,h,path,tickets):
        try:origin=h.origin()
        except (PermissionError,ValueError):return h.send(403,{'error':'Origem não autorizada'})
        if not self.allowed(h,origin):return h.send(403,{'error':'Origem não autorizada'})
        ref=path.removeprefix(PREFIX).split('/')
        if len(ref)!=2 or urlsplit(h.path).query or not SESSION.fullmatch(ref[0]):
            return h.send(404,b'','text/plain')
        sid,name=ref
        kind=FILES.get(name) or ('video/iso.segment' if SEGMENT.fullmatch(name) else None)
        if not kind:return h.send(404,b'','text/plain')
        with self.lock:entry=self.sessions.get(sid)
        if not entry:return h.send(404,b'','text/plain')
        owner,ticket,resource=entry
        try:
            with self.grant(h,tickets,(ticket,resource),owner):pass
        except PermissionError:
            self.stop_for_ticket(ticket,owner)
            return h.send(403,b'','text/plain')
        except (RuntimeError,ValueError):return h.send(503,b'','text/plain')
        # Keep the startup slot bounded; the encoder does not need a browser
        # to retry a 404 while waiting for the first keyframe to close.
        until=time.monotonic()+(12 if name=='index.m3u8' else 0)
        handle=self.engine.open(sid,name,owner=owner)
        while handle is None and time.monotonic()<until and self.engine.status(sid,owner=owner) in ('starting','running'):
            time.sleep(.08);handle=self.engine.open(sid,name,owner=owner)
        if handle is None:
            status=self.engine.status(sid,owner=owner)
            return h.send(502 if status=='failed' else 503 if status in ('starting','running') and name=='index.m3u8' else 404,
                          b'','text/plain',{'Retry-After':'1'} if name=='index.m3u8' else None)
        with handle:
            try:
                with self.grant(h,tickets,(ticket,resource),owner):pass
            except PermissionError:
                self.stop_for_ticket(ticket,owner)
                return h.send(403,b'','text/plain')
            except (RuntimeError,ValueError):return h.send(503,b'','text/plain')
            length=os.fstat(handle.fileno()).st_size
            start,end=0,length-1
            ranges=h.headers.get_all('Range',[])
            if ranges:
                try:
                    if len(ranges)!=1:raise ValueError
                    a,b,suffix=native_range(ranges[0])
                    if suffix is not None:start=max(0,length-suffix)
                    else:
                        start=a
                        if b is not None:end=min(b,end)
                    if not 0<=start<=end<length:raise ValueError
                except ValueError:return h.send(416,b'','text/plain',{
                    'Content-Range':'bytes */'+str(length),'Accept-Ranges':'bytes'})
            h.send_response(206 if ranges else 200)
            headers={'Accept-Ranges':'bytes','Content-Type':kind,'Content-Length':str(max(0,end-start+1)),
                'Cross-Origin-Resource-Policy':'same-origin','Referrer-Policy':'no-referrer',
                'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store',
                'Content-Security-Policy':"default-src 'none'"}
            if ranges:headers['Content-Range']=f'bytes {start}-{end}/{length}'
            try:
                for k,v in headers.items():h.send_header(k,v)
                h.end_headers()
                if h.command=='HEAD':return
                handle.seek(start)
                remaining=end-start+1
                while remaining>0:
                    chunk=handle.read(min(65536,remaining))
                    if not chunk:break
                    h.wfile.write(chunk);remaining-=len(chunk)
            except (BrokenPipeError,ConnectionResetError,TimeoutError):h.close_connection=True


def for_handler(h,create=False,server_class=None):
    server=h.server
    ext=getattr(server,'wv_remux',None)
    if ext is not None or not create:return ext
    with CONFIG_LOCK:
        ext=getattr(server,'wv_remux',None)
        if ext is None:
            # A separate, tightly bounded loopback listener does not consume
            # the public server's slots while clients wait for the first segment.
            class RemuxInput(h.__class__):
                def do_GET(self):
                    path=urlsplit(self.path).path
                    if not path.startswith(NATIVE_PREFIX):return self.send(404,b'','text/plain')
                    service=self.server.wv_remux
                    if not service.internal_allowed(self,self.headers.get_all('X-WV-Remux-Input',[])):
                        return self.send(403,b'','text/plain')
                    return self.serve_tv_media(path)
                def do_HEAD(self):return self.do_GET()
                def do_POST(self):return self.send(404,b'','text/plain')
                def do_OPTIONS(self):return self.send(404,b'','text/plain')
            if server_class is None:raise RuntimeError('Remux sem listener interno')
            listener=server_class(('127.0.0.1',0),RemuxInput,max_connections=8)
            listener.wv_remux_input=True
            try:
                ext=RemuxHttp(listener.server_address[1]);ext.input_http=listener
                listener.wv_remux=ext
                threading.Thread(target=listener.serve_forever,daemon=True,name='wv-remux-input').start()
                server.wv_remux=ext
            except BaseException:
                listener.server_close()
                raise
        return ext
