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


def release(allow_manifest=True):
    code = os.getenv('ANDROID_LATEST_VERSION_CODE', '').strip()
    name = os.getenv('ANDROID_LATEST_VERSION_NAME', '').strip()
    url = os.getenv('ANDROID_LATEST_APK_URL', '').strip()
    sha = os.getenv('ANDROID_LATEST_SHA256', '').strip()
    if code or name or url or sha:
        # A misconfigured manual rollback is not permission to select another
        # release. Clear all overrides to re-enable the automatic channel.
        if (not re.fullmatch(r'[0-9]{1,10}', code) or not 0 < int(code) <= MAX_CODE
                or not clean_name(name) or not https_url(url) or (sha and not VALID_HASH.fullmatch(sha))):
            return None
        return dict(versionCode=int(code), versionName=name, apkUrl=url, sha256=sha.lower(),
                    changelog=clean_notes(os.getenv('ANDROID_LATEST_CHANGELOG', '')),
                    mandatory=os.getenv('ANDROID_UPDATE_MANDATORY', '').strip().lower() in ('1','true','yes','on'))
    if not allow_manifest:
        return None
    manifest = os.getenv('ANDROID_OTA_MANIFEST_URL', DEFAULT_MANIFEST).strip() or DEFAULT_MANIFEST
    return CACHE.get(manifest) if manifest_url_allowed(manifest) else None


def version(installed=None):
    info = release(allow_manifest=installed is not None)
    legacy = {k: (info or DISABLED)[k] for k in DISABLED}
    if installed is None:
        # The 1.1.0 installer only accepts a direct HTTP 200 APK. Keep its
        # manual override and five fields; GitHub assets use HTTPS redirects.
        return legacy
    return dict(legacy, available=bool(info), updateAvailable=bool(info and info['versionCode'] > installed),
                latestVersionCode=legacy['versionCode'], latestVersionName=legacy['versionName'],
                sha256=info['sha256'] if info else '', notes=legacy['changelog'])

# Native preview is deliberately isolated from the existing Web APK channel.
NATIVE_PACKAGE = 'online.whovision.tv.nativepreview4'
NATIVE5_PACKAGE = 'online.whovision.tv.nativepreview5'
NATIVE_CHANNEL = 'native-preview'
NATIVE_ASSET = 'WhoVision-Native-preview.apk'
NATIVE_TAG = r'native-preview-v[A-Za-z0-9._-]{1,80}-b[1-9][0-9]{0,9}'
NATIVE5_ASSET = 'WhoVision-Native-preview5.apk'
NATIVE5_TAG = r'native-preview5-v[A-Za-z0-9._-]{1,80}-b[1-9][0-9]{0,9}'
NATIVE_CONFIG = {
    NATIVE_PACKAGE: ('ANDROID_NATIVE_PREVIEW', NATIVE_TAG, NATIVE_ASSET),
    NATIVE5_PACKAGE: ('ANDROID_NATIVE_PREVIEW5', NATIVE5_TAG, NATIVE5_ASSET),
}


def native_release_url_allowed(value, package=NATIVE_PACKAGE):
    config = NATIVE_CONFIG.get(package)
    p = https_url(value)
    if not config or not p or p.port not in (None, 443) or p.query:
        return False
    _, tag, asset = config
    if p.hostname == 'github.com':
        return bool(re.fullmatch(re.escape(DOWNLOAD_PATH) + tag + '/' + re.escape(asset), p.path))
    if p.hostname != 'tv.whovision.online':
        return False
    if package == NATIVE5_PACKAGE:
        return p.path == '/downloads/native/' + NATIVE5_ASSET
    # Preserve the original preview's direct-download contract except for the
    # reserved preview5 path. No old native client receives the new APK.
    return bool(p.path != '/downloads/native/' + NATIVE5_ASSET and
                re.fullmatch(r'/downloads/native/[A-Za-z0-9._-]{1,96}\.apk', p.path))


def native_version(package, installed):
    """Each native preview has an independent, disabled-by-default OTA feed."""
    config = NATIVE_CONFIG.get(package)
    if not config or type(installed) is not int or not 0 <= installed <= MAX_CODE:
        raise ValueError('Aplicativo ou versão inválida')
    prefix, _, _ = config
    disabled = dict(channel=NATIVE_CHANNEL, packageName=package, versionCode=0,
                    versionName='', apkUrl='', sha256='', changelog='', available=False,
                    updateAvailable=False)
    if os.getenv(prefix + '_OTA_ENABLED','').strip().lower() not in ('1','true','yes','on'):
        return disabled
    code = os.getenv(prefix + '_VERSION_CODE','').strip()
    name = clean_name(os.getenv(prefix + '_VERSION_NAME',''))
    url = os.getenv(prefix + '_APK_URL','').strip()
    sha = os.getenv(prefix + '_SHA256','').strip()
    if (not re.fullmatch(r'[0-9]{1,10}', code) or not 0 < int(code) <= MAX_CODE
            or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', name)
            or not native_release_url_allowed(url, package) or not VALID_HASH.fullmatch(sha)):
        return disabled
    return dict(channel=NATIVE_CHANNEL, packageName=package, versionCode=int(code),
                versionName=name, apkUrl=url, sha256=sha.lower(),
                changelog=clean_notes(os.getenv(prefix + '_CHANGELOG','')),
                available=True, updateAvailable=int(code)>installed)
