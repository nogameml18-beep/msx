"""Bounded, visible-first VOD artwork enrichment; never resolves playback."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sqlite3
import threading
import time
from contextlib import closing

from artwork_thumbs import (playlist_candidates, playlist_art_available,
    select_playlist_art, premium_tmdb_url, PREFIX, static_url)
from parental_categories import adult_category, adult_metadata, generic_adult_art
from movie_details import known_year, lookup_title, public_tmdb_art
from media_delivery import thumbnail_enabled, EGRESS

PAGE_WINDOW=24
JOBS=3
MAX_ACTIVE=4
MAX_MEMORY=2048
MAX_DISK=8192

def permitted(row):
    return (row.get('kind') in ('movie','series') and not (row.get('adult')
        or adult_category(row.get('category_name') or row.get('category',''))
        or adult_metadata(row) or adult_metadata(row.get('_provider_metadata'))))

def identity(scope,row):
    # Separate per owner/revision/device, raw authorized category+ref,
    # kind, title and date. No guessed grouping or cached artwork from a
    # different series edition or newly replaced list.
    ref=row.get('id') if row.get('id') is not None else row.get('seq')
    if not isinstance(ref,(str,int)) or type(ref) is bool:return ''
    title=lookup_title(row.get('series_title') or row.get('name'),known_year(row))
    if not title:return ''
    return hashlib.sha256(json.dumps((*scope,row['kind'],str(row.get('category','')),
        str(ref),str(row.get('work_key','')),title,known_year(row)),ensure_ascii=False).encode()).hexdigest()

def options(row,credentials,wide):
    return dict(credentials=credentials,backdrop=wide,series_poster=row.get('kind')=='series' and not wide,
        movie_poster=row.get('kind')=='movie' and not wide,premium=True)

class PremiumVodArtwork:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.active=set()
        self.recent=OrderedDict()
        self.saved=OrderedDict()
        self.workers=ThreadPoolExecutor(max_workers=2,thread_name_prefix='premium-vod-art')

    @staticmethod
    def _safe(value,wide):
        value=public_tmdb_art(value,wide)
        value=premium_tmdb_url(value,wide)
        return value if value and not generic_adult_art(value) and static_url(value,tmdb=True) else ''

    def disk(self,path,keys,write=None):
        if not path or not keys:return {}
        try:
            with closing(sqlite3.connect(path,timeout=.05)) as db,db:
                db.execute('CREATE TABLE IF NOT EXISTS premium_vod_art (key TEXT PRIMARY KEY, poster TEXT, backdrop TEXT, expires INTEGER)')
                now=int(time.time())
                if write:
                    db.execute('PRAGMA max_page_count=2048')
                    key,art=write
                    db.execute('DELETE FROM premium_vod_art WHERE expires<=? OR rowid IN (SELECT rowid FROM premium_vod_art ORDER BY rowid DESC LIMIT -1 OFFSET ?)',(now,MAX_DISK-1))
                    db.execute('INSERT OR REPLACE INTO premium_vod_art VALUES (?,?,?,?)',(key,self._safe(art.get('poster'),False),self._safe(art.get('backdrop'),True),now+86400))
                    return {}
                rows=db.execute('SELECT key,poster,backdrop FROM premium_vod_art WHERE expires>? AND key IN ('+','.join('?' for _ in keys)+')',(now,*keys))
                return {key:{'poster':self._safe(poster,False),'backdrop':self._safe(backdrop,True)} for key,poster,backdrop in rows}
        except (OSError,sqlite3.Error):return {}

    def remembered(self,key):
        with self.lock:
            entry=self.saved.get(key)
            if entry and entry[0]>self.clock():
                self.saved.move_to_end(key);return entry[1]
            return {}

    def remember(self,key,art):
        with self.lock:
            self.saved[key]=(self.clock()+3600,dict(art))
            self.saved.move_to_end(key)
            while len(self.saved)>MAX_MEMORY:self.saved.popitem(last=False)

    def apply(self,cache,scope,rows,*,credentials=(),path=None,wide=False):
        # One bounded DB read, never network on the request thread.
        items=[(row,identity(scope,row)) for row in rows[:PAGE_WINDOW] if permitted(row)]
        missing=[key for row,key in items if key and not self.remembered(key)]
        persisted=self.disk(path,missing)
        for key,art in persisted.items():self.remember(key,art)
        for row,key in items:
            art=self.remembered(key)
            for label,is_wide,field,thumb in (('poster',False,'logo','thumb'),('backdrop',True,'backdrop','backdrop_thumb')):
                if is_wide and not wide:continue
                if row.get(label+'_available') or row.get(label+'_pending'):continue
                if row.get('artwork_pending') and not (row.get('poster_pending') or row.get('backdrop_pending')):continue
                if row.get(label+'_source')!='none':continue
                source=art.get(label)
                if not source:continue
                opt=options(row,credentials,is_wide)
                ref,state=select_playlist_art(cache,[source],scope,**opt)
                if not ref or not playlist_art_available(cache,[source],scope,**opt):continue
                row[thumb if ref.startswith(PREFIX) else field]=ref
                row[label+'_source']='tmdb_fallback';row[label+'_available']=True

    def request(self,cache,scope,kind,rows,*,credentials=(),metadata=None,valid=lambda:True,path=None,wide=False):
        if not thumbnail_enabled() or not EGRESS.allows(1) or not valid():return False
        tasks=[]
        eligible=[]
        for row in rows[:PAGE_WINDOW]:
            if not permitted(row) or row['kind']!=kind:continue
            key=identity(scope,row)
            if not key:continue
            saved=self.remembered(key)
            for label,is_wide in (('poster',False),('backdrop',True)):
                if is_wide and not wide:continue
                opt=options(row,credentials,is_wide)
                candidates=playlist_candidates(row,backdrop=is_wide)
                if playlist_art_available(cache,candidates,scope,**opt):continue
                if saved.get(label) and playlist_art_available(cache,[saved[label]],scope,**opt):continue
                if candidates or known_year(row):
                    eligible.append(row);break
        with self.lock:
            for row in eligible:
                key=identity(scope,row)
                if not key or key in self.active or self.recent.get(key,0)>self.clock():continue
                tasks.append((dict(row),key))
                if len(tasks)>=JOBS:break
            if not tasks:return any(identity(scope,row) in self.active for row in eligible)
            if len(self.active)+len(tasks)>MAX_ACTIVE:return True
            for _,key in tasks:
                self.active.add(key);self.recent[key]=self.clock()+30
                self.recent.move_to_end(key)
            while len(self.recent)>MAX_MEMORY:self.recent.popitem(last=False)
        def work():
            try:
                for row,key in tasks:
                    if not valid() or not EGRESS.allows(1):break
                    art=self.remembered(key)
                    resolved={}
                    for label,is_wide in (('poster',False),('backdrop',True)):
                        if is_wide and not wide:continue
                        if not valid():break
                        opt=options(row,credentials,is_wide)
                        candidates=playlist_candidates(row,backdrop=is_wide)
                        if playlist_art_available(cache,candidates,scope,**opt):continue
                        _,state=select_playlist_art(cache,candidates,scope,verify=True,priority='warm',**opt)
                        if state!='none':continue  # pending/429 is NOT absence
                        if art.get(label):resolved[label]=art[label]
                        else:resolved[label]=''
                    # Exact known-year title matching only. Do not turn an
                    # ambiguous yearless title/cover into another work.
                    year=known_year(row)
                    found={} 
                    if metadata and year and any(not value for value in resolved.values()) and valid():
                        found=metadata.hero_art(row.get('series_title') or row.get('name'),year,series=kind=='series') or {}
                    for label,is_wide in (('poster',False),('backdrop',True)):
                        if label not in resolved or not valid():continue
                        source=self._safe(resolved[label] or found.get(label),is_wide)
                        if not source:continue
                        opt=options(row,credentials,is_wide)
                        _,status=select_playlist_art(cache,[source],scope,verify=True,priority='warm',**opt)
                        if status=='playlist' and playlist_art_available(cache,[source],scope,**opt):art[label]=source
                    if valid() and art:
                        self.remember(key,art);self.disk(path,[key],write=(key,art))
            finally:
                with self.lock:
                    for _,key in tasks:self.active.discard(key)
        try:self.workers.submit(work)
        except RuntimeError:
            with self.lock:
                for _,key in tasks:self.active.discard(key)
            return False
        return True

PREMIUM_VOD_ARTWORK=PremiumVodArtwork()
