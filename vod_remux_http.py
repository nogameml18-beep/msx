"""Authenticated HTTP surface for on-demand VOD audio remux."""
import contextlib
import hashlib
import math
import os
import re
import secrets
import select
import socket
import sqlite3
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from urllib.parse import urlsplit

from tv_media_relay import PREFIX as TV_MEDIA_PREFIX, NATIVE_PREFIX, OriginFailure, native_range
from vod_remux import RemuxEngine, RemuxError, diagnostic, log_outcome
from media_delivery import EGRESS as MEDIA_EGRESS, EgressLimit

PREFIX='/api/device/vod/remux/'
TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
SESSION=re.compile(r'[A-Za-z0-9_-]{20,64}')
ATTEMPT=re.compile(r'[0-9a-f]{32}')
NATIVE_RESOURCE=re.compile(r'[a-f0-9]{32}\.(?:mkv|mp4|m4v|webm|avi|mov|mpg|mpeg|ts)')
LIVE_RESOURCE=re.compile(r'[a-f0-9]{32}\.ts')
FILES={'index.m3u8':'application/vnd.apple.mpegurl','init.mp4':'video/mp4'}
SEGMENT=re.compile(r'seg-\d{6}\.(?:m4s|ts)')
CONFIG_LOCK=threading.RLock()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass
class Start:
    source: str
    offset: float
    users: int = 1


@dataclass
class Session:
    owner: str
    ticket: str
    resource: str
    attempts: set
    source: str
    offset: float
    compat: bool = False
    info: object = None
    provider: str = ''
    live: bool = False


class InternalInput:
    def __init__(self,client):
        self.client=client
        self.sockets=set()
        self.closed=False
        self.lock=threading.Lock()

    def track(self,sock):
        with self.lock:
            if self.closed:
                sock.close()
                raise OSError('Remux input was closed')
            self.sockets.add(sock)

    def untrack(self,sock):
        with self.lock:self.sockets.discard(sock)

    def disconnect_if_gone(self):
        # Only used for the authenticated, plain HTTP loopback connection.
        # Do not alter flags or consume bytes from its request stream.
        try:
            readable=select.select([self.client],[],[],0)[0]
            if not readable or self.client.recv(1,socket.MSG_PEEK | socket.MSG_DONTWAIT):
                return
        except BlockingIOError:return
        except (OSError,ValueError):pass
        self.cancel()

    def cancel(self,*,client=False):
        with self.lock:
            self.closed=True
            for sock in (*self.sockets,*((self.client,) if client else ())):
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass


class ProviderLimited(Exception):
    def __init__(self, remaining):
        # Cap only the presentation value (IEEE safe integer), not the actual
        # provider deadline. Long Retry-After must never be shortened here.
        self.remaining=remaining
        self.ms=min(math.ceil(remaining*1000),2**53-1)
        super().__init__('upstream_rate_limited')


def provider_reply(h,error,*,status=429,headers=None):
    return h.send(status,{'error':'O provedor limitou novas conexões','diagnostic':'upstream_rate_limited',
        'upstream_status':429,'retry_after_ms':error.ms,**({'state':'failed'} if status==200 else {})},
        headers={'Retry-After':str(math.ceil(error.remaining)),'Cache-Control':'private, no-store',**(headers or {})})


class RelayAccess:
    def __init__(self):
        self.lock=threading.RLock()
        self.condition=threading.Condition(self.lock)
        self.original=Counter()
        self.readers={}
        self.providers=set()
        self.cooldowns={}

    @staticmethod
    def provider_key(row,upstream):
        url=urlsplit(upstream)
        # A selected playlist owner is the authorized upstream account,
        # including when another authorized device opens that same playlist.
        # Do not use ticket, revision or title here, or log any identifiers.
        return digest(repr((row.owner or row.device,url.hostname,url.port or (443 if url.scheme=='https' else 80))))

    @staticmethod
    def playback_host_key(row,upstream):
        # Owner-scoped: one account's provider 429 must not block every
        # other account that happens to share the provider hostname.
        url=urlsplit(upstream)
        hostname=url.hostname.rstrip('.').lower().encode('idna').decode('ascii')
        port=url.port or (443 if url.scheme=='https' else 80)
        return digest(repr(('media-host',row.owner or row.device,hostname,port)))

    def playback_host_check(self,key,*,upstream=None,catalog_connect=None):
        self.provider_check(key)
        if upstream and catalog_connect:
            from xtream_sync import SyncTransport, media_host_retry_after
            try:
                remaining=media_host_retry_after(catalog_connect,upstream,scope=key)
                credential=SyncTransport._credential_scope(upstream)
                if credential:
                    remaining=max(remaining,media_host_retry_after(
                        catalog_connect,upstream,scope=credential))
            except sqlite3.Error:return  # keep the process-local gate usable
            if remaining>0:raise ProviderLimited(remaining)

    @contextlib.contextmanager
    def playback_host(self,key,*,upstream=None,catalog_connect=None):
        # Gate new live/HLS connections, but do not serialize segment downloads
        # or hold up other viewers behind one continuous live stream.
        self.playback_host_check(key,upstream=upstream,catalog_connect=catalog_connect)
        try:
            yield
        except OriginFailure as error:
            if error.status!=429:raise
            with self.condition:
                for stale, (_,_,expiry) in tuple(self.cooldowns.items()):
                    if time.monotonic()>=expiry:del self.cooldowns[stale]
                limited=(ProviderLimited(max(3,error.retry_after))
                         if len(self.cooldowns)>=1024 and key not in self.cooldowns
                         else self._rate_limited(key,error))
            if upstream and catalog_connect:
                from xtream_sync import SyncTransport, note_media_host_throttle
                try:
                    note_media_host_throttle(catalog_connect,upstream,limited.remaining,scope=key)
                    credential=SyncTransport._credential_scope(upstream)
                    if credential:
                        note_media_host_throttle(catalog_connect,upstream,
                                                 limited.remaining,scope=credential)
                except sqlite3.Error:pass
            raise limited from None

    def provider_check(self,key):
        with self.condition:
            until,_,_=self.cooldowns.get(key,(0,0,0))
            remaining=until-time.monotonic()
            if remaining>0:raise ProviderLimited(remaining)

    def _rate_limited(self,key,error):
        now=time.monotonic()
        _,hits,expires=self.cooldowns.get(key,(0,0,0))
        hits=min(5,hits+1) if now<expires else 1
        delay=max(error.retry_after,self.cooldowns.get(key,(0,0,0))[0]-now,3*2**(hits-1)+secrets.randbelow(500)/1000)
        self.cooldowns[key]=(now+delay,hits,now+delay+120)
        return ProviderLimited(delay)

    @contextlib.contextmanager
    def provider(self,key,waiter):
        started=time.monotonic()
        with self.condition:
            now=started
            for stale, (_,_,expiry) in tuple(self.cooldowns.items()):
                if now>=expiry:del self.cooldowns[stale]
            self.provider_check(key)
            while key in self.providers:
                if waiter is not None and waiter.closed:
                    raise ConnectionAbortedError('Remux input disconnected')
                remaining=4-(time.monotonic()-started)
                if remaining<=0:raise RuntimeError('Limite do transporte VOD atingido')
                self.condition.wait(min(.05,remaining))
                self.provider_check(key)
            if len(self.providers | self.cooldowns.keys())>=1024 and key not in self.cooldowns:
                raise RuntimeError('Limite do transporte VOD atingido')
            self.providers.add(key)
        try:
            yield
        except OriginFailure as error:
            if error.status!=429:raise
            with self.condition:
                raise self._rate_limited(key,error) from None
        finally:
            with self.condition:
                self.providers.discard(key)
                self.condition.notify_all()

    @contextlib.contextmanager
    def allow(self,server,row,upstream,client):
        source=RemuxHttp.source_key(row,upstream)
        entry=None
        with self.condition:
            service=getattr(server,'wv_remux',None)
            if service is None or (not service.preparing_source(source) and
                    service._wait_for_input_locked(source,include_original=False) and
                    not service.preparing_source(source)):
                entry=InternalInput(client)
                self.readers.setdefault(source,set()).add(entry)
                self.original[source]+=1
                row.vod_playback_attempted=True
        try:
            yield entry
        finally:
            if entry is not None:
                with self.condition:
                    readers=self.readers[source]
                    readers.discard(entry)
                    if not readers:del self.readers[source]
                    RemuxHttp._release(self.original,source)
                    self.condition.notify_all()


class RemuxHttp:
    input_wait_seconds=4
    startup_input_wait_seconds=7

    def __init__(self,port,*,access=None,engine_factory=RemuxEngine):
        self.loopback_power=secrets.token_urlsafe(32)
        self.loopback_host='127.0.0.1:'+str(port)
        self.loopback='http://'+self.loopback_host
        self.engine=engine_factory(self.loopback,request_secret=self.loopback_power)
        access=access or RelayAccess()
        self.access=access
        self.lock=access.lock
        self.sessions={}
        self.preparing=Counter()
        self.input_preparing=Counter()
        self.original=access.original
        self.original_readers=access.readers
        self.starts={}
        self.cancelled=OrderedDict()
        self.input_http=None
        self.inputs={}
        self.input_condition=access.condition

    def close(self):
        self.engine.close()
        if self.input_http is not None:
            self.input_http.shutdown();self.input_http.server_close()

    def internal_allowed(self,h,headers):
        hosts=h.headers.get_all('Host',[])
        return (h.client_address[0]=='127.0.0.1' and hosts==[self.loopback_host] and len(headers)==1
                and headers[0].isascii() and secrets.compare_digest(headers[0],self.loopback_power))

    def input_meter(self,job,owner):
        """At most four observations a second per loopback stream."""
        last=None
        pending=0
        def note(size):
            nonlocal last,pending
            pending+=size
            now=time.monotonic()
            if last is None or now-last>=.25:
                self.engine.confirm_input(job,owner,pending)
                last,pending=now,0
        return note

    def input_layer(self,ticket):
        with self.lock:
            return '3_server_h264_compat' if any(entry.compat and entry.ticket==ticket for entry in self.sessions.values()) else '1_native_4k'

    def _startup_input_owned(self,source,owner):
        # The queue is shared across all tickets for a source, but only an
        # authenticated job for this device/source gets the startup grace.
        return bool(owner and (self.input_preparing[source,owner] or any(
            entry.source==source and entry.owner==owner and
            self.engine.input_starting(sid,owner=owner)
            for sid,entry in self.sessions.items())))

    def _wait_for_input_locked(self,source,*,include_original=True,waiter=None,owner=None):
        started=time.monotonic()
        while True:
            if waiter is not None:
                waiter.disconnect_if_gone()
                if waiter.closed:raise ConnectionAbortedError('Remux input disconnected')
            if source not in self.inputs and not (include_original and self.original[source]):
                return True
            entry=self.inputs.get(source)
            if entry:entry.disconnect_if_gone()
            elapsed=time.monotonic()-started
            limit=self.input_wait_seconds
            if (waiter is not None and elapsed>=limit and self._startup_input_owned(source,owner)):
                limit=self.startup_input_wait_seconds
            remaining=limit-elapsed
            if remaining<=0:return False
            self.input_condition.wait(min(.025,remaining))

    @contextlib.contextmanager
    def internal_input(self,row,upstream,client):
        source=self.source_key(row,upstream)
        entry=None
        waiter=InternalInput(client)
        with self.input_condition:
            if self._wait_for_input_locked(source,waiter=waiter,owner=row.tokenhash):
                entry=self.inputs[source]=waiter
        try:yield entry
        finally:
            if entry is not None:
                with self.input_condition:
                    self.inputs.pop(source,None)
                    self.input_condition.notify_all()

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
                'width':info.width,'height':info.height,'pixel_format':info.pixel_format,
                'video_codec_string':info.video_codec_string,
                'remux_video_codec_string':info.remux_video_codec_string,
                'audio_codec_string':info.audio_codec_string,
                'codec_strings':[c for c in (info.video_codec_string,info.audio_codec_string) if c],
                'dolby_vision_profile':info.dolby_vision_profile,
                'dolby_vision_compatibility_id':info.dolby_vision_compatibility_id,
                'dolby_vision_requires_decoder':info.dolby_vision_requires_decoder}

    def probe_response(self,h,row,info):
        if info.width>1920 or info.height>1080:
            row.vod_uhd_probed=True
            log_outcome('probe','resolved',metrics={'layer':'1_native_4k'})
        return h.send(200,self.answer_probe(info))

    @staticmethod
    @contextlib.contextmanager
    def grant(h,tickets,input_ref,owner,*,allow_manifest=False,live=False):
        ticket,filename=input_ref
        with tickets.lease(ticket,filename,h.authorized_tv_media,native=not live) as (row,upstream,is_manifest):
            if row.root!=filename or is_manifest and not allow_manifest or not secrets.compare_digest(row.tokenhash,owner):
                raise PermissionError('Sessão de vídeo inválida')
            yield row,upstream

    @staticmethod
    def source_key(row,upstream):
        # References are random per /play, but the authorized device, catalog
        # revision and exact upstream are stable for retries of the same item.
        return digest(row.device+'|'+row.owner+'|'+row.revision+'|'+upstream)

    @staticmethod
    def _release(counter,key):
        counter[key]-=1
        if not counter[key]:del counter[key]

    def preparing_source(self,source):
        # Called under the shared lock; at most a bounded set of jobs is
        # scanned and no HTTP response is written while holding this lock.
        return self.preparing[source] or any(
            entry.source==source and self.engine.result(sid,owner=entry.owner)[0] in ('starting','ready')
            for sid,entry in self.sessions.items())

    @contextlib.contextmanager
    def prepare(self,source,owner,offset,attempt,action):
        with self.lock:
            if action in ('start','compat','live') and attempt and self._is_cancelled(owner,attempt):
                raise RemuxError('attempt_cancelled')
            # An already-open progressive Range may survive video.load().
            # Supersede its sockets, then let loopback wait for actual release.
            # Never replace an upstream connection by opening another in parallel.
            for reader in tuple(self.original_readers.get(source,())):
                reader.cancel(client=True)
            if action in ('start','compat','live'):
                start=self.starts.get(owner)
                if not start or (start.source,start.offset)!=(source,offset):
                    start=Start(source,offset)
                    self.starts[owner]=start
                else:start.users+=1
            else:start=None
            self.preparing[source]+=1
            self.input_preparing[source,owner]+=1
        try:
            yield start
        finally:
            with self.lock:
                self._release(self.preparing,source)
                self._release(self.input_preparing,(source,owner))
                self.input_condition.notify_all()
                if start:
                    start.users-=1
                    if not start.users and self.starts.get(owner) is start:
                        self.starts.pop(owner,None)

    def stop_for_ticket(self,ticket,owner):
        with self.lock:
            expired=[ident for ident,entry in self.sessions.items() if entry.owner==owner and entry.ticket==ticket]
            for ident in expired:
                self.sessions.pop(ident,None);self.engine.stop(ident,owner=owner)

    def _remember_cancel(self,owner,attempt):
        key=owner,attempt
        self.cancelled[key]=time.monotonic()+30
        self.cancelled.move_to_end(key)
        while len(self.cancelled)>512:
            self.cancelled.popitem(last=False)

    def _is_cancelled(self,owner,attempt):
        while self.cancelled and next(iter(self.cancelled.values()))<=time.monotonic():
            self.cancelled.popitem(last=False)
        return (owner,attempt) in self.cancelled

    def start_live(self,h,origin,data,tickets,owner):
        raw=data.get('relay_url')
        attempt=data.get('attempt')
        prefix=origin+TV_MEDIA_PREFIX
        if (set(data)!={'token','relay_url','attempt'} or not isinstance(attempt,str) or not ATTEMPT.fullmatch(attempt)
                or not isinstance(raw,str) or len(raw)>400 or not raw.startswith(prefix)):
            return h.send(400,{'error':'Referência de TV ao vivo inválida'})
        ref=raw[len(prefix):].split('/')
        if len(ref)!=2 or not TOKEN.fullmatch(ref[0]) or not LIVE_RESOURCE.fullmatch(ref[1]):
            return h.send(400,{'error':'Referência de TV ao vivo inválida'})
        if not h.rate(('live-remux',owner),24,60) or not h.rate('live-remux-global',180,60):
            return h.send(429,{'error':'Aguarde antes de tentar novamente'},headers={'Retry-After':'3'})
        try:
            with self.grant(h,tickets,ref,owner,live=True) as (row,upstream):
                source=self.source_key(row,upstream)
                provider=self.access.playback_host_key(row,upstream)
            self.access.provider_check(provider)
            with self.prepare(source,owner,0,attempt,'live') as start, self.lock:
                if self.starts.get(owner) is not start or self._is_cancelled(owner,attempt):
                    raise RemuxError('attempt_cancelled')
                sid=None
                for stale,entry in tuple(self.sessions.items()):
                    state,_=self.engine.result(stale,owner=entry.owner)
                    if state=='missing':
                        self.sessions.pop(stale,None)
                    elif state!='failed' and entry.live and entry.owner==owner:
                        if (entry.ticket,entry.resource)==tuple(ref):
                            if len(entry.attempts)>=16 and attempt not in entry.attempts:
                                raise RemuxError("busy")
                            entry.attempts.add(attempt)
                            sid=stale
                        else:
                            self.sessions.pop(stale,None)
                            self.engine.stop(stale,owner=owner)
                if sid is None:
                    self.access.provider_check(provider)
                    sid=self.engine.start_live(self.loopback+TV_MEDIA_PREFIX+'/'.join(ref),owner=owner)
                    self.sessions[sid]=Session(owner,*ref,{attempt},source,0,provider=provider,live=True)
            return h.send(200,{'url':origin+PREFIX+sid+'/index.m3u8','session':sid,'transport':'mpegts'},
                          headers={'Cache-Control':'private, no-store'})
        except PermissionError:return h.send(403,{'error':'Sessão de vídeo inválida'})
        except ProviderLimited as error:return provider_reply(h,error)
        except RemuxError as error:
            code=diagnostic(error.code)
            status=409 if code=='attempt_cancelled' else 503 if code in ('busy','storage') else 502
            return h.send(status,{'error':'Não foi possível preparar TV ao vivo','diagnostic':code},
                          headers={'Retry-After':'3'} if status==503 else None)
        except (OSError,RuntimeError,ValueError):
            return h.send(503,{'error':'Preparação de TV ao vivo temporariamente indisponível'})

    def post(self,h,path,data,tickets):
        try:origin=h.origin()
        except (PermissionError,ValueError):return h.send(403,{'error':'Origem não autorizada'})
        if not self.allowed(h,origin):return h.send(403,{'error':'Origem não autorizada'})
        token=data.get('token')
        if not isinstance(token,str) or not TOKEN.fullmatch(token):
            return h.send(403,{'error':'Sessão de vídeo inválida'})
        owner=digest(token)
        action=path.removeprefix(PREFIX)
        if action=='live':return self.start_live(h,origin,data,tickets,owner)
        if action in ('stop','status'):
            sid=data.get('session')
            attempt=data.get('attempt')
            by_session=(set(data)=={'token','session'} and isinstance(sid,str) and SESSION.fullmatch(sid))
            by_attempt=(action=='stop' and set(data)=={'token','attempt'} and isinstance(attempt,str) and ATTEMPT.fullmatch(attempt))
            if not (by_session or by_attempt):
                return h.send(400,{'error':'Sessão de vídeo inválida'})
            with self.lock:
                if by_attempt:
                    self._remember_cancel(owner,attempt)
                    matched=[(key,entry) for key,entry in self.sessions.items()
                             if entry.owner==owner and attempt in entry.attempts]
                    for key,entry in matched:
                        entry.attempts.discard(attempt)
                        if not entry.attempts:
                            self.sessions.pop(key,None)
                            self.engine.stop(key,owner=owner)
                else:
                    record=self.sessions.get(sid)
                    if action=='status':
                        state,reason=self.engine.result(sid,owner=owner)
                        if record and record.owner==owner and record.provider and state in ('starting','failed'):
                            try:self.access.provider_check(record.provider)
                            except ProviderLimited as error:
                                if state=='starting':
                                    self.engine.abort_provider_limit(sid,owner=owner,retry_after_ms=error.ms)
                                limited=error
                            else:limited=None
                        else:limited=None
                        if state=='missing' and record and record.owner==owner:self.sessions.pop(sid,None)
                    elif record and secrets.compare_digest(record.owner,owner):
                        self.sessions.pop(sid,None)
                        for alias in record.attempts:
                            if alias:self._remember_cancel(owner,alias)
                        self.engine.stop(sid,owner=owner)
            if action=='status':
                if limited:return provider_reply(h,limited,status=200)
                progress=self.engine.progress(sid,owner=owner) if record and record.compat else {}
                recovery={}
                if record and record.owner==owner and record.compat and state=='failed':
                    try:self.engine.check_compat_recovery(record.provider)
                    except RemuxError as error:recovery={'retry_after_ms':error.metrics['retry_after_ms']}
                return h.send(200,{'state':state,**recovery,**({'progress':progress} if progress else {}),
                                  **({'package':'validated'} if state=='ready' and record and record.compat else {}),
                                  **({'diagnostic':diagnostic(reason)} if reason else {})})
            return h.send(200,{'ok':True})
        if action not in ('probe','start','compat','provider-status'):return h.send(404,{'error':'Não encontrado'})
        fields={'token','native_video_url'}|({'offset','attempt'} if action in ('start','compat') else set())
        if action=='compat':fields.add('preflight')
        if 'preflight' in data and data['preflight'] is not True:
            return h.send(400,{'error':'Tentativa de vídeo inválida'})
        attempt=data.get('attempt')
        if 'attempt' in data and (not isinstance(attempt,str) or not ATTEMPT.fullmatch(attempt)):
            return h.send(400,{'error':'Tentativa de vídeo inválida'})
        raw=data.get('native_video_url')
        if set(data)-fields or not isinstance(raw,str) or len(raw)>400 or not raw.startswith(origin+NATIVE_PREFIX):
            return h.send(400,{'error':'Referência de vídeo inválida'})
        ref=raw[len(origin+NATIVE_PREFIX):].split('/')
        if (len(ref)!=2 or not TOKEN.fullmatch(ref[0]) or
                not (NATIVE_RESOURCE.fullmatch(ref[1]) or action=='provider-status' and re.fullmatch(r'[a-f0-9]{32}\.m3u8',ref[1]))):
            return h.send(400,{'error':'Referência de vídeo inválida'})
        offset=data.get('offset',0)
        if type(offset) not in (int,float) or not 0<=offset<=172800 or not math.isfinite(offset):
            return h.send(400,{'error':'Posição inválida'})
        if not h.rate(('vod-remux',owner),24,60) or not h.rate('vod-remux-global',180,60):
            return h.send(429,{'error':'Aguarde antes de tentar novamente'})
        provider=None
        catalog_match=None
        began=time.monotonic()
        try:
            with self.grant(h,tickets,ref,owner,allow_manifest=action=='provider-status') as (row,upstream):
                # Credentials never enter argv/manifest/diagnostic. The cached
                # identity changes when a new authorized catalog is published.
                source=self.source_key(row,upstream)
                provider=self.access.provider_key(row,upstream)
            if action=='probe':
                # A stale inspection for an already-ready package is only a
                # metadata read. Never compete with its FFmpeg, or report a
                # later provider hold as a failure of already-published media.
                with self.lock:
                    ready=next((entry.info for sid,entry in self.sessions.items()
                                if entry.owner==owner and entry.source==source and entry.info is not None
                                and self.engine.result(sid,owner=owner)[0]=='ready'),None)
                if ready is not None:return self.probe_response(h,row,ready)
            self.access.provider_check(provider)
            if action=='provider-status':return h.send(200,{'state':'available'},headers={'Cache-Control':'private, no-store'})
            if action=='compat':
                # Run before FFprobe and the catalogue lookup on repeated
                # attempts. The 429 provider hold still takes precedence.
                self.engine.check_compat_recovery(provider)
            if action=='compat' and not (row.vod_playback_attempted or data.get('preflight') is True and row.vod_uhd_probed):
                # Also accept a prior owned HLS remux that the browser tried.
                with self.lock:
                    prepared=any(e.owner==owner and e.source==source for e in self.sessions.values())
                if not prepared:return h.send(409,{'error':'Reprodução original não tentada'})
            address=self.loopback+NATIVE_PREFIX+'/'.join(ref)
            if action=='probe':
                # Reuse a completed inspection without interrupting a
                # legitimate Original read or contacting the provider.
                cached=self.engine.cached_probe(source)
                if cached is not None:return self.probe_response(h,row,cached)
            legacy=action=='compat' and bool(re.search(r'\bAFTM\b',h.headers.get('User-Agent',''),re.I))
            with self.prepare(source,owner,offset,attempt,action) as start:
                with self.lock:
                    info=next((e.info for sid,e in self.sessions.items()
                               if e.owner==owner and e.source==source and e.info is not None
                               and self.engine.result(sid,owner=owner)[0] in ('starting','ready')),None)
                if info is None:info=self.engine.probe(address,cache_key=source)
                self.access.provider_check(provider)
                with self.grant(h,tickets,ref,owner):
                    pass
                if action=='compat':
                    # Falha real de reprodução (ex.: iPhone code 4 num
                    # 1080p HEVC) também libera o H.264 compatível; sem
                    # tentativa prévia, só o heurístico 4K/HEVC10.
                    if not (row.vod_playback_attempted or
                        info.width>1920 or info.height>1080 or
                        info.video_codec=='hevc' and '10' in info.pixel_format and row.vod_item and
                        re.search(r'\b(?:4k|uhd|2160p)\b',row.vod_item.get('name',''),re.I)):
                        raise PermissionError('Mídia fora do modo 4K')
                    # Resolve from active authorized catalogue instead of a client URL.
                    alternative=h.vod_compat_alternative(row,upstream)
                    log_outcome('catalog_match','matched' if alternative else 'no_match',metrics={'layer':'2_catalog_fhd_fallback',
                        'fallback_reason':None if alternative else 'no_catalog_equivalent'})
                    catalog_match='matched' if alternative else 'no_match'
                    if alternative:return h.send(200,{**alternative,'catalog_match':catalog_match})
                    # A mere capability hint is not a decode failure. Use CPU
                    # before playback only for explicitly identified AFTM.
                    if data.get('preflight') is True and not legacy:
                        raise RemuxError('compat_unsupported')
                if action in ('start','compat') and (not offset or info.duration and offset<info.duration):
                    with self.lock:
                        if self.starts.get(owner) is not start or attempt and self._is_cancelled(owner,attempt):
                            raise RemuxError('attempt_cancelled')
                        sid=None
                        for stale,entry in tuple(self.sessions.items()):
                            state,_=self.engine.result(stale,owner=entry.owner)
                            # Keep owned failure diagnostics until the engine's
                            # tombstone TTL. A seek only replaces active jobs.
                            if state=='missing':
                                self.sessions.pop(stale,None)
                            elif state!='failed' and not entry.live and entry.owner==owner:
                                if (entry.source,entry.offset,entry.compat)==(source,offset,action=='compat'):
                                    entry.attempts.add(attempt)
                                    sid=stale
                                else:
                                    self.sessions.pop(stale,None)
                                    self.engine.stop(stale,owner=owner)
                        if sid is None:
                            self.access.provider_check(provider)
                            if action=='compat' and (provider in self.access.providers or source in self.inputs or self.original[source]):
                                # Cleanup can finish after stop() returned.
                                # Leave the scarce compatibility slot free
                                # until the previous input releases its lease.
                                raise RemuxError('compat_input_busy',metrics={'retry_after_ms':1000})
                            sid=(self.engine.start(address,info,offset=offset,owner=owner,compat=True,device=row.device,
                                                   recovery_scope=provider,**({'legacy':True} if legacy else {}))
                                 if action=='compat' else self.engine.start(address,info,offset=offset,owner=owner))
                            self.sessions[sid]=Session(owner,*ref,{attempt},source,offset,action=='compat',info,provider)
                else:sid=None
            if action=='probe':return self.probe_response(h,row,info)
            if sid is None:return h.send(400,{'error':'Posição inválida'})
            # A reused package can already be validated: return that fact
            # so the client avoids a second status round-trip. No additional
            # upstream connection and no speculative ready state.
            ready=self.engine.result(sid,owner=owner)[0]=='ready'
            return h.send(200,{'url':origin+PREFIX+sid+'/index.m3u8','session':sid,
                               'offset':offset,'duration':info.duration,
                               **({'state':'ready','package':'validated'} if ready else {}),
                               **({'transport':'mpegts'} if legacy else {}),
                               **({'catalog_match':catalog_match} if catalog_match else {})})
        except PermissionError:return h.send(403,{'error':'Sessão de vídeo inválida'})
        except ProviderLimited as error:
            return self.rate_limited(h,action,error,began)
        except RemuxError as e:
            if provider:
                try:self.access.provider_check(provider)
                except ProviderLimited as error:return self.rate_limited(h,action,error,began)
            code=diagnostic(e.code)
            if action in ('start','compat'):log_outcome('start','failed',code,metrics=getattr(e,"metrics",None))
            capacity=code in ('busy','probe_busy','storage','compat_busy','compat_start_cooldown')
            status=409 if code=='attempt_cancelled' else 429 if capacity else 503 if code=='compat_input_busy' else 502
            delay=(e.metrics or {}).get('retry_after_ms') if code in ('compat_input_busy','compat_start_cooldown') else None
            return h.send(status,{'error':'Não foi possível preparar este formato','diagnostic':code,
                                  **({'catalog_match':catalog_match} if catalog_match else {}),
                                  **({'retry_after_ms':delay} if delay else {})},
                          **({'headers':{'Retry-After':str(math.ceil(delay/1000)), 'Cache-Control':'private, no-store'}} if delay else {}))
        except (OSError,RuntimeError,ValueError):
            log_outcome(action,'failed','service_unavailable')
            return h.send(503,{'error':'Preparação de vídeo temporariamente indisponível','diagnostic':'service_unavailable'})

    @staticmethod
    def rate_limited(h,action,error,began):
        if action!='provider-status':
            log_outcome(action,'deferred','upstream_rate_limited',metrics={
                'layer':'3_server_h264_compat' if action=='compat' else '1_native_4k',
                'upstream_status':429,'retry_after_ms':error.ms,'fallback_reason':'upstream_rate_limited',
                'elapsed_ms':round((time.monotonic()-began)*1000)})
        return provider_reply(h,error)

    def serve(self,h,path,tickets):
        try:origin=h.origin()
        except (PermissionError,ValueError):return h.send(403,{'error':'Origem não autorizada'})
        if not self.allowed(h,origin):return h.send(403,{'error':'Origem não autorizada'})
        ref=path.removeprefix(PREFIX).split('/')
        if len(ref)!=2 or urlsplit(h.path).query or not SESSION.fullmatch(ref[0]):
            return h.send(404,b'','text/plain')
        sid,name=ref
        kind=FILES.get(name) or (('video/mp2t' if name.endswith('.ts') else 'video/iso.segment') if SEGMENT.fullmatch(name) else None)
        if not kind:return h.send(404,b'','text/plain')
        with self.lock:entry=self.sessions.get(sid)
        if not entry:return h.send(404,b'','text/plain')
        owner,ticket,resource=entry.owner,entry.ticket,entry.resource
        try:
            with self.grant(h,tickets,(ticket,resource),owner,live=entry.live):pass
        except PermissionError:
            self.stop_for_ticket(ticket,owner)
            return h.send(403,b'','text/plain')
        except (RuntimeError,ValueError):return h.send(503,b'','text/plain')
        # Modern clients poll the owned status before giving the URL to the
        # player. Old clients may fetch immediately, within the same FFmpeg bound.
        until=time.monotonic()+(self.engine.startup_timeout+.2 if name=='index.m3u8' else 0)
        handle=self.engine.open(sid,name,owner=owner)
        while handle is None and time.monotonic()<until and self.engine.result(sid,owner=owner)[0]=='starting':
            time.sleep(.08);handle=self.engine.open(sid,name,owner=owner)
        if handle is None:
            if entry.provider:
                try:self.access.provider_check(entry.provider)
                except ProviderLimited as error:return provider_reply(h,error)
            state,reason=self.engine.result(sid,owner=owner)
            if state=='failed':
                return h.send(502,b'','text/plain',{'X-WV-Remux-Diagnostic':diagnostic(reason)})
            headers={'Retry-After':'1'} if state=='starting' else None
            return h.send(503 if headers else 404,b'','text/plain',headers)
        with handle:
            try:
                with self.grant(h,tickets,(ticket,resource),owner,live=entry.live) as (row,_):
                    if not entry.live and h.command=='GET' and name.startswith('seg-'):row.vod_playback_attempted=True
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
                    MEDIA_EGRESS.reserve(len(chunk))
                    h.wfile.write(chunk);remaining-=len(chunk)
            except (BrokenPipeError,ConnectionResetError,TimeoutError,EgressLimit):h.close_connection=True


def relay_access(server):
    access=getattr(server,'wv_remux_access',None)
    if access is None:
        with CONFIG_LOCK:
            access=getattr(server,'wv_remux_access',None)
            if access is None:
                access=server.wv_remux_access=RelayAccess()
    return access


def original_access(h,row,upstream):
    return relay_access(h.server).allow(h.server,row,upstream,h.connection)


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
                    if not path.startswith(NATIVE_PREFIX) and not re.fullmatch(re.escape(TV_MEDIA_PREFIX)+TOKEN.pattern+'/'+LIVE_RESOURCE.pattern,path):return self.send(404,b'','text/plain')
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
                ext=RemuxHttp(listener.server_address[1],access=relay_access(server));ext.input_http=listener
                listener.wv_remux=ext
                listener.wv_remux_access=ext.access
                threading.Thread(target=listener.serve_forever,daemon=True,name='wv-remux-input').start()
                server.wv_remux=ext
            except BaseException:
                listener.server_close()
                raise
        return ext
