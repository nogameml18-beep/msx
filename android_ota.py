"""Public Android release metadata. No client-supplied upstream addresses."""
import json
import os
import re
import threading
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ORIGIN = 'https://github.com/nogameml18-beep/msx/releases'
DEFAULT_MANIFEST = ORIGIN + '/latest/download/latest-android.json'
ASSET = 'WhoVision-AndroidTV-stable.apk'
TAG = r'android-v[A-Za-z0-9._-]{1,80}-b[1-9][0-9]{0,9}'
DOWNLOAD_PATH = '/nogameml18-beep/msx/releases/download/'
# <repository ID>/<object UUID> on either the current or historical bucket.
RELEASE_CDN_PATH = re.compile(r'/github-production-release-asset(?:-[0-9a-f]+)?/1485209197/'
                             r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)
MAX_BYTES = 16 * 1024
TIMEOUT = 2.4
MAX_CODE = 2_100_000_000
VALID_HASH = re.compile(r'[0-9a-fA-F]{64}')
DISABLED = dict(versionCode=0, versionName='', apkUrl='', changelog='', mandatory=False)
STABLE_PACKAGE = 'online.whovision.tv'
CHANNELS = ('stable', 'preview')


def https_url(value):
    if not isinstance(value, str) or len(value) > 4096 or re.search(r'[\s\\\x00-\x1f\x7f]', value):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == 'https' and parsed.hostname and parsed.username is None
                and parsed.port != 0 and not parsed.fragment):
            return parsed
    except ValueError:
        pass
    return None


def manifest_url_allowed(value):
    p = https_url(value)
    return bool(p and p.hostname == 'github.com' and p.port in (None, 443) and not p.query and (
        p.path == '/nogameml18-beep/msx/releases/latest/download/latest-android.json'
        or re.fullmatch(re.escape(DOWNLOAD_PATH) + TAG + r'/latest-android\.json', p.path)
    ))


class ReleaseRedirect(HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = https_url(newurl)
        if not (manifest_url_allowed(newurl) or
                (p and p.hostname in ('release-assets.githubusercontent.com', 'objects.githubusercontent.com')
                 and p.port in (None, 443) and RELEASE_CDN_PATH.fullmatch(p.path))):
            raise URLError('Destino de manifesto não autorizado')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_manifest(url):
    if not manifest_url_allowed(url):
        return None
    req = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'WhoVision-Android-OTA'})
    # HTTPS redirects are scoped to GitHub release assets; do not inherit proxy
    # settings that might send the signed redirected URL elsewhere.
    with build_opener(ProxyHandler({}), ReleaseRedirect()).open(req, timeout=TIMEOUT) as response:
        if response.status != 200:
            return None
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            return None
    return json.loads(body.decode('utf-8'))


def clean_name(value):
    return (value.strip() if isinstance(value, str) and len(value) <= 80
            and not re.search(r'[\x00-\x1f\x7f]', value) else '')


def clean_notes(value):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', value.strip()[:4000]) if isinstance(value, str) else ''


def normalize_manifest(info):
    if not isinstance(info, dict):
        return None
    code, name, url, sha = info.get('versionCode'), clean_name(info.get('versionName')), info.get('apkUrl'), info.get('sha256')
    if (type(code) is not int or not 0 < code <= MAX_CODE or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', name)
            or url != f'{ORIGIN}/download/android-v{name}-b{code}/{ASSET}'
            or https_url(url) is None or not isinstance(sha, str) or not VALID_HASH.fullmatch(sha)):
        return None
    return dict(versionCode=code, versionName=name, apkUrl=url, sha256=sha.lower(),
                changelog=clean_notes(info.get('notes')), mandatory=False)


class ManifestCache:
    """One bounded refresh at a time, cached success and short negative cache."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.url = ''
        self.expires = 0
        self.release = None
        self.job = None

    def refresh(self, url, ready):
        info = None
        try:
            info = normalize_manifest(fetch_manifest(url))
        except (OSError, ValueError, TypeError):
            pass  # Never log redirect URLs or provider responses.
        finally:
            with self.lock:
                self.url, self.release = url, info
                self.expires = self.clock() + (60 if info else 30)
                self.job = None
                ready.set()

    def get(self, url):
        with self.lock:
            if self.url == url and self.expires > self.clock():
                return self.release
            if self.job is None:
                ready = threading.Event()
                self.job = ready
                try:
                    threading.Thread(target=self.refresh, args=(url, ready), daemon=True).start()
                except RuntimeError:
                    self.job = None
                    return None
            else:
                ready = self.job
        # Even a slow upstream with a response that dribbles bytes cannot hold
        # the local HTTP thread beyond this deadline. A stalled worker never
        # causes a request to spawn a second one.
        if not ready.wait(TIMEOUT + 0.1):
            return None
        with self.lock:
            return self.release if self.url == url and self.expires > self.clock() else None


CACHE = ManifestCache()


def env_release():
    """(configurado, info): override manual do ambiente, se houver."""
    code = os.getenv('ANDROID_LATEST_VERSION_CODE', '').strip()
    name = os.getenv('ANDROID_LATEST_VERSION_NAME', '').strip()
    url = os.getenv('ANDROID_LATEST_APK_URL', '').strip()
    sha = os.getenv('ANDROID_LATEST_SHA256', '').strip()
    if not (code or name or url or sha):
        return False, None
    # A misconfigured manual rollback is not permission to select another
    # release. Clear all overrides to re-enable the automatic channel.
    if (not re.fullmatch(r'[0-9]{1,10}', code) or not 0 < int(code) <= MAX_CODE
            or not clean_name(name) or not https_url(url) or (sha and not VALID_HASH.fullmatch(sha))):
        return True, None
    return True, dict(versionCode=int(code), versionName=name, apkUrl=url, sha256=sha.lower(),
                changelog=clean_notes(os.getenv('ANDROID_LATEST_CHANGELOG', '')),
                mandatory=os.getenv('ANDROID_UPDATE_MANDATORY', '').strip().lower() in ('1','true','yes','on'))


def release(allow_manifest=True):
    configured, info = env_release()
    if configured:
        return info
    if not allow_manifest:
        return None
    manifest = os.getenv('ANDROID_OTA_MANIFEST_URL', DEFAULT_MANIFEST).strip() or DEFAULT_MANIFEST
    return CACHE.get(manifest) if manifest_url_allowed(manifest) else None

def _publication_info(publication):
    if not publication:
        return None
    return dict(versionCode=publication['versionCode'], versionName=publication['versionName'],
                apkUrl=publication['apkUrl'], sha256=publication['sha256'],
                changelog=publication.get('notes', ''), mandatory=bool(publication.get('mandatory')),
                sizeBytes=publication.get('sizeBytes') or 0,
                signatureSha256=publication.get('signatureSha256') or '',
                rolloutPercent=publication.get('rolloutPercent', 100))


def version(installed=None, channel='stable', package_name=STABLE_PACKAGE, publication=None):
    """Resposta do GET /api/android/version.

    Precedência no alvo estável padrão: override manual do ambiente
    (rollback de emergência) > publicação do painel > manifesto
    automático. Prévia e pacotes não-padrão só recebem publicação do
    painel do próprio canal/pacote — nunca o APK estável.
    """
    default_target = channel == 'stable' and package_name == STABLE_PACKAGE
    configured, info = env_release() if default_target else (False, None)
    if not configured:
        info = _publication_info(publication)
        if info is None and default_target and installed is not None:
            info = release()
    legacy = {k: (info or DISABLED)[k] for k in DISABLED}
    if installed is None and channel == 'stable' and package_name == STABLE_PACKAGE:
        # The 1.1.0 installer only accepts a direct HTTP 200 APK. Keep its
        # manual override and five fields; GitHub assets use HTTPS redirects.
        return legacy
    return dict(legacy, available=bool(info),
                updateAvailable=bool(info and installed is not None
                                     and info['versionCode'] > installed),
                latestVersionCode=legacy['versionCode'], latestVersionName=legacy['versionName'],
                sha256=info['sha256'] if info else '', notes=legacy['changelog'],
                channel=channel, packageName=package_name,
                sizeBytes=(info or {}).get('sizeBytes', 0),
                signatureSha256=(info or {}).get('signatureSha256', ''),
                rolloutPercent=(info or {}).get('rolloutPercent', 100))
