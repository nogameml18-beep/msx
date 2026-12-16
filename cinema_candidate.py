"""Local-only Cinema TS release candidate. Never enabled by Railway/public deployments.

This intentionally uses the independently tested local Mediabunny bundle; distribution
requires a reviewed dependency digest, license/source notices and real-device qualification.
"""
import ipaddress
import os
from pathlib import Path

# Stable explicit insertion point immediately before initial session sync.
MARKER="/* WV_CINEMA_BRIDGE_ENTRY */"
MODULES=frozenset(name+'.mjs' for name in (
    'ts_transport','ts_controls','ts_runtime_loader','ts_range_source','ts_languages','ts_seek_probe',
    'ts_dvb_auto_observer','ts_subtitle_preferences','ts_subtitle_menu','ts_dvb_cache_discovery',
    'ts_dvb_seek_locator','ts_video_pts','dvb_subtitle_pipeline','ts_subtitle_cache_reader',
    'dvb_subtitle_overlay','ts_subtitle_pes','dvb_subtitle_page','dvb_subtitle_segments',
    'dvb_subtitle_clut','dvb_subtitle_region','dvb_subtitle_pixels','ts_subtitle_timeline'
))

def bundle_path(environ,base):
    # Packaged builds resolve the fixed asset without a laboratory environment
    # variable. An explicit override is retained for isolated qualification.
    override=environ.get('WV_MEDIABUNNY_BUNDLE')
    return Path(override) if override else Path(base)/'vendor'/'cinema-ts'/'mediabunny.mjs'


def requested(environ,base=None):
    # Explicit opt-out remains authoritative. A normal local Cinema-only
    # installation uses its packaged TS engine, not the linear VOD player.
    opt=environ.get('WV_CINEMA_TS_CANDIDATE')
    if opt is not None:return opt=='1'
    if environ.get('WV_CINEMA_ONLY')=='0':return False
    # A custom path is an explicit lab override, not a default installation.
    if environ.get('WV_MEDIABUNNY_BUNDLE'):return environ.get('WV_CINEMA_ONLY')=='1'
    return bundle_path(environ,base or Path(__file__).resolve().parent).is_file()


def allowed(handler, railway, public, origins, *, base=None):
    if railway or public or origins or not requested(os.environ,base):
        return False
    try:
        return (ipaddress.ip_address(handler.server.server_address[0]).is_loopback
                and ipaddress.ip_address(handler.client_address[0]).is_loopback)
    except (ValueError,TypeError,IndexError):
        return False

def response(path, html, base, *, verified_bundle=None):
    root=Path(base)/'experimental'
    prefix='/lab-ts/'
    name=path[len(prefix):] if path.startswith(prefix) else None
    # Unknown routes always remain 404, even when candidate assets are absent.
    if path!='/tv' and name!='mediabunny.mjs' and name not in MODULES:
        return None
    bundle=Path(verified_bundle) if verified_bundle is not None else bundle_path(os.environ,base)
    def available(asset):
        try:
            return asset.is_file() and asset.stat().st_size>0
        except OSError:
            return False
    unavailable=(503,{'error':'Motor TS local indisponível'},'application/json; charset=utf-8')
    if not available(bundle):
        return unavailable
    if path=='/tv':
        if html.count(MARKER)!=1:
            return (503,{'error':'Integração Cinema local incompatível'},'application/json; charset=utf-8')
        bridge_path=root/'cinema_ts_bridge.js'
        if not available(bridge_path) or not all(available(root/module) for module in MODULES):
            return unavailable
        try:
            bridge=bridge_path.read_text(encoding='utf-8')
        except (OSError,UnicodeError):
            return unavailable
        flags='window.__wvLabBoundedSource=true;window.__wvLabSeekChunk=524288;window.__wvLabDvbMenu=true;\n'
        return (200,html.replace(MARKER,flags+bridge+'\n'+MARKER,1),'text/html; charset=utf-8')
    asset=bundle if name=='mediabunny.mjs' else root/name
    if not available(asset):
        return unavailable
    try:
        return (200,asset.read_bytes(),'application/javascript; charset=utf-8')
    except OSError:
        return unavailable
