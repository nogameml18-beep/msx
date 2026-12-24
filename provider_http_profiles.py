"""Perfis legítimos de requisição HTTP para provedores Xtream/M3U.

Alguns painéis/WAF respondem HTTP 406 (Not Acceptable) para um conjunto
de cabeçalhos específico — tipicamente User-Agent de player desktop sem
Accept-Language, ou Accept incompatível com o que o painel negocia — e
200 para o mesmo pedido, com as mesmas credenciais, vindo de um app
IPTV Android comum. Este módulo só troca a *apresentação* da requisição
(UA/Accept/Accept-Language/Accept-Encoding/Connection coerentes entre
si, como clientes reais enviam); nunca altera credencial, URL, porta ou
contorna autenticação: a conta continua precisando ser aceita pelo
provedor em qualquer perfil.

Regras da cascata (aplicadas pelos clientes em catalog_jobs,
artwork_thumbs, tv_media_relay e server.download_catalog):
- 406: tenta o próximo perfil, na ordem fixa abaixo.
- 403: só cascata quando a resposta tem cara de WAF (HTML ou cabeçalhos
  de CDN/mod_security), nunca um 403 de autenticação (JSON/texto do
  painel) — não repetir credencial recusada com outra roupa.
- 429: nunca cascata (limite do provedor é respeitado, não contornado).
- O perfil que funcionou fica em memória por origem
  (scheme+host+porta, sem credencial) com TTL; todas as chamadas
  seguintes ao mesmo host (catálogo, EPG, capa, stream, login) começam
  por ele. Se ele voltar a dar 406/403-WAF, é invalidado e a cascata
  recomeça a partir dos demais.
- Cookies que o provedor setar ficam isolados por operação e origem.
  Não compartilhamos cookies de sessão entre clientes ou requisições.
"""
from collections import OrderedDict
from dataclasses import dataclass
import os
import re
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

_LANG = 'pt-BR,pt;q=0.9,en;q=0.8'


@dataclass(frozen=True)
class Profile:
    name: str
    user_agent: str
    accept: str
    accept_language: str
    accept_encoding: str
    connection: str


# Ordem fixa da cascata. 'atual' não está aqui: é o cabeçalho que cada
# cliente já enviava (VLC no catálogo, Chrome nas capas, WhoVision-Media
# no relay...), preservado como primeiro perfil para não mudar o
# comportamento dos provedores que já funcionam.
CASCADE = (
    Profile('okhttp-iptv', 'okhttp/4.12.0', '*/*', _LANG, 'gzip', 'keep-alive'),
    Profile('smarters', 'IPTVSmartersPlayer', '*/*', _LANG, 'gzip, deflate', 'keep-alive'),
    Profile('xciptv', 'XCIPTV', '*/*', _LANG, 'gzip, deflate', 'keep-alive'),
    Profile('vlc', 'VLC/3.0.21 LibVLC/3.0.21', '*/*', _LANG, 'identity', 'close'),
    Profile('navegador',
            'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
            'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            _LANG, 'gzip, deflate, br', 'keep-alive'),
)
PROFILE_NAMES = ('atual',) + tuple(p.name for p in CASCADE)
_BY_NAME = {p.name: p for p in CASCADE}


def _ttl():
    try:
        return max(60, min(86400, int(os.getenv('WV_PROVIDER_PROFILE_TTL_SECONDS', '21600'))))
    except ValueError:
        return 21600


def origin_key(url):
    """scheme+host+porta normalizados; nunca credencial nem caminho."""
    u = urlsplit(url)
    host = (u.hostname or '').rstrip('.').lower()
    try:
        host = host.encode('idna').decode('ascii')
    except (UnicodeError, ValueError):
        pass
    port = u.port or (443 if u.scheme == 'https' else 80)
    return (u.scheme.lower(), host, port)


def provider_query(params):
    """Query string de player_api.php/get.php/xmltv.php.

    quote (não quote_plus): espaço vira %20 e '+' literal da credencial
    vira %2B — painéis Xtream que decodificam '+' como espaço recusavam
    usuário/senha com '+' ou espaço quando montávamos com quote_plus.
    """
    return urlencode(params, quote_via=quote, safe='')


class _Memory:
    """Perfil funcional + cookies por origem, TTL e teto de entradas."""

    def __init__(self, limit=512):
        self.lock = threading.Lock()
        self.limit = limit
        self.profiles = OrderedDict()   # origin -> (name, expires_monotonic)
        self.cookies = OrderedDict()    # origin -> ({name: value}, expires)

    def _prune(self, table, now):
        for key in [k for k, v in table.items() if v[1] <= now]:
            del table[key]
        while len(table) > self.limit:
            table.popitem(last=False)

    def cached_profile(self, origin, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            hit = self.profiles.get(origin)
            if hit and hit[1] > now:
                self.profiles.move_to_end(origin)
                return hit[0]
            self.profiles.pop(origin, None)
            return None

    def remember(self, origin, name, now=None):
        if name not in PROFILE_NAMES:
            return
        now = time.monotonic() if now is None else now
        with self.lock:
            self.profiles[origin] = (name, now + _ttl())
            self.profiles.move_to_end(origin)
            self._prune(self.profiles, now)

    def invalidate(self, origin, name=None):
        with self.lock:
            hit = self.profiles.get(origin)
            if hit and (name is None or hit[0] == name):
                del self.profiles[origin]

    def cookie_header(self, origin, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            hit = self.cookies.get(origin)
            if not hit or hit[1] <= now:
                self.cookies.pop(origin, None)
                return None
            self.cookies.move_to_end(origin)
            return '; '.join(f'{k}={v}' for k, v in hit[0].items()) or None

    def store_cookies(self, origin, set_cookie_values, now=None):
        now = time.monotonic() if now is None else now
        jar = {}
        for raw in set_cookie_values or ():
            if not isinstance(raw, str) or len(raw) > 4096:
                continue
            pair = raw.split(';', 1)[0].strip()
            name, sep, value = pair.partition('=')
            name, value = name.strip(), value.strip()
            # Só nome=valor simples; atributos (Path/Domain/Expires...)
            # nunca são reenviados e cookie de outro domínio não entra:
            # a chave é a origem que respondeu.
            if not sep or not re.fullmatch(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]{1,64}", name):
                continue
            if len(value) > 1024 or not re.fullmatch(r'[\x21-\x7e]*', value) or ';' in value:
                continue
            if value:
                jar[name] = value
            if len(jar) >= 8:
                break
        if not jar:
            return
        with self.lock:
            current = self.cookies.get(origin)
            merged = dict(current[0]) if current and current[1] > now else {}
            merged.update(jar)
            self.cookies[origin] = (dict(list(merged.items())[-8:]), now + _ttl())
            self.cookies.move_to_end(origin)
            self._prune(self.cookies, now)

    def clear(self):
        with self.lock:
            self.profiles.clear()
            self.cookies.clear()


MEMORY = _Memory()


def new_request_cookie_jar():
    """Session cookies are never shared between independent requests/accounts."""
    return _Memory(limit=8)


def cascade_order(url, memory=MEMORY):
    """Nomes na ordem de tentativa: cache do host primeiro, depois a
    ordem fixa sem repetir. 'atual' só entra se não for o cacheado
    (cacheado, ele já é o primeiro)."""
    cached = memory.cached_profile(origin_key(url))
    order = list(PROFILE_NAMES)
    if cached in order:
        order.remove(cached)
        order.insert(0, cached)
    return order


def headers_for(name, *, current_user_agent, current_accept='*/*',
                current_encoding='identity', current_connection=None,
                accept_kind='catalog', allow_encoding=('gzip', 'deflate', 'br'),
                cookie=None):
    """Cabeçalhos coerentes do perfil para o tipo de chamada.

    'atual' reproduz exatamente o que o cliente já enviava. Nos demais,
    Accept é ajustado ao tipo (capa pede imagem, stream/catálogo pede
    qualquer) e Accept-Encoding é limitado ao que o chamador sabe
    decodificar — nunca anunciar br/zstd para quem só lê identity.
    """
    if name == 'atual':
        headers = {'Accept': current_accept, 'User-Agent': current_user_agent,
                   'Accept-Encoding': current_encoding}
        if current_connection:
            headers['Connection'] = current_connection
    else:
        profile = _BY_NAME[name]
        accept = profile.accept
        if accept_kind == 'image':
            accept = ('image/avif,image/webp,image/*,*/*;q=0.8'
                      if name == 'navegador' else 'image/*,*/*;q=0.8')
        wanted = [c.strip() for c in profile.accept_encoding.split(',')]
        encoding = ', '.join(c for c in wanted if c in allow_encoding) or 'identity'
        if 'identity' in wanted:
            encoding = 'identity'
        headers = {'Accept': accept, 'User-Agent': profile.user_agent,
                   'Accept-Language': profile.accept_language,
                   'Accept-Encoding': encoding,
                   'Connection': current_connection or profile.connection}
    if cookie:
        headers['Cookie'] = cookie
    return headers


def is_waf_403(status, getheader):
    """403 de WAF/CDN (vale trocar apresentação) vs 403 de autenticação
    do painel (não vale repetir credencial). Conservador: sem sinal de
    WAF, não cascata."""
    if status != 403:
        return False
    try:
        server = (getheader('Server') or '').lower()
        content_type = (getheader('Content-Type') or '').lower()
        if getheader('CF-Ray') or getheader('cf-ray'):
            return True
    except Exception:
        return False
    if any(mark in server for mark in ('cloudflare', 'mod_security', 'modsecurity', 'sucuri', 'akamai')):
        return True
    # Painel Xtream recusando conta responde JSON/texto; página HTML de
    # bloqueio é do WAF na frente dele.
    return content_type.startswith('text/html')


def should_cascade(status, getheader):
    """406 sempre; 403 só WAF; 429/401/404/5xx nunca."""
    return status == 406 or is_waf_403(status, getheader)


def sanitize_tried(values):
    """Nomes de perfil tentados, só os conhecidos (para painel/app)."""
    seen = []
    for value in values or ():
        if value in PROFILE_NAMES and value not in seen:
            seen.append(value)
    return seen
