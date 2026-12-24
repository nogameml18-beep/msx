"""Provider registry; only administrator-approved public HTTP(S) origins."""
import re
import secrets
import json
import time
import ipaddress
from urllib.parse import urlsplit
from provider_http_profiles import provider_query, sanitize_tried

# Typical Xtream/IPTV panel and stream ports, including Cloudflare-fronted
# panels (2052/2053/2082/2083/2086/2087/2095/2096). This is an allowlist,
# not "any port": database/admin/cache ports stay rejected, and every
# dialer still pins a validated public IP (no internal/metadata SSRF).
PROVIDER_PORTS=(80,443,2052,2053,2082,2083,2086,2087,2095,2096,8000,8001,
                8080,8081,8082,8443,8880,9000,10000,25461,25462,25463)

def base_url(value):
    if not isinstance(value,str) or not 1<=len(value)<=512 or any(c.isspace() or ord(c)<32 for c in value):
        raise ValueError('DNS inválido')
    try:
        u=urlsplit(value); port=u.port
    except ValueError:raise ValueError('DNS inválido') from None
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/') or port not in (None,)+PROVIDER_PORTS:
        raise ValueError('Informe somente HTTP(S), domínio e porta permitida')
    host=u.hostname.rstrip('.').lower()
    try:address=ipaddress.ip_address(host)
    except ValueError:
        if '.' not in host or host=='localhost' or host.endswith(('.local','.localhost','.internal','.home','.lan')):
            raise ValueError('Use um domínio público')
    else:
        if not public_ip(address):raise ValueError('Endereço privado não permitido')
    # Porta padrão explícita e omitida são o mesmo DNS (http://host:80 ==
    # http://host); sem normalizar, o login direto digitado pelo cliente
    # não casava com o DNS cadastrado sem porta.
    authority='['+host+']' if ':' in host else host
    if port and port!=(443 if u.scheme=='https' else 80):authority+=':'+str(port)
    return u.scheme+'://'+authority

def public_ip(address):
    """Globally routable, excluding translation forms embedding private IPv4."""
    return bool(address.is_global and not address.is_reserved and
        not (address.version==6 and (address.ipv4_mapped or address.sixtofour or
             address.teredo or address in ipaddress.ip_network('64:ff9b::/96') or
             address in ipaddress.ip_network('64:ff9b:1::/48'))))

def credentials(user,password,output):
    if not isinstance(user,str) or not user.strip():
        raise ValueError('Informe o usuário da sua lista.')
    if not isinstance(password,str) or not password:
        raise ValueError('Informe a senha da sua lista.')
    if not all(len(x)<=256 and not any(ord(c)<32 for c in x) for x in (user,password)):
        raise ValueError('Credenciais inválidas')
    if output not in ('mpegts','m3u8'):raise ValueError('Formato inválido')
    return dict(username=user,password=password),output

def scoped_dns_origin(value, enabled):
    """Resolve user-facing URL or DNS against an already authorized DNS list."""
    if not isinstance(value,str) or len(value)>512:
        raise PermissionError('Provedor não autorizado')
    value=value.strip()
    try:
        if re.match(r'https?://',value,re.I):
            candidates={base_url(value)}
        elif re.fullmatch(r'(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+|\[[0-9A-Fa-f:]+\])(?::[0-9]{1,5})?/?',value):
            candidates={base_url(scheme+'://'+value) for scheme in ('https','http')}
        else:
            candidates=set()
    except ValueError:
        candidates=set()
    # Compara normalizado dos dois lados: DNS cadastrado antes desta
    # normalização pode guardar a porta padrão explícita.
    matched={url for url in enabled if _normalized(url) in candidates}
    if len(matched)!=1:
        raise PermissionError('Provedor não autorizado')
    return next(iter(matched))

def _normalized(url):
    try:return base_url(url)
    except ValueError:return url

class ProviderRegistry:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS provider_config(id INTEGER PRIMARY KEY CHECK(id=1), code TEXT NOT NULL, alias TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS provider_dns(id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE NOT NULL, label TEXT NOT NULL, position INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS provider_names(name TEXT PRIMARY KEY COLLATE NOCASE, group_id INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS provider_identity(group_id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, alias TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS provider_code_audit(id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, actor TEXT NOT NULL, created_at INTEGER NOT NULL);
            """)
            cols=[r[1] for r in db.execute('PRAGMA table_info(provider_identity)')]
            if 'code_changed_at' not in cols:db.execute('ALTER TABLE provider_identity ADD COLUMN code_changed_at INTEGER')
            if 'code_changed_by' not in cols:db.execute("ALTER TABLE provider_identity ADD COLUMN code_changed_by TEXT NOT NULL DEFAULT ''")
            db.execute("INSERT OR IGNORE INTO provider_config VALUES(1,?,'whovision')",(str(100000+secrets.randbelow(900000)),))
            root=db.execute("SELECT code,alias FROM provider_config WHERE id=1").fetchone()
            db.execute("INSERT OR IGNORE INTO provider_identity(group_id,code,alias) VALUES(0,?,?)",(root["code"],root["alias"]))
            db.execute("INSERT OR IGNORE INTO provider_names VALUES(?,0)",(root["alias"],))
            db.execute("INSERT OR IGNORE INTO provider_names VALUES('whovision',0)")
    @staticmethod
    def _alias(value):
        if not isinstance(value,str):raise ValueError('Nome inválido')
        alias=value.strip().lower()
        if not re.fullmatch(r'[a-z0-9]{3,20}',alias) or alias.isdigit():raise ValueError('Nome: 3 a 20 letras/números, sem espaços ou acentos, não somente números')
        return alias
    def _identity(self,db,group,legacy=''):
        row=db.execute("SELECT code,alias,code_changed_at,code_changed_by FROM provider_identity WHERE group_id=?",(group,)).fetchone()
        if not row:
            for _ in range(100):
                code=str(100000+secrets.randbelow(900000))
                if not db.execute("SELECT 1 FROM provider_identity WHERE code=?",(code,)).fetchone():break
            else:raise ValueError('Não foi possível gerar código exclusivo')
            db.execute("INSERT INTO provider_identity(group_id,code,alias) VALUES(?,?,'')",(group,code))
            if legacy:
                try:self._reserve(db,group,legacy)
                except ValueError:pass
            row=db.execute("SELECT code,alias,code_changed_at,code_changed_by FROM provider_identity WHERE group_id=?",(group,)).fetchone()
        return dict(row,aliases=[r[0] for r in db.execute("SELECT name FROM provider_names WHERE group_id=? ORDER BY rowid",(group,))])
    def _reserve(self,db,group,value):
        alias=self._alias(value)
        row=db.execute("SELECT group_id FROM provider_names WHERE name=?",(alias,)).fetchone()
        if row and row[0]!=group:raise ValueError('Nome de provedor já reservado')
        if not row:
            if db.execute("SELECT count(*) FROM provider_names WHERE group_id=?",(group,)).fetchone()[0]>=3:raise ValueError('Limite de três nomes reservados')
            db.execute("INSERT INTO provider_names VALUES(?,?)",(alias,group))
        db.execute("UPDATE provider_identity SET alias=? WHERE group_id=?",(alias,group))
        if group==0:db.execute("UPDATE provider_config SET alias=? WHERE id=1",(alias,))
    def identity(self,group,legacy=''):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            return self._identity(db,group,legacy)
    def identities(self,groups):
        """Provision persistent codes for registered groups, never reassign existing identifiers."""
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            return {group:self._identity(db,group,legacy) for group,legacy in groups}
    def identity_change(self,group,action,value,legacy='',actor_is_admin=False,actor='',now=None):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._identity(db,group,legacy)
            if action=='alias':self._reserve(db,group,value)
            elif action=='code':
                if not isinstance(value,str) or not re.fullmatch(r'[0-9]{6}',value) or value.startswith('0'):raise ValueError('Código deve ter seis dígitos, sem zero inicial')
                if db.execute("SELECT 1 FROM provider_identity WHERE code=? AND group_id!=?",(value,group)).fetchone():raise ValueError('Código já utilizado')
                current=self._identity(db,group)
                if current['code']!=value:
                    moment=int(time.time()) if now is None else int(now)
                    changed=current.get('code_changed_at')
                    if not actor_is_admin and changed and moment<int(changed)+30*86400:
                        raise PermissionError('Código já alterado. Nova alteração a partir de '+time.strftime('%d/%m/%Y',time.gmtime(int(changed)+30*86400-10800))+'.')
                    db.execute("UPDATE provider_identity SET code=?,code_changed_at=?,code_changed_by=? WHERE group_id=?",(value,moment,actor or ('admin' if actor_is_admin else 'reseller:'+str(group)),group))
                    db.execute("INSERT INTO provider_code_audit(group_id,actor,created_at) VALUES (?,?,?)",(group,actor or ('admin' if actor_is_admin else 'reseller:'+str(group)),moment))
                    if group==0:db.execute("UPDATE provider_config SET code=? WHERE id=1",(value,))
            else:raise ValueError('Ação inválida')
            return self._identity(db,group)
    def forget(self,group):
        """Exclusão permanente da revenda: código/nomes do provedor somem
        e deixam de resolver login. Grupo 0 (Administrador) é protegido."""
        if not group:return
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("DELETE FROM provider_names WHERE group_id=?",(group,))
            db.execute("DELETE FROM provider_identity WHERE group_id=?",(group,))
    def find_identity(self,value):
        key=str(value).strip().lower()
        with self.store.connect() as db:
            row=db.execute("SELECT group_id FROM provider_identity WHERE code=? UNION SELECT group_id FROM provider_names WHERE name=?",(key,key)).fetchone()
            return row[0] if row else None
    def config(self):
        with self.store.connect() as db:
            config=dict(db.execute('SELECT code,alias FROM provider_config WHERE id=1').fetchone())
            ident=db.execute('SELECT code_changed_at,code_changed_by FROM provider_identity WHERE group_id=0').fetchone()
            config.update(dict(ident) if ident else {'code_changed_at':None,'code_changed_by':''})
            config['aliases']=[r[0] for r in db.execute("SELECT name FROM provider_names WHERE group_id=0 ORDER BY rowid")]
            config['servers']=[dict(r) for r in db.execute('SELECT id,url,label,position,enabled FROM provider_dns ORDER BY position,id')]
            return config
    def change(self,d,actor_is_admin=True,actor='admin',now=None):
        action=d.get('action')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if action=='alias':
                self._reserve(db,0,d.get('alias'))
            elif action=='code':
                code=d.get('code')
                if not isinstance(code,str) or not re.fullmatch(r'[1-9][0-9]{5}',code):raise ValueError('Código deve ter seis dígitos')
                if db.execute("SELECT 1 FROM provider_identity WHERE code=? AND group_id!=0",(code,)).fetchone():raise ValueError('Código já utilizado')
                current=self._identity(db,0)
                if current['code']!=code:
                    moment=int(time.time()) if now is None else int(now)
                    changed=current.get('code_changed_at')
                    if not actor_is_admin and changed and moment<int(changed)+30*86400:
                        raise PermissionError('Código já alterado. Nova alteração a partir de '+time.strftime('%d/%m/%Y',time.gmtime(int(changed)+30*86400-10800))+'.')
                    db.execute("UPDATE provider_identity SET code=?,code_changed_at=?,code_changed_by=? WHERE group_id=0",(code,moment,actor))
                    db.execute("INSERT INTO provider_code_audit(group_id,actor,created_at) VALUES (0,?,?)",(actor,moment))
                    db.execute("UPDATE provider_config SET code=? WHERE id=1",(code,))
            elif action=='add':
                url=base_url(d.get('url'));label=str(d.get('label',''))[:80]
                if db.execute('SELECT count(*) FROM provider_dns').fetchone()[0]>=20:raise ValueError('Limite de 20 DNS')
                if db.execute('SELECT 1 FROM provider_dns WHERE url=?',(url,)).fetchone():raise ValueError('DNS já cadastrado')
                db.execute('INSERT INTO provider_dns(url,label,position) VALUES(?,?,(SELECT COALESCE(MAX(position),0)+1 FROM provider_dns))',(url,label))
            elif action in ('toggle','move','edit','remove'):
                ident=int(d.get('id',0));row=db.execute('SELECT * FROM provider_dns WHERE id=?',(ident,)).fetchone()
                if not row:raise ValueError('DNS não encontrado')
                if action=='toggle':db.execute('UPDATE provider_dns SET enabled=1-enabled WHERE id=?',(ident,))
                elif action=='remove':db.execute('DELETE FROM provider_dns WHERE id=?',(ident,))
                elif action=='edit':
                    url=base_url(d.get('url'));label=str(d.get('label',''))[:80]
                    if db.execute('SELECT 1 FROM provider_dns WHERE url=? AND id<>?',(url,ident)).fetchone():raise ValueError('DNS já cadastrado')
                    db.execute('UPDATE provider_dns SET url=?,label=? WHERE id=?',(url,label,ident))
                else:
                    direction=d.get('direction')
                    if direction not in ('up','down'):raise ValueError('Direção inválida')
                    op,order=('<','DESC') if direction=='up' else ('>','ASC')
                    other=db.execute('SELECT id,position FROM provider_dns WHERE position '+op+' ? ORDER BY position '+order+' LIMIT 1',(row['position'],)).fetchone()
                    if other:
                        db.execute('UPDATE provider_dns SET position=? WHERE id=?',(other['position'],ident))
                        db.execute('UPDATE provider_dns SET position=? WHERE id=?',(row['position'],other['id']))
            else:raise ValueError('Ação inválida')
        return self.config()
    def request(self,code,user,password,output):
        config=self.config()
        if str(code).strip().lower() not in [config['code'],*config['aliases']]:raise ValueError('Provedor ou credenciais inválidos')
        auth,output=credentials(user,password,output)
        urls=[s['url'] for s in config['servers'] if s['enabled']]
        if not urls:raise ValueError('Provedor sem DNS disponível')
        # Todas as DNS ativas DESTE provedor, na ordem do painel: o código
        # digitado pelo cliente identifica este provedor, e resolve() para
        # no primeiro DNS que aceita. DNS de outra revenda nunca entra aqui.
        return {'type':'provider','auth':auth,'output':output,'urls':urls}

def _retry_after_seconds(value):
    """Retry-After saneado (segundos ou data HTTP), teto de um dia."""
    if isinstance(value,bool):return None
    if isinstance(value,(int,float)) and value>=0:return min(86400,int(value))
    if isinstance(value,str) and value.strip().isascii() and value.strip().isdigit():
        return min(86400,int(value.strip()))
    if isinstance(value,str) and len(value)<=100:
        try:
            from email.utils import parsedate_to_datetime
            moment=parsedate_to_datetime(value.strip())
            if moment is not None and moment.tzinfo is not None:
                return max(0,min(86400,int(moment.timestamp()-time.time()+.999)))
        except (ValueError,TypeError,OSError,OverflowError):
            return None
    return None

class ProviderLoginError(ValueError):
    """Causa verdadeira do login recusado, sem vazar detalhe do provedor."""
    MESSAGES={
        'unauthorized':'Usuário ou senha recusados pelo provedor. Confira as credenciais da sua lista.',
        'account_inactive':'Sua conta no provedor está vencida ou inativa. Fale com quem vendeu a lista.',
        'provider_unavailable':'Nenhum servidor do provedor respondeu agora. Tente novamente em instantes.',
        'blocked':'Cliente principal bloqueado no painel. Fale com quem vendeu o acesso.',
        'expired':'A licença do cliente principal venceu. Renove o plano mensal no painel.',
        'rate_limited':'O provedor limitou os pedidos (HTTP 429). Aguarde antes de tentar novamente.',
    }
    def __init__(self,code,status=None,profiles_tried=None,retry_after=None):
        self.code=code
        self.stage='xtream_auth'
        if status is not None:self.status=status
        self.retry_after=_retry_after_seconds(retry_after)
        self.profiles_tried=sanitize_tried(profiles_tried)
        message=self.MESSAGES[code]
        if status in (403,406):
            message='O provedor recusou o formato da requisição (HTTP %d).' % status
            if self.profiles_tried:
                message+=' Perfis de requisição tentados: '+', '.join(self.profiles_tried)+'.'
            message+=' Tente novamente; se persistir, fale com quem vendeu a lista.'
        super().__init__(message)

def _account_int(value):
    try:
        number=int(str(value).strip())
    except (TypeError,ValueError):
        return None
    return number if 0<=number<=4102444800 else None

def resolve(request,opener,*,stop_on=None):
    url,base,_info=resolve_account(request,opener,stop_on=stop_on)
    return url,base

def resolve_account(request,opener,*,stop_on=None):
    """Use only registered origins; check Xtream user_info before building M3U.

    Tenta as DNS ativas do escopo já autorizado (código da revenda dona do
    aparelho, ou o único DNS digitado e cadastrado), em ordem, parando no
    primeiro que aceita. Credencial nunca vai para DNS fora desse escopo:
    quem monta request['urls'] é o servidor, a partir do cadastro da
    revenda, e o worker refiltra pelas DNS ainda ativas antes de chamar.
    """
    auth=request['auth']
    rejected=inactive=unavailable=False;rejected_status=None;unavailable_status=None;profiles_tried=[]
    seen=set()
    for base in list(request['urls'])[:20]:
        if base in seen:continue
        seen.add(base)
        try:
            with opener(base+'/player_api.php?'+provider_query(auth)) as stream:
                chunks=[];size=0
                while True:
                    part=stream.readline(65536)
                    if not part:break
                    size+=len(part)
                    if size>262144:raise ValueError('Resposta inválida')
                    chunks.append(part)
                raw=b''.join(chunks)
                try:decoded=json.loads(raw)
                except (ValueError,UnicodeError):
                    # Painel real responde auth em latin-1 ("Conexão liberada").
                    decoded=json.loads(raw.decode('latin-1'))
                info=decoded.get('user_info',{}) if isinstance(decoded,dict) else {}
                if not isinstance(info,dict):raise ValueError('Resposta inválida')
                auth_value=info.get('auth')
                if not (auth_value is True or str(auth_value).strip().lower() in ('1','true')):
                    rejected=True;continue
                status=info.get('status')
                if status is not None and str(status).strip().lower()!='active':
                    inactive=True;continue
                # Licença da conta no provedor: validade e telas. Só os
                # números saem daqui; nunca usuário/senha ou texto remoto.
                account={'exp_date':_account_int(info.get('exp_date')) or None,
                         'max_connections':_account_int(info.get('max_connections'))}
                if account['exp_date'] is not None and account['exp_date']<=time.time():
                    inactive=True;continue
            return (base+'/get.php?'+provider_query(dict(auth,type='m3u_plus',output=request['output'])),
                    base,account)
        except Exception as error:
            # Quem chamou pode reter o erro cru (worker: SyncRateLimit com
            # o prazo do SyncTransport). Sem isso, 429 para AQUI: nunca
            # cascata para a próxima DNS nem martela dentro do Retry-After.
            if stop_on is not None and stop_on(error):raise
            for name in sanitize_tried(getattr(error,'profiles_tried',None)):
                if name not in profiles_tried:profiles_tried.append(name)
            status=getattr(error,'status',None)
            if status==429:
                raise ProviderLoginError('rate_limited',429,profiles_tried,
                    retry_after=getattr(error,'retry_after',None)) from None
            if status in (401,403) and not sanitize_tried(getattr(error,'profiles_tried',None))[1:]:
                # 401, ou 403 sem cascata de perfis: credencial recusada.
                # 403 já cascado por todos os perfis (WAF) e 406 não são
                # senha errada: indisponibilidade com a causa HTTP.
                rejected=True;rejected_status=status
            else:
                # Timeout/conexão/5xx/406/404/resposta inválida: esta DNS
                # não decidiu; a próxima ativa da mesma revenda pode aceitar.
                unavailable=True
                if isinstance(status,int):unavailable_status=status
            # Never log remote messages or private query strings.
            continue
    # Erro final honesto: indisponibilidade em qualquer DNS impede afirmar
    # senha errada ou conta inativa (a DNS que caiu poderia aceitar); o
    # status reportado é o da indisponibilidade, não um 401 vizinho.
    if unavailable:
        raise ProviderLoginError('provider_unavailable',unavailable_status,profiles_tried)
    if inactive:raise ProviderLoginError('account_inactive',None,profiles_tried)
    if rejected:raise ProviderLoginError('unauthorized',rejected_status,profiles_tried)
    raise ProviderLoginError('provider_unavailable',None,profiles_tried)
