"""Provider registry; only administrator-approved public HTTP(S) origins."""
import re
import secrets
import json
from urllib.parse import urlsplit, urlencode

def base_url(value):
    if not isinstance(value,str) or not 1<=len(value)<=512 or any(c.isspace() or ord(c)<32 for c in value):
        raise ValueError('DNS inválido')
    try:
        u=urlsplit(value); port=u.port
    except ValueError:raise ValueError('DNS inválido') from None
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/') or port not in (None,80,443,8080,8443,8000,25461):
        raise ValueError('Informe somente HTTP(S), domínio e porta permitida')
    return u.scheme+'://'+u.netloc.lower()

def credentials(user,password,output):
    if not all(isinstance(x,str) and 1<=len(x)<=256 and not any(ord(c)<32 for c in x) for x in (user,password)):
        raise ValueError('Credenciais inválidas')
    if output not in ('mpegts','m3u8'):raise ValueError('Formato inválido')
    return dict(username=user,password=password),output

class ProviderRegistry:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS provider_config(id INTEGER PRIMARY KEY CHECK(id=1), code TEXT NOT NULL, alias TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS provider_dns(id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE NOT NULL, label TEXT NOT NULL, position INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
            """)
            db.execute("INSERT OR IGNORE INTO provider_config VALUES(1,?,'whovision')",(str(100000+secrets.randbelow(900000)),))
    def config(self):
        with self.store.connect() as db:
            config=dict(db.execute('SELECT code,alias FROM provider_config WHERE id=1').fetchone())
            config['servers']=[dict(r) for r in db.execute('SELECT id,url,label,position,enabled FROM provider_dns ORDER BY position,id')]
            return config
    def change(self,d):
        action=d.get('action')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if action=='alias':
                alias=str(d.get('alias','')).lower()
                if not re.fullmatch(r'[a-z0-9]{3,20}',alias) or alias.isdigit():raise ValueError('Nome: 3 a 20 letras/números, não somente números')
                db.execute('UPDATE provider_config SET alias=? WHERE id=1',(alias,))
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
        if str(code).strip().lower() not in (config['code'],config['alias']):raise ValueError('Provedor ou credenciais inválidos')
        auth,output=credentials(user,password,output)
        urls=[s['url'] for s in config['servers'] if s['enabled']]
        if not urls:raise ValueError('Provedor sem DNS disponível')
        return {'type':'provider','auth':auth,'output':output,'urls':urls}

def resolve(request,opener):
    """Use only registered origins; check Xtream user_info before building M3U."""
    auth=request['auth']
    for base in request['urls']:
        try:
            with opener(base+'/player_api.php?'+urlencode(auth)) as stream:
                chunks=[];size=0
                while True:
                    part=stream.readline(65536)
                    if not part:break
                    size+=len(part)
                    if size>262144:raise ValueError('Resposta inválida')
                    chunks.append(part)
                info=json.loads(b''.join(chunks)).get('user_info',{})
                if str(info.get('auth'))!='1' or str(info.get('status','')).lower()!='active':continue
            return base+'/get.php?'+urlencode(dict(auth,type='m3u_plus',output=request['output'])),base
        except Exception:
            # Never log remote messages or private query strings.
            continue
    raise ValueError('Nenhum DNS habilitado aceitou as credenciais')
