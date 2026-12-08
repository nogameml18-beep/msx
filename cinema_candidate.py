"""Local-only Cinema TS release candidate. Never enabled by Railway/public deployments.

This intentionally uses the independently tested local Mediabunny bundle; distribution
requires a reviewed dependency digest, license/source notices and real-device qualification.
"""
import ipaddress
import os
from pathlib import Path

MARKER="nav();sync(true);setInterval(function(){sync(false)},15000)"
MODULES=frozenset(name+'.mjs' for name in (
    'ts_transport','ts_controls','ts_range_source','ts_languages','ts_seek_probe',
    'ts_dvb_auto_observer','ts_subtitle_preferences','ts_subtitle_menu','ts_dvb_cache_discovery',
    'ts_dvb_seek_locator','ts_video_pts','dvb_subtitle_pipeline','ts_subtitle_cache_reader',
    'dvb_subtitle_overlay','ts_subtitle_pes','dvb_subtitle_page','dvb_subtitle_segments',
    'dvb_subtitle_clut','dvb_subtitle_region','dvb_subtitle_pixels','ts_subtitle_timeline'
))

def allowed(handler, railway, public, origins):
    if railway or public or origins or os.environ.get('WV_CINEMA_TS_CANDIDATE')!='1':
        return False
    try:
        return (ipaddress.ip_address(handler.server.server_address[0]).is_loopback
                and ipaddress.ip_address(handler.client_address[0]).is_loopback)
    except (ValueError,TypeError,IndexError):
        return False

def response(path, html, base):
    root=Path(base)/'experimental'
    bundle=Path(os.environ.get('WV_MEDIABUNNY_BUNDLE',''))
    if not bundle.is_file():
        return (503,{'error':'Motor TS local indisponível'},'application/json; charset=utf-8')
    if path=='/tv':
        if html.count(MARKER)!=1:
            return (503,{'error':'Integração Cinema local incompatível'},'application/json; charset=utf-8')
        bridge=(root/'cinema_ts_bridge.js').read_text(encoding='utf-8')
        flags='window.__wvLabBoundedSource=true;window.__wvLabSeekChunk=524288;window.__wvLabDvbMenu=true;\n'
        return (200,html.replace(MARKER,flags+bridge+'\n'+MARKER,1),'text/html; charset=utf-8')
    prefix='/lab-ts/'
    if not path.startswith(prefix):
        return None
    name=path[len(prefix):]
    if name=='mediabunny.mjs':
        asset=bundle
    elif name in MODULES:
        asset=root/name
    else:
        return None
    if not asset.is_file():
        return (503,{'error':'Módulo Cinema local indisponível'},'application/json; charset=utf-8')
    return (200,asset.read_bytes(),'application/javascript; charset=utf-8')
