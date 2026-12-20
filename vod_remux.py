"""Bounded, on-demand HLS/fMP4 packaging, using only local media relay input.

The engine copies video; it never attempts to repair an unsupported video
codec by transcoding it. Only compatible AAC audio is copied. Other audio
is converted to stereo AAC. Callers must authenticate the original relay
ticket and owner before using this module.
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
import stat
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit


_TICKET = re.compile(r'/api/device/tv-media/native/[A-Za-z0-9_-]{43}/[a-f0-9]{32}\.(?:mkv|mp4|m4v|webm|avi|mov|mpg|mpeg|ts)\Z')
_ASSET = re.compile(r'(?:index\.m3u8|init\.mp4|seg-[0-9]{6}\.m4s)\Z')
_SECRET = re.compile(r'[A-Za-z0-9_-]{20,128}\Z')
_DEMUXERS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mpegts,mpeg,avi,flv'
_MIB = 1024 * 1024


class RemuxError(Exception):
    def __init__(self, code: str):
        self.code = code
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
class _Session:
    process: subprocess.Popen
    path: Path
    owner: object
    opened: float
    touched: float
    failed: bool = False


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
    return MediaInfo(video['codec_name'],audio_name,source.get('format_name') or '',
                     _duration(source.get('duration')) or _duration(video.get('duration')),
                     video.get('codec_tag_string') or '',video.get('profile') or '',
                     int(video.get('level') or 0),video.get('pix_fmt') or '',
                     _codec_string(video),audio_rfc,audio_ok,int(video.get('width') or 0),
                     int(video.get('height') or 0),video.get('color_transfer') or '',
                     video.get('color_primaries') or '')


class RemuxEngine:
    """Loopback-only demux and packaging with owned, bounded rolling sessions.

    For a seek beyond the generated playlist, clients explicitly start a new
    remux at an offset. Offsets are subject to source seeking and keyframes.
    """

    def __init__(self, input_origin: str, *, temp_root=None, max_sessions=2,
                 idle_timeout=90, max_runtime=14400, probe_timeout=5, ffmpeg='ffmpeg',
                 ffprobe='ffprobe', request_secret=None, max_session_bytes=480*_MIB,
                 max_asset_bytes=96*_MIB, probe_cache_size=128, probe_cache_ttl=1200,
                 startup_timeout=18):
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
        self._sessions: dict[str,_Session] = {}
        self._closed = threading.Event()
        self._worker: threading.Thread | None = None
        self._env = {'PATH':os.defpath,'LANG':'C','LC_ALL':'C','no_proxy':'*'}
        if os.getenv('PATH'):
            self._env['PATH']=os.environ['PATH']

    def _validate(self, input_url: str) -> str:
        if (not isinstance(input_url,str) or not input_url.startswith(self.origin) or
                not _TICKET.fullmatch(input_url[len(self.origin):])):
            raise RemuxError('invalid_input')
        return input_url

    def _input(self, url: str) -> list[str]:
        args = ['-max_alloc',str(96*_MIB),'-protocol_whitelist','http,tcp',
                '-format_whitelist',_DEMUXERS,'-max_streams','40',
                '-max_redirects','0','-rw_timeout','5000000']
        if self.request_secret:
            args += ['-headers',f'X-WV-Remux-Input: {self.request_secret}\r\n']
        return args + ['-i',url]

    def _bounded_probe_output(self, args: list[str]) -> bytes:
        cap, result = 2*_MIB, bytearray()
        deadline = time.monotonic() + self.probe_timeout
        process = subprocess.Popen(args, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,env=self._env)
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    left = deadline-time.monotonic()
                    if left <= 0 or not selector.select(left):
                        raise RemuxError('probe_timeout')
                    chunk = os.read(process.stdout.fileno(),min(65536,cap-len(result)+1))
                    if not chunk:
                        break
                    result.extend(chunk)
                    if len(result) > cap:
                        raise RemuxError('probe_failed')
            if not result or process.wait(timeout=max(0,deadline-time.monotonic())):
                raise RemuxError('probe_failed')
            return bytes(result)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()

    def probe(self, input_url: str, *, cache_key: str | None = None) -> MediaInfo:
        url = self._validate(input_url)
        key = hashlib.sha256((cache_key if isinstance(cache_key,str) and 0 < len(cache_key) <= 512 else url).encode()).digest()
        with self._lock:
            if self._closed.is_set():
                raise RemuxError('closed')
            record = self._cache.get(key)
            if record and time.monotonic()-record[0] < self.probe_cache_ttl:
                self._cache.move_to_end(key)
                return record[1]
        if not self._probing.acquire(blocking=False):
            raise RemuxError('busy')
        try:
            output = self._bounded_probe_output([
                self.ffprobe,'-hide_banner','-loglevel','error','-probesize','2097152',
                '-analyzeduration','1500000',*self._input(url),'-show_data','-show_entries',
                'format=format_name,duration:stream=codec_name,codec_type,codec_tag_string,'
                'profile,level,pix_fmt,extradata,channels,duration,width,height,color_transfer,'
                'color_primaries:stream_disposition=attached_pic',
                '-of','json'])
            info = _media_info(json.loads(output))
        except subprocess.TimeoutExpired:
            raise RemuxError('probe_timeout') from None
        except FileNotFoundError:
            raise RemuxError('unavailable') from None
        except (OSError, ValueError, TypeError, AttributeError):
            raise RemuxError('probe_failed') from None
        finally:
            self._probing.release()
        with self._lock:
            if self._closed.is_set():
                raise RemuxError('closed')
            self._cache[key] = (time.monotonic(),info)
            self._cache.move_to_end(key)
            while len(self._cache) > self.probe_cache_size:
                self._cache.popitem(last=False)
        return info

    def start(self, input_url: str, info: MediaInfo, *, offset=0, owner=None) -> str:
        url = self._validate(input_url)
        if not isinstance(info,MediaInfo) or info.video_codec not in ('h264','hevc'):
            raise RemuxError('unsupported_video')
        if (type(offset) not in (int,float) or not math.isfinite(offset) or offset < 0 or
                offset > 172800 or (offset and (info.duration is None or offset >= info.duration))):
            raise RemuxError('invalid_offset')
        with self._lock:
            if self._closed.is_set():
                raise RemuxError('closed')
            self._expire()
            if len(self._sessions) >= self.max_sessions:
                raise RemuxError('busy')
            if shutil.disk_usage(self._temp.name).free < 128*_MIB:
                raise RemuxError('storage')
            session_id = secrets.token_urlsafe(24)
            directory = Path(tempfile.mkdtemp(prefix='session-',dir=self._temp.name))
            args = [self.ffmpeg,'-hide_banner','-loglevel','error','-nostdin',
                    '-fflags','+genpts','-threads','1','-readrate','1.0']
            if offset:
                args += ['-ss',f'{offset:.3f}']
            args += [*self._input(url),'-map','0:V:0','-map','0:a:0?','-sn','-dn',
                     '-map_metadata','-1','-map_chapters','-1','-c:v','copy']
            if info.video_codec == 'hevc':
                args += ['-tag:v','hvc1']
            if info.audio_compatible:
                args += ['-c:a','copy']
            elif info.audio_codec:
                args += ['-c:a','aac','-ac','2','-b:a','192k','-threads:a','1']
            args += ['-max_muxing_queue_size','256','-muxing_queue_data_threshold',str(16*_MIB),
                     '-max_interleave_delta','2000000','-f','hls','-hls_time','3','-hls_list_size','12',
                     '-hls_delete_threshold','2','-hls_segment_type','fmp4',
                     '-hls_flags','delete_segments+independent_segments+temp_file',
                     '-hls_fmp4_init_filename','init.mp4','-hls_segment_filename','seg-%06d.m4s','index.m3u8']
            try:
                process = subprocess.Popen(args, cwd=directory,stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=self._env)
            except FileNotFoundError:
                shutil.rmtree(directory, ignore_errors=True)
                raise RemuxError('unavailable') from None
            except OSError:
                shutil.rmtree(directory, ignore_errors=True)
                raise RemuxError('start_failed') from None
            now = time.monotonic()
            self._sessions[session_id] = _Session(process,directory,owner,now,now)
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
        shutil.rmtree(s.path, ignore_errors=True)

    def _expire(self) -> None:
        now = time.monotonic()
        for sid, s in list(self._sessions.items()):
            if now-s.touched >= self.idle_timeout or now-s.opened >= self.max_runtime:
                self._drop(sid)

    def _watch(self) -> None:
        while not self._closed.wait(.35):
            with self._lock:
                self._expire()
                for s in self._sessions.values():
                    if s.failed:
                        continue
                    rc = s.process.poll()
                    if (rc is not None and rc != 0) or (time.monotonic()-s.opened > self.startup_timeout and
                                                           not (s.path/'index.m3u8').is_file()):
                        s.failed = True
                    try:
                        sizes = (f.stat().st_size for f in s.path.iterdir())
                        size = 0
                        for n in sizes:
                            size += n
                            if n > self.max_asset_bytes or size > self.max_session_bytes:
                                s.failed = True
                                break
                    except OSError:
                        s.failed = True
                    if s.failed:
                        self._terminate(s)
                        shutil.rmtree(s.path,ignore_errors=True)

    def _owned(self, session_id: str, owner):
        if not isinstance(session_id,str) or len(session_id) != 32:
            return None
        s = self._sessions.get(session_id)
        return s if s is not None and s.owner == owner else None

    def status(self, session_id: str, *, owner=None) -> str:
        with self._lock:
            self._expire()
            s = self._owned(session_id,owner)
            if not s:
                return 'missing'
            rc = s.process.poll()
            if s.failed or (rc is not None and rc != 0):
                return 'failed'
            s.touched = time.monotonic()
            if rc == 0:
                return 'finished'
            return 'running' if (s.path/'index.m3u8').is_file() else 'starting'

    def open(self, session_id: str, name: str, *, owner=None) -> BinaryIO | None:
        if not isinstance(name,str) or not _ASSET.fullmatch(name):
            return None
        with self._lock:
            self._expire()
            s = self._owned(session_id,owner)
            if not s or s.failed or s.process.poll() not in (None,0):
                return None
            try:
                fd = os.open(s.path/name,os.O_RDONLY | os.O_NONBLOCK | getattr(os,'O_NOFOLLOW',0))
            except OSError:
                return None
            try:
                meta = os.fstat(fd)
                cap = 64*1024 if name == 'index.m3u8' else self.max_asset_bytes
                if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= cap:
                    os.close(fd)
                    return None
                stream = os.fdopen(fd,'rb')
            except (OSError,ValueError):
                os.close(fd)
                return None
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
            if self._owned(session_id,owner) is None:
                return False
            self._drop(session_id)
            return True

    def close(self) -> None:
        self._closed.set()
        with self._lock:
            for session_id in list(self._sessions):
                self._drop(session_id)
            self._cache.clear()
            self._temp.cleanup()
