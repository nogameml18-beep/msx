"""License-scoped, bounded per-record synchronization for WhoVision playback."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import threading
from sqlite3 import complete_statement
import time

from catalog_store import classify
import credits
import sub_devices
from parental_categories import adult_category

PATH='/api/device/profile-cloud'
PRESENCE_PATH=PATH+'/presence'
PRESENCE_TTL=100
_PRESENCE_LIMIT=4096
_PRESENCE_PEERS=32
_PRESENCE_ACTIONS=('check','claim','heartbeat','release')
_PRESENCE_LOCK=threading.Lock()
_PRESENCE={}
_presence_clock=time.monotonic

_TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
_VERSION=re.compile(r'(?:[a-f0-9]{32}|[a-f0-9]{64})')
_IDENT=re.compile(r'[0-9]{1,18}')
_PROFILE=re.compile(r'[a-z0-9_-]{1,60}')
_KEY=re.compile(r'[a-f0-9]{64}')
_ACCOUNT=re.compile(r'[a-f0-9]{32}')
_PRESENCE_SESSION=re.compile(r'[a-f0-9]{32}')
_KINDS=('profile','settings','favorite','progress')
_MEDIA=('movie','series','episode','live')
_NUMBERED=re.compile(r'\b[st](\d{1,3})[ ._-]*e(\d{1,6})\b',re.I)
_LIMIT=640
_PER_PROFILE=156
_BATCH=25
_PREFS={
    'quality': ('auto','uhd'), 'buffer': ('fast','normal','stable'),
    'fit': ('contain','cover'), 'timing': (True,False), 'marathon': (True,False),
}


class Problem(Exception):
    def __init__(self,status,message):
        super().__init__(message)
        self.status=status


def _reject(message='Dados da sincronização inválidos'):
    raise Problem(400,message)


def _missing():
    raise Problem(404,'Conteúdo não encontrado na lista selecionada')


def _encoded(value):
    return json.dumps(value,separators=(',',':'),ensure_ascii=False,sort_keys=True)


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def migrate(db):
    schema="""
      CREATE TABLE IF NOT EXISTS profile_cloud_member(
        device TEXT PRIMARY KEY,
        cohort INTEGER NOT NULL,
        account TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS profile_cloud_cohort ON profile_cloud_member(account,cohort);
      CREATE TABLE IF NOT EXISTS profile_cloud_record(
        account TEXT NOT NULL, kind TEXT NOT NULL, profile TEXT NOT NULL,
        key TEXT NOT NULL, value TEXT NOT NULL, reference TEXT, updated_at INTEGER NOT NULL,
        PRIMARY KEY(account, kind, profile, key)
      ) WITHOUT ROWID;
      CREATE TRIGGER IF NOT EXISTS wv_profile_cloud_device_removed
        AFTER DELETE ON devices BEGIN
          DELETE FROM profile_cloud_member WHERE device=OLD.code;
        END;
      CREATE TRIGGER IF NOT EXISTS wv_profile_cloud_member_removed
        AFTER DELETE ON profile_cloud_member
        WHEN NOT EXISTS(SELECT 1 FROM profile_cloud_member WHERE account=OLD.account) BEGIN
          DELETE FROM profile_cloud_record WHERE account=OLD.account;
        END;
      CREATE TRIGGER IF NOT EXISTS wv_profile_cloud_group_changed
        AFTER UPDATE OF group_id ON client_meta
        WHEN OLD.group_id IS NOT NEW.group_id BEGIN
          DELETE FROM profile_cloud_member WHERE device=NEW.code;
        END;
      CREATE TRIGGER IF NOT EXISTS wv_profile_cloud_group_added
        AFTER INSERT ON client_meta
        WHEN NEW.group_id IS NOT NULL BEGIN
          DELETE FROM profile_cloud_member WHERE device=NEW.code AND cohort!=NEW.group_id;
        END;
      CREATE TRIGGER IF NOT EXISTS wv_profile_cloud_group_removed
        AFTER DELETE ON client_meta
        WHEN OLD.group_id IS NOT NULL BEGIN
          DELETE FROM profile_cloud_member WHERE device=OLD.code;
        END;
    """
    statement=''
    for line in schema.splitlines(keepends=True):
        statement+=line
        if complete_statement(statement):
            db.execute(statement)
            statement=''


def _device(db,code):
    return db.execute("""SELECT d.code,d.expires,d.blocked,
       COALESCE(m.group_id,-1) AS cohort,COALESCE(m.archived,0) AS archived
       FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()


def allowed_device(db,code):
    row=_device(db,code)
    now=int(time.time())
    if not row or row['blocked'] or row['archived'] or row['expires']<=now or credits.device_financial_blocked(db,code,now):
        raise Problem(403,'Dispositivo sem licença ativa')
    return row


def member(db,code):
    row=_device(db,code)
    if not row:raise Problem(404,'Dispositivo não encontrado')
    result=db.execute("SELECT account,cohort FROM profile_cloud_member WHERE device=?",(code,)).fetchone()
    if result and result['cohort']==row['cohort']:return result['account']
    if result:db.execute("DELETE FROM profile_cloud_member WHERE device=?",(code,))
    account=secrets.token_hex(16)
    db.execute("INSERT INTO profile_cloud_member(device,cohort,account) VALUES (?,?,?)",(code,row['cohort'],account))
    return account


def link(db,destination,source):
    if destination==source:_reject('Escolha outro aparelho')
    own=allowed_device(db,destination)
    parent=allowed_device(db,source)
    if own['cohort']!=parent['cohort']:
        raise Problem(403,'Aparelhos pertencem a contas administrativas diferentes')
    target_account=member(db,destination)
    source_account=member(db,source)
    if target_account==source_account:return
    # Never implicitly merge two households or discard existing local cloud state.
    if db.execute("""SELECT 1 FROM profile_cloud_record WHERE account=? AND NOT
        (kind='profile' AND profile='principal' AND key='' AND value=?) LIMIT 1""",
        (target_account,_encoded({'name':'Principal','avatar':0}))).fetchone() or db.execute(
       "SELECT 1 FROM profile_cloud_member WHERE account=? AND device!=? LIMIT 1",(target_account,destination)).fetchone():
        raise Problem(409,'Este aparelho já possui dados na nuvem. Separe-o da conta antes de vincular.')
    db.execute("DELETE FROM profile_cloud_member WHERE device=?",(destination,))
    db.execute("INSERT INTO profile_cloud_member VALUES (?,?,?)",(destination,own['cohort'],source_account))


def unlink(db,code):
    allowed_device(db,code)
    # Do not discard the single remaining holder's history. Only an actual
    # member of a shared account can detach. History stays on the other TVs.
    account=member(db,code)
    if not db.execute("SELECT 1 FROM profile_cloud_member WHERE account=? AND device!=?",(account,code)).fetchone():
        raise Problem(409,'O aparelho não faz parte de uma conta compartilhada')
    db.execute("DELETE FROM profile_cloud_member WHERE device=?",(code,))
    member(db,code)


@dataclass(frozen=True)
class Scope:
    code: str
    owner: str
    version: str
    mode: str
    storage: object=None
    meta_scope: object=None
    scope_proof: str=''
    legacy: str=''


@contextmanager
def _snapshot(connect,catalog,write=False):
    with connect() as db:
        db.execute('ATTACH DATABASE ? AS media',(catalog.store.path,))
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db


def _scope(db,catalog,hashed,version):
    row=db.execute("SELECT code FROM devices WHERE "+sub_devices.TOKEN_MATCH,(hashed,hashed)).fetchone()
    if not row:raise Problem(401,'Dispositivo não registrado')
    code=row['code']
    allowed_device(db,code)
    owner=catalog._selected_owner(db,code)
    active=catalog._active(db,owner) if owner else None
    if active and active['id']==version:
        meta_scope=active.get('scope_id')
        origin=db.execute("SELECT name FROM media.metadata_scopes WHERE id=?",(meta_scope,)).fetchone() if meta_scope is not None else None
        return Scope(code,owner,version,active['mode'],active.get('storage_id'),meta_scope,
                     _hash(origin['name']) if origin else '')
    if not active and owner==code and not db.execute(
       "SELECT 1 FROM media.removed_primary WHERE device=?",(code,)).fetchone():
        legacy=db.execute("SELECT playlist FROM devices WHERE code=?",(code,)).fetchone()[0]
        if legacy!='[]' and _hash(legacy)==version:
            return Scope(code,owner,version,'legacy',legacy=legacy)
    raise Problem(409,'Lista alterada; atualize o catálogo')


@dataclass(frozen=True)
class _Presence:
    account: str
    profile: str
    version: str
    session: str
    binding: str
    expires: float
    device: str=''


def _presence_binding(tokenhash):
    # Revoked/recovered bearers stop advertising presence immediately; never
    # store bearer strings or return peer identities to another client.
    return _hash('profile-presence:'+tokenhash)


def _presence_result(*,in_use=False,active=False):
    return {'in_use':in_use,'conflict':in_use,'active':active,'ttl_seconds':PRESENCE_TTL}


def _presence_peer(db,catalog,device,lease):
    authorized=db.execute("""SELECT d.tokenhash,m.account,m.cohort,
                COALESCE(x.group_id,-1) AS current_cohort
            FROM devices d JOIN profile_cloud_member m ON m.device=d.code
            LEFT JOIN client_meta x ON x.code=d.code WHERE d.code=?""",(device,)).fetchone()
    if not authorized or authorized['account']!=lease.account or authorized['cohort']!=authorized['current_cohort']:
        return False
    # Sessão do principal ou de um sub ativo dele: o binding precisa
    # corresponder a um token vigente do cliente.
    hashes=[authorized['tokenhash']]
    hashes += [r[0] for r in db.execute(
        'SELECT tokenhash FROM sub_devices WHERE parent_code=? AND revoked_at IS NULL AND blocked=0',(device,))]
    matched=next((h for h in hashes if _presence_binding(h)==lease.binding),None)
    if not matched:
        return False
    try:
        return _scope(db,catalog,matched,lease.version).code==device
    except Problem:
        return False


def execute_presence(connect,catalog,token,version,rate,body):
    """Advisory profile usage, scoped to existing explicitly linked accounts.

    Leases are memory-only, bounded, and expire automatically if a page or
    service goes away. They never alter any profile records or deny playback.
    """
    if not isinstance(token,str) or not _TOKEN.fullmatch(token):
        raise Problem(401,'Dispositivo não registrado')
    if (not isinstance(version,str) or not _VERSION.fullmatch(version) or not isinstance(body,dict)
            or set(body)!={'version','profile','session','action'} or body.get('version')!=version):
        _reject('Dados de presença inválidos')
    profile,session,action=body['profile'],body['session'],body['action']
    if (not isinstance(profile,str) or not _PROFILE.fullmatch(profile) or not isinstance(session,str)
            or not _PRESENCE_SESSION.fullmatch(session) or action not in _PRESENCE_ACTIONS):
        _reject('Dados de presença inválidos')
    if catalog is None:
        raise Problem(503,'Catálogo indisponível')
    hashed=_hash(token)
    if not rate(('profile-presence',hashed),40,60):
        raise Problem(429,'Tente novamente em instantes')
    with _snapshot(connect,catalog) as db:
        scope=_scope(db,catalog,hashed,version)
        membership=db.execute("""SELECT m.account FROM profile_cloud_member m
            LEFT JOIN client_meta x ON x.code=m.device
            WHERE m.device=? AND m.cohort=COALESCE(x.group_id,-1)""",(scope.code,)).fetchone()
        # Reading or checking use must not create cloud accounts, profiles,
        # favorites or history. A standalone/unmaterialized scope is neutral.
        if membership is None:
            return _presence_result()
        account=membership['account']
        binding=_presence_binding(hashed)
        sub=sub_devices.by_tokenhash(db,hashed)
        if sub and action in ('claim','heartbeat'):
            prow=db.execute("SELECT value FROM profile_cloud_record WHERE account=? AND kind='profile' AND profile=? AND key=''",
                            (account,profile)).fetchone()
            pname=pavatar=None
            if prow:
                try:
                    pval=json.loads(prow['value']) or {}
                    pname,pavatar=pval.get('name'),pval.get('avatar')
                except (TypeError,ValueError):
                    pass
            sub_devices.set_profile(db,sub['id'],profile,pname,pavatar)
            sub_devices.touch(db,sub['id'],int(time.time()))
        with _PRESENCE_LOCK:
            now=_presence_clock()
            for device in tuple(_PRESENCE):
                if _PRESENCE[device].expires<=now:
                    del _PRESENCE[device]
            previous=_PRESENCE.get(binding)
            same=bool(previous and (previous.account,previous.profile,previous.version,previous.session,previous.binding)
                      ==(account,profile,version,session,binding))
            if action=='release':
                if same:del _PRESENCE[binding]
                return _presence_result()
            if action=='heartbeat':
                if same:
                    _PRESENCE[binding]=_Presence(account,profile,version,session,binding,now+PRESENCE_TTL,scope.code)
                return _presence_result(active=same)
            peers=[(lease.device,lease) for key,lease in _PRESENCE.items()
                   if key!=binding and lease.account==account and lease.profile==profile][:_PRESENCE_PEERS]
            active=same
            if action=='claim' and (previous is not None or len(_PRESENCE)<_PRESENCE_LIMIT):
                # Advisory only: a user's "use anyway" claim is always
                # recorded independently of devices already on this profile.
                _PRESENCE[binding]=_Presence(account,profile,version,session,binding,now+PRESENCE_TTL,scope.code)
                active=True
        for device,lease in peers:
            if _presence_peer(db,catalog,device,lease):
                with _PRESENCE_LOCK:
                    current=_PRESENCE.get(lease.binding)
                    if (current and current.expires>_presence_clock() and
                        (current.account,current.profile,current.version,current.session,current.binding)==
                        (lease.account,lease.profile,lease.version,lease.session,lease.binding)):
                        return _presence_result(in_use=True,active=active)
        return _presence_result(active=active)


def _safe_string(value,limit):
    if not isinstance(value,str) or not value.strip() or any(not c.isprintable() for c in value) or             re.search(r'://|\b(?:password|username|api[_-]?key|token|bearer)\s*[:=]|\bwww\.',value,re.I):
        return ''
    return value.strip()[:limit]


def _distinct_title(value, secret=()):
    name=_safe_string(value,180)
    if not name or any(name==item or len(item)>=6 and item in name for item in secret):
        return 'Sem título'
    return name


def _value(kind,val):
    if val is None:return None
    if kind=='favorite' and type(val) is bool:return val
    if kind=='profile' and isinstance(val,dict) and {'name','avatar'}<=set(val)<={'name','avatar','kids'}:
        if isinstance(val['name'],str) and 1<=len(val['name'].strip())<=24 and _safe_string(val['name'],24) and type(val['avatar']) is int and 0<=val['avatar']<=31 and type(val.get('kids',False)) is bool:
            # kids=True: perfil infantil; a trava é o PIN parental do
            # cliente (nunca um PIN novo em texto/hash sincronizado).
            out={'name':val['name'].strip(),'avatar':val['avatar']}
            if 'kids' in val:out['kids']=val['kids']
            return out
    if kind=='settings' and isinstance(val,dict) and val and set(val)<=set(_PREFS):
        if all(type(v) is type(_PREFS[k][0]) and v in _PREFS[k] for k,v in val.items()):return val
    if kind=='progress' and isinstance(val,dict) and {'position','duration'}<=set(val)<= {'position','duration','completed'}:
        p,d=val['position'],val['duration']
        if type(p) in (int,float) and type(d) in (int,float) and 0<=p<=d<=432_000 and d>0 and type(val.get('completed',False)) is bool:
            return {'position':round(p,3),'duration':round(d,3),'completed':val.get('completed',False)}
    _reject()


def _number(value,limit):
    return type(value) is int and 0<=value<limit


def _identify(value):
    if type(value) not in (int,str) or not _IDENT.fullmatch(str(value)):_reject()
    return str(value)


def _episode(name,card):
    match=_NUMBERED.search(name) if isinstance(name,str) else None
    if match:card.update(season=int(match[1]),episode=int(match[2]))
    return card


def _local_resolve(db,scope,item,legacy):
    kind=item.get('kind')
    if kind not in _MEDIA:_reject()
    if scope.mode=='m3u' and set(item)=={'kind','seq'} and _number(item['seq'],2**31) and item['seq']:
        row=db.execute("""SELECT i.meta_id,i.kind,i.category,m.name,m.fingerprint FROM media.catalog_items i
          JOIN media.shared_metadata m ON m.id=i.meta_id WHERE i.version=? AND i.seq=?""",
          (scope.storage,item['seq'])).fetchone()
        if not row or adult_category(row['category']) or (kind!=row['kind'] and not (
            kind=='episode' and row['kind']=='series' and _NUMBERED.search(row['name']))):_missing()
        # Shared metadata ID has an index, and includes origin scope. A reused
        # sequence number is never treated as identity in a refreshed playlist.
        refs=db.execute("SELECT seq FROM media.catalog_items WHERE meta_id=? AND version=? LIMIT 2",
                        (row['meta_id'],scope.storage)).fetchall()
        # Identical duplicated titles cannot safely be reassociated by title.
        if len(refs)!=1:_missing()
        # Fingerprint de conteúdo (sem DNS/escopo): migrar de servidor
        # com o mesmo usuário/senha preserva favoritos e progresso.
        ref={'mode':'m3u','fingerprint':bytes(row['fingerprint']).hex(),'kind':kind}
        return ref
    if scope.mode=='legacy' and set(item)=={'kind','legacy_index'} and _number(item['legacy_index'],200_000):
        items=legacy
        idx=item['legacy_index']
        if idx>=len(items) or not isinstance(items[idx],dict):_missing()
        raw=items[idx]
        name,category,url=raw.get('name',''),raw.get('group',''),raw.get('url','')
        if not all(isinstance(x,str) for x in (name,category,url)) or adult_category(category):_missing()
        source_kind=classify(category,name,url)
        if kind!=source_kind and not (kind=='episode' and source_kind=='series' and _NUMBERED.search(name)):_missing()
        # No stable cross-import identity is present in legacy unindexed lists.
        return {'mode':'legacy','version':scope.version,'index':idx,'kind':kind}
    _reject()


def _direct_ctx(catalog,scope):
    source=catalog.direct_source(scope.owner)
    if not source or source[0]!=scope.version:
        raise Problem(409,'Lista alterada; atualize o catálogo')
    config=source[1]
    # Identidade é a CONTA (usuário/senha), não o DNS: migrar o cliente
    # para outro servidor cadastrado com o mesmo usuário/senha preserva
    # favoritos e progresso. IDs numéricos iguais de contas diferentes
    # continuam não intercambiáveis. Só o hash fica gravado.
    return config,_hash(_encoded(config.get('auth',{})))


def _direct_resolve(catalog,scope,item,direct,names):
    kind=item.get('kind')
    if kind not in _MEDIA or not {'kind','category','id'}<=set(item)<={'kind','category','id','series_id'}:_reject()
    category,ident=_identify(item['category']),_identify(item['id'])
    lookup='series' if kind=='episode' else kind
    config,source=direct
    if category not in _category_names(catalog,scope,config,lookup,names):_missing()
    try:
        if kind=='episode':
            series=_identify(item.get('series_id'))
            row=catalog.direct.resolve_item(scope.owner,scope.version,config,'series',category,series)
            ep=next((ep for ep in catalog.direct.episodes(scope.owner,scope.version,config,row['token']) if ep['id']==ident),None)
            if ep is None:_missing()
            row=ep
        else:
            if 'series_id' in item:_reject()
            series=None
            row=catalog.direct.resolve_item(scope.owner,scope.version,config,kind,category,ident)
    except ValueError:_missing()
    except OSError:raise Problem(502,'O provedor não respondeu') from None
    private=tuple(str(v) for v in config.get('auth',{}).values() if v)
    return {'mode':'xtream','source':source,'kind':kind,'category':category,'id':ident,
            'name':_distinct_title(row['name'],private),**({'series_id':series,
             'season':int(row['season']) if str(row.get('season','')).isdigit() and len(str(row['season']))<=4 else 0,
             'episode':int(row['episode']) if str(row.get('episode','')).isdigit() and len(str(row['episode']))<=4 else 0} if series else {})}


def _category_names(catalog,scope,config,kind,names):
    if kind not in names:
        names[kind]={}
        try:
            names[kind]={str(c['id']):_safe_string(c['name'],180) for c in
                         catalog.direct.categories(scope.owner,scope.version,config,kind) if not adult_category(c['name'])}
        except (ValueError,OSError):
            pass  # A provider outage never erases cloud records.
    return names[kind]


def _legacy_xtream_match(catalog,scope,ref,direct,names):
    """Registro anterior à identidade por conta (hash incluía o DNS).

    Só reassocia se o mesmo categoria+id existir no servidor atual com o
    mesmo nome: identidade de conteúdo verificada, nunca chute por id.
    """
    if catalog is None:return False
    config,_source=direct
    kind=ref['kind'];category=ref.get('category');ident=ref.get('id')
    if not category or not ident:return False
    lookup='series' if kind=='episode' else kind
    if category not in _category_names(catalog,scope,config,lookup,names):return False
    try:
        if kind=='episode':
            series=ref.get('series_id')
            if not series:return False
            row=catalog.direct.resolve_item(scope.owner,scope.version,config,'series',category,series)
            ep=next((e for e in catalog.direct.episodes(scope.owner,scope.version,config,row['token'])
                     if e['id']==ident),None)
            return ep is not None
        item=catalog.direct.resolve_item(scope.owner,scope.version,config,kind,category,ident)
    except (ValueError,OSError):
        return False
    expected=str(ref.get('name','')).strip().casefold()
    found=_distinct_title(item.get('name','')).strip().casefold()
    return bool(expected and expected!='sem título' and expected==found)

def _render_item(db,scope,ref,direct,names,legacy,catalog=None):
    if ref['mode']!=scope.mode:return None
    kind=ref['kind']
    if scope.mode=='m3u':
        # O fingerprint é do conteúdo (tipo/categoria/nome/tvg), não do
        # DNS: após migrar de servidor com o mesmo usuário/senha, o mesmo
        # item reassocia pelo fingerprint mesmo com escopo de metadados
        # novo. A correspondência precisa ser única na lista atual.
        rows=db.execute("""SELECT i.seq,i.category,m.name FROM media.shared_metadata m JOIN media.catalog_items i
            ON i.meta_id=m.id WHERE m.fingerprint=? AND i.version=? LIMIT 2""",
            (bytes.fromhex(ref['fingerprint']),scope.storage)).fetchall()
        if len(rows)!=1 or adult_category(rows[0]['category']):return None
        row=rows[0]
        card={'kind':kind,'version':scope.version,'seq':row['seq'],'id':row['seq'],
              'category':_safe_string(row['category'],180),'group':_safe_string(row['category'],180),
              'name':_distinct_title(row['name'])}
        return _episode(row['name'],card) if kind=='episode' else card
    if scope.mode=='legacy':
        if ref['version']!=scope.version:return None
        raw=legacy[ref['index']]
        card={'kind':kind,'version':scope.version,'legacy_index':ref['index'],
              'group':_safe_string(raw.get('group',''),180),'name':_distinct_title(raw['name'])}
        return _episode(raw['name'],card) if kind=='episode' else card
    if direct is None:return None
    config,source=direct
    if ref['source']!=source and not _legacy_xtream_match(catalog,scope,ref,direct,names):
        return None
    lookup='series' if kind=='episode' else kind
    groups=names.get(lookup,{})
    if ref['category'] not in groups:return None
    return {**{k:ref[k] for k in ('name','kind','category','id','series_id','season','episode') if k in ref},
            'version':scope.version,'direct':True,'group':groups[ref['category']]}


def _match_key(ref):
    # Provider name and numbering are presentation metadata, not identity.
    return _hash(_encoded({k:v for k,v in ref.items() if k not in ('name','season','episode')}))


def _fields(change):
    if not isinstance(change,dict) or not {'kind','profile','key','value','base_updated_at'}<=set(change)<={'kind','profile','key','value','base_updated_at','item'}:
        _reject()
    kind,profile,key,base=map(change.get,('kind','profile','key','base_updated_at'))
    if kind not in _KINDS or not isinstance(profile,str) or not _PROFILE.fullmatch(profile) or not isinstance(key,str) or        (key and not _KEY.fullmatch(key)) or (base is not None and not _number(base,2**53)):_reject()
    val=_value(kind,change['value'])
    if kind in ('profile','settings') and (key or 'item' in change or kind=='profile' and profile=='principal' and val is None):
        _reject()
    item=change.get('item')
    if kind in ('favorite','progress') and ((val is None and (not key or item is not None)) or (val is not None and not isinstance(item,dict))):_reject()
    return kind,profile,key,val,base,item


def execute(connect,catalog,token,version,rate,body=None):
    if not isinstance(token,str) or not _TOKEN.fullmatch(token):raise Problem(401,'Dispositivo não registrado')
    if not isinstance(version,str) or not _VERSION.fullmatch(version):_reject()
    if catalog is None:raise Problem(503,'Catálogo indisponível')
    hashed=_hash(token)
    if not rate(('profile-cloud',hashed),50,60):raise Problem(429,'Tente novamente em instantes')
    if body is not None and (set(body)!={'version','account','changes'} or not isinstance(body.get('changes'),list)
            or len(body['changes'])>_BATCH or not isinstance(body.get('account'),str) or not _ACCOUNT.fullmatch(body['account'])):_reject()
    changes=[_fields(entry) for entry in body['changes']] if body is not None else []
    # Materialize the opaque account for legacy activations, even when the
    # client's cache is empty. No profile data is written on hydration.
    with _snapshot(connect,catalog) as db:
        scope=_scope(db,catalog,hashed,version)
        binding=db.execute("SELECT account FROM profile_cloud_member WHERE device=?",(scope.code,)).fetchone()
    if binding:
        account=binding['account']
    else:
        with _snapshot(connect,catalog,write=True) as db:
            scope=_scope(db,catalog,hashed,version)
            account=member(db,scope.code)
    if body is not None and body['account']!=account:
        raise Problem(409,'Conta alterada; sincronize novamente')
    legacy=json.loads(scope.legacy) if scope.mode=='legacy' else None
    direct=_direct_ctx(catalog,scope) if scope.mode=='xtream' else None
    names={}
    prepared=[]
    for kind,profile,key,value,base,item in changes:
        reference=None
        if item is not None:
            if direct:
                reference=_direct_resolve(catalog,scope,item,direct,names)
            else:
                with _snapshot(connect,catalog) as db:
                    if _scope(db,catalog,hashed,version)!=scope:raise Problem(409,'Lista alterada; sincronize novamente')
                    reference=_local_resolve(db,scope,item,legacy)
            if kind=='progress' and reference['kind'] not in ('movie','episode'):_reject()
            refkey=_match_key(reference)
            # Chave legada (antes da identidade por conta/conteúdo) é
            # aceita só se o registro existente for o mesmo conteúdo;
            # a conferência acontece na transação de escrita.
            legacy_key=key if key and key!=refkey else ''
            key=refkey
        else:
            legacy_key=''
        prepared.append((kind,profile,key,value,base,reference,legacy_key))
    # When a client creates a profile and an action atomically, do not
    # depend on the order of the heterogeneous JSON changes.
    prepared.sort(key=lambda change: change[0]!='profile')
    with _snapshot(connect,catalog,write=bool(prepared)) as db:
        current=_scope(db,catalog,hashed,version)
        binding=db.execute("SELECT account FROM profile_cloud_member WHERE device=?",(current.code,)).fetchone()
        if current!=scope or not binding or binding['account']!=account:
            raise Problem(409,'Conta ou lista alterada; sincronize novamente')
        conflicts=[];rejected=[]
        for kind,profile,key,val,base,ref,legacy_key in prepared:
            args=(account,kind,profile,key)
            old=db.execute("SELECT * FROM profile_cloud_record WHERE account=? AND kind=? AND profile=? AND key=?",args).fetchone()
            if not old and legacy_key and ref:
                prior=db.execute("SELECT * FROM profile_cloud_record WHERE account=? AND kind=? AND profile=? AND key=?",
                                 (account,kind,profile,legacy_key)).fetchone()
                if prior and prior['reference']:
                    try:prior_ref=json.loads(prior['reference'])
                    except (TypeError,ValueError):prior_ref={}
                    identity=lambda r:{f:r.get(f) for f in
                        ('mode','kind','category','id','series_id','fingerprint')}
                    if identity(prior_ref)==identity(ref):
                        db.execute("UPDATE profile_cloud_record SET key=?,reference=? "
                            "WHERE account=? AND kind=? AND profile=? AND key=?",
                            (key,_encoded(ref),account,kind,profile,legacy_key))
                        old=db.execute("SELECT * FROM profile_cloud_record WHERE account=? AND kind=? AND profile=? AND key=?",args).fetchone()
            if not old and (val is None or base is not None) or old and old['updated_at']!=base:
                if not old or json.loads(old['value'])!=val:
                    conflicts.append({'kind':kind,'profile':profile,'key':key})
                continue
            profile_row=db.execute("SELECT value FROM profile_cloud_record WHERE account=? AND kind='profile' AND profile=? AND key=''",(account,profile)).fetchone()
            if kind!='profile' and (profile_row and profile_row['value']=='null' or not profile_row and profile!='principal'):
                conflicts.append({'kind':kind,'profile':profile,'key':key})
                continue
            if kind=='profile' and isinstance(val,dict) and 'kids' not in val and old and old['value']!='null':
                # Cliente antigo editando nome/avatar não apaga o
                # perfil infantil já configurado.
                try:val=dict(val,kids=bool(json.loads(old['value']).get('kids')))
                except (TypeError,ValueError,AttributeError):val=dict(val,kids=False)
            elif kind=='profile' and isinstance(val,dict) and 'kids' not in val:
                val=dict(val,kids=False)
            if old and json.loads(old['value'])==val:
                continue
            if kind=='profile' and val is not None and not (old and old['value']!='null'):
                ids={r[0] for r in db.execute(
                    "SELECT profile FROM profile_cloud_record WHERE account=? AND kind='profile' AND value!='null'",(account,))}
                total=len(ids)+(0 if 'principal' in ids else 1)
                if profile not in ids and profile!='principal' and total>=sub_devices.MAX_PROFILES:
                    # Não aborta o lote: o 5º perfil é recusado e o
                    # cliente recebe o motivo para mostrar ao usuário.
                    rejected.append({'kind':kind,'profile':profile,
                        'reason':'profile_limit','max':sub_devices.MAX_PROFILES,
                        'message':'Limite de 4 perfis por cliente atingido. Exclua um perfil para criar outro.'})
                    continue
            if not old and (db.execute("SELECT COUNT(*) FROM profile_cloud_record WHERE account=?",(account,)).fetchone()[0]>=_LIMIT or
                            db.execute("SELECT COUNT(*) FROM profile_cloud_record WHERE account=? AND profile=?",(account,profile)).fetchone()[0]>=_PER_PROFILE):
                raise Problem(409,'Limite de registros da nuvem atingido')
            stamp=max(time.time_ns()//1_000_000,old['updated_at']+1 if old else 0)
            db.execute("""INSERT INTO profile_cloud_record(account,kind,profile,key,value,reference,updated_at) VALUES (?,?,?,?,?,?,?)
                          ON CONFLICT(account,kind,profile,key) DO UPDATE SET value=excluded.value,
                          reference=excluded.reference,updated_at=excluded.updated_at""",
                       (*args,_encoded(val),_encoded(ref) if ref else old['reference'] if old else None,stamp))
        rows=db.execute("""SELECT kind,profile,key,value,reference,updated_at FROM profile_cloud_record
            WHERE account=? ORDER BY CASE kind WHEN 'profile' THEN 0 WHEN 'settings' THEN 1 ELSE 2 END,updated_at DESC LIMIT ?""",(account,_LIMIT)).fetchall()
    records=[]
    if direct and rows:
        for row in rows:
            if row['reference']:
                ref=json.loads(row['reference'])
                if ref['mode']=='xtream':
                    _category_names(catalog,scope,direct[0],'series' if ref['kind']=='episode' else ref['kind'],names)
    removed={r['profile'] for r in rows if r['kind']=='profile' and r['value']=='null'}
    with _snapshot(connect,catalog) as db:
        if _scope(db,catalog,hashed,version)!=scope or not db.execute(
           'SELECT 1 FROM profile_cloud_member WHERE device=? AND account=?',(scope.code,account)).fetchone():
            raise Problem(409,'Conta ou lista alterada; sincronize novamente')
        for row in rows:
            rec={k:row[k] for k in ('kind','profile','key','updated_at')}
            rec['value']=json.loads(row['value'])
            if rec['kind']!='profile' and rec['profile'] in removed:continue
            if row['reference']:
                item=_render_item(db,scope,json.loads(row['reference']),direct,names,legacy,catalog)
                if item is None and rec['value'] is not None:continue
                if item is not None:rec['item']=item
            records.append(rec)
    profile_ids=[r['profile'] for r in records if r['kind']=='profile' and r['value'] is not None]
    total_profiles=len(set(profile_ids))+(0 if 'principal' in profile_ids else 1)
    excess=sorted(set(profile_ids))[sub_devices.MAX_PROFILES:] if total_profiles>sub_devices.MAX_PROFILES else []
    return {'account':account,'records':records,'conflicts':conflicts,
            'rejected':rejected if body is not None else [],
            'max_profiles':sub_devices.MAX_PROFILES,
            'profiles_total':total_profiles,'profiles_excess':excess}
