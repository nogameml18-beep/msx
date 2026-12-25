"""Bounded SWR snapshots for authorized, revision-scoped Home rails."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from urllib.parse import urlsplit

from home_curator import HOME_MAX_ROWS, valid_art

_LOG = logging.getLogger(__name__)
_CAP = 96
_DISK_CAP = 256
_MAX_BYTES = 600_000
_PUBLIC_ART = re.compile(r'https://image\.tmdb\.org/t/p/(?:original|[wh][0-9]{2,4})/[a-zA-Z0-9_.-]+')
_STATIC_PATH = re.compile(r'/(?:[^/]+/){0,4}(?:art|artwork|assets|covers?|images?|posters?|static|thumbs?|uploads?)/(?:[^/]+/){0,3}[^/]+\.(?:jpe?g|png|webp|avif)$',re.I)
_SAFE_PATH_PART = re.compile(r'[A-Za-z0-9_.-]{1,160}')
_DYNAMIC_PATH = {'live','movie','series','play','stream','get','token','api','playlist','m3u','xtream','auth'}

def public_art(value):
    if not valid_art(value):return False
    if _PUBLIC_ART.fullmatch(value):return True
    try:
        parsed=urlsplit(value)
        if parsed.query or parsed.fragment or parsed.port is not None or not parsed.path.startswith('/'):return False
        # Do not preserve numeric-host aliases which browsers normalize to IPs
        # (for example 127.1 or octal IPv4 forms).
        if not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+',parsed.hostname or '',re.I):return False
        parts=parsed.path.split('/')[1:]
        return bool(_STATIC_PATH.fullmatch(parsed.path) and all(
                    part not in ('.','..') and part.lower() not in _DYNAMIC_PATH and _SAFE_PATH_PART.fullmatch(part)
                    for part in parts))
    except ValueError:return False


_TEXT = {'name':240,'category':240,'category_name':240,'year':10,'genre':120,'duration':32,'plot':350}
# These are catalog identities and presentation fields only. No URLs except
# artwork, and no playback tokens, request credentials, or raw provider blobs.
def snapshot(rows, kind, disk=False):
    out=[]
    for row in rows[:HOME_MAX_ROWS]:
        if not isinstance(row,dict) or row.get('kind')!=kind:continue
        item={'kind':kind}
        for field,limit in _TEXT.items():
            value=row.get(field)
            if not isinstance(value,str):continue
            if disk and field in row.get('_private_fields',()):continue
            if disk and ('://' in value or re.search(r'\b(?:password|username|api[_-]?key|token)=',value,re.I)):continue
            item[field]=value[:limit]
        for field in ('id','seq','added_at','rating'):
            value=row.get(field)
            if isinstance(value,int) and not isinstance(value,bool) or isinstance(value,float) and field=='rating':
                item[field]=value
            elif field=='id' and isinstance(value,str) and re.fullmatch(r'[0-9]{1,18}',value):item[field]=value
        ext=row.get('_extension','')
        if isinstance(ext,str) and re.fullmatch(r'[a-zA-Z0-9]{1,8}',ext):item['_extension']=ext
        art=row.get('logo','')
        if isinstance(art,str) and len(art)<=2048 and (not disk or row.get('_public_logo',True) and public_art(art)):
            item['logo']=art
        if not disk:
            # Browser grants are minted after checking the active revision.
            # Keep source-only art in RAM; it can carry origin query params.
            for field in ('_relay_backdrop','_relay_logo'):
                source=row.get(field) or (row.get('backdrop') if field=='_relay_backdrop' else None)
                if isinstance(source,str) and len(source)<=2048 and source.startswith(('http://','https://')):
                    item[field]=source
            alternatives=row.get('_provider_posters')
            if isinstance(alternatives,(list,tuple)):
                item['_provider_posters']=[value for value in alternatives[:4]
                    if isinstance(value,str) and len(value)<=2048 and value.startswith(('http://','https://'))]
        if not disk and not row.get('_public_logo',True):item['_public_logo']=False
        if not disk and row.get('_private_fields'):item['_private_fields']=row['_private_fields']
        if item.get('name') and ('id' in item or 'seq' in item):out.append(item)
    return out


class HomeCache:
    def __init__(self, directory=None, *, fresh=1200, stale=86400, retry=6, clock=time.time):
        self.directory=Path(directory) if directory else None
        self.fresh,self.stale,self.retry,self.clock=fresh,stale,retry,clock
        self.lock=threading.Lock()
        self.disk_lock=threading.Lock()
        self.rows=OrderedDict()
        self.failed=OrderedDict()
        self.flights={}
        self.workers=ThreadPoolExecutor(max_workers=4,thread_name_prefix='home-curation')

    def request(self, key, calculate, wait=0, *, seed=None):
        # key is validated against the currently selected list and revision
        # by the caller before scheduling and again before serving.
        with self.lock:
            now=self.clock()
            row=self.rows.get(key)
            if row and now-row[0]<=self.stale:
                self.rows.move_to_end(key)
                if now-row[0]<row[2]:return row[1],'warm',False
            else:row=None
            job=self.flights.get(key)
            if job is None and len(self.flights)<8 and now>=self.failed.get(key,-1):
                job=threading.Event()
                self.flights[key]=job
                self.workers.submit(self._refresh,key,calculate,job,row is None,seed)
            if row:return row[1],'stale',job is not None
        if wait and job:
            job.wait(wait)
            with self.lock:
                row=self.rows.get(key)
                if row and self.clock()-row[0]<=self.stale:
                    warm=self.clock()-row[0]<row[2]
                    return row[1],'warm' if warm else 'stale',key in self.flights and not warm
        with self.lock:return [],'cold',key in self.flights

    def _remember(self, key, row):
        self.rows[key]=row
        self.rows.move_to_end(key)
        while len(self.rows)>_CAP:self.rows.popitem(last=False)

    def invalidate(self,owner,revision,mode):
        """Expire the refreshed owner's rails; never reuse a pre-refresh flight."""
        keys=[(owner,revision,variant,kind) for variant in (mode,mode+':family') for kind in ('movie','series')]
        with self.disk_lock:
            with self.lock:
                for key in keys:
                    row=self.rows.get(key)
                    if row:self.rows[key]=(row[0],row[1],0)
                    self.failed.pop(key,None)
                    job=self.flights.pop(key,None)
                    if job:job.set()
            for key in keys:
                file=self._file(key)
                if file:
                    try:file.unlink(missing_ok=True)
                    except OSError:pass

    @staticmethod
    def _owner_tag(owner):
        return hashlib.sha256(owner.encode()).hexdigest()

    def purge(self,owner,revisions=()):
        """Permanently discard retired Home data; never expire into stale mode."""
        revisions=set(revisions)
        keys={(owner,revision,mode,kind) for revision in revisions
              for mode in ('m3u','m3u:family','xtream','xtream:family','legacy','legacy:family')
              for kind in ('movie','series')}
        with self.disk_lock:
            with self.lock:
                keys.update(key for cache in (self.rows,self.failed,self.flights)
                            for key in cache if key[0]==owner)
                for key in keys:
                    self.rows.pop(key,None)
                    self.failed.pop(key,None)
                    job=self.flights.pop(key,None)
                    if job:job.set()
            files={self._file(key) for key in keys}
            # Legacy file names do not expose their owner; remove their known
            # revisions above. New snapshots also identify owner via a digest
            # so older, already-collected revisions are discoverable on disk.
            if self.directory:
                tag=self._owner_tag(owner)
                prefix=('{"purge_tag":"'+tag+'",').encode()
                try:
                    for entry in self.directory.glob('*.json'):
                        try:
                            with entry.open('rb') as handle:
                                if handle.read(len(prefix))==prefix:files.add(entry)
                        except OSError:pass
                    files.update(self.directory.glob('.wv-home-'+tag+'-*.tmp'))
                except OSError:pass
            for file in files-{None}:
                try:file.unlink(missing_ok=True)
                except OSError:pass

    def _file(self,key):
        return self.directory/(hashlib.sha256(json.dumps(key).encode()).hexdigest()+'.json') if self.directory else None

    def _load(self,key):
        file=self._file(key)
        if not file:return None
        try:
            with file.open('rb') as handle:data=handle.read(_MAX_BYTES+1)
            if len(data)>_MAX_BYTES:return None
            value=json.loads(data)
            # Previous policy snapshots can contain already-quarantined art.
            if value.get('home_policy')!=4:return None
            elapsed=self.clock()-value['at']
            if not 0<=elapsed<=self.stale:return None
            rows=snapshot(value['rows'],key[-1],disk=True)
            return (value['at'],rows,self.fresh if value.get('home_policy')==4 and not value.get('private_art') and all(r.get('logo') for r in rows) else 0) if rows else None
        except (OSError,ValueError,TypeError,KeyError,OverflowError):return None

    def _save(self,key,row,job=None):
        file=self._file(key)
        if not file:return
        # Only persist static artwork without signed or provider URL paths.
        # An artless disk snapshot is still useful
        # as text; refresh immediately after loading it to recover richer artwork.
        tag=self._owner_tag(key[0])
        private_art=any(r.get('_relay_backdrop') or r.get('_provider_posters') or
                        r.get('_relay_logo') and not public_art(r['_relay_logo'])
                        for r in row[1])
        payload=json.dumps({'purge_tag':tag,'home_policy':4,'private_art':private_art,'at':row[0],'rows':snapshot(row[1],key[-1],disk=True)},
                           ensure_ascii=False,separators=(',',':')).encode()
        if len(payload)>_MAX_BYTES:return
        temp=None
        try:
            with self.disk_lock:
                if job is not None:
                    with self.lock:
                        if self.flights.get(key) is not job:return
                self.directory.mkdir(parents=True,mode=0o700,exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=self.directory,prefix='.wv-home-'+tag+'-',suffix='.tmp',delete=False) as handle:
                    temp=handle.name;handle.write(payload)
                os.replace(temp,file);temp=None
                files=[]
                for entry in self.directory.glob('*.json'):
                    try:files.append((entry.stat().st_mtime,entry))
                    except OSError:pass
                for _,old in sorted(files)[:-_DISK_CAP]:old.unlink(missing_ok=True)
        except OSError:pass
        finally:
            if temp:
                try:os.unlink(temp)
                except OSError:pass

    def _refresh(self,key,calculate,job,load,seed=None):
        try:
            disk=self._load(key) if load else None
            if disk:
                with self.lock:
                    if self.flights.get(key) is not job:return
                    self._remember(key,disk)
                job.set()
                if self.clock()-disk[0]<disk[2]:return
            # Publish a small, authorized local slice before the expensive
            # editorial scan. It is stale (TTL zero), never written to disk
            # as a complete ranking, and cannot replace a previous snapshot.
            if load and not disk and seed is not None:
                try:
                    initial=snapshot(seed(),key[-1])
                except Exception as exc:
                    _LOG.warning('Home initial slice failed: %s',type(exc).__name__)
                    initial=[]
                if initial:
                    with self.lock:
                        if self.flights.get(key) is not job:return
                        previous=self.rows.get(key)
                        if not previous or self.clock()-previous[0]>self.stale:
                            self._remember(key,(self.clock(),initial,0))
                    job.set()
            raw,ttl=calculate()
            # Temporary art suppression during legacy repair must never
            # persist or become a long-lived empty-art Home cache.
            if any(r.get('_artwork_guard_pending') for r in raw):ttl=min(self.retry,ttl) if ttl is not None else self.retry
            rows=snapshot(raw,key[-1])
            with self.lock:
                if self.flights.get(key) is not job:return
                previous=self.rows.get(key)
                # An empty upstream scan isn't allowed to replace useful stale data,
                # and is never cached as warm: a cold/partial curation (new list)
                # must be recalculated on the next request, not hide the lane
                # for the whole fresh window.
                if not rows:raise ValueError('empty refresh')
                row=(self.clock(),rows,self.fresh if ttl is None else min(self.fresh,ttl))
                self._remember(key,row)
                self.failed.pop(key,None)
            job.set()
            if rows and ttl is None:self._save(key,row,job)
        except Exception as exc:
            # Avoid upstream exception contents (which may contain credentials).
            _LOG.log(logging.DEBUG if type(exc) is ValueError and exc.args==('empty refresh',) else logging.WARNING,
                     'Home cache refresh failed: %s',type(exc).__name__)
            with self.lock:
                if self.flights.get(key) is job:
                    self.failed[key]=self.clock()+self.retry
                    self.failed.move_to_end(key)
                    while len(self.failed)>_CAP:self.failed.popitem(last=False)
        finally:
            with self.lock:
                if self.flights.get(key) is job:self.flights.pop(key)
                job.set()
