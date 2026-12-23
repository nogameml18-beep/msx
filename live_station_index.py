"""Revision-local live station windows. Raw playback IDs are never rewritten."""
from functools import lru_cache
import re
import unicodedata
import threading
import time
from collections import OrderedDict

from parental_categories import adult_category, adult_metadata

# Keep the same explicit technical suffix grammar as liveUnifiedMeta (JS).
TOKEN=r'FULL[\s-]*HD|ULTRA[\s-]*HD|(?:2160|1440|1080|720|576|540|480|360|240)\s*P|(?:4K|UHD|QHD|FHD|HD|SD)(?:[1-9][0-9]?|[¹²³⁴⁵⁶⁷⁸⁹])?|H[. -]?26[45]|HEVC|AVC|(?:24|25|30|50|60)\s*FPS|BACKUP|ALT'
TAIL=re.compile(r'(?:^|[\s|:/._-]+)('+TOKEN+r')(?:\s*[*★☆]+)?$')
LEAD=re.compile(r'^('+TOKEN+r')(?=$|[\s|:/,._+\-])')
WRAP=re.compile(r'(?:\[([^\[\]]+)\]|\(([^()]+)\))(?:\s*[*★☆]+)?$')
STRIP=re.compile(r'[\s|:/._-]+$')
NUMBERED=re.compile(r'^(4K|UHD|QHD|FHD|HD|SD)([1-9][0-9]?|[¹²³⁴⁵⁶⁷⁸⁹])$')
HEIGHTS={'4K':2160,'UHD':2160,'ULTRAHD':2160,'QHD':1440,'FULLHD':1080,'FHD':1080,'HD':720,'SD':480}
MAX_VARIANTS=8  # at most 288 compact rows per 36-channel response
_BLOCK=360
_CACHE=OrderedDict()
_LOCK=threading.Lock()


def station_meta(name, category=''):
    source=re.sub(r'\s+',' ',str(name or '').strip())
    base=unicodedata.normalize('NFC',source.upper())
    original=base; height=0; hevc=False; backup=False
    def add(value):
        nonlocal height,hevc,backup
        value=re.sub(r'[.\s-]','',value)
        numbered=NUMBERED.fullmatch(value)
        if numbered:value=numbered[1]
        h=HEIGHTS.get(value,int(value[:-1]) if re.fullmatch(r'[0-9]+P',value) else 0)
        height=max(height,h)
        hevc=hevc or value in ('H265','HEVC')
        backup=backup or value in ('ALT','BACKUP')
    while base:
        wrapper=WRAP.search(base)
        if wrapper:
            inner=(wrapper[1] or wrapper[2]).strip();parts=[]
            while inner and (match:=LEAD.match(inner)):
                parts.append(match[1]);inner=re.sub(r'^[\s|:/,._+\-]+','',inner[len(match[0]):])
            if not inner and parts:
                for value in parts:add(value)
                base=STRIP.sub('',base[:wrapper.start()]);continue
        tail=TAIL.search(base)
        if not tail:break
        add(tail[1]);base=STRIP.sub('',base[:tail.start()])
    key=re.sub(r'(^|[^A-Z0-9])0+([0-9]+)(?=$|[^A-Z0-9])',r'\1\2',base or original)
    cat=re.sub(r'[\s|:/_-]+',' ',str(category or '').strip().upper())
    if re.search(r'(?:^| )AO VIVO(?: |$)',cat):key=re.sub(r' AO VIVO$','',key)
    if cat in ('PREMIERE CLUBES','PREMIERE CLUBES AO VIVO') and re.fullmatch(r'PREMIERE [0-9]+',key):key+=' CLUBES'
    tier=4 if height>=1400 else 3 if hevc else 1 if height>=1000 else 0 if height>=700 else 2 if height else 5
    return key,tier*4+(2 if backup else 0)


def station_window(db, raw_sql, params, start, limit):
    """SQL pages over distinct stations with variants kept together, not raw page slices.

    raw_sql returns only ord (stable provider order), locator, category, label,
    and name. Metadata/playback references are read only for this bounded window.
    Counts are exact and all grouping stays on the server's SQLite snapshot.
    """
    start=max(0,int(start));limit=min(36,max(1,int(limit)))
    # Cache nearby windows by immutable revision/storage identifier + filters.
    # Keep only station metadata for 8 blocks (max 23,040 variant locators).
    block=start//_BLOCK*_BLOCK
    if start+limit>block+_BLOCK:block=start
    path=db.execute('PRAGMA database_list').fetchone()[2]
    cache_key=(path,raw_sql,tuple(params),block) if path else None
    if cache_key:
        with _LOCK:
            previous=_CACHE.get(cache_key)
            if previous and time.monotonic()-previous[0]<120:
                _CACHE.move_to_end(cache_key)
                _,records,count,sources=previous
                return _slice_block(records,count,sources,start,limit,block)
    # Request-local normalisation cache, never shared between revisions.
    meta=lru_cache(maxsize=8192)(station_meta)
    db.create_function('wv_station_key',2,lambda name,label:meta(name,label)[0],deterministic=True)
    db.create_function('wv_station_priority',2,lambda name,label:meta(name,label)[1],deterministic=True)
    sql=f"""WITH raw AS MATERIALIZED ({raw_sql}),
      keyed AS MATERIALIZED (SELECT *,wv_station_key(name,label) AS station,
          wv_station_priority(name,label) AS priority FROM raw),
      stations AS MATERIALIZED (SELECT station,MIN(ord) AS first,COUNT(*) AS sources
          FROM keyed WHERE station<>'' GROUP BY station),
      totals AS (SELECT COUNT(*) AS count,COALESCE(SUM(sources),0) AS sources FROM stations),
      wanted AS (SELECT * FROM stations ORDER BY first LIMIT ? OFFSET ?),
      ranked AS (SELECT k.locator,k.category,k.label,k.station,k.ord,w.first,
          ROW_NUMBER() OVER (PARTITION BY k.station ORDER BY k.priority,k.ord) AS quality_pos
          FROM keyed k JOIN wanted w USING(station)),
      chosen AS (SELECT * FROM ranked WHERE quality_pos<=?)
      SELECT totals.count,totals.sources,c.locator,c.category,c.label,c.station,c.first,c.quality_pos
          FROM totals LEFT JOIN chosen c ON 1=1 ORDER BY c.first,c.quality_pos"""
    records=list(db.execute(sql,(*params,_BLOCK,block,MAX_VARIANTS)))
    count,sources=records[0][0:2]
    records=[tuple(row) for row in records if row[2] is not None]
    if cache_key:
        with _LOCK:
            _CACHE[cache_key]=(time.monotonic(),records,count,sources)
            _CACHE.move_to_end(cache_key)
            while len(_CACHE)>8:_CACHE.popitem(last=False)
    return _slice_block(records,count,sources,start,limit,block)


def _slice_block(records,count,sources,start,limit,block):
    selected=[];first=None;index=block-1
    for row in records:
        if row[6]!=first:index+=1;first=row[6]
        if index>=start+limit:break
        if index>=start:selected.append(row)
    return selected,count,sources,start+limit if start+limit<count else None


def xtream_adult(row,names):
    aliases=row.get('category_ids')
    membership=[row.get('category_id')]+(aliases if isinstance(aliases,list) else [])
    return adult_metadata(row) or any(adult_category(names.get(str(value).strip(),'')) for value in membership)


def list_window(rows, names, category, parental_filter, start, limit, category_counts=None):
    """Compatibility for legacy Xtream accounts without a managed SQLite index."""
    groups={};sources=0
    # On an all-channel first page, the source is already being scanned.
    # Accumulate distinct stations per declared category in that same scan,
    # including aliases, rather than issuing one upstream request per category.
    category_keys={} if category_counts is not None and category is None else None
    for row in rows:
        if not isinstance(row,dict):continue
        primary=str(row.get('category_id','')).strip()
        members=[primary]+[str(value).strip() for value in row.get('category_ids',[]) if value is not None] if isinstance(row.get('category_ids'),list) else [primary]
        members=[value for value in members if value in names]
        if not members or category is not None and category not in members:continue
        cat=category if category is not None else members[0]
        if parental_filter and xtream_adult(row,names):continue
        if not re.fullmatch(r'[0-9]{1,18}',str(row.get('stream_id',''))):continue
        key,priority=station_meta(row.get('name') or 'Sem título',names[cat])
        if not key:continue
        if category_keys is not None:
            for member in set(members):
                member_key=key if member==cat else station_meta(row.get('name') or 'Sem título',names[member])[0]
                if member_key:category_keys.setdefault(member,set()).add(member_key)
        group=groups.setdefault(key,[]);sources+=1
        group.append((priority,sources,dict(row,_wv_adult=xtream_adult(row,names)),cat));group.sort(key=lambda entry:entry[:2])
        del group[MAX_VARIANTS:]
    if category_keys is not None:
        category_counts.update({category:len(category_keys.get(category,()))
                                for category,label in names.items()
                                if not parental_filter or not adult_category(label)})
    start=max(0,int(start));limit=min(36,max(1,int(limit)))
    selected=[]
    for key,group in list(groups.items())[start:start+limit]:
        selected.extend((row,cat,names[cat],key) for _,_,row,cat in group)
    return selected,len(groups),sources,start+limit if start+limit<len(groups) else None
