"""Device/profile scoped movie and live channel favorites. Store only verified catalog cards."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
import time

from catalog_store import classify
import credits
import sub_devices
from parental_categories import adult_category


_TABLES={'movie':'movie_favorites','live':'live_favorites'}
_SCOPE_LIMIT=200
_DEVICE_LIMIT=2000
_VERSION=re.compile(r'(?:[a-f0-9]{32}|[a-f0-9]{64})')
_PROFILE=re.compile(r'[a-z0-9_-]{1,60}')
_TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
_STREAM_ID=re.compile(r'[0-9]{1,18}')


class FavoriteProblem(Exception):
    def __init__(self,status,message):
        super().__init__(message)
        self.status=status


def migrate(db):
    for table in (_TABLES['movie'], _TABLES['live']):
        db.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
            device TEXT NOT NULL REFERENCES devices(code) ON DELETE CASCADE,
            profile TEXT NOT NULL,
            owner TEXT NOT NULL,
            revision TEXT NOT NULL,
            ref TEXT NOT NULL,
            favorite INTEGER NOT NULL CHECK(favorite IN (0,1)),
            updated_at INTEGER NOT NULL,
            card TEXT NOT NULL,
            PRIMARY KEY(device,profile,owner,revision,ref))""")
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS wv_{table}_device_removed
            AFTER DELETE ON devices BEGIN
              DELETE FROM {table} WHERE device=OLD.code;
            END""")


def _hash(value):
    return hashlib.sha256(value.encode('utf8')).hexdigest()


@dataclass(frozen=True)
class Scope:
    device: str
    owner: str
    revision: str
    mode: str
    storage_id: object = None
    legacy: str = ''


def _scope(db,catalog,tokenhash,revision):
    row=db.execute("""SELECT d.code,d.expires,d.blocked,COALESCE(m.archived,0) AS archived
                       FROM devices d LEFT JOIN client_meta m ON m.code=d.code
                       WHERE "+sub_devices.TOKEN_MATCH_D+""",(tokenhash,tokenhash)).fetchone()
    if not row:raise FavoriteProblem(401,'Dispositivo não registrado')
    now=int(time.time())
    device=row['code']
    if row['blocked'] or row['archived'] or row['expires']<=now or credits.device_financial_blocked(db,device,now):
        raise FavoriteProblem(403,'Dispositivo sem licença ativa')
    owner=catalog._selected_owner(db,device)
    if not owner:raise FavoriteProblem(409,'Nenhuma lista selecionada')
    active=catalog._active(db,owner)
    if active and active['id']==revision:
        return Scope(device,owner,revision,active['mode'],active.get('storage_id'))
    if not active and owner==device and not db.execute(
        'SELECT 1 FROM media.removed_primary WHERE device=?',(device,)).fetchone():
        legacy=db.execute('SELECT playlist FROM devices WHERE code=?',(device,)).fetchone()[0]
        if legacy!='[]' and _hash(legacy)==revision:
            return Scope(device,owner,revision,'legacy',legacy=legacy)
    raise FavoriteProblem(409,'Lista alterada; atualize o catálogo')


@contextmanager
def _snapshot(connect,catalog,*,write=False):
    # Read the active selection and license from one consistent view, then
    # recheck under the lock for a mutation. Provider I/O never holds this lock.
    with connect() as db:
        db.execute('ATTACH DATABASE ? AS media',(catalog.store.path,))
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db


def _text(value,limit,fallback='',*,confidential=()):
    if not isinstance(value,str):return fallback
    value=''.join(c if c.isprintable() else ' ' for c in value).strip()
    if (not value or '://' in value or
        re.search(r'\b(?:password|username|api[_-]?key|token)\s*=',value,re.I) or
        any(value==part or len(part)>=6 and part in value for part in confidential)):
        return fallback
    return value[:limit]


def _movie_not_found(kind):
    # The new server sync always excludes adult categories. Existing
    # local-only PIN/unlock behavior is deliberately not extended to the API.
    return FavoriteProblem(404, ('Canal' if kind=='live' else 'Filme') + ' não encontrado na lista selecionada')


def _ref(data,mode):
    fields=set(data)&{'category','id','seq','legacy_index'}
    if mode=='xtream' and fields=={'category','id'}:
        def ident(field):
            value=data[field]
            if not isinstance(value,str) and type(value) is not int:raise FavoriteProblem(400,'Referência de filme inválida')
            value=str(value)
            if not _STREAM_ID.fullmatch(value):raise FavoriteProblem(400,'Referência de filme inválida')
            return value
        cat,movie=ident('category'),ident('id')
        return 'x:'+cat+':'+movie,(cat,movie)
    if mode=='m3u' and fields=={'seq'} and type(data['seq']) is int and 1<=data['seq']<2**31:
        return 'm:'+str(data['seq']),(data['seq'],)
    if mode=='legacy' and fields=={'legacy_index'} and type(data['legacy_index']) is int and 0<=data['legacy_index']<200_000:
        return 'l:'+str(data['legacy_index']),(data['legacy_index'],)
    raise FavoriteProblem(400,'Referência de filme inválida')


def _local_card(db,scope,values,kind):
    idx=values[0]
    if scope.mode=='m3u':
        row=db.execute("""SELECT i.kind,i.category,m.name FROM media.catalog_items i
                       JOIN media.shared_metadata m ON m.id=i.meta_id
                       WHERE i.version=? AND i.seq=?""",(scope.storage_id,idx)).fetchone()
        if not row or row['kind']!=kind or adult_category(row['category']):
            raise _movie_not_found(kind)
        group=_text(row['category'],240)
        live_group={'group':group} if kind=='live' else {}
        return {'kind':kind,'version':scope.revision,'seq':idx,'id':idx,'category':group,
                'name':_text(row['name'],240,'Sem título'),**live_group}
    items=json.loads(scope.legacy)
    if not isinstance(items,list) or idx>=len(items) or not isinstance(items[idx],dict):
        raise _movie_not_found(kind)
    item=items[idx];group=item.get('group','');name=item.get('name','');url=item.get('url')
    if (not isinstance(url,str) or not isinstance(name,str) or not isinstance(group,str)
        or adult_category(group) or classify(group,name,url)!=kind):
        raise _movie_not_found(kind)
    return {'kind':kind,'version':scope.revision,'_wvLegacyIndex':idx,'_wvLegacyVersion':scope.revision,
            'group':_text(group,240),'name':_text(name,240,'Sem título')}


def _direct_catalog(catalog,scope,kind):
    source=catalog.direct_source(scope.owner)
    if not source or source[0]!=scope.revision:
        raise FavoriteProblem(409,'Lista alterada; atualize o catálogo')
    config=source[1]
    try:
        names={i['id']:i['name'] for i in catalog.direct.categories(scope.owner,scope.revision,config,kind)}
    except (ValueError,OSError):
        raise FavoriteProblem(502,'O provedor não respondeu') from None
    return config,names


def _direct_card(catalog,scope,values,kind):
    cat,movie=values
    config,names=_direct_catalog(catalog,scope,kind)
    if cat not in names or adult_category(names[cat]):
        raise _movie_not_found(kind)
    secret=tuple(str(v) for v in config.get('auth',{}).values() if v)
    # The same actual category/item validation used by the Xtream catalog.
    # Never retain the playback token, icon URL or raw provider metadata.
    try:
        row=catalog.direct.resolve_item(scope.owner,scope.revision,config,kind,cat,movie)
    except ValueError:
        raise _movie_not_found(kind) from None
    except OSError:
        raise FavoriteProblem(502,'O provedor não respondeu') from None
    return {'kind':kind,'name':_text(row['name'],240,'Sem título',confidential=secret),
            'version':scope.revision,'category':cat,'id':movie,'direct':True,
            **({'group':_text(names[cat],240,confidential=secret)} if kind=='live' else {})}


def _read(db,keys,table):
    return [{'item':json.loads(row['card']),'favorite':bool(row['favorite'])}
        for row in db.execute(f"""SELECT card,favorite FROM {table}
            WHERE device=? AND profile=? AND owner=? AND revision=?
            ORDER BY updated_at DESC, ref LIMIT ?""",(*keys,_SCOPE_LIMIT))]


def _save(db,keys,ref,favorite,card,table):
    exists=db.execute(f"""SELECT 1 FROM {table}
        WHERE device=? AND profile=? AND owner=? AND revision=? AND ref=?""",(*keys,ref)).fetchone()
    if not exists:
        device,_,owner,revision=keys
        # Revisões anteriores NÃO são apagadas: após uma migração de DNS
        # (mesmo usuário/senha, revisão nova) os favoritos antigos são
        # reassociados por identidade de conteúdo na leitura. Apagar aqui
        # destruiria essa preservação se o cliente favoritasse algo antes
        # de listar. O limite por aparelho continua valendo.
        if (db.execute(f'SELECT COUNT(*) FROM {table} WHERE device=?',(device,)).fetchone()[0]>=_DEVICE_LIMIT
            or db.execute(f"""SELECT COUNT(*) FROM {table}
                WHERE device=? AND profile=? AND owner=? AND revision=?""",keys).fetchone()[0]>=_SCOPE_LIMIT):
            raise FavoriteProblem(409,'Limite de favoritos sincronizados atingido neste dispositivo')
    db.execute(f"""INSERT INTO {table}(device,profile,owner,revision,ref,favorite,updated_at,card)
        VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(device,profile,owner,revision,ref) DO UPDATE SET
        favorite=excluded.favorite,updated_at=excluded.updated_at,card=excluded.card""",
        (*keys,ref,int(favorite),time.time_ns()//1_000_000,json.dumps(card,ensure_ascii=False,separators=(',',':'))))


def _identity_key(kind,card):
    return (kind,str(card.get('name','')).strip().casefold(),
            str(card.get('category') or card.get('group') or '').strip().casefold())

def _rematch(db,catalog,scope,kind,card):
    """Reassocia um favorito de revisão anterior ao conteúdo atual.

    Identidade é o conteúdo, não a revisão nem o DNS: Xtream exige mesma
    categoria+id e mesmo nome no catálogo novo; M3U exige nome+categoria
    únicos na lista nova. Sem correspondência única e verificada, o
    favorito antigo não é inventado na lista nova.
    """
    name=_text(card.get('name'),240)
    if not name:return None
    if scope.mode=='xtream':
        category=str(card.get('category',''));ident=str(card.get('id',''))
        if not _STREAM_ID.fullmatch(category) or not _STREAM_ID.fullmatch(ident):
            return None
        row=None
        try:
            row=db.execute("""SELECT payload FROM media.xtream_entries e
                JOIN media.xtream_collections c ON c.id=e.collection
                WHERE c.owner=? AND c.revision=? AND e.kind=? AND e.category=? AND e.ident=?
                LIMIT 2""",(scope.owner,scope.revision,kind,category,ident)).fetchall()
        except Exception:
            row=None
        if row:
            if len(row)!=1:return None
            try:payload=json.loads(row[0][0])
            except (TypeError,ValueError):return None
            found=_text(payload.get('name'),240) if isinstance(payload,dict) else ''
            if not found or found.casefold()!=name.casefold():return None
        else:
            # Sem snapshot local: confirma no provedor atual (novo DNS).
            try:
                config,names=_direct_catalog(catalog,scope,kind)
                if category not in names or adult_category(names[category]):return None
                item=catalog.direct.resolve_item(scope.owner,scope.revision,config,kind,category,ident)
            except (ValueError,OSError,FavoriteProblem):
                return None
            if _text(item.get('name'),240).casefold()!=name.casefold():return None
            names_group=names.get(category,'')
            new_card={'kind':kind,'name':name,'version':scope.revision,
                      'category':category,'id':ident,'direct':True}
            if kind=='live':new_card['group']=_text(names_group,240)
            return 'x:'+category+':'+ident,new_card
        new_card={'kind':kind,'name':name,'version':scope.revision,
                  'category':category,'id':ident,'direct':True}
        if kind=='live' and card.get('group'):new_card['group']=_text(card['group'],240)
        return 'x:'+category+':'+ident,new_card
    if scope.mode=='m3u':
        category=_text(card.get('category') or card.get('group'),240)
        rows=db.execute("""SELECT i.seq,i.category FROM media.catalog_items i
            JOIN media.shared_metadata m ON m.id=i.meta_id
            WHERE i.version=? AND i.kind=? AND m.name COLLATE NOCASE=?
              AND (?='' OR i.category COLLATE NOCASE=?) LIMIT 2""",
            (scope.storage_id,kind,name,category,category)).fetchall()
        if len(rows)!=1:return None
        seq,group=rows[0]
        if adult_category(group):return None
        new_card={'kind':kind,'version':scope.revision,'seq':seq,'id':seq,
                  'category':_text(group,240),'name':name}
        if kind=='live':new_card['group']=_text(group,240)
        return 'm:'+str(seq),new_card
    return None

def _preserve_previous(connect,catalog,scope,profile,kind,table,entries,tokenhash):
    """Traz favoritos de revisões anteriores (ex.: antes da migração de DNS)."""
    with _snapshot(connect,catalog) as db:
        if _scope(db,catalog,tokenhash,scope.revision)!=scope:return entries
        older=db.execute(f"""SELECT card,favorite,updated_at FROM {table}
            WHERE device=? AND profile=? AND owner=? AND revision!=?
            ORDER BY updated_at DESC LIMIT ?""",
            (scope.device,profile,scope.owner,scope.revision,_DEVICE_LIMIT)).fetchall()
    if not older:return entries
    present={_identity_key(kind,e['item']) for e in entries}
    latest={}
    for row in older:
        try:card=json.loads(row['card'])
        except (TypeError,ValueError):continue
        if not isinstance(card,dict):continue
        key=_identity_key(kind,card)
        if key not in latest:latest[key]=(bool(row['favorite']),card)
    additions=[]
    for key,(favorite,card) in latest.items():
        if not favorite or key in present:continue
        with _snapshot(connect,catalog) as db:
            matched=_rematch(db,catalog,scope,kind,card)
        if matched:
            ref,new_card=matched
            additions.append((ref,new_card))
            present.add(key)
    if not additions:return entries
    keys=(scope.device,profile,scope.owner,scope.revision)
    with _snapshot(connect,catalog,write=True) as db:
        if _scope(db,catalog,tokenhash,scope.revision)!=scope:return entries
        for ref,new_card in additions:
            try:_save(db,keys,ref,True,new_card,table)
            except FavoriteProblem:break
    return entries+[{'item':card,'favorite':True} for _ref,card in additions]

def execute(connect,catalog,data,rate,*,kind='movie'):
    table=_TABLES[kind]
    token=data.get('token')
    if not isinstance(token,str) or not _TOKEN.fullmatch(token):
        raise FavoriteProblem(401,'Dispositivo não registrado')
    if catalog is None:raise FavoriteProblem(503,'Catálogo indisponível')
    action,profile,revision=data.get('action'),data.get('profile'),data.get('version')
    common={'action','profile','version','token','parental_filter'}
    if (not isinstance(profile,str) or not _PROFILE.fullmatch(profile) or not isinstance(revision,str)
        or not _VERSION.fullmatch(revision) or action not in ('list','set')
        or ('parental_filter' in data and type(data['parental_filter']) is not bool)):
        raise FavoriteProblem(400,'Consulta de favoritos inválida')
    if action=='list' and set(data)-common or action=='set' and (
        set(data)-common-{'favorite','category','id','seq','legacy_index'} or type(data.get('favorite')) is not bool):
        raise FavoriteProblem(400,'Consulta de favoritos inválida')
    tokenhash=_hash(token)
    with _snapshot(connect,catalog) as db:
        scope=_scope(db,catalog,tokenhash,revision)
        keys=(scope.device,profile,scope.owner,revision)
        if not rate((kind+'-favorite',scope.device,action),60 if action=='set' else 30,60):
            raise FavoriteProblem(429,'Tente novamente em instantes')
        if action=='list':
            entries=_read(db,keys,table)
        else:
            ref,values=_ref(data,scope.mode)
            if scope.mode!='xtream':
                card=_local_card(db,scope,values,kind)
            elif not data['favorite']:
                # A confirmed old favorite can still be removed when the
                # external provider is temporarily unavailable.
                existing=db.execute(f"""SELECT card FROM {table}
                    WHERE device=? AND profile=? AND owner=? AND revision=? AND ref=?""",(*keys,ref)).fetchone()
                card=json.loads(existing['card']) if existing else None
            else:
                card=None
    if action=='list':
        entries=_preserve_previous(connect,catalog,scope,profile,kind,table,entries,tokenhash)
        if entries and scope.mode=='xtream':
            # Upstream can change a category label without touching the
            # selected source revision. Check once, not once per favorite.
            _,names=_direct_catalog(catalog,scope,kind)
            entries=[entry for entry in entries if entry['item']['category'] in names and
                     not adult_category(names[entry['item']['category']])]
            with _snapshot(connect,catalog) as db:
                if _scope(db,catalog,tokenhash,revision)!=scope:
                    raise FavoriteProblem(409,'Lista alterada; atualize o catálogo')
        return {'entries':entries,'revision':revision}
    if card is None:card=_direct_card(catalog,scope,values,kind)
    with _snapshot(connect,catalog,write=True) as db:
        if _scope(db,catalog,tokenhash,revision)!=scope:
            raise FavoriteProblem(409,'Lista alterada; atualize o catálogo')
        _save(db,keys,ref,data['favorite'],card,table)
    return {'item':card,'favorite':data['favorite'],'revision':revision}
