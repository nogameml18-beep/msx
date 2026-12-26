"""Bounded real XMLTV guide lookup; no generated programming or public source URLs."""
import codecs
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

MAX_FEEDS = 9
MAX_XML_BYTES = 256 * 1024 * 1024
MAX_PROGRAMMES = 4096
MAX_CHANNELS = 400_000
MAX_TEXT = 4000
_SURROGATE=re.compile('[\udc80-\udcff]')
FEED_INDEX_BYTES=128*1024*1024
FEED_TOTAL_BYTES=512*1024*1024
FEED_INDEX_COUNT=MAX_FEEDS
FEED_FRESH_SECONDS=1800
FEED_STALE_SECONDS=24*3600  # ultimo guia real sobrevive a falha/restart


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


_UF={'ac','al','ap','am','ba','ce','df','es','go','ma','mt','ms','mg','pa',
     'pb','pr','pe','pi','rj','rn','rs','ro','rr','sc','sp','se','to'}
_CITY_UF=(('sao paulo','sp'),('rio de janeiro','rj'),('belo horizonte','mg'),
    ('brasilia','df'),('salvador','ba'),('fortaleza','ce'),('curitiba','pr'),
    ('porto alegre','rs'),('recife','pe'),('belem','pa'),('manaus','am'),
    ('goiania','go'),('florianopolis','sc'),('vitoria','es'),('natal','rn'),
    ('joao pessoa','pb'),('maceio','al'),('teresina','pi'),
    ('campo grande','ms'),('cuiaba','mt'),('aracaju','se'),
    ('porto velho','ro'),('rio branco','ac'),('macapa','ap'),
    ('boa vista','rr'),('palmas','to'),('sao luis','ma'))
_BRAND_ALIAS={'recordtv':'record','bandtv':'band','redetv':'rede',
    'bandeirantes':'band'}
_ID_NOISE={'br','pt','hd','fhd','uhd','sd','4k','8k','hevc','24h','fonte'}
# Redes abertas BR: afiliada com nome proprio ou cidade nao-capital
# (Band Tribuna/Arapuan/Taroba/RBATV/Campinas/Goiania/Minas, SBT
# interior, Record interior) segue a programacao de rede; o feed
# nacional e a fonte real dela. Sub-marca (Band News, Record News,
# Band Sports) e canal numerado NUNCA colapsam na rede aberta.
_NETWORKS={'band','sbt','record','globo','gazeta','cultura'}
_SUBBRAND={'news','sports','esporte','esportes','kids','filmes',
    'series','agro','fm','radio','internacional','world','mais',
    'play','videos','fast','on','now','prime','premium'}
# Marcas de afiliada com nome proprio que seguem a rede aberta
# (RBS/RPC/EPTV/NSC/Inter TV sao afiliadas Globo; o feed exato da
# afiliada, quando existe, continua vencendo pelo rank maior).
_AFFILIATE_NETWORK={'rbs':'globo','rpc':'globo','eptv':'globo',
    'nsc':'globo','anhanguera':'globo','morena':'globo',
    'liberal':'globo','verdes':'globo','mirante':'globo',
    'asabranca':'globo','clube':'globo','fronteira':'globo'}


def _network_base(tokens):
    if len(tokens)>1 and not any(
            t in _SUBBRAND or t.isdigit() for t in tokens[1:]):
        if tokens[0] in _NETWORKS:
            return [tokens[0]]
        if tokens[0] in _AFFILIATE_NETWORK:
            return [_AFFILIATE_NETWORK[tokens[0]]]
        if tokens[:2]==['inter','tv'] or tokens[:2]==['tv','anhanguera']:
            return ['globo']
    return tokens


def network_hint(category):
    """Rede aberta declarada na categoria da lista, ou ''.

    Categorias reais do usuario sao por emissora ('⚡ BAND',
    '⚡ GLOBO SUL', '⚡ GLOBO CENTRO-OESTE'): a afiliada sem o nome
    da rede no canal (RBS Santa Maria, TV Anhanguera) segue essa
    programacao. So vale rede aberta como primeiro token e sem
    sub-marca ('BAND NEWS' nao vira Band aberta); categoria generica
    nunca vira palpite.
    """
    tokens=_canon_tokens(category) if isinstance(category,str) else []
    if not tokens or tokens[0] not in _NETWORKS:
        return ''
    if any(t in _SUBBRAND for t in tokens[1:]):
        return ''
    return tokens[0]


def _canon_tokens(value,*,from_id=False):
    """Canonical BR channel tokens: city==UF, generic 'tv' dropped,
    brand aliases folded. Numbered channels (HBO 2) stay distinct."""
    text=normalized_name(value) if from_id else variant_name(value)
    tokens=text.split()
    if from_id:
        kept=[]
        for token in tokens:
            if token in _ID_NOISE:continue
            if token.isdigit() and kept and kept[-1] in ('h','265','264'):continue
            if token in ('h','265','264') and len(tokens)>1:continue
            # Id concatenado da lista/feed ('BandSP.br', 'sbtsp',
            # 'bandnews'): rede+UF/sub-marca sem separador continua
            # sendo praca/sub-marca explicita, nao nome generico.
            split=None
            for network in _NETWORKS:
                if token.startswith(network) and len(token)>len(network):
                    rest=token[len(network):]
                    if rest in _UF or rest in _SUBBRAND:
                        split=[network,rest];break
            kept.extend(split or [token])
        tokens=kept
    joined=' '.join(tokens)
    for city,uf in _CITY_UF:
        joined=re.sub(r'(?:^| )'+city+r'(?=$| )',' '+uf,joined)
    tokens=[_BRAND_ALIAS.get(t,t) for t in joined.split()]
    if len(tokens)>1 and tokens[-1]=='rio':tokens[-1]='rj'
    # 'Rede SBT'/'Rede Bandeirantes'(->band): 'rede' e decoracao.
    if len(tokens)>1 and tokens[0]=='rede' and tokens[1] in _NETWORKS:
        tokens=tokens[1:]
    # Numero do canal nao e marca: '13 Band RJ', 'Band RJ 13.1'.
    if len(tokens)>2 and tokens[0].isdigit() and tokens[1] in _NETWORKS:
        tokens=tokens[1:]
    if len(tokens)>2 and tokens[0] in _NETWORKS and tokens[1] in _UF:
        while len(tokens)>2 and tokens[-1].isdigit():tokens.pop()
    if len(tokens)>1:
        stripped=[t for t in tokens if t!='tv']
        if stripped:tokens=stripped
    return tokens


def regional_name(value):
    return ' '.join(_canon_tokens(value))


def base_name(value):
    tokens=_canon_tokens(value)
    if len(tokens)>1 and tokens[-1] in _UF:tokens.pop()
    return ' '.join(_network_base(tokens))


def id_key(value):
    if not isinstance(value,str):return ''
    return ' '.join(_canon_tokens(value,from_id=True))


def _id_base(value):
    tokens=id_key(value).split()
    if len(tokens)>1 and tokens[-1] in _UF:tokens.pop()
    return ' '.join(_network_base(tokens))


def _region(tokens):
    return tokens[-1] if tokens and tokens[-1] in _UF else None


def _forms(names):
    names=[n for n in names if isinstance(n,str) and n.strip()]
    return {
        'norm':{n for n in map(normalized_name,names) if n},
        'variant':{n for n in map(variant_name,names) if n},
        'regional':{n for n in map(regional_name,names) if n},
        'base':{n for n in map(base_name,names) if n},
    }


def match_rank(tvg_id,names,cid,displays,hint=''):
    """Evidence rank for one feed channel; 0 means no safe match.

    Exact ID > case-insensitive ID > ID tokens (Band.br==band-sp forms)
    > exact name > regional name (Band SP == Band Sao Paulo, Record TV
    RJ == Record RJ) > quality variant > ID/name cross tokens > base
    name (Band SP list vs national Band feed) > base ID tokens. A
    conflicting explicit region (SP requested, RJ candidate) blocks the
    weak base tiers so a wrong affiliate is never shown.
    """
    return _rank(tvg_id,_forms(names),cid,_forms(displays),hint)


def _rank(tvg_id,req,cid,cand,hint=''):
    tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
    if tvg_id and cid==tvg_id:return 2
    if tvg_id and cid and cid.casefold()==tvg_id.casefold():return 1.5
    req_id,cand_id=id_key(tvg_id),id_key(cid)
    if req_id and req_id==cand_id:return 1.25
    # Nome generico so da rede ('Band' de tvg-name/hint antigo) nao e
    # evidencia exata quando o pedido tem praca: todas as afiliadas
    # com display 'Band' empatariam em 1 e o _pick zerava o guia.
    specific={n.split()[0] for n in req['regional']
              if len(n.split())>1 and n.split()[0] in _NETWORKS}
    # Nome generico so da rede ('Band HD', 'SBT HD'): afiliadas com
    # display generico ('Band' em band-sp/band-rj) nao empatam com a
    # rede nacional (id/display sem praca) e zeram o guia; a nacional
    # vence. Sem nacional, afiliadas distintas continuam empatando
    # (praca nao se inventa) e uma afiliada unica ainda casa.
    generic={n for n in req['regional']
             if len(n.split())==1 and n in _NETWORKS}-specific
    if generic and cand['norm']&generic:
        cand_regions={r for r in (_region(n.split())
                                  for n in cand['regional'])}
        if cand_id:cand_regions.add(_region(cand_id.split()))
        cand_regions.discard(None)
        if cand_regions:return .74
    def strong(forms):
        hits=req[forms]&cand[forms]
        return bool(hits-specific)
    if strong('norm'):return 1
    if strong('regional'):return .75
    if strong('variant'):return .5
    if req_id and req_id in cand['regional'] and req_id not in specific:return .45
    if cand_id and cand_id in req['regional'] and cand_id not in specific:return .45
    req_regions={r for r in (_region(n.split()) for n in req['regional'])}
    if req_id:req_regions.add(_region(req_id.split()))
    cand_regions={r for r in (_region(n.split()) for n in cand['regional'])}
    if cand_id:cand_regions.add(_region(cand_id.split()))
    req_regions.discard(None);cand_regions.discard(None)
    if req_regions and cand_regions and not req_regions&cand_regions:return 0
    if req['base']&cand['base']:
        # Afiliada sem praca explicita (Band Tribuna) segue a rede:
        # o feed nacional vence o regional de outra praca em vez de
        # empatar e virar ambiguidade vazia. Pedido com praca e feed
        # nacional continua casando (programacao de rede).
        if not req_regions and cand_regions:return .28
        if not req_regions and not cand_regions:return .32
        return .3
    req_base,cand_base=_id_base(tvg_id),_id_base(cid)
    if req_base and req_base in cand['base']:return .25
    if cand_base and cand_base in req['base']:return .25
    # Rede declarada na categoria (network_hint) e a evidencia mais
    # fraca: so entra sem nenhum match de nome/id, prefere o feed
    # nacional (sem praca) ao regional, e nunca vence praca explicita.
    subbrand=any(t in _SUBBRAND for n in req['regional'] for t in n.split()[1:])
    if hint and not subbrand and hint in _NETWORKS and (
            hint in cand['base'] or cand_base==hint):
        return .18 if cand_regions else .22
    return 0


def _pick(active):
    """active: {cid:(rank,bucket)}. Highest rank wins; duplicates are
    ambiguous only when several *active* distinct schedules compete.
    Identical schedules are the same real programming, not a guess."""
    if not active:return [],0
    rank=max(r for r,_ in active.values())
    winners=[bucket for r,bucket in active.values() if r==rank]
    if len(winners)>1:
        signatures=[tuple(sorted((k,v['title']) for k,v in b.items())) for b in winners]
        if len(set(signatures))>1:return [],0
    rows=sorted(winners[0].values(),key=lambda row:(row['start'],row['end']))
    return rows,rank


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


def parse_stream(stream, tvg_id, names, *, start, end, max_bytes=MAX_XML_BYTES, with_match=False, sink=None, hint=''):
    """Read XMLTV in chunks, retaining only an unambiguous channel's schedule.

    XMLTV channel declarations precede programmes per the XMLTV DTD. Exact
    declared/actual channel ID wins, then exact normalized name only when unique.
    No external entities, custom entities, or DTD downloads are allowed.
    """
    tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
    req=_forms(names)
    parser=expat.ParserCreate()
    parser.ExternalEntityRefHandler=lambda *args:1  # never retrieve external resources
    def reject(*args):raise ValueError('Entidade XMLTV não permitida')
    parser.EntityDeclHandler=reject
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    depth=0; root=False; current=None; capture=None; channel_count=0
    candidate_rows=0;candidate_overflow=False
    candidates={}  # cid -> [rank, {(start,end): row}]
    def opening(tag, attrs):
        nonlocal depth,root,current,capture,channel_count,candidate_overflow
        depth+=1
        if depth>32:raise ValueError('XMLTV profundo demais')
        if depth==1:
            if tag!='tv':raise ValueError('XMLTV inválido')
            root=True
        elif depth==2 and tag=='channel':
            channel_count+=1
            if channel_count>MAX_CHANNELS:raise ValueError('Limite do XMLTV atingido')
            cid=attrs.get('id','')[:512].strip()
            current={'channel':cid,'names':[]}
        elif depth==2 and tag=='programme':
            cid=attrs.get('channel','').strip()
            if cid and cid not in candidates:
                rank=_rank(tvg_id,req,cid,_forms([]),hint)
                if rank:
                    if len(candidates)<1024:candidates[cid]=[rank,{}]
                    else:candidate_overflow=True
            if cid and (sink is not None and sink.enabled or cid in candidates):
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
        nonlocal depth,current,capture,candidate_rows,candidate_overflow
        if depth==3 and capture is not None and current is not None:
            key,value=capture;capture=None
            value=_clean(value)
            if key=='name' and len(current['names'])<16:current['names'].append(value)
            elif key!='name' and value:current[key]=value
        if depth==2 and current is not None:
            cid=current['channel']
            if tag=='channel' and cid:
                if sink is not None:sink.channel(cid,current['names'])
                rank=_rank(tvg_id,req,cid,_forms(current['names']),hint)
                if rank:
                    if cid in candidates or len(candidates)<1024:
                        entry=candidates.setdefault(cid,[rank,{}])
                        entry[0]=max(entry[0],rank)
                    else:candidate_overflow=True
            elif tag=='programme' and current['title']:
                row={k:current[k] for k in ('title','description','start','end')}
                if sink is not None:sink.programme(cid,row)
                if cid in candidates:
                    bucket=candidates[cid][1]
                    key=(current['start'],current['end'])
                    if len(bucket)>=MAX_PROGRAMMES and key not in bucket:raise ValueError('Limite de programação XMLTV atingido')
                    if key not in bucket:
                        candidate_rows+=1
                        if candidate_rows>32768:candidate_overflow=True
                        else:bucket[key]=row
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
    # Provedor BR entrega XMLTV latin-1/cp1252 sem declarar encoding:
    # expat (default UTF-8) derrubava o feed inteiro. Sem declaracao
    # de encoding/BOM, bytes invalidos em UTF-8 viram cp1252; UTF-8
    # valido (inclusive partido entre chunks) passa exato. Com
    # encoding declarado, quem decodifica e o expat.
    _transcode={'decided':False,'active':False,
                'decoder':codecs.getincrementaldecoder('utf-8')('surrogateescape')}
    def feed_parser(chunk,final=False):
        if not _transcode['decided'] and chunk:
            _transcode['decided']=True
            head=chunk[:256]
            declared=(head.startswith((codecs.BOM_UTF8,codecs.BOM_UTF16_LE,
                                       codecs.BOM_UTF16_BE))
                      or (head.lstrip()[:5]==b'<?xml'
                          and b'encoding' in head.split(b'?>')[0].lower()))
            _transcode['active']=not declared
        if not _transcode['active']:
            parser.Parse(chunk,final);return
        text=_transcode['decoder'].decode(chunk,final)
        if _SURROGATE.search(text):
            text=''.join(bytes([ord(c)-0xDC00]).decode('cp1252','replace')
                         if 0xDC80<=ord(c)<=0xDCFF else c for c in text)
        parser.Parse(text.encode('utf-8'),final)
    try:
        while data:
            wire+=len(data)
            if wire>max_bytes:raise ValueError('Limite do XMLTV atingido')
            if inflater:
                while data:
                    expanded=inflater.decompress(data,min(65536,max_bytes-total+1))
                    total+=len(expanded)
                    if total>max_bytes:raise ValueError('Limite do XMLTV atingido')
                    feed_parser(expanded)
                    if inflater.unused_data:raise ValueError('XMLTV comprimido inválido')
                    data=inflater.unconsumed_tail
            else:
                total+=len(data)
                if total>max_bytes:raise ValueError('Limite do XMLTV atingido')
                feed_parser(data)
            data=read(32768)
        if inflater and not inflater.eof:raise ValueError('XMLTV comprimido incompleto')
        feed_parser(b'',True)
    except (expat.ExpatError,zlib.error):raise ValueError('XMLTV inválido') from None
    if not root:raise ValueError('XMLTV inválido')
    # An exact ID declared without programmes in the window must not
    # suppress weaker evidence (common provider shape: programmes live
    # under a sibling ID); _pick only considers active candidates.
    if candidate_overflow:
        # A partial candidate set could falsely resolve a common name. The
        # complete disk index can still safely evaluate it; never publish
        # a guess from the truncated streaming fallback.
        if sink is None or not sink.enabled:raise ValueError('Limite de candidatos XMLTV atingido')
        rows,rank=[],0
    else:rows,rank=_pick({cid:(r,bucket) for cid,(r,bucket) in candidates.items() if bucket})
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


def merge_blocks(rows,zone=None):
    """Funde blocos consecutivos identicos (canal 24h repetido hora
    a hora no feed) num bloco so, sem inventar programacao: titulo,
    descricao e a janela real primeiro-inicio/ultimo-fim."""
    merged=[]
    for row in sorted(rows,key=lambda r:(r['start'],r['end'])):
        last=merged[-1] if merged else None
        if (last and last['title']==row['title']
                and last.get('description','')==row.get('description','')
                and row['start']<=last['end']+60):
            if row['end']>last['end']:
                last=dict(last,end=row['end'])
                if zone is not None:last=labels(last,zone)
                merged[-1]=last
            continue
        merged.append(labels(row,zone) if zone is not None else dict(row))
    return merged


def day_schedule(rows,now,zone,day_count):
    date,midnight=day_bounds(now,zone,day_count)
    def view(n):
        start,end=midnight[n:n+2]
        found=merge_blocks(
            [row for row in rows if row['start']<end and row['end']>start],
            zone)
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
            CREATE TABLE channels(cid TEXT PRIMARY KEY,idkey TEXT,idbase TEXT) WITHOUT ROWID;
            CREATE INDEX channel_cid_nocase ON channels(cid COLLATE NOCASE);
            CREATE INDEX channel_idkey_idx ON channels(idkey,cid);
            CREATE INDEX channel_idbase_idx ON channels(idbase,cid);
            CREATE TABLE names(name TEXT,variant TEXT,regional TEXT,base TEXT,cid TEXT,
                PRIMARY KEY(name,cid)) WITHOUT ROWID;
            CREATE INDEX variant_name_idx ON names(variant,cid);
            CREATE INDEX regional_name_idx ON names(regional,cid);
            CREATE INDEX base_name_idx ON names(base,cid);
            CREATE TABLE programmes(cid TEXT,start INTEGER,end INTEGER,title TEXT,description TEXT,
                PRIMARY KEY(cid,start,end)) WITHOUT ROWID;
        ''')
        self.channel_rows=[];self.name_rows=[];self.programme_rows=[]
        # Keep only a bounded recent cache of seen IDs, not the entire feed.
        self.seen_cids=OrderedDict()

    def channel(self,cid,names):
        if not self.enabled:return
        self.seen_cids[cid]=None
        if len(self.seen_cids)>4096:self.seen_cids.popitem(last=False)
        self.channel_rows.append((cid,id_key(cid),_id_base(cid)))
        self.name_rows.extend((normalized_name(n),variant_name(n),regional_name(n),base_name(n),cid)
                              for n in names if normalized_name(n))
        if len(self.channel_rows)>=500 or len(self.name_rows)>=1000:self.flush()

    def programme(self,cid,row):
        if not self.enabled:return
        if cid not in self.seen_cids:
            # Feed so com <programme> (sem <channel>): o cid tambem e
            # evidencia e precisa ser achavel no indice.
            self.seen_cids[cid]=None
            if len(self.seen_cids)>4096:self.seen_cids.popitem(last=False)
            self.channel_rows.append((cid,id_key(cid),_id_base(cid)))
        self.programme_rows.append((cid,row['start'],row['end'],row['title'],row['description']))
        if len(self.programme_rows)>=500:self.flush()

    def flush(self):
        if not self.enabled:return
        try:
            self.db.executemany('INSERT OR IGNORE INTO channels VALUES (?,?,?)',self.channel_rows)
            self.db.executemany('INSERT OR IGNORE INTO names VALUES (?,?,?,?,?)',self.name_rows)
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

    def lookup(self,tvg_id,names,hint=''):
        tvg_id=tvg_id.strip() if isinstance(tvg_id,str) else ''
        req=_forms(names)
        with closing(sqlite3.connect(self.path)) as db:
            def rows_for(cid):
                return [dict(zip(('start','end','title','description'),row)) for row in db.execute(
                    'SELECT start,end,title,description FROM programmes WHERE cid=? ORDER BY start,end LIMIT ?',(cid,MAX_PROGRAMMES))]
            if tvg_id:
                exact=rows_for(tvg_id)
                if exact:return exact,2
            # Gather every channel that could reach a positive rank, then
            # score with the same rules as the streaming parser.
            found=set()
            def collect(sql,values):
                values=[v for v in values if v]
                if not values:return
                found.update(row[0] for row in db.execute(
                    sql.format(','.join('?' for _ in values))+' LIMIT 5001',tuple(values)))
            if tvg_id:
                collect('SELECT cid FROM channels WHERE cid IN ({})',[tvg_id])
                found.update(row[0] for row in db.execute(
                    'SELECT cid FROM channels WHERE cid=? COLLATE NOCASE LIMIT 5001',(tvg_id,)))
                collect('SELECT cid FROM channels WHERE idkey IN ({})',[id_key(tvg_id)])
                collect('SELECT cid FROM channels WHERE idbase IN ({})',[_id_base(tvg_id)])
                collect('SELECT DISTINCT cid FROM names WHERE regional IN ({})',[id_key(tvg_id)])
                collect('SELECT DISTINCT cid FROM names WHERE base IN ({})',[_id_base(tvg_id)])
            for field in ('name','variant','regional'):
                collect('SELECT DISTINCT cid FROM names WHERE '+field+' IN ({})',
                        req['norm' if field=='name' else field])
            collect('SELECT cid FROM channels WHERE idkey IN ({})',req['regional'])
            # Evidencia forte ja achada: candidatos so-base (rank<=.32)
            # nao vencem e nao podem estourar o teto e zerar o guia.
            if len(found)<300:
                collect('SELECT DISTINCT cid FROM names WHERE base IN ({})',
                        req['base']|({hint} if hint else set()))
                collect('SELECT cid FROM channels WHERE idbase IN ({})',
                        req['base']|({hint} if hint else set()))
            if len(found)>5000:return [],0
            best=[];best_rank=0;ambiguous=False
            for cid in found:
                forms={'norm':set(),'variant':set(),'regional':set(),'base':set()}
                for name,variant,regional,base in db.execute(
                        'SELECT name,variant,regional,base FROM names WHERE cid=?',(cid,)):
                    forms['norm'].add(name);forms['variant'].add(variant)
                    forms['regional'].add(regional);forms['base'].add(base)
                rank=_rank(tvg_id,req,cid,forms,hint)
                if not rank or rank<best_rank:continue
                rows=rows_for(cid)
                if not rows:continue
                if rank>best_rank:
                    best,best_rank,ambiguous=rows,rank,False
                else:
                    signature=lambda items:tuple((r['start'],r['end'],r['title']) for r in items)
                    ambiguous=ambiguous or signature(rows)!=signature(best)
            return ([],0) if ambiguous else (best,best_rank)



def fetch_cause(error):
    """Causa enumerada e segura do fetch EPG (sem URL/credencial/texto).

    dns/tls/http_status/timeout/429/too_large/parse/ssrf/busy/
    connection/unknown — o log distingue o que o reason generico
    fetch_error escondia (busy do host, timeout de geracao do
    xmltv.php, 403 de UA, redirect barrado, latin-1/HTML 200...).
    """
    import socket as _socket
    import ssl as _ssl
    status=getattr(error,'status',None)
    if type(status) is not int or not 100<=status<=599:status=None
    code=getattr(error,'code',None)
    diagnostic=getattr(error,'diagnostic',None)
    if status==429 or code in ('rate_limited','upstream_429'):
        return '429',429
    if diagnostic=='host_busy' or code=='temporary':
        return 'busy',status
    if code=='dns' or isinstance(error,_socket.gaierror):
        return 'dns',status
    if code in ('ssl','tls') or isinstance(error,_ssl.SSLError):
        return 'tls',status
    if code=='timeout' or isinstance(error,TimeoutError):
        return 'timeout',status
    if code in ('redirect_blocked','invalid_source'):
        return 'ssrf',status
    if getattr(error,'limit',None) is not None:
        return 'too_large',status
    if status is not None:
        return 'http_status',status
    if code=='connection' or isinstance(error,ConnectionError):
        return 'connection',status
    if isinstance(error,ValueError):
        text=str(error)
        if text.startswith('Limite') or 'limite' in text[:40].lower():
            return 'too_large',status
        return 'parse',status
    if isinstance(error,OSError):
        return 'connection',status
    return 'unknown',status


class XmltvGuide:
    """Fetch once per authorized feed/window; fast indexed lookup for zapping.
    Single-flight per feed; bounded temporary indexes and per-channel fallback.

    Falha transitoria de fetch nunca vira no_match nem envenena o
    feed: reason distingue fetch_cooldown/fetch_error/fetch_busy de
    no_match/no_source/cached_only_empty, cause enumera a causa
    (dns/tls/http_status/timeout/429/too_large/parse/ssrf/busy/
    connection) sem URL/credencial, busy/cooldown nao bloqueiam o
    retry, erro real bloqueia so com backoff curto (3s,6s,...60s) e
    o ultimo guia real continua servido enquanto o refresh falha.
    Warm/prefetch usa background_opener (fila do host, timeout de
    guia) em vez de disputar como foreground e morrer busy.
    """
    def __init__(self, opener, background_opener=None):
        self.opener=opener
        self.background_opener=background_opener
        self.lock=threading.Lock();self.cache=OrderedDict()
        self.feeds=OrderedDict();self.slots=threading.BoundedSemaphore(2);self.pending={};self.revoked_flights=set();self.weight=0
        # scope -> (retain_until, reason, block_until, cause, attempts, status)
        self.failures={}

    def _prune(self,now):
        for key,(expiry,index) in list(self.feeds.items()):
            if expiry<=now and (not index or expiry+FEED_STALE_SECONDS<=now):
                self.feeds.pop(key)
                if index:index.close()
        for key,failure in list(self.failures.items()):
            if failure[0]<=now:self.failures.pop(key)

    def close(self):
        with self.lock:
            for _,index in self.feeds.values():
                if index:index.close()
            self.feeds.clear();self.cache.clear();self.failures.clear();self.weight=0
            self.revoked_flights.update(self.pending)

    def invalidate(self,owner,revision=None):
        with self.lock:
            self.revoked_flights.update(key for key in self.pending if key[0]==owner and (revision is None or key[1]!=revision))
            for key,(_,index) in list(self.feeds.items()):
                if key[0]==owner and (revision is None or key[1]!=revision):
                    self.feeds.pop(key)
                    if index:index.close()
            for key in list(self.failures):
                if key[0]==owner and (revision is None or key[1]!=revision):
                    self.failures.pop(key)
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

    @staticmethod
    def _reason(rows):
        return 'ok' if rows else 'no_match'

    @staticmethod
    def _failure_view(failure,now):
        """(reason,cause,status) visivel agora; bloqueio vencido volta
        a cached_only_empty com a causa retida p/ diagnostico."""
        if failure is None:return 'cached_only_empty','',0
        reason='fetch_error' if failure[2]>now else 'cached_only_empty'
        if failure[1]=='fetch_cooldown':
            # Cooldown retido: grade mostra fetch_cooldown/429, nao
            # vazio generico, ate o transporte liberar o host.
            reason='fetch_cooldown'
        return reason,failure[3],failure[5] or 0

    def _lookup(self,owner,revision,feed,tvg_id,names,start,end,*,cached_only=False,refresh=False,hint=''):
        scope=(owner,revision,hashlib.sha256(feed.encode()).digest(),start,end)
        key=(*scope,tvg_id,tuple(names),hint)
        stale_index=None
        with self.lock:
            now=time.monotonic();self._prune(now)
            entry=self.feeds.get(scope)
            if entry and entry[1]:
                stale_index=entry[1]
                if not refresh or entry[0]>now:
                    self.feeds.move_to_end(scope)
                    rows,rank=entry[1].lookup(tvg_id,names,hint)
                    return rows,rank,self._reason(rows),'',0
            if refresh and entry and entry[1] is None and entry[0]>now:
                return [],0,'no_match','',0
            cached=self.cache.get(key)
            if not refresh and cached and cached[0]>now:
                self.cache.move_to_end(key)
                rows,rank=cached[1]
                return rows,rank,self._reason(rows),'',0
            failure=self.failures.get(scope)
            # Grade (cached_only) durante o voo do preview/warm espera o
            # mesmo single-flight em vez de perder e ficar indisponivel.
            wait=self.pending.get(scope) or self.pending.get(key)
            if cached_only:
                if wait is None:
                    reason,cause,status=self._failure_view(failure,now)
                    return [],0,reason,cause,status
                leader=False
            else:
                if failure and failure[2]>now:
                    if stale_index is not None:
                        rows,rank=stale_index.lookup(tvg_id,names,hint)
                        if rows:return rows,rank,'ok',failure[3],failure[5] or 0
                    return [],0,failure[1],failure[3],failure[5] or 0
                # Sentinel None = feed maior que o indice: fallback por
                # canal, limitado, sem reconstruir o indice a cada vez.
                build=entry is None or bool(refresh and entry and entry[1] and entry[0]<=now) or bool(refresh and entry and entry[1] is None and entry[0]<=now)
                flight=scope if build else key
                wait=self.pending.get(flight)
                if wait is None:
                    if not self.slots.acquire(False):
                        return [],0,'fetch_busy','busy',0
                    wait=self.pending[flight]=threading.Event();leader=True
                else:leader=False
        if not leader:
            if not wait.wait(20):
                return [],0,'fetch_busy','busy',0
            with self.lock:
                entry=self.feeds.get(scope)
                if entry and entry[1]:
                    rows,rank=entry[1].lookup(tvg_id,names,hint)
                    return rows,rank,self._reason(rows),'',0
                cached=self.cache.get(key)
                if cached and cached[0]>time.monotonic():
                    rows,rank=cached[1]
                    return rows,rank,self._reason(rows),'',0
                failure=self.failures.get(scope)
                oversized=entry and entry[1] is None
            if cached_only:
                reason,cause,status=self._failure_view(
                    failure,time.monotonic())
                return [],0,reason,cause,status
            # A feed larger than the bounded index can still answer each
            # authorized channel. Don't mistake another channel's result
            # for a permanent absence.
            if oversized:
                return self._lookup(owner,revision,feed,tvg_id,names,start,end,hint=hint)
            if failure:
                return [],0,failure[1],failure[3],failure[5] or 0
            return [],0,'fetch_error','unknown',0
        rows=[];rank=0;index=None;complete=False;reason='fetch_error'
        cause='unknown';status=0;retry_after=0
        opener=(self.background_opener
                if refresh and self.background_opener else self.opener)
        try:
            if build and shutil.disk_usage(tempfile.gettempdir()).free>=256*1024*1024:
                try:index=FeedIndex()
                except (OSError,sqlite3.Error):index=None
            with opener(feed) as stream:
                rows,rank=parse_stream(stream,tvg_id,names,start=start,end=end,with_match=True,sink=index,hint=hint,max_bytes=MAX_XML_BYTES)
            if index:
                index=index.finish()
                if index:rows,rank=index.lookup(tvg_id,names,hint)
            complete=True;reason=self._reason(rows);cause=''
        except Exception as error:
            rows=[];rank=0
            if index:index.close();index=None
            cause,status=fetch_cause(error)
            status=status or 0
            if cause=='429':
                reason='fetch_cooldown'
                from email.utils import parsedate_to_datetime
                raw=getattr(error,'raw_retry_after',getattr(error,'retry_after',None))
                try:
                    retry_after=int(raw) if str(raw).isdigit() else int(parsedate_to_datetime(raw).timestamp()-time.time())
                except (ValueError,TypeError,OverflowError,AttributeError):pass
                retry_after=max(0,min(86400,retry_after)) if getattr(error,'code',None)=='rate_limited' and raw is None else max(1,min(86400,retry_after)) if raw is not None else 30
            elif isinstance(error,(ValueError,OSError,RuntimeError,sqlite3.Error)):
                reason='fetch_error'
            else:
                raise
        finally:
            self.slots.release()
            with self.lock:
                stale=flight in self.revoked_flights
                self.revoked_flights.discard(flight)
                if stale:
                    if index:index.close()
                elif complete:
                    self.failures.pop(scope,None)
                    if build:
                        previous=self.feeds.get(scope)
                        if previous and previous[1] and previous[1] is not index:previous[1].close()
                        self.feeds[scope]=(time.monotonic()+FEED_FRESH_SECONDS,index)
                        self.feeds.move_to_end(scope)
                        while len(self.feeds)>FEED_INDEX_COUNT or sum(os.path.getsize(idx.path) for _,idx in self.feeds.values() if idx)>FEED_TOTAL_BYTES:
                            _,(_,old)=self.feeds.popitem(last=False)
                            if old:old.close()
                    self._remember_channel(key,rows,rank)
                else:
                    # Backoff curto e crescente; busy/429 nao bloqueiam
                    # (o transporte nem bate no provedor no cooldown, e
                    # busy e fila local). Ultimo guia real preservado:
                    # feeds[scope] nao e tocado na falha.
                    now=time.monotonic()
                    previous=self.failures.get(scope)
                    attempts=(previous[4]+1) if previous else 1
                    if cause=='429':
                        block_until=now+retry_after
                        retain=block_until+30
                    elif cause=='busy':
                        block_until=now
                        retain=now+10
                    else:
                        block_until=now+min(60,3*2**(attempts-1))
                        retain=block_until+180
                    self.failures[scope]=(retain,reason,block_until,
                                          cause,attempts,status)
                    while len(self.failures)>256:
                        self.failures.pop(next(iter(self.failures)))
                self.pending.pop(flight).set()
        if stale:
            return [],0,'fetch_error','unknown',0
        if not complete and stale_index is not None:
            # Refresh falhou: serve o ultimo guia real em vez de zerar
            # grade/preview/fullscreen/drawer (mesma fonte p/ todos).
            try:
                rows,rank=stale_index.lookup(tvg_id,names,hint)
            except Exception:
                rows,rank=[],0
            if rows:
                return rows,rank,'ok',cause,status
        return rows,rank,reason,cause,status

    def discard_revision(self,owner,revision):
        """Discard precisely the retired revision; never touch a newer list."""
        with self.lock:
            self.revoked_flights.update(key for key in self.pending if key[:2]==(owner,revision))
            for key,(_,index) in list(self.feeds.items()):
                if key[:2]==(owner,revision):
                    self.feeds.pop(key)
                    if index:index.close()
            for key in list(self.failures):
                if key[:2]==(owner,revision):self.failures.pop(key)
            for key,(_,_,weight) in list(self.cache.items()):
                if key[:2]==(owner,revision):
                    self.cache.pop(key);self.weight-=weight

    def prefetch(self,owner,revision,feeds,start,end,*,valid=lambda:True):
        """Build the index of every advertised feed once, without channel probes.
        Returns True when every feed answered (mesmo sem match)."""
        answered=True
        for feed in list(dict.fromkeys(feeds))[:MAX_FEEDS]:
            if not valid():break
            # Empty identity indexes the complete feed, not a guessed channel.
            _,_,reason,_,_=self._lookup(owner,revision,feed,'',(),start,end,refresh=True)
            if reason.startswith('fetch_'):answered=False
            if not valid():
                self.discard_revision(owner,revision)
                break
        return answered

    def get(self,owner,revision,feeds,tvg_id,names,start,end,*,cached_only=False,diagnostics=None,hint=''):
        # diagnostics (optional dict) receives only safe match metadata:
        # feed count, tvg-id presence, rank, reason/cause/status
        # enumerados. Never a feed URL or credential.
        fallback=[];fallback_rank=0;ambiguous=False;reasons=[];causes=[]
        for feed in feeds[:MAX_FEEDS]:
            rows,rank,reason,cause,status=self._lookup(
                owner,revision,feed,tvg_id,names,start,end,
                cached_only=cached_only,hint=hint)
            reasons.append(reason);causes.append((cause,status))
            if rank>fallback_rank and rows:
                fallback,fallback_rank=rows,rank
                ambiguous=False
                if rank==2:break
            elif rows and rank==fallback_rank:
                # Equally ranked different schedules in separate advertised
                # feeds are not proof of station identity. Never guess.
                signature=lambda items:tuple((r['start'],r['end'],r['title']) for r in items)
                ambiguous=ambiguous or signature(rows)!=signature(fallback)
        if ambiguous:fallback=[];fallback_rank=0
        if diagnostics is not None:
            if not feeds:reason='no_source'
            elif fallback:reason='ok'
            else:
                reason=next((r for r in ('fetch_cooldown','fetch_error',
                    'fetch_busy','cached_only_empty') if r in reasons),
                    'no_match')
            cause,status=next(((c,st) for c,st in causes if c),('',0))
            diagnostics.update(feeds=len(feeds[:MAX_FEEDS]),
                tvg_id=bool(isinstance(tvg_id,str) and tvg_id.strip()),
                rank=fallback_rank,rows=len(fallback),reason=reason,
                cause=cause,status=status or 0,
                cached_only=bool(cached_only))
        return [dict(row) for row in fallback]
