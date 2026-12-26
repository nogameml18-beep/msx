"""Experimental persistent import queue for authorized M3U catalogs."""
from collections import OrderedDict
import contextlib
import copy
import hashlib
import hmac
import json
import logging
import math
import os
import re
from provider_registry import ProviderRegistry, ProviderLoginError, resolve, resolve_account, base_url, PROVIDER_PORTS
import http.client
import ipaddress
import shutil
import sqlite3
import socket
import ssl
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote, parse_qsl

import android_device_cloud as android_cloud
from catalog_store import (CatalogStore, CatalogIntegrityError, CatalogReuseUnavailable, catalog_storage_error,
                           playlist_revision_hash, channel_group, clean_provider_text, m3u_epg_sources,
                           xtream_xmltv_source)
from catalog_limits import CatalogLimitError, CatalogStoragePressure, budget, log_limit
from xtream_index import copy_index, discard_unpublished
from xtream_direct import XtreamDirect, source_from_m3u
from xtream_sync import (CatalogSyncError, ProviderCatalogHTTP, SyncRateLimit, SyncTransport, SyncHostBusy,
                         XtreamPreparer, delete_snapshot, lookup_live_window, lookup_live_station_window, lookup_snapshot, lookup_legacy_live_identity,
                         lookup_summary, migrate_snapshot, queued_refresh_source, save_snapshot,
                         sync_request_gap)
from source_vault import SourceVault, PREFIX
from catalog_stream_encoding import CatalogEncodingReader
import provider_http_profiles as http_profiles
from provider_http_profiles import provider_query
from parental_categories import adult_category, adult_metadata
from xmltv_guide import XmltvGuide, viewer_zone, day_bounds, day_schedule, labels, network_hint

ALLOWED_PORTS = PROVIDER_PORTS
MAX_QUEUED = 10
BOOTSTRAP_FOLD = 24
BOOTSTRAP_GROUPS = 24
SOURCE_REUSE_SECONDS = 90
MIN_FREE_BYTES = 64 * 1024 * 1024
DEFAULT_RAILWAY_BUDGET_MB = 400
MAX_AUTO_RAILWAY_BUDGET_MB = 4000
STORAGE_RECOVERY_MARGIN = 16 * 1024 * 1024
M3U_RETRY_SECONDS = 900
STORAGE_RETRY_DELAYS = (60, 120, 900)
_LOG = logging.getLogger(__name__)
QUOTA_MESSAGES = {
    'storage': 'Limite de armazenamento atingido; a revisão não foi publicada.',
    'catalog_capacity': 'A lista excedeu os limites de sincronização; a revisão não foi publicada.',
}
PANEL_FAILURE_MESSAGES = {
    'upstream_429':'Provedor limitou acesso (HTTP 429)',
    'storage':'Espaço insuficiente no catálogo do servidor',
    'timeout':'Tempo limite ao baixar a lista',
    'upstream_401':'Credenciais recusadas pelo provedor (HTTP 401)',
    'upstream_403':'Provedor bloqueou o acesso (HTTP 403)',
    'upstream_404':'Lista não encontrada no provedor (HTTP 404)',
    'upstream_406':'Provedor recusou o formato da requisição (HTTP 406)',
    'upstream_5xx':'Provedor temporariamente indisponível (HTTP 5xx)',
    'dns':'Domínio inacessível (DNS)',
    'ssl':'Falha no certificado TLS do provedor',
    'redirect_blocked':'Redirecionamento inseguro ou não autorizado',
    'connection':'Não foi possível conectar ao provedor',
    'unauthorized':'Usuário ou senha recusados pelo provedor',
    'account_inactive':'Conta vencida ou inativa no provedor',
    'provider_unavailable':'Nenhum servidor do provedor respondeu',
    'temporary':'Provedor temporariamente indisponível',
    'superseded':'Substituída por uma lista mais recente',
    'api_unsupported':'API Xtream não disponível para esta lista',
    'invalid_source':'Credencial ou URL M3U inválida',
    'incomplete':'Download da lista incompleto',
    'catalog_capacity':'A lista excedeu o limite do catálogo',
    'empty_catalog':'Lista vazia: o provedor não retornou itens; confira o plano/bouquet e use Reimportar',
    'unsupported_encoding':'Provedor respondeu em codificação não suportada; use Reimportar ou troque o DNS',
    'catalog_shrink':'Provedor retornou catálogo muito menor que o atual; anterior preservado',
    'import_failed':'Falha interna ao preparar o catálogo no servidor',
    'host_busy':'Outra sincronização deste provedor está em andamento',
}

# Etapa enumerada da importação (painel/log); nunca URL nem credencial.
IMPORT_STAGE_LABELS={
    'validate':'validação da URL','connecting':'conexão com o provedor',
    'xtream_auth':'autenticação Xtream',
    'xtream_live_categories':'categorias ao vivo (Xtream)',
    'xtream_movie_categories':'categorias de filmes/VOD (Xtream)',
    'xtream_series_categories':'categorias de séries (Xtream)',
    'xtream_live':'canais ao vivo (Xtream)','xtream_movie':'filmes/VOD (Xtream)',
    'xtream_series':'séries (Xtream)','xtream_items':'itens Xtream',
    'm3u_download':'download da lista M3U','m3u_parse':'leitura da lista M3U',
    'fetch':'download da lista','parse':'leitura da lista',
    'ingesting':'download da lista','validating':'validação do catálogo',
    'indexing_live':'canais ao vivo','indexing_movies':'filmes/VOD',
    'indexing_series':'séries','finalizing':'finalização do catálogo',
    'staging':'gravação do catálogo','publish':'publicação do catálogo',
    'waiting_rate_limit':'aguardando limite do provedor',
}

def _counts_text(counts):
    if not counts:return ''
    return ('ao vivo %d · filmes %d · séries %d' % (
        counts.get('live',0),counts.get('movie',counts.get('movies',0)),
        counts.get('series',0)))

def _normalize_counts(counts):
    if not isinstance(counts,dict):return None
    out={}
    for kind in ('live','movie','series'):
        value=counts.get(kind,counts.get('movies') if kind=='movie' else None)
        out[kind]=value if type(value) is int and value>=0 else 0
    return out

def _failure_reason(code,stage=None,status=None,received=None,previous=None,attempts=None,profiles_tried=None):
    base=PANEL_FAILURE_MESSAGES.get(code,PANEL_FAILURE_MESSAGES['import_failed'])
    parts=[base]
    label=IMPORT_STAGE_LABELS.get(stage)
    if label:parts.append('etapa: '+label)
    if type(status) is int and 100<=status<=599 and str(status) not in base:
        parts.append('HTTP %d'%status)
    received=_normalize_counts(received);previous=_normalize_counts(previous)
    if received is not None:
        text='recebidos: '+_counts_text(received)
        if previous is not None:text+='; anterior: '+_counts_text(previous)
        parts.append(text)
    elif previous is not None:
        parts.append('anterior: '+_counts_text(previous))
    reason='; '.join(parts)+'.'
    if attempts and len(attempts)>1:
        tried=[]
        for attempt in attempts[:-1]:
            piece=IMPORT_STAGE_LABELS.get(attempt.get('stage'),attempt.get('stage') or 'tentativa')
            if attempt.get('http_status'):piece+=' HTTP %d'%attempt['http_status']
            tried.append(piece)
        reason+=' Tentativas anteriores: '+', '.join(tried)+'.'
    tried=http_profiles.sanitize_tried(profiles_tried)
    if len(tried)>1 or (tried and status in (403,406)):
        reason+=' Perfis de requisição tentados: '+', '.join(tried)+'.'
    if code=='catalog_shrink' and received and sum(received.values())>0:
        reason+=' Use Importar mesmo assim para aceitar o catálogo menor.'
    return reason

def _attempt_of(error,stage=None):
    code=CatalogJobs._import_error_code(error)
    status=getattr(error,'status',None)
    attempt={'code':code,'stage':getattr(error,'stage',None) or stage,
            'http_status':status if type(status) is int and 100<=status<=599 else None}
    tried=http_profiles.sanitize_tried(getattr(error,'profiles_tried',None))
    if tried:attempt['profiles_tried']=tried
    return attempt



def _queue_full(count, additional=1):
    if count+additional>MAX_QUEUED:
        log_limit('catalog_queue',count+additional,MAX_QUEUED,'jobs',stage='queue')
        return True
    return False


def is_catalog_storage_pressure(error):
    return (isinstance(error,CatalogStoragePressure) or catalog_storage_error(error)
            or (isinstance(error,ValueError) and str(error)=='Espaço de armazenamento insuficiente para importar'))


_LOG_CAUSES=frozenset(PANEL_FAILURE_MESSAGES)|{
    'import_failed','m3u_stream_preferred','xtream_items','xtream_requests',
    'xtream_response_bytes','xtream_record_bytes','xtream_categories',
    'xtream_category_bytes','xtream_staged_bytes','xtream_buffered_bytes',
    'xtream_wire_bytes','xtream_bytes','m3u_items','m3u_bytes','m3u_line_bytes',
    'm3u_wire_bytes','response_seconds'}

def log_import_failure(stage, error, code=None):
    # Never log exception text, arguments, URLs, device ids or response bodies.
    # Só enums internos: estágio, código do painel, causa enumerada, HTTP e
    # tipo da exceção — suficiente para diagnosticar sem vazar a lista.
    stage=getattr(error,'stage',stage)
    if stage not in IMPORT_STAGE_LABELS:stage='fetch'
    status=getattr(error,'status',None)
    if type(status) is not int or not 100<=status<=599:status=None
    cause=getattr(error,'diagnostic',None) or getattr(error,'limit',None) or code
    safe_code=next((c for c in (code,getattr(error,'diagnostic',None),getattr(error,'code',None))
                    if c in PANEL_FAILURE_MESSAGES),None)
    if safe_code is None:
        safe_code=('catalog_capacity' if isinstance(cause,str) and cause.endswith(('_bytes','_items','_requests','_categories'))
                   else 'incomplete' if cause=='m3u_stream_preferred' else 'import_failed')
    if cause not in _LOG_CAUSES:cause=safe_code
    print(json.dumps(dict(event='catalog_import_failure',level='warning',stage=stage,
                          code=safe_code,cause=cause,http_status=status,
                          exception=type(error).__name__),
                     separators=(',',':')),file=sys.stderr,flush=True)


def log_import_complete(route, count, started, created, *, timings=None, wire_bytes=None, cooldown=None):
    # One sanitized line per fully published job; leave it visible with the
    # production WARNING log setting. All fields are numeric or internal enums.
    allowed=('m3u','m3u_fallback','xtream','reuse')
    if route not in allowed:return
    elapsed=round((time.monotonic()-started)*1000)
    data=dict(event='catalog_sync_complete',level='info',route=route,items=int(count),
              elapsed_ms=elapsed,queue_wait_ms=max(0,round((time.time()-created)*1000)-elapsed))
    if wire_bytes is not None:data['wire_bytes']=int(wire_bytes)
    if cooldown is not None:data['cooldown_ms']=round(cooldown*1000)
    for key in ('strategy_ms','connect_ms','read_parse_ms','staging_ms','verify_publish_ms'):
        if timings is not None and key in timings:data[key]=int(timings[key])
    print(json.dumps(data,separators=(',',':')),flush=True)

class CatalogFetchError(ValueError):
    def __init__(self,code,status=None,stage=None):
        self.code=code
        self.status=status
        if stage is not None:self.stage=stage
        super().__init__(PANEL_FAILURE_MESSAGES[code])


def catalog_timeout():
    try:return min(90,max(15,int(os.getenv('WV_CATALOG_CONNECT_TIMEOUT_SECONDS','30'))))
    except ValueError:return 30


def catalog_user_agent():
    raw=os.getenv('WV_CATALOG_USER_AGENT','VLC/3.0.21 LibVLC/3.0.21')
    return raw if 0<len(raw)<=256 and all(32<=ord(c)<127 for c in raw) else 'VLC/3.0.21 LibVLC/3.0.21'


def validate_url(url):
    try:return _validate_url(url)
    except ValueError as error:
        log_import_failure('validate',error,'invalid_source')
        raise


def _validate_url(url):
    if not isinstance(url,str) or len(url)>4000 or any(c.isspace() or ord(c)<32 or c==chr(92) for c in url):
        raise ValueError('URL de catálogo inválida')
    try:
        u=urlsplit(url)
        port=u.port if u.port is not None else (443 if u.scheme=='https' else 80)
    except ValueError:
        raise ValueError('URL de catálogo inválida') from None
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.fragment or port not in ALLOWED_PORTS:
        raise ValueError('URL de catálogo inválida ou porta não permitida')
    return u,port

class CatalogHTTPStatus(ValueError):
    """Expose only the numeric upstream status, not the URL or response body."""
    def __init__(self,status):
        super().__init__('Origem não retornou catálogo HTTP 200; redirecionamentos não aceitos')
        self.status=status

class TemporaryCatalogError(ValueError):
    """Keep transport status without exposing the source URL or response body."""
    def __init__(self, message, status=503, retry_after=None):
        super().__init__(message)
        self.status = status
        self.raw_retry_after = retry_after
        delay = str(retry_after or '').strip()
        self.retry_after = int(delay) if delay.isascii() and delay.isdigit() and len(delay)<=8 else 0


class TimedReader:
    def __init__(self,response,seconds=600,source_url=None):
        self.response=response
        self.seconds=seconds
        self.deadline=time.monotonic()+seconds
        self.received=0
        self.expected=response.length
        self.source_url=source_url
    def readline(self,limit):
        if (now:=time.monotonic())>self.deadline:
            log_limit('response_seconds',now-self.deadline+self.seconds,self.seconds,'seconds',stage='download')
            raise ValueError('Tempo limite de importação atingido')
        try:data=self.response.readline(limit)
        except http.client.IncompleteRead:raise ValueError('Transferência HTTP incompleta') from None
        self.received+=len(data)
        if not data and self.expected is not None and self.received!=self.expected:raise ValueError('Transferência HTTP incompleta')
        return data
    def read(self,limit):
        if (now:=time.monotonic())>self.deadline:
            log_limit('response_seconds',now-self.deadline+self.seconds,self.seconds,'seconds',stage='download')
            raise ValueError('Tempo limite de importação atingido')
        try:data=self.response.read(limit)
        except http.client.IncompleteRead:raise ValueError('Transferência HTTP incompleta') from None
        self.received+=len(data)
        if not data and self.expected is not None and self.received!=self.expected:raise ValueError('Transferência HTTP incompleta')
        return data

@contextlib.contextmanager
def open_catalog(url, *, timeout=None, seconds=None, on_status=None, follow_m3u_redirects=False,
                 accept_compression=None, sync_redirect_pause=0, allow_public_redirects=False,
                 redirect_guard=None, user_agent=None):
    if timeout is None:timeout=catalog_timeout()
    if seconds is None:seconds=budget('SYNC_SECONDS')
    deadline=time.monotonic()+seconds
    conn=None
    stage='fetch'
    start_path=None
    redirects=contextlib.ExitStack()
    seen_hosts=set()
    if accept_compression is None:accept_compression=follow_m3u_redirects
    identity_retry=False;redirects_used=0
    # Cascata de perfis (provider_http_profiles): 406/403-WAF tenta o
    # próximo perfil com a MESMA URL/credencial; 429 nunca cascata.
    # Cache por origem faz catálogo/EPG/login começarem pelo perfil que
    # já funcionou neste host.
    original_url=url
    profile_order=http_profiles.cascade_order(url)
    request_cookies=http_profiles.new_request_cookie_jar()
    profile_index=0;profiles_tried=[]
    try:
        for hop in range(64):
            u,port=validate_url(url)
            if start_path is None:start_path=u.path
            seen_hosts.add(u.hostname)
            remaining=deadline-time.monotonic()
            if remaining<=0:
                log_limit('response_seconds',seconds-remaining,seconds,'seconds',stage='download')
                raise ValueError('Tempo limite de importação atingido')
            addresses=socket.getaddrinfo(u.hostname,port,type=socket.SOCK_STREAM)
            def public_address(raw):
                try:ip=ipaddress.ip_address(raw)
                except ValueError:return False
                return ip.is_global and not (ip.is_multicast or ip.is_reserved or
                    ip.is_unspecified or ip.is_loopback or ip.is_link_local or
                    ip.version==6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                        ip in ipaddress.ip_network('64:ff9b::/96') or
                        ip in ipaddress.ip_network('64:ff9b:1::/48')))
            # SSRF: so enderecos publicos sao discados (IP pinado +
            # Host/SNI do nome). Registro privado/ULA misturado no DNS
            # de host legitimo da lista nao derruba o fetch, e nenhum
            # endereco nao-publico e tocado; sem nenhum publico, barra.
            candidates=[]
            for address in addresses:
                ip=address[4][0]
                if ip not in candidates and public_address(ip):
                    candidates.append(ip)
            if not candidates:
                raise CatalogFetchError('redirect_blocked' if redirects_used else 'invalid_source')
            dial=min(timeout,remaining)
            response=None;last_error=None
            for ip in candidates[:4]:
                remaining=deadline-time.monotonic()
                if remaining<=0:break
                conn=(http.client.HTTPSConnection(u.hostname,port,timeout=dial,context=ssl.create_default_context())
                      if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=dial))
                try:
                    # Connect curto por endereco (primeiro morto/AAAA sem
                    # rota nao consome o timeout inteiro); depois o
                    # socket volta ao timeout de leitura do chamador.
                    # IP pinado; Host/SNI seguem o nome cadastrado.
                    connect_timeout=min(dial,5,remaining)
                    conn._create_connection=lambda address,timeout=None,source_address=None: socket.create_connection((ip,port),connect_timeout,source_address)
                    conn.connect()
                    if getattr(conn,'sock',None) is not None:
                        conn.sock.settimeout(dial)
                    profile_name=profile_order[profile_index]
                    headers=http_profiles.headers_for(
                        profile_name,current_user_agent=user_agent or catalog_user_agent(),
                        current_encoding=('gzip, deflate, br' if accept_compression and not identity_retry else 'identity'),
                        allow_encoding=('gzip','deflate','br') if accept_compression and not identity_retry else (),
                        cookie=request_cookies.cookie_header(http_profiles.origin_key(url)))
                    conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers=headers)
                    response=conn.getresponse()
                    break
                except (OSError,http.client.HTTPException) as error:
                    last_error=error
                    conn.close();conn=None
                    if isinstance(error,socket.gaierror):raise
                    continue
            if response is None:
                if last_error is not None:raise last_error
                raise TemporaryCatalogError('Tempo limite de importação atingido',408)
            try:_set_cookies=response.msg.get_all('Set-Cookie')
            except Exception:_set_cookies=None
            if isinstance(_set_cookies,(list,tuple)):
                request_cookies.store_cookies(http_profiles.origin_key(url),_set_cookies)
            if (follow_m3u_redirects or allow_public_redirects) and response.status in (301,302,303,307,308):
                location=response.getheader('Location')
                if (redirects_used>=4 or not isinstance(location,str) or not location or len(location)>4000 or
                    any(c.isspace() or ord(c)<32 or c=='\\' for c in location)):
                    raise CatalogFetchError('redirect_blocked',response.status)
                target=urljoin(url,location)
                try:destination,target_port=validate_url(target)
                except ValueError:raise CatalogFetchError('redirect_blocked',response.status) from None
                # Only a user-supplied playlist can opt into public redirects.
                # Location is used as supplied; never copy auth query parameters.
                same_host=(destination.hostname.rstrip('.').lower()
                           ==u.hostname.rstrip('.').lower())
                # Upgrade http->https do MESMO host da lista (painel
                # sem porta explicita atras de proxy) nao e cross-host:
                # credencial continua no host cadastrado. Downgrade
                # https->http e cross-host sem opt-in seguem barrados.
                upgrade=same_host and u.scheme=='http' and destination.scheme=='https'
                cross=not upgrade and (destination.scheme,destination.hostname.rstrip('.').lower(),target_port)!=(
                       u.scheme,u.hostname.rstrip('.').lower(),port)
                if cross and (not allow_public_redirects or u.scheme=='https' and destination.scheme!='https'):
                    raise CatalogFetchError('redirect_blocked',response.status)
                if u.scheme=='https' and destination.scheme!='https':
                    raise CatalogFetchError('redirect_blocked',response.status)
                if destination.hostname not in seen_hosts and redirect_guard:
                    redirects.enter_context(redirect_guard(target))
                    seen_hosts.add(destination.hostname)
                conn.close()
                conn=None
                redirects_used+=1
                url=target
                if sync_redirect_pause:
                    if (next_hop:=time.monotonic()+sync_redirect_pause)>=deadline:
                        log_limit('response_seconds',seconds+next_hop-deadline,seconds,'seconds',stage='redirect')
                        raise TemporaryCatalogError('Tempo limite de importação atingido',408)
                    time.sleep(sync_redirect_pause)
                continue
            if response.status!=200:
                if (http_profiles.should_cascade(response.status,response.getheader)
                        and profile_index+1<len(profile_order)):
                    profiles_tried.append(profile_order[profile_index])
                    http_profiles.MEMORY.invalidate(http_profiles.origin_key(url),
                                                    profile_order[profile_index])
                    http_profiles.MEMORY.invalidate(http_profiles.origin_key(original_url),
                                                    profile_order[profile_index])
                    conn.close();conn=None
                    profile_index+=1
                    url=original_url;redirects_used=0;identity_retry=False
                    # Pausa curta entre perfis: não martelar o WAF/painel
                    # com a mesma credencial em rajada.
                    if deadline-time.monotonic()>1:time.sleep(.25)
                    continue
                tried=profiles_tried+[profile_order[profile_index]]
                if on_status is not None:
                    try:on_status(response.status,response.getheader('Retry-After'))
                    except Exception as error:
                        error.catalog_host=SyncTransport._scope(url)
                        error.profiles_tried=tried
                        raise
                if 300<=response.status<400:
                    error=CatalogFetchError('redirect_blocked',response.status)
                    error.profiles_tried=tried;raise error
                if response.status in (408,429) or 500<=response.status<600:
                    error=TemporaryCatalogError('Origem do catálogo indisponível',response.status,response.getheader('Retry-After'))
                    error.catalog_host=SyncTransport._scope(url)
                    error.profiles_tried=tried
                    raise error
                error=CatalogHTTPStatus(response.status)
                error.profiles_tried=tried
                raise error
            encoding=response.getheader('Content-Encoding','identity').strip().lower().split(';')[0].strip()
            if encoding=='x-gzip':encoding='gzip'
            remaining=deadline-time.monotonic()
            if remaining<=0:
                log_limit('response_seconds',seconds-remaining,seconds,'seconds',stage='download')
                raise TemporaryCatalogError('Tempo limite de importação atingido',408)
            stage='parse'
            http_profiles.MEMORY.remember(http_profiles.origin_key(url),profile_order[profile_index])
            http_profiles.MEMORY.remember(http_profiles.origin_key(original_url),profile_order[profile_index])
            if encoding in ('','identity'):
                reader=TimedReader(response,seconds=remaining,source_url=url)
                reader.profile=profile_order[profile_index]
                reader.profiles_tried=profiles_tried+[profile_order[profile_index]]
                yield reader
            elif accept_compression and not identity_retry and encoding in ('gzip','deflate','br'):
                xtream=start_path=='/player_api.php' and not follow_m3u_redirects
                try:
                    reader=CatalogEncodingReader(response,encoding,expected=response.length,
                        max_bytes=budget('XTREAM_MAX_RESPONSE_BYTES' if xtream else 'M3U_MAX_BYTES'),
                        max_line=budget('M3U_MAX_LINE_BYTES') if not xtream else 65536,
                        seconds=remaining,stage='xtream' if xtream else 'm3u')
                except ValueError as error:
                    if str(error)!='Codificação de catálogo não suportada':raise
                    conn.close();conn=None
                    identity_retry=True
                    continue
                reader.source_url=url
                reader.profile=profile_order[profile_index]
                reader.profiles_tried=profiles_tried+[profile_order[profile_index]]
                yield reader
            elif accept_compression and not identity_retry:
                # Provedor forçou br/zstd/etc. sem termos anunciado (ou o
                # decoder não está instalado): repete uma vez pedindo
                # identity, em vez de derrubar a importação inteira.
                conn.close();conn=None
                identity_retry=True
                continue
            else:
                error=ValueError('Codificação de catálogo não suportada')
                error.code='unsupported_encoding'
                raise error
            return
        raise TemporaryCatalogError('Tempo limite de importação atingido',408)
    except TimeoutError as error:
        failure=TemporaryCatalogError('Tempo limite de importação atingido',408)
        failure.code='timeout'
        log_import_failure('fetch',error,'timeout')
        raise failure from None
    except (OSError,http.client.HTTPException) as error:
        if catalog_storage_error(error):raise
        code=('incomplete' if isinstance(error,http.client.IncompleteRead)
              else 'dns' if isinstance(error,socket.gaierror)
              else 'ssl' if isinstance(error,ssl.SSLError) else 'connection')
        failure=CatalogFetchError(code)
        log_import_failure('fetch',error,code)
        raise failure from None
    except Exception as error:
        code=CatalogJobs._import_error_code(error)
        log_import_failure(stage,error,code)
        raise
    finally:
        if conn:conn.close()
        redirects.close()

open_catalog.supports_redirect_guard=True

class ImportProgressReader:
    """Observe bounded reads without keeping extra copy of the catalogue."""
    def __init__(self, stream, report, cancelled=lambda:False):
        self.stream=stream
        self.cancelled=cancelled
        self.report=report
        expected=getattr(stream,'expected',None)
        self.total=expected if type(expected) is int and expected>0 else None
        self.received=0
        self.last_report=time.monotonic()

    def readline(self,limit):
        if self.cancelled():raise ValueError('Lista alterada; importação cancelada')
        data=self.stream.readline(limit)
        if self.cancelled():raise ValueError('Lista alterada; importação cancelada')
        self.received=getattr(self.stream,'received',self.received+len(data))
        now=time.monotonic()
        if data and now-self.last_report>=.75:
            self.last_report=now
            self.report()
        return data


def import_revision(owner, source, nonce):
    """Stable for the authorized source and one explicit publication request."""
    parsed,port=validate_url(source)
    identity=[owner,parsed.scheme,parsed.hostname.rstrip('.').lower(),port,parsed.path or '/',parsed.query,nonce]
    # The random import nonce is private and is never reused across refreshes.
    return hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()[:32]


def _preview_text(value, forbidden=()):
    if not isinstance(value,str):return ''
    value=' '.join(value.split())
    if (not value or '://' in value or len(value)>240
        or re.search(r'(?i)(?:password|username|api[_ -]?key|token)\s*[=:]',value)
        or any(secret in value for secret in forbidden)):
        return ''
    return value


class _BootstrapFold:
    """At most two bounded rails and category samples; never store grants."""
    def __init__(self,source,seal_art=None):
        self.seal_art=seal_art
        from urllib.parse import parse_qsl
        query=parse_qsl(urlsplit(source).query)
        self.forbidden=tuple(secret for name,secret in query
            if name.lower() in ('username','password','token','api_key','apikey') and len(secret)>=3)
        self.reset()

    def reset(self):
        self.items={kind:[] for kind in ('movie','series','live')}
        self.labels={kind:{} for kind in self.items}
        self.counts=dict.fromkeys(('live','movies','series','categories'),0)

    def add(self,kind,name,group,logo=''):
        key={'movie':'movies','series':'series','live':'live'}[kind]
        self.counts[key]+=1
        # Before profile/PIN resolution, no restricted title may appear.
        if kind not in self.items:return False
        if len(self.items[kind])>=BOOTSTRAP_FOLD:return 'full'
        if adult_category(group) or kind!='live' and channel_group(group):return False
        title,group=_preview_text(name,self.forbidden),_preview_text(group,self.forbidden)
        labels=self.labels[kind]
        if group and group not in labels and len(labels)<BOOTSTRAP_GROUPS:labels[group]=len(labels)+1
        self.counts['categories']=sum(map(len,self.labels.values()))
        rows=self.items[kind]
        if not title or len(rows)>=BOOTSTRAP_FOLD or any(x['name']==title for x in rows):return False
        item={'kind':kind,'name':title,'category':group}
        # Keep private origin artwork encrypted, never a raw provider URL in
        # the manifest. No network request occurs in the import worker.
        if kind in ('movie','series') and isinstance(logo,str):
            from media_delivery import direct_artwork
            from artwork_thumbs import provider_url
            public=direct_artwork(logo,self.forbidden)
            if public:item['logo']=public
            elif self.seal_art and provider_url(logo,self.forbidden):
                item['_sealed_art']=self.seal_art(json.dumps([logo,self.forbidden],ensure_ascii=False))
        rows.append(item)
        return True

    def payload(self):
        return dict(partial=True,counts=self.counts,items=self.items,
                    categories={kind:[dict(id=str(ident),name=name) for name,ident in labels.items()]
                                for kind,labels in self.labels.items()})


class BootstrapManifestCache:
    """Memoize display-only parsing, never existence, selection, or authorization."""
    def __init__(self):
        try:self.ttl=max(300,min(900,int(os.getenv('WV_BOOTSTRAP_METADATA_TTL_SECONDS','600'))))
        except ValueError:self.ttl=600
        self.lock=threading.Lock()
        self.entries=OrderedDict()
        self.weight=0

    def read(self,owner,job,revision,payload):
        # A running job may write under the same revision. Use its exact
        # current DB value only after all live eligibility checks.
        if len(payload)>64000:return json.loads(payload)
        key=(owner,job,revision,hashlib.sha256(payload.encode('utf-8')).digest())
        now=time.monotonic()
        with self.lock:
            hit=self.entries.pop(key,None)
            if hit:
                if now<hit[0]:
                    self.entries[key]=hit
                    return hit[2]
                self.weight-=hit[1]
        value=json.loads(payload)
        with self.lock:
            prior=self.entries.pop(key,None)
            if prior:self.weight-=prior[1]
            size=len(payload)*4
            self.entries[key]=(now+self.ttl,size,value)
            self.weight+=size
            while len(self.entries)>128 or self.weight>4*1024*1024:
                _,old=self.entries.popitem(last=False)
                self.weight-=old[1]
        return value


class CatalogJobs:
    def __init__(self,path,opener=open_catalog,*,complete_xtream=False):
        self.store=CatalogStore(path)
        self.store.series_budget_guard=self.check_space
        self._bootstrap_manifests=BootstrapManifestCache()
        self.vault=SourceVault(path)
        self.provider=ProviderRegistry(self.store)
        self.scoped_provider_urls=None
        self.refresh_provider_urls=None
        self.artwork_invalidate=None
        self.migration_allowed=None
        self.opener=opener
        self.xmltv=XmltvGuide(self._open_xmltv,
            background_opener=lambda url:self._open_xmltv(url,background=True))
        self._guide_lock=threading.Lock();self._guide_pending={};self._guide_retry=OrderedDict()
        self._guide_warm_lock=threading.Lock();self._guide_warming={};self._guide_warm_recent=OrderedDict();self._guide_warm_attempts=OrderedDict()
        self._auto_refresh_lock=threading.Lock();self._auto_refresh_pending={};self._auto_refresh_recent=OrderedDict()
        self._m3u_detail_lock=threading.Lock();self._m3u_detail_cache=OrderedDict();self._m3u_detail_pending={}
        self.direct=XtreamDirect(opener,account_opener=(lambda url:open_catalog(url,timeout=4,seconds=6))
                                 if opener is open_catalog else opener)
        self.direct.xmltv=self.xmltv
        # get_short_epg/get_simple_data_table: JSON pequeno, mas o
        # painel pode demorar p/ gerar; timeout maior que 6s sem
        # prender a thread como o xmltv.php inteiro.
        self.direct.guide_opener=lambda url:self._open_xmltv(
            url,allow_public_redirects=False,timeout=12,seconds=30)
        self.direct.xmltv_sources=self._direct_guide_feeds
        self.complete_xtream=complete_xtream
        if complete_xtream:self.direct.catalog_opener=self._open_xtream_catalog_page
        self.xtream_preparer=XtreamPreparer()
        self.direct.snapshot_lookup=lambda owner,revision,action,params:lookup_snapshot(self.store.connect,owner,revision,action,params)
        self.direct.snapshot_legacy_identity=lambda owner,revision,ident:lookup_legacy_live_identity(self.store.connect,owner,revision,ident)
        self.direct.snapshot_summary=lambda owner,revision:lookup_summary(self.store.connect,owner,revision)
        self.direct.vod_group_guard=self.check_space
        self.direct.snapshot_live_page=lambda owner,revision,c,start,limit:lookup_live_window(self.store.connect,owner,revision,c,start,limit)
        self.direct.snapshot_live_index=lambda owner,revision,c,start,limit,parental:lookup_live_station_window(self.store.connect,owner,revision,c,start,limit,parental)
        self.direct.cache_allowed=self._direct_cache_allowed
        self.wake=threading.Event()
        self.stop=threading.Event()
        self.worker=None
        self.guard=threading.Lock()
        self._storage_lock=threading.Lock()
        self._volatile_storage={}
        self._unqueued_storage={}
        self._compact_deleted=threading.Event()
        self._active_import=None
        self.activation_db_path=None
        self.activation_commit=None
        self._next_bootstrap_prune=0.0
        self._startup_prune_pending=False
        self.quarantined_sources=0
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalog_direct_epg (
                    owner TEXT PRIMARY KEY, revision TEXT NOT NULL, source TEXT NOT NULL, feeds TEXT
                );
                CREATE TABLE IF NOT EXISTS catalog_epg_sources (
                    version INTEGER PRIMARY KEY REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    source TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS import_jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, source TEXT NOT NULL,
                    state TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL,
                    updated INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_import_bootstrap (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    revision TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_activation_jobs (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    deletion_revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_recent_sources (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    revision TEXT NOT NULL, source TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_recent_source_followers(
                    donor TEXT NOT NULL REFERENCES catalog_recent_sources(job) ON DELETE CASCADE,
                    follower TEXT NOT NULL REFERENCES import_jobs(id) ON DELETE CASCADE,
                    PRIMARY KEY(donor,follower)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS catalog_import_progress (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    phase TEXT NOT NULL, received INTEGER NOT NULL, expected INTEGER,
                    published_revision TEXT, counts TEXT
                );
                CREATE TABLE IF NOT EXISTS catalog_import_errors (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    code TEXT NOT NULL, stage TEXT, http_status INTEGER, detail TEXT
                );
                CREATE TABLE IF NOT EXISTS catalog_import_accept_shrink (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS catalog_readd_jobs (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    deletion_revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_import_retry (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    source TEXT NOT NULL, expected_revision TEXT NOT NULL, expires INTEGER NOT NULL,
                    not_before INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS catalog_import_retry_expiry ON catalog_import_retry(expires);
                CREATE TABLE IF NOT EXISTS catalog_panel_retry (
                    owner TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES import_jobs(id) ON DELETE CASCADE,
                    source TEXT NOT NULL, expected_revision TEXT NOT NULL, not_before INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_host_cooldown (
                    host TEXT PRIMARY KEY, cooldown_until REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS catalog_storage_backoff (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    attempts INTEGER NOT NULL, not_before INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_storage_check (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    total INTEGER NOT NULL, budget INTEGER NOT NULL,
                    used INTEGER NOT NULL, free INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_import_wait (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    cooldown_until REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_import_refresh (
                    job TEXT PRIMARY KEY REFERENCES import_jobs(id) ON DELETE CASCADE,
                    revision TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS import_job_queue ON import_jobs(state,created);
                CREATE TABLE IF NOT EXISTS device_playlists (
                    id TEXT PRIMARY KEY, device TEXT NOT NULL, name TEXT NOT NULL,
                    created INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS device_playlist_owner ON device_playlists(device);
                CREATE TABLE IF NOT EXISTS direct_playlists(owner TEXT PRIMARY KEY, revision TEXT NOT NULL, source TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS m3u_refresh_sources(owner TEXT PRIMARY KEY, revision TEXT NOT NULL, source TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS direct_views(owner TEXT NOT NULL,revision TEXT NOT NULL,kind TEXT NOT NULL,category TEXT NOT NULL,item TEXT NOT NULL,day INTEGER NOT NULL,views INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(owner,revision,kind,category,item,day)) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS view_receipts(nonce TEXT PRIMARY KEY,created INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS view_receipts_created ON view_receipts(created);
                CREATE TABLE IF NOT EXISTS removed_primary (device TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS catalog_playlist_tombstones (
                    owner TEXT PRIMARY KEY, device TEXT NOT NULL,
                    deleted_at INTEGER NOT NULL, playlist_revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_deleted_direct_revisions (
                    owner TEXT NOT NULL, revision TEXT NOT NULL, PRIMARY KEY(owner,revision)
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS catalog_import_owner ON import_jobs(owner);
                CREATE TABLE IF NOT EXISTS android_pending_playlist_apply (
                    job TEXT PRIMARY KEY, device TEXT NOT NULL, previous_choice TEXT
                );
                CREATE TABLE IF NOT EXISTS device_playlist_choice (
                    device TEXT PRIMARY KEY, playlist TEXT NOT NULL
                );
            """)
            db.execute('BEGIN IMMEDIATE')
            # Banco legado pode ter duplicados pendentes por dono: dedupe
            # (mantém o mais recente) ANTES do índice único, senão o boot
            # entra em crash-loop e nenhum catálogo é servido.
            db.execute("""UPDATE import_jobs SET state='failed',source='',
                message='Importação duplicada removida na inicialização',updated=?
                WHERE state IN ('queued','running') AND id NOT IN (
                    SELECT id FROM import_jobs j WHERE state IN ('queued','running')
                    AND NOT EXISTS (SELECT 1 FROM import_jobs newer
                        WHERE newer.owner=j.owner AND newer.state IN ('queued','running')
                        AND (newer.created>j.created
                             OR (newer.created=j.created AND newer.rowid>j.rowid))))""",(int(time.time()),))
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_pending_per_owner
                ON import_jobs(owner) WHERE state IN ('queued','running')""")
            android_cloud.migrate_catalog(db)
            migrate_snapshot(db)
            error_columns={r['name'] for r in db.execute('PRAGMA table_info(catalog_import_errors)')}
            for column,kind in (('stage','TEXT'),('http_status','INTEGER'),('detail','TEXT')):
                if column not in error_columns:
                    db.execute('ALTER TABLE catalog_import_errors ADD COLUMN '+column+' '+kind)
            retry_columns={r['name'] for r in db.execute('PRAGMA table_info(catalog_import_retry)')}
            if 'not_before' not in retry_columns:
                db.execute('ALTER TABLE catalog_import_retry ADD COLUMN not_before INTEGER NOT NULL DEFAULT 0')
            if 'mode' not in retry_columns:
                db.execute("ALTER TABLE catalog_import_retry ADD COLUMN mode TEXT NOT NULL DEFAULT 'm3u'")
            if db.execute('SELECT 1 FROM catalog_playlist_tombstones LIMIT 1').fetchone():
                self._compact_deleted.set()
        self._protect_existing_sources()
    @contextlib.contextmanager
    def _open_xmltv(self,url,*,allow_public_redirects=True,background=False,
                    timeout=None,seconds=None):
        # The guide URL is private configuration captured from the registered
        # list; validate DNS and port and share provider cooldown/host pacing.
        # xmltv.php e gerado pelo painel e pode ter dezenas de MB:
        # timeout=6/seconds=18 matava a geracao/download (fetch_error
        # perpetuo na grade cached_only). Warm entra na fila do host
        # (background) em vez de morrer SyncHostBusy disputando com a
        # sincronizacao da lista na mesma credencial.
        validate_url(url)
        if self.opener is not open_catalog:
            with self.opener(url) as stream:yield stream
            return
        if timeout is None:timeout=20
        if seconds is None:seconds=90 if background else 60
        # 403/406 de apresentação: a cascata de perfis roda dentro de
        # open_catalog (mesmo perfil/cache do catálogo e do login neste
        # host). Aqui só resta o retry identity p/ Content-Encoding não
        # suportada, antes de qualquer byte chegar ao parser.
        for compression in (True,False):
            transport=SyncTransport(self.store.connect,self.opener,
                                    max_wait=30 if background else 10)
            delivered=False
            try:
                with transport.open(url,route='m3u',background=background,
                        timeout=timeout,seconds=seconds,
                        follow_m3u_redirects=True,
                        allow_public_redirects=allow_public_redirects,
                        accept_compression=compression) as stream:
                    delivered=True
                    yield stream
                return
            except Exception as error:
                if delivered:raise
                if compression and getattr(error,'code',None)=='unsupported_encoding':
                    continue
                raise

    def _recover_guide_sources(self,owner,revision,storage,*,revalidate_empty=False):
        """Repair only the missing header metadata of an active legacy revision.
        Read one line, never reimport or follow streams. A valid empty header
        persists an encrypted [] marker; errors retry after a bounded cooldown.
        With revalidate_empty, a legacy [] marker is re-read once per
        cooldown instead of perpetuating 'no guide' forever when the
        provider header gained url-tvg after the import.
        """
        key=(owner,revision)
        with self._guide_lock:
            if self._guide_retry.get(key,0)>time.monotonic():return []
            event=self._guide_pending.get(key)
            if event is None:
                if len(self._guide_pending)>=2:return []
                event=self._guide_pending[key]=threading.Event();leader=True
            else:leader=False
        def existing(db):
            row=db.execute('SELECT source FROM catalog_epg_sources WHERE version=?',(storage,)).fetchone()
            return json.loads(self.vault.open(row[0],'epg:'+owner+':'+revision)) if row else None
        if not leader:
            if not event.wait(7):return []
            with self.store.connect() as db:return existing(db) or []
        success=False
        try:
            with self.store.connect() as db:
                active=self.store._active(db,owner)
                if not active or active['id']!=revision or self._removed_owner(db,owner):return []
                recovered=existing(db)
                if recovered or (recovered is not None and not revalidate_empty):
                    success=True;return recovered
                row=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=? AND revision=?',(owner,revision)).fetchone()
                if not row:return []
                source=self.vault.open(row[0],'m3u:'+owner+':'+revision)
            if self.opener is open_catalog:
                transport=SyncTransport(self.store.connect,self.opener,max_wait=0)
                incoming=transport.open(source,route='m3u',background=False,timeout=3,seconds=6,
                    follow_m3u_redirects=True,allow_public_redirects=True)
            else:incoming=self.opener(source)
            with incoming as stream:
                limit=min(65536,budget('M3U_MAX_LINE_BYTES'))
                first=stream.readline(limit+1)
                if len(first)>limit:raise ValueError('Cabeçalho M3U inválido')
                header=clean_provider_text(first.decode('utf-8-sig',errors='replace')).strip()
                if not re.match(r'^#EXTM3U(?:\s|$)',header,re.I):raise ValueError('Cabeçalho M3U inválido')
                candidates=m3u_epg_sources(header,getattr(stream,'source_url',None) or source)
            valid=[]
            for url in candidates:
                try:validate_url(url)
                except ValueError:continue
                valid.append(url)
            with self.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                active=self.store._active(db,owner)
                if not active or active['id']!=revision or active['storage_id']!=storage or self._removed_owner(db,owner):return []
                if valid:
                    # Revalidacao substitui o marcador [] legado.
                    db.execute('INSERT OR REPLACE INTO catalog_epg_sources VALUES (?,?)',
                        (storage,self.vault.seal(json.dumps(valid),'epg:'+owner+':'+revision)))
                else:
                    db.execute('INSERT OR IGNORE INTO catalog_epg_sources VALUES (?,?)',
                        (storage,self.vault.seal(json.dumps(valid),'epg:'+owner+':'+revision)))
                result=existing(db)
            # Header ainda sem guia: cooldown antes de reler de novo,
            # em vez de sucesso permanente ou leitura a cada pedido.
            success=bool(valid) or not revalidate_empty
            return result or []
        except (ValueError,OSError,RuntimeError,sqlite3.Error,UnicodeError):
            return []
        finally:
            with self._guide_lock:
                if not success:
                    self._guide_retry[key]=time.monotonic()+60
                    self._guide_retry.move_to_end(key)
                    while len(self._guide_retry)>128:self._guide_retry.popitem(last=False)
                self._guide_pending.pop(key).set()

    def _remember_direct_guide(self,db,owner,revision,source=None,previous=None):
        # Explicit M3U imports can be optimized into Xtream. Retain the
        # original authorized header URL encrypted, not as a browser field.
        if previous and source is None:
            old=db.execute('SELECT source FROM catalog_direct_epg WHERE owner=? AND revision=?',(owner,previous)).fetchone()
            if old:source=self.vault.open(old[0],'direct-guide:'+owner+':'+previous)
        db.execute('DELETE FROM catalog_direct_epg WHERE owner=?',(owner,))
        if source:
            db.execute('INSERT INTO catalog_direct_epg VALUES (?,?,?,NULL)',
                (owner,revision,self.vault.seal(source,'direct-guide:'+owner+':'+revision)))

    def _direct_guide_feeds(self,owner,revision,source):
        default=source['base']+'/xmltv.php?'+provider_query(source['auth'])
        with self.store.connect() as db:
            row=db.execute('SELECT feeds FROM catalog_direct_epg WHERE owner=? AND revision=?',(owner,revision)).fetchone()
            feeds=json.loads(self.vault.open(row[0],'direct-guide-feeds:'+owner+':'+revision)) if row and row[0] else []
        return list(dict.fromkeys(feeds[:8]+[default])) if default not in feeds else list(dict.fromkeys(feeds))[:9]

    def _warm_direct_sources(self,owner,revision,source,valid):
        with self.store.connect() as db:
            row=db.execute('SELECT source,feeds FROM catalog_direct_epg WHERE owner=? AND revision=?',(owner,revision)).fetchone()
        if row is None and valid():
            # Existing Xtream-optimized M3U revisions predate the original
            # header field. Their registered get.php account can expose the
            # same guide; recover just the standard header, never the list.
            legacy=source['base']+'/get.php?'+provider_query({**source['auth'],
                    'type':'m3u_plus','output':source.get('output') or 'mpegts'})
            with self.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                active=self._active(db,owner)
                if active and active['id']==revision:
                    db.execute('INSERT OR IGNORE INTO catalog_direct_epg VALUES (?,?,?,NULL)',
                        (owner,revision,self.vault.seal(legacy,'direct-guide:'+owner+':'+revision)))
                    row=db.execute('SELECT source,feeds FROM catalog_direct_epg WHERE owner=? AND revision=?',(owner,revision)).fetchone()
        retry_key=(owner,revision,'direct-header',hashlib.sha256(str(row[0]).encode()).hexdigest() if row else '')
        with self._guide_lock:
            header_due=self._guide_retry.get(retry_key,0)<=time.monotonic()
            if header_due:
                self._guide_retry[retry_key]=time.monotonic()+600
                self._guide_retry.move_to_end(retry_key)
                while len(self._guide_retry)>128:self._guide_retry.popitem(last=False)
        if row and header_due and valid() and (row[1] is None or not json.loads(self.vault.open(row[1],'direct-guide-feeds:'+owner+':'+revision))):
            original=self.vault.open(row[0],'direct-guide:'+owner+':'+revision)
            try:
                with self._open_xmltv(original) as stream:
                    limit=min(65536,budget('M3U_MAX_LINE_BYTES'))
                    first=stream.readline(limit+1)
                    if len(first)>limit:raise ValueError('Cabeçalho M3U inválido')
                    header=clean_provider_text(first.decode('utf-8-sig',errors='replace')).strip()
                    if not re.match(r'^#EXTM3U(?:\s|$)',header,re.I):raise ValueError('Cabeçalho M3U inválido')
                    candidates=m3u_epg_sources(header,getattr(stream,'source_url',None) or original)
                feeds=[]
                for url in candidates:
                    try:validate_url(url)
                    except ValueError:continue
                    feeds.append(url)
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    active=self._active(db,owner)
                    if active and active['id']==revision:
                        db.execute('UPDATE catalog_direct_epg SET feeds=? WHERE owner=? AND revision=?',
                            (self.vault.seal(json.dumps(feeds),'direct-guide-feeds:'+owner+':'+revision),owner,revision))
            except (OSError,ValueError,RuntimeError,sqlite3.Error):pass
        return self._direct_guide_feeds(owner,revision,source)

    def warm_playlist_guide(self,owner,revision,window_start=None):
        # Schedule pre-indexing once per selected revision/window, not per channel.
        # A chave inclui a janela: restart ou virada de janela (21h
        # Bahia) reaquece mesmo com warm recente da janela anterior.
        if self.stop.is_set():return False
        if window_start is None:
            window_start=(int(time.time())//86400-1)*86400
        key=(owner,revision,window_start)
        with self._guide_warm_lock:
            now=time.monotonic()
            if key in self._guide_warming or len(self._guide_warming)>=2 or self._guide_warm_recent.get(key,0)>now:return False
            def valid():
                if self.stop.is_set():return False
                with self.store.connect() as db:
                    active=self._active(db,owner)
                    return bool(active and active['id']==revision)
            def work():
                answered=True
                try:
                    if not valid():return
                    with self.store.connect() as db:
                        active=self._active(db,owner)
                        if not active or active['id']!=revision:return
                        if active['mode']=='m3u':
                            storage=active['storage_id']
                            row=db.execute('SELECT source FROM catalog_epg_sources WHERE version=?',(storage,)).fetchone()
                            feeds=json.loads(self.vault.open(row[0],'epg:'+owner+':'+revision)) if row else None
                            if feeds is not None and len(feeds)<9:
                                original=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=? AND revision=?',(owner,revision)).fetchone()
                                if original:
                                    derived=xtream_xmltv_source(self.vault.open(original[0],'m3u:'+owner+':'+revision))
                                    if derived and derived not in feeds:
                                        try:validate_url(derived)
                                        except ValueError:pass
                                        else:feeds.append(derived)
                        else:feeds=None
                    if active['mode']=='xtream':
                        direct=self.direct_source(owner)
                        if not direct or direct[0]!=revision:return
                        feeds=self._warm_direct_sources(owner,revision,direct[1],valid)
                    elif not feeds:
                        feeds=self._recover_guide_sources(owner,revision,storage,revalidate_empty=feeds is not None)
                    if feeds and valid():
                        answered=self.xmltv.prefetch(owner,revision,feeds,window_start,window_start+10*86400,valid=valid)
                except (OSError,ValueError,RuntimeError,sqlite3.Error):
                    pass  # Optional guide failure must never block the authorized catalogue.
                finally:
                    with self._guide_warm_lock:
                        self._guide_warming.pop(key,None)
                        # Falha revalida com backoff (10s,30s,60s,
                        # teto 180s) sem perpetuar vazio nem martelar
                        # o provedor; warm ok nao repete por 60s e
                        # zera as tentativas. A grade cached_only e o
                        # preview continuam disparando o warm.
                        if answered:
                            self._guide_warm_attempts.pop(key,None)
                            delay=60
                        else:
                            tries=self._guide_warm_attempts.get(key,0)+1
                            self._guide_warm_attempts[key]=tries
                            self._guide_warm_attempts.move_to_end(key)
                            while len(self._guide_warm_attempts)>128:
                                self._guide_warm_attempts.popitem(last=False)
                            delay=min(180,10*3**(tries-1))
                        self._guide_warm_recent[key]=time.monotonic()+delay
                        self._guide_warm_recent.move_to_end(key)
                        while len(self._guide_warm_recent)>128:self._guide_warm_recent.popitem(last=False)
            worker=threading.Thread(target=work,name='wv-guide-warm',daemon=True)
            self._guide_warming[key]=worker
            try:worker.start()
            except RuntimeError:
                self._guide_warming.pop(key,None)
                return False
        return True

    def m3u_epg(self,owner,revision,seq,*,day=False,timezone_name=None,offset_minutes=None,day_count=1,now=None,cached_only=False):
        if type(seq) is not int or seq<1:raise ValueError('Canal inválido')
        with self.store.connect() as db:
            db.execute('BEGIN')
            channel=self.store.epg_channel(db,owner,revision,seq)
            if not channel:raise ValueError('Canal indisponível nesta lista')
            storage,tvg_id,names,category=channel
            # Hint NAO entra como nome: 'band' como nome casava exato
            # com todas as afiliadas e o empate zerava o EPG.
            hint=network_hint(category)
            record=db.execute('SELECT source FROM catalog_epg_sources WHERE version=?',(storage,)).fetchone()
            sources=json.loads(self.vault.open(record[0],'epg:'+owner+':'+revision)) if record else None
            if sources is not None and len(sources)<9:
                # Legacy stored header may lack the derived account XMLTV even
                # when it already contains one or more explicit feeds.
                # Legacy empty marker: an Xtream get.php list imported
                # before derivation existed still has its own xmltv.php.
                # Derive from the stored source only; never refetch the list.
                row=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=? AND revision=?',
                               (owner,revision)).fetchone()
                if row:
                    derived=xtream_xmltv_source(self.vault.open(row[0],'m3u:'+owner+':'+revision))
                    if derived:
                        try:validate_url(derived)
                        except ValueError:derived=''
                    if derived and derived not in sources:sources.append(derived)
        if sources is None and not cached_only:sources=self._recover_guide_sources(owner,revision,storage)
        elif sources is not None and not sources and not cached_only:
            # Marcador [] legado nao perpetua: reler so a linha do
            # header (cooldown no recover) por url-tvg novo.
            sources=self._recover_guide_sources(
                owner,revision,storage,revalidate_empty=True)
        now=int(time.time() if now is None else now)
        if cached_only:
            # Grade so le cache, mas dispara o warm (deduplicado por
            # revisao/janela) da fonte cadastrada na lista: restart ou
            # virada de janela nao zera a grade ate abrir o preview.
            start=(now//86400-1)*86400
            with contextlib.suppress(Exception):
                self.warm_playlist_guide(owner,revision,window_start=start)
        zone=viewer_zone(timezone_name,offset_minutes)
        # Cache a fixed UTC week-shaped window even when consecutive requests
        # have different seconds; slice the real rows to viewer-local days.
        start=(now//86400-1)*86400;end=start+10*86400
        diagnostics={}
        rows=self.xmltv.get(owner,revision,sources,tvg_id,names,start,end,diagnostics=diagnostics,
                            hint=hint,
                            **({"cached_only":True} if cached_only else {})) if sources else []
        # Safe match diagnosis only: source count, tvg-id, rank,
        # reason. No URL, credential or programme content in log.
        # Vazio sobe para WARNING (nivel padrao) com o motivo, para
        # Band/SBT sem guia nao ficar invisivel no Railway.
        _log=_LOG.info if rows else _LOG.warning
        _log('epg_match channel_ref=%r feeds=%s tvg_id=%r rank=%s rows=%s '
             'reason=%s cause=%s status=%s cached_only=%s',
             hashlib.sha256(f'{owner}:{revision}:{seq}'.encode()).hexdigest()[:12],
             diagnostics.get('feeds',0),bool(tvg_id),
             diagnostics.get('rank',0),len(rows),
             diagnostics.get('reason','no_source' if not sources else '?'),
             diagnostics.get('cause','') or '-',
             diagnostics.get('status',0),bool(cached_only))
        if day:return day_schedule(rows,now,zone,day_count)
        return [labels(row,zone) for row in rows if row['end']>now][:8]

    def _protect_existing_sources(self):
        # Valida a chave nas linhas cifradas e promove registros legados em
        # texto puro, em lotes (nunca fetchall de todas as fontes em RAM).
        # Fonte corrompida ou chave rotacionada NÃO derruba o boot: o job é
        # quarentenado, a origem de refresh é descartada e a linha direta
        # publicada é preservada para diagnóstico/reparo (health degradado).
        quarantined=0
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            cursor=db.execute("SELECT id,owner,source FROM import_jobs WHERE source<>''")
            while True:
                rows=cursor.fetchmany(500)
                if not rows:break
                for row in rows:
                    context='job:'+row['owner']+':'+row['id']
                    try:
                        if row['source'].startswith(PREFIX):self.vault.open(row['source'],context)
                        else:db.execute('UPDATE import_jobs SET source=? WHERE id=?',(self.vault.seal(row['source'],context),row['id']))
                    except ValueError:
                        quarantined+=1
                        db.execute("UPDATE import_jobs SET state='failed',source='',"
                                   "message='Fonte protegida ilegível; envie a lista novamente',updated=? WHERE id=?",
                                   (int(time.time()),row['id']))
            cursor=db.execute('SELECT owner,revision,source FROM direct_playlists')
            while True:
                rows=cursor.fetchmany(500)
                if not rows:break
                for row in rows:
                    context='direct:'+row['owner']+':'+row['revision']
                    try:
                        if row['source'].startswith(PREFIX):self.vault.open(row['source'],context)
                        else:db.execute('UPDATE direct_playlists SET source=? WHERE owner=?',(self.vault.seal(row['source'],context),row['owner']))
                    except ValueError:
                        quarantined+=1
            cursor=db.execute('SELECT owner,revision,source FROM m3u_refresh_sources')
            while True:
                rows=cursor.fetchmany(500)
                if not rows:break
                for row in rows:
                    try:
                        self.vault.open(row['source'],'m3u:'+row['owner']+':'+row['revision'])
                    except ValueError:
                        quarantined+=1
                        db.execute('DELETE FROM m3u_refresh_sources WHERE owner=? AND revision=?',
                                   (row['owner'],row['revision']))
        self.quarantined_sources=quarantined
        if quarantined:
            print(json.dumps({'event':'source_quarantine','level':'error','count':quarantined}),flush=True)
    @staticmethod
    def _removed_owner(db,owner):
        if owner is None:return True
        # The legacy primary slot may be explicitly re-activated by the
        # panel with a newly validated source. UUID-based owners are final.
        if ':' not in owner:
            return bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(owner,)).fetchone())
        return bool(db.execute('SELECT 1 FROM catalog_playlist_tombstones WHERE owner=?',(owner,)).fetchone())

    def primary_deletion_revision(self,device):
        with self.store.connect() as db:
            return self.require_primary_deletion_revision(db,device)

    @staticmethod
    def require_primary_deletion_revision(db,device,expected=None):
        row=db.execute('SELECT playlist_revision FROM catalog_playlist_tombstones WHERE owner=?',(device,)).fetchone()
        current=row[0] if row else 0
        if expected is not None and current!=expected:
            raise ValueError('Lista alterada durante a ativação')
        return current

    def _direct_cache_allowed(self,owner,revision):
        with self.store.connect() as db:
            db.execute('BEGIN')
            # An explicit reactivation may reuse the primary owner, but
            # never the direct revision erased by an earlier deletion.
            return not self._removed_owner(db,owner) and not db.execute(
                'SELECT 1 FROM catalog_deleted_direct_revisions WHERE owner=? AND revision=?',
                (owner,revision)).fetchone()

    def panel_list_source(self,db,device,owner):
        """Resolve only the authorized slot's real saved origin, never infer
        a URL from stream items. The HTTP caller verifies owner and MAC password.
        """
        if not owner or (owner!=device and not db.execute(
                'SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,owner)).fetchone()):
            raise ValueError('Lista não vinculada ao cliente')
        if self._removed_owner(db,owner):
            raise ValueError('Lista excluída')
        active=self._active(db,owner)
        if active:
            if active['mode']=='xtream':
                row=db.execute('SELECT source FROM direct_playlists WHERE owner=? AND revision=?',(owner,active['id'])).fetchone()
                if not row:return None
                conf=json.loads(self.vault.open(row[0],'direct:'+owner+':'+active['id']))
                # Standard M3U link derived from the actual stored Xtream access.
                # It is labeled as generated, not presented as the exact original.
                base=base_url(conf['base'])
                url=base+'/get.php?'+provider_query(dict(conf['auth'],type='m3u_plus',output=conf.get('output','mpegts')))
                validate_url(url)
                return url,'xtream'
            row=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=? AND revision=?',(owner,active['id'])).fetchone()
            if not row:return None
            url=self.vault.open(row[0],'m3u:'+owner+':'+active['id'])
            validate_url(url)
            return url,'saved'
        latest=self._latest_job(db,owner)
        if not latest:return None
        if latest['state']=='failed':
            source,url,_=self._panel_retry_data(db,owner,latest['id'])
            if source and source==url and not source.startswith('{'):
                return url,'failed'
        elif latest['state'] in ('queued','running'):
            row=db.execute('SELECT source FROM import_jobs WHERE owner=? AND id=?',(owner,latest['id'])).fetchone()
            if row and row[0]:
                source=self.vault.open(row[0],'job:'+owner+':'+latest['id'])
                if not source.startswith('{'):
                    validate_url(source)
                    return source,'pending'
        return None

    def m3u_vod_details(self,owner,revision,seq,item,*,authorized=None):
        """Provider metadata only, for an exact authorized get.php VOD row.
        No stream request, title scan, alternate DNS or user-supplied lookup.
        """
        from movie_details import artwork_detail_matches, lookup_title, known_year, normalize
        kind=item.get('kind');props=item.get('_provider_metadata') or {}
        if kind not in ('movie','series'):return {},()
        explicit_series_id=str(props.get('series_id') or '')
        if kind=='series' and not re.fullmatch(r'[0-9]{1,18}',explicit_series_id):return {},()
        with self.store.connect() as db:
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision or active['mode']!='m3u':return {},()
            row=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=? AND revision=?',(owner,revision)).fetchone()
            if not row:return {},()
            sealed=row[0]
        try:
            saved=self.vault.open(sealed,'m3u:'+owner+':'+revision)
            # TS/HLS aliases are only a transport choice; metadata requests
            # need the existing canonical Xtream config, not a stream probe.
            parsed=urlsplit(saved);query=parse_qsl(parsed.query,keep_blank_values=True)
            outputs=[v for k,v in query if k=='output']
            if len(outputs)==1 and outputs[0] in ('ts','hls'):
                alias='mpegts' if outputs[0]=='ts' else 'm3u8'
                saved=urlunsplit((parsed.scheme,parsed.netloc,parsed.path,
                    provider_query([(k,alias if k=='output' else v) for k,v in query]),parsed.fragment))
            source=source_from_m3u(saved)
            if not source:return {},()
            private=tuple(source['auth'].values())
            url=self.store.playback_url(owner,revision,seq)
            if not url:return {},private
            stream=urlsplit(url)
            # Playback locator is used as evidence only. The request always
            # uses the SAVED provider's player_api, never this media URL.
            if (stream.username or stream.password or stream.query or stream.fragment
                    or base_url(stream.scheme+'://'+stream.netloc)!=source['base']):return {},private
            matched=re.fullmatch('/'+kind+r'/([^/]+)/([^/]+)/([0-9]{1,18})(?:\.[a-zA-Z0-9]{1,8})?',stream.path)
            if not matched:return {},private
            user,password,ident=matched.groups()
            if not (hmac.compare_digest(unquote(user).encode(),source['auth']['username'].encode())
                    and hmac.compare_digest(unquote(password).encode(),source['auth']['password'].encode())):return {},private
        except (ValueError,TypeError,KeyError,UnicodeError):return {},()
        detail_id=explicit_series_id if kind=='series' else ident
        key=(owner,revision,seq,kind,detail_id)
        now=time.monotonic()
        with self._m3u_detail_lock:
            old=self._m3u_detail_cache.pop(key,None)
            if old:
                self._m3u_detail_cache[key]=old
                if old[0]>now:return dict(old[2]),private
            stale=dict(old[2]) if old and old[1]>now else {}
            pending=self._m3u_detail_pending.get(key)
            if pending is None:
                if len(self._m3u_detail_pending)>=2:return stale,private
                self._m3u_detail_pending[key]=threading.Event()
        if pending is not None:
            if stale:return stale,private
            pending.wait(2.5)
            with self._m3u_detail_lock:
                current=self._m3u_detail_cache.get(key)
                return (dict(current[2]) if current and current[1]>time.monotonic() else {}),private
        facts=None;conflict=False;certified=None;proof_conflict=False
        try:
            # Reuse the existing pinned-public-host, guarded redirect client
            # with a small bounded response and short metadata-only deadline.
            opener=(lambda url:open_catalog(url,timeout=1.4,seconds=2.5)) if self.opener is open_catalog else self.opener
            action,param=('get_series_info','series_id') if kind=='series' else ('get_vod_info','vod_id')
            _,response=self.direct._request(source,action,max_bytes=512*1024,opener=opener,
                                            retain_raw=False,**{param:detail_id})
            info=response.get('info') if isinstance(response,dict) else None
            movie=response.get('series_data' if kind=='series' else 'movie_data') if isinstance(response,dict) else None
            if not isinstance(info,dict):raise ValueError('Metadados indisponíveis')
            movie=movie if isinstance(movie,dict) else {}
            id_field='series_id' if kind=='series' else 'stream_id'
            declared=movie.get(id_field,info.get(id_field))
            identity={'kind':kind,'id':detail_id,'name':item.get('name'),'year':item.get('year'),
                      '_provider_metadata':item.get('_provider_metadata')}
            candidate=dict(info)
            if movie.get('name') and not candidate.get('name'):candidate['name']=movie['name']
            if declared is not None:candidate[id_field]=declared
            # A known series ID must additionally contain the precise
            # authorized episode in the returned membership. No inference
            # from episode ID or a similar title, even if dates match.
            member=True
            if kind=='series':
                episodes=response.get('episodes')
                groups=episodes.values() if isinstance(episodes,dict) else ()
                member=any(isinstance(ep,dict) and str(ep.get('id'))==ident
                           for season in groups if isinstance(season,list) for ep in season)
            declared_name=candidate.get('name') or candidate.get('title') or candidate.get('original_title')
            # Require positive identity evidence in addition to the exact
            # local stream binding; a contradictory ID/year/name is refused.
            if (not member or (declared is not None and str(declared)!=detail_id)
                    or (not declared and not lookup_title(declared_name,known_year(identity)))
                    or not artwork_detail_matches(identity,candidate)):
                conflict=True
            else:
                normalized=normalize({},info,private=private)
                # Canonical real facts only. An encoded empty cast, blank
                # synopsis or placeholder cannot replace a validated field.
                fields=('overview','cast','directors','genres','year','release_date','rating','certification','runtime_minutes')
                facts={('duration_minutes' if k=='runtime_minutes' else k):normalized[k]
                       for k in fields if normalized.get(k) not in (None,'',[],{})}
                if adult_metadata(info) or adult_metadata(movie):facts['adult']=True
                if authorized is not None:
                    from vod_grouped_index import certify_provider_identity
                    certified,proof_conflict=certify_provider_identity(item,info,movie,detail_id,episode_member=member)
        except (ValueError,OSError,TypeError,KeyError,RuntimeError):
            pass
        finally:
            with self._m3u_detail_lock:
                if conflict:
                    result={};stale_until=now+30
                elif facts:
                    # An incomplete/transient response must not erase the
                    # last validated positive fields for this exact revision.
                    result=dict(stale)
                    for field,value in facts.items():
                        if value not in (None,'',[],{}):result[field]=value
                    stale_until=now+86400
                else:
                    result=stale;stale_until=old[1] if stale and old else now+30
                self._m3u_detail_cache[key]=(now+(120 if facts and not conflict else 30),stale_until,result)
                while len(self._m3u_detail_cache)>256:self._m3u_detail_cache.popitem(last=False)
                event=self._m3u_detail_pending.pop(key,None)
                if event:event.set()
        # No new provider request. Recheck the caller's exact session/license
        # after the existing metadata response and before best-effort proof write.
        if authorized is not None and (certified or proof_conflict or conflict):
            try:
                if authorized():
                    from vod_grouped_index import record_provider_identity
                    record_provider_identity(self.store,owner,revision,seq,certified,conflict=proof_conflict or conflict)
            except Exception:pass
        return dict(result),private

    def direct_source(self,owner):
        with self.store.connect() as db:
            db.execute('BEGIN')
            if self._removed_owner(db,owner):return None
            row=db.execute('SELECT revision,source FROM direct_playlists WHERE owner=?',(owner,)).fetchone()
            return (row['revision'],json.loads(self.vault.open(row['source'],'direct:'+owner+':'+row['revision']))) if row else None
    def _active(self,db,owner):
        if self._removed_owner(db,owner):return None
        direct=db.execute('SELECT revision AS id FROM direct_playlists WHERE owner=?',(owner,)).fetchone()
        if direct:return {'id':direct['id'],'count':None,'mode':'xtream','ready':True}
        local=self.store._active(db,owner)
        return dict(local,mode='m3u',ready=True) if local else None
    def record_view(self,owner,revision,ticket):
        kind,cat,ident,nonce=self.direct.verify_view(owner,revision,ticket)
        now=int(time.time());day=now//86400
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM direct_playlists WHERE owner=? AND revision=?',(owner,revision)).fetchone():raise ValueError('Lista alterada')
            db.execute('DELETE FROM view_receipts WHERE created<?',(now-3600,))
            added=db.execute('INSERT OR IGNORE INTO view_receipts VALUES (?,?)',(nonce,now)).rowcount
            if added:db.execute('INSERT INTO direct_views VALUES (?,?,?,?,?,?,1) ON CONFLICT(owner,revision,kind,category,item,day) DO UPDATE SET views=views+1',(owner,revision,kind,cat,ident,day))
            db.execute('DELETE FROM direct_views WHERE owner=? AND day<?',(owner,day-29))
        return {'recorded':bool(added)}
    def top_views(self,owner,revision,config,kind,*,days=30):
        if kind not in ('movie','series') or type(days) is not int or days not in (7,30):
            raise ValueError('Tipo ou período inválido')
        with self.store.connect() as db:
            rows=db.execute('SELECT category,item,SUM(views) AS views FROM direct_views WHERE owner=? AND revision=? AND kind=? AND day>=? GROUP BY category,item ORDER BY views DESC,item,category LIMIT 10',(owner,revision,kind,int(time.time())//86400-(days-1))).fetchall()
        items=[]
        for row in rows:
            try:item=self.direct.resolve_item(owner,revision,config,kind,row['category'],row['item'])
            except ValueError:continue
            item['views']=row['views'];items.append(item)
        return items
    def playlist_rows(self,device,*,include_pending_primary=False):
        with self.store.connect() as db:
            db.execute('BEGIN')
            return self._playlist_rows(db,device,include_pending_primary=include_pending_primary)
    def _playlist_rows(self,db,device,*,include_pending_primary=False):
        rows=[]
        for p in db.execute('SELECT id,name FROM device_playlists WHERE device=? ORDER BY created,id',(device,)):
            a=self._active(db,p['id'])
            job=db.execute('SELECT state,count FROM import_jobs WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 1',(p['id'],)).fetchone()
            rows.append(dict(p,count=a['count'] if a else 0,mode=a['mode'] if a else None,ready=bool(a),state=job['state'] if job else 'ready' if a else None,processed=job['count'] if job else 0))
        default=self._active(db,device)
        if default:rows.insert(0,dict(id=device,name='Lista principal',count=default['count'],mode=default['mode'],ready=True,state='ready'))
        elif include_pending_primary:
            job=db.execute("""SELECT state,count FROM import_jobs WHERE owner=? AND state IN ('queued','running','failed')
                AND (? OR EXISTS(SELECT 1 FROM catalog_activation_jobs a WHERE a.job=import_jobs.id)
                     OR EXISTS(SELECT 1 FROM catalog_readd_jobs a WHERE a.job=import_jobs.id))
                ORDER BY created DESC,rowid DESC LIMIT 1""",(device,not self._removed_owner(db,device))).fetchone()
            if job:rows.insert(0,dict(id=device,name='Lista principal',count=0,mode=None,ready=False,
                                     state=job['state'],processed=job['count']))
        choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
        available=[r['id'] for r in rows if r['ready']]
        selected=None if choice and choice[0]=='!tv-detached' else choice[0] if choice and choice[0] in available else available[0] if available else None
        if include_pending_primary:
            for row in rows:
                phase=self.first_fold_state(db,row['id'])
                row.update(phase_status=phase['status'],playlist_rev=phase['playlist_rev'],processed=phase['items_count'])
                latest=self._latest_job(db,row['id'])
                progress=db.execute('SELECT phase,received,expected,counts FROM catalog_import_progress WHERE job=?',
                                    (latest['id'],)).fetchone() if latest else None
                counts=None
                if progress and progress['counts']:
                    try:counts=_normalize_counts(json.loads(progress['counts']))
                    except (ValueError,TypeError):counts=None
                row.update(import_phase=progress['phase'] if progress and latest['state'] in ('queued','running') else None,
                           import_counts=counts,
                           import_bytes=progress['received'] if progress else 0,
                           import_bytes_total=progress['expected'] if progress else None)
                row.update(self._panel_failure(db,row['id']))
        return [dict(r,selected=r['id']==selected) for r in rows]
    def android_playlist_snapshot(self,device,*,active=True,ready_only=False):
        with self.store.connect() as db:
            db.execute('BEGIN')
            counter=db.execute('SELECT revision FROM android_playlist_revisions WHERE device=?',(device,)).fetchone()
            revision=counter[0] if counter else 0
            if not active:return [],revision,None,'',False,False
            if ready_only:
                return self._published_playlist_snapshot(db,device,revision)
            rows=self._playlist_rows(db,device)
            selected=next((r['id'] for r in rows if r['selected']),None)
            choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
            primary_removed=bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(device,)).fetchone())
            catalog=self._active(db,selected) if selected else None
            return rows,revision,selected,(catalog['id'] if catalog else ''),bool(choice and choice[0]=='!tv-detached'),primary_removed
    @staticmethod
    def _published_playlist_snapshot(db,device,revision):
        choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
        removed=bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(device,)).fetchone())
        detached=bool(choice and choice[0]=='!tv-detached')
        rows=[]
        selected,selected_revision=None,''
        # Bootstrap only exposes ready lists. Safely derive the current rows
        # from published slots and tombstones without per-slot job queries.
        for row in db.execute("""WITH slots(id,name,created,primary_slot) AS (
                SELECT ?,'Lista principal',0,1
                UNION ALL SELECT id,name,created,0 FROM device_playlists WHERE device=?
            )
            SELECT s.id,s.name,
                   CASE WHEN d.owner IS NOT NULL THEN NULL ELSE v.count END AS count,
                   CASE WHEN d.owner IS NOT NULL THEN 'xtream' ELSE 'm3u' END AS mode,
                   COALESCE(d.revision,v.id) AS revision
            FROM slots s
            LEFT JOIN direct_playlists d ON d.owner=s.id
            LEFT JOIN catalog_active a ON a.owner=s.id
            LEFT JOIN catalog_versions v ON v.storage_id=a.version AND v.owner=s.id AND v.state='ready'
            WHERE (d.owner IS NOT NULL OR v.id IS NOT NULL)
              AND (s.primary_slot=0 OR NOT EXISTS(SELECT 1 FROM removed_primary p WHERE p.device=s.id))
              AND (s.primary_slot=1 OR NOT EXISTS(SELECT 1 FROM catalog_playlist_tombstones t WHERE t.owner=s.id))
            ORDER BY s.primary_slot DESC,s.created,s.id""",(device,device)):
            item=dict(row)
            catalog_revision=item.pop('revision')
            if not detached and (selected is None or choice and item['id']==choice[0]):
                selected,selected_revision=item['id'],catalog_revision
            rows.append(dict(item,ready=True,state='ready'))
        for row in rows:row['selected']=row['id']==selected
        return rows,revision,selected,selected_revision,detached,removed

    def selected_owner(self,device):
        with self.store.connect() as db:
            return self._selected_owner(db,device)

    @staticmethod
    def _selected_owner(db,device):
        # Ordering must match playlist_rows: explicit ready choice, primary,
        # then oldest ready additional list (id breaks timestamp ties).
        row=db.execute("""WITH candidates(id,priority,created) AS (
                SELECT ?,0,0
                UNION ALL
                SELECT id,1,created FROM device_playlists WHERE device=?
            )
            SELECT '!tv-detached' AS id,-1 AS priority,0 AS created
            FROM device_playlist_choice WHERE device=? AND playlist='!tv-detached'
            UNION ALL
            SELECT c.id,CASE WHEN c.id=(SELECT playlist FROM device_playlist_choice WHERE device=?) THEN 0 ELSE c.priority+1 END AS priority,c.created FROM candidates c
            WHERE NOT EXISTS(SELECT 1 FROM removed_primary p WHERE p.device=c.id)
              AND NOT EXISTS(SELECT 1 FROM catalog_playlist_tombstones t WHERE t.owner=c.id AND t.owner<>t.device)
              AND (EXISTS(SELECT 1 FROM direct_playlists d WHERE d.owner=c.id)
               OR EXISTS(SELECT 1 FROM catalog_active a
                         JOIN catalog_versions v ON v.storage_id=a.version AND v.owner=a.owner
                         WHERE a.owner=c.id AND v.state='ready'))
            ORDER BY priority,created,id
            LIMIT 1""",(device,device,device,device)).fetchone()
        return None if row and row['id']=='!tv-detached' else row['id'] if row else device

    @staticmethod
    def _entry_job(db,device):
        """Find the latest actionable job across this device's owned slots."""
        return db.execute("""WITH owned(id) AS (
            SELECT ? UNION ALL SELECT id FROM device_playlists WHERE device=?
        )
        SELECT j.id,j.owner,j.state
        FROM owned o JOIN import_jobs j ON j.owner=o.id
        WHERE j.state IN ('queued','running','failed')
          AND NOT EXISTS(SELECT 1 FROM removed_primary p WHERE p.device=o.id)
          AND NOT EXISTS(SELECT 1 FROM catalog_playlist_tombstones t WHERE t.owner=o.id AND t.owner<>t.device)
          AND j.rowid=(SELECT x.rowid FROM import_jobs x WHERE x.owner=o.id ORDER BY x.created DESC,x.rowid DESC LIMIT 1)
        ORDER BY CASE j.state WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
                 j.updated DESC,j.rowid DESC LIMIT 1""",(device,device)).fetchone()

    def entry_failure(self,db,device):
        """Describe only a terminal job in the current authorized snapshot."""
        job=self._entry_job(db,device)
        if not job or job['state']!='failed':return None
        row=db.execute("""SELECT e.code,w.cooldown_until,b.not_before,r.not_before AS retry_at
            FROM media.import_jobs j
            LEFT JOIN media.catalog_import_errors e ON e.job=j.id
            LEFT JOIN media.catalog_import_wait w ON w.job=j.id
            LEFT JOIN media.catalog_storage_backoff b ON b.job=j.id
            LEFT JOIN media.catalog_import_retry r ON r.job=j.id
            WHERE j.id=? AND j.state='failed'""",(job['id'],)).fetchone()
        if not row:return None
        deadline=max(row['cooldown_until'] or 0,row['not_before'] or 0,row['retry_at'] or 0)
        return {'state':'failed','error_code':row['code'],
                'retry_after_seconds':max(0,math.ceil(deadline-time.time())) or None}

    def activation_snapshot(self,db,device,legacy,*,diagnostics=False):
        # Same attached transaction as the license read. Neither legacy nor
        # a prior selection may mask a deliberate detach.
        counter=db.execute('SELECT revision FROM media.android_playlist_revisions WHERE device=?',(device,)).fetchone()
        owner=self._selected_owner(db,device)
        revision=counter[0] if counter else 0
        if owner is None:return owner,None,'[]','detached',revision
        if db.execute('SELECT 1 FROM media.removed_primary WHERE device=?',(device,)).fetchone():legacy='[]'
        catalog=self._active(db,owner)
        stage='ready' if catalog or legacy!='[]' else 'waiting'
        if stage=='waiting' and diagnostics:
            job=self._entry_job(db,device)
            if job and job['state'] in ('queued','running','failed'):
                stage='failed' if job['state']=='failed' else 'loading'
        return owner,catalog,legacy,stage,revision
    @staticmethod
    def has_saved_playlist(db,device):
        return bool(db.execute("""WITH owners(id) AS (
            SELECT ? UNION ALL SELECT id FROM media.device_playlists WHERE device=?)
            SELECT 1 FROM owners o WHERE EXISTS(SELECT 1 FROM media.direct_playlists WHERE owner=o.id)
            OR EXISTS(SELECT 1 FROM media.catalog_active a JOIN media.catalog_versions v
                ON v.storage_id=a.version WHERE a.owner=o.id AND v.count>0 AND v.state='ready') LIMIT 1""",
            (device,device)).fetchone())

    def supersede_activation(self,db,device,job):
        """Cancel a not-yet-committed paid intent inside its license transaction."""
        if not db.in_transaction:raise RuntimeError('Ativação exige transação')
        changed=db.execute("UPDATE media.import_jobs SET state='failed',source='',message='Substituída por uma lista mais recente',updated=? WHERE owner=? AND id=? AND state IN ('queued','running')",(int(time.time()),device,job)).rowcount
        if not changed:raise ValueError('Lista alterada; tente novamente')
        db.execute('INSERT OR REPLACE INTO media.catalog_import_errors(job,code) VALUES (?,?)',(job,'superseded'))
        for table in ('catalog_import_bootstrap','android_pending_playlist_apply','catalog_import_retry','catalog_import_wait','catalog_activation_jobs','catalog_activation_intents'):
            db.execute('DELETE FROM media.'+table+' WHERE job=?',(job,))
        db.execute('DELETE FROM media.catalog_panel_retry WHERE owner=?',(device,))
        # The license DB receipt remains, so the canceled request cannot be
        # replayed. No ledger operation or expiry mutation has taken place.

    def signal_superseded(self,owner,job):
        if job is None:return
        with self._storage_lock:
            if self._active_import and self._active_import[0]==owner and self._active_import[2]==job:self._active_import[1].set()

    def queue_activation(self,db,device,url,*,deletion_revision=None):
        """Queue a panel-authorized origin atomically with its pending intent."""
        if not db.in_transaction:raise RuntimeError('Ativação exige transação')
        validate_url(url)
        generation=self.require_primary_deletion_revision(db,device,deletion_revision)
        pending=db.execute("SELECT id,source FROM media.import_jobs WHERE owner=? AND state IN ('queued','running')",
                           (device,)).fetchone()
        if pending:
            context='job:'+device+':'+pending['id']
            if db.execute('SELECT 1 FROM media.catalog_activation_jobs WHERE job=?',(pending['id'],)).fetchone() and self.vault.open(pending['source'],context)==url:
                return dict(id=pending['id'],state='queued',playlist=device)
            raise ValueError('Já existe uma importação para este dispositivo')
        if _queue_full(db.execute("SELECT count(*) FROM media.import_jobs WHERE state IN ('queued','running')").fetchone()[0]):
            raise ValueError('Fila de importação cheia')
        job=uuid.uuid4().hex
        now=int(time.time())
        db.execute("""INSERT INTO media.import_jobs(id,owner,source,state,created,updated)
                      VALUES (?,?,?,'queued',?,?)""",
                   (job,device,self.vault.seal(url,'job:'+device+':'+job),now,now))
        db.execute('INSERT INTO media.catalog_activation_jobs VALUES (?,?)',(job,generation))
        return dict(id=job,state='queued',playlist=device)

    def _attach_activation(self,db,job):
        if db.execute('SELECT 1 FROM catalog_activation_jobs WHERE job=?',(job['id'],)).fetchone():
            if not self.activation_db_path or not self.activation_commit:
                raise ValueError('Validação administrativa indisponível')
            db.execute('ATTACH DATABASE ? AS license',(str(self.activation_db_path),))

    def _publish_activation_intent(self,db,job):
        row=db.execute('SELECT deletion_revision FROM catalog_activation_jobs WHERE job=?',(job['id'],)).fetchone()
        if not row:return
        owner=job['owner']
        self.require_primary_deletion_revision(db,owner,row['deletion_revision'])
        self.activation_commit(db,job)
        db.execute('DELETE FROM removed_primary WHERE device=?',(owner,))
        db.execute("""INSERT INTO device_playlist_choice VALUES(?,?)
                    ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(owner,owner))
        db.execute('DELETE FROM catalog_activation_jobs WHERE job=?',(job['id'],))

    def bootstrap_snapshot(self,device,*,db=None,_for_serialization=False):
        """Ready-to-draw data for a caller that already verified its license."""
        if db is None:
            with self.store.connect() as reader:
                reader.execute('BEGIN')
                return self.bootstrap_snapshot(device,db=reader,_for_serialization=_for_serialization)
        with contextlib.nullcontext(db):
            owner=self._selected_owner(db,device)
            if owner is None or self._active(db,owner):return None
            choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
            wanted=db.execute("""SELECT j.id,j.owner FROM android_pending_playlist_apply p
                JOIN import_jobs j ON j.id=p.job WHERE p.device=? AND p.previous_choice IS ?
                AND j.state IN ('queued','running')""",(device,choice[0] if choice else None)).fetchone()
            if not wanted:
                wanted=db.execute("""SELECT j.id,j.owner FROM import_jobs j
                    LEFT JOIN device_playlists p ON p.id=j.owner
                    WHERE (j.owner=? OR (p.device=? AND ?=?)) AND j.state IN ('queued','running')
                    ORDER BY CASE WHEN j.owner=? THEN 0 ELSE 1 END, j.created,j.rowid LIMIT 1""",
                    (owner,device,owner,device,owner)).fetchone()
            if not wanted or self._removed_owner(db,wanted['owner']):return None
            if wanted['owner']!=device and not db.execute(
                'SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,wanted['owner'])).fetchone():return None
            row=db.execute('''SELECT b.revision,b.payload,p.counts FROM catalog_import_bootstrap b
                LEFT JOIN catalog_import_progress p ON p.job=b.job WHERE b.job=?''',(wanted['id'],)).fetchone()
            if not row:return None
            data=self._bootstrap_manifests.read(wanted['owner'],wanted['id'],row['revision'],row['payload'])
            if not any(data['items'].values()):return None
            result=dict(data if _for_serialization else copy.deepcopy(data),sync_id=wanted['id'],sync_revision=row['revision'])
            # Keep legacy preview counters current using the normal batched
            # progress row, without repeatedly rewriting encrypted cover data.
            if row['counts']:
                with contextlib.suppress(ValueError,TypeError,AttributeError):
                    progress=json.loads(row['counts'])
                    result['counts']={key:max(value,progress.get(key,0))
                        if type(progress.get(key)) is int else value
                        for key,value in result['counts'].items()}
            if _for_serialization:result['_owner']=wanted['owner']
            else:
                for rows in result['items'].values():
                    for item in rows:item.pop('_sealed_art',None)
            return result

    def first_fold_state(self,db,owner,active=None,*,job=None):
        """Small, read-only projection; never authorizes unpublished playback."""
        active=active if active is not None else self._active(db,owner)
        job=job if job is not None else self._latest_job(db,owner)
        if job and job['state'] in ('queued','running'):
            row=db.execute('SELECT revision,payload FROM catalog_import_bootstrap WHERE job=?',(job['id'],)).fetchone()
            if row and not self._removed_owner(db,owner):
                data=self._bootstrap_manifests.read(owner,job['id'],row['revision'],row['payload'])
                count=sum(len(rows) for rows in data['items'].values())
                if count:return {'status':'ready_partial','playlist_rev':row['revision'],'items_count':max(count,job['count'])}
            result={'status':'validating','playlist_rev':job['id'],'items_count':job['count']}
            wait=db.execute('SELECT cooldown_until FROM catalog_import_wait WHERE job=?',(job['id'],)).fetchone()
            if wait and wait[0]>time.time():result['error_code']='http_429'
            return result
        if active:
            count=active['count']
            if count is None:
                saved=db.execute("""SELECT j.count FROM import_jobs j JOIN catalog_import_progress p ON p.job=j.id
                    WHERE j.owner=? AND j.state='ready' AND p.published_revision=? ORDER BY j.rowid DESC LIMIT 1""",(owner,active['id'])).fetchone()
                count=saved[0] if saved else 0
            return {'status':'ready_complete','playlist_rev':active['id'],'items_count':count}
        if job and job['state']=='failed':
            failure=db.execute('SELECT code FROM catalog_import_errors WHERE job=?',(job['id'],)).fetchone()
            return {'status':'error','playlist_rev':job['id'],'items_count':0,'error_code':failure[0] if failure else 'import_failed'}
        return {'status':'empty','playlist_rev':'','items_count':0}

    def entry_fast_status(self,device,*,db=None):
        if db is None:
            with self.store.connect() as reader:
                reader.execute('BEGIN')
                return self.entry_fast_status(device,db=reader)
        owner=self._selected_owner(db,device)
        if owner is None:return {'status':'empty','playlist_rev':'','items_count':0}
        active=self._active(db,owner)
        if active:
            # A complete revision remains playable while a replacement is
            # prepared. Report it until the atomic switch; never mix sources.
            return self.first_fold_state(db,owner,active,job={'state':'ready'})
        wanted=self._entry_job(db,device)
        if wanted and wanted['owner']!=owner:
            # Same ownership checks as bootstrap_snapshot; no cross-device data.
            if not db.execute('SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,wanted['owner'])).fetchone():wanted=None
            elif not self._removed_owner(db,wanted['owner']):owner=wanted['owner']
        return self.first_fold_state(db,owner,job=self._latest_job(db,owner)) if not self._removed_owner(db,owner) else {'status':'empty','playlist_rev':'','items_count':0}

    def _write_bootstrap(self,job,revision,fold):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._require_running_import(db,job)
            db.execute("""INSERT INTO catalog_import_bootstrap VALUES (?,?,?) ON CONFLICT(job)
                DO UPDATE SET revision=excluded.revision,payload=excluded.payload""",
                       (job['id'],revision,json.dumps(fold.payload(),ensure_ascii=False,separators=(',',':'))))

    def publish_activation(self,db,device,staged,url,epg_sources=None):
        """Called only with the license DB transaction and attached catalog."""
        if db.execute("SELECT 1 FROM media.import_jobs WHERE owner=? AND state IN ('queued','running')",
                      (device,)).fetchone():
            raise ValueError('Já existe uma importação em andamento para este dispositivo.')
        revision=staged['version']
        row=db.execute("""SELECT storage_id FROM media.catalog_versions
            WHERE owner=? AND id=? AND state='loading' AND count>0""",(device,revision)).fetchone()
        if not row:raise ValueError('Lista não disponível para ativação.')
        source=self.vault.seal(url,'m3u:'+device+':'+revision)
        db.execute("""UPDATE media.catalog_versions SET state='retired'
            WHERE storage_id=(SELECT version FROM media.catalog_active WHERE owner=?)""",(device,))
        db.execute("UPDATE media.catalog_versions SET state='ready' WHERE storage_id=?",(row[0],))
        db.execute("""INSERT INTO media.catalog_active(owner,version) VALUES (?,?)
            ON CONFLICT(owner) DO UPDATE SET version=excluded.version""",(device,row[0]))
        db.execute('DELETE FROM media.direct_playlists WHERE owner=?',(device,))
        db.execute('DELETE FROM media.catalog_direct_epg WHERE owner=?',(device,))
        db.execute('DELETE FROM media.direct_views WHERE owner=?',(device,))
        db.execute('DELETE FROM media.removed_primary WHERE device=?',(device,))
        db.execute("""INSERT INTO media.m3u_refresh_sources VALUES (?,?,?) ON CONFLICT(owner)
            DO UPDATE SET revision=excluded.revision,source=excluded.source""",(device,revision,source))
        db.execute("""INSERT INTO media.device_playlist_choice VALUES (?,?)
            ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(device,device))
        if epg_sources is not None:
            # Ativacao sincrona pelo painel: captura url-tvg/x-tvg-url
            # (ou xmltv.php derivado do get.php) do cabecalho da lista
            # enviada, cifrado como na importacao assincrona. Lista sem
            # guia grava [] real, sem fonte inventada.
            valid=[]
            for guide_url in epg_sources:
                try:validate_url(guide_url)
                except ValueError:continue
                valid.append(guide_url)
            db.execute('INSERT OR REPLACE INTO media.catalog_epg_sources VALUES (?,?)',
                (row[0],self.vault.seal(json.dumps(valid),'epg:'+device+':'+revision)))

    def detach_playlist(self,device):
        with self.store.connect() as db:
            db.execute('INSERT INTO device_playlist_choice VALUES (?,?) ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist',(device,'!tv-detached'))
    def select_playlist(self,device,ident):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if ident!=device and not db.execute('SELECT 1 FROM device_playlists WHERE id=? AND device=?',(ident,device)).fetchone():
                raise ValueError('Lista não vinculada ao dispositivo')
            if not self._active(db,ident):raise ValueError('Lista ainda não disponível')
            db.execute('INSERT INTO device_playlist_choice VALUES (?,?) ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist',(device,ident))
        return self.playlist_rows(device)
    def playlist_owner(self,device,ident):
        if not ident or ident==device:return device
        with self.store.connect() as db:
            if not db.execute('SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,ident)).fetchone():raise ValueError('Lista não vinculada ao dispositivo')
        return ident
    def add_playlist(self,device,name,url,*,apply=False):
        name=str(name).strip()
        if not 1<=len(name)<=80:raise ValueError('Nome da lista inválido')
        validate_url(url)
        ident=device+':'+uuid.uuid4().hex
        return self._enqueue(ident,url,new_playlist=(device,name),apply_device=device if apply else None)
    def rename_playlist(self,device,ident,name):
        name=str(name).strip()
        if not 1<=len(name)<=80:raise ValueError('Nome inválido')
        with self.store.connect() as db:
            if not db.execute('UPDATE device_playlists SET name=? WHERE device=? AND id=?',(name,device,ident)).rowcount:raise ValueError('Lista não encontrada')
        return self.playlist_rows(device)
    def primary_removed(self,device):
        with self.store.connect() as db:
            return bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(device,)).fetchone())
    def remove_playlist(self,device,ident,*,allow_legacy=False,db=None,removed_revisions=None):
        """Revoke an owned list, then let the catalog worker compact retired pages.

        A caller holding the license DB transaction can attach this catalog as
        media and clear the old serialized primary source atomically. It must
        call finish_playlist_removal after the transaction commits.
        """
        if db is not None:
            if not db.in_transaction or not db.execute('PRAGMA foreign_keys').fetchone()[0]:
                raise RuntimeError('Remoção exige transação com chaves estrangeiras')
            db.execute('PRAGMA media.secure_delete=FAST')
            return self._remove_playlist(db,device,ident,allow_legacy,removed_revisions)
        with self.store.connect() as conn:
            conn.execute('PRAGMA main.secure_delete=FAST')
            conn.execute('BEGIN IMMEDIATE')
            rows=self._remove_playlist(conn,device,ident,allow_legacy,removed_revisions)
        self.finish_playlist_removal(device,ident)
        return rows

    def _remove_playlist(self,db,device,ident,allow_legacy,removed_revisions):
        if ident!=device:
            if not db.execute('SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,ident)).fetchone():
                raise ValueError('Lista não encontrada')
        elif not self._active(db,device) and not (allow_legacy and not self._removed_owner(db,device)) and not db.execute(
            "SELECT 1 FROM import_jobs WHERE owner=?",(device,)).fetchone():
            raise ValueError('Lista principal não encontrada')
        if removed_revisions is not None:
            removed_revisions.extend(row[0] for row in db.execute(
                """SELECT id FROM catalog_versions WHERE owner=?
                UNION SELECT revision FROM direct_playlists WHERE owner=?
                UNION SELECT revision FROM xtream_sync_meta WHERE owner=?""",(ident,ident,ident)))
        # Source-bearing job rows and all their backoff/progress/retry children
        # vanish. A running worker must re-check its exact job before writing.
        db.execute('DELETE FROM android_pending_playlist_apply WHERE (device=? AND previous_choice=?) OR job IN '
                   '(SELECT id FROM import_jobs WHERE owner=?)',(device,ident,ident))
        db.execute('DELETE FROM import_jobs WHERE owner=?',(ident,))
        db.execute('DELETE FROM device_playlist_choice WHERE device=? AND playlist=?',(device,ident))
        db.execute("UPDATE catalog_versions SET state='retired' WHERE owner=?",(ident,))
        db.execute('DELETE FROM catalog_active WHERE owner=?',(ident,))
        if ident==device:
            db.execute("INSERT OR IGNORE INTO catalog_deleted_direct_revisions "
                       "SELECT owner,revision FROM direct_playlists WHERE owner=?",(ident,))
        db.execute('DELETE FROM direct_playlists WHERE owner=?',(ident,))
        db.execute('DELETE FROM catalog_direct_epg WHERE owner=?',(ident,))
        delete_snapshot(db,ident)
        db.execute('DELETE FROM m3u_refresh_sources WHERE owner=?',(ident,))
        db.execute('DELETE FROM direct_views WHERE owner=?',(ident,))
        db.execute('DELETE FROM device_playlists WHERE id=? AND device=?',(ident,device))
        if ident==device:db.execute('INSERT OR IGNORE INTO removed_primary(device) VALUES (?)',(device,))
        db.execute("""INSERT INTO android_playlist_revisions(device,revision) VALUES (?,1)
            ON CONFLICT(device) DO UPDATE SET revision=revision+1""",(device,))
        revision=db.execute('SELECT revision FROM android_playlist_revisions WHERE device=?',(device,)).fetchone()[0]
        db.execute("""INSERT INTO catalog_playlist_tombstones VALUES (?,?,?,?)
            ON CONFLICT(owner) DO UPDATE SET deleted_at=excluded.deleted_at,
                playlist_revision=excluded.playlist_revision""",(ident,device,int(time.time()),revision))
        return self._playlist_rows(db,device)

    def _invalidate_artwork(self,owner,revision=None):
        # Cache maintenance is outside the publication transaction and can
        # never turn a committed ready list into a failed import.
        if self.artwork_invalidate:
            with contextlib.suppress(Exception):
                self.artwork_invalidate(owner,revision)

    def finish_playlist_removal(self,device,ident):
        with self._storage_lock:
            if self._active_import and self._active_import[0]==ident:self._active_import[1].set()
            self._unqueued_storage.pop(device,None)
            for job_id,record in list(self._volatile_storage.items()):
                if record[1]['owner']==ident:self._volatile_storage.pop(job_id,None)
        self.direct.invalidate(ident)
        self.xmltv.invalidate(ident)
        self._invalidate_artwork(ident)
        self._compact_deleted.set()
        self.wake.set()

    def recover(self, *, cleanup=True):
        # Mandatory transactional recovery is small and finishes before HTTP
        # can serve. Retired snapshots cannot become active through recovery.
        # Their physical deletion may take minutes on a large Railway volume;
        # keep it off the production startup path.
        # Do not retry interrupted imports silently. Preserve the previous active catalog.
        with self.store.connect() as db:
            interrupted=[r[0] for r in db.execute("SELECT id FROM import_jobs WHERE state='running'")]
            db.execute("UPDATE import_jobs SET state='failed',source='',message='Importação interrompida; envie novamente',updated=? WHERE state='running'",(int(time.time()),))
            for job_id in interrupted:
                self._record_import_error(db,job_id,'import_failed',stage='staging')
            db.execute("UPDATE catalog_versions SET state='failed' WHERE state='loading'")
            db.execute("""DELETE FROM android_pending_playlist_apply WHERE NOT EXISTS
                (SELECT 1 FROM import_jobs WHERE id=android_pending_playlist_apply.job AND state='queued')""")
        if cleanup:
            # Keep #184's bounded, best-effort explicit maintenance contract.
            # start() does not run this slice at all; the worker owns it.
            try:
                self._prune_unreachable_xtream_snapshots()
                self.store.collect_inactive(max_batches=12,batch_size=1500)
            except Exception as error:
                log_import_failure('staging',error,self._import_error_code(error))
    def _catalog_budget(self, disk):
        hosted=bool(os.getenv('RAILWAY_SERVICE_ID'))
        raw=os.getenv('WV_CATALOG_DISK_MB','')
        try:
            explicit=int(raw) if raw and len(raw)<=7 else -1
        except ValueError:
            explicit=-1
        if 1<=explicit<=1_000_000:
            return explicit*1_000_000
        if not hosted:
            return 0
        mount=os.getenv('RAILWAY_VOLUME_MOUNT_PATH','')
        parent=Path(self.store.path).resolve().parent
        if mount and parent.is_relative_to(Path(mount).resolve()):
            # Keep room for the license/profile DB, WAL and other service
            # files. The absolute cap also bounds a host-wide statvfs value.
            return min(MAX_AUTO_RAILWAY_BUDGET_MB*1_000_000,disk.total*4//5)
        return DEFAULT_RAILWAY_BUDGET_MB*1_000_000

    def _catalog_storage_sample(self, db=None):
        path=Path(self.store.path)
        disk=shutil.disk_usage(path.parent)
        budget=self._catalog_budget(disk)
        used=0
        if budget:
            if db is None:
                with self.store.connect() as connection:
                    used=self._catalog_allocated_bytes(connection)
            else:
                used=self._catalog_allocated_bytes(db)
            # Checkpoints reclaim this transient space; pages on the SQLite
            # freelist are already reusable, even if the file has not shrunk.
            for suffix in ('-wal','-shm','-journal'):
                try:used+=Path(str(path)+suffix).stat().st_size
                except FileNotFoundError:pass
        return disk.total,budget,used,disk.free

    @staticmethod
    def _catalog_allocated_bytes(db):
        page_size=db.execute('PRAGMA page_size').fetchone()[0]
        pages=db.execute('PRAGMA page_count').fetchone()[0]
        reusable=db.execute('PRAGMA freelist_count').fetchone()[0]
        return max(0,pages-reusable)*page_size

    @staticmethod
    def _storage_reserve(total):
        # Shared Railway volume contains license/profile DB, artwork and WALs.
        # Reserve 10% (up to 512 MiB) before starting each staging transaction;
        # retain the existing 64 MiB floor for local installations.
        if not os.getenv('RAILWAY_SERVICE_ID'):return MIN_FREE_BYTES
        return max(MIN_FREE_BYTES,min(512*1024*1024,total//10))

    def check_space(self, *, db=None):
        total,budget,used,free=self._catalog_storage_sample(db)
        reserve=self._storage_reserve(total)
        if free<reserve:
            log_limit('volume_free_bytes',free,reserve,'bytes',stage='storage',minimum=True)
            raise CatalogStoragePressure('volume_reserve')
        if budget and used>=budget:
            log_limit('catalog_disk_bytes',used,budget,'bytes',stage='storage')
            raise CatalogStoragePressure('catalog_budget')

    def storage_recovered(self, db, job):
        previous=db.execute('SELECT total,budget,used,free FROM catalog_storage_check WHERE job=?',(job,)).fetchone()
        try:
            total,budget,used,free=self._catalog_storage_sample(db)
        except (OSError,sqlite3.Error):
            return False
        if free<self._storage_reserve(total) or (budget and used>=budget):
            return False
        if previous is None:
            # An older deployment could leave a terminal 400 MB failure
            # before recovery evidence existed. Only a verified larger
            # catalogue budget unlocks that one historical retry.
            return budget>DEFAULT_RAILWAY_BUDGET_MB*1_000_000
        old_total,old_budget,old_used,old_free=previous
        margin=STORAGE_RECOVERY_MARGIN
        # Free bytes can fluctuate because of unrelated work on the same
        # filesystem. Treat free-space growth as proof only when the old
        # sample actually breached the physical reserve.
        return (total-old_total>=margin or budget-old_budget>=margin
                or (old_free<self._storage_reserve(old_total) and free-old_free>=margin)
                or old_used-used>=margin)

    def _prune_unreachable_xtream_snapshots(self, limit=8):
        # Published metadata is committed atomically with direct_playlists.
        # Identify orphan owner/revision pairs without guessing the owner of
        # files or touching any reachable published snapshot.
        tables=('xtream_sync_meta','xtream_sync_pages','xtream_sync_live_categories','xtream_sync_live_chunks','xtream_collections')
        try:
            with self.store.connect() as db:
                db.execute('PRAGMA busy_timeout=300')
                db.execute('BEGIN IMMEDIATE')
                stale=set()
                for table in tables:
                    remaining=limit-len(stale)
                    if remaining<=0:break
                    stale.update(tuple(row) for row in db.execute(
                        'SELECT s.owner,s.revision FROM '+table+' s WHERE NOT EXISTS '
                        '(SELECT 1 FROM direct_playlists d WHERE d.owner=s.owner AND d.revision=s.revision) '
                        'GROUP BY s.owner,s.revision LIMIT ?',(remaining,)))
                if stale:
                    for table in tables:
                        db.executemany('DELETE FROM '+table+' WHERE owner=? AND revision=?',stale)
            return len(stale)
        except (sqlite3.Error,OSError):
            return None  # normal space check still runs; held readers/jobs win

    def check_space_before_import(self):
        # Reclaim only catalog-owned retired/failed stages before requesting
        # upstream data; a pinned reader cannot hold the import indefinitely.
        self._prune_unreachable_xtream_snapshots()
        self.store.reclaim_catalog_space()
        try:
            self.check_space()
        except Exception as error:
            if not is_catalog_storage_pressure(error):raise
            self._prune_unreachable_xtream_snapshots(limit=24)
            self.store.reclaim_catalog_space(under_pressure=True)
            self.check_space()

    def unqueued_storage_delay(self,device,*,failure=False):
        # If the filesystem cannot even allocate a queued job, throttle
        # repeat refreshes without writing to disk or retaining credentials.
        now=time.monotonic()
        with self._storage_lock:
            for key,until in list(self._unqueued_storage.items()):
                if until<=now:self._unqueued_storage.pop(key,None)
            if failure:
                if len(self._unqueued_storage)<256 or device in self._unqueued_storage:
                    self._unqueued_storage.setdefault(device,now+STORAGE_RETRY_DELAYS[0])
                return STORAGE_RETRY_DELAYS[0]
            return max(0,int(self._unqueued_storage.get(device,now)-now+.999))

    def _seal_storage_retry(self,job,narrowed_request=None):
        key=job['owner']+':'+job['id']
        # Keep the registered candidate narrowed after a provider 429. A
        # subsequent local storage failure must not re-enable alternate DNS.
        source=(json.dumps(narrowed_request,ensure_ascii=False) if narrowed_request is not None
                else self.vault.open(job['source'],'job:'+key))
        mode='m3u'
        if source.startswith('{'):
            mode={'provider':'registered','xtream-refresh':'xtream_refresh'}.get(json.loads(source).get('type'))
            if not mode:return None,None  # administrative migration is not a TV retry
        return self.vault.seal(source,'retry:'+key),mode

    def _write_storage_failure(self,job,previous_revision,secret,mode,reason):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            now=int(time.time())
            changed=db.execute("UPDATE import_jobs SET state='failed',source='',message=?,updated=? "
                               "WHERE id=? AND state IN ('queued','running')",
                               (QUOTA_MESSAGES[reason],now,job['id'])).rowcount
            if not changed:return
            entry=db.execute('SELECT attempts FROM catalog_storage_backoff WHERE job=?',(job['id'],)).fetchone()
            attempts=min(len(STORAGE_RETRY_DELAYS),(entry[0] if entry else 0)+1)
            provider_wait=db.execute('SELECT cooldown_until FROM catalog_import_wait WHERE job=?',(job['id'],)).fetchone()
            not_before=max(now+STORAGE_RETRY_DELAYS[attempts-1],math.ceil(provider_wait[0]) if provider_wait else 0)
            db.execute('INSERT OR REPLACE INTO catalog_storage_backoff VALUES (?,?,?)',
                       (job['id'],attempts,not_before))
            self._record_import_error(db,job['id'],reason,stage='staging')
            if reason=='storage':
                try:sample=self._catalog_storage_sample(db)
                except (sqlite3.Error,OSError):sample=None
                if sample:
                    db.execute('INSERT OR REPLACE INTO catalog_storage_check VALUES (?,?,?,?,?)',(job['id'],*sample))
            if secret:
                db.execute("""INSERT OR REPLACE INTO catalog_import_retry
                    (job,source,expected_revision,expires,not_before,mode) VALUES (?,?,?,?,?,?)""",
                           (job['id'],secret,previous_revision,not_before+M3U_RETRY_SECONDS,not_before,mode))
                if mode in ('m3u','xtream_refresh'):
                    db.execute('INSERT OR REPLACE INTO catalog_panel_retry VALUES (?,?,?,?,?)',
                               (job['owner'],job['id'],secret,previous_revision,not_before))
            else:
                db.execute('DELETE FROM android_pending_playlist_apply WHERE job=?',(job['id'],))

    def _record_storage_failure(self,job,previous_revision,failed_stage,reason='storage',narrowed_request=None,error=None):
        if reason=='storage':
            self.store.reclaim_catalog_space(failed_stage=failed_stage,under_pressure=True)
            # Never log filesystem paths, device IDs, credentials or raw SQL
            # exceptions. Known DB sidecars and filesystem totals suffice.
            def bytes_at(path):
                try:return path.stat().st_size
                except OSError:return None
            def usage(path):
                try:
                    result=shutil.disk_usage(path)
                    return result.free,result.used
                except OSError:return None,None
            path=Path(self.store.path)
            _LOG.warning(
                'catalog_sync storage_failure stage=%s pressure=%s errno=%s sqlite_code=%s '
                'catalog_db_bytes=%s catalog_wal_bytes=%s catalog_shm_bytes=%s catalog_journal_bytes=%s '
                'catalog_volume_free_bytes=%s catalog_volume_used_bytes=%s tmp_volume_free_bytes=%s tmp_volume_used_bytes=%s',
                'staging' if failed_stage else 'preflight_or_xtream',
                error.cause if isinstance(error,CatalogStoragePressure) else 'write_error',
                getattr(error,'errno',None),getattr(error,'sqlite_errorcode',None),
                *(bytes_at(Path(str(path)+suffix)) for suffix in ('','-wal','-shm','-journal')),
                *usage(path.parent),*usage(Path(tempfile.gettempdir())))
        try:secret,mode=self._seal_storage_retry(job,narrowed_request)
        except (ValueError,KeyError,TypeError):secret,mode=None,None
        try:
            self._write_storage_failure(job,previous_revision,secret,mode,reason)
        except (sqlite3.Error,OSError):
            # At absolute disk exhaustion even the error ledger may be
            # unwritable. Expose a bounded in-memory terminal status until
            # the worker can commit the sanitized failure record.
            record=(time.monotonic()+STORAGE_RETRY_DELAYS[0],job,previous_revision,secret,mode,failed_stage,reason)
            with self._storage_lock:self._volatile_storage[job['id']]=record

    def _flush_storage_failures(self):
        with self._storage_lock:
            records=list(self._volatile_storage.values())
        now=time.monotonic()
        for until,job,previous,secret,mode,failed_stage,reason in records:
            if until>now:continue
            if reason=='storage':self.store.reclaim_catalog_space(failed_stage=failed_stage)
            try:
                self._write_storage_failure(job,previous,secret,mode,reason)
            except (sqlite3.Error,OSError):
                record=(now+STORAGE_RETRY_DELAYS[0],job,previous,secret,mode,failed_stage,reason)
                with self._storage_lock:self._volatile_storage[job['id']]=record
            else:
                with self._storage_lock:self._volatile_storage.pop(job['id'],None)

    def enqueue(self,owner,url,*,apply_device=None,replace_pending=False,accept_shrink=False):
        validate_url(url)
        return self._enqueue(owner,url,apply_device=apply_device,replace_pending=replace_pending,
                             accept_shrink=accept_shrink)
    def enqueue_provider(self,owner,code,user,password,output):
        request=self.provider.request(code,user,password,output)
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False),initial_only=True)
    def enqueue_scoped_provider(self,owner,group,user,password,output,*,detached=False,origin_hint=None,replace_existing=False):
        from provider_registry import credentials, scoped_dns_origin
        if not self.scoped_provider_urls:raise ValueError('Provedor indisponível')
        urls=self.scoped_provider_urls(owner,group)
        preferred=None
        if origin_hint is not None:
            # DNS digitada e cadastrada nesta revenda vai primeiro, mas não
            # elimina o anti-queda: as outras DNS ativas DA MESMA revenda
            # seguem em ordem do painel. O worker refiltra pelas ainda
            # ativas antes de qualquer credencial sair.
            preferred=scoped_dns_origin(origin_hint,urls)
            urls=[preferred]+[u for u in urls if u!=preferred]
        if not urls:raise ValueError('Provedor sem DNS disponível')
        # Código do provedor: tenta as DNS ativas da revenda dona do aparelho
        # (escopo de scoped_provider_urls), em ordem, até uma aceitar.
        # Nunca entra DNS de outra revenda ou estranha.
        auth,output=credentials(user,password,output)
        request={'type':'provider','group':group,'auth':auth,'output':output,'urls':urls}
        if preferred:request['preferred']=preferred
        if detached:
            target=owner+':'+uuid.uuid4().hex
            return self._enqueue(target,json.dumps(request,ensure_ascii=False),new_playlist=(owner,'Lista conectada pela TV'),detached=True)
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False),initial_only=not replace_existing,replace_pending=replace_existing)
    def enqueue_free_xtream(self,owner,server,user,password,output='mpegts'):
        # Lista própria do teste grátis: servidor validado (porta pública
        # permitida), fonte selada no job, sem grupo de revenda no pedido.
        from provider_registry import base_url, credentials
        auth,output=credentials(user,password,output)
        request={'type':'provider','auth':auth,'output':output,'urls':[base_url(server)],'free_trial':True}
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False),initial_only=True)
    def _enqueue(self,owner,url,new_playlist=None,initial_only=False,expected_revision=None,detached=False,apply_device=None,replace_pending=False,accept_shrink=False):
        # Direct sources do not need a full catalog on disk.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            # Readicionar do zero: URL explícita do painel para a lista
            # principal excluída reativa o slot só na publicação (geração
            # conferida); dono UUID excluído e login do aparelho, não.
            readd_generation=None
            if self._removed_owner(db,owner):
                if ':' in owner or initial_only or new_playlist is not None:
                    raise ValueError('Lista excluída')
                readd_generation=self.require_primary_deletion_revision(db,owner)
            if expected_revision is not None:
                active=self._active(db,owner)
                if not active or active['id']!=expected_revision:raise ValueError('Lista alterada; tente novamente')
            if initial_only:
                existing=self._active(db,owner)
                removed=db.execute('SELECT 1 FROM removed_primary WHERE device=?',(owner,)).fetchone()
                additional=db.execute('SELECT 1 FROM device_playlists WHERE device=? LIMIT 1',(owner,)).fetchone()
                if existing or removed or additional:raise ValueError('Lista protegida; alterações somente pelo administrador')
            pending=db.execute("SELECT id,source FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchall()
            if pending:
                if not replace_pending or initial_only or new_playlist is not None or expected_revision is not None:
                    raise ValueError('Já existe uma importação para este dispositivo')
                if any(self.vault.open(p['source'],'job:'+owner+':'+p['id'])==url for p in pending):
                    raise ValueError('Já existe uma importação para este dispositivo')
                # A paid activation has a separate license/ledger intent; only
                # its dedicated panel flow may cancel it.
                if db.execute("SELECT 1 FROM catalog_activation_jobs a JOIN import_jobs j ON j.id=a.job WHERE j.owner=? AND j.state IN ('queued','running')",(owner,)).fetchone():
                    raise ValueError('Já existe uma ativação mensal em andamento')
                for old in pending:
                    ident=old['id'];now=int(time.time())
                    db.execute("UPDATE import_jobs SET state='failed',source='',message='Substituída por uma lista mais recente',updated=? WHERE id=?",(now,ident))
                    db.execute('INSERT OR REPLACE INTO catalog_import_errors(job,code) VALUES (?,?)',(ident,'superseded'))
                    for table in ('catalog_import_bootstrap','android_pending_playlist_apply','catalog_import_retry','catalog_import_wait','catalog_import_accept_shrink','catalog_readd_jobs'):
                        db.execute('DELETE FROM '+table+' WHERE job=?',(ident,))
                db.execute('DELETE FROM catalog_panel_retry WHERE owner=?',(owner,))
            if _queue_full(db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]):
                raise ValueError('Fila de importação cheia')
            now=int(time.time()); job=uuid.uuid4().hex
            if ':' in owner and not new_playlist and not db.execute('SELECT 1 FROM device_playlists WHERE id=?',(owner,)).fetchone():raise ValueError('Lista não encontrada')
            if new_playlist:
                device,name=new_playlist
                if detached:
                    if not db.execute("SELECT 1 FROM device_playlist_choice WHERE device=? AND playlist='!tv-detached'",(device,)).fetchone():
                        raise ValueError('A TV já selecionou outra lista')
                    if db.execute("SELECT 1 FROM import_jobs j JOIN device_playlists p ON j.owner=p.id WHERE p.device=? AND j.state IN ('queued','running')",(device,)).fetchone():
                        raise ValueError('Uma lista já está sendo conectada')
                additional=db.execute('SELECT count(*) FROM device_playlists WHERE device=?',(device,)).fetchone()[0]
                if additional>=10:
                    log_limit('additional_playlists',additional+1,10,'playlists',stage='queue')
                    raise ValueError('Limite de 10 listas adicionais por dispositivo')
                db.execute('INSERT INTO device_playlists VALUES (?,?,?,?)',(owner,device,name,now))
            db.execute("INSERT INTO import_jobs(id,owner,source,state,created,updated) VALUES (?,?,?,'queued',?,?)",(job,owner,self.vault.seal(url,'job:'+owner+':'+job),now,now))
            if readd_generation is not None:
                db.execute('INSERT INTO catalog_readd_jobs VALUES (?,?)',(job,readd_generation))
            if accept_shrink:
                db.execute('INSERT INTO catalog_import_accept_shrink VALUES (?)',(job,))
            if expected_revision is not None:
                db.execute('INSERT INTO catalog_import_refresh VALUES (?,?)',(job,expected_revision))
            if apply_device is not None:
                # The latest explicit push for this device has priority over
                # an older pending job (both can still publish their content).
                db.execute('DELETE FROM android_pending_playlist_apply WHERE device=?',(apply_device,))
                choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(apply_device,)).fetchone()
                db.execute('INSERT INTO android_pending_playlist_apply VALUES (?,?,?)',
                           (job,apply_device,choice[0] if choice else None))
        if pending:
            with self._storage_lock:
                if self._active_import and self._active_import[0]==owner and self._active_import[2] in {p['id'] for p in pending}:self._active_import[1].set()
        self.wake.set()
        return {'id':job,'state':'queued','playlist':owner}
    @staticmethod
    def _apply_published_playlist(db,job):
        row=db.execute('SELECT device,previous_choice FROM android_pending_playlist_apply WHERE job=?',
                       (job['id'],)).fetchone()
        if not row:return
        choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(row[0],)).fetchone()
        # A manual selection or logout after queueing wins over delayed publication.
        if (choice[0] if choice else None)==row[1]:
            db.execute("""INSERT INTO device_playlist_choice VALUES (?,?)
                ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(row[0],job['owner']))
        db.execute('DELETE FROM android_pending_playlist_apply WHERE job=?',(job['id'],))
    @staticmethod
    def origin_key(url):
        u,port=validate_url(url)
        return (u.scheme,u.hostname.rstrip('.').lower(),port)
    def dns_usage(self,devices,servers):
        """Count sources without exposing URLs with credentials. Unverifiable sources block deletion."""
        keys={s['id']:self.origin_key(s['url']) for s in servers}
        counts={i:0 for i in keys}
        unknown=0;pending=0;seen=set()
        with self.store.connect() as db:
            db.execute('BEGIN')
            for r in db.execute("""SELECT owner,revision,source,'xtream' AS mode FROM direct_playlists
                UNION ALL SELECT owner,revision,source,'m3u' AS mode FROM m3u_refresh_sources"""):
                owner=r['owner']
                if owner.split(':',1)[0] not in devices:continue
                active=self._active(db,owner)
                if not active or active['id']!=r['revision']:continue
                seen.add(owner)
                try:
                    if r['mode']=='xtream':
                        conf=json.loads(self.vault.open(r['source'],'direct:'+owner+':'+r['revision']))
                        key=self.origin_key(conf['base'])
                    else:
                        key=self.origin_key(self.vault.open(r['source'],'m3u:'+owner+':'+r['revision']))
                    for ident,origin in keys.items():
                        if key==origin:counts[ident]+=1
                except Exception:unknown+=1
            for r in db.execute("SELECT owner FROM catalog_active UNION SELECT owner FROM direct_playlists"):
                if r['owner'].split(':',1)[0] in devices and r['owner'] not in seen:unknown+=1
            for r in db.execute("SELECT owner FROM import_jobs WHERE state IN ('queued','running')"):
                if r['owner'].split(':',1)[0] in devices:pending+=1
        return {"counts":counts,"unknown":unknown,"pending":pending}
    def migration_inventory(self,devices,old,new):
        """Listas salvas num DNS de origem, para migrar em lote.

        Só a origem (sem credencial) sai daqui para a interface; usuário e
        senha ficam no cofre e só são reescritos dentro do job selado.
        """
        return self._migration_rows(devices,new,old=old)
    def client_migration_inventory(self,device,new):
        """Listas de UM cliente, qualquer que seja o DNS atual de cada uma.

        É o fluxo da ficha do cliente: escolhe-se só o DNS de destino
        (cadastrado e ativo na revenda dona) e o mesmo usuário/senha de
        cada lista é reaproveitado, trocando apenas o DNS.
        """
        return self._migration_rows({device:{}},new,only_device=device)
    def _migration_rows(self,devices,new,old=None,only_device=None):
        destination=base_url(new)
        destination_key=self.origin_key(destination)
        old_key=self.origin_key(old) if old else None
        if old_key is not None and old_key==destination_key:
            raise ValueError('Escolha dois DNS diferentes')
        matches=[];unknown=0
        with self.store.connect() as db:
            db.execute('BEGIN')
            for r in db.execute("""SELECT owner,revision,source,'xtream' AS mode FROM direct_playlists
                UNION ALL SELECT owner,revision,source,'m3u' AS mode FROM m3u_refresh_sources"""):
                owner=r['owner'];device=owner.split(':',1)[0]
                if device not in devices:continue
                if only_device is not None and device!=only_device:continue
                active=self._active(db,owner)
                if not active or active['id']!=r['revision']:continue
                try:
                    if r['mode']=='xtream':
                        conf=json.loads(self.vault.open(r['source'],'direct:'+owner+':'+r['revision']))
                        current=base_url(conf['base'])
                        if old_key is not None and self.origin_key(current)!=old_key:continue
                        # Mesmo usuário/senha/formato; só o DNS muda.
                        source=destination+'/get.php?'+provider_query(dict(conf['auth'],type='m3u_plus',output=conf['output']))
                    else:
                        original=self.vault.open(r['source'],'m3u:'+owner+':'+r['revision'])
                        if old_key is not None and self.origin_key(original)!=old_key:continue
                        u=urlsplit(original);v=urlsplit(destination)
                        current=base_url(u.scheme+'://'+u.netloc)
                        # Caminho e consulta (onde vivem usuário/senha da
                        # lista M3U) são preservados; só esquema/host/porta
                        # do DNS de destino entram.
                        source=urlunsplit((v.scheme,v.netloc,u.path,u.query,''))
                    validate_url(source)
                except Exception:
                    unknown+=1;continue
                pending=bool(db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone())
                name=db.execute('SELECT name FROM device_playlists WHERE id=?',(owner,)).fetchone()
                matches.append(dict(owner=owner,revision=r['revision'],device=device,mode=r['mode'],
                    name=name[0] if name else 'Lista principal',pending=pending,source=source,
                    current=current,same_dns=self.origin_key(current)==destination_key))
            # Legacy catalogs without a saved source must be reviewed manually.
            for r in db.execute("""SELECT a.owner FROM catalog_active a LEFT JOIN m3u_refresh_sources m ON m.owner=a.owner
                WHERE m.owner IS NULL"""):
                if r['owner'].split(':',1)[0] in devices and (
                        only_device is None or r['owner'].split(':',1)[0]==only_device):unknown+=1
        return matches,unknown
    def validate_migration_destination(self,row):
        """Valida o DNS de destino com o MESMO usuário/senha, antes de enfileirar.

        Nada é alterado aqui: se o destino recusar as credenciais, estiver
        vencido/inativo ou não responder, a migração nem entra na fila e a
        lista atual continua exatamente como está. A credencial sai do
        cofre só em memória e nunca volta para a interface nem para log.
        """
        source=row['source'];destination=row['destination']
        try:
            return self._validate_migration_destination(source,destination)
        except (ProviderLoginError,CatalogFetchError,ValueError):
            raise
        except Exception:
            # Nunca ecoar exceção de rede (pode conter a URL com credencial).
            raise ValueError('O servidor de destino não respondeu à validação. Nada foi alterado.') from None
    def _validate_migration_destination(self,source,destination):
        direct=source_from_m3u(source)
        if direct is not None:
            if base_url(direct['base'])!=base_url(destination):
                raise ValueError('Destino da migração inconsistente; consulte novamente')
            opener=self.opener
            probe=(lambda url:open_catalog(url,timeout=8,seconds=15)) if opener is open_catalog else opener
            _url,_base,account=resolve_account(
                {'auth':direct['auth'],'urls':[destination],'output':direct['output']},probe)
            return {'validated':True,'mode':'xtream',
                    'provider_expires':account.get('exp_date'),
                    'screens':account.get('max_connections')}
        # Lista M3U comum: o destino precisa devolver uma lista de verdade
        # com as mesmas credenciais da consulta, não uma página de erro.
        validate_url(source)
        opener=self.opener
        incoming=(open_catalog(source,timeout=8,seconds=20,follow_m3u_redirects=True)
                  if opener is open_catalog else opener(source))
        with incoming as stream:
            head=b''
            while len(head)<65536:
                part=stream.read(8192)
                if not part:break
                head+=part
                if b'#EXTINF' in head:break
        text=head.decode('utf-8','replace').lstrip('﻿ \t\r\n')
        if not text.startswith('#EXTM3U'):
            raise ValueError('O servidor de destino não devolveu uma lista válida com o mesmo usuário e senha. Nada foi alterado.')
        return {'validated':True,'mode':'m3u','provider_expires':None,'screens':None}
    def enqueue_migration_batch(self,rows):
        if not rows or _queue_full(0,len(rows)):raise ValueError('Selecione até 10 listas por lote')
        jobs=[]
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending=db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]
            if _queue_full(pending,len(rows)):raise ValueError('Fila cheia; aguarde as importações atuais')
            for r in rows:
                owner=r['owner'];active=self._active(db,owner)
                if not active or active['id']!=r['revision']:raise ValueError('Lista alterada; consulte novamente')
                if db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():raise ValueError('Lista com importação em andamento')
                request=json.dumps({'type':'migration','url':r['source'],'group':r['group'],'revision':r['revision'],'destination':r['destination'],'current':r.get('current'),'validated':bool(r.get('validated'))})
                now=int(time.time());job=uuid.uuid4().hex
                db.execute("INSERT INTO import_jobs(id,owner,source,state,created,updated) VALUES (?,?,?,'queued',?,?)",(job,owner,self.vault.seal(request,'job:'+owner+':'+job),now,now))
                jobs.append({'id':job,'owner':owner,'state':'queued'})
        self.wake.set()
        return jobs
    def verify_migration(self,owner,request,db=None):
        """Destino continua cadastrado/ativo e a lista é a mesma da consulta.

        Com ``db`` (transação de publicação já aberta), a revisão ativa é
        conferida dentro da mesma transação que troca a lista: se outra
        importação publicou no meio da migração, a publicação aborta e a
        lista mais nova não é sobrescrita (rollback, sem troca).
        """
        if not self.migration_allowed or not self.migration_allowed(owner.split(':',1)[0],request['group'],request['destination']):
            raise ValueError('Autorização de migração alterada')
        if db is not None:
            # Dentro da transação de publicação o catálogo ativo já pode
            # ser o novo (M3U); a origem salva ainda é a anterior até o
            # hook trocar. É ela que prova que ninguém publicou no meio.
            current=db.execute("""SELECT revision FROM direct_playlists WHERE owner=?
                UNION ALL SELECT revision FROM m3u_refresh_sources WHERE owner=?""",
                (owner,owner)).fetchall()
            if [r[0] for r in current]!=[request['revision']]:
                raise ValueError('Lista alterada')
            return
        with self.store.connect() as conn:
            active=self._active(conn,owner)
            if not active or active['id']!=request['revision']:raise ValueError('Lista alterada')
    @contextlib.contextmanager
    def _open_xtream_catalog_page(self,url,route):
        """Share provider limits with refreshes without parking web requests."""
        def source_opener(url):
            if self.direct.opener is open_catalog:
                return open_catalog(url,timeout=7,seconds=30,accept_compression=True)
            return self.direct.opener(url)
        transport=SyncTransport(self.store.connect,source_opener,max_wait=0)
        try:
            with transport.open(url,route=route,background=False) as stream:
                yield stream
        except SyncRateLimit as error:
            raise TemporaryCatalogError('Provedor temporariamente indisponível',429,error.retry_after) from None
        except SyncHostBusy as error:
            raise TemporaryCatalogError('Provedor temporariamente indisponível',503,error.retry_after) from None

    def enqueue_xtream_sync(self,device,owner,revision):
        if not self.complete_xtream or self.selected_owner(device)!=owner:
            raise ValueError('Lista alterada; tente novamente')
        current=self.direct_source(owner)
        if not current or current[0]!=revision:
            raise ValueError('Lista alterada; tente novamente')
        request={'type':'xtream-refresh','revision':revision,'url':queued_refresh_source(current[1])}
        return dict(self._enqueue(owner,json.dumps(request),expected_revision=revision),mode='xtream')

    def refresh_selected(self,device,*,expected_owner=None,expected_revision=None):
        owner=self.selected_owner(device)
        if expected_owner is not None and expected_owner!=owner:
            raise ValueError('Lista alterada; tente novamente')
        direct=self.direct_source(owner)
        if direct:
            revision,config=direct
            if expected_revision is not None and expected_revision!=revision:
                raise ValueError('Lista alterada; tente novamente')
            if self.complete_xtream:
                return self.enqueue_xtream_sync(device,owner,revision)
            self.direct.refresh(owner,revision,config)
            if self.selected_owner(device)!=owner or self.direct_source(owner)!=direct:raise ValueError('Lista alterada; tente novamente')
            return {'state':'ready','mode':'xtream','playlist':owner,'revision':revision}
        with self.store.connect() as db:
            active=self._active(db,owner)
            row=db.execute('SELECT revision,source FROM m3u_refresh_sources WHERE owner=?',(owner,)).fetchone()
        if not active or not row or row['revision']!=active['id']:
            raise ValueError('Lista antiga sem origem salva. Solicite ao administrador uma atualização da URL.')
        if expected_revision is not None and expected_revision!=row['revision']:
            raise ValueError('Lista alterada; tente novamente')
        source=self.vault.open(row['source'],'m3u:'+owner+':'+row['revision'])
        return dict(self._enqueue(owner,source,expected_revision=row['revision']),mode='m3u')

    def schedule_background_refresh(self,device,owner,revision,authorized):
        """Bounded off-request refresh of the already selected, licensed list."""
        if not owner or not revision or self.stop.is_set():return False
        key=(owner,revision)
        with self._auto_refresh_lock:
            now=time.monotonic()
            if key in self._auto_refresh_pending or len(self._auto_refresh_pending)>=4 or now-self._auto_refresh_recent.get(key,-1e20)<300:return False
            def run():
                try:
                    if not self.stop.is_set() and authorized() and self.selected_owner(device)==owner:
                        self.maybe_background_refresh(device,owner,revision)
                except Exception as error:
                    # Never log the origin URL or raw provider error.
                    logging.getLogger(__name__).debug("Automatic catalogue refresh: %s",type(error).__name__)
                finally:
                    with self._auto_refresh_lock:
                        self._auto_refresh_pending.pop(key,None)
                        self._auto_refresh_recent[key]=time.monotonic()
                        self._auto_refresh_recent.move_to_end(key)
                        while len(self._auto_refresh_recent)>512:self._auto_refresh_recent.popitem(last=False)
            worker=threading.Thread(target=run,daemon=True,name='catalog-auto-refresh')
            self._auto_refresh_pending[key]=worker
            worker.start()
            return True

    def maybe_background_refresh(self,device,owner,revision):
        """Primeira sync completa; próximas em segundo plano.

        Revisão publicada continua servindo na abertura. Se ela passou da
        janela de frescor e não há job ativo/falho recente, enfileira a
        atualização em fundo (a troca continua atômica: só a revisão
        completa nova substitui). Retorna True se enfileirou.
        WV_CATALOG_BACKGROUND_REFRESH_SECONDS=0 desliga; padrão 6h.
        """
        if not owner or not revision:return False
        try:stale=int(os.getenv('WV_CATALOG_BACKGROUND_REFRESH_SECONDS','21600'))
        except ValueError:stale=21600
        if stale<=0:return False
        stale=max(900,min(stale,7*86400))
        now=int(time.time())
        with self.store.connect() as db:
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision:return False
            latest=self._latest_job(db,owner)
            if latest and latest['state'] in ('queued','running'):return False
            # Falha recente não vira martelada a cada abertura: a janela
            # de frescor também espaça novas tentativas automáticas.
            if latest and latest['state']=='failed' and now-latest['updated']<stale:return False
            published=None
            row=db.execute("""SELECT MAX(updated) FROM import_jobs j
                JOIN catalog_import_progress p ON p.job=j.id
                WHERE j.owner=? AND j.state='ready' AND p.published_revision=?""",
                (owner,revision)).fetchone()
            if row and row[0]:published=row[0]
            if published is None and active['mode']=='m3u':
                row=db.execute('SELECT created FROM catalog_versions WHERE id=? AND owner=?',
                               (revision,owner)).fetchone()
                published=row[0] if row else None
            # Only an authoritative zero in a local published index bypasses
            # freshness; a filtered or temporarily empty UI never does.
            empty=active['mode']=='m3u' and active['count']==0
            if not empty and (published is None or now-published<stale):return False
        try:
            self.refresh_selected(device,expected_owner=owner,expected_revision=revision)
        except (ValueError,OSError):
            return False
        return True
    @staticmethod
    def _import_error_code(error):
        if is_catalog_storage_pressure(error):return 'storage'
        if isinstance(error,CatalogLimitError):return 'catalog_capacity'
        if isinstance(error,CatalogSyncError) and error.code=='capacity':return 'catalog_capacity'
        diagnostic=getattr(error,'diagnostic',None)
        # Causas que o HTTP não resume (shrink/vazio/inativo/API ausente)
        # vencem; nas demais o status real é a causa enumerada do painel,
        # mesmo quando o erro interno é unauthorized/incomplete/temporary.
        if diagnostic in ('catalog_shrink','empty_catalog','account_inactive',
                          'api_unsupported','unsupported_encoding','redirect_blocked',
                          'dns','ssl','connection','invalid_source','timeout',
                          'provider_unavailable','host_busy'):
            return diagnostic
        status=getattr(error,'status',None)
        if type(status) is not int:status=getattr(error,'status_code',None)
        if type(status) is int and 500<=status<600:return 'upstream_5xx'
        if status==408:return 'timeout'
        if status in (401,403,404,406,429):return 'upstream_'+str(status)
        if diagnostic in PANEL_FAILURE_MESSAGES:return diagnostic
        code=getattr(error,'code',None)
        if code in PANEL_FAILURE_MESSAGES:return code
        if isinstance(error,CatalogFetchError):return error.code
        if isinstance(error,CatalogSyncError):
            return 'upstream_429' if error.code=='rate_limited' else error.code
        if isinstance(error,TimeoutError):return 'timeout'
        if isinstance(error,http.client.IncompleteRead):return 'incomplete'
        if isinstance(error,http.client.HTTPException):return 'connection'
        if isinstance(error,ssl.SSLError):return 'ssl'
        if isinstance(error,socket.gaierror):return 'dns'
        if isinstance(error,OSError):return 'connection'
        if isinstance(error,CatalogIntegrityError):return 'incomplete'
        if isinstance(error,MemoryError):return 'catalog_capacity'
        if isinstance(error,ValueError):
            msg=str(error)
            if msg=='Credenciais Xtream não autorizadas':return 'unauthorized'
            if msg in ('Catálogo M3U inválido','Envie o catálogo, não um manifesto HLS individual',
                       'URL de catálogo inválida','URL de catálogo inválida ou porta não permitida'):
                return 'invalid_source'
            if msg in ('Transferência HTTP incompleta','Resposta Xtream inválida','Catálogo comprimido incompleto','Catálogo comprimido inválido'):return 'incomplete'
            if msg=='Tempo limite de importação atingido':return 'timeout'
            if msg in ('Limite do catálogo excedido','Catálogo excede o limite integral de entradas'):
                return 'catalog_capacity'
            if msg=='Catálogo vazio ou inválido':return 'empty_catalog'
            if msg=='Codificação de catálogo não suportada':return 'unsupported_encoding'
            if msg in ('Colisão de metadados','Categorias Xtream inválidas',
                       'Categorias Xtream indisponíveis','Conteúdos Xtream indisponíveis',
                       'Identificador inválido na resposta do provedor'):
                return 'incomplete'
            if msg in ('Origem inválida','Provedor indisponível','DNS inválido',
                       'Autorização do provedor alterada','Lista alterada'):
                return 'invalid_source'
            if msg in ('Lista alterada; importação cancelada','Lista excluída'):
                return 'superseded'
        if isinstance(error,(UnicodeError,TypeError,AttributeError,KeyError,IndexError,RecursionError)):
            # Resposta do provedor com forma inesperada: motivo enumerado e
            # acionável no painel; o tipo exato vai só para o log seguro.
            return 'incomplete'
        # sqlite3.Error e demais falhas internas: causa enumerada própria
        # (import_failed) com etapa, nunca a mensagem genérica antiga.
        return 'import_failed'

    @staticmethod
    def _record_import_error(db,job,code,error=None,stage=None,received=None,previous=None,attempts=None):
        status=getattr(error,'status',None) if error is not None else None
        detail={}
        received=_normalize_counts(received)
        previous=_normalize_counts(previous)
        if received is not None:detail['received_counts']=received
        if previous is not None:detail['previous_counts']=previous
        if attempts:detail['attempts']=attempts[-4:]
        diagnostic=getattr(error,'diagnostic',None) if error is not None else None
        if diagnostic:detail['diagnostic']=diagnostic
        tried=http_profiles.sanitize_tried(getattr(error,'profiles_tried',None)) if error is not None else []
        if tried:detail['profiles_tried']=tried
        db.execute("""INSERT OR REPLACE INTO catalog_import_errors(job,code,stage,http_status,detail)
                      VALUES (?,?,?,?,?)""",
                   (job,code,stage if stage in IMPORT_STAGE_LABELS else None,
                    status if type(status) is int and 100<=status<=599 else None,
                    json.dumps(detail) if detail else None))

    @staticmethod
    def _failure_fields(db,job):
        row=db.execute('SELECT code,stage,http_status,detail FROM catalog_import_errors WHERE job=?',
                       (job,)).fetchone()
        if not row:return {}
        try:detail=json.loads(row['detail']) if row['detail'] else {}
        except (ValueError,TypeError):detail={}
        if not isinstance(detail,dict):detail={}
        received=_normalize_counts(detail.get('received_counts'))
        previous=_normalize_counts(detail.get('previous_counts'))
        attempts=detail.get('attempts') if isinstance(detail.get('attempts'),list) else []
        code=row['code'] if row['code'] in PANEL_FAILURE_MESSAGES else 'import_failed'
        return {'failure_code':code,'failure_stage':row['stage'],
                'failure_http_status':row['http_status'],
                'received_counts':received,'previous_counts':previous,
                'failure_attempts':attempts,
                'can_confirm_shrink':bool(code=='catalog_shrink' and received
                                           and sum(received.values())>0),
                'failure_profiles_tried':http_profiles.sanitize_tried(detail.get('profiles_tried')),
                'failure_reason':_failure_reason(code,row['stage'],row['http_status'],
                                                  received,previous,attempts,
                                                  detail.get('profiles_tried'))}

    @staticmethod
    def _write_import_progress(db,job,phase,bytes_received=0,bytes_total=None,published_revision=None,counts=None):
        db.execute("""INSERT INTO catalog_import_progress(job,phase,received,expected,published_revision,counts)
            VALUES (?,?,?,?,?,?) ON CONFLICT(job) DO UPDATE SET phase=excluded.phase,received=excluded.received,
            expected=excluded.expected,published_revision=excluded.published_revision,counts=excluded.counts""",
            (job,phase,bytes_received,bytes_total,published_revision,json.dumps(counts) if counts is not None else None))

    @staticmethod
    def _latest_job(db,owner):
        return db.execute("""SELECT id,owner,state,count,message,created,updated FROM import_jobs WHERE owner=?
            ORDER BY created DESC,rowid DESC LIMIT 1""",(owner,)).fetchone()

    def status(self,owner,job,*,progress_detail=False):
        with self.store.connect() as db:
            if progress_detail:db.execute('BEGIN')
            r=(db.execute('SELECT id,owner,state,count,message,created,updated FROM import_jobs WHERE id=? AND owner=?',
                          (job,owner)).fetchone() if job else self._latest_job(db,owner))
            if not r:return None
            result=dict(r)
            if result['state']=='failed':
                row=db.execute('SELECT code FROM catalog_import_errors WHERE job=?',(r['id'],)).fetchone()
                result['error_code']=row['code'] if row else 'import_failed'
                if progress_detail:result.update(self._failure_fields(db,r['id']))
            with self._storage_lock:
                volatile=self._volatile_storage.get(r['id'])
            if volatile and result['state'] in ('queued','running'):
                result.update(state='failed',message=QUOTA_MESSAGES[volatile[6]])
            else:
                volatile=None
            if not progress_detail:return result
            active=self._active(db,owner)
            progress=db.execute('SELECT * FROM catalog_import_progress WHERE job=?',(r['id'],)).fetchone()
            revision=active['id'] if active else None
            published=progress['published_revision'] if progress else None
            ready=r['state']=='ready' and published is not None and published==revision
            phase=result['state']
            wait=db.execute('SELECT cooldown_until FROM catalog_import_wait WHERE job=?',(r['id'],)).fetchone()
            active_delay=max(0,math.ceil(wait['cooldown_until']-time.time())) if wait else 0
            if phase=='running':
                phase='waiting_rate_limit' if active_delay else progress['phase'] if progress else 'connecting'
            elif phase=='ready' and not ready:phase='superseded' if published else 'untracked'
            received=progress['received'] if progress else 0
            expected=progress['expected'] if progress else None
            job_counts=json.loads(progress['counts']) if progress and progress['counts'] else None
            counts=job_counts if ready else None
            if ready and counts is None and active['mode']=='m3u':
                counts={'live':0,'movies':0,'series':0,'categories':0,'total':active['count']}
                for row in db.execute("""SELECT kind,SUM(count) AS count,COUNT(*) AS categories
                        FROM catalog_groups WHERE version=? GROUP BY kind""",(active['storage_id'],)):
                    counts['movies' if row['kind']=='movie' else row['kind']]=row['count']
                    counts['categories']+=row['categories']
            retry=self._retry_target(db,owner,r['id'],revision or '',allow_cooldown=True) if phase=='failed' else None
            delay=max(active_delay,max(0,retry['deadline']-int(time.time())) if retry else 0)
            backoff=db.execute('SELECT not_before FROM catalog_storage_backoff WHERE job=?',(r['id'],)).fetchone() if phase=='failed' else None
            if backoff and not (retry and retry['recovered']):delay=max(delay,backoff[0]-int(time.time()))
            if volatile:delay=max(delay,1,int(volatile[0]-time.monotonic()+.999))
            error=db.execute('SELECT code FROM catalog_import_errors WHERE job=?',(r['id'],)).fetchone() if phase=='failed' else None
            refresh=db.execute('SELECT revision FROM catalog_import_refresh WHERE job=?',(r['id'],)).fetchone() if phase=='failed' else None
            return dict(result,phase=phase,processed_items=r['count'],bytes_received=received,bytes_total=expected,
                progress_percent=(100 if ready else min(99,received*100//expected) if r['state']=='running' and expected else None),
                active_revision=revision,published_revision=published,ready=ready,counts=counts,
                processed_counts=job_counts,error_code=volatile[6] if volatile else error['code'] if error else None,
                playlist_revision_hash=playlist_revision_hash(owner,revision),
                playlist_rev=revision,complete=bool(ready),
                retry_available=bool(retry and retry['mode']=='m3u' and not delay),
                retry_managed_available=bool(retry and not delay),retry_after_seconds=delay or None,
                refresh_revision=refresh['revision'] if refresh else None)

    def _retry_target(self,db,owner,job,expected_revision,*,allow_cooldown=False):
        latest=self._latest_job(db,owner)
        if not latest or latest['id']!=job or latest['state']!='failed':return None
        if db.execute('SELECT 1 FROM catalog_activation_jobs WHERE job=?',(job,)).fetchone():return None
        now=int(time.time())
        row=db.execute("""SELECT r.source,r.not_before,r.mode,
                   COALESCE(b.not_before,0) AS storage_until,COALESCE(b.attempts,0) AS attempts,
                   COALESCE(w.cooldown_until,0) AS provider_until,e.code
            FROM catalog_import_retry r LEFT JOIN catalog_storage_backoff b ON b.job=r.job
            LEFT JOIN catalog_import_wait w ON w.job=r.job
            LEFT JOIN catalog_import_errors e ON e.job=r.job
            WHERE r.job=? AND r.expected_revision=? AND r.expires>?""",
                         (job,expected_revision,now)).fetchone()
        if row is None:
            return None
        recovered=row['code']=='storage' and self.storage_recovered(db,job)
        if row['code']=='storage' and row['attempts']>=len(STORAGE_RETRY_DELAYS) and not recovered:
            return None
        deadline=max(row['provider_until'],0 if recovered else max(row['not_before'],row['storage_until']))
        return dict(row,deadline=math.ceil(deadline),recovered=recovered) if allow_cooldown or deadline<=now else None

    def can_refresh_recovered_storage(self, owner, job, revision):
        """Check recovered space for the exact, still-authorized refresh.

        An expired sealed request is never reopened here. Its caller may
        explicitly refresh only the current selected, published source.
        """
        if not revision:
            return False
        with self.store.connect() as db:
            db.execute('BEGIN')
            latest=self._latest_job(db,owner)
            active=self._active(db,owner)
            if not latest or latest['id']!=job or latest['state']!='failed' or not active or active['id']!=revision:
                return False
            failed=db.execute("""SELECT w.cooldown_until FROM catalog_import_refresh f
                JOIN catalog_import_errors e ON e.job=f.job AND e.code='storage'
                LEFT JOIN catalog_import_wait w ON w.job=f.job
                WHERE f.job=? AND f.revision=?""",(job,revision)).fetchone()
            return bool(failed and (failed[0] or 0)<=time.time() and self.storage_recovered(db,job))

    def retry_m3u_import(self,owner,job,*,authorize_source=None):
        """Re-enqueue only the owner's latest failed explicit M3U URL."""
        return self._retry_import(owner,job,authorize_source=authorize_source)

    def _panel_retry_data(self,db,owner,job):
        active=self._active(db,owner)
        revision=active['id'] if active else ''
        row=db.execute("""SELECT source,not_before FROM catalog_panel_retry
                          WHERE owner=? AND job=? AND expected_revision=?""",(owner,job,revision)).fetchone()
        if not row:
            row=db.execute("""SELECT source,not_before FROM catalog_import_retry
                WHERE job=? AND expected_revision=? AND mode IN ('m3u','xtream_refresh','registered') AND expires>?""",
                (job,revision,int(time.time()))).fetchone()
        if not row:return None,None,None
        try:
            source=self.vault.open(row['source'],'retry:'+owner+':'+job)
            url=source
            if source.startswith('{'):
                request=json.loads(source)
                if request.get('type')=='provider':
                    # Login por provedor registrado também reimporta pelo
                    # painel; worker refiltra as DNS ativas do escopo.
                    urls=request.get('urls')
                    if not urls or not isinstance(urls[0],str):return None,None,None
                    url=urls[0]+'/get.php?'+provider_query(dict(request['auth'],type='m3u_plus',
                                                            output=request.get('output','mpegts')))
                elif (active is None or active['mode']!='xtream' or set(request)!={'type','revision','url'}
                        or request['type']!='xtream-refresh' or request['revision']!=revision):
                    return None,None,None
                else:
                    url=request['url']
            validate_url(url)
            host=SyncTransport._scope(url)
        except (ValueError,UnicodeError):
            return None,None,None
        cooldown=db.execute('SELECT cooldown_until FROM catalog_host_cooldown WHERE host=?',(host,)).fetchone()
        wait=db.execute('SELECT cooldown_until FROM catalog_import_wait WHERE job=?',(job,)).fetchone()
        deadline=max(row['not_before'],wait[0] if wait else 0,cooldown[0] if cooldown else 0)
        return source,url,max(0,math.ceil(deadline-time.time()))

    def import_host_cooldown(self,url):
        validate_url(url)
        with self.store.connect() as db:
            row=db.execute('SELECT cooldown_until FROM catalog_host_cooldown WHERE host=?',
                           (SyncTransport._scope(url),)).fetchone()
        return max(0,math.ceil(row[0]-time.time())) if row else 0

    def _panel_failure(self,db,owner):
        job=self._latest_job(db,owner)
        if not job or job['state']!='failed':return {}
        source,_,delay=self._panel_retry_data(db,owner,job['id'])
        if delay is None:
            wait=db.execute('SELECT cooldown_until FROM catalog_import_wait WHERE job=?',(job['id'],)).fetchone()
            delay=max(0,math.ceil(wait[0]-time.time())) if wait else 0
        fields=self._failure_fields(db,job['id'])
        if not fields:
            fields={'failure_code':'import_failed','failure_stage':None,
                    'failure_http_status':None,'received_counts':None,
                    'previous_counts':_normalize_counts(self._previous_counts(db,owner)),
                    'failure_attempts':[],'can_confirm_shrink':False,
                    'failure_reason':_failure_reason('import_failed')}
        fields['can_confirm_shrink']=bool(fields['can_confirm_shrink'] and source)
        return dict(state='failed',retry_after_seconds=delay,
                    retry_job_id=job['id'] if source else None,**fields)

    def retry_panel_import(self,db,device,owner,job,*,authorize_source,confirm_shrink=False):
        # The panel holds the license transaction, with catalog attached as
        # media. Membership, password and reseller DNS scope are rechecked.
        if not db.in_transaction or self._removed_owner(db,owner) and owner!=device:
            raise ValueError('Lista excluída')
        if owner!=device and not db.execute('SELECT 1 FROM device_playlists WHERE id=? AND device=?',(owner,device)).fetchone():
            raise ValueError('Lista não vinculada ao cliente')
        latest=self._latest_job(db,owner)
        if not latest or latest['id']!=job or latest['state']!='failed':
            raise ValueError('A lista mudou; atualize a tela')
        if confirm_shrink:
            fields=self._failure_fields(db,job)
            if not fields.get('can_confirm_shrink'):
                raise ValueError('Esta falha não aceita importar mesmo assim')
        source,url,delay=self._panel_retry_data(db,owner,job)
        if not source:raise ValueError('Importação não disponível para tentar novamente')
        if delay:return None,delay
        authorize_source(url)
        if db.execute("""SELECT 1 FROM import_jobs WHERE state IN ('queued','running') AND
            (owner=? OR owner IN (SELECT id FROM device_playlists WHERE device=?))""",(device,device)).fetchone():
            raise ValueError('Já existe uma importação para este cliente')
        if _queue_full(db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]):
            raise ValueError('Fila cheia; aguarde as importações atuais')
        activation=db.execute('SELECT deletion_revision FROM catalog_activation_jobs WHERE job=?',(job,)).fetchone()
        readd=db.execute('SELECT deletion_revision FROM catalog_readd_jobs WHERE job=?',(job,)).fetchone()
        if self._removed_owner(db,owner) and not activation and not readd:raise ValueError('Lista excluída')
        ident=uuid.uuid4().hex;now=int(time.time())
        db.execute("""INSERT INTO import_jobs(id,owner,source,state,created,updated)
                      VALUES (?,?,?,'queued',?,?)""",(ident,owner,self.vault.seal(source,'job:'+owner+':'+ident),now,now))
        if activation:
            self.require_primary_deletion_revision(db,device,activation['deletion_revision'])
            intent=db.execute('SELECT payload FROM catalog_activation_intents WHERE job=?',(job,)).fetchone()
            if not intent:raise ValueError('Ativação não disponível para tentar novamente')
            payload=self.vault.open(intent['payload'],'activation:'+job)
            db.execute('UPDATE catalog_activation_intents SET job=?,payload=? WHERE job=?',
                (ident,self.vault.seal(payload,'activation:'+ident),job))
            db.execute('UPDATE panel_activation_receipts SET job=? WHERE job=?',(ident,job))
            db.execute('UPDATE catalog_activation_jobs SET job=? WHERE job=?',(ident,job))
        if readd:db.execute('UPDATE catalog_readd_jobs SET job=? WHERE job=?',(ident,job))
        if confirm_shrink:db.execute('INSERT INTO catalog_import_accept_shrink VALUES (?)',(ident,))
        db.execute('DELETE FROM catalog_panel_retry WHERE owner=?',(owner,))
        db.execute('DELETE FROM catalog_import_retry WHERE job=?',(job,))
        db.execute('INSERT INTO catalog_storage_backoff SELECT ?,attempts,0 FROM catalog_storage_backoff WHERE job=?',(ident,job))
        db.execute('INSERT INTO catalog_import_refresh SELECT ?,revision FROM catalog_import_refresh WHERE job=?',(ident,job))
        db.execute('UPDATE android_pending_playlist_apply SET job=? WHERE job=?',(ident,job))
        return {'id':ident,'playlist':owner,'state':'queued'},0

    def retry_managed_import(self,owner,job):
        """Resume an authorized active-device sync from its sealed request."""
        return self._retry_import(owner,job,allow_managed=True)

    def _retry_import(self,owner,job,*,authorize_source=None,allow_managed=False):
        with self.store.connect() as db:
            db.execute('BEGIN')
            active=self._active(db,owner); revision=active['id'] if active else ''
            remembered=self._retry_target(db,owner,job,revision)
        if not remembered or (remembered['mode']!='m3u' and not allow_managed):
            raise ValueError('Importação não disponível para tentar novamente')
        source=self.vault.open(remembered['source'],'retry:'+owner+':'+job)
        if remembered['mode']=='m3u':
            validate_url(source)
            if authorize_source:authorize_source(source)
        else:
            kind={'registered':'provider','xtream_refresh':'xtream-refresh'}.get(remembered['mode'])
            # The worker rechecks current registration or revision, just as
            # for a brand-new request. Only the sealed internal data is used.
            if not kind or json.loads(source).get('type')!=kind:
                raise ValueError('Origem inválida para tentar novamente')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active=self._active(db,owner)
            current=self._retry_target(db,owner,job,revision)
            if (active['id'] if active else '')!=revision or not current or current['source']!=remembered['source'] or current['mode']!=remembered['mode']:
                raise ValueError('Lista alterada; tente novamente')
            if _queue_full(db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]):
                raise ValueError('Fila cheia; aguarde as importações atuais')
            ident=uuid.uuid4().hex;now=int(time.time())
            db.execute("""INSERT INTO import_jobs(id,owner,source,state,created,updated)
                          VALUES (?,?,?,'queued',?,?)""",
                       (ident,owner,self.vault.seal(source,'job:'+owner+':'+ident),now,now))
            db.execute('DELETE FROM catalog_import_retry WHERE job=?',(job,))
            db.execute('''INSERT INTO catalog_storage_backoff SELECT ?,CASE WHEN ? OR attempts>=? THEN 0 ELSE attempts END,0
                          FROM catalog_storage_backoff WHERE job=?''',(ident,current['recovered'],len(STORAGE_RETRY_DELAYS),job))
            db.execute('INSERT INTO catalog_import_refresh SELECT ?,revision FROM catalog_import_refresh WHERE job=?',(ident,job))
            db.execute('UPDATE android_pending_playlist_apply SET job=? WHERE job=?',(ident,job))
        self.wake.set()
        return {'id':ident,'owner':owner,'state':'queued'}

    def _remember_source(self,db,job,revision,source):
        followers=db.execute("SELECT id FROM import_jobs WHERE state='queued' AND owner<>? LIMIT ?",
                             (job['owner'],MAX_QUEUED)).fetchall()
        if not followers:return
        db.execute("INSERT INTO catalog_recent_sources VALUES (?,?,?)",
                   (job['id'],revision,self.vault.seal(source,'reuse:'+job['id'])))
        db.executemany("INSERT INTO catalog_recent_source_followers VALUES (?,?)",
                       [(job['id'],row['id']) for row in followers])

    def _recent_exact_source(self,db,job,source):
        # Compare the exact already-authorized URL (including credentials)
        # after opening recently sealed references, not a host or URL prefix.
        # A small overlap window collapses repeated panel saves but can never
        # make an explicit refresh read another origin or old revision.
        rows=db.execute("""SELECT j.id,j.owner,s.revision,s.source
            FROM catalog_recent_source_followers f JOIN catalog_recent_sources s ON s.job=f.donor
            JOIN import_jobs j ON j.id=s.job
            WHERE f.follower=? AND j.state='ready' AND j.updated>=? AND j.owner<>?
            ORDER BY j.updated DESC LIMIT 20""",(job['id'],int(time.time())-SOURCE_REUSE_SECONDS,job['owner'])).fetchall()
        for row in rows:
            try:saved=self.vault.open(row['source'],'reuse:'+row['id'])
            except ValueError:continue
            if saved!=source:continue
            active=self._active(db,row['owner'])
            if active and active['id']==row['revision']:
                if active['mode']=='xtream' and not db.execute(
                    'SELECT 1 FROM xtream_sync_meta WHERE owner=? AND revision=?',(row['owner'],row['revision'])).fetchone():continue
                return row,active
        return None,None

    def _reuse_source(self,job,source):
        with self.store.connect() as db:
            db.execute('BEGIN')
            donor,active=self._recent_exact_source(db,job,source)
        if donor is None:return False
        owner=job['owner']
        # Separate staged identifier: a canceled clone can still fall back to
        # the independent authorized ingest without colliding with its row.
        revision=import_revision(owner,source,uuid.uuid4().hex)
        def ready(db,count,counts=None):
            self._apply_published_playlist(db,job)
            self._publish_activation_intent(db,job)
            self._write_import_progress(db,job['id'],'ready',published_revision=revision,counts=counts)
            db.execute("UPDATE import_jobs SET state='ready',source='',count=?,message='',updated=? WHERE id=?",
                       (count,int(time.time()),job['id']))
        if active['mode']=='m3u':
            def publish(db,count):
                self.check_space(db=db)
                db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
                db.execute('DELETE FROM catalog_direct_epg WHERE owner=?',(owner,))
                db.execute('DELETE FROM direct_views WHERE owner=?',(owner,))
                delete_snapshot(db,owner)
                db.execute("""INSERT INTO m3u_refresh_sources VALUES (?,?,?) ON CONFLICT(owner)
                    DO UPDATE SET revision=excluded.revision,source=excluded.source""",
                    (owner,revision,self.vault.seal(source,'m3u:'+owner+':'+revision)))
                # Re-seal the donor guide with the new owner and revision.
                guide=db.execute('SELECT e.source FROM catalog_epg_sources e JOIN catalog_versions v ON v.storage_id=e.version WHERE v.owner=? AND v.id=?',
                    (donor['owner'],donor['revision'])).fetchone()
                if guide:
                    raw=self.vault.open(guide[0],'epg:'+donor['owner']+':'+donor['revision'])
                    target=self.store._active(db,owner)
                    db.execute('INSERT INTO catalog_epg_sources VALUES (?,?)',(target['storage_id'],self.vault.seal(raw,'epg:'+owner+':'+revision)))
                ready(db,count)
            try:
                self.store.clone_published(donor['owner'],donor['revision'],owner,revision,
                    stage_guard=lambda db:self._require_storage_stage(db,job),progress=lambda _:self.check_space(),
                    before_publish=lambda db:self._attach_activation(db,job),publish_hook=publish)
            except CatalogReuseUnavailable:return False
        else:
            direct=source_from_m3u(source)
            if direct is None:return False
            with self.store.connect() as db:
                self._attach_activation(db,job)
                db.execute('BEGIN IMMEDIATE')
                self._require_running_import(db,job)
                fresh=self._active(db,donor['owner'])
                if not fresh or fresh['id']!=donor['revision']:return False
                metadata=db.execute('SELECT summary FROM xtream_sync_meta WHERE owner=? AND revision=?',
                                    (donor['owner'],donor['revision'])).fetchone()
                if not metadata:return False
                db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(owner,))
                db.execute('DELETE FROM catalog_active WHERE owner=?',(owner,))
                db.execute('DELETE FROM m3u_refresh_sources WHERE owner=?',(owner,))
                db.execute('DELETE FROM direct_views WHERE owner=?',(owner,))
                delete_snapshot(db,owner)
                db.execute("""INSERT INTO direct_playlists VALUES (?,?,?) ON CONFLICT(owner)
                    DO UPDATE SET revision=excluded.revision,source=excluded.source""",
                    (owner,revision,self.vault.seal(json.dumps(direct),'direct:'+owner+':'+revision)))
                self._remember_direct_guide(db,owner,revision,source)
                for table,fields in (
                    ('xtream_sync_meta','digest,summary'),
                    ('xtream_sync_pages','action,params,payload'),
                    ('xtream_sync_live_categories','category,label,total'),
                    ('xtream_sync_live_chunks','category,first,payload')):
                    db.execute('INSERT INTO '+table+' SELECT ?,?,'+fields+' FROM '+table+' WHERE owner=? AND revision=?',
                               (owner,revision,donor['owner'],donor['revision']))
                index=db.execute('SELECT id FROM xtream_collections WHERE owner=? AND revision=?',
                                 (donor['owner'],donor['revision'])).fetchone()
                if index:copy_index(db,db,index[0],owner,revision,self.check_space)
                self.check_space(db=db)
                summary=json.loads(metadata['summary']); n=summary['counts']
                ready(db,summary['total'],dict(live=n['live'],movies=n['movie'],series=n['series'],
                                              categories=sum(map(len,summary['categories'].values()))))
        self.direct.invalidate(owner)
        self.xmltv.invalidate(owner,revision)
        self._invalidate_artwork(owner,revision)
        if self.worker:self.warm_playlist_guide(owner,revision)
        try:self.store.collect_inactive(max_batches=12,batch_size=1500)
        except (sqlite3.Error,OSError):pass  # the revision already committed
        return True

    def _prune_bootstrap(self):
        now=time.monotonic()
        if now<self._next_bootstrap_prune:return
        self._next_bootstrap_prune=now+SOURCE_REUSE_SECONDS
        cutoff=int(time.time())-SOURCE_REUSE_SECONDS
        try:
            with self.store.connect() as db:
                db.execute('PRAGMA busy_timeout=300')
                db.execute('PRAGMA secure_delete=FAST')
                db.execute("DELETE FROM catalog_recent_sources WHERE job IN (SELECT r.job FROM catalog_recent_sources r "
                           "JOIN import_jobs j ON j.id=r.job WHERE j.updated<? LIMIT 64)",(cutoff,))
                db.execute("DELETE FROM catalog_import_bootstrap WHERE job IN "
                           "(SELECT b.job FROM catalog_import_bootstrap b JOIN import_jobs j ON j.id=b.job "
                           "WHERE j.state NOT IN ('queued','running') AND j.updated<? LIMIT 64)",(cutoff,))
        except (sqlite3.Error,OSError):pass  # advisory state retains time/authorization gates

    def _require_storage_stage(self,db,job):
        self._require_running_import(db,job)
        self.check_space(db=db)

    def _require_running_import(self,db,job):
        if self._removed_owner(db,job['owner']):
            activation=db.execute('SELECT deletion_revision FROM catalog_activation_jobs WHERE job=?',(job['id'],)).fetchone()
            if activation is None:
                activation=db.execute('SELECT deletion_revision FROM catalog_readd_jobs WHERE job=?',(job['id'],)).fetchone()
            if activation is None:raise ValueError('Lista alterada; importação cancelada')
            self.require_primary_deletion_revision(db,job['owner'],activation['deletion_revision'])

    def _publish_readd(self,db,job):
        row=db.execute('SELECT deletion_revision FROM catalog_readd_jobs WHERE job=?',(job['id'],)).fetchone()
        if not row:return
        self.require_primary_deletion_revision(db,job['owner'],row['deletion_revision'])
        db.execute('DELETE FROM removed_primary WHERE device=?',(job['owner'],))
        db.execute('DELETE FROM catalog_readd_jobs WHERE job=?',(job['id'],))
        db.execute("""INSERT INTO device_playlist_choice VALUES(?,?)
            ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(job['owner'],job['owner']))
        if not db.execute("SELECT 1 FROM import_jobs WHERE id=? AND owner=? AND state='running'",(job['id'],job['owner'])).fetchone():
            raise ValueError('Lista alterada; importação cancelada')

    @staticmethod
    def _shrink_rejected(previous,new):
        """Refresh vazio/encolhido não apaga catálogo bom publicado."""
        if not previous:
            return False
        prev_total=sum(previous.values());new_total=sum(new.values())
        if prev_total>=50 and (new_total==0 or new_total*2<prev_total):
            return True
        return any(count>=50 and new.get(kind,0)*5<count for kind,count in previous.items())
    def _previous_counts(self,db,owner):
        row=db.execute("""SELECT s.summary FROM xtream_sync_meta s
            JOIN direct_playlists d ON d.owner=s.owner AND d.revision=s.revision
            WHERE s.owner=?""",(owner,)).fetchone()
        if row:
            try:
                counts=json.loads(row[0]).get('counts') or {}
                return {kind:int(counts.get(kind,0)) for kind in ('live','movie','series')}
            except (ValueError,TypeError):
                return None
        active=self.store._active(db,owner)
        if not active:
            return None
        counts={kind:0 for kind in ('live','movie','series')}
        for row in db.execute('SELECT kind,SUM(count) AS n FROM catalog_groups WHERE version=? GROUP BY kind',
                              (active['storage_id'],)):
            if row['kind'] in counts:
                counts[row['kind']]=int(row['n'] or 0)
        return counts
    def _refresh_failover_source(self,owner,source,transport):
        """Anti-queda do refresh: DNS escolhida caiu/desativou, outra ativa
        da MESMA revenda assume com a credencial salva só no servidor.

        ``refresh_provider_urls(device, base_atual)`` (servidor) só devolve
        candidatas se a base atual está cadastrada na revenda dona do
        aparelho; lista explícita estranha ao cadastro não vaza credencial
        para DNS de revenda. Atual ativa vai primeiro (sem flap: só troca
        se ela não aceitar). 429 para sem tentar a próxima. Sem candidatas
        ou com uma só igual à atual, o caminho antigo segue intacto.
        Retorna (source, matched); matched='' = sem sonda nova.
        """
        if not self.refresh_provider_urls:return source,''
        saved=source_from_m3u(source)
        if not saved:return source,''
        try:
            candidates=self.refresh_provider_urls(owner.split(':',1)[0],saved['base'])
        except Exception:
            return source,''
        urls=[]
        for candidate in candidates or []:
            try:candidate=base_url(candidate)
            except (ValueError,TypeError):continue
            if candidate not in urls:urls.append(candidate)
        if not urls or urls==[saved['base']]:return source,''
        request={'auth':saved['auth'],'urls':urls,'output':saved['output']}
        if transport is None:
            chosen,matched=resolve(request,self.opener)
            return chosen,matched
        def stop_resolution(error):
            return isinstance(error,SyncRateLimit) or is_catalog_storage_pressure(error)
        @contextlib.contextmanager
        def probe(url):
            with transport.open(url,route='xtream_auth',timeout=catalog_timeout(),
                                seconds=max(60,catalog_timeout())) as stream:
                yield stream
        chosen,matched=resolve(request,probe,stop_on=stop_resolution)
        return chosen,matched

    def process_one(self):
        # One import at a time per service. Single-process worker is required.
        if not self.guard.acquire(blocking=False):return False
        try:
            cancelled=threading.Event()
            self._prune_bootstrap()
            self._flush_storage_failures()
            job=None
            previous_revision=None
            previous_counts=None
            try:
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    with self._storage_lock:deferred=tuple(self._volatile_storage)
                    sql="SELECT * FROM import_jobs WHERE state='queued'"
                    if deferred:sql+=' AND id NOT IN ('+','.join('?' for _ in deferred)+')'
                    job=db.execute(sql+" ORDER BY created,id LIMIT 1",deferred).fetchone()
                    if not job:return False
                    with self._storage_lock:self._active_import=(job['owner'],cancelled,job['id'])
                    previous=self._active(db,job['owner'])
                    previous_revision=previous['id'] if previous else ''
                    previous_counts=self._previous_counts(db,job['owner']) if previous else None
                    accept_shrink=bool(db.execute('SELECT 1 FROM catalog_import_accept_shrink WHERE job=?',
                                                  (job['id'],)).fetchone())
                    db.execute("UPDATE import_jobs SET state='running',updated=? WHERE id=?",(int(time.time()),job['id']))
                    self._write_import_progress(db,job['id'],'connecting')
                    db.execute('DELETE FROM catalog_import_retry WHERE expires<=?',(int(time.time()),))
                    db.execute('DELETE FROM catalog_panel_retry WHERE owner=?',(job['owner'],))
                    db.execute('''DELETE FROM catalog_import_retry
                        WHERE job IN (SELECT id FROM import_jobs WHERE owner=?)''',(job['owner'],))
            except Exception as error:
                if job is None or previous_revision is None or not is_catalog_storage_pressure(error):raise
                log_import_failure('staging',error,'storage')
                self._record_storage_failure(job,previous_revision,None,error=error)
                return True
            started=time.monotonic()
            import_timings={}
            xtream_transport=None
            failed_stage=None
            diagnostic_stage='validate'
            indexed_revision=None
            observed=None
            retry_source=None
            panel_source=None
            retry_request=None
            counters=None
            attempts=[]
            partial_staged=None
            direct_config=None
            staged=None
            last_diagnostic=started
            def diagnostic_progress(phase,count=0):
                # Avoid high-volume per-item logs but make long imports
                # observable even when nobody can query the private status API.
                nonlocal last_diagnostic
                now=time.monotonic()
                if now-last_diagnostic<10:return
                last_diagnostic=now
                with contextlib.suppress(Exception):
                    print(json.dumps(dict(event='catalog_sync_progress',level='info',
                        phase=phase,items=count,wire_bytes=observed.received if observed else 0,
                        elapsed_ms=round((now-started)*1000)),separators=(',',':')),flush=True)
            def sync_wait(until):
                # Keep the current phase/counts in the progress row. Pollers see
                # the persisted wait as an overlay until this request resumes.
                with self.store.connect() as db:
                    if until is None:
                        db.execute('DELETE FROM catalog_import_wait WHERE job=?',(job['id'],))
                    else:
                        db.execute('BEGIN IMMEDIATE')
                        self._require_running_import(db,job)
                        db.execute('INSERT OR REPLACE INTO catalog_import_wait VALUES (?,?)',(job['id'],until))

            def sync_transport(opener, *, public_redirects=False):
                if opener is open_catalog:
                    def provider_status(status,value):
                        raise ProviderCatalogHTTP(status,value)
                    def source_opener(url, **kwargs):
                        if urlsplit(url).path=='/player_api.php':
                            kwargs.setdefault('on_status',provider_status)
                            kwargs.setdefault('timeout',catalog_timeout())
                            kwargs.setdefault('seconds',budget('SYNC_SECONDS'))
                            kwargs.setdefault('follow_m3u_redirects',True)
                        return open_catalog(url,accept_compression=True,allow_public_redirects=public_redirects,
                                            sync_redirect_pause=sync_request_gap(),**kwargs)
                    source_opener.supports_redirect_guard=True
                else:
                    def source_opener(url, **_kwargs):
                        return opener(url)
                return SyncTransport(self.store.connect,source_opener,
                                     on_wait=sync_wait,cancelled=lambda:cancelled.is_set() or self.stop.is_set())

            def report(phase='ingesting'):
                nonlocal diagnostic_stage
                diagnostic_stage=phase
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    self._require_running_import(db,job)
                    self._write_import_progress(db,job['id'],phase,
                        observed.received if observed else 0,observed.total if observed else None,counts=counters)
                diagnostic_progress(phase,counters.get('total',0) if counters else 0)
            def progress(count,staged_counts):
                nonlocal counters
                self.check_space()
                counters=staged_counts
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    self._require_running_import(db,job)
                    db.execute("UPDATE import_jobs SET count=?,updated=? WHERE id=?",(count,int(time.time()),job['id']))
                    self._write_import_progress(db,job['id'],'ingesting',observed.received,observed.total,counts=counters)
                diagnostic_progress('ingesting',count)
            try:
                self.check_space_before_import()
                transport=sync_transport(self.opener) if self.complete_xtream else None
                source=self.vault.open(job['source'],'job:'+job['owner']+':'+job['id']); matched='';migration=None;refresh_base=None
                explicit_m3u=not source.startswith('{')
                if not explicit_m3u:
                    request=json.loads(source)
                    if request.get('type')=='xtream-refresh':
                        refresh_base=request['revision']
                        if refresh_base!=previous_revision:raise ValueError('Lista alterada')
                        panel_source=source  # sealed refresh intent, not a new M3U activation
                        source=request['url']
                    elif request.get('type')=='migration':
                        migration=request
                        self.verify_migration(job['owner'],migration)
                        source=migration['url']
                        panel_source=source
                        # Validação antes de importar qualquer item: o
                        # destino precisa aceitar o mesmo usuário/senha.
                        # Se recusar, o job falha aqui e a lista atual
                        # (DNS antigo) segue publicada, sem troca parcial.
                        diagnostic_stage='validating'
                        report('validating')
                        self.validate_migration_destination(
                            {'source':source,'destination':migration['destination']})
                        self.verify_migration(job['owner'],migration)
                    elif request.get('type')!='provider':raise ValueError('Origem inválida')
                    elif 'group' in request:
                        if not self.scoped_provider_urls:raise ValueError('Provedor indisponível')
                        # Refiltrar pelas ainda ativas, na ordem ATUAL do
                        # painel; DNS digitada (preferred) ainda ativa vai
                        # primeiro. Desativada/removida nunca recebe
                        # credencial, mesmo enfileirada quando estava ativa.
                        current=self.scoped_provider_urls(job['owner'].split(':',1)[0],request['group'])
                        queued=set(request['urls'])
                        request['urls']=[u for u in current if u in queued]
                        preferred=request.get('preferred')
                        if preferred in request['urls']:
                            request['urls']=[preferred]+[u for u in request['urls'] if u!=preferred]
                    elif request.get('free_trial'):
                        # Lista própria do teste: só o servidor validado que o
                        # usuário digitou, nunca DNS de revenda/administrador.
                        from provider_registry import base_url as _base_url
                        request['urls']=[_base_url(u) for u in request['urls'][:1]]
                    else:
                        queued=set(request['urls'])
                        request['urls']=[s['url'] for s in self.provider.config()['servers']
                                         if s['enabled'] and s['url'] in queued]
                    if migration is None and refresh_base is None:
                        retry_request=dict(request)
                        if transport is None:
                            source,matched=resolve(request,self.opener)
                        else:
                            def stop_resolution(error):
                                return isinstance(error,SyncRateLimit) or is_catalog_storage_pressure(error)
                            @contextlib.contextmanager
                            def authorized_probe(url):
                                nonlocal retry_request
                                try:
                                    with transport.open(url,route='xtream_auth',timeout=catalog_timeout(),seconds=max(60,catalog_timeout())) as stream:
                                        yield stream
                                except Exception as error:
                                    if stop_resolution(error):
                                        base=url.split('/player_api.php?',1)[0]
                                        if base in request['urls']:
                                            retry_request=dict(request,urls=[base])
                                    raise
                            source,matched=resolve(request,authorized_probe,stop_on=stop_resolution)
                            retry_request=dict(request,urls=[matched])
                    if refresh_base is not None:
                        # Publicação continua atômica sobre a revisão
                        # anterior: parcial nunca troca, conta/perfis/
                        # progresso (chaveados no aparelho) não mudam; só
                        # a base salva passa a ser a DNS que aceitou.
                        source,matched=self._refresh_failover_source(
                            job['owner'],source,transport)
                validate_url(source)
                if explicit_m3u:
                    panel_source=source
                    if self.complete_xtream:transport=sync_transport(self.opener,public_redirects=True)
                diagnostic_stage='fetch'
                if explicit_m3u:
                    with self.store.connect() as db:
                        hinted=db.execute('SELECT 1 FROM catalog_import_refresh WHERE job=?',(job['id'],)).fetchone()
                    if not hinted and self._reuse_source(job,source):
                        with contextlib.suppress(Exception):
                            with self.store.connect() as db:
                                row=db.execute("SELECT count FROM import_jobs WHERE id=? AND state='ready'",(job['id'],)).fetchone()
                            if row:log_import_complete('reuse',row[0],started,job['created'])
                        return True
                direct=source_from_m3u(source)
                revision=import_revision(job['owner'],source,job['id'])
                art_context='bootstrap-art:'+job['owner']+':'+job['id']+':'+revision
                fold=_BootstrapFold(source,lambda value:self.vault.seal(value,art_context))
                last_emit=[0.0,False]
                def preview(kind,name,group,logo):
                    before=len(fold.items[kind])
                    accepted=fold.add(kind,name,group,logo)
                    # Once the bounded preview rail is populated, keep reading
                    # the entire list without rewriting the same artwork over
                    # and over. Real progress is already published per batch.
                    if accepted is True:
                        now=time.monotonic()
                        if not last_emit[1] or before in (0,5,11,23) or now-last_emit[0]>=.75:
                            self._write_bootstrap(job,revision,fold)
                            last_emit[:]=[now,True]
                    return 'full' if len(fold.items.get(kind,[]))>=BOOTSTRAP_FOLD else accepted
                if explicit_m3u and (direct is None or self.complete_xtream):retry_source=source
                # Fallback M3U vale para qualquer get.php já autorizado:
                # URL explícita, provedor registrado ou refresh Xtream.
                m3u_fallback=direct is not None and urlsplit(source).path=='/get.php'
                configured_m3u_fallback=m3u_fallback
                direct_config=direct
                if direct is not None:
                    revision=import_revision(job['owner'],source,job['id'])
                    staged=None
                    if self.complete_xtream:
                        self.check_space()
                        prioritize_home=not previous_revision
                        stages=('indexing_movies','indexing_series','indexing_live') if prioritize_home else ('indexing_live','indexing_movies','indexing_series')
                        phase_index=[0]
                        diagnostic_stage='xtream_auth'
                        report('xtream_auth')
                        def xtream_progress(count):
                            self.check_space()
                            phase_index[0]+=1
                            with self.store.connect() as db:
                                db.execute('BEGIN IMMEDIATE')
                                self._require_running_import(db,job)
                                db.execute('UPDATE import_jobs SET count=?,updated=? WHERE id=?',(count,int(time.time()),job['id']))
                                self._write_import_progress(db,job['id'],stages[phase_index[0]] if phase_index[0]<len(stages) else 'finalizing',counts=counters)
                        last_batch=[0.0]
                        def xtream_batch(count):
                            diagnostic_progress(stages[min(phase_index[0],len(stages)-1)],count)
                            now=time.monotonic()
                            if now-last_batch[0]<.75:return
                            last_batch[0]=now
                            with self.store.connect() as db:
                                db.execute('BEGIN IMMEDIATE')
                                self._require_running_import(db,job)
                                db.execute('UPDATE import_jobs SET count=?,updated=? WHERE id=?',(count,int(time.time()),job['id']))
                                self._write_import_progress(db,job['id'],stages[min(phase_index[0],len(stages)-1)],counts=counters)
                        def xtream_counts(new_counts):
                            nonlocal counters
                            counters=new_counts
                            fold.counts.update({key:new_counts[key] for key in fold.counts if key in new_counts})
                            if any(fold.items.values()):self._write_bootstrap(job,revision,fold)
                        def xtream_stage(phase):
                            # Etapa real no painel: autenticação, categorias
                            # de cada tipo e indexação de cada tipo, na ordem
                            # em que o provedor responde — nunca inventada.
                            nonlocal diagnostic_stage
                            diagnostic_stage=phase
                            panel_phase={'xtream_live':'indexing_live','xtream_movie':'indexing_movies',
                                         'xtream_series':'indexing_series'}.get(phase,phase)
                            if panel_phase in stages:
                                phase_index[0]=stages.index(panel_phase)
                            with self.store.connect() as db:
                                db.execute('BEGIN IMMEDIATE')
                                self._require_running_import(db,job)
                                self._write_import_progress(db,job['id'],panel_phase,counts=counters)
                            diagnostic_progress(panel_phase,counters.get('total',0) if counters else 0)
                        xtream_transport=transport if self.opener is self.direct.opener else sync_transport(self.direct.opener,public_redirects=explicit_m3u)
                        def guard_index(db):
                            self._require_running_import(db,job)
                            self.check_space(db=db)
                        indexed_revision=revision
                        try:
                            with self.store.connect() as db:
                                staged=self.xtream_preparer.prepare(self.direct,direct,progress=xtream_progress,
                                    detail_progress=xtream_counts,batch_progress=xtream_batch,transport=xtream_transport,
                                    fallback_on_rate_limit=explicit_m3u,auth_verified=bool(matched),preview_progress=preview,
                                    db=db,owner=job['owner'],revision=revision,guard=guard_index,prioritize_home=prioritize_home,allow_m3u_fast_path=explicit_m3u,
                                    # Snapshot atômico: parcial nunca troca
                                    # uma revisão completa anterior. Sem
                                    # anterior, parcial publica (melhor que
                                    # nada na primeira sincronização) e a
                                    # próxima completa substitui.
                                    partial_ok=not previous_revision,
                                    stage_progress=xtream_stage)
                            attempts.extend(_attempt_of(e) for e in staged.partial_errors)
                            if staged.total==0 and not staged.partial_errors:
                                raise CatalogSyncError('incomplete',diagnostic='empty_catalog',
                                    stage='xtream_items',counts=dict(staged.counts))
                            if not accept_shrink and self._shrink_rejected(previous_counts,staged.counts):
                                raise CatalogSyncError('incomplete',diagnostic='catalog_shrink',
                                    stage='validating',counts=dict(staged.counts))
                            if staged.partial_errors and m3u_fallback:
                                # Auth+itens ficam guardados: M3U completa
                                # tenta primeiro; se falhar, parcial só
                                # publica sem revisão anterior completa.
                                partial_staged=staged
                                with self.store.connect() as db:
                                    db.execute('BEGIN IMMEDIATE')
                                    self._require_running_import(db,job)
                                    db.execute("UPDATE import_jobs SET count=0,updated=? WHERE id=?",
                                               (int(time.time()),job['id']))
                                    self._write_import_progress(db,job['id'],'connecting')
                                direct=None
                                counters=None
                                fold.reset()
                                self._write_bootstrap(job,revision,fold)
                        except Exception as limited:
                            # Fallback por etapa: auth/categorias/itens
                            # 401/403/404/5xx/timeout/conexão/capacidade/
                            # incompleto/vazio/shrink tentam o get.php já
                            # autorizado. 429 só após cooldown (allow_m3u);
                            # cancelado/storage nunca viram outra rota.
                            code=self._import_error_code(limited)
                            if (not m3u_fallback or cancelled.is_set()
                                    or is_catalog_storage_pressure(limited)
                                    or getattr(limited,'diagnostic',None) in ('superseded','host_busy')
                                    or code=='upstream_429' and not getattr(limited,'allow_m3u',False)
                                    or code in ('storage','superseded','import_failed')
                                    or code=='catalog_capacity' and getattr(limited,'diagnostic',None) not in
                                        ('xtream_response_bytes','xtream_record_bytes','xtream_buffered_bytes','xtream_wire_bytes','xtream_bytes')):
                                raise
                            attempts.append(_attempt_of(limited,diagnostic_stage))
                            if getattr(limited,'diagnostic',None)!='m3u_stream_preferred':
                                log_import_failure(getattr(limited,'stage',None) or 'fetch',limited,code)
                            else:_LOG.info('catalog_sync route=m3u strategy=single_stream_expensive_categories')
                            if staged is not None and staged.total>0:
                                partial_staged=staged
                            with self.store.connect() as db:
                                db.execute('BEGIN IMMEDIATE')
                                self._require_running_import(db,job)
                                if partial_staged is None:
                                    discard_unpublished(db,job['owner'],indexed_revision)
                                db.execute("UPDATE import_jobs SET count=0,updated=? WHERE id=?",
                                           (int(time.time()),job['id']))
                                self._write_import_progress(db,job['id'],'connecting')
                            if partial_staged is None:indexed_revision=None
                            direct=None
                            counters=None
                            fold.reset()
                            self._write_bootstrap(job,revision,fold)
                    else:
                        try:
                            diagnostic_stage='xtream_auth'
                            self.direct.probe(direct)
                            for kind in ('live','movie','series'):
                                diagnostic_stage='xtream_'+kind+'_categories'
                                self.direct.categories(job['owner'],revision,direct,kind)
                        except Exception as limited:
                            code=self._import_error_code(limited)
                            if not m3u_fallback or code in ('storage','superseded','import_failed','upstream_429'):
                                raise
                            attempts.append(_attempt_of(limited,diagnostic_stage))
                            direct=None
                            counters=None
                            fold.reset()
                def publish_xtream():
                    nonlocal diagnostic_stage
                    if matched and 'group' in request and matched not in self.scoped_provider_urls(job['owner'].split(':',1)[0],request['group']):
                        raise ValueError('Autorização do provedor alterada')
                    if migration:
                        # Migração nunca publica catálogo parcial nem
                        # "sob demanda" sem contagem: ou o conteúdo inteiro
                        # do novo DNS entrou em staging, ou o DNS antigo
                        # continua valendo (rollback).
                        if (staged is None and self.complete_xtream) or \
                                (staged is not None and (staged.partial_errors or staged.total==0)):
                            raise CatalogSyncError('incomplete',diagnostic='empty_catalog',
                                stage='validating',
                                counts=dict(staged.counts) if staged else None)
                        self.verify_migration(job['owner'],migration)
                    diagnostic_stage='staging'
                    with self.store.connect() as db:
                        self._attach_activation(db,job)
                        db.execute('BEGIN IMMEDIATE')
                        self._require_running_import(db,job)
                        if migration:self.verify_migration(job['owner'],migration,db=db)
                        if refresh_base is not None:
                            current=self._active(db,job['owner'])
                            if not current or current['id']!=refresh_base:raise ValueError('Lista alterada')
                        db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(job['owner'],))
                        db.execute('DELETE FROM catalog_active WHERE owner=?',(job['owner'],))
                        db.execute('DELETE FROM m3u_refresh_sources WHERE owner=?',(job['owner'],))
                        db.execute('DELETE FROM direct_views WHERE owner=?',(job['owner'],))
                        db.execute('INSERT INTO direct_playlists VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,source=excluded.source',(job['owner'],revision,self.vault.seal(json.dumps(direct),'direct:'+job['owner']+':'+revision)))
                        self._remember_direct_guide(db,job['owner'],revision,source if explicit_m3u else None,previous=refresh_base)
                        self._apply_published_playlist(db,job)
                        self._publish_activation_intent(db,job)
                        self._publish_readd(db,job)
                        counts=None
                        if staged is not None:
                            save_snapshot(db,job['owner'],revision,staged)
                            self.check_space(db=db)
                            if explicit_m3u:self._remember_source(db,job,revision,source)
                            counts={'live':staged.counts['live'],'movies':staged.counts['movie'],
                                    'series':staged.counts['series'],
                                    'categories':sum(map(len,staged.category_counts.values()))}
                        else:delete_snapshot(db,job['owner'])
                        db.execute("UPDATE import_jobs SET state='ready',source='',count=?,message=?,updated=? WHERE id=?",
                                   (staged.total if staged else 0,
                                'Catálogo Xtream parcial publicado (etapa indisponível no provedor)' if staged is not None and staged.partial_errors
                                else 'Migração de DNS concluída: conteúdo reimportado do novo servidor' if migration
                                else 'Catálogo Xtream pronto' if staged else 'Xtream conectado; catálogo sob demanda',
                                int(time.time()),job['id']))
                        self._write_import_progress(db,job['id'],'ready',published_revision=revision,counts=counts)
                    self.direct.invalidate(job['owner'])
                    self.xmltv.invalidate(job['owner'],revision)
                    self._invalidate_artwork(job['owner'],revision)
                    if self.worker:self.warm_playlist_guide(job['owner'],revision)
                    if staged is not None:
                        with contextlib.suppress(Exception):
                            wait=sum(x.waited for x in (transport,xtream_transport if xtream_transport is not transport else None) if x is not None)
                            log_import_complete('xtream',staged.total,started,job['created'],cooldown=wait)
                    try:self.store.collect_inactive(max_batches=12,batch_size=1500)
                    except Exception:pass  # Published revision is already committed; maintenance cannot mark it failed.
                    return True
                if direct is not None:
                    return publish_xtream()
                self.check_space()
                guide_sources=[]
                def publish_local(db):
                    self._require_running_import(db,job)
                    if migration:self.verify_migration(job['owner'],migration,db=db)
                    self.check_space(db=db)
                    owner=job['owner'];published=self.store._active(db,owner);revision=published['id']
                    if migration and not published['count']:
                        raise CatalogSyncError('incomplete',diagnostic='empty_catalog',
                            stage='validating',counts={'live':0,'movie':0,'series':0})
                    if previous_counts:
                        new_counts={kind:0 for kind in ('live','movie','series')}
                        for row in db.execute('SELECT kind,SUM(count) AS n FROM catalog_groups WHERE version=? GROUP BY kind',
                                              (published['storage_id'],)):
                            if row['kind'] in new_counts:
                                new_counts[row['kind']]=int(row['n'] or 0)
                        if not accept_shrink and self._shrink_rejected(previous_counts,new_counts):
                            raise CatalogSyncError('incomplete',diagnostic='catalog_shrink',
                                stage='validating',counts=new_counts)
                    valid=[]
                    for url in guide_sources:
                        try:validate_url(url)
                        except ValueError:continue
                        valid.append(url)
                    # Empty is also a real observed header, not a missing
                    # migration row; never refetch a list with no guide.
                    db.execute('INSERT INTO catalog_epg_sources VALUES (?,?)',
                        (published['storage_id'],self.vault.seal(json.dumps(valid),'epg:'+owner+':'+revision)))
                    db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
                    db.execute('DELETE FROM catalog_direct_epg WHERE owner=?',(owner,))
                    db.execute('DELETE FROM direct_views WHERE owner=?',(owner,))
                    delete_snapshot(db,owner)
                    db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,source=excluded.source',(owner,revision,self.vault.seal(source,'m3u:'+owner+':'+revision)))
                    self._apply_published_playlist(db,job)
                    self._publish_activation_intent(db,job)
                    self._publish_readd(db,job)
                    if explicit_m3u:self._remember_source(db,job,revision,source)
                    self._write_import_progress(db,job['id'],'ready',observed.received,observed.total,revision,counts=counters)
                    db.execute("UPDATE import_jobs SET state='ready',source='',count=?,message=?,updated=? WHERE id=?",
                               (published['count'],'Migração de DNS concluída: conteúdo reimportado do novo servidor' if migration else 'Servidor do provedor selecionado' if matched else '',int(time.time()),job['id']))
                diagnostic_stage='m3u_download'
                try:
                    if migration:self.verify_migration(job['owner'],migration)
                    before_connect=time.monotonic()
                    import_timings['strategy_ms']=round((before_connect-started)*1000)
                    if transport is not None:
                        incoming=transport.open(source,route='m3u_fallback' if configured_m3u_fallback else 'm3u',follow_m3u_redirects=True)
                    else:
                        incoming=self.opener(source,follow_m3u_redirects=True,allow_public_redirects=explicit_m3u) if self.opener is open_catalog else self.opener(source)
                    with incoming as stream:
                        import_timings['connect_ms']=round((time.monotonic()-before_connect)*1000)
                        diagnostic_stage='m3u_parse'
                        actual=getattr(stream,'source_url',None) or source
                        media_origin,media_port=validate_url(actual)
                        # Same-origin artwork is private, including the final origin
                        # after redirects. Keep refresh anchored at the original URL.
                        scope=media_origin.scheme+'://'+media_origin.hostname.lower()+':'+str(media_port)
                        observed=ImportProgressReader(stream,report,lambda:cancelled.is_set() or self.stop.is_set());report()
                        revision=import_revision(job['owner'],source,job['id'])
                        failed_stage=(job['owner'],revision)
                        result=self.store.import_stream(job['owner'],observed,scope=scope,publish_hook=publish_local,
                            source_url=actual,before_validate=lambda:report('validating'),detail_progress=progress,
                            revision=revision,stage_guard=lambda db:self._require_storage_stage(db,job),
                            before_publish=lambda db:self._attach_activation(db,job),
                            preview=lambda item:False if adult_metadata(item[-1]) else preview(item[1],item[-1].get('series_title') or item[3],item[2],item[5]),
                            epg_sources=guide_sources.extend,timings=import_timings)
                    self.direct.invalidate(job['owner'])
                    self.xmltv.invalidate(job['owner'],revision)
                    self._invalidate_artwork(job['owner'],revision)
                    if self.worker:self.warm_playlist_guide(job['owner'],revision)
                    with contextlib.suppress(Exception):
                        wait=sum(x.waited for x in (transport,xtream_transport if xtream_transport is not transport else None) if x is not None)
                        log_import_complete('m3u_fallback' if configured_m3u_fallback else 'm3u',
                            result['count'],started,job['created'],timings=import_timings,
                            wire_bytes=observed.received,cooldown=wait)
                    if indexed_revision:
                        with contextlib.suppress(sqlite3.Error,OSError),self.store.connect() as db:
                            discard_unpublished(db,job['owner'],indexed_revision)
                        indexed_revision=None
                except Exception as m3u_error:
                    if not getattr(m3u_error,'stage',None):m3u_error.stage=diagnostic_stage
                    if not hasattr(m3u_error,'counts') and counters:
                        m3u_error.counts=_normalize_counts(counters)
                    if partial_staged is not None and not previous_revision and not cancelled.is_set() \
                            and not is_catalog_storage_pressure(m3u_error):
                        attempts.append(_attempt_of(m3u_error,diagnostic_stage))
                        if accept_shrink or not self._shrink_rejected(previous_counts,partial_staged.counts):
                            # M3U falhou, mas auth+itens Xtream publicam.
                            staged=partial_staged;direct=direct_config
                            return publish_xtream()
                        raise CatalogSyncError('incomplete',diagnostic='catalog_shrink',
                            stage='validating',counts=dict(partial_staged.counts)) from None
                    if attempts:
                        m3u_error.attempts=attempts+[_attempt_of(m3u_error,diagnostic_stage)]
                    raise
            except Exception as error:
                if indexed_revision:
                    # Rollback never touches an active revision, even if the
                    # job was canceled while publishing. Preflight retries cleanup.
                    with contextlib.suppress(sqlite3.Error,OSError), self.store.connect() as db:
                        discard_unpublished(db,job['owner'],indexed_revision)
                canceled=False
                with contextlib.suppress(sqlite3.Error,OSError),self.store.connect() as cancel_db:
                    canceled=cancel_db.execute("SELECT 1 FROM catalog_import_errors e JOIN import_jobs j ON j.id=e.job WHERE e.job=? AND j.state='failed' AND e.code='superseded'",(job['id'],)).fetchone()
                if canceled:return True
                reason=self._import_error_code(error)
                if is_catalog_storage_pressure(error) or isinstance(error,sqlite3.Error):diagnostic_stage='staging'
                stage=getattr(error,'stage',None) or diagnostic_stage
                log_import_failure(stage,error,reason)
                if reason in QUOTA_MESSAGES:
                    self._record_storage_failure(job,previous_revision,failed_stage,reason,retry_request,error)
                    return True
                # Never persist raw exceptions, source URLs or credentials in public status.
                received=_normalize_counts(getattr(error,'counts',None)) or _normalize_counts(counters)
                if reason=='empty_catalog' and received is None:
                    received={'live':0,'movie':0,'series':0}
                error_attempts=getattr(error,'attempts',None) or attempts
                message=_failure_reason(reason,stage,getattr(error,'status',None),
                                        received,previous_counts,error_attempts)
                if isinstance(error,CatalogIntegrityError) and reason=='incomplete':
                    message+=(' Entradas: %d, válidas: %d, rejeitadas: %d.'
                              %(error.received,error.accepted,error.rejected))
                with self.store.connect() as db:
                    now=int(time.time())
                    changed=db.execute("UPDATE import_jobs SET state='failed',source='',message=?,updated=? WHERE id=? AND state='running'",(message,now,job['id'])).rowcount
                    code=reason
                    if changed:self._record_import_error(db,job['id'],code,error,stage,
                                                          received,previous_counts,error_attempts)
                    not_before=now
                    if changed and code=='upstream_429':
                        delay=getattr(error,'retry_after',0)
                        not_before=(math.ceil(error.until) if isinstance(error,SyncRateLimit)
                                    else now+min(86_400,max(5,delay if type(delay) is int else 0)))
                        if isinstance(error,SyncRateLimit):
                            db.execute('INSERT OR REPLACE INTO catalog_import_wait VALUES (?,?)',(job['id'],not_before))
                    mode='m3u'
                    if retry_request is not None and not retry_source:
                        mode='registered'
                        retry_source=json.dumps(retry_request,ensure_ascii=False)
                    if retry_request is not None and not panel_source:
                        panel_source=json.dumps(retry_request,ensure_ascii=False)
                    if changed and retry_source:
                        db.execute("""INSERT OR REPLACE INTO catalog_import_retry
                            (job,source,expected_revision,expires,not_before,mode) VALUES (?,?,?,?,?,?)""",
                            (job['id'],self.vault.seal(retry_source,'retry:'+job['owner']+':'+job['id']),previous_revision,
                             max(now,not_before)+M3U_RETRY_SECONDS,not_before,mode))
                    if changed and panel_source:
                        db.execute('INSERT OR REPLACE INTO catalog_panel_retry VALUES (?,?,?,?,?)',
                            (job['owner'],job['id'],self.vault.seal(panel_source,'retry:'+job['owner']+':'+job['id']),
                             previous_revision,not_before))
                    if code!='upstream_429' or not retry_source:
                        db.execute('DELETE FROM android_pending_playlist_apply WHERE job=?',(job['id'],))
            try:self.store.collect_inactive(max_batches=12,batch_size=1500)
            except Exception:pass  # Retry maintenance on the next import/startup.
            return True
        finally:
            with self._storage_lock:self._active_import=None
            self.guard.release()
    def start(self):
        if self.worker:return
        self.recover(cleanup=False)
        self._startup_prune_pending=True
        self.worker=threading.Thread(target=self._loop,daemon=True,name='catalog-import')
        self.worker.start()
    def _loop(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                if self.process_one():continue
                # Process explicit removals even when there is no import queued.
                if self.guard.acquire(blocking=False):
                    try:
                        # Same serialized maintenance path as ordinary imports.
                        # Retry a busy/partial orphan sweep on the next idle tick;
                        # do not hold up HTTP startup or resurrect deleted owners.
                        if self._startup_prune_pending:
                            pruned=self._prune_unreachable_xtream_snapshots(limit=8)
                            self._startup_prune_pending=pruned is None or pruned>=8
                        self.store.collect_inactive(max_batches=12,batch_size=1500)
                        if self._compact_deleted.is_set():
                            self._compact_deleted.clear()
                            try:more=self.store.compact_unused_catalog_pages()
                            except (sqlite3.Error,OSError):more=True
                            if more:self._compact_deleted.set()
                    finally:self.guard.release()
            except Exception as error:
                log_import_failure('staging',error,self._import_error_code(error))
            self.wake.wait(5)
    def close(self):
        self.stop.set();self.wake.set()
        if self.worker:self.worker.join(timeout=2)
        with self._guide_warm_lock:workers=list(self._guide_warming.values())
        for worker in workers:worker.join(timeout=.5)
        with self._auto_refresh_lock:refresh_workers=list(self._auto_refresh_pending.values())
        for worker in refresh_workers:worker.join(timeout=.5)
        self.xmltv.close()
