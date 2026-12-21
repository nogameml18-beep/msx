"""Bounded, on-demand HLS/fMP4 packaging, using only local media relay input.

The normal tier copies video. An explicitly authorized last-resort tier
uses a separately capped H.264 compatibility job. Callers authenticate relay
ticket, device and ownership before calling either tier.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import selectors
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit


_TICKET = re.compile(r'/api/device/tv-media/native/[A-Za-z0-9_-]{43}/[a-f0-9]{32}\.(?:mkv|mp4|m4v|webm|avi|mov|mpg|mpeg|ts)\Z')
_ASSET = re.compile(r'(?:index\.m3u8|init\.mp4|seg-[0-9]{6}\.(?:m4s|ts))\Z')
_SECRET = re.compile(r'[A-Za-z0-9_-]{20,128}\Z')
_LIVE_TICKET = re.compile(r'/api/device/tv-media/[A-Za-z0-9_-]{43}/[a-f0-9]{32}\.ts\Z')
_DEMUXERS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mpegts,mpeg,avi,flv'
_MIB = 1024 * 1024
_MANIFEST_MAX = 64*1024
_FIRST_FRAGMENT = re.compile(rb'^seg-[0-9]{6}\.(?:m4s|ts)$',re.M)
_DIAGNOSTICS = frozenset({
    'busy','probe_busy','storage','probe_timeout','probe_failed','probe_unavailable','probe_start_failed',
    'invalid_input','unrecognized_video','unsupported_video','invalid_offset','closed','ffmpeg_unavailable',
    'start_failed','remux_startup_timeout','manifest_missing','manifest_invalid','manifest_empty',
    'manifest_too_large','init_segment_missing','init_segment_empty','first_segment_missing',
    'first_segment_empty','ffmpeg_failed','audio_unsupported','container_unsupported','output_limit',
    'dolby_vision_requires_decoder','service_unavailable','attempt_cancelled',
    'init_segment_invalid','first_segment_invalid','ffmpeg_killed','ffmpeg_oom',
    'compat_disabled','compat_busy','compat_unsupported','upstream_rate_limited',
    'compat_start_cooldown','compat_input_busy',
})


def diagnostic(value):
    return value if isinstance(value,str) and value in _DIAGNOSTICS else 'service_unavailable'


def _stderr_class(stderr):
    # Only our fixed labels may enter logs; never include a string from the child.
    raw = bytes(stderr).lower()
    rules = (
        ('out_of_memory', (b'cannot allocate memory', b'out of memory', b'memory allocation failed')),
        ('input_timeout', (b'connection timed out', b'operation timed out')),
        ('input_rate_limited', (b'http error 429', b'server returned 429')),
        ('input_http_rejected', (b'http error', b'server returned')),
        ('input_truncated', (b'partial file', b'end of file')),
        ('audio_unsupported', (b'decoder (codec', b'error while opening encoder',
                               b'could not open encoder', b'unsupported channel layout')),
        ('container_unsupported', (b'could not find tag for codec', b'codec not currently supported in container',
                                    b'could not write header', b'input format is not allowed', b'moov atom not found')),
        ('invalid_media', (b'invalid data found',)),
    )
    return next((label for label, markers in rules if any(m in raw for m in markers)),
                'unclassified' if raw else 'none')


def _metrics(info=None, **stats):
    def known(value, choices):
        return value if value in choices else ('unknown' if value else None)
    containers = _DEMUXERS.split(',')
    return {
        'vcodec': known(info.video_codec, ('h264','hevc','av1','vp8','vp9','mpeg2video','mpeg4')) if info else None,
        'acodec': known(info.audio_codec, ('aac','ac3','eac3','dts','truehd','mp3','opus','flac','vorbis','pcm_s16le')) if info else None,
        'pix_fmt': known(info.pixel_format, ('yuv420p','yuv420p10le','yuv420p12le','yuv422p','yuv422p10le',
                                             'yuv444p','yuv444p10le','yuvj420p','nv12','p010le')) if info else None,
        'container': ','.join(t for t in containers if t in info.container.split(',')) or 'unknown' if info else None,
        'widthxheight': f'{info.width}x{info.height}' if info and info.width > 0 and info.height > 0 else None,
        **stats,
    }


def log_outcome(stage, state, reason=None, *, metrics=None):
    # Do not send argv, signed URLs, native capabilities, probe JSON or raw stderr.
    row={'stage':stage,'state':state}
    if reason:row['diagnostic']=diagnostic(reason)
    if metrics:row.update(metrics)
    row.setdefault('layer','1_native_4k')
    row.setdefault('upstream_status',429 if row.get('stderr_summary')=='input_rate_limited' else None)
    for field in ('retry_after_ms','wait_ms','elapsed_ms','exit_code'):row.setdefault(field,None)
    row.setdefault('stderr_category',row.get('stderr_summary'))
    row.setdefault('segments_ready',row.get('segments'))
    row.setdefault('bytes_out',row.get('bytes'))
    row.setdefault('fallback_reason',row.get('diagnostic'))
    print('msx_vod remux '+json.dumps(row,separators=(',',':')),flush=True)


class RemuxError(Exception):
    def __init__(self, code: str, *, metrics=None):
        self.code = code
        self.metrics = metrics
        super().__init__(code)


@dataclass(frozen=True)
class MediaInfo:
    video_codec: str
    audio_codec: str
    container: str
    duration: float | None
    video_tag: str = ''
    video_profile: str = ''
    video_level: int = 0
    pixel_format: str = ''
    video_codec_string: str = ''
    audio_codec_string: str = ''
    audio_compatible: bool = False
    width: int = 0
    height: int = 0
    color_transfer: str = ''
    color_primaries: str = ''
    dolby_vision_profile: int | None = None
    dolby_vision_compatibility_id: int | None = None
    dolby_vision_requires_decoder: bool = False
    recovered_input: bool = False
    demuxer_hint: str = ''

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in ('smpte2084','arib-std-b67')

    @property
    def mp4(self) -> bool:
        return 'mp4' in self.container.split(',')

    @property
    def needs_remux(self) -> bool:
        return not self.mp4 or (bool(self.audio_codec) and not self.audio_compatible)

    @property
    def remux_video_codec_string(self) -> str:
        return re.sub(r'^hev1\.', 'hvc1.', self.video_codec_string)


@dataclass
class _ProbeFlight:
    done: threading.Event = field(default_factory=threading.Event)
    info: MediaInfo | None = None
    failure: str = 'probe_failed'


@dataclass
class _Session:
    process: subprocess.Popen
    path: Path
    owner: object
    opened: float
    touched: float
    info: MediaInfo | None
    ready: bool = False
    stderr: bytearray = field(default_factory=bytearray)
    compat_device: object = None
    legacy_transport: bool = False
    output_bytes: int = 0
    output_segments: int = 0
    last_progress: float = 0
    recovery_scope: str | None = None
    input_bytes: int = 0
    live: bool = False


def _codec_data(raw: str) -> bytes:
    # ffprobe's fixed-width hexadecimal dump separates ASCII at two spaces.
    value = ''.join(line.split(':', 1)[1].split('  ', 1)[0].replace(' ', '')
                    for line in raw.splitlines() if re.match(r'^\s*[0-9a-fA-F]{8}:', line))
    try:
        return bytes.fromhex(value[:131072])
    except ValueError:
        return b''


def _codec_string(video: dict) -> str:
    ext = _codec_data(video.get('extradata') or '')
    codec = video.get('codec_name')
    if codec == 'h264':
        if len(ext) >= 4 and ext[0] == 1:
            return 'avc1.' + ext[1:4].hex().upper()
        for nalu in re.split(b'\x00\x00(?:\x00)?\x01', ext):
            if len(nalu) >= 4 and nalu[0] & 31 == 7:
                return 'avc1.' + nalu[1:4].hex().upper()
    if codec == 'hevc' and len(ext) >= 13 and ext[0] == 1:
        # RFC 6381 HEVC fields from HEVCDecoderConfigurationRecord.
        tag = 'hev1' if video.get('codec_tag_string') == 'hev1' else 'hvc1'
        profile = ' ABC'[ext[1] >> 6].strip() + str(ext[1] & 31)
        compat = int(f'{int.from_bytes(ext[2:6], "big"):032b}'[::-1], 2)
        tier = 'H' if ext[1] & 32 else 'L'
        limits = ''.join(f'.{b:02X}' for b in ext[6:12].rstrip(b'\x00'))
        return f'{tag}.{profile}.{compat:X}.{tier}{ext[12]}{limits}'
    return ''


def _duration(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if 0 < n <= 172800 and math.isfinite(n) else None


def _media_info(payload: dict) -> MediaInfo:
    streams = payload.get('streams') or []
    video = next((s for s in streams if s.get('codec_type') == 'video'
                  and not s.get('disposition',{}).get('attached_pic')), None)
    if video is None or not video.get('codec_name'):
        raise RemuxError('unrecognized_video')
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), {})
    source = payload.get('format') or {}
    audio_name = audio.get('codec_name') or ''
    audio_profile = str(audio.get('profile') or '').strip().lower()
    audio_ok = audio_name == 'aac' and audio_profile == 'lc' and audio.get('channels') in (1,2)
    audio_rfc = 'mp4a.40.2' if audio_ok else ''
    dv = next((s for s in video.get('side_data_list',[]) if
               s.get('side_data_type') == 'DOVI configuration record'), {})
    dv_profile = dv.get('dv_profile')
    dv_compat = dv.get('dv_bl_signal_compatibility_id')
    # A profile 5 stream is not HDR10/HLG. Also do not relabel a stream
    # explicitly declaring that it has no base layer or no compatible base.
    dv_only = bool(dv and (dv_profile == 5 or dv.get('bl_present_flag') == 0 or dv_compat == 0))
    return MediaInfo(video['codec_name'],audio_name,source.get('format_name') or '',
                     _duration(source.get('duration')) or _duration(video.get('duration')),
                     video.get('codec_tag_string') or '',video.get('profile') or '',
                     int(video.get('level') or 0),video.get('pix_fmt') or '',
                     _codec_string(video),audio_rfc,audio_ok,int(video.get('width') or 0),
                     int(video.get('height') or 0),video.get('color_transfer') or '',
                     video.get('color_primaries') or '',dv_profile,dv_compat,dv_only)


def _env_int(key, default, low, high):
    try:
        return max(low,min(high,int(os.environ.get(key,default))))
    except ValueError:
        return default


def _compat_output(info, height, threads, *, legacy=False):
    max_width=1280 if legacy else 1920
    resize = (r'scale=w=min('+str(max_width)+r'\,iw):h=min('+str(height)+r'\,ih)'
              ':force_original_aspect_ratio=decrease:force_divisible_by=2')
    if info.is_hdr:
        resize += (',zscale=transfer=linear:npl=100,format=gbrpf32le,'
                   'tonemap=tonemap=hable:desat=2,zscale=primaries=bt709:transfer=bt709:matrix=bt709')
    return ['-vf',resize+',fps=fps=30,format=yuv420p','-c:v','libx264','-preset','ultrafast','-tune','zerolatency',
            '-profile:v','baseline' if legacy else 'high','-level:v','3.1' if legacy else '4.0','-pix_fmt','yuv420p','-threads:v',str(threads),
            '-crf','23','-maxrate','3500k','-bufsize','7000k','-force_key_frames','expr:gte(t,n_forced*2)',
            '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709',
            '-c:a','aac','-ac','2','-b:a','128k','-threads:a','1']


class RemuxEngine:
    """Loopback-only demux and packaging with owned, bounded rolling sessions.

    For a seek beyond the generated playlist, clients explicitly start a new
    remux at an offset. Offsets are subject to source seeking and keyframes.
    """

    def __init__(self, input_origin: str, *, temp_root=None, max_sessions=2,
                 idle_timeout=90, max_runtime=14400, probe_timeout=5, ffmpeg='ffmpeg',
                 ffprobe='ffprobe', request_secret=None, max_session_bytes=480*_MIB,
                 max_asset_bytes=96*_MIB, probe_cache_size=128, probe_cache_ttl=1200,
                 startup_timeout=10):
        url = urlsplit(input_origin)
        if (url.scheme != 'http' or url.hostname != '127.0.0.1' or not url.port or
                url.username is not None or url.password is not None or url.path or url.query or url.fragment or
                input_origin != f'http://127.0.0.1:{url.port}'):
            raise ValueError('input origin must be the engine-owned loopback listener')
        if request_secret is not None and (not isinstance(request_secret,str) or not _SECRET.fullmatch(request_secret)):
            raise ValueError('invalid remux input secret')
        if not (1 <= max_sessions <= 16 and 0 < probe_timeout <= 30 and idle_timeout > 0
                and max_runtime > 0 and startup_timeout > 0 and 0 < max_asset_bytes <= max_session_bytes
                and 0 <= probe_cache_size <= 2048 and probe_cache_ttl > 0):
            raise ValueError('invalid remux limits')
        self.origin = input_origin
        self.request_secret = request_secret
        self.max_sessions = max_sessions
        self.idle_timeout = idle_timeout
        self.compat_enabled = os.environ.get('WHOVISION_4K_TRANSCODE_ENABLED','true').strip().lower() in ('true','1','yes','on')
        self.compat_jobs = _env_int('WHOVISION_4K_TRANSCODE_MAX_JOBS',1,1,4)
        self.compat_threads = _env_int('WHOVISION_4K_TRANSCODE_THREADS',2,1,4)
        self.compat_height = _env_int('WHOVISION_4K_COMPAT_MAX_HEIGHT',720,360,1080)
        self.startup_timeout = startup_timeout
        self.max_runtime = max_runtime
        self.max_session_bytes = max_session_bytes
        self.max_asset_bytes = max_asset_bytes
        self.probe_timeout = probe_timeout
        self.probe_cache_size = probe_cache_size
        self.probe_cache_ttl = probe_cache_ttl
        self.ffmpeg, self.ffprobe = ffmpeg, ffprobe
        self._temp = tempfile.TemporaryDirectory(prefix='wv-vod-remux-', dir=temp_root)
        self._lock = threading.RLock()
        self._probing = threading.BoundedSemaphore(2)
        self._cache = OrderedDict()
        self._probe_flights: dict[bytes,_ProbeFlight] = {}
        self._initial_burst: bool | None = None
        self._sessions: dict[str,_Session] = {}
        self._failures = OrderedDict()
        self._compat_recovery = OrderedDict()
        self._closed = threading.Event()
        self._worker: threading.Thread | None = None
        self._env = {'PATH':os.defpath,'LANG':'C','LC_ALL':'C','no_proxy':'*'}
        if os.getenv('PATH'):
            self._env['PATH']=os.environ['PATH']

    def _validate(self, input_url: str, *, live=False) -> str:
        if (not isinstance(input_url,str) or not input_url.startswith(self.origin) or
                not (_LIVE_TICKET if live else _TICKET).fullmatch(input_url[len(self.origin):])):
            raise RemuxError('invalid_input')
        return input_url

    def _input(self, url: str, *, demuxer='', startup=False, startup_job=None) -> list[str]:
        args = ['-max_alloc',str(96*_MIB),'-protocol_whitelist','http,tcp',
                '-format_whitelist',_DEMUXERS,'-max_streams','40',
                '-max_redirects','0','-rw_timeout','11000000' if startup else '5000000']
        if self.request_secret:
            headers=f'X-WV-Remux-Input: {self.request_secret}\r\n'
            if startup_job is not None:headers+=f'X-WV-Remux-Job: {startup_job}\r\n'
            args += ['-headers',headers]
        return args + (['-f',demuxer] if demuxer in ('matroska','mov','mpegts') else []) + ['-i',url]

    def _bounded_probe_output(self, args: list[str], stats: dict, *, timeout=None, collect_info=False) -> bytes:
        cap, result, errors = 2*_MIB, bytearray(), bytearray()
        deadline = time.monotonic() + (self.probe_timeout if timeout is None else timeout)
        process = subprocess.Popen(args, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,env=self._env)
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                selector.register(process.stderr, selectors.EVENT_READ)
                while selector.get_map():
                    left = deadline-time.monotonic()
                    if left <= 0:
                        raise RemuxError('probe_timeout')
                    for pipe,_ in selector.select(left):
                        chunk = os.read(pipe.fd,65536)
                        if not chunk:
                            selector.unregister(pipe.fileobj)
                        elif pipe.fileobj is process.stderr:
                            errors.extend(chunk)
                            del errors[:-8192]
                        else:
                            result.extend(chunk)
                            if len(result) > cap:
                                raise RemuxError('probe_failed')
            rc = process.wait(timeout=max(0,deadline-time.monotonic()))
            if not result or rc:
                raise RemuxError('probe_failed')
            return bytes(result)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            stats.update(exit_code=process.returncode, stderr_summary=_stderr_class(errors),
                         bytes=len(result), segments=0)
            if collect_info:
                # Read only fixed format markers. Raw stderr stays in process.
                m=re.search(rb'Duration: (\d{2}):(\d{2}):(\d{2}\.\d+)',errors)
                if m:stats['input_duration']=int(m[1])*3600+int(m[2])*60+float(m[3])
                stats['input_dovi']=bool(re.search(rb'dovi|dolby vision|dvhe|dvh1',errors,re.I))
            process.stdout.close()
            process.stderr.close()

    @staticmethod
    def _show_media():
        return ['-show_data','-show_entries',
            'format=format_name,duration:stream=codec_name,codec_type,codec_tag_string,'
            'profile,level,pix_fmt,extradata,channels,duration,width,height,color_transfer,'
            'color_primaries:stream_disposition=attached_pic:stream_side_data=side_data_type,'
            'dv_profile,dv_bl_signal_compatibility_id,bl_present_flag','-of','json']

    def _recover_container(self,url):
        # One extra bounded, stream-copy attempt. The format hint is derived
        # only from our own progressive resource, never an arbitrary user flag.
        hint='matroska' if url.endswith(('.mkv','.webm')) else ''
        stats={}
        clip=self._bounded_probe_output([self.ffmpeg,'-hide_banner','-nostdin','-loglevel','info',
            '-probesize','8388608','-analyzeduration','4500000',*self._input(url,demuxer=hint),
            '-map','0:V:0','-map','0:a:0?','-c','copy','-frames:v','1',
            '-f','matroska','pipe:1'],stats,timeout=4,collect_info=True)
        with tempfile.NamedTemporaryFile(dir=self._temp.name,suffix='.mkv') as sample:
            sample.write(clip)
            sample.flush()
            desc=self._bounded_probe_output([self.ffprobe,'-hide_banner','-loglevel','error',
                '-protocol_whitelist','file','-f','matroska','-i',sample.name,*self._show_media()],{},timeout=1)
        info=_media_info(json.loads(desc))
        # The duration of the artificial fragment is NOT the title duration.
        # A reported Dolby Vision stream without confirmed base is still blocked.
        return replace(info,duration=_duration(stats.get('input_duration')),container='matroska' if hint else '',
                       dolby_vision_requires_decoder=info.dolby_vision_requires_decoder or
                       bool(stats.get('input_dovi') and info.dolby_vision_compatibility_id not in (1,2,4,6)),
                       recovered_input=True,demuxer_hint=hint)

    def cached_probe(self,cache_key):
        with self._lock:
            key=hashlib.sha256(cache_key.encode()).digest()
            record=self._cache.get(key)
            if record and time.monotonic()-record[0]<self.probe_cache_ttl:
                self._cache.move_to_end(key)
                return record[1]
        return None

    def probe(self, input_url: str, *, cache_key: str | None = None) -> MediaInfo:
        url = self._validate(input_url)
        key = hashlib.sha256((cache_key if isinstance(cache_key,str) and 0 < len(cache_key) <= 512 else url).encode()).digest()
        with self._lock:
            if self._closed.is_set():
                raise RemuxError('closed')
            record = self._cache.get(key)
            if record and time.monotonic()-record[0] < self.probe_cache_ttl:
                self._cache.move_to_end(key)
                log_outcome('probe','cached')
                return record[1]
            flight = self._probe_flights.get(key)
            leader = flight is None
            if leader:
                if not self._probing.acquire(blocking=False):
                    log_outcome('probe','failed','probe_busy')
                    raise RemuxError('probe_busy')
                flight = self._probe_flights[key] = _ProbeFlight()
        if not leader:
            if not flight.done.wait(self.probe_timeout+5.5):
                raise RemuxError('probe_timeout')
            if flight.info is None:
                raise RemuxError(flight.failure)
            log_outcome('probe','shared')
            return flight.info
        stats = {'exit_code':None,'stderr_summary':'none','bytes':0,'segments':0}
        info, reason, began = None, 'probe_failed', time.monotonic()
        try:
            try:
                output = self._bounded_probe_output([
                    self.ffprobe,'-hide_banner','-loglevel','error','-probesize','1048576',
                    '-analyzeduration','1000000',*self._input(url),*self._show_media()], stats)
                info = _media_info(json.loads(output))
            except RemuxError as error:
                if error.code not in ('probe_failed','unrecognized_video') or stats.get('stderr_summary') not in (
                        'container_unsupported','invalid_media'):
                    raise
                log_outcome('probe','recovering','container_unsupported',metrics=_metrics(**stats))
                try:
                    info=self._recover_container(url)
                    stats.update(exit_code=0,stderr_summary='none',recovered_input=True)
                except (OSError,ValueError,RemuxError,subprocess.SubprocessError):
                    raise RemuxError('container_unsupported') from None
        except FileNotFoundError:
            reason = 'probe_unavailable'
        except OSError:
            reason = 'probe_start_failed'
        except subprocess.TimeoutExpired:
            reason = 'probe_timeout'
        except RemuxError as error:
            reason = error.code
        except (ValueError, TypeError, AttributeError, OverflowError):
            reason = 'probe_failed'
        finally:
            if info is None and stats.get('stderr_summary')=='input_rate_limited':reason='upstream_rate_limited'
            with self._lock:
                if self._closed.is_set():
                    info, reason = None, 'closed'
                if info is not None:
                    self._cache[key] = (time.monotonic(),info)
                    self._cache.move_to_end(key)
                    while len(self._cache) > self.probe_cache_size:
                        self._cache.popitem(last=False)
                flight.info, flight.failure = info, reason
                del self._probe_flights[key]
                self._probing.release()
                flight.done.set()
        stats['elapsed_ms'] = round((time.monotonic()-began)*1000)
        if info is None:
            log_outcome('probe','failed',reason,metrics=_metrics(**stats))
            raise RemuxError(reason)
        log_outcome('probe','ready','dolby_vision_requires_decoder' if info.dolby_vision_requires_decoder else None,
                    metrics=_metrics(info,**stats))
        return info

    def _can_burst(self) -> bool:
        # FFmpeg 5 does not provide this option. Inspect only the known
        # executable (not test/custom wrappers) and fall back to normal pacing.
        if self._initial_burst is None:
            self._initial_burst = False
            if self.ffmpeg == 'ffmpeg':
                try:
                    help_text = subprocess.check_output([self.ffmpeg,'-hide_banner','-h','full'],
                        stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=self._env,timeout=0.75)
                    self._initial_burst = b'-readrate_initial_burst ' in help_text
                except (OSError, subprocess.SubprocessError):
                    pass
        return self._initial_burst

    def check_compat_recovery(self, scope):
        """Refuse a new encoder start during bounded local recovery."""
        if scope is None:return
        with self._lock:
            remaining=self._compat_recovery.get(scope,0)-time.monotonic()
            if remaining>0:
                raise RemuxError('compat_start_cooldown',metrics={'retry_after_ms':math.ceil(remaining*1000)})
            self._compat_recovery.pop(scope,None)

    def start_live(self, input_url: str, *, owner) -> str:
        # Live HTTP sources are always read by the existing authenticated
        # loopback relay. Opening FFprobe first would consume a second stream.
        if not owner or not self.request_secret:
            raise RemuxError('invalid_input')
        return self.start(input_url, None, owner=owner, _live=True)

    def start(self, input_url: str, info: MediaInfo | None, *, offset=0, owner=None, compat=False, device=None, legacy=False, recovery_scope=None, _live=False) -> str:
        url = self._validate(input_url,live=_live)
        if not _live and (not isinstance(info,MediaInfo) or info.video_codec not in ('h264','hevc')):
            raise RemuxError('unsupported_video')
        if not _live and info.dolby_vision_requires_decoder:
            raise RemuxError('dolby_vision_requires_decoder')
        if compat:
            if not self.compat_enabled:
                raise RemuxError('compat_disabled')
            if (not device or not owner or info.width<1 or info.height<1 or
                    (info.width<=1920 and info.height<=1080) or info.width*info.height>4096*2160):
                raise RemuxError('compat_unsupported')
        if (type(offset) not in (int,float) or not math.isfinite(offset) or offset < 0 or
                offset > 172800 or (offset and (info.duration is None or offset >= info.duration))):
            raise RemuxError('invalid_offset')
        with self._lock:
            if self._closed.is_set():
                raise RemuxError('closed')
            self._expire()
            if compat:self.check_compat_recovery(recovery_scope)
            jobs=[s for s in self._sessions.values() if s.compat_device is not None]
            if compat and (len(jobs)>=self.compat_jobs or any(s.compat_device==device or s.owner==owner for s in jobs)):
                log_outcome('compat_slot','refused','compat_busy',metrics={'layer':'3_server_h264_compat'})
                raise RemuxError('compat_busy')
            if not compat and len(self._sessions)-len(jobs)>=self.max_sessions:
                raise RemuxError('busy')
            if shutil.disk_usage(self._temp.name).free < 128*_MIB:
                raise RemuxError('storage')
            session_id = secrets.token_urlsafe(24)
            directory = Path(tempfile.mkdtemp(prefix='session-',dir=self._temp.name))
            legacy=bool(_live or compat and legacy)
            args = [self.ffmpeg,'-hide_banner','-loglevel','error','-nostdin',
                    '-fflags','+genpts','-threads','1', *([] if _live else ['-readrate','1.0']),
                    '-probesize','8388608' if info and info.recovered_input else '1048576',
                    '-analyzeduration','4500000' if info and info.recovered_input else '1000000']
            if not _live and self._can_burst():
                # Allow only the first short GOP to arrive unthrottled for
                # compatibility output; keep subsequent input paced at 1x.
                args += ['-readrate_initial_burst','2.5' if compat else '4']
            if offset:
                args += ['-ss',f'{offset:.3f}']
            if compat:
                args += ['-filter_threads','1']
            args += [*self._input(url,demuxer='mpegts' if _live else info.demuxer_hint,startup=True,startup_job=session_id if compat else None),'-map','0:V:0','-map','0:a:0?','-sn','-dn',
                     '-map_metadata','-1','-map_chapters','-1']
            if compat:
                args += _compat_output(info,min(720,self.compat_height) if legacy else self.compat_height,self.compat_threads,legacy=legacy)
            else:
                args += ['-c:v','copy']
            if not _live and not compat and info.video_codec == 'hevc':
                args += ['-tag:v','hvc1']
            if _live or not compat and info.audio_compatible:
                args += ['-c:a','copy']
            elif not compat and info.audio_codec:
                args += ['-c:a','aac','-ac','2','-b:a','192k','-threads:a','1']
            args += ['-max_muxing_queue_size','256','-muxing_queue_data_threshold',str(16*_MIB),
                     '-max_interleave_delta','2000000','-f','hls','-hls_time','2','-hls_list_size','6' if _live else '12',
                     '-hls_delete_threshold','2','-hls_segment_type','mpegts' if legacy else 'fmp4',
                     '-hls_flags','delete_segments+independent_segments+temp_file',
                     '-hls_segment_filename','seg-%06d.ts' if legacy else 'seg-%06d.m4s']
            if not legacy:args += ['-hls_fmp4_init_filename','init.mp4']
            args.append('index.m3u8')
            began = time.monotonic()
            process = None
            try:
                process = subprocess.Popen(args, cwd=directory,stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,env=self._env)
                os.set_blocking(process.stderr.fileno(),False)
            except FileNotFoundError:
                shutil.rmtree(directory, ignore_errors=True)
                raise RemuxError('ffmpeg_unavailable',metrics=_metrics(
                    info,exit_code=None,elapsed_ms=round((time.monotonic()-began)*1000),
                    bytes=0,segments=0,stderr_summary='none')) from None
            except OSError:
                # A failure after spawn (e.g. setting nonblocking stderr) must not
                # leave a process behind without a tracked session.
                if process is not None:
                    process.kill()
                    process.wait()
                    process.stderr.close()
                shutil.rmtree(directory, ignore_errors=True)
                raise RemuxError('start_failed',metrics=_metrics(
                    info,exit_code=process.returncode if process is not None else None,
                    elapsed_ms=round((time.monotonic()-began)*1000),
                    bytes=0,segments=0,stderr_summary='none')) from None
            now = time.monotonic()
            self._sessions[session_id] = _Session(process,directory,owner,now,now,info,
                                                compat_device=device if compat else None,legacy_transport=legacy,last_progress=now,
                                                recovery_scope=recovery_scope if compat else None,live=_live)
            if compat:
                log_outcome('compat_slot','opened',metrics={'layer':'3_server_h264_compat'})
            if self._worker is None:
                self._worker = threading.Thread(target=self._watch,daemon=True,name='wv-vod-remux-reaper')
                self._worker.start()
            return session_id

    def _terminate(self, s: _Session) -> None:
        if s.process.poll() is None:
            try:
                s.process.terminate()
                s.process.wait(timeout=.35)
            except subprocess.TimeoutExpired:
                s.process.kill()
                s.process.wait()
            except ProcessLookupError:
                s.process.wait()

    def _drop(self, sid: str) -> None:
        s = self._sessions.pop(sid)
        self._terminate(s)
        self._stderr(s)
        s.process.stderr.close()
        shutil.rmtree(s.path, ignore_errors=True)
        if s.compat_device is not None:
            log_outcome('compat_slot','closed',metrics={'layer':'3_server_h264_compat',
                'elapsed_ms':round((time.monotonic()-s.opened)*1000)})

    def _expire(self) -> None:
        now = time.monotonic()
        for sid, s in list(self._sessions.items()):
            lease=max(s.touched,s.last_progress) if s.compat_device is not None and not s.ready else s.touched
            if now-lease >= (min(25,self.idle_timeout) if s.compat_device is not None or s.live else self.idle_timeout) or now-s.opened >= self.max_runtime:
                self._drop(sid)
        for sid, entry in list(self._failures.items()):
            if now >= entry[2]:
                self._failures.pop(sid,None)

    @staticmethod
    def _stderr(s: _Session) -> None:
        # The child can include upstream input URLs in errors. Drain a bounded
        # chunk each tick; only the fixed classification below can leave here.
        try:
            chunk=os.read(s.process.stderr.fileno(),65536)
        except (BlockingIOError,OSError):
            return
        s.stderr.extend(chunk)
        del s.stderr[:-8192]

    @staticmethod
    def _process_failure(s: _Session) -> str:
        label = _stderr_class(s.stderr)
        if label=='input_rate_limited':return 'upstream_rate_limited'
        if label=='out_of_memory':return 'ffmpeg_oom'
        if s.process.returncode==-signal.SIGKILL:return 'ffmpeg_killed'
        return label if label in ('audio_unsupported','container_unsupported') else 'ffmpeg_failed'

    @staticmethod
    def _session_stats(s: _Session) -> dict:
        size, nseg = 0, 0
        try:
            for asset in s.path.iterdir():
                try:
                    meta = asset.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(meta.st_mode):
                    size += meta.st_size
                    if _ASSET.fullmatch(asset.name) and asset.name.endswith(('.m4s','.ts')) and meta.st_size:
                        nseg += 1
        except OSError:
            pass
        return _metrics(s.info, elapsed_ms=round((time.monotonic()-s.opened)*1000),
                        bytes=size, segments=nseg, input_bytes=s.input_bytes, exit_code=s.process.poll(),
                        stderr_summary=_stderr_class(s.stderr),
                        **({'layer':'live_ts_copy','transport':'mpegts'} if s.live else {}))

    @staticmethod
    def _compatible_asset(path, size, *, kind, legacy):
        # Check container framing, not decode capability. Only read headers,
        # even for large fMP4 boxes; the transport is generated by FFmpeg.
        try:
            with path.open('rb') as stream:
                if legacy:
                    packets=stream.read(188*3)
                    return size%188==0 and len(packets)==188*3 and packets[::188]==b'\x47'*3
                required=(b'ftyp',b'moov') if kind=='init_segment' else (b'moof',b'mdat')
                seen=[]
                offset=0
                for _ in range(32):
                    if offset+8>size:break
                    stream.seek(offset)
                    header=stream.read(8)
                    span=int.from_bytes(header[:4],'big')
                    width=8
                    if span==1:
                        span=int.from_bytes(stream.read(8),'big')
                        width=16
                    if span<width or offset+span>size:return False
                    if span>width and header[4:8] in required:seen.append(header[4:8])
                    offset+=span
                    if tuple(seen)==required:return True
        except OSError:
            pass
        return False

    def _initial_package(self, s: _Session) -> str | None:
        try:
            with (s.path/'index.m3u8').open('rb') as stream:
                data=stream.read(_MANIFEST_MAX+1)
        except OSError:
            return 'manifest_missing'
        if not data:return 'manifest_empty'
        if len(data)>_MANIFEST_MAX:return 'manifest_too_large'
        if not data.startswith(b'#EXTM3U') or not s.legacy_transport and b'#EXT-X-MAP:URI="init.mp4"' not in data:
            return 'manifest_invalid'
        first=_FIRST_FRAGMENT.search(data)
        if not first or b'#EXTINF:' not in data:
            return 'first_segment_missing'
        names=[(first[0].decode('ascii'),'first_segment')]
        if s.compat_device is not None or s.live:
            # Reject the first manifest entry rather than skipping an invalid
            # reference to pick up a later segment which HLS.js will not start on.
            lines=data.splitlines()
            uris=[line for line in lines if line and not line.startswith(b'#')]
            suffix=b'ts' if s.legacy_transport else b'm4s'
            segment_line=lines.index(first[0])
            if (lines[0]!=b'#EXTM3U' or not uris or uris[0]!=first[0] or
                    not all(re.fullmatch(rb'seg-[0-9]{6}\.'+suffix,line) for line in uris) or
                    not re.fullmatch(rb'#EXTINF:[0-9]+(?:\.[0-9]+)?,.*',lines[segment_line-1]) or
                    not re.search(rb'^#EXT-X-TARGETDURATION:[1-9][0-9]*$',data,re.M)):
                return 'manifest_invalid'
        if not s.legacy_transport:names.insert(0,('init.mp4','init_segment'))
        for name,kind in names:
            path=s.path/name
            try:
                meta=path.lstat()
            except OSError:
                return kind+'_missing'
            if not stat.S_ISREG(meta.st_mode):return kind+'_missing'
            if not meta.st_size:return kind+'_empty'
            if meta.st_size>self.max_asset_bytes:return 'output_limit'
            if (s.compat_device is not None or s.live) and not self._compatible_asset(
                    path,meta.st_size,kind=kind,legacy=s.legacy_transport):
                return kind+'_invalid'
        return None

    def _fail(self, sid, s, reason, *, details=None):
        metrics = self._session_stats(s)
        if details:metrics.update(details)
        self._drop(sid)
        label=_stderr_class(s.stderr)
        if (s.recovery_scope is not None and not s.ready and reason!='upstream_rate_limited'
                and label!='input_rate_limited'):
            # Persist independently of the job tombstone: a client STOP is
            # acknowledgement/cleanup, not permission to reopen the encoder.
            self._compat_recovery[s.recovery_scope]=time.monotonic()+5
            self._compat_recovery.move_to_end(s.recovery_scope)
            while len(self._compat_recovery)>128:self._compat_recovery.popitem(last=False)
            metrics['retry_after_ms']=5000
        rc=s.process.returncode
        # SIGKILL can be an OOM, a supervisor stop, or our own timeout cleanup.
        # Never infer OOM from the signal, or label our own cleanup as a crash.
        if reason=='ffmpeg_killed' and label in ('none','unclassified'):label='process_sigkill'
        metrics.update(exit_code=rc,stderr_summary=label)
        if s.compat_device is not None:
            metrics.update(layer='3_server_h264_compat',transport='mpegts' if s.legacy_transport else 'fmp4')
        self._failures[sid]=(s.owner,reason,time.monotonic()+60)
        while len(self._failures)>128:self._failures.popitem(last=False)
        log_outcome('start' if not s.ready else 'segment','failed',reason,metrics=metrics)

    def _refresh(self, sid, s):
        self._stderr(s)
        rc=s.process.poll()
        if rc not in (None,0) or (s.live and rc==0):
            self._fail(sid,s,self._process_failure(s))
            return
        if not s.ready:
            why=self._initial_package(s)
            if not why:
                s.ready=True
                metrics=self._session_stats(s)
                if s.compat_device is not None:metrics['layer']='3_server_h264_compat'
                log_outcome('start','ready',metrics=metrics)
            elif rc==0 or self._startup_expired(s):
                if rc is None and why=='manifest_missing':why='remux_startup_timeout'
                self._fail(sid,s,why)

    def _startup_expired(self,s):
        now=time.monotonic()
        if s.compat_device is None:return now-s.opened>=self.startup_timeout
        self._record_progress(s,now)
        return now-s.last_progress>=self.startup_timeout or now-s.opened>=45

    def _record_progress(self,s,now):
        size,segments=0,0
        try:assets=list(s.path.iterdir())
        except OSError:return
        for asset in assets:
            if _ASSET.fullmatch(asset.name) or asset.name.endswith(('.m4s.tmp','.ts.tmp')):
                try:n=asset.stat().st_size
                except OSError:continue
                size+=n
                if n and asset.name.endswith(('.m4s','.ts')):segments+=1
        if size>s.output_bytes or segments>s.output_segments:
            s.output_bytes=max(size,s.output_bytes)
            s.output_segments=max(segments,s.output_segments)
            s.last_progress=now

    def progress(self,sid,*,owner=None):
        with self._lock:
            s=self._owned(sid,owner)
            if not s or s.compat_device is None:return {}
            self._record_progress(s,time.monotonic())
            return {'bytes':s.output_bytes,'segments':s.output_segments,'input_bytes':s.input_bytes}

    def confirm_input(self, sid, owner, count):
        # Signal only bytes the authenticated relay actually wrote to this
        # compatibility child. Inspection and an unrelated request cannot
        # extend this clock. _startup_expired retains the 45s hard ceiling.
        with self._lock:
            s=self._owned(sid,owner)
            if s and s.compat_device is not None and not s.ready and count>0:
                s.input_bytes+=count
                s.last_progress=time.monotonic()

    def _watch(self) -> None:
        while not self._closed.wait(.2):
            with self._lock:
                self._expire()
                for sid,s in list(self._sessions.items()):
                    self._refresh(sid,s)
                    if sid not in self._sessions:continue
                    try:
                        size=0
                        for asset in s.path.iterdir():
                            n=asset.stat().st_size
                            size+=n
                            if n>self.max_asset_bytes or size>self.max_session_bytes:
                                self._fail(sid,s,'output_limit')
                                break
                    except FileNotFoundError:
                        # FFmpeg renames and prunes segments while rolling.
                        continue
                    except OSError:
                        self._fail(sid,s,'storage')

    def _owned(self, session_id: str, owner):
        if not isinstance(session_id,str) or len(session_id) != 32:
            return None
        s = self._sessions.get(session_id)
        return s if s is not None and s.owner == owner else None

    def abort_provider_limit(self,session_id,*,owner,retry_after_ms):
        # Retain the typed failure tombstone so successive polls classify
        # this as an upstream limit even after releasing the encoder slot.
        with self._lock:
            job=self._owned(session_id,owner)
            if job:
                self._fail(session_id,job,'upstream_rate_limited',details={
                    'upstream_status':429,'retry_after_ms':retry_after_ms})

    def input_starting(self, session_id: str, *, owner=None) -> bool:
        # Passive: used under the input condition and must not clean up jobs
        # synchronously or touch their expiry/first-segment deadline.
        with self._lock:
            job=self._owned(session_id,owner)
            return bool(job and not job.ready and job.process.poll() is None)

    def result(self, session_id: str, *, owner=None) -> tuple[str,str | None]:
        if not isinstance(session_id,str):
            return 'missing',None
        with self._lock:
            self._expire()
            s=self._owned(session_id,owner)
            if s:
                self._refresh(session_id,s)
                if session_id in self._sessions:
                    if s.compat_device is None and not s.live:s.touched=time.monotonic()
                    return ('ready' if s.ready else 'starting'),None
            failed=self._failures.get(session_id)
            if failed and failed[0]==owner:
                return 'failed',failed[1]
            return 'missing',None

    def status(self, session_id: str, *, owner=None) -> str:
        state,_=self.result(session_id,owner=owner)
        if state!='ready':return state
        with self._lock:
            s=self._owned(session_id,owner)
            return ('finished' if s.process.poll()==0 else 'running') if s else 'missing'

    def open(self, session_id: str, name: str, *, owner=None) -> BinaryIO | None:
        if not isinstance(name,str) or not _ASSET.fullmatch(name):
            return None
        with self._lock:
            self._expire()
            s = self._owned(session_id,owner)
            if not s:return None
            if not s.ready or s.process.poll() not in (None,0):
                self._refresh(session_id,s)
            if not s.ready or session_id not in self._sessions:return None
            try:
                fd = os.open(s.path/name,os.O_RDONLY | os.O_NONBLOCK | getattr(os,'O_NOFOLLOW',0))
            except OSError:
                return None
            try:
                meta = os.fstat(fd)
                cap = _MANIFEST_MAX if name == 'index.m3u8' else self.max_asset_bytes
                if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= cap:
                    os.close(fd)
                    return None
                stream = os.fdopen(fd,'rb')
            except (OSError,ValueError):
                os.close(fd)
                return None
            if s.compat_device is None and not s.live or name.startswith('seg-'):
                s.touched = time.monotonic()
            return stream

    def read(self, session_id: str, name: str, *, owner=None) -> bytes | None:
        """Convenience for bounded control/playlist reads; stream media with open."""
        stream = self.open(session_id,name,owner=owner)
        if stream is None:
            return None
        with stream:
            return stream.read() if os.fstat(stream.fileno()).st_size <= _MIB else None

    def stop(self, session_id: str, *, owner=None) -> bool:
        with self._lock:
            session=self._owned(session_id,owner)
            if session is not None:
                self._drop(session_id)
                log_outcome('start','stopped',metrics={'layer':'live_ts_copy'} if session.live else None)
                return True
            failed=self._failures.get(session_id)
            if not failed or failed[0]!=owner:return False
            self._failures.pop(session_id,None)
            return True

    def close(self) -> None:
        self._closed.set()
        with self._lock:
            for session_id in list(self._sessions):
                self._drop(session_id)
            self._cache.clear()
            self._failures.clear()
            self._temp.cleanup()
