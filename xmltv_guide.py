"""Bounded real XMLTV guide lookup; no generated programming or public source URLs."""
import hashlib
from contextlib import closing
import os
import shutil
import sqlite3
import tempfile
import re
import threading
import time
import unicodedata
import zlib
from collections import OrderedDict
from datetime import datetime, time as day_time, timedelta, timezone
from xml.parsers import expat
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_FEEDS = 8
MAX_XML_BYTES = 128 * 1024 * 1024
MAX_PROGRAMMES = 4096
MAX_CHANNELS = 100_000
MAX_TEXT = 4000
FEED_INDEX_BYTES=48*1024*1024
FEED_INDEX_COUNT=2


def normalized_name(value):
    if not isinstance(value, str): return ''
    normalized=unicodedata.normalize('NFKD',value.casefold())
    return ' '.join(re.findall(r'[^\W_]+',''.join(c for c in normalized if not unicodedata.combining(c))))


def variant_name(value):
    # Strip only clearly technical transport/quality labels. A numbered
    # channel or distinct regional/channel brand remains distinct.
    if not isinstance(value,str):return ''
    # Only a visibly delimited country tag is decoration, not a brand.
    value=re.sub(r'^\s*(?:\[(?:BR|PT-BR|PT)\]|(?:BR|PT-BR|PT)\s*[|:\-–—])\s*','',value,flags=re.I)
    result=normalized_name(value)
    # Technical suffixes seen in real lists: "HD 1", "Fonte 1", "24H",
    # "H.265" (normalizes to "h 265"). Regional brands stay distinct.
    result=re.sub(r'(?: +(?:(?:fhd|hd|uhd|sd|4k|8k)(?: ?(?:[1-9]|10))?|1080p|720p|2160p|480p|hevc|h ?265|h ?264|60fps|fonte ?[1-9]\d?|24h))+$','',result).strip()
    return result


def stamp(value):
    # XMLTV says a missing timezone denotes UTC; never infer the viewer's timezone.
    if not isinstance(value,str):return None
    # Accept provider variants: 12-digit (no seconds), offset -03:00 / -03.
    match=re.fullmatch(r'(\d{14}|\d{12})(?:\s*([+-])(\d{2})(?::?(\d{2}))?|\s*(?:UTC|GMT|Z))?',value.strip(),re.I)
    if not match:return None
    try:
        date=datetime.strptime(match[1],'%Y%m%d%H%M%S' if len(match[1])==14 else '%Y%m%d%H%M')
        offset=int(match[3] or 0)*60+int(match[4] or 0)
        if int(match[4] or 0)>=60 or offset>840:return None
        date=date.replace(tzinfo=timezone(timedelta(minutes=-offset if match[2]=='-' else offset)))
        result=int(date.timestamp())
        return result if 0<result<4102444800 else None
    except (ValueError,OverflowError,OSError):return None


def _clean(value, limit=MAX_TEXT):
    return ''.join(c for c in value if c.isprintable() or c in '\r\n\t').strip()[:limit]


def parse_stream(stream, tvg_id, names, *, start, end, max_bytes=MAX_XML_BYTES, with_match=False, sink=None):
    """Read XMLTV in chunks, retaining only an unambiguous channel's schedule.

    XMLTV channel declarations precede programmes per the XMLTV DTD. Exact
    declared/actual channel ID wins, then exact normalized name only when unique.
    No external entities, custom entities, or DTD downloads are allowed.
    """
    tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
    variants={n for n in map(variant_name,names) if n}
    names={n for n in map(normalized_name,names) if n}
    parser=expat.ParserCreate()
    parser.ExternalEntityRefHandler=lambda *args:1  # never retrieve external resources
    def reject(*args):raise ValueError('Entidade XMLTV não permitida')
    parser.EntityDeclHandler=reject
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    depth=0; root=False; current=None; capture=None; channel_count=0
    aliases=set(); relaxed=set(); ci_aliases=set(); declared_exact=False; exact={}; candidates={}
    def opening(tag, attrs):
        nonlocal depth,root,current,capture,channel_count,declared_exact
        depth+=1
        if depth>32:raise ValueError('XMLTV profundo demais')
        if depth==1:
            if tag!='tv':raise ValueError('XMLTV inválido')
            root=True
        elif depth==2 and tag=='channel':
            channel_count+=1
            if channel_count>MAX_CHANNELS:raise ValueError('Limite do XMLTV atingido')
            cid=attrs.get('id','')[:512].strip()
            if cid and cid==tvg_id:declared_exact=True
            elif cid and tvg_id and cid.casefold()==tvg_id.casefold():ci_aliases.add(cid)
            current={'channel':cid,'names':[]}
        elif depth==2 and tag=='programme':
            cid=attrs.get('channel','').strip()
            if cid and (sink is not None and sink.enabled or cid==tvg_id or cid in aliases or cid in relaxed or cid in ci_aliases):
                first,last=stamp(attrs.get('start')),stamp(attrs.get('stop'))
                if first and last and first<last and first<end and last>start:
                    current={'channel':cid,'start':first,'end':last,'title':'','description':''}
        elif depth==3 and current is not None:
            key={'display-name':'name','title':'title','desc':'description'}.get(tag)
            if key and (key=='name' and 'names' in current or key in current and not current[key]):
                capture=[key, '']
    def text(value):
        if capture is not None and len(capture[1])<MAX_TEXT:
            capture[1]+=value[:MAX_TEXT-len(capture[1])]
    def closing(tag):
        nonlocal depth,current,capture
        if depth==3 and capture is not None and current is not None:
            key,value=capture;capture=None
            value=_clean(value)
            if key=='name' and len(current['names'])<16:current['names'].append(value)
            elif key!='name' and value:current[key]=value
        if depth==2 and current is not None:
            cid=current['channel']
            if tag=='channel' and cid:
                if sink is not None:sink.channel(cid,current['names'])
                if any(normalized_name(n) in names for n in current['names']):
                    if len(aliases)<3:aliases.add(cid)
                if any(variant_name(n) in variants for n in current['names']):
                    if len(relaxed)<3:relaxed.add(cid)
            elif tag=='programme' and current['title']:
                row={k:current[k] for k in ('title','description','start','end')}
                if sink is not None:sink.programme(cid,row)
                if cid==tvg_id or cid in aliases or cid in relaxed or cid in ci_aliases:
                    bucket=exact if cid==tvg_id else candidates.setdefault(cid,{})
                    key=(current['start'],current['end'])
                    if len(bucket)>=MAX_PROGRAMMES and key not in bucket:raise ValueError('Limite de programação XMLTV atingido')
                    bucket.setdefault(key,row)
            current=None;capture=None
        depth-=1
    parser.StartElementHandler=opening;parser.EndElementHandler=closing;parser.CharacterDataHandler=text
    # Support .xml.gz even when the upstream omitted Content-Encoding. The
    # existing HTTP reader already expands gzip/deflate Content-Encoding.
    read=getattr(stream,'read',None) or stream.readline
    first=read(32768)
    while len(first)==1:
        more=read(32768)
        if not more:break
        first+=more
    inflater=zlib.decompressobj(31) if first.startswith(b'\x1f\x8b') else None
    total=wire=0
    data=first
    try:
        while data:
            wire+=len(data)
            if wire>max_bytes:raise ValueError('Limite do XMLTV atingido')
            if inflater:
                while data:
                    expanded=inflater.decompress(data,min(65536,max_bytes-total+1))
                    total+=len(expanded)
                    if total>max_bytes:raise ValueError('Limite do XMLTV atingido')
                    parser.Parse(expanded,False)
                    if inflater.unused_data:raise ValueError('XMLTV comprimido inválido')
                    data=inflater.unconsumed_tail
            else:
                total+=len(data)
                if total>max_bytes:raise ValueError('Limite do XMLTV atingido')
                parser.Parse(data,False)
            data=read(32768)
        if inflater and not inflater.eof:raise ValueError('XMLTV comprimido incompleto')
        parser.Parse(b'',True)
    except (expat.ExpatError,zlib.error):raise ValueError('XMLTV inválido') from None
    if not root:raise ValueError('XMLTV inválido')
    # An exact ID declared without programmes in the window must not
    # suppress the name fallback (common provider shape: programmes
    # live under a sibling ID). Among duplicate names, only a single
    # candidate that actually has programmes may win; several active
    # distinct schedules stay ambiguous and return empty.
    def pick(cids,unique=True):
        active=[cid for cid in cids if candidates.get(cid)]
        if unique and len(cids)!=1:return None
        return candidates[active[0]] if len(active)==1 else None
    rank=0; chosen={}
    if exact:
        rank,chosen=2,exact
    else:
        for cids,value,unique in ((ci_aliases,1.5,False),(aliases,1,True),(relaxed,.5,True)):
            found=pick(cids,unique)
            if found is not None:
                rank,chosen=value,found
                break
    rows=sorted(chosen.values(),key=lambda row:(row['start'],row['end']))
    return (rows,rank) if with_match else rows


def viewer_zone(name=None,offset_minutes=None):
    if isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9_+:/-]{1,80}',name):
        if name in ('UTC','GMT','Z'):return timezone.utc
        try:return ZoneInfo(name)
        except (ZoneInfoNotFoundError,ValueError):pass
        match=re.fullmatch(r'(?:UTC|GMT)?([+-])(\d\d)(?::?(\d\d))?',name,re.I)
        if match:
            minutes=int(match[2])*60+int(match[3] or 0)
            if int(match[3] or 0)<60 and minutes<=840:return timezone(timedelta(minutes=minutes if match[1]=='+' else -minutes))
    value=int(offset_minutes) if re.fullmatch(r'[+-]?\d{1,4}',str(offset_minutes)) else 0
    return timezone(timedelta(minutes=value if abs(value)<=840 else 0))


def day_bounds(now,zone,day_count):
    count=max(1,min(day_count,7)) if type(day_count) is int else 1
    date=datetime.fromtimestamp(now,zone).date()
    return date,[int(datetime.combine(date+timedelta(days=n),day_time.min,tzinfo=zone).timestamp()) for n in range(count+1)]


def labels(row,zone):
    return dict(row,start_label=datetime.fromtimestamp(row['start'],zone).strftime('%H:%M'),
                end_label=datetime.fromtimestamp(row['end'],zone).strftime('%H:%M'))


def day_schedule(rows,now,zone,day_count):
    date,midnight=day_bounds(now,zone,day_count)
    def view(n):
        start,end=midnight[n:n+2]
        found=[labels(row,zone) for row in rows if row['start']<end and row['end']>start]
        future=bool(found) if n else any(row['start']>now for row in found)
        return {'status':'available' if future else 'unavailable','source':'xmltv' if found else 'none',
            'date':(date+timedelta(days=n)).isoformat(),'day_start':start,'day_end':end,'now':now,
            'future_available':future,'programs':found}
    result=view(0)
    if len(midnight)>2:result['days']=[dict(day,offset=n) for n in range(len(midnight)-1) if (day:=view(n))['programs'] or n==0]
    result['timezone']=str(zone)
    return result


class FeedIndex:
    """Temporary compact, per-feed schedule index with bounded physical space.
    No upstream URL or credentials stored. Oversized feeds fall back to the
    selected-channel parser during the *same* download, not another probe.
    """
    def __init__(self):
        self.enabled=True
        self.directory=tempfile.TemporaryDirectory(prefix='wv-epg-')
        self.path=os.path.join(self.directory.name,'guide.sqlite3')
        self.db=sqlite3.connect(self.path)
        self.db.execute('PRAGMA page_size=4096')
        self.db.execute('PRAGMA journal_mode=OFF')
        self.db.execute('PRAGMA synchronous=OFF')
        self.db.execute('PRAGMA cache_size=-2048')
        self.db.execute('PRAGMA max_page_count='+str(FEED_INDEX_BYTES//4096))
        self.db.executescript('''
            CREATE TABLE channels(cid TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE names(name TEXT,variant TEXT,cid TEXT,PRIMARY KEY(name,cid)) WITHOUT ROWID;
            CREATE INDEX variant_name_idx ON names(variant,cid);
            CREATE TABLE programmes(cid TEXT,start INTEGER,end INTEGER,title TEXT,description TEXT,
                PRIMARY KEY(cid,start,end)) WITHOUT ROWID;
        ''')
        self.channel_rows=[];self.name_rows=[];self.programme_rows=[]

    def channel(self,cid,names):
        if not self.enabled:return
        self.channel_rows.append((cid,))
        self.name_rows.extend((normalized_name(n),variant_name(n),cid) for n in names if normalized_name(n))
        if len(self.channel_rows)>=500 or len(self.name_rows)>=1000:self.flush()

    def programme(self,cid,row):
        if not self.enabled:return
        self.programme_rows.append((cid,row['start'],row['end'],row['title'],row['description']))
        if len(self.programme_rows)>=500:self.flush()

    def flush(self):
        if not self.enabled:return
        try:
            self.db.executemany('INSERT OR IGNORE INTO channels VALUES (?)',self.channel_rows)
            self.db.executemany('INSERT OR IGNORE INTO names VALUES (?,?,?)',self.name_rows)
            self.db.executemany('INSERT OR IGNORE INTO programmes VALUES (?,?,?,?,?)',self.programme_rows)
            self.db.commit()
        except sqlite3.Error:
            self.enabled=False
        self.channel_rows=[];self.name_rows=[];self.programme_rows=[]

    def finish(self):
        self.flush()
        self.db.close()
        self.db=None
        if not self.enabled:
            self.close()
            return None
        return self

    def close(self):
        if self.db is not None:self.db.close();self.db=None
        self.directory.cleanup()

    def __del__(self):
        try:self.close()
        except Exception:pass

    def lookup(self,tvg_id,names):
        tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
        variants={n for n in map(variant_name,names) if n}
        names={n for n in map(normalized_name,names) if n}
        with closing(sqlite3.connect(self.path)) as db:
            def rows_for(cid):
                return [dict(zip(('start','end','title','description'),row)) for row in db.execute(
                    'SELECT start,end,title,description FROM programmes WHERE cid=? ORDER BY start,end LIMIT ?',(cid,MAX_PROGRAMMES))]
            if tvg_id:
                rows=rows_for(tvg_id)
                if rows:return rows,2
                # Case-insensitive ID below exact; declared-but-empty
                # exact ID falls through to name matching.
                ci=[row[0] for row in db.execute(
                    'SELECT DISTINCT cid FROM programmes WHERE lower(cid)=lower(?) LIMIT 3',(tvg_id,))]
                active=[cid for cid in ci if cid!=tvg_id]
                if len(active)==1:
                    rows=rows_for(active[0])
                    if rows:return rows,1.5
            def matches(field,values):
                if not values:return []
                return [row[0] for row in db.execute('SELECT DISTINCT cid FROM names WHERE '+field+' IN ('+','.join('?' for _ in values)+') LIMIT 4',tuple(values))]
            for field,values,rank in (('name',names,1),('variant',variants,.5)):
                found=matches(field,values)
                # Duplicate names stay ambiguous (never guess a grade).
                active=[cid for cid in found if db.execute(
                    'SELECT 1 FROM programmes WHERE cid=? LIMIT 1',(cid,)).fetchone()]
                if len(found)==1 and len(active)==1:
                    rows=rows_for(active[0])
                    if rows:return rows,rank
            return [],0


class XmltvGuide:
    """Fetch once per authorized feed/window; fast indexed lookup for zapping.
    Single-flight per feed; bounded temporary indexes and per-channel fallback.
    """
    def __init__(self, opener):
        self.opener=opener; self.lock=threading.Lock();self.cache=OrderedDict()
        self.feeds=OrderedDict();self.slots=threading.BoundedSemaphore(2);self.pending={};self.revoked_flights=set();self.weight=0

    def _prune(self,now):
        for key,(expiry,index) in list(self.feeds.items()):
            if expiry<=now:
                self.feeds.pop(key)
                if index:index.close()

    def close(self):
        with self.lock:
            for _,index in self.feeds.values():
                if index:index.close()
            self.feeds.clear();self.cache.clear();self.weight=0
            self.revoked_flights.update(self.pending)

    def invalidate(self,owner,revision=None):
        with self.lock:
            self.revoked_flights.update(key for key in self.pending if key[0]==owner and (revision is None or key[1]!=revision))
            for key,(_,index) in list(self.feeds.items()):
                if key[0]==owner and (revision is None or key[1]!=revision):
                    self.feeds.pop(key)
                    if index:index.close()
            for key,(_,_,weight) in list(self.cache.items()):
                if key[0]==owner and (revision is None or key[1]!=revision):
                    self.cache.pop(key);self.weight-=weight

    def _remember_channel(self,key,rows,rank):
        weight=256+sum(128+4*(len(r['title'])+len(r['description'])) for r in rows)
        if weight>4*1024*1024:return
        previous=self.cache.pop(key,None)
        if previous:self.weight-=previous[2]
        self.cache[key]=(time.monotonic()+(600 if rows else 45),(rows,rank),weight)
        self.weight+=weight
        while len(self.cache)>256 or self.weight>4*1024*1024:
            self.weight-=self.cache.popitem(last=False)[1][2]

    def _lookup(self,owner,revision,feed,tvg_id,names,start,end,*,cached_only=False):
        scope=(owner,revision,hashlib.sha256(feed.encode()).digest(),start,end)
        key=(*scope,tvg_id,tuple(names))
        with self.lock:
            now=time.monotonic();self._prune(now)
            entry=self.feeds.get(scope)
            if entry and entry[1]:
                self.feeds.move_to_end(scope)
                return entry[1].lookup(tvg_id,names)
            cached=self.cache.get(key)
            if cached and cached[0]>now:
                self.cache.move_to_end(key)
                return cached[1]
            if cached_only or entry and entry[1] is False:return [],0
            # Sentinel means the guide exceeds our budget or origin is down;
            # selected-channel fallback remains bounded, with no repeated build.
            build=entry is None
            flight=scope if build else key
            wait=self.pending.get(flight)
            if wait is None:
                if not self.slots.acquire(False):return [],0
                wait=self.pending[flight]=threading.Event();leader=True
            else:leader=False
        if not leader:
            if not wait.wait(18):return [],0
            with self.lock:
                entry=self.feeds.get(scope)
                if entry and entry[1]:return entry[1].lookup(tvg_id,names)
                cached=self.cache.get(key)
                if cached and cached[0]>time.monotonic():return cached[1]
                oversized=entry and entry[1] is None
            # A feed larger than the bounded index can still answer each
            # authorized channel. Don't mistake another channel's result
            # for a permanent absence.
            return self._lookup(owner,revision,feed,tvg_id,names,start,end) if oversized else ([],0)
        rows=[];rank=0;index=None;complete=False
        try:
            if build and shutil.disk_usage(tempfile.gettempdir()).free>=256*1024*1024:
                try:index=FeedIndex()
                except (OSError,sqlite3.Error):index=None
            with self.opener(feed) as stream:
                rows,rank=parse_stream(stream,tvg_id,names,start=start,end=end,with_match=True,sink=index)
            if index:
                index=index.finish()
                if index:rows,rank=index.lookup(tvg_id,names)
            complete=True
        except (ValueError,OSError,RuntimeError,sqlite3.Error):
            rows=[];rank=0
            if index:index.close();index=None
        finally:
            self.slots.release()
            with self.lock:
                stale=flight in self.revoked_flights
                self.revoked_flights.discard(flight)
                if stale:
                    if index:index.close()
                else:
                    if build:
                        self.feeds[scope]=(time.monotonic()+(600 if complete else 45),index if complete else False)
                        self.feeds.move_to_end(scope)
                        while len(self.feeds)>FEED_INDEX_COUNT:
                            _,(_,old)=self.feeds.popitem(last=False)
                            if old:old.close()
                    self._remember_channel(key,rows,rank)
                self.pending.pop(flight).set()
        return ([],0) if stale else (rows,rank)

    def get(self,owner,revision,feeds,tvg_id,names,start,end,*,cached_only=False):
        fallback=[];fallback_rank=0
        for feed in feeds[:MAX_FEEDS]:
            rows,rank=self._lookup(owner,revision,feed,tvg_id,names,start,end,cached_only=cached_only)
            if rank==2 and rows:
                return [dict(row) for row in rows]
            if rank>fallback_rank and rows:
                fallback,fallback_rank=rows,rank
                if rank>=1.5:return [dict(row) for row in rows]
        return [dict(row) for row in fallback]
