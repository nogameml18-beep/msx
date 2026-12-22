"""Bounded real XMLTV guide lookup; no generated programming or public source URLs."""
import hashlib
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


def normalized_name(value):
    if not isinstance(value, str): return ''
    normalized=unicodedata.normalize('NFKD',value.casefold())
    return ' '.join(re.findall(r'[^\W_]+',''.join(c for c in normalized if not unicodedata.combining(c))))


def stamp(value):
    # XMLTV says a missing timezone denotes UTC; never infer the viewer's timezone.
    if not isinstance(value,str):return None
    match=re.fullmatch(r'(\d{14})(?:\s*([+-])(\d{2})(\d{2})|\s*(?:UTC|GMT|Z))?',value.strip(),re.I)
    if not match:return None
    try:
        date=datetime.strptime(match[1],'%Y%m%d%H%M%S')
        offset=int(match[3] or 0)*60+int(match[4] or 0)
        if int(match[4] or 0)>=60 or offset>840:return None
        date=date.replace(tzinfo=timezone(timedelta(minutes=-offset if match[2]=='-' else offset)))
        result=int(date.timestamp())
        return result if 0<result<4102444800 else None
    except (ValueError,OverflowError,OSError):return None


def _clean(value, limit=MAX_TEXT):
    return ''.join(c for c in value if c.isprintable() or c in '\r\n\t').strip()[:limit]


def parse_stream(stream, tvg_id, names, *, start, end, max_bytes=MAX_XML_BYTES, with_match=False):
    """Read XMLTV in chunks, retaining only an unambiguous channel's schedule.

    XMLTV channel declarations precede programmes per the XMLTV DTD. Exact
    declared/actual channel ID wins, then exact normalized name only when unique.
    No external entities, custom entities, or DTD downloads are allowed.
    """
    tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
    names={n for n in map(normalized_name,names) if n}
    parser=expat.ParserCreate()
    parser.ExternalEntityRefHandler=lambda *args:1  # never retrieve external resources
    def reject(*args):raise ValueError('Entidade XMLTV não permitida')
    parser.EntityDeclHandler=reject
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    depth=0; root=False; current=None; capture=None; channel_count=0
    aliases=set(); declared_exact=False; exact={}; candidates={}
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
            cid=attrs.get('id','')[:512]
            if cid and cid==tvg_id:declared_exact=True
            current={'channel':cid,'names':[]}
        elif depth==2 and tag=='programme':
            cid=attrs.get('channel','')
            if cid and (cid==tvg_id or cid in aliases):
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
            if tag=='channel' and cid and any(normalized_name(n) in names for n in current['names']):
                if len(aliases)<3:aliases.add(cid)
            elif tag=='programme' and current['title']:
                bucket=exact if cid==tvg_id else candidates.setdefault(cid,{})
                key=(current['start'],current['end'])
                if len(bucket)>=MAX_PROGRAMMES and key not in bucket:raise ValueError('Limite de programação XMLTV atingido')
                row={k:current[k] for k in ('title','description','start','end')}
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
    rank=2 if exact or declared_exact else 1 if len(aliases)==1 else 0
    chosen=exact if rank==2 else candidates.get(next(iter(aliases)),{}) if rank==1 else {}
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


class XmltvGuide:
    """Bounded per-channel cache, isolated by owner/revision and exact feed.

    A feed may be very large. Keep at most 4 concurrent readers, short TTL for
    absent/error results, and no raw feed URLs on cache keys or public responses.
    """
    def __init__(self, opener):
        self.opener=opener; self.lock=threading.Lock();self.cache=OrderedDict()
        self.slots=threading.BoundedSemaphore(4);self.pending={};self.weight=0

    def get(self, owner, revision, feeds, tvg_id, names, start, end):
        fallback=[];exact=False
        for feed in feeds[:MAX_FEEDS]:
            key=(owner,revision,hashlib.sha256(feed.encode()).digest(),tvg_id,tuple(names),start,end)
            with self.lock:
                now=time.monotonic(); hit=self.cache.pop(key,None)
                if hit and hit[0]>now:
                    self.cache[key]=hit
                    rows,rank=hit[1];leader=False;wait=None
                else:
                    if hit:self.weight-=hit[2]
                    wait=self.pending.get(key)
                    if wait is not None:leader=False;rows=[];rank=0
                    elif not self.slots.acquire(False):continue
                    else:
                        self.pending[key]=threading.Event();leader=True;rows=[];rank=0
            if wait is not None:
                if not wait.wait(4):continue
                with self.lock:
                    stored=self.cache.get(key)
                    if stored:rows,rank=stored[1]
            if leader:
                try:
                    with self.opener(feed) as stream:
                        rows,rank=parse_stream(stream,tvg_id,names,start=start,end=end,with_match=True)
                except (ValueError,OSError,RuntimeError):rows=[];rank=0
                finally:
                    self.slots.release()
                    with self.lock:
                        event=self.pending.pop(key)
                        weight=256+sum(128+4*(len(r['title'])+len(r['description'])) for r in rows)
                        if weight<=4*1024*1024:
                            self.cache[key]=(time.monotonic()+(600 if rows else 45),(rows,rank),weight)
                            self.weight+=weight
                            while len(self.cache)>256 or self.weight>4*1024*1024:
                                self.weight-=self.cache.popitem(last=False)[1][2]
                        event.set()
            # Exact TVG-ID across all declared feeds outranks any name
            # fallback in an earlier feed. No programme from a wrong alias.
            if rank==2:
                exact=True
                if rows:return [dict(row) for row in rows]
            elif rank==1 and rows and not fallback:
                fallback=rows
                if not tvg_id:return [dict(row) for row in fallback]
        return [] if exact else [dict(row) for row in fallback]
