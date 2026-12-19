import os, json, sqlite3, secrets, hashlib, hmac, re, time, threading, socket, ipaddress, http.client, ssl
from pathlib import Path
from contextlib import contextmanager
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs
from http.cookies import SimpleCookie
from catalog_jobs import CatalogJobs, validate_url
import credits
from provider_registry import credentials, resolve, base_url
import pix_payload
import operational_diagnostics
from tv_media_relay import HlsSessions, PREFIX as TV_MEDIA_PREFIX, source_format
TV_MEDIA=HlsSessions()
TV_NETWORK_PROBE=os.urandom(96*1024)
from credits_page import HTML as CREDIT_HTML, DETAIL_HTML, PROVIDER_HTML, MONTHLY_HTML, FINANCE_HTML, TRIAL_HTML, REQUESTS_HTML, SIGNUP_HTML, BILLING_HTML, STATEMENT_HTML
from secure_backup import BackupGate, make_archive, encrypt_archive, encrypted_size
from home_snapshot import HomeCache, snapshot as sanitize_home_snapshot
from playlist_expiry import PlaylistExpiryCache
PLAYLIST_EXPIRY=PlaylistExpiryCache()
CATALOG_V3=None
BASE=Path(__file__).resolve().parent
RAILWAY=bool(os.environ.get('RAILWAY_SERVICE_ID'))
VOLUME=os.environ.get('RAILWAY_VOLUME_MOUNT_PATH','')
HOME_CACHE=HomeCache(Path(VOLUME)/'home-snapshots-v1' if VOLUME else None)
DB=Path(os.environ.get('WV_DB', str(Path(VOLUME)/'whovision.sqlite3') if VOLUME else str(BASE/'whovision.sqlite3')))
PASSWORD=os.environ.get('WV_ADMIN_PASSWORD','')
ADMIN_EMAIL=os.environ.get('WV_ADMIN_EMAIL','').strip().lower()
PUBLIC=(os.environ.get('WV_PUBLIC_URL') or ('https://'+os.environ['RAILWAY_PUBLIC_DOMAIN'] if os.environ.get('RAILWAY_PUBLIC_DOMAIN') else '')).rstrip('/')
def public_origins(value):
    # Explicit HTTPS origins only. No arbitrary forwarded host or wildcard.
    allowed={}
    for part in value.split(','):
        origin=part.strip().rstrip('/').lower()
        if not origin:continue
        host=origin.removeprefix('https://')
        if not origin.startswith('https://') or len(host)>253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',host):
            raise ValueError('WV_PUBLIC_URLS exige endereços HTTPS completos, sem caminho, porta ou curinga')
        allowed[host]=origin
    return allowed
PUBLIC_ORIGINS=public_origins(os.environ.get('WV_PUBLIC_URLS',''))
SESSIONS={}; ATTEMPTS={}; LOCK=threading.Lock()
SESSION_LIMIT=10000
SESSION_LAST_SWEEP=0.0
RATE_KEY_LIMIT=20000
RATE_MAX_WINDOW=3600
RATE_LAST_SWEEP=0.0
HTTP_SOCKET_TIMEOUT=20
HTTP_CONNECTION_LIMIT=64
HTTP_BODY_BUDGET=32*1024*1024
HTTP_DEVICE_BODY_LIMIT=64*1024
DAY=86400
MAX_CATALOG_BYTES=80_000_000
MAX_CATALOG_ITEMS=200_000
IMPORT_LOCK=threading.Lock()
BACKUP_GATE=BackupGate();BACKUP_LOCK=threading.Lock()
ASSETS={'admin-original.html': '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision Admin | Protótipo</title><style>\n:root{color-scheme:dark;--bg:#0b0b0d;--panel:#151517;--line:#28282b;--muted:#99999f;--red:#a855f7;--green:#48d59a;--blue:#83b4ff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f6f7;font:14px system-ui,Arial,sans-serif}button,input,select,textarea{font:inherit}button{cursor:pointer;background:#1c1c20;border:1px solid #303035;color:inherit;border-radius:7px;padding:10px 13px}button:hover{border-color:#a855f7}button.primary{background:linear-gradient(105deg,#6d28d9,#d946ef);border:0;font-weight:700;box-shadow:0 0 16px #a855f72b}button.link{background:none;border:0;color:var(--blue)}input,select,textarea{width:100%;background:#111114;color:#fff;border:1px solid #343438;border-radius:7px;padding:11px}input:focus,textarea:focus{outline:1px solid var(--red)}label{display:block;color:#b5b5bc;font-size:12px;margin:12px 0 6px}h1{font-size:29px;margin:0 0 6px}h2{font-size:16px;margin:0 0 16px}p{color:var(--muted);line-height:1.6;margin:6px 0 16px}small,.muted{color:var(--muted)}aside{position:fixed;width:222px;top:0;bottom:0;background:#080809;border-right:1px solid var(--line);padding:22px 12px;overflow:auto}.brand{font-size:25px;font-weight:900;letter-spacing:-1.4px;font-style:italic;color:#fff}.brand b{color:var(--red)}.brand small{font-size:9px;letter-spacing:1px;font-style:normal;margin-left:6px}.nav{display:block;width:100%;text-align:left;margin:5px 0;background:transparent;border:0;color:#b9b9bd;padding:12px}.nav.active{color:white;background:linear-gradient(90deg,#341052,#13091e);border-left:3px solid var(--red)}header{position:sticky;top:0;z-index:3;background:#0c0c0eef;border-bottom:1px solid var(--line);margin-left:222px;padding:13px 22px;display:flex;gap:12px;align-items:center;justify-content:space-between}main{margin-left:222px;padding:28px;max-width:1500px}.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px;margin:15px 0}.hero{background:radial-gradient(ellipse at top left,#29151b,transparent 55%),var(--panel)}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.two{grid-template-columns:repeat(2,minmax(0,1fr))}.stat{border:1px solid var(--line);border-radius:10px;padding:15px;background:#161618}.stat strong{display:block;font-size:30px;line-height:1.2;margin:6px 0}.huge{font-size:53px;font-weight:800;line-height:1.1}.green{color:var(--green)}.red{color:#ff6375}.amber{color:#f6bb6b}.blue{color:var(--blue)}.bar{height:8px;border-radius:10px;background:#26272b;overflow:hidden;margin:14px 0}.bar i{display:block;height:100%;background:var(--green);width:100%}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.row>*{min-width:0}.spacer{flex:1}.pill{border-radius:20px;padding:5px 10px;background:#17362a;color:var(--green);font-size:12px}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;min-width:540px;text-align:left}th,td{padding:13px 10px;border-bottom:1px solid var(--line)}th{font-weight:500;color:#b4b4be;background:#1c1c20;font-size:12px}td{font-size:13px}tr:last-child td{border-bottom:0}.tag{padding:7px 10px;background:#242032;color:#c6b5ff;border:1px solid #3f354f;border-radius:7px;font-size:12px}.note{font-size:12px;color:#b0a5a8;border:1px solid #382229;background:#1c1115;padding:10px 12px;border-radius:8px;margin:0 0 19px}.tabs{display:flex;gap:5px;flex-wrap:wrap;margin:18px 0}.tabs button.on{border-color:var(--red);color:#fff}.credit{font-size:32px;font-weight:bold}.tv{border:7px solid #050506;border-radius:10px;background:radial-gradient(ellipse at top left,#192c50,#0b0c10 70%);min-height:210px;padding:20px;text-align:center;display:grid;place-content:center}.full{width:100%;margin-top:15px}.hidden{display:none!important}.mobile{display:none}.login{min-height:100vh;display:grid;place-items:center;padding:22px;background:radial-gradient(ellipse at top right,#24090d,transparent 40%),#0b0b0d}.login .card{width:min(420px,100%)}@media(max-width:760px){aside{transform:translateX(-100%);z-index:5;width:230px;transition:.2s}aside.open{transform:translateX(0)}header,main{margin-left:0}main{padding:17px}header{padding:12px}.mobile{display:inline-block}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.tag{display:none}.card{padding:15px}.stat strong{font-size:25px}h1{font-size:25px}}@media(max-width:390px){.grid{grid-template-columns:1fr}.two{grid-template-columns:1fr}}\n</style><body><section id="login" class="login"><div class="card"><div class="brand">Who<b>Vision</b></div><p class="red" style="letter-spacing:2px;font-size:11px">ÁREA ADMINISTRATIVA</p><h1>Entrar no painel</h1><p>Gerencie seus dispositivos, revendas e listas.</p><div class="note">Demonstração visual. Não informe senhas reais.</div><button class="primary full" onclick="enter()">Acessar demonstração</button></div></section><div id="app" class="hidden"><aside id="side"><div class="brand" style="padding:0 8px 20px">Who<b>Vision</b><small>ADMIN</small></div><div id="nav"></div><hr style="border:0;border-top:1px solid #28282b"><button class="nav" onclick="location.reload()">↪ Sair da demonstração</button></aside><header><button class="mobile" onclick="side.classList.toggle(\'open\')">☰</button><span class="tag">Provedor · whovision (demo)</span><div class="spacer"></div><button onclick="show(\'ajuda\')">♧</button><button class="primary" onclick="show(\'ativacao\')">＋ Ativar cliente</button></header><main id="main"></main></div><script>\nconst pages=[[\'inicio\',\'⌂\',\'Início\'],[\'clientes\',\'▣\',\'Clientes\'],[\'ativacao\',\'☆\',\'Ativação anual\'],[\'revendas\',\'♧\',\'Sub-revendas\'],[\'financeiro\',\'▤\',\'Financeiro\'],[\'dns\',\'◎\',\'Provedor e DNS\'],[\'config\',\'⚙\',\'Configurações\'],[\'ajuda\',\'ⓘ\',\'Ajuda e links\']];let current=\'inicio\',filter=\'Todas\',query=\'\',credits=12,tab=\'Futebol\';let clients=[{id:\'DEMO-001\',name:\'Cliente exemplo 1\',reseller:\'Direto\',status:\'Ativa\',valid:\'05/12/2027\',list:\'1 lista\'},{id:\'DEMO-002\',name:\'Cliente exemplo 2\',reseller:\'Revenda A\',status:\'Em teste\',valid:\'—\',list:\'1 lista\'},{id:\'DEMO-003\',name:\'Cliente exemplo 3\',reseller:\'Revenda B\',status:\'Vencida\',valid:\'01/12/2026\',list:\'1 lista\'},{id:\'DEMO-004\',name:\'Cliente exemplo 4\',reseller:\'Direto\',status:\'Ativa\',valid:\'05/12/2027\',list:\'2 listas\'}];let resellers=[{name:\'Revenda A\',parent:\'WhoVision\',credits:5,plan:\'Por TV ativa\'},{name:\'Revenda B\',parent:\'WhoVision\',credits:10,plan:\'Créditos anuais\'}];let dns=[];const esc=x=>String(x).replace(/[&<>"\']/g,c=>({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[c]));const stat=(l,n,sub=\'\',color=\'\')=>`<div class="stat"><small>${l}</small><strong class="${color}">${n}</strong><small>${sub}</small></div>`;const card=(title,body)=>`<section class="card"><h2>${title}</h2>${body}</section>`;const heading=(t,d)=>`<h1>${t}</h1><p>${d}</p>`;const note=\'Protótipo local • dados fictícios • alterações apenas durante esta sessão • sem conexão com TVs ou Firebase.\';function enter(){login.classList.add(\'hidden\');app.classList.remove(\'hidden\');show(\'inicio\')}function show(id){current=id;side.classList.remove(\'open\');nav.innerHTML=pages.map(([p,i,n])=>`<button class="nav ${id===p?\'active\':\'\'}" onclick="show(\'${p}\')">${i} &nbsp; ${n}</button>`).join(\'\');render();window.scrollTo(0,0)}function render(){let html=\'\';let active=clients.filter(c=>c.status===\'Ativa\').length,trial=clients.filter(c=>c.status===\'Em teste\').length,expired=clients.filter(c=>c.status===\'Vencida\').length;\nif(current===\'inicio\')html=heading(\'Início\',\'Suas TVs e as das suas sub-revendas.\')+`<div class="card hero"><small>TVs com licença ativa</small><div class="huge">${active}</div><small>de ${clients.length} TVs cadastradas</small><div class="bar"><i style="width:${clients.length?100*active/clients.length:0}%"></i></div><div class="grid">${stat(\'Funcionando\',active,\'Licenças ativas\',\'green\')}${stat(\'Vencem em 7 dias\',\'0\',\'Demonstração\',\'amber\')}${stat(\'Vencidas\',expired,\'Fora da validade\',\'red\')}</div></div>`+card(\'Para a fatura\',`<div class="grid">${stat(\'Ativos\',active,\'Cobrança a configurar\')}${stat(\'Em teste\',trial,\'Sem cobrança demo\')}${stat(\'Créditos disponíveis\',credits,\'Ativações anuais\')}</div>`)+card(\'Precisa de você\',`${resellers.filter(r=>r.credits<5).length} sub-revendas com menos de 5 créditos`)+`<div class="grid">${stat(\'Online agora\',\'—\',\'Telemetria não conectada\')}${stat(\'Ativações\',\'—\',\'Sem histórico real\')}${stat(\'Fatura prevista\',\'—\',\'Valor não definido\')}</div>`+card(\'Sub-revendas\',resellers.map(r=>`<div class="row" style="padding:10px 0;border-bottom:1px solid #28282b"><span>${esc(r.name)}</span><span class="spacer"></span><span>${r.credits} créditos</span></div>`).join(\'\'));\nif(current===\'clientes\')html=heading(\'Clientes\',`${clients.length} dispositivos cadastrados`)+`<div class="tabs">${[\'Todas\',\'Ativa\',\'Em teste\',\'Vencida\',\'Bloqueada\'].map(x=>`<button class="${filter===x?\'on\':\'\'}" onclick="filter=\'${x}\';render()">${x}</button>`).join(\'\')}</div><div class="row"><input style="flex:1" placeholder="Buscar por identificação, nome ou revenda" value="${esc(query)}" oninput="query=this.value;renderRows()"><button onclick="exportCsv()">Baixar planilha</button></div><div class="card tablewrap" id="rows"></div>`;\nif(current===\'ativacao\')html=heading(\'Ativação anual\',\'Simule a liberação de um dispositivo por um ano.\')+card(\'Identificação da TV\',`<label>MAC ou identificação virtual (somente teste)</label><input id="device" placeholder="DEMO-005" maxlength="40"><label>Cliente</label><input id="customer" placeholder="Nome fictício"><div class="card"><small>Você tem → depois de ativar</small><div class="credit">${credits} <span class="muted">→</span> <span class="blue">${Math.max(0,credits-1)}</span></div></div><button class="primary full" onclick="activate()">Ativar por 1 ano (simulação)</button>`)+`<div class="tv"><div class="brand">Who<b>Vision</b></div><p>Identificação da TV</p><strong>DEMO-005</strong><small>Aguardando liberação · demonstração</small></div>`;\nif(current===\'revendas\')html=heading(\'Sub-revendas\',\'Gerencie a hierarquia e os créditos de cada revenda.\')+card(\'Nova sub-revenda\',`<div class="grid two"><div><label>Nome fictício</label><input id="rname" placeholder="Revenda C"></div><div><label>Modelo de cobrança</label><select id="rplan"><option>Por TV ativa</option><option>Créditos anuais</option><option>Ambos</option></select></div></div><button class="primary full" onclick="addReseller()">＋ Nova sub-revenda (demo)</button>`)+resellers.map((r,i)=>card(esc(r.name),`<div class="row"><small>Sub-revenda de ${esc(r.parent)}</small><span class="spacer"></span><span class="pill">Em dia</span></div><div class="grid two">${stat(\'Créditos\',r.credits)}${stat(\'Plano\',esc(r.plan))}</div><button onclick="resellers[${i}].credits++;render()">＋ 1 crédito de demonstração</button>`)).join(\'\');\nif(current===\'financeiro\')html=heading(\'Financeiro\',\'Controle de cobranças por dispositivos ativos e créditos anuais.\')+card(\'Resumo\',`<div class="grid">${stat(\'TVs ativas\',active)}${stat(\'Créditos anuais\',credits)}${stat(\'Total a receber\',\'—\',\'Sem tabela de preços\')}</div>`)+card(\'Parâmetros de cobrança\',`<label>Modelo</label><select><option>Por TV ativa</option><option>Crédito anual</option><option>Ambos</option></select><label>Valor por TV (R$)</label><input type="number" min="0" placeholder="A definir"><label>Valor do crédito anual (R$)</label><input type="number" min="0" placeholder="A definir"><p>Faturas, Pix e pagamentos reais ainda não implementados.</p>`);\nif(current===\'dns\')html=heading(\'Provedor e DNS\',\'Servidores autorizados e identificação do provedor.\')+card(\'Servidores (DNS)\',`<div class="tablewrap"><table><thead><tr><th>Servidor demonstrativo</th><th>Situação</th><th>Ação</th></tr></thead><tbody>${dns.map((d,i)=>`<tr><td>${esc(d)}</td><td>Não testado</td><td><button onclick="dns.splice(${i},1);render()">Remover</button></td></tr>`).join(\'\')||\'<tr><td colspan="3">Nenhum servidor de teste cadastrado</td></tr>\'}</tbody></table></div><label>Nome de servidor fictício</label><input id="server" placeholder="Servidor A"><button class="primary full" onclick="if(server.value.trim()){dns.push(server.value.trim());render()}">＋ Adicionar DNS (demo)</button>`)+card(\'Migrar listas\',`<label>Origem</label><select>${dns.map(d=>`<option>${esc(d)}</option>`).join(\'\')}</select><label>Destino</label><select>${dns.map(d=>`<option>${esc(d)}</option>`).join(\'\')}</select><p>Prévia, validação e migração real dependem da API segura.</p>`)+card(\'Como o cliente entra na TV\',`<label>Nome do provedor</label><input value="whovision"><p>Código numérico exclusivo será definido no backend.</p>`);\nif(current===\'config\')html=heading(\'Configurações\',\'Personalize a experiência e sua conta.\')+`<div class="tabs">${[\'Futebol\',\'Minha conta\',\'Identidade visual\'].map(t=>`<button class="${tab===t?\'on\':\'\'}" onclick="tab=\'${t}\';render()">${t}</button>`).join(\'\')}</div>`+(tab===\'Futebol\'?card(\'Futebol\',`<p>Mapeamento manual de emissoras para canais da lista. A programação real requer uma fonte autorizada.</p>${[\'ESPN\',\'SPORTV\',\'PREMIERE\',\'CAZÉTV\',\'GLOBO\',\'DISNEY+\'].map(x=>`<label>${x}</label><textarea placeholder="Automático — nome do canal na lista" rows="2"></textarea>`).join(\'\')}`):tab===\'Minha conta\'?card(\'Seus dados\',`<label>Nome da revenda</label><input value="WhoVision"><label>WhatsApp</label><input placeholder="Não informe dados reais"><p>Login, troca de senha, Pix e link de cadastro serão integrados ao backend.</p>`):card(\'Identidade visual\',`<div class="brand">Who<b>Vision</b></div><label>Prévia da logomarca local</label><input type="file" accept="image/png,image/jpeg,image/webp" onchange="previewLogo(this)"><img id="logoPreview" style="display:none;max-width:180px;max-height:100px;margin-top:12px" alt="Prévia da marca"><p>Nome tipográfico provisório. A imagem escolhida não é enviada para servidor.</p>`));\nif(current===\'ajuda\')html=heading(\'Ajuda e links\',\'Informações para implantação do WhoVision MSX.\')+card(\'Estado do projeto\',\'<p>Este arquivo demonstra a interface administrativa. Não possui autenticação real, armazenamento seguro, pagamentos nem ligação ao Media Station X.</p><p>O repositório público deve conter somente a interface, nunca senhas ou URLs privadas de playlists.</p>\');main.innerHTML=`<div class="note">${note}</div>`+html;if(current===\'clientes\')renderRows()}\nfunction renderRows(){let list=clients.filter(c=>(filter===\'Todas\'||c.status===filter)&&[c.id,c.name,c.reseller].join(\' \').toLowerCase().includes(query.toLowerCase()));rows.innerHTML=`<table><thead><tr><th>Identificação</th><th>Cliente / revenda</th><th>Listas</th><th>Validade</th><th>Situação</th><th>Ação</th></tr></thead><tbody>${list.map(c=>`<tr><td>${esc(c.id)}</td><td><b>${esc(c.name)}</b><br><small>${esc(c.reseller)}</small></td><td>${esc(c.list)}</td><td>${esc(c.valid)}</td><td class="${c.status===\'Ativa\'?\'green\':c.status===\'Em teste\'?\'amber\':\'red\'}">${c.status}</td><td><button onclick="toggleClient(${clients.indexOf(c)})">${c.status===\'Bloqueada\'?\'Liberar\':\'Bloquear\'}</button></td></tr>`).join(\'\')||\'<tr><td colspan="6">Nenhum resultado</td></tr>\'}</tbody></table>`}function toggleClient(i){let c=clients[i];if(c.status===\'Bloqueada\'){c.status=c.old||\'Em teste\'}else{c.old=c.status;c.status=\'Bloqueada\'}renderRows()}function activate(){let id=device.value.trim(),name=customer.value.trim()||\'Cliente fictício\';if(!/^DEMO-[A-Z0-9-]+$/i.test(id)||!credits||clients.some(c=>c.id.toLowerCase()===id.toLowerCase()))return alert(\'Use um código fictício único começando por DEMO- e tenha créditos.\');let d=new Date();d.setFullYear(d.getFullYear()+1);clients.push({id,name,reseller:\'Direto\',status:\'Ativa\',valid:d.toLocaleDateString(\'pt-BR\'),list:\'0 listas\'});credits--;filter=\'Todas\';query=\'\';show(\'clientes\')}function addReseller(){if(!rname.value.trim())return;resellers.push({name:rname.value.trim(),parent:\'WhoVision\',credits:0,plan:rplan.value});render()}function previewLogo(input){let f=input.files[0];if(f){logoPreview.src=URL.createObjectURL(f);logoPreview.style.display=\'block\'}}function exportCsv(){let s=\'Identificação;Cliente;Revenda;Situação;Validade\\n\'+clients.map(c=>[c.id,c.name,c.reseller,c.status,c.valid].map(v=>\'"\'+String(v).replace(/^[=+\\-@]/,"\'$&").replaceAll(\'"\',\'""\')+\'"\').join(\';\')).join(\'\\n\');let a=document.createElement(\'a\');a.href=URL.createObjectURL(new Blob([\'\\ufeff\'+s],{type:\'text/csv;charset=utf-8\'}));a.download=\'clientes-demo.csv\';a.click();URL.revokeObjectURL(a.href)}\n</script></body></html>\n', 'tv.html': '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision TV</title><style>\n*{box-sizing:border-box}body{margin:0;background:#09090c;color:#f5f5f5;font:20px Arial,sans-serif}header{padding:24px 5%;border-bottom:1px solid #252529;display:flex;align-items:center;justify-content:space-between}.brand{font-size:34px;font-weight:900;font-style:italic}.brand b{color:#b65cff}main{padding:4vh 5%}.center{text-align:center;margin:8vh auto;max-width:800px}.muted{color:#aaa}h1{font-size:36px}#code{font-size:clamp(28px,6vw,70px);letter-spacing:.12em;font-weight:bold;color:#fff}button,select,input{background:#1a1a20;color:white;border:2px solid #34343a;padding:16px;border-radius:9px;font:inherit}button:focus,select:focus,input:focus{outline:3px solid #b65cff;background:#341052}button{cursor:pointer}.primary{background:#7928ca;border-color:#c084fc}#channels{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px;margin:20px 0}#channels button{text-align:left;min-height:85px;overflow-wrap:anywhere}.controls{display:flex;gap:10px;flex-wrap:wrap}video{width:100%;max-height:65vh;background:black}.hidden{display:none!important}small{font-size:15px}.status{color:#b9b9c1;min-height:25px}\n</style></head><body><header><div class="brand">Who<b>Vision</b> <small>MSX</small></div><small id="headerStatus">Conectando…</small></header><main><section id="activation" class="center"><h1>Ative sua TV</h1><p class="muted">Informe este código ao administrador.</p><div id="code">—</div><p id="state" class="status">Registrando dispositivo…</p><button class="primary" id="check">Verificar ativação</button></section><section id="catalog" class="hidden"><h1>Minha programação</h1><div class="controls"><select id="group" aria-label="Categoria"></select><input id="search" placeholder="Buscar título" aria-label="Buscar título"><button id="reload">Atualizar lista</button></div><p id="info" class="status"></p><div id="channels"></div><button id="more" class="hidden">Mostrar mais</button></section><section id="play" class="hidden"><button id="back">← Voltar à lista</button><h2 id="title"></h2><video id="video" controls playsinline></video><p id="playMsg" class="status"></p></section></main><script>\n(function(){\'use strict\';var $=function(id){return document.getElementById(id)},token=\'\',items=[],limit=80,busy=false,playing=false,revision="";try{token=localStorage.getItem(\'wv_device_token\')||\'\'}catch(e){}function show(id,on){$(id).classList.toggle(\'hidden\',!on)}function post(path,data){return fetch(\'/api/device/\'+path,{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify(data)}).then(function(r){return r.json().then(function(j){if(!r.ok){var e=new Error(j.error);e.code=r.status;throw e}return j})})}function stop(){playing=false;$(\'video\').pause();$(\'video\').removeAttribute(\'src\');$(\'video\').load();show(\'play\',false)}function check(full){if(busy)return;busy=true;var ready=token?Promise.resolve():post(\'register\',{}).then(function(d){token=d.token;try{localStorage.setItem(\'wv_device_token\',token)}catch(e){$(\'state\').textContent=\'Armazenamento indisponível; o código pode mudar.\'}});ready.then(function(){return post(\'status\',{token:token,catalog:full||$(\'catalog\').classList.contains(\'hidden\')})}).then(function(d){if(d.status===\'active\'&&!d.items&&d.revision!==revision)return post(\'status\',{token:token,catalog:true});return d}).then(function(d){revision=d.revision||\'\';$(\'code\').textContent=d.code;$(\'headerStatus\').textContent=\'TV \'+d.code;if(d.status!==\'active\'){stop();show(\'activation\',true);show(\'catalog\',false);$(\'state\').textContent={pending:\'Aguardando liberação pelo painel.\',expired:\'Licença vencida. Solicite renovação.\',blocked:\'Dispositivo bloqueado.\'}[d.status];return}show(\'activation\',false);if(!playing)show(\'catalog\',true);if(d.items){items=d.items;var groups=[\'Todas\'];items.forEach(function(i){if(groups.indexOf(i.group)<0)groups.push(i.group)});var previous=$(\'group\').value;$(\'group\').innerHTML=\'\';groups.forEach(function(g){var o=document.createElement(\'option\');o.textContent=g;o.value=g;$(\'group\').appendChild(o)});if(groups.indexOf(previous)>=0)$(\'group\').value=previous;render()}}).catch(function(e){if(e.code===401){token=\'\';try{localStorage.removeItem(\'wv_device_token\')}catch(_){} }stop();show(\'catalog\',false);show(\'activation\',true);$(\'state\').textContent=\'Não foi possível verificar: \'+e.message}).then(function(){busy=false})}function render(){var q=$(\'search\').value.toLowerCase(),g=$(\'group\').value||\'Todas\',filtered=items.filter(function(i){return(g===\'Todas\'||i.group===g)&&i.name.toLowerCase().indexOf(q)>=0});$(\'channels\').innerHTML=\'\';filtered.slice(0,limit).forEach(function(i){var b=document.createElement(\'button\');b.textContent=i.name;b.onclick=function(){play(i)};$(\'channels\').appendChild(b)});$(\'info\').textContent=items.length?filtered.length+\' itens disponíveis\':\'TV ativa. Aguardando envio da lista pelo painel.\';show(\'more\',filtered.length>limit)}function play(i){playing=true;show(\'catalog\',false);show(\'play\',true);$(\'title\').textContent=i.name;$(\'playMsg\').textContent=\'Carregando mídia…\';$(\'video\').src=i.url;var p=$(\'video\').play();if(p&&p.catch)p.catch(function(){$(\'playMsg\').textContent=\'Pressione reproduzir. O formato pode não ser suportado.\'});$(\'back\').focus()}$(\'video\').onplaying=function(){$(\'playMsg\').textContent=\'\'};$(\'video\').onerror=function(){$(\'playMsg\').textContent=\'Não foi possível reproduzir este endereço ou formato nesta TV.\'};$(\'back\').onclick=function(){stop();show(\'catalog\',true);$(\'group\').focus()};$(\'check\').onclick=function(){check(true)};$(\'reload\').onclick=function(){check(true)};$(\'group\').onchange=$(\'search\').oninput=function(){limit=80;render()};$(\'more\').onclick=function(){limit+=80;render()};document.addEventListener(\'keydown\',function(e){if(e.key===\'Escape\'||e.key===\'Backspace\'&&e.target.tagName!==\'INPUT\'){if(playing){e.preventDefault();$(\'back\').click()}return}if(!/^Arrow/.test(e.key)||/INPUT|SELECT|VIDEO/.test(e.target.tagName))return;var a=document.activeElement,r=a.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,best=null,score=Infinity;Array.prototype.forEach.call(document.querySelectorAll(\'button,input,select,video\'),function(b){if(b===a||!b.offsetWidth)return;var z=b.getBoundingClientRect(),dx=z.left+z.width/2-x,dy=z.top+z.height/2-y,forward=e.key===\'ArrowRight\'?dx:e.key===\'ArrowLeft\'?-dx:e.key===\'ArrowDown\'?dy:-dy,side=e.key===\'ArrowRight\'||e.key===\'ArrowLeft\'?dy:dx;if(forward>5&&forward+Math.abs(side)*2<score){score=forward+Math.abs(side)*2;best=b}});if(best){e.preventDefault();best.focus()}});$(\'check\').focus();check(true);setInterval(function(){check(false)},15000);void 0})();\n</script></body></html>\n', 'plugin.html': '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>WhoVision MSX</title><script src="//msx.benzac.de/js/tvx-plugin.min.js"></script></head><body><script>\n(function(){\'use strict\';var token=\'\',rev=\'\',state=\'\',items=[],pending=false,groups=[],timer=null;try{token=localStorage.getItem(\'wv_native_token\')||\'\'}catch(e){}var base=location.protocol+\'//\'+location.host+\'/msx/plugin.html\';function req(id){return \'content:request:interaction:\'+id+\'@\'+base}function post(path,data,cb){var x=new XMLHttpRequest();x.open(\'POST\',\'/api/device/\'+path,true);x.timeout=15000;x.setRequestHeader(\'Content-Type\',\'application/json\');x.onload=function(){try{var j=JSON.parse(x.responseText);cb(x.status===200?null:x.status,j)}catch(e){cb(500,{})}};x.onerror=x.ontimeout=function(){cb(503,{})};x.send(JSON.stringify(data))}function root(head,arr){return {type:\'list\',headline:head,template:{type:\'separate\',layout:\'0,0,4,2\',color:\'msx-glass\'},items:arr}}function button(title,action){return {title:title,action:action}}function home(d){if(d.status!==\'active\')return root(\'WhoVision | Ativação\',[button(\'Código da TV: \'+d.code,req(\'home\')),button(d.status===\'blocked\'?\'TV bloqueada\':d.status===\'expired\'?\'Licença vencida\':\'Aguardando liberação pelo painel\',req(\'home\')),button(\'Verificar ativação\',req(\'home\'))]);if(!items.length)return root(\'WhoVision | TV ativa\',[button(\'Aguardando lista do administrador\',req(\'home\'))]);var a=[];for(var i=0;i<groups.length;i++)a.push(button(groups[i].name+\' (\'+groups[i].items.length+\')\',req(\'g\'+i+\'p0\')));a.push(button(\'Atualizar catálogo\',req(\'home\')));return root(\'WhoVision | Categorias\',a)}function rebuild(list){items=list||[];groups=[];var map=Object.create(null);for(var i=0;i<items.length;i++){var k=items[i].group;if(!map[k]){map[k]={name:k,items:[]};groups.push(map[k])}map[k].items.push(items[i])}}function sync(full,cb){if(pending){cb(503,{});return}pending=true;function finish(e,d){pending=false;if(!e){state=d.status;rev=d.revision;if(d.items)rebuild(d.items);if(state!==\'active\')rebuild([])}cb(e,d)}function check(){post(\'status\',{token:token,catalog:false},function(e,d){if(e===401){token=\'\';try{localStorage.removeItem(\'wv_native_token\')}catch(_){}finish(e,d);return}if(e){finish(e,d);return}if(d.status===\'active\'&&(full||d.revision!==rev)){post(\'status\',{token:token,catalog:true},finish)}else finish(null,d)})}if(token)check();else post(\'register\',{},function(e,d){if(e){finish(e,d);return}token=d.token;try{localStorage.setItem(\'wv_native_token\',token)}catch(_){}check()})}function Handler(){this.init=function(){};this.ready=function(){if(timer)return;timer=setInterval(function(){if(pending)return;var old=state,oldrev=rev;sync(false,function(e,d){if(!e&&(old!==state||oldrev!==rev)&&old)TVXInteractionPlugin.executeAction(req(\'home\'))})},10000)};this.handleEvent=function(){};this.handleData=function(){};this.handleRequest=function(id,data,cb){sync(false,function(e,d){if(e){cb(root(\'WhoVision | Conexão\',[button(\'Tentar novamente\',req(\'home\'))]));return}if(d.status!==\'active\'||id===\'home\'){cb(home(d));return}var m=/^g(\\d+)p(\\d+)$/.exec(id),g=m&&groups[+m[1]];if(!g){cb(home(d));return}var page=+m[2],start=page*60,a=[button(\'Categorias\',req(\'home\'))],end=Math.min(start+60,g.items.length);if(page>0)a.push(button(\'Anterior\',req(\'g\'+m[1]+\'p\'+(page-1))));for(var i=start;i<end;i++){var v=g.items[i];a.push({title:v.name,playerLabel:v.name,action:\'video:\'+v.url})}if(end<g.items.length)a.push(button(\'Próxima página\',req(\'g\'+m[1]+\'p\'+(page+1))));cb(root(\'WhoVision | \'+g.name,a))})}}TVXPluginTools.onReady(function(){TVXInteractionPlugin.setupHandler(new Handler());TVXInteractionPlugin.init()})})();\n</script></body></html>\n', 'admin.html': '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision Admin · MSX</title><style>\n:root{color-scheme:dark;--bg:#0b0b0d;--panel:#151517;--line:#28282b;--muted:#99999f;--red:#a855f7;--green:#48d59a;--blue:#83b4ff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f6f7;font:14px system-ui,Arial,sans-serif}button,input,select,textarea{font:inherit}button{cursor:pointer;background:#1c1c20;border:1px solid #303035;color:inherit;border-radius:7px;padding:10px 13px}button:hover{border-color:#a855f7}button.primary{background:linear-gradient(105deg,#6d28d9,#d946ef);border:0;font-weight:700;box-shadow:0 0 16px #a855f72b}button.link{background:none;border:0;color:var(--blue)}input,select,textarea{width:100%;background:#111114;color:#fff;border:1px solid #343438;border-radius:7px;padding:11px}input:focus,textarea:focus{outline:1px solid var(--red)}label{display:block;color:#b5b5bc;font-size:12px;margin:12px 0 6px}h1{font-size:29px;margin:0 0 6px}h2{font-size:16px;margin:0 0 16px}p{color:var(--muted);line-height:1.6;margin:6px 0 16px}small,.muted{color:var(--muted)}aside{position:fixed;width:222px;top:0;bottom:0;background:#080809;border-right:1px solid var(--line);padding:22px 12px;overflow:auto}.brand{font-size:25px;font-weight:900;letter-spacing:-1.4px;font-style:italic;color:#fff}.brand b{color:var(--red)}.brand small{font-size:9px;letter-spacing:1px;font-style:normal;margin-left:6px}.nav{display:block;width:100%;text-align:left;margin:5px 0;background:transparent;border:0;color:#b9b9bd;padding:12px}.nav.active{color:white;background:linear-gradient(90deg,#341052,#13091e);border-left:3px solid var(--red)}header{position:sticky;top:0;z-index:3;background:#0c0c0eef;border-bottom:1px solid var(--line);margin-left:222px;padding:13px 22px;display:flex;gap:12px;align-items:center;justify-content:space-between}main{margin-left:222px;padding:28px;max-width:1500px}.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px;margin:15px 0}.hero{background:radial-gradient(ellipse at top left,#29151b,transparent 55%),var(--panel)}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.two{grid-template-columns:repeat(2,minmax(0,1fr))}.stat{border:1px solid var(--line);border-radius:10px;padding:15px;background:#161618}.stat strong{display:block;font-size:30px;line-height:1.2;margin:6px 0}.huge{font-size:53px;font-weight:800;line-height:1.1}.green{color:var(--green)}.red{color:#ff6375}.amber{color:#f6bb6b}.blue{color:var(--blue)}.bar{height:8px;border-radius:10px;background:#26272b;overflow:hidden;margin:14px 0}.bar i{display:block;height:100%;background:var(--green);width:100%}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.row>*{min-width:0}.spacer{flex:1}.pill{border-radius:20px;padding:5px 10px;background:#17362a;color:var(--green);font-size:12px}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;min-width:540px;text-align:left}th,td{padding:13px 10px;border-bottom:1px solid var(--line)}th{font-weight:500;color:#b4b4be;background:#1c1c20;font-size:12px}td{font-size:13px}tr:last-child td{border-bottom:0}.tag{padding:7px 10px;background:#242032;color:#c6b5ff;border:1px solid #3f354f;border-radius:7px;font-size:12px}.note{font-size:12px;color:#b0a5a8;border:1px solid #382229;background:#1c1115;padding:10px 12px;border-radius:8px;margin:0 0 19px}.tabs{display:flex;gap:5px;flex-wrap:wrap;margin:18px 0}.tabs button.on{border-color:var(--red);color:#fff}.credit{font-size:32px;font-weight:bold}.tv{border:7px solid #050506;border-radius:10px;background:radial-gradient(ellipse at top left,#192c50,#0b0c10 70%);min-height:210px;padding:20px;text-align:center;display:grid;place-content:center}.full{width:100%;margin-top:15px}.hidden{display:none!important}.mobile{display:none}.login{min-height:100vh;display:grid;place-items:center;padding:22px;background:radial-gradient(ellipse at top right,#24090d,transparent 40%),#0b0b0d}.login .card{width:min(420px,100%)}@media(max-width:760px){aside{transform:translateX(-100%);z-index:5;width:230px;transition:.2s}aside.open{transform:translateX(0)}header,main{margin-left:0}main{padding:17px}header{padding:12px}.mobile{display:inline-block}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.tag{display:none}.card{padding:15px}.stat strong{font-size:25px}h1{font-size:25px}}@media(max-width:390px){.grid{grid-template-columns:1fr}.two{grid-template-columns:1fr}}\n</style><body><section id="login" class="login"><div class="card"><div class="brand">Who<b>Vision</b></div><h1>Entrar no painel</h1><p>Gerenciamento de TVs Media Station X</p><form id="loginForm"><label>Senha administrativa</label><input id="password" type="password" required autocomplete="current-password"><button class="primary full">Entrar</button></form><p id="loginMsg" role="status"></p></div></section><div id="app" class="hidden"><aside id="side"><div class="brand">Who<b>Vision</b><small>ADMIN</small></div><button class="nav active" onclick="refresh()">▣ TVs Media Station X</button><a class="nav" href="/admin-original" target="_blank" rel="noopener">◈ Outros módulos (protótipo)</a><button class="nav" onclick="logout()">↪ Sair</button></aside><header><button class="mobile" onclick="document.getElementById(\'side\').classList.toggle(\'open\')">☰</button><b>WhoVision MSX</b><button onclick="refresh()">Atualizar</button></header><main><h1>Clientes e dispositivos</h1><p>Ative a TV pelo código exibido na tela, defina a validade e envie uma lista autorizada.</p><div class="grid" id="stats"></div><section class="card"><h2>Ativação / renovação</h2><form id="activateForm"><label>Código da TV</label><input id="code" required maxlength="10" placeholder="Código de 10 caracteres"><label>Nome do cliente</label><input id="customer" maxlength="100" required><label>Validade em dias</label><input id="days" type="number" min="1" max="730" value="365" required><button class="primary full">Ativar / renovar</button></form></section><section class="card"><h2>Lista M3U</h2><form id="playlistForm"><label>Código da TV</label><input id="listCode" required maxlength="10"><label>URL da lista M3U (TS ou HLS, opcional se usar arquivo)</label><input id="listUrl" type="url" placeholder="https://servidor.example/get.php?..." autocomplete="off"><label>Ou arquivo M3U ou M3U8 de catálogo</label><input id="file" type="file" accept=".m3u,.m3u8,text/plain"><label>Conteúdo da lista</label><textarea id="m3u" rows="5" placeholder="#EXTM3U"></textarea><button class="primary full">Salvar lista na TV</button></form><p>Use somente mídia que você tem autorização para disponibilizar. A lista ficará no banco de dados, não no GitHub.</p></section><p id="msg" role="status"></p><section class="card tablewrap"><h2>Dispositivos cadastrados</h2><table><thead><tr><th>Código</th><th>Cliente</th><th>Situação</th><th>Validade</th><th>Itens</th><th>Ações</th></tr></thead><tbody id="rows"></tbody></table></section></main></div><script>\nconst $=id=>document.getElementById(id);const esc=x=>String(x).replace(/[&<>"\']/g,c=>({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[c]));async function api(path,data){const r=await fetch(\'/api/admin/\'+path,data===undefined?{}:{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw Error(j.error);return j}function status(d){return d.blocked?\'Bloqueada\':!d.expires?\'Pendente\':d.expires*1000<Date.now()?\'Vencida\':\'Ativa\'}async function refresh(){try{const devices=await api(\'devices\');$(\'login\').classList.add(\'hidden\');$(\'app\').classList.remove(\'hidden\');$(\'stats\').innerHTML=[\'Ativa\',\'Pendente\',\'Vencida\'].map(s=>\'<div class="stat"><small>\'+s+\'</small><strong>\'+devices.filter(d=>status(d)===s).length+\'</strong></div>\').join(\'\');$(\'rows\').innerHTML=devices.map(d=>\'<tr><td>\'+esc(d.code)+\'</td><td>\'+esc(d.name||\'—\')+\'</td><td>\'+status(d)+\'</td><td>\'+(d.expires?new Date(d.expires*1000).toLocaleDateString(\'pt-BR\'):\'—\')+\'</td><td>\'+d.count+\'</td><td><button data-code="\'+d.code+\'" data-action="select">Selecionar</button> <button data-code="\'+d.code+\'" data-action="\'+(d.blocked?\'unblock\':\'block\')+\'">\'+(d.blocked?\'Liberar\':\'Bloquear\')+\'</button></td></tr>\').join(\'\')||\'<tr><td colspan="6">Abra o player na TV para registrar um dispositivo.</td></tr>\'}catch(e){$(\'login\').classList.remove(\'hidden\');$(\'app\').classList.add(\'hidden\')}}$(\'rows\').onclick=e=>{const b=e.target.closest(\'button[data-code]\');if(b){if(b.dataset.action===\'select\')selectDevice(b.dataset.code);else blockDevice(b.dataset.code,b.dataset.action)}};function selectDevice(c){$(\'code\').value=c;$(\'listCode\').value=c;$(\'code\').focus()}async function update(data){try{await api(\'update\',data);$(\'msg\').textContent=\'Alteração salva.\';if(data.action===\'playlist\'){$(\'listUrl\').value=\'\';$(\'m3u\').value=\'\';$(\'file\').value=\'\'}await refresh()}catch(e){$(\'msg\').textContent=e.message}}function blockDevice(code,action){update({code,action})}$(\'loginForm\').onsubmit=async e=>{e.preventDefault();try{await api(\'login\',{password:$(\'password\').value});$(\'password\').value=\'\';refresh()}catch(e){$(\'loginMsg\').textContent=e.message}};$(\'activateForm\').onsubmit=e=>{e.preventDefault();update({action:\'activate\',code:$(\'code\').value,name:$(\'customer\').value,days:+$(\'days\').value})};$(\'playlistForm\').onsubmit=e=>{e.preventDefault();update({action:\'playlist\',code:$(\'listCode\').value,m3u:$(\'m3u\').value,url:$(\'listUrl\').value.trim()})};$(\'file\').onchange=async e=>{const f=e.target.files[0];if(f&&f.size<20000000)$(\'m3u\').value=await f.text();else $(\'msg\').textContent=\'Arquivo muito grande (limite 20 MB).\'};async function logout(){await api(\'logout\',{});location.reload()}refresh();</script></body></html>'}

# Interface administrativa responsiva; mantém as rotas e o banco existentes.
ASSETS['admin.html'] = "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>WhoVision Admin</title><style>\n:root{color-scheme:dark;--bg:#0b0a0f;--panel:#15131b;--line:#2b2735;--muted:#a5a0ae;--violet:#b879ff;--green:#44d69c;--amber:#f0b968;--danger:#ff687c}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f4fa;font:14px system-ui,Arial,sans-serif}button,input,select,textarea{font:inherit}button{cursor:pointer;background:#201d29;color:#fff;border:1px solid #393345;border-radius:8px;padding:10px 13px}button:hover,button:focus-visible{border-color:var(--violet)}button.primary{border:0;background:linear-gradient(110deg,#7028df,#ba38dd);font-weight:700}button:disabled{opacity:.5;cursor:not-allowed}input,select,textarea{background:#100f15;border:1px solid #373140;border-radius:8px;padding:11px;color:#fff;width:100%;min-width:0}input:focus,textarea:focus,select:focus{outline:2px solid #a855f7}label{display:block;color:var(--muted);font-size:12px;margin:12px 0 6px}h1{font-size:29px;margin:0 0 5px}h2{font-size:16px;margin:0 0 14px}p{color:var(--muted);line-height:1.5;margin:5px 0 16px}small,.muted{color:var(--muted)}a{color:var(--violet)}.hidden{display:none!important}.brand{font-size:26px;font-weight:900;font-style:italic;letter-spacing:-1.5px;white-space:nowrap}.brand b{color:var(--violet)}.brand small{font-size:9px;font-style:normal;letter-spacing:1.5px;margin-left:6px}.login{min-height:100vh;display:grid;place-items:center;padding:20px;background:radial-gradient(ellipse at top right,#291143,transparent 55%),var(--bg)}.login .card{width:min(410px,100%)}.shell{min-height:100vh}.side{position:fixed;inset:0 auto 0 0;width:230px;background:#0d0b12;border-right:1px solid var(--line);padding:23px 12px;overflow:auto;z-index:10}.side .brand{padding:0 8px 23px}.nav{display:flex;align-items:center;gap:12px;text-align:left;width:100%;background:transparent;border:0;margin:3px 0;color:#c5bfce;padding:11px 12px}.nav.active{background:linear-gradient(100deg,#38205d,#1d132e);box-shadow:inset 3px 0 #b879ff;color:#fff}.nav .sym{width:19px;text-align:center;color:var(--violet)}.side hr{border:0;border-top:1px solid var(--line);margin:16px 0}.top{margin-left:230px;position:sticky;top:0;z-index:5;display:flex;gap:9px;align-items:center;background:#0c0b12f5;border-bottom:1px solid var(--line);padding:13px 22px}.spacer{flex:1}.tag{font-size:12px;background:#241a35;color:#d3afff;border:1px solid #493462;border-radius:6px;padding:6px 9px}.mobile{display:none}main{margin-left:230px;padding:25px;max-width:1550px}.card{border:1px solid var(--line);background:var(--panel);padding:18px;border-radius:12px;margin:13px 0}.hero{background:radial-gradient(ellipse at top left,#2a1743,transparent 60%),var(--panel)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.row>*{min-width:0}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.two{grid-template-columns:repeat(2,minmax(0,1fr))}.stat{padding:13px;background:#1a1722;border:1px solid var(--line);border-radius:9px}.stat strong{font-size:28px;display:block;margin:4px 0}.huge{font-size:54px;font-weight:850;line-height:1.1;margin:5px 0}.bar{background:#2b2636;height:7px;border-radius:12px;margin:15px 0;overflow:hidden}.bar i{background:linear-gradient(90deg,#8b5cf6,#44d69c);height:100%;display:block}.green{color:var(--green)}.amber{color:var(--amber)}.danger{color:var(--danger)}.violet{color:var(--violet)}.tabs{display:flex;gap:5px;overflow:auto;margin:16px 0}.tabs button{white-space:nowrap}.tabs button.on{background:#34214d;border-color:#9857dc}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;min-width:660px;text-align:left}td,th{padding:12px 9px;border-bottom:1px solid var(--line);vertical-align:middle}th{font-size:12px;color:var(--muted);background:#201d28}td{font-size:13px}tr:last-child td{border-bottom:0}.full{width:100%;margin-top:14px}.notice{border-left:3px solid #a855f7;background:#20182d;color:#e2d5f4;padding:12px;border-radius:7px;margin:12px 0;line-height:1.5}.message{position:sticky;top:65px;z-index:4;border:1px solid #68488c;background:#261b37;color:white;padding:12px;border-radius:8px;margin-bottom:12px}.overlay{display:none}.sectionform{max-width:850px}.empty{text-align:center;padding:24px;color:var(--muted)}.tv{min-height:130px;display:grid;place-content:center;text-align:center;border:6px solid #08070b;border-radius:12px;background:radial-gradient(ellipse at top left,#38205d,#100d18 80%);padding:15px}.tv strong{font-size:24px;letter-spacing:3px}.actions{display:flex;gap:5px;flex-wrap:wrap}.actions button{padding:7px 9px;font-size:12px}\n@media(max-width:800px){.side{transform:translateX(-100%);transition:.18s;width:min(260px,85vw)}.side.open{transform:translateX(0)}.overlay.open{display:block;position:fixed;inset:0;background:#0009;z-index:9}.top,main{margin-left:0}.mobile{display:inline-block}.top{padding:10px 12px}.top .tag{display:none}main{padding:14px}h1{font-size:25px}.card{padding:14px}.stat{padding:10px}.stat strong{font-size:23px}.grid{gap:7px}.huge{font-size:45px}}@media(max-width:380px){.stat{padding:8px}.stat small{font-size:10px}.stat strong{font-size:21px}.top button{padding:9px}.two{grid-template-columns:1fr}}\n .clientHead{display:flex;align-items:center;justify-content:space-between;gap:12px}.clientHead h1{margin:0}.clientHead p{margin:4px 0 0}.clientFilters{display:grid;grid-template-columns:2fr 1fr auto auto;gap:8px;margin:15px 0}.clientRows{border:1px solid var(--line);border-radius:13px;overflow:hidden;background:var(--panel)}.clientRow{display:flex;align-items:center;gap:12px;padding:14px 16px;border-bottom:1px solid var(--line);border-left:3px solid #625773;min-height:74px}.clientRow:last-child{border-bottom:0}.clientRow.live{border-left-color:var(--green)}.clientRow.soon{border-left-color:var(--amber)}.clientRow.expired{border-left-color:var(--danger)}.clientRow label{margin:0}.clientRow input[type=checkbox]{width:20px;height:20px;accent-color:#a855f7}.clientIdentity{flex:1;min-width:0;text-align:left;border:0;background:transparent;padding:0}.clientIdentity strong,.clientIdentity small{display:block;overflow-wrap:anywhere}.clientIdentity small{margin-top:5px}.clientStatus{background:#241a35;border-radius:30px;padding:6px 9px;font-size:11px;white-space:nowrap}.clientStatus.green{background:#15352a}.clientStatus.amber{background:#3b2c19}.clientStatus.danger{background:#3b1923}.clientMenu{position:relative}.clientMenu summary{cursor:pointer;padding:9px 14px;color:var(--violet);list-style:none}.clientMenuPanel{position:absolute;right:0;top:40px;z-index:6;background:#1a1523;padding:7px;border:1px solid var(--line);border-radius:9px;min-width:190px;box-shadow:0 10px 25px #0009}.clientMenuPanel button{width:100%;text-align:left;margin:3px 0}.mobileBottom{display:none}.navCount{margin-left:auto;color:#9c8aac;font-size:12px}.clientDetails .row{margin:12px 0}.clientDetails textarea{min-height:90px}.accountFoot{padding:12px;margin-top:18px;border-top:1px solid var(--line);overflow-wrap:anywhere}.accountFoot small{display:block;margin-top:5px}.login .card{box-shadow:0 20px 80px #0006}.login .card h1{font-size:25px}.login input{min-height:45px}.clientSelectBar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0}.clientSelectBar label{margin:0;display:flex;align-items:center;gap:6px}.clientSelectBar input{width:18px}.clientPagination{display:flex;align-items:center;justify-content:center;gap:10px;margin:14px 0}.mobileBottom button{background:none;border:0;border-radius:0;padding:8px 3px;display:grid;place-items:center;gap:4px;font-size:10px;color:var(--muted)}.mobileBottom button span{font-size:19px}.mobileBottom button.active{color:var(--violet)}.mobileBottom button.mobileActivate span{background:#8135d6;color:white;border-radius:12px;padding:7px 12px;font-size:24px}.mobileBottom button.mobileActivate{padding-top:0}.top{min-height:58px}@media(max-width:800px){main{padding-bottom:90px}.clientFilters{grid-template-columns:1fr 1fr}.clientFilters input,.clientFilters select{grid-column:1/-1}.clientRow{padding:12px 10px;gap:7px;min-height:68px}.clientRow .clientStatus{font-size:10px;max-width:48%;white-space:normal;text-align:center}.clientIdentity strong{font-size:13px}.clientIdentity small{font-size:11px}.clientRow .clientArrow{display:none}.mobileBottom{position:fixed;bottom:0;left:0;right:0;display:grid;grid-template-columns:repeat(5,1fr);z-index:8;background:#100d16f5;border-top:1px solid var(--line);padding:3px 4px max(3px,env(safe-area-inset-bottom));align-items:end}.top #quick{display:none}.side{width:min(290px,85vw)}.clientHead h1{font-size:28px}.clientFilters button{min-height:42px}.tabs{scrollbar-width:thin}.accountFoot{margin-bottom:60px}} </style></head><body>\n<section id=\"login\" class=\"login\"><div class=\"card\"><div class=\"brand\">Who<b>Vision</b></div><p class=\"violet\" style=\"font-size:11px;letter-spacing:2px;margin-top:18px\">ÁREA ADMINISTRATIVA</p><h1>Entrar no painel</h1><p>Entre com seu e-mail e senha. No primeiro acesso após a atualização, use sua senha administrativa atual para cadastrar o e-mail definitivo.</p><form id=\"loginForm\"><label for=\"email\">E-mail</label><input id=\"email\" type=\"email\" autocomplete=\"username\" required maxlength=\"254\" placeholder=\"Seu e-mail administrativo\"><label for=\"password\">Senha</label><input id=\"password\" type=\"password\" autocomplete=\"current-password\" required><button class=\"primary full\">Entrar</button></form><p id=\"loginMsg\" role=\"status\"></p></div></section>\n<div id=\"app\" class=\"shell hidden\"><div id=\"overlay\" class=\"overlay\"></div><aside id=\"side\" class=\"side\"><div class=\"brand\">Who<b>Vision</b><small>ADMIN</small></div><nav id=\"nav\"></nav><hr><div class=\"accountFoot\"><strong>WhoVision</strong><small id=\"accountEmail\"></small><small id=\"accountRole\">Administrador</small></div><button class=\"nav\" id=\"logout\"><span class=\"sym\">↪</span>Sair</button></aside><header class=\"top\"><button class=\"mobile\" id=\"menu\" aria-label=\"Abrir menu\">☰</button><b>WhoVision Admin</b><span class=\"spacer\"></span><span class=\"tag\">Provedor · whovision</span><button id=\"refresh\" aria-label=\"Atualizar dados\">↻</button><button class=\"primary\" id=\"quick\">+ Ativar cliente</button></header><main><div id=\"message\" class=\"message hidden\" role=\"status\"></div><div id=\"page\"></div></main><nav id=\"bottomNav\" class=\"mobileBottom\" aria-label=\"Menu inferior\"></nav></div>\n<script>\n'use strict';\nconst $=id=>document.getElementById(id);\nconst esc=x=>String(x==null?'':x).replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\nconst pages=[['home','⌂','Início'],['clients','▣','Clientes'],['activation','☆','Ativação anual'],['monthly','▦','Ativação mensal'],['trial','◷','Teste gratuito'],['resellers','♧','Sub-revendas'],['credits','◈','Créditos e saldo'],['finance','▧','Financeiro'],['dns','◎','Provedor e DNS'],['settings','⚙','Configurações'],['diagnostics','◉','Diagnóstico'],['help','ⓘ','Ajuda e links']];\nlet current=new URLSearchParams(location.search).get('view')==='groups'?'resellers':'home',devices=[],allDevices=[],groups=[],account={},resellerAccounts=[],filter='Todas',query='',selected='',busy=false,groupFilter='',categoryFilter='',trash=false,selectMode=false,marked=new Set(),clientPage=0;\nconst normalizeCode=x=>{let c=String(x||'').trim().toUpperCase();return /^02(?::[0-9A-F]{2}){5}$/.test(c)?c.replace(/:/g,'').slice(2):/^02[0-9A-F]{10}$/.test(c)?c.slice(2):c};\nconst now=()=>Date.now()/1000;\nconst status=d=>d.blocked?'Bloqueada':!d.expires?'Pendente':d.expires<=now()?'Vencida':'Ativa';\nconst near=d=>status(d)==='Ativa'&&d.expires-now()<=7*86400;\nconst seen=d=>d.seen&&now()-d.seen<=600;\nconst date=t=>t?new Date(t*1000).toLocaleDateString('pt-BR'):'—';\nfunction stat(l,n,s='',c=''){return '<div class=\"stat\"><small>'+esc(l)+'</small><strong class=\"'+c+'\">'+esc(n)+'</strong><small>'+esc(s)+'</small></div>'}\nfunction heading(t,d){return '<h1>'+esc(t)+'</h1><p>'+esc(d)+'</p>'}\nfunction card(t,b){return '<section class=\"card\"><h2>'+esc(t)+'</h2>'+b+'</section>'}\nfunction note(t){return '<div class=\"notice\">'+esc(t)+'</div>'}\nfunction tell(t){$('message').textContent=t;$('message').classList.toggle('hidden',!t)}\nfunction closeMenu(){$('side').classList.remove('open');$('overlay').classList.remove('open')}\nfunction showLogin(){$('app').classList.add('hidden');$('login').classList.remove('hidden')}\nasync function api(path,data){const r=await fetch('/api/admin/'+path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const j=await r.json();if(!r.ok){if(r.status===401&&path!=='login')showLogin();throw Error(j.error||'Falha na operação')}return j}\nasync function load(redraw=true){[allDevices,groups,account]=await Promise.all([api('devices'),api('client-groups'),api('account')]);resellerAccounts=account.role==='admin'?await api('reseller-accounts'):[];devices=allDevices.filter(d=>!d.archived);$('accountEmail').textContent=account.email||'';$('accountRole').textContent=account.role==='admin'?'Administrador':'Revendedor';$('quick').hidden=account.role!=='admin';if(account.role!=='admin'&&!['home','clients','clientDetail','lists','help','settings'].includes(current))current='home';$('login').classList.add('hidden');$('app').classList.remove('hidden');if(redraw)render()}\nfunction go(p,code){if(p==='diagnostics'){if(account.role==='admin')location.href='/admin/diagnostics';return;}if(p==='trial'){location.href='/admin/trial'+(code?'?code='+encodeURIComponent(code):'');return;}if(p==='resellers'){location.href='/admin/resellers';return;}if(p==='activation'&&account.role==='reseller'&&!account.annual_enabled){tell('Plano anual não autorizado.');return;}if(p==='monthly'&&account.role==='reseller'&&!account.monthly_enabled){tell('Plano mensal não autorizado.');return;}if(p==='finance'){location.href='/admin/finance';return;}if(p==='monthly'){location.href='/admin/monthly'+(code?'?code='+encodeURIComponent(code):'');return;}if(p==='dns'&&account.role==='reseller'){location.href='/admin/reseller-provider?group_id='+encodeURIComponent(account.group_id);return;}if(p==='credits'||(account.role==='reseller'&&['resellers','activation'].includes(p))){location.href='/admin/credits';return;}if(account.role!=='admin'&&!['home','clients','clientDetail','lists','help','settings'].includes(p))return;if(code!==undefined)selected=code;current=p;closeMenu();tell('');render();window.scrollTo(0,0)}\nfunction renderNav(){$('nav').innerHTML=pages.filter(p=>account.role==='admin'||(p[0]==='activation'?account.annual_enabled:p[0]==='monthly'?account.monthly_enabled:p[0]==='trial'?account.annual_enabled||account.monthly_enabled:['home','clients','lists','credits','resellers','finance','dns','help','settings'].includes(p[0]))).map(p=>'<button class=\"nav '+(current===p[0]?'active':'')+'\" data-page=\"'+p[0]+'\"><span class=\"sym\">'+p[1]+'</span>'+p[2]+(p[0]==='clients'?'<span class=\"navCount\">'+devices.length+'</span>':p[0]==='resellers'?'<span class=\"navCount\">'+groups.length+'</span>':'')+'</button>').join('');$('bottomNav').innerHTML=[['home','⌂','Início'],['clients','▣','Clientes'],[account.role==='reseller'&&!account.annual_enabled?'monthly':'activation','+','Ativar'],['resellers','♧','Revendas'],['more','☰','Mais']].filter(p=>p[0]!=='monthly'||account.monthly_enabled).map(p=>'<button data-page=\"'+p[0]+'\" class=\"'+(current===p[0]?'active ':'')+(p[0]==='activation'?'mobileActivate':'')+'\"><span>'+p[1]+'</span>'+p[2]+'</button>').join('')}\nfunction pick(id){return '<label for=\"'+id+'\">Código ou MAC da TV</label><input id=\"'+id+'\" list=\"'+id+'Options\" required maxlength=\"17\" pattern=\"([A-Fa-f0-9]{10}|02(:[A-Fa-f0-9]{2}){5}|02[A-Fa-f0-9]{10})\" autocomplete=\"off\" autocapitalize=\"characters\" placeholder=\"Digite o código ou MAC virtual\" value=\"'+esc(selected)+'\"><datalist id=\"'+id+'Options\">'+devices.map(d=>'<option value=\"'+esc(d.mac||d.code)+'\">'+esc(d.name||'Sem nome')+'</option>').join('')+'</datalist><p>Digite o código ou MAC exibido no player ou escolha um dispositivo já registrado.</p>'}\nfunction table(ds){return '<div class=\"tablewrap\"><table><thead><tr><th>Código</th><th>Cliente</th><th>Lista</th><th>Validade</th><th>Situação</th><th>Ações</th></tr></thead><tbody>'+ (ds.map(d=>{let s=status(d);return '<tr><td>'+esc(d.mac||d.code)+'</td><td>'+esc(d.name||'Sem nome')+'</td><td>'+esc((d.count?d.count.toLocaleString('pt-BR')+' itens M3U':'')+(d.direct_lists?(d.count?' + ':'')+d.direct_lists+' Xtream':'')+(!d.has_catalog?'Sem catálogo':''))+'</td><td>'+date(d.expires)+'</td><td class=\"'+(s==='Ativa'?'green':s==='Pendente'?'amber':'danger')+'\">'+s+'</td><td><div class=\"actions\"><button data-action=\"activate\" data-code=\"'+esc(d.code)+'\">Ativar</button><button data-action=\"list\" data-code=\"'+esc(d.code)+'\">Lista</button><button data-action=\"'+(d.blocked?'unblock':'block')+'\" data-code=\"'+esc(d.code)+'\">'+(d.blocked?'Liberar':'Bloquear')+'</button></div></td></tr>'}).join('')||'<tr><td colspan=\"6\" class=\"empty\">Nenhum dispositivo encontrado.</td></tr>')+'</tbody></table></div>'}\nfunction filtered(){let q=query.trim().toLowerCase(),compact=q.replace(/:/g,'');return (trash?allDevices.filter(d=>d.archived):devices).filter(d=>(trash||filter==='Todas'||filter==='A vencer'&&near(d)||status(d)===filter)&&(!groupFilter||(groupFilter==='owner'?d.group_id==null:String(d.group_id)===groupFilter))&&(!categoryFilter||d.category===categoryFilter)&&(!q||[d.code,d.mac,d.name,d.reseller,d.contact].join(' ').toLowerCase().includes(q)||String(d.mac||'').replace(/:/g,'').toLowerCase().includes(compact)))}\nfunction groupOptions(value){return '<option value=\"\">Todas as revendas</option><option value=\"owner\" '+(value==='owner'?'selected':'')+'>WhoVision (eu)</option>'+groups.map(g=>'<option value=\"'+g.id+'\" '+(String(g.id)===value?'selected':'')+'>'+esc(g.name)+'</option>').join('')}\nfunction categoryLabel(c){return ({annual:'Anual',monthly:'Mensal',trial:'Teste gratuito',unclassified:'Sem plano definido'})[c]||'Sem categoria'}\nfunction clientRows(){let ds=filtered(),pages=Math.max(1,Math.ceil(ds.length/50));clientPage=Math.min(clientPage,pages-1);let rows=ds.slice(clientPage*50,clientPage*50+50);return '<div class=\"clientRows\">'+(rows.map(d=>{let s=status(d),color=s==='Ativa'?(near(d)?'amber':'green'):s==='Vencida'||s==='Bloqueada'?'danger':'amber';return '<div class=\"clientRow '+(d.archived?'':s==='Ativa'?(near(d)?'soon':'live'):s==='Vencida'?'expired':'')+'\">'+(selectMode?'<label><input type=\"checkbox\" data-mark=\"'+esc(d.code)+'\" aria-label=\"Selecionar '+esc(d.name||d.code)+'\" '+(marked.has(d.code)?'checked':'')+'></label>':'')+'<button class=\"clientIdentity\" data-action=\"detail\" data-code=\"'+esc(d.code)+'\"><strong>'+esc(d.name||'Sem nome')+'</strong><small>'+esc(d.mac||d.code)+' · '+esc(d.reseller)+' · '+categoryLabel(d.category)+'</small></button><span class=\"clientStatus '+color+'\">● '+esc(d.archived?'Na lixeira':s==='Ativa'?'Ativo até '+date(d.expires):s)+'</span><button class=\"clientArrow\" data-action=\"detail\" data-code=\"'+esc(d.code)+'\" aria-label=\"Detalhes\">›</button></div>'}).join('')||'<div class=\"empty\">Nenhum cliente encontrado.</div>')+'</div><div class=\"clientPagination\"><button data-client-page=\"-1\" '+(clientPage===0?'disabled':'')+'>Anterior</button><small>'+ds.length+' clientes · '+(clientPage+1)+' / '+pages+'</small><button data-client-page=\"1\" '+(clientPage+1>=pages?'disabled':'')+'>Próxima</button></div>'}\nfunction drawClients(){if($('rows'))$('rows').innerHTML=clientRows();if($('selectedCount'))$('selectedCount').textContent=marked.size+' selecionados'}\nasync function clientChange(data){if(busy)return;busy=true;try{let result=await api('clients',data);marked.clear();selectMode=false;await load();tell(result.changed!==undefined?result.changed+' cliente(s) atualizado(s).':'Cliente salvo.')}catch(e){tell(e.message)}finally{busy=false}}\nfunction clientDetail(){const d=allDevices.find(x=>x.code===selected);if(!d)return note('Cliente não encontrado.');let group=d.group_id==null?'owner':String(d.group_id);return '<button data-action=\"backClients\">← Clientes</button>'+heading(d.name||'Cliente',d.mac||d.code)+card('Cadastro do cliente','<form id=\"clientEdit\"><label>Nome</label><input id=\"editName\" maxlength=\"100\" required value=\"'+esc(d.name)+'\"><label>Revenda / grupo</label><select id=\"editGroup\" '+(account.role==='reseller'?'disabled':'')+'>'+groupOptions(group).replace('<option value=\"\">Todas as revendas</option>','')+'</select><label>Categoria</label><select id=\"editCategory\" '+(account.role==='reseller'?'disabled':'')+'>'+(d.category==='trial'?['trial']:['unclassified','annual','monthly']).map(c=>'<option value=\"'+c+'\" '+(c===d.category?'selected':'')+'>'+categoryLabel(c)+'</option>').join('')+'</select><label>Contato (opcional)</label><input id=\"editContact\" maxlength=\"100\" value=\"'+esc(d.contact)+'\"><label>Observações</label><textarea id=\"editNotes\" maxlength=\"1000\">'+esc(d.notes)+'</textarea><button class=\"primary full\">Salvar cadastro</button></form>')+card('Licença e listas','<p>'+esc(d.archived?'Na lixeira':status(d))+' · Validade: '+date(d.expires)+'</p><div class=\"row\">'+(d.archived?(d.category==='monthly'&&account.role!=='admin'?'<p>Solicite a restauração ao administrador.</p>':'<button data-action=\"restoreOne\" data-code=\"'+esc(d.code)+'\">Restaurar cliente</button>'):(account.role==='admin'?'<button data-action=\"activate\" data-code=\"'+esc(d.code)+'\">Ativar / renovar anual</button><button data-action=\"list\" data-code=\"'+esc(d.code)+'\">Gerenciar listas</button><button data-action=\"'+(d.blocked?'unblock':'block')+'\" data-code=\"'+esc(d.code)+'\">'+(d.blocked?'Liberar':'Bloquear')+'</button>':(!d.blocked&&account.annual_enabled?'<a href=\"/admin/credits?code='+esc(d.code)+'#license\">Ativar / renovar (1 crédito)</a>':'')+'<button data-action=\"list\" data-code=\"'+esc(d.code)+'\">Gerenciar listas</button><button data-action=\"'+(d.blocked?'unblock':'block')+'\" data-code=\"'+esc(d.code)+'\">'+(d.blocked?'Liberar':'Bloquear')+'</button>')+'<button class=\"danger\" data-action=\"archiveOne\" data-code=\"'+esc(d.code)+'\">Mover para lixeira</button>')+'</div>'+(!d.archived&&!d.blocked&&!d.expires&&d.category==='unclassified'&&(account.role==='admin'||account.annual_enabled||account.monthly_enabled)?'<p><button data-action=\"trial\" data-code=\"'+esc(d.code)+'\">Liberar teste gratuito (7 dias)</button></p>':'')+(!d.archived&&!d.blocked&&(account.role==='admin'||account.monthly_enabled)?'<p><button data-action=\"monthly\" data-code=\"'+esc(d.code)+'\">Ativar / renovar mensal (30 dias)</button></p>':'')+(!d.archived&&!d.blocked&&d.expires>Date.now()/1000&&(!d.has_catalog||d.provider_login)?'<p><button data-action=\"providerLogin\" data-code=\"'+esc(d.code)+'\">'+(d.provider_login?'Revogar conexão por provedor':'Autorizar conexão por provedor')+'</button></p><p>Permite somente a primeira lista, sem alterar a validade.</p>':'')+'<p>Os catálogos não são excluídos pela lixeira.</p>')}\nfunction render(){renderNav();let h='',active=devices.filter(d=>status(d)==='Ativa').length,exp=devices.filter(d=>status(d)==='Vencida').length,pending=devices.filter(d=>status(d)==='Pendente').length,soon=devices.filter(near).length,blocked=devices.filter(d=>d.blocked).length,percent=devices.length?Math.round(100*active/devices.length):0;\nif(current==='home'){h=heading('Início','Visão geral dos dispositivos cadastrados no WhoVision.')+'<section class=\"card hero\"><small>TVs com licença ativa</small><div class=\"huge\">'+active+'</div><div class=\"row\"><small>de '+devices.length+' TVs cadastradas</small><span class=\"spacer\"></span><small class=\"green\">'+percent+'% ativas</small></div><div class=\"bar\"><i style=\"width:'+percent+'%\"></i></div><div class=\"grid\">'+stat('Ativas',active,'Licença válida','green')+stat('Em teste',devices.filter(d=>d.category==='trial'&&status(d)==='Ativa').length,'7 dias')+stat('Vencem em 7 dias',soon,'Próximas renovações','amber')+stat('Vencidas',exp,'Fora da validade','danger')+'</div></section>'+card('Precisa de você','<div class=\"grid\">'+stat('Pendentes',pending,'Aguardam ativação')+stat('Bloqueadas',blocked,'Acesso suspenso','danger')+stat('Sem catálogo',devices.filter(d=>!d.has_catalog).length,'Listas não vinculadas')+'</div>')+ '<div class=\"grid two\">'+stat('Acessos recentes',devices.filter(seen).length,'Consulta nos últimos 10 min')+stat('Itens M3U indexados',devices.reduce((n,d)=>n+d.count,0),'Xtream sob demanda: '+devices.reduce((n,d)=>n+(d.direct_lists||0),0)+' listas')+'</div>'+card('Dispositivos recentes',table(devices.slice(0,8)));}\nif(current==='clients'){let ds=trash?allDevices.filter(d=>d.archived):devices;h='<div class=\"clientHead\"><div><h1>'+(trash?'Lixeira':'Clientes')+'</h1><p>'+ds.length+' TVs</p></div><details class=\"clientMenu\"><summary>Mais ⋯</summary><div class=\"clientMenuPanel\"><button id=\"export\">Baixar planilha</button><button id=\"toggleTrash\">'+(trash?'Voltar aos clientes':'Lixeira '+allDevices.filter(d=>d.archived).length)+'</button>'+(!trash?'<button id=\"archiveExpired\" class=\"danger\">Mover vencidas à lixeira</button>':'')+'</div></details></div>'+(!trash?'<div class=\"tabs\">'+['Todas','Ativa','A vencer','Vencida','Pendente','Bloqueada'].map(x=>'<button data-filter=\"'+x+'\" class=\"'+(x===filter?'on':'')+'\">'+x+' '+(x==='Todas'?devices.length:x==='A vencer'?soon:devices.filter(d=>status(d)===x).length)+'</button>').join('')+'</div><div class=\"tabs\">'+[['','Todas categorias'],['annual','Anuais'],['monthly','Mensais'],['trial','Em teste'],['unclassified','Sem categoria']].map(a=>'<button data-category=\"'+a[0]+'\" class=\"'+(a[0]===categoryFilter?'on':'')+'\">'+a[1]+' '+devices.filter(d=>!a[0]||d.category===a[0]).length+'</button>').join('')+'</div>':'')+'<div class=\"clientFilters\"><input id=\"search\" placeholder=\"Buscar por MAC, nome ou revenda\" value=\"'+esc(query)+'\"><select id=\"groupFilter\">'+groupOptions(groupFilter)+'</select><button id=\"doSearch\">Buscar</button><button id=\"selectClients\">'+(selectMode?'Cancelar seleção':'Selecionar')+'</button></div>'+(selectMode?'<div class=\"clientSelectBar\"><label><input type=\"checkbox\" id=\"markAll\"> Selecionar página</label><small id=\"selectedCount\">'+marked.size+' selecionados</small><button id=\"bulkAction\" class=\"'+(trash?'':'danger')+'\">'+(trash?'Restaurar selecionados':'Mover selecionados à lixeira')+'</button></div>':'')+(!trash&&account.role==='reseller'?card('Cadastrar nova TV','<form id=\"claimForm\"><p>Peça ao cliente o MAC e o código de vínculo exibidos no WhoVision. Cadastrar não consome créditos.</p><label for=\"claimMac\">MAC / código da TV</label><input id=\"claimMac\" required maxlength=\"17\" autocomplete=\"off\"><label for=\"claimPin\">Código de vínculo (8 dígitos)</label><input id=\"claimPin\" required inputmode=\"numeric\" maxlength=\"8\" pattern=\"[0-9]{8}\" autocomplete=\"off\"><label for=\"claimName\">Nome do cliente</label><input id=\"claimName\" required maxlength=\"100\"><label for=\"claimContact\">WhatsApp ou contato (opcional)</label><input id=\"claimContact\" maxlength=\"100\"><button class=\"primary full\">Cadastrar cliente</button></form>'):'')+'<section id=\"rows\">'+clientRows()+'</section>';}\nif(current==='clientDetail')h=clientDetail();\nif(current==='activation'){h=heading('Ativação anual','Ative ou renove uma licença anual de 365 dias.')+note('Abra o WhoVision na TV ou no player para gerar o código. A ativação é exclusiva do painel.')+'<section class=\"card sectionform\"><h2>Ativar dispositivo</h2><form id=\"activateForm\">'+pick('activationCode')+'<label for=\"customer\">Nome do cliente</label><input id=\"customer\" required maxlength=\"100\" value=\"'+esc((devices.find(d=>d.code===selected)||{}).name||'')+'\"><label for=\"days\">Validade da licença anual</label><input id=\"days\" type=\"number\" value=\"365\" readonly><p>O administrador possui créditos anuais ilimitados. Para ativação mensal, use a opção Ativação mensal.</p><button class=\"primary full\">Ativar / renovar</button></form></section><div class=\"tv\"><div class=\"brand\">Who<b>Vision</b></div><small>Identificação da TV</small><strong>'+esc(selected||'— — — —')+'</strong></div>';}\nif(current==='lists'){h=heading('Listas M3U e Xtream','Adicione e gerencie várias listas autorizadas por dispositivo. Nenhum crédito será consumido.')+(account.role==='reseller'?note('Use endereços dos DNS habilitados da sua revenda. Configure-os no menu Provedor e DNS.'): '')+'<section class=\"card sectionform\"><h2>Vincular lista</h2><form id=\"playlistForm\">'+pick('listCode')+'<label for=\"listName\">Nome da nova lista</label><input id=\"listName\" required maxlength=\"80\" placeholder=\"Ex.: Principal, Esportes, Reserva\"><label for=\"listUrl\">URL da lista (Xtream automático ou M3U convencional)</label><input id=\"listUrl\" type=\"url\" required maxlength=\"4000\" autocomplete=\"off\" placeholder=\"https://servidor.example/get.php?...\"><button class=\"primary full\">Importar e vincular à TV</button></form><section id=\"jobBox\" class=\"notice hidden\" role=\"status\"></section><button id=\"jobRefresh\" class=\"full\" type=\"button\">Consultar importação</button><div id=\"playlistRows\"></div><p style=\"margin-top:14px\">A lista permanece no banco de dados. Use somente conteúdo autorizado. A reprodução ocorre diretamente da origem, sem baixar cada vídeo.</p></section>';}\nif(current==='resellers')h=heading('Sub-revendas','Organização dos clientes por grupos de revenda.')+card('Rede de revendas','<p><a href=\"/admin/credits\">Abrir gerenciamento de sub-revendas e créditos</a></p>')+card('Cadastrar grupo','<form id=\"groupForm\"><label>Nome da revenda</label><input id=\"groupName\" required maxlength=\"80\"><button class=\"primary full\">Cadastrar grupo</button></form>')+card('Grupos cadastrados',groups.map(g=>'<div class=\"row\" style=\"padding:12px 0;border-bottom:1px solid var(--line)\"><strong style=\"flex:1\">'+esc(g.name)+'</strong><small>'+devices.filter(d=>d.group_id===g.id).length+' TVs</small><button data-account-edit=\"'+g.id+'\">'+(resellerAccounts.some(a=>a.group_id===g.id)?'Alterar acesso':'Criar acesso')+'</button>'+(resellerAccounts.some(a=>a.group_id===g.id)?'<button data-account-toggle=\"'+g.id+'\">'+(resellerAccounts.find(a=>a.group_id===g.id).enabled?'Suspender conta':'Reativar conta')+'</button>':'')+'<button data-group-edit=\"'+g.id+'\">Renomear</button><button data-group-view=\"'+g.id+'\">Clientes</button></div>').join('')||'<p>Nenhum grupo cadastrado.</p>')+note('Cada grupo pode ter uma conta própria. Revendedores administram os clientes atribuídos e utilizam créditos anuais. As revendas gerenciam as listas dos próprios clientes. DNS global e backup permanecem sob controle central.');\nif(current==='finance')h=heading('Financeiro','Créditos anuais e apuração mensal.')+card('Extratos','<p><a href=\"/admin/finance\">Consultar operações mensais por competência</a></p><p><a href=\"/admin/credits\">Consultar créditos anuais</a></p>');\nif(current==='dns')h=heading('Provedor e DNS','Cadastre os servidores em ordem de prioridade. Somente o administrador vincula listas e credenciais.')+'<div id=\"providerPanel\" class=\"card\">Carregando provedor...</div>';\nif(current==='settings')h=heading('Configurações','Identidade visual, futebol e segurança.')+card('Minha conta','<p>Login por e-mail e senha. O e-mail é cadastrado no primeiro acesso autorizado. A senha continua protegida pela configuração WV_ADMIN_PASSWORD do Railway.</p>')+card('Identidade visual','<div class=\"brand\">Who<b>Vision</b></div><p>Preto e roxo neon. Logomarca tipográfica provisória; envio de logomarca e temas ainda não conectados ao servidor.</p>')+card('Futebol','<p>Integração de calendário esportivo e mapeamento de emissoras pendentes.</p>')+(account.role==='admin'?card('Operação e segurança','<p><a href=\"/admin/diagnostics\">Diagnóstico operacional</a></p><p><a href=\"/admin/backup\">Backup seguro</a></p>'):'');\nif(current==='help')h=heading('Ajuda e links','Acesso ao player e configuração do Media Station X.')+card('Player web','<p><a href=\"/tv\" target=\"_blank\" rel=\"noopener\">Abrir WhoVision Player</a></p><p>O dispositivo recebe um código próprio. Não é possível cadastrar listas pelo player.</p>')+card('Media Station X','<p>Start Parameter: <strong>'+esc(location.host)+'</strong></p><p>Utilize HTTPS. Compatibilidade e reprodução real dependem de testes no aparelho.</p>')+card('Versão atual','<p>Painel de clientes, licenças, listas, revendas e financeiro conectado à API. A compatibilidade física e a homologação da versão candidata devem ser confirmadas separadamente.</p>');\n$('page').innerHTML=h;bindForms();if(current==='dns')loadProvider();}\nfunction bindForms(){if($('claimForm'))$('claimForm').onsubmit=e=>{e.preventDefault();clientChange({action:'claim',code:$('claimMac').value,pin:$('claimPin').value,name:$('claimName').value,contact:$('claimContact').value})};if($('search'))$('search').oninput=e=>{query=e.target.value;clientPage=0;marked.clear();drawClients()};\nif($('groupFilter'))$('groupFilter').onchange=e=>{groupFilter=e.target.value;clientPage=0;marked.clear();drawClients()};\nif($('doSearch'))$('doSearch').onclick=()=>{clientPage=0;drawClients()};\nif($('selectClients'))$('selectClients').onclick=()=>{selectMode=!selectMode;marked.clear();render()};\nif($('toggleTrash'))$('toggleTrash').onclick=()=>{trash=!trash;filter='Todas';categoryFilter='';groupFilter='';query='';clientPage=0;marked.clear();selectMode=false;render()};\nif($('archiveExpired'))$('archiveExpired').onclick=()=>{if(confirm('Mover clientes com licença vencida para a lixeira? Listas e licenças serão preservadas.'))clientChange({action:'archive_expired'})};\nif($('markAll'))$('markAll').onchange=e=>{filtered().slice(clientPage*50,clientPage*50+50).forEach(d=>{if(e.target.checked)marked.add(d.code);else marked.delete(d.code)});drawClients()};\nif($('bulkAction'))$('bulkAction').onclick=()=>{if(!marked.size)return tell('Selecione os clientes.');if(confirm((trash?'Restaurar ':'Mover à lixeira ')+marked.size+' cliente(s)?'))clientChange({action:trash?'restore':'archive',codes:[...marked]})};\nif($('rows'))$('rows').onchange=e=>{if(e.target.dataset.mark){if(e.target.checked)marked.add(e.target.dataset.mark);else marked.delete(e.target.dataset.mark);if($('selectedCount'))$('selectedCount').textContent=marked.size+' selecionados'}};\nif($('clientEdit'))$('clientEdit').onsubmit=e=>{e.preventDefault();clientChange({action:'edit',code:selected,name:$('editName').value,group_id:account.role==='reseller'?account.group_id:$('editGroup').value==='owner'?null:Number($('editGroup').value),category:$('editCategory').value,contact:$('editContact').value,notes:$('editNotes').value})};\nif($('groupForm'))$('groupForm').onsubmit=async e=>{e.preventDefault();try{await api('client-groups',{action:'add',name:$('groupName').value});await load();tell('Grupo cadastrado.')}catch(e){tell(e.message)}};\nif($('export'))$('export').onclick=exportCsv;\nif($('activationCode'))$('activationCode').onchange=e=>{selected=normalizeCode(e.target.value);var d=devices.find(d=>d.code===selected)||{};$('customer').value=d.name||''};\nif($('listCode')){$('listCode').onchange=e=>{selected=normalizeCode(e.target.value);watchJob(selected,'');loadPlaylists(selected)};$('jobRefresh').onclick=()=>watchJob(normalizeCode($('listCode').value),'');if(selected){watchJob(selected,'');loadPlaylists(selected)}}\nif($('activateForm'))$('activateForm').onsubmit=e=>{e.preventDefault();const code=normalizeCode($('activationCode').value);if(confirm('Ativar ou renovar por 365 dias?'))save({action:'activate',code,name:$('customer').value,category:'annual',days:365})};\nif($('playlistForm'))$('playlistForm').onsubmit=e=>{e.preventDefault();let code=normalizeCode($('listCode').value),url=$('listUrl').value.trim();if(url)addPlaylist(code,$('listName').value.trim(),url);else tell('Nesta versão V3, use a URL do catálogo. A importação por arquivo será integrada separadamente.')};\nif($('file'))$('file').onchange=async e=>{let f=e.target.files[0];if(!f)return;if(f.size>=20000000){tell('Arquivo muito grande (limite 20 MB).');return}try{$('m3u').value=await f.text()}catch(err){tell('Não foi possível ler o arquivo.')}}}\nfunction editResellerAccount(id,a){const overlay=document.createElement('dialog');overlay.style.cssText='width:min(440px,92vw);padding:24px;background:var(--panel);color:inherit;border:1px solid var(--line);border-radius:14px';overlay.innerHTML='<h2>Acesso da revenda</h2><form id=\"resellerAccessForm\"><label>E-mail</label><input type=\"email\" autocomplete=\"off\" name=\"email\" maxlength=\"254\" required value=\"'+esc(a?a.email:'')+'\"><label>Nova senha</label><input type=\"password\" autocomplete=\"new-password\" name=\"password\" minlength=\"12\" maxlength=\"256\" required><p>Mínimo de 12 caracteres. Compartilhe com o titular por canal seguro.</p><button class=\"primary full\">Salvar acesso</button><button type=\"button\" class=\"full\" id=\"cancelAccess\">Cancelar</button></form>';document.body.appendChild(overlay);overlay.addEventListener('close',()=>overlay.remove(),{once:true});overlay.querySelector('#cancelAccess').onclick=()=>overlay.close();overlay.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target,button=f.querySelector('button');button.disabled=true;try{await api('reseller-accounts',{action:'save',group_id:id,email:f.elements.email.value,password:f.elements.password.value});f.elements.password.value='';overlay.close();await load();tell('Acesso atualizado. Sessões antigas encerradas.')}catch(err){button.disabled=false;tell(err.message)}};overlay.showModal()}\nlet jobPoll=0;\nasync function loadPlaylists(code){if(!/^[A-F0-9]{10}$/.test(code)||!$('playlistRows'))return;try{const lists=await api('playlists',{code,action:'list'});if(!$('playlistRows')||normalizeCode($('listCode').value)!==code)return;const box=$('playlistRows');box.innerHTML='<h2>Listas vinculadas</h2>'+lists.map(p=>'<div class=\"notice\"><strong>'+esc(p.name)+'</strong><p>'+(p.mode==='xtream'?'Xtream · sob demanda':Number(p.count||0).toLocaleString('pt-BR')+' itens')+' · '+esc(({queued:'Na fila',running:'Processando',ready:'Disponível',failed:'Falha'})[p.state]||'Pendente')+(p.selected?' · Em uso':'')+'</p><button data-pl=\"refresh\" data-id=\"'+esc(p.id)+'\">Alterar URL</button> '+(p.id!==code?'<button data-pl=\"rename\" data-id=\"'+esc(p.id)+'\">Renomear</button> ':'')+'<button data-pl=\"remove\" data-id=\"'+esc(p.id)+'\">Remover</button> '+'<button data-pl=\"status\" data-id=\"'+esc(p.id)+'\">Progresso</button></div>').join('');box.onclick=async e=>{const b=e.target.closest('[data-pl]');if(!b)return;const p=lists.find(x=>x.id===b.dataset.id);if(!p)return;try{let action=b.dataset.pl;if(action==='status'){watchJob(code,'',p.id);return}let data={code,action,playlist:p.id};if(action==='refresh'){let u=prompt('Nova URL M3U autorizada');if(!u)return;data.url=u.trim()}if(action==='rename'){let name=prompt('Novo nome',p.name);if(!name)return;data.name=name.trim()}if(action==='remove'&&!confirm('Remover esta lista do dispositivo?'))return;const j=await api('playlists',data);if(action==='refresh')watchJob(code,j.id,p.id);await loadPlaylists(code)}catch(e){tell(e.message)}}}catch(e){tell(e.message)}}\nasync function addPlaylist(code,name,url){if(busy)return;busy=true;try{const j=await api('playlists',{code,action:'add',name,url});selected=code;if($('listUrl'))$('listUrl').value='';if($('listName'))$('listName').value='';tell('Nova lista adicionada à fila.');watchJob(code,j.id,j.playlist);loadPlaylists(code)}catch(e){tell(e.message)}finally{busy=false}}\nasync function queueCatalog(code,url){if(busy)return;busy=true;try{const j=await api('catalog/import',{code,url});selected=code;if($('listUrl'))$('listUrl').value='';tell('Importação recebida. Você pode sair desta página.');watchJob(code,j.id)}catch(e){tell(e.message)}finally{busy=false}}\nasync function watchJob(code,id,playlist){const run=++jobPoll;if(!/^[A-F0-9]{10}$/.test(code))return;try{const j=await api('catalog/status',{code,id,playlist});if(run!==jobPoll||!$('jobBox')||normalizeCode($('listCode').value)!==code)return;const box=$('jobBox');box.classList.toggle('hidden',j.state==='none');box.textContent=j.state==='ready'&&j.message.startsWith('Xtream conectado')?'Xtream conectado · catálogo sob demanda':({queued:'Na fila',running:'Validando origem / importando',ready:'Catálogo importado',failed:'Importação não concluída'}[j.state]||'Sem importação')+' · '+Number(j.count||0).toLocaleString('pt-BR')+' itens'+(j.message?' · '+j.message:'');if(j.state==='queued'||j.state==='running')setTimeout(()=>{if(run===jobPoll&&$('jobBox'))watchJob(code,j.id,playlist)},2500);if(j.state==='ready'){await load(false);loadPlaylists(code)}}catch(e){if(run===jobPoll&&$('jobBox'))tell(e.message)}}\nasync function loadProvider(){try{const p=await api('provider');if(current!=='dns'||!$('providerPanel'))return;const box=$('providerPanel');box.innerHTML='<h2>Servidores (DNS)</h2><p><a href=\"/admin/reseller-provider?group_id=0\">Gerenciar e testar DNS</a></p><p>'+p.servers.length+' de 20 · ordem de tentativa</p><div class=\"tablewrap\"><table><thead><tr><th>#</th><th>DNS</th><th>Situação</th><th>Ações</th></tr></thead><tbody>'+p.servers.map((d,i)=>'<tr><td>'+(i+1)+'</td><td>'+esc(d.url)+'<br><small>'+esc(d.label)+'</small></td><td class=\"'+(d.enabled?'green':'amber')+'\">'+(d.enabled?'Habilitado':'Pausado')+'</td><td><div class=\"actions\"><button data-dns=\"up\" data-id=\"'+d.id+'\">↑</button><button data-dns=\"down\" data-id=\"'+d.id+'\">↓</button><button data-dns=\"edit\" data-id=\"'+d.id+'\">Editar</button><button data-dns=\"toggle\" data-id=\"'+d.id+'\">'+(d.enabled?'Pausar':'Habilitar')+'</button><button data-dns=\"remove\" data-id=\"'+d.id+'\">Remover</button></div></td></tr>').join('')+'</tbody></table></div><form id=\"dnsAdd\"><label>Novo DNS</label><input id=\"dnsUrl\" type=\"url\" required placeholder=\"http://servidor.example:8080\"><label>Apelido (opcional)</label><input id=\"dnsLabel\" maxlength=\"80\" placeholder=\"Principal\"><button class=\"primary full\">+ Adicionar DNS</button></form><section class=\"card\"><h2>Identificação do provedor</h2><p>Nome do provedor: <strong>'+esc(p.alias)+'</strong></p><p>Código do provedor: <strong style=\"font-size:24px\">'+esc(p.code)+'</strong></p><form id=\"aliasForm\"><label>Trocar nome do provedor</label><input id=\"providerAlias\" required pattern=\"[a-zA-Z0-9]{3,20}\" value=\"'+esc(p.alias)+'\"><button class=\"primary full\">Salvar nome</button></form><p>O código é exclusivo deste painel. A licença da TV continua independente.</p></section>';async function change(data){try{await api('provider',data);await loadProvider();tell('Configuração salva.')}catch(e){tell(e.message)}}$('dnsAdd').onsubmit=e=>{e.preventDefault();change({action:'add',url:$('dnsUrl').value.trim(),label:$('dnsLabel').value.trim()})};$('aliasForm').onsubmit=e=>{e.preventDefault();change({action:'alias',alias:$('providerAlias').value.trim()})};box.onclick=e=>{const b=e.target.closest('[data-dns]');if(!b)return;const id=Number(b.dataset.id),a=b.dataset.dns,d=p.servers.find(x=>x.id===id);if(a==='up'||a==='down')change({action:'move',id,direction:a});else if(a==='edit'){const url=prompt('DNS',d.url);if(url===null)return;const label=prompt('Apelido',d.label);if(label===null)return;change({action:'edit',id,url:url.trim(),label})}else if(a==='remove'){if(confirm('Remover DNS das próximas seleções? As listas existentes não serão migradas.'))change({action:a,id})}else change({action:a,id})}}catch(e){tell(e.message)}}\nasync function save(data){if(busy)return;busy=true;const buttons=Array.from($('page').querySelectorAll('button'));buttons.forEach(b=>b.disabled=true);tell(data.action==='playlist'?'Importando catálogo. Não feche esta página.':'Salvando…');try{await api('update',data);selected=data.code;await load();tell('Alteração salva com sucesso.')}catch(e){tell(e.message)}finally{busy=false;buttons.forEach(b=>b.disabled=false)}}\nfunction exportCsv(){let q=v=>'\"'+String(v).replace(/^[=+\\-@]/,\"'$&\").replace(/\"/g,'\"\"')+'\"';let s='MAC;Cliente;Revenda;Categoria;Situação;Validade;Itens M3U;Listas Xtream\\n'+filtered().map(d=>[d.mac||d.code,d.name,d.reseller,categoryLabel(d.category),d.archived?'Lixeira':status(d),date(d.expires),d.count,d.direct_lists||0].map(q).join(';')).join('\\n');let a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\\ufeff'+s],{type:'text/csv;charset=utf-8'}));a.download='whovision-clientes.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}\n$('nav').onclick=e=>{let b=e.target.closest('[data-page]');if(b)go(b.dataset.page)};\n$('page').onclick=async e=>{let b=e.target.closest('button');if(!b)return;if(b.dataset.filter){filter=b.dataset.filter;clientPage=0;marked.clear();render();return}if(b.hasAttribute('data-category')){categoryFilter=b.dataset.category;clientPage=0;marked.clear();render();return}if(b.dataset.clientPage){clientPage+=Number(b.dataset.clientPage);drawClients();return}if(b.dataset.groupView){groupFilter=b.dataset.groupView;trash=false;filter='Todas';categoryFilter='';query='';clientPage=0;go('clients');return}if(b.dataset.accountEdit){let id=Number(b.dataset.accountEdit),a=resellerAccounts.find(x=>x.group_id===id);editResellerAccount(id,a);return}if(b.dataset.accountToggle){let id=Number(b.dataset.accountToggle),a=resellerAccounts.find(x=>x.group_id===id);if(!confirm(a.enabled?'Suspender acesso desta revenda?':'Reativar acesso?'))return;try{await api('reseller-accounts',{action:a.enabled?'disable':'enable',group_id:id});await load()}catch(err){tell(err.message)}return}if(b.dataset.groupEdit){let g=groups.find(x=>String(x.id)===b.dataset.groupEdit),name=prompt('Nome do grupo',g.name);if(name)try{await api('client-groups',{action:'rename',id:g.id,name});await load()}catch(err){tell(err.message)}return}if(b.dataset.action){let a=b.dataset.action,c=b.dataset.code;if(a==='detail')go('clientDetail',c);else if(a==='backClients')go('clients');else if(a==='activate')go('activation',c);else if(a==='list')go('lists',c);else if(a==='monthly')go('monthly',c);else if(a==='trial')go('trial',c);else if(a==='providerLogin'){const d=allDevices.find(x=>x.code===c);if(!d||!confirm(d.provider_login?'Revogar autorização?':'Autorizar o cliente a conectar a primeira lista?'))return;try{await api('provider-login',{code:c,action:d.provider_login?'disable':'enable'});await load();tell('Autorização atualizada.')}catch(e){tell(e.message)}}else if(a==='archiveOne'||a==='restoreOne'){if(confirm(a==='archiveOne'?'Mover para lixeira, preservando o catálogo?':'Restaurar cliente?'))clientChange({action:a==='archiveOne'?'archive':'restore',codes:[c]})}else if(confirm((a==='block'?'Bloquear':'Liberar')+' este dispositivo?')){if(account.role==='reseller')clientChange({action:a,code:c});else save({action:a,code:c})}}};\n$('bottomNav').onclick=e=>{let b=e.target.closest('[data-page]');if(!b)return;if(b.dataset.page==='more'){$('side').classList.add('open');$('overlay').classList.add('open')}else go(b.dataset.page,['activation','monthly'].includes(b.dataset.page)?'':undefined)};\n$('menu').onclick=()=>{$('side').classList.toggle('open');$('overlay').classList.toggle('open')};$('overlay').onclick=closeMenu;$('quick').onclick=()=>go('activation','');$('refresh').onclick=()=>load().catch(e=>tell(e.message));\n$('loginForm').onsubmit=async e=>{e.preventDefault();try{await api('login',{email:$('email').value.trim(),password:$('password').value});$('password').value='';$('loginMsg').textContent='';await load()}catch(err){$('loginMsg').textContent=err.message}};\n$('logout').onclick=async()=>{try{await api('logout',{});devices=[];showLogin()}catch(e){tell(e.message)}};\nload().catch(()=>showLogin());\n</script></body></html>"

# Player responsivo, preserva o token e a API existentes.
ASSETS['tv.html'] = "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>WhoVision</title><style>\n:root{color-scheme:dark;--bg:#09080e;--panel:#181321;--muted:#aaa2b7;--purple:#b87aff;--gradient:linear-gradient(115deg,#7424dc,#c43de6)}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f8f6ff;font:15px Arial,sans-serif}button,input,select{font:inherit;color:inherit}button{cursor:pointer;border:1px solid #352b44;border-radius:10px;background:#201a2a;padding:12px 16px}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #ce9aff;outline-offset:2px}button.primary,.nav.active{background:var(--gradient);border-color:transparent;font-weight:bold}a{color:var(--purple)}.hidden{display:none!important}.brand{font-size:30px;font-weight:900;font-style:italic;letter-spacing:-1.5px;white-space:nowrap}.brand b{color:#b879ff}.side{position:fixed;inset:0 auto 0 0;width:190px;background:#100c17;border-right:1px solid #2b2039;padding:25px 13px;z-index:5}.side .brand{font-size:26px;margin-bottom:28px}.nav{width:100%;display:flex;gap:11px;align-items:center;text-align:left;border:0;background:transparent;margin-bottom:7px;color:#ded8e8}.nav.active{color:white}.nav span{font-size:20px;width:23px;text-align:center}.stage{margin-left:190px;min-height:100vh}.top{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:15px 3vw;position:sticky;top:0;background:#0d0a14f5;z-index:3;border-bottom:1px solid #21192e}.top .brand{display:none}.search{min-width:0;width:min(340px,55vw);background:#191421;border:1px solid #3c304c;border-radius:9px;padding:11px}.main{padding:22px 3vw 40px}.caption,.muted{color:var(--muted);line-height:1.5}.hero{min-height:260px;padding:28px 32px;display:flex;align-items:end;border:1px solid #493265;border-radius:16px;background:radial-gradient(ellipse at 90% 10%,#582683,#1c102e 45%,#100c17 78%);background-size:cover;background-position:center;position:relative;overflow:hidden}.heroContent{position:relative;max-width:100%}.hero h1{font-size:clamp(28px,4.4vw,58px);margin:8px 0 12px;overflow-wrap:anywhere}.heroTag{font-size:11px;letter-spacing:1px;color:#e5c5ff;font-weight:bold}.heroActions{display:flex;gap:10px;flex-wrap:wrap;margin-top:20px}.dots{display:flex;gap:6px;margin-top:14px}.dots button{width:12px;height:12px;padding:0;border-radius:50%;background:#5b4c69}.dots button.active{background:#d798ff}.section{margin-top:25px}.section h2{font-size:21px;margin:0 0 13px}.rail{display:grid;grid-auto-flow:column;grid-auto-columns:clamp(125px,13vw,190px);gap:12px;overflow:auto;padding:4px 3px 12px;scrollbar-color:#5e3d80 transparent}.tile{display:flex;flex-direction:column;text-align:left;padding:0;overflow:hidden;border:1px solid #322840;background:#171220;border-radius:12px;min-width:0;position:relative}.tile:focus-visible{outline-offset:-2px}.poster{width:100%;aspect-ratio:2/3;display:grid;place-content:center;background:linear-gradient(145deg,#392052,#141020);color:#c09bdf;font-size:42px;overflow:hidden;position:relative}.poster.live{aspect-ratio:16/9;font-size:28px}.poster img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.poster.live img{object-fit:contain;padding:12px}.tile .name{padding:10px;font-weight:bold;line-height:1.3;min-height:54px;overflow-wrap:anywhere;font-size:13px}.rank{position:absolute;top:8px;left:8px;background:#100919dd;border-radius:6px;padding:4px 7px;font-weight:bold;z-index:1}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:13px}.livegrid{grid-template-columns:repeat(auto-fill,minmax(190px,1fr))}.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:15px 0}.toolbar select{max-width:100%;min-width:160px;background:#20192b;border:1px solid #3d304b;border-radius:8px;padding:12px}.center{max-width:680px;margin:8vh auto;text-align:center;padding:30px;border:1px solid #352644;background:radial-gradient(ellipse at top,#301947,#121019 65%);border-radius:18px}.center h1{font-size:28px}.code{font-size:clamp(26px,6vw,55px);letter-spacing:3px;font-weight:bold;margin:25px 0;color:#e2c6ff;overflow-wrap:anywhere}.empty{padding:30px 0;color:var(--muted)}.player{background:#050406;padding:16px;border-radius:12px}.player video{width:100%;max-height:68vh;background:black}.playerbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}.playerbar h2{flex:1;font-size:18px}.dialog{position:fixed;inset:0;background:#050308d9;display:grid;place-items:center;padding:20px;z-index:20}.dialog article{background:#1a1424;border:1px solid #6b4492;border-radius:14px;padding:24px;width:min(520px,100%)}.dialog h2{overflow-wrap:anywhere}.mobileNav{display:none}#loadMore{margin:20px auto;display:block}\n@media(max-width:720px) and (orientation:portrait){.side{display:none}.stage{margin:0}.top{padding:13px 14px}.top .brand{display:block;font-size:25px}.top #device{display:none}.search{width:42%}.main{padding:15px 14px 86px}.hero{min-height:340px;padding:20px;align-items:end}.rail{grid-auto-columns:31%;gap:9px}.grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.livegrid{grid-template-columns:repeat(2,minmax(0,1fr))}.tile .name{font-size:12px;padding:8px}.mobileNav{display:flex;position:fixed;bottom:0;left:0;right:0;background:#130e1c;border-top:1px solid #30213e;z-index:6;justify-content:space-around;padding:5px 2px max(5px,env(safe-area-inset-bottom))}.mobileNav .nav{flex:1;width:auto;flex-direction:column;gap:3px;margin:0;padding:8px 3px;font-size:11px;text-align:center;border-radius:8px}.mobileNav .nav span{font-size:19px}.center{margin:5vh auto;padding:20px}.toolbar select{width:100%}.section h2{font-size:19px}}\n@media(max-height:450px) and (orientation:landscape){.side{width:145px;padding:10px}.side .brand{font-size:21px;margin-bottom:8px}.nav{padding:6px 8px;margin-bottom:2px;font-size:13px}.stage{margin-left:145px}.hero{min-height:200px;padding:18px}.main{padding:12px 20px}.top{padding:8px 20px}.rail{grid-auto-columns:110px}.grid{grid-template-columns:repeat(auto-fill,minmax(105px,1fr))}}\n@media(max-width:720px) and (orientation:portrait){.mobileNav{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:2px;padding:5px 3px max(5px,env(safe-area-inset-bottom))}.mobileNav .nav{width:100%;min-width:0;align-items:center;justify-content:center;padding:7px 1px;gap:5px;min-height:51px}.mobileNav .nav span:first-child{font-size:19px;line-height:23px}.mobileNav .nav span:last-child{font-size:clamp(9px,2.55vw,12px);line-height:14px;white-space:nowrap}.main{padding-bottom:92px}.top{gap:8px}.top .brand{font-size:clamp(19px,5.4vw,25px)}.top .search{flex:1;width:0}.top #refresh{padding:10px 12px}.empty{padding:12px 0}.emptyCard{padding:20px;border:1px solid #38274d;border-radius:14px;background:#15101f;margin-top:20px}.emptyCard h2{font-size:18px;margin:0 0 9px}.emptyCard .caption{margin:0 0 12px}}\nbody.entry-mode{background:radial-gradient(ellipse at 0 0,#35104e,transparent 46%),radial-gradient(ellipse at 100% 100%,#270f45,transparent 45%),#0a0711}body.entry-mode .side,body.entry-mode .top,body.entry-mode .mobileNav{display:none}body.entry-mode .stage{margin:0}body.entry-mode .main{padding:0}.entry{max-width:1440px;margin:auto;padding:clamp(18px,3vw,48px);min-height:100vh;display:flex;flex-direction:column;justify-content:center}.entryBrand{text-align:center;margin-bottom:clamp(18px,3vw,40px)}.entryBrand .brand{font-size:clamp(30px,5vw,62px);letter-spacing:-2px}.entryBrand small{display:block;letter-spacing:4px;color:#c5acd9;font-size:11px;margin-top:5px}.entryGrid{display:grid;grid-template-columns:1fr 1fr;gap:clamp(16px,3vw,38px)}.entryCard{padding:clamp(18px,2.7vw,36px);background:linear-gradient(145deg,#21142e,#120d1c 65%);border:1px solid #604080;border-radius:20px;box-shadow:0 12px 40px #0005;min-width:0}.entryTag{font-size:12px;letter-spacing:2px;color:#d4a2ff;font-weight:bold}.entryCard h1{font-size:clamp(24px,3.5vw,44px);margin:10px 0;line-height:1.1}.entryCard p{line-height:1.5}.entryField{display:block;margin:14px 0}.entryField span{display:block;font-size:11px;font-weight:bold;letter-spacing:1px;color:#dfc9f2;margin-bottom:7px}.entryField input{width:100%;min-width:0;background:#251c35;border:1px solid #503d69;color:#fff;border-radius:11px;padding:clamp(10px,1.3vw,17px);font-size:clamp(14px,1.6vw,20px)}.entryField input:focus{outline:2px solid #c082ff;box-shadow:0 0 16px #9749e657}.entrySubmit{width:100%;font-size:clamp(15px,1.8vw,21px);padding:14px;margin-top:4px;background:linear-gradient(110deg,#7925dc,#b83be9)!important}.macPanel{border:1px solid #8e55ce;border-radius:14px;padding:clamp(14px,2vw,26px);background:linear-gradient(120deg,#251634,#1a1127);margin:20px 0}.macPanel small{letter-spacing:2px;color:#cfb5e6}.macValue{font-size:clamp(21px,3vw,38px);font-weight:900;letter-spacing:1px;white-space:nowrap;margin:10px 0 0}.entryState{display:flex;gap:9px;align-items:center;line-height:1.4;color:#d7c5e6}.entryState:before{content:'';width:9px;height:9px;border-radius:50%;background:#ba80ff;flex-shrink:0}.entrySteps{list-style:none;padding:0;margin:18px 0;color:#eee3f5}.entrySteps li{display:flex;gap:10px;align-items:center;margin:13px 0}.entrySteps b{border:1px solid #9251dd;color:#e2c8ff;width:28px;height:28px;display:grid;place-items:center;border-radius:50%;flex-shrink:0}.entryFooter{text-align:center;color:#9d8cae;font-size:12px;margin-top:25px}.entryNotice{min-height:1.3em;color:#d5b1fa;font-size:13px;overflow-wrap:anywhere}\n@media(max-width:720px) and (orientation:portrait){.entry{padding:22px 15px}.entryGrid{grid-template-columns:1fr;gap:14px}.entryCard{padding:20px;border-radius:16px}.macValue{font-size:clamp(22px,6.7vw,34px)}}@media(max-height:500px) and (orientation:landscape){.entry{padding:12px 22px}.entryBrand{margin-bottom:8px}.entryBrand .brand{font-size:30px}.entryCard{padding:14px}.entryCard h1{font-size:23px}.entryField{margin:7px 0}.entryField input{padding:7px}.entrySubmit{padding:9px}.macPanel{margin:10px 0;padding:10px}.entrySteps li{margin:6px 0;font-size:12px}.entrySteps{margin:8px 0}}.homeHeader h1{font-size:clamp(24px,3vw,42px);margin:5px 0}.homeHeader p{margin:0 0 16px}.homeShortcuts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:18px}.homeShortcut{display:flex;align-items:center;gap:11px;min-width:0;text-align:left;padding:14px;background:linear-gradient(135deg,#261b38,#171220);border:1px solid #49345f}.shortcutIcon{font-size:23px;color:#cd9bff}.homeHero{min-height:clamp(220px,33vw,390px)}.sectionHead{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px}.sectionHead h2{margin:0}.seeAll{background:transparent;border-color:transparent;color:#c9a2f6;font-size:13px;white-space:nowrap;padding:8px}.homeSource{font-size:12px;margin:0}.channelRail{grid-auto-columns:clamp(160px,19vw,250px)}@media(max-width:720px) and (orientation:portrait){.homeShortcuts{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.homeShortcut{padding:10px}.homeHero{min-height:270px}.channelRail{grid-auto-columns:46%}}@media(max-height:450px) and (orientation:landscape){.homeHero{min-height:190px}.homeShortcut{padding:8px}.homeHeader h1{font-size:24px}.homeHeader p{margin-bottom:8px}.homeShortcuts{margin-bottom:10px}.channelRail{grid-auto-columns:145px}}#topNav{display:none}.liveCinema{display:grid;grid-template-columns:minmax(150px,20%) minmax(190px,31%) minmax(0,1fr);gap:18px;min-height:65vh}.liveCinema h2{font-size:18px;margin:0 0 12px;overflow-wrap:anywhere}.liveCategories,.liveChannels,.livePreview{min-width:0}.liveScroll{display:flex;flex-direction:column;gap:5px;max-height:calc(100vh - 150px);overflow-y:auto;padding:3px}.categoryButton,.channelButton{display:flex;align-items:center;gap:10px;text-align:left;min-width:0;border-radius:6px;background:#15131b;padding:9px 12px}.categoryButton.selected,.channelButton.selected{background:#3c2456;border-color:#b879ff}.channelButton span{overflow-wrap:anywhere}.channelButton img{width:35px;height:35px;object-fit:contain;background:#24202b;border-radius:5px;flex-shrink:0}.previewVideo,.previewEmpty{width:100%;aspect-ratio:16/9;background:#050406;border-radius:9px}.previewEmpty{display:grid;place-items:center;text-align:center;padding:15px;color:var(--muted)}.livePreview h2{margin-top:14px}.livePreview .caption{font-size:13px}.homeHero{border:0;border-radius:0;min-height:clamp(260px,34vw,480px);background-position:right center;box-shadow:inset 0 -40px 50px -30px var(--bg)}.heroContent{max-width:60%}.homeHero h1{font-size:clamp(27px,4vw,60px)}.homeSection{margin-top:18px}.heroActions .primary{border-radius:24px}.sectionHead h2{font-size:19px}.rail{grid-auto-columns:clamp(110px,12vw,185px)}@media(orientation:landscape),(min-width:721px){.side{display:none}.stage{margin-left:0}.top{gap:12px;padding:12px 2.5vw}.top .brand{display:block;font-size:clamp(18px,2.4vw,30px)}#topNav{display:flex;align-items:center;gap:4px;flex:1;min-width:0;overflow-x:auto;scrollbar-width:none}#topNav .nav{width:auto;white-space:nowrap;gap:0;margin:0;padding:9px 10px;border-radius:6px;font-size:clamp(11px,1.1vw,16px)}#topNav .nav span:first-child{display:none}#topNav .nav.active{background:#30213e;border-bottom:2px solid #c58cff}#device{display:none}.top .search{width:clamp(90px,17vw,245px)}.main{padding:16px 2.5vw 30px}.homeHero{margin:-16px -2.5vw 0;padding:28px 3.5vw}.mobileNav{display:none}}@media(max-width:720px) and (orientation:portrait){.heroContent{max-width:100%}.homeHero{min-height:290px;margin:-15px -14px 0;padding:20px 14px}.liveCinema{grid-template-columns:1fr 1fr;gap:10px}.livePreview{grid-column:1/-1;grid-row:1}.liveScroll{max-height:45vh}.channelButton,.categoryButton{font-size:12px;padding:8px}.liveCinema h2{font-size:15px}}@media(max-height:450px) and (orientation:landscape){#topNav .nav{padding:5px 6px}.top{padding:7px 12px;gap:6px}.homeHero{min-height:210px;padding:16px 24px}.liveCinema{gap:10px}.liveScroll{max-height:calc(100vh - 105px)}.categoryButton,.channelButton{padding:6px;font-size:12px}}.vodCinema{display:grid;grid-template-columns:minmax(150px,19%) minmax(0,1fr);gap:22px}.vodCategories h2{font-size:17px;margin:0 0 10px}.categoryFilter{width:100%;margin-bottom:10px}.vodMain{min-width:0}.vodMain h1{margin:0;font-size:clamp(22px,3vw,36px)}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(115px,1fr));gap:12px}.detailCinema{display:grid;grid-template-columns:minmax(180px,38%) minmax(0,1fr);width:min(860px,96vw)!important;padding:0!important;overflow:hidden}.detailArt{min-height:320px;background:linear-gradient(135deg,#392052,#15101f);background-size:cover;background-position:center}.detailBody{padding:28px;min-width:0;align-self:center}.detailBody h2{font-size:clamp(24px,3vw,40px);margin:12px 0}.detailSynopsis{white-space:pre-line;line-height:1.6;color:#d0c5dd;max-height:25vh;overflow:auto}.seriesBanner{background:linear-gradient(120deg,#392052,#15101f);background-size:cover;background-position:right center;border-radius:12px;min-height:150px;padding:22px}.seriesBanner h1{font-size:clamp(24px,3.5vw,44px);margin:12px 0}.episodeCinema{display:grid;grid-template-columns:minmax(150px,22%) minmax(0,1fr);gap:18px}.seasonTabs,.episodeList{display:flex;flex-direction:column;gap:8px;min-width:0}.episodeButton{display:flex;gap:15px;align-items:center;text-align:left;padding:12px;background:#15131b}.episodeNumber{display:grid;place-items:center;background:#322344;min-width:42px;height:42px;border-radius:7px;font-size:19px;font-weight:bold}.episodeInfo{flex:1;min-width:0;overflow-wrap:anywhere}.episodeInfo small{display:block;margin-top:4px}@media(max-width:720px) and (orientation:portrait){.vodCinema,.episodeCinema{grid-template-columns:1fr;gap:10px}.vodCategories .liveScroll,.seasonTabs{flex-direction:row;overflow-x:auto;max-height:none}.vodCategories .categoryButton,.seasonTabs .categoryButton{white-space:nowrap}.vodGrid{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.detailCinema{grid-template-columns:1fr;max-height:90vh;overflow:auto}.detailArt{min-height:150px;background-position:center 30%}.detailBody{padding:18px}}@media(max-height:450px) and (orientation:landscape){.vodCinema{gap:12px}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(85px,1fr));gap:8px}.detailCinema{max-height:94vh;overflow:auto}.detailArt{min-height:220px}.detailBody{padding:16px}.seriesBanner{min-height:110px;padding:12px}}.epgGuide{margin-top:18px}.epgGuide h3{margin:0 0 8px;font-size:16px}.epgEntry{padding:10px 12px;border-left:2px solid #3e2d50;border-bottom:1px solid #231c2d}.epgEntry.onAir{border-left-color:#ba86ff;background:#2c1c3d}.epgEntry strong{display:block;margin:4px 0;overflow-wrap:anywhere}.epgEntry p{margin:3px 0;font-size:12px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.continueSection{margin-top:16px}.continueSection h2{font-size:clamp(16px,1.6vw,22px)}.continueRail{display:grid;grid-auto-flow:column;grid-auto-columns:clamp(165px,22vw,310px);gap:12px;overflow-x:auto;padding:3px 3px 12px;scrollbar-color:#704ca0 transparent}.continueCard{position:relative;min-width:0}.continueTile{width:100%;display:block;text-align:left;background:transparent;border:0;border-radius:8px;padding:0;overflow:hidden}.continueArt{position:relative;aspect-ratio:16/9;display:grid;place-items:center;background:linear-gradient(135deg,#38224d,#17101f);border-radius:8px;overflow:hidden}.continueArt img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 35%}.continueArt:after{content:'';position:absolute;inset:0;background:linear-gradient(0deg,#08050c80,transparent 50%);pointer-events:none}.continuePlay{position:relative;z-index:1;border-radius:50%;background:#0c0718bb;padding:11px 15px;font-size:18px}.continueTrack{height:4px;position:absolute;bottom:0;left:0;right:0;background:#c4b3d777;z-index:2}.continueFill{height:100%;background:#b879ff}.continueName{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:7px 0 2px;font-size:13px}.continueTile small{font-size:11px;display:block}.resumeRemove{position:absolute;right:6px;top:6px;z-index:3;border:0;background:#08050cbf;border-radius:50%;width:28px;height:28px;padding:0;font-size:19px}.continueTile:focus-visible{outline-offset:2px}@media(max-width:720px) and (orientation:portrait){.continueRail{grid-auto-columns:65%;gap:9px}}@media(max-height:450px) and (orientation:landscape){.continueRail{grid-auto-columns:190px}}body:not(.entry-mode) .side{display:none!important}body:not(.entry-mode) .stage{margin-left:0!important}.profileShortcut{width:36px;height:36px;flex-shrink:0;padding:0;border:1px solid #ffffff44;border-radius:9px;font-size:22px}.profileScreen{text-align:center;min-height:60vh;display:flex;flex-direction:column;justify-content:center;align-items:center;padding:25px 0}.profileScreen h1{font-size:clamp(24px,4vw,48px);margin:22px 0 6px}.profileGrid{display:flex;flex-wrap:wrap;justify-content:center;gap:22px;margin:28px 0}.profileCard{width:clamp(110px,15vw,164px);min-width:0}.profileChoice{display:flex;flex-direction:column;align-items:center;gap:10px;padding:8px;width:100%;border:1px solid transparent;background:none}.profileChoice strong{max-width:100%;overflow-wrap:anywhere}.profileAvatar{width:100%;aspect-ratio:1;display:grid;place-items:center;border-radius:12px;font-size:clamp(42px,6vw,70px);color:white}.profileChoice.selected .profileAvatar{outline:2px solid #c69aff;outline-offset:3px}.addAvatar{background:#1c1525;border:1px dashed #6b4b8c;color:#c69aff}.profileForm{max-width:560px;margin:4vh auto;padding:25px;border:1px solid #39294c;background:#15101f;border-radius:18px}.profileForm label{display:block}.profileForm label input{display:block;width:100%;margin:6px 0 18px}.avatarPicker{display:flex;flex-wrap:wrap;gap:12px}.avatarOption{width:58px;height:58px;border-radius:10px;font-size:28px;padding:0}.avatarOption.selected{outline:3px solid #d6aaff;outline-offset:3px}.profileDelete{padding:12px;background:#271c34;border-radius:9px;margin-top:10px}.accountProfile{display:flex;align-items:center;gap:12px;padding:12px;border:1px solid #38284c;border-radius:10px;background:#171120}.accountAvatar{display:grid;place-items:center;width:42px;height:42px;border-radius:8px;font-size:24px}.accountProfile strong{flex:1;overflow-wrap:anywhere}@media(max-width:720px) and (orientation:portrait){.profileGrid{gap:10px}.profileCard{width:110px}.profileShortcut{display:none}.profileForm{padding:18px}}@media(max-height:450px) and (orientation:landscape){.profileGrid{margin:12px 0;gap:10px}.profileCard{width:90px}.profileAvatar{font-size:36px}.profileScreen h1{font-size:25px;margin:10px 0}.profileShortcut{width:30px;height:30px;font-size:17px}}.settingsScreen{max-width:1440px;margin:auto;padding:8px 0 30px}.settingsHeading{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}.settingsHeading h1{margin:10px 0 18px}.settingsLayout{display:grid;grid-template-columns:minmax(230px,31%) minmax(0,1fr);gap:24px}.subscriptionCard{background:#191420;border:1px solid #322442;padding:22px;border-radius:14px;align-self:start}.subscriptionCard h2{font-size:32px;margin:12px 0;color:#8af0ae}.subscriptionCard dl{margin:16px 0 0}.subscriptionCard dt{color:#a99ab7;font-size:13px}.subscriptionCard dd{margin:4px 0 12px;overflow-wrap:anywhere}.settingsSection h3{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#b09abe;margin:8px 0}.settingsOptions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:14px}.settingsButton{display:flex;align-items:center;gap:12px;min-height:58px;width:100%;text-align:left;background:#20172a;border:1px solid #342542;border-radius:9px;padding:10px 13px;color:#f6edff}.settingsButton:focus-visible{outline:3px solid #c593ff;background:#392451;outline-offset:2px}.settingsIcon{display:grid;place-items:center;width:34px;height:34px;flex-shrink:0;background:#342343;border-radius:8px;color:#dac2ff}.settingsText{min-width:0;flex:1}.settingsText strong,.settingsText small{display:block;overflow-wrap:anywhere}.settingsText small{color:#bbaac9;margin-top:4px;font-size:12px}.settingsArrow{color:#b89ad0}.settingsNotice{min-height:1.3em;color:#cbb0f4}.settingsDialog{width:min(600px,90vw);max-height:85vh;overflow:auto;background:#1b1425;border:1px solid #49345e;padding:24px;border-radius:16px;box-shadow:0 12px 60px #0008}.settingsDialog h2{margin:0 0 14px}.settingsDialog .settingsButton{margin-bottom:8px}.settingsDialog .settingsText small{font-size:13px}.settingsDialog p{line-height:1.5}.settingsList{max-width:780px;margin:auto}.settingsList .settingsButton{margin:10px 0}.settingsList .selected{border-color:#ba8aff}.settingsDialog button:focus-visible{outline:3px solid #d2b0ff}.wv-live-cover{object-fit:cover!important}.wv-screen-touch .settingsOptions{grid-template-columns:1fr}.wv-screen-touch .settingsLayout{grid-template-columns:1fr}.wv-screen-tv .settingsOptions{grid-template-columns:repeat(2,minmax(0,1fr))}@media(max-width:720px) and (orientation:portrait){.settingsLayout{grid-template-columns:1fr;gap:12px}.settingsOptions,.wv-screen-tv .settingsOptions{grid-template-columns:1fr}.settingsDialog{padding:18px}.subscriptionCard{padding:16px}}@media(max-height:450px) and (orientation:landscape){.settingsLayout{gap:12px}.subscriptionCard{padding:12px}.settingsButton{min-height:42px;padding:6px 9px}.settingsIcon{width:26px;height:26px}.settingsHeading h1{font-size:24px;margin:4px 0 10px}.settingsDialog{padding:14px}}.vodCinema{grid-template-columns:minmax(180px,22%) minmax(0,1fr);gap:20px;align-items:start}.vodCategories{min-width:0;padding:14px;background:#15101d;border:1px solid #32283f;border-radius:12px}.vodCategories .liveScroll{max-height:58vh;min-width:0;padding:3px;scrollbar-color:#704ca0 transparent}.vodCategories .categoryButton{width:100%;justify-content:space-between;min-height:40px;white-space:normal}.vodCategoryName{min-width:0;overflow-wrap:anywhere}.vodCategoryMark{flex:none;color:#e2c8ff;font-weight:bold}.vodCategories .selected{background:#42275e;border-left:3px solid #c69aff}.vodHeader{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:10px}.vodHeading{min-width:0;flex:1}.vodEyebrow{font-size:11px;letter-spacing:.15em;color:#c8a8ef}.vodHeader h1{overflow-wrap:anywhere}.vodHeader select{max-width:100%;min-height:40px;background:#21192d;color:#f5efff;border:1px solid #49365d;border-radius:8px;padding:7px 10px}.vodCount{margin:0 0 14px;min-height:1.4em}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(125px,1fr));gap:14px}.vodGrid .tile{min-width:0}.vodGrid .tile:focus-visible,.vodCategories .categoryButton:focus-visible{outline:3px solid #dfc5ff;outline-offset:2px}.vodPagination{padding:15px 0;justify-content:flex-end;flex-wrap:wrap}.vodPagination button{min-height:42px}@media(max-width:720px) and (orientation:portrait){.vodCinema{grid-template-columns:minmax(0,1fr);gap:10px}.vodCategories{padding:9px}.vodCategories .liveScroll{max-height:none;flex-direction:row;overflow-x:auto}.vodCategories .categoryButton{width:auto;white-space:nowrap;flex:none}.vodGrid{grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}.vodHeader select{min-height:36px}.vodHeader{gap:8px}}@media(max-height:450px) and (orientation:landscape){.vodCinema{grid-template-columns:minmax(130px,23%) minmax(0,1fr);gap:10px}.vodCategories{padding:8px}.vodCategories .liveScroll{max-height:49vh}.vodCategories .categoryButton{min-height:32px}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(85px,1fr));gap:8px}.vodHeader select{min-height:32px}.vodPagination button{min-height:34px}}.surpriseEntry{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;background:linear-gradient(110deg,#32204a,#181322);border:1px solid #62448a;border-radius:12px;padding:16px;margin:16px 0}.surpriseEntry h2{margin:0 0 4px}.surpriseEntry p{margin:0}.surprisePick{display:grid;grid-template-columns:minmax(100px,180px) minmax(0,1fr);gap:20px;align-items:center}.surprisePick h2{overflow-wrap:anywhere}.surprisePick button{margin:6px 8px 6px 0}@media(max-height:450px) and (orientation:landscape){.surpriseEntry{padding:10px}.surprisePick{grid-template-columns:100px minmax(0,1fr);gap:12px}}@media(max-width:480px){.surprisePick{grid-template-columns:100px minmax(0,1fr);gap:10px}}.detailFacts{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.detailFact{background:#261a34;border:1px solid #433055;border-radius:8px;padding:8px 11px;min-width:0;max-width:100%}.detailFact small,.detailFact strong{display:block;overflow-wrap:anywhere}.detailFact strong{margin-top:3px;font-size:14px}.detailBody .heroActions{flex-wrap:wrap}.detailBody{max-height:82vh;overflow:auto}.detailSynopsis{overflow-wrap:anywhere}@media(max-height:450px) and (orientation:landscape){.detailFact{padding:5px 8px}.detailBody{max-height:90vh}}@media(max-width:720px) and (orientation:portrait){.detailBody{max-height:none;overflow:visible}}.laterCard{min-width:0;display:flex;flex-direction:column;gap:6px}.laterCard .tile{width:100%}.laterCard .seeAll{align-self:start;min-height:34px}.marathonPanel{margin:12px 0;padding:14px 16px;background:#251936;border:1px solid #74529b;border-radius:12px}.marathonPanel strong{display:block;overflow-wrap:anywhere}.marathonPanel .heroActions{flex-wrap:wrap}.marathonPanel button{min-height:40px}#marathonToggle{margin:8px 0}#marathonToggle[aria-pressed=true]{background:#3d2559;border-color:#b879ff}.sleepLabel{font-size:12px;display:flex;align-items:center;gap:6px}.sleepLabel select{background:#21192d;color:#f5efff;border:1px solid #49365d;border-radius:7px;padding:8px;max-width:125px}.cinemaMode{position:fixed;inset:0;z-index:1000;background:#000;padding:0;overflow:auto}.cinemaMode .player{height:100%;min-height:100%;box-sizing:border-box;padding:0;border-radius:0;position:relative;display:flex;flex-direction:column;justify-content:center}.cinemaMode .player video{width:100%;height:100%;max-height:none;object-fit:contain;display:block}.cinemaMode .playerbar{position:absolute;top:0;left:0;right:0;margin:0;padding:12px;background:linear-gradient(#08050de8,#08050d90);z-index:2}.cinemaMode #playMsg,.cinemaMode #playRetry,.cinemaMode #marathonToggle,.cinemaMode #marathonPanel{position:absolute;left:12px;right:12px;bottom:64px;z-index:3}.cinemaMode #playRetry{bottom:110px;right:auto}.cinemaMode #marathonToggle{bottom:155px;right:auto}.cinemaMode #marathonPanel{bottom:64px;left:auto;max-width:min(460px,90vw)}.cinemaMode.cinemaIdle .playerbar,.cinemaMode.cinemaIdle #playMsg,.cinemaMode.cinemaIdle #marathonToggle{visibility:hidden;pointer-events:none}.cinemaMode #cinemaToggle[aria-pressed=true]{background:#3d2559;border-color:#b879ff}@media(max-height:450px) and (orientation:landscape){.cinemaMode .playerbar{padding:6px;gap:6px}.cinemaMode .playerbar h2{font-size:13px}.cinemaMode .playerbar button{padding:6px 8px}.sleepLabel select{padding:5px}.cinemaMode #marathonPanel{bottom:45px}}.diagnosticReport{box-sizing:border-box;width:100%;min-height:180px;background:#171020;color:#f6efff;border:1px solid #62448a;border-radius:8px;padding:12px;font:13px/1.6 monospace;resize:vertical}.settingsDialog .diagnosticReport{max-height:48vh}#settingsModal{z-index:1100}\n.homeUtilities{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:18px 0}.homeUtilities .surpriseEntry{margin:0;min-width:0}.homeUtilities .surpriseEntry h2{font-size:17px}.homeUtilities .surpriseEntry p{font-size:13px}.homeRankings:empty,.homeRecommendations:empty{display:none}.homeRankings .rail{grid-auto-columns:clamp(120px,13vw,220px)}.heroActions button{min-height:42px}.dots{gap:9px}.dots button{min-width:28px;min-height:22px;border:0;background:transparent;position:relative}.dots button:after{content:'';position:absolute;inset:8px 4px;background:#756583;border-radius:8px}.dots button.active{background:transparent}.dots button.active:after{background:#dcaaff}.tile .name{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;min-height:0;height:3.6em}.rail,.continueRail,#topNav{scroll-padding:8px}.rank{font-size:18px;line-height:1.1;padding:6px 9px;border:1px solid #ffffff55;background:#150c20ee}.dialog article{max-height:90vh;overflow:auto}\n@media (orientation:landscape) and (min-width:960px) and (min-height:500px){\nbody:not(.wv-screen-touch){font-size:clamp(16px,1.32vw,25px)}\nbody:not(.wv-screen-touch) .top{padding:clamp(12px,1.2vw,24px) 3vw;gap:clamp(10px,1vw,20px)}\nbody:not(.wv-screen-touch) #topNav .nav{font-size:clamp(14px,1.15vw,22px);padding:10px clamp(8px,.8vw,16px);min-height:44px}\nbody:not(.wv-screen-touch) .top .search{font-size:inherit;width:clamp(110px,13vw,250px);min-height:44px}\nbody:not(.wv-screen-touch) .top #refresh,body:not(.wv-screen-touch) .profileShortcut{width:46px;height:46px;flex-shrink:0}\nbody:not(.wv-screen-touch) .main{padding:20px 3vw 5vh}\nbody:not(.wv-screen-touch) .homeHero{margin:-20px -3vw 0;padding:clamp(26px,3vw,58px) 4vw;min-height:clamp(260px,43vh,520px)}\nbody:not(.wv-screen-touch) .heroContent{max-width:64%}\nbody:not(.wv-screen-touch) .homeHero h1{font-size:clamp(34px,4vw,76px);line-height:1.06}\nbody:not(.wv-screen-touch) .section h2{font-size:clamp(21px,1.75vw,34px)}\nbody:not(.wv-screen-touch) .section{margin-top:clamp(18px,2vh,30px)}\nbody:not(.wv-screen-touch) .rail{grid-auto-columns:clamp(138px,13vw,250px);gap:clamp(12px,1.2vw,24px);padding:8px 6px 12px}\nbody:not(.wv-screen-touch) .channelRail{grid-auto-columns:clamp(180px,19vw,365px)}\nbody:not(.wv-screen-touch) .tile .name{font-size:clamp(15px,1.15vw,23px);padding:10px;line-height:1.3;height:3.9em}\nbody:not(.wv-screen-touch) .categoryButton,body:not(.wv-screen-touch) .channelButton,body:not(.wv-screen-touch) .heroActions button{min-height:48px;font-size:inherit}\nbody:not(.wv-screen-touch) .vodGrid{grid-template-columns:repeat(auto-fill,minmax(clamp(130px,12vw,230px),1fr))}\nbody:not(.wv-screen-touch) .vodCinema{grid-template-columns:minmax(180px,21%) minmax(0,1fr)}\nbody:not(.wv-screen-touch) .liveCinema{grid-template-columns:minmax(170px,20%) minmax(200px,29%) minmax(0,1fr)}\nbody:not(.wv-screen-touch) .liveScroll{max-height:calc(100vh - 170px)}\nbody:not(.wv-screen-touch) .detailCinema{width:min(1120px,91vw)!important}\nbody:not(.wv-screen-touch) .detailBody{padding:clamp(22px,2.4vw,46px)}\nbody:not(.wv-screen-touch) .detailSynopsis{font-size:inherit}\n}\n@media(max-width:720px) and (orientation:portrait){.homeUtilities{grid-template-columns:1fr;gap:8px}.homeRankings .rail{grid-auto-columns:31%}}\n@media(max-height:450px) and (orientation:landscape){.homeUtilities{gap:8px}.homeUtilities .surpriseEntry{padding:10px}.homeUtilities .surpriseEntry h2{font-size:15px}}\nbody.wv-screen-tv button:focus,body.wv-screen-tv input:focus,body.wv-screen-tv select:focus,body.wv-remote button:focus,body.wv-remote input:focus,body.wv-remote select:focus{outline:3px solid #f2d7ff;outline-offset:3px;box-shadow:0 0 0 5px #7a36be;z-index:2}body.wv-screen-tv .tile:focus,body.wv-remote .tile:focus{outline-offset:-4px}\n</style></head><body class=\"entry-mode\"><aside class=\"side\"><div class=\"brand\">Who<b>Vision</b></div><nav id=\"sideNav\"></nav></aside><div class=\"stage\"><header class=\"top\"><div class=\"brand\">Who<b>Vision</b></div><nav id=\"topNav\" aria-label=\"Menu principal\"></nav><input id=\"search\" class=\"search\" placeholder=\"Buscar conteúdo\" aria-label=\"Buscar conteúdo\"><small id=\"device\" class=\"muted\">Conectando...</small><button id=\"refresh\" aria-label=\"Atualizar\">↻</button><button id=\"profileShortcut\" class=\"profileShortcut\" aria-label=\"Trocar perfil\">●</button></header><main class=\"main\"><section id=\"activation\" class=\"entry\"><header class=\"entryBrand\"><div class=\"brand\">Who<b>Vision</b></div><small>SMART TV PLAYER</small></header><div class=\"entryGrid\"><article class=\"entryCard\"><div class=\"entryTag\">ATIVAÇÃO REMOTA</div><h1>Ativação por MAC</h1><p class=\"caption\">Envie a identificação do aparelho ao seu revendedor para liberar o acesso.</p><div class=\"macPanel\"><small>MAC VIRTUAL DO DISPOSITIVO</small><div id=\"code\" class=\"macValue\">— — —</div><div id=\"pairing\" class=\"caption\" aria-live=\"polite\"></div></div><div id=\"state\" class=\"entryState\" role=\"status\">Conectando ao WhoVision...</div><ol class=\"entrySteps\"><li><b>1</b> Informe o MAC e o código de vínculo ao revendedor.</li><li><b>2</b> O revendedor vincula sua licença.</li><li><b>3</b> O acesso é liberado automaticamente.</li></ol><button id=\"check\" type=\"button\">↻ Verificar ativação</button></article></div><footer class=\"entryFooter\">WhoVision · Ativação remota pelo administrador · V3</footer></section><section id=\"catalog\" class=\"hidden\"><div id=\"content\"></div></section><section id=\"play\" class=\"hidden\"><div class=\"player\"><video id=\"video\" controls playsinline preload=\"metadata\"></video><div class=\"playerbar\"><button id=\"back\">← Voltar</button><h2 id=\"playTitle\"></h2><button id=\"cinemaToggle\" aria-pressed=\"false\">Modo Cinema</button><label class=\"sleepLabel\">Desligar reprodução <select id=\"sleepSelect\" aria-label=\"Temporizador de reprodução\"><option value=\"0\">Desativado</option><option value=\"15\">15 min</option><option value=\"30\">30 min</option><option value=\"60\">60 min</option><option value=\"90\">90 min</option></select></label><button id=\"playFav\">♡ Favoritar</button><button id=\"playDiagnostics\">ⓘ Diagnóstico</button></div><p id=\"playMsg\" class=\"caption\" role=\"status\"></p><button id=\"playRetry\" class=\"hidden\">↻ Tentar novamente</button><button id=\"marathonToggle\" class=\"hidden\" aria-pressed=\"false\">Maratona: desativada</button><section id=\"marathonPanel\" class=\"marathonPanel hidden\" aria-label=\"Próximo episódio\"><strong id=\"marathonTitle\"></strong><p id=\"marathonCountdown\" role=\"status\" class=\"caption\"></p><div class=\"heroActions\"><button id=\"marathonNext\" class=\"primary\">Assistir próximo agora</button><button id=\"marathonCancel\">Cancelar</button></div></section></div></section></main></div><nav id=\"mobileNav\" class=\"mobileNav\"></nav><div id=\"settingsModal\" class=\"dialog hidden\" role=\"dialog\" aria-modal=\"true\" aria-label=\"Configurações\"><article id=\"settingsModalBody\" class=\"settingsDialog\"></article></div><div id=\"detail\" class=\"dialog hidden\" role=\"dialog\" aria-modal=\"true\" aria-labelledby=\"detailTitle\"><article class=\"detailCinema\"><div id=\"detailArt\" class=\"detailArt\" aria-hidden=\"true\"></div><div class=\"detailBody\"><small id=\"detailGroup\" class=\"muted\"></small><h2 id=\"detailTitle\"></h2><p id=\"detailType\" class=\"caption\"></p><div id=\"detailFacts\" class=\"detailFacts\"></div><p id=\"detailSynopsis\" class=\"detailSynopsis\"></p><div class=\"heroActions\"><button id=\"detailPlay\" class=\"primary\">▶ Assistir</button><button id=\"detailFav\">♡ Favoritar</button><button id=\"detailLater\">＋ Assistir mais tarde</button><button id=\"detailClose\">Fechar</button></div></div></article></div>\n<script>\n(function(){'use strict';var $=function(id){return document.getElementById(id)},token='',items=[],rev='',active=false,busy=false,playing=false,current='home',group='',query='',limit=60,heroIndex=0,heroTimer=null,chosen=null,favs={};try{token=localStorage.getItem('wv_device_token')||'';favs={}}catch(e){}\nvar v3=null,requestSerial=0,after=0,history=[],nextPage=null,searchTimer=null,playSerial=0;\nvar providerPoll=0,entryJob='',entryWatch=0;\nvar navs=[['home','⌂','Início'],['live','▣','Ao vivo'],['movie','▤','Filmes'],['series','▷','Séries'],['sport','⚽','Futebol'],['fav','♡','Favoritos'],['recent','◷','Vistos por último'],['provider','⚙','Configurações']];\nfunction show(id,on){$(id).classList.toggle('hidden',!on);if(id==='activation')document.body.classList.toggle('entry-mode',on)}\nfunction el(tag,cls,txt){var e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e}\nfunction btn(txt,fn,cls){var b=el('button',cls,txt);b.onclick=fn;return b}\nfunction post(path,data,signal){var options={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};if(signal)options.signal=signal;return fetch('/api/device/'+path,options).then(function(r){return r.json().then(function(j){if(!r.ok){var e=new Error(j.error);e.code=r.status;throw e}return j})})}\nfunction classify(i){var g=String(i.group||'').toLowerCase(),p='';try{p=new URL(i.url).pathname.toLowerCase()}catch(e){}if(/\\/series\\//.test(p)||/s[eé]ries|seriados|temporadas/.test(g)||/\\bs\\d{1,2}e\\d{1,3}\\b/i.test(i.name))return 'series';if(/\\/movie\\//.test(p)||/filmes|movies|cinema|vod/.test(g))return 'movie';return 'live'}\nfunction isSport(i){return i.kind==='live'&&/futebol|esport|sport|premiere|jogos|nba|espn|soccer/i.test(i.group+' '+i.name)}\nfunction itemKey(i){return i.direct?'xtream|'+i.version+'|'+i.kind+'|'+i.category+'|'+i.id:i.seq&&i.version?'v3|'+i.version+'|'+i.seq:i.group+'|'+i.name}\nvar profileDevice='',profileId='principal',profiles=[],avatarColors=['#7442ba','#286f9b','#ad4279','#258678','#aa6a28','#5a58b6'],avatarIcons=['✦','●','◆','▲','♥','★'];\nfunction localRead(key,fallback){try{var value=localStorage.getItem(key);return value===null?fallback:JSON.parse(value)}catch(e){return fallback}}\nfunction localWrite(key,value){try{localStorage.setItem(key,JSON.stringify(value));return true}catch(e){return false}}\nfunction profileKey(base){return profileDevice?base+':'+profileDevice+':'+profileId:base}\nfunction profileRegistryKey(){return 'wv_profiles_v1:'+profileDevice}\nfunction defaultProfile(){return {id:'principal',name:'Principal',avatar:0}}\nfunction normalizeProfiles(value){if(!Array.isArray(value))return [defaultProfile()];var seen=Object.create(null),out=[];value.forEach(function(p){if(!p||!/^[a-z0-9_-]{1,60}$/.test(p.id)||seen[p.id]||typeof p.name!=='string'||!p.name.trim())return;seen[p.id]=true;out.push({id:p.id,name:p.name.trim().slice(0,24),avatar:Number.isInteger(p.avatar)&&p.avatar>=0&&p.avatar<avatarColors.length?p.avatar:0})});return out.length?out.slice(0,5):[defaultProfile()]}\nfunction currentProfile(){return profiles.find(function(p){return p.id===profileId})||defaultProfile()}\nfunction loadProfileFavorites(){var data=localRead(profileKey('wv_favs'),{});favs=data&&typeof data==='object'&&!Array.isArray(data)?data:{}}\nfunction persistProfiles(){return localWrite(profileRegistryKey(),{profiles:profiles,selected:profileId})}\nfunction updateProfileShortcut(){var p=currentProfile(),b=$('profileShortcut');b.textContent=avatarIcons[p.avatar];b.style.background=avatarColors[p.avatar];b.setAttribute('aria-label','Trocar perfil: '+p.name);b.title=p.name}\nfunction initProfiles(device){if(!device||profileDevice===device)return;lastMedia={};profileDevice=device;var key=profileRegistryKey(),saved=localRead(key,null);profiles=normalizeProfiles(saved&&saved.profiles);profileId=profiles.some(function(p){return saved&&p.id===saved.selected})?saved.selected:profiles[0].id;\nif(!saved){var oldFav=localRead('wv_favs',{}),oldResume=localRead('wv_resume_v1',{});var favOK=localWrite(profileKey('wv_favs'),oldFav),resumeOK=localWrite(profileKey('wv_resume_v1'),oldResume);if(favOK&&resumeOK&&persistProfiles()){try{localStorage.removeItem('wv_favs');localStorage.removeItem('wv_resume_v1')}catch(e){}}}loadProfileFavorites();updateProfileShortcut()}\nfunction switchProfile(id){if(!active||!profiles.some(function(p){return p.id===id}))return;stop();chosen=null;lastMedia={};profileId=id;persistProfiles();loadProfileFavorites();updateProfileShortcut();go('home')}\nfunction profileScreen(){var c=$('content');++requestSerial;c.textContent='';var shell=el('section','profileScreen');shell.appendChild(el('span','brand','WhoVision'));shell.appendChild(el('h1','','Quem vai assistir?'));shell.appendChild(el('p','caption','Cada perfil tem seus favoritos e seu progresso neste aparelho.'));var grid=el('div','profileGrid');profiles.forEach(function(p){var card=el('div','profileCard'),b=btn('',function(){switchProfile(p.id)},'profileChoice'+(p.id===profileId?' selected':'')),av=el('span','profileAvatar',avatarIcons[p.avatar]);av.style.background=avatarColors[p.avatar];b.appendChild(av);b.appendChild(el('strong','',p.name));if(p.id===profileId)b.appendChild(el('small','caption','Perfil atual'));card.appendChild(b);card.appendChild(btn('Editar',function(){profileForm(p)},'seeAll'));grid.appendChild(card)});if(profiles.length<5){var card=el('div','profileCard'),add=btn('',function(){profileForm(null)},'profileChoice');add.appendChild(el('span','profileAvatar addAvatar','+'));add.appendChild(el('strong','','Adicionar perfil'));card.appendChild(add);grid.appendChild(card)}shell.appendChild(grid);shell.appendChild(btn('Voltar ao início',function(){go('home')},'seeAll'));c.appendChild(shell)}\nfunction profileForm(existing){var c=$('content');++requestSerial;c.textContent='';var f=el('form','profileForm');f.appendChild(el('h1','',existing?'Editar perfil':'Novo perfil'));var label=el('label','caption','Nome do perfil'),input=el('input','search');input.required=true;input.maxLength=24;input.value=existing?existing.name:'';label.appendChild(input);f.appendChild(label);f.appendChild(el('p','caption','Escolha um avatar'));var grid=el('div','avatarPicker'),selected=existing?existing.avatar:profiles.length%avatarColors.length;avatarColors.forEach(function(color,index){var b=btn(avatarIcons[index],function(){selected=index;Array.prototype.forEach.call(grid.children,function(x,n){x.classList.toggle('selected',n===index);x.setAttribute('aria-pressed',n===index?'true':'false')})},'avatarOption'+(index===selected?' selected':''));b.type='button';b.style.background=color;b.setAttribute('aria-label','Avatar '+(index+1));b.setAttribute('aria-pressed',index===selected?'true':'false');grid.appendChild(b)});f.appendChild(grid);var msg=el('p','caption','');f.appendChild(msg);var actions=el('div','heroActions'),save=el('button','primary','Salvar');save.type='submit';actions.appendChild(save);var cancel=btn('Cancelar',profileScreen);cancel.type='button';actions.appendChild(cancel);f.appendChild(actions);if(existing&&profiles.length>1){var remove=btn('Excluir perfil',function(){var confirmBox=el('div','profileDelete');confirmBox.appendChild(el('p','','Excluir este perfil e seu histórico local? Sua licença e suas listas não serão afetadas.'));var yes=btn('Confirmar exclusão',function(){deleteProfile(existing.id)},'primary');yes.type='button';confirmBox.appendChild(yes);var no=btn('Cancelar',function(){confirmBox.remove();remove.disabled=false});no.type='button';confirmBox.appendChild(no);f.appendChild(confirmBox);remove.disabled=true},'seeAll');remove.type='button';f.appendChild(remove)}f.onsubmit=function(e){e.preventDefault();var name=input.value.trim();if(!name){msg.textContent='Informe o nome do perfil.';return}var previous=profiles.slice();if(existing)profiles=profiles.map(function(p){return p.id===existing.id?{id:p.id,name:name,avatar:selected}:p});else if(profiles.length<5){var id='p'+Date.now().toString(36)+Math.random().toString(36).slice(2,10);profiles=profiles.concat([{id:id,name:name,avatar:selected}])}if(!persistProfiles()){profiles=previous;msg.textContent='Não foi possível salvar neste aparelho.';return}updateProfileShortcut();profileScreen()};c.appendChild(f);input.focus()}\nfunction deleteProfile(id){if(profiles.length<=1||!profiles.some(function(p){return p.id===id}))return;stop();chosen=null;var old=profiles,oldId=profileId;profiles=profiles.filter(function(p){return p.id!==id});if(profileId===id){profileId=profiles[0].id;lastMedia={};}if(!persistProfiles()){profiles=old;profileId=oldId;profileScreen();return}try{localStorage.removeItem('wv_favs:'+profileDevice+':'+id);localStorage.removeItem('wv_resume_v1:'+profileDevice+':'+id);localStorage.removeItem('wv_recent_v1:'+profileDevice+':'+id);localStorage.removeItem('wv_later_v1:'+profileDevice+':'+id)}catch(e){}loadProfileFavorites();updateProfileShortcut();profileScreen()}\nfunction favorite(i){return !!favs[itemKey(i)]}\nfunction laterRead(){var d=localRead(profileKey('wv_later_v1'),{});return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}\nfunction laterAllowed(i){return !!(profileDevice&&v3&&i&&i.version===v3.version&&(i.kind==='movie'||i.kind==='series')&&(i.direct?i.id&&i.category!==undefined:i.seq))}\nfunction laterHas(i){return laterAllowed(i)&&Object.prototype.hasOwnProperty.call(laterRead(),itemKey(i))}\nfunction laterToggle(i,removeOnly){if(!laterAllowed(i))return false;var d=laterRead(),key=itemKey(i);if(Object.prototype.hasOwnProperty.call(d,key))delete d[key];else if(removeOnly)return true;else{if(Object.keys(d).filter(function(k){return d[k]&&d[k].version===v3.version}).length>=100)return false;d[key]={direct:!!i.direct,id:i.id,category:i.category,seq:i.seq,version:i.version,name:String(i.name||'').slice(0,200),group:String(i.group||'').slice(0,120),kind:i.kind,updated:Date.now()}}Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)}).slice(500).forEach(function(k){delete d[k]});return localWrite(profileKey('wv_later_v1'),d)}\nfunction laterShortcut(c){var section=el('section','surpriseEntry'),intro=el('div');intro.appendChild(el('h2','','Assistir mais tarde'));intro.appendChild(el('p','caption','Sua lista pessoal de filmes e séries.'));section.appendChild(intro);section.appendChild(btn('Abrir minha lista',function(){go('later')}));c.appendChild(section)}\nfunction laterScreen(){if(heroTimer){clearInterval(heroTimer);heroTimer=null}++requestSerial;var c=$('content');c.textContent='';c.appendChild(el('h1','','Assistir mais tarde'));c.appendChild(el('p','caption','Perfil: '+currentProfile().name+' · Lista atual'));var d=laterRead(),rows=Object.keys(d).map(function(k){return d[k]}).filter(laterAllowed).sort(function(a,b){return b.updated-a.updated});if(!rows.length)c.appendChild(el('p','caption','Nenhum título salvo para assistir mais tarde.'));var grid=el('div','grid');rows.forEach(function(i){var card=el('div','laterCard'),b=tile(i);card.appendChild(b);var remove=btn('Remover',function(){if(laterToggle(i,true))laterScreen();else remove.textContent='Não foi possível salvar'},'seeAll');remove.setAttribute('aria-label','Remover '+i.name+' de Assistir mais tarde');card.appendChild(remove);grid.appendChild(card)});c.appendChild(grid);c.appendChild(btn('Voltar ao início',function(){go('home')}))}\nfunction toggleFav(i){if(favorite(i))delete favs[itemKey(i)];else favs[itemKey(i)]=i.direct?{direct:true,id:i.id,category:i.category,version:i.version,name:i.name,group:i.group,kind:i.kind,logo:''}:i.seq&&i.version?{seq:i.seq,version:i.version,name:i.name,group:i.group,kind:i.kind,logo:''}:true;try{localStorage.setItem(profileKey('wv_favs'),JSON.stringify(favs))}catch(e){}if(current==='fav'&&!playing)render()}\nfunction nav(){var previous=document.activeElement;['sideNav','topNav','mobileNav'].forEach(function(id){var n=$(id),restore=n.contains(previous);n.textContent='';navs.forEach(function(a){var b=btn('',function(){go(a[0])},'nav'+(current===a[0]?' active':''));b.setAttribute('data-nav',a[0]);if(current===a[0])b.setAttribute('aria-current','page');b.appendChild(el('span','',a[1]));b.appendChild(el('span','',a[2])).style.width='auto';n.appendChild(b)});if(restore){var selected=n.querySelector('[data-nav=\"'+current+'\"]');if(usableFocus(selected))selected.focus()}})}\nfunction go(p){if(!active)return;providerPoll++;stop();show('detail',false);show('catalog',true);current=p;group='';query='';vodFilter='';vodFocus='';$('search').value='';limit=60;after=0;history=[];nav();render();window.scrollTo(0,0)}\nfunction tile(i,rank){var b=btn('',function(){details(i)},'tile'),poster=el('div','poster'+(i.kind==='live'?' live':''),i.kind==='live'?'▣':i.kind==='movie'?'▶':'▷');if(i.logo&&/^https:\\/\\//i.test(i.logo)){var img=el('img');img.loading='lazy';img.alt='';img.referrerPolicy='no-referrer';img.src=i.logo;img.onerror=function(){img.remove()};poster.appendChild(img)}b.appendChild(poster);b.appendChild(el('div','name',i.name));if(rank)b.appendChild(el('span','rank',rank));return b}\nfunction row(parent,title,arr,rank){if(!arr.length)return;var s=el('section','section'),rail=el('div','rail');s.appendChild(el('h2','',title));arr.slice(0,rank?10:12).forEach(function(i,n){rail.appendChild(tile(i,rank?n+1:0))});s.appendChild(rail);parent.appendChild(s)}\nfunction drawHero(h,arr){if(!arr.length)return;h.textContent='';var i=arr[heroIndex%arr.length];h.style.backgroundImage=i.logo&&/^https:\\/\\//i.test(i.logo)?'linear-gradient(90deg,#100c17f5,#180c27b8 55%,#100c1740),url('+JSON.stringify(i.logo)+')':'';var d=el('div','heroContent');d.appendChild(el('span','heroTag','DESTAQUE DO CATÁLOGO'));d.appendChild(el('h1','',i.name));d.appendChild(el('p','caption',i.group));var a=el('div','heroActions');a.appendChild(btn('▶ Assistir',function(){play(i)},'primary'));a.appendChild(btn('ⓘ Detalhes',function(){details(i)}));var fav=btn(favorite(i)?'♥ Favorito':'♡ Favoritar',function(){toggleFav(i);fav.textContent=favorite(i)?'♥ Favorito':'♡ Favoritar';fav.setAttribute('aria-pressed',String(favorite(i)))});fav.setAttribute('aria-pressed',String(favorite(i)));a.appendChild(fav);d.appendChild(a);var dots=el('div','dots');arr.forEach(function(_,n){var b=btn('',function(){heroIndex=n;drawHero(h,arr);var next=h.querySelectorAll('.dots button')[n];if(next)next.focus()},n===heroIndex%arr.length?'active':'');b.setAttribute('aria-label','Destaque '+(n+1));b.setAttribute('aria-pressed',String(n===heroIndex%arr.length));dots.appendChild(b)});d.appendChild(dots);h.appendChild(d)}\nvar licenseInfo={},refreshBusy=false,refreshNote='',lastMedia={};\nfunction preferences(){var d=localRead(profileKey('wv_settings_v1'),{});return {buffer:['fast','normal','stable'].indexOf(d&&d.buffer)>=0?d.buffer:'normal',fit:d&&d.fit==='cover'?'cover':'contain',timing:!!(d&&d.timing),marathon:!!(d&&d.marathon),cinema:!!(d&&d.cinema),screen:['auto','touch','tv'].indexOf(d&&d.screen)>=0?d.screen:'auto'}}\nfunction applyScreen(){var p=preferences();document.body.classList.toggle('wv-screen-touch',p.screen==='touch');document.body.classList.toggle('wv-screen-tv',p.screen==='tv')}\nfunction setPreference(k,v){var p=preferences();p[k]=v;if(!localWrite(profileKey('wv_settings_v1'),p))return false;applyScreen();return true}\nfunction settingsButton(icon,title,subtitle,action){var b=btn('',action,'settingsButton'),t=el('span','settingsText');b.appendChild(el('span','settingsIcon',icon));t.appendChild(el('strong','',title));t.appendChild(el('small','',subtitle));b.appendChild(t);b.appendChild(el('span','settingsArrow','›'));return b}\nvar modalReturn=null;function dismissSettings(){show('settingsModal',false);$('settingsModalBody').textContent='';modalReturn=null}\nfunction closeSettings(){var target=modalReturn;dismissSettings();if(usableFocus(target))target.focus();else focusFirst(playing?$('play'):active?$('catalog'):$('activation'));if(playing)wakeCinema()}\nfunction settingsModal(title,build){if($('settingsModal').classList.contains('hidden'))modalReturn=document.activeElement;var c=$('settingsModalBody');c.textContent='';c.appendChild(el('h2','',title));build(c);c.appendChild(btn('Fechar',closeSettings));show('settingsModal',true);var first=c.querySelector('button');if(first)first.focus()}\nfunction clearHistory(){settingsModal('Limpar histórico',function(c){c.appendChild(el('p','','Apagar Continuar assistindo do perfil atual, em todas as suas listas? Os favoritos e as listas serão preservados.'));c.appendChild(btn('Limpar histórico',function(){writeResume({});closeSettings();refreshNote='Histórico do perfil limpo.';settingsScreen()},'primary'))})}\nfunction playerSettings(){settingsModal('Player e buffer',function(c){var p=preferences(),labels={fast:'Rápido',normal:'Normal',stable:'Estável'};function cycle(k,values){var i=values.indexOf(preferences()[k]);if(setPreference(k,values[(i+1)%values.length]))playerSettings()}\nc.appendChild(settingsButton('◷','Buffer',labels[p.buffer]+' · HLS/MPEG-TS',function(){cycle('buffer',['fast','normal','stable'])}));\nc.appendChild(el('p','caption','Normal é o padrão equilibrado. Rápido usa buffers menores; Estável permite mais dados. Para HLS.js, a meta ao vivo é menor que a de filmes. HTML5/HLS nativo e MSX usam o buffer do próprio motor. Não há garantia de velocidade ou limite total de memória.'));\nc.appendChild(el('p','caption','Motor automático: HTML5, HLS nativo/HLS.js ou MPEG-TS. VLC não está disponível dentro do navegador.'));\nc.appendChild(settingsButton('▣','Enquadramento do ao vivo',p.fit==='cover'?'Preencher tela':'Imagem completa',function(){cycle('fit',['contain','cover'])}));\nc.appendChild(settingsButton('⏱','Tempo de abertura',p.timing?'Mostrar':'Não mostrar',function(){cycle('timing',[false,true])}));c.appendChild(settingsButton('▶','Maratona inteligente',p.marathon?'Ativada · próximo episódio':'Desativada',function(){cycle('marathon',[false,true])}));})}\nfunction screenSettings(){settingsModal('Modo da tela',function(c){c.appendChild(el('p','','Automático adapta a interface à tela. Celular amplia os controles; TV prioriza a navegação pelo controle remoto. Não força a rotação do aparelho.'));[['auto','Automático'],['touch','Celular'],['tv','TV']].forEach(function(a){c.appendChild(btn(a[1]+(preferences().screen===a[0]?' ✓':''),function(){if(setPreference('screen',a[0])){closeSettings();settingsScreen()}},preferences().screen===a[0]?'primary':''))})})}\nfunction diagnosticReason(code){var reasons={NETWORK:['WV-NET','Falha de transporte','Verifique a conexão e tente novamente. O navegador não distingue todas as causas de rede.'],TIMEOUT:['WV-TIME','Abertura excedeu o tempo limite','Tente novamente ou use o buffer estável.'],DECODE:['WV-DECODE','Falha de decodificação','O formato ou codec pode não ser compatível com este aparelho.'],FORMAT:['WV-FORMAT','Formato indisponível','Experimente o player nativo MSX ou solicite ao provedor outro formato.'],HTTP:['WV-HTTPS','Origem sem HTTPS','Use HTTPS no provedor ou o player nativo MSX.'],ADDRESS:['WV-URL','Endereço de mídia inválido','Solicite ao responsável a revisão da lista.'],ENGINE:['WV-ENGINE','Motor de mídia indisponível','Atualize o navegador ou teste outro aparelho.'],AUTOPLAY:['WV-PLAY','Início automático impedido','Pressione reproduzir para iniciar.'],AUTH:['WV-AUTH','Autorização recusada','Confira a licença e a lista liberada.'],REVISION:['WV-LIST','Lista alterada','Volte ao catálogo e selecione novamente.'],SERVICE:['WV-SERVICE','Consulta ao servidor falhou','Tente novamente. A causa exata não foi confirmada.'],START:['WV-START','Não foi possível iniciar','Tente novamente ou utilize outro motor compatível.']};return Object.prototype.hasOwnProperty.call(reasons,code)?reasons[code]:null}\nfunction diagnosticReport(m){if(!m||!m.format)return 'WhoVision · Web V3\\nNenhuma reprodução registrada nesta sessão.';var format=['HTML5','HLS nativo','HLS.js','mpegts.js'].indexOf(m.format)>=0?m.format:'Não identificado',reason=diagnosticReason(m.failure),n=function(x){return typeof x==='number'&&isFinite(x)&&x>=0?x:null},seconds=function(x){var a=n(x);return a===null?'Não disponível':(a/1000).toFixed(2)+' s'},w=n(m.width),h=n(m.height),buffer=n(m.maxBufferAhead);return ['WhoVision · Web V3','Motor: '+format,'Tipo: '+(m.live?'Ao vivo':'Sob demanda'),'Modo de buffer: '+(m.mode==='fast'?'Rápido':m.mode==='stable'?'Estável':'Normal'),'Estado: '+(reason?reason[0]+' · '+reason[1]:m.openMs!==undefined?'Reprodução iniciada':'Abertura não concluída'),'Tempo de abertura: '+seconds(m.openMs),'Resolução: '+(w&&h?w+' × '+h:'Não disponível'),'Eventos de espera: '+(n(m.waits)||0),'Tempo de espera após abertura: '+seconds(m.stallMs),'Maior buffer adiante observado: '+(buffer===null?'Não disponível':buffer.toFixed(1)+' s'),reason?'Orientação: '+reason[2]:''].filter(Boolean).join('\\n')}\nfunction technicalSettings(){if(playing)clearCinemaIdle();settingsModal('Informações técnicas',function(c){var report=diagnosticReport(lastMedia),field=el('textarea','diagnosticReport');field.value=report;field.readOnly=true;field.rows=12;field.setAttribute('aria-label','Relatório técnico sem credenciais');c.appendChild(field);var msg=el('p','caption','Dados locais da última tentativa do perfil nesta sessão. Não inclui endereço de mídia, credenciais, identificação do aparelho ou títulos.');var copy=btn('Copiar relatório',function(){if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(report).then(function(){msg.textContent='Relatório copiado.'}).catch(function(){field.focus();field.select();msg.textContent='Selecione e copie o relatório manualmente.'})}else{field.focus();field.select();msg.textContent='Selecione e copie o relatório manualmente.'}});c.appendChild(copy);c.appendChild(btn('Atualizar relatório',technicalSettings));c.appendChild(msg)})}\nfunction refreshPlaylist(){if(refreshBusy)return;refreshBusy=true;refreshNote='Atualizando lista…';settingsScreen();var device=profileDevice;\nfunction finish(message,reload){refreshBusy=false;refreshNote=message;if(active&&profileDevice===device){if(reload)sync(true);if(current==='provider')settingsScreen()}}\nfunction poll(j){if(!active||profileDevice!==device){refreshBusy=false;return}post('playlists/refresh-status',{token:token,playlist:j.playlist,id:j.id}).then(function(d){if(d.state==='queued'||d.state==='running'){refreshNote='Atualizando lista · '+(d.count||0).toLocaleString('pt-BR')+' itens';if(current==='provider')settingsScreen();setTimeout(function(){poll(j)},2500)}else if(d.state==='ready')finish('Lista atualizada com sucesso.',true);else finish('Atualização não concluída. O catálogo anterior foi preservado.',false)}).catch(function(e){finish(e.message,false)})}\npost('playlists/refresh',{token:token}).then(function(j){if(j.state==='ready')finish('Lista atualizada com sucesso.',true);else poll(j)}).catch(function(e){finish(e.message,false)})}\nfunction settingsScreen(){if(current!=='provider'||!active)return;if(heroTimer){clearInterval(heroTimer);heroTimer=null}var c=$('content');c.textContent='';var root=el('div','settingsScreen'),header=el('div','settingsHeading'),layout=el('div','settingsLayout'),card=el('section','subscriptionCard'),options=el('div'),d=licenseInfo,p=preferences();header.appendChild(el('h1','','Configurações'));header.appendChild(el('span','caption',currentProfile().name));root.appendChild(header);root.appendChild(layout);layout.appendChild(card);layout.appendChild(options);c.appendChild(root);\ncard.appendChild(el('small','caption','ASSINATURA'));card.appendChild(el('h2','','● Ativo'));var days=Math.max(0,Math.ceil((Number(d.expires||0)*1000-Date.now())/86400000));card.appendChild(el('p','',d.expires?'Válido até '+new Date(d.expires*1000).toLocaleDateString('pt-BR')+' · '+days+' dias restantes':'Validade não informada'));var dl=el('dl');function fact(label,value){dl.appendChild(el('dt','',label));dl.appendChild(el('dd','',value))}fact('Catálogo',d.catalog_mode==='xtream'?'Xtream · sob demanda':d.catalog_v3?'M3U indexada':'Não vinculado / legado');fact('Provedor do aplicativo','WhoVision');fact('Este aparelho',d.mac||$('code').textContent);fact('Versão do player','Web V3');card.appendChild(dl);\nfunction section(title,buttons){var s=el('section','settingsSection'),grid=el('div','settingsOptions');s.appendChild(el('h3','',title));buttons.forEach(function(b){grid.appendChild(b)});s.appendChild(grid);options.appendChild(s)}\nvar update=settingsButton('↻','Atualizar lista',refreshBusy?'Atualização em andamento':'Recarregar conteúdo do provedor',refreshPlaylist);update.disabled=refreshBusy;\nsection('Lista',[update,settingsButton('☷','Minhas listas','Alternar listas vinculadas',function(){go('lists')})]);\nsection('Perfil',[settingsButton('♙','Trocar de perfil',currentProfile().name,function(){go('profiles')}),settingsButton('⌫','Limpar histórico','Continuar assistindo do perfil',clearHistory)]);\nsection('Reprodução',[settingsButton('▷','Player e buffer','Motor automático · '+({fast:'Rápido',normal:'Normal',stable:'Estável'}[p.buffer]),playerSettings),settingsButton('▣','Modo da tela',({auto:'Automático',touch:'Celular',tv:'TV'}[p.screen]),screenSettings)]);\nsection('Aplicativo',[settingsButton('↻','Recarregar aplicativo','Buscar versão publicada',function(){location.reload()}),settingsButton('ⓘ','Informações técnicas','Última reprodução',technicalSettings)]);\noptions.appendChild(el('p','settingsNotice',refreshNote));}\nfunction playlistSettings(){var c=$('content'),serial=++requestSerial;c.textContent='';c.classList.add('settingsList');c.appendChild(btn('← Configurações',function(){go('provider')}));c.appendChild(el('h1','','Minhas listas'));var profile=currentProfile(),account=el('div','accountProfile');var av=el('span','accountAvatar',avatarIcons[profile.avatar]);av.style.background=avatarColors[profile.avatar];account.appendChild(av);account.appendChild(el('strong','',profile.name));account.appendChild(btn('Trocar perfil',function(){go('profiles')},'seeAll'));c.appendChild(account);c.appendChild(el('h2','','Minhas listas'));c.appendChild(el('p','caption','Alterne entre as listas vinculadas pelo administrador.'));var msg=el('p','caption','Carregando...');c.appendChild(msg);post('playlists',{token:token}).then(function(rows){if(serial!==requestSerial||current!=='lists')return;rows=rows.filter(function(p){return p.ready});msg.textContent=rows.length?'Escolha a lista que deseja utilizar.':'Nenhuma lista liberada.';rows.forEach(function(p){var card=el('section','emptyCard'+(p.selected?' selected':''));card.appendChild(el('h2','',p.name));card.appendChild(el('p','caption',(p.mode==='xtream'?'Xtream · sob demanda':Number(p.count||0).toLocaleString('pt-BR')+' itens')+(p.selected?' · Em uso':'')));var b=btn(p.selected?'Lista atual':p.ready?'Selecionar':'Aguardando conexão',function(){b.disabled=true;post('playlists/select',{token:token,playlist:p.id}).then(function(){v3=null;rev='';current='home';nav();sync(true)}).catch(function(e){msg.textContent=e.message;b.disabled=false})},p.selected?'primary':'');b.disabled=p.selected||!p.ready;card.appendChild(b);c.appendChild(card)});if(!rows.length)c.appendChild(el('p','caption','Solicite a vinculação de uma lista ao administrador.'))}).catch(function(e){if(serial===requestSerial)msg.textContent=e.message})}\n\nfunction providerLoginForm(){var form=el('form','emptyCard'),status=el('p','caption',''),submit=el('button','primary','Conectar'),inputs={};status.setAttribute('role','status');form.id='providerLoginForm';form.appendChild(el('h2','','Conectar ao provedor'));[['provider','Provedor ou código','text'],['username','Usuário','text'],['password','Senha','password']].forEach(function(spec){var label=el('label','',spec[1]),input=el('input');input.id='connect-'+spec[0];input.type=spec[2];input.required=true;input.maxLength=256;input.autocomplete='off';label.appendChild(input);form.appendChild(label);inputs[spec[0]]=input});form.appendChild(submit);form.appendChild(status);form.onsubmit=function(e){e.preventDefault();submit.disabled=true;status.textContent='Verificando servidores...';var data={token:token,provider:inputs.provider.value.trim(),username:inputs.username.value,password:inputs.password.value};inputs.password.value='';post('provider/connect',data).then(function(j){var attempts=0;function poll(){if(++attempts>180){status.textContent='Operação ainda em processamento. Verifique o catálogo.';submit.disabled=false;return}post('provider/status',{token:token,id:j.id}).then(function(r){if(r.state==='ready'){status.textContent='Catálogo conectado.';sync(true)}else if(r.state==='failed'){status.textContent='Nenhum servidor aceitou a conexão. Confira os dados.';submit.disabled=false}else{status.textContent='Conectando ao servidor...';setTimeout(poll,2000)}}).catch(function(err){status.textContent=err.message;submit.disabled=false})}poll()}).catch(function(err){status.textContent=err.message;submit.disabled=false})};return form}function render(){if(!active||playing)return;$('content').classList.remove('settingsList');clearLivePreview();if(current==='profiles'){profileScreen();return;}if(current==='recent'){recentScreen();return;}if(current==='later'){laterScreen();return;}if(current==='provider'){settingsScreen();return}if(current==='lists'){playlistSettings();return}if(v3){if(v3.direct)renderDirect();else renderV3();return;}if(heroTimer){clearInterval(heroTimer);heroTimer=null}var c=$('content');c.textContent='';if(!items.length){c.appendChild(el('h1','','Bem-vindo ao WhoVision'));var wait=el('section','emptyCard');wait.appendChild(el('h2','','Dispositivo ativo'));wait.appendChild(el('p','caption',licenseInfo.provider_login?'Conecte a primeira lista autorizada pelo painel.':'Aguardando envio da lista pelo painel administrativo.'));if(licenseInfo.provider_login)wait.appendChild(providerLoginForm());wait.appendChild(el('p','caption','Código: '+$('code').textContent));wait.appendChild(btn('Configurações',function(){go('provider')},'primary'));wait.appendChild(btn('↻ Verificar catálogo',function(){sync(true)}));c.appendChild(wait);return}var movies=items.filter(function(i){return i.kind==='movie'}),series=items.filter(function(i){return i.kind==='series'}),live=items.filter(function(i){return i.kind==='live'});if(current==='home'&&!query){var h=el('section','hero'),high=movies.concat(series).slice(0,6);if(!high.length)high=live.slice(0,6);c.appendChild(h);drawHero(h,high);heroTimer=setInterval(function(){if(!playing&&$('detail').classList.contains('hidden')&&!h.contains(document.activeElement)){heroIndex=(heroIndex+1)%high.length;drawHero(h,high)}},8000);row(c,'Filmes em destaque',movies,false);row(c,'Séries em destaque',series,false);row(c,'TV ao vivo',live,false);row(c,'Favoritos',items.filter(favorite),false);return}var data=query?items:current==='live'?live:current==='movie'?movies:current==='series'?series:current==='sport'?live.filter(isSport):current==='fav'?items.filter(favorite):items;c.appendChild(el('h1','',query?'Buscar':({live:'TV ao vivo',movie:'Filmes',series:'Séries',sport:'Futebol e esportes',fav:'Favoritos'}[current]||'Catálogo')));if(current==='sport'&&!query)c.appendChild(el('p','caption','Canais esportivos da lista. Calendário e placares ainda não integrados.'));var bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');var groups=Array.from(new Set(data.map(function(i){return i.group})));[''].concat(groups).forEach(function(g){var o=el('option','',g||'Todas as categorias');o.value=g;sel.appendChild(o)});if(groups.indexOf(group)<0)group='';sel.value=group;sel.onchange=function(){group=sel.value;limit=60;render()};bar.appendChild(sel);c.appendChild(bar);var f=data.filter(function(i){return(!group||i.group===group)&&(!query||titleMatches(i.name+' '+i.group,query))});c.appendChild(el('p','caption',f.length+' títulos'));var grid=el('div','grid'+(current==='live'||current==='sport'?' livegrid':''));f.slice(0,limit).forEach(function(i){grid.appendChild(tile(i))});c.appendChild(grid);if(!f.length)c.appendChild(el('p','empty','Nenhum conteúdo encontrado.'));if(f.length>limit){var more=btn('Carregar mais',function(){limit+=60;render()});more.id='loadMore';c.appendChild(more)}}\nvar detailReturn=null;function details(i){if($('detail').classList.contains('hidden'))detailReturn=document.activeElement;chosen=i;var art=$('detailArt');art.style.backgroundImage=i.logo&&/^https:\\/\\//i.test(i.logo)?'linear-gradient(0deg,#15101f,transparent 45%),url('+JSON.stringify(i.logo)+')':'';$('detailSynopsis').textContent='';$('detailFacts').textContent='';$('detailPlay').textContent=i.direct&&i.kind==='series'?'Ver temporadas':'▶ Assistir';$('detailFav').style.display=i.direct&&i.kind==='episode'?'none':'';$('detailLater').style.display=laterAllowed(i)?'':'none';$('detailLater').textContent=laterHas(i)?'Remover de Assistir mais tarde':'＋ Assistir mais tarde';$('detailTitle').textContent=i.name;$('detailGroup').textContent=i.group;$('detailType').textContent=i.kind==='live'?'TV ao vivo':i.kind==='movie'?'Filme':'Série';$('detailFav').textContent=favorite(i)?'♥ Remover favorito':'♡ Favoritar';show('detail',true);$('detailPlay').focus();if(i.direct&&(i.kind==='movie'||i.kind==='series')){$('detailSynopsis').textContent='Carregando informações…';directPost('details',{kind:i.kind,category:i.category,id:i.id}).then(function(d){if(chosen!==i||$('detail').classList.contains('hidden'))return;$('detailType').textContent=i.kind==='movie'?'Filme':'Série';[['Ano',d.year],['Gênero',d.genre],['Duração',d.duration],['Nota do provedor',d.rating]].forEach(function(pair){if(!pair[1])return;var fact=el('div','detailFact');fact.appendChild(el('small','caption',pair[0]));fact.appendChild(el('strong','',pair[1]));$('detailFacts').appendChild(fact)});$('detailSynopsis').textContent=[d.plot,d.cast?'Elenco: '+d.cast:'',d.director?'Direção: '+d.director:''].filter(Boolean).join('\\n\\n')||'Sinopse não disponibilizada pelo provedor.'}).catch(function(){if(chosen===i&&!$('detail').classList.contains('hidden'))$('detailSynopsis').textContent='Informações adicionais indisponíveis.'})}}\nvar resumeSeek=0,resumeReady=false,lastResumeWrite=0;\nfunction resumeKey(i){if(!i||!i.version||i.kind==='live')return '';if(i.direct&&i.kind==='movie')return 'x|'+i.version+'|movie|'+i.category+'|'+i.id;if(i.direct&&i.kind==='episode'&&i.series_id&&i.id)return 'x|'+i.version+'|episode|'+i.category+'|'+i.series_id+'|'+i.id;if(!i.direct&&i.seq)return 'm|'+i.version+'|'+i.seq;return ''}\nfunction readRecent(){try{var d=JSON.parse(localStorage.getItem(profileKey('wv_recent_v1'))||'{}');return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}catch(e){return {}}}\nfunction writeRecent(d){try{Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)}).slice(100).forEach(function(k){delete d[k]});localStorage.setItem(profileKey('wv_recent_v1'),JSON.stringify(d));return true}catch(e){return false}}\nfunction readResume(){try{var d=JSON.parse(localStorage.getItem(profileKey('wv_resume_v1'))||'{}');return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}catch(e){return {}}}\nfunction writeResume(d){try{var keys=Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)});keys.slice(100).forEach(function(k){delete d[k]});localStorage.setItem(profileKey('wv_resume_v1'),JSON.stringify(d))}catch(e){}}\nfunction saveResume(force){if(!playing||!chosen||!resumeReady)return;var key=resumeKey(chosen),v=$('video'),pos=v.currentTime,dur=v.duration,now=Date.now();if(!key||!isFinite(pos)||!isFinite(dur)||dur<=0||(!force&&now-lastResumeWrite<5000))return;\nvar complete=v.ended||pos>=dur-5,d=readResume();if(pos<10&&!complete)return;lastResumeWrite=now;var i=chosen,record={version:i.version,kind:i.kind,direct:!!i.direct,id:i.id,seq:i.seq,category:i.category,series_id:i.series_id,seriesName:i.seriesName,season:i.season,episode:i.episode,name:String(i.name||'').slice(0,200),group:String(i.group||'').slice(0,120),position:pos,duration:dur,updated:now};var recent=readRecent();recent[key]=Object.assign({},record,{completed:!!complete});writeRecent(recent);if(complete){if(d[key]){delete d[key];writeResume(d)}return}d[key]=record;writeResume(d)}\nfunction resumeItem(i){if(!active||!v3||i.version!==v3.version)return;var copy=Object.assign({},i,{resumeAt:i.position});if(i.direct&&i.kind==='episode'){var serial=++playSerial;directPost('resolve',{kind:'series',category:i.category,id:i.series_id}).then(function(d){if(!active||serial!==playSerial)return null;return directPost('episodes',{item_token:d.token})}).then(function(rows){if(!rows||!active||serial!==playSerial)return;var ep=rows.find(function(e){return String(e.id)===String(i.id)});if(!ep)throw Error('Episódio indisponível nesta lista.');play(Object.assign(copy,ep,{direct:true,category:i.category,version:i.version,seriesName:i.seriesName}))}).catch(function(e){if(serial===playSerial){details(i);$('detailType').textContent=e.message}});return}play(copy)}\nfunction recentScreen(){if(heroTimer){clearInterval(heroTimer);heroTimer=null}++requestSerial;var c=$('content');c.textContent='';c.appendChild(el('h1','','Vistos por último'));c.appendChild(el('p','caption','Perfil: '+currentProfile().name+' · Lista atual'));var d=readRecent(),rows=Object.keys(d).map(function(k){return d[k]}).filter(function(i){return v3&&i&&i.version===v3.version}).sort(function(a,b){return b.updated-a.updated});if(!rows.length)c.appendChild(el('p','caption','Nenhum conteúdo visto nesta versão da lista.'));var grid=el('div','grid');rows.forEach(function(i){var b=btn('',function(){resumeItem(Object.assign({},i,{position:i.completed?0:i.position}))},'tile');b.appendChild(el('div','poster','▶'));b.appendChild(el('strong','name',i.seriesName||i.name));b.appendChild(el('small','caption',(i.kind==='episode'?'T'+i.season+' E'+i.episode+' · ':'')+(i.completed?'Concluído':Math.floor(i.position/60)+' min')));grid.appendChild(b)});c.appendChild(grid);if(rows.length)c.appendChild(btn('Limpar vistos por último',function(){settingsModal('Limpar vistos por último',function(body){body.appendChild(el('p','','Apagar os vistos por último da lista atual deste perfil? Continuar assistindo e favoritos serão preservados.'));body.appendChild(btn('Confirmar limpeza',function(){var all=readRecent();Object.keys(all).forEach(function(k){if(v3&&all[k].version===v3.version)delete all[k]});if(!writeRecent(all)){body.appendChild(el('p','','Não foi possível salvar.'));return}closeSettings();recentScreen()},'primary'))})}))}\nfunction continueRow(parent){if(!v3)return;var version=v3.version,d=readResume(),records=Object.keys(d).map(function(k){return {key:k,item:d[k]}}).filter(function(r){return r.item&&r.item.version===version&&r.item.duration>0&&r.item.position>0&&r.item.position<r.item.duration}).sort(function(a,b){return b.item.updated-a.item.updated});if(!records.length)return;\nvar section=el('section','section continueSection'),head=el('div','sectionHead');head.appendChild(el('h2','','Continue assistindo'));section.appendChild(head);var rail=el('div','continueRail');section.appendChild(rail);parent.appendChild(section);\nrecords.forEach(function(r,index){var i=r.item,card=el('div','continueCard'),b=btn('',function(){resumeItem(i)},'continueTile'),art=el('div','continueArt');art.appendChild(el('span','continuePlay','▶'));var track=el('div','continueTrack'),bar=el('div','continueFill');bar.style.width=Math.max(0,Math.min(100,100*i.position/i.duration))+'%';track.appendChild(bar);art.appendChild(track);b.appendChild(art);b.appendChild(el('strong','continueName',i.seriesName||i.name));var remain=Math.ceil((i.duration-i.position)/60),label=i.kind==='episode'?'T'+i.season+' · E'+i.episode+' · ':'';b.appendChild(el('small','caption',label+'Faltam '+remain+' min'));card.appendChild(b);var remove=btn('×',function(){var current=readResume();delete current[r.key];writeResume(current);card.remove();if(!rail.children.length)section.remove()},'resumeRemove');remove.setAttribute('aria-label','Remover '+i.name+' de Continue assistindo');card.appendChild(remove);rail.appendChild(card);\nif(index<12){var kind=i.kind==='episode'?'series':'movie',id=i.kind==='episode'?i.series_id:i.id;var hydrate=function(){if(!art.isConnected||!v3||v3.version!==version)return;var lookup=i.direct?directPost('resolve',{kind:kind,category:i.category,id:id}):pageV3('','','',i.seq-1,1).then(function(d){return d.items.find(function(row){return row.seq===i.seq})||{}});lookup.then(function(item){if(!art.isConnected||!v3||v3.version!==version)return;if(item.logo&&/^https:\\/\\//i.test(item.logo)){var img=el('img');img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.src=item.logo;img.onerror=function(){img.remove()};art.insertBefore(img,art.firstChild)}}).catch(function(){})};setTimeout(hydrate,index*150)}\n})\n}\nvar mediaLoads={};\nfunction loadMediaLibrary(name){if(mediaLoads[name])return mediaLoads[name];mediaLoads[name]=new Promise(function(resolve,reject){var script=el('script');script.src='/media/'+name+'.min.js';script.onload=resolve;script.onerror=function(){delete mediaLoads[name];script.remove();reject(Error('Motor de reprodução indisponível.'))};document.head.appendChild(script)});return mediaLoads[name]}\nfunction bufferProfile(mode,isLive){var modes={fast:{vod:8,live:6,max:15,mb:12,back:6,stash:false,stashKB:256,cleanupMax:12,cleanupMin:6},normal:{vod:18,live:12,max:30,mb:20,back:10,stash:false,stashKB:384,cleanupMax:20,cleanupMin:10},stable:{vod:30,live:20,max:45,mb:32,back:15,stash:true,stashKB:768,cleanupMax:30,cleanupMin:15}};var p=modes[mode]||modes.normal;return {target:isLive?p.live:p.vod,max:p.max,bytes:p.mb*1024*1024,back:p.back,stash:p.stash,stashBytes:p.stashKB*1024,cleanupMax:p.cleanupMax,cleanupMin:p.cleanupMin}}\nfunction detachMedia(v){if(v._wvBufferCleanup){v._wvBufferCleanup();v._wvBufferCleanup=null}v._wvMediaEpoch=(v._wvMediaEpoch||0)+1;clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;if(v._wvError){v.removeEventListener('error',v._wvError);v._wvError=null}if(v._wvOpened){v.removeEventListener('playing',v._wvOpened);v._wvOpened=null}v.onwaiting=null;var engine=v._wvMediaEngine;v._wvMediaEngine=null;if(engine){try{engine.destroy()}catch(e){}}v.pause();v.removeAttribute('src');v.load()}\nfunction attachMedia(v,url,isLive,onMessage,onFailure){detachMedia(v);var epoch=v._wvMediaEpoch,prefs=preferences(),started=Date.now(),profile=bufferProfile(prefs.buffer,isLive),metric={format:'HTML5',waits:0,mode:prefs.buffer,live:!!isLive,bufferAhead:null,maxBufferAhead:null,stallMs:0};if(v===$('video'))lastMedia=metric;v._wvMetric=metric;v.classList.toggle('wv-live-cover',!!isLive&&prefs.fit==='cover');v._wvOpened=function(){v._wvOpened=null;clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;if(v._wvMediaEpoch===epoch){metric.failure=null;metric.openMs=Date.now()-started;metric.width=v.videoWidth;metric.height=v.videoHeight;if(prefs.timing)onMessage('Abertura: '+(metric.openMs/1000).toFixed(2)+' s')}};v.addEventListener('playing',v._wvOpened,{once:true});var waitingSince=null;function sampleBuffer(){if(!valid())return;try{var t=v.currentTime,r=v.buffered,ahead=0;for(var n=0;n<r.length;n++){if(r.start(n)<=t&&r.end(n)>=t){ahead=Math.max(0,r.end(n)-t);break}}metric.bufferAhead=ahead;metric.maxBufferAhead=Math.max(metric.maxBufferAhead||0,ahead)}catch(e){}}function finishWaiting(){if(waitingSince!==null){metric.stallMs+=Math.max(0,Date.now()-waitingSince);waitingSince=null}}function resumed(){finishWaiting();sampleBuffer()}v.onwaiting=function(){if(valid()&&!v.paused){metric.waits++;if(metric.openMs!==undefined&&waitingSince===null)waitingSince=Date.now();sampleBuffer()}};v.addEventListener('progress',sampleBuffer);v.addEventListener('playing',resumed);v.addEventListener('pause',finishWaiting);v._wvBufferCleanup=function(){finishWaiting();v.removeEventListener('progress',sampleBuffer);v.removeEventListener('playing',resumed);v.removeEventListener('pause',finishWaiting)};function valid(){return v._wvMediaEpoch===epoch}function msg(t){if(valid())onMessage(t)}var failed=false;function fail(t,transient,code){if(!valid()||failed)return;failed=true;metric.failure=code||'START';clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;msg(t);if(onFailure)onFailure(t,!!transient)}v._wvError=function(){var code=v.error&&v.error.code;if(code===1)return;fail('Não foi possível reproduzir a transmissão. Verifique a conexão ou o formato.',code===2,code===2?'NETWORK':code===3?'DECODE':code===4?'FORMAT':'START')};v.addEventListener('error',v._wvError);v._wvStartupTimer=setTimeout(function(){fail('A transmissão demorou para abrir.',true,'TIMEOUT')},25000);function start(){if(!valid()||failed)return;var promise=v.play();if(promise&&promise.catch)promise.catch(function(e){if(valid()&&e.name!=='AbortError'){if(e.name==='NotAllowedError'){clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;metric.failure='AUTOPLAY';msg('Pressione reproduzir para iniciar.')}else fail('Não foi possível iniciar a reprodução.',false)}})}\nvar parsed;try{parsed=new URL(url);if(!/^https?:$/.test(parsed.protocol))throw Error()}catch(e){fail('Endereço de mídia inválido.',false,'ADDRESS');return}var path=parsed.pathname.toLowerCase(),hls=/\\.m3u8$/.test(path),ts=/\\.ts$/.test(path);\nif(location.protocol==='https:'&&parsed.protocol==='http:'){fail('Origem HTTP: use HTTPS no provedor ou o player nativo MSX.',false,'HTTP');return}\nif(hls&&v.canPlayType('application/vnd.apple.mpegurl')){metric.format='HLS nativo';v.src=url;start();return}\nif(hls||ts){var name=hls?'hls':'mpegts';metric.format=hls?'HLS.js':'mpegts.js';loadMediaLibrary(name).then(function(){if(!valid()||failed)return;if(hls){if(!window.Hls||!Hls.isSupported())throw Error('HLS não suportado neste navegador.');var player=new Hls({enableWorker:false,debug:false,maxBufferLength:profile.target,maxMaxBufferLength:profile.max,maxBufferSize:profile.bytes,backBufferLength:profile.back});v._wvMediaEngine=player;player.on(Hls.Events.ERROR,function(_,data){if(valid()&&data.fatal){fail('Não foi possível abrir HLS. Verifique a conexão e o provedor.',data.type===Hls.ErrorTypes.NETWORK_ERROR,data.type===Hls.ErrorTypes.NETWORK_ERROR?'NETWORK':'DECODE');try{player.destroy()}catch(e){}v._wvMediaEngine=null}});player.on(Hls.Events.MANIFEST_PARSED,start);player.attachMedia(v);player.loadSource(url)}else{if(!window.mpegts||!mpegts.isSupported()||(isLive&&!mpegts.getFeatureList().mseLivePlayback))throw Error('MPEG-TS não suportado neste navegador.');if(mpegts.LoggingControl)mpegts.LoggingControl.enableAll=false;var player=mpegts.createPlayer({type:'mpegts',isLive:!!isLive,url:url,cors:true,withCredentials:false},{enableWorker:false,enableStashBuffer:profile.stash,stashInitialSize:profile.stashBytes,autoCleanupSourceBuffer:true,autoCleanupMaxBackwardDuration:profile.cleanupMax,autoCleanupMinBackwardDuration:profile.cleanupMin});v._wvMediaEngine=player;player.on(mpegts.Events.ERROR,function(type){if(valid()){fail('Não foi possível abrir MPEG-TS. Verifique a conexão e o provedor.',type===mpegts.ErrorTypes.NETWORK_ERROR,type===mpegts.ErrorTypes.NETWORK_ERROR?'NETWORK':'DECODE');try{player.destroy()}catch(e){}v._wvMediaEngine=null}});player.attachMediaElement(v);player.load();start()}}).catch(function(){fail('Motor de mídia indisponível neste navegador.',false,'ENGINE')});return}\nv.src=url;start()}\nvar playbackRetryTimer=null,autoRetryCount=0,retryPosition=0,retryBusy=false;\nfunction clearPlaybackRetry(){clearTimeout(playbackRetryTimer);playbackRetryTimer=null;retryBusy=false;$('playRetry').disabled=false;show('playRetry',false)}\nfunction startFullMedia(url){var v=$('video');show('playRetry',false);attachMedia(v,url,chosen.kind==='live',function(message){$('playMsg').textContent=message},function(message,transient){if(!playing||!active||!chosen)return;clearCinemaIdle();clearMarathon();var pos=Number(v.currentTime);if(chosen.kind!=='live'&&resumeReady&&isFinite(pos)&&pos>0)retryPosition=pos;saveResume(true);show('playRetry',true);if(transient&&autoRetryCount<2){autoRetryCount++;var delay=autoRetryCount*1500;$('playMsg').textContent=message+' Reconectando ('+autoRetryCount+'/2)…';clearTimeout(playbackRetryTimer);playbackRetryTimer=setTimeout(function(){playbackRetryTimer=null;retryPlayback()},delay)}else $('playMsg').textContent=message+' Tente novamente ou volte ao catálogo.'})}\nfunction retryPlayback(){if(!active||!playing||!chosen||retryBusy)return;clearMarathon();clearTimeout(playbackRetryTimer);playbackRetryTimer=null;retryBusy=true;$('playRetry').disabled=true;var item=chosen,serial=++playSerial,v=$('video');if(item.kind!=='live'&&resumeReady&&isFinite(v.currentTime)&&v.currentTime>0)retryPosition=v.currentTime;saveResume(true);resumeReady=false;detachMedia(v);$('playMsg').textContent='Verificando licença e reabrindo transmissão…';\n function valid(){return active&&playing&&chosen===item&&serial===playSerial}\n function directToken(){if(item.kind==='episode'&&item.series_id)return directPost('resolve',{kind:'series',category:item.category,id:item.series_id}).then(function(d){return directPost('episodes',{item_token:d.token})}).then(function(rows){var ep=rows.find(function(e){return String(e.id)===String(item.id)});if(!ep)throw Error('Episódio indisponível.');return ep.token});if(item.kind==='episode')return Promise.resolve(item.token);return directPost('resolve',{kind:item.kind,category:item.category,id:item.id}).then(function(d){return d.token})}\n post('status',{token:token,catalog:false,supports_v3:true,supports_xtream:true}).then(function(d){if(!valid())return null;if(d.status!=='active'||d.revision!==rev){stop();lastMedia={};sync(true);return null}if(item.direct)return directToken().then(function(t){if(!valid())return null;return directPost('play',{item_token:t,category:item.category})});if(item.seq&&item.version)return post('catalog/play',{token:token,version:item.version,seq:item.seq});return {url:item.url}}).then(function(d){if(!d||!valid())return;retryBusy=false;$('playRetry').disabled=false;item.url=d.url;if(item.viewTicket&&d.view_ticket)item.viewTicket=d.view_ticket;resumeSeek=item.kind==='live'?0:retryPosition;resumeReady=false;startFullMedia(d.url)}).catch(function(e){if(!valid())return;retryBusy=false;lastMedia.failure=e.code===401||e.code===403?'AUTH':e.code===409?'REVISION':'SERVICE';$('playRetry').disabled=false;show('playRetry',true);$('playMsg').textContent='Não foi possível reabrir a transmissão. Tente novamente ou volte ao catálogo.';if(e.code===401||e.code===403)sync(true)})\n}\nvar marathonSession=null,marathonTimer=null;\nvar cinemaIdleTimer=null,sleepTimer=null,sleepDeadline=0;\nfunction clearCinemaIdle(){clearTimeout(cinemaIdleTimer);cinemaIdleTimer=null;$('play').classList.remove('cinemaIdle')}\nfunction cinemaCanHide(){var video=$('video');return $('settingsModal').classList.contains('hidden')&&playing&&preferences().cinema&&!video.paused&&!video.ended&&$('playRetry').classList.contains('hidden')&&$('marathonPanel').classList.contains('hidden')&&!retryBusy}\nfunction wakeCinema(){clearCinemaIdle();if(!cinemaCanHide())return;cinemaIdleTimer=setTimeout(function(){cinemaIdleTimer=null;if(!cinemaCanHide())return;var root=$('play'),video=$('video');if(root.contains(document.activeElement)&&document.activeElement!==video)video.focus();root.classList.add('cinemaIdle')},4000)}\nfunction updateCinema(){var enabled=playing&&preferences().cinema;$('play').classList.toggle('cinemaMode',enabled);$('cinemaToggle').setAttribute('aria-pressed',enabled?'true':'false');$('cinemaToggle').textContent=enabled?'Sair do Modo Cinema':'Modo Cinema';wakeCinema()}\nfunction clearSleep(){clearTimeout(sleepTimer);sleepTimer=null;sleepDeadline=0;$('sleepSelect').value='0'}\nfunction setSleep(minutes){clearSleep();if(!playing||[15,30,60,90].indexOf(minutes)<0)return false;sleepDeadline=Date.now()+minutes*60000;var deadline=sleepDeadline,pid=profileId;$('sleepSelect').value=String(minutes);sleepTimer=setTimeout(function(){if(playing&&profileId===pid&&sleepDeadline===deadline){clearSleep();$('back').click()}},minutes*60000);return true}\nfunction clearCinema(){clearCinemaIdle();clearSleep();$('play').classList.remove('cinemaMode');$('cinemaToggle').setAttribute('aria-pressed','false')}\n\nfunction nextSeriesEpisode(rows,item){if(!Array.isArray(rows)||!item||!item.series_id)return null;function numeric(v){return /^\\d{1,8}$/.test(String(v))?Number(v):null}var seen=Object.create(null),valid=rows.filter(function(e){if(!e||String(e.series_id)!==String(item.series_id)||!e.id||seen[e.id]||numeric(e.season)===null||numeric(e.episode)===null)return false;seen[e.id]=true;return true}).sort(function(a,b){return numeric(a.season)-numeric(b.season)||numeric(a.episode)-numeric(b.episode)||String(a.id).localeCompare(String(b.id))});var n=valid.findIndex(function(e){return String(e.id)===String(item.id)});if(n<0||n+1>=valid.length)return null;var current=valid[n],next=valid[n+1];if(numeric(next.season)===numeric(current.season)&&numeric(next.episode)===numeric(current.episode))return null;return next}\nfunction updateMarathonToggle(){var eligible=!!(chosen&&chosen.direct&&chosen.kind==='episode'&&chosen.series_id),enabled=preferences().marathon;show('marathonToggle',eligible);$('marathonToggle').textContent='Maratona: '+(enabled?'ativada':'desativada');$('marathonToggle').setAttribute('aria-pressed',enabled?'true':'false')}\nfunction clearMarathon(){clearTimeout(marathonTimer);marathonTimer=null;marathonSession=null;$('marathonNext').disabled=false;show('marathonPanel',false)}\nfunction validMarathon(m){return marathonSession===m&&active&&playing&&$('video').ended&&chosen===m.item&&profileId===m.profile&&v3&&v3.direct&&v3.version===m.version&&playSerial===m.serial&&preferences().marathon}\nfunction beginMarathon(){var video=$('video'),item=chosen;if(!active||!playing||!video.ended||!item||!item.direct||item.kind!=='episode'||!item.series_id||!v3||!v3.direct||item.version!==v3.version||!preferences().marathon||marathonSession)return;\n var m={item:item,profile:profileId,version:v3.version,serial:playSerial,next:null,starting:false};marathonSession=m;directPost('resolve',{kind:'series',category:item.category,id:item.series_id}).then(function(d){if(!validMarathon(m))return null;return directPost('episodes',{item_token:d.token})}).then(function(rows){if(!validMarathon(m))return;var next=nextSeriesEpisode(rows,item);if(!next){clearMarathon();$('playMsg').textContent='Não há próximo episódio disponível.';return}m.next=next;m.deadline=Date.now()+10000;$('marathonTitle').textContent='Próximo: T'+next.season+' E'+next.episode+' · '+next.name;show('marathonPanel',true);wakeCinema();$('marathonCancel').focus();function tick(){if(!validMarathon(m))return;var left=Math.max(0,Math.ceil((m.deadline-Date.now())/1000));$('marathonCountdown').textContent='Reprodução em '+left+' s';if(!left){advanceMarathon(m);return}marathonTimer=setTimeout(tick,250)}tick()}).catch(function(){if(validMarathon(m)){clearMarathon();$('playMsg').textContent='Não foi possível consultar o próximo episódio.'}})}\nfunction advanceMarathon(m){if(!m||!validMarathon(m)||!m.next||m.starting)return;m.starting=true;clearTimeout(marathonTimer);marathonTimer=null;$('marathonCountdown').textContent='Verificando licença…';$('marathonNext').disabled=true;\n post('status',{token:token,catalog:false,supports_v3:true,supports_xtream:true}).then(function(d){if(!validMarathon(m))return null;if(d.status!=='active'||d.revision!==m.version){stop();sync(true);return null}return directPost('play',{item_token:m.next.token,category:m.item.category})}).then(function(d){if(!d||!validMarathon(m))return;if(!d.url)throw Error('Transmissão indisponível');var next=Object.assign({},m.next,{direct:true,version:m.version,category:m.item.category,seriesName:m.item.seriesName,group:'Temporada '+m.next.season,url:d.url,viewTicket:d.view_ticket});clearMarathon();$('marathonNext').disabled=false;play(next)}).catch(function(e){if(validMarathon(m)){clearMarathon();$('marathonNext').disabled=false;$('playMsg').textContent='Não foi possível abrir o próximo episódio.';if(e.code===401||e.code===403||e.code===409)sync(true)}})}\nfunction stop(){dismissSettings();clearCinema();clearMarathon();clearPlaybackRetry();saveResume(true);clearLivePreview();playSerial++;requestSerial++;playing=false;var v=$('video');detachMedia(v);show('play',false)}\nfunction play(i){if(!active||!i)return;if(i.version&&(!v3||i.version!==v3.version)){show('detail',false);sync(true);return;}if(i.direct&&!i.url){if(!i.resolved&&(!i.token||i.kind!=='episode')){var lookup=++playSerial;directPost('resolve',{kind:i.kind,category:i.category,id:i.id}).then(function(d){if(active&&lookup===playSerial)play(Object.assign({},i,d,{resolved:true}))}).catch(function(e){if(lookup===playSerial){$('detailType').textContent=e.message;show('detail',true)}});return;}if(i.kind==='series'){directEpisodes(i);return}var serial=++playSerial;directPost('play',{item_token:i.token,category:i.category}).then(function(d){if(active&&serial===playSerial)play(Object.assign({},i,{url:d.url,viewTicket:d.view_ticket}))}).catch(function(e){if(serial===playSerial){$('detailType').textContent=e.message;show('detail',true)}});return;}if(i.seq&&i.version&&!i.url){var serial=++playSerial;post('catalog/play',{token:token,version:i.version,seq:i.seq}).then(function(d){if(active&&serial===playSerial){var copy=Object.assign({},i,{url:d.url});play(copy)}}).catch(function(e){if(serial===playSerial){$('detailType').textContent='Não foi possível abrir: '+e.message;show('detail',true)}});return;}clearMarathon();clearPlaybackRetry();autoRetryCount=0;retryPosition=Number(i.resumeAt||0);clearLivePreview();chosen=i;lastResumeWrite=0;resumeSeek=Number(i.resumeAt||0);resumeReady=false;show('detail',false);playing=true;show('catalog',false);show('play',true);$('playTitle').textContent=i.name;updateMarathonToggle();updateCinema();$('playFav').style.display=i.direct&&i.kind==='episode'?'none':'';$('playFav').textContent=favorite(i)?'♥ Favorito':'♡ Favoritar';$('playMsg').textContent='Carregando transmissão...';startFullMedia(i.url);$('back').focus()}\nfunction pageV3(kind,category,q,cursor,lim){var args={token:token,version:v3.version,after:cursor||0,limit:lim||60};if(kind)args.kind=kind;if(category)args.category=category;if(q)args.query=q;return post('catalog/page',args).then(function(d){d.items=d.items.map(function(i){i.group=i.category;i.version=d.version;return i});return d})}\nfunction resetPage(){after=0;history=[]}\nfunction directPost(action,args){return post('xtream/'+action,Object.assign({token:token,version:v3.version},args))}\nfunction renderDirect(){if(!active||playing||!v3||!v3.direct)return;var serial=++requestSerial,c=$('content');if(heroTimer){clearInterval(heroTimer);heroTimer=null}c.textContent='';function valid(){return serial===requestSerial&&active&&v3&&v3.direct&&!playing}\nvar kind=current==='series'?'series':current==='live'||current==='sport'?'live':'movie';\nif(current==='surprise'){surpriseScreen(c,valid);return}if(query){renderDirectSearch(c,valid);return}if(current==='fav'){c.appendChild(el('h1','','Favoritos'));var f=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.direct&&i.version===v3.version});if(!f.length)c.appendChild(el('p','caption','Nenhum favorito nesta lista.'));var fg=el('div','grid');f.forEach(function(i){fg.appendChild(tile(i))});c.appendChild(fg);return}if(current==='home'){directHome(c,valid);return}if(kind==='live'){liveCinema(c,valid);return}\nvodCinema(c,valid,kind)}\nvar vodOrder='provider',vodFilter='',vodFocus='';\nfunction vodCinema(c,valid,kind){\nvar shell=el('div','vodCinema'),sidebar=el('aside','vodCategories'),main=el('section','vodMain'),heading=el('h1','',kind==='series'?'Séries':'Filmes'),focus=vodFocus;vodFocus='';\nsidebar.setAttribute('aria-label','Categorias de '+(kind==='series'?'séries':'filmes'));sidebar.appendChild(el('h2','','Categorias'));var filter=el('input','search categoryFilter');filter.placeholder='Filtrar categorias';filter.setAttribute('aria-label','Filtrar categorias');filter.value=vodFilter;sidebar.appendChild(filter);var catList=el('div','liveScroll');sidebar.appendChild(catList);\nvar header=el('div','vodHeader'),headingBox=el('div','vodHeading');headingBox.appendChild(el('span','vodEyebrow',kind==='series'?'SÉRIES':'FILMES'));headingBox.appendChild(heading);header.appendChild(headingBox);var order=el('select');order.setAttribute('aria-label','Ordem da lista');[['provider','Ordem da lista'],['az','A–Z'],['za','Z–A'],['recent','Recém-adicionados · 30 dias']].forEach(function(p){var o=el('option','',p[1]);o.value=p[0];order.appendChild(o)});order.value=vodOrder;order.onchange=function(){vodOrder=order.value;vodFocus='order';resetPage();render()};header.appendChild(order);main.appendChild(header);\nvar msg=el('p','caption vodCount','Carregando categorias…');msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');main.appendChild(msg);var grid=el('div','grid vodGrid');grid.setAttribute('aria-label','Títulos da categoria');main.appendChild(grid);var controls=el('div','toolbar vodPagination');main.appendChild(controls);shell.appendChild(sidebar);shell.appendChild(main);c.appendChild(shell);\nfunction restore(target){if(!valid()||!target)return;var focused=document.activeElement;if(focused===document.body||focused===c||!focused||!focused.isConnected)target.focus()}\nif(focus==='order')restore(order);\ndirectPost('categories',{kind:kind}).then(function(cats){if(!valid())return;if(!cats.length){msg.textContent='Nenhuma categoria disponível.';return}if(!cats.some(function(x){return x.id===group}))group=cats[0].id;\nfunction drawCats(){catList.textContent='';var visible=cats.filter(function(x){return titleMatches(x.name,filter.value)});visible.forEach(function(cat){var selected=group===cat.id,b=btn('',function(){group=cat.id;vodFocus='category';resetPage();render()},'categoryButton'+(selected?' selected':''));b.setAttribute('aria-pressed',selected?'true':'false');b.appendChild(el('span','vodCategoryName',cat.name));if(selected)b.appendChild(el('span','vodCategoryMark','›'));catList.appendChild(b)});if(!visible.length)catList.appendChild(el('p','caption','Nenhuma categoria encontrada.'))}\nfilter.oninput=function(){vodFilter=filter.value;drawCats()};drawCats();if(focus==='category')restore(catList.querySelector('.selected'));var cat=cats.find(function(x){return x.id===group});heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+cat.name;msg.textContent='Carregando conteúdos…';return directPost('page',{kind:kind,category:group,after:after,limit:60,order:vodOrder}).then(function(d){if(!valid())return;msg.textContent=d.items.length?(after+1).toLocaleString('pt-BR')+'–'+(after+d.items.length).toLocaleString('pt-BR')+' de '+d.count.toLocaleString('pt-BR')+' títulos':(vodOrder==='recent'?'Nenhum título com data de inclusão válida nos últimos 30 dias nesta categoria.':'Nenhum título nesta categoria.');d.items.forEach(function(i){i.direct=true;i.version=d.version;i.group=cat.name;grid.appendChild(tile(i))});if(history.length)controls.appendChild(btn('← Anterior',function(){after=history.pop();vodFocus='grid';render()}));if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;vodFocus='grid';render()},'primary'));if(focus==='grid')restore(grid.querySelector('.tile')||order)})}).catch(function(e){if(valid()){msg.textContent='Não foi possível carregar: '+e.message;controls.appendChild(btn('Tentar novamente',function(){vodFocus='grid';render()},'primary'))}})\n}\nvar livePreview=null,livePreviewSerial=0,livePreviewTimer=null;\nfunction clearLivePreview(){livePreviewSerial++;clearTimeout(livePreviewTimer);livePreviewTimer=null;if(livePreview){livePreview.onplaying=null;livePreview.onerror=null;detachMedia(livePreview);livePreview=null}}\nfunction liveCinema(c,valid){\nclearLivePreview();var shell=el('div','liveCinema'),left=el('aside','liveCategories'),middle=el('section','liveChannels'),right=el('section','livePreview');shell.appendChild(left);shell.appendChild(middle);shell.appendChild(right);c.appendChild(shell);\nvar title=el('h2','','Categorias'),list=el('div','liveScroll'),head=el('h2','','TV ao vivo'),channels=el('div','liveScroll'),status=el('p','caption','Carregando categorias…');left.appendChild(title);left.appendChild(list);middle.appendChild(head);middle.appendChild(status);middle.appendChild(channels);\nright.appendChild(el('div','previewEmpty','Selecione um canal para visualizar.'));right.appendChild(el('p','caption','A programação depende do EPG disponibilizado pelo provedor.'));\nfunction preview(i,b){clearLivePreview();var serial=livePreviewSerial;function selected(){return valid()&&serial===livePreviewSerial&&current!=='home'}Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),function(x){x.classList.toggle('selected',x===b)});right.textContent='';var v=el('video','previewVideo');v.controls=true;v.playsInline=true;v.preload='none';livePreview=v;right.appendChild(v);right.appendChild(el('h2','',i.name));right.appendChild(el('p','caption',i.group));var msg=el('p','caption','Preparando canal…');msg.setAttribute('role','status');right.appendChild(msg);var actions=el('div','heroActions');actions.appendChild(btn('▶ Tela cheia',function(){if(!selected())return;clearLivePreview();msg.textContent='Abrindo em tela cheia…';play(i)},'primary'));actions.appendChild(btn(favorite(i)?'♥ Favorito':'♡ Favoritar',function(){toggleFav(i);this.textContent=favorite(i)?'♥ Favorito':'♡ Favoritar'}));right.appendChild(actions);var guide=el('div','epgGuide');guide.appendChild(el('h3','','Programação'));var gm=el('p','caption','Consultando programação…');guide.appendChild(gm);right.appendChild(guide);livePreviewTimer=setTimeout(function(){livePreviewTimer=null;if(!selected())return;msg.textContent='Abrindo prévia…';directPost('epg',{category:i.category,id:i.id}).then(function(rows){if(!valid()||serial!==livePreviewSerial)return;gm.textContent=rows.length?'':'Sem programação disponível.';var now=Date.now()/1000;function fmt(t,label){return t?new Date(t*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}):(label||'Horário não informado')}rows.forEach(function(ep){var current=ep.start&&ep.end&&ep.start<=now&&now<ep.end;var line=el('div','epgEntry'+(current?' onAir':''));line.appendChild(el('small','caption',fmt(ep.start,ep.start_label)+' – '+fmt(ep.end,ep.end_label)+(current?' · Agora':'')));line.appendChild(el('strong','',ep.title||'Programa sem título'));if(ep.description)line.appendChild(el('p','caption',ep.description));guide.appendChild(line)})}).catch(function(){if(valid()&&serial===livePreviewSerial)gm.textContent='Guia não disponibilizado pelo provedor.'});\ndirectPost('resolve',{kind:'live',category:i.category,id:i.id}).then(function(d){if(!valid()||serial!==livePreviewSerial)return null;return directPost('play',{item_token:d.token})}).then(function(d){if(!d||!valid()||serial!==livePreviewSerial)return;attachMedia(v,d.url,true,function(message){if(selected())msg.textContent=message});v.onplaying=function(){if(selected())msg.textContent=''}}).catch(function(){if(selected())msg.textContent='Não foi possível abrir este canal. Selecione-o novamente ou tente em tela cheia.'})},180)}\ndirectPost('categories',{kind:'live'}).then(function(cats){if(!valid())return;if(current==='sport')cats=cats.filter(function(cat){return /futebol|esport|sport|premiere|jogos|nba|espn|soccer/i.test(cat.name)});if(!cats.length){status.textContent='Nenhuma categoria disponível.';return}if(!cats.some(function(x){return x.id===group}))group=cats[0].id;cats.forEach(function(cat){var b=btn(cat.name,function(){group=cat.id;resetPage();render()},'categoryButton'+(group===cat.id?' selected':''));list.appendChild(b)});var cat=cats.find(function(x){return x.id===group});head.textContent=cat.name;status.textContent='Carregando canais…';return directPost('page',{kind:'live',category:group,after:after,limit:60}).then(function(d){if(!valid())return;status.textContent=d.count+' canais';d.items.forEach(function(i){i.direct=true;i.version=d.version;i.group=cat.name;var b=btn('',function(){preview(i,b)},'channelButton');if(i.logo&&/^https:\\/\\//i.test(i.logo)){var img=el('img');img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.src=i.logo;img.onerror=function(){img.remove()};b.appendChild(img)}b.appendChild(el('span','',i.name));channels.appendChild(b)});if(history.length)channels.appendChild(btn('← Anterior',function(){after=history.pop();render()}));if(d.next!==null)channels.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;render()}));if(!d.items.length)status.textContent='Nenhum canal nesta categoria.'})}).catch(function(e){if(valid())status.textContent=e.message})\n}\nfunction recommendationPlan(favorites,recent,resuming){\n var weights=Object.create(null),excluded=Object.create(null),seen=Object.create(null);\n function visit(i,weight){if(!i)return;var kind=i.kind==='episode'?'series':i.kind,id=i.kind==='episode'?i.series_id:i.id,cat=String(i.category||'');if((kind!=='movie'&&kind!=='series')||!/^\\d{1,18}$/.test(cat)||!/^\\d{1,18}$/.test(String(id||'')))return;var key=[kind,cat,String(id)].join('|'),group=kind+'|'+cat;excluded[key]=true;if(!seen[key]){seen[key]=true;if(!weights[group])weights[group]={kind:kind,category:cat,score:0};weights[group].score+=weight}}\n favorites.forEach(function(i){visit(i,3)});recent.forEach(function(i){visit(i,2)});resuming.forEach(function(i){visit(i,1)});\n return {groups:Object.keys(weights).map(function(k){return weights[k]}).sort(function(a,b){return b.score-a.score||a.kind.localeCompare(b.kind)||a.category.localeCompare(b.category)}).slice(0,3),excluded:excluded}\n}\nfunction recommendationCandidates(plan,group,rows){var result=[];if(!Array.isArray(rows))return result;rows.forEach(function(i){if(!i||i.kind!==group.kind||String(i.category)!==group.category||!/^\\d{1,18}$/.test(String(i.id||'')))return;var key=[i.kind,String(i.category),String(i.id)].join('|');if(plan.excluded[key])return;plan.excluded[key]=true;result.push(i)});return result}\nfunction recommendedRow(c,valid){var revision=v3.version,pid=profileId;function scoped(d){return Object.keys(d).map(function(k){return d[k]}).filter(function(i){return i&&i.direct&&i.version===revision})}var plan=recommendationPlan(scoped(favs),scoped(readRecent()),scoped(readResume()));if(!plan.groups.length)return;var section=el('section','section'),head=el('h2','','Para você'),note=el('p','caption','Com base nas categorias dos seus favoritos e histórico.'),rail=el('div','rail');section.appendChild(head);section.appendChild(note);section.appendChild(rail);c.appendChild(section);var count=0,failed=false;function current(){return valid()&&v3.version===revision&&profileId===pid&&section.isConnected}plan.groups.reduce(function(chain,g){return chain.then(function(){if(!current()||count>=12)return;return directPost('page',{kind:g.kind,category:g.category,after:0,limit:20,order:'provider'}).then(function(d){if(!current()||d.version!==revision)return;recommendationCandidates(plan,g,d.items).slice(0,Math.min(4,12-count)).forEach(function(i){i.direct=true;i.version=revision;i.group='Sugestão para você';rail.appendChild(tile(i));count++})}).catch(function(){failed=true})})},Promise.resolve()).then(function(){if(!current())return;if(!count)note.textContent=failed?'Não foi possível carregar sugestões agora.':'Nenhum novo título encontrado nas categorias preferidas.';else if(failed)note.textContent+=' Algumas categorias indisponíveis.'})}\nfunction surpriseShuffle(rows){var a=rows.slice();for(var j=a.length-1;j>0;j--){var k=Math.floor(Math.random()*(j+1)),t=a[j];a[j]=a[k];a[k]=t}return a}\nfunction surpriseGroups(kind,cats,plan){var allowed=Object.create(null),used=Object.create(null),out=[];cats.forEach(function(c){var id=String(c.id);if(/^\\d{1,18}$/.test(id))allowed[id]=c});plan.groups.forEach(function(g){if(g.kind===kind&&allowed[g.category]&&!used[g.category]){used[g.category]=true;out.push({kind:kind,category:g.category,name:allowed[g.category].name,personal:true})}});surpriseShuffle(Object.keys(allowed).filter(function(id){return !used[id]})).forEach(function(id){if(out.length<3)out.push({kind:kind,category:id,name:allowed[id].name,personal:false})});return out.slice(0,3)}\nfunction surpriseCandidates(plan,g,rows){return surpriseShuffle(recommendationCandidates(plan,g,rows)).slice(0,8).map(function(i){return {item:i,category:g.name,personal:g.personal}})}\nfunction surpriseScreen(c,valid){var revision=v3.version,pid=profileId,run=0;c.appendChild(el('h1','','Sessão Surpresa'));c.appendChild(el('p','caption','Sem saber o que assistir? Escolha um tipo de conteúdo e descubra um título da sua lista.'));var actions=el('div','toolbar'),result=el('section','emptyCard');c.appendChild(actions);c.appendChild(result);var pool=[],index=0,failed=false;\n function alive(n){return valid()&&profileId===pid&&v3.version===revision&&n===run}\n function display(n){if(!alive(n))return;result.textContent='';var entry=pool[index];if(!entry){result.appendChild(el('p','',failed?'Não foi possível encontrar mais sugestões. Tente novamente.':'Nenhum novo título encontrado nesta sessão.'));return}var i=entry.item;i.direct=true;i.version=revision;i.group=entry.category;result.appendChild(el('p','caption',entry.personal?'Com base nas suas preferências':'Descoberta da lista'));var grid=el('div','surprisePick');grid.appendChild(tile(i));var info=el('div');info.appendChild(el('h2','',i.name));info.appendChild(el('p','caption',entry.category));info.appendChild(btn(i.kind==='series'?'Ver detalhes e temporadas':'Ver detalhes e assistir',function(){details(i)},'primary'));if(index+1<pool.length)info.appendChild(btn('Outra sugestão',function(){index++;display(n)}));grid.appendChild(info);result.appendChild(grid)}\n function start(kind){var n=++run;pool=[];index=0;failed=false;result.textContent='Buscando uma surpresa…';function scoped(d){return Object.keys(d).map(function(k){return d[k]}).filter(function(i){return i&&i.direct&&i.version===revision})}var plan=recommendationPlan(scoped(favs),scoped(readRecent()),scoped(readResume()));directPost('categories',{kind:kind}).then(function(cats){if(!alive(n))return;return surpriseGroups(kind,cats,plan).reduce(function(chain,g){return chain.then(function(){if(!alive(n))return;return directPost('page',{kind:g.kind,category:g.category,after:0,limit:20}).then(function(d){if(alive(n)&&d.version===revision)pool=pool.concat(surpriseCandidates(plan,g,d.items))}).catch(function(){failed=true})})},Promise.resolve())}).then(function(){display(n)}).catch(function(){failed=true;display(n)})}\n actions.appendChild(btn('Escolher um filme',function(){start('movie')},'primary'));actions.appendChild(btn('Escolher uma série',function(){start('series')},'primary'));actions.appendChild(btn('Voltar ao início',function(){go('home')}));result.appendChild(el('p','caption','Escolha filme ou série para começar. Nenhuma reprodução será iniciada automaticamente.'))}\nfunction directHome(c,valid){\nvar hero=el('section','hero homeHero');hero.appendChild(el('div','heroContent','Carregando destaques…'));c.appendChild(hero);\ncontinueRow(c);var recommended=el('div','homeRecommendations'),topSections=el('div','homeRankings');c.appendChild(recommended);c.appendChild(topSections);var utilities=el('div','homeUtilities'),surprise=el('section','surpriseEntry'),intro=el('div');intro.appendChild(el('h2','','Sessão Surpresa'));intro.appendChild(el('p','caption','Sem saber o que assistir? Deixe o WhoVision sugerir um título.'));surprise.appendChild(intro);surprise.appendChild(btn('🎲 Escolher por mim',function(){go('surprise')},'primary'));utilities.appendChild(surprise);laterShortcut(utilities);var sections=[],high=[],heroStarted=false;heroIndex=0;\n[['movie','Filmes em destaque'],['series','Séries em destaque'],['live','TV ao vivo']].forEach(function(pair){var s=el('section','section homeSection'),head=el('div','sectionHead');head.appendChild(el('h2','',pair[1]));head.appendChild(btn('Ver todos →',function(){go(pair[0])},'seeAll'));s.appendChild(head);var body=el('div','homeRow'),msg=el('p','caption','Carregando…');body.appendChild(msg);s.appendChild(body);c.appendChild(s);sections.push({kind:pair[0],body:body,msg:msg})});\nfunction populateHero(items){if(!items.length)return;high=high.concat(items).slice(0,8);if(!heroStarted){heroStarted=true;drawHero(hero,high);heroTimer=setInterval(function(){if(valid()&&!hero.contains(document.activeElement)&&$('detail').classList.contains('hidden')){heroIndex=(heroIndex+1)%high.length;drawHero(hero,high)}},8000)}else if(!hero.contains(document.activeElement))drawHero(hero,high)}\nfunction loadSection(s){return directPost('categories',{kind:s.kind}).then(function(cats){if(!valid())return;if(!cats.length){s.msg.textContent='Nenhum conteúdo disponível nesta seção.';return}\nvar preferred=cats.find(function(cat){return /lan[cç]amento|recent|novidade|destaque/i.test(cat.name)})||cats[0];\nreturn directPost('page',{kind:s.kind,category:preferred.id,limit:12,after:0}).then(function(d){if(!valid())return;var rows=d.items.map(function(i){i.direct=true;i.version=d.version;i.group=preferred.name;return i});s.body.textContent='';if(!rows.length){s.body.appendChild(el('p','caption','Categoria sem conteúdos. Explore as demais categorias.'));return}var rail=el('div','rail'+(s.kind==='live'?' channelRail':''));rows.forEach(function(i){rail.appendChild(tile(i))});s.body.appendChild(rail);s.body.appendChild(el('p','caption homeSource',preferred.name));populateHero(rows.slice(0,s.kind==='live'?2:4))})}).catch(function(e){if(!valid())return;s.body.textContent='';s.body.appendChild(el('p','caption','Não foi possível carregar esta seção.'));s.body.appendChild(btn('Tentar novamente',function(){s.body.textContent='';s.msg=el('p','caption','Carregando…');s.body.appendChild(s.msg);loadSection(s)}))})}\n// Sequential provider requests bound memory; navigation is available immediately.\nsections.reduce(function(chain,s){return chain.then(function(){if(valid())return loadSection(s)})},Promise.resolve()).then(function(){if(valid()&&!heroStarted){hero.textContent='';hero.appendChild(el('h2','','Explore seu catálogo'));hero.appendChild(el('p','caption','Use os atalhos acima para navegar.'))}})\nc.appendChild(utilities);['movie','series'].reduce(function(chain,kind){return chain.then(function(){if(!valid())return;return directPost('top',{kind:kind}).then(function(rows){if(!valid()||!rows.length)return;rows.forEach(function(i){i.direct=true;i.version=v3.version;i.group='Mais assistidos · últimos 30 dias'});row(topSections,kind==='movie'?'Top 10 filmes · nesta lista':'Top 10 séries · nesta lista',rows,true)}).catch(function(){})})},Promise.resolve());var saved=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.direct&&i.version===v3.version});if(saved.length)row(c,'Seus favoritos',saved,false);recommendedRow(recommended,valid)\n}\nfunction searchWords(s){return String(s||'').normalize('NFKD').replace(/[\\u0300-\\u036f]/g,'').toLowerCase().split(/[^\\p{L}\\p{N}]+/u).filter(Boolean)}\nfunction titleMatches(name,q){var n=searchWords(name).join(' ');return searchWords(q).every(function(w){return n.indexOf(w)>=0})}\nvar searchFlight=Promise.resolve(),searchSnapshot=null;\nfunction renderDirectSearch(c,valid){var term=query,revision=v3.version;c.appendChild(el('h1','','Pesquisar no catálogo'));var status=el('p','caption','Procurando em TV, filmes e séries…');c.appendChild(status);if(!searchWords(term).length){status.textContent='Digite palavras-chave, como título, categoria ou gênero.';return}\nvar results=el('div','grid'),cursor=null,total=0,visible=0,finished=false,running=false,seen=Object.create(null),found=[];c.appendChild(results);\nvar more=btn('Ver mais resultados',function(){drawMore();if(!finished&&!running&&visible>=found.length)next()},'primary');more.hidden=true;c.appendChild(more);var retry=btn('Tentar novamente',next);retry.hidden=true;c.appendChild(retry);\nfunction drawMore(){var end=Math.min(found.length,visible+60);while(visible<end){results.appendChild(tile(found[visible++]));}more.hidden=visible>=found.length}\nfunction add(i){var key=[i.kind,i.category,i.id].join('|');if(seen[key])return;seen[key]=true;found.push(i);total++;}\nif(searchSnapshot&&searchSnapshot.version===revision){searchSnapshot.items.filter(function(i){return titleMatches(i.name+' '+i.group,term)}).forEach(add);drawMore()}\nfunction next(){if(running||finished||!valid())return;running=true;retry.hidden=true;\nsearchFlight=searchFlight.catch(function(){}).then(function(){if(!valid())return null;return directPost('search',{query:term,cursor:cursor,limit:100})}).then(function(d){if(!valid()||!d)return;var old=found.length;d.items.forEach(function(i){i.direct=true;i.version=d.version;i.group=i.category_name;add(i)});if(visible===old&&visible<60)drawMore();else more.hidden=visible>=found.length;\ncursor=d.next;finished=cursor===null;status.textContent=total+' resultados'+(finished?' · busca concluída':' · buscando em outras categorias…');if(finished){searchSnapshot={version:revision,items:found.slice(0,1000)};if(!total)status.textContent='Nenhum conteúdo encontrado.';}running=false;if(!finished)setTimeout(next,100)\n}).catch(function(e){if(valid()){status.textContent='Busca interrompida: '+e.message;retry.hidden=false;running=false}})}next()}\nfunction directEpisodes(i){show('detail',false);var serial=++requestSerial,c=$('content');c.textContent='';var banner=el('section','seriesBanner');if(i.logo&&/^https:\\/\\//i.test(i.logo))banner.style.backgroundImage='linear-gradient(90deg,#15101ff5,#15101f55),url('+JSON.stringify(i.logo)+')';banner.appendChild(btn('← Voltar ao catálogo',render,'seeAll'));banner.appendChild(el('h1','',i.name));banner.appendChild(el('p','caption',i.group||'Série'));c.appendChild(banner);var msg=el('p','caption','Carregando temporadas…');c.appendChild(msg);var body=el('div','episodeCinema');c.appendChild(body);\ndirectPost('episodes',{item_token:i.token}).then(function(rows){if(serial!==requestSerial)return;msg.textContent=rows.length+' episódios disponíveis';var seasons=Object.create(null);rows.forEach(function(e){e.direct=true;e.group='Temporada '+e.season;e.version=i.version;e.category=i.category;e.seriesName=i.name;(seasons[e.season]||(seasons[e.season]=[])).push(e)});var tabs=el('div','seasonTabs'),eps=el('div','episodeList');body.appendChild(tabs);body.appendChild(eps);var selected=Object.keys(seasons)[0];function draw(){tabs.textContent='';eps.textContent='';Object.keys(seasons).sort(function(a,b){return Number(a)-Number(b)}).forEach(function(s){tabs.appendChild(btn('Temporada '+s,function(){selected=s;draw()},'categoryButton'+(s===selected?' selected':'')))});(seasons[selected]||[]).forEach(function(e){var b=btn('',function(){play(e)},'episodeButton');b.appendChild(el('span','episodeNumber',e.episode||'—'));var info=el('div','episodeInfo');info.appendChild(el('strong','',e.name));info.appendChild(el('small','caption',e.group));b.appendChild(info);b.appendChild(el('span','shortcutIcon','▶'));eps.appendChild(b)})}draw();if(!rows.length)msg.textContent='Nenhum episódio disponível.'}).catch(function(e){if(serial===requestSerial)msg.textContent=e.message})}\nfunction renderV3(){if(!active||playing||!v3)return;var serial=++requestSerial,c=$('content');if(heroTimer){clearInterval(heroTimer);heroTimer=null}c.textContent='';var loading=el('p','caption','Carregando catálogo...');c.appendChild(loading);function valid(){return serial===requestSerial&&active&&!playing&&v3}function error(e){if(valid())loading.textContent='Não foi possível carregar: '+e.message}\nif(current==='home'&&!query){Promise.all(['movie','series','live'].map(function(k){return pageV3(k,'','',0,12)})).then(function(all){if(!valid())return;c.textContent='';var high=all[0].items.concat(all[1].items).concat(all[2].items).slice(0,6);if(high.length){var h=el('section','hero');c.appendChild(h);drawHero(h,high);heroTimer=setInterval(function(){if(valid()&&!h.contains(document.activeElement)&&$('detail').classList.contains('hidden')){heroIndex=(heroIndex+1)%high.length;drawHero(h,high)}},8000)}continueRow(c);laterShortcut(c);c.appendChild(el('p','caption',Number(v3.count).toLocaleString('pt-BR')+' itens disponíveis'));row(c,'Filmes em destaque',all[0].items,false);row(c,'Séries em destaque',all[1].items,false);row(c,'TV ao vivo',all[2].items,false);if(!high.length)c.appendChild(el('p','caption','Catálogo vazio.'))}).catch(error);return}\nvar kind=query?'':current==='sport'?'live':(['movie','series','live'].indexOf(current)>=0?current:'');var groups=v3.groups.filter(function(g){return (!kind||g.kind===kind)&&(current!=='sport'||/futebol|esport|sport|premiere|jogos|nba|espn/i.test(g.category))});c.textContent='';c.appendChild(el('h1','',query?'Pesquisar no catálogo':({live:'TV ao vivo',movie:'Filmes',series:'Séries',sport:'Futebol e esportes',fav:'Favoritos'}[current]||'Catálogo')));if(current==='fav'&&!query){var fg=el('div','grid');var f=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.version===v3.version});f.slice(0,100).forEach(function(i){fg.appendChild(tile(i))});c.appendChild(fg);if(!f.length)c.appendChild(el('p','caption','Nenhum favorito no catálogo atual.'));return}\nif(current==='sport'&&!query&&!groups.length){c.appendChild(el('p','caption','Nenhuma categoria esportiva identificada.'));return}\nif(current==='sport'&&!query&&!groups.some(function(g){return g.category===group}))group=groups[0].category;\nvar bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');if(current!=='sport'||query){var o=el('option','','Todas as categorias');o.value='';sel.appendChild(o)}var names=Object.create(null);groups.forEach(function(g){names[g.category]=(names[g.category]||0)+g.count});Object.keys(names).forEach(function(n){var o=el('option','',n+' ('+names[n]+')');o.value=n;sel.appendChild(o)});if(group&&!Object.prototype.hasOwnProperty.call(names,group))group='';sel.value=group;sel.onchange=function(){group=sel.value;resetPage();render()};bar.appendChild(sel);c.appendChild(bar);loading=el('p','caption','Carregando página...');c.appendChild(loading);\npageV3(kind,group,query,after,60).then(function(d){if(!valid())return;loading.textContent=d.items.length+' itens nesta página';var g=el('div','grid'+(kind==='live'?' livegrid':''));d.items.forEach(function(i){g.appendChild(tile(i))});c.appendChild(g);var controls=el('div','toolbar');if(history.length)controls.appendChild(btn('← Página anterior',function(){after=history.pop();render();window.scrollTo(0,0)}));if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;render();window.scrollTo(0,0)},'primary'));c.appendChild(controls);if(!d.items.length)c.appendChild(el('p','empty','Nenhum conteúdo encontrado.'))}).catch(error)}\nfunction boundedCheck(path,data,timeout){return new Promise(function(resolve,reject){var controller=typeof AbortController==='function'?new AbortController():null,finished=false,timer=setTimeout(function(){if(finished)return;finished=true;if(controller)controller.abort();var e=Error('Consulta excedeu o tempo limite');e.timeout=true;reject(e)},timeout);function end(fn,value){if(finished)return;finished=true;clearTimeout(timer);fn(value)}Promise.resolve().then(function(){return post(path,data,controller&&controller.signal)}).then(function(value){end(resolve,value)},function(e){end(reject,e)})})}\nfunction licenseCheck(data){return boundedCheck('status',data,8000).catch(function(e){if(e.code===401&&e.message==='Dispositivo não registrado')e.invalidDevice=true;throw e})}\nvar pendingSync=false;function sync(full){if(busy){if(full)pendingSync=true;return}busy=true;var ready=token?Promise.resolve():post('register',{}).then(function(d){token=d.token;try{localStorage.setItem('wv_device_token',token)}catch(e){}});ready.then(function(){return licenseCheck({token:token,catalog:false,supports_v3:true,supports_xtream:true})}).then(function(d){var was=active,permissionChanged=!!licenseInfo.provider_login!==!!d.provider_login;active=d.status==='active';if(was&&d.revision!==rev){stop();chosen=null;lastMedia={};show('detail',false);}$('code').textContent=d.mac||d.code;$('pairing').textContent=d.pairing_pin?'Código de vínculo: '+d.pairing_pin+' (temporário)':'';$('device').textContent='TV '+(d.mac||d.code);if(!active){stop();lastMedia={};show('detail',false);show('activation',true);show('catalog',false);chosen=null;$('state').textContent=({pending:'Aguardando liberação pelo painel.',expired:'Licença vencida. Solicite renovação.',blocked:'Dispositivo bloqueado.'}[d.status]||'Aguardando');items=[];v3=null;rev='';return}licenseInfo=d;initProfiles(d.code);applyScreen();show('activation',false);if(!playing)show('catalog',true);if(d.catalog_v3){if(d.catalog_mode==='xtream'){if(full||!v3||d.revision!==rev){v3={version:d.revision,direct:true};items=[];rev=d.revision;resetPage();group='';if(!playing)render()}return}if(full||!v3||d.revision!==rev){return boundedCheck('catalog/summary',{token:token},8000).then(function(summary){v3=summary;items=[];rev=summary.version;resetPage();group='';if(!playing)render()})}return}if(v3){v3=null;rev=''}if(full||!was||permissionChanged||d.revision!==rev)return licenseCheck({token:token,catalog:true,supports_v3:true,supports_xtream:true}).then(function(j){if(j.catalog_v3){rev='';return}if(j.status!=='active'){active=false;stop();show('catalog',false);show('activation',true);return}items=(j.items||[]).map(function(i){i.kind=classify(i);return i});rev=j.revision||'';if(!playing)render()})}).catch(function(e){if(e.invalidDevice){token='';try{localStorage.removeItem('wv_device_token')}catch(_){} }active=false;v3=null;stop();chosen=null;items=[];rev='';lastMedia={};show('detail',false);show('catalog',false);show('activation',true);$('pairing').textContent='';$('state').textContent=e.invalidDevice?'Registro não encontrado. Verifique novamente para cadastrar o aparelho.':e.timeout?'A verificação demorou demais. Reconecte ou tente novamente.':'Não foi possível confirmar a licença ou carregar a lista. Reconecte ou tente novamente.'}).then(function(){busy=false;if(pendingSync){pendingSync=false;sync(true)}})}\n\n\n$('search').oninput=function(){if(!active)return;stop();show('catalog',true);query=this.value.toLowerCase().trim();group='';limit=60;resetPage();if(searchTimer)clearTimeout(searchTimer);requestSerial++;searchTimer=setTimeout(render,250)};$('check').onclick=$('refresh').onclick=function(){sync(true)};$('detailPlay').onclick=function(){if(chosen)play(chosen)};$('detailClose').onclick=function(){playSerial++;show('detail',false);if(usableFocus(detailReturn))detailReturn.focus();else focusFirst($('catalog'));detailReturn=null};$('detailLater').onclick=function(){if(chosen&&laterAllowed(chosen)){if(laterToggle(chosen,false))this.textContent=laterHas(chosen)?'Remover de Assistir mais tarde':'＋ Assistir mais tarde';else this.textContent='Não foi possível salvar (limite ou armazenamento)'}};$('detailFav').onclick=function(){if(chosen){toggleFav(chosen);$('detailFav').textContent=favorite(chosen)?'♥ Remover favorito':'♡ Favoritar'}};$('playFav').onclick=function(){if(chosen){toggleFav(chosen);this.textContent=favorite(chosen)?'♥ Favorito':'♡ Favoritar'}};$('back').onclick=function(){stop();show('catalog',active);render();detailReturn=null;focusFirst(active?document:$('activation'))};$('video').onloadedmetadata=function(){var v=this;if(resumeSeek>0&&isFinite(v.duration)&&resumeSeek<v.duration-5){try{v.currentTime=resumeSeek}catch(e){}}resumeSeek=0;resumeReady=true};$('video').ontimeupdate=function(){saveResume(false)};$('video').onpause=function(){saveResume(true);wakeCinema()};$('video').onended=function(){saveResume(true);wakeCinema();beginMarathon()};$('cinemaToggle').onclick=function(){if(playing&&setPreference('cinema',!preferences().cinema))updateCinema()};$('sleepSelect').onchange=function(){if(!setSleep(Number(this.value)))clearSleep();wakeCinema()};$('play').addEventListener('pointermove',function(){if(playing&&preferences().cinema)wakeCinema()});$('play').addEventListener('pointerdown',function(){if(playing&&preferences().cinema)wakeCinema()});$('play').addEventListener('focusin',function(e){if(e.target!==$('video')&&playing&&preferences().cinema)wakeCinema()});$('marathonToggle').onclick=function(){if(!playing||!chosen||chosen.kind!=='episode')return;if(setPreference('marathon',!preferences().marathon)){updateMarathonToggle();if(!preferences().marathon)clearMarathon();else if($('video').ended)beginMarathon()}};$('marathonCancel').onclick=function(){clearMarathon();$('playMsg').textContent='Reprodução automática cancelada.';$('back').focus()};$('marathonNext').onclick=function(){advanceMarathon(marathonSession)};window.addEventListener('pagehide',function(){saveResume(true);clearMarathon();clearCinema()});$('playDiagnostics').onclick=technicalSettings;$('playRetry').onclick=function(){autoRetryCount=0;retryPlayback()};$('video').onplaying=function(){clearMarathon();wakeCinema();clearTimeout(playbackRetryTimer);playbackRetryTimer=null;show('playRetry',false);$('playMsg').textContent='';if(chosen&&chosen.viewTicket&&v3&&v3.direct&&chosen.version===v3.version){var ticket=chosen.viewTicket;chosen.viewTicket=null;directPost('view',{ticket:ticket}).catch(function(){})}};function usableFocus(b){return !!(b&&b.isConnected&&!b.disabled&&b.tabIndex>=0&&b.getClientRects().length&&getComputedStyle(b).visibility!=='hidden')}\nfunction focusTargets(root){return Array.prototype.filter.call(root.querySelectorAll('button,input,select,textarea,a[href],video[controls],[tabindex]'),usableFocus)}\nfunction focusFirst(root){var list=focusTargets(root);if(list.length)list[0].focus()}\nfunction remoteRoot(){return !$('settingsModal').classList.contains('hidden')?$('settingsModal'):!$('detail').classList.contains('hidden')?$('detail'):playing?$('play'):!active?$('activation'):document}\ndocument.addEventListener('pointerdown',function(){document.body.classList.remove('wv-remote')});\ndocument.addEventListener('keydown',function(e){\n if(/^Arrow/.test(e.key)||e.key==='Enter')document.body.classList.add('wv-remote');\n var root=remoteRoot(),a=document.activeElement,typing=/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||e.target.isContentEditable;\n if(playing&&preferences().cinema&&$('play').classList.contains('cinemaIdle')){wakeCinema();if(/^Arrow/.test(e.key)||e.key==='Tab'||e.key==='Enter'){e.preventDefault();$('back').focus();return}}\n var back=e.key==='Escape'||e.key==='BrowserBack'||e.key==='GoBack'||e.keyCode===461||e.keyCode===10009||e.key==='Backspace'&&!typing;\n if(back){if(root===$('settingsModal')){e.preventDefault();closeSettings()}else if(root===$('detail')){e.preventDefault();$('detailClose').click()}else if(playing){e.preventDefault();$('back').click()}return}\n if(e.key==='Tab'&&(root===$('detail')||root===$('settingsModal')||root===$('play'))){var list=focusTargets(root),index=list.indexOf(a);if(list.length&&(index<0||e.shiftKey&&index===0||!e.shiftKey&&index===list.length-1)){e.preventDefault();list[e.shiftKey?list.length-1:0].focus()}return}\n if(!/^Arrow/.test(e.key)||typing||e.target.tagName==='VIDEO')return;\n var targets=focusTargets(root);if(!targets.length)return;\n if(!root.contains(a)||targets.indexOf(a)<0){e.preventDefault();targets[0].focus();return}\n var rail=a.closest('.rail,.continueRail,#topNav');if(rail&&(e.key==='ArrowLeft'||e.key==='ArrowRight')){var siblings=focusTargets(rail).filter(function(b){return !b.classList.contains('resumeRemove')}),pos=siblings.indexOf(a),adjacent=siblings[pos+(e.key==='ArrowRight'?1:-1)];if(pos>=0&&adjacent){e.preventDefault();adjacent.focus();return}}var r=a.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,best=null,score=Infinity;\n targets.forEach(function(b){if(b===a)return;var z=b.getBoundingClientRect(),clip=b.closest('.rail,.continueRail,#topNav');if((e.key==='ArrowUp'||e.key==='ArrowDown')&&clip){var cr=clip.getBoundingClientRect();if(z.right<=cr.left||z.left>=cr.right)return}var dx=z.left+z.width/2-x,dy=z.top+z.height/2-y,forward=e.key==='ArrowRight'?dx:e.key==='ArrowLeft'?-dx:e.key==='ArrowDown'?dy:-dy,side=e.key==='ArrowRight'||e.key==='ArrowLeft'?dy:dx;if(forward>5&&forward+Math.abs(side)*2<score){score=forward+Math.abs(side)*2;best=b}});\n if(best){e.preventDefault();best.focus()}else if(root!==document){e.preventDefault()}\n});$('profileShortcut').onclick=function(){go('profiles')};nav();sync(true);setInterval(function(){sync(false)},15000);window.addEventListener('online',function(){sync(!active)});\n})();\n</script></body></html>"

# MSX TV UI adapted from 8568513. Keep standalone browser storage and player independent.
ASSETS['msx-tv.html'] = r'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no"><title>WhoVision</title><style>
:root{color-scheme:dark;--bg:#09080e;--panel:#181321;--muted:#aaa2b7;--purple:#b87aff;--gradient:linear-gradient(115deg,#7424dc,#c43de6)}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f8f6ff;font:15px Arial,sans-serif}button,input,select{font:inherit;color:inherit}button{cursor:pointer;border:1px solid #352b44;border-radius:10px;background:#201a2a;padding:12px 16px}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #ce9aff;outline-offset:2px}button.primary,.nav.active{background:var(--gradient);border-color:transparent;font-weight:bold}a{color:var(--purple)}.hidden{display:none!important}.brand{font-size:30px;font-weight:900;font-style:italic;letter-spacing:-1.5px;white-space:nowrap}.brand b{color:#b879ff}.side{position:fixed;inset:0 auto 0 0;width:190px;background:#100c17;border-right:1px solid #2b2039;padding:25px 13px;z-index:5}.side .brand{font-size:26px;margin-bottom:28px}.nav{width:100%;display:flex;gap:11px;align-items:center;text-align:left;border:0;background:transparent;margin-bottom:7px;color:#ded8e8}.nav.active{color:white}.nav span{font-size:20px;width:23px;text-align:center}.stage{margin-left:190px;min-height:100vh}.top{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:15px 3vw;position:sticky;top:0;background:#0d0a14f5;z-index:3;border-bottom:1px solid #21192e}.top .brand{display:none}.search{min-width:0;width:min(340px,55vw);background:#191421;border:1px solid #3c304c;border-radius:9px;padding:11px}.main{padding:22px 3vw 40px}.caption,.muted{color:var(--muted);line-height:1.5}.hero{min-height:260px;padding:28px 32px;display:flex;align-items:end;border:1px solid #493265;border-radius:16px;background:radial-gradient(ellipse at 90% 10%,#582683,#1c102e 45%,#100c17 78%);background-size:cover;background-position:center;position:relative;overflow:hidden}.heroContent{position:relative;max-width:100%}.hero h1{font-size:clamp(28px,4.4vw,58px);margin:8px 0 12px;overflow-wrap:anywhere}.heroTag{font-size:11px;letter-spacing:1px;color:#e5c5ff;font-weight:bold}.heroActions{display:flex;gap:10px;flex-wrap:wrap;margin-top:20px}.dots{display:flex;gap:6px;margin-top:14px}.dots button{width:12px;height:12px;padding:0;border-radius:50%;background:#5b4c69}.dots button.active{background:#d798ff}.section{margin-top:25px}.section h2{font-size:21px;margin:0 0 13px}.rail{display:grid;grid-auto-flow:column;grid-auto-columns:clamp(125px,13vw,190px);gap:12px;overflow:auto;padding:4px 3px 12px;scrollbar-color:#5e3d80 transparent}.tile{display:flex;flex-direction:column;text-align:left;padding:0;overflow:hidden;border:1px solid #322840;background:#171220;border-radius:12px;min-width:0;position:relative}.tile:focus-visible{outline-offset:-2px}.poster{width:100%;aspect-ratio:2/3;display:grid;place-content:center;background:linear-gradient(145deg,#392052,#141020);color:#c09bdf;font-size:42px;overflow:hidden;position:relative}.poster.live{aspect-ratio:16/9;font-size:28px}.poster img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.poster.live img{object-fit:contain;padding:12px}.tile .name{padding:10px;font-weight:bold;line-height:1.3;min-height:54px;overflow-wrap:anywhere;font-size:13px}.rank{position:absolute;top:8px;left:8px;background:#100919dd;border-radius:6px;padding:4px 7px;font-weight:bold;z-index:1}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:13px}.livegrid{grid-template-columns:repeat(auto-fill,minmax(190px,1fr))}.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:15px 0}.toolbar select{max-width:100%;min-width:160px;background:#20192b;border:1px solid #3d304b;border-radius:8px;padding:12px}.center{max-width:680px;margin:8vh auto;text-align:center;padding:30px;border:1px solid #352644;background:radial-gradient(ellipse at top,#301947,#121019 65%);border-radius:18px}.center h1{font-size:28px}.code{font-size:clamp(26px,6vw,55px);letter-spacing:3px;font-weight:bold;margin:25px 0;color:#e2c6ff;overflow-wrap:anywhere}.empty{padding:30px 0;color:var(--muted)}.player{background:#050406;padding:16px;border-radius:12px}.player video{width:100%;max-height:68vh;background:black}.playerbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}.playerbar h2{flex:1;font-size:18px}.dialog{position:fixed;inset:0;background:#050308d9;display:grid;place-items:center;padding:20px;z-index:20}.dialog article{background:#1a1424;border:1px solid #6b4492;border-radius:14px;padding:24px;width:min(520px,100%)}.dialog h2{overflow-wrap:anywhere}.mobileNav{display:none}#loadMore{margin:20px auto;display:block}
@media(max-width:720px) and (orientation:portrait){.side{display:none}.stage{margin:0}.top{padding:13px 14px}.top .brand{display:block;font-size:25px}.top #device{display:none}.search{width:42%}.main{padding:15px 14px 86px}.hero{min-height:340px;padding:20px;align-items:end}.rail{grid-auto-columns:31%;gap:9px}.grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.livegrid{grid-template-columns:repeat(2,minmax(0,1fr))}.tile .name{font-size:12px;padding:8px}.mobileNav{display:flex;position:fixed;bottom:0;left:0;right:0;background:#130e1c;border-top:1px solid #30213e;z-index:6;justify-content:space-around;padding:5px 2px max(5px,env(safe-area-inset-bottom))}.mobileNav .nav{flex:1;width:auto;flex-direction:column;gap:3px;margin:0;padding:8px 3px;font-size:11px;text-align:center;border-radius:8px}.mobileNav .nav span{font-size:19px}.center{margin:5vh auto;padding:20px}.toolbar select{width:100%}.section h2{font-size:19px}}
@media(max-height:450px) and (orientation:landscape){.side{width:145px;padding:10px}.side .brand{font-size:21px;margin-bottom:8px}.nav{padding:6px 8px;margin-bottom:2px;font-size:13px}.stage{margin-left:145px}.hero{min-height:200px;padding:18px}.main{padding:12px 20px}.top{padding:8px 20px}.rail{grid-auto-columns:110px}.grid{grid-template-columns:repeat(auto-fill,minmax(105px,1fr))}}
@media(max-width:720px) and (orientation:portrait){.mobileNav{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:2px;padding:5px 3px max(5px,env(safe-area-inset-bottom))}.mobileNav .nav{width:100%;min-width:0;align-items:center;justify-content:center;padding:7px 1px;gap:5px;min-height:51px}.mobileNav .nav span:first-child{font-size:19px;line-height:23px}.mobileNav .nav span:last-child{font-size:clamp(9px,2.55vw,12px);line-height:14px;white-space:nowrap}.main{padding-bottom:92px}.top{gap:8px}.top .brand{font-size:clamp(19px,5.4vw,25px)}.top .search{flex:1;width:0}.top #refresh{padding:10px 12px}.empty{padding:12px 0}.emptyCard{padding:20px;border:1px solid #38274d;border-radius:14px;background:#15101f;margin-top:20px}.emptyCard h2{font-size:18px;margin:0 0 9px}.emptyCard .caption{margin:0 0 12px}}
body.entry-mode{background:radial-gradient(ellipse at 0 0,#35104e,transparent 46%),radial-gradient(ellipse at 100% 100%,#270f45,transparent 45%),#0a0711}body.entry-mode .side,body.entry-mode .top,body.entry-mode .mobileNav{display:none}body.entry-mode .stage{margin:0}body.entry-mode .main{padding:0}.entry{max-width:1440px;margin:auto;padding:clamp(18px,3vw,48px);min-height:100vh;display:flex;flex-direction:column;justify-content:center}.entryBrand{text-align:center;margin-bottom:clamp(18px,3vw,40px)}.entryBrand .brand{font-size:clamp(30px,5vw,62px);letter-spacing:-2px}.entryBrand small{display:block;letter-spacing:4px;color:#c5acd9;font-size:11px;margin-top:5px}.entryGrid{display:grid;grid-template-columns:1fr 1fr;gap:clamp(16px,3vw,38px)}.entryCard{padding:clamp(18px,2.7vw,36px);background:linear-gradient(145deg,#21142e,#120d1c 65%);border:1px solid #604080;border-radius:20px;box-shadow:0 12px 40px #0005;min-width:0}.entryTag{font-size:12px;letter-spacing:2px;color:#d4a2ff;font-weight:bold}.entryCard h1{font-size:clamp(24px,3.5vw,44px);margin:10px 0;line-height:1.1}.entryCard p{line-height:1.5}.entryField{display:block;margin:14px 0}.entryField span{display:block;font-size:11px;font-weight:bold;letter-spacing:1px;color:#dfc9f2;margin-bottom:7px}.entryField input{width:100%;min-width:0;background:#251c35;border:1px solid #503d69;color:#fff;border-radius:11px;padding:clamp(10px,1.3vw,17px);font-size:clamp(14px,1.6vw,20px)}.entryField input:focus{outline:2px solid #c082ff;box-shadow:0 0 16px #9749e657}.entrySubmit{width:100%;font-size:clamp(15px,1.8vw,21px);padding:14px;margin-top:4px;background:linear-gradient(110deg,#7925dc,#b83be9)!important}.macPanel{border:1px solid #8e55ce;border-radius:14px;padding:clamp(14px,2vw,26px);background:linear-gradient(120deg,#251634,#1a1127);margin:20px 0}.macPanel small{letter-spacing:2px;color:#cfb5e6}.macValue{font-size:clamp(21px,3vw,38px);font-weight:900;letter-spacing:1px;white-space:nowrap;margin:10px 0 0}.entryState{display:flex;gap:9px;align-items:center;line-height:1.4;color:#d7c5e6}.entryState:before{content:'';width:9px;height:9px;border-radius:50%;background:#ba80ff;flex-shrink:0}.entrySteps{list-style:none;padding:0;margin:18px 0;color:#eee3f5}.entrySteps li{display:flex;gap:10px;align-items:center;margin:13px 0}.entrySteps b{border:1px solid #9251dd;color:#e2c8ff;width:28px;height:28px;display:grid;place-items:center;border-radius:50%;flex-shrink:0}.entryFooter{text-align:center;color:#9d8cae;font-size:12px;margin-top:25px}.entryNotice{min-height:1.3em;color:#d5b1fa;font-size:13px;overflow-wrap:anywhere}
@media(max-width:720px) and (orientation:portrait){.entry{padding:22px 15px}.entryGrid{grid-template-columns:1fr;gap:14px}.entryCard{padding:20px;border-radius:16px}.macValue{font-size:clamp(22px,6.7vw,34px)}}@media(max-height:500px) and (orientation:landscape){.entry{padding:12px 22px}.entryBrand{margin-bottom:8px}.entryBrand .brand{font-size:30px}.entryCard{padding:14px}.entryCard h1{font-size:23px}.entryField{margin:7px 0}.entryField input{padding:7px}.entrySubmit{padding:9px}.macPanel{margin:10px 0;padding:10px}.entrySteps li{margin:6px 0;font-size:12px}.entrySteps{margin:8px 0}}.homeHeader h1{font-size:clamp(24px,3vw,42px);margin:5px 0}.homeHeader p{margin:0 0 16px}.homeShortcuts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:18px}.homeShortcut{display:flex;align-items:center;gap:11px;min-width:0;text-align:left;padding:14px;background:linear-gradient(135deg,#261b38,#171220);border:1px solid #49345f}.shortcutIcon{font-size:23px;color:#cd9bff}.homeHero{min-height:clamp(220px,33vw,390px)}.sectionHead{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px}.sectionHead h2{margin:0}.seeAll{background:transparent;border-color:transparent;color:#c9a2f6;font-size:13px;white-space:nowrap;padding:8px}.homeSource{font-size:12px;margin:0}.channelRail{grid-auto-columns:clamp(160px,19vw,250px)}@media(max-width:720px) and (orientation:portrait){.homeShortcuts{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.homeShortcut{padding:10px}.homeHero{min-height:270px}.channelRail{grid-auto-columns:46%}}@media(max-height:450px) and (orientation:landscape){.homeHero{min-height:190px}.homeShortcut{padding:8px}.homeHeader h1{font-size:24px}.homeHeader p{margin-bottom:8px}.homeShortcuts{margin-bottom:10px}.channelRail{grid-auto-columns:145px}}#topNav{display:none}.liveCinema{display:grid;grid-template-columns:minmax(150px,20%) minmax(190px,31%) minmax(0,1fr);gap:18px;min-height:65vh}.liveCinema h2{font-size:18px;margin:0 0 12px;overflow-wrap:anywhere}.liveCategories,.liveChannels,.livePreview{min-width:0}.liveScroll{display:flex;flex-direction:column;gap:5px;max-height:calc(100vh - 150px);overflow-y:auto;padding:3px}.categoryButton,.channelButton{display:flex;align-items:center;gap:10px;text-align:left;min-width:0;border-radius:6px;background:#15131b;padding:9px 12px}.categoryButton.selected,.channelButton.selected{background:#3c2456;border-color:#b879ff}.channelButton span{overflow-wrap:anywhere}.channelButton img{width:35px;height:35px;object-fit:contain;background:#24202b;border-radius:5px;flex-shrink:0}.previewEmpty{width:100%;aspect-ratio:16/9;background:#050406;border-radius:9px}.previewEmpty{display:grid;place-items:center;text-align:center;padding:15px;color:var(--muted)}.livePreview h2{margin-top:14px}.livePreview .caption{font-size:13px}.homeHero{border:0;border-radius:0;min-height:clamp(260px,34vw,480px);background-position:right center;box-shadow:inset 0 -40px 50px -30px var(--bg)}.heroContent{max-width:60%}.homeHero h1{font-size:clamp(27px,4vw,60px)}.homeSection{margin-top:18px}.heroActions .primary{border-radius:24px}.sectionHead h2{font-size:19px}.rail{grid-auto-columns:clamp(110px,12vw,185px)}@media(orientation:landscape),(min-width:721px){.side{display:none}.stage{margin-left:0}.top{gap:12px;padding:12px 2.5vw}.top .brand{display:block;font-size:clamp(18px,2.4vw,30px)}#topNav{display:flex;align-items:center;gap:4px;flex:1;min-width:0;overflow-x:auto;scrollbar-width:none}#topNav .nav{width:auto;white-space:nowrap;gap:0;margin:0;padding:9px 10px;border-radius:6px;font-size:clamp(11px,1.1vw,16px)}#topNav .nav span:first-child{display:none}#topNav .nav.active{background:#30213e;border-bottom:2px solid #c58cff}#device{display:none}.top .search{width:clamp(90px,17vw,245px)}.main{padding:16px 2.5vw 30px}.homeHero{margin:-16px -2.5vw 0;padding:28px 3.5vw}.mobileNav{display:none}}@media(max-width:720px) and (orientation:portrait){.heroContent{max-width:100%}.homeHero{min-height:290px;margin:-15px -14px 0;padding:20px 14px}.liveCinema{grid-template-columns:1fr 1fr;gap:10px}.livePreview{grid-column:1/-1;grid-row:1}.liveScroll{max-height:45vh}.channelButton,.categoryButton{font-size:12px;padding:8px}.liveCinema h2{font-size:15px}}@media(max-height:450px) and (orientation:landscape){#topNav .nav{padding:5px 6px}.top{padding:7px 12px;gap:6px}.homeHero{min-height:210px;padding:16px 24px}.liveCinema{gap:10px}.liveScroll{max-height:calc(100vh - 105px)}.categoryButton,.channelButton{padding:6px;font-size:12px}}.vodCinema{display:grid;grid-template-columns:minmax(150px,19%) minmax(0,1fr);gap:22px}.vodCategories h2{font-size:17px;margin:0 0 10px}.categoryFilter{width:100%;margin-bottom:10px}.vodMain{min-width:0}.vodMain h1{margin:0;font-size:clamp(22px,3vw,36px)}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(115px,1fr));gap:12px}.detailCinema{display:grid;grid-template-columns:minmax(180px,38%) minmax(0,1fr);width:min(860px,96vw)!important;padding:0!important;overflow:hidden}.detailArt{min-height:320px;background:linear-gradient(135deg,#392052,#15101f);background-size:cover;background-position:center}.detailBody{padding:28px;min-width:0;align-self:center}.detailBody h2{font-size:clamp(24px,3vw,40px);margin:12px 0}.detailSynopsis{white-space:pre-line;line-height:1.6;color:#d0c5dd;max-height:25vh;overflow:auto}.seriesBanner{background:linear-gradient(120deg,#392052,#15101f);background-size:cover;background-position:right center;border-radius:12px;min-height:150px;padding:22px}.seriesBanner h1{font-size:clamp(24px,3.5vw,44px);margin:12px 0}.episodeCinema{display:grid;grid-template-columns:minmax(150px,22%) minmax(0,1fr);gap:18px}.seasonTabs,.episodeList{display:flex;flex-direction:column;gap:8px;min-width:0}.episodeButton{display:flex;gap:15px;align-items:center;text-align:left;padding:12px;background:#15131b}.episodeNumber{display:grid;place-items:center;background:#322344;min-width:42px;height:42px;border-radius:7px;font-size:19px;font-weight:bold}.episodeInfo{flex:1;min-width:0;overflow-wrap:anywhere}.episodeInfo small{display:block;margin-top:4px}@media(max-width:720px) and (orientation:portrait){.vodCinema,.episodeCinema{grid-template-columns:1fr;gap:10px}.vodCategories .liveScroll,.seasonTabs{flex-direction:row;overflow-x:auto;max-height:none}.vodCategories .categoryButton,.seasonTabs .categoryButton{white-space:nowrap}.vodGrid{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.detailCinema{grid-template-columns:1fr;max-height:90vh;overflow:auto}.detailArt{min-height:150px;background-position:center 30%}.detailBody{padding:18px}}@media(max-height:450px) and (orientation:landscape){.vodCinema{gap:12px}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(85px,1fr));gap:8px}.detailCinema{max-height:94vh;overflow:auto}.detailArt{min-height:220px}.detailBody{padding:16px}.seriesBanner{min-height:110px;padding:12px}}.epgGuide{margin-top:18px}.epgGuide h3{margin:0 0 8px;font-size:16px}.epgEntry{padding:10px 12px;border-left:2px solid #3e2d50;border-bottom:1px solid #231c2d}.epgEntry.onAir{border-left-color:#ba86ff;background:#2c1c3d}.epgEntry strong{display:block;margin:4px 0;overflow-wrap:anywhere}.epgEntry p{margin:3px 0;font-size:12px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.continueSection{margin-top:16px}.continueSection h2{font-size:clamp(16px,1.6vw,22px)}.continueRail{display:grid;grid-auto-flow:column;grid-auto-columns:clamp(165px,22vw,310px);gap:12px;overflow-x:auto;padding:3px 3px 12px;scrollbar-color:#704ca0 transparent}.continueCard{position:relative;min-width:0}.continueTile{width:100%;display:block;text-align:left;background:transparent;border:0;border-radius:8px;padding:0;overflow:hidden}.continueArt{position:relative;aspect-ratio:16/9;display:grid;place-items:center;background:linear-gradient(135deg,#38224d,#17101f);border-radius:8px;overflow:hidden}.continueArt img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 35%}.continueArt:after{content:'';position:absolute;inset:0;background:linear-gradient(0deg,#08050c80,transparent 50%);pointer-events:none}.continuePlay{position:relative;z-index:1;border-radius:50%;background:#0c0718bb;padding:11px 15px;font-size:18px}.continueTrack{height:4px;position:absolute;bottom:0;left:0;right:0;background:#c4b3d777;z-index:2}.continueFill{height:100%;background:#b879ff}.continueName{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:7px 0 2px;font-size:13px}.continueTile small{font-size:11px;display:block}.resumeRemove{position:absolute;right:6px;top:6px;z-index:3;border:0;background:#08050cbf;border-radius:50%;width:28px;height:28px;padding:0;font-size:19px}.continueTile:focus-visible{outline-offset:2px}@media(max-width:720px) and (orientation:portrait){.continueRail{grid-auto-columns:65%;gap:9px}}@media(max-height:450px) and (orientation:landscape){.continueRail{grid-auto-columns:190px}}body:not(.entry-mode) .side{display:none!important}body:not(.entry-mode) .stage{margin-left:0!important}.profileShortcut{width:36px;height:36px;flex-shrink:0;padding:0;border:1px solid #ffffff44;border-radius:9px;font-size:22px}.profileScreen{text-align:center;min-height:60vh;display:flex;flex-direction:column;justify-content:center;align-items:center;padding:25px 0}.profileScreen h1{font-size:clamp(24px,4vw,48px);margin:22px 0 6px}.profileGrid{display:flex;flex-wrap:wrap;justify-content:center;gap:22px;margin:28px 0}.profileCard{width:clamp(110px,15vw,164px);min-width:0}.profileChoice{display:flex;flex-direction:column;align-items:center;gap:10px;padding:8px;width:100%;border:1px solid transparent;background:none}.profileChoice strong{max-width:100%;overflow-wrap:anywhere}.profileAvatar{width:100%;aspect-ratio:1;display:grid;place-items:center;border-radius:12px;font-size:clamp(42px,6vw,70px);color:white}.profileChoice.selected .profileAvatar{outline:2px solid #c69aff;outline-offset:3px}.addAvatar{background:#1c1525;border:1px dashed #6b4b8c;color:#c69aff}.profileForm{max-width:560px;margin:4vh auto;padding:25px;border:1px solid #39294c;background:#15101f;border-radius:18px}.profileForm label{display:block}.profileForm label input{display:block;width:100%;margin:6px 0 18px}.avatarPicker{display:flex;flex-wrap:wrap;gap:12px}.avatarOption{width:58px;height:58px;border-radius:10px;font-size:28px;padding:0}.avatarOption.selected{outline:3px solid #d6aaff;outline-offset:3px}.profileDelete{padding:12px;background:#271c34;border-radius:9px;margin-top:10px}.accountProfile{display:flex;align-items:center;gap:12px;padding:12px;border:1px solid #38284c;border-radius:10px;background:#171120}.accountAvatar{display:grid;place-items:center;width:42px;height:42px;border-radius:8px;font-size:24px}.accountProfile strong{flex:1;overflow-wrap:anywhere}@media(max-width:720px) and (orientation:portrait){.profileGrid{gap:10px}.profileCard{width:110px}.profileShortcut{display:block;width:30px;height:30px;font-size:17px}.profileForm{padding:18px}}@media(max-height:450px) and (orientation:landscape){.profileGrid{margin:12px 0;gap:10px}.profileCard{width:90px}.profileAvatar{font-size:36px}.profileScreen h1{font-size:25px;margin:10px 0}.profileShortcut{width:30px;height:30px;font-size:17px}}.settingsScreen{max-width:1440px;margin:auto;padding:8px 0 30px}.settingsHeading{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}.settingsHeading h1{margin:10px 0 18px}.settingsLayout{display:grid;grid-template-columns:minmax(230px,31%) minmax(0,1fr);gap:24px}.subscriptionCard{background:#191420;border:1px solid #322442;padding:22px;border-radius:14px;align-self:start}.subscriptionCard h2{font-size:32px;margin:12px 0;color:#8af0ae}.subscriptionCard dl{margin:16px 0 0}.subscriptionCard dt{color:#a99ab7;font-size:13px}.subscriptionCard dd{margin:4px 0 12px;overflow-wrap:anywhere}.settingsSection h3{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#b09abe;margin:8px 0}.settingsOptions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:14px}.settingsButton{display:flex;align-items:center;gap:12px;min-height:58px;width:100%;text-align:left;background:#20172a;border:1px solid #342542;border-radius:9px;padding:10px 13px;color:#f6edff}.settingsButton:focus-visible{outline:3px solid #c593ff;background:#392451;outline-offset:2px}.settingsIcon{display:grid;place-items:center;width:34px;height:34px;flex-shrink:0;background:#342343;border-radius:8px;color:#dac2ff}.settingsText{min-width:0;flex:1}.settingsText strong,.settingsText small{display:block;overflow-wrap:anywhere}.settingsText small{color:#bbaac9;margin-top:4px;font-size:12px}.settingsArrow{color:#b89ad0}.settingsNotice{min-height:1.3em;color:#cbb0f4}.settingsDialog{width:min(600px,90vw);max-height:85vh;overflow:auto;background:#1b1425;border:1px solid #49345e;padding:24px;border-radius:16px;box-shadow:0 12px 60px #0008}.settingsDialog h2{margin:0 0 14px}.settingsDialog .settingsButton{margin-bottom:8px}.settingsDialog .settingsText small{font-size:13px}.settingsDialog p{line-height:1.5}.settingsList{max-width:780px;margin:auto}.settingsList .settingsButton{margin:10px 0}.settingsList .selected{border-color:#ba8aff}.settingsDialog button:focus-visible{outline:3px solid #d2b0ff}.wv-live-cover{object-fit:cover!important}.wv-screen-touch .settingsOptions{grid-template-columns:1fr}.wv-screen-touch .settingsLayout{grid-template-columns:1fr}.wv-screen-tv .settingsOptions{grid-template-columns:repeat(2,minmax(0,1fr))}@media(max-width:720px) and (orientation:portrait){.settingsLayout{grid-template-columns:1fr;gap:12px}.settingsOptions,.wv-screen-tv .settingsOptions{grid-template-columns:1fr}.settingsDialog{padding:18px}.subscriptionCard{padding:16px}}@media(max-height:450px) and (orientation:landscape){.settingsLayout{gap:12px}.subscriptionCard{padding:12px}.settingsButton{min-height:42px;padding:6px 9px}.settingsIcon{width:26px;height:26px}.settingsHeading h1{font-size:24px;margin:4px 0 10px}.settingsDialog{padding:14px}}.vodCinema{grid-template-columns:minmax(180px,22%) minmax(0,1fr);gap:20px;align-items:start}.vodCategories{min-width:0;padding:14px;background:#15101d;border:1px solid #32283f;border-radius:12px}.vodCategories .liveScroll{max-height:58vh;min-width:0;padding:3px;scrollbar-color:#704ca0 transparent}.vodCategories .categoryButton{width:100%;justify-content:space-between;min-height:40px;white-space:normal}.vodCategoryName{min-width:0;overflow-wrap:anywhere}.vodCategoryMark{flex:none;color:#e2c8ff;font-weight:bold}.vodCategories .selected{background:#42275e;border-left:3px solid #c69aff}.vodHeader{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:10px}.vodHeading{min-width:0;flex:1}.vodEyebrow{font-size:11px;letter-spacing:.15em;color:#c8a8ef}.vodHeader h1{overflow-wrap:anywhere}.vodHeader select{max-width:100%;min-height:40px;background:#21192d;color:#f5efff;border:1px solid #49365d;border-radius:8px;padding:7px 10px}.vodCount{margin:0 0 14px;min-height:1.4em}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(125px,1fr));gap:14px}.vodGrid .tile{min-width:0}.vodGrid .tile:focus-visible,.vodCategories .categoryButton:focus-visible{outline:3px solid #dfc5ff;outline-offset:2px}.vodPagination{padding:15px 0;justify-content:flex-end;flex-wrap:wrap}.vodPagination button{min-height:42px}@media(max-width:720px) and (orientation:portrait){.vodCinema{grid-template-columns:minmax(0,1fr);gap:10px}.vodCategories{padding:9px}.vodCategories .liveScroll{max-height:none;flex-direction:row;overflow-x:auto}.vodCategories .categoryButton{width:auto;white-space:nowrap;flex:none}.vodGrid{grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}.vodHeader select{min-height:36px}.vodHeader{gap:8px}}@media(max-height:450px) and (orientation:landscape){.vodCinema{grid-template-columns:minmax(130px,23%) minmax(0,1fr);gap:10px}.vodCategories{padding:8px}.vodCategories .liveScroll{max-height:49vh}.vodCategories .categoryButton{min-height:32px}.vodGrid{grid-template-columns:repeat(auto-fill,minmax(85px,1fr));gap:8px}.vodHeader select{min-height:32px}.vodPagination button{min-height:34px}}.surpriseEntry{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;background:linear-gradient(110deg,#32204a,#181322);border:1px solid #62448a;border-radius:12px;padding:16px;margin:16px 0}.surpriseEntry h2{margin:0 0 4px}.surpriseEntry p{margin:0}.surprisePick{display:grid;grid-template-columns:minmax(100px,180px) minmax(0,1fr);gap:20px;align-items:center}.surprisePick h2{overflow-wrap:anywhere}.surprisePick button{margin:6px 8px 6px 0}@media(max-height:450px) and (orientation:landscape){.surpriseEntry{padding:10px}.surprisePick{grid-template-columns:100px minmax(0,1fr);gap:12px}}@media(max-width:480px){.surprisePick{grid-template-columns:100px minmax(0,1fr);gap:10px}}.detailFacts{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.detailFact{background:#261a34;border:1px solid #433055;border-radius:8px;padding:8px 11px;min-width:0;max-width:100%}.detailFact small,.detailFact strong{display:block;overflow-wrap:anywhere}.detailFact strong{margin-top:3px;font-size:14px}.detailBody .heroActions{flex-wrap:wrap}.detailBody{max-height:82vh;overflow:auto}.detailSynopsis{overflow-wrap:anywhere}@media(max-height:450px) and (orientation:landscape){.detailFact{padding:5px 8px}.detailBody{max-height:90vh}}@media(max-width:720px) and (orientation:portrait){.detailBody{max-height:none;overflow:visible}}.laterCard{min-width:0;display:flex;flex-direction:column;gap:6px}.laterCard .tile{width:100%}.laterCard .seeAll{align-self:start;min-height:34px}.marathonPanel{margin:12px 0;padding:14px 16px;background:#251936;border:1px solid #74529b;border-radius:12px}.marathonPanel strong{display:block;overflow-wrap:anywhere}.marathonPanel .heroActions{flex-wrap:wrap}.marathonPanel button{min-height:40px}#marathonToggle{margin:8px 0}#marathonToggle[aria-pressed=true]{background:#3d2559;border-color:#b879ff}.sleepLabel{font-size:12px;display:flex;align-items:center;gap:6px}.sleepLabel select{background:#21192d;color:#f5efff;border:1px solid #49365d;border-radius:7px;padding:8px;max-width:125px}.cinemaMode{position:fixed;inset:0;z-index:1000;background:#000;padding:0;overflow:auto}.cinemaMode .player{height:100%;min-height:100%;box-sizing:border-box;padding:0;border-radius:0;position:relative;display:flex;flex-direction:column;justify-content:center}.cinemaMode .player video{width:100%;height:100%;max-height:none;object-fit:contain;display:block}.cinemaMode .playerbar{position:absolute;top:0;left:0;right:0;margin:0;padding:12px;background:linear-gradient(#08050de8,#08050d90);z-index:2}.cinemaMode #playMsg,.cinemaMode #playRetry,.cinemaMode #marathonToggle,.cinemaMode #marathonPanel{position:absolute;left:12px;right:12px;bottom:64px;z-index:3}.cinemaMode #playRetry{bottom:110px;right:auto}.cinemaMode #marathonToggle{bottom:155px;right:auto}.cinemaMode #marathonPanel{bottom:64px;left:auto;max-width:min(460px,90vw)}.cinemaMode.cinemaIdle .playerbar,.cinemaMode.cinemaIdle #playMsg,.cinemaMode.cinemaIdle #marathonToggle{visibility:hidden;pointer-events:none}.cinemaMode #cinemaToggle[aria-pressed=true]{background:#3d2559;border-color:#b879ff}@media(max-height:450px) and (orientation:landscape){.cinemaMode .playerbar{padding:6px;gap:6px}.cinemaMode .playerbar h2{font-size:13px}.cinemaMode .playerbar button{padding:6px 8px}.sleepLabel select{padding:5px}.cinemaMode #marathonPanel{bottom:45px}}.diagnosticReport{box-sizing:border-box;width:100%;min-height:180px;background:#171020;color:#f6efff;border:1px solid #62448a;border-radius:8px;padding:12px;font:13px/1.6 monospace;resize:vertical}.settingsDialog .diagnosticReport{max-height:48vh}#settingsModal{z-index:1100}
.homeUtilities{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:18px 0}.homeUtilities .surpriseEntry{margin:0;min-width:0}.homeUtilities .surpriseEntry h2{font-size:17px}.homeUtilities .surpriseEntry p{font-size:13px}.homeRankings:empty,.homeRecommendations:empty{display:none}.homeRankings .rail{grid-auto-columns:clamp(120px,13vw,220px)}.rail.rankRail{grid-auto-columns:clamp(150px,17vw,260px);gap:12px}.rankRail .tile{padding-left:29%;background:transparent;border-color:transparent;border-radius:6px;overflow:visible}.rankRail .poster{position:relative;z-index:1;border-radius:6px}.rankRail .name{position:relative;z-index:1;padding:7px 3px;min-height:0}.rankRail .rank{pointer-events:none;position:absolute;top:9%;left:0;z-index:0;border:0;background:transparent;padding:0;font-size:100px;font-size:clamp(64px,10vw,160px);line-height:1;letter-spacing:-.1em;font-weight:900;color:#8b8297;-webkit-text-fill-color:#17131e;-webkit-text-stroke:1.5px #b9afc6}.rankRail .tile:focus .poster{outline:2px solid #e2c6ff;outline-offset:1px}@media(max-width:720px) and (orientation:portrait){.rail.rankRail{grid-auto-columns:48%}.rankRail .rank{font-size:clamp(52px,16vw,96px)}}.heroActions button{min-height:42px}.dots{gap:9px}.dots button{min-width:28px;min-height:22px;border:0;background:transparent;position:relative}.dots button:after{content:'';position:absolute;inset:8px 4px;background:#756583;border-radius:8px}.dots button.active{background:transparent}.dots button.active:after{background:#dcaaff}.tile .name{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;min-height:0;height:3.6em}.rail,.continueRail,#topNav{scroll-padding:8px}.rank{font-size:18px;line-height:1.1;padding:6px 9px;border:1px solid #ffffff55;background:#150c20ee}.dialog article{max-height:90vh;overflow:auto}
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
body:not(.wv-screen-touch){font-size:clamp(16px,1.32vw,25px)}
body:not(.wv-screen-touch) .top{padding:clamp(12px,1.2vw,24px) 3vw;gap:clamp(10px,1vw,20px)}
body:not(.wv-screen-touch) #topNav .nav{font-size:clamp(14px,1.15vw,22px);padding:10px clamp(8px,.8vw,16px);min-height:44px}
body:not(.wv-screen-touch) .top .search{font-size:inherit;width:clamp(110px,13vw,250px);min-height:44px}
body:not(.wv-screen-touch) .top #refresh,body:not(.wv-screen-touch) .profileShortcut{width:46px;height:46px;flex-shrink:0}
body:not(.wv-screen-touch) .main{padding:20px 3vw 5vh}
body:not(.wv-screen-touch) .homeHero{margin:-20px -3vw 0;padding:clamp(26px,3vw,58px) 4vw;min-height:clamp(260px,43vh,520px)}
body:not(.wv-screen-touch) .heroContent{max-width:64%}
body:not(.wv-screen-touch) .homeHero h1{font-size:clamp(34px,4vw,76px);line-height:1.06}
body:not(.wv-screen-touch) .section h2{font-size:clamp(21px,1.75vw,34px)}
body:not(.wv-screen-touch) .section{margin-top:clamp(18px,2vh,30px)}
body:not(.wv-screen-touch) .rail{grid-auto-columns:clamp(138px,13vw,250px);gap:clamp(12px,1.2vw,24px);padding:8px 6px 12px}
body:not(.wv-screen-touch) .channelRail{grid-auto-columns:clamp(180px,19vw,365px)}
body:not(.wv-screen-touch) .tile .name{font-size:clamp(15px,1.15vw,23px);padding:10px;line-height:1.3;height:3.9em}
body:not(.wv-screen-touch) .categoryButton,body:not(.wv-screen-touch) .channelButton,body:not(.wv-screen-touch) .heroActions button{min-height:48px;font-size:inherit}
body:not(.wv-screen-touch) .vodGrid{grid-template-columns:repeat(auto-fill,minmax(clamp(130px,12vw,230px),1fr))}
body:not(.wv-screen-touch) .vodCinema{grid-template-columns:minmax(180px,21%) minmax(0,1fr)}
body:not(.wv-screen-touch) .liveCinema{grid-template-columns:minmax(170px,20%) minmax(200px,29%) minmax(0,1fr)}
body:not(.wv-screen-touch) .liveScroll{max-height:calc(100vh - 170px)}
body:not(.wv-screen-touch) .detailCinema{width:min(1120px,91vw)!important}
body:not(.wv-screen-touch) .detailBody{padding:clamp(22px,2.4vw,46px)}
body:not(.wv-screen-touch) .detailSynopsis{font-size:inherit}
}
@media(max-width:720px) and (orientation:portrait){.homeUtilities{grid-template-columns:1fr;gap:8px}.homeRankings .rail{grid-auto-columns:31%}}
@media(max-height:450px) and (orientation:landscape){.homeUtilities{gap:8px}.homeUtilities .surpriseEntry{padding:10px}.homeUtilities .surpriseEntry h2{font-size:15px}}
body.wv-screen-tv button:focus,body.wv-screen-tv input:focus,body.wv-screen-tv select:focus,body.wv-remote button:focus,body.wv-remote input:focus,body.wv-remote select:focus{outline:3px solid #f2d7ff;outline-offset:3px;box-shadow:0 0 0 5px #7a36be;z-index:2}body.wv-screen-tv .tile:focus,body.wv-remote .tile:focus{outline-offset:-4px}
@media (orientation:landscape) and (min-width:1150px) and (max-width:1439px) and (min-height:500px){
body:not(.wv-screen-touch) .top{gap:8px;padding:12px 2vw}
body:not(.wv-screen-touch) .top .brand{font-size:24px}
body:not(.wv-screen-touch) #topNav{gap:2px}
body:not(.wv-screen-touch) #topNav .nav{font-size:14px;padding:10px 7px;flex:none}
body:not(.wv-screen-touch) .top .search{width:142px;min-width:0;font-size:14px;flex:none}
body:not(.wv-screen-touch) .top #refresh,body:not(.wv-screen-touch) .profileShortcut{width:42px;height:44px}
body:not(.wv-screen-touch) .homeHero{min-height:clamp(260px,39vh,320px);padding:22px 3.5vw}
body:not(.wv-screen-touch) .homeHero h1{font-size:clamp(34px,3.7vw,54px)}
body:not(.wv-screen-touch) .section{margin-top:16px}
body:not(.wv-screen-touch) .rail{grid-auto-columns:clamp(110px,10.2vw,144px);gap:12px;padding:6px 4px 10px}
body:not(.wv-screen-touch) .channelRail{grid-auto-columns:clamp(160px,17vw,240px)}
body:not(.wv-screen-touch) .tile .name{font-size:14px;line-height:1.25;height:3.5em;padding:6px}
}
.top #settingsShortcut{display:grid;place-items:center;flex:0 0 34px;width:34px;height:34px;padding:0;border:0;background:transparent;font-size:23px;line-height:1;color:#ded8e8}.top #settingsShortcut:hover,.top #settingsShortcut:focus-visible{background:#30213e}.profilePersonal{display:flex;flex-wrap:wrap;gap:10px;margin:20px 0}.profilePersonal h2{width:100%;font-size:18px;margin:0 0 4px}.profilePersonal button{min-height:44px}.entry-mode #settingsShortcut{display:none}
.personalPoster{display:block;text-align:left;min-width:0}.personalPoster .poster{position:relative;overflow:hidden}.personalPoster .name{display:block;height:auto;min-height:2.6em;padding:6px 5px 0;white-space:normal}.personalMeta{display:block;padding:3px 5px 8px;color:#c5b8d4;font-size:12px;line-height:1.4;overflow-wrap:anywhere}.personalProgress{position:absolute;bottom:0;left:0;right:0;height:5px;background:#ffffff40;z-index:2}.personalProgress span{display:block;height:100%;background:#b879ff}.homePersonalSection .caption{margin:4px 0 12px}.personalPosterRail{grid-auto-columns:clamp(112px,11vw,190px)}
.homeHero .heroMeta{font-size:13px;letter-spacing:.025em;color:#e1d9ee;margin:6px 0}.heroSynopsis{max-width:62ch;font-size:clamp(12px,1.1vw,18px);line-height:1.45;color:#e4deed;margin:6px 0 12px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}.heroSynopsis[hidden]{display:none}.homeHero .heroContent{animation:wvHeroReveal .24s ease-out}@keyframes wvHeroReveal{from{opacity:.65;transform:translateY(4px)}to{opacity:1;transform:translateY(0)}}@media(prefers-reduced-motion:reduce){.homeHero .heroContent{animation:none}}@media(max-height:760px) and (orientation:landscape){.heroSynopsis{font-size:12px;line-height:1.3;margin:4px 0 8px}}

/* Cinema reference refinement: web frontend only. */
.msxExit[hidden]{display:none!important}.entryFooter .msxExit{margin:10px auto;display:block}.topTools{display:flex;align-items:center;gap:12px;flex:none}.topClock{font-variant-numeric:tabular-nums;font-size:14px;font-weight:700;white-space:nowrap}.expiryNotice{font-size:11px;background:#4a3420;color:#ffd48b;border-radius:12px;padding:4px 8px;white-space:nowrap}.expiryNotice[hidden]{display:none!important}.expiryNotice[data-expiry=normal]{background:#292431;color:#f5efff}.expiryNotice[data-expiry=soon]{background:#492b10;color:#ffd99f}.expiryNotice[data-expiry=urgent]{background:#582815;color:#ffe1bf}.expiryNotice[data-expiry=expired]{background:#701d33;color:#ffe1ea}.searchControl{position:relative;display:flex;align-items:center}.top #searchShortcut{display:grid;place-items:center;border:0;background:transparent;padding:0;width:38px;height:38px;flex:none}.searchControl .search{display:none}.searchControl.searchOpen .search{display:block;position:absolute;top:calc(100% + 9px);right:0;width:min(340px,75vw)!important;min-height:42px;background:#201a29;border:1px solid #8360ab;z-index:12;box-shadow:0 8px 30px #0008}.top #refresh{display:grid;place-items:center;flex:0 0 30px;width:30px;height:34px;padding:0;background:transparent;border:0;font-size:20px}.profileShortcut{border-radius:8px;aspect-ratio:1;display:grid;place-items:center}.profileShortcut svg{width:58%;height:58%}.heroInfoButton{width:44px;min-width:44px;aspect-ratio:1;border-radius:50%!important;padding:0!important}.homeHero .heroActions{align-items:center;gap:10px;margin-top:12px}.homeHero .heroActions > .heroFavorite{border-radius:24px;background:#15131ab0}.homeHero .heroActions .dots{margin:0 0 0 4px;gap:2px;flex-wrap:wrap}.homeHero .dots button{min-height:20px;width:16px;min-width:16px;padding:0}.homeHero .dots button:after{inset:auto;left:50%;top:50%;width:6px;height:6px;transform:translate(-50%,-50%);background:#8b8790}.homeHero .dots button.active{width:24px}.homeHero .dots button.active:after{width:18px;background:#eee}.homeHero .heroTag{display:inline-block;background:#eeeaf6;color:#211829;border-radius:4px;padding:4px 8px;font-weight:700}.homeHero .heroMeta{display:inline;margin-left:9px}.homeHero h1{margin:9px 0;text-transform:uppercase;font-weight:900;letter-spacing:-.035em}.epgProgress{height:4px;margin:8px 0;background:#3b3445;border-radius:4px;overflow:hidden}.epgProgress span{display:block;height:100%;background:#b879ff}.livePreview .previewControls{background:transparent;border:1px solid #51465d;border-radius:24px;font-size:12px;padding:8px 12px}.livePreview .heroActions{gap:8px;align-items:center}.livePreview .epgEntry.onAir{background:transparent;border-left:0;padding-left:0}.livePreview .epgEntry.onAir strong{font-size:clamp(18px,1.8vw,32px)}.livePreview .epgEntry.onAir p{-webkit-line-clamp:3}.livePreview .epgGuide h3{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:#b9b2c1}
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
body:not(.wv-screen-touch){--bg:#0d0c10}
body:not(.wv-screen-touch) .top{background:#101014e8;border-bottom:0;padding:12px 2.5vw;gap:10px}
body:not(.wv-screen-touch) #topNav .nav.active{background:#302b37;border-bottom-color:#b879ff}
body:not(.wv-screen-touch) #topNav .nav{color:#c6c2cc}
body:not(.wv-screen-touch) #topNav .nav.active{color:#fff}
body:not(.wv-screen-touch) .homeHero{padding:22px 3vw;min-height:clamp(260px,36vh,440px);background-color:#0d0c10;box-shadow:none}
body:not(.wv-screen-touch) .homeHero .heroContent{max-width:68%}
body:not(.wv-screen-touch) .homeHero h1{font-size:clamp(34px,4.2vw,80px);line-height:1.04;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
body:not(.wv-screen-touch) .homeHero .heroSynopsis{font-size:clamp(13px,1.1vw,19px);max-width:62ch}
body:not(.wv-screen-touch) .liveCinema{grid-template-columns:minmax(155px,18%) minmax(220px,40%) minmax(0,1fr);gap:clamp(14px,1.6vw,26px)}
body:not(.wv-screen-touch) .liveCategories{border-right:1px solid #27242c;padding-right:14px}
body:not(.wv-screen-touch) .liveCategories .categoryButton{border:0;background:transparent;color:#c8c3cf}
body:not(.wv-screen-touch) .liveCategories .categoryButton.selected{background:#30283b;color:white}
body:not(.wv-screen-touch) .liveChannels .channelButton{border:0;background:#151319;border-radius:7px;min-height:54px}
body:not(.wv-screen-touch) .liveChannels .channelButton.selected{background:#f2eef6;color:#1c1623}
body:not(.wv-screen-touch) .liveChannels .channelButton img{width:56px;height:36px;object-fit:contain}
body:not(.wv-screen-touch) .liveChannels .channelButton span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
}
@media(max-width:720px) and (orientation:portrait){.topTools{gap:2px}.topClock,.expiryNotice{display:none}.top #searchShortcut{width:30px;height:30px}.searchControl.searchOpen .search{right:-55px}}
@media(max-height:450px) and (orientation:landscape){.topTools{gap:4px}.expiryNotice{display:none}.topClock{font-size:11px}.top #searchShortcut{width:30px;height:30px}}


/* VOD cinema: neutral catalogue surfaces and predictable poster proportions. */
.vodFilterBar{display:flex;align-items:center;gap:5px;min-width:0}
.vodFilterBar .categoryFilter{flex:1;width:0;min-width:0;margin:0}
.vodClearFilter[hidden]{display:none!important}
.vodClearFilter{flex:0 0 32px;height:36px;padding:0;font-size:20px;border-radius:7px;background:#211b2c}
.vodCategoryCount{margin:8px 0 10px;font-size:12px}
.vodGrid .poster{aspect-ratio:2/3}
.vodGrid .tile .name{font-weight:600}
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
body:not(.wv-screen-touch) .vodCinema{grid-template-columns:minmax(160px,18%) minmax(0,1fr);gap:clamp(16px,2vw,32px)}
body:not(.wv-screen-touch) .vodCategories{background:transparent;border:0;border-right:1px solid #27242c;border-radius:0;padding:0 14px 0 0}
body:not(.wv-screen-touch) .vodCategories .categoryButton{background:transparent;border:0;border-radius:6px;padding:10px 12px;color:#c8c3cf}
body:not(.wv-screen-touch) .vodCategories .categoryButton.selected{background:#30283b;color:#fff}
body:not(.wv-screen-touch) .vodHeader h1{font-size:clamp(23px,2.6vw,44px);line-height:1.12;margin:4px 0}
body:not(.wv-screen-touch) .vodGrid{grid-template-columns:repeat(6,minmax(0,1fr));gap:clamp(10px,1.2vw,24px)}
body:not(.wv-screen-touch) .vodGrid .tile{background:#151319;border-color:#29242f;border-radius:9px}
body:not(.wv-screen-touch) .vodGrid .tile .name{height:3.5em;padding:8px;font-size:clamp(13px,1.15vw,20px);line-height:1.25}
body:not(.wv-screen-touch) .vodGrid .tile:focus-visible{outline-offset:-3px;outline-color:#e5ceff}
}


/* Cinema details and season browser. */
.seriesBanner .vodEyebrow{display:block;margin-top:14px}
.episodeHeading,.seasonColumn h2{font-size:clamp(18px,1.6vw,28px);margin:0 0 14px}
.episodeStatus{margin:14px 0}
.episodeButton{border-radius:8px;border:1px solid #2c2633}
.episodeButton:focus-visible,.seasonTabs .categoryButton:focus-visible{outline:3px solid #dfc5ff;outline-offset:1px}
.detailBody .heroActions button{border-radius:24px}
.detailFact{background:#211b2c;border-color:#393040}
@media(orientation:landscape) and (min-width:960px) and (min-height:500px){
body:not(.wv-screen-touch) .detailCinema{grid-template-columns:minmax(0,34%) minmax(0,1fr);width:min(1320px,90vw)!important;background:#151319;border-color:#342b40}
body:not(.wv-screen-touch) .detailArt{background-position:center;background-size:cover}
body:not(.wv-screen-touch) .detailBody h2{font-size:clamp(28px,3.2vw,52px);line-height:1.08;overflow-wrap:anywhere}
body:not(.wv-screen-touch) .seriesBanner{border-radius:0;min-height:180px;padding:22px 28px;background-color:#141119}
body:not(.wv-screen-touch) .episodeCinema{grid-template-columns:minmax(160px,20%) minmax(0,1fr);gap:24px}
body:not(.wv-screen-touch) .seasonColumn{padding-right:16px;border-right:1px solid #29242f;min-width:0}
body:not(.wv-screen-touch) .seasonTabs .categoryButton{background:transparent;border:0;min-height:44px}
body:not(.wv-screen-touch) .seasonTabs .categoryButton.selected{background:#30283b}
body:not(.wv-screen-touch) .episodeButton{min-height:62px;background:#17151b}
}


/* Keep the carousel focus target compact without sacrificing keyboard access. */
.homeHero .heroActions .dots button{height:24px;min-height:24px;min-width:20px;width:20px;border:0;border-radius:5px;background:transparent}
.homeHero .heroActions .dots button.active{width:26px;min-width:26px}
.homeHero .heroActions .dots button:focus-visible{outline:2px solid #d7b5ff;outline-offset:-2px}
.channelArt{position:relative;width:52px;height:34px;flex:0 0 52px;display:grid;place-items:center;background:#26212d;border-radius:6px;color:#b6a9c6;overflow:hidden}
.channelArt .channelFallback{font-size:10px;font-weight:700;letter-spacing:.05em}
.channelArt img{position:absolute;inset:0;width:100%!important;height:100%!important;object-fit:contain}
.channelIdentity{min-width:0;flex:1;display:flex;flex-direction:column;gap:5px}
.channelName{display:block;line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.channelNow{font-size:.8em;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:.8}
.channelProgress{height:3px;background:#7775;border-radius:3px;overflow:hidden}
.channelProgress span{display:block;height:100%;background:#8952cc}
.channelNow[hidden],.channelProgress[hidden]{display:none!important}
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
 body:not(.wv-screen-touch) .liveChannels .channelButton{min-height:clamp(62px,8vh,88px);padding:9px 12px;gap:12px}
 body:not(.wv-screen-touch) .liveChannels .channelArt{width:clamp(58px,5vw,86px);height:clamp(38px,5vh,56px);flex-basis:clamp(58px,5vw,86px)}
}


/* RC1 physical-device fixes: no native WebView placeholder for blocked HTTP. */
.playBlocked{background:#080709;color:#f4edf9;min-height:clamp(180px,45vh,440px);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;text-align:center;padding:24px;box-sizing:border-box}
.playBlocked p{max-width:58ch;color:#d1c8da;margin:0}
.cinemaMode .playBlocked{height:100%;padding-top:96px}
.previewBlocked{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:8px;padding:12px;box-sizing:border-box}
.previewBlocked p{margin:0}
.homeHero .heroInfoLine{display:flex;align-items:center;gap:8px;min-width:0}.homeHero .heroInfoLine .heroTag{flex:0 0 auto}.homeHero .heroInfoLine .heroMeta{display:block;flex:1;min-width:0;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.homeHero h1{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;line-height:1.08;min-height:2.16em}
.homeHero .heroSynopsis,.homeHero .heroSynopsis[hidden]{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;min-height:2.9em;line-height:1.45}
.homeHero .heroSynopsis[hidden]{visibility:hidden}
@media (orientation:landscape){.homeHero{margin-top:0!important}.homeHero .heroContent{min-width:0}}
html{scroll-padding-top:96px}


/* Premium transport, real media state and remote focus. */
.premiumTransport{padding:12px 2%;background:#0c0b10;color:#fff}
.premiumTransport input[type=range]{width:100%;accent-color:#e8d8ff;cursor:pointer}
.mediaTimes{display:flex;justify-content:space-between;font-size:13px;color:#d8d4dd;font-variant-numeric:tabular-nums}
.transportButtons{display:flex;justify-content:center;gap:clamp(10px,2vw,28px);flex-wrap:wrap;margin-top:10px}
.transportButtons button{background:transparent;border:0;display:flex;flex-direction:column;align-items:center;gap:6px;padding:4px;min-width:64px;color:white}
.transportButtons button span{display:grid;place-items:center;background:#302d34;border-radius:50%;width:48px;height:48px;font-size:23px}
.transportButtons button small{font-size:12px;white-space:nowrap}
.transportButtons #mediaToggle span{background:white;color:#17141d;width:56px;height:56px}
.transportButtons button:focus-visible{outline:2px solid #dec1ff;outline-offset:2px;border-radius:9px}
.transportButtons button:disabled{opacity:.35}
.cinemaMode .premiumTransport{position:absolute;bottom:0;left:0;right:0;background:linear-gradient(transparent,#080709e8 25%,#080709);padding:24px 5vw 14px;z-index:2}.cinemaMode .playerbar{padding:18px 4vw;align-items:center}.cinemaMode .playerbar h2{font-size:clamp(18px,2.2vw,38px)}
.cinemaMode.cinemaIdle .premiumTransport{visibility:hidden;pointer-events:none}
.cinemaMode #playMsg{bottom:165px}
.cinemaMode #playRetry{bottom:205px}
.cinemaMode #marathonToggle{bottom:250px}
.cinemaMode #marathonPanel{bottom:165px}
/* Error state is a separate in-flow layout: no transport can overlap the recovery action. */
.cinemaMode.mediaBlocked .player{justify-content:flex-start;min-height:100%;height:auto}
.cinemaMode.mediaBlocked .playerbar{position:relative;order:-1;flex:0 0 auto;padding:8px 3vw}
.cinemaMode.mediaBlocked .playBlocked{height:auto;min-height:0;flex:1 0 auto;padding:12px 4vw;gap:8px}
.cinemaMode.mediaBlocked .premiumTransport{position:relative;flex:0 0 auto;padding:8px 3vw;background:#0c0b10}
.cinemaMode.mediaBlocked .playBlocked strong{font-size:clamp(16px,2.2vw,25px)}
.cinemaMode.mediaBlocked .playBlocked p{font-size:clamp(12px,1.55vw,18px);line-height:1.35}
@media(max-height:480px){.cinemaMode.mediaBlocked .transportButtons button span{width:32px;height:32px;font-size:16px}.cinemaMode.mediaBlocked .transportButtons{gap:8px;margin-top:4px}.cinemaMode.mediaBlocked .transportButtons button{min-width:44px;gap:2px}.cinemaMode.mediaBlocked .playerbar h2{font-size:14px}.cinemaMode.mediaBlocked .playerbar button{padding:5px 8px}.cinemaMode.mediaBlocked .playBlocked button{padding:8px 14px}}

body.wv-premium-entry .entry{max-width:1500px;padding:clamp(16px,3vw,44px);justify-content:center;min-height:100vh;gap:clamp(10px,1.6vw,22px)}
body.wv-premium-entry .entryBrand{display:flex;align-items:center;justify-content:space-between;text-align:left;margin:0}
body.wv-premium-entry .entryBrand .brand{font-size:clamp(28px,4vw,54px);letter-spacing:-1.4px}body.wv-premium-entry .entryBrand small{letter-spacing:2px;margin:0;font-size:clamp(13px,1.6vw,20px)}
body.wv-premium-entry .entryGrid{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(18px,3vw,48px);align-items:stretch}
body.wv-premium-entry .entryCard{padding:clamp(16px,2.3vw,34px);background:#15111d;border:1px solid #4b385d;border-radius:18px;box-shadow:none}
body.wv-premium-entry .entryCard h1{font-size:clamp(24px,3.2vw,44px);margin:5px 0 8px}
body.wv-premium-entry .entryCard p{font-size:clamp(13px,1.35vw,18px);line-height:1.4;margin:0 0 12px}
body.wv-premium-entry .entryRight{background:transparent;border-color:transparent;padding-left:0}
body.wv-premium-entry.wv-entry-context-missing .entryGrid{grid-template-columns:minmax(0,1fr);max-width:760px;width:100%;margin:auto}body.wv-premium-entry.wv-entry-context-missing .entryLogin,body.wv-premium-entry.wv-entry-context-missing .entryRight .entryInfo,body.wv-premium-entry.wv-entry-context-missing .entryRight .entrySteps{display:none}body.wv-premium-entry.wv-entry-context-missing .entryRight{padding:clamp(16px,3vw,32px);background:#17121e;border-color:#49365e}
body.wv-premium-entry .entryQrRow{display:flex;align-items:center;gap:12px;min-width:0}body.wv-premium-entry .entryQrRow img{width:clamp(92px,10vw,144px);height:auto;flex:none;background:#fff;display:block}body.wv-premium-entry .entryQrRow img[hidden]{display:none}body.wv-premium-entry .entryQrRow .entrySteps{flex:1;min-width:0}body.wv-premium-entry .entrySteps{margin:10px 0 16px}body.wv-premium-entry .entrySteps li{font-size:clamp(13px,1.45vw,20px);margin:8px 0}
body.wv-premium-entry .entryInfo{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:10px;margin:12px 0}
body.wv-premium-entry .macPanel{margin:0;padding:clamp(12px,1.5vw,20px);background:#1b1425;border-color:#49365e;min-width:0}
body.wv-premium-entry .macPanel small{font-size:clamp(10px,1vw,14px);letter-spacing:1px}
body.wv-premium-entry .macValue{font-size:clamp(14px,1.4vw,24px);font-family:monospace;letter-spacing:0;white-space:normal;word-break:break-word;overflow-wrap:anywhere;min-width:0;max-width:100%;margin-top:8px;color:white}
body.wv-premium-entry .entryState{font-size:clamp(13px,1.4vw,18px);margin:12px 0;color:#e2d5f0}
body.wv-premium-entry #entryLoginMount .emptyCard{background:none;border:0;padding:0;margin:0;max-width:none}
body.wv-premium-entry #entryLoginMount h2{display:none}
body.wv-premium-entry #entryLoginMount label{display:block;margin:8px 0;color:#e5d9f4;font-size:clamp(12px,1.2vw,16px)}
body.wv-premium-entry #entryLoginMount input{display:block;width:100%;padding:clamp(8px,1vw,14px);margin:4px 0;background:#211a2c;border:1px solid #4b3d5c;border-radius:10px;color:white;font-size:clamp(14px,1.4vw,18px)}
body.wv-premium-entry #entryLoginMount input:disabled{opacity:.65}
body.wv-premium-entry #entryLoginMount button,body.wv-premium-entry #check{display:block;width:100%;padding:clamp(9px,1.1vw,15px);border:1px solid #a36fe5;border-radius:12px;background:#7437bf;color:white;font-weight:700;font-size:clamp(14px,1.5vw,20px);margin-top:8px}
body.wv-premium-entry #entryLoginMount button:disabled{background:#30253e;opacity:.65}
body.wv-premium-entry #activation button:focus,body.wv-premium-entry #activation input:focus{outline:3px solid #fff;outline-offset:3px;color:#fff;box-shadow:none}
body.wv-premium-entry .entryFooter{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0;text-align:left}
@media(max-width:720px) and (orientation:portrait){body.wv-premium-entry .entryGrid{grid-template-columns:1fr}body.wv-premium-entry .entryRight{padding:14px}body.wv-premium-entry .entryFooter{flex-wrap:wrap}}
@media(max-height:500px) and (orientation:landscape){body.wv-premium-entry .entry{padding:12px 22px;gap:8px}body.wv-premium-entry .entryCard{padding:12px}body.wv-premium-entry .entryCard h1{font-size:24px}body.wv-premium-entry .entryCard p{margin-bottom:6px}body.wv-premium-entry .entrySteps{margin:6px 0}body.wv-premium-entry .entrySteps li{margin:4px 0}body.wv-premium-entry .entrySteps b{width:22px;height:22px}body.wv-premium-entry .entryInfo{margin:6px 0}body.wv-premium-entry .entryState{margin:6px 0}body.wv-premium-entry #entryLoginMount label{margin:4px 0}body.wv-premium-entry #entryLoginMount input{padding:6px;margin:2px 0}body.wv-premium-entry #entryLoginMount button,body.wv-premium-entry #check{padding:7px;margin-top:5px}}

/* Compact entry only: TV overscan-safe two columns, portrait scrollable. */
body.wv-premium-entry .entryQrRow img{width:128px;height:128px;width:clamp(92px,10vw,144px);height:clamp(92px,10vw,144px);object-fit:contain;max-width:100%;border-radius:4px}
body.wv-premium-entry .entryQrRow .entrySteps li{align-items:flex-start;line-height:1.35;overflow-wrap:anywhere}
body.wv-premium-entry .entryBrand small{text-align:right;min-width:0}
body.wv-premium-entry .entryInfo>*{min-width:0}
body.wv-premium-entry .entryFooter button{flex-shrink:0}
body.wv-premium-entry.wv-entry-context-missing .entryQrRow{display:none}
/* Keep the entire activation card and exit control inside HD TV safe area. */
@media (min-height:601px) and (max-height:800px) and (orientation:landscape){
 body.wv-premium-entry .entry{padding:20px 32px;gap:12px}
 body.wv-premium-entry .entryBrand .brand{font-size:40px}
 body.wv-premium-entry .entryCard{padding:18px}
 body.wv-premium-entry .entryCard h1{font-size:32px;margin:4px 0 6px}
 body.wv-premium-entry .entryCard p{font-size:15px;margin-bottom:8px}
 body.wv-premium-entry .entryInfo{margin:8px 0;gap:10px}
 body.wv-premium-entry .macPanel{padding:12px}
 body.wv-premium-entry .macValue{font-size:16px;margin-top:6px}
 body.wv-premium-entry .entryState{margin:8px 0;font-size:15px}
 body.wv-premium-entry .entrySteps{margin:6px 0}
 body.wv-premium-entry .entrySteps li{font-size:14px;margin:6px 0;gap:8px}
 body.wv-premium-entry .entrySteps b{width:24px;height:24px}
 body.wv-premium-entry #entryLoginMount label{margin:6px 0}
 body.wv-premium-entry #entryLoginMount input{padding:9px;margin:3px 0}
 body.wv-premium-entry #entryLoginMount button,body.wv-premium-entry #check{padding:10px;margin-top:6px;font-size:16px}
 body.wv-premium-entry .entryFooter button{padding:9px 14px;margin:0}
}
@media (max-height:600px) and (orientation:landscape){
 body.wv-premium-entry .entry{padding:12px 24px;gap:8px}
 body.wv-premium-entry .entryBrand .brand{font-size:32px}
 body.wv-premium-entry .entryBrand small{font-size:13px}
 body.wv-premium-entry .entryGrid{gap:18px}
 body.wv-premium-entry .entryCard{padding:12px}
 body.wv-premium-entry .entryCard h1{font-size:24px;margin:4px 0 6px}
 body.wv-premium-entry .entryCard p{font-size:13px;margin-bottom:6px}
 body.wv-premium-entry .entryInfo{margin:6px 0;gap:8px}
 body.wv-premium-entry .macPanel{padding:8px}
 body.wv-premium-entry .macValue{font-size:14px;margin-top:4px}
 body.wv-premium-entry .entryState{margin:6px 0;font-size:13px}
 body.wv-premium-entry .entryQrRow{gap:9px}
 body.wv-premium-entry .entryQrRow img{width:112px;height:112px}
 body.wv-premium-entry .entrySteps{margin:4px 0}
 body.wv-premium-entry .entrySteps li{font-size:12px;margin:4px 0;gap:6px}
 body.wv-premium-entry .entrySteps b{width:20px;height:20px}
 body.wv-premium-entry #entryLoginMount label{margin:4px 0}
 body.wv-premium-entry #entryLoginMount input{padding:7px;margin:2px 0}
 body.wv-premium-entry #entryLoginMount button,body.wv-premium-entry #check{padding:8px;margin-top:5px;font-size:14px}
 body.wv-premium-entry .entryFooter{font-size:11px;gap:8px}
 body.wv-premium-entry .entryFooter button{padding:7px 10px;margin:0}
}
@media (max-width:720px) and (orientation:portrait){
 body.wv-premium-entry .entry{justify-content:flex-start;padding:16px;gap:12px}
 body.wv-premium-entry .entryGrid{gap:12px}
 body.wv-premium-entry .entryBrand .brand{font-size:30px}
 body.wv-premium-entry .entryBrand small{font-size:11px;letter-spacing:1px}
 body.wv-premium-entry .entryQrRow img{width:112px;height:112px}
 body.wv-premium-entry .entryInfo{gap:8px}
 body.wv-premium-entry .macPanel{padding:10px}
 body.wv-premium-entry .entryFooter button{max-width:100%;white-space:normal}
}
/* WhoVision Cinema: shared TV visual tokens, no additional assets or libraries. */
body.wv-cinema-theme{--wv-focus:#dab2ff;--wv-accent:#a76af1;--wv-surface:#17141e;--wv-line:#383044}
body.wv-cinema-theme .homeHero{background-color:#110e19;background-image:radial-gradient(ellipse at 82% 30%,#35204b,#110e19 58%);border-radius:12px}
body.wv-cinema-theme .homeHero .heroTag{background:#292039;color:#e7d3ff;border:1px solid #57416f;letter-spacing:.08em}
body.wv-cinema-theme .homeHero h1{text-transform:none;letter-spacing:-.03em}
body.wv-cinema-theme .homeHero .heroActions .primary,body.wv-cinema-theme #detailPlay{background:linear-gradient(110deg,#7835c4,#9b50e6);color:#fff;border:1px solid #ba87f0}
body.wv-cinema-theme .sectionHead h2,body.wv-cinema-theme .section h2{font-weight:700;letter-spacing:-.015em}
body.wv-cinema-theme .tile{background:var(--wv-surface);border-color:var(--wv-line);border-radius:10px}
body.wv-cinema-theme .poster{background:linear-gradient(145deg,#292039,#15121d);color:#bda0e1}
body.wv-cinema-theme .tile .name{color:#f0eaf6;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:anywhere}
body.wv-cinema-theme .tile:focus{border-color:var(--wv-focus);outline:3px solid var(--wv-focus);outline-offset:-3px;z-index:1}
body.wv-cinema-theme .tile:focus .poster img{transform:scale(1.035)}
body.wv-cinema-theme .tile .poster img{transition:transform .14s ease-out}
body.wv-cinema-theme .top button:focus,body.wv-cinema-theme .heroActions button:focus,body.wv-cinema-theme .detailBody button:focus,body.wv-cinema-theme .transportButtons button:focus{outline:2px solid var(--wv-focus);outline-offset:2px}
body.wv-cinema-theme .detailCinema,body.wv-cinema-theme .settingsButton{border-color:var(--wv-line)}
body.wv-cinema-theme.wv-light-motion .tile .poster img,body.wv-cinema-theme.wv-light-motion .tile:focus .poster img{transition:none;transform:none}
body.wv-cinema-theme.wv-light-motion .heroContent{animation:none}
@media(prefers-reduced-motion:reduce){body.wv-cinema-theme .tile .poster img,body.wv-cinema-theme .tile:focus .poster img{transition:none;transform:none}body.wv-cinema-theme .heroContent{animation:none}}
/* Keep the hardware video plane rectangular and visible from the first frame. Padding
   gives the slot a size even on TV browsers without aspect-ratio/inset support. */
.wvPreviewStage{position:relative;width:100%;height:0;padding-top:56.25%;background:#0a0810;outline:1px solid #292036}
.wvPreviewStage #video{position:absolute;top:0;left:0;inset:0;width:100%;height:100%;max-height:none;display:block;object-fit:contain;z-index:1}
.wvPreviewStage #video.wv-live-cover{object-fit:cover}
.wvMediaLoading{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:9px;text-align:center;padding:20px;box-sizing:border-box;background:radial-gradient(ellipse at 50% 25%,#2d1945 0%,#100b19 55%,#08070d 100%);color:#f4efff;pointer-events:none;z-index:1}.wvPreviewStage .wvMediaLoading{z-index:0}.wvMediaLoading[hidden]{display:none!important}.wvMediaLoading .wvLoadingBrand{font-weight:800;font-style:italic;font-size:clamp(19px,2.8vw,36px);letter-spacing:-.05em}.wvLoadingBrand span{color:#c18cff}.wvMediaLoading .wvLoadingTitle{max-width:90%;font-size:clamp(13px,1.5vw,20px);font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.wvMediaLoading .wvLoadingStatus{font-size:clamp(11px,1.1vw,14px);color:#bdb2cc}.wvLoadingSpinner{width:28px;height:28px;box-sizing:border-box;border:2px solid #ffffff20;border-top-color:#c38cff;border-radius:50%;animation:wvLoadingSpin .85s linear infinite}.wvMediaLoading.wvFailed .wvLoadingSpinner{animation:none;border-color:#66517d;border-top-color:#66517d}.wvMediaLoading.wvFailed .wvLoadingStatus{color:#e3d8ee}@keyframes wvLoadingSpin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.wvLoadingSpinner{animation:none}}.cinemaMode .player.wvOpening #video{opacity:0;pointer-events:none}.cinemaMode .wvFullLoading{z-index:1}.wvFullLoading{display:none}.cinemaMode .wvFullLoading:not([hidden]){display:flex}.wvPreviewStage .previewBlocked{position:absolute;inset:0;height:100%;aspect-ratio:auto;z-index:2}.wvLiveInfo{display:none}.wvLiveMode .wvLiveInfo{display:block;margin:0 0 8px;border:1px solid #49365b;border-radius:12px;background:#100c18f2;padding:clamp(10px,1.7vw,24px);color:#f6f0ff}.wvLiveMode #mediaSeek,.wvLiveMode .mediaTimes,.wvLiveMode #mediaBack10,.wvLiveMode #mediaForward10{display:none}.wvLiveMode.cinemaMode .premiumTransport{padding:12px 4vw 12px;background:linear-gradient(transparent,#08070de8 28%,#08070d)}.wvLiveInfoHead{display:flex;align-items:center;gap:12px;margin-bottom:10px}.wvLiveLogo{width:clamp(44px,6vw,84px);height:clamp(44px,6vw,84px);border:1px solid #3c2d4c;border-radius:9px;background:#21172d;position:relative;flex:none;display:grid;place-items:center;font-weight:800;color:#d6b6ff;overflow:hidden}.wvLiveLogo img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#21172d}.wvLiveIdentity{min-width:0;flex:1}.wvLiveCategory{font-size:clamp(10px,1.1vw,15px);color:#bea0de}.wvLiveName{font-size:clamp(19px,2.6vw,37px);font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.wvLiveMeta{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:flex-end;font-size:clamp(11px,1.25vw,17px)}.wvLiveBadge{font-weight:700;white-space:nowrap}.wvLiveBadge:before{content:'●';color:#f05062;margin-right:6px}.wvLiveQuality{padding:3px 8px;border:1px solid #59426e;border-radius:5px;color:#dcc9f4}.wvLivePrograms{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:18px}.wvLiveNext{border-left:1px solid #392b48;padding-left:18px}.wvLiveLabel{font-size:clamp(10px,1.05vw,14px);color:#bc98e1;font-weight:700;letter-spacing:.04em}.wvLiveProgram{display:block;font-size:clamp(13px,1.7vw,23px);font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin:3px 0 7px}.wvLiveProgress{height:4px;background:#392d48;border-radius:3px;overflow:hidden;margin-top:5px}.wvLiveProgress span{display:block;height:100%;background:#b77aff;width:0%}.wvLiveTimes{display:flex;justify-content:space-between;color:#b7a9c7;font-size:clamp(10px,1vw,14px);margin-top:5px}.wvLiveInfo [hidden]{display:none!important}.wvLiveMode.cinemaMode #playMsg{bottom:clamp(220px,33vh,340px)}.wvLiveMode.cinemaMode #playRetry{bottom:clamp(250px,39vh,390px)}.wvLiveMode.cinemaMode.mediaBlocked .wvLiveInfo{display:none}.wvLiveMode.cinemaMode.mediaBlocked #playMsg,.wvLiveMode.cinemaMode.mediaBlocked #playRetry{position:static}@media(max-height:480px){.wvLiveInfoHead{margin-bottom:5px;gap:8px}.wvLiveMode .wvLiveInfo{padding:8px 12px}.wvLiveMode.cinemaMode .premiumTransport{padding:6px 3vw}.wvLiveLogo{width:40px;height:40px}.wvLiveProgram{margin:1px 0 4px}.wvLiveMode .transportButtons{margin-top:4px;gap:9px}.wvLiveMode .transportButtons button span{width:30px;height:30px;font-size:15px}.wvLiveMode.cinemaMode #playMsg{bottom:174px}.wvLiveMode.cinemaMode #playRetry{bottom:202px}}.wvQuickGuide{position:absolute;top:0;bottom:0;left:0;width:min(420px,43%);z-index:8;background:#100c18f5;border-right:1px solid #49365b;padding:clamp(12px,2vw,26px);box-sizing:border-box;display:flex;flex-direction:column;gap:10px;color:#f6f0ff}.wvQuickGuide h2{margin:0;font-size:clamp(18px,2.2vw,30px)}.wvQuickGuide p{margin:0;color:#c7b6d9;font-size:clamp(11px,1.2vw,16px)}.wvQuickRows{overflow-y:auto;min-height:0;display:flex;flex-direction:column;gap:6px}.wvQuickChannel{display:flex;align-items:center;gap:10px;text-align:left;background:#21172d;color:white;border:1px solid #3c2d4c;border-radius:8px;padding:12px;flex-shrink:0}.wvQuickChannel[aria-current=true]{border-color:#a855f7;background:#34204a}.wvQuickChannel:focus{outline:2px solid #c084fc;outline-offset:-2px}.wvQuickChannel span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.wvQuickNumber{color:#c7a3ef;font-size:12px;flex:none}.wvLiveActions{display:flex;gap:8px;margin-top:9px}.wvLiveActions button{font-size:clamp(12px,1.2vw,16px);padding:7px 12px}.wvLiveActions button[disabled]{opacity:.5}.wvEpgFull{position:absolute;inset:0;z-index:9;background:#0d0914f5;color:#f6f0ff;padding:clamp(10px,2vw,28px);box-sizing:border-box;display:flex;flex-direction:column;gap:8px;overflow:auto}.wvEpgHeader,.wvEpgFooter{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.wvEpgHeader h2{margin:0;flex:1;font-size:clamp(18px,2.3vw,32px)}.wvEpgFull button{font-size:clamp(11px,1.1vw,16px);min-width:0}.wvEpgFull button:focus{outline:2px solid #c084fc;outline-offset:-2px}.wvEpgGrid{display:flex;flex-direction:column;gap:5px;flex:1;min-height:0;overflow:auto}.wvEpgRow,.wvEpgAxis{display:grid;grid-template-columns:minmax(100px,23%) minmax(0,1fr);gap:6px;align-items:stretch;flex:none}.wvEpgRow{min-height:clamp(38px,6.5vh,62px)}.wvEpgChannel{background:#21172d;border:1px solid #49365b;border-radius:6px;text-align:left;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;padding:8px}.wvEpgChannel[aria-current=true]{border-color:#c084fc;background:#39204f}.wvEpgTrack{position:relative;min-width:0;min-height:38px;background:#191121;border-radius:6px;background-image:linear-gradient(90deg,transparent 99%,#473456 99%);background-size:25% 100%;overflow:hidden}.wvEpgTick{position:absolute;color:#c6b4d7;font-size:clamp(10px,1vw,14px);white-space:nowrap}.wvEpgCell{position:absolute;top:0;bottom:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border:1px solid #49365b;border-radius:5px;background:#251a32;color:#f5edff;text-align:left;padding:5px;box-sizing:border-box}.wvEpgCell.wvEpgOn{background:#4b2b6b;border-color:#a855f7}.wvEpgEmpty{display:block;padding:8px;color:#bdaacf;font-size:clamp(11px,1.1vw,16px)}.wvEpgNowLine{position:absolute;top:0;bottom:0;width:2px;background:#d397ff;pointer-events:none;z-index:2}.wvEpgDetails{min-height:30px;color:#e0d2ee;font-size:clamp(11px,1.2vw,17px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.wvEpgFooter p{margin:0;flex:1;color:#bdaacf;font-size:clamp(10px,1vw,14px)}.wvLiveMode:not(.wvLiveOptionsOpen) .transportButtons{display:none}.wvLiveMode .wvLiveActions{align-items:center}.wvLiveMode .wvLiveActions button{font-size:clamp(11px,1vw,15px);padding:5px 9px}.wvLiveMode .wvLiveInfo{padding:clamp(8px,1.1vw,16px);margin:0}.wvQuickGuide.wvGuideRight{left:auto;right:0;border-right:0;border-left:1px solid #49365b}.wvQuickCategory{display:flex;gap:6px;align-items:center}.wvQuickCategory button{flex:1;min-width:0;text-overflow:ellipsis;overflow:hidden;white-space:nowrap}.wvQuickFooter{display:flex;gap:6px;flex-wrap:wrap}.wvQuickFooter button{font-size:12px}.wvQuickGuide .wvQuickRows{flex:1}.wvQuickStatus{min-height:1em}.wvLiveMode #playRetry{z-index:5}.liveCinema .liveScroll{scroll-behavior:auto;overscroll-behavior:contain}.liveCinema .categoryButton,.liveCinema .channelButton{flex:none;min-height:42px;transition:background-color .08s,border-color .08s;transform:none}.liveCinema .channelButton:focus,.liveCinema .categoryButton:focus{transform:none;outline:2px solid #c084fc;outline-offset:-2px}.liveCinema .channelName{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.liveCinema .channelIdentity{min-width:0;flex:1}.liveCinema .previewHint{color:#c7b2e0;font-size:12px}@media(min-width:1000px) and (min-height:600px) and (orientation:landscape){
body:not(.wv-screen-touch) .continueSection{margin-top:8px}
body:not(.wv-screen-touch) .continueSection .sectionHead{margin-bottom:3px}
body:not(.wv-screen-touch) .continueRail{grid-auto-columns:clamp(138px,11.5vw,220px);gap:9px;padding:3px 3px 5px}
body:not(.wv-screen-touch) .continueName{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body:not(.wv-screen-touch) .homeRankings .section{margin-top:8px}
body:not(.wv-screen-touch) .homeRankings .section h2{margin-bottom:4px}
body:not(.wv-screen-touch) .homeRankings .rankRail{grid-auto-columns:clamp(90px,13.5vh,170px);gap:10px;padding:4px 4px 6px}
body:not(.wv-screen-touch) .homeRankings .rankRail .tile{background:transparent;border-color:transparent}
body:not(.wv-screen-touch) .continueSection .sectionHead .seeAll{min-height:28px;padding:3px 8px}
body:not(.wv-screen-touch) .continueName{margin:3px 0 1px}
body:not(.wv-screen-touch) .continueTile small{margin:0}
body:not(.wv-screen-touch) .homeRankings .rankRail .rank{font-size:clamp(54px,9vh,110px)}
body:not(.wv-screen-touch) .homeRankings .rankRail .name{font-size:13px;line-height:1.2;height:2.6em;padding:1px 2px;min-height:0}
}
@media(min-width:1000px) and (min-height:600px) and (max-height:800px) and (orientation:landscape){
body:not(.wv-screen-touch) .continueRail{grid-auto-columns:clamp(120px,10vw,180px);padding-bottom:3px}
body:not(.wv-screen-touch) .continueSection{margin-top:6px}
body:not(.wv-screen-touch) .homeRankings .section{margin-top:6px}
body:not(.wv-screen-touch) .homeRankings .rankRail{padding-top:3px;padding-bottom:4px}
}

@media (max-width: 480px) and (orientation: portrait){.liveCinema{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.liveCategories,.liveChannels,.livePreview{min-width:0}.liveCinema .categoryButton,.liveCinema .channelButton{overflow-wrap:anywhere;min-width:0;max-width:100%}.liveCinema .liveScroll{min-width:0}}

.wvQualityDialog{position:absolute;z-index:13;top:16%;left:50%;width:340px;max-width:90%;margin-left:-170px;max-height:72%;overflow:auto;background:#151021;border:1px solid #624589;border-radius:12px;color:#f6f0ff;padding:16px;box-shadow:0 8px 30px #050208c9}
@media(max-width:380px){.wvQualityDialog{left:5%;margin-left:0}}
.wvQualityDialog h2{font-size:19px;margin:0 0 8px}.wvQualityDialog .caption{font-size:13px;margin:0 0 10px}
.wvQualityChoices{display:flex;flex-direction:column;gap:4px;margin-bottom:10px}.wvQualityChoices button{text-align:left;padding:7px 10px;border-color:#514163}.wvQualityChoices button[aria-current="true"]{background:#442661;border-color:#a56ae4}.wvQualityChoices button[aria-current="true"]:before{content:'✓ ';color:#e3c8ff}
#play .wvQualityDialog button:focus,#wvQualityButton:focus{outline:2px solid #cf9dff;outline-offset:-2px}
#wvQualityButton{border:1px solid #49326e;border-radius:9px;background:#211631;color:inherit;padding:3px 7px;font:inherit}
/* Live-only, outside the compositing plane of the shared video. */
body.wvUnifiedLive:not(.wvUnifiedMenu) .top{display:none!important}
/* Match the viewport, not the old global TV scroll ceiling (100vh - 170px).
   The Home bar, when revealed, takes only its measured height in this column. */
body.wvUnifiedLive:not(.wvUnifiedWatching):not(.entry-mode){overflow:hidden}
body.wvUnifiedLive:not(.wvUnifiedWatching):not(.entry-mode) .stage{
 position:fixed;top:0;right:0;bottom:0;left:0;inset:0;width:100%;height:100%;height:100dvh;
 margin:0;min-height:0;display:flex;flex-direction:column
}
body.wvUnifiedLive:not(.wvUnifiedWatching) .stage>.top{flex:0 0 auto}
body.wvUnifiedLive .mobileNav{display:none!important}
body.wvUnifiedLive:not(.wvUnifiedWatching):not(.entry-mode) .main{flex:1 1 0;min-height:0;padding:0!important}
body.wvUnifiedLive:not(.wvUnifiedWatching):not(.entry-mode) #catalog,
body.wvUnifiedLive:not(.wvUnifiedWatching):not(.entry-mode) #content{height:100%;min-height:0}
.wvUnifiedLive .wvUnifiedShell{--wvcols:minmax(130px,20%) minmax(180px,38%) minmax(0,1fr);height:100%;width:100%;display:flex;flex-direction:column;gap:0;min-height:0}
.wvUnifiedLive.wvUnifiedMenu .wvLiveContext{display:none}
.wvLiveMenuHint{flex:none;margin:0;padding:3px 14px;color:#dec9f5;background:#110c1b;font-size:12px}
.wvLiveMenuHint[hidden]{display:none}
.wvUnifiedLive .wvLiveContext,.wvUnifiedLive .wvUnifiedShell .liveCinema{display:grid;grid-template-columns:var(--wvcols);gap:12px}
.wvLiveContext{align-items:center;flex:none;padding:8px 14px;background:#110c1b;border-bottom:1px solid #38244e}
.wvLiveContext .brand{font-size:clamp(19px,2.1vw,31px)}.wvLiveContext h1{margin:0;font-size:clamp(14px,1.4vw,22px)}.wvLiveContext h1 small{margin-left:10px;font-size:11px;color:#beabd5;white-space:nowrap}
.wvLiveContextAside{display:flex;justify-content:flex-end;align-items:center;gap:10px;text-align:right;color:#c9b8df;font-size:12px}
.wvLiveContextAside button{font-size:11px;padding:3px 7px}
body.wvUnifiedLive .wvUnifiedShell .liveCinema{flex:1 1 0;height:100%;min-height:0;grid-template-rows:minmax(0,1fr);padding:10px 14px 0}
.wvUnifiedShell .liveCategories,.wvUnifiedShell .liveChannels{display:flex;flex-direction:column;height:100%;min-height:0;min-width:0}
body.wvUnifiedLive .wvUnifiedShell .liveScroll{height:100%;max-height:none;min-height:0;flex:1 1 0;overflow-y:auto;padding:3px 3px 24px;scroll-padding:6px 0;scroll-behavior:auto;overflow-anchor:none}
.wvUnifiedShell .categoryButton{justify-content:space-between;padding:5px 8px;white-space:normal}
.wvUnifiedShell .categoryButton small{color:#c7b2e0;white-space:nowrap}
.wvQualityChoices button[data-stable="true"]:after{content:"Padrão";float:right;color:#d8a7ff;font-size:11px}.wvUnifiedDivider{border:0;border-top:1px solid #3d2853;width:100%;margin:4px 0}
.wvUnifiedShell .channelButton{gap:7px;padding:5px 8px;border-left:3px solid transparent}
body.wvUnifiedLive .wvUnifiedShell .liveChannels .channelButton.selected{background:#281838;border-color:#463057;border-left-color:#bb78ff;color:#fff}
body.wvUnifiedLive .wvUnifiedShell .channelButton,body.wvUnifiedLive .wvUnifiedShell .categoryButton,
body.wvUnifiedLive .wvUnifiedActions button,#wvDayGuide button{-webkit-appearance:none;appearance:none;transition:none}
body.wvUnifiedLive .wvUnifiedShell button:focus,
body.wvUnifiedLive .wvUnifiedShell .liveChannels .channelButton:focus,
body.wvUnifiedLive .wvUnifiedShell .liveCategories .categoryButton:focus,
body.wvUnifiedLive.wvUnifiedMenu .top button:focus,
body.wvUnifiedLive #wvDayGuide button:focus{
 background:#532989;color:#fff;outline:3px solid #fff;outline-offset:-3px;box-shadow:none
}
body.wvUnifiedLive .wvUnifiedShell button:focus .wvChannelCountIndex,
body.wvUnifiedLive .wvUnifiedShell button:focus .channelName,
body.wvUnifiedLive .wvUnifiedShell button:focus .wvChannelQuality,
body.wvUnifiedLive .wvUnifiedShell button:focus small{color:#fff}
.wvChannelCountIndex{font-size:11px;color:#bcabd5;min-width:18px}
.wvChannelQuality{font-size:10px;flex:none;padding:2px 5px;border:1px solid #624787;background:#291b3d;color:#ead8ff;border-radius:5px;white-space:nowrap}
.wvUnifiedShell .livePreview{min-width:0;min-height:0}
.wvUnifiedShell .wvPreviewStage{margin-bottom:8px}
.wvUnifiedMeta{display:flex;align-items:center;gap:7px}.wvUnifiedMeta strong{color:#f7b0d0;font-size:11px}
.wvUnifiedShell .livePreview h2{font-size:clamp(16px,1.8vw,28px);margin:5px 0}
/* Grade: no clipping, transforms or effects on the shared video surface. */
.wvUnifiedShell .livePreview{display:flex;flex-direction:column}
.wvUnifiedShell .livePreview .wvLiveContextAside{justify-content:space-between;flex:none;margin:0 0 6px;min-height:22px;line-height:1.2}
.wvUnifiedShell .livePreview .wvLiveContextAside time{font-variant-numeric:tabular-nums;font-size:clamp(10px,1vw,15px)}
.wvUnifiedShell .wvPreviewStage{flex:none}
.wvPreviewOverlay{position:absolute;top:0;right:0;bottom:0;left:0;z-index:5;display:flex;flex-direction:column;justify-content:space-between;pointer-events:none}
.wvPreviewOverlayTop,.wvPreviewOverlayBottom{display:flex;align-items:center;gap:7px;padding:6px}
.wvPreviewOverlayTop{justify-content:space-between}.wvPreviewOverlayTop strong,.wvPreviewHint{padding:3px 6px;background:#1a102be8;color:#ffe7f2;font-size:clamp(9px,.85vw,13px);border-radius:4px;white-space:nowrap}
.wvPreviewOverlayBottom{background:linear-gradient(0deg,#0a0614f0,transparent);color:white;padding-top:14px}
.wvPreviewIdentity{display:flex;align-items:center;flex:1;min-width:0;gap:7px;justify-content:space-between}
.wvUnifiedShell .wvPreviewIdentity h2{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;margin:0;font-size:clamp(12px,1.5vw,25px)}
.wvPreviewLogo{position:relative;flex:none;width:32px;height:24px;display:grid;place-content:center;font-size:9px;background:#1e162b}
.wvPreviewLogo img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
.wvCategoryLabel{display:flex;align-items:center;gap:6px;min-width:0}.wvCategoryIcon{color:#e0baff;min-width:14px;font-weight:bold}
.wvChannelText{flex:1 1 auto;min-width:0;display:block}
.wvChannelProgram{color:#d5c4e5;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:clamp(10px,1vw,15px);line-height:1.25}
.wvGradeGuide{min-width:0;flex:0 1 auto;font-size:clamp(11px,1.06vw,17px);color:#f1e9fd}
.wvGradeGuide [hidden],.wvPreviewOverlay[hidden]{display:none}
.wvGradeGuide h3{margin:3px 0;font-size:clamp(13px,1.2vw,20px);line-height:1.2}
.wvGradeNowHeader,.wvGradeHours{display:flex;align-items:center;justify-content:space-between;gap:6px}
.wvGradeNowHeader strong,.wvGradeNext h3{color:#e9c8ff;font-size:.9em;letter-spacing:.04em}
.wvGradeNowHeader strong:before{content:'● ';color:#f16587}
.wvGradeRemaining,.wvGradeHours{font-size:.8em;color:#dfcfe9;white-space:nowrap}
.wvGradeProgress{height:5px;background:#36284a;margin:5px 0 3px}.wvGradeProgressFill{display:block;height:100%;width:0;background:#bf86ff}
.wvGradeSynopsis{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:.9em;line-height:1.26;margin:5px 0}
.wvGradeNext ol{list-style:none;margin:0 0 4px;padding:0}
.wvGradeNext li{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:baseline;gap:6px;padding:2px 0;border-bottom:1px solid #2c223a}
.wvGradeNext li strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.wvGradeNext li small,.wvGradeNext li time{color:#ddcdec;font-size:.86em;white-space:nowrap}
.wvUnifiedShell .livePreview p[role=status]:empty{display:none}
@media(max-height:600px){.wvGradeSynopsis{display:none}.wvGradeNext li:nth-child(n+3){display:none}}
.wvUnifiedActions{display:flex;gap:7px}.wvUnifiedActions button{padding:6px 9px;font-size:12px}
.wvUnifiedDialog{position:fixed;top:17%;left:18%;right:18%;z-index:20;background:#181123;color:#f9ecff;border:1px solid #6e4a94;border-radius:10px;padding:14px;max-height:62vh;overflow:auto}
#wvDayGuide{position:fixed;top:0;right:0;bottom:0;left:0;inset:0;z-index:80;display:flex;align-items:center;justify-content:center;background:#0b0717d6;background:rgba(11,7,23,.84);padding:4vh 5vw;color:#fdfaff}
.wvDayGuidePanel{width:100%;max-width:1120px;height:90%;max-height:84vh;min-height:0;display:flex;flex-direction:column;background:#181123;border:1px solid #724c99;border-radius:12px;padding:16px;box-shadow:0 12px 36px #0009}
.wvDayGuideHead{display:flex;align-items:center;justify-content:space-between;gap:10px;flex:0 0 auto}.wvDayGuideHead h2{margin:0;font-size:clamp(18px,2vw,30px)}.wvDayGuideHead p{margin:5px 0 0;color:#dec9f5}
.wvDayStatus{margin:10px 0;color:#e7d7f8;flex:0 0 auto}.wvDayStatus:empty{display:none}
.wvDayPrograms{min-height:0;flex:1 1 auto;overflow-y:auto;padding:4px 4px 24px}
.wvDayProgram{display:block;width:100%;text-align:left;margin:0 0 5px;padding:8px 11px;background:#231832;color:#fff;border:1px solid #49355f}
.wvDayProgram.wvDayNow{border-left:4px solid #c18bff}.wvDayTime{font-variant-numeric:tabular-nums;margin-right:10px;color:#f0deff}
.wvDayNowBadge{margin-left:8px;color:#ffc8e4;font-size:.8em;font-weight:bold}.wvDayDescription{display:block;margin-top:4px;color:#dfd0ee;line-height:1.3}
@media(max-width:720px){.wvUnifiedLive .wvUnifiedShell{--wvcols:minmax(85px,24%) minmax(115px,39%) minmax(0,1fr)}.wvUnifiedLive .wvLiveContext,.wvUnifiedLive .wvUnifiedShell .liveCinema{gap:5px;padding-left:4px;padding-right:4px}.wvUnifiedActions{flex-wrap:wrap}.wvLiveContextAside time{display:none}}
/* The tile is only geometry. The one video stays mounted in #play .player
   through both layouts; no reparenting a TV's decoder or MediaSource. */
body.wvUnifiedLive #play.wvLiveDocked{
 position:fixed;top:var(--wv-slot-y,0px);left:var(--wv-slot-x,0px);bottom:auto;right:auto;width:var(--wv-slot-w,0px);height:var(--wv-slot-h,0px);min-height:0;margin:0;padding:0;
 background:transparent;overflow:visible;z-index:4;pointer-events:none
}
body.wvUnifiedLive #play.wvLiveDocked .player{
 position:static;width:0;height:0;min-height:0;margin:0;padding:0;border:0;border-radius:0;background:transparent;overflow:visible
}
body.wvUnifiedLive #play.wvLiveDocked .player>:not(#video){display:none!important}
body.wvUnifiedLive #play.wvLiveDocked #video{
 position:fixed;left:var(--wv-slot-x,0px);top:var(--wv-slot-y,0px);right:auto;bottom:auto;
 width:var(--wv-slot-w,0px);height:var(--wv-slot-h,0px);max-width:none;max-height:none;
 display:block;object-fit:contain;background:#08060c;border-radius:0;opacity:1;pointer-events:none
}
body.wvUnifiedLive #play.wvLiveDocked #video.wv-live-cover{object-fit:cover}
.wvUnifiedShell .channelButton.selected .channelName:before{content:'▶ ';color:#d8a9ff;animation:wvLiveIndicator 1.8s ease-in-out infinite}
@keyframes wvLiveIndicator{50%{opacity:.55}}
@media(prefers-reduced-motion:reduce){.wvUnifiedShell .channelButton.selected .channelName:before{animation:none}}
.wvManagedReconnecting{position:absolute;right:4%;top:13%;z-index:7;color:#fff;background:#1a102be8;padding:5px 9px;border-radius:6px;pointer-events:none}
.wvGranted{position:fixed;inset:0;z-index:9999;background:#09080e;color:#fff;display:flex;align-items:center;justify-content:center;font-size:2vw;pointer-events:none}
.player.wvOpening video{opacity:0}
body.wv-cinema-theme .top{position:sticky;top:0;z-index:12;background:#09080e}
body.wv-cinema-theme .tile,body.wv-cinema-theme .poster,body.wv-cinema-theme .channelButton{box-shadow:none!important;transition:none!important}
body.wv-cinema-theme *{backdrop-filter:none!important}
.qualityBadge{margin-left:10px;border:1px solid #b879ff;border-radius:5px;padding:3px 7px;color:#e5caff;font-size:.85em}
body.wv-cinema-theme .heroInfoButton{width:auto;padding:0 14px;font:inherit}

/* Home only: keep the activation, catalog tabs and player styles unchanged. */
.wvHomeSrOnly{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap}
body.wvHome #content .rail,body.wvHome #content .continueRail{contain:layout style paint;scroll-behavior:auto}
body.wvHome #content .rail .tile,body.wvHome #content .continueCard{contain:layout style paint;box-shadow:none;transition:none}
body.wvHome #content .rail .tile .poster img{transition:none;transform:none;filter:none}
body.wvHome #content .rankRail .tile:focus{outline:none!important;box-shadow:none!important;border-color:transparent!important;background:transparent}
body.wvHome #content .rankRail .tile .poster{transition:transform 160ms ease;outline-offset:-2px}
body.wvHome #content .rankRail .tile:focus .poster{outline:2px solid #e7d6ff;outline-offset:-2px;transform:scale(1.05);z-index:2}
body.wvHome.wv-light-motion #content .rankRail .tile .poster{transition:none}
@media(prefers-reduced-motion:reduce){body.wvHome #content .rankRail .tile .poster{transition:none}}

body.wvHome:not(.entry-mode){background:#08080d}
body.wvHome .homeHero{position:relative;isolation:isolate;align-items:flex-end;min-width:0;border:0;border-radius:0;box-shadow:none;background:radial-gradient(ellipse at 81% 18%,#32184c 0,#150e23 45%,#08080d 82%);overflow:hidden}
.wvHome .homeHero:after{content:'';position:absolute;inset:0;pointer-events:none;z-index:-1;background:linear-gradient(90deg,#08080df5 0%,#08080de8 26%,#08080d87 56%,#08080d2b 100%),linear-gradient(0deg,#08080d 0%,#08080d00 50%)}
.wvHome .wvHeroBackdrop{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 40%;z-index:-2;opacity:0;pointer-events:none;transition:opacity 180ms ease-out}.wvHome .wvHeroBackdrop.wvHeroOn{opacity:1}
.wvHome.wv-light-motion .wvHeroBackdrop{transition:none}@media(prefers-reduced-motion:reduce){.wvHome .wvHeroBackdrop{transition:none}}
.wvHome .homeHero .heroContent{animation:none;max-width:65%;z-index:1}
.wvHome .homeHero h1{text-transform:none;min-height:0;line-height:1.05;font-weight:800;letter-spacing:-.035em}
.wvHome .homeHero .heroMeta{color:#e4d9ef}
.wvHome .homeHero .heroTag{background:#2f1947;color:#f1dcff}
.wvHome .homeHero .heroActions>button{min-height:44px;border-radius:22px}
.wvHome .homeHero .heroActions .heroInfoButton{width:auto;min-width:72px;aspect-ratio:auto;border-radius:22px!important;padding:0 14px!important;background:#1d1825;border-color:#695479}
.wvHome .homeHero>.dots{position:absolute;right:4vw;bottom:26px;margin:0;z-index:2;gap:2px}
.wvHome .homeHero>.dots[hidden]{display:none}
.wvHome .homeHero>.dots button{min-width:28px;min-height:30px}
.wvHome .homeHero>.dots button.active:after{background:#d8a9ff}
.wvHome .wvCoverPlaceholder[hidden]{display:none}
.wvHome .wvCoverPlaceholder{color:#d8baf5;font-size:clamp(12px,1.25vw,22px);font-weight:700}
.wvHome #content .tile .poster,.wvHome #content .continueArt{background:linear-gradient(145deg,#26193a,#130e1c 73%)}
.wvHome #content .tile .poster.live img{object-fit:contain;padding:8px}
.wvHome #content .tile:not(:focus){border-color:#2c2337}
.wvHome #content .rail,.wvHome #content .continueRail{scroll-behavior:auto}
.wvHome #detailArt.wvDetailEmblem{background-size:cover,auto 64%;background-repeat:no-repeat;background-position:center}
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
 body.wvHome:not(.entry-mode):not(.wv-screen-touch) .top{position:absolute;inset:0 0 auto;background:linear-gradient(180deg,#08080df5 0%,#08080da8 60%,#08080d00 100%);border:0;box-shadow:none}
 body.wvHome:not(.wv-screen-touch) #topNav .nav.active{position:relative;color:#fff;background:transparent;border-color:transparent;font-weight:800}
 body.wvHome:not(.wv-screen-touch) #topNav .nav.active:after{content:'';position:absolute;bottom:1px;left:25%;right:25%;height:3px;border-radius:9px;background:#b879ff}
 body.wvHome:not(.wv-screen-touch) .main{padding-top:0}
 body.wvHome:not(.wv-screen-touch) .homeHero{margin:0 -3vw;height:39vh;min-height:0;padding:66px 4vw 18px}
 body.wvHome:not(.wv-screen-touch) .homeHero .heroContent{max-width:min(59vw,880px)}
 body.wvHome:not(.wv-screen-touch) .homeHero h1{font-size:clamp(31px,3.3vw,65px);margin:5px 0;line-height:1.03}
 body.wvHome:not(.wv-screen-touch) .homeHero .heroSynopsis{line-height:1.3;color:#f0e9f7;margin:3px 0 6px}
 body.wvHome:not(.wv-screen-touch) .homeHero .heroActions{margin-top:6px}
 body.wvHome:not(.wv-screen-touch) .homeHero .heroActions button{min-height:40px;padding:6px 14px;font-size:clamp(14px,1.15vw,21px)}
 body.wvHome:not(.wv-screen-touch) .homeHero>.dots{bottom:12px}
}
.wvHome #content .homeSection{margin-top:clamp(11px,1.6vh,20px)}
.wvHome #content .homeSection h2{color:#fff;margin-bottom:5px}
.wvHome #content .homeSection .tile:not(:focus){border-color:transparent}
.wvHome #content .homeSection .tile{background:transparent;box-shadow:none}
.wvHome #content .homeSection .poster{height:auto;aspect-ratio:2/3;border-radius:10px;overflow:hidden}
.wvHome #content .homeSection .poster img{object-fit:cover}
.wvHome #content .homeSection .tile .name{background:transparent;min-height:0;height:auto;min-width:0;padding:5px 2px;color:#f0eaf7;display:block;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.wvHome #content .homeRankings .rankRail .tile{padding-left:24%}
.wvHome #content .homeRankings .rankRail .rank{font-size:clamp(56px,8.2vw,148px);color:#77539a;-webkit-text-fill-color:#241534;-webkit-text-stroke:1.5px #ab82e1;left:0}
.wvHome #content .homeRankings .rankRail .tile:nth-child(10) .rank{font-size:clamp(30px,3.4vw,66px);letter-spacing:-.08em;left:-2px;top:16%}
.wvHome #content .homeRankings .rankRail .tile:focus .poster{outline:2px solid #bf90fc;outline-offset:1px}
.wvHome #content .homeSection .tile:focus{outline:2px solid #bf90fc;box-shadow:none}
.wvHome #content .continueArt{color:#e3ccff;border-radius:10px}
.wvHome #content .homeUtilities>section{background:#171021;border-color:#493462}
@media (orientation:landscape) and (min-width:960px){
 .wvHome #content .homeRankings .rankRail{grid-auto-columns:17.3%;gap:clamp(8px,1vw,20px)}
 .wvHome #content .homeSection .rail:not(.rankRail){grid-auto-columns:15.5%}
}
@media (orientation:portrait),(max-width:959px),(max-height:499px){
 .wvHome .homeHero{padding-bottom:58px}
 .wvHome .homeHero .heroContent{max-width:100%}
 .wvHome .homeHero>.dots{bottom:12px;right:12px}
}
/* Only the MSX Home is composited. The header and all playback surfaces stay outside. */
body.wvHome.wvHomeTrack:not(.entry-mode) #catalog{
 position:fixed;inset:0;overflow:hidden;padding:0 3vw;background:#08080d
}
body.wvHome.wvHomeTrack:not(.entry-mode) .top{position:fixed;isolation:isolate}
body.wvHome.wvHomeTrack .wvHomeView{
 position:relative;display:flow-root;padding-bottom:18px;transform:translate3d(0,0,0);
 will-change:transform
}
body.wvHome.wvHomeTrack .wvHomeView.wvHomeCameraMove{transition:transform 145ms cubic-bezier(.22,1,.36,1)}
/* Only inner artwork is paint-contained: the cursor outline belongs outside it. */
body.wvHome #content .tile .poster,body.wvHome #content .continueArt,
.wvUnifiedShell .channelLogo{contain:layout style paint}
.wvUnifiedShell .channelButton{contain:layout style}
.wvUnifiedShell .channelButton.selected .channelName:before{animation:none}
body.wvHome.wvHomeTrack .wvHomeView .rail,body.wvHome.wvHomeTrack .wvHomeView .continueRail{contain:layout style}
body.wvHome.wvHomeTrack .top,body.wvHome.wvHomeTrack .wvHomeView .homeHero,
body.wvHome.wvHomeTrack .wvHomeView .homeUtilities>section{box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}
body.wvHome.wvHomeTrack .top .primary,body.wvHome.wvHomeTrack .wvHomeView .primary{box-shadow:none}
body.wvHome.wvHomeTrack .wvHomeView .heroContent{filter:none;text-shadow:none}
@media(prefers-reduced-motion:reduce){body.wvHome.wvHomeTrack .wvHomeView.wvHomeCameraMove{transition:none}}
.wvPlaylistRefreshToast{position:fixed;z-index:9000;top:clamp(52px,9vh,100px);right:clamp(10px,3vw,42px);margin:0;max-width:min(90vw,440px);padding:10px 15px;background:#241630;color:#fff;border:1px solid #995ed1;border-radius:8px;pointer-events:none}
.wvPlaylistRefreshToast[data-state=error]{border-color:#cf81a3}.wvPlaylistRefreshToast[hidden]{display:none!important}
#refresh.wvRefreshSpinning{position:relative;color:transparent}
#refresh.wvRefreshSpinning:after{content:'';position:absolute;top:50%;left:50%;width:16px;height:16px;margin:-8px 0 0 -8px;border:2px solid #825bb0;border-top-color:#fff;border-radius:50%;animation:wvRefreshSpin .65s linear infinite}
@keyframes wvRefreshSpin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){#refresh.wvRefreshSpinning:after{animation:none}}
.wvHomeLoading{background:linear-gradient(110deg,#1a1227,#2b1c3d);color:#e7d9f8;border-radius:10px;padding:14px 18px}.homeRankings .wvHomeLoading{min-height:14vh}

/* Programação overlays only the right side; the shared video remains untouched. */
.wvSchedulePanel{position:fixed;top:0;right:0;bottom:0;z-index:9200;width:49vw;width:min(49vw,760px);max-width:100%;box-sizing:border-box;display:flex;flex-direction:column;gap:10px;padding:clamp(14px,2vw,30px);background:#15101e;color:#fff;border-left:2px solid #614379;overflow:hidden}
.wvScheduleHeader{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;column-gap:12px}
.wvScheduleHeader h2{margin:0;color:#fff;font-size:clamp(24px,2.3vw,42px)}
.wvScheduleChannel{grid-column:1;color:#e6d7f5;margin:4px 0 0;font-size:clamp(15px,1.5vw,27px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wvScheduleClose{grid-column:2;grid-row:1 / 3;background:#2b1d39;color:#fff;padding:10px 12px}
.wvScheduleDays{position:relative;display:flex;gap:8px;flex:none;overflow-x:auto;padding:3px 3px 7px;scroll-behavior:auto}.wvScheduleDays button{flex:none;white-space:nowrap}.wvSchedulePanel button:focus{outline:3px solid #fff;outline-offset:-3px}
.wvScheduleDays[hidden],.wvScheduleStatus[hidden],.wvScheduleDescription[hidden]{display:none!important}
.wvScheduleDays button{min-height:44px;background:#262031;color:#fff;padding:8px 13px}
.wvScheduleDays button[aria-selected=true]{border-color:#bb86f5;background:#392250}
.wvScheduleStatus,.wvScheduleTips{margin:0;color:#e5d7f1;font-size:clamp(13px,1.15vw,19px);flex:none}
.wvSchedulePrograms{position:relative;overflow:auto;flex:1 1 auto;min-height:0;display:flex;flex-direction:column;gap:6px;padding:4px 4px 10px;scroll-behavior:auto}
.wvScheduleProgram{display:grid;grid-template-columns:minmax(100px,auto) minmax(0,1fr) auto;gap:5px 10px;align-items:center;flex:none;min-height:62px;width:100%;padding:10px;background:#211a2a;color:#fff;border:1px solid #463553;border-radius:7px;text-align:left}
.wvScheduleProgram[aria-current=true]{background:#342249;border-color:#955ec9}
.wvScheduleTime{font-variant-numeric:tabular-nums;color:#efe4fb;white-space:nowrap}
.wvScheduleName{overflow-wrap:anywhere}
.wvScheduleNow{color:#fff;background:#592d83;font-weight:bold;padding:3px 5px;border-radius:4px;font-size:.82em}
.wvScheduleDescription{grid-column:2 / -1;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:#eee4fa;overflow-wrap:anywhere}
@media(max-width:760px){.wvSchedulePanel{width:100%;padding:12px}.wvScheduleProgram{grid-template-columns:minmax(90px,auto) minmax(0,1fr) auto}}

/* Editorial Hero and toolbar. Kept out of touch, player and native routes. */
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
 body.wvHome.wvHomeTrack:not(.entry-mode){background:#000}
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .stage>.top{
  position:fixed;inset:0 0 auto;z-index:12;max-width:100%;
  gap:clamp(6px,.65vw,14px);padding:clamp(7px,1vh,12px) 4vw;
  background:linear-gradient(180deg,rgba(0,0,0,.98),rgba(0,0,0,.76) 54%,rgba(0,0,0,0));
  border:0;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none;filter:none
 }
 body.wvHome.wvHomeTrack.wvHomeShelves:not(.entry-mode):not(.wv-screen-touch) .stage>.top{background:#000}
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .top .brand{flex:0 0 auto;font-size:clamp(18px,2vw,36px)}
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .top #topNav{min-width:0}
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .top #topNav button{
  flex:0 0 auto;min-width:0;padding:6px clamp(6px,.65vw,14px);white-space:nowrap
 }
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .top :is(#searchShortcut,#refresh,#settingsShortcut,#profileShortcut){
  flex-shrink:0;box-shadow:none
 }
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) #device{display:none}
 body.wvHome.wvHomeTrack .top .searchControl.searchOpen .search{background:#151515;box-shadow:none}
 body.wvHome.wvHomeTrack:not(.entry-mode):not(.wv-screen-touch) .homeHero{
  width:100%;margin:0;box-sizing:border-box;min-width:0;position:relative;isolation:isolate;
  padding:clamp(61px,8vh,105px) 4vw clamp(14px,2.6vh,30px);
  height:auto;min-height:clamp(312px,46vh,496px);
  background:#000;border:0;border-radius:0;box-shadow:none
 }
 body.wvHome.wvHomeTrack .homeHero:after{
  background:linear-gradient(90deg,#000 0%,rgba(0,0,0,.94) 20%,rgba(0,0,0,.73) 43%,rgba(0,0,0,.20) 76%,transparent 100%),
             linear-gradient(0deg,#000 0%,rgba(0,0,0,.86) 11%,transparent 61%)
 }
 body.wvHome.wvHomeTrack .homeHero .wvHeroBackdrop{
  object-fit:cover;object-position:center 43%;filter:none
 }
 body.wvHome.wvHomeTrack .homeHero .heroContent{
  width:100%;max-width:min(66vw,1150px);min-width:0;animation:none
 }
 body.wvHome.wvHomeTrack .homeHero .heroInfoLine{gap:clamp(8px,.8vw,16px)}
 body.wvHome.wvHomeTrack .homeHero .heroInfoLine .heroTag{
  padding:3px 8px;border:1px solid rgba(255,255,255,.72);border-radius:3px;
  background:#fff;color:#0a0a0a;font-size:clamp(10px,.9vw,16px);
  font-weight:800;letter-spacing:.11em;white-space:nowrap
 }
 body.wvHome.wvHomeTrack .homeHero .heroInfoLine .heroMeta{color:#ebebeb;font-size:clamp(12px,1.05vw,18px)}
 body.wvHome.wvHomeTrack .homeHero h1{
  max-width:20ch;margin:5px 0 6px;color:#fff;font-size:clamp(37px,4.25vw,82px);
  font-weight:900;text-transform:uppercase;letter-spacing:-.025em;line-height:1.01;
  min-height:0;max-height:2.02em;overflow:hidden;overflow-wrap:break-word;
  display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2
 }
 body.wvHome.wvHomeTrack .homeHero .heroSynopsis,
 body.wvHome.wvHomeTrack .homeHero .heroSynopsis[hidden]{
  max-width:61ch;min-height:2.74em;max-height:2.74em;margin:3px 0 10px;
  color:#f2f2f2;font-size:clamp(14px,1.23vw,22px);line-height:1.37;
  display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden
 }
 body.wvHome.wvHomeTrack .homeHero .heroSynopsis[hidden]{visibility:hidden}
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand{
  display:flex;align-items:center;gap:clamp(10px,1vw,24px);min-width:0
 }
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .heroActions{
  display:flex;flex-wrap:nowrap;align-items:center;gap:clamp(6px,.6vw,12px);margin:0;min-width:0
 }
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) .homeHero .wvHeroCommand .heroActions>button{
  flex:0 0 auto;min-height:clamp(39px,5.8vh,59px);padding:6px clamp(12px,1.3vw,26px);
  border-radius:999px;border:1px solid rgba(255,255,255,.6);background:rgba(24,24,24,.90);
  box-shadow:none;color:#fff;font-size:clamp(14px,1.26vw,24px);font-weight:700;white-space:nowrap
 }
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) .homeHero .wvHeroCommand .heroActions>.primary{
  background:#842af0;color:#fff;border-color:#9f62f9
 }
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) .homeHero .wvHeroCommand .heroActions>.heroInfoButton{
  display:grid;place-items:center;width:clamp(39px,5.8vh,59px);height:clamp(39px,5.8vh,59px);
  min-width:0;padding:0!important;border-radius:50%!important;font-size:0
 }
 body.wvHome.wvHomeTrack .homeHero .heroInfoButton:before{content:'ⓘ';font-size:clamp(20px,1.7vw,31px);line-height:1}
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .dots{
  position:static;display:flex;flex:0 0 auto;align-items:center;gap:0;margin:0;z-index:auto
 }
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .dots[hidden]{display:none}
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .dots button{
  position:relative;flex:0 0 auto;width:clamp(16px,1.32vw,26px);height:27px;
  min-width:0;min-height:0;padding:0;border:0;border-radius:5px;background:transparent
 }
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .dots button:after{
  content:'';position:absolute;top:50%;left:50%;width:5px;height:5px;
  margin:-2.5px 0 0 -2.5px;transform:none;background:#bdbdbd;border-radius:50%
 }
 body.wvHome.wvHomeTrack .homeHero .wvHeroCommand .dots button.active:after{width:14px;height:5px;margin:-2.5px 0 0 -7px;background:#fff}
}


/* A fixed-height pair and independent, clipped shelves only in the remote Home. */
body.wvHome.wvHomeTrack .wvHomeView{
 --wvPivotHeader:62px;
 --wvPivotShelf:calc((100vh - var(--wvPivotHeader)) / 2);
 --wvPivotGap:clamp(8px,0.8vw,16px);
 --wvPivotCard:min(calc((94vw - 82px) / 7.6),calc((var(--wvPivotShelf) - 76px) / 1.5));
}
body.wvHome.wvHomeTrack:not(.entry-mode) #catalog{background:#000}
/* The content gutter belongs to the shelves, not the Hero artwork. The
   artwork shares its own viewport-wide plane with the soft fades; only the
   outer TV viewport clips it when the shelf camera moves. */
body.wvHome.wvHomeTrack #content .homeHero{
 left:calc(50% - 50vw);width:100vw;max-width:none;min-height:0;overflow:visible;
 height:calc((100vh - var(--wvPivotHeader)) / 2 - 24px);margin:0 0 var(--wvPivotHeader)
}
body.wvHome.wvHomeTrack #content .homeHero>.wvHeroBackdrop{
 display:block;inset:0;width:100%;height:100%;max-width:none;max-height:none;
 object-fit:cover;object-position:center 20%;
}
body.wvHome.wvHomeTrack #content .homeHero::after{
 background:linear-gradient(90deg,#000 0%,rgba(0,0,0,.94) 20%,rgba(0,0,0,.72) 42%,rgba(0,0,0,.18) 76%,transparent 100%),
            linear-gradient(0deg,#000 0%,rgba(0,0,0,.84) 12%,transparent 57%),
            linear-gradient(180deg,rgba(0,0,0,.28) 0%,transparent 34%);
}
body.wvHome.wvHomeTrack .wvHeroRating{color:#ffda69}
body.wvHome:not(.wvHomeTrack) .wvHeroCommand .dots{position:absolute;right:4vw;bottom:12px;z-index:2}
body.wvHome:not(.wvHomeTrack) .wvHeroCommand .dots[hidden]{display:none}
body.wvHome.wvHomeTrack #content .wvPivotShelf{
 box-sizing:border-box;height:var(--wvPivotShelf);margin:0;padding:7px 0 0;
}
body.wvHome.wvHomeTrack #content .wvPivotShelf h2{margin:0 0 2px;font-size:clamp(17px,2.4vh,26px);line-height:1.2}
body.wvHome.wvHomeTrack #content [data-wv-pivot]{
 display:block;overflow:hidden;padding:0;margin:0;scroll-padding:0;scroll-behavior:auto;overflow-anchor:none;
}
body.wvHome.wvHomeTrack .wvPivotTrack{
 display:grid;position:relative;width:max-content;min-width:100%;max-width:none;box-sizing:border-box;
 grid-auto-flow:column;grid-auto-columns:var(--wvPivotCard);gap:var(--wvPivotGap);
 align-items:start;padding:5px 8px 7px;transform:translate3d(0,0,0);
}
body.wvHome.wvHomeTrack .wvPivotTrack.wvPivotMove{transition:transform 145ms cubic-bezier(.22,1,.36,1)}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .tile,
body.wvHome.wvHomeTrack #content [data-wv-pivot] .continueCard{
 width:100%;min-width:0;max-width:none;padding:0;overflow:visible;border-color:transparent;position:relative;
}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .continueTile{padding:0;border:0;width:100%;min-width:0}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .tile .poster,
body.wvHome.wvHomeTrack #content [data-wv-pivot] .continueArt{
 aspect-ratio:2 / 3;height:auto;min-height:0;border-radius:10px;margin:6px 7px;width:auto!important;
 max-width:calc(100% - 14px);overflow:hidden;
}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .tile .name,
body.wvHome.wvHomeTrack #content [data-wv-pivot] .continueName{
 display:block;padding:2px 5px;min-height:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
 font-size:clamp(12px,1.8vh,19px);line-height:1.18;background:transparent;
}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .rank{
 font:700 clamp(12px,2vh,21px)/1.25 Arial,sans-serif;
 position:absolute;inset:auto auto 30px 12px;z-index:7;
 min-width:22px;text-align:center;padding:2px 5px;border-radius:4px;background:#211331;color:#fff;
 -webkit-text-stroke:0;-webkit-text-fill-color:#fff;pointer-events:none;
}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .tile:nth-child(10) .rank{
 top:auto;left:12px;font-size:clamp(12px,2vh,21px);letter-spacing:0;
}
body.wvHome.wvHomeTrack #content [data-wv-pivot] .continueCard>.resumeRemove{right:11px;top:10px;z-index:8}
body.wvHome.wvHomeTrack #content .wvPivotShelf .sectionHead{margin:0;min-height:24px}
body.wvHome.wvHomeTrack #content .wvPivotShelf .caption{font-size:clamp(10px,1.5vh,15px);margin:0}
@media(prefers-reduced-motion:reduce){body.wvHome.wvHomeTrack .wvPivotTrack.wvPivotMove{transition:none}}


/* MSX Cinema safe top: keep the backdrop full bleed at rest, not the text or moving shelves. */
@media (orientation:landscape) and (min-width:960px) and (min-height:500px){
 body:not(.wv-screen-touch){--wv-tv-edge:clamp(18px,3vw,44px)}
 body:not(.entry-mode):not(.wv-screen-touch) .stage>.top{
  box-sizing:border-box;max-width:100%;padding-inline:var(--wv-tv-edge);
  padding-left:var(--wv-tv-edge);padding-right:var(--wv-tv-edge);
  column-gap:clamp(5px,.65vw,12px)
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top .brand{
  flex:none;white-space:nowrap;font-size:clamp(18px,2vw,36px)
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top #device{display:none}
 body:not(.entry-mode):not(.wv-screen-touch) .top #topNav{
  display:flex;flex:0 1 auto;align-items:center;min-width:0;flex-wrap:nowrap;
  gap:clamp(3px,.45vw,9px)
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top #topNav .nav{
  flex:none;min-width:0;padding-inline:clamp(4px,.55vw,11px);
  font-size:clamp(13px,1.43vw,21px);white-space:nowrap
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top .topTools{
  margin-left:auto;flex:none;gap:clamp(4px,.72vw,12px)
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top .expiryNotice,
 body:not(.entry-mode):not(.wv-screen-touch) .top .topClock{
  flex:none;max-width:none;white-space:nowrap
 }
 body:not(.entry-mode):not(.wv-screen-touch) .top #refresh,
 body:not(.entry-mode):not(.wv-screen-touch) .top #searchShortcut,
 body:not(.entry-mode):not(.wv-screen-touch) .top #settingsShortcut,
 body:not(.entry-mode):not(.wv-screen-touch) .top #profileShortcut{
  flex:none
 }
 body.wvHome.wvHomeTrack,body.wvSafePersonal{--wv-safe-top:clamp(64px, 8vh, 72px)}
 body.wvHome.wvHomeTrack:not(.wv-screen-touch):not(.entry-mode) .stage>.top,
 body.wvSafePersonal:not(.wv-screen-touch):not(.entry-mode) .stage>.top{
  z-index:32;box-sizing:border-box;width:100%;max-width:100vw;
  height:var(--wv-safe-top);min-height:var(--wv-safe-top);padding:6px var(--wv-tv-edge);
  gap:clamp(5px,.7vw,12px);justify-content:flex-start;
 }
 body.wvSafePersonal:not(.wv-screen-touch):not(.entry-mode) .stage>.top{position:sticky;top:0;background:#000}
 body.wvSafePersonal:not(.wv-screen-touch) #catalog{padding-top:12px}
 body.wvHome.wvHomeTrack.wvHomeShelves:not(.entry-mode) #catalog{
  -webkit-clip-path:inset(var(--wv-safe-top) 0 0);clip-path:inset(var(--wv-safe-top) 0 0);
 }
 body.wvHome.wvHomeTrack.wvHomeShelves:not(.wv-screen-touch):not(.entry-mode) .stage>.top{background:#000}
 body.wvSafePersonal .top #device{display:none}
 body.wvHome.wvHomeTrack .top #topNav,body.wvSafePersonal .top #topNav{
  min-width:0;flex:0 1 auto;display:flex;flex-wrap:nowrap;gap:clamp(3px,.45vw,9px);
 }
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) .top #topNav button,
 body.wvSafePersonal:not(.wv-screen-touch) .top #topNav button{
  flex:0 1 auto;min-width:0;font-size:clamp(13px,1.43vw,21px);
  padding:6px clamp(4px,.55vw,11px);white-space:nowrap;
 }
 body.wvHome.wvHomeTrack .top .topTools,body.wvSafePersonal .top .topTools{
  margin-inline-start:auto;flex:0 0 auto;gap:clamp(4px,.72vw,12px);
 }
 body.wvHome.wvHomeTrack .top .expiryNotice,body.wvSafePersonal .top .expiryNotice{
  max-width:none;white-space:nowrap;
 }
 body.wvHome.wvHomeTrack .top .topClock,body.wvSafePersonal .top .topClock{white-space:nowrap;flex:0 0 auto}
 body.wvHome.wvHomeTrack .stage>.top>button,body.wvSafePersonal .stage>.top>button,
 body.wvHome.wvHomeTrack .top .searchControl,body.wvSafePersonal .top .searchControl{flex-shrink:0}
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) #content .homeHero{
  align-items:flex-start;padding-top:calc(var(--wv-safe-top) + 18px);
  padding-bottom:12px;
 }
 body.wvHome.wvHomeTrack #content .homeHero .heroInfoLine{flex-wrap:nowrap}
 body.wvHome.wvHomeTrack #content .homeHero .heroTag{flex:0 0 auto}
 body.wvHome.wvHomeTrack #content .homeHero .heroMeta{
  min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
 }
 body.wvHome.wvHomeTrack #content .homeHero h1{
  font-size:clamp(30px,6.35vh,74px);line-height:1.01;max-height:2.02em;
 }
 body.wvHome.wvHomeTrack #content .homeHero .heroSynopsis{
  font-size:clamp(13px,1.95vh,22px);margin-bottom:7px;
 }
}

/* Compact 16:9 TV viewport: the banner may grow for two-line titles, never
   letting its buttons overlap the first row. The image layer still has no inset. */
@media (orientation:landscape) and (min-width:960px) and (max-width:1024px) and (min-height:500px){
 body.wvHome.wvHomeTrack:not(.wv-screen-touch) #content .homeHero{
  height:auto;min-height:calc((100vh - var(--wvPivotHeader)) / 2 - 24px);
  padding-top:calc(var(--wv-safe-top) + 13px)
 }
 body:not(.wv-screen-touch) .top .expiryNotice{font-size:10px;padding-inline:6px}
}

/* Remote-only VOD catalog. Layout stays local to the mounted catalog, not
   to the shared video, legacy touch VOD or native MSX JSON. */
body.wvVodBrowse:not(.entry-mode){overflow:hidden;background:#08080d}
body.wvVodBrowse:not(.entry-mode) .stage{
 position:fixed;inset:0;margin:0;width:100%;height:100%;height:100dvh;min-height:0;
}
body.wvVodBrowse:not(.entry-mode) .main,
body.wvVodBrowse:not(.entry-mode) #catalog,
body.wvVodBrowse:not(.entry-mode) #content{
 height:100%;width:100%;min-height:0;margin:0;padding:0;
}
body.wvVodBrowse:not(.wvVodMenu) .stage>.top,
body.wvVodBrowse .mobileNav{display:none!important}
body.wvVodBrowse.wvVodMenu .stage>.top{
 position:fixed;top:0;left:0;right:0;width:100%;max-width:100%;z-index:32;
 min-height:clamp(64px,8vh,74px);padding:6px clamp(18px,3vw,44px);
 background:#120d1e;border:0;border-bottom:1px solid #503576;
 box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none;
}
body.wvVodBrowse.wvVodMenu .stage>.top #device{display:none}
body.wvVodBrowse.wvVodMenu .stage>.top .topTools{margin-left:auto}
.wvVodCatalog{
 --wv-vod-edge:clamp(15px,2vw,37px);
 --wv-vod-gap:clamp(7px,.85vw,16px);
 --wv-vod-row-pad:clamp(4px,.7vh,8px);
 --wv-vod-name-line:clamp(13px,1.96vh,22px);
 --wv-vod-year-line:clamp(14px,1.82vh,20px);
 display:grid;grid-template-columns:minmax(0,22fr) minmax(0,78fr);
 width:100%;height:100%;min-height:0;gap:var(--wv-vod-gap);
 padding:var(--wv-vod-row-pad) var(--wv-vod-edge) 0;
 color:#f8f5ff;background:#08080d;
}
.wvVodSidebar{
 display:flex;flex-direction:column;gap:var(--wv-vod-row-pad);
 min-width:0;min-height:0;padding:clamp(10px,1.5vh,18px) var(--wv-vod-gap) 0 0;
 border-right:1px solid #2e2540;
}
.wvVodBrand{flex:none;margin:0;padding:0 6px 5px;font-size:clamp(19px,2.4vw,37px);white-space:nowrap}
.wvVodBrand b{color:#c18cff}
.wvVodShortcuts,.wvVodCategories{display:flex;flex-direction:column;gap:3px;min-width:0}
.wvVodShortcuts{flex:none}
.wvVodDivider{flex:none;width:100%;height:1px;margin:4px 0;border:0;background:#332641}
.wvVodCategories{
 flex:1 1 auto;min-height:0;overflow-x:hidden;overflow-y:auto;
 padding:0 3px var(--wv-vod-gap);scroll-padding:4px;scroll-behavior:auto;overflow-anchor:none;
}
.wvVodSidebar button{
 display:flex;align-items:center;justify-content:space-between;gap:6px;flex:none;
 width:100%;min-height:clamp(30px,4.7vh,50px);padding:4px 8px;
 border:1px solid transparent;border-radius:6px;background:transparent;color:#ebe3f7;
 font-size:clamp(13px,1.22vw,23px);line-height:1.2;text-align:left;
}
.wvVodSidebar button.selected,.wvVodSidebar button[aria-current=true]{
 border-left:3px solid #ab66fc;background:#2a1943;color:#fff;
}
.wvVodCategoryCount{flex:none;color:#d2c3e5;font-size:.84em;font-variant-numeric:tabular-nums}
.wvVodMain{
 display:grid;grid-template-rows:clamp(146px,26vh,290px) minmax(0,1fr);
 min-width:0;min-height:0;
}
.wvVodEditorial{
 position:relative;isolation:isolate;display:flex;justify-content:space-between;align-items:flex-end;
 min-width:0;min-height:0;gap:var(--wv-vod-gap);overflow:hidden;
 padding:clamp(8px,1.5vh,17px) var(--wv-vod-gap);
 background:linear-gradient(102deg,#151020,#211339);border-radius:7px;
}
.wvVodBackdrop{
 position:absolute;inset:0;z-index:-2;display:block;width:100%;height:100%;
 object-fit:cover;object-position:center 40%;background-position:center 40%;background-size:cover;
 pointer-events:none;
}
.wvVodBackdrop{opacity:0;transition:opacity 150ms ease}
.wvVodBackdrop.wvVodBackdropOn{opacity:1}
.wvVodBackdrop[hidden]{display:none}
.wvVodTrack.wvVodJump{transition:none}
@media(prefers-reduced-motion:reduce){.wvVodBackdrop,.wvVodTrack{transition:none}}
.wvVodEditorial:after{
 content:'';position:absolute;inset:0;z-index:-1;pointer-events:none;
 background:linear-gradient(90deg,#0a0712 2%,rgba(10,7,18,.82) 39%,rgba(10,7,18,.20) 75%),
            linear-gradient(0deg,#0a0712 0%,rgba(10,7,18,0) 68%);
}
.wvVodEditorialCopy{flex:1 1 auto;min-width:0;text-shadow:0 1px #000}
.wvVodTitle,.wvVodSynopsis,.wvVodCardTitle{
 display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:break-word;
}
.wvVodTitle{
 display:block;white-space:nowrap;text-overflow:ellipsis;
 margin:0 0 5px;color:#fff;font-size:clamp(21px,4vh,43px);line-height:1.04;max-height:1.15em;
}
.wvVodFacts{
 margin:2px 0;color:#e3c7ff;overflow:hidden;text-overflow:ellipsis;
 white-space:nowrap;font-size:clamp(12px,1.8vh,19px);
}
.wvVodSynopsis{
 max-width:62ch;margin:6px 0 0;color:#f0e8fc;font-size:clamp(12px,1.9vh,20px);line-height:1.2;max-height:2.4em;
}
.wvVodHeaderTools{
 align-self:stretch;display:flex;flex-direction:column;align-items:flex-end;justify-content:space-between;
 flex:0 0 auto;gap:5px;max-width:38%;padding:0 2px;color:#f3edff;text-align:right;
}
.wvVodHeaderTools button{
 min-height:clamp(28px,4.5vh,46px);max-width:100%;
 border:1px solid #694a91;border-radius:6px;padding:4px 8px;background:#1e142a;color:#fff;
 font-size:clamp(12px,1.12vw,20px);line-height:1.15;
}
.wvVodClock{color:#f8f2ff;white-space:nowrap;font-size:clamp(12px,1.05vw,18px);font-variant-numeric:tabular-nums}
.wvVodViewport{
 position:relative;min-width:0;min-height:0;
 overflow:hidden;overflow:clip;overflow-anchor:none;overscroll-behavior:none;scroll-behavior:auto;
}
.wvVodTrack{
 position:relative;width:100%;height:100%;will-change:transform;
 transition:transform 150ms cubic-bezier(.22,1,.36,1);
}
.wvVodRow{
 position:absolute;left:0;right:0;height:var(--wv-vod-row-px,250px);
 display:grid;grid-template-columns:repeat(6,minmax(0,1fr));grid-auto-rows:minmax(0,1fr);
 gap:var(--wv-vod-gap);padding:var(--wv-vod-row-pad) 3px;min-height:0;
}
.wvVodCard{
 --wv-vod-meta:calc(2 * var(--wv-vod-name-line) + var(--wv-vod-year-line) + 6px);
 --wv-vod-poster-h:calc(var(--wv-vod-row-px,250px) - 2 * var(--wv-vod-row-pad) - var(--wv-vod-meta) - 9px);
 display:flex;flex-direction:column;align-items:center;justify-content:flex-start;
 min-width:0;min-height:0;margin:0;padding:5px 4px 4px;
 color:#fff;border:0;border-radius:7px;background:#15101e;
 contain:layout style;transition:none;
}
.wvVodPoster{
 display:block;flex:0 0 auto;width:calc(var(--wv-vod-poster-h) * 2 / 3);max-width:100%;
 height:auto;min-height:0;aspect-ratio:2/3;object-fit:cover;object-position:center;
 border-radius:4px;background:#21172e;color:#e2d4f4;
}
.wvVodPoster:not([src]),.wvVodPoster[src=""]{height:var(--wv-vod-poster-h)}
.wvVodCardTitle{
 width:100%;margin:4px 0 0;height:calc(2 * var(--wv-vod-name-line));
 max-height:calc(2 * var(--wv-vod-name-line));color:#fff;
 font-size:clamp(12px,1.04vw,20px);font-weight:700;line-height:var(--wv-vod-name-line);text-align:center;
}
.wvVodCardYear{
 width:100%;height:var(--wv-vod-year-line);line-height:var(--wv-vod-year-line);margin-top:2px;
 font-size:clamp(11px,.95vw,17px);color:#d3bce8;text-align:center;font-variant-numeric:tabular-nums;
}
.wvVodCatalog :is(button,input,select).tv-focused,.wvVodCatalog :is(button,input,select):focus-visible{
 outline:4px solid #fff;outline-offset:-4px;box-shadow:inset 0 0 0 6px #a855f7;
}
.wvVodSearchDialog{
 position:fixed;inset:0;z-index:60;display:grid;place-items:center;padding:3vh 3vw;background:#0a0715df;
}
.wvVodSearchDialog[hidden]{display:none}
.wvVodSearchDialog>article{
 width:min(700px,100%);max-height:90vh;overflow:auto;
 padding:clamp(14px,2vw,33px);background:#21172e;color:#fff;border:1px solid #724ca1;border-radius:10px;
}
.wvVodSearchDialog input{width:100%;min-height:44px;margin:8px 0}
@media(prefers-reduced-motion:reduce){.wvVodTrack{transition:none}}

/* Unified D-pad cursor. Inset rings remain visible in native scrollports.
   Never transform a video or one of its containers. The simple-selector rules
   also cover older Tizen/webOS engines without :is(). */
body.wv-tv-focus:not(.entry-mode) .tv-focused:not(video){
 outline:4px solid #fff!important;outline-offset:-4px!important;
 box-shadow:inset 0 0 0 6px #a855f7!important
}
body.wv-tv-focus:not(.entry-mode) .tv-poster-focused .poster,body.wv-tv-focus:not(.entry-mode) .tv-poster-focused .continueArt{
 position:relative;outline:4px solid #fff!important;outline-offset:-4px!important;
 box-shadow:inset 0 0 0 6px #a855f7!important;transform:scale(1.04);transition:transform 75ms ease!important
}
body.wv-tv-focus:not(.entry-mode) .tv-poster-focused .poster:after,body.wv-tv-focus:not(.entry-mode) .tv-poster-focused .continueArt:after{
 content:'';position:absolute;inset:0;pointer-events:none;border:4px solid #fff;border-radius:inherit;z-index:5;box-shadow:inset 0 0 0 2px #a855f7
}
body.wv-tv-focus:not(.entry-mode) :is(button,input,select,textarea,a[href],.categoryButton,.channelButton,.tile,.continueTile){
 transition:none!important
}
body.wv-tv-focus:not(.entry-mode) :is(.tile,.continueCard,.vodTile,.channelButton,.categoryButton,.episodeButton,.profileChoice){
 contain:layout style
}
body.wv-tv-focus:not(.entry-mode) :is(.rail,.continueRail,.liveScroll,.wvDayPrograms,.wvQualityChoices){
 scroll-behavior:auto;scroll-padding:6px 8px
}
body.wv-tv-focus:not(.entry-mode) :is(button,input,select,textarea,a[href],[tabindex]).tv-focused:not(video){
 position:relative;z-index:3;outline:4px solid #fff!important;outline-offset:-4px!important;
 box-shadow:inset 0 0 0 6px #a855f7!important;transition:none!important
}
body.wv-tv-focus:not(.entry-mode) :is(button,input,select,textarea,a[href]).tv-focused:not(.tile):not(.continueTile):not(.vodTile):not(.channelButton){
 background:#2b1647!important;color:#fff!important
}
body.wv-tv-focus:not(.entry-mode) button.channelButton.tv-focused{color:#fff!important}
 /* Focusing × on pointer-down must not move it out from under the pointer. */
 body.wv-tv-focus:not(.entry-mode) .continueCard>.resumeRemove.tv-focused{position:absolute;z-index:4}
body.wv-tv-focus:not(.entry-mode) .tv-focused :is(.name,.channelName,.caption,.channelNow,.wvChannelQuality,.wvChannelNumber,small){
 color:#fff!important
}
body.wv-tv-focus:not(.entry-mode) .tv-focused.tv-poster-focused{
 outline:none!important;box-shadow:none!important
}
body.wv-tv-focus:not(.entry-mode) :is(.tile,.continueTile,.vodTile).tv-focused :is(.poster,.continueArt){
 position:relative;outline:4px solid #fff!important;outline-offset:-4px!important;
 box-shadow:inset 0 0 0 6px #a855f7!important;z-index:1;
 transform:scale(1.04);transition:transform 75ms ease!important
}
body.wv-tv-focus:not(.entry-mode) :is(.tile,.continueTile,.vodTile).tv-focused :is(.poster,.continueArt):after{
 content:'';position:absolute;inset:0;pointer-events:none;border:4px solid #fff;border-radius:inherit;
 z-index:5;box-shadow:inset 0 0 0 2px #a855f7
}
body.wv-tv-focus:not(.entry-mode) #content .rail .tile,body.wv-tv-focus:not(.entry-mode) #content .continueCard{
 contain:layout style!important;overflow:visible
}
body.wv-tv-focus:not(.entry-mode) #content .rail .poster,
body.wv-tv-focus:not(.entry-mode) #content .continueRail .continueArt{
 margin:8px;width:auto!important;max-width:calc(100% - 16px);transition:none!important
}
body.wv-tv-focus:not(.entry-mode) :is(.vodGrid,.searchGroups .grid) .tile{overflow:visible}
body.wv-tv-focus:not(.entry-mode) :is(.vodGrid,.searchGroups .grid) .poster{margin:5px}
@media(prefers-reduced-motion:reduce){
 body.wv-tv-focus:not(.entry-mode) .tv-focused :is(.poster,.continueArt){transition:none!important}
}

/* Keep the decision legible regardless of the previous focus/primary style. */
#cinemaExitCancel,#cinemaExitConfirm{background:#21182d;color:#fff;border:1px solid #766289}
#wvCinemaClosed{display:none}
body.wv-cinema-closed #wvCinemaClosed{position:fixed;inset:0;z-index:10000;display:grid;place-content:center;text-align:center;background:#09080e;color:#fff}
body.wv-cinema-closed>.stage,body.wv-cinema-closed>.side,body.wv-cinema-closed>.mobileNav,body.wv-cinema-closed>#entryChecking,body.wv-cinema-closed>.dialog,body.wv-cinema-closed>.wvGranted{display:none!important}
/* Fullscreen Live controls. Never apply transforms on the docked video. */
#play.wvLiveMode .playerbar,#play.wvLiveMode .transportButtons,#play.wvLiveMode .mediaTimes{display:none}
#play.wvLiveMode.cinemaMode .premiumTransport{padding:18px 4vw 10px;background:linear-gradient(transparent,#08070dee 50%,#08070d)}
#play .wvLiveMode .wvLiveInfo,#play.wvLiveMode .wvLiveInfo{border:0;border-radius:0;background:transparent;padding:0;margin:0}
.wvLiveFullHead{position:absolute;top:0;left:0;right:0;z-index:3;display:flex;align-items:center;gap:clamp(12px,2vw,35px);padding:16px 4vw 38px;background:linear-gradient(#0b0813e8,transparent);color:#fff;pointer-events:none}
.wvLiveFullBack{pointer-events:auto;width:44px;height:44px;flex:none;border-radius:50%;color:#fff;font-size:29px;line-height:1;padding:0;background:#2a193c;border:1px solid #7954a7}
.wvLiveFullHead .wvLiveName{font-size:clamp(24px,3vw,52px);line-height:1.15}
.wvLiveFullHead .wvLiveCategory{letter-spacing:.05em;font-weight:700}
#play.cinemaIdle .wvLiveFullHead{visibility:hidden;pointer-events:none}
#play.cinemaIdle .wvLiveFullBack{pointer-events:none}
#play.wvLiveMode .wvLivePrograms{grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);padding:0 3px;gap:clamp(12px,2vw,32px)}
#play.wvLiveMode .wvLiveProgram{font-size:clamp(14px,1.55vw,25px)}
#play.wvLiveMode .wvLiveProgress{max-width:100%;background:#38254c}
#play.wvLiveMode .wvLiveActions{display:none}
#play.wvLiveControlMode .wvLiveActions{display:flex;align-items:flex-start;justify-content:flex-start;gap:clamp(4px,1.15vw,22px);margin-top:16px}
#play .wvLiveControl{display:grid;justify-items:center;align-content:start;gap:4px;min-width:clamp(66px,8vw,138px);max-width:clamp(66px,8vw,138px);font-weight:700;padding:0;background:none;border:0;border-radius:0;color:#fff}
#play .wvLiveControl[hidden]{display:none}
.wvLiveControlIcon{display:grid;place-items:center;width:clamp(37px,4.5vw,66px);height:clamp(37px,4.5vw,66px);border-radius:50%;border:1px solid #7e68a1;background:#28183d;color:#f4eaff;font-size:clamp(17px,2.15vw,35px);font-weight:600;line-height:1}
#play #wvQualityButton .wvLiveControlIcon{font-size:clamp(12px,1.35vw,22px);font-weight:800}
.wvLiveControlLabel,.wvLiveControlValue{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:clamp(11px,1vw,17px)}
.wvLiveControlValue{font-size:clamp(10px,.9vw,15px);font-weight:400;color:#d4c4ed}
.wvLiveControlValue:empty{display:none}
body #play .wvLiveControl:focus,body.wv-tv-focus:not(.entry-mode) #play .wvLiveControl.tv-focused{outline:none!important;box-shadow:none!important;background:transparent!important}
#play .wvLiveControl:focus .wvLiveControlIcon,body.wv-tv-focus #play .wvLiveControl.tv-focused .wvLiveControlIcon{background:#fff;color:#150d20;border-color:#000;outline:4px solid #d5aefe;outline-offset:2px}
body #play .wvLiveFullBack:focus,body.wv-tv-focus #play .wvLiveFullBack.tv-focused{background:#fff!important;color:#150d20!important;outline:4px solid #d5aefe!important;outline-offset:2px!important;box-shadow:none!important}
.wvLiveHints{display:flex;flex-wrap:wrap;align-items:center;gap:clamp(6px,1.4vw,22px);margin-top:12px;color:#dacfec;font-size:clamp(11px,1.15vw,17px)}
.wvLiveHints span+span{border-left:1px solid #694c82;padding-left:clamp(6px,1.35vw,22px)}
#play:not(.wvLiveControlMode) .wvLiveHintOpen,#play.wvLiveControlMode .wvLiveHintClosed{display:none}
.wvLivePop{position:absolute;z-index:11;bottom:clamp(170px,27vh,290px);right:4vw;width:min(420px,87%);padding:16px;border:1px solid #714ba2;background:#140f21;border-radius:12px;color:#faf5ff;box-shadow:0 12px 30px #0009}
.wvLivePop h2{margin:0 0 8px;font-size:clamp(17px,2.1vw,26px)}
#wvLiveChannelDrawer{position:absolute;left:auto;right:0;top:0;bottom:0;z-index:12;border-radius:0;border:0;border-left:1px solid #713fa2;width:min(440px,50%);padding:18px}
.wvLiveDrawerHead{display:flex;gap:10px;align-items:center}
.wvLiveDrawerHead h2{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wvLiveDrawerHead button{min-width:34px;min-height:36px;font-size:21px}
.wvLiveDrawerName{flex:1;min-width:0}
.wvLiveWatching{flex:none;color:#e4c2ff;font-size:11px;font-weight:700}
.wvLivePop button:focus,.wvLivePop output:focus{outline:4px solid #e5befc;outline-offset:-4px}
.wvLiveZoomValues{display:grid;grid-template-columns:1fr 2fr 1fr;align-items:center;text-align:center;margin:10px 0;gap:6px}
.wvLiveZoomValues output{font-weight:700;padding:8px;font-size:22px}
.wvLiveStats{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.5fr);gap:4px 12px;margin:8px 0;font-size:clamp(11px,1.05vw,17px);font-variant-numeric:tabular-nums}
.wvLiveStats dd{margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wvLiveStats dt{color:#d0b9ef}
.wvLiveToast{position:absolute;bottom:32vh;z-index:13;left:4vw;padding:10px 14px;background:#211634;border:1px solid #9063be;border-radius:7px;color:#fff;pointer-events:none}
@media(max-width:700px){#play.wvLiveControlMode .wvLiveActions{flex-wrap:wrap;gap:7px}#play .wvLiveControl{min-width:56px;max-width:56px}.wvLiveControlLabel{font-size:10px}.wvLiveHints{font-size:10px}.wvLiveHints span+span{padding-left:5px}}
#play .wvLiveControlIcon svg{width:58%;height:58%;color:inherit;opacity:1;fill:currentColor;stroke:currentColor;display:block}
#play .wvLiveControlIcon svg path{stroke:currentColor;opacity:1}
#play .wvLiveControl:focus .wvLiveControlIcon,body.wv-tv-focus #play .wvLiveControl.tv-focused .wvLiveControlIcon{background:#fff;color:#0b0b0f;opacity:1}
#play .wvLiveControl:focus .wvLiveControlIcon svg,body.wv-tv-focus #play .wvLiveControl.tv-focused .wvLiveControlIcon svg{color:#0b0b0f;fill:#0b0b0f;stroke:#0b0b0f;opacity:1}
#play:not(.wvLiveDocked).wvLiveManuallyReloading,.wvLiveManuallyReloading .player{background:#000!important}
#play:not(.wvLiveDocked).wvLiveManuallyReloading #video{visibility:hidden!important;background:#000!important}
#play.wvLiveManuallyReloading .wvMediaLoading,#play.wvLiveManuallyReloading .premiumTransport,#play.wvLiveManuallyReloading .wvLiveFullHead,#play.wvLiveManuallyReloading #playRetry,#play.wvLiveManuallyReloading #playMsg{visibility:hidden!important;pointer-events:none!important}
.wvLiveReconnect{position:absolute;top:7vh;right:4vw;display:flex;align-items:center;gap:9px;max-width:55%;z-index:10;padding:9px 14px;border:1px solid #9c6cdacc;border-radius:999px;background:#211530ee;color:#f9f4ff;font-size:clamp(14px,1.35vw,22px);pointer-events:none}
.wvLiveReconnectName{color:#d8bdea;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wvLiveReconnectSpinner{height:.9em;width:.9em;flex:none;border:2px solid #bf95e478;border-top-color:#fff;border-radius:50%;animation:wvReloadSpin .85s linear infinite}
@keyframes wvReloadSpin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.wvLiveReconnectSpinner{animation:none}}
</style></head><body class="entry-mode wv-entry-checking"><div id="entryChecking" role="status" style="position:fixed;inset:0;background:#09080e;color:#f8f6ff;z-index:9999;display:flex;align-items:center;justify-content:center;font-size:24px">Conectando ao WhoVision…</div><aside class="side"><div class="brand">Who<b>Vision</b></div><nav id="sideNav"></nav></aside><div class="stage"><header class="top"><div class="brand">Who<b>Vision</b></div><nav id="topNav" aria-label="Menu principal"></nav><div class="topTools"><button id="refresh" aria-label="Atualizar">↻</button><span id="expiryNotice" class="expiryNotice" hidden></span><time id="topClock" class="topClock"></time><div class="searchControl"><button id="searchShortcut" aria-label="Buscar conteúdo" title="Buscar conteúdo" aria-expanded="false"><svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg></button><input id="search" class="search" placeholder="Buscar conteúdo" aria-label="Buscar conteúdo"></div></div><small id="device" class="muted">Conectando...</small><button id="settingsShortcut" aria-label="Configurações" title="Configurações"><svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2"/><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.5"/></svg></button><button id="profileShortcut" class="profileShortcut" aria-label="Trocar perfil">●</button></header><main class="main"><section id="activation" class="entry hidden"><header class="entryBrand"><div class="brand">Who<b>Vision</b></div><small>SMART TV PLAYER</small></header><div class="entryGrid"><article class="entryCard"><div class="entryTag">ATIVAÇÃO REMOTA</div><h1>Ativação por MAC</h1><p class="caption">Envie a identificação do aparelho ao seu revendedor para liberar o acesso.</p><div class="macPanel"><small>MAC VIRTUAL DO DISPOSITIVO</small><div id="code" class="macValue">— — —</div><div id="pairing" class="caption" aria-live="polite"></div></div><div id="state" class="entryState" role="status">Conectando ao WhoVision...</div><ol class="entrySteps"><li><b>1</b> Informe o MAC e o código de vínculo ao revendedor.</li><li><b>2</b> O revendedor vincula sua licença.</li><li><b>3</b> O acesso é liberado automaticamente.</li></ol><button id="check" type="button">↻ Verificar ativação</button></article></div><footer class="entryFooter">WhoVision · Ativação remota pelo administrador · V3 <button id="entryExitMsx" class="msxExit" hidden>Voltar ao Media Station X</button></footer></section><section id="catalog" class="hidden"><div id="content"></div></section><section id="play" class="hidden"><div class="player"><video id="video" controls playsinline webkit-playsinline preload="metadata" tabindex="0"></video><section id="playBlocked" class="playBlocked hidden" aria-label="Reprodução indisponível"><strong>Reprodução indisponível neste modo</strong><p>Esta transmissão usa HTTP. O navegador HTTPS não pode abri-la com segurança.</p><p id="nativeSelectionHint" class="caption" hidden>Em Configurações do MSX, abra Seleção do Cinema para continuar. Para transferir o conteúdo, use o perfil Principal e uma lista Xtream compartilhada.</p><button id="playNativeReturn" class="primary hidden">Voltar ao player nativo MSX</button></section><div class="playerbar"><button id="back">← Voltar</button><h2 id="playTitle"></h2><button id="cinemaToggle" aria-pressed="false">Modo Cinema</button><label class="sleepLabel">Desligar reprodução <select id="sleepSelect" aria-label="Temporizador de reprodução"><option value="0">Desativado</option><option value="15">15 min</option><option value="30">30 min</option><option value="60">60 min</option><option value="90">90 min</option></select></label><button id="playFav">♡ Favoritar</button></div><div id="premiumTransport" class="premiumTransport" aria-label="Controles de reprodução"><input id="mediaSeek" type="range" min="0" max="0" step="1" value="0" aria-label="Posição do vídeo" disabled><div class="mediaTimes"><span id="mediaElapsed">0:00</span><span id="mediaDuration">—</span></div><div class="transportButtons"><button id="mediaBack10" aria-label="Retroceder 10 segundos" disabled><span aria-hidden="true">↶</span><small>10 s</small></button><button id="mediaToggle" aria-label="Reproduzir" disabled><span aria-hidden="true">▶</span><small>Reproduzir</small></button><button id="mediaForward10" aria-label="Avançar 10 segundos" disabled><span aria-hidden="true">↷</span><small>10 s</small></button><button id="mediaFit" aria-label="Ajustar tela"><span aria-hidden="true">⛶</span><small>Original</small></button><button id="mediaTracks" aria-label="Áudio e legendas"><span aria-hidden="true">▤</span><small>Áudio e legendas</small></button><button id="playDiagnostics" aria-label="Diagnóstico"><span aria-hidden="true">ⓘ</span><small>Diagnóstico</small></button></div></div><p id="playMsg" class="caption" role="status"></p><button id="playRetry" class="hidden">↻ Tentar novamente</button><button id="marathonToggle" class="hidden" aria-pressed="false">Maratona: desativada</button><section id="marathonPanel" class="marathonPanel hidden" aria-label="Próximo episódio"><strong id="marathonTitle"></strong><p id="marathonCountdown" role="status" class="caption"></p><div class="heroActions"><button id="marathonNext" class="primary">Assistir próximo agora</button><button id="marathonCancel">Cancelar</button></div></section></div></section></main></div><nav id="mobileNav" class="mobileNav"></nav><div id="settingsModal" class="dialog hidden" role="dialog" aria-modal="true" aria-label="Configurações"><article id="settingsModalBody" class="settingsDialog"></article></div><div id="detail" class="dialog hidden" role="dialog" aria-modal="true" aria-labelledby="detailTitle"><article class="detailCinema"><div id="detailArt" class="detailArt" aria-hidden="true"></div><div class="detailBody"><small id="detailGroup" class="muted"></small><h2 id="detailTitle"></h2><p id="detailType" class="caption"></p><p id="detailPlaybackStatus" class="caption" role="status" hidden></p><div id="detailFacts" class="detailFacts"></div><p id="detailSynopsis" class="detailSynopsis"></p><div class="heroActions"><button id="detailPlay" class="primary">▶ Assistir</button><button id="detailFav">♡ Favoritar</button><button id="detailLater">＋ Assistir mais tarde</button><button id="detailClose">Fechar</button></div></div></article></div>
<script>
// The native interaction plugin attaches a non-secret launch identifier to the link.
var wvExitLaunch=(/^#wv-msx-launch=([a-z0-9-]{8,80})$/.exec(location.hash)||[])[1]||'';
var wvExitKey='wv_msx_exit_v2';
function wvShowCinemaClosed(){
 clearTimeout(window.wvBootTimer);
 document.body.classList.remove('wv-entry-checking');
 document.body.classList.add('wv-cinema-closed');
 if(document.getElementById('wvCinemaClosed'))return;
 var shell=document.createElement('section'),title=document.createElement('h1');
 shell.id='wvCinemaClosed';shell.setAttribute('role','status');
 title.textContent='WhoVision encerrado';shell.appendChild(title);document.body.appendChild(shell)
}
function wvAlreadyClosed(){
 try{if(history.state&&history.state.wvCinemaExit===1)return true}catch(e){}
 try{
  var saved=sessionStorage.getItem(wvExitKey);
  if(wvExitLaunch&&saved===wvExitLaunch)return true;
  if(!wvExitLaunch&&saved==='direct'){
   var nav=performance.getEntriesByType&&performance.getEntriesByType('navigation')[0];
   if(nav&&(nav.type==='reload'||nav.type==='back_forward')||!nav&&performance.navigation&&performance.navigation.type>0)return true;
   sessionStorage.removeItem(wvExitKey)
  }
 }catch(e){}
 if(!wvExitLaunch)return false;
 try{var handoff=JSON.parse(localStorage.getItem(wvExitKey)||'null');return !!(handoff&&handoff.launch===wvExitLaunch)}catch(e){return false}
}
if(wvAlreadyClosed())wvShowCinemaClosed();
else window.wvBootTimer=setTimeout(function(){
 // Only for failure of a normal startup, never after a confirmed exit.
 if(!document.body.classList.contains('wv-cinema-closed')&&document.body.classList.contains('wv-entry-checking')){
  var armed=window.history.state&&window.history.state.wvCinemaBack===1;
  window.history.go(armed?-2:-1)
 }
},12000);
</script>
<script>
(function(){'use strict';if(document.body.classList.contains('wv-cinema-closed'))return;var $=function(id){return document.getElementById(id)},token='',items=[],rev='',active=false,busy=false,playing=false,current='home',group='',query='',limit=60,heroIndex=0,heroTimer=null,chosen=null,favs={};var cinemaOnly=true,msxCinema=true;try{token=localStorage.getItem('wv_native_token')||'';favs={}}catch(e){}
var v3=null,requestSerial=0,after=0,history=[],nextPage=null,searchTimer=null,playSerial=0;
var providerPoll=0,entryJob='',entryWatch=0;
var navs=[['home','⌂','Início'],['live','▣','Ao vivo'],['movie','▤','Filmes'],['series','▷','Séries'],['sport','⚽','Futebol'],['fav','♡','Favoritos'],['recent','◷','Vistos por último'],['provider','⚙','Configurações']];
function finishEntryCheck(){clearTimeout(window.wvBootTimer);document.body.classList.remove('wv-entry-checking');$('entryChecking').classList.add('hidden')}
function show(id,on){if(id==='activation')finishEntryCheck();$(id).classList.toggle('hidden',!on);if(id==='play')document.body.classList.toggle('wvUnifiedWatching',on&&!$(id).classList.contains('wvLiveDocked')&&document.body.classList.contains('wvUnifiedLive'));if(id==='activation'){document.body.classList.toggle('entry-mode',on);if(on&&msxCinema&&!$(id).contains(document.activeElement))$('check').focus()}if(id==='playBlocked'){$('play').classList.toggle('mediaBlocked',on);if(cinemaOnly){$('premiumTransport').style.display=on?'none':'';$('playBlocked').querySelector('strong').textContent='Não foi possível abrir este conteúdo';$('playBlocked').querySelector('p').textContent='Não foi possível preparar a transmissão segura. Tente novamente ou consulte o diagnóstico técnico.'}}}
function el(tag,cls,txt){var e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e}
function btn(txt,fn,cls){var b=el('button',cls,txt);b.onclick=fn;return b}
function post(path,data,signal){var options={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};if(signal)options.signal=signal;return fetch('/api/device/'+path,options).then(function(r){return r.json().then(function(j){if(!r.ok){var e=new Error(j.error);e.code=r.status;throw e}return j})})}
function classify(i){var g=String(i.group||'').toLowerCase(),p='';try{p=new URL(i.url).pathname.toLowerCase()}catch(e){}if(/\/series\//.test(p)||/s[eé]ries|seriados|temporadas/.test(g)||/\bs\d{1,2}e\d{1,3}\b/i.test(i.name))return 'series';if(/\/movie\//.test(p)||/filmes|movies|cinema|vod/.test(g))return 'movie';return 'live'}
function isSport(i){return i.kind==='live'&&/futebol|esport|sport|premiere|jogos|nba|espn|soccer/i.test(i.group+' '+i.name)}
function itemKey(i){return i.direct?'xtream|'+i.version+'|'+i.kind+'|'+i.category+'|'+i.id:i.seq&&i.version?'v3|'+i.version+'|'+i.seq:i.group+'|'+i.name}
var profileDevice='',profileId='principal',profiles=[],avatarColors=['#7442ba','#286f9b','#ad4279','#258678','#aa6a28','#5a58b6'],avatarIcons=['✦','●','◆','▲','♥','★'];
function localRead(key,fallback){try{var value=localStorage.getItem(key);return value===null?fallback:JSON.parse(value)}catch(e){return fallback}}
function localWrite(key,value){try{localStorage.setItem(key,JSON.stringify(value));return true}catch(e){return false}}
function profileKey(base){return profileDevice?base+':'+profileDevice+':'+profileId:base}
function profileRegistryKey(){return 'wv_profiles_v1:'+profileDevice}
function defaultProfile(){return {id:'principal',name:'Principal',avatar:0}}
function normalizeProfiles(value){if(!Array.isArray(value))return [defaultProfile()];var seen=Object.create(null),out=[];value.forEach(function(p){if(!p||!/^[a-z0-9_-]{1,60}$/.test(p.id)||seen[p.id]||typeof p.name!=='string'||!p.name.trim())return;seen[p.id]=true;out.push({id:p.id,name:p.name.trim().slice(0,24),avatar:Number.isInteger(p.avatar)&&p.avatar>=0&&p.avatar<avatarColors.length?p.avatar:0})});return out.length?out.slice(0,5):[defaultProfile()]}
function currentProfile(){return profiles.find(function(p){return p.id===profileId})||defaultProfile()}
function loadProfileFavorites(){var data=localRead(profileKey('wv_favs'),{});favs=data&&typeof data==='object'&&!Array.isArray(data)?data:{}}
function persistProfiles(){return localWrite(profileRegistryKey(),{profiles:profiles,selected:profileId})}
function updateProfileShortcut(){var p=currentProfile(),b=$('profileShortcut');b.textContent=avatarIcons[p.avatar];if(p.avatar===0)b.innerHTML='<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><circle cx="12" cy="7" r="4"/><path d="M4 21v-3a8 8 0 0 1 16 0v3z"/></svg>';b.style.background=avatarColors[p.avatar];b.setAttribute('aria-label','Trocar perfil: '+p.name);b.title=p.name}
function initProfiles(device){if(!device||profileDevice===device)return;lastMedia={};profileDevice=device;var key=profileRegistryKey(),saved=localRead(key,null);profiles=normalizeProfiles(saved&&saved.profiles);profileId=profiles.some(function(p){return saved&&p.id===saved.selected})?saved.selected:profiles[0].id;
if(!saved){var oldFav=localRead('wv_favs',{}),oldResume=localRead('wv_resume_v1',{});var favOK=localWrite(profileKey('wv_favs'),oldFav),resumeOK=localWrite(profileKey('wv_resume_v1'),oldResume);if(favOK&&resumeOK&&persistProfiles()){try{localStorage.removeItem('wv_favs');localStorage.removeItem('wv_resume_v1')}catch(e){}}}loadProfileFavorites();updateProfileShortcut()}
function switchProfile(id){if(!active||!profiles.some(function(p){return p.id===id}))return;homeCoverCancel();stop();chosen=null;lastMedia={};profileId=id;persistProfiles();loadProfileFavorites();updateProfileShortcut();go('home')}
function profileScreen(){var c=$('content');++requestSerial;c.textContent='';var shell=el('section','profileScreen');shell.appendChild(el('span','brand','WhoVision'));shell.appendChild(el('h1','','Quem vai assistir?'));shell.appendChild(el('p','caption',msxCinema&&!cinemaOnly?'Cada perfil tem favoritos e progresso próprios neste modo Cinema. Os dados do modo nativo ainda são separados.':'Cada perfil tem seus favoritos e seu progresso neste aparelho.'));var grid=el('div','profileGrid');profiles.forEach(function(p){var card=el('div','profileCard'),b=btn('',function(){switchProfile(p.id)},'profileChoice'+(p.id===profileId?' selected':'')),av=el('span','profileAvatar',avatarIcons[p.avatar]);av.style.background=avatarColors[p.avatar];b.appendChild(av);b.appendChild(el('strong','',p.name));if(p.id===profileId)b.appendChild(el('small','caption','Perfil atual'));card.appendChild(b);card.appendChild(btn('Editar',function(){profileForm(p)},'seeAll'));grid.appendChild(card)});if(profiles.length<5){var card=el('div','profileCard'),add=btn('',function(){profileForm(null)},'profileChoice');add.appendChild(el('span','profileAvatar addAvatar','+'));add.appendChild(el('strong','','Adicionar perfil'));card.appendChild(add);grid.appendChild(card)}shell.appendChild(grid);var personal=el('div','profilePersonal');personal.appendChild(el('h2','','Minha área · '+currentProfile().name));personal.appendChild(btn('♡ Favoritos',function(){go('fav')}));personal.appendChild(btn('◷ Vistos por último',function(){go('recent')}));shell.appendChild(personal);shell.appendChild(btn('Voltar ao início',function(){go('home')},'seeAll'));c.appendChild(shell)}
function profileForm(existing){var c=$('content');++requestSerial;c.textContent='';var f=el('form','profileForm');f.appendChild(el('h1','',existing?'Editar perfil':'Novo perfil'));var label=el('label','caption','Nome do perfil'),input=el('input','search');input.required=true;input.maxLength=24;input.value=existing?existing.name:'';label.appendChild(input);f.appendChild(label);f.appendChild(el('p','caption','Escolha um avatar'));var grid=el('div','avatarPicker'),selected=existing?existing.avatar:profiles.length%avatarColors.length;avatarColors.forEach(function(color,index){var b=btn(avatarIcons[index],function(){selected=index;Array.prototype.forEach.call(grid.children,function(x,n){x.classList.toggle('selected',n===index);x.setAttribute('aria-pressed',n===index?'true':'false')})},'avatarOption'+(index===selected?' selected':''));b.type='button';b.style.background=color;b.setAttribute('aria-label','Avatar '+(index+1));b.setAttribute('aria-pressed',index===selected?'true':'false');grid.appendChild(b)});f.appendChild(grid);var msg=el('p','caption','');f.appendChild(msg);var actions=el('div','heroActions'),save=el('button','primary','Salvar');save.type='submit';actions.appendChild(save);var cancel=btn('Cancelar',profileScreen);cancel.type='button';actions.appendChild(cancel);f.appendChild(actions);if(existing&&profiles.length>1){var remove=btn('Excluir perfil',function(){var confirmBox=el('div','profileDelete');confirmBox.appendChild(el('p','','Excluir este perfil e seu histórico local? Sua licença e suas listas não serão afetadas.'));var yes=btn('Confirmar exclusão',function(){deleteProfile(existing.id)},'primary');yes.type='button';confirmBox.appendChild(yes);var no=btn('Cancelar',function(){confirmBox.remove();remove.disabled=false});no.type='button';confirmBox.appendChild(no);f.appendChild(confirmBox);remove.disabled=true},'seeAll');remove.type='button';f.appendChild(remove)}f.onsubmit=function(e){e.preventDefault();var name=input.value.trim();if(!name){msg.textContent='Informe o nome do perfil.';return}var previous=profiles.slice();if(existing)profiles=profiles.map(function(p){return p.id===existing.id?{id:p.id,name:name,avatar:selected}:p});else if(profiles.length<5){var id='p'+Date.now().toString(36)+Math.random().toString(36).slice(2,10);profiles=profiles.concat([{id:id,name:name,avatar:selected}])}if(!persistProfiles()){profiles=previous;msg.textContent='Não foi possível salvar neste aparelho.';return}updateProfileShortcut();profileScreen()};c.appendChild(f);input.focus()}
function deleteProfile(id){if(profiles.length<=1||!profiles.some(function(p){return p.id===id}))return;stop();chosen=null;var old=profiles,oldId=profileId;profiles=profiles.filter(function(p){return p.id!==id});if(profileId===id){profileId=profiles[0].id;lastMedia={};}if(!persistProfiles()){profiles=old;profileId=oldId;profileScreen();return}try{localStorage.removeItem('wv_favs:'+profileDevice+':'+id);localStorage.removeItem('wv_resume_v1:'+profileDevice+':'+id);localStorage.removeItem('wv_recent_v1:'+profileDevice+':'+id);localStorage.removeItem('wv_later_v1:'+profileDevice+':'+id);localStorage.removeItem('wv_live_recent_v1:'+profileDevice+':'+id)}catch(e){}loadProfileFavorites();updateProfileShortcut();profileScreen()}
function liveFavoriteKeys(i){
 var key='live-group|'+i.version+'|'+liveUnifiedGroupKey(i);
 return [key].concat(Object.keys(favs).filter(function(k){var r=favs[k];return k!==key&&r&&r.kind==='live'&&r.version===i.version&&liveUnifiedGroupKey(r)===liveUnifiedGroupKey(i)}))
}
function favorite(i){return cinemaOnly&&i&&i.kind==='live'&&i.version?liveFavoriteKeys(i).some(function(k){return !!favs[k]}):!!favs[itemKey(i)]}
function laterRead(){var d=localRead(profileKey('wv_later_v1'),{});return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}
function laterAllowed(i){return !!(profileDevice&&v3&&i&&i.version===v3.version&&(i.kind==='movie'||i.kind==='series')&&(i.direct?i.id&&i.category!==undefined:i.seq))}
function laterHas(i){return laterAllowed(i)&&Object.prototype.hasOwnProperty.call(laterRead(),itemKey(i))}
function laterToggle(i,removeOnly){if(!laterAllowed(i))return false;var d=laterRead(),key=itemKey(i);if(Object.prototype.hasOwnProperty.call(d,key))delete d[key];else if(removeOnly)return true;else{if(Object.keys(d).filter(function(k){return d[k]&&d[k].version===v3.version}).length>=100)return false;d[key]={direct:!!i.direct,id:i.id,category:i.category,seq:i.seq,version:i.version,name:String(i.name||'').slice(0,200),group:String(i.group||'').slice(0,120),kind:i.kind,updated:Date.now()};homeApplySavedArt(d[key],i)}Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)}).slice(500).forEach(function(k){delete d[k]});return localWrite(profileKey('wv_later_v1'),d)}
function laterShortcut(c){var section=el('section','surpriseEntry'),intro=el('div');intro.appendChild(el('h2','','Assistir mais tarde'));intro.appendChild(el('p','caption','Sua lista pessoal de filmes e séries.'));section.appendChild(intro);var open=btn('Abrir minha lista',function(){homeOpenShortcut('later','wvLaterShortcut')});open.id='wvLaterShortcut';section.appendChild(open);c.appendChild(section)}
function laterScreen(restore){
 if(heroTimer){clearInterval(heroTimer);heroTimer=null}++requestSerial;
 var c=$('content'),d=laterRead(),saved=Object.keys(d).map(function(k){return d[k]}).filter(laterAllowed).sort(function(a,b){return b.updated-a.updated});
 var pinned=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return laterAllowed(i)&&!d[itemKey(i)]});
 c.textContent='';c.appendChild(el('h1','','Assistir mais tarde'));c.appendChild(el('p','caption','Perfil: '+currentProfile().name+' · Lista atual'));
 if(!saved.length)c.appendChild(el('p','caption','Nenhum título salvo para assistir mais tarde.'));
 var ordered=[],scope=homeScope(),serial=requestSerial,profile=profileId,auth=token;
 function valid(){return active&&!playing&&current==='later'&&scope===homeScope()&&serial===requestSerial&&profile===profileId&&auth===token}
 function section(title,rows,canRemove){
  if(!rows.length)return;
  c.appendChild(el('h2','',title));
  var grid=el('div','grid');c.appendChild(grid);
  rows.forEach(function(i,index){
   var card=el('div','laterCard'),b=tile(i,null,{personal:true,eager:index<8,valid:valid});ordered.push(b);card.appendChild(b);
   if(canRemove){
    var id=ordered.length-1,remove=btn('Remover',function(){if(laterToggle(i,true))laterScreen(id);else remove.textContent='Não foi possível salvar'},'seeAll');
    remove.setAttribute('aria-label','Remover '+homeTitle(i.name)+' de Assistir mais tarde');card.appendChild(remove)
   }
   grid.appendChild(card)
  })
 }
 section('Salvos para depois',saved,true);section('Favoritos do perfil',pinned,false);
 var back=btn('Voltar ao início',homeBackShortcut);back.id='wvLaterBack';c.appendChild(back);
 if(typeof restore==='number')homeUtilityFocus(ordered[Math.min(restore,ordered.length-1)]||back)
}
function toggleFav(i){var keys=cinemaOnly&&i.kind==='live'&&i.version?liveFavoriteKeys(i):[itemKey(i)],strict=!playing&&i.kind!=='live'&&(homeView()||current==='surprise'||current==='later'),previous=strict?favs[keys[0]]:null;if(favorite(i))keys.forEach(function(k){delete favs[k]});else favs[keys[0]]=i.direct?{direct:true,id:i.id,category:i.category,version:i.version,name:i.name,group:i.group,kind:i.kind,logo:'',_wvUnifiedKey:i._wvUnifiedKey}:i.seq&&i.version?{seq:i.seq,version:i.version,name:i.name,category:i.category,group:i.group,kind:i.kind,logo:'',_wvUnifiedKey:i._wvUnifiedKey}:true;if(favs[keys[0]]&&favs[keys[0]]!==true)homeApplySavedArt(favs[keys[0]],i);try{localStorage.setItem(profileKey('wv_favs'),JSON.stringify(favs))}catch(e){if(strict){if(previous)favs[keys[0]]=previous;else delete favs[keys[0]];return false}}if(current==='fav'&&!playing)render();else if(current==='home'&&!query&&!playing&&active&&v3&&$('content').querySelector('.hero')){homePersonalRows($('content').querySelector('.wvHomePersonal')||$('content'),true);var hero=homeNavHero;if(hero&&hero._wvParts&&hero._wvHeroItem&&itemKey(hero._wvHeroItem)===itemKey(i))hero._wvParts.showFavorite()}if(typeof msxVodView!=='undefined'&&msxVodView&&msxVodView.valid())msxVodView.refreshPersonal()}
function nav(){var previous=document.activeElement;['sideNav','topNav','mobileNav'].forEach(function(id){var n=$(id),restore=n.contains(previous);n.textContent='';navs.forEach(function(a){if(id==='topNav'&&['fav','recent','provider'].indexOf(a[0])!==-1)return;var b=btn('',function(){homeShortcutReturn='';go(a[0])},'nav'+(current===a[0]?' active':''));b.setAttribute('data-nav',a[0]);if(current===a[0])b.setAttribute('aria-current','page');b.appendChild(el('span','',a[1]));b.appendChild(el('span','',a[2])).style.width='auto';n.appendChild(b)});if(restore){var selected=n.querySelector('[data-nav="'+current+'"]');if(usableFocus(selected))selected.focus()}})}
var searchScopeOverride=null,homeShortcutReturn='',homeCardReturn=null;
function homeFocus(node){if(!usableFocus(node))return false;try{node.focus({preventScroll:true})}catch(e){node.focus()}return true}
function homeOpenShortcut(route,id){
 homeShortcutReturn=homeView()?id:'';
 go(route);
 if(route==='surprise'||route==='later')homeUtilityFocus(focusTargets($('content'))[0]);
 else if(route==='provider'||route==='profiles')focusFirst($('content'))
}
function homeBackShortcut(){
 var id=homeShortcutReturn;homeShortcutReturn='';go('home');
 var origin=id&&$(id);
 if((id==='wvSurpriseShortcut'||id==='wvLaterShortcut')&&usableFocus(origin)){
  // Remount the existing Home and reveal precisely the shortcut that opened us.
  remoteFocus(origin);return
 }
 if(!homeFocus(origin))homeFocus($('topNav').querySelector('[data-nav=home]'));
 homeNavTop()
}
function homeUtilityFocus(target){
 if(!homeFocus(target))return false;
 var box=target.getBoundingClientRect(),bar=document.querySelector('.top').getBoundingClientRect(),
  view=homeNavScroll(),top=Math.max(0,bar.bottom)+8;
 if(box.top<top)view.scrollTop=Math.max(0,view.scrollTop+box.top-top);
 else if(box.bottom>innerHeight-8)view.scrollTop+=box.bottom-innerHeight+8;
 return true
}
function homeUtilityRemoteKey(key,activeNode){
 if(!msxCinema||(current!=='surprise'&&current!=='later')||query)return false;
 var content=$('content'),rows=[];
 function add(nodes){var row=nodes.filter(usableFocus);if(row.length)rows.push(row)}
 function buttons(node,selector){return Array.prototype.slice.call(node.querySelectorAll(selector))}
 if(current==='surprise'){
  add(buttons(content,'.toolbar button'));add(buttons(content,'.surprisePick button'));
 }else{
  Array.prototype.forEach.call(content.querySelectorAll('.grid'),function(grid){
   var columns=getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).filter(function(size){return /px$/.test(size)}).length||1;
   var cards=Array.prototype.slice.call(grid.children);
   for(var i=0;i<cards.length;i+=columns){
    var line=cards.slice(i,i+columns);
    add(line.map(function(card){return card.querySelector('.tile')}));
    add(line.map(function(card){return card.querySelector('.seeAll')}));
   }
  });
  add([$('wvLaterBack')])
 }
 if(!rows.length)return false;
 if(!content.contains(activeNode)){
  if(activeNode!==document.body)return false;
  homeUtilityFocus(rows[0][0]);return true
 }
 for(var row=0;row<rows.length;row++){
  var column=rows[row].indexOf(activeNode);if(column<0)continue;
  var next=null;
  if(key==='ArrowLeft'||key==='ArrowRight')next=rows[row][column+(key==='ArrowRight'?1:-1)];
  else{
   var neighboring=rows[row+(key==='ArrowDown'?1:-1)];
   if(neighboring)next=neighboring[Math.min(column,neighboring.length-1)]
  }
  if(next)homeUtilityFocus(next);
  return true
 }
 homeUtilityFocus(rows[0][0]);return true
}
function homeRestoreCard(last){
 if(!homeCardReturn||!homeNavHero||!homeNavHero.isConnected)return;
 if(document.activeElement!==document.body&&document.activeElement!==$('content')&&document.activeElement!==$('topNav').querySelector('[data-nav=home]')){homeCardReturn=null;return}
 var target=Array.prototype.find.call($('content').querySelectorAll('[data-item-key]'),function(b){return b.dataset.itemKey===homeCardReturn});
 if(target||last){homeCardReturn=null;if(target)remoteFocus(target);else homeFocus($('topNav').querySelector('[data-nav=home]'))}
}

function go(p){if(!active)return;msxVodLeave(p);clearTimeout(searchTimer);searchTimer=null;searchScopeOverride=null;providerPoll++;if(liveUnifiedView)liveUnifiedView.dispose();stop();show('detail',false);show('catalog',true);current=p;group='';query='';vodFilter='';vodFocus='';$('search').value='';setSearchOpen(false);limit=60;after=0;history=[];nav();render();window.scrollTo(0,0)}
function coverImage(url,eager,priority){var img=el('img');img.alt='';img.loading=eager?'eager':'lazy';if(priority)img.setAttribute('fetchpriority','high');img.decoding='async';img.referrerPolicy='no-referrer';img.onerror=function(){img.onerror=null;if(img.parentNode)img.parentNode.removeChild(img)};img.src=url;return img}

/* BEGIN HOME PRESENTATION */
function homeTitle(value){
 var raw=String(value||'').trim(),label='(?:LANÇAMENTO|LANCAMENTO|L|4K|UHD|2160P|FHD|FULL[ -]?HD|1080P|HD|720P|SD|480P|DUB(?:LADO)?|LEG(?:ENDADO)?|H[.]?26[45]|HEVC|60FPS)';
 var badges=new RegExp('\\[\\s*'+label+'(?:\\s*[/|,]\\s*'+label+')*\\s*\\]','gi'),edge='(?:4K|UHD|2160P|FHD|FULL[ -]?HD|1080P|HD|720P|SD|480P|H[.]?26[45]|HEVC|60FPS)';
 var head=new RegExp('^'+edge+'(?:\\s+|[|:·-]\\s*)','i'),tail=new RegExp('(?:\\s+|\\s*[|:·-]\\s*)'+edge+'$','i');
 var text=raw.replace(badges,' ').replace(/\s+/g,' ').trim(),prev;
 do{prev=text;text=text.replace(head,'').replace(tail,'').replace(/^[|:·]+\s*|\s*[|:·-]+$/g,'').trim()}while(text!==prev);
 return text||raw||'Sem título'
}
function homeYear(value){var m=/^((?:18|19|20|21)\d{2})(?:$|[-\/]\d{2}(?:[-\/]\d{2})?(?:[T\s].*)?$)/.exec(String(value||'').trim());return m?m[1]:''}
function homeDuration(value){
 var s=String(value||'').trim(),m=/^(\d{1,3}):(\d{2})(?::(\d{2}))?$/.exec(s),minutes=0,h;
 if(m){if(Number(m[2])>=60||m[3]!==undefined&&Number(m[3])>=60)return '';minutes=m[3]===undefined?Number(m[1]):Number(m[1])*60+Number(m[2]);if(!minutes&&Number(m[3]||m[2]))return '<1 min'}
 else{m=/^(?:(\d{1,3})\s*h\s*)?(?:(\d{1,4})\s*(?:min)?\s*)?$/i.exec(s);if(!m||!m[1]&&!m[2])return '';minutes=Number(m[1]||0)*60+Number(m[2]||0)}
 if(!minutes)return '';h=Math.floor(minutes/60);return h?h+'h'+(minutes%60?' '+minutes%60+'min':''):minutes+' min'
}
function homeArtUrl(value){
 if(typeof value!=='string'||value.length>2048||!/^https:\/\/[^\s\\]+$/i.test(value))return '';
 try{var u=new URL(value),host=u.hostname.toLowerCase();return u.protocol==='https:'&&host.indexOf('.')>0&&!/(?:^localhost\.|\.(?:local|localhost|internal)$)/.test(host)&&!/^(?:127|10|0|169\.254|192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\./.test(host)&&!u.username&&!u.password?u.href:''}catch(e){return ''}
}
function homeIdentity(i){
 var name=homeTitle(i.name).normalize('NFC').toLowerCase(),year=homeYear(i.year||i.releaseDate||i.releasedate);
 return [i.kind,name,i.kind==='live'?'':year,i.kind==='episode'?[i.series_id,i.season,i.episode].join(':'):''].join('|')
}
function homeUnique(rows){
 var result=[],slots=Object.create(null);
 rows.forEach(function(i){var k=homeIdentity(i),n=slots[k];if(n===undefined){slots[k]=result.length;result.push(i)}else if(!homeArtUrl(result[n].logo)&&homeArtUrl(i.logo))result[n]=i});
 return result
}
/* END HOME PRESENTATION */
function homeView(){return msxCinema&&current==='home'&&!query}
function homeCoverPlaceholder(slot,i){
 var placeholder=el('span','wvCoverPlaceholder',i.kind==='live'?'Canal ao vivo':i.kind==='series'||i.kind==='episode'?'Série':'Filme');
 placeholder.setAttribute('aria-hidden','true');slot.appendChild(placeholder);return placeholder
}
function homeCover(slot,i,eager){
 var placeholder=homeCoverPlaceholder(slot,i);
 var candidate=homePosterOptions(i)[0];if(!candidate)return;
 var img=coverImage(candidate.url,eager);placeholder.hidden=true;
 img.onerror=function(){img.remove();placeholder.hidden=false};
 slot.appendChild(img)
}
function homeArtSize(value,role){
 var safe=homeArtUrl(value);if(!safe)return '';
 try{
  var u=new URL(safe),width=window.innerWidth||1280;
  if(u.hostname==='image.tmdb.org'&&!u.port&&/^\/t\/p\/(?:original|[wh][0-9]+)\/.+/.test(u.pathname)){
   var size=role==='backdrop'?(width>1000?'w1280':'w780'):'w342';
   // Never request TMDB originals or rewrite the path of a signed asset.
   // If an oversized address cannot be resized safely, use the dark fallback.
   var path=u.pathname.replace(/^\/t\/p\/(?:original|[wh][0-9]+)\//,'/t/p/'+size+'/');
   if(u.search||u.hash)return path===u.pathname?safe:'';
   u.pathname=path;return u.href
  }
 }catch(e){}
 return safe
}
function homeHeroArtwork(image,h){
 var url=homeArtSize(image,'backdrop');if(!url)return Promise.resolve(null);
 var cache=h._wvHeroArt||(h._wvHeroArt=Object.create(null));
 if(cache[url])return cache[url];
 var keys=Object.keys(cache);if(keys.length>=8)delete cache[keys[0]];
 cache[url]=new Promise(function(done){
  var img=el('img','wvHeroBackdrop'),pending=true,timer=setTimeout(function(){finish(null);img.removeAttribute('src')},2300);
  img.alt='';img.setAttribute('aria-hidden','true');img.decoding='async';img.referrerPolicy='no-referrer';
  function finish(value){if(!pending)return;pending=false;clearTimeout(timer);img.onload=img.onerror=null;done(value)}
  img.onload=function(){
   if(img.naturalWidth<640||img.naturalHeight<340||img.naturalWidth/img.naturalHeight<1.55||img.naturalWidth/img.naturalHeight>2.5){finish(null);return}
   if(typeof img.decode!=='function'){finish(img);return}
   img.decode().then(function(){finish(img)},function(){finish(null)})
  };
  img.onerror=function(){finish(null)};img.src=url
 });
 return cache[url]
}
function homeHeroDetails(h,i,scope){
 if(!i.direct||!v3||i.version!==v3.version||!scope())return Promise.resolve(null);
 var key=itemKey(i),cache=h._wvHeroDetails||(h._wvHeroDetails=Object.create(null)),known=h._wvHeroInfo||(h._wvHeroInfo=Object.create(null)),keys=Object.keys(cache);
 if(!cache[key]){
  if(keys.length>=24){delete cache[keys[0]];delete known[keys[0]]}
  var job=boundedCheck('xtream/details',{token:token,version:i.version,kind:i.kind,category:i.category,id:i.id},4500).then(function(info){
   if(info&&cache[key]===job)known[key]=info;
   return info
  }).catch(function(){if(cache[key]===job)delete cache[key];return null});
  cache[key]=job
 }
 return cache[key]
}
function homeHeroCandidate(h,i,scope){
 if(!scope())return Promise.resolve(null);
 return homeHeroArtwork(i.backdrop,h).then(function(image){
  if(!scope())return null;
  if(image){if(i.snapshot_backdrop===i.backdrop)image._wvPublicBackdrop=i.snapshot_backdrop;return {image:image}};
  return homeHeroDetails(h,i,scope).then(function(info){
   if(!scope()||!info||!info.backdrop||info.backdrop===i.backdrop)return null;
   return homeHeroArtwork(info.backdrop,h).then(function(fallback){if(!fallback||!scope())return null;if(info.snapshot_backdrop===info.backdrop)fallback._wvPublicBackdrop=info.snapshot_backdrop;return {image:fallback,info:info}})
  })
 })
}
function homeHeroPicture(h,img){
 if(img)homeRememberHero(h,img);
 var previous=h._wvHeroImage;if(previous===img)return;
 clearTimeout(h._wvHeroFade);
 Array.prototype.forEach.call(h.querySelectorAll('.wvHeroBackdrop'),function(layer){if(layer!==previous&&layer!==img)layer.remove()});
 h._wvHeroImage=img;
 function clean(){if(previous)h._wvHeroFade=setTimeout(function(){if(h._wvHeroImage!==previous){previous.classList.remove('wvHeroOn');previous.remove()}},195)}
 if(img){
  img.style.zIndex='-2';img.classList.remove('wvHeroOn');
  if(previous)previous.style.zIndex='-3';
  h.insertBefore(img,h.firstChild);
  requestAnimationFrame(function(){requestAnimationFrame(function(){if(h._wvHeroImage===img){img.classList.add('wvHeroOn');clean()}})});
 }else if(previous){previous.classList.remove('wvHeroOn');clean()}
}
function homeHeroWarm(h,arr,slide,scope,neighbors){
 if(!scope())return;
 var items=neighbors&&neighbors.length?neighbors:slide>=0&&arr.length>1?[arr[(slide+1)%arr.length],arr[(slide+arr.length-1)%arr.length]]:[];
 if(!items.length)return;
 homeHeroCandidate(h,items[0],scope).then(function(){if(scope()&&items[1]&&items[1]!==items[0])return homeHeroCandidate(h,items[1],scope)}).catch(function(){})
}

function tile(i,rank,opts){
 opts=opts||{};
 var home=homeView(),name=home||opts.personal?homeTitle(i.name):i.name,b=btn('',function(){details(i)},'tile');
 if(home&&i.kind!=='live'){
  b._wvHeroCandidate=i;
  b.addEventListener('focus',function(){
   if(!homeView()||!active||playing)return;
   var hero=$('content').querySelector('.homeHero');
   var neighbors=[b.nextElementSibling,b.previousElementSibling].map(function(node){return node&&node._wvHeroCandidate}).filter(Boolean);
   if(hero)drawHero(hero,hero._wvSlides&&hero._wvSlides.length?hero._wvSlides:[i],i,null,neighbors)
  })
 }
 b.title=name;b.setAttribute('aria-label',name);b.dataset.itemKey=itemKey(i);
 var poster=el('div','poster'+(i.kind==='live'?' live':''),home||opts.personal?undefined:i.kind==='live'?'▣':i.kind==='movie'?'▶':'▷');
 if(opts.personal){homeCoverPlaceholder(poster,i);bindRecentCover(i,b,poster,opts.valid,opts.eager)}else if(home)homeCover(poster,i,opts.eager);else if(i.logo&&/^https:\/\//i.test(i.logo))poster.appendChild(coverImage(i.logo));
 b.appendChild(poster);b.appendChild(el('div','name',name));if(rank)b.appendChild(el('span','rank',rank));return b
}
function row(parent,title,arr,rank){if(homeView())arr=homeUnique(arr);if(!arr.length)return;var s=el('section',homeView()?'section homeSection':'section'),rail=el('div',rank?'rail rankRail':'rail');s.appendChild(el('h2','',title));arr.slice(0,rank?10:12).forEach(function(i,n){rail.appendChild(tile(i,rank?n+1:0,{eager:homeView()&&n<8}))});s.appendChild(rail);parent.appendChild(s)}
function heroVisible(h){if(document.hidden)return false;var r=h.getBoundingClientRect();return r.top>=-4&&r.bottom<=window.innerHeight+4}
function syncHeroDots(h,dots,arr){
 while(dots.children.length>arr.length)dots.lastElementChild.remove();
 for(var n=dots.children.length;n<arr.length;n++){(function(index){var b=btn('',function(){heroIndex=index;drawHero(h,h._wvSlides||arr);remoteFocus(b)});
 b.setAttribute('aria-label','Destaque '+(index+1));
 b.addEventListener('focus',function(){
  if(homeCameraActive()&&homeCameraCommitting&&h._wvSelectedSlide!==index){heroIndex=index;drawHero(h,h._wvSlides||arr)}
 });
 dots.appendChild(b)})(n)}
 Array.prototype.forEach.call(dots.children,function(b,index){var active=index===h._wvSelectedSlide;if(b.classList.contains('active')!==active)b.classList.toggle('active',active);if(b.getAttribute('aria-pressed')!==String(active))b.setAttribute('aria-pressed',String(active))});
 dots.hidden=arr.length<2
}
function homeHeroParts(h){
 if(h._wvParts)return h._wvParts;
 var d=el('div','heroContent'),infoLine=el('div','heroInfoLine'),tag=el('span','heroTag','DESTAQUE DO CATÁLOGO'),meta=el('p','caption heroMeta'),title=el('h1'),synopsis=el('p','heroSynopsis');
 var actions=el('div','heroActions'),fav=btn('♡ Favoritar',function(){var item=h._wvHeroItem;if(!item)return;if(toggleFav(item)===false){fav.textContent='Não foi possível salvar';return}showFavorite() },'heroFavorite');
 function showFavorite(){var item=h._wvHeroItem,on=item&&favorite(item);fav.textContent=on?'♥ Favorito':'♡ Favoritar';fav.setAttribute('aria-pressed',String(!!on))}
 var playButton=btn('▶︎ Assistir',function(){if(h._wvHeroItem)play(h._wvHeroItem)},'primary');
 var infoButton=btn('ⓘ Info',function(){if(h._wvHeroItem)details(h._wvHeroItem)},'heroInfoButton');infoButton.setAttribute('aria-label','Detalhes');
 infoLine.appendChild(tag);infoLine.appendChild(meta);d.appendChild(infoLine);d.appendChild(title);d.appendChild(synopsis);
 var controls=el('div','wvHeroCommand'),dots=el('div','dots');
 actions.appendChild(playButton);actions.appendChild(fav);actions.appendChild(infoButton);
 controls.appendChild(actions);controls.appendChild(dots);d.appendChild(controls);
 var empty=h.querySelector('.heroContent');if(empty)h.replaceChild(d,empty);else h.appendChild(d);
 return (h._wvParts={content:d,title:title,meta:meta,synopsis:synopsis,dots:dots,showFavorite:showFavorite})
}
function drawHero(h,arr,focused,prepared,neighbors){
 if(!arr.length)return;
 var i=focused||arr[heroIndex%arr.length];if(!i||i.kind!=='movie'&&i.kind!=='series')return;
 var key=itemKey(i),serial=requestSerial,profile=profileId,device=profileDevice,sourceToken=token;
 var slide=focused?arr.findIndex(function(item){return itemKey(item)===key}):heroIndex%arr.length;
 var part=homeHeroParts(h),kind=i.kind==='series'?'Série':'Filme';
 h._wvSlides=arr;h._wvSelectedSlide=slide;syncHeroDots(h,part.dots,arr);
 if(h._wvShown===key)return;
 h._wvShown=key;h._wvHeroItem=i;
 var generation=h._wvHeroGeneration=(h._wvHeroGeneration||0)+1;
 clearTimeout(h._wvHeroWork);clearTimeout(h._wvHeroWarm);
 function scope(){return h.isConnected&&active&&!playing&&serial===requestSerial&&profile===profileId&&device===profileDevice&&sourceToken===token&&homeView()}
 function valid(){return scope()&&h._wvHeroGeneration===generation}
 function text(info){
  var d=info||{},plot=typeof (d.plot||i.plot)==='string'?(d.plot||i.plot).trim():'';
  var groupName=i.category_name||i.group,genre=d.genre||i.genre||(!/^\d+$/.test(groupName||'')&&groupName),base=[kind,homeYear(d.year||i.year),genre?'▶ '+genre:'',homeDuration(d.duration||i.duration)].filter(Boolean).join(' · '),rating=Number(d.rating||i.rating);
  part.meta.textContent=base;
  if(rating>0)part.meta.appendChild(el('span','wvHeroRating',' · ★ '+(d.rating||i.rating)));
  part.synopsis.hidden=!plot;part.synopsis.textContent=plot?plot.slice(0,350):'';
 }
 part.title.textContent=homeTitle(i.name);text(prepared&&prepared.info||h._wvHeroInfo&&h._wvHeroInfo[key]);part.showFavorite();
 if(prepared&&prepared.image)homeHeroPicture(h,prepared.image);
 // Only the artwork / provider metadata is deferred. A held Arrow key must
 // not ask the provider for every intermediate poster it crosses.
 h._wvHeroWork=setTimeout(function(){
  if(!valid())return;
  homeHeroDetails(h,i,scope).then(function(info){if(info&&valid())text(info)});
  if(!prepared||!prepared.image)homeHeroCandidate(h,i,scope).then(function(candidate){if(valid())homeHeroPicture(h,candidate&&candidate.image||null)});
  h._wvHeroWarm=setTimeout(function(){homeWhenQuiet().then(function(ok){if(ok&&valid())homeHeroWarm(h,arr,slide,valid,neighbors)})},130);
 },35)
}
var homeQuietTimer=0,homeQuietJobs=[];
function homeRemoteBusy(){return performance.now()<homeCameraQuiet}
function homeQuietFlush(){
 homeQuietTimer=0;
 if(homeQuietJobs.length&&homeRemoteBusy()){homeQuietTimer=setTimeout(homeQuietFlush,Math.max(1,homeCameraQuiet-performance.now()+1));return}
 var jobs=homeQuietJobs.splice(0);jobs.forEach(function(done){done(!cinemaExitCommitted)})
}
function homeWhenQuiet(){
 if(!homeRemoteBusy()||!msxCinema)return Promise.resolve(!cinemaExitCommitted);
 return new Promise(function(done){homeQuietJobs.push(done);if(!homeQuietTimer)homeQuietTimer=setTimeout(homeQuietFlush,Math.max(1,homeCameraQuiet-performance.now()+1))})
}
function homeTour(hero,slides,valid){
 if(hero._wvTour)return;hero._wvTour=true;
 var pending=false;
 function allowed(){
  return valid()&&slides.length>1&&!homeRemoteBusy()&&(!homeCameraActive()||homeCameraY===0)&&!document.body.classList.contains('wv-light-motion')&&heroVisible(hero)&&
   (!$('content').contains(document.activeElement)||homeCameraActive()&&hero.contains(document.activeElement))&&$('detail').classList.contains('hidden')&&$('settingsModal').classList.contains('hidden')
 }
 heroTimer=setInterval(function(){
  if(pending||!allowed())return;
  var epoch=hero._wvHeroGeneration,rows=slides.slice(),from=rows.findIndex(function(item){return itemKey(item)===hero._wvShown});
  if(from<0)from=heroIndex%rows.length;
  pending=true;
  function current(){return epoch===hero._wvHeroGeneration&&allowed()}
  function next(step){
   if(step>=rows.length||!current()){pending=false;return}
   var index=(from+step)%rows.length,item=rows[index];
   homeHeroCandidate(hero,item,current).catch(function(){return null}).then(function(candidate){
    if(!current()){pending=false;return}
    if(!candidate){next(step+1);return}
    var live=slides.indexOf(item);pending=false;
    if(live<0)return;
    heroIndex=live;drawHero(hero,slides,item,candidate)
   })
  }
  next(1)
 },8000)
}
var licenseInfo={},refreshBusy=false,refreshNote='',refreshJob=null,refreshDeferred=null,refreshToastTimer=null,lastMedia={};
function preferences(){var d=localRead(profileKey('wv_settings_v1'),{});return {quality:d&&d.quality==='uhd'?'uhd':'auto',buffer:['fast','normal','stable'].indexOf(d&&d.buffer)>=0?d.buffer:'normal',fit:d&&d.fit==='cover'?'cover':'contain',timing:!!(d&&d.timing),marathon:!!(d&&d.marathon),cinema:cinemaOnly?true:d&&typeof d.cinema==='boolean'?d.cinema:msxCinema,screen:['auto','touch','tv'].indexOf(d&&d.screen)>=0?d.screen:'auto'}}
function applyScreen(){var p=preferences();document.body.classList.toggle('wv-screen-touch',p.screen==='touch');document.body.classList.toggle('wv-screen-tv',p.screen==='tv')}
function setPreference(k,v){var p=preferences();p[k]=v;if(!localWrite(profileKey('wv_settings_v1'),p))return false;applyScreen();return true}
function settingsButton(icon,title,subtitle,action){var b=btn('',action,'settingsButton'),t=el('span','settingsText');b.appendChild(el('span','settingsIcon',icon));t.appendChild(el('strong','',title));t.appendChild(el('small','',subtitle));b.appendChild(t);b.appendChild(el('span','settingsArrow','›'));return b}
var modalReturn=null;function dismissSettings(){$('settingsModal').removeAttribute('data-wv-expiry');show('settingsModal',false);$('settingsModal').setAttribute('aria-label','Configurações');$('settingsModalBody').textContent='';modalReturn=null}
function closeSettings(){var target=modalReturn;dismissSettings();if(usableFocus(target))target.focus();else focusFirst(playing?$('play'):active?$('catalog'):$('activation'));if(playing)wakeCinema()}
function settingsModal(title,build,closeLabel){$('settingsModal').removeAttribute('data-wv-expiry');if($('settingsModal').classList.contains('hidden'))modalReturn=document.activeElement;var c=$('settingsModalBody');c.textContent='';c.appendChild(el('h2','',title));build(c);c.appendChild(btn(closeLabel||'Fechar',closeSettings));show('settingsModal',true);var first=c.querySelector('button');if(first)first.focus()}
function clearHistory(){settingsModal('Limpar histórico',function(c){c.appendChild(el('p','','Apagar Continuar assistindo do perfil atual, em todas as suas listas? Os favoritos e as listas serão preservados.'));c.appendChild(btn('Limpar histórico',function(){writeResume({});closeSettings();refreshNote='Histórico do perfil limpo.';settingsScreen()},'primary'))})}
function playerSettings(){settingsModal('Player e buffer',function(c){var p=preferences(),labels={fast:'Rápido',normal:'Normal',stable:'Estável'};function cycle(k,values){var i=values.indexOf(preferences()[k]);if(setPreference(k,values[(i+1)%values.length]))playerSettings()}
c.appendChild(settingsButton('◷','Buffer',labels[p.buffer]+' · HLS/MPEG-TS',function(){cycle('buffer',['fast','normal','stable'])}));
c.appendChild(el('p','caption','Normal é o padrão equilibrado. Rápido usa buffers menores; Estável permite mais dados. Para HLS.js, a meta ao vivo é menor que a de filmes. HTML5/HLS nativo e MSX usam o buffer do próprio motor. Não há garantia de velocidade ou limite total de memória.'));
c.appendChild(el('p','caption','Motor automático: HTML5, HLS nativo/HLS.js ou MPEG-TS. VLC não está disponível dentro do navegador.'));
c.appendChild(settingsButton('▣','Qualidade dos filmes e séries',p.quality==='uhd'?'4K / HDR quando disponível':'Automática (equilíbrio)',function(){cycle('quality',['auto','uhd'])}));
c.appendChild(el('p','caption','4K/HDR libera a seleção adaptativa de resoluções maiores no HLS.js e prioriza HDR quando a tela declara suporte. Não converte SDR em HDR, não força um codec e não altera o Ao Vivo. Requer fonte, decoder e tela compatíveis. Aplique na próxima reprodução.'));
c.appendChild(settingsButton('▣','Enquadramento do ao vivo',p.fit==='cover'?'Preencher tela':'Imagem completa',function(){cycle('fit',['contain','cover'])}));
c.appendChild(settingsButton('⏱','Tempo de abertura',p.timing?'Mostrar':'Não mostrar',function(){cycle('timing',[false,true])}));c.appendChild(settingsButton('▶','Maratona inteligente',p.marathon?'Ativada · próximo episódio':'Desativada',function(){cycle('marathon',[false,true])}));})}
function screenSettings(){settingsModal('Modo da tela',function(c){c.appendChild(el('p','','Automático adapta a interface à tela. Celular amplia os controles; TV prioriza a navegação pelo controle remoto. Não força a rotação do aparelho.'));[['auto','Automático'],['touch','Celular'],['tv','TV']].forEach(function(a){c.appendChild(btn(a[1]+(preferences().screen===a[0]?' ✓':''),function(){if(setPreference('screen',a[0])){closeSettings();settingsScreen()}},preferences().screen===a[0]?'primary':''))})})}
function diagnosticReason(code){var reasons={NETWORK:['WV-NET','Falha de transporte','Verifique a conexão e tente novamente. O navegador não distingue todas as causas de rede.'],TIMEOUT:['WV-TIME','Abertura excedeu o tempo limite','Tente novamente ou use o buffer estável.'],STALL:['WV-STALL','Reprodução interrompida por falta de dados','Verifique a conexão e o provedor. A reconexão respeita o limite de tentativas.'],DECODE:['WV-DECODE','Falha de decodificação','O formato ou codec pode não ser compatível com este aparelho.'],FORMAT:['WV-FORMAT','Formato indisponível','Experimente o player nativo MSX ou solicite ao provedor outro formato.'],HTTP:['WV-HTTPS','Origem sem HTTPS','Use HTTPS no provedor ou o player nativo MSX.'],ADDRESS:['WV-URL','Endereço de mídia inválido','Solicite ao responsável a revisão da lista.'],ENGINE:['WV-ENGINE','Motor de mídia indisponível','Atualize o navegador ou teste outro aparelho.'],AUTOPLAY:['WV-PLAY','Início automático impedido','Pressione reproduzir para iniciar.'],AUTH:['WV-AUTH','Autorização recusada','Confira a licença e a lista liberada.'],REVISION:['WV-LIST','Lista alterada','Volte ao catálogo e selecione novamente.'],SERVICE:['WV-SERVICE','Consulta ao servidor falhou','Tente novamente. A causa exata não foi confirmada.'],START:['WV-START','Não foi possível iniciar','Tente novamente ou utilize outro motor compatível.'],TS_TRANSPORT:['WV-TS','Falha no motor MPEG-TS','Causa exata não identificada; consulte a compatibilidade e o transporte.']};return Object.prototype.hasOwnProperty.call(reasons,code)?reasons[code]:null}
function retryDiagnostic(m){var cause=diagnosticReason(m.retryCause),recent=Array.isArray(m.retryCauses)?m.retryCauses.slice(-5).map(function(code){var reason=typeof code==='string'&&diagnosticReason(code);return reason?reason[0]:code==='UNKNOWN'?'Não identificada':null}).filter(Boolean):[];return Number.isFinite(m.retryCount)&&m.retryCount>0?'Reaberturas nesta sessão: '+Math.min(9999,Math.floor(m.retryCount))+' · Última causa: '+(cause?cause[0]+' · '+cause[1]:'Não identificada')+(recent.length?'\nÚltimas causas (até 5): '+recent.join(' → '):''):''}
function diagnosticReport(m){if(!m||!m.format)return 'WhoVision · Web V3\nNenhuma reprodução registrada nesta sessão.';var format=['HTML5','HLS nativo','HLS.js','mpegts.js','TS nativo'].indexOf(m.format)>=0?m.format:'Não identificado',reason=diagnosticReason(m.failure),n=function(x){return typeof x==='number'&&isFinite(x)&&x>=0?x:null},seconds=function(x){var a=n(x);return a===null?'Não disponível':(a/1000).toFixed(2)+' s'},w=n(m.width),h=n(m.height),buffer=n(m.maxBufferAhead);return ['WhoVision · Web V3','Motor: '+format,'Tipo: '+(m.live?'Ao vivo':'Sob demanda'),'Modo de buffer: '+(m.mode==='fast'?'Rápido':m.mode==='stable'?'Estável':'Normal'),'Estado: '+(reason?reason[0]+' · '+reason[1]:m.openMs!==undefined?'Reprodução iniciada':'Abertura não concluída'),'Tempo de abertura (playing): '+seconds(m.openMs),!m.live?'Primeiro quadro apresentado: '+seconds(m.firstFrameMs):'',!m.live?'Comando até primeiro quadro: '+seconds(m.actionFirstFrameMs):'',retryDiagnostic(m),m.checkpointStorageFailed===true?'Histórico: não foi possível confirmar a gravação local do progresso.':'','Resolução: '+(w&&h?w+' × '+h:'Não disponível'),n(m.initialWidth)&&n(m.initialHeight)&&(m.initialWidth!==w||m.initialHeight!==h)?'Resolução inicial: '+m.initialWidth+' × '+m.initialHeight:'',m.quality==='uhd'?'Qualidade HLS: 4K/HDR adaptativa':m.quality==='auto'?'Qualidade HLS: automática':'',['SDR','PQ','HLG'].indexOf(m.sourceRange)>=0?'Faixa de vídeo informada pela variante HLS: '+m.sourceRange+' (não comprova saída HDR)':'','Eventos de espera: '+(n(m.waits)||0),'Tempo de espera após abertura: '+seconds(m.stallMs),'Maior buffer adiante observado: '+(buffer===null?'Não disponível':buffer.toFixed(1)+' s'),reason?'Orientação: '+reason[2]:''].filter(Boolean).join('\n')}
function localDecodeCapabilities(video){var cases=[['AVC/H.264','avc1.640028'],['HEVC Main','hvc1.1.6.L153.B0'],['HEVC Main 10','hvc1.2.4.L153.B0'],['HEVC Main 10 (hev1)','hev1.2.4.L153.B0'],['Dolby Vision perfil 5','dvhe.05.06'],['Dolby Vision perfil 8','dvh1.08.06']];return ['','Compatibilidade declarada pelo navegador (não é teste de reprodução nem identificação do codec do filme):'].concat(cases.map(function(pair){var value='';try{value=video.canPlayType('video/mp4; codecs="'+pair[1]+'"')}catch(e){return pair[0]+': não consultável'}return pair[0]+': '+(value==='probably'?'provável':value==='maybe'?'possível':'não declarado')})).join('\n')}
function localHdrDisplayHint(){try{if(typeof matchMedia!=='function')return 'não consultável';if(matchMedia('(dynamic-range: high)').matches)return 'alta faixa dinâmica declarada';if(matchMedia('(dynamic-range: standard)').matches)return 'faixa padrão declarada';return 'não declarado'}catch(e){return 'não consultável'}}
function technicalSettings(){if(playing)clearCinemaIdle();settingsModal('Informações técnicas',function(c){var report=diagnosticReport(lastMedia);if(!lastMedia||!lastMedia.live)report+='\n'+localDecodeCapabilities($('video'))+'\nFaixa dinâmica da tela (declaração do navegador): '+localHdrDisplayHint()+'\nA saída HDR efetiva exige validação na televisão.';var field=el('textarea','diagnosticReport');field.value=report;field.readOnly=true;field.rows=12;field.setAttribute('aria-label','Relatório técnico sem credenciais');c.appendChild(field);var msg=el('p','caption','Dados locais da última tentativa do perfil nesta sessão. Não inclui endereço de mídia, credenciais, identificação do aparelho ou títulos.');var copy=btn('Copiar relatório',function(){if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(report).then(function(){msg.textContent='Relatório copiado.'}).catch(function(){field.focus();field.select();msg.textContent='Selecione e copie o relatório manualmente.'})}else{field.focus();field.select();msg.textContent='Selecione e copie o relatório manualmente.'}});c.appendChild(copy);c.appendChild(btn('Atualizar relatório',technicalSettings));c.appendChild(msg)})}
function listRefreshState(message,kind){
 refreshNote=message;
 var button=$('refresh'),settings=$('wvSettingsRefresh'),notice=$('wvSettingsRefreshNotice'),toast=$('wvPlaylistRefreshToast');
 if(button){button.setAttribute('aria-busy',String(refreshBusy));button.classList.toggle('wvRefreshSpinning',refreshBusy)}
 if(settings){settings.setAttribute('aria-busy',String(refreshBusy));var subtitle=settings.querySelector('small');if(subtitle)subtitle.textContent=refreshBusy?'Atualização em andamento':'Recarregar conteúdo do provedor'}
 if(notice)notice.textContent=message;
 if(!toast){toast=el('p','wvPlaylistRefreshToast');toast.id='wvPlaylistRefreshToast';toast.setAttribute('role','status');toast.setAttribute('aria-live','polite');document.body.appendChild(toast)}
 clearTimeout(refreshToastTimer);toast.textContent=message;toast.hidden=!message;toast.setAttribute('data-state',kind||'');
 if(message&&!refreshBusy)refreshToastTimer=setTimeout(function(){toast.hidden=true},4200)
}
function refreshSession(scope){return active&&!cinemaExitCommitted&&token===scope.token&&profileDevice===scope.device&&licenseInfo.playlist_id===scope.owner}
function refreshHasPlayback(){return playing||$('play').classList.contains('wvLiveDocked')}
function refreshPlaylist(){
 if(refreshJob||!active||cinemaExitCommitted)return;
 if(!licenseInfo.playlist_id||!rev){listRefreshState('Não há uma lista ativa para atualizar.','error');return}
 var scope={token:token,device:profileDevice,owner:licenseInfo.playlist_id,revision:rev,deadline:Date.now()+120000};
 refreshJob=scope;refreshBusy=true;listRefreshState('Atualizando lista...','pending');
 function valid(){return refreshJob===scope&&refreshSession(scope)}
 function complete(success,error){
  var stillCurrent=valid();
  if(refreshJob!==scope)return;
  refreshJob=null;refreshBusy=false;
  if(!stillCurrent){listRefreshState('','');return}
  if(!success){listRefreshState(error&&error.code===429?'Aguarde um pouco antes de atualizar novamente.':'Não foi possível atualizar a lista. O catálogo anterior foi preservado.','error');return}
  homeCurations={scope:'',results:Object.create(null)};wvHomeRefreshRequest++;
  refreshDeferred=scope;
  listRefreshState('Lista atualizada com sucesso','success');
  sync(true);
  // Provider expiry is an independent asynchronous lookup. Re-read the
  // status without delaying the success toast or rebuilding the player.
  [1200,3500].forEach(function(delay){setTimeout(function(){if(refreshSession(scope))sync(false)},delay)})
 }
 function poll(j){
  if(!valid()||Date.now()>scope.deadline){complete(false);return}
  boundedCheck('playlists/refresh-status',{token:scope.token,playlist:j.playlist,id:j.id},9000).then(function(result){
   if(!valid()){complete(false);return}
   if(result.state==='ready')complete(true);
   else if(result.state==='queued'||result.state==='running')setTimeout(function(){poll(j)},1000);
   else complete(false)
  },function(e){complete(false,e)})
 }
 boundedCheck('playlists/refresh',{token:scope.token,playlist:scope.owner,revision:scope.revision},25000).then(function(j){
  if(!valid()){complete(false);return}
  if(j.state==='ready')complete(true);else if(j.state==='queued'&&j.id&&j.playlist===scope.owner)poll(j);else complete(false)
 },function(e){complete(false,e)})
}

function settingsScreen(){if(current!=='provider'||!active)return;if(heroTimer){clearInterval(heroTimer);heroTimer=null}var c=$('content');c.textContent='';var root=el('div','settingsScreen'),header=el('div','settingsHeading'),layout=el('div','settingsLayout'),card=el('section','subscriptionCard'),options=el('div'),d=licenseInfo,p=preferences();header.appendChild(el('h1','','Configurações'));header.appendChild(el('span','caption',currentProfile().name));root.appendChild(header);root.appendChild(layout);layout.appendChild(card);layout.appendChild(options);c.appendChild(root);
card.appendChild(el('small','caption','ASSINATURA'));card.appendChild(el('h2','','● Ativo'));var days=Math.max(0,Math.ceil((Number(d.expires||0)*1000-Date.now())/86400000));card.appendChild(el('p','',d.expires?'Válido até '+new Date(d.expires*1000).toLocaleDateString('pt-BR')+' · '+days+' dias restantes':'Validade não informada'));var dl=el('dl');function fact(label,value){dl.appendChild(el('dt','',label));dl.appendChild(el('dd','',value))}fact('Licença WhoVision',expiryText(d.expires));fact('Validade da lista',expiryText(d.playlist_exp_date));fact('Catálogo',d.catalog_mode==='xtream'?'Xtream · sob demanda':d.catalog_v3?'M3U indexada':'Não vinculado / legado');fact('Provedor do aplicativo','WhoVision');fact('Este aparelho',d.mac||$('code').textContent);fact('Versão do player',cinemaOnly?'WhoVision · Cinema':msxCinema?'Cinema experimental · MSX':'Web V3');card.appendChild(dl);
function section(title,buttons){var s=el('section','settingsSection'),grid=el('div','settingsOptions');s.appendChild(el('h3','',title));buttons.forEach(function(b){grid.appendChild(b)});s.appendChild(grid);options.appendChild(s)}
var update=settingsButton('↻','Atualizar lista',refreshBusy?'Atualização em andamento':'Recarregar conteúdo do provedor',refreshPlaylist);update.id='wvSettingsRefresh';update.setAttribute('aria-busy',String(refreshBusy));
section('Lista',[update,settingsButton('☷','Minhas listas','Alternar listas vinculadas',function(){go('lists')})]);
section('Perfil',[settingsButton('♙','Trocar de perfil',currentProfile().name,function(){go('profiles')}),settingsButton('⌫','Limpar histórico','Continuar assistindo do perfil',clearHistory)]);
section('Reprodução',[settingsButton('▷','Player e buffer','Motor automático · '+({fast:'Rápido',normal:'Normal',stable:'Estável'}[p.buffer]),playerSettings),settingsButton('◷','Modo de buffer',liveBufferProfile().label,liveBufferSettings),settingsButton('▣','Modo da tela',({auto:'Automático',touch:'Celular',tv:'TV'}[p.screen]),screenSettings)]);
section('Aplicativo',[settingsButton('↻','Recarregar aplicativo','Buscar versão publicada',function(){location.reload()}),settingsButton('ⓘ','Informações técnicas','Última reprodução',technicalSettings)]);
var notice=el('p','settingsNotice',refreshNote);notice.id='wvSettingsRefreshNotice';options.appendChild(notice);}
function playlistSettings(){var c=$('content'),serial=++requestSerial;c.textContent='';c.classList.add('settingsList');c.appendChild(btn('← Configurações',function(){go('provider')}));c.appendChild(el('h1','','Minhas listas'));var profile=currentProfile(),account=el('div','accountProfile');var av=el('span','accountAvatar',avatarIcons[profile.avatar]);av.style.background=avatarColors[profile.avatar];account.appendChild(av);account.appendChild(el('strong','',profile.name));account.appendChild(btn('Trocar perfil',function(){go('profiles')},'seeAll'));c.appendChild(account);c.appendChild(el('h2','','Minhas listas'));c.appendChild(el('p','caption','Alterne entre as listas vinculadas pelo administrador.'));var msg=el('p','caption','Carregando...');c.appendChild(msg);post('playlists',{token:token}).then(function(rows){if(serial!==requestSerial||current!=='lists')return;rows=rows.filter(function(p){return p.ready});msg.textContent=rows.length?'Escolha a lista que deseja utilizar.':'Nenhuma lista liberada.';rows.forEach(function(p){var card=el('section','emptyCard'+(p.selected?' selected':''));card.appendChild(el('h2','',p.name));card.appendChild(el('p','caption',(p.mode==='xtream'?'Xtream · sob demanda':Number(p.count||0).toLocaleString('pt-BR')+' itens')+(p.selected?' · Em uso':'')));var b=btn(p.selected?'Lista atual':p.ready?'Selecionar':'Aguardando conexão',function(){b.disabled=true;post('playlists/select',{token:token,playlist:p.id}).then(function(){v3=null;rev='';current='home';nav();sync(true)}).catch(function(e){msg.textContent=e.message;b.disabled=false})},p.selected?'primary':'');b.disabled=p.selected||!p.ready;card.appendChild(b);c.appendChild(card)});if(!rows.length)c.appendChild(el('p','caption','Solicite a vinculação de uma lista ao administrador.'))}).catch(function(e){if(serial===requestSerial)msg.textContent=e.message})}

function premiumEntryLogin(allowed){
 var mount=$('entryLoginMount');if(!mount)return;
 var mode=allowed?'allowed':'locked';if(mount.dataset.mode===mode)return;
 var hadFocus=mount.contains(document.activeElement);mount.dataset.mode=mode;mount.textContent='';
 if(allowed){var form=providerLoginForm();form.querySelector('button').textContent='Entrar';mount.appendChild(form)}
 else{[['Provedor','Código do provedor'],['Usuário','Seu usuário'],['Senha','Sua senha']].forEach(function(spec){var label=el('label','',spec[0]),input=el('input');input.type=spec[0]==='Senha'?'password':'text';input.placeholder=spec[1];input.disabled=true;label.appendChild(input);mount.appendChild(label)});var b=el('button','','Entrar');b.disabled=true;mount.appendChild(b)}
 $('entryLoginNotice').textContent=allowed?'Digite os dados autorizados pelo seu revendedor.':'O login será habilitado após a liberação pelo revendedor.';if(hadFocus){if(allowed)focusFirst(mount);else $('check').focus()}
}
function setEntryContextMissing(on){if(!msxCinema)return;document.body.classList.toggle('wv-entry-context-missing',!!on);var card=document.querySelector('.entryRight');if(!card)return;card.querySelector('h1').textContent=on?'Retorne ao Media Station X':'Ative seu aparelho';card.querySelector('p').textContent=on?'Esta página não recebeu um registro nativo válido. Nenhum novo aparelho será cadastrado.':'Informe o MAC e o código de vínculo ao responsável pela sua assinatura.';if(on)updateEntryTitle(null)}
function initPremiumEntry(){
 document.body.classList.add('wv-premium-entry');if(cinemaOnly){document.body.classList.add('wv-cinema-theme');var reduce=typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches;var low=(Number(navigator.hardwareConcurrency)>0&&Number(navigator.hardwareConcurrency)<=2)||(Number(navigator.deviceMemory)>0&&Number(navigator.deviceMemory)<=2);document.body.classList.toggle('wv-light-motion',!!(reduce||low||legacyFireStick(navigator.userAgent)))}
 var grid=document.querySelector('.entryGrid'),right=grid.querySelector('.entryCard');right.classList.add('entryRight');
 var left=el('article','entryCard entryLogin');left.appendChild(el('div','entryTag','ENTRAR COM SEU ACESSO'));left.appendChild(el('h1','','Já é cliente?'));left.appendChild(el('p','caption','Use o código do provedor, usuário e senha fornecidos pelo seu revendedor.'));
 var mount=el('div');mount.id='entryLoginMount';left.appendChild(mount);var notice=el('p','caption');notice.id='entryLoginNotice';notice.setAttribute('role','status');left.appendChild(notice);grid.insertBefore(left,right);
 right.querySelector('h1').textContent='Ative seu aparelho';right.querySelector('p').textContent='Informe o MAC e o código de vínculo ao responsável pela sua assinatura.';
 var mac=right.querySelector('.macPanel'),pair=$('pairing'),info=el('div','entryInfo'),key=el('div','macPanel');mac.querySelector('small').textContent='MAC DO APARELHO';key.appendChild(el('small','','CÓDIGO DE VÍNCULO'));pair.className='macValue';key.appendChild(pair);mac.parentNode.insertBefore(info,mac);info.appendChild(mac);info.appendChild(key);right.insertBefore(right.querySelector('.entrySteps'),info);var steps=right.querySelector('.entrySteps'),qrRow=el('div','entryQrRow');right.insertBefore(qrRow,steps);qrRow.appendChild(steps);steps.children[0].lastChild.textContent=' Informe o MAC e código ao revendedor.';steps.children[1].lastChild.textContent=' O responsável ativa a licença e cadastra a lista.';
 var clock=document.querySelector('.entryBrand small');clock.id='entryClock';$('check').textContent='Verificar ativação';premiumEntryLogin(false);if(msxCinema)$('check').focus();
}
function providerLoginForm(){var form=el('form','emptyCard'),status=el('p','caption',''),submit=el('button','primary','Conectar'),inputs={};status.setAttribute('role','status');form.id='providerLoginForm';form.appendChild(el('h2','','Conectar ao provedor'));[['provider','Provedor ou código','text'],['username','Usuário','text'],['password','Senha','password']].forEach(function(spec){var label=el('label','',spec[1]),input=el('input');input.id='connect-'+spec[0];input.type=spec[2];input.required=true;input.maxLength=256;input.autocomplete='off';label.appendChild(input);form.appendChild(label);inputs[spec[0]]=input});form.appendChild(submit);form.appendChild(status);form.onsubmit=function(e){e.preventDefault();if(submit.disabled)return;submit.disabled=true;status.textContent='Verificando servidores...';var entry=$('activation').contains(form),requestToken=token;function currentForm(){return !entry||document.documentElement.contains(form)&&token===requestToken}function request(path,data){return entry?boundedCheck(path,data,8000):post(path,data)}var data={token:token,provider:inputs.provider.value.trim(),username:inputs.username.value,password:inputs.password.value};inputs.password.value='';request('provider/connect',data).then(function(j){if(!currentForm())return;var attempts=0;function poll(){if(!currentForm())return;if(++attempts>180){status.textContent='Operação ainda em processamento. Verifique o catálogo.';submit.disabled=false;return}request('provider/status',{token:requestToken,id:j.id}).then(function(r){if(!currentForm())return;if(r.state==='ready'){status.textContent='Catálogo conectado.';sync(true)}else if(r.state==='failed'){status.textContent='Nenhum servidor aceitou a conexão. Confira os dados.';submit.disabled=false}else{status.textContent='Conectando ao servidor...';setTimeout(poll,2000)}}).catch(function(err){if(currentForm()){status.textContent=entry?'Não foi possível verificar a conexão. Tente novamente.':err.message;submit.disabled=false}})}poll()}).catch(function(err){if(currentForm()){status.textContent=entry?'Não foi possível conectar. Confira os dados ou tente novamente.':err.message;submit.disabled=false}})};return form}function render(returnLive){if(!active||playing)return;document.body.classList.toggle('wvHome',msxCinema&&current==='home'&&!query);document.body.classList.toggle('wvSafePersonal',msxCinema&&/^(surprise|later|recent)$/.test(current)&&!query);if(liveUnifiedView)liveUnifiedView.dispose();document.body.classList.remove('wvUnifiedLive','wvUnifiedMenu');episodeOrigin=null;$('content').classList.remove('settingsList');clearLivePreview();if(msxCinema&&homeMount())return;if(msxCinema&&cinemaOnly&&v3&&!query&&!document.body.classList.contains('wv-screen-touch')&&(current==='movie'||current==='series')){mountMsxVod($('content'),current);return}if(current==='profiles'){profileScreen();return;}if(current==='recent'){recentScreen();return;}if(current==='later'){laterScreen();return;}if(current==='provider'){settingsScreen();return}if(current==='lists'){playlistSettings();return}if(v3){if(msxCinema&&cinemaOnly&&current==='live'&&!query){if(heroTimer){clearInterval(heroTimer);heroTimer=null}liveUnifiedGrid($('content'));return}if(cinemaOnly&&query){var c=$('content');c.textContent='';if(heroTimer){clearInterval(heroTimer);heroTimer=null}var serial=++requestSerial;renderDirectSearch(c,function(){return serial===requestSerial&&active&&!playing&&!!v3});return}if(v3.direct)renderDirect(returnLive);else renderV3(returnLive);return;}if(heroTimer){clearInterval(heroTimer);heroTimer=null}var c=$('content');c.textContent='';if(!items.length){c.appendChild(el('h1','','Bem-vindo ao WhoVision'));var wait=el('section','emptyCard');wait.appendChild(el('h2','','Dispositivo ativo'));wait.appendChild(el('p','caption',licenseInfo.provider_login?'Conecte a primeira lista autorizada pelo painel.':'Aguardando envio da lista pelo painel administrativo.'));if(licenseInfo.provider_login)wait.appendChild(providerLoginForm());wait.appendChild(el('p','caption','Código: '+$('code').textContent));wait.appendChild(btn('Configurações',function(){go('provider')},'primary'));wait.appendChild(btn('↻ Verificar catálogo',function(){sync(true)}));c.appendChild(wait);return}var movies=items.filter(function(i){return i.kind==='movie'}),series=items.filter(function(i){return i.kind==='series'}),live=items.filter(function(i){return i.kind==='live'});if(current==='home'&&!query){vodHome(c,function(){return active&&!playing&&homeView()},false,items);return}var data=query?items:current==='live'?live:current==='movie'?movies:current==='series'?series:current==='sport'?live.filter(isSport):current==='fav'?items.filter(favorite):items;c.appendChild(el('h1','',query?'Buscar':({live:'TV ao vivo',movie:'Filmes',series:'Séries',sport:'Futebol e esportes',fav:'Favoritos'}[current]||'Catálogo')));if(current==='sport'&&!query)c.appendChild(el('p','caption','Canais esportivos da lista. Calendário e placares ainda não integrados.'));var bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');var groups=Array.from(new Set(data.map(function(i){return i.group})));[''].concat(groups).forEach(function(g){var o=el('option','',g||'Todas as categorias');o.value=g;sel.appendChild(o)});if(groups.indexOf(group)<0)group='';sel.value=group;sel.onchange=function(){group=sel.value;limit=60;render()};bar.appendChild(sel);c.appendChild(bar);var f=data.filter(function(i){return(!group||i.group===group)&&(!query||titleMatches(i.name+' '+i.group,query))});c.appendChild(el('p','caption',f.length+' títulos'));var grid=el('div','grid'+(current==='live'||current==='sport'?' livegrid':''));f.slice(0,limit).forEach(function(i){grid.appendChild(tile(i))});c.appendChild(grid);if(!f.length)c.appendChild(el('p','empty','Nenhum conteúdo encontrado.'));if(f.length>limit){var more=btn('Carregar mais',function(){limit+=60;render()});more.id='loadMore';c.appendChild(more)}}
var detailReturn=null,episodeOrigin=null;function detailPlaybackStatus(message){var status=$('detailPlaybackStatus');status.textContent=message||'';status.hidden=!message}
function playbackOpenMessage(e){return e&&[401,403].indexOf(e.code)>=0?'Acesso não autorizado. Verifique sua licença.':e&&e.code===409?'Catálogo atualizado. Abra o conteúdo novamente.':'Não foi possível abrir a reprodução. Tente novamente.'}
function details(i){msxVodRememberDetail(document.activeElement);var fromHome=homeView()||msxCinema&&(current==='surprise'||current==='later');clearTimeout(focusDelay);var detailSerial=++playSerial,detailDevice=profileDevice,detailProfile=profileId,detailToken=token,detailVersion=rev;function detailCurrent(){return active&&chosen===i&&detailSerial===playSerial&&detailDevice===profileDevice&&detailProfile===profileId&&detailToken===token&&detailVersion===rev&&!$('detail').classList.contains('hidden')}detailPlaybackStatus('');if($('detail').classList.contains('hidden'))detailReturn=document.activeElement;chosen=i;var art=$('detailArt'),images=i.kind==='live'?[]:homePosterOptions(i),picture=i.kind==='live'?(/^https:\/\//i.test(i.logo||'')?i.logo:''):images[0]&&images[0].url;art.classList.toggle('wvDetailEmblem',fromHome&&i.kind==='live');art.style.backgroundImage=picture?'linear-gradient(0deg,#15101f,transparent 45%),url('+JSON.stringify(picture)+')':'';$('detailSynopsis').textContent=i.kind==='live'?'Selecione Assistir para abrir o canal.':'Sinopse não disponibilizada pelo provedor.';$('detailFacts').textContent='';
 var format=/\b(4K|UHD|2160P|HDR10?\+?|FHD|FULL HD|1080P|720P|HD|SD)\b/i.exec(i.name+' '+(i.group||''));
 var badge=$('detailQuality');
 if(!badge){badge=el('span','qualityBadge');badge.id='detailQuality';$('detailType').parentNode.appendChild(badge)}
 badge.hidden=!format;badge.textContent=format?format[0].toUpperCase():'';
 var checkpoint=cinemaOnly&&i.kind==='movie'?readResume()[resumeKey(i)]:null;$('detailPlay').textContent=i.direct&&i.kind==='series'?'Ver temporadas':checkpoint&&checkpoint.position>=10&&checkpoint.position<checkpoint.duration?'▶ Retomar · '+mediaClock(checkpoint.position):'▶ Assistir';$('detailFav').style.display=i.direct&&i.kind==='episode'?'none':'';$('detailLater').style.display=laterAllowed(i)?'':'none';$('detailLater').textContent=laterHas(i)?'Remover de Assistir mais tarde':'＋ Assistir mais tarde';$('detailTitle').textContent=fromHome?homeTitle(i.name):i.name;$('detailGroup').textContent=i.group;$('detailType').textContent=i.kind==='live'?'TV ao vivo':i.kind==='movie'?'Filme':'Série';$('detailFav').textContent=favorite(i)?'♥ Remover favorito':'♡ Favoritar';show('detail',true);$('detailPlay').focus();if(i.direct&&(i.kind==='movie'||i.kind==='series')){$('detailSynopsis').textContent='Carregando informações…';(i._wvBrowseDetails?Promise.resolve(i._wvBrowseDetails):directPost('details',{kind:i.kind,category:i.category,id:i.id})).then(function(d){if(!detailCurrent())return;var backdrop=homeSnapshotSafeArt(d,'backdrop');if(backdrop){i.backdrop=backdrop;i.snapshot_backdrop=backdrop}$('detailType').textContent=i.kind==='movie'?'Filme':'Série';[['Ano',fromHome?homeYear(d.year):d.year],['Gênero',d.genre],['Duração',fromHome?homeDuration(d.duration):d.duration],['Nota',Number(d.rating)>0?d.rating:null]].forEach(function(pair){if(!pair[1])pair[1]='—';var fact=el('div','detailFact');fact.appendChild(el('small','caption',pair[0]));fact.appendChild(el('strong','',pair[1]));$('detailFacts').appendChild(fact)});$('detailSynopsis').textContent=[d.plot,d.cast?'Elenco: '+d.cast:'',d.director?'Direção: '+d.director:''].filter(Boolean).join('\n\n')||'Sinopse não disponibilizada pelo provedor.'}).catch(function(){if(detailCurrent())$('detailSynopsis').textContent='Informações adicionais indisponíveis.'})}}
var resumeSeek=0,resumeReady=false,lastResumeWrite=0;
function resumeKey(i){if(!i||!i.version||i.kind==='live')return '';if(i.direct&&i.kind==='movie')return 'x|'+i.version+'|movie|'+i.category+'|'+i.id;if(i.direct&&i.kind==='episode'&&i.series_id&&i.id)return 'x|'+i.version+'|episode|'+i.category+'|'+i.series_id+'|'+i.id;if(!i.direct&&i.seq)return 'm|'+i.version+'|'+i.seq;return ''}
function readRecent(){try{var d=JSON.parse(localStorage.getItem(profileKey('wv_recent_v1'))||'{}');return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}catch(e){return {}}}
function writeRecent(d){try{Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)}).slice(100).forEach(function(k){delete d[k]});localStorage.setItem(profileKey('wv_recent_v1'),JSON.stringify(d));return true}catch(e){return false}}
function readResume(){try{var d=JSON.parse(localStorage.getItem(profileKey('wv_resume_v1'))||'{}');return d&&typeof d==='object'&&!Array.isArray(d)?d:{}}catch(e){return {}}}
function writeResume(d){try{var keys=Object.keys(d).sort(function(a,b){return (d[b].updated||0)-(d[a].updated||0)});keys.slice(100).forEach(function(k){delete d[k]});localStorage.setItem(profileKey('wv_resume_v1'),JSON.stringify(d));return true}catch(e){return false}}
function persistVodCheckpoint(i,pos,dur,complete,force){var key=resumeKey(i),now=Date.now();if(!key||!Number.isFinite(pos)||!Number.isFinite(dur)||dur<=0||pos<0||pos>dur||(!force&&now-lastResumeWrite<5000))return false;
var d=readResume(),recent=readRecent();if(pos<10&&!complete&&!d[key]&&!(recent[key]&&!recent[key].completed))return false;lastResumeWrite=now;var record={version:i.version,kind:i.kind,direct:!!i.direct,id:i.id,seq:i.seq,category:i.category,series_id:i.series_id,seriesName:i.seriesName,season:i.season,episode:i.episode,name:String(i.name||'').slice(0,200),group:String(i.group||'').slice(0,120),position:pos,duration:dur,updated:now};homeApplySavedArt(record,i,d[key]||recent[key]);recent[key]=Object.assign({},record,{completed:!!complete});var recentSaved=writeRecent(recent),resumeSaved=true;if(complete||pos===0){if(d[key]){delete d[key];resumeSaved=writeResume(d)}return checkpointWriteResult(recentSaved&&resumeSaved)}d[key]=record;resumeSaved=writeResume(d);return checkpointWriteResult(recentSaved&&resumeSaved)}
// Local-only diagnostic; never expose storage exceptions, keys or credentials.
function checkpointWriteResult(saved){if(typeof lastMedia!=='undefined'&&lastMedia&&typeof lastMedia==='object')lastMedia.checkpointStorageFailed=!saved;return saved}
function captureVodCheckpointScope(){if(!playing||!active||!chosen||chosen.kind==='live'||!v3||chosen.version!==v3.version||!profileDevice||!resumeKey(chosen))return null;return {item:chosen,device:profileDevice,profile:profileId,token:token,version:v3.version,serial:playSerial}}
function validVodCheckpointScope(scope){return !!(scope&&active&&playing&&chosen===scope.item&&profileDevice===scope.device&&profileId===scope.profile&&token===scope.token&&v3&&v3.version===scope.version&&playSerial===scope.serial)}
function saveConfirmedVodCheckpoint(scope,row){if(!validVodCheckpointScope(scope)||!row||!Number.isFinite(row.position)||!Number.isFinite(row.duration)||row.position<0||row.duration<=0||row.position>row.duration||typeof row.completed!=='boolean'||(row.completed&&row.position<row.duration-.5))return false;return persistVodCheckpoint(scope.item,row.position,row.duration,row.completed,true)}
function saveResume(force){if(!playing||!chosen||!resumeReady)return;var v=$('video'),pos=v.currentTime,dur=v.duration;if(v.seeking||v.classList&&v.classList.contains&&v.classList.contains('hidden'))return false;if(v._wvMetric&&(v._wvMetric.linearOnly||v._wvMetric.format==='TS nativo'&&(!v.seekable||!v.seekable.length)))return;return persistVodCheckpoint(chosen,pos,dur,v.ended||pos>=dur-5,force)}
var pendingEpisodeResume=null;
function resumeItem(i){if(!active||!v3||i.version!==v3.version)return;var openStarted=Date.now(),copy=Object.assign({},i,{resumeAt:i.position});if(i.direct&&i.kind==='episode'){var key=resumeKey(i),previous=pendingEpisodeResume;if(key&&previous&&previous.key===key&&previous.serial===playSerial&&previous.token===token&&previous.profile===profileId&&previous.device===profileDevice&&previous.version===v3.version)return;var serial=++playSerial,deviceToken=token,version=v3.version,profile=profileId,device=profileDevice,opening={key:key,serial:serial,token:deviceToken,profile:profile,device:device,version:version};pendingEpisodeResume=opening;function clearOpening(){if(pendingEpisodeResume===opening)pendingEpisodeResume=null}function valid(){return active&&v3&&v3.version===version&&serial===playSerial&&token===deviceToken&&profileId===profile&&profileDevice===device}function request(action,args){if(!valid())return Promise.reject(Error('Reprodução alterada'));return boundedCheck('xtream/'+action,Object.assign({token:deviceToken,version:version},args),30000)}request('resolve',{kind:'series',category:i.category,id:i.series_id}).then(function(d){if(!valid())return null;return request('episodes',{item_token:d.token})}).then(function(rows){if(!rows||!valid())return;var ep=rows.find(function(e){return String(e.id)===String(i.id)});if(!ep)throw Error('Episódio indisponível nesta lista.');clearOpening();play(Object.assign(copy,ep,{direct:true,category:i.category,version:i.version,seriesName:i.seriesName}),openStarted)}).catch(function(e){clearOpening();if(valid()){details(copy);detailPlaybackStatus(playbackOpenMessage(e));$('detailPlay').focus()}});return}play(copy,openStarted)}
function historyReturnTarget(target,item){return !!(target&&item&&target.isConnected&&target.classList&&(target.classList.contains('continueTile')||target.classList.contains('recentHistoryTile'))&&target.dataset.personalKey&&target.dataset.personalKey===resumeKey(item))}
// Recover authorized artwork only as needed, using the shared bounded cover queue.
function bindRecentCover(item,button,art,valid,eager){
 var requested=false,painting=false,ready=false,fetched=null,tried=Object.create(null);
 var stub=art.querySelector('.wvCoverPlaceholder');
 function reveal(show){if(stub)stub.hidden=!show}
 function usable(){return valid()&&button.isConnected&&art.isConnected}
 function paint(){
  if(painting||ready)return true;
  var candidate=homePosterOptions(item,fetched).find(function(row){return !tried[row.url]});
  if(!candidate)return false;
  tried[candidate.url]=true;painting=true;reveal(false);
  var img=coverImage(candidate.url,eager,eager&&art.classList.contains('continueArt'));
  img.onload=function(){
   painting=false;ready=!!img.naturalWidth;
   if(ready&&usable()&&candidate.publicUrl&&(fetched||item.poster&&homeArtStorageUrl(item.poster)!==candidate.publicUrl))homeBackfillArtwork(item,candidate.publicUrl,fetched||{})
  };
  img.onerror=function(){
   painting=false;img.remove();
   if(!usable())return;
   if(!paint()){reveal(true);load()}
  };
  art.insertBefore(img,art.firstChild);return true
 }
 function load(){
  if(!usable()||paint()||requested)return;
  requested=true;
  homeCoverRequest(item,usable).then(function(row){if(row&&usable()){fetched=row;paint()}}).catch(function(){});
 }
 button.addEventListener('focus',load);button.addEventListener('pointerenter',load);
 paint();
 var view=wvHomeView;
 if(!ready&&homeView()&&view&&view.artWatch){
  // Appending through a fragment is still synchronous. Validate on the next frame/revalidation.
  if(view.artWatch.length<36)view.artWatch.push({alive:usable,paint:paint})
 }
 if(eager)Promise.resolve().then(load)
}
function recentScreen(returnKey){if(heroTimer){clearInterval(heroTimer);heroTimer=null}++requestSerial;var c=$('content');c.textContent='';c.appendChild(el('h1','','Vistos por último'));c.appendChild(el('p','caption','Perfil: '+currentProfile().name+' · Lista atual'));var d=readRecent(),checkpoints=readResume(),merged=Object.assign({},d);Object.keys(checkpoints).forEach(function(k){var i=checkpoints[k];if(v3&&i&&i.version===v3.version&&i.duration>0&&i.position>0&&i.position<i.duration)merged[k]=i});var rows=Object.keys(merged).map(function(k){return merged[k]}).filter(function(i){return v3&&i&&i.version===v3.version}).sort(function(a,b){return b.updated-a.updated});if(!rows.length)c.appendChild(el('p','caption','Nenhum conteúdo visto nesta versão da lista.'));var grid=el('div','grid'),serial=requestSerial,profile=profileId,device=profileDevice,sourceToken=token,version=v3&&v3.version,returned=null;function valid(){return active&&!playing&&current==='recent'&&requestSerial===serial&&profileId===profile&&profileDevice===device&&token===sourceToken&&v3&&v3.version===version}rows.forEach(function(i,index){var key=resumeKey(i),b=btn('',function(){if(valid()&&b.isConnected)resumeItem(Object.assign({},i,{position:i.completed?0:i.position}))},'tile recentHistoryTile');b.dataset.personalKey=key;if(returnKey&&key===returnKey)returned=b;var art=el('div','poster'),stub=el('span','wvCoverPlaceholder',homeTitle(i.seriesName||i.name));art.appendChild(stub);b.appendChild(art);bindRecentCover(i,b,art,valid,index<12);b.appendChild(el('strong','name',i.seriesName||i.name));b.appendChild(el('small','caption',(i.kind==='episode'?'T'+i.season+' E'+i.episode+' · ':'')+(i.completed?'Concluído':Math.floor(i.position/60)+' min')));grid.appendChild(b)});c.appendChild(grid);if(returnKey&&valid()){if(usableFocus(returned))remoteFocus(returned);else if(usableFocus(grid.firstElementChild))remoteFocus(grid.firstElementChild);else focusFirst($('catalog'))}if(rows.length)c.appendChild(btn('Limpar vistos por último',function(){settingsModal('Limpar vistos por último',function(body){body.appendChild(el('p','','Apagar os vistos por último da lista atual deste perfil? Continuar assistindo e favoritos serão preservados.'));body.appendChild(btn('Confirmar limpeza',function(){var all=readRecent();Object.keys(all).forEach(function(k){if(v3&&all[k].version===v3.version)delete all[k]});if(!writeRecent(all)){body.appendChild(el('p','','Não foi possível salvar.'));return}closeSettings();recentScreen()},'primary'))})}))}
var homeCoverActive=0,homeCoverQueue=[],homeCoverScope=null;
function homeCoverCancel(){if(homeCoverScope&&homeCoverScope.controller)homeCoverScope.controller.abort();homeCoverScope=null;homeCoverQueue.splice(0).forEach(function(task){task.finish(null)})}
function homeCoverFetch(path,data,signal){return boundedCheck(path,data,8000,signal)}
function pumpHomeCovers(){while(homeCoverActive<2&&homeCoverQueue.length){var task=homeCoverQueue.shift();if(!task.valid()){task.finish(null);continue}homeCoverActive++;(function(job){Promise.resolve().then(function(){return job.valid()?job.load():null}).then(job.finish,function(){job.finish(null)}).then(function(){homeCoverActive--;pumpHomeCovers()},function(){homeCoverActive--;pumpHomeCovers()})})(task)}}
function homeCoverRequest(i,valid){var version=v3.version,serial=requestSerial,profile=profileId,device=profileDevice,sourceToken=token;function scopeValid(){return active&&!playing&&v3&&v3.version===version&&requestSerial===serial&&profileId===profile&&profileDevice===device&&token===sourceToken}if(!homeCoverScope||!homeCoverScope.valid()){homeCoverCancel();homeCoverScope={valid:scopeValid,requests:Object.create(null),controller:typeof AbortController==='function'?new AbortController():null}}var kind=i.kind==='episode'?'series':i.kind,id=i.kind==='episode'?i.series_id:i.id,key=i.direct?[kind,i.category,id].join('|'):'m|'+i.seq,cache=homeCoverScope.requests,signal=homeCoverScope.controller&&homeCoverScope.controller.signal;if(!scopeValid()||!valid())return Promise.resolve(null);if(!cache[key]){cache[key]=new Promise(function(resolve){homeCoverQueue.push({valid:scopeValid,finish:resolve,load:function(){return i.direct?homeCoverFetch('xtream/resolve',{token:sourceToken,version:version,kind:kind,category:i.category,id:id,artwork:true},signal):homeCoverFetch('catalog/page',{token:sourceToken,version:version,after:i.seq-1,limit:1},signal).then(function(d){return d.items.find(function(row){return row.seq===i.seq})||null})}});pumpHomeCovers()})}return cache[key]}
// Replace only the history rail and restore its exact logical focus after playback.
function refreshReturnedHistory(content,target){
 var old=content.querySelector('.continueSection'),hero=content.querySelector('.homeHero');
 if(!hero)return false;
 var inHistory=!!(old&&old.contains(target)),key=inHistory?target.dataset.personalKey:'',top=target.getBoundingClientRect().top,previousRail=old&&old.querySelector('.continueRail'),left=previousRail?previousRail.scrollLeft:0;
 var fragment=document.createDocumentFragment();continueRow(fragment);if(old)old.remove();hero.parentNode.insertBefore(fragment,hero.nextSibling);
 if(inHistory){
  var rail=content.querySelector('.continueRail'),cards=rail?rail.querySelectorAll('.continueTile'):[],replacement=Array.prototype.find.call(cards,function(card){return card.dataset.personalKey===key});
  target=replacement||cards[0]||hero.querySelector('.heroActions button');
  if(rail)rail.scrollLeft=left;
 }
 if(!usableFocus(target))return false;
 try{target.focus({preventScroll:true})}catch(e){target.focus()}
 window.scrollBy(0,target.getBoundingClientRect().top-top);
 if(inHistory)remoteFocus(target);
 return true;
}
function homeHistoryIdentity(i){return i?(i.kind==='episode'?'series':i.kind)+'|'+homeTitle(i.seriesName||i.name).normalize('NFC').toLowerCase()+'|'+(i.kind==='movie'?homeYear(i.year||i.releaseDate||i.releasedate):''):''}
function removeWatchingTitle(item,key,version){var oldR=readResume(),oldH=readRecent(),a=Object.assign({},oldR),b=Object.assign({},oldH),identity=homeHistoryIdentity(item);[a,b].forEach(function(store){Object.keys(store).forEach(function(k){var i=store[k];if(i&&i.version===version&&(k===key||homeHistoryIdentity(i)===identity))delete store[k]})});if(!writeResume(a))return false;if(!writeRecent(b)){writeResume(oldR);return false}return true}
function continueRow(parent){if(!v3)return;var version=v3.version,serial=requestSerial,profile=profileId,device=profileDevice,sourceToken=token,d=readResume(),recent=readRecent(),keys=Object.keys(recent),records=[];Object.keys(d).forEach(function(k){if(keys.indexOf(k)<0)keys.push(k)});keys.forEach(function(k){var checkpoint=d[k],history=recent[k],resumable=!!(checkpoint&&checkpoint.version===version&&checkpoint.duration>0&&checkpoint.position>0&&checkpoint.position<checkpoint.duration),item=resumable?checkpoint:history;if(homeView()&&(!resumable||!item||(item.kind!=='movie'&&item.kind!=='episode'&&item.kind!=='series')))return;if(item&&item.version===version)records.push({key:k,item:item,resumable:resumable,history:history&&history.version===version?history:null})});records.sort(function(a,b){return b.item.updated-a.item.updated});if(homeView()){var watching=new Set();records=records.filter(function(r){var k=homeHistoryIdentity(r.item);if(watching.has(k))return false;watching.add(k);return true})}if(!records.length)return;
var section=el('section','section continueSection'),head=el('div','sectionHead');section.dataset.personal='recent';head.appendChild(el('h2','',homeView()?'Continue assistindo':'Visto por último / Continuar assistindo'));head.appendChild(btn('Ver todos →',function(){go('recent')},'seeAll'));section.appendChild(head);var rail=el('div','continueRail');section.appendChild(rail);parent.appendChild(section);
records.slice(0,12).forEach(function(r,index){var i=r.item,card=el('div','continueCard'),b=btn('',function(){resumeItem(Object.assign({},i,{position:i.completed?0:i.position}))},'continueTile'),art=el('div','continueArt');art.appendChild(el('span',homeView()?'wvCoverPlaceholder':'continuePlay',homeView()?homeTitle(i.seriesName||i.name):'▶'));var track=el('div','continueTrack'),bar=el('div','continueFill');bar.style.width=(i.completed?100:Math.max(0,Math.min(100,100*i.position/(i.duration||1))))+'%';track.appendChild(bar);art.appendChild(track);b.appendChild(art);b.appendChild(el('strong','continueName',homeView()?homeTitle(i.seriesName||i.name):i.seriesName||i.name));var remain=Math.ceil((i.duration-i.position)/60),label=i.kind==='episode'?'T'+i.season+' · E'+i.episode+' · ':'';var caption=el('small','caption',label+(i.completed?'Concluído':r.resumable?'Faltam '+remain+' min':'Parou em '+Math.floor((i.position||0)/60)+' min'));b.appendChild(caption);b.dataset.personalKey=r.key;b.dataset.itemKey=itemKey(i);card.appendChild(b);if(r.resumable){var remove=btn('×',function(){if(!coversCurrent()||!card.isConnected)return;if(!removeWatchingTitle(i,r.key,version))return;var sibling=card.nextElementSibling||card.previousElementSibling,cardTrack=card.parentNode;card.remove();if(!cardTrack.children.length){var container=section.parentNode;section.remove();var first=container&&container.querySelector('.heroActions button');if(usableFocus(first))remoteFocus(first)}else if(sibling)remoteFocus(sibling.querySelector('.continueTile'))},'resumeRemove');remove.setAttribute('aria-label','Remover '+i.name+' de Continue assistindo');card.appendChild(remove)}rail.appendChild(card);
bindRecentCover(i,b,art,coversCurrent,index<8||!homeView())
});
function coversCurrent(){return active&&!playing&&v3&&v3.version===version&&requestSerial===serial&&profileId===profile&&profileDevice===device&&token===sourceToken&&section.isConnected}
}
function homePersonalRows(parent,onlyFavorites){
if(!v3)return;var version=v3.version,profile=profileId,device=profileDevice,serial=requestSerial,sourceToken=token;
function valid(){return active&&v3&&v3.version===version&&profileId===profile&&profileDevice===device&&requestSerial===serial&&token===sourceToken}
var recent=readRecent(),rows=Object.keys(recent).map(function(k){return recent[k]}).filter(function(i){return i&&i.version===version}).sort(function(a,b){return b.updated-a.updated});
var favorites=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.version===version&&(homeView()?['movie','series']:['movie','series','live']).indexOf(i.kind)>=0});
var queue=[],previous=onlyFavorites?parent.querySelector('[data-personal=fav]'):null,anchor=null,returnFromFavorite=!!(previous&&detailReturn&&previous.contains(detailReturn));if(onlyFavorites){var preceding=parent.querySelector('.homeRecommendations')||parent.querySelector('.homeRankings')||parent.querySelector('.continueSection')||parent.querySelector('.hero');anchor=previous?previous.nextSibling:preceding?preceding.nextSibling:parent.firstChild;if(previous)previous.remove()}
function hydrate(i,art,eager){bindRecentCover(i,art.parentNode,art,valid,eager)}
function section(title,route,data,isRecent){if(!data.length)return;var s=el('section','section homePersonalSection'),head=el('div','sectionHead'),rail=el('div','rail personalPosterRail');s.dataset.personal=route;head.appendChild(el('h2','',title));head.appendChild(btn('Ver todos →',function(){go(route)},'seeAll'));s.appendChild(head);if(!data.length)s.appendChild(el('p','caption',isRecent?'Os conteúdos assistidos aparecerão aqui.':'Seus favoritos aparecerão aqui.'));else s.appendChild(rail);data.slice(0,8).forEach(function(i,index){var b=btn('',function(){if(!valid())return;if(isRecent)resumeItem(Object.assign({},i,{position:i.completed?0:i.position}));else details(i)},'tile personalPoster'),art=el('div','poster'+(i.kind==='live'?' live':''),homeView()?undefined:i.kind==='live'?'▣':'▶');if(homeView())art.appendChild(el('span','wvCoverPlaceholder',i.kind==='series'?'Série':'Filme'));b.appendChild(art);b.appendChild(el('strong','name',homeView()?homeTitle(i.seriesName||i.name):i.seriesName||i.name));if(isRecent){var episode=i.kind==='episode'?(i.season!=null&&i.episode!=null?'T'+i.season+' · E'+i.episode+' · ':'Episódio · '):'',label=i.completed?'Concluído':'Parou em '+Math.floor(Math.max(0,Number(i.position)||0)/60)+' min';b.appendChild(el('small','personalMeta',episode+label));if(Number(i.duration)>0){var track=el('div','personalProgress'),bar=el('span');bar.style.width=(i.completed?100:Math.min(100,Math.max(0,100*Number(i.position)/Number(i.duration))))+'%';track.appendChild(bar);art.appendChild(track)}}else b.appendChild(el('small','personalMeta',i.kind==='series'?'Série':i.kind==='live'?'Ao vivo':'Filme'));b.dataset.personalKey=itemKey(i);rail.appendChild(b);queue.push(function(){hydrate(i,art,index<8)})});if(onlyFavorites)parent.insertBefore(s,anchor);else parent.appendChild(s)}
section('Meus favoritos','fav',homeView()?homeUnique(favorites):favorites,false);if(returnFromFavorite){var candidates=parent.querySelectorAll('[data-personal=fav] .personalPoster'),key=detailReturn.dataset.personalKey;detailReturn=Array.prototype.find.call(candidates,function(b){return b.dataset.personalKey===key})||candidates[0]||parent.querySelector('.heroActions button')}
queue.forEach(function(load){load()});
}
/* BEGIN LIVE BUFFER */
var liveBufferProfiles={rapido:{id:'rapido',label:'Rápido',maxBufferLength:10,maxMaxBufferLength:20,backBufferLength:8,timeoutMs:6000,stashInitialSize:64*1024,liveBufferLatencyChasing:true,stallMs:2500},equilibrado:{id:'equilibrado',label:'Equilibrado',maxBufferLength:20,maxMaxBufferLength:35,backBufferLength:12,timeoutMs:8000,stashInitialSize:192*1024,liveBufferLatencyChasing:true,stallMs:3200},estavel:{id:'estavel',label:'Estável',maxBufferLength:35,maxMaxBufferLength:60,backBufferLength:15,timeoutMs:12000,stashInitialSize:384*1024,liveBufferLatencyChasing:false,stallMs:4500}};
var liveBufferKey='whovision_buffer_config',liveBufferConfig={mode:'auto',manualProfile:'rapido'},liveBufferAuto='equilibrado',liveBufferAt=0,liveBufferFaults=[],liveBufferSamples=[],liveBufferLastProbe=null,liveBufferProbeJob=null;
function liveBufferValid(c){return {mode:c&&c.mode==='manual'?'manual':'auto',manualProfile:c&&Object.prototype.hasOwnProperty.call(liveBufferProfiles,c.manualProfile)?c.manualProfile:'rapido'}}
try{liveBufferConfig=liveBufferValid(JSON.parse(localStorage.getItem(liveBufferKey)||'null'))}catch(e){}
function liveBufferSet(mode,profile){liveBufferConfig=liveBufferValid({mode:mode,manualProfile:profile});try{localStorage.setItem(liveBufferKey,JSON.stringify(liveBufferConfig))}catch(e){}}
function liveBufferDecide(mbps,rtt,count,kind){if(count>=2||rtt>=300||mbps>0&&mbps<6||/^(slow-2g|2g)$/.test(kind||''))return 'estavel';if(mbps>=15&&rtt>0&&rtt<150&&count===0)return 'rapido';return 'equilibrado'}
function liveBufferEvaluate(){
 var now=Date.now(),n=(typeof navigator!=='undefined'&&navigator.connection)||{},p=liveBufferLastProbe&&now-liveBufferLastProbe.at<300000?liveBufferLastProbe:null;
 liveBufferSamples=liveBufferSamples.filter(function(s){return now-s.at<45000});liveBufferFaults=liveBufferFaults.filter(function(at){return now-at<60000});
 var rates=liveBufferSamples.map(function(s){return s.mbps}).sort(function(a,b){return a-b}),m=rates.length>=3?rates[Math.floor((rates.length-1)/2)]:p&&p.mbps||Number(n.downlink)||0,rtt=p&&p.rtt||Number(n.rtt)||0,count=liveBufferFaults.length;
 var want=liveBufferDecide(m,rtt,count,p||rates.length>=3?'':n.effectiveType);
 if(want!==liveBufferAuto&&(!liveBufferAt||now-liveBufferAt>=18000||count>=2&&want==='estavel')){
  liveBufferAuto=want;if(p||rates.length>=3||count>=2)liveBufferAt=now
 }
 return m
}
function liveBufferProfile(){liveBufferEvaluate();return liveBufferProfiles[liveBufferConfig.mode==='manual'?liveBufferConfig.manualProfile:liveBufferAuto]}
function liveBufferMediaSample(mbps){if(!isFinite(mbps)||mbps<=0||mbps>1000)return;liveBufferSamples.push({mbps:mbps,at:Date.now()});if(liveBufferSamples.length>12)liveBufferSamples.shift();liveBufferEvaluate()}
function liveBufferFault(){liveBufferFaults.push(Date.now());if(liveBufferFaults.length>32)liveBufferFaults.shift();liveBufferEvaluate()}
function liveBufferProbe(){
 if(liveBufferProbeJob)return liveBufferProbeJob;
 if(!token||!active)return Promise.resolve(false);
 var probeToken=token,a=typeof AbortController==='function'?new AbortController():null,clock=typeof performance==='object'&&performance.now?function(){return performance.now()}:Date.now;
 var started=clock(),q=a?setTimeout(function(){a.abort()},4500):null,opts={cache:'no-store',credentials:'same-origin',headers:{Authorization:'Bearer '+probeToken}};
 if(a)opts.signal=a.signal;
 liveBufferProbeJob=fetch('/api/device/network-probe',opts).then(function(r){
  if(!r.ok)throw Error('probe');var headers=clock();
  return r.arrayBuffer().then(function(bytes){
   if(bytes.byteLength!==96*1024||token!==probeToken)throw Error('probe');
   liveBufferLastProbe={rtt:Math.max(headers-started,1),mbps:bytes.byteLength*8/Math.max(clock()-started,1)/1000,at:Date.now()};liveBufferEvaluate();return true
  })
 }).catch(function(){return false}).then(function(ok){if(q)clearTimeout(q);liveBufferProbeJob=null;return ok});
 return liveBufferProbeJob
}
function liveBufferHlsOptions(p){var policy={default:{maxTimeToFirstByteMs:p.timeoutMs,maxLoadTimeMs:p.timeoutMs,timeoutRetry:null,errorRetry:null}};return {lowLatencyMode:false,startFragPrefetch:true,maxBufferLength:p.maxBufferLength,maxMaxBufferLength:p.maxMaxBufferLength,backBufferLength:p.backBufferLength,manifestLoadPolicy:policy,playlistLoadPolicy:policy,fragLoadPolicy:policy}}
function liveBufferTsOptions(p){return {enableStashBuffer:true,stashInitialSize:p.stashInitialSize,autoCleanupSourceBuffer:true,liveBufferLatencyChasing:p.liveBufferLatencyChasing,liveBufferLatencyMaxLatency:p.id==='rapido'?4:7,liveBufferLatencyMinRemain:p.id==='rapido'?1:2}}
/* END LIVE BUFFER */
function liveBufferSettings(){
 settingsModal('Modo de buffer',function(c){
  var status=el('p','caption',''),modeRow=el('div','playerbar'),manualRow=el('div','playerbar'),modes={},profiles={},busy=false,probeFailed=false;
  c.appendChild(status);status.id='wvLiveBufferStatus';status.setAttribute('role','status');c.appendChild(modeRow);c.appendChild(manualRow);
  function paint(){
   var mbps=liveBufferEvaluate(),auto=liveBufferConfig.mode==='auto',recommend=liveBufferProfiles[liveBufferAuto],selected=liveBufferProfile();
   var activeId=lastMedia&&lastMedia.live&&liveBufferProfiles[lastMedia.mode]&&$('video').readyState>=2?lastMedia.mode:null;
   status.textContent=(auto?'Automático · Perfil para sua conexão: ':'Manual · Perfil selecionado: ')+selected.label+
    (mbps>0&&auto?' ('+Math.round(mbps)+' Mbps estimados)':'')+(activeId&&activeId!==selected.id?' · Ativo no canal: '+liveBufferProfiles[activeId].label:'')+
    ' · Aplicado na próxima abertura ou reconexão.'+(busy?' Medindo conexão…':probeFailed?' Medição indisponível no momento.':'');
   manualRow.classList.toggle('hidden',auto);
   Object.keys(modes).forEach(function(k){modes[k].setAttribute('aria-pressed',String(k===liveBufferConfig.mode));modes[k].classList.toggle('primary',k===liveBufferConfig.mode)});
   Object.keys(profiles).forEach(function(k){
    var active=k===liveBufferConfig.manualProfile;
    profiles[k].setAttribute('aria-pressed',String(active));profiles[k].classList.toggle('primary',active);
    profiles[k].textContent=liveBufferProfiles[k].label+(k===recommend.id?' · Recomendado':'')
   })
  }
  [['auto','Automático (Recomendado)'],['manual','Manual']].forEach(function(pair){var b=btn(pair[1],function(){liveBufferSet(pair[0],liveBufferConfig.manualProfile);paint()});modes[pair[0]]=b;modeRow.appendChild(b)});
  Object.keys(liveBufferProfiles).forEach(function(k){var b=btn('',function(){liveBufferSet('manual',k);paint()});b.dataset.bufferProfile=k;profiles[k]=b;manualRow.appendChild(b)});
  c.appendChild(btn('Reavaliar conexão',function(){if(busy)return;busy=true;probeFailed=false;paint();liveBufferProbe().then(function(ok){busy=false;probeFailed=!ok;if(status.isConnected)paint()})}));
  paint()
 })
}
var mediaLoads={};
function loadMediaLibrary(name){if(mediaLoads[name])return mediaLoads[name];var script,timer,resolveLoad,rejectLoad,done=false;var promise=new Promise(function(resolve,reject){resolveLoad=resolve;rejectLoad=reject});mediaLoads[name]=promise;function finish(ok){if(done)return;done=true;clearTimeout(timer);if(script){script.onload=null;script.onerror=null}if(ok){resolveLoad();return}delete mediaLoads[name];if(script&&script.parentNode)script.parentNode.removeChild(script);rejectLoad(Error('Motor de reprodução indisponível.'))}try{script=el('script');script.src='/media/'+name+'.min.js';script.onload=function(){finish(true)};script.onerror=function(){finish(false)};timer=setTimeout(function(){finish(false)},15000);document.head.appendChild(script)}catch(e){finish(false)}return promise}
function warmMediaEngine(i){if(!cinemaOnly||!i)return;var hint=String(i.media_format||'').toLowerCase(),v=$('video'),name='';if(hint==='m3u8'&&(!v.canPlayType('application/vnd.apple.mpegurl')||typeof MediaSource!=='undefined'))name='hls';else if(hint==='ts'&&i.kind==='live')name='mpegts';if(name)loadMediaLibrary(name).catch(function(){})}
function mediaLoading(title,full){var panel=el('div','wvMediaLoading'+(full?' wvFullLoading':''));panel.setAttribute('role','status');panel.setAttribute('aria-live','polite');var brand=el('div','wvLoadingBrand','Who');brand.appendChild(el('span','','Vision'));panel.appendChild(brand);var spinner=el('div','wvLoadingSpinner');spinner.setAttribute('aria-hidden','true');panel.appendChild(spinner);panel.appendChild(el('div','wvLoadingTitle',title||'WhoVision'));panel.appendChild(el('div','wvLoadingStatus','Conectando transmissão…'));return panel}
function mediaLoadingState(v,state,message){var panel=v._wvLoading;if(!panel)return;var parent=panel.parentNode;if(!parent)return;panel.hidden=state==='ready';parent.classList.toggle('wvOpening',state!=='ready');panel.classList.toggle('wvFailed',state==='failed');panel.querySelector('.wvLoadingStatus').textContent=message||'Conectando transmissão…'}
function beginFullLoading(v,title){if(!cinemaOnly)return;var parent=v.parentNode;if(!parent)return;if(!v._wvLoading){v._wvLoading=mediaLoading(title,true);parent.insertBefore(v._wvLoading,v.nextSibling)}v._wvLoading.querySelector('.wvLoadingTitle').textContent=title||'WhoVision';mediaLoadingState(v,'opening')}
function bufferProfile(mode,isLive){var modes={fast:{vod:8,live:6,max:15,mb:12,back:6,stash:false,stashKB:256,cleanupMax:12,cleanupMin:6},normal:{vod:18,live:12,max:30,mb:20,back:10,stash:false,stashKB:384,cleanupMax:20,cleanupMin:10},stable:{vod:30,live:20,max:45,mb:32,back:15,stash:true,stashKB:768,cleanupMax:30,cleanupMin:15}};var p=modes[mode]||modes.normal;return {target:isLive?p.live:p.vod,max:p.max,bytes:p.mb*1024*1024,back:p.back,stash:p.stash,stashBytes:p.stashKB*1024,cleanupMax:p.cleanupMax,cleanupMin:p.cleanupMin}}
function tvRelayTicket(url){try{var u=new URL(url),m=/^\/api\/device\/tv-media\/([A-Za-z0-9_-]{43})\//.exec(u.pathname);return m&&u.origin===location.origin?m[1]:null}catch(e){return null}}
function releaseTvRelay(grant){if(grant)return fetch('/api/device/tv-media/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(grant),keepalive:true}).catch(function(){})}
function detachMedia(v,nextUrl){var released;if(v._wvTvRelay&&v._wvTvRelay.ticket!==tvRelayTicket(nextUrl)){released=releaseTvRelay(v._wvTvRelay);v._wvTvRelay=null}if(v._wvResumePending)clearTimeout(v._wvResumePending.timer);v._wvResumePending=null;v._wvResumeFailure=null;if(v._wvBufferCleanup){v._wvBufferCleanup();v._wvBufferCleanup=null}v._wvMediaEpoch=(v._wvMediaEpoch||0)+1;clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;if(v._wvError){v.removeEventListener('error',v._wvError);v._wvError=null}if(v._wvOpened){v.removeEventListener('playing',v._wvOpened);v._wvOpened=null}if(v._wvPreviewFrame){v.removeEventListener('loadeddata',v._wvPreviewFrame);v.removeEventListener('canplay',v._wvPreviewFrame);v._wvPreviewFrame=null}v.onwaiting=null;var engine=v._wvMediaEngine;v._wvMediaEngine=null;if(engine){try{engine.destroy()}catch(e){}}v.pause();if('srcObject' in v)v.srcObject=null;v.removeAttribute('src');v.load();return released}
function legacyFireStick(ua){return /\bAFTM\b/i.test(String(ua||''))}
function vodDecodeMessage(code,isLive,ua){if(!isLive&&(code===3||code===4)&&legacyFireStick(ua))return 'Este Fire TV Stick de 2014 suporta até Full HD. Selecione no catálogo uma versão compatível H.264/SDR (até 1080p) quando disponível. 4K HDR e Dolby Vision não são suportados por este modelo.';return 'Não foi possível reproduzir a transmissão. Verifique a conexão ou o formato.'}
function hlsVodQuality(prefs,isLive,ua,highRange){var uhd=!isLive&&prefs.quality==='uhd'&&!legacyFireStick(ua),config={capLevelToPlayerSize:!uhd};if(uhd&&highRange)config.videoPreference={preferHDR:true};return config}
function screenHighDynamicRange(){try{return typeof matchMedia==='function'&&matchMedia('(dynamic-range: high)').matches}catch(e){return false}}
function attachMedia(v,url,isLive,onMessage,onFailure,forceLibrary,opening){detachMedia(v,url);var tvTicket=tvRelayTicket(url);if(tvTicket)v._wvTvRelay={ticket:tvTicket,token:token};var epoch=v._wvMediaEpoch,prefs=preferences(),started=Date.now(),profile=bufferProfile(prefs.buffer,isLive),effective=opening&&opening.liveProfile,metric={format:'HTML5',waits:0,mode:effective?effective.id:prefs.buffer,live:!!isLive,bufferAhead:null,maxBufferAhead:null,stallMs:0};if(!isLive&&opening&&opening.audit){metric.retryCount=opening.audit.count;metric.retryCause=opening.audit.cause;metric.retryCauses=Array.isArray(opening.audit.recent)?opening.audit.recent.slice(-5):[]}if(v!==livePreview)lastMedia=metric;v._wvMetric=metric;v.classList.toggle('wv-live-cover',!!isLive&&prefs.fit==='cover');v._wvOpened=function(){v._wvOpened=null;clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;if(v._wvMediaEpoch===epoch&&!failed){mediaLoadingState(v,'ready');metric.failure=null;metric.openMs=Date.now()-started;sampleResolution();if(prefs.timing)onMessage('Abertura: '+(metric.openMs/1000).toFixed(2)+' s')}};v.addEventListener('playing',v._wvOpened,{once:true});if(v===livePreview){v._wvPreviewFrame=function(){if(valid()&&!failed&&v.readyState>=2&&v.videoWidth>0&&v.videoHeight>0)mediaLoadingState(v,'ready')};v.addEventListener('loadeddata',v._wvPreviewFrame);v.addEventListener('canplay',v._wvPreviewFrame)}var waitingSince=null,stallTimer=null,stallPosition=0,mediaRecoveryTimer=null,mediaRecovered=false,frameRequest=null;if(!isLive&&typeof v.requestVideoFrameCallback==='function'){try{frameRequest=v.requestVideoFrameCallback(function(){frameRequest=null;if(valid()&&!failed){var now=Date.now();metric.firstFrameMs=Math.max(0,now-started);if(opening&&Number.isFinite(opening.started))metric.actionFirstFrameMs=Math.max(metric.firstFrameMs,now-opening.started)}})}catch(e){}}function clearMediaRecovery(){clearTimeout(mediaRecoveryTimer);mediaRecoveryTimer=null}function sampleResolution(){if(!valid()||failed)return;var w=Number(v.videoWidth),h=Number(v.videoHeight);if(!Number.isFinite(w)||!Number.isFinite(h)||w<=0||h<=0)return;if(!metric.initialWidth){metric.initialWidth=w;metric.initialHeight=h}metric.width=w;metric.height=h}function sampleBuffer(){if(!valid())return;try{var t=v.currentTime,r=v.buffered,ahead=0;for(var n=0;n<r.length;n++){if(r.start(n)<=t&&r.end(n)>=t){ahead=Math.max(0,r.end(n)-t);break}}metric.bufferAhead=ahead;metric.maxBufferAhead=Math.max(metric.maxBufferAhead||0,ahead)}catch(e){}}function finishWaiting(){clearTimeout(stallTimer);stallTimer=null;if(waitingSince!==null){metric.stallMs+=Math.max(0,Date.now()-waitingSince);waitingSince=null}}function resumed(){clearMediaRecovery();finishWaiting();sampleBuffer();if(!isLive)sampleResolution()}v.onwaiting=function(){if(valid()&&!failed&&!v.paused&&!v.ended&&!v.seeking){metric.waits++;if(!(opening&&opening.managedLive)&&metric.openMs!==undefined&&waitingSince===null){waitingSince=Date.now();stallPosition=Number(v.currentTime);stallTimer=setTimeout(function(){stallTimer=null;if(!valid()||failed||v.paused||v.ended||v.seeking||v.readyState>=3||Math.abs(Number(v.currentTime)-stallPosition)>0.25){finishWaiting();return}fail('A reprodução ficou sem dados por muito tempo.',true,'STALL')},isLive&&cinemaOnly&&v!==livePreview?7000:20000)}sampleBuffer()}};if(!isLive)v.addEventListener('resize',sampleResolution);v.addEventListener('progress',sampleBuffer);v.addEventListener('playing',resumed);v.addEventListener('pause',finishWaiting);v.addEventListener('seeking',finishWaiting);v.addEventListener('ended',finishWaiting);v._wvBufferCleanup=function(){if(frameRequest!==null&&typeof v.cancelVideoFrameCallback==='function'){try{v.cancelVideoFrameCallback(frameRequest)}catch(e){}frameRequest=null}clearMediaRecovery();finishWaiting();if(!isLive)v.removeEventListener('resize',sampleResolution);v.removeEventListener('progress',sampleBuffer);v.removeEventListener('playing',resumed);v.removeEventListener('pause',finishWaiting);v.removeEventListener('seeking',finishWaiting);v.removeEventListener('ended',finishWaiting)};function valid(){return v._wvMediaEpoch===epoch}function msg(t){if(valid())onMessage(t)}var failed=false;function fail(t,transient,code){if(!valid()||failed)return;if(!(opening&&opening.managedLive)&&tvTicket&&!forceLibrary&&!metric.openMs&&['FORMAT','DECODE','START','TIMEOUT'].indexOf(code)>=0&&(metric.format==='HLS nativo'||metric.format==='TS nativo')){failed=true;attachMedia(v,url,isLive,onMessage,onFailure,true,opening);return}failed=true;clearMediaRecovery();finishWaiting();metric.failure=code||'START';if(!(opening&&opening.managedLive))mediaLoadingState(v,'failed',t);clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;if(!(opening&&opening.managedLive))msg(t);if(onFailure)onFailure(t,!!transient)}if(!isLive)v._wvResumeFailure=function(){if(valid()&&!failed){v.pause();fail('Não foi possível confirmar a posição de retomada.',true,'TIMEOUT')}};v._wvError=function(){var code=v.error&&v.error.code;if(code===1)return;if(!isLive&&code===3){if(v.videoWidth>0)metric.width=v.videoWidth;if(v.videoHeight>0)metric.height=v.videoHeight}fail(vodDecodeMessage(code,isLive,typeof navigator==='undefined'?'':navigator.userAgent),code===2,code===2?'NETWORK':code===3?'DECODE':code===4?'FORMAT':'START')};v.addEventListener('error',v._wvError);v._wvStartupTimer=setTimeout(function(){fail('A transmissão demorou para abrir.',true,'TIMEOUT')},opening&&opening.startupLimit||25000);function start(){if(!valid()||failed)return;var promise=v.play();if(promise&&promise.catch)promise.catch(function(e){if(valid()&&e.name!=='AbortError'){if(e.name==='NotAllowedError'){clearTimeout(v._wvStartupTimer);v._wvStartupTimer=null;metric.failure='AUTOPLAY';mediaLoadingState(v,'ready');msg('Pressione reproduzir para iniciar.')}else fail('Não foi possível iniciar a reprodução.',false)}})}
var parsed;try{parsed=new URL(url);if(!/^https?:$/.test(parsed.protocol))throw Error()}catch(e){fail('Endereço de mídia inválido.',false,'ADDRESS');return}var path=parsed.pathname.toLowerCase(),hls=/\.m3u8$/.test(path),ts=/\.ts$/.test(path);
if(location.protocol==='https:'&&parsed.protocol==='http:'){fail(cinemaOnly?'Não foi possível preparar o transporte seguro desta transmissão.':'Origem HTTP: utilize o player nativo MSX.',false,'HTTP');return}
if(hls&&!forceLibrary&&v.canPlayType('application/vnd.apple.mpegurl')&&!(parsed.origin===location.origin&&path.indexOf('/api/device/hls/')===0&&typeof MediaSource!=='undefined')){metric.format='HLS nativo';v.src=url;start();return}
if(ts&&!forceLibrary&&(!isLive||tvTicket)&&v.canPlayType('video/mp2t')){metric.format='TS nativo';v.src=url;start();return}
if(hls||ts){var name=hls?'hls':'mpegts';metric.format=hls?'HLS.js':'mpegts.js';if(ts&&!isLive)metric.linearOnly=true;loadMediaLibrary(name).then(function(){if(!valid()||failed)return;if(hls){if(!window.Hls||!Hls.isSupported()){if(!tvTicket&&v.canPlayType('application/vnd.apple.mpegurl')){metric.format='HLS nativo';v.src=url;start();return}throw Error('HLS não suportado neste navegador.');}var quality=hlsVodQuality(prefs,isLive,typeof navigator==='undefined'?'':navigator.userAgent,screenHighDynamicRange());var player=new Hls(Object.assign({enableWorker:false,debug:false,lowLatencyMode:!!isLive,startLevel:-1,maxBufferLength:profile.target,maxMaxBufferLength:profile.max,maxBufferSize:profile.bytes,backBufferLength:profile.back},quality,effective?liveBufferHlsOptions(effective):{}));
if(effective&&Hls.Events.FRAG_LOADED)player.on(Hls.Events.FRAG_LOADED,function(_,data){
 var stats=data&&data.stats,t=stats&&stats.loading,bytes=stats&&stats.loaded,ms=t&&t.end-t.start;
 if(valid()&&!failed&&bytes>=32768&&ms>=15){metric.downloadMbps=bytes*8/(ms*1000);metric.downloadAt=Date.now();liveBufferMediaSample(metric.downloadMbps)}
});if(!isLive){metric.quality=quality.capLevelToPlayerSize?'auto':'uhd';if(Hls.Events.LEVEL_SWITCHED)player.on(Hls.Events.LEVEL_SWITCHED,function(_,data){if(!valid()||failed)return;var level=player.levels&&player.levels[data.level],range=level&&level.videoRange;metric.sourceRange=['SDR','PQ','HLG'].indexOf(range)>=0?range:null})}v._wvMediaEngine=player;player.on(Hls.Events.ERROR,function(_,data){if(valid()&&!failed&&data.fatal){if(!(opening&&opening.managedLive)&&data.type===Hls.ErrorTypes.MEDIA_ERROR&&typeof player.recoverMediaError==='function'&&!mediaRecovered){mediaRecovered=true;mediaRecoveryTimer=setTimeout(function(){fail('A recuperação do HLS não foi concluída.',true,'DECODE')},8000);try{player.recoverMediaError();return}catch(e){clearMediaRecovery()}}fail('Não foi possível abrir HLS. Verifique a conexão e o provedor.',data.type===Hls.ErrorTypes.NETWORK_ERROR,data.type===Hls.ErrorTypes.NETWORK_ERROR?'NETWORK':'DECODE');if(v._wvMediaEngine===player){v._wvMediaEngine=null;try{player.destroy()}catch(e){}}}});player.on(Hls.Events.MANIFEST_PARSED,function(){
 if(opening&&opening.hlsChoice){
  var levels=player.levels||[],n=levels.findIndex(function(l){return Number(l.height||0)===opening.hlsChoice.h&&Number(l.bitrate||0)===opening.hlsChoice.rate});
  if(n>=0)player.currentLevel=n
 }
 start()
});player.attachMedia(v);player.loadSource(url)}else{if(!window.mpegts||!mpegts.isSupported()||(isLive&&!mpegts.getFeatureList().mseLivePlayback))throw Error('MPEG-TS não suportado neste navegador.');if(mpegts.LoggingControl)mpegts.LoggingControl.enableAll=false;var player=mpegts.createPlayer({type:'mpegts',isLive:!!isLive,url:url,cors:true,withCredentials:false},Object.assign({enableWorker:false,enableStashBuffer:profile.stash,stashInitialSize:profile.stashBytes,autoCleanupSourceBuffer:true,autoCleanupMaxBackwardDuration:profile.cleanupMax,autoCleanupMinBackwardDuration:profile.cleanupMin},effective?liveBufferTsOptions(effective):{}));v._wvMediaEngine=player;
if(effective&&mpegts.Events.STATISTICS_INFO)player.on(mpegts.Events.STATISTICS_INFO,function(data){
 var speed=Number(data.currentKBps||data.speed)||0;if(valid()&&!failed&&speed>0){metric.downloadMbps=speed*8192/1000000;metric.downloadAt=Date.now();liveBufferMediaSample(metric.downloadMbps)}
});player.on(mpegts.Events.ERROR,function(type){if(valid()){fail('Não foi possível abrir MPEG-TS. Verifique a conexão e o provedor.',type===mpegts.ErrorTypes.NETWORK_ERROR,type===mpegts.ErrorTypes.NETWORK_ERROR?'NETWORK':'DECODE');if(v._wvMediaEngine===player){v._wvMediaEngine=null;try{player.destroy()}catch(e){}}}});player.attachMediaElement(v);player.load();start()}},function(){fail('Falha ao carregar o motor de mídia. Tentando novamente.',true,'ENGINE')}).catch(function(){fail('Motor de mídia indisponível neste navegador.',false,'ENGINE')});return}
v.src=url;start()}
var playbackRetryTimer=null,autoRetryCount=0,retryPosition=0,retryBusy=false;
function clearPlaybackRetry(){clearTimeout(playbackRetryTimer);playbackRetryTimer=null;retryBusy=false;$('playRetry').disabled=false;show('playRetry',false)}
function vodCandidates(primary,alternatives,video){
 var result=[],seen=Object.create(null);function add(url){try{var u=new URL(url);if(!/^https?:$/.test(u.protocol)||seen[url])return;seen[url]=true;result.push(url)}catch(e){}}
 add(primary);(Array.isArray(alternatives)?alternatives.slice(0,2):[]).forEach(function(a){if(!a||typeof a.url!=='string')return;try{var p=new URL(a.url).pathname.toLowerCase();if((a.format==='hls'&&/\.m3u8$/.test(p))||(a.format==='mp4'&&/\.mp4$/.test(p)))add(a.url)}catch(e){}});
 function format(url){var path=new URL(url).pathname.toLowerCase();return /\.m3u8$/.test(path)?'hls':/\.ts$/.test(path)?'ts':/\.mp4$/.test(path)?'mp4':'other'}
 // A format change is not a successful test of the original source.
 // Only retry the same format; never silently substitute HLS or MP4 for TS.
 if(!result.length||result[0]!==primary)return [];
 var originalFormat=format(primary);
 return result.filter(function(url){return format(url)===originalFormat})
}
function startFullMedia(url,forceLibrary,preferredUrl){var v=$('video');if(chosen.kind!=='live'&&!forceLibrary){if(!chosen.vodPrimary)chosen.vodPrimary=url;var candidates=vodCandidates(chosen.vodPrimary,chosen.alternatives,v);if(preferredUrl&&candidates.indexOf(preferredUrl)>=0)candidates=[preferredUrl].concat(candidates.filter(function(x){return x!==preferredUrl}));if(!chosen.vodTried)chosen.vodTried=[];var next=candidates.find(function(x){return chosen.vodTried.indexOf(x)<0});if(next){url=next;chosen.url=next;chosen.vodTried.push(next)}}if(chosen.kind!=='live'){if(forceLibrary)chosen.vodLibraryUrl=url;else if(chosen.vodLibraryUrl===url)forceLibrary=true}resetTransport();show('playRetry',false);show('playBlocked',false);show('playNativeReturn',false);v.classList.remove('hidden');v.controls=!$('play').classList.contains('cinemaMode');beginFullLoading(v,chosen.name);attachMedia(v,url,chosen.kind==='live',function(message){$('playMsg').textContent=message},function(message,transient){if(!playing||!active||!chosen)return;clearCinemaIdle();clearMarathon();var pos=Number(v.currentTime);if(chosen.kind!=='live'&&resumeReady&&!v.seeking&&isFinite(pos)&&pos>=0)retryPosition=pos;saveResume(true);if(chosen.kind!=='live'&&!forceLibrary&&v._wvMetric&&v._wvMetric.format==='HLS nativo'&&['FORMAT','DECODE','START','TIMEOUT'].indexOf(v._wvMetric.failure)>=0){resumeSeek=retryPosition;resumeReady=false;startFullMedia(url,true);return}if(chosen.kind!=='live'&&v._wvMetric&&['HTTP','FORMAT','DECODE','ENGINE','ADDRESS'].indexOf(v._wvMetric.failure)>=0&&vodCandidates(chosen.vodPrimary,chosen.alternatives,v).some(function(x){return chosen.vodTried.indexOf(x)<0})){resumeSeek=retryPosition;resumeReady=false;startFullMedia(url);return}if(v._wvMetric&&v._wvMetric.failure==='HTTP'){v.controls=false;v.classList.add('hidden');mediaLoadingState(v,'ready');show('playBlocked',true);show('playNativeReturn',msxCinema&&!cinemaOnly);$('nativeSelectionHint').hidden=!msxCinema||cinemaOnly;$('playMsg').textContent='';if(msxCinema&&!cinemaOnly)$('playNativeReturn').focus();else $('back').focus();return}if(chosen.kind==='live'&&liveUnifiedFullFallback(chosen))return;
 if(chosen.kind==='live'&&chosen._wvUnifiedAuto){detachMedia(v);mediaLoadingState(v,'ready');$('playMsg').textContent='Nenhuma qualidade abriu. Use Qualidade para tentar novamente.';enterLiveControls();var liveQualityControl=$('wvQualityButton');if(liveQualityControl)liveQualityControl.focus();return}
 if(chosen.kind==='live'&&chosen._wvQualitySwap){detachMedia(v);mediaLoadingState(v,'ready');$('playMsg').textContent='Qualidade indisponível. Selecione outra qualidade.';enterLiveControls();var quality=$('wvQualityButton');if(quality)quality.focus();return}if(chosen.kind==='live'&&cinemaOnly&&(transient||chosen.previewHandoff)&&autoRetryCount<2){chosen.previewHandoff=false;autoRetryCount++;show('playRetry',false);mediaLoadingState(v,'opening','Reconectando transmissão…');$('playMsg').textContent='';clearTimeout(playbackRetryTimer);playbackRetryTimer=setTimeout(function(){playbackRetryTimer=null;retryPlayback()},autoRetryCount===1?0:1000);return}show('playRetry',true);if(chosen.kind==='live'&&chosen.previewHandoff){chosen.previewHandoff=false;if(autoRetryCount<2){autoRetryCount++;$('playMsg').textContent='Reconectando transmissão…';playbackRetryTimer=setTimeout(function(){playbackRetryTimer=null;retryPlayback()},750);return}}if(transient&&autoRetryCount<2){autoRetryCount++;var delay=autoRetryCount*1500;$('playMsg').textContent=message+' Reconectando ('+autoRetryCount+'/2)…';clearTimeout(playbackRetryTimer);playbackRetryTimer=setTimeout(function(){playbackRetryTimer=null;retryPlayback()},delay)}else $('playMsg').textContent=message+' Tente novamente ou volte ao catálogo.'},forceLibrary,{started:chosen._wvOpenStarted,audit:chosen._wvRetryAudit,startupLimit:chosen._wvUnifiedAuto&&(chosen._wvUnifiedVariants||[]).length>1?7500:25000,hlsChoice:liveUnifiedScoped(chosen)?liveUnifiedHlsChoice(chosen):null})}
function retryPlayback(){if(!active||!playing||!chosen||retryBusy)return;clearMarathon();clearTimeout(playbackRetryTimer);playbackRetryTimer=null;retryBusy=true;$('playRetry').disabled=true;var item=chosen,serial=++playSerial,v=$('video'),deviceToken=token,revision=rev,preferredUrl=item.kind!=='live'&&v._wvMetric&&v._wvMetric.openMs!==undefined&&!v._wvMetric.linearOnly?item.url:null;if(item.kind!=='live'){var cause=lastMedia&&lastMedia.failure,known=['NETWORK','TIMEOUT','STALL','DECODE','FORMAT','HTTP','ADDRESS','ENGINE','AUTOPLAY','AUTH','REVISION','SERVICE','START','TS_TRANSPORT'];var previous=item._wvRetryAudit,code=known.indexOf(cause)>=0?cause:'UNKNOWN',recent=previous&&Array.isArray(previous.recent)?previous.recent.filter(function(c){return known.indexOf(c)>=0||c==='UNKNOWN'}).slice(-4):[];item._wvRetryAudit={count:Math.min(9999,((previous&&previous.count)||0)+1),cause:code,recent:recent.concat(code)};item._wvOpenStarted=Date.now();if(lastMedia){lastMedia.retryCount=item._wvRetryAudit.count;lastMedia.retryCause=item._wvRetryAudit.cause;lastMedia.retryCauses=item._wvRetryAudit.recent.slice()}}if(item.kind!=='live'&&resumeReady&&!v.seeking&&!(v.classList&&v.classList.contains&&v.classList.contains('hidden'))&&isFinite(v.currentTime)&&v.currentTime>=0)retryPosition=v.currentTime;saveResume(true);resumeReady=false;if(item.kind==='live'&&cinemaOnly){beginFullLoading(v,item.name);mediaLoadingState(v,'opening','Reconectando transmissão…');show('playRetry',false)}detachMedia(v);$('playMsg').textContent=item.kind==='live'&&cinemaOnly?'':'Verificando licença e reabrindo transmissão…';
 function valid(){return active&&playing&&chosen===item&&serial===playSerial&&token===deviceToken&&rev===revision}
 function requestDirect(action,args){if(!valid())return Promise.reject(Error('Reprodução alterada'));return boundedCheck('xtream/'+action,Object.assign({token:deviceToken,version:revision},args),30000)}
 function directToken(){if(item.kind==='episode'&&item.series_id)return requestDirect('resolve',{kind:'series',category:item.category,id:item.series_id}).then(function(d){return requestDirect('episodes',{item_token:d.token})}).then(function(rows){var ep=rows.find(function(e){return String(e.id)===String(item.id)});if(!ep)throw Error('Episódio indisponível.');return ep.token});if(item.kind==='episode')return Promise.resolve(item.token);return requestDirect('resolve',{kind:item.kind,category:item.category,id:item.id}).then(function(d){return d.token})}
 boundedCheck('status',{token:deviceToken,catalog:false,supports_v3:true,supports_xtream:true},8000).then(function(d){if(!valid())return null;if(d.status!=='active'||d.revision!==revision){stop();lastMedia={};sync(true);return null}if(item.direct)return directToken().then(function(t){if(!valid())return null;return requestDirect('play',{item_token:t,category:item.category,vod_auto:!cinemaOnly&&item.kind!=='live',relay_ts:cinemaOnly&&item.kind!=='live',relay_hls:cinemaOnly})});if(item.seq&&item.version)return boundedCheck('catalog/play',{token:deviceToken,version:item.version,seq:item.seq,relay_ts:cinemaOnly&&item.kind!=='live',relay_hls:cinemaOnly},30000);return {url:item.url}}).then(function(d){if(!d||!valid())return;if(typeof d.url!=='string'||!/^https?:\/\//i.test(d.url))throw Error('Transmissão indisponível');retryBusy=false;$('playRetry').disabled=false;item.url=d.url;item.relayTicket=d.relay_ticket;if(item.kind!=='live'){item.alternatives=d.alternatives;item.vodPrimary=d.url;item.vodTried=[]}if(item.viewTicket&&d.view_ticket)item.viewTicket=d.view_ticket;resumeSeek=item.kind==='live'?0:retryPosition;resumeReady=false;startFullMedia(d.url,undefined,preferredUrl)}).catch(function(e){if(!valid())return;retryBusy=false;lastMedia.failure=e.code===401||e.code===403?'AUTH':e.code===409?'REVISION':'SERVICE';$('playRetry').disabled=false;show('playRetry',true);$('playMsg').textContent='Não foi possível reabrir a transmissão. Tente novamente ou volte ao catálogo.';if(item.kind==='live'&&cinemaOnly)mediaLoadingState(v,'failed','Não foi possível reconectar.');if(e.code===401||e.code===403){sync(true);return}
 // A brief API outage during reconnection is not a license rejection.
 // VOD shares the same two-attempt budget as media recovery.
 if((e.timeout===true||e.name==='TypeError'||[408,500,502,503,504].indexOf(e.code)>=0)&&autoRetryCount<2){
  autoRetryCount++;if(item.kind==='live'&&cinemaOnly){show('playRetry',false);mediaLoadingState(v,'opening','Reconectando transmissão…');$('playMsg').textContent=''}else $('playMsg').textContent='Conexão temporariamente indisponível. Reconectando ('+autoRetryCount+'/2)…';
  clearTimeout(playbackRetryTimer);playbackRetryTimer=setTimeout(function(){playbackRetryTimer=null;if(valid())retryPlayback()},item.kind==='live'&&cinemaOnly?1000:autoRetryCount*1500)
 }})
}
var marathonSession=null,marathonTimer=null;
var cinemaIdleTimer=null,sleepTimer=null,sleepDeadline=0;
function clearCinemaIdle(){clearTimeout(cinemaIdleTimer);cinemaIdleTimer=null;$('play').classList.remove('cinemaIdle')}
function liveControlMode(){return playing&&cinemaOnly&&chosen&&chosen.kind==='live'&&$('play').classList.contains('wvLiveControlMode')}
function cancelLivePendingZap(){if(liveZapTimer){clearTimeout(liveZapTimer);liveZapTimer=null;liveZapPending=null;$('playMsg').textContent=''}}
function enterLiveControls(){clearCinemaIdle();var root=$('play');root.classList.add('wvLiveControlMode','wvLiveOptionsOpen');var group=$('wvLiveOptions');if(group)group.removeAttribute('aria-hidden')}
function liveMenuReturn(panel){var previous=panel._wvReturnFocus;if(previous&&previous!==$('video')&&$('play').contains(previous)&&usableFocus(previous)){enterLiveControls();previous.focus();wakeCinema()}else leaveLiveControls()}
function liveMenuKey(e,targets){var key=normalizedRemoteKey(e),a=document.activeElement,n=targets.indexOf(a);if(key==='Enter'){if(!e.repeat&&n>=0&&a.tagName==='BUTTON')a.click();else if(n<0&&targets.length)targets[0].focus();return true}if(key==='Tab'||/^Arrow(Up|Down|Left|Right)$/.test(key)){var step=key==='ArrowUp'||key==='ArrowLeft'||key==='Tab'&&e.shiftKey?-1:1;if(targets.length){var next=n<0?0:key==='Tab'?(n+step+targets.length)%targets.length:Math.max(0,Math.min(targets.length-1,n+step));targets[next].focus()}return true}return false}
function leaveLiveControls(){var root=$('play'),group=$('wvLiveOptions');root.classList.remove('wvLiveControlMode','wvLiveOptionsOpen');if(group)group.setAttribute('aria-hidden','true');$('video').focus();clearCinemaIdle();root.classList.add('cinemaIdle');return true}
function cinemaCanHide(){var video=$('video');return !$('wvQualityDialog')&&!$('wvLiveChannelDrawer')&&!$('wvEpgFull')&&!$('wvLiveZoom')&&!$('wvLiveDiagnostics')&&$('settingsModal').classList.contains('hidden')&&playing&&preferences().cinema&&!video.paused&&!video.ended&&$('playRetry').classList.contains('hidden')&&$('marathonPanel').classList.contains('hidden')&&!retryBusy}
function wakeCinema(){clearCinemaIdle();if(!cinemaCanHide())return;cinemaIdleTimer=setTimeout(function(){cinemaIdleTimer=null;if(!cinemaCanHide())return;var root=$('play'),video=$('video');if(liveControlMode()){leaveLiveControls();return}if(root.contains(document.activeElement)&&document.activeElement!==video)video.focus();root.classList.add('cinemaIdle')},liveOsdInFull()?5000:4000)}
function updateCinema(){var enabled=playing&&preferences().cinema;$('play').classList.toggle('cinemaMode',enabled);$('video').controls=!enabled&&$('playBlocked').classList.contains('hidden');$('cinemaToggle').setAttribute('aria-pressed',enabled?'true':'false');$('cinemaToggle').textContent=enabled?'Sair do Modo Cinema':'Modo Cinema';$('cinemaToggle').hidden=cinemaOnly;$('cinemaToggle').style.display=cinemaOnly?'none':'';wakeCinema()}
function clearSleep(){clearTimeout(sleepTimer);sleepTimer=null;sleepDeadline=0;$('sleepSelect').value='0'}
function setSleep(minutes){clearSleep();if(!playing||[15,30,60,90].indexOf(minutes)<0)return false;sleepDeadline=Date.now()+minutes*60000;var deadline=sleepDeadline,pid=profileId;$('sleepSelect').value=String(minutes);sleepTimer=setTimeout(function(){if(playing&&profileId===pid&&sleepDeadline===deadline){clearSleep();$('back').click()}},minutes*60000);return true}
function clearCinema(){clearLiveZap();clearLiveInfo();resetTransport();clearCinemaIdle();clearSleep();$('play').classList.remove('cinemaMode');$('cinemaToggle').setAttribute('aria-pressed','false')}

function nextSeriesEpisode(rows,item){
 if(!Array.isArray(rows)||!item||!item.series_id||!item.id)return null;
 function numeric(v){return /^\d{1,8}$/.test(String(v))?Number(v):null}
 var byId=Object.create(null),positions=Object.create(null),valid=[],conflict=false;
 rows.forEach(function(e){
  if(!e||String(e.series_id)!==String(item.series_id)||!e.id)return;
  var season=numeric(e.season),episode=numeric(e.episode),id=String(e.id);
  if(season===null||episode===null)return;
  var position=season+':'+episode,old=byId[id];
  if(old){if(old.position!==position)conflict=true;return}
  byId[id]={position:position};(positions[position]||(positions[position]=[])).push(id);
  valid.push({row:e,id:id,season:season,episode:episode,position:position});
 });
 if(conflict)return null;
 valid.sort(function(a,b){return a.season-b.season||a.episode-b.episode||a.id.localeCompare(b.id)});
 var n=valid.findIndex(function(e){return e.id===String(item.id)});
 if(n<0||n+1>=valid.length)return null;
 var current=valid[n],next=valid[n+1];
 // Fail closed when the provider cannot uniquely identify either slot.
 if(positions[current.position].length!==1||positions[next.position].length!==1)return null;
 if(item.season!=null&&numeric(item.season)!==current.season||item.episode!=null&&numeric(item.episode)!==current.episode)return null;
 return next.row
}
function updateMarathonToggle(){var eligible=!!(chosen&&chosen.direct&&chosen.kind==='episode'&&chosen.series_id),enabled=preferences().marathon;show('marathonToggle',eligible);$('marathonToggle').textContent='Maratona: '+(enabled?'ativada':'desativada');$('marathonToggle').setAttribute('aria-pressed',enabled?'true':'false')}
function clearMarathon(){clearTimeout(marathonTimer);marathonTimer=null;marathonSession=null;$('marathonNext').disabled=false;show('marathonPanel',false)}
function vodMediaEnded(){return $('video').ended}
function validMarathon(m){return marathonSession===m&&active&&playing&&vodMediaEnded()&&chosen===m.item&&profileId===m.profile&&profileDevice===m.device&&token===m.token&&v3&&v3.direct&&v3.version===m.version&&playSerial===m.serial&&preferences().marathon}
function marathonRequest(m,action,args){if(!validMarathon(m))return Promise.reject(Error('Maratona alterada'));return boundedCheck('xtream/'+action,Object.assign({token:m.token,version:m.version},args),30000)}
function beginMarathon(){var item=chosen;if(!active||!playing||!vodMediaEnded()||!item||!item.direct||item.kind!=='episode'||!item.series_id||!v3||!v3.direct||item.version!==v3.version||!preferences().marathon||marathonSession)return;
 var m={item:item,profile:profileId,device:profileDevice,token:token,version:v3.version,serial:playSerial,next:null,starting:false};marathonSession=m;marathonRequest(m,'resolve',{kind:'series',category:item.category,id:item.series_id}).then(function(d){if(!validMarathon(m))return null;return marathonRequest(m,'episodes',{item_token:d.token})}).then(function(rows){if(!validMarathon(m))return;var next=nextSeriesEpisode(rows,item);if(!next||typeof next.token!=='string'||!next.token){clearMarathon();$('playMsg').textContent='Não há próximo episódio disponível com identificação válida.';return}m.next=next;m.deadline=Date.now()+10000;$('marathonTitle').textContent='Próximo: T'+next.season+' E'+next.episode+' · '+next.name;show('marathonPanel',true);wakeCinema();$('marathonCancel').focus();function tick(){if(!validMarathon(m))return;var left=Math.max(0,Math.ceil((m.deadline-Date.now())/1000));$('marathonCountdown').textContent='Reprodução em '+left+' s';if(!left){advanceMarathon(m);return}marathonTimer=setTimeout(tick,250)}tick()}).catch(function(){if(validMarathon(m)){clearMarathon();$('playMsg').textContent='Não foi possível consultar o próximo episódio.'}})}
function advanceMarathon(m){if(!m||!validMarathon(m)||!m.next||m.starting)return;m.starting=true;clearTimeout(marathonTimer);marathonTimer=null;$('marathonCountdown').textContent='Verificando licença…';$('marathonNext').disabled=true;
 boundedCheck('status',{token:m.token,catalog:false,supports_v3:true,supports_xtream:true},8000).then(function(d){if(!validMarathon(m))return null;if(d.status!=='active'||d.revision!==m.version){stop();sync(true);return null}return marathonRequest(m,'play',{item_token:m.next.token,category:m.item.category,vod_auto:!cinemaOnly,relay_ts:cinemaOnly,relay_hls:cinemaOnly})}).then(function(d){if(!d||!validMarathon(m))return;if(typeof d.url!=='string'||!/^https?:\/\//i.test(d.url))throw Error('Transmissão indisponível');var next=Object.assign({},m.next,{direct:true,version:m.version,category:m.item.category,seriesName:m.item.seriesName,group:'Temporada '+m.next.season,url:d.url,viewTicket:d.view_ticket,alternatives:d.alternatives,relayTicket:d.relay_ticket});clearMarathon();$('marathonNext').disabled=false;play(next)}).catch(function(e){if(validMarathon(m)){clearMarathon();$('marathonNext').disabled=false;$('playMsg').textContent='Não foi possível abrir o próximo episódio.';if(e.code===401||e.code===403||e.code===409)sync(true)}})}
function stop(){if(liveUnifiedView&&liveUnifiedView.close)liveUnifiedView.close();episodeOrigin=null;dismissSettings();clearCinema();clearMarathon();clearPlaybackRetry();saveResume(true);clearLivePreview();playSerial++;requestSerial++;playing=false;var v=$('video');detachMedia(v);mediaLoadingState(v,'ready');show('play',false);show('playBlocked',false);show('playNativeReturn',false);v.classList.remove('hidden');v.controls=true}
var pendingVodOpen=null;
function play(i,openStarted){if(!active||!i)return;if(playing&&i.kind==='live'&&i.url&&liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.adopt(i))return;if(typeof openStarted!=='number')openStarted=Date.now();var vodKey=cinemaOnly&&(i.kind==='movie'||i.kind==='episode')?resumeKey(i)||itemKey(i):null;if(vodKey&&pendingVodOpen&&pendingVodOpen.key===vodKey&&pendingVodOpen.serial===playSerial&&pendingVodOpen.device===profileDevice&&pendingVodOpen.profile===profileId&&pendingVodOpen.token===token&&pendingVodOpen.revision===rev)return;detailPlaybackStatus('');if(i.version&&(!v3||i.version!==v3.version)){show('detail',false);sync(true);return;}warmMediaEngine(i);function openRequest(path,args,success){cancelMediaRequests();var serial=++playSerial,deviceToken=token,revision=rev,profile=profileId,device=profileDevice,opening=vodKey?{key:vodKey,serial:serial,device:device,profile:profile,token:deviceToken,revision:revision}:null;if(opening)pendingVodOpen=opening;function clearOpening(){if(opening&&pendingVodOpen===opening)pendingVodOpen=null}function valid(){return active&&serial===playSerial&&token===deviceToken&&rev===revision&&profileId===profile&&profileDevice===device}if(!$('detail').classList.contains('hidden'))detailPlaybackStatus('Preparando reprodução…');boundedCheck(path,Object.assign({token:deviceToken,version:revision},args),30000).then(function(d){clearOpening();if(valid())success(d)}).catch(function(e){clearOpening();if(valid()){if(path==='xtream/play'&&(i.fastLiveToken||i.fastMovieToken)&&e.code===400){play(Object.assign({},i,{resolved:false,token:null,fastLiveToken:false,fastMovieToken:false}),openStarted);return}if(chosen!==i||$('detail').classList.contains('hidden'))details(i);detailPlaybackStatus(playbackOpenMessage(e));$('detailPlay').focus()}})}if(i.direct&&!i.url){if(cinemaOnly&&i.kind==='movie'&&i.token&&!i.resolved){play(Object.assign({},i,{resolved:true,fastMovieToken:true}),openStarted);return}if(!i.resolved&&(!i.token||i.kind!=='episode')){openRequest('xtream/resolve',{kind:i.kind,category:i.category,id:i.id},function(d){play(Object.assign({},i,d,{resolved:true}),openStarted)});return;}if(i.kind==='series'){directEpisodes(i);return}openRequest('xtream/play',{item_token:i.token,category:i.category,vod_auto:!cinemaOnly&&i.kind!=='live',relay_ts:cinemaOnly&&i.kind!=='live',relay_hls:cinemaOnly},function(d){play(Object.assign({},i,{url:d.url,viewTicket:d.view_ticket,alternatives:d.alternatives,relayTicket:d.relay_ticket}),openStarted)});return;}if(i.seq&&i.version&&!i.url){openRequest('catalog/play',{version:i.version,seq:i.seq,relay_ts:cinemaOnly&&i.kind!=='live',relay_hls:cinemaOnly},function(d){play(Object.assign({},i,{url:d.url,relayTicket:d.relay_ticket}),openStarted)});return;}if(cinemaOnly&&!playing&&$('catalog').contains(document.activeElement)&&(i.kind==='movie'||i.kind==='episode'&&historyReturnTarget(document.activeElement,i)))detailReturn=document.activeElement;clearMarathon();clearPlaybackRetry();autoRetryCount=0;retryPosition=Number(i.resumeAt||0);clearLivePreview();chosen=i;if(i.kind!=='live'){chosen._wvOpenStarted=openStarted;chosen._wvRetryAudit=null}lastResumeWrite=0;resumeSeek=Number(i.resumeAt||0);resumeReady=false;show('detail',false);playing=true;show('catalog',false);show('play',true);$('playTitle').textContent=i.name;updateMarathonToggle();updateCinema();startLiveInfo(i);$('playFav').style.display=i.direct&&i.kind==='episode'?'none':'';$('playFav').textContent=favorite(i)?'♥ Favorito':'♡ Favoritar';$('playMsg').textContent='Carregando transmissão...';if(cinemaOnly)$('video').focus();else $('back').focus();startFullMedia(i.url)}
function pageV3(kind,category,q,cursor,lim){var args={token:token,version:v3.version,after:cursor||0,limit:lim||60};if(kind)args.kind=kind;if(category)args.category=category;if(q)args.query=q;return post('catalog/page',args).then(function(d){d.items=d.items.map(function(i){i.group=i.category;i.version=d.version;return i});return d})}
function resetPage(){after=0;history=[]}
function directPost(action,args){return post('xtream/'+action,Object.assign({token:token,version:v3.version},args))}
function renderDirect(returnLive){if(!active||playing||!v3||!v3.direct)return;var serial=++requestSerial,c=$('content');if(heroTimer){clearInterval(heroTimer);heroTimer=null}c.textContent='';function valid(){return serial===requestSerial&&active&&v3&&v3.direct&&!playing}
var kind=current==='series'?'series':current==='live'||current==='sport'?'live':'movie';
if(current==='surprise'){surpriseScreen(c,valid);return}if(query){renderDirectSearch(c,valid);return}if(current==='fav'){c.appendChild(el('h1','','Favoritos'));var f=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.direct&&i.version===v3.version});if(!f.length)c.appendChild(el('p','caption','Nenhum favorito nesta lista.'));var fg=el('div','grid');f.forEach(function(i){fg.appendChild(tile(i))});c.appendChild(fg);return}if(current==='home'){directHome(c,valid);return}if(kind==='live'){liveCinema(c,valid,returnLive);return}
vodCinema(c,valid,kind)}
var vodOrder='provider',vodFilter='',vodFocus='';
/* MSX-only, two-column VOD view. The pager stores data and the track mounts
   a constant number of rows; navigation never reads card geometry. */
var msxVodView=null;
function mountMsxVod(c,kind){
 var scope=[token,rev,profileDevice,profileId,kind].join('|'),version=rev,auth=token,direct=!!v3.direct;
 if(msxVodView&&msxVodView.scope===scope){
  var kept=msxVodView;
  if(kept.root.parentNode!==c){c.textContent='';c.appendChild(kept.root)}
  document.body.classList.add('wvVodBrowse');kept.restore();return true
 }
 if(msxVodView)msxVodView.detach();
 var root=el('section','wvVodCatalog'),sidebar=el('aside','wvVodSidebar'),brand=el('div','brand wvVodBrand','Who'),shortcuts=el('div','wvVodShortcuts'),
     categories=el('div','wvVodCategories'),main=el('section','wvVodMain'),editorial=el('header','wvVodEditorial'),
     copy=el('div','wvVodEditorialCopy'),title=el('h1','wvVodTitle',kind==='movie'?'Filmes':'Séries'),
     facts=el('div','wvVodFacts'),synopsis=el('p','wvVodSynopsis'),
     tools=el('div','wvVodHeaderTools'),toolsLine=el('div','wvVodHeaderLine'),clock=el('time','wvVodClock'),
     backHint=btn('VOLTAR menu',cinemaBack,'wvVodBackHint'),order=btn('',cycleOrder,'wvVodOrder'),
     viewport=el('div','wvVodViewport'),track=el('div','wvVodTrack'),status=el('p','wvVodStatus','Carregando catálogo…');
 root.dataset.kind=kind;root.setAttribute('aria-label',kind==='series'?'Séries':'Filmes');
 sidebar.setAttribute('aria-label','Categorias do catálogo');viewport.setAttribute('aria-label','Títulos do catálogo');
 root.appendChild(sidebar);root.appendChild(main);brand.appendChild(el('b','','Vision'));
 sidebar.appendChild(brand);sidebar.appendChild(shortcuts);sidebar.appendChild(el('hr','wvVodDivider'));sidebar.appendChild(categories);
 copy.appendChild(title);copy.appendChild(facts);copy.appendChild(synopsis);
 toolsLine.appendChild(backHint);toolsLine.appendChild(clock);tools.appendChild(toolsLine);tools.appendChild(order);
 editorial.appendChild(copy);editorial.appendChild(tools);main.appendChild(editorial);
 viewport.appendChild(track);viewport.appendChild(status);main.appendChild(viewport);
 order.id='wvVodOrder';status.setAttribute('role','status');
 var sortKeys=['az','za','recent','year','rating'],sortNames=['A–Z','Z–A','Mais recentes','Ano ↓','Melhor avaliados'],
     selected='all',sort=0,term='',searchOrigin=null,buttons=[],byCategory=Object.create(null),catalogCategories=[],
     catalogTotal=null,recentTotal=null,count=0,last=0,requested=-1,rowFirst=0,rowPx=0,
     flight=Object.create(null),pages=Object.create(null),rows=Object.create(null),cards=Object.create(null),
     generation=0,dataController=null,detailController=null,focusTimer=null,resize=null,clockTimer=null,pendingCardOpener=null,
     detailCache=new Map(),memories=Object.create(null),activeKey='',activeBackdrop='',paintGeneration=0,imageGeneration=0,
     disposed=false,positioned=false,restoreTarget=null,indexError=false,pendingFocus=false;
 var localItems=null,previousPersonal='',buttonIndexes=new WeakMap();
 var view={root:root,kind:kind,scope:scope,order:order,viewport:viewport,columns:function(){return 6},valid:valid,selectedId:function(){return selected},
  sidebar:function(){return buttons},sidebarIndex:function(node){return buttonIndexes.get(node)},activeCategory:function(){return byCategory[selected]||byCategory.all},card:function(n){return cards[n]||null},
  focusCard:focusCard,lastIndex:function(){return last},total:function(){return count},isLoading:function(){return !!Object.keys(flight).length},
  searchOpen:function(){return !!$('wvVodSearchDialog')},openSearch:openSearch,focusSearch:function(){focus($('wvVodSearchInput'))},
  closeSearch:closeSearch,restore:restore,refreshPersonal:syncSidebar,detach:detach};
 msxVodView=view;c.textContent='';c.appendChild(root);document.body.classList.add('wvVodBrowse');
 root.addEventListener('focusin',function(e){if(!e.target.hasAttribute('data-vod-index')){cancelDetails();activeKey=''}});
 setClock();clockTimer=setInterval(function(){if(!alive())return;setClock()},15000);
 if(typeof ResizeObserver==='function'){resize=new ResizeObserver(measure);resize.observe(viewport)}
 window.addEventListener('resize',measure);requestAnimationFrame(measure)
 drawOrder();syncSidebar();measure();loadFirst(false);
 return true;

 function alive(){return !disposed&&msxVodView===view&&active&&token===auth&&rev===version&&profileId&&v3&&v3.version===version}
 function valid(){return alive()&&root.isConnected&&current===kind&&!playing}
 function focus(node){if(!node||!node.isConnected)return false;try{node.focus({preventScroll:true})}catch(e){node.focus()}return document.activeElement===node}
 function setClock(){
  var date=new Date(),d=date.toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long'}),t=date.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
  clock.textContent=d+' · '+t;clock.dateTime=date.toISOString()
 }
 function drawOrder(){var label=sortNames[effectiveSort()];order.textContent='⇅ '+label;order.setAttribute('aria-label','Ordenação: '+label)}
 function effectiveSort(){return selected==='recent'&&sort===0?2:sort}
 function cycleOrder(){
  sort=(effectiveSort()+1)%sortKeys.length;drawOrder();forgetPosition();loadFirst(false)
 }
 function currentKey(){return selected+'|'+effectiveSort()+'|'+term}
 function rememberPosition(){memories[currentKey()]={index:last,row:rowFirst}}
 function forgetPosition(){last=0;rowFirst=0;requested=-1;positioned=false}
 function change(id){
  if(!valid())return;if(id===selected){if(indexError)loadFirst(false);return}
  rememberPosition();selected=id;term='';sort=id==='recent'?2:0;
  var saved=memories[currentKey()];forgetPosition();if(saved){last=saved.index;rowFirst=saved.row}
  syncSidebar();drawOrder();loadFirst(false)
 }
 function makeCategory(id,label,glyph,action,host){
  var b=btn('',action,'wvVodCategory');b.dataset.vodCategory=id;
  if(glyph)b.appendChild(el('span','wvVodCategoryIcon',glyph));
  var name=el('span','wvVodCategoryName',label),n=el('span','wvVodCategoryCount');b.appendChild(name);b.appendChild(n);b._wvCount=n;
  byCategory[id]=b;host.appendChild(b);return b
 }
 function syncSidebar(){
  if(!byCategory.continue){
   makeCategory('continue','Continuar','◷',function(){change('continue')},shortcuts);
   makeCategory('favorite','Favoritos','♥',function(){change('favorite')},shortcuts);
   makeCategory('recent','Recém adicionados','＋',function(){change('recent')},shortcuts);
   makeCategory('search','Pesquisar','⌕',function(){openSearch(byCategory.search)},shortcuts);
   makeCategory('all','Todos','',function(){change('all')},categories)
  }
  catalogCategories.forEach(function(g){var id='group:'+String(g.id);if(!byCategory[id])makeCategory(id,g.name,'',function(){change(id)},categories)});
  buttons=Array.prototype.slice.call(shortcuts.children).concat(Array.prototype.slice.call(categories.children));
  buttons.forEach(function(b,n){buttonIndexes.set(b,n)});
  var personal={continue:personalRows('continue').length,favorite:personalRows('favorite').length,recent:recentTotal,all:catalogTotal};
  catalogCategories.forEach(function(g){personal['group:'+String(g.id)]=g.count});
  buttons.forEach(function(b){
   var key=b.dataset.vodCategory,n=personal[key],on=key===selected;
   b.classList.toggle('selected',on);b.setAttribute('aria-pressed',String(on));b.setAttribute('aria-current',String(on));
   b._wvCount.textContent=n==null?'':Number(n).toLocaleString('pt-BR')
  })
 }
 function normalize(row){
  var id=String(row.category==null?'':row.category),cat=catalogCategories.find(function(g){return String(g.id)===id});
  return Object.assign({},row,{kind:kind,direct:direct,version:version,category:id,
   group:row.category_name||(cat&&cat.name)||row.group||id})
 }
 function personalRows(mode){
  var result=[],seen=Object.create(null);
  if(mode==='favorite'){
   Object.keys(favs).forEach(function(k){var row=favs[k];if(row&&row.kind===kind&&row.version===version)result.push(normalize(row))});return result
  }
  var seenResume=readResume();
  Object.keys(seenResume).map(function(k){return seenResume[k]}).filter(function(row){
   return row&&row.version===version&&row.position>=10&&!row.completed&&row.position<row.duration-5&&
    (row.kind===kind||(kind==='series'&&row.kind==='episode'&&row.series_id))
  }).sort(function(a,b){return Number(b.updated)-Number(a.updated)}).forEach(function(row){
   var i=Object.assign({},row,{_wvContinueRecord:row});if(kind==='series'&&row.kind==='episode'){i.id=row.series_id;i.name=row.seriesName||row.name}
   var k=[i.category,i.id||i.seq].join('|');if(seen[k])return;seen[k]=true;result.push(normalize(i))
  });
  return result
 }
 function sortPersonal(items){
  var choice=effectiveSort(),label=function(i){return String(i.name||'').toLocaleLowerCase()};
  return items.sort(function(a,b){
   var text=label(a).localeCompare(label(b),'pt-BR');
   if(choice===1)return -text;if(choice===2)return (b.added_at||b.updated||0)-(a.added_at||a.updated||0)||text;
   if(choice===3)return (b.year||0)-(a.year||0)||text;if(choice===4)return (b.rating||0)-(a.rating||0)||text;return text
  })
 }
 function loadFirst(reveal){
  generation++;if(dataController)dataController.abort();dataController=typeof AbortController==='function'?new AbortController():null;
  cancelDetails();activeKey='';setBackdrop('');flight=Object.create(null);pages=Object.create(null);
  rows=Object.create(null);cards=Object.create(null);track.textContent='';track.style.transform='';positioned=false;indexError=false;
  status.hidden=false;status.textContent='Carregando catálogo…';count=0;requested=reveal?last:-1;
  pendingFocus=reveal;localItems=selected==='favorite'||selected==='continue'?sortPersonal(personalRows(selected)):null;
  if(localItems){previousPersonal=localItems.map(itemKey).join('|');firstResult(localItems.length);return}
  loadPage(Math.floor(last/96)*96)
 }
 function firstResult(total){
  count=total;last=Math.max(0,Math.min(last,count-1));
  rowFirst=Math.min(Math.max(0,Math.ceil(count/6)-2),rowFirst,Math.floor(last/6));
  status.hidden=!!total;
  if(!total)status.textContent=selected==='search'?'Nenhum título encontrado.':selected==='favorite'?'Nenhum favorito nesta lista.':selected==='continue'?'Nenhuma reprodução para continuar.':'Nenhum título nesta categoria.';
  renderWindow(!positioned);showMemory(rowAt(last));if(pendingFocus&&total){pendingFocus=false;focusCard(last)}
 }
 function loadPage(offset){
  if(!valid()||localItems||flight[offset]||pages[offset])return Promise.resolve();
  var n=generation,request={token:auth,version:version,kind:kind,order:sortKeys[effectiveSort()],offset:offset,limit:96};
  if(selected==='recent')request.recent_only=true;
  else if(selected==='search')request.query=term;
  else if(selected.indexOf('group:')===0)request.category=selected.slice(6);
  var p=boundedCheck('catalog/vod-browse',request,15000,dataController&&dataController.signal).then(function(d){
   if(!alive()||n!==generation||!d||d.version!==version)return;
   delete flight[offset];indexError=false;
   if(Array.isArray(d.categories))catalogCategories=d.categories;
   if(Number.isFinite(d.catalog_total))catalogTotal=d.catalog_total;
   if(Number.isFinite(d.recent_total))recentTotal=d.recent_total;
   syncSidebar();
   pages[offset]=(d.items||[]).map(normalize);count=Math.max(0,Number(d.total)||0);
   // Keep a tiny sparse page cache around the selected window.
   var keys=Object.keys(pages).map(Number).sort(function(a,b){return Math.abs(a-last)-Math.abs(b-last)});
   keys.slice(6).forEach(function(k){delete pages[k]});
   if(!valid())return;
   if(!positioned){firstResult(count);return}
   renderWindow(false,false);
   if(requested>=0&&rowAt(requested)){var target=requested;requested=-1;if(!pendingCardOpener||document.activeElement===pendingCardOpener)focusCard(target);pendingCardOpener=null}
  }).catch(function(){
   if(!alive()||n!==generation)return;
   delete flight[offset];indexError=true;status.hidden=false;status.textContent='Não foi possível carregar o catálogo. Pressione OK na categoria para tentar novamente.';
   requested=-1
  });
  flight[offset]=p;return p
 }
 function rowAt(index){return localItems?localItems[index]:pages[Math.floor(index/96)*96]&&pages[Math.floor(index/96)*96][index%96]}
 function measure(){
  if(!root.isConnected)return;
  var px=Math.max(0,viewport.clientHeight/2);if(!px||rowPx===px)return;
  rowPx=px;viewport.style.setProperty('--wv-vod-row-px',px+'px');renderWindow(true)
 }
 function cardFor(i,n){
  var b=btn('',function(){activate(i,b)},'wvVodCard'),src=homeArtSize(i.logo,'poster'),poster=el(src?'img':'span','wvVodPoster');
  b.dataset.vodIndex=String(n);b.dataset.itemKey=itemKey(i);
  b.setAttribute('aria-label',i.name||'Sem título');
  if(src){poster.alt='';poster.decoding='async';poster.loading='lazy';poster.width=342;poster.height=513;poster.src=src}
  else {poster.classList.add('wvVodPosterFallback');poster.textContent=kind==='movie'?'Filme':'Série'}
  b.appendChild(poster);b.appendChild(el('strong','wvVodCardTitle',i.name||'Sem título'));b.appendChild(el('small','wvVodCardYear',homeYear(i.year)||''));
  b.addEventListener('focus',function(){if(!valid())return;last=n;requested=-1;rememberPosition();showItem(i)});
  return b
 }
 function renderWindow(jump,move){
  if(!rowPx||!count||!valid())return;
  var start=Math.max(0,rowFirst-1),end=Math.min(Math.ceil(count/6),rowFirst+4);
  for(var row=start;row<end;row++){
   var parent=rows[row];
   if(!parent){parent=el('div','wvVodRow');parent.dataset.vodRow=String(row);rows[row]=parent;track.appendChild(parent)}
   parent.style.top=row*rowPx+'px';
   for(var col=0;col<6&&row*6+col<count;col++){
    var n=row*6+col,i=rowAt(n);
    if(i&&!cards[n]){cards[n]=cardFor(i,n);parent.appendChild(cards[n])}
   }
  }
  // A row containing the old active card is kept until the caller moves focus.
  if(move!==false)prune(start,end);
  track.classList.toggle('wvVodJump',!!jump);
  track.style.transform='translate3d(0,'+(-rowFirst*rowPx)+'px,0)';
  if(jump)requestAnimationFrame(function(){track.classList.remove('wvVodJump')});
  positioned=true
 }
 function prune(start,end){
  Object.keys(rows).forEach(function(k){
   var p=rows[k],r=Number(k);
   if((r<start||r>=end)&&!p.contains(document.activeElement)){
    p.remove();delete rows[k];for(var j=0;j<6;j++)delete cards[r*6+j]
   }
  })
 }
 function focusCard(index){
  if(!valid())return null;
  var target=Number(index);
  if(!Number.isInteger(target)||target<0||target>=count)return null;
  var row=Math.floor(target/6),max=Math.max(0,Math.ceil(count/6)-2);
  if(!rowAt(target)){requested=target;pendingCardOpener=document.activeElement;loadPage(Math.floor(target/96)*96);return null}
  var next=row<rowFirst?row:row>rowFirst+1?row-1:rowFirst;
  next=Math.min(max,Math.max(0,next));
  var moved=next!==rowFirst||!cards[target];
  if(moved){rowFirst=next;renderWindow(false,false)}
  var b=cards[target];if(!focus(b))return null;
  if(moved)prune(Math.max(0,rowFirst-1),rowFirst+4);
  // One page ahead only near the visible boundary.
  var offset=Math.floor(target/96)*96;
  if(!localItems&&target%96>=78&&offset+96<count)loadPage(offset+96);
  return b
 }
 function cancelDetails(){
  clearTimeout(focusTimer);focusTimer=null;++paintGeneration;
  if(detailController){detailController.abort();detailController=null}
 }
 function detailKey(i){return [i.kind,i.category,i.id||i.seq].join('|')}
 function showMemory(i,extra){
  if(!i){title.textContent=kind==='movie'?'Filmes':'Séries';facts.textContent='';synopsis.textContent='';return}
  var v=Object.assign({},i,extra||{}),year=homeYear(v.year),duration=homeDuration(v.duration),
     seasons=Number(v.seasons||v.season_count),rating=Number(v.rating);
  title.textContent=v.name||'Sem título';
  var meta=[year,i.group,kind==='movie'?duration:seasons>0?seasons+' '+(seasons===1?'temporada':'temporadas'):''].filter(Boolean);
  facts.textContent=meta.join(' · ');
  if(rating>0)facts.appendChild(el('span','wvVodRating',(meta.length?' · ':'')+'★ '+rating.toLocaleString('pt-BR',{maximumFractionDigits:1})));
  synopsis.textContent=v.plot||v.synopsis||''
 }
 function setBackdrop(value){
  value=homeArtSize(value,'backdrop');if(value===activeBackdrop)return;
  activeBackdrop=value;
  var id=++imageGeneration,old=editorial.querySelector('.wvVodBackdrop.wvVodBackdropOn');
  function retire(layer){if(!layer)return;layer.classList.remove('wvVodBackdropOn');setTimeout(function(){if(!layer.classList.contains('wvVodBackdropOn'))layer.remove()},190)}
  if(!value){retire(old);return}
  var img=el('img','wvVodBackdrop');img.alt='';img.decoding='async';
  img.onload=function(){
   if(id!==imageGeneration||!valid()||img.naturalWidth<480||img.naturalWidth/img.naturalHeight<1.45)return;
   editorial.insertBefore(img,editorial.firstChild);requestAnimationFrame(function(){if(id===imageGeneration&&valid()){img.classList.add('wvVodBackdropOn');retire(old)}else img.remove()})
  };img.src=value
 }
 function showItem(i){
  var key=detailKey(i);if(key===activeKey)return;
  activeKey=key;cancelDetails();
  var seq=paintGeneration,cached=detailCache.get(key);
  if(cached){detailCache.delete(key);detailCache.set(key,cached)}
  showMemory(i,cached);
  if(cached){setBackdrop(cached.backdrop||i.backdrop);return}
  focusTimer=setTimeout(function(){
   if(!valid()||seq!==paintGeneration)return;
   setBackdrop(i.backdrop);
   if(!i.direct||!i.id)return;
   var controller=typeof AbortController==='function'?new AbortController():null;detailController=controller;
   boundedCheck('xtream/details',{token:auth,version:version,kind:kind,category:i.category,id:i.id},8000,controller&&controller.signal).then(function(info){
    if(!valid()||seq!==paintGeneration||!info)return;detailController=null;detailCache.set(key,info);
    while(detailCache.size>40)detailCache.delete(detailCache.keys().next().value);
    showMemory(i,info);setBackdrop(info.backdrop||i.backdrop)
   }).catch(function(){if(detailController===controller)detailController=null})
  },280)
 }
 function activate(i,b){
  if(!valid())return;restoreTarget=b;rememberPosition();cancelDetails();
  if(selected==='continue'&&i._wvContinueRecord){resumeItem(i._wvContinueRecord);return}
  var info=detailCache.get(detailKey(i));
  // Render the established dialog immediately. The actual play/episodes
  // action resolves a fresh scoped token, with no catalog tokens persisted.
  details(info?Object.assign({},i,{_wvBrowseDetails:info}):i)
 }
 function restore(){
  if(!valid())return;syncSidebar();measure();
  if(localItems){
   var next=sortPersonal(personalRows(selected)),keys=next.map(itemKey).join('|');
   if(keys!==previousPersonal){loadFirst(!!restoreTarget);return}
  }
  if(restoreTarget){
   var b=restoreTarget;restoreTarget=null;if(!focus(b))focusCard(last)
  }
 }
 function detach(){
  disposed=true;cancelDetails();if(dataController)dataController.abort();if(resize)resize.disconnect();window.removeEventListener('resize',measure);clearInterval(clockTimer);
  var panel=$('wvVodSearchDialog');if(panel)panel.remove();
  document.body.classList.remove('wvVodBrowse','wvVodMenu');
  if(root.parentNode)root.remove();if(msxVodView===view)msxVodView=null
 }
 function openSearch(opener){
  if(!valid()||$('wvVodSearchDialog'))return false;
  var modal=el('section','wvVodSearchDialog'),inner=el('article'),head=el('h2','',kind==='series'?'Pesquisar séries':'Pesquisar filmes'),
      input=el('input'),bar=el('div','heroActions');
  modal.id='wvVodSearchDialog';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');
  head.id='wvVodSearchTitle';modal.setAttribute('aria-labelledby',head.id);
  input.id='wvVodSearchInput';input.type='search';input.maxLength=180;input.value=term;input.placeholder='Título';
  input.setAttribute('aria-label','Título');modal._wvOpener=opener||document.activeElement;inner.appendChild(head);inner.appendChild(input);inner.appendChild(bar);
  bar.appendChild(btn('Pesquisar',submit));bar.appendChild(btn('Cancelar',closeSearch));modal.appendChild(inner);document.body.appendChild(modal);focus(input);
  function submit(){
   var q=input.value.trim();if(!q)return;
   if(selected!=='search')searchOrigin={id:selected,sort:sort,last:last,row:rowFirst,opener:modal._wvOpener};
   modal.remove();if(typeof msxVodSearchSubmitted==='function')msxVodSearchSubmitted(view);selected='search';term=q;forgetPosition();syncSidebar();drawOrder();loadFirst(true)
  }
  input.addEventListener('keydown',function(e){if(normalizedRemoteKey(e)==='Enter'&&!e.isComposing){e.preventDefault();e.stopPropagation();submit()}});
  return true
 }
 function closeSearch(){
  var modal=$('wvVodSearchDialog');
  if(modal){var previous=modal._wvOpener;modal.remove();if(!focus(previous))focus(byCategory.search);return true}
  if(selected!=='search')return false;
  var origin=searchOrigin||{id:'all',sort:0,last:0,row:0};
  selected=origin.id;sort=origin.sort;last=origin.last;rowFirst=origin.row;term='';searchOrigin=null;
  syncSidebar();drawOrder();loadFirst(false);if(typeof msxVodRestoreSearchOpener==='function')msxVodRestoreSearchOpener(view,origin.opener);if(!focus(origin.opener))focus(byCategory.search);return true
 }
}

function vodCinema(c,valid,kind){
var shell=el('div','vodCinema'),sidebar=el('aside','vodCategories'),main=el('section','vodMain'),heading=el('h1','',kind==='series'?'Séries':'Filmes'),focus=vodFocus;vodFocus='';
sidebar.setAttribute('aria-label','Categorias de '+(kind==='series'?'séries':'filmes'));sidebar.appendChild(el('h2','','Categorias'));var filter=el('input','search categoryFilter');filter.disabled=true;filter.placeholder='Filtrar categorias';filter.setAttribute('aria-label','Filtrar categorias');filter.title='Digite o nome da categoria. Para buscar títulos, use a lupa.';filter.value=vodFilter;var filterBar=el('div','vodFilterBar');filterBar.appendChild(filter);var clearFilter=el('button','vodClearFilter','×');clearFilter.setAttribute('aria-label','Limpar filtro de categorias');clearFilter.title='Limpar filtro';clearFilter.hidden=!vodFilter;clearFilter.disabled=true;filterBar.appendChild(clearFilter);sidebar.appendChild(filterBar);var categoryCount=el('p','caption vodCategoryCount','');categoryCount.setAttribute('aria-live','polite');sidebar.appendChild(categoryCount);var catList=el('div','liveScroll');sidebar.appendChild(catList);
var header=el('div','vodHeader'),headingBox=el('div','vodHeading');headingBox.appendChild(el('span','vodEyebrow',kind==='series'?'SÉRIES':'FILMES'));headingBox.appendChild(heading);header.appendChild(headingBox);var order=el('select');order.setAttribute('aria-label','Ordem da lista');[['provider','Ordem da lista'],['az','A–Z'],['za','Z–A'],['recent','Recém-adicionados · 30 dias']].forEach(function(p){var o=el('option','',p[1]);o.value=p[0];order.appendChild(o)});order.value=vodOrder;order.onchange=function(){vodOrder=order.value;vodFocus='order';resetPage();render()};header.appendChild(order);main.appendChild(header);
var msg=el('p','caption vodCount','Carregando categorias…');msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');main.appendChild(msg);var grid=el('div','grid vodGrid');grid.setAttribute('aria-label','Títulos da categoria');main.appendChild(grid);var controls=el('div','toolbar vodPagination');main.appendChild(controls);shell.appendChild(sidebar);shell.appendChild(main);c.appendChild(shell);
function restore(target){if(!valid()||!target)return;var focused=document.activeElement;if(focused===document.body||focused===c||!focused||!focused.isConnected)target.focus()}
if(focus==='order')restore(order);
directPost('categories',{kind:kind}).then(function(cats){if(!valid())return;if(!cats.length){msg.textContent='Nenhuma categoria disponível.';categoryCount.textContent='0 categorias';clearFilter.hidden=true;filter.disabled=true;return}if(!cats.some(function(x){return x.id===group}))group=cats[0].id;
function drawCats(){catList.textContent='';var visible=cats.filter(function(x){return titleMatches(x.name,filter.value)});clearFilter.hidden=!filter.value;categoryCount.textContent=visible.length===cats.length?cats.length.toLocaleString('pt-BR')+' '+(cats.length===1?'categoria':'categorias'):visible.length.toLocaleString('pt-BR')+' de '+cats.length.toLocaleString('pt-BR')+' categorias';categoryWindow(catList,visible,function(cat){var selected=group===cat.id,b=btn('',function(){group=cat.id;vodFocus='category';resetPage();render()},'categoryButton'+(selected?' selected':''));b.setAttribute('aria-pressed',selected?'true':'false');b.appendChild(el('span','vodCategoryName',cat.name));if(selected)b.appendChild(el('span','vodCategoryMark','›'));catList.appendChild(b)});if(!visible.length){catList.appendChild(el('p','caption','Nenhuma categoria encontrada.'))}}
filter.disabled=false;clearFilter.disabled=false;clearFilter.onclick=function(){if(!valid())return;filter.value='';vodFilter='';drawCats();filter.focus()};function updateCategoryFilter(){if(!valid()||vodFilter===filter.value)return;vodFilter=filter.value;drawCats()}filter.oninput=updateCategoryFilter;filter.onchange=updateCategoryFilter;filter.addEventListener('compositionend',updateCategoryFilter);filter.addEventListener('keyup',function(e){if(!e.isComposing&&e.keyCode!==229)updateCategoryFilter()});filter.addEventListener('keydown',function(e){if(e.isComposing||e.keyCode===229)return;var key=normalizedRemoteKey(e);if(key==='Enter'||key==='ArrowDown'){e.preventDefault();e.stopPropagation();if(!e.repeat&&valid()){updateCategoryFilter();var target=catList.querySelector('.categoryButton');if(usableFocus(target))remoteFocus(target)}}});drawCats();if(focus==='category')restore(catList.querySelector('.selected'));var cat=cats.find(function(x){return x.id===group});heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+cat.name;msg.textContent='Carregando conteúdos…';return directPost('page',{kind:kind,category:group,after:after,limit:60,order:vodOrder}).then(function(d){if(!valid())return;msg.textContent=d.items.length?(after+1).toLocaleString('pt-BR')+'–'+(after+d.items.length).toLocaleString('pt-BR')+' de '+d.count.toLocaleString('pt-BR')+' títulos':(vodOrder==='recent'?'Nenhum título com data de inclusão válida nos últimos 30 dias nesta categoria.':'Nenhum título nesta categoria.');d.items.forEach(function(i){i.direct=true;i.version=d.version;i.group=cat.name;grid.appendChild(tile(i))});if(history.length)controls.appendChild(btn('← Anterior',function(){after=history.pop();vodFocus='grid';render()}));if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;vodFocus='grid';render()},'primary'));if(focus==='grid')restore(grid.querySelector('.tile')||order);else if(focus.indexOf('item:')===0){var key=focus.slice(5),target=Array.prototype.find.call(grid.querySelectorAll('.tile'),function(b){return b.dataset.itemKey===key});restore(target||grid.querySelector('.tile')||order)}})}).catch(function(e){if(valid()){msg.textContent='Não foi possível carregar: '+e.message;controls.appendChild(btn('Tentar novamente',function(){vodFocus='grid';render()},'primary'))}})
}
var livePreview=null,livePreviewSerial=0,livePreviewTimer=null,liveEpgTimer=null;
var liveInfoTimer=null,liveInfoSerial=0,liveInfoRows=[],liveInfoSnapshot=null;
function liveInfoScope(i){return {key:itemKey(i),token:token,revision:rev,profile:profileId,device:profileDevice}}
function sameLiveInfoScope(scope,i){return !!(scope&&i&&scope.key===itemKey(i)&&scope.token===token&&scope.revision===rev&&scope.profile===profileId&&scope.device===profileDevice)}
function normalizeLiveInfo(rows){return (Array.isArray(rows)?rows:[]).filter(function(r){return r&&Number.isFinite(r.start)&&Number.isFinite(r.end)&&r.end>r.start}).slice(0,100).sort(function(a,b){return a.start-b.start})}
function liveProgramWindow(rows,at){
 var t=typeof at==='number'?at:Date.now()/1000,ordered=Array.isArray(rows)?rows:[],current=ordered.find(function(p){return p.start<=t&&t<p.end})||null,seen=Object.create(null);
 var next=ordered.filter(function(p){if(p.start<(current?current.end:t))return false;var key=p.start+'|'+p.title;if(seen[key])return false;seen[key]=true;return true}).slice(0,3);
 return {current:current,next:next,at:t}
}
function rememberLiveInfo(i,rows){liveInfoSnapshot={scope:liveInfoScope(i),rows:normalizeLiveInfo(rows),at:Date.now()}}
/* BEGIN LIVE QUALITY LABELS */
function liveQualityName(value){
 var name=String(value||'').trim().replace(/\s+/g,' ').toUpperCase();
 if(name.normalize)name=name.normalize('NFC');
 var base=name,rank=0,res='',flags=[],tokens='FULL\\s*HD|ULTRA\\s*HD|(?:2160|1440|1080|720|576|540|480|360|240)\\s*P|4K|UHD|QHD|FHD|HD|SD|H[. -]?26[45]|HEVC|AVC|(?:24|25|30|50|60)\\s*FPS';
 var suffix=new RegExp('(?:^|[\\s|:/._-]+)('+tokens+')$'),one=new RegExp('^(?:'+tokens+')$');
 function tag(t){
  var key=t.replace(/[.\s-]/g,'');
  var h=({'4K':2160,UHD:2160,ULTRAHD:2160,QHD:1440,FULLHD:1080,FHD:1080,HD:720,SD:480})[key]||(/^\d+P$/.test(key)?parseInt(key,10):0);
  if(h>rank){rank=h;res=liveResolution(h)}
  if(/^(HEVC|H265)$/.test(key))key='H265';
  else if(/^(AVC|H264)$/.test(key))key='H264';
  else if(!/FPS$/.test(key))return;
  if(flags.indexOf(key)<0)flags.unshift(key);
 }
 while(base){
  var wrapper=base.match(/(?:\[([^\[\]]+)\]|\(([^()]+)\))$/),plain;
  if(wrapper){
   var tags=(wrapper[1]||wrapper[2]).trim().split(/\s*[,/|+]\s*/);
   if(tags.length&&tags.every(function(t){return one.test(t)})){
    tags.reverse().forEach(tag);base=base.slice(0,wrapper.index).replace(/[\s|:/._-]+$/,'');continue;
   }
  }
  plain=suffix.exec(base);
  if(!plain)break;
  tag(plain[1]);base=base.slice(0,plain.index).replace(/[\s|:/._-]+$/,'');
 }
 return {base:base||name,rank:rank,label:[res].concat(flags).filter(Boolean).join(' · ')};
}
function liveResolution(h){
 h=Number(h);
 if(h>=2100)return '4K';
 if(h>=1400)return 'QHD';
 if(h>=1000)return 'FHD';
 if(h>=700)return 'HD';
 return h>0?'SD':'';
}
/* END LIVE QUALITY LABELS */
// The catalog remains unchanged. Discover eligible alternatives using the
// active list's existing authenticated endpoints only when the OSD asks.
var liveQualitySwitching=false;
/* BEGIN LIVE UNIFIED GROUPING */
function liveUnifiedMeta(value,category){
 var source=String(value||'').trim().replace(/\s+/g,' '),base=source.toUpperCase(),height=0,hevc=false,avc=false,backup=false,fps=0;
 if(base.normalize)base=base.normalize('NFC');
 var token='FULL[\\s-]*HD|ULTRA[\\s-]*HD|(?:2160|1440|1080|720|576|540|480|360|240)\\s*P|4K|UHD|QHD|FHD|HD|SD|H[. -]?26[45]|HEVC|AVC|(?:24|25|30|50|60)\\s*FPS|BACKUP|ALT';
 var trail=new RegExp('(?:^|[\\s|:/._-]+)('+token+')$');
 var leading=new RegExp('^('+token+')(?=$|[\\s|:/,._+\\-])');
 function add(raw){
  var t=raw.replace(/[.\s-]/g,''),h=({'4K':2160,UHD:2160,ULTRAHD:2160,QHD:1440,FULLHD:1080,FHD:1080,HD:720,SD:480})[t]||(/^\d+P$/.test(t)?parseInt(t,10):0);
  height=Math.max(height,h);
  if(t==='H265'||t==='HEVC')hevc=true;
  else if(t==='H264'||t==='AVC')avc=true;
  else if(t==='ALT'||t==='BACKUP')backup=true;
  else if(/^\d+FPS$/.test(t))fps=Math.max(fps,parseInt(t,10));
 }
 function strip(s){return s.replace(/[\s|:/._-]+$/,'')}
 while(base){
  var wrapper=base.match(/(?:\[([^\[\]]+)\]|\(([^()]+)\))$/);
  if(wrapper){
   var inner=(wrapper[1]||wrapper[2]).trim(),parts=[],m;
   while(inner&&(m=leading.exec(inner))){parts.push(m[1]);inner=inner.slice(m[0].length).replace(/^[\s|:/,._+\-]+/,'')}
   if(!inner&&parts.length){parts.forEach(add);base=strip(base.slice(0,wrapper.index));continue}
  }
  var tail=trail.exec(base);
  if(!tail)break;
  add(tail[1]);base=strip(base.slice(0,tail.index));
 }
 var name=base?source.slice(0,base.length):source,key=(base||source.toUpperCase()).replace(/(^|[^A-Z0-9])0+(\d+)(?=$|[^A-Z0-9])/g,'$1$2');
 var cat=String(category||'').trim().toUpperCase().replace(/[\s|:/_-]+/g,' ');
 // Explicit alias; editorial suffixes (PLUS, FAMILY, SIGNATURE, etc.) are never stripped.
 if(/(?:^| )AO VIVO(?: |$)/.test(cat))key=key.replace(/ AO VIVO$/,'');
 if((cat==='PREMIERE CLUBES'||cat==='PREMIERE CLUBES AO VIVO')&&/^PREMIERE \d+$/.test(key))key+=' CLUBES';
 var res=height>=2100?'4K':height>=1400?'QHD':height>=1000?'FHD':height>=700?'HD':height>0?'SD':'';
 return {key:key,name:name,label:[res,hevc?'H265':avc?'H264':'',fps?fps+'FPS':'',backup?'Backup':''].filter(Boolean).join(' · '),height:height,hevc:hevc,backup:backup};
}
function liveUnifiedKey(name,category){return liveUnifiedMeta(name,category).key}
function liveUnifiedCategory(row){return row.categoryName||row.category_title||row.group||row.category||''}
function liveUnifiedPriority(q){
 var tier=q.height>=1400?4:q.hevc?3:q.height>=1000?1:q.height>=700?0:q.height>0?2:5;
 return tier*4+(q.backup?2:0);
}
function liveUnifiedGroups(rows,remembered,identityFn){
 var map=Object.create(null),out=[],seen=Object.create(null);
 var id=identityFn||function(r){return r.id!==undefined?'id:'+r.id:r.seq!==undefined?'seq:'+r.seq:r};
 (rows||[]).forEach(function(row){
  if(!row||row.kind&&row.kind!=='live')return;
  var info=liveUnifiedMeta(row.name,liveUnifiedCategory(row)),key=info.key;
  if(!key)return;
  var group=map[key];
  if(!group){group={key:key,name:info.name,variants:[],_items:[]};map[key]=group;out.push(group)}
  var rid=id(row),mark=typeof rid==='string'||typeof rid==='number'?JSON.stringify([key,String(rid)]):null;
  if(mark!==null&&seen[mark])return;
  if(mark!==null)seen[mark]=true;
  group._items.push({row:row,info:info,n:group._items.length});
  if(info.name.length>group.name.length)group.name=info.name;
 });
 out.forEach(function(group){
  var sorted=group._items.sort(function(a,b){return liveUnifiedPriority(a.info)-liveUnifiedPriority(b.info)||a.n-b.n});
  group.variants=sorted.map(function(x){return x.row});
  group.primary=sorted[0].row;
  var want=remembered&&remembered(group.key,group.variants);
  var current=want==null?null:sorted.find(function(x){return x.row===want||String(id(x.row))===String(typeof want==='object'?id(want):want)});
  group.selected=current?current.row:group.primary;
  group.quality=(current||sorted[0]).info.label;
  delete group._items;
 });
 return out;
}
/* END LIVE UNIFIED GROUPING */
// Device, selected list and profile scope are captured by the view. Fullscreen
// hides this DOM rather than reconstructing it; the video is always #video.
var liveUnifiedView=null, liveUnifiedMemory={scope:'',choices:Object.create(null),extras:Object.create(null),levels:Object.create(null),recent:[]};
function liveUnifiedGroupKey(i){return i._wvUnifiedKey||liveUnifiedKey(i.name,i.group||i.category)}
function liveUnifiedScoped(item){return !!(item&&item.kind==='live'&&item._wvUnifiedKey&&liveUnifiedView&&liveUnifiedView.valid())}
function liveUnifiedItem(group,raw,seen,manual){
 return Object.assign({},raw,{_wvUnifiedKey:group.key,_wvUnifiedVariants:group.variants,_wvUnifiedStable:itemKey(group.primary),
  _wvUnifiedAuto:!manual,_wvUnifiedTried:seen||[],_wvQualitySwap:!!manual})
}
function liveUnifiedGroupFrom(item){
 var rows=item._wvUnifiedVariants||[item];
 return {key:liveUnifiedGroupKey(item),variants:rows,primary:rows.find(function(r){return itemKey(r)===item._wvUnifiedStable})||rows[0]}
}
function liveUnifiedAuthorize(i,valid){
 function req(path,args){
  if(!valid())return Promise.reject(Error('Seleção alterada'));
  return boundedCheck(path,Object.assign({token:token,version:i.version},args),9000)
 }
 function xt(t){return req('xtream/play',{item_token:t,category:i.category,relay_hls:true})}
 function resolve(){return req('xtream/resolve',{kind:'live',category:i.category,id:i.id}).then(function(d){return xt(d.token)})}
 var opening=i.direct?(i.token?xt(i.token).catch(function(e){if(valid()&&e.code===400)return resolve();throw e}):resolve()):i.seq?req('catalog/play',{seq:i.seq,relay_hls:true}):Promise.resolve({url:i.url});
 return opening.then(function(d){
  var choice=liveUnifiedMemory.levels[itemKey(i)];
  if(!valid()||!d||!d.url||!choice||choice.mode!=='native')return d;
  var ctl=typeof AbortController==='function'?new AbortController():null;
  if(ctl)mediaRequests.add(ctl);
  var timer=setTimeout(function(){if(ctl)ctl.abort()},7000);
  function clean(){clearTimeout(timer);if(ctl)mediaRequests.delete(ctl)}
  return readNativeLiveVariants(d.url,ctl&&ctl.signal).then(function(levels){
   clean();if(!valid())return d;
   var target=levels.find(function(level){return level.key===choice.key});
   return target?Object.assign({},d,{url:target.url,_wvNativeMaster:d.url,_wvNativeLevel:target.key}):d
  },function(){clean();return d})
 })
}
function liveUnifiedHlsChoice(item){
 var choice=item&&item.kind==='live'&&liveUnifiedMemory.levels[itemKey(item)];
 return choice&&choice.mode==='hls'?choice:null
}
function liveUnifiedRelease(d,deviceToken){var ticket=d&&tvRelayTicket(d.url);if(ticket)releaseTvRelay({ticket:ticket,token:deviceToken})}
function liveUnifiedTry(rows,valid,loading,success,exhausted){
 var deviceToken=token;
 function next(index){
  if(!valid())return;
  if(index>=rows.length){exhausted();return}
  var raw=rows[index];
  loading(raw);
  liveUnifiedAuthorize(raw,valid).then(function(d){
   if(!valid()){liveUnifiedRelease(d,deviceToken);return}
   if(!d||!d.url){next(index+1);return}
   success(raw,d,function(){next(index+1)},rows.slice(0,index+1).map(itemKey));
  }).catch(function(){if(valid())next(index+1)})
 }
 next(0)
}
function liveUnifiedFull(group,variants,prior){
 var guard=++playSerial,deviceToken=token,v=$('video'),view=liveUnifiedView;
 function valid(){return view&&view.valid()&&liveUnifiedView===view&&guard===playSerial&&token===deviceToken}
 liveUnifiedTry(variants,valid,function(){},function(raw,d,again,seen){
  var item=liveUnifiedItem(group,raw,(prior||[]).concat(seen),false);
  play(Object.assign(item,{url:d.url,viewTicket:d.view_ticket,relayTicket:d.relay_ticket,_wvNativeMaster:d._wvNativeMaster,_wvNativeLevel:d._wvNativeLevel}));
 },function(){
  if(!playing){
   if(view)view.failed();return
  }
  mediaLoadingState(v,'ready');$('playMsg').textContent='Nenhuma qualidade abriu. Use Qualidade para tentar novamente.';
  enterLiveControls();var control=$('wvQualityButton');if(control)control.focus()
 })
}
function liveUnifiedFullFallback(item){
 if(!liveUnifiedScoped(item)||!item._wvUnifiedAuto)return false;
 var group=liveUnifiedGroupFrom(item),seen=item._wvUnifiedTried||[],next=group.variants.filter(function(r){return seen.indexOf(itemKey(r))<0});
 if(!next.length)return false;
 var v=$('video');clearPlaybackRetry();detachMedia(v);mediaLoadingState(v,'opening','Preparando transmissão…');$('playMsg').textContent='';
 liveUnifiedFull(group,next,seen);return true
}
function liveGridFocus(button,container){
 if(!button)return;
 if(document.activeElement!==button){try{button.focus({preventScroll:true})}catch(e){button.focus()}}
 if(!container)return;
 var box=container.getBoundingClientRect(),row=button.getBoundingClientRect(),top=box.top+container.clientTop,bottom=top+container.clientHeight,pad=6;
 // Use the actual scrollport (not its outer border or the browser viewport).
 // Only this column scrolls, and scroll-behavior is instant.
 if(row.height+pad*2>container.clientHeight)pad=0;
 if(row.top<top+pad)container.scrollTop+=row.top-top-pad;
 else if(row.bottom>bottom-pad)container.scrollTop+=row.bottom-bottom+pad
}
function liveWatchdog(v,valid,threshold,fault,ready){
 var timer=null,last=0,moved=0,started=false,disposed=false;
 function clock(){return typeof performance!=='undefined'&&performance.now?performance.now():Date.now()}
 function stop(){clearInterval(timer);timer=null}
 function check(){
  if(!valid()||disposed||v.paused||v.ended){stop();return}
  if(document.hidden||v.seeking){last=Number(v.currentTime)||0;moved=clock();return}
  var t=Number(v.currentTime)||0,now=clock();
  if(Math.abs(t-last)>0.04){last=t;moved=now}
  else if(now-moved>=threshold){stop();fault('STALL')}
 }
 function playing(){
  if(disposed||!valid())return;
  last=Number(v.currentTime)||0;moved=clock();if(!timer)timer=setInterval(check,500);
  if(!started){started=true;ready()}
 }
 function visibility(){if(document.hidden)stop();else if(started&&!v.paused&&!v.ended)playing()}
 function ended(){if(!disposed&&valid()){stop();fault('ENDED')}}
 v.addEventListener('playing',playing);v.addEventListener('pause',stop);
 v.addEventListener('ended',ended);document.addEventListener('visibilitychange',visibility);
 return function(){
  disposed=true;stop();v.removeEventListener('playing',playing);v.removeEventListener('pause',stop);
  v.removeEventListener('ended',ended);document.removeEventListener('visibilitychange',visibility);
 }
}
function liveUnifiedGrid(c){
 var scope=[profileDevice,profileId,rev].join('|'),deviceToken=token,version=v3.version,direct=!!v3.direct;
 if(liveUnifiedMemory.scope!==scope){
  var stored=localRead(profileKey('wv_live_recent_v1'),[]);
  liveUnifiedMemory={scope:scope,choices:Object.create(null),extras:Object.create(null),levels:Object.create(null),
   recent:Array.isArray(stored)?stored.filter(function(i){return i&&i.kind==='live'&&i.version===version}).slice(0,40):[]}
 }
 var session=liveUnifiedMemory,data=Object.create(null),byKey=Object.create(null),totalUnified=0,cats=[],catButtons=Object.create(null),currentGroups=[],mode='',term='',displayLimit=80,selected=null,selectedRaw=null,navReturn=null,categoryFocus=null,backgroundIndex=0,backgroundBusy=false,redrawTimer=null,focusTimer=null,queued=null,activeRow=null,channelFocus=null,lastVertical=-Infinity,verticalKey='',menuOpen=false,disposed=false,previewIntent=0;
 var managed=false,playbackGeneration=0,channelStamp=0,unwatch=null,reconnectTimer=null,healthTimer=null,
  failureCount=0,faultStreak=Object.create(null),forceAttempt=Object.create(null),externalPending=false,recentHealthy=0,healthText='',resizeObserver=null;
 var shell=el('section','wvUnifiedShell'),bar=el('header','wvLiveContext'),brand=el('span','brand','Who'),headline=el('h1','','Ao vivo'),catTitle=el('span','','Ao vivo'),catTotal=el('small','',''),aside=el('div','wvLiveContextAside'),clock=el('time','');
 brand.appendChild(el('b','','Vision'));bar.appendChild(brand);headline.textContent='';headline.appendChild(catTitle);headline.appendChild(catTotal);bar.appendChild(headline);
 aside.appendChild(btn('VOLTAR Menu',function(){menu(true)}));aside.appendChild(clock);shell.appendChild(bar);
 var menuHint=el('p','wvLiveMenuHint','Pressione VOLTAR novamente para ir ao Início');menuHint.hidden=true;menuHint.setAttribute('role','status');shell.appendChild(menuHint);
 var grid=el('div','liveCinema'),left=el('aside','liveCategories'),middle=el('section','liveChannels'),right=el('section','livePreview'),categories=el('div','liveScroll'),channels=el('div','liveScroll'),status=el('p','caption','Carregando canais…');
 grid.appendChild(left);grid.appendChild(middle);grid.appendChild(right);shell.appendChild(grid);left.appendChild(categories);middle.appendChild(status);middle.appendChild(channels);
 var stage=el('div','wvPreviewStage'),badge=el('span','wvChannelQuality'),title=el('h2','','Ao vivo'),msg=el('p','caption',''),actions=el('div','wvUnifiedActions'),epg=[];
 var overlay=el('div','wvPreviewOverlay'),overlayTop=el('div','wvPreviewOverlayTop'),overlayBottom=el('div','wvPreviewOverlayBottom'),overlayLogo=el('span','wvPreviewLogo','TV'),overlayPicture=el('span','wvPreviewIdentity'),overlayHint=el('span','wvPreviewHint','OK tela cheia');
 overlay.hidden=true;overlayTop.appendChild(el('strong','','● AO VIVO'));overlayTop.appendChild(badge);overlayBottom.appendChild(overlayLogo);overlayBottom.appendChild(overlayPicture);overlayPicture.appendChild(title);overlayPicture.appendChild(overlayHint);overlay.appendChild(overlayTop);overlay.appendChild(overlayBottom);stage.appendChild(overlay);
 var schedule=el('section','wvGradeGuide'),unavailable=el('p','caption wvGradeUnavailable','Programação indisponível no momento'),nowCard=el('div','wvGradeNow'),nowHeader=el('div','wvGradeNowHeader'),remaining=el('span','wvGradeRemaining'),nowTitle=el('h3','wvGradeNowTitle'),progress=el('div','wvGradeProgress'),fill=el('span','wvGradeProgressFill'),hours=el('div','wvGradeHours'),startAt=el('time',''),endAt=el('time',''),synopsis=el('p','caption wvGradeSynopsis'),upcoming=el('section','wvGradeNext'),nextList=el('ol','');
 schedule.setAttribute('aria-label','Programação do canal em reprodução');nowHeader.appendChild(el('strong','','AGORA'));nowHeader.appendChild(remaining);nowCard.appendChild(nowHeader);nowCard.appendChild(nowTitle);progress.setAttribute('role','progressbar');progress.setAttribute('aria-label','Progresso do programa atual');progress.setAttribute('aria-valuemin','0');progress.setAttribute('aria-valuemax','100');progress.appendChild(fill);nowCard.appendChild(progress);hours.appendChild(startAt);hours.appendChild(endAt);nowCard.appendChild(hours);nowCard.appendChild(synopsis);upcoming.appendChild(el('h3','','A SEGUIR'));upcoming.appendChild(nextList);schedule.appendChild(unavailable);schedule.appendChild(nowCard);schedule.appendChild(upcoming);
 nowCard.hidden=true;upcoming.hidden=true;
 msg.setAttribute('role','status');right.appendChild(aside);right.appendChild(stage);right.appendChild(schedule);right.appendChild(msg);right.appendChild(actions);
 var fav=btn('☆ Favoritar',function(){if(!selectedRaw)return;toggleFav(selectedRaw);fav.textContent=favorite(selectedRaw)?'★ Favoritado':'☆ Favoritar';updateCounts();if(mode==='fav')display(false)});
 var guide=btn('Guia do dia',function(){if(selected)showGuide()});actions.appendChild(fav);actions.appendChild(guide);fav.setAttribute('aria-disabled','true');guide.setAttribute('aria-disabled','true');
 c.textContent='';c.appendChild(shell);document.body.classList.add('wvUnifiedLive');document.body.classList.remove('wvUnifiedMenu');
 var gradeEpg=Object.create(null),gradeController=typeof AbortController==='function'?new AbortController():null,gradeQueue=[],gradeBusy=0,gradeTimer=null,gradeCount=0,gradeSince=Date.now(),returnCategory=null;
 channels.addEventListener('scroll',scheduleRows);
 var view={valid:valid,key:keys,menu:menu,menuIsOpen:function(){return menuOpen},back:back,search:showSearch,close:endStream,adopt:adoptAuthorized,demote:demote,cancelForExternal:cancelForExternal,
  switchFull:function(item,category){var available=scheduleGroups(),g=available.groups.find(function(x){return x.key===liveUnifiedGroupKey(item)})||liveUnifiedGroupFrom(item);if(category!=null)returnCategory=String(category)===String(categoryId())?null:category;openConfirmed(g,null,true);return true},
  reloadFull:function(){
   if(!valid()||!playing||!managed||!selectedRaw)return false;
   var v=$('video'),item=selectedRaw,device=token,grant=liveReloadGrant(v,item);
   // Stop local decoding immediately without sending a competing stop request
   // for a grant which the relay is about to rotate atomically.
   startLiveReconnect(item);resetAttempt(false);cancelMediaRequests();
   if(grant)v._wvTvRelay=null;
   detachMedia(v);
   var gen=playbackGeneration,preferLibrary=v._wvMetric&&/\.js$/.test(v._wvMetric.format);
   externalPending=false;failureCount=0;faultStreak=Object.create(null);forceAttempt=Object.create(null);recentHealthy=0;healthText='';renderHealth();
   function current(){return valid()&&managed&&playbackGeneration===gen&&selectedRaw===item}
   if(!item.url){attempt(item);return true}
   renewLiveMedia(item,grant).then(function(media){
    if(!current()){if(grant)liveUnifiedRelease(media,device);return}
    item.url=media.url;if(item._wvNativeMaster&&media.master)item._wvNativeMaster=media.master;
    liveOsdAttempt(item);attach(item,gen,preferLibrary)
   }).catch(function(){
    if(grant)releaseTvRelay(grant);
    // Stale or superseded tickets can be reauthorized without a catalog or EPG reload.
    if(current())attempt(item)
   });return true
  },
  health:function(){return reconnectTimer?'reconectando':unwatch?'vigia ativo':'vigia aguardando'},scheduleGroups:scheduleGroups,shortGuide:function(i){return liveExtendedSchedule(i).then(function(result){return result?liveExtendedPrograms(result):gradeRequest(liveUnifiedGroupKey(i),i,true)})},
  dispose:function(){disposed=true;endStream();closeDayGuide(false);clearTimeout(redrawTimer);clearTimeout(gradeTimer);if(gradeController)gradeController.abort();window.removeEventListener('keyup',releaseVertical,true);window.removeEventListener('blur',releaseVertical)},failed:function(){msg.textContent='Não foi possível abrir o canal. Tente novamente.'},clock:tick,restore:restore,dialog:closeDialog,remember:remember,selectActive:function(item){if(selected&&selected.key===item._wvUnifiedKey){selectedRaw=item;paint(item)}},refresh:refreshFavorites};liveUnifiedView=view;
 function refreshFavorites(){updateCounts();if(selectedRaw)fav.textContent=favorite(selectedRaw)?'★ Favoritado':'☆ Favoritar';if(mode==='fav'&&!playing)display(false)}
 function categoryId(){var cat=cats.find(function(c){return c.key===mode});return cat?cat.id:mode}
 function categoryInfo(cat,rows){var subset=groups(rows);return {groups:subset,category:cat?cat.id:'all',name:cat?cat.name:'Todos',total:subset.length}}
 function scheduleGroups(){
  var active=playing&&returnCategory!=null?(returnCategory==='all'?categoryInfo(null,catalogRows()):null):null;
  if(playing&&returnCategory!=null&&!active){var loaded=cats.find(function(cat){return String(cat.id)===String(returnCategory)});if(loaded)active=categoryInfo(loaded,data[loaded.key]||[])}
  active=active||{groups:currentGroups.slice(),category:categoryId(),name:catTitle.textContent,total:currentGroups.length};
  return Object.assign(active,{
  categories:[{id:'all',name:'Todos',count:Object.keys(data).length===cats.length?totalUnified:null}].concat(cats.map(function(cat){return {id:cat.id,name:cat.name,count:data[cat.key]?groups(data[cat.key]).length:null}})),
  load:function(id){if(!valid())return Promise.reject(Error('Grade alterada'));var cat=cats.find(function(c){return String(c.id)===String(id)});if(cat)return load(cat).then(function(rows){return categoryInfo(cat,rows)});if(id!=='all')return Promise.reject(Error('Categoria não encontrada'));return cats.reduce(function(p,category){return p.then(function(){if(!valid())throw Error('Grade alterada');return load(category).catch(function(){return []})})},Promise.resolve()).then(function(){return categoryInfo(null,catalogRows())})}
 })}
 function valid(){return !disposed&&liveUnifiedView===view&&shell.isConnected&&active&&current==='live'&&!query&&token===deviceToken&&v3&&v3.version===version&&[profileDevice,profileId,rev].join('|')===scope}
 window.addEventListener('resize',dockGeometry);window.addEventListener('pagehide',endStream);
 window.addEventListener('keyup',releaseVertical,true);window.addEventListener('blur',releaseVertical);
 if(typeof ResizeObserver==='function'){resizeObserver=new ResizeObserver(dockGeometry);resizeObserver.observe(stage)}
 function tick(){var d=new Date();clock.dateTime=d.toISOString();clock.textContent=d.toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long'})+' · '+d.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});paintSchedule();if(!playing)scheduleRows()}
 tick();
 function forceKey(r){return liveUnifiedGroupKey(r)}
 function groups(rows){
  var extras=Object.create(null),all=rows.slice();
  rows.forEach(function(r){var key=forceKey(r);if(!extras[key]&&session.extras[key]){extras[key]=true;all=all.concat(session.extras[key])}});
  return liveUnifiedGroups(all,function(key){return session.choices[key]},itemKey)
 }
 function catalogRows(){return cats.reduce(function(out,cat){return out.concat(data[cat.key]||[])},[])}
 function liveFavs(){return Object.keys(favs).map(function(k){return favs[k]}).filter(function(r){return r&&r.kind==='live'&&r.version===version})}
 function listFor(){
  if(mode==='recent'||mode==='fav'){
   var personal=mode==='recent'?session.recent:liveFavs(),found=Object.create(null),all=catalogRows();
   all.forEach(function(r){var key=forceKey(r);(found[key]||(found[key]=[])).push(r)});
   return personal.reduce(function(out,r){return out.concat(found[forceKey(r)]||[r])},[])
  }
  if(mode==='all')return catalogRows();
  if(mode==='search'){
   var terms=term.toUpperCase().split(/\s+/).filter(Boolean);if(!terms.length)return [];
   var rows=catalogRows(),ordinal=Object.create(null);groups(rows).forEach(function(g,n){ordinal[g.key]=String(n+1)});
   return rows.reduce(function(result,i){
    var identity=forceKey(i),text=(i.name+' '+identity).toUpperCase(),number=channelNumber(i)||ordinal[identity];
    if(terms.every(function(t){return text.indexOf(t)>=0||number&&/^\d+$/.test(t)&&Number(number)===Number(t)}))result.push(Object.assign({},i,{_wvSearchNumber:number}));
    return result
   },[])
  }
  return data[mode]||[]
 }
 function updateCounts(){
  Object.keys(catButtons).forEach(function(key){
   var b=catButtons[key];
   if(key==='all')b._wvCount.textContent=Object.keys(data).length===cats.length?String(totalUnified):'…';
   else if(key==='recent')b._wvCount.textContent=String(groups(session.recent).length);
   else if(key==='fav')b._wvCount.textContent=String(groups(liveFavs()).length);
   else if(key==='search')b._wvCount.textContent=mode==='search'?String(groups(listFor()).length):'0';
   else if(data[key])b._wvCount.textContent=String(groups(data[key]).length)
  })
 }
 function catButton(key,name){var b=btn('',function(){if(key==='search'){showSearch();return}if(mode===key){var channel=focusedChannel();if(channel)liveGridFocus(channel,channels);return}setMode(key,name)},'categoryButton');
  b.dataset.category=key;var label=el('span','wvCategoryLabel'),icon={recent:'◷',fav:'★',search:'⌕'}[key];if(icon){var glyph=el('span','wvCategoryIcon',icon);glyph.setAttribute('aria-hidden','true');label.appendChild(glyph)}label.appendChild(el('span','',name));b.appendChild(label);b._wvCount=el('small','','');b.appendChild(b._wvCount);
  b.addEventListener('focus',function(){categoryFocus=b});catButtons[key]=b;categories.appendChild(b)
 }
 [['recent','Recentes'],['fav','Favoritos'],['search','Pesquisar']].forEach(function(p){catButton(p[0],p[1])});
 categories.appendChild(el('hr','wvUnifiedDivider'));catButton('all','Todos');
 function remember(item){
  var key=forceKey(item);
  var raw={kind:'live',direct:!!item.direct,id:item.id,seq:item.seq,category:item.category,group:item.group,version:item.version,name:item.name,_wvUnifiedKey:key};
  session.recent=[raw].concat(session.recent.filter(function(r){return forceKey(r)!==key})).slice(0,40);
  localWrite(profileKey('wv_live_recent_v1'),session.recent);updateCounts();
 }
 function categoryOf(i){return i.category===undefined?i.group:i.category}
 function load(cat){
  if(data[cat.key])return Promise.resolve(data[cat.key]);if(cat.flight)return cat.flight;
  function next(cursor,rows){
   if(!valid())return Promise.resolve(rows);
   var args={token:token,version:version,kind:'live',category:cat.id,after:cursor||0,limit:100};
   return boundedCheck(direct?'xtream/page':'catalog/page',args,12000).then(function(d){
    if(!valid()||d.version!==version)return rows;
    d.items.forEach(function(r){rows.push(Object.assign({},r,{version:version,direct:direct,group:cat.name}))});
    return d.next!==null&&d.next!==undefined&&d.next!==cursor?next(d.next,rows):rows
   })
  }
  cat.flight=next(0,[]).then(function(rows){if(valid()){
    data[cat.key]=rows;var index=Object.create(null);
    rows.forEach(function(row){var k=forceKey(row);(index[k]||(index[k]=[])).push(row)});
    byKey[cat.key]=index;
    if(Object.keys(data).length===cats.length)totalUnified=groups(catalogRows()).length;updateCounts()
   }cat.flight=null;return rows},function(e){cat.flight=null;throw e});
  return cat.flight
 }
 function populateAll(){
  if(!valid()||playing||backgroundBusy||backgroundIndex>=cats.length)return;
  backgroundBusy=true;var cat=cats[backgroundIndex++];
  load(cat).then(function(){
   if(valid()&&!playing&&(mode==='all'||mode==='search')){
    clearTimeout(redrawTimer);redrawTimer=setTimeout(function(){if(valid()&&!playing&&(mode==='all'||mode==='search'))display(false)},100)
   }
  }).catch(function(){}).then(function(){backgroundBusy=false;if(valid()&&!playing)setTimeout(populateAll,25)})
 }
 function setMode(key,name){
  show('detail',false);mode=key;displayLimit=80;
  catTitle.textContent=name;
  Object.keys(catButtons).forEach(function(k){catButtons[k].classList.toggle('selected',key===k);catButtons[k].setAttribute('aria-pressed',String(key===k))});
  var cat=cats.find(function(x){return x.key===key});display(false);
  if(cat&&!data[key]){
   status.textContent='Carregando canais…';
   load(cat).then(function(){if(valid()&&mode===key)display(false)}).catch(function(){if(valid()&&mode===key)status.textContent='Não foi possível carregar os canais.'})
  }else if(key==='recent'||key==='fav'){
   var pending=cats.filter(function(cat){return !data[cat.key]&&listFor().some(function(item){return String(categoryOf(item))===String(cat.id)})});
   function warmPersonal(){
    if(!valid()||playing||mode!==key||!pending.length)return;
    load(pending.shift()).then(function(){if(valid()&&!playing&&mode===key)display(false)}).catch(function(){}).then(warmPersonal)
   }
   warmPersonal()
  }
 }
 function display(refocus){
  if(!valid()||playing)return;
  var prior=document.activeElement,inChannels=channels.contains(prior),priorKey=inChannels&&prior.dataset.liveKey,currentKey=selected&&selected.key,
   priorIndex=inChannels?Array.prototype.indexOf.call(channels.children,prior):-1;
  activeRow=null;
  currentGroups=groups(listFor());catTotal.textContent=' · '+currentGroups.length+' canais';status.hidden=!!currentGroups.length;
  if(!currentGroups.length)status.textContent=(mode==='search'&&!term)?'Digite o nome de um canal.':'Nenhum canal encontrado.';
  var pool=Object.create(null),keep=[],focus=null;
  Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),function(b){pool[b.dataset.liveKey]=b});
  currentGroups.slice(0,displayLimit).forEach(function(g,index){
   var b=pool[g.key];
   if(!b){
    b=btn('',function(){openConfirmed(this._wvGroup,this,false)},'channelButton');b.dataset.liveKey=g.key;
    b._wvNumber=el('small','wvChannelCountIndex');b._wvLogo=el('span','channelArt');b._wvName=el('span','channelName');b._wvQuality=el('small','wvChannelQuality');b._wvProgram=el('small','wvChannelProgram');var labels=el('span','wvChannelText');labels.appendChild(b._wvName);labels.appendChild(b._wvProgram);
    b.appendChild(b._wvNumber);b.appendChild(b._wvLogo);b.appendChild(labels);b.appendChild(b._wvQuality);
    b.addEventListener('focus',function(){if(valid()&&!playing)channelFocus=this})
   }
   b._wvGroup=g;
   var logo=g.selected.logo||'';
   if(b._wvLogo._wvUrl!==logo){
    b._wvLogo.textContent='';b._wvLogo._wvUrl=logo;b._wvLogo.appendChild(el('span','channelFallback','TV'));
    if(logo.indexOf('https://')===0)b._wvLogo.appendChild(coverImage(logo))
   }
   b.setAttribute('aria-label',g.name);b.setAttribute('aria-pressed',String(currentKey===g.key));b.classList.toggle('selected',currentKey===g.key);if(currentKey===g.key)activeRow=b;
   b._wvNumber.textContent=channelNumber(g.selected)||g.selected._wvSearchNumber||String(index+1);b._wvName.textContent=g.name;paintRow(b);
   b._wvQuality.textContent=currentKey===g.key&&selectedRaw?liveUnifiedMeta(selectedRaw.name,selectedRaw.group||selectedRaw.category).label||g.quality:g.quality||'';
   keep.push(b);if(channels.children[index]!==b)channels.insertBefore(b,channels.children[index]||null);
   if(priorKey===g.key||refocus&&currentKey===g.key)focus=b
  });
  Array.prototype.slice.call(channels.children).forEach(function(b){if(keep.indexOf(b)<0)b.remove()});
  if(currentGroups.length>displayLimit)channels.appendChild(btn('Mais canais',function(){displayLimit+=80;display(true);var rows=channels.querySelectorAll('.channelButton');rows[Math.max(0,displayLimit-80)].focus()}));
  if(!menuOpen&&inChannels){
   if(!focus&&priorIndex>=0)focus=keep[Math.min(priorIndex,keep.length-1)];
   if(focus)liveGridFocus(focus,channels);else liveGridFocus(catButtons[mode]||catButtons.recent,categories)
  }
  var zap=currentGroups.slice(0,60).map(function(g){return liveUnifiedItem(g,g.selected,[],true)});
  if(zap.length)rememberLiveChannels(zap,{category:categoryOf(zap[0]),name:catTitle.textContent,cursor:0,stack:[],next:null});
  updateCounts();scheduleRows();
  if(!selected&&currentGroups.length){
   var first=currentGroups.find(function(g){return g.key===session.lastChannel})||currentGroups[0];
   var button=Array.prototype.find.call(channels.querySelectorAll('.channelButton'),function(b){return b.dataset.liveKey===first.key});
   openConfirmed(first,button,false);
   if(button&&!menuOpen&&(!shell.contains(document.activeElement)||document.activeElement===catButtons.recent&&currentGroups.length>1&&first.key!==currentGroups[0].key))liveGridFocus(button,channels)
  }
 }
 function focusedChannel(){return channels.contains(channelFocus)?channelFocus:channels.contains(activeRow)?activeRow:channels.querySelector('.channelButton')}
 function paint(raw){
  if(!selected)return;
  var v=$('video'),logo=String(raw.logo||'');overlay.hidden=false;title.textContent=selected.name;
  if(overlayLogo._wvUrl!==logo){overlayLogo._wvUrl=logo;overlayLogo.textContent='TV';if(homeArtUrl(logo))overlayLogo.appendChild(coverImage(logo))}
  badge.textContent=liveUnifiedMeta(raw.name,raw.group||raw.category).label||(managed&&v.readyState>=2?liveResolution(v.videoHeight):'')||'Qualidade';
  if(activeRow&&activeRow.dataset.liveKey===selected.key)activeRow._wvQuality.textContent=badge.textContent;
  fav.setAttribute('aria-disabled','false');guide.setAttribute('aria-disabled','false');fav.textContent=favorite(liveUnifiedItem(selected,raw))?'★ Favoritado':'☆ Favoritar'
 }
 function hydrate(g){
  var raw=g.selected||g.primary,cat=cats.find(function(c){return String(c.id)===String(categoryOf(raw))});
  function merge(){return groups(g.variants.concat(cat&&byKey[cat.key]&&byKey[cat.key][g.key]||[]))[0]||g}
  if(!cat||data[cat.key])return Promise.resolve(merge());
  return load(cat).then(merge).catch(function(){return g})
 }
 function variantOrder(g){
  var key=session.choices[g.key],preferred=g.variants.find(function(candidate){return itemKey(candidate)===key});
  return (preferred?[preferred]:[]).concat(g.variants.filter(function(candidate){return candidate!==preferred}))
 }
 function dockGeometry(){
  if(!valid()||!selected||playing||!$('play').classList.contains('wvLiveDocked'))return;
  var rect=stage.getBoundingClientRect(),root=$('play');
  root.style.setProperty('--wv-slot-x',rect.left+'px');root.style.setProperty('--wv-slot-y',rect.top+'px');
  root.style.setProperty('--wv-slot-w',rect.width+'px');root.style.setProperty('--wv-slot-h',rect.height+'px')
 }
 function titleFor(item){
  $('playTitle').textContent=item.name;updateMarathonToggle();
  $('playFav').textContent=favorite(item)?'★ Favoritado':'☆ Favoritar';
  if(playing){startLiveInfo(item);updateCinema()}
 }
 function showDocked(){
  var root=$('play'),v=$('video');playing=false;
  closeLiveQuality(false);closeLiveEpg(false);closeLiveGuide(false);clearCinemaIdle();clearLiveInfo();
  root.classList.remove('cinemaMode','mediaBlocked');root.classList.add('wvLiveDocked');
  show('catalog',true);show('play',true);v.controls=false;v.tabIndex=-1;
  v.setAttribute('aria-label','Prévia: '+(selected?selected.name:'Ao vivo'));dockGeometry()
 }
 function promote(){
  if(!valid()||!selected||!selectedRaw)return false;
  var root=$('play'),v=$('video');closeDayGuide(false);
  root.classList.remove('wvLiveDocked');playing=true;chosen=selectedRaw;
  show('catalog',false);show('detail',false);show('play',true);
  v.tabIndex=0;v.removeAttribute('aria-label');v.classList.remove('hidden');
  var zap=currentGroups.slice(0,60).map(function(g){return liveUnifiedItem(g,g.selected,[],true)});
  if(!zap.some(function(row){return liveUnifiedGroupKey(row)===selected.key}))zap.unshift(selectedRaw);
  rememberLiveChannels(zap,{category:categoryOf(selectedRaw),name:catTitle.textContent,cursor:0,stack:[],next:null});
  if(epg.length)rememberLiveInfo(chosen,epg);
  titleFor(chosen);v.focus();renderHealth();return true
 }
 function demote(){
  if(!valid()||!playing||!selected)return false;
  cancelLivePendingZap();var reopen=externalPending;
  if(reopen){externalPending=false;playSerial++;cancelMediaRequests()}
  showDocked();if(reopen&&selectedRaw)attempt(selectedRaw);if(returnCategory==null&&mode==='fav'&&selectedRaw&&!favorite(selectedRaw))returnCategory=categoryOf(selectedRaw);if(returnCategory!=null){var nextCategory=returnCategory;returnCategory=null;var cat=cats.find(function(c){return String(c.id)===String(nextCategory)});if(cat)setMode(cat.key,cat.name);else if(nextCategory==='all')setMode('all','Todos')}
  var index=currentGroups.findIndex(function(g){return g.key===selected.key});
  if(index>=displayLimit){displayLimit=Math.ceil((index+1)/80)*80;display(false)}
  var row=Array.prototype.find.call(channels.querySelectorAll('.channelButton'),function(b){return b.dataset.liveKey===selected.key});
  var target=row||catButtons[mode]||catButtons.recent;
  liveGridFocus(target,row?channels:categories);dockGeometry();renderHealth();populateAll();return true
 }
 function renderHealth(){
  var message=healthText||'';
  msg.textContent=message;
  var full=$('playMsg');full.textContent=playing?message:'';full.classList.toggle('wvManagedReconnecting',playing&&!!message)
 }
 function resetAttempt(release){
  playbackGeneration++;clearTimeout(reconnectTimer);clearTimeout(healthTimer);
  reconnectTimer=healthTimer=null;if(unwatch)unwatch();unwatch=null;
  if(release){cancelMediaRequests();return detachMedia($('video'))}
 }
 function endStream(){
  clearLiveReconnect();if(managed){resetAttempt(true);managed=false}
  healthText='';var root=$('play');root.classList.remove('wvLiveDocked');$('playMsg').classList.remove('wvManagedReconnecting');
  window.removeEventListener('resize',dockGeometry);window.removeEventListener('pagehide',endStream);
  if(resizeObserver)resizeObserver.disconnect();
 }
 function cancelForExternal(){
  if(managed){externalPending=true;resetAttempt(false);healthText='';renderHealth()}
 }
 function channelNumber(item){var raw=item&&(item.number!=null?item.number:item.num!=null?item.num:item.channel_number);return /^\d{1,8}$/.test(String(raw))?String(raw):''}
 function gradeRequest(groupKey,item,priority){
  if(!item||!item.direct||!valid())return Promise.resolve([]);
  var t=Date.now(),entry=gradeEpg[groupKey];
  if(entry&&(entry.promise||t-entry.at<60000)){
   if(priority&&entry.promise){var queued=gradeQueue.findIndex(function(j){return j.entry===entry});if(queued>=0){var task=gradeQueue.splice(queued,1)[0];task.priority=true;gradeQueue.unshift(task)}}
   return entry.promise||Promise.resolve(entry.rows)
  }
  var keys=Object.keys(gradeEpg);if(keys.length>=100){keys.filter(function(key){return !gradeEpg[key].promise}).sort(function(a,b){return gradeEpg[a].at-gradeEpg[b].at}).slice(0,keys.length-90).forEach(function(key){delete gradeEpg[key]})}
  entry={rows:[],at:t};gradeEpg[groupKey]=entry;
  entry.promise=new Promise(function(done){var task={key:groupKey,item:item,entry:entry,done:done,priority:priority};if(priority)gradeQueue.unshift(task);else gradeQueue.push(task)});
  pumpGradeEpg();return entry.promise||Promise.resolve(entry.rows)
 }
 function pumpGradeEpg(){
  while(valid()&&gradeBusy<2&&gradeQueue.length){
   var job=gradeQueue.shift();if(!job.priority&&Date.now()-gradeSince>=60000){gradeSince=Date.now();gradeCount=0}
   if(!job.priority&&gradeCount>=22){job.entry.promise=null;job.done([]);delete gradeEpg[job.key];continue}
   if(!job.priority)gradeCount++;gradeBusy++;
   (function(j){boundedCheck('xtream/epg',{token:deviceToken,version:version,category:j.item.category,id:j.item.id},8000,gradeController&&gradeController.signal).then(normalizeLiveInfo,function(){return []}).then(function(rows){gradeBusy--;j.entry.rows=rows;j.entry.at=Date.now();j.entry.promise=null;j.done(rows);if(valid())pumpGradeEpg()})})(job)
  }
 }
 function paintRow(b){
  if(!b||!b._wvGroup)return;var entry=gradeEpg[b._wvGroup.key],program=liveProgramWindow(selected&&selected.key===b._wvGroup.key&&epg.length?epg:entry&&entry.rows).current,text=program?(program.title||'Programa sem título')+' · '+liveTime(program.start)+' – '+liveTime(program.end):'Programação indisponível no momento';
  if(b._wvProgram.textContent!==text)b._wvProgram.textContent=text
 }
 function scheduleRows(){
  clearTimeout(gradeTimer);gradeTimer=setTimeout(function(){
   if(!valid()||playing)return;
   var frame=channels.getBoundingClientRect(),count=0,clock=Date.now();
   if(clock-gradeSince>=60000){gradeSince=clock;gradeCount=0}
   if(gradeCount>=22)return;
   Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),function(button){
    if(!button._wvGroup)return;var r=button.getBoundingClientRect();if(r.bottom<=frame.top||r.top>=frame.bottom)return;
    var group=button._wvGroup,entry=gradeEpg[group.key],row=group.selected||group.primary;paintRow(button);
    if(!row.direct||selected&&selected.key===group.key||count>=8||entry&&(entry.promise||clock-entry.at<60000))return;
    count++;gradeRequest(group.key,row,false).then(function(){if(valid()&&button.isConnected&&button._wvGroup.key===group.key)paintRow(button)})
   });
   if(count>=8)scheduleRows()
  },140)
 }
 function paintSchedule(){
  var model=liveProgramWindow(epg),current=model.current,next=model.next,at=model.at;
  unavailable.hidden=!!(current||next.length);nowCard.hidden=!current;upcoming.hidden=!next.length;
  if(current){
   var pct=Math.max(0,Math.min(100,Math.floor((at-current.start)*100/(current.end-current.start))));
   remaining.textContent='faltam '+Math.max(1,Math.ceil((current.end-at)/60))+' min';nowTitle.textContent=current.title||'Programa sem título';
   startAt.textContent=scheduleClock(current.start_label,current.start);endAt.textContent=scheduleClock(current.end_label,current.end);progress.setAttribute('aria-valuenow',String(pct));fill.style.width=pct+'%';
   synopsis.textContent=current.description||'';synopsis.hidden=!current.description
  }
  var key=next.map(function(p){return p.start+'|'+p.end+'|'+p.title}).join('\n');if(nextList._wvKey!==key){
   nextList._wvKey=key;nextList.textContent='';
   next.forEach(function(p){var line=el('li',''),name=el('strong','',p.title||'Programa sem título');line.appendChild(el('time','',scheduleClock(p.start_label,p.start)));line.appendChild(name);line.appendChild(el('small',''));nextList.appendChild(line)})
  }
  next.forEach(function(p,index){
   var minutes=Math.max(1,Math.ceil((index===0?p.start-at:p.end-p.start)/60));
   var text=(index===0?'em ':'')+(minutes>=60?Math.floor(minutes/60)+' h '+String(minutes%60).padStart(2,'0')+' min':minutes+' min');
   nextList.children[index].lastElementChild.textContent=text
  });
 }
 function playEPG(item,stamp){
  var key=selected&&selected.key;epg=[];paintSchedule();
  if(!key||!item||!item.direct)return;
  // This is the exact same coalesced request the guide and fullscreen use.
  // It starts independently of the relay; a network failure can still
  // leave the fast short-program subtitle available.
  liveExtendedSchedule(item).then(function(result){return result?liveExtendedPrograms(result):gradeRequest(key,item,true)}).then(function(rows){
   if(!valid()||channelStamp!==stamp)return;
   epg=rows;var entry=gradeEpg[key];if(!entry||!entry.promise)gradeEpg[key]={rows:rows,at:Date.now()};rememberLiveInfo(item,rows);paintSchedule();paintRow(activeRow);
   var guide=$('wvDayGuide'),program=liveProgramWindow(rows).current;if(guide&&program)guide._wvShort=program
  })
 }
 function onScreenItem(raw){
  selectedRaw=raw;paint(raw);
  if(playing){chosen=raw;titleFor(raw)}
 }
 function openConfirmed(g,button,asFull){
  if(!valid()||!g||playing&&!asFull)return;
  if(selected&&selected.key===g.key&&selectedRaw&&!playing&&!asFull){
   var video=$('video');if(video.paused&&video._wvMetric&&video._wvMetric.failure==='AUTOPLAY'){var promise=video.play();if(promise&&promise.catch)promise.catch(function(){});return}
   promote();return
  }
  clearLiveReconnect();var stamp=++channelStamp;resetAttempt(true);externalPending=false;managed=true;failureCount=0;faultStreak=Object.create(null);forceAttempt=Object.create(null);recentHealthy=0;healthText='';selected=g;session.lastChannel=g.key;
  closeDayGuide(false);title.textContent=g.name;
  if(activeRow&&activeRow!==button){activeRow.classList.remove('selected');activeRow.setAttribute('aria-pressed','false')}
  activeRow=button;if(button){button.classList.add('selected');button.setAttribute('aria-pressed','true')}
  var raw=variantOrder(g)[0];
  if(!raw)return;
  session.lastCategory=raw.category===undefined?raw.group:raw.category;selectedRaw=liveUnifiedItem(g,raw);if(!asFull)showDocked();
  onScreenItem(selectedRaw);renderHealth();
  // Resolve playback first; EPG runs independently and never gates /play.
  attempt(raw);
  playEPG(raw,stamp)
 }
 function adoptAuthorized(item){
  if(!managed||!valid())return false;
  var newKey=liveUnifiedGroupKey(item);
  if(!selected||newKey!==selected.key){
   selected=currentGroups.find(function(g){return g.key===newKey})||liveUnifiedGroupFrom(item);
   title.textContent=selected.name||item.name;
   if(activeRow){activeRow.classList.remove('selected');activeRow.setAttribute('aria-pressed','false')}
   activeRow=Array.prototype.find.call(channels.querySelectorAll('.channelButton'),function(b){return b.dataset.liveKey===newKey})||null;
   if(activeRow){activeRow.classList.add('selected');activeRow.setAttribute('aria-pressed','true')}
  }else if(item._wvUnifiedVariants)selected.variants=item._wvUnifiedVariants;
  resetAttempt(true);externalPending=false;failureCount=0;faultStreak=Object.create(null);recentHealthy=0;healthText='';renderHealth();
  var gen=playbackGeneration;onScreenItem(item);
  if(typeof liveOsdAttached==='function')liveOsdAttached(item);
  attach(item,gen,false);
  playEPG(item,++channelStamp);return true
 }
 function attempt(raw){
  var gen=playbackGeneration,deviceToken=token;
  function current(){return valid()&&managed&&gen===playbackGeneration}
  if(!current())return;
  if(typeof liveOsdAttempt==='function')liveOsdAttempt(raw);
  liveUnifiedAuthorize(raw,current).then(function(d){
   if(!current()){liveUnifiedRelease(d,deviceToken);return}
   if(!d||!d.url){recover(raw,gen,'NETWORK');return}
   var item=Object.assign(liveUnifiedItem(selected,raw),{url:d.url,viewTicket:d.view_ticket,relayTicket:d.relay_ticket,_wvNativeMaster:d._wvNativeMaster,_wvNativeLevel:d._wvNativeLevel});
   if(!selectedRaw||itemKey(selectedRaw)!==itemKey(item))onScreenItem(item);
   else{Object.assign(selectedRaw,item);item=selectedRaw}
   attach(item,gen,!!forceAttempt[itemKey(item)]);
  }).catch(function(){if(current())recover(raw,gen,'NETWORK')})
 }
 function attach(item,gen,force){
  var v=$('video'),started=false,profile=liveBufferProfile();
  var loading=v._wvLoading;
  if(loading)mediaLoadingState(v,'ready');v.classList.remove('hidden');
  function current(){return valid()&&managed&&gen===playbackGeneration}
  function ready(){
   if(!current()||started)return;started=true;recentHealthy=Date.now();clearLiveReconnect();if(typeof liveOsdReady==='function')liveOsdReady(item);
   clearTimeout(healthTimer);healthText='';renderHealth();paint(item);remember(item);
   if(item.viewTicket&&item.direct){var ticket=item.viewTicket;item.viewTicket=null;directPost('view',{ticket:ticket}).catch(function(){})}
  }
  attachMedia(v,item.url,true,function(text){
   if(current()&&v._wvMetric&&v._wvMetric.failure==='AUTOPLAY'){healthText=text;renderHealth()}
  },function(){
   if(current())recover(item,gen,v._wvMetric&&v._wvMetric.failure||'NETWORK')
  },force,{managedLive:true,liveProfile:profile,startupLimit:profile.timeoutMs,hlsChoice:liveUnifiedHlsChoice(item)});
  if(current())unwatch=liveWatchdog(v,current,profile.stallMs,function(reason){recover(item,gen,reason)},ready);
 }
 function recover(raw,gen,reason){
  if(!valid()||!managed||gen!==playbackGeneration)return;
  if(typeof liveOsdFailure==='function')liveOsdFailure(raw,reason);
  var v=$('video'),key=itemKey(raw),native=v._wvMetric&&/nativo/.test(v._wvMetric.format);
  if(recentHealthy&&Date.now()-recentHealthy>15000){failureCount=0;faultStreak=Object.create(null)}
  recentHealthy=0;failureCount++;faultStreak[key]=(faultStreak[key]||0)+1;
  if(native&&['DECODE','FORMAT','START','TIMEOUT'].indexOf(reason)>=0)forceAttempt[key]=true;
  if(typeof liveBufferFault==='function')liveBufferFault();
  var released=resetAttempt(true),nextGen=playbackGeneration,next=raw;
  // A manual quality that failed is still eligible for a fast retry; then
  // use the next stable sibling. Once all fail, keep a bounded short backoff.
  if(faultStreak[key]>=2&&selected){
   next=selected.variants.find(function(candidate){return itemKey(candidate)!==key&&(faultStreak[itemKey(candidate)]||0)<2})||raw
  }
  healthTimer=setTimeout(function(){if(valid()&&managed&&nextGen===playbackGeneration){healthText='Reconectando…';renderHealth()}},800);
  var delay=[150,600,1000,2000,3000][Math.min(4,failureCount-1)];
  reconnectTimer=setTimeout(function(){
   if(!valid()||!managed||nextGen!==playbackGeneration)return;
   Promise.race([Promise.resolve(released),new Promise(function(done){setTimeout(done,220)})]).then(function(){
    if(valid()&&managed&&nextGen===playbackGeneration)attempt(next)
   })
  },delay)
 }
 function restore(){return demote()}
 function menu(open){
  if(!valid()||playing)return false;
  if(open===menuOpen)return true;
  menuOpen=open;menuHint.hidden=!open;document.body.classList.toggle('wvUnifiedMenu',open);
  releaseVertical();
  if(open){
   navReturn=document.activeElement;liveGridFocus($('topNav').querySelector('[data-nav=live]'))
  }else{
   if($('searchShortcut').getAttribute('aria-expanded')==='true')setSearchOpen(false);
   var target=shell.contains(navReturn)&&usableFocus(navReturn)?navReturn:focusedChannel()||catButtons[mode]||catButtons.recent;
   if(target)liveGridFocus(target,target.closest('.liveScroll'));
   navReturn=null
  }
  dockGeometry();return true
 }
 function back(){
  if(closeDialog())return true;
  if($('searchShortcut').getAttribute('aria-expanded')==='true'){
   setSearchOpen(false);liveGridFocus($('searchShortcut'));return true
  }
  if(!menuOpen)return menu(true);
  // The same routing path used by the Home tab disposes the watchdog,
  // releases the preview relay and remounts the existing Home snapshot.
  go('home');liveGridFocus($('topNav').querySelector('[data-nav=home]'));return true
 }
 function closeDayGuide(restore){
  var sheet=$('wvDayGuide');if(!sheet)return false;
  if(sheet._wvAbort)sheet._wvAbort.abort();
  clearTimeout(sheet._wvTimer);sheet.remove();
  if(restore&&valid()&&guide.isConnected)liveGridFocus(guide);
  return true
 }
 function closeDialog(){
  if(typeof liveScheduleRemote==='function'&&$('wvEpgFull')&&closeLiveEpg(true))return true;
  if(closeDayGuide(true))return true;
  var dialog=shell.querySelector('.wvUnifiedDialog');if(!dialog)return false;
  var previous=dialog._wvPrevious;dialog.remove();
  if(previous===$('searchShortcut'))previous.setAttribute('aria-expanded','false');
  if(previous&&previous.isConnected)liveGridFocus(previous,previous.closest('.liveScroll'));return true
 }
 function showGuide(){
  if(!valid()||!selected)return;
  if($('wvDayGuide'))return;
  closeDialog();
  var item=selectedRaw||selected.selected||selected.primary;if(typeof openLiveSchedule==='function'){openLiveSchedule(item,guide);return}var initial=epg.slice(),controller=typeof AbortController==='function'?new AbortController():null;
  var sheet=el('div','wvDayGuide');sheet.id='wvDayGuide';sheet.setAttribute('role','dialog');sheet.setAttribute('aria-modal','true');sheet.setAttribute('aria-label','Guia do dia');sheet._wvAbort=controller;
  var panel=el('section','wvDayGuidePanel'),head=el('header','wvDayGuideHead'),heading=el('div',''),title=el('h2','','Guia do dia · '+selected.name),date=el('p','','Hoje, '+new Date().toLocaleDateString('pt-BR')),close=btn('VOLTAR Fechar',function(){closeDayGuide(true)});
  heading.appendChild(title);heading.appendChild(date);head.appendChild(heading);head.appendChild(close);
  var message=el('p','wvDayStatus','Carregando guia do dia…'),list=el('section','wvDayPrograms');message.setAttribute('role','status');list.setAttribute('aria-label','Programas do dia');list.setAttribute('aria-busy','true');
  panel.appendChild(head);panel.appendChild(message);panel.appendChild(list);sheet.appendChild(panel);document.body.appendChild(sheet);close.focus();
  function draw(result){
   if(!valid()||$('wvDayGuide')!==sheet)return;
   clearTimeout(sheet._wvTimer);list.setAttribute('aria-busy','false');
   var t=Date.now()/1000,entries=result&&Array.isArray(result.programs)?result.programs:[],currentButton=null;
   if(!entries.some(function(row){return row.start<=t&&t<row.end})){
    var earlier=sheet._wvShort||initial.find(function(row){return row.start<=t&&t<row.end});
    if(earlier)entries=entries.concat([earlier])
   }
   entries=entries.filter(function(row){return Number.isFinite(row.start)&&Number.isFinite(row.end)&&row.start<row.end}).sort(function(a,b){return a.start-b.start});
   if(result&&typeof result.date==='string'&&/^\d{4}-\d\d-\d\d$/.test(result.date))date.textContent='Hoje, '+result.date.split('-').reverse().join('/');
   message.textContent=result&&result.status==='available'?'':'Programação completa indisponível para este canal na lista';
   if(result&&result.status==='partial')message.textContent+=' · horários parciais do provedor';
   list.textContent='';
   entries.forEach(function(row){
    var current=row.start<=t&&t<row.end,card=btn('',function(){},'wvDayProgram'+(current?' wvDayNow':''));
    card.appendChild(el('span','wvDayTime',(row.start_label||liveTime(row.start))+' - '+(row.end_label||liveTime(row.end))));
    card.appendChild(el('strong','',row.title||'Programa sem título'));
    if(current){card.appendChild(el('span','wvDayNowBadge','AGORA'));card.setAttribute('aria-current','true');if(!currentButton)currentButton=card}
    if(row.description)card.appendChild(el('span','wvDayDescription',row.description.length>220?row.description.slice(0,217)+'…':row.description));
    list.appendChild(card)
   });
   if(document.activeElement===close&&list.firstChild)liveGridFocus(currentButton||list.firstChild,list);
  }
  if(!item||!item.direct){draw(null);return}
  var zone=null;try{zone=Intl.DateTimeFormat().resolvedOptions().timeZone}catch(e){}
  sheet._wvTimer=setTimeout(function(){if(controller)controller.abort();draw(null)},14000);
  post('xtream/epg',{token:deviceToken,version:version,category:item.category,id:item.id,day:true,
   timezone:zone,offset_minutes:-new Date().getTimezoneOffset()},controller&&controller.signal).then(draw,function(){if(!controller||!controller.signal.aborted)draw(null)})
 }
 function showSearch(opener){
  closeDialog();var dialog=el('form','wvUnifiedDialog');dialog.setAttribute('role','dialog');dialog.setAttribute('aria-label','Pesquisar canais');dialog._wvPrevious=opener||catButtons.search;
  if(dialog._wvPrevious===$('searchShortcut'))dialog._wvPrevious.setAttribute('aria-expanded','true');dialog.appendChild(el('h2','','Pesquisar canais'));
  var input=el('input','search');input.type='search';input.value=term;input.placeholder='Nome ou número do canal';input.setAttribute('aria-label','Nome ou número do canal');dialog.appendChild(input);
  var submit=el('button','primary','Pesquisar');submit.type='submit';dialog.appendChild(submit);var cancel=btn('Cancelar',closeDialog);cancel.type='button';dialog.appendChild(cancel);dialog.onsubmit=function(e){e.preventDefault();term=input.value.trim();closeDialog();setMode('search','Pesquisa');if(menuOpen)menu(false);var first=channels.querySelector('.channelButton');if(first)liveGridFocus(first,channels)};
  shell.appendChild(dialog);input.focus()
 }
 function releaseVertical(e){
  if(!e||e.type==='blur'||normalizedRemoteKey(e)===verticalKey){verticalKey='';lastVertical=-Infinity}
 }
 function verticalStep(e,key){
  var at=typeof performance!=='undefined'&&performance.now?performance.now():Date.now();
  if(e.repeat&&key===verticalKey&&at-lastVertical<96)return false;
  verticalKey=key;lastVertical=at;return true
 }
 function neighbor(a,step){
  var node=a;
  do{node=step>0?node.nextElementSibling:node.previousElementSibling}while(node&&(node.tagName!=='BUTTON'||node.hidden||node.disabled));
  return node
 }
 function keys(e,key){
  if(!valid()||playing||!$('settingsModal').classList.contains('hidden')||!$('detail').classList.contains('hidden'))return false;
  var a=document.activeElement,day=$('wvDayGuide'),dialog=shell.querySelector('.wvUnifiedDialog');
  if(typeof liveScheduleRemote==='function'&&$('wvEpgFull'))return liveScheduleRemote(e,key);
  if(day){
   var programs=day.querySelector('.wvDayPrograms'),close=day.querySelector('.wvDayGuideHead button');
   if(key==='ArrowDown'||key==='ArrowUp'){
    if(verticalStep(e,key)){
     var next=programs.contains(a)?neighbor(a,key==='ArrowDown'?1:-1):(key==='ArrowDown'?programs.firstElementChild:programs.lastElementChild);
     if(next)liveGridFocus(next,programs);else if(key==='ArrowUp')liveGridFocus(close)
    }
    return true
   }
   if(key==='Tab'){
    var controls=focusTargets(day),idx=controls.indexOf(a),next=controls[(Math.max(0,idx)+(e.shiftKey?-1:1)+controls.length)%controls.length];
    if(next)liveGridFocus(next,programs.contains(next)?programs:null);return true
   }
   if(key==='Enter'&&!e.repeat&&a===close)closeDayGuide(true);
   return true
  }
  if(dialog){if(a&&a.tagName==='INPUT'&&key==='Enter')return false;if(a&&a.tagName==='INPUT'&&['ArrowLeft','ArrowRight'].indexOf(key)>=0)return false;return liveMenuKey(e,focusTargets(dialog))}
  if(menuOpen){
   if(key==='ArrowDown'){if(!e.repeat)menu(false);return true}
   if(/^Arrow(Left|Right)$/.test(key)&&a!==$('search')){
    var header=document.querySelector('.top'),options=focusTargets(header);
    // The open Home bar owns Left/Right, even if focus was replaced.
    if(options.indexOf(a)<0){liveGridFocus($('topNav').querySelector('[data-nav=live]'));return true}
    return liveMenuKey(e,options)
   }
   if(key==='Enter'&&a&&a.dataset.nav==='live'){if(!e.repeat)menu(false);return true}
   return false
  }
  if(!shell.contains(a)){
   if(!/^Arrow/.test(key))return false;
   a=focusedChannel()||catButtons[mode]||catButtons.recent;
   if(!a)return true;
   liveGridFocus(a,a.closest('.liveScroll'))
  }
  if(key==='Enter'&&a.tagName==='BUTTON'){
   if(!e.repeat)a.click();
   return true
  }
  if(!/^Arrow/.test(key))return false;
  var col=a.closest('.liveCategories,.liveChannels,.livePreview');
  if(!col)return false;
  if(col===right){
   if(key==='ArrowRight'&&a===fav)liveGridFocus(guide);
   else if(key==='ArrowLeft'&&a===guide)liveGridFocus(fav);
   else if(key==='ArrowLeft')liveGridFocus(focusedChannel(),channels);
   else if(key==='ArrowUp'&&!e.repeat)menu(true);
   else if(key==='ArrowDown'&&a===fav)liveGridFocus(guide);
   return true
  }
  if(key==='ArrowUp'||key==='ArrowDown'){
   if(!verticalStep(e,key))return true;
   var next=neighbor(a,key==='ArrowDown'?1:-1);
   if(next)liveGridFocus(next,col===middle?channels:categories);
   else if(key==='ArrowUp'&&!e.repeat)menu(true);
   return true
  }
  if(col===left&&key==='ArrowRight')liveGridFocus(focusedChannel(),channels);
  if(col===middle&&key==='ArrowLeft')liveGridFocus(catButtons[mode]||categoryFocus||catButtons.recent,categories);
  if(col===middle&&key==='ArrowRight')liveGridFocus(fav);
  return true
 }
 var source=direct?boundedCheck('xtream/categories',{token:token,version:version,kind:'live'},10000):Promise.resolve((v3.groups||[]).filter(function(g){return g.kind==='live'}).map(function(g){return {id:g.category,name:g.category}}));
 source.then(function(items){
  if(!valid())return;
  cats=items.map(function(row,n){return {id:row.id,name:row.name,key:'cat-'+n}});
  cats.forEach(function(cat){catButton(cat.key,cat.name)});
  if(cats.length){var initial=cats.find(function(cat){return cat.id===session.lastCategory})||cats[0];setMode(initial.key,initial.name);setTimeout(populateAll,25)}else setMode('all','Todos');
  if(!menuOpen&&!shell.contains(document.activeElement))liveGridFocus(catButtons.recent,categories)
 }).catch(function(){if(valid())status.textContent='Não foi possível listar os canais.'})
}
function liveQualitySiblings(item,rows){
 var unified=!!item._wvUnifiedKey,origin=liveQualityName(item.name),seen=Object.create(null),labels=Object.create(null),key=itemKey(item);
 if(unified)rows=(item._wvUnifiedVariants||[]).concat(rows);
 return [item].concat(rows.slice().sort(function(a,b){
  return Number(b.category===item.category)-Number(a.category===item.category)
 })).filter(function(candidate){
  if(candidate.kind!=='live'||candidate.version!==item.version||!!candidate.direct!==!!item.direct)return false;
  var identity=itemKey(candidate),q=liveQualityName(candidate.name);
  if(seen[identity]||(unified?liveUnifiedGroupKey(candidate)!==item._wvUnifiedKey:q.base!==origin.base))return false;
  if(!unified&&identity!==key&&(!q.label&&!origin.label||labels[q.label]))return false;
  seen[identity]=true;labels[q.label]=true;return true;
 }).map(function(candidate){
  var q=unified?liveUnifiedMeta(candidate.name,candidate.group||candidate.category):liveQualityName(candidate.name),selected=itemKey(candidate)===key;
  return {key:itemKey(candidate),item:candidate,rank:q.rank||q.height||0,selected:selected,stable:item._wvUnifiedStable===itemKey(candidate),label:q.label||(selected?liveResolution($('video').videoHeight):'')||'Origem'};
 }).sort(function(a,b){return b.rank-a.rank||a.label.localeCompare(b.label)});
}
function liveQualityLevels(v){
 var engine=v._wvMediaEngine;
 if(!engine||!Array.isArray(engine.levels)||engine.levels.length<2)return [];
 var levels=engine.levels.map(function(level,n){
  var height=Number(level.height)||0,rate=Number(level.bitrate)||0;
  return {key:'hls:'+n,level:n,rank:height,rate:rate,label:height?height+'p':Math.round(rate/1000)+' kbps',selected:engine.manualLevel===n};
 }).sort(function(a,b){return b.rank-a.rank||b.rate-a.rate});
 levels.forEach(function(level){
  if(level.rank&&levels.filter(function(l){return l.rank===level.rank}).length>1)level.label+=' · '+Math.round(level.rate/1000)+' kbps';
 });
 return [{key:'auto',level:-1,label:'Automático',selected:engine.autoLevelEnabled}].concat(levels)
}
// Some TV engines expose neither Hls.js levels nor a manual native API.
// For a master with self-contained A/V renditions, a fresh authorized relay
// ticket lets the native player play one rendition without changing engines.
function nativeLiveVariants(manifest,master,ticket){
 if(!/^#EXTM3U(?:\r?\n)/.test(manifest))return [];
 var pending=null,levels=[],unsafe=false;
 manifest.split(/\r?\n/).forEach(function(line){
  line=line.trim();
  if(line.indexOf('#EXT-X-STREAM-INF:')===0){
   var attrs=line.slice(18),size=/(?:^|,)RESOLUTION=\d+x(\d+)(?:,|$)/i.exec(attrs),rate=/(?:^|,)BANDWIDTH=(\d+)(?:,|$)/i.exec(attrs);
   if(/(?:^|,)(?:AUDIO|VIDEO|SUBTITLES|CLOSED-CAPTIONS)=(?!"?NONE(?:,|$))/i.test(attrs))unsafe=true;
   pending={rank:size?Number(size[1]):0,rate:rate?Number(rate[1]):0};
   return
  }
  if(!pending||!line||line.charAt(0)==='#')return;
  try{
   var uri=new URL(line,master),base=new URL(master);
   if(uri.protocol===base.protocol&&/^https?:$/.test(uri.protocol)&&
      (!ticket||uri.origin===base.origin&&uri.pathname.indexOf('/api/device/tv-media/'+ticket+'/')===0)&&
      levels.length<64&&(pending.rank||pending.rate)){
    pending.key='native:'+pending.rank+':'+pending.rate;pending.url=uri.href;
    if(!levels.some(function(l){return l.key===pending.key}))levels.push(pending)
   }
  }catch(e){}
  pending=null
 });
 if(unsafe){var blocked=[];blocked.externalRenditions=true;return blocked}
 return levels.sort(function(a,b){return b.rank-a.rank||b.rate-a.rate})
}
function readNativeLiveVariants(url,signal){
 return fetch(url,{signal:signal,cache:'no-store'}).then(function(r){
  if(!r.ok||!r.body||!r.body.getReader)throw Error('Manifesto indisponível');
  var reader=r.body.getReader(),decoder=new TextDecoder(),size=0,text='';
  function next(){return reader.read().then(function(chunk){
   if(chunk.done)return nativeLiveVariants(text+decoder.decode(),r.url||url,tvRelayTicket(url));
   size+=chunk.value.byteLength;if(size>262144){reader.cancel();throw Error('Manifesto muito grande')}
   text+=decoder.decode(chunk.value,{stream:true});return next()
  })}
  return next()
 })
}
function closeLiveQuality(restore){
 var panel=$('wvQualityDialog');if(!panel)return false;
 if(panel._wvAbort)panel._wvAbort.abort();
 panel.remove();if(restore)liveMenuReturn(panel);
 return true
}
function openLiveQuality(){
 if(!active||!playing||!cinemaOnly||!chosen||chosen.kind!=='live'||liveZapBusy||liveQualitySwitching||$('wvQualityDialog'))return;
 var item=chosen,v=$('video'),scope={token:token,version:rev,device:profileDevice,profile:profileId},rows=liveZapValid()?liveZapRows.slice():[];
 var controller=typeof AbortController==='function'?new AbortController():null;
 closeLiveGuide(false);closeLiveEpg(false);enterLiveControls();
 var panel=el('section','wvQualityDialog');panel.id='wvQualityDialog';panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');panel.setAttribute('aria-labelledby','wvQualityTitle');panel._wvReturnFocus=$('wvQualityButton');panel._wvAbort=controller;
 var heading=el('h2','','Selecionar qualidade');heading.id='wvQualityTitle';panel.appendChild(heading);
 var summary=el('p','caption','Buscando qualidades…');summary.setAttribute('role','status');panel.appendChild(summary);
 var list=el('div','wvQualityChoices');panel.appendChild(list);
 var cancel=btn('Cancelar',function(){closeLiveQuality(true)});panel.appendChild(cancel);$('play').appendChild(panel);
 var searchDone=false,searchFailed=false,renderKey='',nativeLevels=[],nativeProbed=false,nativeLoading=false,nativeUnavailable=false;
 function valid(){
  return $('wvQualityDialog')===panel&&active&&playing&&chosen===item&&token===scope.token&&rev===scope.version&&profileDevice===scope.device&&profileId===scope.profile
 }
 function draw(){
  if(!valid())return;
  var options=liveQualitySiblings(item,rows),levels=options.length===1?liveQualityLevels(v):[];
  if(!levels.length&&options.length===1&&v._wvMetric&&v._wvMetric.format==='HLS nativo'){
   if(!nativeProbed&&typeof TextDecoder==='function'){
    nativeProbed=true;nativeLoading=true;
    readNativeLiveVariants(item._wvNativeMaster||item.url,controller&&controller.signal).then(function(levels){
     nativeLoading=false;nativeUnavailable=!!levels.externalRenditions;nativeLevels=levels;draw()
    }).catch(function(){nativeLoading=false;nativeUnavailable=true;draw()})
   }
   if(nativeLevels.length>1)levels=[{key:'native:auto',level:null,label:'Automático',selected:!item._wvNativeLevel}].concat(nativeLevels.map(function(l){
    var label=l.rank?l.rank+'p':Math.round(l.rate/1000)+' kbps';
    if(l.rank&&nativeLevels.some(function(other){return other!==l&&other.rank===l.rank}))label+=' · '+Math.round(l.rate/1000)+' kbps';
    return {key:l.key,level:l.key,label:label,selected:item._wvNativeLevel===l.key}
   }))
  }
  if(levels.length)options=levels;
  summary.textContent=!searchDone||nativeLoading?'Buscando qualidades…':options.length===1?(nativeUnavailable?'O player nativo não oferece seleção manual para este HLS.':searchFailed?'Não foi possível consultar outras qualidades.':'Única qualidade disponível'):'Use ↑ ↓ e OK para escolher.';
  var key=options.map(function(o){return [o.key,o.label,o.selected].join(':')}).join('|');
  if(key===renderKey)return;renderKey=key;
  var focused=document.activeElement,previous=focused&&focused.dataset.qualityKey,wasCancel=focused===cancel,activeButton=null,previousButton=null;
  list.textContent='';
  var labelCount=Object.create(null),labelIndex=Object.create(null);
  options.forEach(function(o){labelCount[o.label]=(labelCount[o.label]||0)+1});
  options.forEach(function(o){
   labelIndex[o.label]=(labelIndex[o.label]||0)+1;
   var optionLabel=labelCount[o.label]>1?o.label+' · Fonte '+labelIndex[o.label]:o.label;
   var control=btn(optionLabel,function(){
    if(!valid())return;
    if(o.item){
     if(o.selected&&!v.paused&&!v.error){closeLiveQuality(true);return}
     closeLiveQuality(false);switchLiveQuality(o.item);
    }else if(o.key.indexOf('native:')===0){
     if(o.selected&&!v.paused&&!v.error){closeLiveQuality(true);return}
     closeLiveQuality(false);switchLiveQuality(item,{key:o.level})
    }else{
     try{var engine=v._wvMediaEngine;if(!engine||!Array.isArray(engine.levels))throw Error('Nível indisponível');engine.currentLevel=o.level;
      if(liveUnifiedScoped(item)){
       if(o.level<0)delete liveUnifiedMemory.levels[itemKey(item)];
       else{var level=engine.levels[o.level];liveUnifiedMemory.levels[itemKey(item)]={mode:'hls',h:Number(level.height||0),rate:Number(level.bitrate||0)}}
      }
      closeLiveQuality(false);leaveLiveControls()}
     catch(e){summary.textContent='Não foi possível trocar. Escolha outra qualidade.'}
    }
   });
   control.dataset.qualityKey=o.key;control.setAttribute('aria-label',optionLabel);
   if(o.stable){control.dataset.stable='true';control.setAttribute('aria-description','Qualidade padrão estável');control.title='Qualidade padrão estável'}
   if(o.selected){control.setAttribute('aria-current','true');activeButton=control}
   if(o.key===previous)previousButton=control;
   list.appendChild(control);
  });
  if(!wasCancel)(previousButton||activeButton||list.firstChild||cancel).focus();
 }
 function request(path,args){
  if(!valid())return Promise.reject(Error('Seleção encerrada'));
  var local=typeof AbortController==='function'?new AbortController():null,signal=controller&&controller.signal;
  function abort(){if(local)local.abort()}
  if(signal)signal.addEventListener('abort',abort);
  var timer=setTimeout(abort,9000);
  function cleanup(){clearTimeout(timer);if(signal)signal.removeEventListener('abort',abort)}
  return post(path,Object.assign({token:scope.token,version:scope.version},args),local&&local.signal).then(function(result){cleanup();return result},function(e){cleanup();throw e})
 }
 function collect(category,cursor,groupName){
  if(!valid())return Promise.resolve();
  var base=liveQualityName(item.name).base;
  var args={kind:'live',query:base.slice(0,180),after:cursor,limit:60};
  if(category!==null)args.category=category;
  return request(item.direct?'xtream/page':'catalog/page',args).then(function(r){
   if(!valid()||r.version!==scope.version)return;
   (r.items||[]).forEach(function(candidate){
    if(liveQualityName(candidate.name).base===base)
     rows.push(Object.assign({},candidate,{direct:!!item.direct,version:r.version,group:groupName||candidate.category}));
   });
   if(r.next!==null&&r.next!==undefined&&r.next!==cursor)return collect(category,r.next,groupName)
  })
 }
 draw();
 var currentCategory=item.category||item.group;
 var find=currentCategory?collect(currentCategory,0,item.group):Promise.resolve();
 find.catch(function(){searchFailed=true}).then(function(){
  if(!valid()||liveQualitySiblings(item,rows).length>1)return;
  if(!item.direct)return collect(null,0,'');
  return request('xtream/categories',{kind:'live'}).then(function(categories){
   var pending=categories.filter(function(c){return String(c.id)!==String(currentCategory)});
   function next(){
    if(!valid()||!pending.length)return;
    var cat=pending.shift();
    return collect(cat.id,0,cat.name).catch(function(){searchFailed=true}).then(next)
   }
   return next()
  })
 }).catch(function(){searchFailed=true}).then(function(){searchDone=true;draw()});
 // The dialog may open while hls.js is still loading its master playlist.
 for(var n=1;n<=6;n++)setTimeout(draw,n*350);
}
function switchLiveQuality(item,nativeChoice){
 if(!active||!playing||!chosen||liveQualitySwitching||liveZapBusy||item.version!==rev)return;
 var v=$('video'),old=chosen,deviceToken=token,version=rev,pid=profileId,device=profileDevice,serial=++playSerial;
 liveQualitySwitching=true;cancelLivePendingZap();cancelMediaRequests();clearPlaybackRetry();closeLiveGuide(false);closeLiveEpg(false);
 var managedSwitch=liveUnifiedView&&liveUnifiedView.valid()&&old._wvUnifiedKey;
 if(managedSwitch)liveUnifiedView.cancelForExternal();else beginFullLoading(v,item.name);detachMedia(v);leaveLiveControls();$('playMsg').textContent='Abrindo '+item.name+'…';
 function valid(){return active&&playing&&chosen===old&&serial===playSerial&&token===deviceToken&&rev===version&&profileId===pid&&profileDevice===device}
 function request(path,args){
  if(!valid())return Promise.reject(Error('Seleção alterada'));
  return boundedCheck(path,Object.assign({token:deviceToken,version:version},args),15000)
 }
 function authorize(t){return request('xtream/play',{item_token:t,category:item.category,relay_hls:true})}
 function resolve(){return request('xtream/resolve',{kind:'live',category:item.category,id:item.id}).then(function(d){return authorize(d.token)})}
 var opening=item.direct?(item.token?authorize(item.token).catch(function(e){if(valid()&&e.code===400)return resolve();throw e}):resolve()):request('catalog/play',{seq:item.seq,relay_hls:true});
 var fresh=null,controller=nativeChoice&&typeof AbortController==='function'?new AbortController():null;
 opening.then(function(d){
  if(!valid())return;
  if(!d||!d.url)throw Error('Qualidade indisponível');
  fresh=d;
  var selected=item;
  if(old._wvUnifiedKey){
   var group=liveUnifiedGroupFrom(old);
   if(!group.variants.some(function(r){return itemKey(r)===itemKey(item)}))group.variants=group.variants.concat([item]);
   selected=liveUnifiedItem(group,item,[],true);selected._wvUnifiedManual=true
  }
  var next=Object.assign({},selected,{url:d.url,viewTicket:d.view_ticket,relayTicket:d.relay_ticket,_wvQualitySwap:true,_wvNativeLevel:null,_wvNativeMaster:null,_wvNativePicked:!!nativeChoice});
  if(!nativeChoice||!nativeChoice.key)return next;
  if(controller)mediaRequests.add(controller);
  var timer=setTimeout(function(){if(controller)controller.abort()},8000);
  function cleanup(){clearTimeout(timer);if(controller)mediaRequests.delete(controller)}
  return readNativeLiveVariants(d.url,controller&&controller.signal).then(function(levels){
   cleanup();var level=levels.find(function(option){return option.key===nativeChoice.key});
   if(!level)throw Error('Qualidade mudou no provedor');
   next.url=level.url;next._wvNativeMaster=d.url;next._wvNativeLevel=level.key;return next
  },function(e){cleanup();throw e})
 }).then(function(next){
  if(!next||!valid()){releaseFresh();return}
  fresh=null;liveQualitySwitching=false;play(next)
 }).catch(function(){
  releaseFresh();
  if(!valid())return;
  liveQualitySwitching=false;mediaLoadingState(v,'ready');$('playMsg').textContent='Qualidade indisponível. Selecione outra qualidade.';
  enterLiveControls();var button=$('wvQualityButton');if(button)button.focus()
 })
 function releaseFresh(){
  var ticket=fresh&&tvRelayTicket(fresh.url);
  if(ticket)releaseTvRelay({ticket:ticket,token:deviceToken});
  fresh=null
 }
}
function liveTime(t){return new Date(t*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})}
var liveZapRows=[],liveZapScope=null,liveZapLast=null,liveZapLastRows=[],liveZapPending=null,liveZapTarget=null,liveZapBusy=false,liveZapTimer=null,liveZapEpoch=0;
function rememberLiveChannels(rows,page){liveZapRows=rows.slice(0,60).map(function(i){return Object.assign({},i)});liveZapRows._wvPage=page;liveZapScope={token:token,revision:rev,profile:profileId,device:profileDevice};liveZapLast=null}
function liveZapValid(){return !!(cinemaOnly&&active&&playing&&chosen&&chosen.kind==='live'&&liveZapScope&&liveZapScope.token===token&&liveZapScope.revision===rev&&liveZapScope.profile===profileId&&liveZapScope.device===profileDevice&&liveZapRows.length)}
function clearLiveZap(){liveZapEpoch++;clearTimeout(liveZapTimer);liveZapTimer=null;liveZapPending=null;liveZapTarget=null;liveZapBusy=false;liveZapRows=[];liveZapScope=null;liveZapLast=null;liveZapLastRows=[];closeLiveGuide(false);closeLiveEpg(false)}
function queueLiveZap(i,rows){if(liveQualitySwitching||!liveZapValid()||!i||!(rows||liveZapRows).some(function(r){return itemKey(r)===itemKey(i)}))return false;if(!liveZapBusy&&itemKey(i)===itemKey(chosen)&&!$('video').paused&&!$('video').error){clearTimeout(liveZapTimer);liveZapTimer=null;liveZapPending=null;$('playMsg').textContent='';return true}liveZapPending=Object.assign({},i,{_wvZapRows:rows||liveZapRows});wakeCinema();$('playMsg').textContent='Selecionado: '+i.name;clearTimeout(liveZapTimer);liveZapTimer=setTimeout(function(){liveZapTimer=null;commitLiveZap()},140);return true}
function stepLiveZap(delta){if(!liveZapValid())return false;var base=liveZapPending||liveZapTarget||chosen,rows=base._wvZapRows||liveZapRows,n=rows.findIndex(function(i){return itemKey(i)===itemKey(base)});if(n<0)return false;return queueLiveZap(rows[(n+delta+rows.length)%rows.length],rows)}
function lastLiveZap(){if(!liveZapLast||!liveZapValid())return false;return queueLiveZap(liveZapLast,liveZapLastRows)}
function commitLiveZap(){if(liveZapBusy||!liveZapPending||!liveZapValid())return;var item=liveZapPending;liveZapPending=null;if(itemKey(item)===itemKey(chosen)&&!$('video').paused&&!$('video').error)return;
 if(liveUnifiedView&&liveUnifiedView.valid()&&chosen._wvUnifiedKey){closeLiveGuide(false);closeLiveEpg(false);liveUnifiedView.switchFull(item);return}
 var epoch=liveZapEpoch,previous=chosen,deviceToken=token,revision=rev,profile=profileId,device=profileDevice;cancelMediaRequests();liveZapTarget=item;liveZapBusy=true;closeLiveGuide(false);closeLiveEpg(false);clearPlaybackRetry();clearCinemaIdle();var serial=++playSerial,v=$('video');beginFullLoading(v,item.name);detachMedia(v);$('playMsg').textContent='Abrindo '+item.name+'…';function valid(){return active&&playing&&epoch===liveZapEpoch&&serial===playSerial&&token===deviceToken&&rev===revision&&profileId===profile&&profileDevice===device}function request(action,args){if(!valid())return Promise.reject(Error('Canal alterado'));return boundedCheck('xtream/'+action,Object.assign({token:deviceToken,version:revision},args),15000)}function authorize(t){return request('play',{item_token:t,category:item.category,relay_hls:true})}function resolve(){return request('resolve',{kind:'live',category:item.category,id:item.id}).then(function(d){return authorize(d.token)})}var opening=item.direct?(item.token?authorize(item.token).catch(function(e){if(valid()&&e.code===400)return resolve();throw e}):resolve()):boundedCheck('catalog/play',{token:deviceToken,version:revision,seq:item.seq,relay_hls:true},15000);opening.then(function(d){if(!valid())return;liveZapBusy=false;liveZapTarget=null;if(liveZapPending){commitLiveZap();return}if(!d||typeof d.url!=='string')throw Error('Transmissão indisponível');if(itemKey(previous)!==itemKey(item)){liveZapLast=liveZapRows.find(function(r){return itemKey(r)===itemKey(previous)})||null;liveZapLastRows=liveZapRows}if(item._wvZapRows)liveZapRows=item._wvZapRows;delete item._wvZapRows;play(Object.assign({},item,{url:d.url,viewTicket:d.view_ticket,relayTicket:d.relay_ticket}));}).catch(function(e){if(!valid())return;liveZapBusy=false;liveZapTarget=null;if(liveZapPending){commitLiveZap();return}if(itemKey(previous)!==itemKey(item)){liveZapLast=liveZapRows.find(function(r){return itemKey(r)===itemKey(previous)})||null;liveZapLastRows=liveZapRows}if(item._wvZapRows)liveZapRows=item._wvZapRows;delete item._wvZapRows;chosen=Object.assign({},item);$('playTitle').textContent=item.name;startLiveInfo(chosen);if(e&&(e.timeout||e.name==='TypeError'||[408,500,502,503,504].indexOf(e.code)>=0)){autoRetryCount=1;show('playRetry',false);mediaLoadingState(v,'opening','Reconectando transmissão…');$('playMsg').textContent='';retryPlayback();return}mediaLoadingState(v,'failed','Canal indisponível. Tente novamente.');show('playRetry',true);$('playMsg').textContent='Não foi possível abrir este canal.'})}
function focusLiveList(button,container){if(!button)return;try{button.focus({preventScroll:true})}catch(e){button.focus()}if(container){var r=button.getBoundingClientRect(),p=container.getBoundingClientRect();if(r.top<p.top)container.scrollTop-=p.top-r.top+3;else if(r.bottom>p.bottom)container.scrollTop+=r.bottom-p.bottom+3}}
function liveCatalogRemote(e,key){if(liveUnifiedView&&liveUnifiedView.valid())return liveUnifiedView.key(e,key);if(playing||!cinemaOnly||current!=='live'&&current!=='sport'||!$('detail').classList.contains('hidden')||!$('settingsModal').classList.contains('hidden'))return false;var a=document.activeElement,shell=a&&a.closest('.liveCinema');if(!shell)return false;var col=a.closest('.liveCategories,.liveChannels,.livePreview');if(!col)return false;if(key==='Enter'&&e.repeat&&a.tagName==='BUTTON')return true;if(!/^Arrow/.test(key))return false;var list=col.querySelector('.liveScroll'),targets=focusTargets(col),idx=targets.indexOf(a);if(key==='ArrowUp'||key==='ArrowDown'){if(!list)return false;var next=targets[idx+(key==='ArrowDown'?1:-1)];if(next)focusLiveList(next,list);else if(key==='ArrowUp'&&idx===0){var nav=$('topNav').querySelector('[data-nav='+current+']');if(usableFocus(nav))nav.focus()}return true}var sibling=key==='ArrowRight'?col.nextElementSibling:col.previousElementSibling;if(sibling){var target=sibling.querySelector('.channelButton.selected,.categoryButton.selected')||focusTargets(sibling)[0];if(target)focusLiveList(target,sibling.querySelector('.liveScroll'));return true}return false}
function normalizedRemoteKey(e){var k=e.key||'',aliases={Left:'ArrowLeft',Right:'ArrowRight',Up:'ArrowUp',Down:'ArrowDown',OK:'Enter',Select:'Enter',Accept:'Enter',Return:'Enter',NumpadEnter:'Enter'};if(aliases[k])return aliases[k];if(k&&['Unidentified','Unknown','Process'].indexOf(k)<0)return k;var codes={13:'Enter',37:'ArrowLeft',38:'ArrowUp',39:'ArrowRight',40:'ArrowDown',427:'ChannelUp',428:'ChannelDown',458:'Guide'};return codes[e.keyCode||e.which]||k}
var liveExtendedCache={scope:'',entries:Object.create(null),controller:null};
function liveExtendedSchedule(i){
 if(!i||!i.direct||!active||i.version!==rev)return Promise.resolve(null);
 var zone='';try{zone=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(e){}
 var viewer=new Date(),offset=-viewer.getTimezoneOffset(),date=[viewer.getFullYear(),viewer.getMonth(),viewer.getDate()].join('-'),
  scope=[token,rev,profileDevice,profileId,zone,offset,date].join('|');
 if(liveExtendedCache.scope!==scope){
  if(liveExtendedCache.controller)liveExtendedCache.controller.abort();
  liveExtendedCache={scope:scope,entries:Object.create(null),controller:typeof AbortController==='function'?new AbortController():null}
 }
 var cache=liveExtendedCache,entries=cache.entries,key=liveUnifiedGroupKey(i),entry=entries[key],now=Date.now();
 if(entry&&(entry.pending||now-entry.at<(entry.result?720000:20000)))return entry.promise;
 var expired=Object.keys(entries).filter(function(k){return !entries[k].pending}).sort(function(a,b){return entries[a].at-entries[b].at});
 expired.slice(0,Math.max(0,Object.keys(entries).length-63)).forEach(function(k){delete entries[k]});
 entry=entries[key]={at:now,result:null,pending:true};
 entry.promise=boundedCheck('xtream/epg',{token:token,version:i.version,category:i.category,id:i.id,day:true,days:7,timezone:zone,offset_minutes:offset},12000,cache.controller&&cache.controller.signal).then(function(data){
  if(liveExtendedCache===cache&&data&&(Array.isArray(data.days)||Array.isArray(data.programs)))entry.result=data;
  return entry.result
 },function(){return null}).then(function(result){entry.pending=false;entry.at=Date.now();return result});
 return entry.promise
}
function liveExtendedPrograms(result){
 if(!result)return [];
 var days=Array.isArray(result.days)?result.days:[result],seen=Object.create(null),rows=[];
 days.forEach(function(day){if(day&&Array.isArray(day.programs))day.programs.forEach(function(p){
  if(!p||!Number.isFinite(p.start)||!Number.isFinite(p.end)||p.end<=p.start)return;
  var k=p.start+'|'+p.end;if(!seen[k]){seen[k]=true;rows.push(p)}
 })});
 return rows.sort(function(a,b){return a.start-b.start||a.end-b.end})
}
function scheduleText(value){return typeof value==='string'?value.trim().slice(0,4000):''}
function scheduleDate(value){var parts=String(value||'').split('-');return parts.length===3?parts[2]+'/'+parts[1]:''}
function scheduleClock(value,epoch){return /^\d\d:\d\d$/.test(value||'')?value:liveTime(epoch)}
function scheduleFocus(button,port){
 if(!usableFocus(button))return;
 try{button.focus({preventScroll:true})}catch(e){button.focus()}
 if(port){
  var top=button.offsetTop,bottom=top+button.offsetHeight,margin=6,y=port.scrollTop;
  if(top<y+margin)port.scrollTop=Math.max(0,top-margin);
  else if(bottom>y+port.clientHeight-margin)port.scrollTop=bottom-port.clientHeight+margin;
  if(port.classList.contains('wvScheduleDays')){
   var left=button.offsetLeft,right=left+button.offsetWidth,x=port.scrollLeft;
   if(left<x+margin)port.scrollLeft=Math.max(0,left-margin);
   else if(right>x+port.clientWidth-margin)port.scrollLeft=right-port.clientWidth+margin
  }
 }
}
function closeLiveEpg(restore){
 var panel=$('wvEpgFull');if(!panel)return false;
 if(panel._wvAbort)panel._wvAbort.abort();
 panel.remove();
 if(restore){
  var opener=panel._wvReturnFocus;
  if(!usableFocus(opener)&&opener&&opener!==$('video')){
   var host=playing?$('play'):$('content'),label=opener.getAttribute('aria-label')||opener.textContent;
   var replacement=opener.id&&$(opener.id);
   if(!replacement||!host.contains(replacement))replacement=Array.prototype.find.call(
    host.querySelectorAll(playing?'button':'.wvUnifiedActions button'),function(b){return (b.getAttribute('aria-label')||b.textContent)===label});
   if(replacement)panel._wvReturnFocus=opener=replacement
  }
  if(playing)liveMenuReturn(panel);
  else if(usableFocus(opener))scheduleFocus(opener)
 }
 return true
}
function openLiveSchedule(item,opener){
 if(!active||!item||item.kind!=='live')return false;
 if($('wvEpgFull'))return true;
 if(playing)clearCinemaIdle();
 var panel=el('section','wvSchedulePanel'),head=el('header','wvScheduleHeader'),
  heading=el('h2','','Programação'),channel=el('p','wvScheduleChannel',item.name),
  tabs=el('div','wvScheduleDays'),list=el('div','wvSchedulePrograms wvDayPrograms'),
  status=el('p','wvScheduleStatus','Carregando programação…');
 var close=btn('Fechar programação',function(){closeLiveEpg(true)},'wvScheduleClose');
 var auth=token,revision=item.version||rev,device=profileDevice,profile=profileId,days=[],index=0,buttons=[];
 panel.id='wvEpgFull';panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');
 heading.id='wvScheduleTitle';panel.setAttribute('aria-labelledby',heading.id);
 panel._wvReturnFocus=opener||document.activeElement;
 tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Dia da programação');tabs.hidden=true;
 list.id='wvScheduleRows';list.setAttribute('role','group');list.setAttribute('aria-label','Programas do dia');list.setAttribute('aria-busy','true');
 status.setAttribute('role','status');
 head.appendChild(heading);head.appendChild(channel);head.appendChild(close);
 panel.appendChild(head);panel.appendChild(tabs);panel.appendChild(status);panel.appendChild(list);
 panel.appendChild(el('p','wvScheduleTips','← → Dia   ·   ↑ ↓ Programas   ·   VOLTAR Fechar'));
 document.body.appendChild(panel);scheduleFocus(close);
 function valid(){return $('wvEpgFull')===panel&&active&&token===auth&&rev===revision&&profileDevice===device&&profileId===profile}
 function render(next,preferProgram){
  if(!valid()||!days.length)return;
  index=Math.max(0,Math.min(days.length-1,next));
  var day=days[index],now=Date.now()/1000,focused=null;
  tabs.textContent='';list.textContent='';list.scrollTop=0;buttons=[];
  status.textContent=!day.programs.length?'Programação indisponível no momento':day.status!=='available'?'Programação completa indisponível para este canal na lista':'';
  status.hidden=!status.textContent;
  tabs.hidden=false;
  days.forEach(function(entry,n){
   var date=scheduleDate(entry.date),label=entry.offset===0?'Hoje':entry.offset===1?'Amanhã':date;
   var tab=btn(label+(date&&entry.offset<2?' · '+date:''),function(){render(n,false)});
   tab.setAttribute('role','tab');tab.dataset.epgDay=entry.offset===0?'today':entry.offset===1?'tomorrow':entry.date;
   tab.setAttribute('aria-selected',n===index?'true':'false');tab.setAttribute('aria-controls',list.id);tabs.appendChild(tab)
  });
  day.programs.forEach(function(program){
   var title=scheduleText(program.title)||'Programa sem título',description=scheduleText(program.description),
    current=day.offset===0&&program.start<=now&&now<program.end,clock=scheduleClock(program.start_label,program.start)+' – '+scheduleClock(program.end_label,program.end),
    card=btn('',null,'wvScheduleProgram wvDayProgram'),
    time=el('span','wvScheduleTime',clock),label=el('strong','wvScheduleName',title),
    detail=description?el('span','wvScheduleDescription',description):null;
   card.title=title;
   if(current){card.setAttribute('aria-current','true');if(!focused)focused=card}
   card.appendChild(time);card.appendChild(label);
   if(current)card.appendChild(el('span','wvScheduleNow','AGORA'));
   if(detail){card.appendChild(detail);card.setAttribute('aria-expanded','true')}
   if(detail)card.onclick=function(){detail.hidden=!detail.hidden;card.setAttribute('aria-expanded',detail.hidden?'false':'true')};
   list.appendChild(card);buttons.push(card)
  });
  if(preferProgram)scheduleFocus(focused||buttons[0]||close,list);
  else scheduleFocus(tabs.children[index]||close,tabs)
 }
 panel._wvScheduleKey=function(e,key){
  var a=document.activeElement;
  if(key==='ArrowLeft'||key==='ArrowRight'){
   if(days.length>1){var next=index+(key==='ArrowRight'?1:-1);if(next>=0&&next<days.length)render(next,list.contains(a))}
   return true
  }
  if(key==='ArrowUp'||key==='ArrowDown'){
   var i=buttons.indexOf(a),forward=key==='ArrowDown';
   if(buttons.length&&i>=0)scheduleFocus(buttons[i+(forward?1:-1)]||(forward?buttons[i]:tabs.children[index]||close),i+(forward?1:-1)>=0?list:null);
   else if(forward&&a===close)scheduleFocus(tabs.children[index]||buttons[0]||close,tabs.children[index]?tabs:list);
   else if(forward)scheduleFocus(buttons[0]||close,list);
   else scheduleFocus(close);
   return true
  }
  if(key==='Tab'){
   var targets=focusTargets(panel),pos=targets.indexOf(a);
   if(targets.length){var b=targets[(pos+(e.shiftKey?-1:1)+targets.length)%targets.length];scheduleFocus(b,list.contains(b)?list:null)}
   return true
  }
  if(key==='Enter'){if(!e.repeat&&panel.contains(a)&&a.tagName==='BUTTON')a.click();return true}
  return /^(ChannelUp|ChannelDown|Guide|Media.*)$/.test(key)
 };
 function show(result){
  if(!valid())return;
  list.setAttribute('aria-busy','false');
  var provided=Array.isArray(result&&result.days)?result.days:result?[Object.assign({},result,{offset:0})]:[];
  days=provided.filter(function(day){return day&&Number.isInteger(day.offset)&&day.offset>=0&&day.offset<7&&Array.isArray(day.programs)}).map(function(day){
   var entries=day.programs.filter(function(program){return program&&Number.isFinite(program.start)&&Number.isFinite(program.end)&&program.end>program.start})
    .slice(0,360).sort(function(a,b){return a.start-b.start||a.end-b.end});
   return Object.assign({},day,{programs:entries})
  }).filter(function(day){return day.offset===0||day.programs.length}).sort(function(a,b){return a.offset-b.offset});
  if(days.length)render(0,document.activeElement===close||!panel.contains(document.activeElement));
  else status.textContent='Programação completa indisponível para este canal na lista'
 }
 if(!item.direct){show(null);return true}
 liveExtendedSchedule(item).then(show,function(){show(null)});

 return true
}
function liveScheduleRemote(e,key){
 var panel=$('wvEpgFull');if(!panel)return false;
 key=key||normalizedRemoteKey(e);
 if(cinemaBackKey(e)){closeLiveEpg(true);return true}
 return panel._wvScheduleKey(e,key)
}

var liveOsdSession=null,liveOsdZoom=100,liveOsdToastTimer=null;
function liveOsdScope(){return [token,rev,profileDevice,profileId].join('|')}
function liveOsdKey(i){return i&&liveUnifiedGroupKey(i)}
function liveOsdState(){
 var scope=liveOsdScope();
 if(!liveOsdSession||liveOsdSession.scope!==scope)liveOsdSession={scope:scope,audit:null,current:null,previous:null};
 return liveOsdSession
}
function liveOsdAudit(i){
 var state=liveOsdState(),key=liveOsdKey(i);
 if(!state.audit||state.audit.key!==key)state.audit={key:key,attempts:0,reconnects:0,errors:0,last:'',waits:0,since:0};
 return state.audit
}
function liveOsdAttempt(i){var a=liveOsdAudit(i);if(a.attempts)a.reconnects++;a.attempts++}
function liveOsdAttached(i){liveOsdAttempt(i)}
function liveOsdReady(i){
 var s=liveOsdState(),a=liveOsdAudit(i),key=liveOsdKey(i);
 if(!a.since)a.since=Date.now();
 if(!s.current||liveOsdKey(s.current)!==key){
  var view=liveOsdChannels(),channel=i._wvOsdCategory==null?view.category:i._wvOsdCategory;
  s.previous=s.current;s.current=Object.assign({},i,{_wvOsdCategory:channel});
  delete s.current.url;delete s.current.viewTicket;delete s.current.relayTicket;delete s.current._wvNativeMaster;delete s.current._wvNativeLevel;
 }
 liveOsdPrevious()
}
function liveOsdFailure(i,reason){
 var a=liveOsdAudit(i);a.errors++;
 a.last=/^(?:ADDRESS|AUTH|AUTOPLAY|DECODE|ENDED|ENGINE|FORMAT|HTTP|NETWORK|REVISION|SERVICE|START|STALL|TIMEOUT|TS_TRANSPORT)$/.test(reason||'')?reason:'MEDIA'
}
function liveOsdInFull(){return playing&&active&&cinemaOnly&&chosen&&chosen.kind==='live'}
function liveOsdPrevious(){
 var state=liveOsdState(),b=$('wvLivePrevious'),old=state.previous;
 if(!b)return;
 var enabled=!!old&&liveOsdKey(old)!==liveOsdKey(state.current);
 b.disabled=!enabled;b.hidden=!enabled;b._wvValue.textContent=enabled?old.name:''
}
function liveOsdToast(text){
 var old=$('wvLiveToast');if(old)old.remove();clearTimeout(liveOsdToastTimer);
 var toast=el('div','wvLiveToast',text);toast.id='wvLiveToast';toast.setAttribute('role','status');$('play').appendChild(toast);
 liveOsdToastTimer=setTimeout(function(){toast.remove();liveOsdToastTimer=null},2500)
}
function liveOsdSetZoom(value){
 liveOsdZoom=Math.min(130,Math.max(100,Number(value)||100));
 var v=$('video');
 if(liveOsdInFull()&&liveOsdZoom!==100)v.style.transform='scale('+(liveOsdZoom/100)+')';
 else v.style.removeProperty('transform');
 var output=$('wvLiveZoomValue'),b=$('wvLiveZoomButton');
 if(output){output.textContent=liveOsdZoom+'%';output.setAttribute('aria-valuenow',String(liveOsdZoom))}
 if(b)b._wvValue.textContent=liveOsdZoom+'%'
}
function liveOsdPanel(id,title,opener){
 var panel=el('section','wvLivePop'),head=el('h2','',title);panel.id=id;head.id=id+'Title';
 panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');panel.setAttribute('aria-labelledby',head.id);
 panel._wvReturnFocus=opener;panel.appendChild(head);$('play').appendChild(panel);clearCinemaIdle();return panel
}
function closeLiveOsdCard(id,restore){
 var p=$(id);if(!p)return false;
 if(p._wvTimer)clearInterval(p._wvTimer);
 p.remove();if(restore)liveMenuReturn(p);return true
}
function openLiveZoom(opener){
 var existing=$('wvLiveZoom');if(existing)return closeLiveOsdCard('wvLiveZoom',true);
 var panel=liveOsdPanel('wvLiveZoom','ZOOM DA TELA',opener),values=el('div','wvLiveZoomValues'),value=el('output','','');
 value.id='wvLiveZoomValue';value.tabIndex=0;value.setAttribute('role','slider');value.setAttribute('aria-label','Zoom');value.setAttribute('aria-valuemin','100');value.setAttribute('aria-valuemax','130');
 values.appendChild(btn('−',function(){liveOsdSetZoom(liveOsdZoom-5);value.focus()}));values.appendChild(value);
 values.appendChild(btn('+',function(){liveOsdSetZoom(liveOsdZoom+5);value.focus()}));
 panel.appendChild(values);panel.appendChild(btn('Voltar a 100%',function(){liveOsdSetZoom(100);value.focus()}));
 panel.appendChild(el('p','caption','◀ afasta · ▶ aproxima · OK fecha'));liveOsdSetZoom(liveOsdZoom);value.focus();return true
}
function openLiveDiagnostics(opener){
 if($('wvLiveDiagnostics'))return closeLiveOsdCard('wvLiveDiagnostics',true);
 var p=liveOsdPanel('wvLiveDiagnostics','Diagnóstico',opener),list=el('dl','wvLiveStats'),labels=['Player','Vídeo','Áudio','Taxa do vídeo','Download agora','Buffer à frente','Travamentos','Reconexões','Tentativas','Servidor lembrado','Tocando há','Erros','Tela'];
 var values=labels.map(function(label){list.appendChild(el('dt','',label));var value=el('dd','','—');list.appendChild(value);return value});
 p.appendChild(list);var close=btn('Fechar diagnóstico',function(){closeLiveOsdCard('wvLiveDiagnostics',true)});p.appendChild(close);close.focus();
 function draw(){
  if(!liveOsdInFull()||!p.isConnected){closeLiveOsdCard('wvLiveDiagnostics',false);return}
  var v=$('video'),m=v._wvMetric||{},a=liveOsdAudit(chosen),engine=v._wvMediaEngine,levels=engine&&engine.levels,
      l=levels&&levels[engine.currentLevel],audio=engine&&engine.audioTracks&&engine.audioTracks[engine.audioTrack],bitrate=Number(l&&(l.averageBitrate||l.bitrate)),speed=Number(m.downloadMbps),ahead=0,host='—',format='—';
  try{
   var ranges=v.buffered,t=v.currentTime;for(var j=0;j<ranges.length;j++){if(ranges.start(j)<=t&&ranges.end(j)>=t){ahead=ranges.end(j)-t;break}}
  }catch(e){}
  try{
   var src=new URL(chosen.url||v.currentSrc);var ext=src.pathname.match(/\.(m3u8|mp4|ts)(?:$)/i);
   if(ext)format={m3u8:'HLS',mp4:'MP4',ts:'MPEG-TS'}[ext[1].toLowerCase()];
   if(/^[a-zA-Z0-9.-]{1,253}$/.test(src.hostname))host=(tvRelayTicket(src.href)?'Relay HTTPS · ':'Direto · ')+src.hostname
  }catch(e){}
  function decimal(n){return Number(n).toLocaleString('pt-BR',{minimumFractionDigits:1,maximumFractionDigits:1})}
  var duration=a.since?mediaClock((Date.now()-a.since)/1000):'—';if(/^\d:/.test(duration))duration='0'+duration;
  var managed=!!(liveUnifiedView&&liveUnifiedView.valid()&&chosen._wvUnifiedKey);
  var waiting=a.waits||m.waits||0,error=a.last||v.error&&('MEDIA '+v.error.code)||'';
  var data=[
   (m.format&&m.format!=='HTML5'?m.format:'HTML5 nativo')+(format!=='—'?' · '+format:''),
   v.videoWidth&&v.videoHeight?v.videoWidth+' × '+v.videoHeight:'—',
   (v.muted||v.volume===0)?'Mudo':audio?'Faixa '+(engine.audioTrack+1)+(/^[a-z]{2,3}(?:-[a-z]{2})?$/i.test(audio.lang||'')?' · '+audio.lang:''):v.readyState>=2&&!v.paused?'Ativo':'—',
   bitrate>0?Math.round(bitrate/1000)+' kbps':'—',
   speed>0&&Date.now()-(m.downloadAt||0)<8000?decimal(speed)+' Mbps':'—',
   decimal(ahead)+' s',String(waiting),String(a.reconnects)+(managed?' · '+(liveUnifiedView.health?liveUnifiedView.health():'vigia'):''),
   String(a.attempts),host,duration,error?Math.max(a.errors,1)+' · '+error:'Nenhum',
   innerWidth+' × '+innerHeight+' @'+(window.devicePixelRatio||1)];
  data.forEach(function(x,n){if(values[n].textContent!==x)values[n].textContent=x})
 }
 p._wvTimer=setInterval(draw,1000);draw();return true
}
function liveReloadGrant(v,item){
 var grant=v._wvTvRelay,url=item&&item.url;
 if(!grant||!url||tvRelayTicket(url)!==grant.ticket)return null;
 try{
  var ident=new URL(url).pathname.split('/').pop();
  return /^[a-f0-9]{32}\.(?:ts|m3u8)$/.test(ident)?{ticket:grant.ticket,token:grant.token,resource:ident}:null
 }catch(e){return null}
}
function renewLiveMedia(item,grant){
 if(!grant)return Promise.resolve({url:item.url});
 return boundedCheck('tv-media/renew',grant,3500).then(function(result){
  if(!result||!tvRelayTicket(result.url)||!tvRelayTicket(result.master))throw Error('Sessão de vídeo inválida');
  return result
 })
}
function clearLiveReconnect(){
 var root=$('play'),badge=$('wvLiveReconnect');if(badge)badge.remove();root.classList.remove('wvLiveManuallyReloading')
}
function startLiveReconnect(item){
 clearLiveReconnect();leaveLiveControls();
 var root=$('play'),v=$('video'),badge=el('div','wvLiveReconnect'),spinner=el('span','wvLiveReconnectSpinner'),name=el('span','wvLiveReconnectName',liveUnifiedMeta(item.name,item.group||item.category).name||'Ao vivo');
 badge.id='wvLiveReconnect';badge.setAttribute('role','status');badge.setAttribute('aria-live','polite');spinner.setAttribute('aria-hidden','true');
 badge.appendChild(spinner);badge.appendChild(el('strong','','Reconectando…'));badge.appendChild(name);
 root.classList.add('wvLiveManuallyReloading');root.querySelector('.player').appendChild(badge);
 v.controls=false;mediaLoadingState(v,'ready');$('playMsg').textContent=''
}
function liveOsdSvg(action,on){
 var ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 var symbols={
  channels:'M4 6h16M4 12h16M4 18h16',
  favorite:'M12 2.8l2.8 5.7 6.3.9-4.6 4.4 1.1 6.3-5.6-3-5.6 3 1.1-6.3-4.6-4.4 6.3-.9z',
  guide:'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z M4 8h16M8 2v4M16 2v4M8 12h3m2 0h3m-8 4h3m2 0h3',
  previous:'M10 7 5 12l5 5M5 12h9a5 5 0 0 0 5-5V5',
  zoom:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6m6-3h6m-3-3v6',
  quality:'M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm4 15h8m-4-3v3m-4-7 3-3 3 3 2-2 2 2',
  reload:'M20 4v6h-6m5.6-1.2A8 8 0 1 0 20 15',
  diagnostics:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18zm0 8v5m0-8v.2'
 };
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
 path.setAttribute('d',symbols[action]||symbols.diagnostics);path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.85');
 path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');
 path.setAttribute('fill',action==='favorite'&&on?'currentColor':'none');
 svg.appendChild(path);return svg
}
function setLiveOsdFavoriteIcon(button,on){
 if(button._wvIcon._wvOn===on)return;
 button._wvIcon._wvOn=on;button._wvIcon.textContent='';button._wvIcon.appendChild(liveOsdSvg('favorite',on))
}

function liveOsdStatsWatch(){
 var v=$('video');
 function waiting(){
  if(!chosen||chosen.kind!=='live'||(!playing&&!$('play').classList.contains('wvLiveDocked')))return;
  var a=liveOsdAudit(chosen),now=Date.now();
  if(!a.lastWait||now-a.lastWait>=250){a.waits++;a.lastWait=now}
 }
 v.addEventListener('waiting',waiting);v.addEventListener('stalled',waiting)
}
function closeLiveGuide(restore){
 var panel=$('wvLiveChannelDrawer');if(!panel)return false;
 panel.remove();if(restore)liveMenuReturn(panel);return true
}
function liveOsdChannels(){
 var view=liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.scheduleGroups&&liveUnifiedView.scheduleGroups();
 if(view)return view;
 var saved=liveZapRows._wvPage||{};
 return {groups:liveZapRows,category:saved.category,name:saved.name||chosen.group||'Ao vivo',total:liveZapRows.length,categories:[]}
}
function liveOsdChannelRef(group){return group&&group.variants?liveUnifiedItem(group,group.selected,[],true):group}
function liveOsdClearPanels(){closeLiveQuality(false);closeLiveEpg(false);closeLiveGuide(false);closeLiveOsdCard('wvLiveZoom',false);closeLiveOsdCard('wvLiveDiagnostics',false)}
function tuneLiveOsd(item,category,immediate){
 if(!item||!liveOsdInFull()||liveQualitySwitching)return false;
 if(liveOsdKey(item)===liveOsdKey(chosen)&&!$('video').error)return true;
 if(liveUnifiedView&&liveUnifiedView.valid()&&chosen._wvUnifiedKey){
  if(immediate){cancelLivePendingZap();liveOsdClearPanels();return liveUnifiedView.switchFull(item,category)}
  return queueLiveZap(item,[item])
 }
 var rows=liveZapRows.some(function(row){return itemKey(row)===itemKey(item)})?liveZapRows:[item];
 if(!queueLiveZap(item,rows))return false;
 if(immediate){clearTimeout(liveZapTimer);liveZapTimer=null;commitLiveZap()}return true
}
function stepLiveOsd(delta){
 var c=liveOsdChannels(),rows=(c.groups||[]).map(liveOsdChannelRef);
 var base=liveZapPending||liveZapTarget||chosen,index=rows.findIndex(function(i){return liveOsdKey(i)===liveOsdKey(base)});
 if(!rows.length)return false;
 return tuneLiveOsd(rows[index<0?(delta<0?rows.length-1:0):(index+delta+rows.length)%rows.length],c.category,false)
}
function openLiveGuide(){
 if(!liveOsdInFull()||$('wvLiveChannelDrawer'))return false;
 var opener=$('wvLiveChannels'),available=liveOsdChannels(),selectedCat=available.category,serial=0;
 cancelLivePendingZap();closeLiveEpg(false);
 var p=liveOsdPanel('wvLiveChannelDrawer','Ao vivo',opener);p.classList.add('wvQuickGuide','wvGuideRight');
 var back=btn('‹',function(){closeLiveGuide(true)});back.setAttribute('aria-label','Fechar lista de canais');
 var title=p.querySelector('h2');title.id='wvLiveChannelTitle';p.setAttribute('aria-labelledby',title.id);
 var header=el('header','wvLiveDrawerHead');header.appendChild(back);header.appendChild(title);p.appendChild(header);
 var msg=el('p','wvQuickStatus',''),list=el('div','wvQuickRows'),footer=el('p','caption','▲ ▼ canais · ◀ ▶ categorias · OK assistir · Voltar fecha');
 p.appendChild(msg);p.appendChild(list);p.appendChild(footer);
 var windowStart=0,windowEnd=0,currentData=null,watching=-1;
 function listWindow(index){
  var data=currentData,size=50;windowStart=Math.max(0,Math.min(data.groups.length-size,Math.floor(index/size)*size));
  windowEnd=Math.min(data.groups.length,windowStart+size);list.textContent='';var selected=null;
  data.groups.slice(windowStart,windowEnd).forEach(function(group,n){
   n+=windowStart;var item=liveOsdChannelRef(group),label=group.name||item.name;
   var f=btn('',function(){closeLiveGuide(true);tuneLiveOsd(item,data.category,true)},'wvQuickChannel');
   f.dataset.index=String(n);f.setAttribute('aria-label',label);
   f.appendChild(el('span','wvQuickNumber',String(item.number||n+1).padStart(2,'0')));f.appendChild(el('span','wvLiveDrawerName',label));
   if(n===watching){f.setAttribute('aria-current','true');f.appendChild(el('span','wvLiveWatching','ASSISTINDO'))}
   if(n===index)selected=f;list.appendChild(f)
  });
  list.scrollTop=0;focusLiveList(selected||list.firstElementChild||back,list)
 }
 function render(data){
  selectedCat=data.category;currentData=data;watching=data.groups.findIndex(function(group){return liveOsdKey(liveOsdChannelRef(group))===liveOsdKey(chosen)});
  title.textContent=(data.name||'Ao vivo')+' · '+(data.total||data.groups.length)+' canais';
  msg.textContent=data.groups.length?'':'Nenhum canal nesta categoria.';listWindow(Math.max(0,watching))
 }
 p._wvMove=function(delta){
  if(!currentData||!currentData.groups.length)return;
  var a=document.activeElement,index=a&&a.dataset.index!=null?Number(a.dataset.index):-1;
  var next=index<0?(delta>0?windowStart:-1):index+delta;
  if(next===-1){back.focus();return}
  if(next<0||next>=currentData.groups.length)return;
  if(next<windowStart||next>=windowEnd)listWindow(next);
  else focusLiveList(list.children[next-windowStart],list)
 };
 p._wvCategory=function(delta){
  var categories=available.categories||[],n=categories.findIndex(function(cat){return String(cat.id)===String(selectedCat)});
  if(!categories.length||!available.load)return;
  var target=categories[(Math.max(0,n)+delta+categories.length)%categories.length];
  var run=++serial;selectedCat=target.id;title.textContent=target.name||'Ao vivo';msg.textContent='Carregando canais…';
  currentData=null;list.textContent='';back.focus();
  available.load(target.id).then(function(data){if(p.isConnected&&run===serial&&data)render(data)}).catch(function(){if(p.isConnected&&run===serial){title.textContent=target.name||'Ao vivo';msg.textContent='Não foi possível carregar canais.'}})
 };
 render(available);return true
}
function liveOsdDrawerKey(e,key,p){
 var targets=[p.querySelector('.wvLiveDrawerHead button')].concat(Array.prototype.slice.call(p.querySelectorAll('.wvQuickChannel')));
 if(key==='ArrowLeft'||key==='ArrowRight'){if(!e.repeat)p._wvCategory(key==='ArrowLeft'?-1:1);return true}
 if(key==='ArrowUp'||key==='ArrowDown'){p._wvMove(key==='ArrowUp'?-1:1);return true}
 return liveMenuKey(e,targets)||key==='ChannelUp'||key==='ChannelDown'||key==='Guide'
}
function liveRemoteKey(e){
 var key=normalizedRemoteKey(e),p=$('wvEpgFull');
 if(p&&typeof liveScheduleRemote==='function')return liveScheduleRemote(e,key);
 if(!liveOsdInFull()||!$('settingsModal').classList.contains('hidden')||!$('detail').classList.contains('hidden'))return false;
 p=$('wvQualityDialog');if(p)return liveMenuKey(e,focusTargets(p))||key==='Guide'||key==='ChannelUp'||key==='ChannelDown';
 p=$('wvLiveChannelDrawer');if(p)return liveOsdDrawerKey(e,key,p);
 p=$('wvLiveZoom');
 if(p){
  if(key==='ArrowLeft'||key==='ArrowRight'){liveOsdSetZoom(liveOsdZoom+(key==='ArrowLeft'?-5:5));return true}
  if(key==='Enter'&&document.activeElement===$('wvLiveZoomValue')){if(!e.repeat)closeLiveOsdCard('wvLiveZoom',true);return true}
  return liveMenuKey(e,focusTargets(p))||key==='Guide'||key==='ChannelUp'||key==='ChannelDown'
 }
 p=$('wvLiveDiagnostics');
 if(p){if(key==='Enter'&&!e.repeat){closeLiveOsdCard('wvLiveDiagnostics',true);return true}return liveMenuKey(e,focusTargets(p))||key==='Guide'||key==='ChannelUp'||key==='ChannelDown'}
 if(key==='ArrowUp'||key==='ArrowDown'||key==='ChannelUp'||key==='ChannelDown'){
  wakeCinema();stepLiveOsd(key==='ArrowUp'||key==='ChannelDown'?-1:1);return true
 }
 if(key==='Guide'){if(!e.repeat)openLiveSchedule(chosen,$('wvLiveSchedule'));return true}
 if(!liveControlMode()){
  if(key==='Enter'||key==='Tab'){if(!e.repeat){enterLiveControls();wakeCinema();liveOsdFocus()}return true}
  if(key==='ArrowLeft'||key==='ArrowRight'){wakeCinema();return true}
  return false
 }
 if(key==='Enter'&&document.activeElement===$('wvLiveSchedule')){
  if(!e.repeat)openLiveSchedule(chosen,document.activeElement);return true
 }
 if(key==='Enter'||key==='Tab'||key==='ArrowLeft'||key==='ArrowRight'){
  wakeCinema();var buttons=focusTargets($('wvLiveOptions')),back=$('wvLiveFullBack');
  if(key==='Tab'||key==='Enter'&&document.activeElement===back)buttons=[back].concat(buttons);
  return liveMenuKey(e,buttons)
 }
 return false
}
function liveOsdFocus(){var b=$('wvLiveChannels');if(!b||!b.isConnected||b.disabled)return;try{b.focus({preventScroll:true})}catch(e){b.focus()}}
function liveOsdControl(id,action,label,icon,run,subtitle){
 var b=btn('',function(){run(b);wakeCinema()},'wvLiveControl'),circle=el('span','wvLiveControlIcon');
 circle.appendChild(liveOsdSvg(action,false));
 b.id=id;b.dataset.liveAction=action;b.setAttribute('aria-label',label);
 circle.setAttribute('aria-hidden','true');b.appendChild(circle);b.appendChild(el('span','wvLiveControlLabel',label));
 b._wvIcon=circle;b._wvValue=el('span','wvLiveControlValue',subtitle||'');b.appendChild(b._wvValue);return b
}
function clearLiveInfo(keepZoom){
 closeLiveQuality(false);closeLiveGuide(false);closeLiveEpg(false);closeLiveOsdCard('wvLiveDiagnostics',false);closeLiveOsdCard('wvLiveZoom',false);
 liveQualitySwitching=false;
 $('play').classList.remove('wvLiveControlMode','wvLiveOptionsOpen','wvLiveMode');
 if(!keepZoom){clearLiveReconnect();liveOsdSetZoom(100);var toast=$('wvLiveToast');if(toast)toast.remove();clearTimeout(liveOsdToastTimer);liveOsdToastTimer=null}
 liveInfoSerial++;clearInterval(liveInfoTimer);liveInfoTimer=null;liveInfoRows=[];
 ['wvLiveInfo','wvLiveFullHead'].forEach(function(id){var old=$(id);if(old)old.remove()})
}
function startLiveInfo(i){
 var open=liveControlMode(),focused=document.activeElement&&document.activeElement.id;
 clearLiveInfo(!!i&&i.kind==='live'&&playing);
 if(!cinemaOnly||!playing||!i||i.kind!=='live')return;
 var root=$('play');root.classList.add('wvLiveMode');
 var serial=liveInfoSerial,scope=liveInfoScope(i),panel=el('section','wvLiveInfo');panel.id='wvLiveInfo';panel.setAttribute('aria-label','Informações do canal');
 var head=el('div','wvLiveFullHead'),exit=btn('‹',cinemaBack,'wvLiveFullBack'),identity=el('div','wvLiveIdentity');
 head.id='wvLiveFullHead';exit.id='wvLiveFullBack';exit.setAttribute('aria-label','Voltar');head.appendChild(exit);head.appendChild(identity);
 var z=liveOsdChannels(),list=z.groups||[],n=list.findIndex(function(row){return liveOsdKey(liveOsdChannelRef(row))===liveOsdKey(i)});
 var group=i.group||z.name||'TV ao vivo',name=n>=0&&list[n].name||i.name||'Canal';
 identity.appendChild(el('div','wvLiveCategory','AO VIVO · '+group+(n>=0?' · '+String(i.number||n+1).padStart(2,'0'):'')));
 identity.appendChild(el('div','wvLiveName',name));root.querySelector('.player').appendChild(head);
 var programs=el('div','wvLivePrograms'),nowBlock=el('div'),nextBlock=el('div','wvLiveNext'),
     nowTitle=el('strong','wvLiveProgram','Consultando programação…'),nextTitle=el('strong','wvLiveProgram','—'),progress=el('div','wvLiveProgress'),fill=el('span'),
     nowLabel=el('div','wvLiveLabel','AO VIVO'),nextLabel=el('div','wvLiveLabel','A SEGUIR');
 progress.setAttribute('role','progressbar');progress.setAttribute('aria-label','Progresso ao vivo');progress.setAttribute('aria-valuemin','0');progress.setAttribute('aria-valuemax','100');
 progress.appendChild(fill);nowBlock.appendChild(nowLabel);nowBlock.appendChild(nowTitle);nowBlock.appendChild(progress);
 nextBlock.appendChild(nextLabel);nextBlock.appendChild(nextTitle);programs.appendChild(nowBlock);programs.appendChild(nextBlock);panel.appendChild(programs);
 var actions=el('div','wvLiveActions');actions.id='wvLiveOptions';actions.setAttribute('role','group');actions.setAttribute('aria-label','Controles ao vivo');actions.setAttribute('aria-hidden','true');
 var channels=liveOsdControl('wvLiveChannels','channels','Ao vivo','☰',openLiveGuide);
 var star=liveOsdControl('wvLiveFavorite','favorite','Favoritar','☆',function(){
  toggleFav(chosen);var yes=favorite(chosen);
  if(liveUnifiedView&&liveUnifiedView.valid())liveUnifiedView.refresh();
  updateFavorite();liveOsdToast(yes?'Canal adicionado aos favoritos':'Canal removido dos favoritos')
 });
 var guide=liveOsdControl('wvLiveSchedule','guide','Programação','▤',function(b){openLiveSchedule(chosen,b)});guide.setAttribute('aria-haspopup','dialog');
 var last=liveOsdControl('wvLivePrevious','previous','Canal anterior','↩',function(){
  var other=liveOsdState().previous;
  if(other)tuneLiveOsd(other,other._wvOsdCategory,true)
 });
 var zoom=liveOsdControl('wvLiveZoomButton','zoom','Zoom','⊞',openLiveZoom,liveOsdZoom+'%');
 var quality=liveOsdControl('wvQualityButton','quality','Qualidade','HD',openLiveQuality,liveQualityName(i.name).label);
 quality.setAttribute('aria-label','Selecionar qualidade');quality.setAttribute('aria-haspopup','dialog');
 var reload=liveOsdControl('wvLiveReload','reload','Recarregar','↻',function(){
  if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.reloadFull&&liveUnifiedView.reloadFull())return;
  var i=chosen,v=$('video'),device=token,serial=++playSerial,grant=liveReloadGrant(v,i);
  startLiveReconnect(i);if(grant)v._wvTvRelay=null;detachMedia(v);cancelMediaRequests();clearPlaybackRetry();
  function current(){return liveOsdInFull()&&chosen===i&&serial===playSerial&&token===device}
  if(!i.url){retryPlayback();return}
  renewLiveMedia(i,grant).then(function(media){
   if(!current()){if(grant)liveUnifiedRelease(media,device);return}
   i.url=media.url;if(i._wvNativeMaster&&media.master)i._wvNativeMaster=media.master;
   liveOsdAttempt(i);startFullMedia(i.url)
  }).catch(function(){if(grant)releaseTvRelay(grant);if(current())retryPlayback()})
 });
 var diag=liveOsdControl('wvLiveDiagButton','diagnostics','Diagnóstico','ⓘ',openLiveDiagnostics);
 [channels,star,guide,last,zoom,quality,reload,diag].forEach(function(b){actions.appendChild(b)});panel.appendChild(actions);
 var hints=el('div','wvLiveHints');hints.id='wvLiveHints';
 hints.appendChild(el('span','wvLiveBadge','AO VIVO'));
 hints.appendChild(el('span','wvLiveHintOpen','◀ ▶ escolhe'));hints.appendChild(el('span','wvLiveHintOpen','OK abre'));
 hints.appendChild(el('span','','▲ ▼ troca de canal'));
 hints.appendChild(el('span','wvLiveHintClosed','OK menu'));hints.appendChild(el('span','wvLiveHintClosed','Voltar sai da tela cheia'));
 hints.appendChild(el('span','wvLiveHintOpen','Voltar fecha'));panel.appendChild(hints);
 $('premiumTransport').insertBefore(panel,$('mediaSeek'));
 function updateFavorite(){var f=favorite(i);setLiveOsdFavoriteIcon(star,f);star.setAttribute('aria-pressed',String(f));star.querySelector('.wvLiveControlLabel').textContent=f?'Favoritado':'Favoritar';star.setAttribute('aria-label',f?'Favoritado':'Favoritar');$('playFav').textContent=f?'♥ Favorito':'♡ Favoritar'}
 updateFavorite();if($('video').readyState>=2&&!$('video').paused)liveOsdReady(i);else liveOsdPrevious();
 var waiting=!!i.direct,requestBusy=false,lastRequest=0;
 function valid(){return serial===liveInfoSerial&&active&&playing&&chosen===i&&sameLiveInfoScope(scope,i)}
 function draw(){if(!valid())return;
  var now=Date.now()/1000,current=liveInfoRows.find(function(r){return r.start<=now&&now<r.end}),next=liveInfoRows.find(function(r){return r.start>now}),v=$('video'),
      label=liveQualityName(i.name).label||(v.readyState>=2?liveResolution(Number(v.videoHeight)):'')||'';
  quality._wvValue.textContent=label;quality.setAttribute('aria-label',label?'Selecionar qualidade: '+label:'Selecionar qualidade');
  nowTitle.textContent=current?(current.title||'Programa sem título')+' · '+liveTime(current.start)+' – '+liveTime(current.end):waiting?'Consultando programação…':'Programação indisponível no momento';
  nextTitle.textContent=next?(next.title||'Programa sem título')+' · '+liveTime(next.start):'—';progress.hidden=!current;
  if(current){var ratio=Math.max(0,Math.min(100,(now-current.start)/(current.end-current.start)*100));fill.style.width=ratio+'%';progress.setAttribute('aria-valuenow',String(Math.round(ratio)))}
 }
 function fetchGuide(){
  if(!i.direct||!valid()||requestBusy)return;
  requestBusy=true;lastRequest=Date.now();
  var view=liveUnifiedView&&liveUnifiedView.valid()?liveUnifiedView:null;
  var request=view&&view.shortGuide?view.shortGuide(i):liveExtendedSchedule(i).then(function(result){return result?liveExtendedPrograms(result):boundedCheck('xtream/epg',{token:token,version:i.version,category:i.category,id:i.id},8000)});
  request.then(function(rows){
   if(valid()){rememberLiveInfo(i,rows);liveInfoRows=liveInfoSnapshot.rows}
  }).catch(function(){}).then(function(){if(valid()){requestBusy=false;waiting=false;draw()}})
 }
 if(liveInfoSnapshot&&sameLiveInfoScope(liveInfoSnapshot.scope,i)&&Date.now()-liveInfoSnapshot.at<60000){liveInfoRows=liveInfoSnapshot.rows;waiting=false;lastRequest=liveInfoSnapshot.at}
 else if(i.direct)fetchGuide();
 draw();
 if(open){enterLiveControls();var remembered=focused&&$(focused);if(usableFocus(remembered))remembered.focus();else liveOsdFocus()}
 liveInfoTimer=setInterval(function(){if(!valid()){if(serial===liveInfoSerial)clearLiveInfo();return}draw();if(i.direct&&Date.now()-lastRequest>=60000&&!liveInfoRows.some(function(row){return row.end>Date.now()/1000}))fetchGuide()},1000)
}
function clearLivePreview(){cancelMediaRequests();livePreviewSerial++;clearTimeout(livePreviewTimer);livePreviewTimer=null;clearInterval(liveEpgTimer);liveEpgTimer=null;if(livePreview){
  var v=livePreview, panel=v._wvLoading, released=detachMedia(v);
  livePreview=null;v._wvPreviewPlaying=null;
  if(panel)panel.remove();
  v._wvLoading=v._wvFullLoading||null;
  v.removeAttribute('aria-label');v.tabIndex=0;v.preload='metadata';v.classList.remove('previewVideo','hidden');
  var anchor=v._wvLoading||$('playBlocked');
  anchor.parentNode.insertBefore(v,anchor);
  return released
}}
function categoryWindow(list,rows,append){
 var start=Math.max(0,rows.findIndex(function(x){return x.id===group}));
 function draw(offset,focus){
  list.textContent='';
  if(offset)list.appendChild(btn('← Anteriores',function(){draw(offset-40,true)},'categoryButton'));
  rows.slice(offset,offset+40).forEach(append);
  if(offset+40<rows.length)list.appendChild(btn('Mais categorias →',function(){draw(offset+40,true)},'categoryButton'));
  if(focus&&list.children.length)list.children[offset?1:0].focus()
 }
 draw(Math.floor(start/40)*40,false)
}
function liveCinema(c,valid,returnLive){
clearLivePreview();var shell=el('div','liveCinema'),left=el('aside','liveCategories'),middle=el('section','liveChannels'),right=el('section','livePreview');shell.appendChild(left);shell.appendChild(middle);shell.appendChild(right);c.appendChild(shell);
var direct=!!v3.direct,loadSerial=0,openSelectedFull=null,selectedButton=null,loadedCategory=null;var title=el('h2','','Categorias'),list=el('div','liveScroll'),head=el('h2','','TV ao vivo'),channels=el('div','liveScroll'),status=el('p','caption','Carregando categorias…');left.appendChild(title);left.appendChild(list);middle.appendChild(head);middle.appendChild(status);middle.appendChild(channels);
right.appendChild(el('div','previewEmpty','Selecione um canal para visualizar.'));right.appendChild(el('p','caption','A programação depende do EPG disponibilizado pelo provedor.'));
function preview(i,b){if(selectedButton===b)return;clearLivePreview();selectedButton=b;var prepared=null,preparedAt=0,wantFull=false,fullStarted=false,serial=livePreviewSerial,deviceToken=token,version=v3.version,profile=profileId,device=profileDevice;function selected(){return valid()&&serial===livePreviewSerial&&current!=='home'&&token===deviceToken&&v3.version===version&&profileId===profile&&profileDevice===device}function request(action,args,ms){if(!selected())return Promise.reject(Error('Prévia alterada'));return boundedCheck('xtream/'+action,Object.assign({token:deviceToken,version:version},args),ms)}Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),function(x){var on=x===b;x.classList.toggle('selected',on);x.setAttribute('aria-pressed',String(on));var detail=x.querySelector('.channelNow');if(detail){detail.hidden=true;detail.textContent=''}var bar=x.querySelector('.channelProgress');if(bar){bar.hidden=true;bar.firstChild.style.width='0%'}});right.textContent='';var stage=el('div','wvPreviewStage'),v=$('video');
v._wvFullLoading=v._wvLoading;
v.controls=false;v.tabIndex=-1;v.preload='none';v.classList.add('previewVideo');v.setAttribute('aria-label','Prévia: '+i.name);
livePreview=v;v._wvLoading=mediaLoading(i.name,false);stage.appendChild(v._wvLoading);right.appendChild(stage);stage.appendChild(v);mediaLoadingState(v,'opening');warmMediaEngine(i);var blocked=el('div','previewEmpty previewBlocked hidden');blocked.appendChild(el('strong','','Prévia indisponível neste modo'));blocked.appendChild(el('p','caption',cinemaOnly?'Não foi possível preparar a transmissão. Tente novamente ou abra em tela cheia.':'A origem usa HTTP. Utilize o player nativo MSX.'));if(msxCinema&&!cinemaOnly){blocked.appendChild(el('p','caption','Perfil Principal: abra Seleção do Cinema nas configurações do MSX.'));blocked.appendChild(btn('Voltar ao MSX',function(){if(selected())returnSelectionToMsx(i)},'primary'))}stage.appendChild(blocked);right.appendChild(el('h2','',i.name));right.appendChild(el('p','caption',i.group));var msg=el('p','caption','Preparando canal…');msg.setAttribute('role','status');right.appendChild(msg);var actions=el('div','heroActions');function enterFull(){if(!selected()||fullStarted)return;fullStarted=true;var next=null;if(cinemaOnly&&prepared&&Date.now()-preparedAt<60000&&!v.error&&(!v._wvMetric||!v._wvMetric.failure)){try{var u=new URL(prepared.url);if(u.origin===location.origin&&u.pathname.indexOf('/api/device/hls/')===0)next=Object.assign({},i,{url:prepared.url,viewTicket:prepared.view_ticket,relayTicket:prepared.relay_ticket,previewHandoff:true})}catch(e){}}var released=clearLivePreview(),transition=livePreviewSerial,openedFull=false;msg.textContent='Abrindo em tela cheia…';function open(){if(openedFull)return;openedFull=true;if(active&&transition===livePreviewSerial&&token===deviceToken&&profileId===profile&&profileDevice===device)play(next||(cinemaOnly&&i.token?Object.assign({},i,{resolved:true,fastLiveToken:true}):i))}if(released){var wait=setTimeout(open,300);released.then(function(){clearTimeout(wait);open()});}else open()}openSelectedFull=function(){if(!selected()||fullStarted||wantFull)return;wantFull=true;msg.textContent='Abrindo em tela cheia…';enterFull()};right.appendChild(el('p','previewHint','Pressione OK novamente no canal para abrir em tela cheia.'));if(!cinemaOnly)actions.appendChild(btn('▶ Tela cheia',openSelectedFull,'primary'));actions.appendChild(btn(favorite(i)?'♥ Favorito':'♡ Favoritar',function(){toggleFav(i);this.textContent=favorite(i)?'♥ Favorito':'♡ Favoritar'}));var controls=btn('Controles',function(){if(!selected())return;setPreviewControls(!v.controls)},'previewControls');controls.setAttribute('aria-pressed','false');function setPreviewControls(open){v.controls=open;controls.setAttribute('aria-pressed',String(open));controls.textContent=open?'Ocultar controles':'Controles'}actions.appendChild(controls);right.appendChild(actions);var guide=el('div','epgGuide');guide.appendChild(el('h3','','Guia do dia'));var gm=el('p','caption','Consultando programação…');guide.appendChild(gm);right.appendChild(guide);livePreviewTimer=setTimeout(function(){livePreviewTimer=null;if(!selected())return;msg.textContent='Abrindo prévia…';(direct?request('epg',{category:i.category,id:i.id},8000):Promise.resolve([])).then(function(rows){if(!selected())return;rememberLiveInfo(i,rows);var entries=Array.isArray(rows)?rows.filter(function(ep){return ep&&typeof ep==='object'}):[],epgRows=entries.slice().sort(function(a,b){return (Number(a.start)||Infinity)-(Number(b.start)||Infinity)});function drawGuide(){if(!selected())return;gm.textContent=epgRows.length?'':'Sem programação disponível.';Array.prototype.forEach.call(guide.querySelectorAll('.epgEntry'),function(line){line.remove()});var now=Date.now()/1000;var detail=b.querySelector('.channelNow'),bar=b.querySelector('.channelProgress');if(detail){detail.hidden=true;detail.textContent=''}if(bar){bar.hidden=true;bar.firstChild.style.width='0%'}var currentEntry=null;epgRows.forEach(function(ep){if(Number.isFinite(ep.start)&&Number.isFinite(ep.end)&&ep.start<=now&&now<ep.end)currentEntry=ep});function fmt(t,label){return t?new Date(t*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}):(label||'Horário não informado')}epgRows.forEach(function(ep){var current=ep===currentEntry,line=el('div','epgEntry'+(current?' onAir':''));line.appendChild(el('small','caption',current?'● AGORA · '+Math.ceil((ep.end-now)/60)+' min restantes':fmt(ep.start,ep.start_label)+' – '+fmt(ep.end,ep.end_label)));line.appendChild(el('strong','',ep.title||'Programa sem título'));if(current){var times=el('small','caption',fmt(ep.start,ep.start_label)+' – '+fmt(ep.end,ep.end_label)),track=el('div','epgProgress'),fill=el('span');fill.style.width=Math.max(0,Math.min(100,(now-ep.start)/(ep.end-ep.start)*100))+'%';track.appendChild(fill);line.appendChild(times);line.appendChild(track);if(detail&&bar){detail.textContent=ep.title||'Programa sem título';detail.hidden=false;bar.hidden=false;bar.firstChild.style.width=fill.style.width}}if(ep.description)line.appendChild(el('p','caption',ep.description));guide.appendChild(line)})}drawGuide();if(epgRows.length){liveEpgTimer=setInterval(function(){if(!selected()){clearInterval(liveEpgTimer);liveEpgTimer=null;return}drawGuide()},5000)}}).catch(function(){if(selected())gm.textContent='Guia não disponibilizado pelo provedor.'});
var previewRetries=0;function refreshAndPlay(){if(!direct)return boundedCheck('catalog/play',{token:deviceToken,version:version,seq:i.seq,relay_hls:cinemaOnly},15000);return request('resolve',{kind:'live',category:i.category,id:i.id},15000).then(function(d){if(!selected())return null;return request('play',{item_token:d.token,relay_hls:cinemaOnly},15000)})}function schedulePreviewRetry(){if(!cinemaOnly||!selected()||previewRetries>=2)return false;if(wantFull){enterFull();return true}previewRetries++;prepared=null;preparedAt=0;mediaLoadingState(v,'opening','Reconectando transmissão…');detachMedia(v);setPreviewControls(false);msg.textContent='Reconectando ('+previewRetries+'/2)…';clearTimeout(livePreviewTimer);livePreviewTimer=setTimeout(function(){livePreviewTimer=null;if(selected())openPreview()},previewRetries===1?750:1500);return true}function openPreview(){if(!selected())return;var opening=cinemaOnly&&i.token?request('play',{item_token:i.token,relay_hls:true},15000).catch(function(e){if(selected()&&e.code===400)return refreshAndPlay();throw e}):refreshAndPlay();opening.then(function(d){if(!d||!selected())return;prepared=d;preparedAt=Date.now();if(wantFull){enterFull();return}attachMedia(v,d.url,true,function(message){if(selected()){msg.textContent=message;if(v._wvMetric&&v._wvMetric.failure==='AUTOPLAY')setPreviewControls(true)}},function(message,transient){if(!selected())return;if(v._wvMetric&&v._wvMetric.failure==='HTTP'){setPreviewControls(false);controls.disabled=true;v.classList.add('hidden');mediaLoadingState(v,'ready');blocked.classList.remove('hidden');msg.textContent=''}else if(transient&&schedulePreviewRetry())return;else if(v.paused)setPreviewControls(true)});v._wvPreviewPlaying=function(){if(selected())msg.textContent=''}}).catch(function(e){if(!selected())return;if(wantFull){enterFull();return}if((e.timeout===true||e.name==='TypeError'||[408,500,502,503,504].indexOf(e.code)>=0)&&schedulePreviewRetry())return;mediaLoadingState(v,'failed','Não foi possível conectar.');msg.textContent='Não foi possível abrir este canal. Selecione-o novamente ou tente em tela cheia.'})}openPreview()},300)}
function loadChannels(cat,pos,trail,focusFirstChannel){var n=++loadSerial;clearLivePreview();openSelectedFull=null;selectedButton=null;loadedCategory=null;var returnKey=returnLive&&itemKey(returnLive),locateQuality=returnLive&&returnLive._wvQualitySwap;returnLive=null;group=cat.id;after=pos;history=trail.slice();Array.prototype.forEach.call(list.querySelectorAll('.categoryButton'),function(b){var selected=b.dataset.category===String(cat.id);b.classList.toggle('selected',selected);b.setAttribute('aria-pressed',String(selected))});head.textContent=cat.name;status.textContent='Carregando canais…';channels.textContent='';right.textContent='';right.appendChild(el('div','previewEmpty','Selecione um canal para visualizar.'));var load=direct?directPost('page',{kind:'live',category:cat.id,after:pos,limit:60}):pageV3('live',cat.id,'',pos,60);function locatePage(d,cursor,stack){
  if(!valid()||n!==loadSerial||!locateQuality||!returnKey)return Promise.resolve(d);
  if((d.items||[]).some(function(item){return itemKey(Object.assign({},item,{direct:direct,version:d.version,group:cat.name}))===returnKey})){
   pos=cursor;trail=stack;after=pos;history=trail.slice();return Promise.resolve(d)
  }
  if(d.next===null||d.next===undefined||d.next===cursor)return Promise.resolve(null);
  var next=d.next;
  return (direct?directPost('page',{kind:'live',category:cat.id,after:next,limit:60}):pageV3('live',cat.id,'',next,60)).then(function(candidate){return locatePage(candidate,next,stack.concat([cursor]))})
 }
 load.then(function(d){
  return locatePage(d,pos,trail).then(function(located){
   if(located||!locateQuality||pos===0||!valid()||n!==loadSerial)return located||d;
   return (direct?directPost('page',{kind:'live',category:cat.id,after:0,limit:60}):pageV3('live',cat.id,'',0,60)).then(function(first){return locatePage(first,0,[])}).then(function(found){return found||d})
  })
 }).then(function(d){if(!valid()||n!==loadSerial)return;loadedCategory=cat.id;status.textContent=(d.count===undefined?d.items.length:d.count)+' canais';if(d.items.length)warmMediaEngine(d.items[0]);var returnButton=null;d.items.forEach(function(i){i.direct=direct;i.version=d.version;i.group=cat.name;var b=btn('',function(){
 clearTimeout(focusDelay);
 if(selectedButton!==b)preview(i,b);
 if(openSelectedFull)openSelectedFull()
},'channelButton');
 b.addEventListener('focus',function(){if(valid()&&n===loadSerial&&selectedButton!==b)preview(i,b)});
 var icon=el('div','channelArt');icon.setAttribute('aria-hidden','true');icon.appendChild(el('span','channelFallback','TV'));if(i.logo&&i.logo.indexOf('https://')===0)icon.appendChild(coverImage(i.logo));b.appendChild(icon);var body=el('div','channelIdentity');body.appendChild(el('span','channelName',i.name));var now=el('small','channelNow');now.hidden=true;body.appendChild(now);var track=el('div','channelProgress');track.hidden=true;track.appendChild(el('span'));body.appendChild(track);b.appendChild(body);b.setAttribute('aria-label',i.name);b.setAttribute('aria-pressed','false');channels.appendChild(b);if(returnKey&&itemKey(i)===returnKey)returnButton=b});if(cinemaOnly)rememberLiveChannels(d.items,{category:cat.id,name:cat.name,cursor:pos,stack:trail.slice(),next:d.next});if(trail.length)channels.appendChild(btn('← Anterior',function(){var prev=trail.slice();loadChannels(cat,prev.pop(),prev,true)}));if(d.next!==null&&d.next!==undefined)channels.appendChild(btn('Próxima página →',function(){loadChannels(cat,d.next,trail.concat([pos]),true)}));if(!d.items.length)status.textContent='Nenhum canal nesta categoria.';if(returnButton)focusLiveList(returnButton,channels);else if(focusFirstChannel&&(!shell.contains(document.activeElement)||channels.contains(document.activeElement))){var first=channels.querySelector('button');if(first)focusLiveList(first,channels)}}).catch(function(e){if(valid()&&n===loadSerial)status.textContent='Não foi possível carregar canais. Selecione a categoria novamente.'})}
var categories=direct?directPost('categories',{kind:'live'}):Promise.resolve((v3.groups||[]).filter(function(g){return g.kind==='live'}).map(function(g){return {id:g.category,name:g.category}}));categories.then(function(cats){if(!valid())return;if(current==='sport')cats=cats.filter(function(cat){return /futebol|esport|sport|premiere|jogos|nba|espn|soccer/i.test(cat.name)});if(!cats.length){status.textContent='Nenhuma categoria disponível.';return}if(!cats.some(function(x){return x.id===group})){group=cats[0].id;resetPage()}categoryWindow(list,cats,function(cat){var b=btn(cat.name,function(){if(loadedCategory===cat.id){var first=channels.querySelector('.channelButton.selected')||channels.querySelector('button');if(first)focusLiveList(first,channels);return}loadChannels(cat,0,[],false)},'categoryButton'+(group===cat.id?' selected':''));b.dataset.category=String(cat.id);b.setAttribute('aria-pressed',String(group===cat.id));list.appendChild(b)});loadChannels(cats.find(function(x){return x.id===group}),after,history,false)}).catch(function(e){if(valid())status.textContent='Não foi possível carregar categorias.'});
}
function recommendationPlan(favorites,recent,resuming){
 var weights=Object.create(null),excluded=Object.create(null),seen=Object.create(null);
 function visit(i,weight){if(!i)return;var kind=i.kind==='episode'?'series':i.kind,id=i.kind==='episode'?i.series_id:i.id,cat=String(i.category||'');if((kind!=='movie'&&kind!=='series')||!/^\d{1,18}$/.test(cat)||!/^\d{1,18}$/.test(String(id||'')))return;var key=[kind,cat,String(id)].join('|'),group=kind+'|'+cat;excluded[key]=true;if(!seen[key]){seen[key]=true;if(!weights[group])weights[group]={kind:kind,category:cat,score:0};weights[group].score+=weight}}
 favorites.forEach(function(i){visit(i,3)});recent.forEach(function(i){visit(i,2)});resuming.forEach(function(i){visit(i,1)});
 return {groups:Object.keys(weights).map(function(k){return weights[k]}).sort(function(a,b){return b.score-a.score||a.kind.localeCompare(b.kind)||a.category.localeCompare(b.category)}).slice(0,3),excluded:excluded}
}
function recommendationCandidates(plan,group,rows){var result=[];if(!Array.isArray(rows))return result;rows.forEach(function(i){if(!i||i.kind!==group.kind||String(i.category)!==group.category||!/^\d{1,18}$/.test(String(i.id||'')))return;var key=[i.kind,String(i.category),String(i.id)].join('|');if(plan.excluded[key])return;plan.excluded[key]=true;result.push(i)});return result}
function recommendedRow(c,valid){var revision=v3.version,pid=profileId;function scoped(d){return Object.keys(d).map(function(k){return d[k]}).filter(function(i){return i&&i.direct&&i.version===revision})}var plan=recommendationPlan(scoped(favs),scoped(readRecent()),scoped(readResume()));if(!plan.groups.length)return;var section=el('section','section'),head=el('h2','','Para você'),note=el('p','caption','Com base nas categorias dos seus favoritos e histórico.'),rail=el('div','rail');section.appendChild(head);section.appendChild(note);section.appendChild(rail);c.appendChild(section);var count=0,failed=false;function current(){return valid()&&v3.version===revision&&profileId===pid&&section.isConnected}plan.groups.reduce(function(chain,g){return chain.then(function(){if(!current()||count>=12)return;return directPost('page',{kind:g.kind,category:g.category,after:0,limit:20,order:'provider'}).then(function(d){if(!current()||d.version!==revision)return;recommendationCandidates(plan,g,d.items).slice(0,Math.min(4,12-count)).forEach(function(i){i.direct=true;i.version=revision;i.group='Sugestão para você';rail.appendChild(tile(i));count++})}).catch(function(){failed=true})})},Promise.resolve()).then(function(){if(!current())return;if(!count)note.textContent=failed?'Não foi possível carregar sugestões agora.':'Nenhum novo título encontrado nas categorias preferidas.';else if(failed)note.textContent+=' Algumas categorias indisponíveis.'})}
function surpriseShuffle(rows){var a=rows.slice();for(var j=a.length-1;j>0;j--){var k=Math.floor(Math.random()*(j+1)),t=a[j];a[j]=a[k];a[k]=t}return a}
function surpriseGroups(kind,cats,plan){var allowed=Object.create(null),used=Object.create(null),out=[];cats.forEach(function(c){var id=String(c.id);if(/^\d{1,18}$/.test(id))allowed[id]=c});plan.groups.forEach(function(g){if(g.kind===kind&&allowed[g.category]&&!used[g.category]){used[g.category]=true;out.push({kind:kind,category:g.category,name:allowed[g.category].name,personal:true})}});surpriseShuffle(Object.keys(allowed).filter(function(id){return !used[id]})).forEach(function(id){if(out.length<3)out.push({kind:kind,category:id,name:allowed[id].name,personal:false})});return out.slice(0,3)}
function surpriseCandidates(plan,g,rows){return surpriseShuffle(recommendationCandidates(plan,g,rows)).slice(0,8).map(function(i){return {item:i,category:g.name,personal:g.personal}})}
function surpriseScreen(c,valid){var revision=v3.version,pid=profileId,run=0;c.appendChild(el('h1','','Sessão Surpresa'));c.appendChild(el('p','caption','Sem saber o que assistir? Escolha um tipo de conteúdo e descubra um título da sua lista.'));var actions=el('div','toolbar'),result=el('section','emptyCard');c.appendChild(actions);c.appendChild(result);var pool=[],index=0,failed=false,source=null;
 function alive(n){return valid()&&profileId===pid&&v3.version===revision&&n===run}
 function display(n){if(!alive(n))return;var focused=document.activeElement,restore=result.contains(focused)||focused===document.body||focused===source;result.textContent='';var entry=pool[index];if(!entry){result.appendChild(el('p','',failed?'Não foi possível encontrar mais sugestões. Tente novamente.':'Nenhum novo título encontrado nesta sessão.'));return}var i=entry.item;i.direct=!!v3.direct;i.version=revision;i.group=entry.category;result.appendChild(el('p','caption',entry.personal?'Com base nas suas preferências':'Descoberta da lista'));var grid=el('div','surprisePick');var poster=tile(i);poster.title=homeTitle(i.name);poster.setAttribute('aria-label',homeTitle(i.name));poster.querySelector('.name').textContent=homeTitle(i.name);grid.appendChild(poster);var info=el('div');info.appendChild(el('h2','',homeTitle(i.name)));info.appendChild(el('p','caption',entry.category));var watch=btn(i.direct&&i.kind==='series'?'▶ Escolher episódio':'▶ Assistir agora',function(){if(alive(n))play(i)},'primary');info.appendChild(watch);
 info.appendChild(btn('Ver detalhes',function(){if(alive(n))details(i)}));if(index+1<pool.length)info.appendChild(btn('Outra sugestão',function(){index++;display(n)}));grid.appendChild(info);result.appendChild(grid);if(restore)homeUtilityFocus(watch)}
 function start(kind){source=document.activeElement;var n=++run;pool=[];index=0;failed=false;result.textContent='Buscando uma surpresa…';if(!v3.direct){
  homeRequest(kind).then(function(items){return homeWithArt(items,function(){return alive(n)})}).then(function(items){if(!alive(n))return;pool=surpriseShuffle(items).slice(0,8).map(function(i){return {item:i,category:i.category,personal:false}});display(n)}).catch(function(){if(alive(n)){failed=true;display(n)}});return
 }function scoped(d){return Object.keys(d).map(function(k){return d[k]}).filter(function(i){return i&&i.direct&&i.version===revision})}var plan=recommendationPlan(scoped(favs),scoped(readRecent()),scoped(readResume()));directPost('categories',{kind:kind}).then(function(cats){if(!alive(n))return;return surpriseGroups(kind,cats,plan).reduce(function(chain,g){return chain.then(function(){if(!alive(n))return;return directPost('page',{kind:g.kind,category:g.category,after:0,limit:20}).then(function(d){if(alive(n)&&d.version===revision)pool=pool.concat(surpriseCandidates(plan,g,d.items))}).catch(function(){failed=true})})},Promise.resolve())}).then(function(){
  if(!alive(n))return [];
  var selected=pool;return homeWithArt(selected.map(function(entry){return entry.item}),function(){return alive(n)}).then(function(items){
   if(items.length)return selected.filter(function(entry){return items.indexOf(entry.item)!==-1});
   if(!alive(n))return [];
   return homeRequest(kind).then(function(rows){return homeWithArt(rows,function(){return alive(n)})}).then(function(rows){
    return surpriseShuffle(rows).slice(0,8).map(function(i){return {item:i,category:i.category,personal:false}})
   })
  })
 }).then(function(entries){if(alive(n)){pool=entries;display(n)}}).catch(function(){if(alive(n)){failed=true;display(n)}})}
 actions.appendChild(btn('Escolher um filme',function(){start('movie')},'primary'));actions.appendChild(btn('Escolher uma série',function(){start('series')},'primary'));actions.appendChild(btn('Voltar ao início',homeBackShortcut));result.appendChild(el('p','caption','Escolha filme ou série para começar. Nenhuma reprodução será iniciada automaticamente.'))}
var wvHomeView=null,wvHomeRefreshRequest=0,HOME_SNAPSHOT='wv_home_snapshot_v1:',HOME_SNAPSHOT_AGE=86400000;
function homeScope(){return v3&&profileDevice?[profileDevice,v3.version].map(encodeURIComponent).join(':'):''}
function homePublicArt(value){try{var u=new URL(homeArtUrl(value));return !u.search&&!u.hash&&u.hostname==='image.tmdb.org'&&/^\/t\/p\/[a-z0-9]+\/[A-Za-z0-9_.-]+\.(?:jpe?g|png|webp)$/i.test(u.pathname)?u.href:''}catch(e){return ''}}
function homeSnapshotSafeArt(i,k){
 var preferred=i['snapshot_'+k],row=i.snapshot;
 if(row&&row[k])preferred=row[k];
 if(preferred){try{var url=new URL(homeArtUrl(preferred));if(!url.search&&!url.hash&&!url.username&&!url.password&&/\.(?:jpe?g|png|webp|avif)$/i.test(url.pathname))return url.href}catch(e){}}
 return homePublicArt(i[k])
}
function homeArtStorageUrl(value){
 var safe=homeArtUrl(value);if(!safe)return '';
 if(homePublicArt(safe))return safe;
 try{
  var u=new URL(safe),path=u.pathname;
  if(u.search||u.hash||u.port||!/^(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+$/i.test(u.hostname)
    ||!/^\/(?:[^/]+\/){0,4}(?:art|artwork|assets|covers?|images?|posters?|static|thumbs?|uploads?)\/(?:[^/]+\/){0,3}[^/]+\.(?:jpe?g|png|webp|avif)$/i.test(path))return '';
  return path.split('/').slice(1).every(function(part){return /^[A-Za-z0-9_.-]{1,160}$/.test(part)&&part!=='.'&&part!=='..'&&!/^(?:live|movie|series|play|stream|get|token|api|playlist|m3u|xtream|auth)$/i.test(part)})?safe:''
 }catch(e){return ''}
}
function homeArtworkId(i){
 if(!i||!i.version)return '';
 var kind=i.kind==='episode'?'series':i.kind,key=i.kind==='episode'?i.series_id:i.id;
 return i.direct&&key!=null?'id|'+kind+'|'+key:!i.direct&&i.seq?'seq|'+i.seq:''
}
function homeArtworkTitle(i){
 var kind=i.kind==='episode'?'series':i.kind,name=i.seriesName||i.name;
 return kind+'|'+homeTitle(name).normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
}
function homeArtIndex(view,item){
 var name=homeArtworkTitle(item),year=homeYear(item.year||item.releaseDate||item.releasedate),key=homeArtworkId(item);
 var row={logo:homeArtUrl(item.logo),poster:homeArtStorageUrl(homeSnapshotSafeArt(item,'logo')),
  backdrop:homeArtStorageUrl(homeSnapshotSafeArt(item,'backdrop')),year:year};
 if(!row.logo&&!row.poster&&!row.backdrop)return;
 if(key)view.art[key]=row;
 var exact='title|'+name+'|'+year,loose='name|'+name,previous=view.art[loose];
 view.art[exact]=row;
 if(previous===null||previous&&previous.year&&year&&previous.year!==year)view.art[loose]=null;
 else if(!previous||!previous.logo||!previous.year&&year)view.art[loose]=row
}
function homeArtMatch(i){
 var view=wvHomeView;if(!view||view.scope!==homeScope()||!view.art||!i||i.version!==v3.version)return null;
 var title=homeArtworkTitle(i),year=homeYear(i.year||i.releaseDate||i.releasedate),fallback=view.art['name|'+title];
 return view.art[homeArtworkId(i)]||view.art['title|'+title+'|'+year]||
  (fallback&&(!year||!fallback.year||year===fallback.year)?fallback:null)
}
function homePosterOptions(i,fetched){
 var result=[],seen=Object.create(null),known=homeArtMatch(i);
 function add(value,publicUrl){
  var url=homeArtSize(value,'poster');if(!url||seen[url])return;seen[url]=true;
  result.push({url:url,publicUrl:publicUrl?homeArtStorageUrl(publicUrl):''})
 }
 var stored=homeArtStorageUrl(i.poster),catalog=homeArtStorageUrl(homeSnapshotSafeArt(i,'logo'));
 add(stored,stored);
 if(known){add(known.poster,known.poster);add(known.logo,homeArtStorageUrl(known.logo)===known.poster?known.poster:'')}
 add(catalog,catalog);add(i.logo,homePublicArt(i.logo));
 if(fetched){
  var safe=homeArtStorageUrl(homeSnapshotSafeArt(fetched,'logo'));
  add(safe,safe);add(fetched.logo,'')
 }
 return result
}
function homeApplySavedArt(target,item,previous){
 if(['movie','series','episode'].indexOf(item.kind)<0)return target;
 var cover=homePosterOptions(item).find(function(row){return row.publicUrl}),known=homeArtMatch(item);
 var poster=cover&&cover.publicUrl||homeArtStorageUrl(previous&&previous.poster);
 var backdrop=homeArtStorageUrl(homeSnapshotSafeArt(item,'backdrop'))||
  known&&known.backdrop||homeArtStorageUrl(previous&&previous.backdrop);
 if(poster)target.poster=poster;
 if(backdrop)target.backdrop=backdrop;
 var year=homeYear(item.year||item.releaseDate||item.releasedate||previous&&previous.year);
 if(year)target.year=year;
 return target
}
function homeBackfillArtwork(item,poster,lookup){
 var clean=homeArtStorageUrl(poster);
 if(!clean||!v3||item.version!==v3.version||['movie','series','episode'].indexOf(item.kind)<0)return;
 var historyKey=resumeKey(item),key=itemKey(item),safeBackdrop=homeArtStorageUrl(homeSnapshotSafeArt(lookup,'backdrop'));
 function patch(rows,k,writer){
  var record=k&&rows[k];if(!record||record===true||record.version!==item.version)return;
  if(record.poster===clean&&(!safeBackdrop||record.backdrop===safeBackdrop))return;
  record.poster=clean;if(safeBackdrop)record.backdrop=safeBackdrop;writer(rows)
 }
 patch(readResume(),historyKey,writeResume);patch(readRecent(),historyKey,writeRecent);
 patch(laterRead(),key,function(rows){localWrite(profileKey('wv_later_v1'),rows)});
 patch(favs,key,function(rows){localWrite(profileKey('wv_favs'),rows)})
}
function homeSnapshotItems(items,kind){if(!Array.isArray(items))return [];return items.slice(0,16).reduce(function(out,i){if(!i||i.snapshot===null||i.kind!==kind||typeof i.name!=='string'||!i.name)return out;var n={kind:kind,name:i.name.slice(0,200),logo:homeSnapshotSafeArt(i,'logo'),backdrop:homeSnapshotSafeArt(i,'backdrop')};if(i.snapshot&&typeof i.snapshot==='object'){i=Object.assign({},i.snapshot,{kind:kind});if(typeof i.name!=='string'||!i.name)return out;n.name=i.name.slice(0,200)}if(/:\/\/|\b(?:token|password|username|api[_-]?key)\s*=/i.test(n.name))return out;['id','seq','category','category_name','year','added_at','rating','duration','releaseDate','releasedate'].forEach(function(k){var val=i[k];if(typeof val==='number'&&isFinite(val)||typeof val==='string'&&val.length<=160&&!/:\/\/|\b(?:token|password|username|api[_-]?key)\s*=/i.test(val))n[k]=val});if(n.id!=null||n.seq!=null)out.push(n);return out},[])}
function homeSnapshotHero(i){if(!i||typeof i.key!=='string'||i.key.length>400)return null;var art=homeSnapshotSafeArt({snapshot_backdrop:i.backdrop},'backdrop');return art?{key:i.key,backdrop:art}:null}
function homeRememberHero(h,img){
 var view=wvHomeView,scope=homeScope(),i=h._wvHeroItem;
 if(!view||view.scope!==scope||!view.root.contains(h)||!h.isConnected||!i||!img||!img.naturalWidth)return;
 var art=img._wvPublicBackdrop||homePublicArt(img.currentSrc||img.src),hero=homeSnapshotHero({key:itemKey(i),backdrop:art});
 if(!hero)return;
 i.snapshot_backdrop=hero.backdrop;homeArtIndex(view,i);
 clearTimeout(view.heroSave);
 view.heroSave=setTimeout(function(){
  if(wvHomeView!==view||view.scope!==homeScope()||view.auth!==token)return;
  var d=homeSnapshotRead();
  if(!d.movie.length&&!d.series.length||d.hero&&d.hero.key===hero.key&&d.hero.backdrop===hero.backdrop)return;
  if(!d.movie.concat(d.series).some(function(row){return itemKey(Object.assign({},row,{direct:!!v3.direct,version:v3.version,group:row.category_name||row.category}))===hero.key}))return;
  d.hero=hero;
  var original=localRead(HOME_SNAPSHOT+scope,null);if(!original)return;
  d.schema=1;d.at=original.at;localWrite(HOME_SNAPSHOT+scope,d)
 },120)
}
function homeFromSnapshot(i){return i&&typeof i==='object'?Object.assign({},i,{snapshot_logo:i.logo,snapshot_backdrop:i.backdrop}):i}
function homeSnapshotRead(){var scope=homeScope(),d=scope&&localRead(HOME_SNAPSHOT+scope,null);if(!d||d.schema!==1||!Array.isArray(d.movie)||!Array.isArray(d.series)||!Number.isFinite(d.at)||d.at>Date.now()+60000||Date.now()-d.at>HOME_SNAPSHOT_AGE)return {movie:[],series:[]};return {movie:homeSnapshotItems(d.movie.map(homeFromSnapshot),'movie'),series:homeSnapshotItems(d.series.map(homeFromSnapshot),'series'),hero:homeSnapshotHero(d.hero)}}
function homeSnapshotWrite(kind,rows){var scope=homeScope();if(!scope)return;var d=homeSnapshotRead();d[kind]=homeSnapshotItems(rows,kind);d.at=Date.now();d.schema=1;localWrite(HOME_SNAPSHOT+scope,d)}
function homeMount(){var c=$('content'),view=wvHomeView,scope=homeScope();if(!homeView()||!scope){homeCameraMount(null);if(view&&view.root.parentNode===c){homeCoverCancel();view.root.remove();if(heroTimer){clearInterval(heroTimer);heroTimer=null}var oldHero=view.root.querySelector('.homeHero');if(oldHero)oldHero._wvTour=false}return false}
 if(!view||view.scope!==scope||view.auth!==token){homeCoverCancel();var root=el('div','wvHomeView');view=wvHomeView={scope:scope,auth:token,root:root,profile:profileId,requested:wvHomeRefreshRequest,art:Object.create(null),artWatch:[]};c.textContent='';c.appendChild(root);homeCameraMount(root);vodHome(root,function(){return active&&wvHomeView===view&&homeScope()===scope&&token===view.auth},!!v3.direct);return true}
 var resumed=view.root.parentNode!==c;if(resumed){c.textContent='';c.appendChild(view.root)}homeCameraMount(view.root);
 var changedProfile=view.profile!==profileId;if(resumed||changedProfile){view.profile=profileId;var hero=view.root.querySelector('.homeHero'),old=view.root.querySelector('.continueSection'),personal=view.root.querySelector('.wvHomePersonal'),frag=document.createDocumentFragment();if(old)old.remove();continueRow(frag);view.root.insertBefore(frag,hero.nextSibling);if(personal){personal.textContent='';homePersonalRows(personal)}}
 if(view.refresh)view.refresh();if(view.revalidate&&(view.requested!==wvHomeRefreshRequest||!changedProfile&&resumed&&Date.now()-view.lastRequested>=90000)){view.requested=wvHomeRefreshRequest;view.revalidate(true)}homeRestoreCard(false);return true
}
var homeCurations={scope:'',results:Object.create(null)};
function homeRequest(kind,again){
 var version=v3.version,scope=[token,profileDevice,version].join('|');
 if(scope!==homeCurations.scope)homeCurations={scope:scope,results:Object.create(null)};
 var cache=homeCurations.results,entry=cache[kind];
 if(entry&&!again&&Date.now()-entry.at<90000)return entry.result;
 entry=cache[kind]={at:Date.now(),result:boundedCheck('catalog/home',{token:token,version:version,kind:kind,home_fast:msxCinema},10000).then(function(data){if(data.version!==version)throw Error('Catálogo alterado');var rows=Array.isArray(data.items)?data.items:[];rows._wvRefreshing=!!data.refreshing||data.cache==='cold';if(rows._wvRefreshing&&cache[kind]===entry)delete cache[kind];return rows}).catch(function(error){if(cache[kind]===entry)delete cache[kind];throw error})};
 return entry.result
}
function homeLoadedArt(i,valid){
 var candidate=homePosterOptions(i)[0],url=candidate&&candidate.url;if(!url||!valid())return Promise.resolve(false);
 return new Promise(function(done){
  var img=new Image(),pending=true,timer=setTimeout(function(){finish(false);img.removeAttribute('src')},2300);
  function finish(ok){if(!pending)return;pending=false;clearTimeout(timer);img.onload=img.onerror=null;done(ok&&valid())}
  img.onload=function(){finish(img.naturalWidth>=96&&img.naturalHeight>=96)};
  img.onerror=function(){finish(false)};img.referrerPolicy='no-referrer';img.src=url
 })
}
function homeWithArt(items,valid,onProgress){
 var candidates=homeUnique(items),good=[],at=0;
 function next(){
  if(!valid()||good.length>=16||at>=candidates.length)return Promise.resolve(good);
  if(homeRemoteBusy()&&msxCinema)return homeWhenQuiet().then(function(ok){return ok?next():good});
  var batch=candidates.slice(at,at+2);at+=batch.length;
  return Promise.all(batch.map(function(i){return homeLoadedArt(i,valid)})).then(function(results){
   if(!valid())return good;
   results.forEach(function(ok,n){if(ok)good.push(batch[n])});
   if(onProgress&&good.length)onProgress(good);
   return next()
  })
 }
 return next()
}
function directHome(c,valid){vodHome(c,valid,!!(v3&&v3.direct))}
function vodHome(c,valid,direct,legacy){
 homeNavInvalidate();
 var hero=el('section','hero homeHero'),placeholder=el('div','heroContent wvHomeLoading','Carregando destaques…');
 hero.appendChild(placeholder);c.appendChild(hero);homeNavHero=hero;heroIndex=0;
 var warm=legacy?{movie:[],series:[]}:homeSnapshotRead();
 if(wvHomeView&&wvHomeView.root===c)['movie','series'].forEach(function(kind){
  scopeRows(warm[kind],kind).forEach(function(i){homeArtIndex(wvHomeView,i)})
 });
 continueRow(c);
 var top=el('div','homeRankings'),movieLane=el('div'),seriesLane=el('div'),third=el('div'),personal=el('div','wvHomePersonal');
 c.appendChild(top);top.appendChild(movieLane);top.appendChild(seriesLane);c.appendChild(third);c.appendChild(personal);
 homePersonalRows(personal);
 var utilities=el('div','homeUtilities'),surprise=el('section','surpriseEntry'),intro=el('div');
 intro.appendChild(el('h2','','Sessão Surpresa'));intro.appendChild(el('p','caption','Descubra um filme ou uma série da sua lista.'));
 surprise.appendChild(intro);var choose=btn('🎲 Escolher por mim',function(){homeOpenShortcut('surprise','wvSurpriseShortcut')},'primary');choose.id='wvSurpriseShortcut';surprise.appendChild(choose);if(!legacy)utilities.appendChild(surprise);laterShortcut(utilities);c.appendChild(utilities);
 var slides=[],seeds={movie:[],series:[]},examined=Object.create(null),looking=false;
 hero._wvSlides=slides;
 function seed(kind,items){
  if(!valid())return;
  seeds[kind]=homeUnique(items).slice(0,8);
  var selected=homeUnique(seeds.movie.slice(0,4).concat(seeds.series.slice(0,4),
     seeds.movie.slice(4),seeds.series.slice(4))).slice(0,8);
  slides.splice(0,slides.length);Array.prototype.push.apply(slides,selected);hero._wvSlides=slides;
  if(hero._wvShown){
   hero._wvSelectedSlide=slides.findIndex(function(item){return itemKey(item)===hero._wvShown});
   if(hero._wvSelectedSlide>=0){
    heroIndex=hero._wvSelectedSlide;var fresh=slides[heroIndex],shown=hero._wvHeroItem;
    if(shown&&(shown.name!==fresh.name||shown.logo!==fresh.logo)){hero._wvShown=null;drawHero(hero,slides,fresh)}
   }
  }
  var dots=hero.querySelector('.dots');if(dots)syncHeroDots(hero,dots,slides);
  pickOpening()
 }
 function stillOpening(){return valid()&&hero.isConnected&&!hero._wvShown}
 function pickOpening(){
  if(!stillOpening()||looking)return;
  var batch=slides.filter(function(item){return !examined[itemKey(item)]}).slice(0,2);
  if(!batch.length){placeholder.textContent='Explore seu catálogo de filmes e séries';return}
  looking=true;
  var loads=batch.map(function(item){examined[itemKey(item)]=true;return homeHeroCandidate(hero,item,stillOpening).catch(function(){return null})});
  function next(n){
   if(!stillOpening()){looking=false;return}
   if(n>=loads.length){looking=false;pickOpening();return}
   loads[n].then(function(candidate){
    if(!stillOpening()){looking=false;return}
    if(!candidate){next(n+1);return}
    var first=batch[n];looking=false;heroIndex=Math.max(0,slides.indexOf(first));drawHero(hero,slides,first,candidate);homeTour(hero,slides,visible)
   })
  }
  next(0)
 }
 var lanes={movie:movieLane,series:seriesLane},displayed={movie:[],series:[]},staged={},fingerprints={},pending={movie:false,series:false};
 function visible(){return valid()&&homeView()&&!playing&&hero.isConnected}
 function scopeRows(items,kind){return items.filter(function(i){return i.kind===kind}).map(function(i){return legacy?i:Object.assign({},i,{direct:direct,version:v3.version,group:i.category_name||i.category})})}
 function signature(rows){return rows.map(function(i){return [itemKey(i),i.name,i.logo].join('|')}).join('\n')}
 function renderRows(lane,title,rows,rank){
  var rail=lane.querySelector('.rail'),left=rail?(rail._wvPivotX||rail.scrollLeft):0,focus=document.activeElement,key=rail&&rail.contains(focus)&&focus.dataset.itemKey;
  var ordinal=key&&msxCinema?Array.prototype.indexOf.call(rail.querySelectorAll('[data-item-key]'),focus):-1;
  lane.textContent='';row(lane,title,rows,rank);rail=lane.querySelector('.rail');if(rail){if(homeCameraActive())homePivotMount(rail,left);else rail.scrollLeft=left}
  if(key&&rail){
   var cards=rail.querySelectorAll('[data-item-key]'),next=Array.prototype.find.call(cards,function(n){return n.dataset.itemKey===key});
   // If SWR drops the selected title, stay on its shelf at the closest index.
   if(!next&&ordinal>=0&&cards.length)next=cards[Math.min(ordinal,cards.length-1)];
   if(next)remoteFocus(next)
  }
 }
 function thirdRows(){var all=[displayed.movie,displayed.series],remaining=all[0].slice(10).concat(all[1].slice(10));if(!remaining.length)remaining=all[0].slice(0,4).concat(all[1].slice(0,4));var ordered=remaining.slice().sort(function(a,b){return (Number(b.added_at)||0)-(Number(a.added_at)||0)}),now=Date.now()/1000,recent=ordered.filter(function(i){return i.added_at&&now-i.added_at<=30*86400}),next=recent.length>=3?recent:ordered, sig=signature(next);if(fingerprints.third!==sig){fingerprints.third=sig;renderRows(third,recent.length>=3?'Lançamentos':'Em alta',next,false)}}
 function apply(kind,rows){if(!valid()||!rows.length)return;if(!visible()&&!legacy){staged[kind]=rows;return}var sig=signature(rows);if(fingerprints[kind]===sig)return;fingerprints[kind]=sig;displayed[kind]=rows;if(wvHomeView&&wvHomeView.root===c){rows.forEach(function(i){homeArtIndex(wvHomeView,i)});wvHomeView.artWatch=wvHomeView.artWatch.filter(function(entry){return entry.alive()&&!entry.paint()})}seed(kind,rows);renderRows(lanes[kind],kind==='movie'?'Top 10 filmes':'Top 10 séries',rows,true);thirdRows();if(visible())homeRestoreCard(false)}
 ['movie','series'].forEach(function(kind){var rows=scopeRows(warm[kind],kind);if(rows.length)apply(kind,rows);else lanes[kind].appendChild(el('p','caption wvHomeLoading',kind==='movie'?'Carregando Top 10 filmes…':'Carregando Top 10 séries…'))});
 if(slides.length){var index=warm.hero?slides.findIndex(function(i){return itemKey(i)===warm.hero.key}):-1;heroIndex=Math.max(0,index);var first=slides[heroIndex];if(index>=0){first.backdrop=warm.hero.backdrop;first.snapshot_backdrop=warm.hero.backdrop}drawHero(hero,slides,first);homeTour(hero,slides,visible)}
 function shelf(kind,tryNumber,force){
  if(!valid()||pending[kind])return;pending[kind]=true;var refreshEpoch=wvHomeRefreshRequest;
  function currentRequest(){return valid()&&refreshEpoch===wvHomeRefreshRequest}
  // Serve a cold Home immediately; a warm Home can keep showing its snapshot
  // during navigation, instead of scheduling background fetches in the same frame.
  var quiet=displayed[kind].length?homeWhenQuiet():Promise.resolve(true);
  var lookup=quiet.then(function(ok){return !ok||!currentRequest()?[]:legacy?legacy:homeRequest(kind,force||tryNumber>0)});
  function retry(){if(currentRequest()&&tryNumber<3)setTimeout(function(){if(currentRequest())shelf(kind,tryNumber+1)},[600,1100,1800][tryNumber]);else if(currentRequest()&&!displayed[kind].length){lanes[kind].textContent='';if(!hero._wvShown)placeholder.textContent='Explore seu catálogo de filmes e séries'}}
  lookup.then(function(items){if(!currentRequest())return null;var rows=scopeRows(items,kind);if(!rows.length)return {rows:rows,refreshing:items._wvRefreshing};return homeWithArt(rows,currentRequest,function(good){if(!displayed[kind].length&&good.length&&!homeRemoteBusy())apply(kind,good.slice())}).then(function(good){return {rows:good,refreshing:items._wvRefreshing}})}).then(function(next){return homeWhenQuiet().then(function(ok){return ok?next:null})}).then(function(next){if(!currentRequest())return;pending[kind]=false;if(!next)return;if(next.rows.length){apply(kind,next.rows);if(!legacy){homeSnapshotWrite(kind,next.rows);if(hero._wvHeroImage)homeRememberHero(hero,hero._wvHeroImage)}}if(next.refreshing){retry()}else if(!displayed[kind].length){lanes[kind].textContent='';if(!hero._wvShown&&!pending.movie&&!pending.series)placeholder.textContent='Explore seu catálogo de filmes e séries'}},function(){if(currentRequest()){pending[kind]=false;retry()}});
 }
 if(wvHomeView&&wvHomeView.root===c){var view=wvHomeView;view.refresh=function(){Object.keys(staged).forEach(function(kind){var rows=staged[kind];delete staged[kind];apply(kind,rows)});var shown=hero._wvHeroItem;if(shown){var parts=homeHeroParts(hero);parts.showFavorite();homeTour(hero,slides,visible)}else pickOpening()};view.revalidate=function(force){if(view.refreshEpoch!==wvHomeRefreshRequest){view.refreshEpoch=wvHomeRefreshRequest;pending.movie=pending.series=false;staged={}}view.lastRequested=Date.now();shelf('movie',0,force);shelf('series',0,force)};view.revalidate(false)}else{shelf('movie',0);shelf('series',0)}

}
function searchWords(s){return String(s||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)}
function titleMatches(name,q){var n=searchWords(name).join(' ');return searchWords(q).every(function(w){return n.indexOf(w)>=0})}
var searchFlight=Promise.resolve();
function fixedSearchScope(){return current==='movie'||current==='series'||current==='live'?current:current==='sport'?'live':''}
function searchScope(){return fixedSearchScope()||(searchScopeOverride!==null?searchScopeOverride:'')}
function searchFromCategory(value,kind){var term=String(value||'').trim();if(!term)return;searchScopeOverride=kind;query=term.toLowerCase();group='';resetPage();$('search').value=term;setSearchOpen(true);clearTimeout(searchTimer);requestSerial++;render()}
function renderDirectSearch(c,valid){var term=query,revision=v3.version,deviceToken=token,device=profileDevice,pid=profileId,direct=!!v3.direct,scope=searchScope();function currentSearch(){return valid()&&v3&&!!v3.direct===direct&&v3.version===revision&&token===deviceToken&&profileDevice===device&&profileId===pid&&query===term&&searchScope()===scope}c.appendChild(el('h1','','Pesquisar no catálogo'));var filters=el('div','toolbar');[['','Todos'],['movie','Filmes'],['series','Séries'],['live','Canais']].filter(function(pair){return !fixedSearchScope()||pair[0]===fixedSearchScope()}).forEach(function(pair){var b=btn(pair[1],function(){searchScopeOverride=pair[0];resetPage();render();var selected=$('content').querySelector('[data-search-kind="'+pair[0]+'"]');if(selected)selected.focus()});b.dataset.searchKind=pair[0];b.setAttribute('aria-pressed',String(scope===pair[0]));filters.appendChild(b)});c.appendChild(filters);var status=el('p','caption','Procurando conteúdos…');c.appendChild(status);if(!searchWords(term).length){status.textContent='Digite palavras-chave, como título, categoria ou gênero.';return}
var results=el('div',scope?'grid':'searchGroups'),sections=Object.create(null),total=0,pageStart=0,visible=0,finished=false,running=false,seen=Object.create(null),found=[],states=(scope?[scope]:['movie','series','live']).map(function(kind){return {kind:kind,cursor:null,done:false}}),turn=0;c.appendChild(results);
if(!scope){[['movie','Filmes'],['series','Séries'],['live','Canais']].forEach(function(pair){var section=el('section','section searchGroup'),grid=el('div','grid'+(pair[0]==='live'?' livegrid':''));section.dataset.resultKind=pair[0];section.hidden=true;section.appendChild(el('h2','',pair[1]));section.appendChild(grid);results.appendChild(section);sections[pair[0]]={section:section,grid:grid}})}
var previous=btn('← Resultados anteriores',function(){pageStart=Math.max(0,pageStart-60);drawMore(true)});previous.hidden=true;c.appendChild(previous);var more=btn('Ver mais resultados',function(){if(pageStart+60<found.length){pageStart+=60;drawMore(true)}else if(!finished&&!running)next()},'primary');more.hidden=true;c.appendChild(more);var retry=btn('Tentar novamente',next);retry.hidden=true;c.appendChild(retry);
function drawMore(move){var end=Math.min(found.length,pageStart+60);if(move){if(scope){results.textContent=''}else{Object.keys(sections).forEach(function(k){sections[k].grid.textContent='';sections[k].section.hidden=true})}visible=pageStart}while(visible<end){var item=found[visible++],bucket=sections[item.kind];if(scope){results.appendChild(tile(item))}else if(bucket){bucket.grid.appendChild(tile(item));bucket.section.hidden=false}}previous.hidden=pageStart===0;more.hidden=pageStart+60>=found.length;if(move){var first=results.querySelector('.tile');if(first)first.focus()}}
function add(i){var key=itemKey(i);if(seen[key])return;seen[key]=true;found.push(i);total++}
function next(){if(running||finished||!currentSearch())return;var state=null;for(var n=0;n<states.length;n++){var candidate=states[turn++%states.length];if(!candidate.done){state=candidate;break}}if(!state)return;running=true;retry.hidden=true;
searchFlight=searchFlight.catch(function(){}).then(function(){if(!currentSearch())return null;var cap=scope?60:20;return direct?boundedCheck('xtream/search',{token:deviceToken,version:revision,query:term,kind:state.kind,cursor:state.cursor,limit:cap},30000):pageV3(state.kind,'',term,state.cursor||0,cap)}).then(function(d){if(!currentSearch()||!d)return;if(d.version!==revision)throw Error('Lista alterada. Atualize o catálogo e pesquise novamente.');d.items.forEach(function(i){if(i.kind!==state.kind)return;if(direct){i.direct=true;i.version=d.version;i.group=i.category_name}add(i)});drawMore(false);state.cursor=d.next;state.done=d.next===null;finished=states.every(function(x){return x.done});status.textContent=total+' resultados'+(finished?' · busca concluída':' · buscando em outras categorias…');if(finished&&!total)status.textContent='Nenhum conteúdo encontrado.';running=false;if(!finished)setTimeout(next,100)
}).catch(function(e){if(currentSearch()){status.textContent='Busca interrompida: '+e.message;retry.hidden=false;running=false}})}next()}
function episodeScope(){return {device:profileDevice,profile:profileId,token:token,version:rev,screen:current,group:group,query:query}}
function sameEpisodeScope(scope){return !!(scope&&active&&v3&&v3.direct&&scope.device===profileDevice&&scope.profile===profileId&&scope.token===token&&scope.version===rev&&scope.version===v3.version&&scope.screen===current&&scope.group===group&&scope.query===query)}
function episodeReturnMatches(origin,item){return !!(origin&&item&&item.direct&&item.kind==='episode'&&sameEpisodeScope(origin.scope)&&item.version===origin.scope.version&&String(item.series_id)===String(origin.series.id)&&String(item.category)===String(origin.series.category))}
function restoreEpisodeOrigin(origin,item){
 var serial=++requestSerial,c=$('content');c.textContent='';var back=btn('← Voltar ao catálogo',function(){render()},'seeAll');c.appendChild(back);back.focus();var msg=el('p','caption','Recuperando temporadas…');msg.setAttribute('role','status');c.appendChild(msg);
 function valid(){return serial===requestSerial&&!playing&&episodeReturnMatches(origin,item)}
 boundedCheck('xtream/resolve',{token:origin.scope.token,version:origin.scope.version,kind:'series',category:origin.series.category,id:origin.series.id},30000).then(function(d){if(!valid())return;if(!d||typeof d.token!=='string'||!d.token)throw Error('Série indisponível');directEpisodes(Object.assign({},origin.series,{token:d.token}),{season:String(item.season),id:String(item.id)})}).catch(function(){if(valid()){msg.textContent='Não foi possível recuperar as temporadas.';c.appendChild(btn('Tentar novamente',function(){if(valid())restoreEpisodeOrigin(origin,item)},'primary'))}})
}
function directEpisodes(i,target){
var sourceCard=homeView()?(homeNavHero&&homeNavHero.isConnected&&(detailReturn&&detailReturn.dataset.itemKey||document.activeElement&&document.activeElement.dataset.itemKey)||itemKey(i)):null;
var catalogView=msxVodCurrent();if(catalogView){msxVodState(catalogView).menu=false;document.body.classList.remove('wvVodBrowse','wvVodMenu')}
episodeOrigin=null;show('detail',false);var serial=++requestSerial,c=$('content'),scope=episodeScope();c.textContent='';
var banner=el('section','seriesBanner');
if(i.logo&&/^https:\/\//i.test(i.logo))banner.style.backgroundImage='linear-gradient(90deg,#100e15fa,#100e1570),url('+JSON.stringify(i.logo)+')';
var back=btn('← Voltar ao catálogo',function(){playSerial++;if(current==='series'&&!query)vodFocus='item:'+itemKey(i);if(sourceCard&&homeView())homeCardReturn=sourceCard;render();if(sourceCard&&document.activeElement===document.body)homeFocus($('topNav').querySelector('[data-nav=home]'))},'seeAll');
banner.appendChild(back);banner.appendChild(el('span','vodEyebrow','SÉRIE'));banner.appendChild(el('h1','',i.name));banner.appendChild(el('p','caption',i.group||'Série'));c.appendChild(banner);back.focus();
var msg=el('p','caption episodeStatus','Carregando temporadas…');msg.setAttribute('role','status');c.appendChild(msg);var body=el('div','episodeCinema');c.appendChild(body);
function valid(){return serial===requestSerial&&!playing&&sameEpisodeScope(scope)}
boundedCheck('xtream/episodes',{token:scope.token,version:scope.version,item_token:i.token},30000).then(function(rows){
if(!valid())return;var seasons=Object.create(null);
rows.forEach(function(e){e.direct=true;e.group='Temporada '+e.season;e.version=i.version;e.category=i.category;e.seriesName=i.name;homeApplySavedArt(e,i);if(e.backdrop)e.snapshot_backdrop=e.backdrop;(seasons[e.season]||(seasons[e.season]=[])).push(e)});
var keys=Object.keys(seasons).sort(function(a,b){return Number(a)-Number(b)});
if(!keys.length){msg.textContent='Nenhum episódio disponível.';return}
var left=el('aside','seasonColumn'),tabs=el('div','seasonTabs'),right=el('section','episodeColumn'),heading=el('h2','episodeHeading'),eps=el('div','episodeList');
left.appendChild(el('h2','','Temporadas'));left.appendChild(tabs);right.appendChild(heading);right.appendChild(eps);body.appendChild(left);body.appendChild(right);
var selected=target&&keys.indexOf(target.season)>=0?target.season:keys[0];msg.textContent=keys.length+' '+(keys.length===1?'temporada':'temporadas')+' · '+rows.length+' episódios disponíveis';
keys.forEach(function(k){var b=btn('Temporada '+k,function(){selected=k;draw()},'categoryButton');b.dataset.season=k;tabs.appendChild(b)});
function draw(){if(!valid())return;Array.prototype.forEach.call(tabs.children,function(b){var on=b.dataset.season===selected;b.classList.toggle('selected',on);b.setAttribute('aria-pressed',String(on))});eps.textContent='';var list=seasons[selected];heading.textContent='Temporada '+selected+' · '+list.length+' '+(list.length===1?'episódio':'episódios');list.slice().sort(function(a,b){return Number(a.episode)-Number(b.episode)}).forEach(function(e){var b=btn('',function(){if(!valid())return;episodeOrigin={scope:scope,series:{id:i.id,category:i.category,kind:'series',direct:true,version:i.version,name:i.name,group:i.group,logo:i.logo}};play(e)},'episodeButton');b.dataset.episodeId=String(e.id);b.appendChild(el('span','episodeNumber',e.episode||'—'));var info=el('div','episodeInfo');info.appendChild(el('strong','',e.name));info.appendChild(el('small','caption',e.group));b.appendChild(info);b.appendChild(el('span','shortcutIcon','▶'));eps.appendChild(b)})}
draw();if(target&&(document.activeElement===back||document.activeElement===document.body)){var match=selected===target.season?Array.prototype.find.call(eps.children,function(b){return b.dataset.episodeId===target.id}):null;if(match)match.focus();else{var tab=Array.prototype.find.call(tabs.children,function(b){return b.dataset.season===selected});if(tab)tab.focus()}}
}).catch(function(){if(valid()){msg.textContent='Não foi possível carregar as temporadas.';body.appendChild(btn('Tentar novamente',function(){directEpisodes(i,target)},'primary'))}});
}
function renderV3(returnLive){if(!active||playing||!v3)return;var serial=++requestSerial,c=$('content');if(heroTimer){clearInterval(heroTimer);heroTimer=null}c.textContent='';var loading=el('p','caption','Carregando catálogo...');c.appendChild(loading);function valid(){return serial===requestSerial&&active&&!playing&&v3}function error(e){if(valid())loading.textContent='Não foi possível carregar: '+e.message}
if(cinemaOnly&&!query&&(current==='live'||current==='sport')){c.textContent='';liveCinema(c,valid,returnLive);return}
if(current==='surprise'&&!query){c.textContent='';surpriseScreen(c,valid);return}
if(current==='home'&&!query){c.textContent='';vodHome(c,valid,false);return}
var kind=current==='sport'?'live':(['movie','series','live'].indexOf(current)>=0?current:'');var groups=v3.groups.filter(function(g){return (!kind||g.kind===kind)&&(current!=='sport'||/futebol|esport|sport|premiere|jogos|nba|espn/i.test(g.category))});c.textContent='';c.appendChild(el('h1','',query?'Pesquisar no catálogo':({live:'TV ao vivo',movie:'Filmes',series:'Séries',sport:'Futebol e esportes',fav:'Favoritos'}[current]||'Catálogo')));if(current==='fav'&&!query){var fg=el('div','grid');var f=Object.keys(favs).map(function(k){return favs[k]}).filter(function(i){return i&&i.version===v3.version});f.slice(0,100).forEach(function(i){fg.appendChild(tile(i))});c.appendChild(fg);if(!f.length)c.appendChild(el('p','caption','Nenhum favorito no catálogo atual.'));return}
if(current==='sport'&&!query&&!groups.length){c.appendChild(el('p','caption','Nenhuma categoria esportiva identificada.'));return}
if(current==='sport'&&!query&&!groups.some(function(g){return g.category===group}))group=groups[0].category;
var bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');var names=Object.create(null);groups.forEach(function(g){names[g.category]=(names[g.category]||0)+g.count});if(group&&!Object.prototype.hasOwnProperty.call(names,group))group='';
var categoryNames=Object.keys(names),categoryOffset=0;
function drawOptions(term,offset){
 var matches=term?categoryNames.filter(function(n){return titleMatches(n,term)}):categoryNames;
 categoryOffset=Math.max(0,offset);
 sel.textContent='';
 function add(label,value,step){
  var o=el('option','',label);o.value=value;if(step)o.dataset.step=step;sel.appendChild(o)
 }
 add('Todas as categorias','');
 if(categoryOffset)add('← Anteriores','',-40);
 matches.slice(categoryOffset,categoryOffset+40).forEach(function(n){add(n+' ('+names[n]+')',n)});
 if(matches.length>categoryOffset+40)add('Mais categorias →','',40);
 sel.value=group;if(sel.selectedIndex<0)sel.selectedIndex=0
}
drawOptions('',Math.floor(Math.max(0,categoryNames.indexOf(group))/40)*40);
sel.onchange=function(){
 var step=Number(sel.options[sel.selectedIndex].dataset.step);
 if(step){drawOptions(field?field.value.trim():'',categoryOffset+step);sel.focus();return}
 group=sel.value;resetPage();render()
};
bar.appendChild(sel);if(cinemaOnly&&!query&&(kind==='movie'||kind==='series')){
var field=el('input','search categoryFilter');field.placeholder='Filtrar categorias';field.setAttribute('aria-label','Filtrar categorias');field.title='Filtre categorias. Para pesquisar títulos, use a lupa.';
var lastTerm='';
function filterOptions(){if(!valid())return;var term=field.value.trim();if(term!==lastTerm){lastTerm=term;drawOptions(term,0)}}
field.oninput=field.onchange=filterOptions;field.addEventListener('compositionend',filterOptions);field.addEventListener('keyup',function(e){if(!e.isComposing&&e.keyCode!==229)filterOptions()});field.addEventListener('keydown',function(e){if(e.isComposing||e.keyCode===229)return;var key=normalizedRemoteKey(e);if(key==='Enter'||key==='ArrowDown'){e.preventDefault();e.stopPropagation();if(!e.repeat&&valid()){filterOptions();if(usableFocus(sel))remoteFocus(sel)}}});bar.appendChild(field)
}c.appendChild(bar);loading=el('p','caption','Carregando página...');c.appendChild(loading);
pageV3(kind,group,query,after,60).then(function(d){if(!valid())return;loading.textContent=d.items.length+' itens nesta página';if(cinemaOnly&&kind==='live')rememberLiveChannels(d.items.filter(function(i){return i.kind==='live'&&i.seq&&i.version}),{category:group,name:group||'Todas as categorias',cursor:after,stack:history.slice(),next:d.next});var g=el('div','grid'+(kind==='live'?' livegrid':''));d.items.forEach(function(i){g.appendChild(tile(i))});c.appendChild(g);var controls=el('div','toolbar');if(history.length)controls.appendChild(btn('← Página anterior',function(){after=history.pop();render();window.scrollTo(0,0)}));if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;render();window.scrollTo(0,0)},'primary'));c.appendChild(controls);if(!d.items.length)c.appendChild(el('p','empty','Nenhum conteúdo encontrado.'))}).catch(error)}
var mediaRequests=new Set(),cinemaRequests=new Set(),focusDelay;
function cancelMediaRequests(){
 clearTimeout(focusDelay);
 mediaRequests.forEach(function(controller){controller.abort()});
 mediaRequests.clear()
}
function boundedCheck(path,data,timeout,externalSignal){if(/^(xtream|catalog)\/play$/.test(path)&&location.protocol==='https:')data=Object.assign({},data,{tv_relay:true});return new Promise(function(resolve,reject){var controller=typeof AbortController==='function'?new AbortController():null,finished=false,timer=setTimeout(function(){if(finished)return;finished=true;mediaRequests.delete(controller);cinemaRequests.delete(cancel);if(controller)controller.abort();var e=Error('Consulta excedeu o tempo limite');e.timeout=true;reject(e)},timeout);
 if(controller&&/^(xtream\/(play|resolve|epg)|catalog\/play)$/.test(path))mediaRequests.add(controller);
 function cancel(){if(controller)controller.abort();end(reject,Error('Consulta cancelada'))}if(externalSignal){if(externalSignal.aborted){cancel();return}externalSignal.addEventListener('abort',cancel,{once:true})}cinemaRequests.add(cancel);function end(fn,value){mediaRequests.delete(controller);cinemaRequests.delete(cancel);if(finished)return;finished=true;clearTimeout(timer);if(externalSignal)externalSignal.removeEventListener('abort',cancel);fn(value)}Promise.resolve().then(function(){return post(path,data,controller&&controller.signal)}).then(function(value){end(resolve,value)},function(e){end(reject,e)})})}
function licenseCheck(data,signal){return boundedCheck('status',data,8000,signal).catch(function(e){if(e.code===401&&e.message==='Dispositivo não registrado')e.invalidDevice=true;throw e})}
var entryAwaiting=msxCinema;function updateEntryTitle(d){
 var title=document.querySelector('.entryRight h1');
 if(title)title.textContent=d&&d.status==='expired'?'Renove sua licença':'Ative seu aparelho';
}
function showEntryCatalog(){
 if(cinemaExitCommitted)return;
 var warm=entryAwaiting&&active&&homeView()&&v3&&homeSnapshotRead();
 if(entryAwaiting&&active&&!(warm&&(warm.movie.length||warm.series.length))&&!document.querySelector('.wvGranted')){
  var notice=el('div','wvGranted','Acesso liberado! Carregando Ao vivo, filmes e séries...');
  notice.setAttribute('role','status');document.body.appendChild(notice);
  setTimeout(function(){notice.remove()},850)
 }
 entryAwaiting=false;show('activation',false);if(!playing){show('catalog',true);if(typeof maybeExpiryNotice==='function')maybeExpiryNotice()}}var pendingSync=false;function sync(full){if(cinemaExitCommitted)return;if(busy){if(full)pendingSync=true;return}if(!token){returnToMsxHost();return}
 busy=true;
 var ac=typeof AbortController==='function'?new AbortController():null,signal=ac&&ac.signal;cinemaSyncAbort=ac;
 Promise.resolve().then(function(){var data={token:token,catalog:false,supports_v3:true,supports_xtream:true,home_warmup:msxCinema,playlist_expiry:true};return licenseCheck(data,signal).catch(function(e){if(cinemaExitCommitted||!active||full||e.invalidDevice||e.code&&[502,503,504].indexOf(e.code)<0)throw e;return licenseCheck(data,signal)})}).then(function(d){if(cinemaExitCommitted)return;setEntryContextMissing(false);var was=active,returnHomeOnEntry=msxCinema&&(!was||entryAwaiting),permissionChanged=!!licenseInfo.provider_login!==!!d.provider_login;active=d.status==='active';if(active&&!was)cinemaBufferStart=setTimeout(liveBufferProbe,900);entryAwaiting=msxCinema&&(!active||!was||entryAwaiting||!d.catalog_v3&&!items.length);if(d.status==='active'&&d.playlist_id&&(refreshDeferred&&refreshSession(refreshDeferred)&&refreshDeferred.owner===d.playlist_id||refreshJob&&refreshSession(refreshJob)&&refreshJob.owner===d.playlist_id)){
 if(refreshHasPlayback()){licenseInfo=d;refreshExpiry(d);if(refreshDeferred)refreshDeferred.pendingRevision=d.revision;return}
 if(refreshDeferred){refreshDeferred=null;full=true}
}else if(refreshDeferred&&!refreshSession(refreshDeferred))refreshDeferred=null;
if(was&&d.revision!==rev){stop();chosen=null;lastMedia={};show('detail',false);}$('code').textContent=d.mac||d.code;$('pairing').textContent=d.pairing_pin||'—';updateEntryTitle(d);$('device').textContent='TV '+(d.mac||d.code);refreshExpiry(d);if(!active){premiumEntryLogin(false);stop();lastMedia={};show('detail',false);show('activation',true);show('catalog',false);chosen=null;$('state').textContent=({pending:'Aguardando liberação pelo painel.',expired:'Licença vencida. Solicite renovação.',blocked:'Dispositivo bloqueado.'}[d.status]||'Aguardando');items=[];v3=null;rev='';return}licenseInfo=d;initProfiles(d.code);applyScreen();if(d.provider_login&&!d.catalog_v3){premiumEntryLogin(true);show('activation',true);show('catalog',false);$('state').textContent='Aparelho liberado. Conecte seu acesso.';return}premiumEntryLogin(false);if(!d.catalog_v3&&!d.provider_login&&d.revision===rev&&!items.length){items=[];v3=null;rev=d.revision;show('catalog',false);show('activation',true);$('state').textContent='Licença ativa. Aguardando a lista cadastrada no painel.';return}if(!msxCinema)showEntryCatalog();if(d.catalog_v3){if(d.revision===rev&&liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.menuIsOpen()){showEntryCatalog();return}if(d.catalog_mode==='xtream'){if(full||!v3||d.revision!==rev){v3={version:d.revision,direct:true};items=[];rev=d.revision;resetPage();group='';showEntryCatalog();if(!playing){if(returnHomeOnEntry&&current!=='home')go('home');else render()}}else showEntryCatalog();return}if(full||!v3||d.revision!==rev){var previousCatalog=v3,summaryToken=token;return boundedCheck('catalog/summary',{token:summaryToken},8000,signal) .then(function(summary){if(cinemaExitCommitted)return;if(!summary||summary.version!==d.revision)throw Error('Catálogo alterado; atualize novamente.');v3=summary;items=[];rev=summary.version;resetPage();group='';showEntryCatalog();if(!playing){if(returnHomeOnEntry&&current!=='home')go('home');else render()}},function(e){if(cinemaOnly&&was&&active&&!permissionChanged&&d.status==='active'&&previousCatalog&&v3===previousCatalog&&!v3.direct&&v3.version===d.revision&&rev===d.revision&&token===summaryToken&&e&&!e.invalidDevice&&(e.timeout||[502,503,504].indexOf(e.code)>=0)){return}throw e})}showEntryCatalog();return}if(v3){v3=null;rev=''}if(full||!was||permissionChanged||d.revision!==rev)return licenseCheck({token:token,catalog:true,supports_v3:true,supports_xtream:true},signal).then(function(j){if(cinemaExitCommitted)return;if(j.catalog_v3||j.revision!==d.revision){throw Error('Catálogo alterado; atualize novamente.')}if(j.status!=='active'){active=false;stop();show('catalog',false);show('activation',true);return}if(msxCinema&&!(j.items||[]).length){
 rev=d.revision;items=[];entryAwaiting=true;show('catalog',false);show('activation',true);
 $('state').textContent='Licença ativa. Aguardando a lista cadastrada no painel.';return
}
items=(j.items||[]).map(function(i){i.kind=classify(i);return i});rev=j.revision||'';showEntryCatalog();if(!playing){if(returnHomeOnEntry&&current!=='home')go('home');else render()}}) ;showEntryCatalog()}).catch(function(e){if(cinemaExitCommitted)return;refreshExpiry(null);licenseInfo={};updateEntryTitle(null);premiumEntryLogin(false);if(e.invalidDevice){returnToMsxHost();return}active=false;v3=null;stop();chosen=null;items=[];rev='';lastMedia={};show('detail',false);show('catalog',false);show('activation',true);$('pairing').textContent='';$('state').textContent=e.invalidDevice?(msxCinema?'Registro nativo não encontrado. Volte ao Media Station X.':'Registro não encontrado. Verifique novamente para cadastrar o aparelho.'):e.timeout?'A verificação demorou demais. Reconecte ou tente novamente.':'Não foi possível confirmar a licença ou carregar a lista. Reconecte ou tente novamente.'}).then(function(){busy=false;if(cinemaSyncAbort===ac)cinemaSyncAbort=null;if(pendingSync){pendingSync=false;sync(true)}})}


var transportFit=0;
function mediaClock(seconds){if(!isFinite(seconds)||seconds<0)return '—';var n=Math.floor(seconds),h=Math.floor(n/3600),m=Math.floor(n%3600/60),s=n%60;return (h?h+':'+('0'+m).slice(-2):String(m))+':'+('0'+s).slice(-2)}
function transportSeekable(v){return !!(playing&&active&&chosen&&chosen.kind!=='live'&&!v.classList.contains('hidden')&&!v.error&&!(v._wvMetric&&v._wvMetric.linearOnly)&&!v._wvResumePending&&v.readyState>=1&&isFinite(v.duration)&&v.duration>0&&v.seekable&&v.seekable.length)}
function seekTransport(value){var v=$('video');if(!transportSeekable(v)||!isFinite(value))return false;var target=Math.max(0,Math.min(v.duration,value));try{var best=null,dist=Infinity;for(var i=0;i<v.seekable.length;i++){var point=Math.max(v.seekable.start(i),Math.min(v.seekable.end(i),target)),d=Math.abs(point-target);if(d<dist){best=point;dist=d}}// Only tolerate a small timestamp offset at the actual media boundaries.
if(best===null||(dist>0&&!(dist<=.5&&(target===0||target===v.duration))))return false;if(resumeReady&&!v.seeking&&isFinite(v.currentTime)&&v.currentTime>=0)retryPosition=v.currentTime;v.currentTime=best;wakeCinema();return true}catch(e){return false}}
function refreshTransport(){var v=$('video'),seek=transportSeekable(v),ready=playing&&active&&v.readyState>=1&&!v.error&&!v.classList.contains('hidden'),live=chosen&&chosen.kind==='live',bar=$('mediaSeek'),toggle=$('mediaToggle');function put(node,key,value){if(live||node[key]!==value)node[key]=value}put(bar,'disabled',!seek);put($('mediaBack10'),'disabled',!seek);put($('mediaForward10'),'disabled',!seek);put(toggle,'disabled',!ready);if(seek){put(bar,'max',String(Math.floor(v.duration)));if(!bar._wvNativeEditing)put(bar,'value',String(Math.floor(v.currentTime||0)))}else{bar._wvNativeEditing=false;put(bar,'max','0');put(bar,'value','0')}put($('mediaElapsed'),'textContent',mediaClock(v.currentTime));put($('mediaDuration'),'textContent',live?'AO VIVO':mediaClock(v.duration));var paused=v.paused||v.ended,label=paused?'Reproduzir':'Pausar';if(live||toggle.getAttribute('aria-label')!==label)toggle.setAttribute('aria-label',label);put(toggle.firstElementChild,'textContent',paused?'▶':'Ⅱ');put(toggle.lastElementChild,'textContent',label)}
function applyTransportFit(){var v=$('video'),labels=['Original','Preencher','Esticar'];v.style.objectFit=['contain','cover','fill'][transportFit];$('mediaFit').lastElementChild.textContent=labels[transportFit];$('mediaFit').setAttribute('aria-label','Tela: '+labels[transportFit])}
function resetTransport(){transportFit=preferences().fit==='cover'?1:0;applyTransportFit();$('mediaSeek')._wvNativeEditing=false;$('mediaSeek').disabled=true;$('mediaSeek').max='0';$('mediaSeek').value='0';$('mediaElapsed').textContent='0:00';$('mediaDuration').textContent='—';$('mediaToggle').disabled=true;$('mediaBack10').disabled=true;$('mediaForward10').disabled=true}
function showMediaTracks(){var v=$('video'),engine=v._wvMediaEngine,epoch=v._wvMediaEpoch;settingsModal('Áudio e legendas',function(c){var count=0;function valid(){return playing&&active&&v._wvMediaEpoch===epoch}function section(label,tracks,selected,change,off){if(!tracks||!tracks.length)return;count+=tracks.length;c.appendChild(el('h3','',label));if(off)c.appendChild(btn('Desativar',function(){if(valid()){change(-1);showMediaTracks()}}));Array.prototype.forEach.call(tracks,function(t,n){var name=String(t.label||t.name||t.language||t.lang||('Faixa '+(n+1))).slice(0,80);var b=btn((selected(n)?'✓ ':'')+name,function(){if(valid()){change(n);showMediaTracks()}});b.setAttribute('aria-pressed',String(!!selected(n)));c.appendChild(b)})}
if(engine&&lastMedia.format==='HLS.js'){section('Áudio',engine.audioTracks,function(n){return engine.audioTrack===n},function(n){engine.audioTrack=n},false);section('Legendas',engine.subtitleTracks,function(n){return engine.subtitleTrack===n&&engine.subtitleDisplay!==false},function(n){engine.subtitleTrack=n;engine.subtitleDisplay=n>=0},true)}
else{var audio=v.audioTracks;section('Áudio',audio,function(n){return audio[n].enabled},function(n){Array.prototype.forEach.call(audio,function(t,j){t.enabled=j===n})},false);var subtitles=Array.prototype.filter.call(v.textTracks||[],function(t){return t.kind==='subtitles'||t.kind==='captions'});section('Legendas',subtitles,function(n){return subtitles[n].mode==='showing'},function(n){subtitles.forEach(function(t,j){t.mode=j===n?'showing':'disabled'})},true)}
if(!count)c.appendChild(el('p','caption','Nenhuma faixa adicional disponibilizada pelo motor neste vídeo.'))})}
$('mediaBack10').onclick=function(){seekTransport($('video').currentTime-10)};$('mediaForward10').onclick=function(){seekTransport($('video').currentTime+10)};$('mediaSeek').oninput=function(){if(transportSeekable($('video')))this._wvNativeEditing=true};$('mediaSeek').onblur=$('mediaSeek').onpointercancel=function(){if(!$('video').classList.contains('hidden')){this._wvNativeEditing=false;refreshTransport()}};$('mediaSeek').onchange=function(){this._wvNativeEditing=false;if(!seekTransport(Number(this.value)))this.value=String(Math.floor($('video').currentTime||0))};$('mediaToggle').onclick=function(){var v=$('video');if(this.disabled)return;if(v.paused||v.ended){var p=v.play();if(p&&p.catch)p.catch(function(){$('playMsg').textContent='Não foi possível retomar a reprodução.'})}else v.pause();wakeCinema()};$('mediaFit').onclick=function(){transportFit=(transportFit+1)%3;applyTransportFit();wakeCinema()};$('mediaTracks').onclick=showMediaTracks;
liveOsdStatsWatch();
['loadedmetadata','durationchange','timeupdate','playing','pause','ended','error','progress','emptied'].forEach(function(event){$('video').addEventListener(event,refreshTransport)});
function queueNativeSelection(i){
 if(!msxCinema||!active||!v3||!v3.direct||!i||!i.direct||i.version!==rev||rev!==v3.version||profileId!=='principal'||!profileDevice||!licenseInfo.playlist_id)return false;
 var registry=localRead('wv_native_profiles_v1:'+profileDevice,null);
 if(registry&&registry.selected!=='principal')return false;
 function ident(v){return /^\d{1,20}$/.test(String(v))}
 if(['live','movie','episode'].indexOf(i.kind)<0||!ident(i.id)||!ident(i.category)||i.kind==='episode'&&!ident(i.series_id))return false;
 return localWrite('wv_cinema_native_selection_v1',{device:profileDevice,list:String(licenseInfo.playlist_id),revision:rev,profile:'principal',kind:i.kind,id:String(i.id),category:String(i.category),series:i.kind==='episode'?String(i.series_id):'',created:Date.now()})
}
function returnSelectionToMsx(i){try{localStorage.removeItem('wv_cinema_native_selection_v1')}catch(e){}queueNativeSelection(i);exitToMsx()}
function returnToMsxHost(){var guard=cinemaBackArmed&&window.history.state&&window.history.state.wvCinemaBack===1;if(window.history.length>(guard?2:1)){window.history.go(guard?-2:-1)}else window.location.replace('https://msx.benzac.de/?start='+encodeURIComponent('content:request:interaction:home@'+location.protocol+'//'+location.host+'/msx/plugin.html'))}
function cinemaExitRequest(){
 var launch=window.wvExitLaunch,key=window.wvExitKey;
 try{window.history.replaceState(Object.assign({},window.history.state||{},{wvCinemaExit:1}),'',location.href)}catch(e){}
 try{
  localStorage.removeItem('wv_cinema_unconfirmed_return_v1');
  sessionStorage.setItem(key,launch||'direct')
 }catch(e){}
 function publish(relay){
  if(!launch)return;
  try{localStorage.setItem(key,JSON.stringify({launch:launch,at:Date.now(),relay:relay}))}catch(e){}
 }
 publish(false);
 // Use the documented MSX action when the interaction API is available. The
 // usual link: navigation is full-page; its native MSX runtime exposes TVXHost.
 function interaction(context){
  try{
   var api=context&&context.TVXInteractionPlugin;
   if(api&&typeof api.executeAction==='function'&&(!api.isReady||api.isReady())){
    api.executeAction('exit');return true
   }
  }catch(e){}
  return false
 }
 if(interaction(window)||window.parent!==window&&interaction(window.parent)||interaction(window.opener))return;
 try{if(window.TVXHost&&typeof window.TVXHost.exit==='function'){window.TVXHost.exit();return}}catch(e){}
 try{if(window.tizen&&window.tizen.application){var app=window.tizen.application.getCurrentApplication();if(app&&typeof app.exit==='function'){app.exit();return}}}catch(e){}
 try{if(window.webOSSystem&&typeof window.webOSSystem.close==='function'){window.webOSSystem.close();return}}catch(e){}
 try{if(typeof window.NetCastBack==='function'){window.NetCastBack();return}}catch(e){}
 // A surviving interaction plugin listens for this same-origin launch-scoped
 // handoff and can execute exit even when its link WebView has no native API.
 publish(true);
 try{window.close()}catch(e){}
}
function endCinemaSession(){
 cinemaExitCommitted=true;pendingSync=false;
 clearInterval(cinemaStatusPoll);clearInterval(cinemaEntryPoll);clearInterval(cinemaClockPoll);clearInterval(heroTimer);
 clearTimeout(cinemaBackRestoreTimer);clearTimeout(cinemaBufferStart);clearTimeout(searchTimer);
 clearTimeout(homeQuietTimer);homeQuietTimer=0;homeQuietJobs.splice(0).forEach(function(done){done(false)});
 if(tvMoveFrame)cancelAnimationFrame(tvMoveFrame);tvMoveFrame=0;tvMove=null;
 if(cinemaSyncAbort)cinemaSyncAbort.abort();
 cinemaRequests.forEach(function(cancel){cancel()});
 if(wvHomeView)clearTimeout(wvHomeView.heroSave);
 var hero=homeNavHero;
 if(hero){clearTimeout(hero._wvHeroFade);clearTimeout(hero._wvHeroWork);clearTimeout(hero._wvHeroWarm)}
 if(homeNavFrame)cancelAnimationFrame(homeNavFrame);
 if(tvFocusFrame)cancelAnimationFrame(tvFocusFrame);
 if(homeNavObserver)homeNavObserver.disconnect();
 // The Home compositor must not keep callbacks or poster work alive after exit.
 if(homeCameraFrame){cancelAnimationFrame(homeCameraFrame);homeCameraFrame=0}
 if(homeCameraIdle){
  if(homeCameraIdleKind==='idle'&&typeof cancelIdleCallback==='function')cancelIdleCallback(homeCameraIdle);
  else clearTimeout(homeCameraIdle);
  homeCameraIdle=0
 }
 homeCameraMount(null);
 if(tvFocusObserver)tvFocusObserver.disconnect();
 homeNavPending=null;homeCoverCancel();
 // stop() already tears down the shared video, live watchdog and relay lease.
 stop();
 if(liveUnifiedView)liveUnifiedView.dispose();
 active=false;entryAwaiting=false;chosen=null;v3=null;items=[];
 window.wvShowCinemaClosed();
 cinemaExitRequest()
}
function exitToMsx(confirmed){
 if(cinemaBackLeaving)return;
 cinemaBackLeaving=true;
 if(confirmed===true&&cinemaOnly&&msxCinema){endCinemaSession();return}
 // Other flows (for example handoff to the native player) still return to MSX.
 stop();returnToMsxHost()
}$('playNativeReturn').onclick=function(){returnSelectionToMsx(chosen)};if(msxCinema){$('entryExitMsx').hidden=false;$('entryExitMsx').onclick=exitToMsx}
function setSearchOpen(open){var b=$('searchShortcut');b.setAttribute('aria-expanded',String(open));b.parentNode.classList.toggle('searchOpen',open);if(open)$('search').focus()}
function refreshTopClock(){if(liveUnifiedView&&liveUnifiedView.valid())liveUnifiedView.clock();var d=new Date();$('topClock').textContent=d.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});if($('entryClock'))$('entryClock').textContent=$('topClock').textContent;paintPlaylistExpiry(licenseInfo)}
function expiryText(value){var n=Number(value||0);return n>0&&isFinite(n)?new Date(n*1000).toLocaleDateString('pt-BR'):'Não informada'}
function expiryWarning(d,now){var rows=[];function add(label,value){var n=Number(value||0),days=Math.ceil((n*1000-now)/86400000);if(n>0&&isFinite(n)&&days<=3)rows.push({label:label,value:n,text:days<=0?'Vencimento atingido':days===1?'Vence em 1 dia':'Vence em '+days+' dias'})}if(d&&d.status==='active'){add('Licença WhoVision',d.expires)}return rows}
function expiryNoticeKey(d,rows){return String(d.code)+'|'+String(d.playlist_id||'')+'|'+rows.map(function(r){return r.label+':'+r.value+':'+r.text}).join('|')}
function reconcileExpiryNotice(d){var dialog=$('settingsModal'),previous=dialog.getAttribute('data-wv-expiry');if(!previous)return;var rows=expiryWarning(d,Date.now());if(!rows.length||previous!==expiryNoticeKey(d,rows))closeSettings()}
var expiryShown='';function maybeExpiryNotice(){if(!active||playing||current!=='home'||!$('settingsModal').classList.contains('hidden')||!$('detail').classList.contains('hidden'))return;var d=licenseInfo,rows=expiryWarning(d,Date.now());if(!rows.length)return;var key=expiryNoticeKey(d,rows);if(expiryShown===key)return;expiryShown=key;settingsModal('Validade da assinatura',function(c){rows.forEach(function(r){c.appendChild(el('p','',r.label+' — '+r.text+' · '+expiryText(r.value)))});c.appendChild(el('p','caption','Licença do aplicativo: '+expiryText(d.expires)+' · Lista: '+expiryText(d.playlist_exp_date)));c.appendChild(btn('Ver minha conta',function(){closeSettings();go('provider')},'primary'))},'Entendi');$('settingsModal').setAttribute('data-wv-expiry',key)}
function refreshExpiry(d){reconcileExpiryNotice(d);paintPlaylistExpiry(d)}
function paintPlaylistExpiry(d){var badge=$('expiryNotice'),expires=Number(d&&d.playlist_exp_date),left=expires*1000-Date.now(),day=86400000,level='',label='';if(d&&d.status==='active'&&isFinite(expires)&&expires>0){if(left<=0){level='expired';label='Lista vencida'}else{level=left<2*day?'urgent':left<=7*day?'soon':'normal';label=left<day?'Vence hoje':left<2*day?'Vence amanhã':'Vence em '+Math.ceil(left/day)+' dias'}}badge.hidden=!label;if(badge.textContent!==label)badge.textContent=label;if(badge.getAttribute('data-expiry')!==level)badge.setAttribute('data-expiry',level)}
$('searchShortcut').onclick=function(){if(!active)return;if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.menuIsOpen()){liveUnifiedView.search(this);return}var catalogView=msxVodCurrent();if(catalogView){catalogView.openSearch(this);return}var open=this.getAttribute('aria-expanded')!=='true';if(open)setSearchOpen(true);else if(!$('search').value)setSearchOpen(false);else $('search').focus()};refreshTopClock();
cinemaClockPoll=setInterval(refreshTopClock,30000);
function submitCatalogSearch(immediate){if(!active)return;var term=$('search').value.toLowerCase().trim();if(term===query&&!immediate)return;if(term!==query){stop();show('catalog',true);query=term;group='';limit=60;resetPage();requestSerial++}if(searchTimer)clearTimeout(searchTimer);searchTimer=null;if(immediate){render();return}searchTimer=setTimeout(function(){searchTimer=null;render()},250)}$('search').oninput=function(e){if(!e||!e.isComposing)submitCatalogSearch(false)};$('search').onchange=function(){submitCatalogSearch(false)};$('search').addEventListener('compositionend',function(){submitCatalogSearch(false)});$('search').addEventListener('keyup',function(e){if(!e.isComposing&&e.keyCode!==229&&$('search').value.toLowerCase().trim()!==query)submitCatalogSearch(false)});$('search').addEventListener('keydown',function(e){if(e.isComposing||e.keyCode===229)return;var key=normalizedRemoteKey(e);if(key==='Enter'){e.preventDefault();e.stopPropagation();if(!e.repeat){if(searchTimer||$('search').value.toLowerCase().trim()!==query)submitCatalogSearch(true);else{var first=$('content').querySelector('.grid .tile');if(usableFocus(first))remoteFocus(first);else if(!query)submitCatalogSearch(true)}}}else if(key==='ArrowDown'){var first=$('content').querySelector('.grid .tile')||$('content').querySelector('[data-search-kind]');if(usableFocus(first)){e.preventDefault();e.stopPropagation();remoteFocus(first)}}});$('check').onclick=function(){sync(true)};$('refresh').onclick=refreshPlaylist;$('detailPlay').onclick=function(){if(chosen){if(chosen.direct&&chosen.kind==='episode'&&chosen.series_id&&!chosen.token)resumeItem(Object.assign({},chosen,{position:chosen.resumeAt||chosen.position||0}));else{var checkpoint=cinemaOnly&&chosen.kind==='movie'?readResume()[resumeKey(chosen)]:null;play(checkpoint&&checkpoint.position>=10&&checkpoint.position<checkpoint.duration?Object.assign({},chosen,{resumeAt:checkpoint.position}):chosen)}}};$('detailClose').onclick=function(){playSerial++;show('detail',false);if(!msxVodRestoreDetail(detailReturn)){if(usableFocus(detailReturn))detailReturn.focus();else focusFirst($('catalog'))}detailReturn=null};$('detailLater').onclick=function(){if(chosen&&laterAllowed(chosen)){if(laterToggle(chosen,false))this.textContent=laterHas(chosen)?'Remover de Assistir mais tarde':'＋ Assistir mais tarde';else this.textContent='Não foi possível salvar (limite ou armazenamento)'}};$('detailFav').onclick=function(){if(chosen){if(toggleFav(chosen)===false){this.textContent='Não foi possível salvar';return}$('detailFav').textContent=favorite(chosen)?'♥ Remover favorito':'♡ Favoritar'}};$('playFav').onclick=function(){if(chosen){toggleFav(chosen);this.textContent=favorite(chosen)?'♥ Favorito':'♡ Favoritar'}};$('back').onclick=function(){if(liveUnifiedView&&liveUnifiedView.demote())return;var origin=episodeOrigin,item=chosen,restore=episodeReturnMatches(origin,item),target=detailReturn,movie=active&&item&&item.kind==='movie'&&item.version===rev&&target&&target.isConnected,historyReturn=cinemaOnly&&active&&item&&item.version===rev&&historyReturnTarget(target,item),recentKey=historyReturn&&current==='recent'?target.dataset.personalKey:null;stop();show('catalog',active);detailReturn=null;if(liveUnifiedView&&liveUnifiedView.restore(item))return;if(restore){restoreEpisodeOrigin(origin,item);return}if(movie&&msxVodRestoreDetail(target))return;if(recentKey){recentScreen(recentKey);return}if((movie||historyReturn)&&usableFocus(target)){if(cinemaOnly&&current==='home'&&!query&&refreshReturnedHistory($('content'),target))return;if(usableFocus(target)){target.focus();return}}if(item&&item._wvQualitySwap&&(current==='live'||current==='sport')&&!query&&item.category&&group!==item.category){group=item.category;resetPage()}render(item&&item.kind==='live'&&(current==='live'||current==='sport')&&!query?item:null);focusFirst(active?document:$('activation'))};function applyVodResume(v,confirmed){
if(!playing||!chosen||v.readyState<1||v.error)return;
if(chosen.kind==='live'){resumeSeek=0;resumeReady=true;return}
if(v.classList&&v.classList.contains&&v.classList.contains('hidden'))return;
if(v._wvMetric&&(v._wvMetric.linearOnly||v._wvMetric.format==='TS nativo'&&(!isFinite(v.duration)||!v.seekable||!v.seekable.length))){resumeReady=false;return}
var pending=v._wvResumePending;
if(pending&&(pending.item!==chosen||pending.epoch!==v._wvMediaEpoch)){clearTimeout(pending.timer);v._wvResumePending=null;return}
if(pending&&pending.expired)return;
function finish(){if(pending)clearTimeout(pending.timer);v._wvResumePending=null;resumeSeek=0;resumeReady=true}
if(!pending){if(!(resumeSeek>0)){finish();return}if(isFinite(v.duration)&&v.duration>0&&resumeSeek>=v.duration-5){finish();return}
 pending={item:chosen,epoch:v._wvMediaEpoch,target:resumeSeek,issued:false,seeked:false,expired:false,timer:null};v._wvResumePending=pending;resumeReady=false;
 pending.timer=setTimeout(function(){if(v._wvResumePending!==pending||!active||!playing||chosen!==pending.item||v._wvMediaEpoch!==pending.epoch)return;pending.expired=true;resumeReady=false;if(v._wvResumeFailure)v._wvResumeFailure()},8000)
}
if(pending.issued){if(confirmed&&!v.seeking&&Number.isFinite(v.currentTime)&&Math.abs(v.currentTime-pending.target)<=1)pending.seeked=true;if(pending.seeked&&!v.seeking&&v.readyState>=2&&Number.isFinite(v.currentTime)&&Math.abs(v.currentTime-pending.target)<=1)finish();return}
if(!isFinite(v.duration)||v.duration<=0||!v.seekable||!v.seekable.length)return;
if(pending.target>=v.duration-5){finish();return}
var available=false;for(var n=0;n<v.seekable.length;n++){if(v.seekable.start(n)<=pending.target&&v.seekable.end(n)>=pending.target){available=true;break}}if(!available)return;
if(v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-pending.target)<.15){finish();return}
pending.issued=true;try{v.currentTime=pending.target}catch(e){pending.issued=false}
}
$('video').onloadedmetadata=function(){applyVodResume(this)};$('video').addEventListener('durationchange',function(){if(!resumeReady)applyVodResume(this)});$('video').addEventListener('progress',function(){if(!resumeReady)applyVodResume(this)});$('video').addEventListener('loadeddata',function(){if(!resumeReady)applyVodResume(this)});$('video').addEventListener('canplay',function(){if(!resumeReady)applyVodResume(this)});$('video').ontimeupdate=function(){saveResume(false)};$('video').addEventListener('seeked',function(){if(!resumeReady)applyVodResume(this,true);if(this.paused&&!this.seeking)saveResume(true)});$('video').onpause=function(){saveResume(true);wakeCinema()};$('video').onseeking=function(){if(marathonSession){clearMarathon();$('playMsg').textContent='Reprodução automática cancelada.';wakeCinema()}};$('video').onended=function(){if(!playing||!active||!this.ended||chosen&&chosen.kind!=='live'&&!resumeReady)return;saveResume(true);wakeCinema();beginMarathon()};$('cinemaToggle').onclick=function(){if(!cinemaOnly&&playing&&setPreference('cinema',!preferences().cinema))updateCinema()};$('sleepSelect').onchange=function(){if(!setSleep(Number(this.value)))clearSleep();wakeCinema()};$('play').addEventListener('pointermove',function(){if(playing&&preferences().cinema)wakeCinema()});$('play').addEventListener('pointerdown',function(){if(playing&&preferences().cinema)wakeCinema()});$('play').addEventListener('focusin',function(e){if(playing&&preferences().cinema){if(cinemaOnly&&chosen&&chosen.kind==='live'&&!$('wvQuickGuide')&&!$('wvEpgFull')){if(e.target===$('video')){$('play').classList.remove('wvLiveControlMode');return}enterLiveControls()}else if(e.target!==$('video'))wakeCinema()}});$('marathonToggle').onclick=function(){if(!playing||!chosen||chosen.kind!=='episode')return;if(setPreference('marathon',!preferences().marathon)){updateMarathonToggle();if(!preferences().marathon)clearMarathon();else if(vodMediaEnded())beginMarathon()}};$('marathonCancel').onclick=function(){clearMarathon();$('playMsg').textContent='Reprodução automática cancelada.';$('back').focus()};$('marathonNext').onclick=function(){advanceMarathon(marathonSession)};window.addEventListener('pagehide',function(){saveResume(true);clearMarathon();clearCinema()});$('playDiagnostics').onclick=technicalSettings;$('playRetry').onclick=function(){autoRetryCount=0;retryPlayback()};$('video').onplaying=function(){if(liveOsdInFull())clearLiveReconnect();if(!playing){if(this._wvPreviewPlaying)this._wvPreviewPlaying();return}if(chosen&&chosen.kind!=='live'&&(this.classList.contains('hidden')||(this._wvMetric&&this._wvMetric.failure&&this._wvMetric.failure!=='AUTOPLAY')))return;if(liveUnifiedScoped(chosen)){
   if(chosen._wvUnifiedManual){
    liveUnifiedMemory.choices[chosen._wvUnifiedKey]=itemKey(chosen);liveUnifiedMemory.extras[chosen._wvUnifiedKey]=chosen._wvUnifiedVariants||[];
    if(chosen._wvNativePicked){
     if(chosen._wvNativeLevel)liveUnifiedMemory.levels[itemKey(chosen)]={mode:'native',key:chosen._wvNativeLevel};
     else delete liveUnifiedMemory.levels[itemKey(chosen)]
    }
   }
   liveUnifiedView.remember(chosen);liveUnifiedView.selectActive(chosen)
  }
  if(chosen&&chosen.previewHandoff)chosen.previewHandoff=false;clearMarathon();wakeCinema();clearTimeout(playbackRetryTimer);playbackRetryTimer=null;show('playRetry',false);$('playMsg').textContent=this._wvMetric&&this._wvMetric.linearOnly?(cinemaOnly?'Esta fonte permite reprodução linear, mas não oferece avanço ou retomada neste aparelho.':'TS direto: reprodução linear; avanço e retomada indisponíveis neste motor. Use o player nativo MSX para testar compatibilidade.'):'';if(chosen&&chosen.viewTicket&&v3&&v3.direct&&chosen.version===v3.version){var ticket=chosen.viewTicket;chosen.viewTicket=null;directPost('view',{ticket:ticket}).catch(function(){})}};function usableFocus(b){return !!(b&&(typeof b.isConnected==='boolean'?b.isConnected:document.documentElement.contains(b))&&!b.disabled&&b.tabIndex>=0&&b.getClientRects().length&&getComputedStyle(b).visibility!=='hidden')}
function focusTargets(root){return Array.prototype.filter.call(root.querySelectorAll('button,input,select,textarea,a[href],video[controls],[tabindex]'),usableFocus)}
function focusFirst(root){var list=focusTargets(root);if(list.length)list[0].focus()}
var cinemaExitCommitted=false,cinemaSyncAbort=null,cinemaStatusPoll=0,cinemaEntryPoll=0,cinemaClockPoll,cinemaBufferStart=0;
var cinemaBackArmed=false,cinemaBackLeaving=false,cinemaLastBack=0,cinemaBackRestoring=false,cinemaBackPending=false,cinemaBackRestoreTimer=0;
function cinemaAndroidHost(){return /android|aft|fire ?tv/i.test(navigator.userAgent||'')}
function markUnexpectedCinemaReturn(){if(cinemaOnly&&msxCinema&&active&&!cinemaBackLeaving&&cinemaAndroidHost()){try{localStorage.setItem('wv_cinema_unconfirmed_return_v1',String(Date.now()))}catch(e){}}}
function clearUnexpectedCinemaReturn(){if(cinemaOnly&&msxCinema){try{localStorage.removeItem('wv_cinema_unconfirmed_return_v1')}catch(e){}}}
// A confirmed terminal document must never revive from the back/forward cache.
// A non-exit native-player handoff can still re-enter through normal validation.
function recoverExitedCinemaPage(event){
 if(cinemaExitCommitted){window.wvShowCinemaClosed();return true}
 if(!cinemaOnly||!msxCinema||!cinemaBackLeaving||!event||event.persisted!==true)return false;
 clearUnexpectedCinemaReturn();
 window.location.reload();return true
}
window.addEventListener('pagehide',markUnexpectedCinemaReturn);
window.addEventListener('pageshow',function(event){if(!recoverExitedCinemaPage(event))clearUnexpectedCinemaReturn()});
function confirmCinemaExit(){
 if(cinemaBackLeaving||!$('settingsModal').classList.contains('hidden'))return;
 modalReturn=document.activeElement;var dialog=$('settingsModal'),body=$('settingsModalBody');body.textContent='';dialog.setAttribute('aria-label','Deseja sair?');body.appendChild(el('h2','','Deseja sair?'));body.appendChild(el('p','caption','Deseja sair do WhoVision Cinema?'));
 var actions=el('div','heroActions'),cancel=btn('Cancelar',closeSettings),yes=btn('Sim, sair',function(){exitToMsx(true)});cancel.id='cinemaExitCancel';yes.id='cinemaExitConfirm';actions.appendChild(cancel);actions.appendChild(yes);body.appendChild(actions);show('settingsModal',true);cancel.focus();
}
function entryBack(){var exit=$('entryExitMsx');if(msxCinema&&usableFocus(exit)){if(document.activeElement===exit)exitToMsx();else exit.focus()}else $('check').focus()}
/* BEGIN MSX VOD REMOTE */
function msxVodCurrent(){
 if(!msxCinema||!cinemaOnly||!active||!v3||query||typeof msxVodView==='undefined')return null;
 var view=msxVodView;
 return view&&view.kind===current&&view.root.isConnected?view:null
}
function msxVodState(view){
 return view._wvNavigation||(view._wvNavigation={menu:false,previous:null,orderColumn:0,detail:null,input:null,frame:0,headerControls:[]})
}
function msxVodLeave(next){
 if(typeof msxVodView==='undefined'||!msxVodView)return;
 var view=msxVodView,state=msxVodState(view);
 state.menu=false;state.previous=null;state.input=null;
 if(state.frame)cancelAnimationFrame(state.frame);state.frame=0;
 document.body.classList.remove('wvVodMenu');
 if(view.kind!==next)view.detach()
}
function msxVodCategoryFocus(view,node){
 if(!usableFocus(node))return false;
 remoteFocus(node);
 var port=node.closest('.wvVodCategories,.wvVodSidebar');
 if(port)tvReveal(node,port);
 return true
}
function msxVodShowMenu(view,open,previous){
 var state=msxVodState(view);
 if(state.menu===open)return true;
 state.menu=open;document.body.classList.toggle('wvVodMenu',open);
 if(open){
  state.previous=previous||document.activeElement;
  state.headerControls=focusTargets(document.querySelector('.stage>.top'));
  var nav=$('topNav').querySelector('[data-nav="'+view.kind+'"]');if(nav)remoteFocus(nav)
 }else{
  var target=state.previous;state.previous=null;state.headerControls=[];
  if(target&&view.root.contains(target)&&usableFocus(target)){
   if(target.matches('.wvVodCard[data-vod-index]'))view.focusCard(Number(target.dataset.vodIndex));
   else if(target.matches('.wvVodCategory[data-vod-category]'))msxVodCategoryFocus(view,target);
   else remoteFocus(target);
  }else if(!msxVodCategoryFocus(view,view.activeCategory()))view.focusCard(view.lastIndex())
 }
 return true
}
function msxVodSearchSubmitted(view){
 var state=msxVodState(view);
 if(state.menu){state.menu=false;document.body.classList.remove('wvVodMenu')}
}
function msxVodRestoreSearchOpener(view,opener){
 if(opener&&document.querySelector('.stage>.top').contains(opener)){
  msxVodState(view).menu=true;document.body.classList.add('wvVodMenu')
 }
}
function msxVodSearchRemote(event,key){
 var dialog=$('wvVodSearchDialog');
 if(!dialog||!msxVodCurrent())return false;
 if(event.target.tagName==='INPUT'&&/^(Enter|ArrowLeft|ArrowRight)$/.test(key))return false;
 return liveMenuKey(event,focusTargets(dialog))
}
function msxVodBack(){
 var view=msxVodCurrent();
 if(!view||playing)return false;
 if(view.closeSearch())return true;
 if(!msxVodState(view).menu)return msxVodShowMenu(view,true);
 go('home');
 var home=$('topNav').querySelector('[data-nav=home]');if(home)remoteFocus(home);
 return true
}
function msxVodRememberDetail(node){
 var view=msxVodCurrent();
 if(!view||!node||!view.root.contains(node)||!node.matches('.wvVodCard[data-vod-index]'))return;
 msxVodState(view).detail={index:Number(node.dataset.vodIndex),category:view.selectedId(),key:node.dataset.itemKey}
}
function msxVodRestoreDetail(target){
 var view=msxVodCurrent();
 if(!view)return false;
 if(target&&view.root.contains(target)&&target.matches('.wvVodCard[data-vod-index]')&&usableFocus(target)){
  view.focusCard(Number(target.dataset.vodIndex));return true
 }
 var saved=msxVodState(view).detail;
 if(!saved||saved.category!==view.selectedId())return false;
 var known=saved.key&&Array.prototype.find.call(view.root.querySelectorAll('.wvVodCard[data-vod-index]'),function(card){return card.dataset.itemKey===saved.key});
 view.focusCard(known?Number(known.dataset.vodIndex):saved.index);
 return true
}
function msxVodRemoteKey(event,key,node){
 var view=msxVodCurrent();
 if(!view||playing)return false;
 var state=msxVodState(view),root=view.root,header=document.querySelector('.stage>.top'),direction=/^Arrow(Up|Down|Left|Right)$/.test(key);
 if(!direction&&key!=='Enter')return false;
 var searchDialog=document.activeElement&&document.activeElement.closest('[role=dialog]');
 if(searchDialog&&view.searchOpen())return false; // Native input and scoped search dialog handlers.
 if(state.menu){
  if(key==='ArrowDown'){if(!event.repeat)msxVodShowMenu(view,false);return true}
  if(key==='ArrowLeft'||key==='ArrowRight'){
   var controls=state.headerControls,k=controls.indexOf(node),tab=$('topNav').querySelector('[data-nav="'+view.kind+'"]');
   var neighbor=k<0?tab:controls[k+(key==='ArrowRight'?1:-1)];if(neighbor)remoteFocus(neighbor);
   return true
  }
  if(key==='ArrowUp')return true;
  if(key==='Enter'&&node&&header.contains(node)){
   if(!event.repeat){
    if(node.dataset.nav===view.kind)msxVodShowMenu(view,false);
    else if(node.tagName==='BUTTON')node.click()
   }
   return true
  }
  return false
 }
 if(node&&!root.contains(node)&&node!==document.body)return false;
 var categories=view.sidebar(),category=view.sidebarIndex(node),isGrid=node&&node.matches('.wvVodCard[data-vod-index]'),
  columns=Math.max(1,Number(view.columns())||6),total=Number(view.total());
 if(key==='Enter'){
  if((category>=0||isGrid||node===view.order)&&node.tagName==='BUTTON'){if(!event.repeat)node.click();return true}
  return false
 }
 if(category>=0){
  if(key==='ArrowRight')view.focusCard(view.lastIndex());
  else if(key==='ArrowUp'||key==='ArrowDown'){
   var step=categories[category+(key==='ArrowDown'?1:-1)];
   if(step)msxVodCategoryFocus(view,step);else if(category===0&&key==='ArrowUp'&&!event.repeat)msxVodShowMenu(view,true,node)
  }
  return true
 }
 if(node===view.order){
  if(key==='ArrowUp'&&!event.repeat)msxVodShowMenu(view,true,node);
  else if(key==='ArrowDown')view.focusCard(total>0?Math.min(state.orderColumn,total-1):state.orderColumn);
  else if(key==='ArrowLeft')msxVodCategoryFocus(view,view.activeCategory()||categories[0]);
  return true
 }
 if(isGrid){
  var index=Number(node.dataset.vodIndex),column=index%columns,next=null;
  if(key==='ArrowLeft'){
   if(column===0)msxVodCategoryFocus(view,view.activeCategory()||categories[0]);else next=index-1
  }else if(key==='ArrowRight'){
   if(column<columns-1&&(total<=0||index+1<total))next=index+1
  }else if(key==='ArrowUp'){
   if(index<columns){state.orderColumn=column;remoteFocus(view.order)}else next=index-columns
  }else{
   var following=index-column+columns;
   if(total<=0||following<total)next=total>0?Math.min(index+columns,total-1):index+columns
  }
  if(next!=null)view.focusCard(next);
  return true
 }
 if(node===document.body){msxVodCategoryFocus(view,view.activeCategory()||categories[0]);return true}
 return false
}
// Queue a paint-frame focus commit; never query or measure the virtual rows in keydown.
function msxVodScheduleKey(event,key,node){
 var view=msxVodCurrent();if(!view||playing||view.searchOpen())return false;
 var state=msxVodState(view),menu=state.menu,arrow=key==='ArrowUp'||key==='ArrowDown'||key==='ArrowLeft'||key==='ArrowRight';
 if(!arrow&&key!=='Enter')return false;
 if(!(node===document.body||view.root.contains(node)||menu&&node.closest('.stage>.top')))return false;
 if(key==='Enter'&&!state.frame)return msxVodRemoteKey(event,key,node);
 var job=state.input;
 if(!job||job.node!==node)job=state.input={node:node,steps:[]};
 if(job.steps.length<16&&(!event.repeat||!job.steps.length))job.steps.push({key:key,repeat:!!event.repeat});
 if(!state.frame)state.frame=requestAnimationFrame(function(){
  state.frame=0;var pending=state.input;state.input=null;
  if(!pending||msxVodCurrent()!==view||view.searchOpen()||playing||document.activeElement!==pending.node)return;
  for(var n=0;n<pending.steps.length;n++){
   var step=pending.steps[n];
   if(msxVodCurrent()!==view||view.searchOpen()||!$('detail').classList.contains('hidden'))break;
   msxVodRemoteKey(step,step.key,document.activeElement)
  }
 });
 return true
}
/* END MSX VOD REMOTE */
function cinemaBack(){
 if(cinemaBackLeaving)return;
 if(!$('settingsModal').classList.contains('hidden')){closeSettings();return}
 if(!$('detail').classList.contains('hidden')){$('detailClose').click();return}
 if(closeLiveEpg(true))return;
 if(playing){if(closeLiveQuality(true)||closeLiveGuide(true)||closeLiveOsdCard('wvLiveZoom',true)||closeLiveOsdCard('wvLiveDiagnostics',true))return;if(liveControlMode()){leaveLiveControls();return}if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.demote())return;$('back').click();return}
 if(liveUnifiedView&&liveUnifiedView.valid()&&liveUnifiedView.back())return;
 if(msxVodBack())return;
 if(!active||!$('activation').classList.contains('hidden')){entryBack();return}
 var seriesBack=$('content').querySelector('.seriesBanner .seeAll');if(seriesBack&&usableFocus(seriesBack)){seriesBack.click();return}
 if(query||$('searchShortcut').getAttribute('aria-expanded')==='true'){var destination=current;go(destination);$('searchShortcut').focus();return}
 if(current!=='home'&&homeShortcutReturn){homeBackShortcut();return}
 if(current!=='home'){go('home');var home=$('topNav').querySelector('[data-nav=home]');if(usableFocus(home))home.focus();return}
 homeNavPending=null;var selected=$('topNav').querySelector('[data-nav=home]'),scroll=document.scrollingElement||document.documentElement,containers=[scroll,document.documentElement,document.body,$('catalog'),$('content')],rails=$('content').querySelectorAll('.rail,.continueRail');
 var atTop=(!homeCameraActive()||homeCameraY===0)&&containers.every(function(node){return !node||Math.abs(node.scrollTop)<=2})&&Math.abs(window.pageYOffset||0)<=2&&Array.prototype.every.call(rails,function(rail){return Math.abs(rail.scrollLeft)<=2});
 if(msxCinema&&atTop&&usableFocus(selected)&&document.activeElement===selected){confirmCinemaExit();return}
 if(usableFocus(selected)){try{selected.focus({preventScroll:true})}catch(e){selected.focus()}}
 function resetHome(force){if(playing||current!=='home'||query||!force&&document.activeElement!==selected)return;containers.forEach(function(node){if(node){var old=node.style.scrollBehavior;node.style.scrollBehavior='auto';node.scrollTop=0;node.scrollLeft=0;node.style.scrollBehavior=old}});try{window.scrollTo({top:0,left:0,behavior:'instant'})}catch(e){window.scrollTo(0,0)}Array.prototype.forEach.call(rails,function(rail){rail.scrollLeft=0;if(rail._wvPivot)homePivotWrite({rail:rail,track:rail._wvPivot,maxX:0},0,false)})}
 homeNavTop();resetHome(true);requestAnimationFrame(function(){resetHome(false);requestAnimationFrame(function(){resetHome(false)})});
}
function armCinemaBack(){if(!cinemaOnly||!msxCinema||cinemaBackLeaving||cinemaBackArmed||cinemaBackRestoring)return;try{if(!window.history.state||window.history.state.wvCinemaBack!==1)window.history.pushState({wvCinemaBack:1},'',location.href);cinemaBackArmed=true}catch(e){}}
function cinemaBackKey(e){var key=e.key||'',code=e.keyCode||e.which,typing=e.target&&(/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||e.target.isContentEditable);return ['Escape','BrowserBack','GoBack','Back','ReturnBack'].indexOf(key)>=0||[4,27,166,461,10009].indexOf(code)>=0||!typing&&(key==='Backspace'||code===8)}
if(cinemaOnly){window.addEventListener('keydown',function(e){armCinemaBack();if(!cinemaBackKey(e))return;e.preventDefault();e.stopImmediatePropagation();if(e.repeat)return;cinemaLastBack=Date.now();cinemaBack()},true);window.addEventListener('keyup',function(e){if(cinemaBackKey(e)){e.preventDefault();e.stopImmediatePropagation()}},true);window.addEventListener('pointerdown',armCinemaBack,true);window.addEventListener('click',armCinemaBack,true);window.addEventListener('pageshow',armCinemaBack);window.addEventListener('popstate',function(e){if(!msxCinema||cinemaBackLeaving)return;var guarded=e.state&&e.state.wvCinemaBack===1;if(cinemaBackRestoring){if(!guarded)return;clearTimeout(cinemaBackRestoreTimer);cinemaBackRestoring=false;cinemaBackArmed=true;var pending=cinemaBackPending;cinemaBackPending=false;if(pending)cinemaBack();return}if(guarded){cinemaBackArmed=true;return}if(!cinemaBackArmed)return;cinemaBackArmed=false;cinemaBackRestoring=true;cinemaBackPending=Date.now()-cinemaLastBack>250;cinemaBackRestoreTimer=setTimeout(function(){if(!cinemaBackRestoring)return;cinemaBackRestoring=false;var pending=cinemaBackPending;cinemaBackPending=false;if(pending&&!cinemaBackLeaving)cinemaBack()},700);try{window.history.forward()}catch(err){clearTimeout(cinemaBackRestoreTimer);cinemaBackRestoring=false;var pending=cinemaBackPending;cinemaBackPending=false;if(pending)cinemaBack()}});armCinemaBack();}
// VOD transport keys are consumed before generic spatial navigation or browser range defaults.
function remoteFocus(target){
 if(!target)return;
 if(!msxCinema||playing){target.focus();return}
 try{target.focus({preventScroll:true})}catch(e){target.focus()}
 if(homeCameraActive()&&homeNavAlive()&&homeCameraContains(target)){homeCameraRefresh(false);return}
 tvReveal(target)
}
function adjacentRemoteRail(rail,a,step){var card=rail.classList.contains('continueRail')?a.closest('.continueCard'):a;if(!card||card.parentNode!==(rail._wvPivot||rail)||a.classList.contains('resumeRemove'))return null;for(var node=step>0?card.nextElementSibling:card.previousElementSibling;node;node=step>0?node.nextElementSibling:node.previousElementSibling){var target=rail.classList.contains('continueRail')?node.querySelector('.continueTile'):node;if(usableFocus(target))return target}return false}
/* Home navigation graph: invalidate on structure or viewport changes, not on focus.
   The arrow path is an index lookup. One animation frame commits the last
   requested focus and deterministic scroll; intermediate repeats do not repaint. */
var homeNavGraph=null,homeNavDirty=true,homeNavPending=null,homeNavFrame=0,homeNavObserver=null,homeNavHero=null;
function homeNavAlive(){return !playing&&active&&homeView()&&homeNavHero&&homeNavHero.isConnected&&remoteRoot()===document}
var homeCameraRoot=null,homeCameraY=0,homeCameraQuiet=0,homeCameraFrame=0,homeCameraResize=null,homeCameraIdle=0,homeCameraIdleKind='',homeCameraWarmRow=null,homeCameraWarmGraph=null,homeCameraCommitting=false;
var homeCameraKeys=[],homeCameraEnter=false,homeCameraUnclip=0,homeCameraDecode=null;
function homeCameraActive(){return !!(homeCameraRoot&&homeCameraRoot.isConnected&&homeView()&&!playing&&document.body.classList.contains('wvHomeTrack'))}
function homeCameraContains(target){return homeCameraRoot&&(homeCameraRoot.contains(target)||document.querySelector('.top').contains(target))}
function homeCameraMount(root){
 document.body.classList.toggle('wvHomeTrack',!!root&&!document.body.classList.contains('wv-screen-touch')&&window.innerWidth>=960&&window.innerHeight>=500&&window.innerWidth>=window.innerHeight);
 if(root&&!document.body.classList.contains('wvHomeTrack')){
  clearTimeout(homeCameraUnclip);document.body.classList.remove('wvHomeShelves');
  Array.prototype.forEach.call(root.querySelectorAll('[data-wv-pivot]'),function(rail){
   var track=rail._wvPivot;if(!track)return;
   while(track.firstChild)rail.insertBefore(track.firstChild,track);
   track.remove();rail._wvPivot=null;rail.removeAttribute('data-wv-pivot');
   var section=rail.closest('.section');if(section)section.classList.remove('wvPivotShelf');
  });
  root.style.transform='';homeCameraY=0;homeNavDirty=true
 }
 if(root===homeCameraRoot)return;
 clearTimeout(homeCameraUnclip);document.body.classList.remove('wvHomeShelves');
 if(homeCameraResize){homeCameraResize.disconnect();homeCameraResize=null}
 homeCameraRoot=root;homeCameraY=0;homeCameraKeys=[];homeCameraEnter=false;homeCameraWarmRow=null;homeCameraWarmGraph=null;homeNavDirty=true;homeNavPending=null;
 if(!root)return;
 root.classList.remove('wvHomeCameraMove');root.style.transform='translate3d(0,0,0)';
 homeNavObserve();
 if(typeof ResizeObserver==='function'){
  homeCameraResize=new ResizeObserver(homeNavInvalidate);
  homeCameraResize.observe(root);homeCameraResize.observe(document.querySelector('.top'))
 }
 homeCameraRefresh(false)
}
function homeCameraRefresh(invalidate){
 if(invalidate)homeNavDirty=true;
 if(homeCameraFrame||!homeCameraActive())return;
 homeCameraFrame=requestAnimationFrame(function(){
  homeCameraFrame=0;if(!homeNavAlive()||!homeCameraActive())return;
  var graph=homeNavDirty||!homeNavGraph?homeNavBuild():homeNavGraph,a=document.activeElement,queued=homeCameraKeys;homeCameraKeys=[];
  queued.forEach(function(key){homeRemoteKey(key,a)});
  if(homeNavPending){homeNavCommit();return}
  if(homeCameraEnter){homeCameraEnter=false;if(a&&a.tagName==='BUTTON'){a.click();return}}
  var item=graph.map.get(a);
  if(item)homeCameraPosition(item,graph.rows[item.row],graph)
 })
}
function homeNavInvalidate(){homeCameraRefresh(true)}
function homeCameraWrite(y,animated){
 if(!homeCameraRoot)return;
 var viewport=$('catalog'),nativeScroll=viewport.scrollTop;
 // Direct/pointer focus can scroll an overflow:hidden viewport natively.
 // Normalize once, without animating from the combination of both offsets.
 if(nativeScroll)viewport.scrollTop=0;
 if(y!==homeCameraY||nativeScroll){
  homeCameraRoot.classList.toggle('wvHomeCameraMove',!!animated&&!nativeScroll);
  if(y!==homeCameraY){
   clearTimeout(homeCameraUnclip);
   // Preserve the opaque, clipped safe area until the returning transform settles.
   if(y>0)document.body.classList.add('wvHomeShelves');
   else if(animated&&!nativeScroll&&!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)){
    var returning=homeCameraRoot;
    function unclip(){
     if(homeCameraRoot!==returning||homeCameraY!==0)return;
     var matrix=getComputedStyle(returning).transform||'',values=matrix.replace(/^matrix(?:3d)?\(/,'').replace(/\)$/,'').split(',');
     var offset=Number(values.length===16?values[13]:values[5])||0;
     if(Math.abs(offset)>.5){homeCameraUnclip=setTimeout(unclip,32);return}
     document.body.classList.remove('wvHomeShelves')
    }
    homeCameraUnclip=setTimeout(unclip,180)
   }else document.body.classList.remove('wvHomeShelves');
   homeCameraY=y;homeCameraRoot.style.transform='translate3d(0,'+(-y)+'px,0)'
  }
 }
}
function homePivotMount(rail,x){
 var track=rail._wvPivot;
 if(track)return track;
 track=el('div','wvPivotTrack');while(rail.firstChild)track.appendChild(rail.firstChild);
 rail._wvPivot=track;rail._wvPivotX=x||0;rail.setAttribute('data-wv-pivot','');
 var section=rail.closest('.section');if(section)section.classList.add('wvPivotShelf');
 rail.appendChild(track);track.style.transform='translate3d('+(-rail._wvPivotX)+'px,0,0)';return track
}
function homePivotWrite(row,x,animated){
 var rail=row.rail,track=row.track;if(!rail||!track)return;
 var left=rail.scrollLeft;if(left)rail.scrollLeft=0;
 x=Math.max(0,Math.min(row.maxX,x));
 if(x===rail._wvPivotX&&!left)return;
 track.classList.toggle('wvPivotMove',!!animated&&!left);
 rail._wvPivotX=x;track.style.transform='translate3d('+(-x)+'px,0,0)'
}
function homeCameraPosition(item,row,graph,animated){
 if(row.reset){homeCameraWrite(0,animated);homeCameraWarm(item,graph);return}
 if(row.track){
  if(row.rail.contains(item.node)){row.rail._wvPivotFocus=item.node;homePivotWrite(row,item.left-row.anchor,animated)}
  var upper=graph.rows[item.row+1]&&graph.rows[item.row+1].track?row:graph.rows[item.row-1],currentY=homeCameraY;
  if(!upper||!upper.track)upper=row;
  if(currentY<=0||row.y-currentY<graph.headerHeight-1||row.bottom-currentY>graph.viewportHeight+1)
   currentY=Math.max(0,Math.min(graph.maxY,Math.round(upper.y-graph.headerHeight)));
  homeCameraWrite(currentY,animated);
  homeCameraWarm(item,graph);return
 }
 var safeTop=graph.headerHeight+9,safeBottom=graph.viewportHeight-11,max=graph.maxY;
 var lower=row.bottom-safeBottom,upper=row.y-safeTop;
 var y=lower<=upper?Math.min(upper,Math.max(lower,homeCameraY)):item.y-safeTop;
 homeCameraWrite(Math.max(0,Math.min(max,Math.round(y))),animated);
 homeCameraWarm(item,graph)
}
function homeCameraWarm(item,graph){
 var warmKey=item.row+':'+item.index;
 if(homeCameraWarmRow===warmKey&&homeCameraWarmGraph===graph)return;
 homeCameraWarmRow=warmKey;homeCameraWarmGraph=graph;
 if(homeCameraIdle){if(homeCameraIdleKind==='idle'&&typeof cancelIdleCallback==='function')cancelIdleCallback(homeCameraIdle);else clearTimeout(homeCameraIdle)}
 var rows=[graph.rows[item.row+1],graph.rows[item.row],graph.rows[item.row-1]];
 function valid(){return homeCameraActive()&&homeNavGraph===graph&&homeCameraWarmRow===warmKey&&homeNavAlive()}
 function run(){
  homeCameraIdle=0;if(!valid())return;
  if(homeRemoteBusy()){homeWhenQuiet().then(function(ok){if(ok&&valid())idle()});return}
  // Prefer the next shelf, and decode at most two pictures at a time.
  // A batch already in flight finishes before any new focus can start another.
  if(homeCameraDecode){homeCameraDecode.then(function(){if(valid())idle()});return}
  var batch=[];
  for(var j=0;j<rows.length&&batch.length<2;j++){
   var row=rows[j];if(!row||!row.rail)continue;
   var start=j===1?Math.min(Math.max(0,item.index-1),Math.max(0,row.items.length-3)):0;
   for(var i=start;i<Math.min(row.items.length,start+8)&&batch.length<2;i++){
    var img=row.items[i].node.querySelector('img');
    if(!img||img._wvIdleDecode||!img.isConnected)continue;
    img._wvIdleDecode=true;img.loading='eager';
    if(typeof img.decode==='function')batch.push(img.decode().catch(function(){}))
   }
  }
  if(batch.length)homeCameraDecode=Promise.all(batch).then(function(){homeCameraDecode=null;if(valid())idle()})
 }
 function idle(){
  if(homeCameraIdle||!valid())return;
  if(typeof requestIdleCallback==='function'){homeCameraIdleKind='idle';homeCameraIdle=requestIdleCallback(run,{timeout:800})}
  else{homeCameraIdleKind='timer';homeCameraIdle=setTimeout(run,80)}
 }
 homeCameraIdleKind='timer';homeCameraIdle=setTimeout(function(){homeCameraIdle=0;idle()},230)
}
window.addEventListener('resize',function(){if(homeCameraRoot&&homeCameraRoot.isConnected)homeCameraMount(homeCameraRoot)});
document.addEventListener('focusin',function(e){if(!homeCameraCommitting&&homeCameraActive()&&homeCameraContains(e.target))homeCameraRefresh(false)});
window.addEventListener('resize',homeNavInvalidate);
window.addEventListener('orientationchange',homeNavInvalidate);
function homeNavScroll(){return document.scrollingElement||document.documentElement}
function homeNavTop(){if(homeCameraActive()){homeCameraWrite(0);return}var top=homeNavScroll();if(top.scrollTop)top.scrollTop=0;if(document.body!==top&&document.body.scrollTop)document.body.scrollTop=0}
function homeNavObserve(){
 if(homeNavObserver||typeof MutationObserver!=='function')return;
 homeNavObserver=new MutationObserver(function(records){
  var selector='.rail,.continueRail,.homeHero,.homeSection,.continueSection,.homeRankings,.wvHomePersonal,.homeUtilities,.heroActions,.dots,button';
  for(var i=0;i<records.length;i++){
   var m=records[i],nodes=Array.prototype.slice.call(m.addedNodes).concat(Array.prototype.slice.call(m.removedNodes));
   if(nodes.some(function(n){return n.nodeType===1&&(n.matches(selector)||n.querySelector(selector))})){homeNavInvalidate();return}
  }
 });
 homeNavObserver.observe($('content'),{childList:true,subtree:true});
 homeNavObserver.observe(document.querySelector('.top'),{childList:true,subtree:true})
}
function homeNavBuild(){
 var root=$('content'),hero=root.querySelector('.homeHero'),rows=[],map=new WeakMap(),scroll=homeNavScroll(),pageY=scroll.scrollTop;
 var top=document.querySelector('.top'),firstShelf=-1,camera=homeCameraActive();
 var headerHeight=top.offsetHeight;
 if(camera){
  var height=headerHeight+'px';
  if(homeCameraRoot.style.getPropertyValue('--wvPivotHeader')!==height)homeCameraRoot.style.setProperty('--wvPivotHeader',height);
 }
 var origin=camera?homeCameraRoot.getBoundingClientRect().top:-pageY,
  viewport=camera?$('catalog').clientHeight:innerHeight;
 function add(nodes,rail,reset,section){
  var track=camera&&rail&&rail._wvPivot,railBox=rail?rail.getBoundingClientRect():null,items=[];
  var maxX=track?Math.max(0,track.scrollWidth-rail.clientWidth):0,anchor=track&&track.firstElementChild?track.firstElementChild.offsetLeft:0;
  if(track&&(rail._wvPivotX>maxX||rail.scrollLeft))homePivotWrite({rail:rail,track:track,maxX:maxX},rail._wvPivotX,false);
  nodes.forEach(function(n){
   if(!usableFocus(n))return;
   var card=n.closest('.continueCard')||n,z=card.getBoundingClientRect(),index=items.length;
   var item={node:n,row:rows.length,index:index,left:track&&card.parentNode===track?card.offsetLeft:railBox?z.left-railBox.left+rail.scrollLeft:0,right:railBox?z.right-railBox.left+rail.scrollLeft:0,
    y:z.top-origin,bottom:z.bottom-origin,x:(z.left+z.right)/2};
   items.push(item);map.set(n,item)
  });
  var box=section&&section.getBoundingClientRect();
  rows.push({items:items,rail:rail,track:track,anchor:anchor,maxX:maxX,width:railBox?railBox.width:0,reset:reset,
    y:box?box.top-origin:0,bottom:box?box.bottom-origin:0});
  return items.length
 }
 add(Array.prototype.slice.call(top.querySelectorAll('button')),null,true);
 var header=rows[0];
 add(hero?Array.prototype.slice.call(hero.querySelectorAll('.heroActions button,.dots button')):[],null,true);
 Array.prototype.forEach.call(root.querySelectorAll('.rail,.continueRail'),function(rail){
  if(rail.getClientRects().length===0)return;
  if(camera)homePivotMount(rail);
  var nodes=Array.prototype.slice.call(rail.querySelectorAll('.tile,.continueTile,.resumeRemove'));
  if(!nodes.length)return;
  var goAll=rail.closest('.section'),link=goAll&&goAll.querySelector('.sectionHead .seeAll');
  if(link)nodes.push(link);
  var index=rows.length;if(add(nodes,rail,!camera&&firstShelf<0,goAll||rail)&&firstShelf<0)firstShelf=index
 });
 var utilities=root.querySelector('.homeUtilities');
 if(utilities){var actions=Array.prototype.slice.call(utilities.querySelectorAll('section button'));if(actions.length)add(actions,null,false,utilities)}
 homeNavGraph={rows:rows,map:map,firstShelf:firstShelf,header:header,hero:hero,
  viewportHeight:viewport,headerHeight:headerHeight,maxY:camera?Math.max(0,homeCameraRoot.offsetHeight-viewport):0};
 homeNavDirty=false;homeNavObserve();return homeNavGraph
}
function homeNavCommit(){
 if(homeNavFrame){cancelAnimationFrame(homeNavFrame);homeNavFrame=0}
 var pending=homeNavPending,activate=homeCameraEnter;homeNavPending=null;homeCameraEnter=false;
 if(!pending||!homeNavAlive()||!pending.item.node.isConnected||(document.activeElement!==pending.origin&&document.activeElement!==document.body))return;
 var item=pending.item,row=pending.row,camera=homeCameraActive(),target=item.node;
 homeCameraCommitting=true;
 try{target.focus({preventScroll:true})}catch(e){target.focus()}
 finally{homeCameraCommitting=false}
 if(row.rail&&!row.track&&row.rail.contains(target)){
  var left=row.rail.scrollLeft,margin=5,right=left+row.width;
  if(item.left<left+margin)row.rail.scrollLeft=Math.max(0,item.left-margin);
  else if(item.right>right-margin)row.rail.scrollLeft=item.right-row.width+margin
 }
 if(camera){
  homeCameraPosition(item,row,homeNavGraph,true);
  if(activate&&target.tagName==='BUTTON')target.click()
  return
 }
 if(row.reset){homeNavTop();return}
 var scroll=homeNavScroll(),y=scroll.scrollTop,view=innerHeight||document.documentElement.clientHeight;
 if(item.y<y+10)scroll.scrollTop=Math.max(0,item.y-10);
 else if(item.bottom>y+view-12)scroll.scrollTop=Math.max(0,item.bottom-view+12)
}
function homeRemoteKey(key,activeNode){
 if(!homeNavAlive())return false;
 var camera=homeCameraActive();
 if(camera){
  if(homeNavDirty||!homeNavGraph){
   // Measurements belong to the refresh frame, never the user's key event.
   if(homeCameraKeys.length<16)homeCameraKeys.push(key);
   homeCameraRefresh(false);return true
  }
 }
 if(homeNavPending&&homeNavPending.origin!==activeNode){homeNavPending=null}
 var graph=homeNavDirty||!homeNavGraph?homeNavBuild():homeNavGraph,map=graph.map,
  from=homeNavPending&&map.get(homeNavPending.item.node)||map.get(activeNode),
  row=from&&graph.rows[from.row],next=null,context=null;
 if(from&&(key==='ArrowLeft'||key==='ArrowRight')){
  next=row.items[from.index+(key==='ArrowLeft'?-1:1)];context=row
 }else if(from){
  var step=key==='ArrowUp'?-1:1,n=from.row+step,rows=graph.rows;
  while(n>=0&&n<rows.length&&!rows[n].items.length)n+=step;
  if(n>=0&&n<rows.length){
   context=rows[n];
   if(n===0)next=map.get($('topNav').querySelector('[data-nav=home]'))||context.items[0];
   else if(context.track)next=map.get(context.rail._wvPivotFocus)||context.items[0];
   else if(n===1||from.row===1)next=context.items[0];
   else next=context.items[Math.min(from.index,context.items.length-1)]
  }
 }else if(activeNode===document.body||activeNode===$('content')){
  next=map.get($('topNav').querySelector('[data-nav=home]'));context=graph.rows[0]
 }else return false;
 if(next&&next!==from){
  homeNavPending={item:next,row:context,origin:activeNode};
  if(!homeNavFrame)homeNavFrame=requestAnimationFrame(homeNavCommit)
 }else if(from&&row.reset&&key==='ArrowUp'&&!homeNavPending){homeNavTop()}
 return true
}
function vodRemoteSeek(delta,repeat){var v=$('video');if(transportSeekable(v))seekTransport(v.currentTime+delta)}
function vodRemoteRelease(){}
window.addEventListener('keyup',function(e){var key=normalizedRemoteKey(e);if(key==='ArrowLeft'||key==='ArrowRight')vodRemoteRelease()},true);
window.addEventListener('blur',function(){vodRemoteRelease()});
function vodRemoteKey(e,key){
 if(!cinemaOnly||!playing||!chosen||chosen.kind==='live'||!$('settingsModal').classList.contains('hidden')||!$('detail').classList.contains('hidden'))return false;
 var root=$('play'),a=document.activeElement,bar=$('mediaSeek'),toggle=$('mediaToggle'),surface=a===$('video')||a===$('experimentalTsCanvas')||!root.contains(a),idle=root.classList.contains('cinemaIdle');
 if(key==='Enter'&&(idle||surface||a===toggle||a===bar||a===$('back'))){if(!e.repeat){vodRemoteRelease();wakeCinema();if(!toggle.disabled){toggle.focus({preventScroll:true});toggle.click()}}return true}
 if(a===bar&&(key==='ArrowDown'||key==='ArrowUp')){vodRemoteRelease();wakeCinema();var next=key==='ArrowDown'?toggle:$('back');if(usableFocus(next))next.focus({preventScroll:true});return true}
 if(a===toggle&&key==='ArrowUp'&&usableFocus(bar)){wakeCinema();bar.focus({preventScroll:true});return true}
 if((key==='ArrowLeft'||key==='ArrowRight')&&(a===bar||a===toggle||idle||surface)){wakeCinema();if(!bar.disabled||a===bar){bar.focus({preventScroll:true});vodRemoteSeek(key==='ArrowRight'?10:-10,!!e.repeat)}return true}
 if(idle&&(/^Arrow/.test(key)||key==='Tab')){wakeCinema();if(!toggle.disabled)toggle.focus({preventScroll:true});return true}
 return false
}
function remoteRoot(){return !$('settingsModal').classList.contains('hidden')?$('settingsModal'):!$('detail').classList.contains('hidden')?$('detail'):($('wvVodSearchDialog')||$('wvEpgFull')||(playing?($('wvQualityDialog')||$('wvLiveChannelDrawer')||$('wvLiveZoom')||$('wvLiveDiagnostics')||$('play')):!$('activation').classList.contains('hidden')?$('activation'):document))}

/* Focus owner, restoration and cached directional fallback for MSX HTML. */
var tvFocused=null,tvFocusFrame=0,tvFocusObserver=null,tvLastKey='',tvLastAt=-Infinity,tvKeyParents=new WeakMap(),tvZoneIndexes=new WeakMap();
var tvGraph=null,tvGraphDirty=true,tvFocusScope='',tvBookmarks=Object.create(null);
var tvSelector='button,input,select,textarea,a[href],video[controls],[tabindex]';
var tvScrollClass='.rail,.continueRail,.liveScroll,.wvDayPrograms,.wvQualityChoices,.categoryList,.vodCategoryScroll,.episodeList,.seasonTabs';
function tvEnabled(){return msxCinema&&active&&$('activation').classList.contains('hidden')}
function tvRoot(){
 var root=remoteRoot();
 if(!$('settingsModal').classList.contains('hidden')||!$('detail').classList.contains('hidden'))return root;
 var sheet=$('wvQualityDialog')||$('wvDayGuide')||$('content').querySelector('.wvUnifiedDialog');
 return sheet||root
}
function tvScope(root){
 return root===document?'screen:'+current+((document.body.classList.contains('wvUnifiedMenu')||document.body.classList.contains('wvVodMenu'))?':top':'')+(query?':search':''):
  'panel:'+(root.id||root.getAttribute('aria-label')||root.className)
}
function tvIdentity(n){
 if(!n||!n.getAttribute)return '';
 var keys=['id','data-item-key','data-personal-key','data-live-key','data-category','data-nav','data-season','data-episode-id','data-quality-key','data-search-kind','aria-label'];
 for(var i=0;i<keys.length;i++){var v=n.getAttribute(keys[i]);if(v)return keys[i]+':'+v}
 return n.tagName+':'+String(n.textContent||'').trim().replace(/s+/g,' ').slice(0,140)
}
function tvZone(n){return n&&n.closest('.continueRail,.rankRail,.homeSection,.liveChannels,.liveCategories,.wvUnifiedActions,.vodGrid,.wvVodViewport,.wvVodSidebar,.searchGroup,.top,.profileGrid,.settingsScreen,[role=dialog]')}
function tvOrdinal(n,root){
 var zone=tvZone(n)||root,indexes=tvZoneIndexes.get(zone);
 if(!indexes){indexes=new WeakMap();Array.prototype.forEach.call(zone.querySelectorAll(tvSelector),function(b,i){indexes.set(b,i)});tvZoneIndexes.set(zone,indexes)}
 return {zone:zone.className||zone.id,index:indexes.get(n)||0}
}
function tvAccept(n,root){
 return !!(n&&root.contains(n)&&n!==document.body&&(n===$('video')&&playing||
  n.matches&&n.matches(tvSelector)&&usableFocus(n)))
}
function tvPick(){
 var root=tvRoot(),scope=tvScope(root),n=document.activeElement;
 if(tvAccept(n,root))return n;
 var saved=tvBookmarks[scope],vodMenu=document.body.classList.contains('wvVodMenu'),
  host=root===document?(vodMenu?document.querySelector('.stage>.top'):$('catalog')):root,targets=focusTargets(host),match;
 if(saved){
  match=targets.find(function(b){return tvIdentity(b)===saved.key});
  if(match)return match;
  var peers=targets.filter(function(b){var zone=tvZone(b);return zone&&(zone.className||zone.id)===saved.zone});
  if(peers.length)return peers[Math.max(0,Math.min(peers.length-1,saved.index))]
 }
 if(root===document){
  var menu=vodMenu||document.body.classList.contains('wvUnifiedMenu'),main=$('content');
  if(menu||current==='home'&&!query)match=$('topNav').querySelector('[data-nav="'+current+'"]');
  else match=focusTargets(main)[0];
  if(usableFocus(match))return match
 }
 return targets[0]||null
}
function tvMark(n,root){
 if(n===tvFocused)return;
 if(tvFocused){tvFocused.classList.remove('tv-focused','tv-poster-focused');tvFocused.removeAttribute('data-tv-focus')}
 tvFocused=n||null;
 if(!n)return;
 n.classList.add('tv-focused');if(n.querySelector&&n.querySelector('.poster,.continueArt'))n.classList.add('tv-poster-focused');n.setAttribute('data-tv-focus','true');
 tvFocusScope=tvScope(root);var zone=tvOrdinal(n,root);
 tvBookmarks[tvFocusScope]={key:tvIdentity(n),zone:zone.zone,index:zone.index}
}
function tvRepair(){
 tvFocusFrame=0;
 if(!tvEnabled()){tvMark(null,document);return}
 var n=tvPick(),root=tvRoot();
 if(n&&n!==document.activeElement){
  // Playback's programmatic video focus has its own D-pad handler.
  if(playing&&root===$('play')&&!document.activeElement.closest('[role=dialog]')&&$('video').tabIndex>=0)n=$('video');
  if(n=== $('video'))try{n.focus({preventScroll:true})}catch(e){n.focus()}
  else remoteFocus(n)
 }
 tvMark(n,root)
}
function tvQueueRepair(){if(!tvFocusFrame)tvFocusFrame=requestAnimationFrame(tvRepair)}
function tvReveal(n,hint){
 if(!tvEnabled()||!n||n===$('video')||!n.isConnected)return;
 var r=n.getBoundingClientRect(),port=hint||n.closest(tvScrollClass),pad=5;
 if(port&&port!==n){
  var p=port.getBoundingClientRect(),dx=0,dy=0;
  if(r.left<p.left+pad&&r.width<=p.width)dx=r.left-p.left-pad;
  else if(r.right>p.right-pad&&r.width<=p.width)dx=r.right-p.right+pad;
  if(r.top<p.top+pad&&r.height<=p.height)dy=r.top-p.top-pad;
  else if(r.bottom>p.bottom-pad&&r.height<=p.height)dy=r.bottom-p.bottom+pad;
  if(dx&&port.scrollWidth>port.clientWidth)port.scrollLeft+=dx;
  if(dy&&port.scrollHeight>port.clientHeight){port.scrollTop+=dy;r={top:r.top-dy,bottom:r.bottom-dy}}
 }
 if(!playing&&tvRoot()===document&&!document.body.classList.contains('wvUnifiedLive')){
  var scroll=document.scrollingElement||document.documentElement;
  if(r.top<0)scroll.scrollTop=Math.max(0,scroll.scrollTop+r.top-pad);
  else if(r.bottom>innerHeight)scroll.scrollTop+=r.bottom-innerHeight+pad
 }
}
function tvGraphInvalid(){tvGraphDirty=true;tvKeyParents=new WeakMap();tvZoneIndexes=new WeakMap()}
function tvAffectsFocus(m){
 if(m.type==='attributes'){
  if(m.attributeName==='class'){var old=' '+(m.oldValue||'')+' ',now=' '+m.target.className+' ';return old.includes(' hidden ')!==now.includes(' hidden ')||old.includes(' wvUnifiedMenu ')!==now.includes(' wvUnifiedMenu ')||old.includes(' cinemaIdle ')!==now.includes(' cinemaIdle ')}
  if(m.attributeName==='style'){var previous=String(m.oldValue||'').replace(/\s/g,''),next=String(m.target.getAttribute('style')||'').replace(/\s/g,'');return /(?:display:none|visibility:hidden)/.test(previous)!==/(?:display:none|visibility:hidden)/.test(next)}
  return true
 }
 var candidates=Array.prototype.slice.call(m.addedNodes).concat(Array.prototype.slice.call(m.removedNodes));
 return candidates.some(function(n){return n.nodeType===1&&(n.matches(tvSelector+' , [role=dialog]')||n.querySelector(tvSelector))})
}
function tvArrowAllowed(e,key){
 if(!msxCinema||!/^Arrow(Up|Down|Left|Right)$/.test(key)||playing&&tvRoot()===$('play'))return true;
 var target=e.target;if(target&&/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))return true;
 // Live's grid/guide owns the vertical repeat cadence; do not throttle twice.
 if(/^(ArrowUp|ArrowDown)$/.test(key)&&!playing&&liveUnifiedView&&liveUnifiedView.valid())return true;
 var now=typeof performance!=='undefined'?performance.now():Date.now();
 if(e.repeat&&tvLastKey===key&&now-tvLastAt<95)return false;
 tvLastKey=key;tvLastAt=now;return true
}
var tvMove=null,tvMoveFrame=0;
function tvScheduleMove(root,node,key,repeat){
 if(!tvEnabled())return false;
 if(!tvMove||tvMove.root!==root||tvMove.origin!==node)tvMove={root:root,origin:node,keys:[],activate:false};
 if(tvMove.keys.length<16&&(!repeat||!tvMove.keys.length))tvMove.keys.push(key);
 if(!tvMoveFrame)tvMoveFrame=requestAnimationFrame(function(){
  tvMoveFrame=0;var job=tvMove;tvMove=null;
  if(!job||cinemaExitCommitted||remoteRoot()!==job.root||document.activeElement!==job.origin)return;
  job.keys.forEach(function(direction){
   var node=document.activeElement,rail=node.closest('.rail,.continueRail,#topNav');
   if(rail&&job.root.contains(rail)&&usableFocus(node)&&(direction==='ArrowLeft'||direction==='ArrowRight')){
    var next=adjacentRemoteRail(rail,node,direction==='ArrowRight'?1:-1);
    if(next){remoteFocus(next);return}
    if(next===false&&rail.id!=='topNav')return
   }
   tvGridOrFallback(job.root,node,direction)
  });
  var currentNode=document.activeElement;
  if(job.activate&&currentNode&&currentNode.tagName==='BUTTON'&&usableFocus(currentNode))currentNode.click()
 });
 return true
}
function tvGridOrFallback(root,node,key){
 if(!tvEnabled())return false;
 var parent=node&&node.parentElement,step=/Right|Down/.test(key)?1:-1;
 // Grid membership and columns are cached until a DOM or viewport change.
 if(root===document&&node&&node.classList.contains('tile')&&parent&&parent.matches('.grid,.vodGrid')&&!parent.classList.contains('livegrid')){
  var grid=tvKeyParents.get(parent);
  if(!grid){
   var items=Array.prototype.filter.call(parent.children,function(b){return b.classList.contains('tile')&&!b.hidden&&!b.disabled});
   var columns=getComputedStyle(parent).gridTemplateColumns.trim().split(/\s+/).filter(function(value){return /^\d+(?:\.\d+)?px$/.test(value)}).length;
   var indexes=new WeakMap();items.forEach(function(b,i){indexes.set(b,i)});
   grid={items:items,columns:columns,indexes:indexes};tvKeyParents.set(parent,grid)
  }
  if(grid.columns&&grid.indexes.has(node)){
   var index=grid.indexes.get(node),horizontal=key==='ArrowLeft'||key==='ArrowRight',to=index+step*(horizontal?1:grid.columns);
   if(horizontal&&Math.floor(index/grid.columns)!==Math.floor(to/grid.columns))return true;
   if(grid.items[to]){remoteFocus(grid.items[to]);return true}
   if(horizontal)return true
  }
 }
 // Fallback only: measure once per layout, memoize each directional edge.
 if(tvGraphDirty||!tvGraph||tvGraph.root!==root){
  var rows=focusTargets(root),points=new WeakMap(),edges=new WeakMap();
  rows.forEach(function(n){var r=n.getBoundingClientRect();points.set(n,{x:r.left+r.width/2,y:r.top+r.height/2})});
  tvGraph={root:root,rows:rows,points:points,edges:edges};tvGraphDirty=false
 }
 var graph=tvGraph,p=graph.points.get(node),memo=graph.edges.get(node);
 if(!p){var first=tvPick();if(first)remoteFocus(first);return true}
 if(!memo){memo=Object.create(null);graph.edges.set(node,memo)}
 if(!(key in memo)){
  var best=null,min=Infinity,h=/Left|Right/.test(key);
  graph.rows.forEach(function(b){if(b===node)return;var q=graph.points.get(b),dx=q.x-p.x,dy=q.y-p.y,forward=(h?dx:dy)*step,side=h?dy:dx,s=forward+Math.abs(side)*2;
   if(forward>4&&s<min){min=s;best=b}
  });
  memo[key]=best
 }
 var target=memo[key];if(target&&target.isConnected)remoteFocus(target);return true
}
function tvInit(){
 if(!msxCinema)return;
 document.body.classList.add('wv-tv-focus');
 document.addEventListener('focusin',function(e){
  if(!tvEnabled())return;
  var root=tvRoot();if(tvAccept(e.target,root))tvMark(e.target,root);else tvQueueRepair()
 });
 document.addEventListener('focusout',function(){if(!homeCameraCommitting)tvQueueRepair()});
 window.addEventListener('keyup',function(e){if(normalizedRemoteKey(e)===tvLastKey){if(homeNavPending&&!homeCameraActive())homeNavCommit();tvLastKey='';tvLastAt=-Infinity}},true);
 window.addEventListener('blur',function(){tvLastKey='';tvLastAt=-Infinity});
 window.addEventListener('resize',function(){tvGraphInvalid();tvQueueRepair()});
 if(typeof MutationObserver==='function'){
  tvFocusObserver=new MutationObserver(function(records){
   if(records.some(tvAffectsFocus)){tvGraphInvalid();tvQueueRepair()}
  });
  tvFocusObserver.observe(document.body,{childList:true,subtree:true,attributes:true,attributeOldValue:true,attributeFilter:['class','hidden','style','disabled','tabindex','aria-hidden']})
 }
 tvQueueRepair()
}

document.addEventListener('pointerdown',function(){document.body.classList.remove('wv-remote')});
document.addEventListener('keydown',function(e){
 var key=normalizedRemoteKey(e),direction=key==='ArrowUp'||key==='ArrowDown'||key==='ArrowLeft'||key==='ArrowRight';
 if(direction&&msxCinema&&homeView()&&!playing)homeCameraQuiet=performance.now()+400;
 if(!tvArrowAllowed(e,key)){e.preventDefault();return}
 if(key==='Enter'&&tvMove&&tvMove.origin===document.activeElement&&e.target.tagName==='BUTTON'){if(!e.repeat)tvMove.activate=true;e.preventDefault();return}
 if(key==='Enter'&&homeCameraActive()&&(homeNavPending||homeCameraKeys.length)){if(!e.repeat)homeCameraEnter=true;e.preventDefault();return}
 if(key==='Enter'&&homeNavPending){homeNavCommit();if(!e.repeat&&homeNavAlive()&&document.activeElement.tagName==='BUTTON'){e.preventDefault();document.activeElement.click();return}}if((direction||key==='Enter')&&!document.body.classList.contains('wv-remote'))document.body.classList.add('wv-remote');if(msxVodSearchRemote(e,key)||liveRemoteKey(e)||liveCatalogRemote(e,key)||vodRemoteKey(e,key)){e.preventDefault();e.stopPropagation();return}
 var root=remoteRoot(),a=document.activeElement,typing=/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||e.target.isContentEditable;if(root===document&&!typing&&key==='Enter'&&msxVodScheduleKey(e,key,a)){e.preventDefault();e.stopPropagation();return}if((cinemaOnly||root===$('activation'))&&!typing&&key==='Enter'&&e.key!=='Enter'&&!e.repeat&&a&&a.tagName==='BUTTON'&&usableFocus(a)&&root.contains(a)){e.preventDefault();a.click();return}if((cinemaOnly||root===$('activation'))&&!typing&&key==='Enter'&&e.repeat){e.preventDefault();return}if(root===$('activation')&&e.target.tagName==='INPUT'&&(key==='ArrowUp'||key==='ArrowDown')){var list=focusTargets(root),index=list.indexOf(a),next=list[index+(key==='ArrowDown'?1:-1)];if(next){e.preventDefault();next.focus()}return}
 if(playing&&preferences().cinema&&$('play').classList.contains('cinemaIdle')){wakeCinema();if(/^Arrow/.test(key)||key==='Tab'||key==='Enter'){e.preventDefault();$('back').focus();return}}
 var back=key==='Escape'||key==='BrowserBack'||key==='GoBack'||e.keyCode===461||e.keyCode===10009||key==='Backspace'&&!typing;
 if(back||root===$('activation')&&cinemaBackKey(e)){if(root===$('activation')){e.preventDefault();if(!e.repeat)entryBack()}else if(root===$('settingsModal')){e.preventDefault();closeSettings()}else if(root===$('detail')){e.preventDefault();$('detailClose').click()}else if(playing){e.preventDefault();$('back').click()}return}
 if(key==='Tab'&&(root===$('detail')||root===$('settingsModal')||root===$('play'))){var list=focusTargets(root),index=list.indexOf(a);if(list.length&&(index<0||e.shiftKey&&index===0||!e.shiftKey&&index===list.length-1)){e.preventDefault();list[e.shiftKey?list.length-1:0].focus()}return}
 if(!/^Arrow/.test(key)||typing||e.target.tagName==='VIDEO')return;
 if(root===document&&homeRemoteKey(key,a)){e.preventDefault();return}
 if(root===document&&homeUtilityRemoteKey(key,a)){e.preventDefault();return}
 if(root===document&&msxVodScheduleKey(e,key,a)){e.preventDefault();e.stopPropagation();return}
  if(tvScheduleMove(root,a,key,e.repeat)){e.preventDefault();return}
  var rail=a&&a.closest?a.closest('.rail,.continueRail,#topNav'):null;if(rail&&root.contains(a)&&usableFocus(a)&&(key==='ArrowLeft'||key==='ArrowRight')){var step=key==='ArrowRight'?1:-1,adjacent=adjacentRemoteRail(rail,a,step),pos=adjacent===null?-1:0;if(adjacent===null){var siblings=focusTargets(rail).filter(function(b){return !b.classList.contains('resumeRemove')});pos=siblings.indexOf(a);adjacent=siblings[pos+step]}if(pos>=0&&adjacent){e.preventDefault();remoteFocus(adjacent);return}if(pos>=0&&rail.id!=='topNav'){e.preventDefault();return}}
 // Resolve regular VOD grid vertical movement locally before the spatial fallback.
 if(!playing&&root===document&&a&&a.classList.contains('tile')&&(key==='ArrowUp'||key==='ArrowDown')&&a.parentNode&&a.parentNode.classList.contains('grid')&&!a.parentNode.classList.contains('livegrid')&&(current==='movie'||current==='series'||!!query)){
 var grid=a.parentNode,columns=getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).filter(function(x){return /^\d+(?:\.\d+)?px$/.test(x)}).length;if(columns>0&&columns<=12){var next=a,step=key==='ArrowDown'?1:-1;for(var col=0;col<columns&&next;col++)next=step>0?next.nextElementSibling:next.previousElementSibling;if(next&&next.classList.contains('tile')&&usableFocus(next)){var ar=a.getBoundingClientRect(),nr=next.getBoundingClientRect(),sameColumn=Math.min(ar.right,nr.right)-Math.max(ar.left,nr.left)>Math.min(ar.width,nr.width)/2;if(sameColumn&&(step>0?nr.top>ar.top:nr.top<ar.top)){e.preventDefault();remoteFocus(next);return}}}
 }
 // Adjacent cards in the same visual row do not require a global focus scan.
 if(!playing&&root===document&&a&&a.classList.contains('tile')&&(key==='ArrowLeft'||key==='ArrowRight')&&a.parentNode&&a.parentNode.classList.contains('grid')&&!a.parentNode.classList.contains('livegrid')&&(current==='movie'||current==='series'||!!query)){
 var neighbor=key==='ArrowRight'?a.nextElementSibling:a.previousElementSibling;if(neighbor&&neighbor.classList.contains('tile')&&usableFocus(neighbor)){var from=a.getBoundingClientRect(),to=neighbor.getBoundingClientRect(),sameRow=Math.min(from.bottom,to.bottom)-Math.max(from.top,to.top)>Math.min(from.height,to.height)/2,forward=key==='ArrowRight'?to.left>from.left:to.left<from.left;if(sameRow&&forward){e.preventDefault();remoteFocus(neighbor);return}}
 }
 var targets=focusTargets(root);if(liveControlMode()&&root===$('play'))targets=targets.filter(function(b){return b!==$('video')});if(!targets.length)return;
 if(!root.contains(a)||targets.indexOf(a)<0){e.preventDefault();targets[0].focus();return}
 var r=a.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,best=null,score=Infinity,clipRects=new Map();
 targets.forEach(function(b){if(b===a)return;var z=b.getBoundingClientRect(),clip=b.closest('.rail,.continueRail,#topNav');if((key==='ArrowUp'||key==='ArrowDown')&&clip){var cr=clipRects.get(clip);if(!cr){cr=clip.getBoundingClientRect();clipRects.set(clip,cr)}if(z.right<=cr.left||z.left>=cr.right)return}var dx=z.left+z.width/2-x,dy=z.top+z.height/2-y,forward=key==='ArrowRight'?dx:key==='ArrowLeft'?-dx:key==='ArrowDown'?dy:-dy,side=key==='ArrowRight'||key==='ArrowLeft'?dy:dx;if(forward>5&&forward+Math.abs(side)*2<score){score=forward+Math.abs(side)*2;best=b}});
 if(best){e.preventDefault();remoteFocus(best)}else if(root!==document){e.preventDefault()}
});$('settingsShortcut').onclick=function(){homeOpenShortcut('provider','settingsShortcut')};$('profileShortcut').onclick=function(){homeOpenShortcut('profiles','profileShortcut')};initPremiumEntry();refreshTopClock();nav();tvInit();sync(true);cinemaStatusPoll=setInterval(function(){if(!entryAwaiting)sync(false)},15000);cinemaEntryPoll=setInterval(function(){if(entryAwaiting&&!busy)sync(false)},3000);window.addEventListener('pagehide',function(){if(!cinemaExitCommitted)stop()});window.addEventListener('online',function(){if(!cinemaExitCommitted)sync(!active)});
})();
</script></body></html>'''


ASSETS['plugin.html'] = "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\"><title>WhoVision MSX</title><script src=\"https://msx.benzac.de/js/tvx-plugin.min.js\"></script></head><body><script>\n(function(){'use strict';\nvar token='',state='',verifiedState='',verifiedCatalogV3=false,catalogReady=false,activationPin='',rev='',summary=null,legacy=[],groups=[],busy=false,timer=null,base=location.protocol+'//'+location.host+'/msx/plugin.html', cursors={},direct=false,refs={},refSeq=0,lists=[],searchText='',searchCursor=null,searchAfter=0,searchRows=[],searchDone=false,searchSeen={},seriesView=null,seriesSerial=0,favoriteDevice='',favoriteList='',historyRefs=Object.create(null),historyOrder=[],viewSessions=Object.create(null),viewSessionSerial=0,nativeProfileDevice='',nativeProfileId='principal',nativeProfiles=[],profileDraft='',profileEditing='';\ntry{token=localStorage.getItem('wv_native_token')||''}catch(e){}\nfunction req(id){return 'content:request:interaction:'+id+'@'+base}\nfunction validStatus(d){return d&&['active','pending','expired','blocked'].indexOf(d.status)>=0&&typeof d.code==='string'&&d.code.length>0&&typeof d.revision==='string'}\nfunction validOffset(n){return typeof n==='number'&&isFinite(n)&&Math.floor(n)===n&&n>=0&&n<=9007199254740991}\nfunction validPage(d,search){if(!d||!Array.isArray(d.items)||!d.items.every(function(i){return i&&typeof i==='object'&&typeof i.name==='string'}))return false;if(d.next===null)return true;if(!search)return validOffset(d.next);var c=d.next;return !!(c&&typeof c==='object'&&!Array.isArray(c)&&validOffset(c.kind)&&c.kind<3&&validOffset(c.category)&&validOffset(c.offset))}\n// Same classification as the indexed M3U catalog, without changing stored lists.\nfunction legacyKind(i){if(['live','movie','series'].indexOf(i.kind)>=0)return i.kind;var group=norm(i.group),path=String(i.url||'').split(/[?#]/)[0].toLowerCase();if(/\\/series\\//.test(path)||/\\b(?:series|seriados|temporadas)\\b/.test(group)||/\\bs\\d{1,2}e\\d{1,3}\\b/i.test(i.name))return 'series';if(/\\/movie\\//.test(path)||/\\b(?:filmes|movies|cinema|vod)\\b/.test(group))return 'movie';return 'live'}\nfunction validNativeResponse(path,d){\n if(path==='status')return validStatus(d)&&(!Object.prototype.hasOwnProperty.call(d,'items')||Array.isArray(d.items));\n if(path==='register')return d&&typeof d.token==='string'&&d.token.length>0;\n if(path==='catalog/summary')return d&&typeof d.version==='string'&&Array.isArray(d.groups)&&d.groups.every(function(g){return g&&typeof g.category==='string'});\n if(['catalog/page','xtream/page','xtream/search'].indexOf(path)>=0)return validPage(d,path==='xtream/search');\n if(['xtream/categories','xtream/episodes','xtream/top','playlists'].indexOf(path)>=0)return Array.isArray(d)&&d.every(function(i){return i&&typeof i==='object'});\n if(['catalog/play','xtream/play'].indexOf(path)>=0)return d&&typeof d.url==='string'&&/^https?:\\/\\//i.test(d.url);\n return d!==null&&typeof d==='object';\n}\nfunction post(path,data,cb){var x=new XMLHttpRequest(),done=false;function finish(e,d){if(done)return;done=true;cb(e,d)}x.open('POST','/api/device/'+path,true);x.timeout=20000;x.setRequestHeader('Content-Type','application/json');x.onload=function(){var j;try{j=JSON.parse(x.responseText)}catch(e){finish(500,{});return}if(x.status>=200&&x.status<300){if(!validNativeResponse(path,j)){finish(502,{});return}finish(null,j)}else finish(x.status,j&&typeof j==='object'?j:{})};x.onerror=x.ontimeout=x.onabort=function(){finish(503,{})};try{x.send(JSON.stringify(data))}catch(e){finish(503,{})}}\nfunction root(head,arr,kind){var media=arr.some(function(i){return i.image||i.playerLabel&&String(i.action||'').indexOf('video:')!==0}),template={type:'default',layout:kind==='live'?'0,0,4,1':media?'0,0,2,2':'0,0,4,1',color:'#21182e'};if(kind==='live')arr.forEach(function(i){if(i.image){i.imageWidth=1;i.imageFiller='fit';i.imageOverlay=0}});return {type:'pages',cache:false,reuse:false,compress:true,headline:detailText(head,180),transparent:0,template:template,items:arr}}\nfunction button(title,action){return {title:detailText(title,200),action:action,color:'#21182e'}}\nfunction safeArt(value){return typeof value==='string'&&value.length<=2048&&/^https:\\/\\/[^\\s@{}]+$/i.test(value)?value:''}\nfunction tile(i,action){var t={title:detailText(i.name,200),playerLabel:detailText(i.name,160),action:action,color:'#21182e',imageFiller:i.kind==='live'?'fit':'cover',imageOverlay:1};var art=safeArt(i.logo);if(art)t.image=art;return t}\nfunction err(cb){cb(root('WhoVision | Conexão',[button('Não foi possível carregar. Tentar novamente',req('home'))]))}\nfunction sync(cb){if(busy){cb(503,{});return}busy=true;function finish(e,d){busy=false;cb(e,d)}\nfunction check(){post('status',{token:token,catalog:false,supports_v3:true,supports_xtream:true},function(e,d){if(e===401&&d.error==='Dispositivo não registrado'){token='';state='';verifiedState='';verifiedCatalogV3=false;catalogReady=false;activationPin='';rev='';favoriteDevice='';favoriteList='';nativeProfileDevice='';nativeProfileId='principal';nativeProfiles=[];historyRefs=Object.create(null);historyOrder=[];viewSessions=Object.create(null);summary=null;legacy=[];groups=[];refs={};lists=[];cursors={};refreshJob=null;seriesView=null;resetSearch('');try{localStorage.removeItem('wv_native_token')}catch(_){}finish(e,d);return}if(e){state='unverified';finish(e,d);return}var changed=d.revision!==rev||d.status!==verifiedState||!!d.catalog_v3!==verifiedCatalogV3||(d.catalog_mode==='xtream')!==direct||String(d.code||'')!==favoriteDevice||String(d.playlist_id||'')!==favoriteList;state=d.status;verifiedState=d.status;verifiedCatalogV3=!!d.catalog_v3;activationPin=String(d.pairing_pin||'');catalogReady=state==='active'&&!!d.catalog_v3;rev=d.revision;direct=d.catalog_mode==='xtream';favoriteDevice=String(d.code||'');favoriteList=String(d.playlist_id||'');initNativeProfiles(favoriteDevice);if(changed){summary=null;legacy=[];groups=[];cursors={};refs={};lists=[];seriesView=null;historyRefs=Object.create(null);historyOrder=[];viewSessions=Object.create(null);resetSearch('')}\nif(state!=='active'){finish(null,d);return}\nif(d.catalog_v3){if(direct){finish(null,d);return}if(summary){finish(null,d);return}post('catalog/summary',{token:token},function(e,s){if(!e&&s.version!==rev){state='unverified';finish(409,d);return}if(!e){summary=s;groups=s.groups||[]}else state='unverified';finish(e,d)});return}\nif(!changed&&groups.length){catalogReady=true;finish(null,d);return}post('status',{token:token,catalog:true,supports_v3:true,supports_xtream:true},function(e,j){if(!e){if(j.status!=='active'||j.revision!==rev||j.catalog_v3){state='unverified';rev='';finish(409,d);return}legacy=(j.items||[]).map(function(i){return Object.assign({},i,{kind:legacyKind(i)})});catalogReady=legacy.length>0;var m=Object.create(null);legacy.forEach(function(i){var g=i.group||'Sem categoria',key=JSON.stringify([i.kind,g]);if(!m[key]){m[key]={kind:i.kind,category:g,items:[],count:0};groups.push(m[key])}m[key].items.push(i);m[key].count++})}else state='unverified';finish(e,d)})})}\nif(token)check();else post('register',{},function(e,d){if(e){finish(e,d);return}token=d.token;try{localStorage.setItem('wv_native_token',token)}catch(_){}check()})}\nfunction activationScreen(d,cb){\nvar pending=state==='pending',expired=state==='expired',blocked=state==='blocked',waiting=state==='active'&&!catalogReady;\nvar status=blocked?'Acesso bloqueado':expired?'Licença vencida':waiting?'Licença ativa. Aguardando a lista.':'Aguardando ativação';\nfunction label(id,title,layout,extra){return Object.assign({id:id,type:'space',title:detailText(title,180),layout:layout,color:'rgba(0,0,0,0)',alignment:'center',centration:'title',truncation:'title'},extra||{})}\nfunction control(id,title,action,layout,focus){return {id:id,type:'default',title:title,layout:layout,action:action,round:true,alignment:'center',centration:'title',truncation:'title',focus:focus===true}}\nvar a=[label('wv_activation_brand','WhoVision','2,0,12,2'),label('wv_activation_status',status,'1,2,14,1'),\nlabel('wv_activation_mac_label','Endereço MAC','1,3,5,1',{color:'#20172a'}),label('wv_activation_mac_value',d.mac||d.code,'6,3,9,1',{color:'#20172a',compress:false})];\nif(pending){a.push(label('wv_activation_pin_label','Código de vínculo','1,4,5,1',{color:'#20172a'}),label('wv_activation_pin_value',d.pairing_pin||'Indisponível','6,4,9,1',{color:'#20172a',compress:false}))}\nelse a.push(label('wv_activation_id','Identificação: '+d.code,'1,4,14,1'));\na.push(label('wv_activation_hint',pending?'Informe o MAC e o código ao administrador.':waiting?'Cadastre a lista no painel. A Home abrirá automaticamente.':expired?'Informe o MAC ao revendedor para renovar.':'Entre em contato com o responsável pela sua assinatura.','1,5,14,1'));\nif(waiting){a.push(control('wv_activation_check','Verificar catálogo',req('home'),'1,6,5,1',true),control('wv_activation_settings','Configurações',req('settings'),'6,6,5,1',false),control('wv_activation_exit','Fechar MSX','exit','11,6,4,1',false))}\nelse a.push(control('wv_activation_check',expired?'Verificar renovação':'Verificar ativação',req('home'),'1,6,9,1',true),control('wv_activation_exit','Fechar MSX','exit','10,6,5,1',false));\na.push(label('wv_activation_poll','Consulta automática de liberação','1,7,14,1'));\ncb({type:'pages',cache:false,reuse:false,compress:true,headline:'WhoVision | Ativação',pages:[{items:a}]})\n}\nfunction home(d,cb){if(state!=='active'||!catalogReady){activationScreen(d,cb);return}nativeHome(cb)}\nfunction categories(kind,page,cb){var a=[button('Início',req('home')),button('Pesquisar',req('search')),button('Minhas listas',req('lists'))],ids=[];for(var i=0;i<groups.length;i++)if(!kind||groups[i].kind===kind)ids.push(i);var start=page*50,end=Math.min(start+50,ids.length);for(var n=start;n<end;n++){var g=groups[ids[n]];a.push(button(g.category+' ('+g.count+')',req('g'+ids[n]+'p0')))}if(page>0)a.push(button('Anterior',req('kind'+kind+'p'+(page-1))));if(end<ids.length)a.push(button('Próxima página',req('kind'+kind+'p'+(page+1))));cb(root('WhoVision | Categorias',a))}\nfunction page(gid,page,cb){var g=groups[gid];if(!g){err(cb);return}var prev=summary?req('kind'+g.kind+'p0'):req('home'),a=[button('Categorias',prev)];if(page>0)a.push(button('Anterior',req('g'+gid+'p'+(page-1))));\nif(!summary){var start=page*60,end=Math.min(start+60,g.items.length);for(var n=start;n<end;n++)a.push(tile(g.items[n],req('lp'+remember(Object.assign({},g.items[n],{back:'g'+gid+'p'+page})))));if(end<g.items.length)a.push(button('Próxima página',req('g'+gid+'p'+(page+1))));cb(root('WhoVision | '+g.category,a));return}\nvar key=gid+':'+page,after=page===0?0:cursors[key];if(after===undefined){err(cb);return}\npost('catalog/page',{token:token,version:summary.version,kind:g.kind,category:g.category,after:after,limit:60},function(e,d){if(e){err(cb);return}d.items.forEach(function(i){a.push(tile(i,req('lp'+remember(Object.assign({},i,{back:'g'+gid+'p'+page})))))});if(d.next!==null){cursors[gid+':'+(page+1)]=d.next;a.push(button('Próxima página',req('g'+gid+'p'+(page+1))))}cb(root('WhoVision | '+g.category,a))})}\nfunction nativeHome(cb){\nvar a=[],kindPrefix=direct?'x':'kind';\nfunction add(title,id,layout,text){var b=button(title,req(id));b.layout=layout;if(text)b.text=text;a.push(b)}\nfunction row(y,h,entries){var x=0;entries.forEach(function(e,n){var w=Math.floor(16*(n+1)/entries.length)-x;add(e[0],e[1],x+','+y+','+w+','+h,e[2]);x+=w})}\nrow(0,2,[['TV ao vivo',kindPrefix+'livep0','Canais da sua lista'],['Filmes',kindPrefix+'moviep0','Explore o catálogo'],['Séries',kindPrefix+'seriesp0','Temporadas e episódios']]);\nif(direct){\nrow(2,2,[['Filmes em destaque','featuremovie'],['Séries em destaque','featureseries'],['Top 10 filmes','topmovie'],['Top 10 séries','topseries']]);\nrow(4,1,[['Continuar assistindo','hist0'],['Para você','recommended'],['Favoritos','fav0'],['Assistir mais tarde','later0']]);\nrow(5,1,[['Vistos por último','recent0'],['Pesquisar','search'],['Canais em destaque','featurelive'],['🎲 Sessão Surpresa','surprise']]);\n}else{\nrow(2,2,[['Continuar assistindo','hist0'],['Favoritos','fav0'],['Assistir mais tarde','later0']]);\nrow(4,2,[['Vistos por último','recent0'],['Pesquisar','search']]);\n}\nrow(6,2,[['Perfil: '+nativeProfile().name,'profiles'],['Minhas listas','lists'],['⚙ Configurações','settings']]);\na[0].focus=true;cb({type:'pages',compress:true,headline:'WhoVision | Início',pages:[{items:a}]});\n}\nfunction recommendationPlan(favorites,recent,resuming){\n var weights=Object.create(null),excluded=Object.create(null),seen=Object.create(null);\n function visit(i,weight){if(!i)return;var kind=i.kind==='episode'?'series':i.kind,id=i.kind==='episode'?i.series_id:i.id,cat=String(i.category||'');if((kind!=='movie'&&kind!=='series')||!/^\\d{1,18}$/.test(cat)||!/^\\d{1,18}$/.test(String(id||'')))return;var key=[kind,cat,String(id)].join('|'),group=kind+'|'+cat;excluded[key]=true;if(!seen[key]){seen[key]=true;if(!weights[group])weights[group]={kind:kind,category:cat,score:0};weights[group].score+=weight}}\n favorites.forEach(function(i){visit(i,3)});recent.forEach(function(i){visit(i,2)});resuming.forEach(function(i){visit(i,1)});\n return {groups:Object.keys(weights).map(function(k){return weights[k]}).sort(function(a,b){return b.score-a.score||a.kind.localeCompare(b.kind)||a.category.localeCompare(b.category)}).slice(0,3),excluded:excluded}\n}\nfunction recommendationCandidates(plan,group,rows){var result=[];if(!Array.isArray(rows))return result;rows.forEach(function(i){if(!i||i.kind!==group.kind||String(i.category)!==group.category||!/^\\d{1,18}$/.test(String(i.id||'')))return;var key=[i.kind,String(i.category),String(i.id)].join('|');if(plan.excluded[key])return;plan.excluded[key]=true;result.push(i)});return result}\nfunction recommendedMenu(cb){var plan=recommendationPlan(favoriteRows(),historyRows('wv_native_recent_v1'),historyRows()),out=[button('Início',req('home'))],count=0,failed=false;if(!plan.groups.length){cb(root('WhoVision | Para você',out.concat([button('Favorite ou assista a conteúdos para receber sugestões.',req('home'))])));return}\n function load(index){if(index>=plan.groups.length||count>=12){if(!count)out.push(button(failed?'Não foi possível carregar todas as sugestões. Tente novamente.':'Nenhum novo título encontrado nas categorias preferidas.',req('recommended')));else if(failed)out.push(button('Algumas sugestões não puderam ser carregadas.',req('recommended')));cb(root('WhoVision | Para você',out));return}var g=plan.groups[index];xpost('page',{kind:g.kind,category:g.category,after:0,limit:20,order:'provider'},function(e,d){if(e||!d||d.version&&d.version!==rev){failed=true;load(index+1);return}recommendationCandidates(plan,g,d.items).slice(0,Math.min(4,12-count)).forEach(function(i){i.back='recommended';out.push(tile(i,req('xp'+remember(i))));count++});load(index+1)})}load(0)}\nfunction surpriseShuffle(rows){var a=rows.slice();for(var j=a.length-1;j>0;j--){var k=Math.floor(Math.random()*(j+1)),t=a[j];a[j]=a[k];a[k]=t}return a}\nfunction surpriseGroups(kind,cats,plan){var allowed=Object.create(null),used=Object.create(null),out=[];cats.forEach(function(c){var id=String(c.id);if(/^\\d{1,18}$/.test(id))allowed[id]=c});plan.groups.forEach(function(g){if(g.kind===kind&&allowed[g.category]&&!used[g.category]){used[g.category]=true;out.push({kind:kind,category:g.category,name:allowed[g.category].name,personal:true})}});surpriseShuffle(Object.keys(allowed).filter(function(id){return !used[id]})).forEach(function(id){if(out.length<3)out.push({kind:kind,category:id,name:allowed[id].name,personal:false})});return out.slice(0,3)}\nfunction surpriseCandidates(plan,g,rows){return surpriseShuffle(recommendationCandidates(plan,g,rows)).slice(0,8).map(function(i){return {item:i,category:g.name,personal:g.personal}})}\nvar surpriseSession=null;\nfunction surpriseMenu(cb){surpriseSession=null;cb(root('WhoVision | Sessão Surpresa',[button('Início',req('home')),button('Escolher um filme',req('surprisemovie')),button('Escolher uma série',req('surpriseseries'))]))}\nfunction surpriseResult(cb,next){var session=surpriseSession;if(!session||session.scope!==favoriteScope()){surpriseMenu(cb);return}if(next)session.index++;var entry=session.pool[session.index],a=[button('Voltar às opções',req('surprise'))];if(!entry){a.push(button(session.failed?'Não foi possível encontrar mais sugestões. Tente outra sessão.':'Sugestões desta sessão esgotadas.',req('surprise')));cb(root('WhoVision | Sessão Surpresa',a));return}var i=Object.assign({},entry.item,{back:'surpriseShow'});a.push(button(entry.personal?'Com base nas suas preferências':'Descoberta da lista',req('surpriseShow')));a.push(tile(i,req('xd'+remember(i))));if(session.index+1<session.pool.length)a.push(button('Outra sugestão',req('surpriseNext')));else a.push(button('Nova sessão',req('surprise')));cb(root('WhoVision | Sessão Surpresa',a))}\nfunction startSurprise(kind,cb){var scope=favoriteScope(),plan=recommendationPlan(favoriteRows(),historyRows('wv_native_recent_v1'),historyRows()),session={scope:scope,pool:[],index:0,failed:false};surpriseSession=session;xpost('categories',{kind:kind},function(e,cats){if(e||!Array.isArray(cats)){session.failed=true;surpriseResult(cb,false);return}var groups=surpriseGroups(kind,cats,plan);function load(n){if(n>=groups.length){surpriseResult(cb,false);return}var g=groups[n];xpost('page',{kind:kind,category:g.category,after:0,limit:20},function(e,d){if(e||!d||d.version&&d.version!==rev)session.failed=true;else session.pool=session.pool.concat(surpriseCandidates(plan,g,d.items));load(n+1)})}load(0)})}\nfunction topMenu(kind,cb){var title=kind==='movie'?'Top 10 filmes':'Top 10 séries',back=[button('Início',req('home'))];xpost('top',{kind:kind},function(e,rows){if(e||!Array.isArray(rows)){cb(root('WhoVision | '+title,back.concat([button('Não foi possível carregar. Tentar novamente',req('top'+kind))])));return}if(!rows.length){cb(root('WhoVision | '+title,back.concat([button('Ainda não há reproduções registradas nesta lista.',req('home'))])));return}rows.slice(0,10).forEach(function(i,index){i.back='top'+kind;var t=tile(i,req('xp'+remember(i)));t.title=(index+1)+'º · '+i.name;back.push(t)});cb(root('WhoVision | '+title+' · últimos 30 dias',back))})}\nfunction featured(kind,cb){var back=[button('Início',req('home')),button('Ver todas as categorias',req('x'+kind+'p0'))];xpost('categories',{kind:kind},function(e,cats){if(e||!cats.length){cb(root('WhoVision | Destaques',back.concat([button('Sem destaques disponíveis',req('x'+kind+'p0'))])));return}var cat=cats.filter(function(c){return /lan[cç]amento|recent|novidade|destaque/i.test(c.name)})[0]||cats[0];xpost('page',{kind:kind,category:cat.id,after:0,limit:12},function(e,d){if(e){err(cb);return}d.items.forEach(function(i){i.back='feature'+kind;back.push(tile(i,req('xp'+remember(i))))});cb(root('WhoVision | '+cat.name,back))})})}\nfunction xpost(action,data,cb){data.token=token;data.version=rev;post('xtream/'+action,data,cb)}\nfunction remember(i){var id=String(++refSeq);refs[id]={revision:rev,mode:direct?'xtream':summary?'m3u':'legacy',device:favoriteDevice,profile:nativeProfileId,list:favoriteList,item:i};if(refSeq>500)delete refs[String(refSeq-500)];return id}\nfunction recalled(id,mode){var r=refs[id];return r&&r.revision===rev&&r.mode===mode&&r.device===favoriteDevice&&r.profile===nativeProfileId&&r.list===favoriteList?r.item:null}\nfunction stale(cb){cb(root('WhoVision | Catálogo atualizado',[button('Este atalho expirou. Abra a lista novamente.',req('home')),button('Minhas listas',req('lists'))]))}\nfunction nativeProfileKey(){return 'wv_native_profiles_v1:'+nativeProfileDevice}\nfunction initNativeProfiles(device){if(!device||device===nativeProfileDevice)return;nativeProfileDevice=device;var d=null;try{d=JSON.parse(localStorage.getItem(nativeProfileKey())||'null')}catch(e){}var seen=Object.create(null);nativeProfiles=[{id:'principal',name:'Principal'}];if(d&&Array.isArray(d.profiles)){d.profiles.forEach(function(p){if(!p||typeof p.id!=='string'||!/^[a-z0-9_-]{1,60}$/.test(p.id)||seen[p.id]||typeof p.name!=='string'||!p.name.trim())return;seen[p.id]=true;if(p.id==='principal')nativeProfiles[0]={id:'principal',name:p.name.trim().slice(0,24)};else if(nativeProfiles.length<5)nativeProfiles.push({id:p.id,name:p.name.trim().slice(0,24)})})}nativeProfileId=d&&nativeProfiles.some(function(p){return p.id===d.selected})?d.selected:'principal';profileDraft='';profileEditing=''}\nfunction nativeProfile(){return nativeProfiles.filter(function(p){return p.id===nativeProfileId})[0]||{id:'principal',name:'Principal'}}\nfunction saveNativeProfiles(profiles,selected){try{localStorage.setItem(nativeProfileKey(),JSON.stringify({profiles:profiles,selected:selected}));return true}catch(e){return false}}\nfunction profileMenu(cb,message){var a=[button('Início',req('home'))];if(message)a.push(button(message,req('profiles')));nativeProfiles.forEach(function(p){a.push(button(p.name+(p.id===nativeProfileId?' | Em uso':''),req('profsel'+remember({profile:p.id}))));a.push(button('Editar '+p.name,req('profedit'+remember({profile:p.id}))))});if(nativeProfiles.length<5)a.push(button('Adicionar perfil',req('profadd')));cb(root('WhoVision | Quem vai assistir?',a))}\nfunction switchNativeProfile(id,cb){if(!nativeProfiles.some(function(p){return p.id===id})){stale(cb);return}if(!saveNativeProfiles(nativeProfiles,id)){profileMenu(cb,'Não foi possível salvar a seleção.');return}nativeProfileId=id;refs={};cursors={};seriesView=null;historyRefs=Object.create(null);historyOrder=[];viewSessions=Object.create(null);resetSearch('');profileDraft='';profileEditing='';profileMenu(cb)}\nfunction profileKeyboard(cb,message){var keys='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',a=[{title:'Cancelar',action:req('profiles'),layout:'0,0,3,1'},{title:profileDraft||'Nome do perfil',type:'space',layout:'3,0,13,1'}];for(var j=0;j<keys.length;j++)a.push({title:keys.charAt(j),action:req('pk'+j),layout:(j%6)+','+(1+Math.floor(j/6))+',1,1',alignment:'center'});a.push({title:'Espaço',action:req('pkspace'),layout:'0,7,2,1'},{title:'Apagar',action:req('pkback'),layout:'2,7,2,1'},{title:'Limpar',action:req('pkclear'),layout:'4,7,2,1'},{title:message||'Até 24 caracteres',type:'space',layout:'6,1,10,1'},{title:'Salvar perfil',action:req('pksave'),layout:'6,3,6,2'});cb({type:'pages',compress:true,headline:'WhoVision | '+(profileEditing==='new'?'Novo perfil':'Editar perfil'),pages:[{items:a}]})}\nfunction storeProfileDraft(cb){var name=profileDraft.trim();if(!profileEditing||!name){profileKeyboard(cb,'Informe um nome.');return}var next=nativeProfiles.slice();if(profileEditing==='new'){if(next.length>=5){profileMenu(cb,'Limite de cinco perfis.');return}var id='p'+Date.now().toString(36)+Math.random().toString(36).slice(2,12);next.push({id:id,name:name})}else{if(!next.some(function(p){return p.id===profileEditing})){stale(cb);return}next=next.map(function(p){return p.id===profileEditing?{id:p.id,name:name}:p})}if(!saveNativeProfiles(next,nativeProfileId)){profileKeyboard(cb,'Não foi possível salvar neste aparelho.');return}nativeProfiles=next;profileDraft='';profileEditing='';profileMenu(cb,'Perfil salvo.')}\nfunction favoriteScope(){if(!favoriteDevice||!favoriteList||!rev||!(direct||summary))return '';var parts=[favoriteDevice,favoriteList,rev,direct?'xtream':'m3u'];if(nativeProfileId!=='principal')parts.push(nativeProfileId);return JSON.stringify(parts)}\nfunction boundedProfileBuckets(d){var counts=Object.create(null);return d.filter(function(b){try{var p=JSON.parse(b.scope);if(!Array.isArray(p)||p.length<4||p.length>5)return false;var k=JSON.stringify([p[0],p[4]||'principal']);counts[k]=(counts[k]||0)+1;return counts[k]<=12}catch(e){return false}})}\nfunction favoriteRecord(i){if(!favoriteScope()||!i||['live','movie','series'].indexOf(i.kind)<0)return null;var name=String(i.name||'').slice(0,200);if(direct&&i.id!==undefined&&i.category!==undefined)return {key:[i.kind,i.category,i.id].join('|'),kind:i.kind,id:String(i.id),category:String(i.category),name:name};if(!direct&&Number.isSafeInteger(Number(i.seq))&&Number(i.seq)>0)return {key:'m|'+i.seq,kind:i.kind,seq:Number(i.seq),name:name};return null}\nfunction favoriteStore(){try{var d=JSON.parse(localStorage.getItem('wv_native_favorites_v1')||'[]');return Array.isArray(d)?d:[]}catch(e){return []}}\nfunction favoriteRows(){var scope=favoriteScope(),d=favoriteStore();var bucket=d.filter(function(b){return b&&b.scope===scope&&Array.isArray(b.rows)})[0];return bucket?bucket.rows:[]}\nfunction favoriteButton(i){var r=favoriteRecord(i);if(!r)return [];return [button(favoriteRows().some(function(x){return x.key===r.key})?'♥ Remover favorito':'♡ Favoritar',req('ftg'+remember(i)))]}\nfunction favoriteMenu(page,cb,message){var rows=favoriteRows(),a=[button('Início',req('home'))],start=page*40,end=Math.min(start+40,rows.length);if(message)a.push(button(message,req('fav0')));if(!rows.length)a.push(button('Nenhum favorito nesta versão da lista.',req('home')));for(var n=start;n<end;n++){var i=Object.assign({},rows[n],{back:'fav'+page});a.push(tile(i,req((direct?'xp':'lp')+remember(i))))}if(page>0)a.push(button('Anterior',req('fav'+(page-1))));if(end<rows.length)a.push(button('Próxima página',req('fav'+(page+1))));cb(root('WhoVision | Favoritos',a))}\nfunction toggleFavorite(i,cb){var scope=favoriteScope(),r=favoriteRecord(i);if(!scope||!r){stale(cb);return}var rows=favoriteRows().slice(),exists=rows.some(function(x){return x.key===r.key}),message;if(exists){rows=rows.filter(function(x){return x.key!==r.key});message='Favorito removido.'}else{if(rows.length>=200){favoriteMenu(0,cb,'Limite de 200 favoritos nesta versão.');return}rows.push(r);message='Favorito salvo.'}var d=favoriteStore().filter(function(b){return b&&b.scope!==scope});d.unshift({scope:scope,rows:rows});try{localStorage.setItem('wv_native_favorites_v1',JSON.stringify(boundedProfileBuckets(d)))}catch(e){favoriteMenu(0,cb,'Não foi possível salvar no aparelho.');return}favoriteMenu(0,cb,message)}\nfunction laterRows(){return historyRows('wv_native_later_v1')}\nfunction laterRecord(i){return i&&(i.kind==='movie'||i.kind==='series')?favoriteRecord(i):null}\nfunction laterButton(i){var r=laterRecord(i);if(!r)return [];return [button(laterRows().some(function(x){return x.key===r.key})?'Remover de Assistir mais tarde':'＋ Assistir mais tarde',req('ltg'+remember(i)))]}\nfunction laterMenu(page,cb,message){var rows=laterRows(),a=[button('Início',req('home'))],start=page*40,end=Math.min(start+40,rows.length);if(message)a.push(button(message,req('later0')));if(!rows.length)a.push(button('Nenhum título salvo para assistir mais tarde.',req('home')));for(var n=start;n<end;n++){var i=Object.assign({},rows[n],{back:'later'+page});a.push(tile(i,req((direct?'xd':'lp')+remember(i))));a.push(button('Remover: '+i.name,req('lrm'+remember(i))))}if(page>0)a.push(button('Anterior',req('later'+(page-1))));if(end<rows.length)a.push(button('Próxima página',req('later'+(page+1))));cb(root('WhoVision | Assistir mais tarde',a))}\nfunction changeLater(i,removeOnly,cb){var r=laterRecord(i);if(!r){stale(cb);return}var rows=laterRows().slice(),exists=rows.some(function(x){return x.key===r.key}),msg;if(exists){rows=rows.filter(function(x){return x.key!==r.key});msg='Título removido da sua lista.'}else if(removeOnly){laterMenu(0,cb);return}else{if(rows.length>=100){laterMenu(0,cb,'Limite de 100 títulos nesta versão.');return}rows.unshift(r);msg='Título salvo para assistir mais tarde.'}if(!writeHistory(rows,'wv_native_later_v1'))msg='Não foi possível salvar no aparelho.';laterMenu(0,cb,msg)}\nfunction historyRecord(i){if(!i||!favoriteScope())return null;if(i.kind==='movie')return favoriteRecord(i);if(direct&&i.kind==='episode'&&i.id&&i.series_id&&i.category!==undefined)return {key:['episode',i.category,i.series_id,i.id].join('|'),kind:'episode',id:String(i.id),series_id:String(i.series_id),category:String(i.category),name:String(i.name||'Episódio').slice(0,200)};return null}\nfunction historyStore(key){try{var d=JSON.parse(localStorage.getItem(key||'wv_native_history_v1')||'[]');return Array.isArray(d)?d:[]}catch(e){return []}}\nfunction historyRows(key){var scope=favoriteScope(),b=historyStore(key).filter(function(x){return x&&x.scope===scope&&Array.isArray(x.rows)})[0];return b?b.rows:[]}\nfunction writeHistory(rows,key){var scope=favoriteScope();if(!scope)return false;var d=historyStore(key).filter(function(x){return x&&x.scope!==scope});if(rows.length)d.unshift({scope:scope,rows:rows.slice(0,100)});try{localStorage.setItem(key||'wv_native_history_v1',JSON.stringify(boundedProfileBuckets(d)));return true}catch(e){return false}}\nfunction playbackButton(i,url,ticket){var b=button('Assistir','video:'+url),r=historyRecord(i);b.focus=true;b.playerLabel=detailText(i.name||'WhoVision',160);if(!r)return b;var scope=favoriteScope(),key='wv:'+encodeURIComponent(JSON.stringify([scope,r.key]));historyRefs[key]=r;var ix=historyOrder.indexOf(key);if(ix>=0)historyOrder.splice(ix,1);historyOrder.push(key);if(historyOrder.length>100){var evicted=historyOrder.shift();delete historyRefs[evicted];delete viewSessions[evicted]}b.properties={'resume:key':key,'resume:context':'wv:'+encodeURIComponent(scope),'trigger:10':'interaction:commit:video','trigger:pause':'interaction:commit:video','trigger:stop':'interaction:commit:video','trigger:complete':'interaction:commit:video'};var session=String(++viewSessionSerial);viewSessions[key]={id:session,ticket:direct&&typeof ticket==='string'?ticket:'',pending:false,completed:false};b.properties['wv:playback']=session;return b}\nfunction captureHistory(message){if(state!=='active'||!message||!message.video)return;var v=message.video,props=v.info&&v.info.properties,p=v.data,key=props&&props['resume:key'],r=key&&historyRefs[key];if(!r||!p||key!=='wv:'+encodeURIComponent(JSON.stringify([favoriteScope(),r.key])))return;var pos=p.position,dur=p.duration;if(typeof pos!=='number'||typeof dur!=='number'||!isFinite(pos)||!isFinite(dur)||dur<=0||pos<0||pos>dur+1)return;var session=viewSessions[key];if(!session||props['wv:playback']!==session.id||session.completed)return;if(pos>=10&&!session.pending&&session.ticket){session.pending=true;xpost('view',{ticket:session.ticket},function(e){if(!e||e===400||e===401||e===403||e===409)session.ticket='';session.pending=false})}var complete=p.ended===true||pos>=dur-5;if(complete)session.completed=true;if(pos>=10||complete){var recent=historyRows('wv_native_recent_v1').filter(function(x){return x.key!==r.key});recent.unshift(Object.assign({},r,{position:Math.floor(pos),duration:Math.floor(dur),completed:complete,updated:Date.now()}));writeHistory(recent,'wv_native_recent_v1')}var rows=historyRows();if(complete){writeHistory(rows.filter(function(x){return x.key!==r.key}));return}if(pos<10)return;rows=rows.filter(function(x){return x.key!==r.key});rows.unshift(Object.assign({},r,{position:Math.floor(pos),duration:Math.floor(dur)}));writeHistory(rows)}\nfunction historyMenu(page,cb){var rows=historyRows(),a=[button('Início',req('home'))],start=page*40,end=Math.min(start+40,rows.length);if(!rows.length)a.push(button('Nenhuma reprodução em andamento nesta versão.',req('home')));for(var n=start;n<end;n++){var i=Object.assign({},rows[n],{back:'hist'+page,fromHistory:true});a.push(button(i.name+' · '+Math.floor(i.position/60)+' min',req((direct?'xp':'lp')+remember(i))))}if(page>0)a.push(button('Anterior',req('hist'+(page-1))));if(end<rows.length)a.push(button('Próxima página',req('hist'+(page+1))));if(rows.length)a.push(button('Limpar histórico desta lista',req('histclear')));cb(root('WhoVision | Continuar assistindo',a))}\nfunction recentMenu(page,cb){var rows=historyRows('wv_native_recent_v1'),a=[button('Início',req('home')),button('Continuar assistindo',req('hist0'))],start=page*40,end=Math.min(start+40,rows.length);if(!rows.length)a.push(button('Nenhum conteúdo visto neste perfil e versão.',req('home')));for(var n=start;n<end;n++){var i=Object.assign({},rows[n],{back:'recent'+page,fromHistory:true});a.push(button(i.name+' · '+(i.completed?'Concluído':Math.floor(i.position/60)+' min'),req((direct?'xp':'lp')+remember(i))))}if(page>0)a.push(button('Anterior',req('recent'+(page-1))));if(end<rows.length)a.push(button('Próxima página',req('recent'+(page+1))));if(rows.length)a.push(button('Limpar vistos por último',req('recentclear')));cb(root('WhoVision | Vistos por último',a))}\nfunction localPlay(i,cb){if(!i){stale(cb);return}if(summary){post('catalog/play',{token:token,version:rev,seq:i.seq},function(e,j){if(e||!j.url){err(cb);return}cb(root('WhoVision | Reprodução',[playbackButton(i,j.url),button('Voltar',req(i.back||'home'))].concat(favoriteButton(i),laterButton(i))))});return}if(i.url&&/^https?:\\/\\//i.test(i.url))cb(root('WhoVision | Reprodução',[Object.assign(button('Assistir','video:'+i.url),{focus:true,playerLabel:detailText(i.name||'WhoVision',160)}),button('Voltar',req(i.back||'home'))]));else err(cb)}\nfunction xcategories(kind,page,cb){xpost('categories',{kind:kind},function(e,cats){if(e){err(cb);return}var a=[button('Início',req('home'))],start=page*50,end=Math.min(start+50,cats.length);\nfor(var j=start;j<end;j++){var cat=cats[j];a.push(button(cat.name,req('xc'+kind+'c'+cat.id+'p0')))}\nif(page>0)a.push(button('Anterior',req('x'+kind+'p'+(page-1))));if(end<cats.length)a.push(button('Próxima página',req('x'+kind+'p'+(page+1))));cb(root('WhoVision | Categorias',a))})}\nfunction xpage(kind,category,offset,cb,order){order=order||'provider';var suffix=order==='provider'?'':'o'+order,back='xc'+kind+'c'+category+'p';xpost('page',{kind:kind,category:category,after:offset,limit:60,order:order},function(e,d){if(e){err(cb);return}var a=[button('Categorias',req('x'+kind+'p0'))];if(offset>0)a.push(button('Anterior',req(back+Math.max(0,offset-60)+suffix)));d.items.forEach(function(i){i.back=back+offset+suffix;a.push(tile(i,req('xp'+remember(i))))});if(d.next!==null)a.push(button('Próxima página',req(back+d.next+suffix)));if(!d.items.length&&order==='recent')a.push(button('Sem datas válidas de inclusão nos últimos 30 dias',req(back+'0')));a.push(button('Ordem da lista',req(back+'0')),button('A–Z',req(back+'0oaz')),button('Z–A',req(back+'0oza')));if(kind!=='live')a.push(button('Recém-adicionados · 30 dias',req(back+'0orecent')));cb(root('WhoVision | '+(order==='recent'?'Recém-adicionados · ':'')+d.count+' conteúdos',a))})}\nfunction orderedNumber(a,b){var x=Number(a),y=Number(b);if(a!==''&&b!==''&&isFinite(x)&&isFinite(y))return x-y;return String(a).localeCompare(String(b))}\nfunction currentSeries(id){return seriesView&&seriesView.id===id&&seriesView.revision===rev&&direct?seriesView:null}\nfunction seasonMenu(id,page,cb){var view=currentSeries(id);if(!view||page<0||page>Math.max(0,Math.ceil(view.seasons.length/40)-1)){stale(cb);return}var a=[button('Voltar ao catálogo',req(view.item.back||'home'))],start=page*40,end=Math.min(start+40,view.seasons.length);\n if(!view.seasons.length)a.push(button('Nenhum episódio disponível',req(view.item.back||'home')));\n for(var j=start;j<end;j++){var k=view.seasons[j];a.push(button('Temporada '+k+' ('+view.rows[k].length+' episódios)',req('sep'+id+'s'+j+'p0')))}\n if(page>0)a.push(button('Temporadas anteriores',req('ssn'+id+'p'+(page-1))));if(end<view.seasons.length)a.push(button('Próximas temporadas',req('ssn'+id+'p'+(page+1))));cb(root(view.item.name+' | Temporadas',a.concat(favoriteButton(view.item),laterButton(view.item))))}\nfunction episodeMenu(id,index,page,cb){var view=currentSeries(id);if(!view||index<0||index>=view.seasons.length){stale(cb);return}var season=view.seasons[index],rows=view.rows[season];if(page<0||page>=Math.ceil(rows.length/40)){stale(cb);return}var back='sep'+id+'s'+index+'p'+page,a=[button('Voltar às temporadas',req('ssn'+id+'p'+Math.floor(index/40)))],start=page*40,end=Math.min(start+40,rows.length);for(var j=start;j<end;j++){var ep=rows[j];a.push(button('E'+(ep.episode||'—')+' | '+ep.name,req('xp'+remember({kind:'episode',id:ep.id,series_id:view.item.id,category:view.item.category,seriesSession:id,back:back,name:ep.name}))))}\n if(page>0)a.push(button('Episódios anteriores',req('sep'+id+'s'+index+'p'+(page-1))));if(end<rows.length)a.push(button('Próximos episódios',req('sep'+id+'s'+index+'p'+(page+1))));cb(root(view.item.name+' | Temporada '+season,a))}\nfunction openSeries(i,item,cb){xpost('episodes',{item_token:item.token},function(e,rows){if(e||!Array.isArray(rows)){err(cb);return}var by=Object.create(null);rows.forEach(function(ep){var k=String(ep.season);(by[k]||(by[k]=[])).push({id:String(ep.id),episode:String(ep.episode||''),name:String(ep.name||'Episódio')})});var seasons=Object.keys(by).sort(orderedNumber);seasons.forEach(function(k){by[k].sort(function(a,b){return orderedNumber(a.episode,b.episode)})});seriesView={id:++seriesSerial,revision:rev,item:i,seasons:seasons,rows:by};seasonMenu(seriesView.id,0,cb)})}\nfunction detailText(value,max){return String(value||'').replace(/[{}]/g,function(c){return c==='{'?'（':'）'}).replace(/\\s+/g,' ').trim().slice(0,max)}\nfunction detailChunks(value){var remaining=detailText(value,4000),out=[];while(remaining){var cut=remaining.length<=500?remaining.length:remaining.lastIndexOf(' ',500);if(cut<100)cut=Math.min(500,remaining.length);out.push(remaining.slice(0,cut));remaining=remaining.slice(cut).trim()}return out}\nfunction nativeDetails(i,cb){if(!i||['movie','series'].indexOf(i.kind)<0){stale(cb);return}xpost('details',{kind:i.kind,category:i.category,id:i.id},function(e,d){var info=!e&&d&&typeof d==='object'?d:{},meta=[info.year&&'Ano: '+detailText(info.year,40),info.genre&&'Gênero: '+detailText(info.genre,100),info.duration&&'Duração: '+detailText(info.duration,40),info.rating&&'Nota do provedor: '+detailText(info.rating,40)].filter(Boolean),chunks=detailChunks(info.plot);if(!chunks.length)chunks=[e?'Informações adicionais indisponíveis.':'Sinopse não disponibilizada pelo provedor.'];var extras=[info.cast&&'Elenco: '+detailText(info.cast,400),info.director&&'Direção: '+detailText(info.director,400)].filter(Boolean);extras.forEach(function(t){chunks=chunks.concat(detailChunks(t))});var playAction=req('xp'+remember(i)),backAction=req(i.back||'home'),pages=chunks.map(function(chunk,n){var items=[{type:'space',layout:'0,0,16,1',headline:detailText(i.name,160)}, {type:'space',layout:'0,1,4,5',text:i.kind==='series'?'Série':'Filme'}, {type:'space',layout:'4,1,12,1',text:meta.join(' · ')||'Informações do catálogo'}, {type:'space',layout:'4,2,12,4',headline:(n===0?'Sinopse':'Mais informações')+' · '+(n+1)+'/'+chunks.length,text:chunk},{title:i.kind==='series'?'Ver temporadas':'Assistir',layout:'0,6,5,2',action:playAction},{title:'Voltar',layout:'5,6,5,2',action:backAction},Object.assign(laterButton(i)[0]||{type:'space',text:'Página '+(n+1)+' de '+chunks.length},{layout:'10,6,6,2'})];if(i.logo&&/^https:\\/\\//i.test(i.logo)){items[1].image=i.logo;items[1].imageFiller='fit'}return {items:items}});cb({type:'pages',compress:true,headline:'WhoVision | Detalhes',pages:pages})})}\nfunction xplay(i,cb){if(!i){err(cb);return}if(i.kind==='episode'){if(!i.fromHistory&&!currentSeries(i.seriesSession)){stale(cb);return}\n xpost('resolve',{kind:'series',category:i.category,id:i.series_id},function(e,item){if(e){err(cb);return}xpost('episodes',{item_token:item.token},function(e,rows){if(e||!Array.isArray(rows)){err(cb);return}var ep=rows.filter(function(row){return String(row.id)===String(i.id)})[0];if(!ep){stale(cb);return}xpost('play',{item_token:ep.token,category:i.category},function(e,d){if(e||!d.url){err(cb);return}cb(root(i.name,[playbackButton(i,d.url,d.view_ticket),button('Voltar',req(i.back))]))})})});return}\nxpost('resolve',{kind:i.kind,category:i.category,id:i.id},function(e,item){if(e){err(cb);return}\nif(i.kind==='series'){openSeries(i,item,cb);return}\nxpost('play',{item_token:item.token,category:i.category},function(e,d){if(e||!d.url){err(cb);return}cb(root(i.name,[playbackButton(i,d.url,d.view_ticket),button('Voltar',req(i.back||'home'))].concat(favoriteButton(i),laterButton(i))))})})}\nvar refreshJob=null,refreshPending=false,refreshScreen=false;\nfunction settings(cb){cb(root('WhoVision | Configurações',[button('Atualizar lista',req('refreshList')),button('Minhas listas',req('lists')),button('Início',req('home'))]))}\nfunction refreshView(message,cb,pending){cb(root('WhoVision | Atualizar lista',[button(message,req(pending?'refreshProgress':'settings')),button(pending?'Consultar progresso':'Voltar às configurações',req(pending?'refreshProgress':'settings')),button('Início',req('home'))]))}\nfunction refreshProgress(cb){if(!refreshJob){refreshView('Nenhuma atualização em andamento.',cb,false);return}var job=refreshJob;post('playlists/refresh-status',{token:token,playlist:job.playlist,id:job.id},function(e,d){if(e){refreshView('Não foi possível consultar. Tente novamente.',cb,true);return}if(d.state==='queued'||d.state==='running'){refreshView('Atualizando · '+(d.count||0)+' itens',cb,true);return}refreshJob=null;if(d.state==='ready'){summary=null;groups=[];refs={};seriesView=null;resetSearch('');refreshView('Lista atualizada com sucesso.',cb,false)}else refreshView('Atualização falhou. Catálogo anterior preservado.',cb,false)})}\nfunction refreshList(cb){if(refreshJob){refreshProgress(cb);return}if(refreshPending){refreshView('Solicitação em andamento.',cb,false);return}refreshPending=true;post('playlists/refresh',{token:token},function(e,d){refreshPending=false;if(e){refreshView(d.error||'Não foi possível atualizar. Lista anterior mantida.',cb,false);return}if(d.state==='ready'){refs={};cursors={};seriesView=null;resetSearch('');refreshView('Lista atualizada com sucesso.',cb,false);return}refreshJob=d;refreshProgress(cb)})}\nfunction listMenu(cb){post('playlists',{token:token},function(e,rows){if(e){err(cb);return}lists=rows.filter(function(p){return p.ready});var a=[button('Configurações',req('settings')),button('Início',req('home'))];lists.forEach(function(p,j){a.push(button(p.name+(p.selected?' | Em uso':p.ready?' | Disponível':' | Pendente'),p.selected?req('lists'):req('ls'+remember({playlist:p.id}))))});cb(root('WhoVision | Minhas listas',a))})}\nvar SEARCH_LIMIT=600,searchLimited=false;\nfunction resetSearch(text){searchLimited=false;searchText=text;searchCursor=null;searchAfter=0;searchRows=[];searchDone=false;searchSeen={}}\nfunction norm(s){return String(s||'').toLowerCase().replace(/[áàâãä]/g,'a').replace(/[éèêë]/g,'e').replace(/[íìîï]/g,'i').replace(/[óòôõö]/g,'o').replace(/[úùûü]/g,'u').replace(/ç/g,'c')}\nfunction match(i){var name=norm(i.name+' '+(i.group||i.category||''));return norm(searchText).split(/\\s+/).filter(Boolean).every(function(w){return name.indexOf(w)>=0})}\nfunction searchView(page,cb,message){\nvar a=[{title:'Início',action:req('home'),layout:'0,0,2,1'},{title:searchText||'Digite palavras-chave',layout:'2,0,14,1',type:'space'}];\nvar keys='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';\nfor(var j=0;j<keys.length;j++)a.push({title:keys.charAt(j),action:req('sk'+j),layout:(j%6)+','+(1+Math.floor(j/6))+',1,1',alignment:'center'});\na.push({title:'Espaço',action:req('sspace'),layout:'0,7,2,1'},{title:'Apagar',action:req('sback'),layout:'2,7,2,1'},{title:'Limpar',action:req('sclear'),layout:'4,7,2,1'});\nvar start=page*5,end=Math.min(start+5,searchRows.length);\na.push({title:message||(searchText?(searchRows.length+' resultados'+(searchLimited?' · refine a busca':searchDone?'':' · busca parcial')):'Pesquise por título ou categoria'),layout:'6,1,10,1',type:'space'});\nfor(var k=start;k<end;k++){var item=searchRows[k],action=item.direct?req('xp'+remember(item)):req('lp'+remember(Object.assign({},item,{back:'search'})));var t=tile(item,action);t.layout='6,'+(2+k-start)+',10,1';a.push(t)}\n// Keep the keyboard on the same page and expose remaining results without discarding any.\nif(page>0)a.push({title:'Anterior',action:req('sr'+(page-1)),layout:'6,7,3,1'});\nif(end<searchRows.length)a.push({title:'Mais resultados',action:req('sr'+(page+1)),layout:'9,7,3,1'});\nif(searchText&&!searchDone)a.push({title:'Continuar busca',action:req('snext'),layout:'12,7,4,1'});\ncb({type:'pages',compress:true,headline:'WhoVision | Pesquisa',pages:[{items:a}]})\n}\nfunction searchLoad(cb){if(!searchText.trim()){searchView(0,cb);return}var q=searchText,version=rev;\nfunction append(rows){rows.forEach(function(i){var k=i.direct?[i.kind,i.category,i.id].join('|'):i.seq?'m'+i.seq:'l'+i._index;if(!searchSeen[k]){if(searchRows.length>=SEARCH_LIMIT){searchLimited=true;return}searchSeen[k]=true;searchRows.push(i)}})}\nif(direct){xpost('search',{query:q,cursor:searchCursor,limit:60},function(e,d){if(q!==searchText||version!==rev){searchView(0,cb);return}if(e){searchView(0,cb,'Falha ao buscar; tente continuar');return}d.items.forEach(function(i){i.direct=true;i.back='search';i.group=i.category_name});append(d.items);searchCursor=d.next;searchLimited=searchLimited||searchRows.length>=SEARCH_LIMIT&&d.next!==null;searchDone=searchLimited||d.next===null;searchView(0,cb)})}\nelse if(summary){post('catalog/page',{token:token,version:rev,query:q,after:searchAfter,limit:60},function(e,d){if(q!==searchText||version!==rev){searchView(0,cb);return}if(e){searchView(0,cb,'Falha ao buscar; tente continuar');return}append(d.items);searchAfter=d.next;searchLimited=searchLimited||searchRows.length>=SEARCH_LIMIT&&d.next!==null;searchDone=searchLimited||d.next===null;searchView(0,cb)})}\nelse{legacy.forEach(function(i,k){if(match(i))append([Object.assign({_index:k},i)])});searchDone=true;searchView(0,cb)}}\nfunction searchChange(text,cb){text=text.slice(0,180);if(text===searchText){searchView(0,cb);return}var previous=searchRows;resetSearch(text);if(text.trim()){previous.filter(match).forEach(function(i){var k=i.direct?[i.kind,i.category,i.id].join('|'):i.seq?'m'+i.seq:'l'+i._index;searchSeen[k]=true;searchRows.push(i)})}searchLoad(cb)}\nvar pendingRequests=[],foreground=false;\nvar NATIVE_CARD='#20172a',NATIVE_SELECTION={important:true,color:'#7424dc',colorFocused:'#b879ff'},focusEpoch=0,focusItems=Object.create(null),focusedNative=null;\n// Background accepts an image URL. The solid PNG is #09080e; transparency removes\n// the default gray overlay, except on provider backdrops where text needs contrast.\n// MSX selection colors are sent as configured; use native updates too, since hosts\n// that ignore these optional fields otherwise render only their default focus outline.\nfunction nativeTheme(result){\n if(!result||typeof result!=='object')return result;\n var epoch=++focusEpoch,index=0;focusItems=Object.create(null);focusedNative=null;\n if(!result.background){result.background=base.slice(0,base.lastIndexOf('/')+1)+'cinema-bg.png';if(!(result.pages||[]).some(function(p){return !!p.background}))result.transparent=1}\n function themed(i,template){\n  if(!i||typeof i!=='object')return;\n  if(i.type==='space'){if(i.color==='msx-glass')i.color=NATIVE_CARD;return}\n  i.color=NATIVE_CARD;i.selection=Object.assign({},i.selection||{},NATIVE_SELECTION);if(i.type==='button')i.type='default';if(i.imageWidth||i.imageHeight)i.wrapperColor=NATIVE_CARD;\n  if(template||!i.action)return;\n  var key=String(++index);if(!i.id)i.id='wv_focus_'+epoch+'_'+key;\n  focusItems[key]=i.id;i.selection.action='interaction:commit:message:wv-focus:'+epoch+':'+key;\n  if(i.focus===true&&!focusedNative){i.color=NATIVE_SELECTION.color;focusedNative=key}\n }\n if(result.template)themed(result.template,true);\n (result.items||[]).forEach(function(i){themed(i,false)});\n (result.pages||[]).forEach(function(p){if(p.background)p.transparent=0;(p.items||[]).forEach(function(i){themed(i,false)})});\n return result\n}\nfunction handleNativeData(message){\n var m=message&&typeof message.message==='string'&&/^wv-focus:(\\d+):(\\d+)$/.exec(message.message);\n if(!m){captureHistory(message);return}\n if(Number(m[1])!==focusEpoch||!focusItems[m[2]]||focusedNative===m[2])return;\n var previous=focusedNative;focusedNative=m[2];\n if(previous&&focusItems[previous])TVXInteractionPlugin.executeAction('update:content:'+focusItems[previous],{color:NATIVE_CARD});\n TVXInteractionPlugin.executeAction('update:content:'+focusItems[focusedNative],{color:NATIVE_SELECTION.color})\n}\nfunction pumpRequests(){if(busy||foreground||!pendingRequests.length)return;var job=pendingRequests.shift(),completed=false;foreground=true;\n function complete(result){if(completed)return;completed=true;try{job.cb(nativeTheme(result))}finally{foreground=false;pumpRequests()}}\n try{dispatchRequest(job.id,job.data,complete)}catch(e){err(complete)}\n}\nfunction queueRequest(id,data,cb){if(pendingRequests.length>=4){cb(nativeTheme(root('WhoVision | Conexão',[button('Há solicitações em andamento. Tente novamente em instantes.',req('home'))])));return}pendingRequests.push({id:id,data:data,cb:cb});pumpRequests()}\nfunction nativeEntryWaiting(){return verifiedState==='pending'||verifiedState==='expired'||verifiedState==='blocked'||verifiedState==='active'&&!catalogReady}\nfunction pollNative(){if(busy||foreground||pendingRequests.length)return;var old=verifiedState||state,oldReady=catalogReady,oldrev=rev,oldDevice=favoriteDevice,oldList=favoriteList,oldDirect=direct,oldPin=activationPin;sync(function(e){try{if(!pendingRequests.length&&e&&old==='active'&&!(e===429||e>=500&&e<=599)){TVXInteractionPlugin.executeAction(req('home'))}else if(!pendingRequests.length&&!e){if(state==='active'&&refreshJob&&refreshScreen)TVXInteractionPlugin.executeAction(req('refreshProgress'));else if(old&&(old!==state||oldDevice!==favoriteDevice||oldReady!==catalogReady||oldrev!==rev||oldList!==favoriteList||oldDirect!==direct||oldPin!==activationPin))TVXInteractionPlugin.executeAction(req('home'))}}finally{pumpRequests()}})}\n// The start request is distinct from Home, retries and activation polling.\nvar launchAttempted=false;\n// link: normally replaces the host document. On hosts that retain the\n// interaction iframe, an origin-local storage event can carry the exit action.\n// A short inter-document fence handles the same host being rebuilt on exit.\nvar tvLaunchId='',tvExitIssued=false,nativeQuickPoll=0,nativeExitKey='wv_msx_exit_v2',nativeLaunchKey='wv_msx_latest_launch_v2',nativeExitAck='wv_msx_exit_ack_v2';\nfunction nativeLaunchSession(id){\n try{if(id)sessionStorage.setItem(nativeLaunchKey,id);else return sessionStorage.getItem(nativeLaunchKey)}catch(ignore){}\n return null\n}\nfunction nativeWindows(){var n=typeof navigator==='undefined'?{}:navigator;return /\\b(?:windows|win32|win64|winnt|uwp|winrt)\\b/i.test([n.platform,n.userAgent].join(' '))}\nfunction nativeExitRecord(value){\n try{var row=JSON.parse(value||'null');return row&&typeof row.launch==='string'&&/^[a-z0-9-]{8,80}$/.test(row.launch)&&typeof row.at==='number'?row:null}catch(ignore){return null}\n}\nfunction nativePendingExit(){\n try{\n  if(nativeWindows())return false;\n  var row=nativeExitRecord(localStorage.getItem(nativeExitKey));\n    if(!row)return null;\n  if(nativeLaunchSession()===row.launch)return row;\n  var elapsed=Date.now()-row.at;\n  return elapsed>=0&&elapsed<5000&&row.launch===localStorage.getItem(nativeLaunchKey)?row:null\n }catch(ignore){return null}\n}\nfunction pauseNativeExitPoll(){\n if(timer)clearInterval(timer);\n if(nativeQuickPoll)clearInterval(nativeQuickPoll);\n timer=null;nativeQuickPoll=0\n}\nfunction resumeNativeExitPoll(){\n if(timer)return;\n timer=setInterval(function(){if(!nativeEntryWaiting())pollNative()},15000);\n nativeQuickPoll=setInterval(function(){if(nativeEntryWaiting())pollNative()},3000)\n}\nfunction nativeExitAction(row){\n if(tvExitIssued||!row)return;\n tvExitIssued=true;pauseNativeExitPoll();\n try{\n  if(localStorage.getItem(nativeExitAck)===row.launch)return;\n  localStorage.setItem(nativeExitAck,row.launch)\n }catch(ignore){}\n try{TVXInteractionPlugin.executeAction('exit')}catch(ignore){}\n}\nif(typeof window!=='undefined'&&window.addEventListener)window.addEventListener('storage',function(event){\n if(event.key!==nativeExitKey||nativeWindows()||!tvLaunchId)return;\n var row=nativeExitRecord(event.newValue);\n if(row&&row.launch===tvLaunchId&&Math.abs(Date.now()-row.at)<5000){\n  pauseNativeExitPoll();\n  if(row.relay===true)nativeExitAction(row)\n }\n});\nfunction launchTV(explicit){\n if(launchAttempted&&!explicit)return;\n launchAttempted=true;\n if(nativeWindows())return;\n var closed=nativePendingExit();\n if(closed&&!explicit){nativeExitAction(closed);return}\n if(explicit){tvExitIssued=false;resumeNativeExitPoll()}\n try{\n  if(!token||localStorage.getItem('wv_native_token')!==token)return;\n  var path='/tv?from=msx',probe=new XMLHttpRequest();\n  probe.open('GET',path,true);\n  probe.timeout=4000;\n  // Native content is already usable on timeout, unsupported links or HTTP failure.\n  probe.onload=function(){\n   if(probe.status!==200||probe.responseText.indexOf('id=\"topNav\"')<0||probe.responseText.indexOf('id=\"activation\"')<0)return;\n   try{\n    var closed=nativePendingExit();\n    if(closed&&!explicit){nativeExitAction(closed);return}\n    if(localStorage.getItem('wv_native_token')===token){\n     // Correlation only; no credentials or playback tokens are placed in the URL.\n     tvLaunchId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);\n     localStorage.setItem(nativeLaunchKey,tvLaunchId);\n     nativeLaunchSession(tvLaunchId);\n     TVXInteractionPlugin.executeAction('link:'+location.protocol+'//'+location.host+path+'#wv-msx-launch='+tvLaunchId)\n    }\n   }catch(ignore){}\n  };\n  probe.send();\n }catch(ignore){}\n}\nfunction Handler(){this.init=function(){};this.ready=resumeNativeExitPoll;this.handleData=handleNativeData;this.handleEvent=function(){};this.handleRequest=queueRequest}\nfunction dispatchRequest(id,data,cb){var closed=(id==='launch'||id==='launchAfterExit')&&nativePendingExit();if(closed){\n cb(root('WhoVision encerrado',[button('Fechar Media Station X','exit'),button('Abrir WhoVision',req('launchAfterExit'))]));\n if(id==='launchAfterExit')launchTV(true);else nativeExitAction(closed);return\n }refreshScreen=id==='refreshList'||id==='refreshProgress';sync(function(e,d){if(e){err(cb);return}if(id==='launch'){home(d,function(page){cb(page);launchTV()});return}if(state!=='active'||id==='home'||id==='activate'||!catalogReady&&!/^(settings|lists|refreshList|refreshProgress|ls\\d+)$/.test(id)){home(d,cb);return}if(id==='profiles'){profileEditing='';profileDraft='';profileMenu(cb);return}var ps=/^profsel(\\d+)$/.exec(id);if(ps){var psel=recalled(ps[1],direct?'xtream':summary?'m3u':'legacy');if(!psel){stale(cb);return}switchNativeProfile(psel.profile,cb);return}var pe=/^profedit(\\d+)$/.exec(id);if(pe){var pre=recalled(pe[1],direct?'xtream':summary?'m3u':'legacy'),p=pre&&nativeProfiles.filter(function(x){return x.id===pre.profile})[0];if(!p){stale(cb);return}profileEditing=p.id;profileDraft=p.name;profileKeyboard(cb);return}if(id==='profadd'){if(nativeProfiles.length>=5){profileMenu(cb);return}profileEditing='new';profileDraft='';profileKeyboard(cb);return}if(/^pk/.test(id)){if(!profileEditing){profileMenu(cb);return}var pk=/^pk(\\d+)$/.exec(id);if(pk&&+pk[1]<36)profileDraft=(profileDraft+'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'.charAt(+pk[1])).slice(0,24);else if(id==='pkspace')profileDraft=(profileDraft+' ').slice(0,24);else if(id==='pkback')profileDraft=profileDraft.slice(0,-1);else if(id==='pkclear')profileDraft='';else if(id==='pksave'){storeProfileDraft(cb);return}profileKeyboard(cb);return}if(id==='search'){if(searchText)searchView(0,cb);else searchChange('',cb);return}var sk=/^sk(\\d+)$/.exec(id);if(sk&&+sk[1]<36){searchChange(searchText+'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'.charAt(+sk[1]),cb);return}if(id==='sspace'){searchChange(searchText+' ',cb);return}if(id==='sback'){searchChange(searchText.slice(0,-1),cb);return}if(id==='sclear'){searchChange('',cb);return}if(id==='snext'){if(searchDone)searchView(0,cb);else searchLoad(cb);return}var sr=/^sr(\\d+)$/.exec(id);if(sr){searchView(+sr[1],cb);return}var lp=/^lp(\\d+)$/.exec(id);if(lp){if(direct){stale(cb);return}localPlay(recalled(lp[1],summary?'m3u':'legacy'),cb);return}if(/^sp\\d+$/.test(id)||/^play\\d+g\\d+p\\d+$/.test(id)){stale(cb);return}var rp=/^recent(\\d+)$/.exec(id);if(rp){if(+rp[1]>2){stale(cb);return}recentMenu(+rp[1],cb);return}if(id==='recentclear'){cb(root('WhoVision | Limpar vistos por último',[button('Confirmar limpeza do perfil '+nativeProfile().name,req('rc'+remember({scope:favoriteScope()}))),button('Cancelar',req('recent0'))]));return}var rc=/^rc(\\d+)$/.exec(id);if(rc){var cr=recalled(rc[1],direct?'xtream':summary?'m3u':'legacy');if(!cr||cr.scope!==favoriteScope()){stale(cb);return}if(!writeHistory([],'wv_native_recent_v1')){err(cb);return}recentMenu(0,cb);return}var hp=/^hist(\\d+)$/.exec(id);if(hp){if(+hp[1]>2){stale(cb);return}historyMenu(+hp[1],cb);return}if(id==='histclear'){cb(root('WhoVision | Limpar histórico',[button('Confirmar limpeza do perfil '+nativeProfile().name,req('hc'+remember({scope:favoriteScope()}))),button('Cancelar',req('hist0'))]));return}var hc=/^hc(\\d+)$/.exec(id);if(hc){var clearRef=recalled(hc[1],direct?'xtream':summary?'m3u':'legacy');if(!clearRef||clearRef.scope!==favoriteScope()){stale(cb);return}if(!writeHistory([])){err(cb);return}historyRefs=Object.create(null);historyOrder=[];viewSessions=Object.create(null);TVXInteractionPlugin.executeAction('resume:clear:context:wv:'+encodeURIComponent(favoriteScope()));historyMenu(0,cb);return}var lm=/^later(\\d+)$/.exec(id);if(lm){if(+lm[1]>2){stale(cb);return}laterMenu(+lm[1],cb);return}var lt=/^(ltg|lrm)(\\d+)$/.exec(id);if(lt){changeLater(recalled(lt[2],direct?'xtream':summary?'m3u':'legacy'),lt[1]==='lrm',cb);return}var fp=/^fav(\\d+)$/.exec(id);if(fp){if(+fp[1]>4){stale(cb);return}favoriteMenu(+fp[1],cb);return}var ftg=/^ftg(\\d+)$/.exec(id);if(ftg){toggleFavorite(recalled(ftg[1],direct?'xtream':summary?'m3u':'legacy'),cb);return}if(id==='settings'){settings(cb);return}if(id==='refreshList'){refreshList(cb);return}if(id==='refreshProgress'){refreshProgress(cb);return}if(id==='lists'){listMenu(cb);return}var sl=/^ls(\\d+)$/.exec(id);if(sl){var selection=recalled(sl[1],direct?'xtream':summary?'m3u':'legacy');var target=selection&&lists.filter(function(p){return p.id===selection.playlist&&p.ready&&!p.selected})[0];if(!target){stale(cb);return}post('playlists/select',{token:token,playlist:target.id},function(e){if(e){err(cb);return}sync(function(e,d){if(e)err(cb);else home(d,cb)})});return}if(/^select\\d+$/.test(id)){stale(cb);return}if(direct){var xd=/^xd(\\d+)$/.exec(id);if(xd){nativeDetails(recalled(xd[1],'xtream'),cb);return}if(id==='surprise'){surpriseMenu(cb);return}if(id==='surprisemovie'||id==='surpriseseries'){startSurprise(id.slice(8),cb);return}if(id==='surpriseNext'||id==='surpriseShow'){surpriseResult(cb,id==='surpriseNext');return}if(id==='recommended'){recommendedMenu(cb);return}var top=/^top(movie|series)$/.exec(id);if(top){topMenu(top[1],cb);return}var ss=/^ssn(\\d+)p(\\d+)$/.exec(id);if(ss){seasonMenu(+ss[1],+ss[2],cb);return}var se=/^sep(\\d+)s(\\d+)p(\\d+)$/.exec(id);if(se){episodeMenu(+se[1],+se[2],+se[3],cb);return}var ft=/^feature(live|movie|series)$/.exec(id);if(ft){featured(ft[1],cb);return}var xk=/^x(live|movie|series)p(\\d+)$/.exec(id);if(xk){xcategories(xk[1],+xk[2],cb);return}var xc=/^xc(live|movie|series)c(\\d+)p(\\d+)(?:o(az|za|recent))?$/.exec(id);if(xc){xpage(xc[1],xc[2],+xc[3],cb,xc[4]);return}var xp=/^xp(\\d+)$/.exec(id);if(xp){var item=recalled(xp[1],'xtream');if(item)xplay(item,cb);else stale(cb);return}home(d,cb);return}var k=/^kind(live|movie|series|)p(\\d+)$/.exec(id);if(k){categories(k[1],+k[2],cb);return}var m=/^g(\\d+)p(\\d+)$/.exec(id);if(m){page(+m[1],+m[2],cb);return}if(/^xp\\d+$/.test(id)){stale(cb);return}home(d,cb)})}\nTVXPluginTools.onReady(function(){TVXInteractionPlugin.setupHandler(new Handler());TVXInteractionPlugin.init()});\n})();\n</script></body></html>"

@contextmanager
def connect():
    c=sqlite3.connect(DB,timeout=10)
    c.row_factory=sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def init():
    with connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS devices(code TEXT PRIMARY KEY, tokenhash TEXT NOT NULL UNIQUE, name TEXT NOT NULL DEFAULT "", expires INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0, playlist TEXT NOT NULL DEFAULT "[]", seen INTEGER NOT NULL)')

        c.execute('CREATE TABLE IF NOT EXISTS admin_identity(singleton INTEGER PRIMARY KEY CHECK(singleton=1), email TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS client_groups(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE)')
        c.execute("CREATE TABLE IF NOT EXISTS client_meta(code TEXT PRIMARY KEY, group_id INTEGER, category TEXT NOT NULL DEFAULT 'unclassified', contact TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0, was_blocked INTEGER NOT NULL DEFAULT 0)")
        if ADMIN_EMAIL:
            c.execute('INSERT INTO admin_identity(singleton,email) VALUES (1,?) ON CONFLICT(singleton) DO UPDATE SET email=excluded.email',(ADMIN_EMAIL,))

        c.execute("CREATE TABLE IF NOT EXISTS reseller_accounts(id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL UNIQUE REFERENCES client_groups(id), email TEXT NOT NULL UNIQUE COLLATE NOCASE, salt TEXT NOT NULL, password_hash TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, generation INTEGER NOT NULL DEFAULT 1)")

        credits.init(c)
        # Legacy devices lack reliable first-use timestamps. Start observing them without retroactive charges.
        c.execute("INSERT OR IGNORE INTO billing_device_usage(code,registered_at) SELECT code,? FROM devices",(int(time.time()),))
        c.execute("""CREATE TABLE IF NOT EXISTS reseller_invites (
            owner INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS reseller_requests (
            id INTEGER PRIMARY KEY, parent_id INTEGER, name TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE,
            phone TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL,
            annual INTEGER NOT NULL, monthly INTEGER NOT NULL, created_at INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','rejected')),
            decided_at INTEGER, decided_by TEXT, group_id INTEGER)""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS reseller_pending_email ON reseller_requests(email) WHERE state='pending'")
        c.execute("CREATE INDEX IF NOT EXISTS reseller_request_scope ON reseller_requests(parent_id,state,id)")
        c.execute("UPDATE client_meta SET category='unclassified' WHERE category='provider'")
        c.execute('CREATE TABLE IF NOT EXISTS claimable_devices(code TEXT PRIMARY KEY)')
        c.execute('CREATE TABLE IF NOT EXISTS provider_login_allowed(code TEXT PRIMARY KEY,group_id INTEGER NOT NULL)')

def provision_provider_identities():
    if CATALOG_V3 is None:return
    with connect() as c:
        groups=[(r['group_id'],r['alias']) for r in c.execute("""SELECT a.group_id,COALESCE(p.alias,'') AS alias
            FROM reseller_accounts a LEFT JOIN reseller_provider p ON p.group_id=a.group_id ORDER BY a.group_id""")]
    CATALOG_V3.provider.identities(groups)

def billing_cycle():
    # Coordinate automatic financial writes with the two-database backup.
    if not BACKUP_GATE.enter():return False
    try:
        with connect() as c:
            c.execute('BEGIN IMMEDIATE')
            credits.billing_tick(c,int(time.time()))
        return True
    finally:BACKUP_GATE.leave()

def billing_worker():
    while True:
        try:
            billing_cycle()
        except Exception:
            print('WhoVision: falha na rotina de fechamento financeiro',flush=True)
        time.sleep(15)

def migration_allowed(code,group,destination):
    with connect() as c:
        row=c.execute("""SELECT COALESCE(m.group_id,0) AS owner FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
        if not row or row['owner']!=group:return False
        try:servers=credits.provider_config(c,group)['servers'] if group else CATALOG_V3.provider.config()['servers']
        except ValueError:return False
        return any(r['enabled'] and r['url']==destination for r in servers)

def migration_scope(c,identity,group):
    viewer=identity.get('group_id')
    if viewer is not None and group!=viewer:raise PermissionError('Provedor não autorizado')
    if group:
        config=credits.provider_config(c,group)
        groups={group,*[r['group_id'] for r in credits.network(c,group)]}
    else:
        if viewer is not None:raise PermissionError('Provedor não autorizado')
        config=CATALOG_V3.provider.config()
        groups=None
    devices={r['code']:dict(r) for r in c.execute("""SELECT d.code,d.name,d.playlist,COALESCE(m.group_id,0) AS owner
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code""") if groups is None or r['owner'] in groups}
    return config,devices

def dns_usage(c,identity,group):
    config,devices=migration_scope(c,identity,group)
    usage=CATALOG_V3.dns_usage(devices,config['servers'])
    usage['unknown']+=sum(1 for r in devices.values() if r['playlist']!='[]')
    return usage

def guard_dns_change(c,identity,group,data):
    action=data.get('action')
    if action not in ('remove','edit'):return
    config,_=migration_scope(c,identity,group)
    ident=data.get('id')
    if type(ident) is not int:raise ValueError('DNS inválido')
    row=next((r for r in config['servers'] if r['id']==ident),None)
    if not row:
        if group:raise PermissionError('DNS não autorizado')
        raise ValueError('DNS não encontrado')
    if action=='edit' and base_url(data.get('url'))==row['url']:return
    usage=dns_usage(c,identity,group)
    n=usage['counts'].get(ident,0)
    if n:raise ValueError('DNS possui '+str(n)+' lista(s) vinculada(s). Migre as listas antes de alterar ou remover.')
    if usage['pending']:raise ValueError('Aguarde as importações em andamento antes de alterar ou remover DNS.')
    if usage['unknown']:raise ValueError('Há listas sem origem verificável. Revise as listas antigas antes de alterar ou remover DNS.')

def scoped_provider_urls(code,group):
    with connect() as c:
        r=c.execute("""SELECT d.expires,d.blocked,d.playlist,COALESCE(m.archived,0) AS archived,
            COALESCE(m.group_id,0) AS owner,a.group_id AS allowed
            FROM devices d LEFT JOIN client_meta m ON m.code=d.code
            LEFT JOIN provider_login_allowed a ON a.code=d.code WHERE d.code=?""",(code,)).fetchone()
        if not r or r['blocked'] or r['archived'] or r['expires']<=time.time() or r['playlist']!='[]' or r['owner']!=group or r['allowed']!=group or credits.device_financial_blocked(c,code,int(time.time())):
            raise ValueError('Dispositivo sem autorização de conexão')
        if group:
            account=c.execute('SELECT enabled FROM reseller_accounts WHERE group_id=?',(group,)).fetchone()
            if not account or not account['enabled']:raise ValueError('Provedor indisponível')
            return [x['url'] for x in credits.provider_config(c,group)['servers'] if x['enabled']]
    return [x['url'] for x in CATALOG_V3.provider.config()['servers'] if x['enabled']]

def reseller_hash(password,salt):
    return hashlib.scrypt(password.encode('utf-8'),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()

def valid_email(value):
    return isinstance(value,str) and len(value)<=254 and bool(re.fullmatch(r"[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+",value))

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def pairing_pin(tokenhash,slot):
    raw=hmac.new(bytes.fromhex(tokenhash),('whovision-pair-v1:'+str(slot)).encode(),hashlib.sha256).digest()
    return str(int.from_bytes(raw[:8],'big')%100000000).zfill(8)

def device_mac(code):
    return ':'.join(re.findall('..','02'+code.upper()))
def device_code(value):
    code=str(value).strip().upper()
    if re.fullmatch(r'02(?::[0-9A-F]{2}){5}',code):return code.replace(':','')[2:]
    if re.fullmatch(r'02[0-9A-F]{10}',code):return code[2:]
    return code
def download_catalog(url):
    # Download ONLY the playlist, not its streams. No redirects or private IPs.
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.fragment or len(url)>4000: raise ValueError('URL M3U inválida')
    port=u.port or (443 if u.scheme=='https' else 80)
    if port not in (80,443,8080,8443,8000,25461): raise ValueError('Porta não permitida para importação por URL; use arquivo M3U')
    try:
        addresses=socket.getaddrinfo(u.hostname,port,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses): raise ValueError('Endereço de rede não público')
        ip=addresses[0][4][0]
        # Pin connection to the validated IP; retain hostname for TLS validation.
        conn=(http.client.HTTPSConnection(u.hostname,port,timeout=12,context=ssl.create_default_context()) if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=12))
        conn._create_connection=lambda address,timeout=None,source_address=None: socket.create_connection((ip,port),timeout,source_address)
        try:
            conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={'Accept':'*/*','User-Agent':'WhoVision-Catalog/2.0','Accept-Encoding':'identity'})
            r=conn.getresponse()
            if r.status!=200: raise ValueError('Servidor não retornou a lista (redirecionamentos não aceitos)')
            raw=bytearray(); deadline=time.monotonic()+90
            while True:
                if time.monotonic()>deadline: raise ValueError('Tempo limite de importação atingido; tente novamente')
                chunk=r.read1(min(262144,MAX_CATALOG_BYTES+1-len(raw)))
                if not chunk: break
                raw.extend(chunk)
                if len(raw)>MAX_CATALOG_BYTES: raise ValueError('Lista por URL excede 80 MB')
            return raw.decode('utf-8-sig',errors='replace')
        finally: conn.close()
    except (OSError,http.client.HTTPException): raise ValueError('Não foi possível baixar a lista; confira a URL')

def parse_m3u(s):
    if not s.lstrip('\ufeff \r\n\t').startswith('#EXTM3U'): raise ValueError('Arquivo não é um catálogo M3U')
    if re.search(r'^#EXT-X-(TARGETDURATION|MEDIA-SEQUENCE|STREAM-INF|PLAYLIST-TYPE|ENDLIST)',s,re.M): raise ValueError('Envie o catálogo M3U, não o manifesto HLS de um único canal')
    items=[]; info=None
    for match in re.finditer(r'[^\r\n]+',s):
        line=match.group(0).strip()
        if line.startswith('#EXTINF:'):
            head,_,name=line.partition(','); group=re.search(r'group-title="([^"]*)"',head); logo=re.search(r'tvg-logo="([^"]*)"',head); info={'name':name.strip()[:180] or 'Sem título','group':(group.group(1) if group else 'TV ao vivo')[:100], 'logo':logo.group(1)[:2000] if logo else ''}
        elif line and not line.startswith('#') and info:
            u=urlsplit(line)
            if u.scheme in ('http','https') and u.hostname and not u.username and not u.password and len(line)<=4000:
                items.append(dict(info,url=line)); info=None
            if len(items)>MAX_CATALOG_ITEMS: raise ValueError('Catálogo excede 200 mil itens')
    return items

class HTTPBodyBusy(Exception):pass

class BoundedHTTPServer(ThreadingHTTPServer):
    """Bound connection-handler threads; overload replies are best effort."""
    request_queue_size=64
    def __init__(self,address,handler,max_connections=HTTP_CONNECTION_LIMIT,body_budget=HTTP_BODY_BUDGET):
        if type(max_connections) is not int or not 1<=max_connections<=256:
            raise ValueError('Limite HTTP inválido')
        if type(body_budget) is not int or body_budget<1:raise ValueError('Orçamento HTTP inválido')
        self.body_budget=body_budget
        self.body_reserved=0
        self.body_peak=0
        self.body_rejected=0
        self.connection_limit=max_connections
        self.connection_lock=threading.Lock()
        self.connection_slots=threading.BoundedSemaphore(max_connections)
        self.connection_active=0
        self.connection_peak=0
        self.connection_rejected=0
        super().__init__(address,handler)

    def connection_stats(self):
        with self.connection_lock:
            return {'limit':self.connection_limit,'active':self.connection_active,
                    'peak':self.connection_peak,'rejected':self.connection_rejected}

    def reserve_body(self,size):
        with self.connection_lock:
            if size>self.body_budget-self.body_reserved:
                self.body_rejected+=1
                return False
            self.body_reserved+=size
            self.body_peak=max(self.body_peak,self.body_reserved)
            return True

    def release_body(self,size):
        with self.connection_lock:self.body_reserved-=size

    def body_stats(self):
        with self.connection_lock:
            return {'limit_bytes':self.body_budget,'reserved_bytes':self.body_reserved,
                    'peak_bytes':self.body_peak,'rejected':self.body_rejected}

    def process_request(self,request,client_address):
        with self.connection_lock:
            admitted=self.connection_slots.acquire(blocking=False)
            if admitted:
                self.connection_active+=1
                self.connection_peak=max(self.connection_peak,self.connection_active)
            else:
                self.connection_rejected+=1
        if not admitted:
            try:
                request.setblocking(False)
                request.send(b'HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nRetry-After: 2\r\nContent-Length: 0\r\nCache-Control: no-store\r\n\r\n')
            except OSError:pass
            finally:self.shutdown_request(request)
            return
        try:super().process_request(request,client_address)
        except BaseException:
            self.release_connection()
            raise

    def release_connection(self):
        with self.connection_lock:
            self.connection_active-=1
            self.connection_slots.release()

    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:self.release_connection()


def home_candidates(catalog, owner, revision, mode, kind, *, tokenize=True):
    from home_curator import rank, popularity
    store=catalog.store
    if mode=='xtream':
        source=catalog.direct_source(owner)
        if not source or source[0]!=revision:raise ValueError('Lista alterada')
        return catalog.direct.home_candidates(owner,revision,source[1],kind,tokenize=tokenize)
    candidates=[]
    summary=store.summary(owner)
    if summary['version']!=revision:raise ValueError('Lista alterada')
    groups=[g['category'] for g in summary['groups'] if g['kind']==kind]
    priority=[name for name in groups if re.search(r'lan[cç]amento|popular|em alta|top\b',name,re.I)]
    for category in priority[:5]:
        candidates.extend(store.page(owner,kind=kind,category=category,limit=100,version=revision,home_metadata=not tokenize)['items'])
    cursor=0
    for _ in range(12):
        batch=store.page(owner,kind=kind,after=cursor,limit=100,version=revision,home_metadata=not tokenize)
        candidates.extend(batch['items'])
        cursor=batch['next']
        if cursor is None:break
    return rank(candidates,kind,popularity(kind))


def home_background(catalog, owner, revision, mode, kind):
    from home_curator import popularity, popularity_pending
    popularity(kind)  # prime optional TMDB in parallel with the provider scan
    rows=home_candidates(catalog,owner,revision,mode,kind,tokenize=False)
    # A cold optional TMDB lookup cannot keep the Home blank. Use the local
    # ranking immediately, then allow a short re-rank when TMDB becomes ready.
    return rows, 8 if popularity_pending(kind) else None


class Handler(BaseHTTPRequestHandler):
    timeout=HTTP_SOCKET_TIMEOUT  # Socket inactivity timeout, not total request duration.
    def log_message(self,fmt,*args):
        # Never record credentials, tokens or request URLs.
        pass
    def send(self,status,body,kind='application/json; charset=utf-8',headers=None):
        if isinstance(body,str) and kind.startswith('text/html') and urlsplit(self.path).path in ('/','/admin','/admin/credits','/admin/resellers','/admin/reseller','/admin/reseller-provider','/admin/monthly','/admin/finance','/admin/trial','/admin/reseller-requests','/admin/billing','/admin/statement'):
            _,session=self.raw_session()
            if session and session.get('delegated'):
                banner="""<aside id="delegatedBanner" style="position:fixed;z-index:10000;left:8px;right:8px;bottom:76px;max-width:700px;margin:auto;background:#382154;border:1px solid #b879ff;border-radius:12px;padding:10px;color:white;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font:14px system-ui"><strong>Modo delegado · administrador</strong><button type="button" id="leaveDelegation" style="background:#7540ba;color:white;border:0;border-radius:8px;padding:10px;font:inherit">Voltar à minha conta</button><span id="delegationStatus" role="status"></span></aside><script>document.getElementById('leaveDelegation').onclick=async function(){this.disabled=true;try{const r=await fetch('/api/admin/delegation/return',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});const d=await r.json();if(!r.ok)throw Error(d.error||'Falha');location.replace('/admin/resellers')}catch(e){document.getElementById('delegationStatus').textContent=e.message;this.disabled=false}};</script>"""
                body=body.replace('</body>',banner+'</body>',1)
        if isinstance(body,(dict,list)): body=json.dumps(body,ensure_ascii=False)
        if isinstance(body,str): body=body.encode()
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        for k,v in (headers or {}).items():self.send_header(k,v)
        try:self.end_headers();self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):self.close_connection=True
    def origin(self):
        if PUBLIC_ORIGINS:
            hosts=self.headers.get_all('Host',[])
            host=hosts[0].lower() if len(hosts)==1 else ''
            if host.endswith(':443'):host=host[:-4]
            if host not in PUBLIC_ORIGINS:raise PermissionError('Domínio não autorizado')
            return PUBLIC_ORIGINS[host]
        if PUBLIC: return PUBLIC
        if RAILWAY: raise ValueError('Configure o domínio HTTPS do Railway')
        host=self.headers.get('Host','')
        if not re.fullmatch(r'[a-zA-Z0-9.\-]+(?::\d+)?',host): raise ValueError('Host inválido')
        return 'http://'+host
    def session_cookie(self,sid,seconds):
        return 'wv_session='+sid+'; Path=/; HttpOnly; SameSite=Strict; Max-Age='+str(max(0,int(seconds)))+('; Secure' if self.origin().startswith('https:') else '')
    @staticmethod
    def session_deadline(session):
        # Delegation expiry stops access as reseller, but return remains
        # possible until the original administrator session expires.
        return session['original_expires'] if session.get('delegated') else session['expires']
    @classmethod
    def prune_sessions_locked(cls,now,force=False):
        global SESSION_LAST_SWEEP
        if force or now-SESSION_LAST_SWEEP>=60 or now<SESSION_LAST_SWEEP:
            for sid,session in list(SESSIONS.items()):
                if cls.session_deadline(session)<=now:SESSIONS.pop(sid,None)
            SESSION_LAST_SWEEP=now
    def raw_session(self):
        try:
            sid=SimpleCookie(self.headers.get('Cookie',''))['wv_session'].value
            with LOCK:
                now=time.time()
                self.prune_sessions_locked(now)
                session=SESSIONS.get(sid)
                if session and self.session_deadline(session)<=now:
                    SESSIONS.pop(sid,None);session=None
                return sid,session
        except (KeyError,ValueError):return None,None
    def identity(self):
        try:
            sid,session=self.raw_session()
            if not session or session['expires']<=time.time():return None
            if session['role']=='admin':return session
            with connect() as c:
                row=c.execute('SELECT id,group_id,email,enabled,generation FROM reseller_accounts WHERE id=?',(session['id'],)).fetchone()
            if not row or not row['enabled'] or row['generation']!=session['generation']:return None
            return dict(session,email=row['email'],group_id=row['group_id'])
        except (KeyError,ValueError):return None
    def auth(self):
        identity=self.identity()
        return bool(identity and identity['role']=='admin')
    def client_access(self,identity,code,db):
        if not identity:return False
        if identity['role']=='admin':return True
        active=db.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
        if not active or active['group_id']!=identity['group_id']:return False
        row=db.execute('SELECT group_id FROM client_meta WHERE code=?',(code,)).fetchone()
        return bool(row and row['group_id']==identity['group_id'])
    def check_reseller_catalog_url(self,identity,url,db):
        if identity['role']=='admin':return
        u,port=validate_url(url)
        origin=(u.scheme,u.hostname.rstrip('.').lower(),port)
        for server in credits.provider_config(db,identity['group_id'])['servers']:
            if not server['enabled']:continue
            v,p=validate_url(server['url'])
            if origin==(v.scheme,v.hostname.rstrip('.').lower(),p):return
        raise PermissionError('Cadastre e habilite este DNS na sua revenda antes de vincular a lista')
    def read_body(self,limit):
        lengths=self.headers.get_all('Content-Length',[])
        if self.headers.get_all('Transfer-Encoding') or len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,10}',lengths[0]):
            self.close_connection=True
            raise ValueError('Enquadramento HTTP inválido')
        n=int(lengths[0])
        if not 0<n<=limit:
            self.close_connection=True
            raise ValueError('Tamanho inválido')
        reserve=getattr(self.server,'reserve_body',None)
        if reserve:
            if not reserve(n):
                self.close_connection=True
                raise HTTPBodyBusy('Servidor ocupado; tente novamente')
            self.body_reservation=getattr(self,'body_reservation',0)+n
        try:body=self.rfile.read(n)
        except (OSError,TimeoutError):
            self.close_connection=True
            raise ValueError('Leitura do corpo interrompida') from None
        if len(body)!=n:
            self.close_connection=True
            raise ValueError('Corpo HTTP incompleto')
        return body
    def read_json(self,limit=21_000_000):
        data=json.loads(self.read_body(limit))
        if not isinstance(data,dict):raise ValueError('JSON inválido')
        return data
    def rate(self,key,maxn,seconds):
        global RATE_LAST_SWEEP
        now=time.time()
        with LOCK:
            # Keep the longest configured window; never evict live counters
            # merely to admit a new key at capacity.
            if now-RATE_LAST_SWEEP>=60 or now<RATE_LAST_SWEEP:
                for k,attempts in list(ATTEMPTS.items()):
                    if not attempts or attempts[-1]<=now-RATE_MAX_WINDOW:ATTEMPTS.pop(k,None)
                RATE_LAST_SWEEP=now
            if key not in ATTEMPTS and len(ATTEMPTS)>=RATE_KEY_LIMIT:return False
            arr=[x for x in ATTEMPTS.get(key,[]) if x>now-seconds]
            if len(arr)>=maxn:return False
            ATTEMPTS[key]=arr+[now];return True
    def authorized_tv_media(self,row):
        with connect() as c:
            device=c.execute("""SELECT d.expires,d.blocked,COALESCE(m.archived,0) AS archived
                FROM devices d LEFT JOIN client_meta m ON m.code=d.code
                WHERE d.code=? AND d.tokenhash=?""",(row.device,row.tokenhash)).fetchone()
            now=int(time.time())
            if not device or device['archived'] or device['blocked'] or device['expires']<=now or credits.device_financial_blocked(c,row.device,now):
                return False
        catalog=CATALOG_V3
        if catalog is None or catalog.selected_owner(row.device)!=row.owner:return False
        if row.mode=='xtream':
            source=catalog.direct_source(row.owner)
            return bool(source and source[0]==row.revision)
        with catalog.store.connect() as db:
            current=catalog._active(db,row.owner)
        return bool(current and current['mode']=='m3u' and current['id']==row.revision)

    def tv_play_result(self,result,request,device,owner,revision,mode,token):
        if request.get('tv_relay') is not True or not self.origin().startswith('https://'):
            return self.send(200,result)
        url=result.get('url','')
        if not url.lower().startswith('http://'):
            return self.send(200,result)
        try:
            fmt=source_format(url)
            kind={'hls':'hls','ts':'live_ts','mp4':'mp4','mkv':'mkv'}.get(fmt)
            if not kind:return self.send(422,{'error':'Formato HTTP indisponível para reprodução segura'})
            path=TV_MEDIA.issue(device['code'],digest(token),owner,revision,mode,url,kind=kind)
        except ValueError:return self.send(422,{'error':'Origem HTTP inválida para reprodução segura'})
        except RuntimeError:return self.send(429,{'error':'Transporte temporariamente ocupado'})
        return self.send(200,{**result,'url':self.origin()+path})

    def serve_network_probe(self):
        origin=self.origin()
        if not origin.startswith('https://') or urlsplit(self.path).query:
            return self.send(404,{'error':'Não encontrado'})
        origins=self.headers.get_all('Origin',[]);sites=self.headers.get_all('Sec-Fetch-Site',[])
        if len(origins)>1 or origins and origins[0]!=origin or len(sites)>1 or any(s.lower()=='cross-site' for s in sites):
            return self.send(403,{'error':'Origem não autorizada'})
        credentials=self.headers.get_all('Authorization',[])
        match=re.fullmatch(r'Bearer ([A-Za-z0-9_-]{43})',credentials[0]) if len(credentials)==1 else None
        if not match:return self.send(401,{'error':'Dispositivo não registrado'})
        if not self.rate('tv-network-probe-attempts',600,60):
            return self.send(429,{'error':'Aguarde antes de medir novamente'},headers={'Retry-After':'60'})
        with connect() as c:
            device=c.execute("""SELECT d.code,d.expires,d.blocked,COALESCE(m.archived,0) AS archived
                  FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.tokenhash=?""",(digest(match[1]),)).fetchone()
            now=int(time.time())
            if not device or device['archived'] or device['blocked'] or device['expires']<=now or credits.device_financial_blocked(c,device['code'],now):
                return self.send(403,{'error':'Dispositivo sem licença ativa'})
        if not self.rate(('tv-network-probe',device['code']),4,60) or not self.rate('tv-network-probe-bandwidth',120,60):
            return self.send(429,{'error':'Aguarde antes de medir novamente'},headers={'Retry-After':'60'})
        self.send_response(200)
        headers={'Content-Type':'application/octet-stream','Content-Length':str(len(TV_NETWORK_PROBE)),
                 'Cache-Control':'private, no-store, no-cache, no-transform','Referrer-Policy':'no-referrer',
                 'X-Content-Type-Options':'nosniff','X-Accel-Buffering':'no','Cross-Origin-Resource-Policy':'same-origin'}
        for key,value in headers.items():self.send_header(key,value)
        try:self.end_headers();self.wfile.write(TV_NETWORK_PROBE)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):self.close_connection=True

    def serve_tv_media(self,path):
        if not self.origin().startswith('https://'):return self.send(404,{'error':'Não encontrado'})
        from tv_media_relay import PREFIX,upstream,rewrite_manifest,bounded_read,MANIFEST_MAX,MEDIA_MAX,browser_range,stream_media,OriginFailure,stream_failure_reason,low_latency_socket
        parts=path[len(PREFIX):].split('/')
        if len(parts)!=2 or urlsplit(self.path).query:return self.send(400,{'error':'Requisição HLS inválida'})
        origins=self.headers.get_all('Origin',[]);sites=self.headers.get_all('Sec-Fetch-Site',[])
        if len(origins)>1 or origins and origins[0]!=self.origin() or len(sites)>1 or any(s.lower()=='cross-site' for s in sites):
            return self.send(403,{'error':'Origem não autorizada'})
        ranges=self.headers.get_all('Range',[])
        if len(ranges)>1:return self.send(416,{'error':'Intervalo inválido'})
        header=ranges[0] if ranges else None
        started=False
        try:
            with TV_MEDIA.lease(parts[0],parts[1],self.authorized_tv_media) as (row,url,manifest):
                live_ts=parts[1].endswith('.ts')
                mp4=parts[1].endswith(('.mp4','.mkv'))
                manifest_range=manifest and header=='bytes=0-'
                if manifest and header and not manifest_range:return self.send(416,{'error':'Intervalo inválido'})
                if manifest_range:header=None
                if live_ts:
                    if header and header!='bytes=0-':return self.send(416,{'error':'Intervalo inválido'})
                    header=None
                if header:
                    try:browser_range(header)
                    except ValueError:return self.send(416,{'error':'Intervalo inválido'})
                with upstream(url,header,progressive=bool(header),live=live_ts,is_segment=not (live_ts or mp4 or manifest),on_socket=lambda sock:TV_MEDIA.track_socket(row,sock),off_socket=lambda sock:TV_MEDIA.untrack_socket(row,sock)) as (response,base):
                    if not self.authorized_tv_media(row):raise PermissionError('Sessão inválida')
                    low_latency_socket(self.connection)
                    charge=lambda n:TV_MEDIA.charge(row,n)
                    if manifest:
                        data=b''.join(bounded_read(response,MANIFEST_MAX,charge))
                        payload=rewrite_manifest(data,base,lambda target,playlist:TV_MEDIA.reference(row,parts[0],target,playlist))
                        headers={'Content-Security-Policy':"default-src 'none'",'X-Accel-Buffering':'no','Cache-Control':'private, no-store, no-cache, no-transform'}
                        if manifest_range:headers.update({'Accept-Ranges':'bytes','Content-Range':f'bytes 0-{len(payload)-1}/{len(payload)}'})
                        return self.send(206 if manifest_range else 200,payload,'application/vnd.apple.mpegurl',headers)
                    length=response.getheader('Content-Length')
                    if length is not None and (not length.isdecimal() or len(length)>16 or (not (live_ts or mp4) and int(length)>MEDIA_MAX)):raise ValueError('Recurso excede limite')
                    kind=response.getheader('Content-Type','').split(';',1)[0].strip().lower()
                    if kind.startswith(('text/html','application/xhtml','application/json')):raise ValueError('Recurso não é mídia')
                    if kind not in ('video/mp2t','video/mp4','audio/mp4','audio/aac','audio/mpeg','text/vtt','application/octet-stream'):
                        kind='application/octet-stream'
                    if mp4:kind='video/x-matroska' if parts[1].endswith('.mkv') else 'video/mp4'
                    if live_ts:kind='video/mp2t'
                    headers={'Content-Type':kind,'Cache-Control':'private, no-store, no-cache, no-transform','X-Accel-Buffering':'no','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'",'Connection':'close'}
                    if length is not None:headers['Content-Length']=length
                    if header:
                        headers['Content-Range']=response.getheader('Content-Range')
                        headers['Accept-Ranges']='bytes'
                    elif mp4:headers['Accept-Ranges']='bytes'
                    self.send_response(response.status)
                    for key,value in headers.items():self.send_header(key,value)
                    started=True;self.end_headers();self.close_connection=True
                    chunks=stream_media(response,charge,lambda:self.authorized_tv_media(row),live=live_ts) if live_ts or mp4 else bounded_read(response,MEDIA_MAX,charge,incremental=True)
                    for chunk in chunks:
                        try:self.wfile.write(chunk)
                        except (BrokenPipeError,ConnectionResetError):
                            # Browser seek/stop can cancel an outstanding range normally.
                            return
        except (PermissionError,RuntimeError,ValueError,OSError) as error:
            if started:
                self.close_connection=True
                if parts[1].endswith(('.mp4','.mkv')):
                    reason=stream_failure_reason(error)
                    if reason:print('WV_TV_MEDIA_STREAM '+json.dumps({'format':'mkv' if parts[1].endswith('.mkv') else 'mp4','reason':reason}),flush=True)
                return
            if isinstance(error,PermissionError):return self.send(403,{'error':'Sessão HLS não autorizada'})
            if isinstance(error,RuntimeError):return self.send(429,{'error':'Limite do transporte HLS atingido'})
            code=error.code if isinstance(error,OriginFailure) else 'INVALID_MEDIA_RESPONSE'
            origin_status=error.status if isinstance(error,OriginFailure) else None
            # Never log paths, hostnames, credentials, tickets or exception text.
            media_type='hls' if parts[1].endswith('.m3u8') else 'ts' if parts[1].endswith('.ts') else 'vod' if parts[1].endswith(('.mp4','.mkv')) else 'segment'
            print('WV_TV_MEDIA_ORIGIN '+json.dumps({'format':media_type,'reason':code,'upstream_status':origin_status}),flush=True)
            return self.send(502,{'error':'Origem de mídia indisponível','diagnostic':code})

    def do_GET(self):
        try:
            path=urlsplit(self.path).path
            if path=='/api/device/network-probe':return self.serve_network_probe()
            if PUBLIC_ORIGINS and path!='/health':self.origin()
            if path.startswith(TV_MEDIA_PREFIX):return self.serve_tv_media(path)
            if path=='/admin/backup':
                if not self.auth():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,'''<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>WhoVision | Backup seguro</title><style>body{background:#0d0a14;color:#f8f4ff;font:16px system-ui;max-width:520px;margin:40px auto;padding:20px}input,button{box-sizing:border-box;width:100%;padding:14px;margin:8px 0 18px;border-radius:8px;border:1px solid #7050a3;background:#20152e;color:white;font:inherit}button{background:#7837c7}a{color:#c3a2ff}p{line-height:1.5}</style><h1>Backup seguro</h1><p>O arquivo contém dados confidenciais e será criptografado. Guarde a frase secreta separadamente: sem ela, não será possível restaurá-lo. Aguarde a conclusão das importações antes de iniciar.</p><form method="post" action="/api/admin/backup"><input type="hidden" name="csrf" value="BACKUP_CSRF_TOKEN"><label>Senha administrativa<input type="password" name="admin" required autocomplete="current-password"></label><label>Frase secreta exclusiva do backup (mínimo 16 caracteres)<input type="password" name="passphrase" required minlength="16" maxlength="256" autocomplete="new-password"></label><label>Confirme a frase secreta<input type="password" name="confirmation" required minlength="16" maxlength="256" autocomplete="new-password"></label><button>Gerar e baixar backup criptografado</button></form><a href="/admin">Voltar ao painel</a></html>'''.replace('BACKUP_CSRF_TOKEN',self.backup_csrf()),'text/html; charset=utf-8',{'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
            if path in ('/admin/diagnostics','/api/admin/diagnostics'):
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if identity['role']!='admin' or identity.get('delegated'):return self.send(403,{'error':'Diagnóstico exclusivo do administrador'})
                if not self.rate('operational-diagnostics',30,60):return self.send(429,{'error':'Aguarde antes de atualizar o diagnóstico'})
                result=operational_diagnostics.snapshot(DB,CATALOG_V3,BACKUP_GATE,self.server)
                if path.startswith('/api/'):return self.send(200,result)
                return self.send(200,operational_diagnostics.render(result),'text/html; charset=utf-8',{'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})
            if path=='/msx/cinema-bg.png':
                import base64
                return self.send(200,base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAABAAAAAJCAIAAAC0SDtlAAAAE0lEQVR4nGPg5OAjCTGMahgUGgAEwhFxE8zG0wAAAABJRU5ErkJggg=='),'image/png')
            if path=='/health':return self.send(200,{'ok':True})
            if path=='/msx/start.json':
                windows=re.search(r'\b(?:windows|win32|win64|winnt|uwp|winrt)\b',self.headers.get('User-Agent',''),re.I)
                entry='home' if windows else 'launch'
                return self.send(200,{'name':'WhoVision','version':'2.1.0','parameter':'content:request:interaction:'+entry+'@'+self.origin()+'/msx/plugin.html'})
            if path=='/api/admin/provider':
                if not self.auth():return self.send(401,{'error':'Entre no painel'})
                if CATALOG_V3 is None:return self.send(503,{'error':'Provedor indisponível'})
                with connect() as c:
                    result=CATALOG_V3.provider.config()
                    result['usage']=dns_usage(c,{'role':'admin'},0)
                return self.send(200,result)
            if path=='/admin/statement':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,STATEMENT_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/statement':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    q=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
                    if any(len(v)!=1 for v in q.values()):raise ValueError('Parâmetros inválidos')
                    with connect() as c:
                        c.execute('BEGIN')
                        viewer=identity.get('group_id')
                        if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                        result=credits.financial_statement(c,viewer,q.get('period',[None])[0],q.get('scope',[None])[0],q.get('kind',['all'])[0],int(q.get('page',['1'])[0]),int(time.time()),q.get('export',['0'])[0]=='1')
                    return self.send(200,result)
                except PermissionError as e:return self.send(403,{'error':str(e)})
                except (ValueError,OverflowError) as e:return self.send(400,{'error':str(e)})
            if path=='/admin/billing':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,BILLING_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/pix-settings':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if identity.get('delegated'):return self.send(403,{'error':'Configuração Pix indisponível no acesso delegado'})
                with connect() as c:
                    viewer=identity.get('group_id')
                    if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    cfg=pix_payload.own_configuration(c,viewer)
                    history=pix_payload.configuration_history(c,viewer)
                    whatsapp=pix_payload.confirmation_contact(c,viewer)
                return self.send(200,{'enabled':bool(cfg),'configuration':cfg,'history':history,'whatsapp':whatsapp},headers={'Cache-Control':'no-store'})
            if path=='/api/admin/billing-overview':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    q=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
                    if any(len(v)!=1 for v in q.values()):raise ValueError('Parâmetros inválidos')
                    period=q.get('period',[None])[0]
                    view=q.get('view',['network'])[0]
                    if not period:period=time.strftime('%Y-%m',time.gmtime(time.time()-10800))
                    with connect() as c:
                        c.execute('BEGIN')
                        viewer=identity.get('group_id')
                        if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                        return self.send(200,credits.billing_overview(c,viewer,period,int(time.time()),view,bool(identity.get('delegated'))),headers={'Cache-Control':'no-store'})
                except ValueError as e:return self.send(400,{'error':str(e)})
            if path=='/api/admin/billing':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    q=parse_qs(urlsplit(self.path).query)
                    group=int(q['group_id'][0]) if 'group_id' in q else None
                    with connect() as c:
                        c.execute('BEGIN')
                        result=credits.billing_snapshot(c,identity.get('group_id'),group,int(time.time()))
                        result['pix_available']=bool(result['group_id'] is not None and (identity['role']=='admin' or identity.get('group_id')==result['group_id']) and pix_payload.recipient_configuration(c,result['group_id']))
                        if identity.get('delegated'):result['can_receive']=False
                        result['pix_settings_allowed']=not bool(identity.get('delegated'))
                        result['pix_message_allowed']=not bool(identity.get('delegated')) and identity.get('group_id') is not None and identity.get('group_id')==result['group_id']
                        return self.send(200,result)
                except PermissionError as e:return self.send(403,{'error':str(e)})
                except (ValueError,OverflowError) as e:return self.send(400,{'error':'Revenda inválida'})
            if path=='/admin/finance':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,FINANCE_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/monthly-report':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    q=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
                    if any(len(v)!=1 for v in q.values()):raise ValueError('Parâmetros inválidos')
                    page=int(q.get('page',['1'])[0])
                    with connect() as c:
                        c.execute('BEGIN')
                        viewer=identity.get('group_id')
                        if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                        result=credits.monthly_report(c,viewer,q.get('period',[None])[0],q.get('scope',[None])[0],page,int(time.time()))
                    return self.send(200,result)
                except PermissionError as e:return self.send(403,{'error':str(e)})
                except (ValueError,OverflowError) as e:return self.send(400,{'error':'Competência, escopo ou página inválida'})
            if path=='/admin/trial':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,TRIAL_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/trial':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    return self.send(200,credits.trial_snapshot(c,identity.get('group_id'),int(time.time())))
            if path=='/admin/monthly':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,MONTHLY_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/monthly':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    result=credits.monthly_snapshot(c,identity.get('group_id'))
                return self.send(200,result)
            if path=='/reseller/signup':
                return self.send(200,SIGNUP_HTML,'text/html; charset=utf-8')
            if path=='/admin/reseller-requests':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,REQUESTS_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/reseller-requests':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    viewer=identity.get('group_id')
                    rows=[dict(r) for r in c.execute("""SELECT r.id,r.parent_id,r.name,r.email,r.phone,r.annual,r.monthly,r.created_at,
                        r.state,r.decided_at,r.decided_by,r.group_id,COALESCE(g.name,'WhoVision') AS parent_name
                        FROM reseller_requests r LEFT JOIN client_groups g ON g.id=r.parent_id
                        WHERE (? IS NULL OR r.parent_id=?) ORDER BY (r.state='pending') DESC,r.id DESC LIMIT 200""",(viewer,viewer))]
                    token=c.execute('SELECT token FROM reseller_invites WHERE owner=?',(viewer or 0,)).fetchone()
                    annual=viewer is None or credits.annual_enabled(c,viewer)
                    monthly=viewer is None or credits.monthly_enabled(c,viewer)
                    count=c.execute("SELECT count(*) FROM reseller_requests WHERE state='pending' AND (? IS NULL OR parent_id=?)",(viewer,viewer)).fetchone()[0]
                return self.send(200,{'requests':rows,'pending':count,'token':token[0] if token else None,'annual':annual,'monthly':monthly})
            if path=='/admin/resellers':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,CREDIT_HTML,'text/html; charset=utf-8')
            if path=='/admin/credits':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,CREDIT_HTML,'text/html; charset=utf-8')
            if path=='/admin/reseller-provider':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,PROVIDER_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/reseller-provider':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    group=int(parse_qs(urlsplit(self.path).query).get('group_id',['0'])[0])
                    if not 0<=group<=2**63-1:raise ValueError()
                except ValueError:return self.send(400,{'error':'Revenda inválida'})
                with connect() as c:
                    c.execute('BEGIN')
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        if group!=active['group_id']:return self.send(403,{'error':'Provedor não autorizado'})
                    try:result=credits.provider_config(c,group) if group else {'group_id':0,'alias':''}
                    except ValueError as e:return self.send(404,{'error':str(e)})
                if CATALOG_V3 is None:return self.send(503,{'error':'Provedor indisponível'})
                if group:result.update(CATALOG_V3.provider.identity(group,result['alias']))
                else:result.update(CATALOG_V3.provider.config())
                result['can_change_code']=identity['role']=='admin'
                with connect() as c:result['usage']=dns_usage(c,identity,group)
                return self.send(200,result)
            if path=='/admin/reseller':
                if not self.identity():return self.send(401,'Entre primeiro em /admin.','text/plain; charset=utf-8')
                return self.send(200,DETAIL_HTML,'text/html; charset=utf-8')
            if path=='/api/admin/reseller-detail':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                try:
                    group=int(parse_qs(urlsplit(self.path).query).get('group_id',['0'])[0])
                    if not 1<=group<=2**63-1:raise ValueError()
                except ValueError:return self.send(400,{'error':'Revenda inválida'})
                with connect() as c:
                    c.execute('BEGIN')
                    viewer=None
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        viewer=active['group_id']
                    try:result=credits.detail(c,group,viewer,int(time.time()))
                    except PermissionError:return self.send(403,{'error':'Revenda não autorizada'})
                    result['can_financial_block']=result['can_manage'] and not bool(identity.get('delegated'))
                    provider=credits.provider_config(c,group)
                if CATALOG_V3 is not None:
                    result['provider_identity']=CATALOG_V3.provider.identity(group,provider['alias'])
                else:result['provider_identity']=None
                result['dns_count']=len(provider['servers'])
                result['can_delegate']=identity['role']=='admin' and bool(result['enabled'])
                return self.send(200,result)
            if path=='/api/admin/credits':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    c.execute('BEGIN')
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        result=credits.snapshot(c,active['group_id'])
                        result['network']=credits.network(c,active['group_id'])
                        result['annual_enabled']=credits.annual_enabled(c,active['group_id'])
                        result['monthly_enabled']=credits.monthly_enabled(c,active['group_id'])
                    else:
                        result=credits.snapshot(c)
                        result['unlimited']=True
                        result['network']=credits.network(c)
                        result['root_history']=credits.principal_history(c)
                    visible={w['group_id'] for w in result['network']}|{w['group_id'] for w in result['wallets']}
                    provider_groups=[(group,credits.provider_config(c,group)['alias']) for group in visible]
                if CATALOG_V3 is not None:
                    identities=CATALOG_V3.provider.identities(provider_groups)
                    for row in result['network']+result['wallets']:row['provider_identity']=identities[row['group_id']]
                return self.send(200,result)
            if path=='/api/admin/account':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if identity['role']=='reseller':
                    with connect() as c:
                        annual=credits.annual_enabled(c,identity['group_id']);monthly=credits.monthly_enabled(c,identity['group_id'])
                    return self.send(200,{'email':identity['email'],'role':'reseller','group_id':identity['group_id'],'annual_enabled':annual,'monthly_enabled':monthly,'delegated':bool(identity.get('delegated'))})
                with connect() as c: row=c.execute('SELECT email FROM admin_identity WHERE singleton=1').fetchone()
                return self.send(200,{'email':row['email'] if row else '', 'role':'admin'})
            if path=='/api/admin/client-groups':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    rows=c.execute('SELECT id,name FROM client_groups WHERE ? IS NULL OR id=? ORDER BY name COLLATE NOCASE',(identity.get('group_id'),identity.get('group_id'))).fetchall()
                return self.send(200,[dict(row) for row in rows])
            if path=='/api/admin/reseller-accounts':
                if not self.auth():return self.send(401,{'error':'Entre como administrador'})
                with connect() as c: rows=c.execute('SELECT id,group_id,email,enabled FROM reseller_accounts ORDER BY email').fetchall()
                return self.send(200,[dict(row) for row in rows])
            if path=='/api/admin/devices':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c: rows=c.execute("SELECT d.code,d.name,d.expires,d.blocked,d.playlist,d.seen,m.group_id,COALESCE(g.name,'WhoVision (eu)') AS reseller,COALESCE(m.category,'unclassified') AS category,COALESCE(m.contact,'') AS contact,COALESCE(m.notes,'') AS notes,COALESCE(m.archived,0) AS archived,EXISTS(SELECT 1 FROM provider_login_allowed a WHERE a.code=d.code AND a.group_id=COALESCE(m.group_id,0)) AS provider_login FROM devices d LEFT JOIN client_meta m ON m.code=d.code LEFT JOIN client_groups g ON g.id=m.group_id ORDER BY d.seen DESC").fetchall()
                counts={};direct={};removed=set()
                if CATALOG_V3 is not None:
                    with CATALOG_V3.store.connect() as c:
                        counts={r['owner']:r['count'] for r in c.execute("SELECT substr(a.owner,1,10) AS owner,sum(v.count) AS count FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version GROUP BY substr(a.owner,1,10)")}
                        direct={r['owner']:r['n'] for r in c.execute("SELECT substr(owner,1,10) AS owner,count(*) AS n FROM direct_playlists GROUP BY substr(owner,1,10)")}
                        removed={r['device'] for r in c.execute("SELECT device FROM removed_primary")}
                result=[]
                for r in rows:
                    if identity['role']=='reseller' and r['group_id']!=identity['group_id']:continue
                    code=r['code'];n=counts.get(code,0 if code in removed or code in direct else len(json.loads(r['playlist'])))
                    x=direct.get(code,0)
                    result.append(dict(code=code,mac=device_mac(code),name=r['name'],expires=r['expires'],blocked=bool(r['blocked']),count=n,direct_lists=x,has_catalog=bool(n or x),seen=r['seen'],group_id=r['group_id'],reseller=r['reseller'],category=r['category'],contact=r['contact'],notes=r['notes'],archived=bool(r['archived']),provider_login=bool(r['provider_login'])))
                return self.send(200,result)
            if path in ('/media/hls.min.js','/media/mpegts.min.js','/media/hls.LICENSE','/media/mpegts.LICENSE'):
                asset=BASE/'vendor'/path.rsplit('/',1)[1]
                if not asset.is_file():return self.send(404,{'error':'Motor de mídia indisponível'})
                return self.send(200,asset.read_bytes(),'application/javascript; charset=utf-8' if path.endswith('.js') else 'text/plain; charset=utf-8')
            if path=='/tv' and parse_qs(urlsplit(self.path).query).get('from')==['msx']:
                return self.send(200,ASSETS['msx-tv.html'],'text/html; charset=utf-8')
            files={'/':'admin.html','/admin':'admin.html','/tv':'tv.html','/admin-original':'admin-original.html','/msx/plugin.html':'plugin.html'}
            if path in files:return self.send(200,ASSETS[files[path]],'text/html; charset=utf-8')
            return self.send(404,{'error':'Não encontrado'})
        except PermissionError:return self.send(403,{'error':'Acesso não autorizado'})
        except Exception:return self.send(500,{'error':'Erro interno'})
    def backup_csrf(self):
        # Session-bound proof; valid only while the admin session is authenticated.
        sid=SimpleCookie(self.headers.get('Cookie',''))['wv_session'].value
        return hmac.new(sid.encode(),b'whovision-backup-form-v2',hashlib.sha256).hexdigest()
    def backup_download(self):
        try:
            if not self.auth():return self.send(401,{'error':'Entre no painel'})
            if self.headers.get('Origin') not in (None,'null',self.origin()) or self.headers.get('Sec-Fetch-Site')=='cross-site':return self.send(403,{'error':'Origem não autorizada'})
            if not self.headers.get('Content-Type','').startswith('application/x-www-form-urlencoded'):return self.send(415,{'error':'Use o formulário de backup'})
            if not self.rate(('backup',self.client_address[0]),3,600):return self.send(429,{'error':'Aguarde antes de tentar novamente'})
            fields=parse_qs(self.read_body(8192).decode('utf-8'),strict_parsing=True,max_num_fields=4)
            if not hmac.compare_digest(fields.get('csrf',[''])[0],self.backup_csrf()):return self.send(403,{'error':'Formulário expirado ou inválido. Abra novamente /admin/backup.'})
            admin=fields.get('admin',[''])[0];password=fields.get('passphrase',[''])[0]
            if not hmac.compare_digest(digest(admin),digest(PASSWORD)):return self.send(401,{'error':'Senha administrativa inválida'})
            if not 16<=len(password)<=256 or password!=fields.get('confirmation',[''])[0] or password==admin:return self.send(400,{'error':'Informe e confirme uma frase secreta diferente da senha administrativa'})
            if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
        except (ValueError,UnicodeError):return self.send(400,{'error':'Formulário inválido'})
        if not BACKUP_LOCK.acquire(blocking=False):return self.send(409,{'error':'Já existe um backup em andamento'})
        started=False
        try:
            with make_archive(DB,CATALOG_V3.store.path,BACKUP_GATE,CATALOG_V3.guard) as archive:
                self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Disposition','attachment; filename="whovision-backup-'+time.strftime('%Y%m%d-%H%M%S')+'.wvbackup"');self.send_header('Content-Length',str(encrypted_size(archive)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.end_headers();started=True
                self.connection.settimeout(60)
                encrypt_archive(archive,password,self.wfile)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):self.close_connection=True
        except Exception:
            if not started:return self.send(503,{'error':'Não foi possível preparar o backup. Confira se há importações em andamento e espaço temporário.'})
            self.close_connection=True
        finally:BACKUP_LOCK.release()
    def do_POST(self):
        self.body_reservation=0
        try:return self._dispatch_post()
        except HTTPBodyBusy:return self.send(503,{'error':'Servidor ocupado; tente novamente'},headers={'Retry-After':'2','Connection':'close'})
        finally:
            if self.body_reservation:
                self.server.release_body(self.body_reservation)
                self.body_reservation=0

    def _dispatch_post(self):
        if PUBLIC_ORIGINS:
            try:self.origin()
            except PermissionError:return self.send(403,{'error':'Domínio não autorizado'})
        if urlsplit(self.path).path=='/api/admin/backup':return self.backup_download()
        if not BACKUP_GATE.enter():return self.send(503,{'error':'Backup em preparação; tente novamente'})
        try:return self._do_POST()
        finally:BACKUP_GATE.leave()
    def _do_POST(self):
        try:
            path=urlsplit(self.path).path
            origin=self.headers.get('Origin')
            if origin and origin!=self.origin():return self.send(403,{'error':'Origem não autorizada'})
            if not self.headers.get('Content-Type','').startswith('application/json'):return self.send(415,{'error':'Use JSON'})
            limit=HTTP_DEVICE_BODY_LIMIT if path.startswith('/api/device/') or path=='/api/admin/login' else 21_000_000
            d=self.read_json(limit); now=int(time.time())
            if path=='/api/device/tv-media/renew':
                public=self.origin()
                if not public.startswith('https://'):return self.send(404,{'error':'Não encontrado'})
                token=d.get('token')
                if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
                    return self.send(403,{'error':'Sessão de vídeo inválida'})
                tokenhash=digest(token)
                if not self.rate(('tv-media-renew',tokenhash),24,60):
                    return self.send(429,{'error':'Aguarde antes de recarregar'})
                rotated=TV_MEDIA.renew_live(d.get('ticket'),d.get('resource'),tokenhash,self.authorized_tv_media)
                return self.send(200,{key:public+value for key,value in rotated.items()})
            if path=='/api/device/tv-media/stop':
                if not self.origin().startswith('https://'):return self.send(404,{'error':'Não encontrado'})
                TV_MEDIA.release(d.get('ticket'),digest(str(d.get('token',''))))
                return self.send(200,{'ok':True})
            if path=='/api/admin/delegation/start':
                sid,original=self.raw_session()
                if not original or original.get('role')!='admin' or original.get('delegated') or original['expires']<=now:
                    return self.send(403,{'error':'Somente o administrador geral pode entrar como revenda'})
                group=d.get('group_id')
                if type(group) is not int or not 1<=group<=2**63-1:raise ValueError('Revenda inválida')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    target=c.execute('SELECT id,group_id,generation,enabled FROM reseller_accounts WHERE group_id=?',(group,)).fetchone()
                    if not target or not target['enabled']:return self.send(403,{'error':'Revenda indisponível'})
                    c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,'admin','Acesso delegado iniciado',now))
                new_sid=secrets.token_urlsafe(32)
                delegated={'role':'reseller','id':target['id'],'group_id':group,'generation':target['generation'],'expires':min(original['expires'],now+1800),'delegated':True,'original_expires':original['expires']}
                with LOCK:
                    if SESSIONS.get(sid) is not original:changed=True
                    else:
                        changed=False;SESSIONS.pop(sid,None);SESSIONS[new_sid]=delegated
                if changed:return self.send(409,{'error':'Sessão alterada; entre novamente'})
                # Keep the cookie until the original session expires, allowing return after delegation expires.
                return self.send(200,{'ok':True},headers={'Set-Cookie':self.session_cookie(new_sid,original['expires']-now)})
            if path=='/api/admin/delegation/return':
                sid,session=self.raw_session()
                if not session or not session.get('delegated') or session['original_expires']<=now:
                    return self.send(403,{'error':'Sessão administrativa expirada. Faça login novamente.'})
                with connect() as c:
                    c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(session['group_id'],'admin','Acesso delegado encerrado',now))
                new_sid=secrets.token_urlsafe(32)
                with LOCK:
                    if SESSIONS.get(sid) is not session:changed=True
                    else:
                        changed=False;SESSIONS.pop(sid,None);SESSIONS[new_sid]={'role':'admin','expires':session['original_expires']}
                if changed:return self.send(409,{'error':'Sessão alterada; entre novamente'})
                return self.send(200,{'ok':True},headers={'Set-Cookie':self.session_cookie(new_sid,session['original_expires']-now)})
            _,delegated=self.raw_session()
            if delegated and delegated.get('delegated') and path.startswith('/api/admin/') and path not in ('/api/admin/login','/api/admin/logout'):
                if not self.identity():return self.send(401,{'error':'Acesso delegado expirado ou revogado'})
                # Record attempts, not success; do not log credentials, URLs or request payloads.
                operation=path.rsplit('/',1)[-1]
                if not re.fullmatch(r'[a-z-]{1,40}',operation):operation='outra'
                action=d.get('action','')
                if action not in ('activate','transfer','collect','claim','block','unblock','edit','archive','restore','add','refresh','rename','remove','alias','code','toggle','move','permission','enable','disable','reset','list'):action=''
                with connect() as c:
                    c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(delegated['group_id'],'admin (delegado)','Solicitação delegada: '+operation+(' / '+action if action else ''),now))
            if path=='/api/admin/login':
                if not self.rate(('login',self.client_address[0]),8,600):return self.send(429,{'error':'Muitas tentativas'})
                email=str(d.get('email','')).strip().lower()
                password=str(d.get('password',''))
                if not valid_email(email) or len(password)>256:return self.send(401,{'error':'E-mail ou senha inválidos'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    identity=c.execute('SELECT email FROM admin_identity WHERE singleton=1').fetchone()
                    if (not identity or identity['email']==email) and hmac.compare_digest(digest(password),digest(PASSWORD)):
                        if not identity:c.execute('INSERT INTO admin_identity VALUES (1,?)',(email,))
                        session={'role':'admin','expires':now+8*3600}
                    else:
                        account=c.execute('SELECT * FROM reseller_accounts WHERE email=?',(email,)).fetchone()
                        if not account or not account['enabled'] or not hmac.compare_digest(reseller_hash(password,account['salt']),account['password_hash']):return self.send(401,{'error':'E-mail ou senha inválidos'})
                        session={'role':'reseller','id':account['id'],'group_id':account['group_id'],'generation':account['generation'],'expires':now+8*3600}
                sid=secrets.token_urlsafe(32)
                previous,_=self.raw_session()
                with LOCK:
                    self.prune_sessions_locked(time.time(),force=len(SESSIONS)>=SESSION_LIMIT)
                    if len(SESSIONS)>=SESSION_LIMIT and previous not in SESSIONS:
                        admitted=False
                    else:
                        # A successful re-login replaces only the session in this browser.
                        SESSIONS.pop(previous,None);SESSIONS[sid]=session;admitted=True
                if not admitted:return self.send(503,{'error':'Limite temporário de sessões; tente novamente'})
                cookie='wv_session='+sid+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=28800'+('; Secure' if self.origin().startswith('https:') else '')
                return self.send(200,{'ok':True},headers={'Set-Cookie':cookie})
            if path=='/api/admin/trial':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                code=device_code(d.get('code',''))
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                    result=credits.trial_activate(c,dict(d,code=code),'admin' if identity['role']=='admin' else 'reseller:'+str(identity['id']),now,identity.get('group_id'))
                return self.send(200,result)
            if path=='/api/admin/pix-settings':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if identity.get('delegated'):return self.send(403,{'error':'Configuração Pix indisponível no acesso delegado'})
                if 'group_id' in d:return self.send(400,{'error':'Somente a própria chave pode ser configurada'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=identity.get('group_id')
                    if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    result=pix_payload.save_configuration(c,viewer,d,now)
                    if viewer is not None:c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(viewer,'reseller:'+str(viewer),'Configuração Pix alterada',now))
                return self.send(200,result)
            if path=='/api/admin/billing/pix-message':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                group=d.get('group_id');ident=d.get('invoice_id');txid=d.get('txid')
                viewer=identity.get('group_id')
                if identity.get('delegated') or viewer is None or type(group) is not int or group!=viewer:
                    raise PermissionError('Somente a revenda pagadora pode solicitar confirmação')
                if type(ident) is not int or not 1<=ident<=2**63-1 or not isinstance(txid,str) or not re.fullmatch(r'WV[A-F0-9]{20}',txid):
                    raise ValueError('Identificador Pix inválido')
                with connect() as c:
                    c.execute('BEGIN')
                    if not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    row=c.execute('SELECT * FROM monthly_invoices WHERE id=? AND group_id=?',(ident,group)).fetchone()
                    if not row:raise PermissionError('Fatura não autorizada')
                    if credits.billing_invoice(c,row,now)['balance_cents']<=0:raise ValueError('Fatura já quitada')
                    issue=c.execute('SELECT * FROM pix_code_issuances WHERE txid=? AND invoice_id=?',(txid,ident)).fetchone()
                    if not issue:raise ValueError('Código Pix não encontrado nesta fatura')
                    if issue['creditor_owner']!=(credits.parent_of(c,group) or 0):
                        raise ValueError('Credor alterado. Procure o recebedor original para conferir o pagamento.')
                    result=pix_payload.confirmation_message(c,group,ident,issue['amount_cents'],txid)
                    result.update({'amount_cents':issue['amount_cents'],'txid':txid,'mode':'manual'})
                return self.send(200,result,headers={'Cache-Control':'no-store'})
            if path=='/api/admin/billing/pix':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                group=d.get('group_id');ident=d.get('invoice_id')
                if type(ident) is not int or not 1<=ident<=2**63-1:raise ValueError('Fatura inválida')
                if not self.rate(('pix-issue',identity.get('group_id') or 0),30,60):return self.send(429,{'error':'Aguarde antes de gerar novos códigos Pix'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=identity.get('group_id')
                    if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    if viewer is not None and group!=viewer:raise PermissionError('Somente a própria revenda pode consultar seu Pix')
                    credits.billing_scope(c,viewer,group)
                    config=pix_payload.recipient_configuration(c,group)
                    if not config:return self.send(503,{'error':'Pix do credor direto ainda não configurado'})
                    row=c.execute('SELECT * FROM monthly_invoices WHERE id=? AND group_id=?',(ident,group)).fetchone()
                    if not row:raise PermissionError('Fatura não autorizada')
                    amount=credits.billing_invoice(c,row,now)['balance_cents']
                    if amount<=0:raise ValueError('Fatura já quitada')
                    result=pix_payload.issue_code(c,group,ident,amount,now)
                return self.send(200,result,headers={'Cache-Control':'no-store'})
            if path=='/api/admin/billing':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=identity.get('group_id')
                    if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=? AND group_id=?',(identity['id'],identity['generation'],viewer)).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    if identity.get('delegated') and d.get('action') in ('payment','pix_reconcile'):return self.send(403,{'error':'Recebimentos indisponíveis no acesso delegado'})
                    result=credits.billing_change(c,viewer,d,now)
                return self.send(200,result)
            if path=='/api/admin/monthly':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    action=d.get('action')
                    if action=='limit':
                        if identity['role']!='admin':return self.send(403,{'error':'Somente o administrador define limites mensais'})
                        group=d.get('group_id')
                        if type(group) is not int or not 1<=group<=2**63-1 or 'limit' not in d:raise ValueError('Revenda ou limite inválido')
                        result=credits.set_monthly_limit(c,group,d['limit'],now)
                    elif action=='permission':
                        if identity['role']!='admin':return self.send(403,{'error':'Somente o administrador libera o plano mensal'})
                        group=d.get('group_id');enabled=d.get('enabled')
                        if type(group) is not int or not 1<=group<=2**63-1 or type(enabled) is not bool:raise ValueError('Revenda ou permissão inválida')
                        if not c.execute('SELECT 1 FROM reseller_accounts WHERE group_id=?',(group,)).fetchone():raise ValueError('Revenda não encontrada')
                        c.execute('INSERT INTO monthly_access VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET enabled=excluded.enabled',(group,int(enabled)))
                        c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,'admin','Plano mensal '+('liberado' if enabled else 'revogado'),now))
                        result={'ok':True}
                    elif action=='activate':
                        code=device_code(d.get('code',''))
                        if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                        result=credits.monthly_activate(c,dict(d,code=code),'admin' if identity['role']=='admin' else 'reseller:'+str(identity['id']),now,identity.get('group_id'))
                    else:raise ValueError('Ação inválida')
                return self.send(200,result)
            if path=='/api/admin/credits':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if identity['role']=='reseller' and d.get('action') not in ('annual','transfer','collect'):return self.send(401,{'error':'Operação não autorizada'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        if d.get('action')=='annual' and not self.client_access(identity,device_code(d.get('code','')),c):return self.send(403,{'error':'Cliente não autorizado'})
                        result=credits.operation(c,d,'reseller:'+str(identity['id']),now,active['group_id'])
                    else:
                        actor=c.execute('SELECT email FROM admin_identity WHERE singleton=1').fetchone()
                        result=credits.operation(c,d,'admin:'+str(actor['email'] if actor else 'admin'),now)
                return self.send(200,result)
            if path=='/api/admin/dns-migration':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
                group=d.get('group_id');action=d.get('action')
                if type(group) is not int or not 0<=group<=2**63-1:raise ValueError('Revenda inválida')
                if action not in ('preview','enqueue','status'):raise ValueError('Ação inválida')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE' if action=='enqueue' else 'BEGIN')
                    if identity['role']=='reseller' and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    config,devices=migration_scope(c,identity,group)
                    if action=='status':
                        jobs=d.get('jobs')
                        if not isinstance(jobs,list) or not 1<=len(jobs)<=10:raise ValueError('Lote inválido')
                        results=[]
                        for job in jobs:
                            if not isinstance(job,dict) or not isinstance(job.get('owner'),str) or not isinstance(job.get('id'),str):raise ValueError('Operação inválida')
                            if job['owner'].split(':',1)[0] not in devices:raise PermissionError('Lista não autorizada')
                            result=CATALOG_V3.status(job['owner'],job['id'])
                            if not result:raise ValueError('Operação não encontrada')
                            results.append({k:result[k] for k in ('id','owner','state','count','message')})
                        return self.send(200,{'jobs':results})
                    old_id=d.get('old_id');new_id=d.get('new_id')
                    if type(old_id) is not int or type(new_id) is not int or old_id==new_id:raise ValueError('Escolha dois DNS diferentes')
                    old=next((r for r in config['servers'] if r['id']==old_id),None)
                    new=next((r for r in config['servers'] if r['id']==new_id and r['enabled']),None)
                    if not old or not new:raise ValueError('DNS de origem ou destino indisponível')
                    rows,unknown=CATALOG_V3.migration_inventory(devices,old['url'],new['url'])
                    unknown+=sum(1 for r in devices.values() if r['playlist']!='[]')
                    by_group={}
                    for row in rows:
                        owner=devices[row['device']]['owner']
                        if owner not in by_group:
                            try:
                                servers=credits.provider_config(c,owner)['servers'] if owner else CATALOG_V3.provider.config()['servers']
                                by_group[owner]=any(x['enabled'] and x['url']==new['url'] for x in servers)
                            except ValueError:by_group[owner]=False
                        row['group']=owner;row['destination']=new['url'];row['eligible']=by_group[owner] and not row['pending']
                        row['customer']=devices[row['device']]['name'] or row['device']
                    if action=='preview':
                        public=[{k:r[k] for k in ('owner','revision','device','mode','name','customer','pending','eligible','group')} for r in rows]
                        return self.send(200,{'total':len(rows),'eligible':sum(r['eligible'] for r in rows),'unknown':unknown,'rows':public[:500],'truncated':len(rows)>500})
                    selected=d.get('selected')
                    if not isinstance(selected,list) or not 1<=len(selected)<=10:raise ValueError('Selecione até 10 listas')
                    candidates={(r['owner'],r['revision']):r for r in rows if r['eligible']}
                    batch=[];seen=set()
                    for item in selected:
                        if not isinstance(item,dict) or not isinstance(item.get('owner'),str) or not isinstance(item.get('revision'),str):raise ValueError('Lista inválida')
                        key=(item['owner'],item['revision'])
                        if key in seen or key not in candidates:raise ValueError('Lista não autorizada ou alterada; consulte novamente')
                        seen.add(key);batch.append(candidates[key])
                    CATALOG_V3.migration_allowed=migration_allowed
                    jobs=CATALOG_V3.enqueue_migration_batch(batch)
                    if group:c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,'admin' if identity['role']=='admin' else 'reseller:'+str(group),'Migração DNS enfileirada: '+str(len(jobs))+' listas',now))
                return self.send(202,{'jobs':jobs})
            if path=='/api/admin/provider-test':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
                group=d.get('group_id');ident=d.get('id')
                if type(group) is not int or not 0<=group<=2**63-1 or type(ident) is not int or ident<1:raise ValueError('Servidor inválido')
                with connect() as c:
                    c.execute('BEGIN')
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        if group!=active['group_id']:return self.send(403,{'error':'Provedor não autorizado'})
                    servers=credits.provider_config(c,group)['servers'] if group else CATALOG_V3.provider.config()['servers']
                    row=next((r for r in servers if r['id']==ident),None)
                    if not row:return self.send(404,{'error':'DNS não encontrado'})
                auth,output=credentials(d.get('username'),d.get('password'),'m3u8')
                if not self.rate(('dns-test',identity.get('id',0)),5,600):return self.send(429,{'error':'Limite de testes atingido'})
                started=time.monotonic()
                try:
                    resolve({'urls':[row['url']],'auth':auth,'output':output},CATALOG_V3.opener)
                    accepted=True
                except ValueError:accepted=False
                return self.send(200,{'accepted':accepted,'elapsed_ms':int((time.monotonic()-started)*1000),
                    'message':'Servidor aceitou as credenciais' if accepted else 'Servidor indisponível ou credenciais não aceitas'})
            if path=='/api/admin/reseller-provider':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                group=d.get('group_id')
                if type(group) is not int or not 0<=group<=2**63-1:raise ValueError('Revenda inválida')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        if group!=active['group_id']:return self.send(403,{'error':'Provedor não autorizado'})
                    if CATALOG_V3 is None:return self.send(503,{'error':'Provedor indisponível'})
                    guard_dns_change(c,identity,group,d)
                    if group==0:
                        result=CATALOG_V3.provider.change(d)
                        result['can_change_code']=True
                        result['usage']=dns_usage(c,identity,group)
                        return self.send(200,result)
                    actor='admin' if identity['role']=='admin' else 'reseller:'+str(group)
                    if d.get('action') in ('alias','code'):
                        if d.get('action')=='code' and identity['role']!='admin':return self.send(403,{'error':'Somente o administrador altera o código'})
                        result=credits.provider_config(c,group)
                        action=d['action']
                        ident=CATALOG_V3.provider.identity_change(group,action,d.get(action),result['alias'])
                        c.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(group,actor,'Provedor: '+action,now))
                    else:
                        result=credits.provider_change(c,group,d,actor,now)
                        ident=CATALOG_V3.provider.identity(group,result['alias'])
                    result.update(ident)
                    result['can_change_code']=identity['role']=='admin'
                    result['usage']=dns_usage(c,identity,group)
                return self.send(200,result)
            if path=='/api/reseller/signup':
                if not self.rate(('reseller-signup',self.client_address[0]),8,3600):return self.send(429,{'error':'Muitas solicitações; tente novamente mais tarde'})
                token=d.get('token');name=d.get('name');email=d.get('email');phone=d.get('phone','');password=d.get('password')
                annual=d.get('annual');monthly=d.get('monthly')
                if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise ValueError('Convite inválido')
                if not isinstance(name,str) or not 1<=len(name.strip())<=80 or not isinstance(email,str) or not valid_email(email.strip().lower()) or not isinstance(phone,str) or len(phone)>60 or not isinstance(password,str) or not 12<=len(password)<=256 or type(annual) is not bool or type(monthly) is not bool or not (annual or monthly):raise ValueError('Preencha nome, e-mail, senha e modalidade válidos')
                email=email.strip().lower()
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    invite=c.execute('SELECT owner FROM reseller_invites WHERE token=?',(token,)).fetchone()
                    if not invite:raise ValueError('Convite inválido ou revogado')
                    parent=invite['owner'] or None
                    if parent is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE group_id=? AND enabled=1',(parent,)).fetchone():raise ValueError('Convite indisponível')
                    if c.execute('SELECT 1 FROM admin_identity WHERE email=?',(email,)).fetchone() or c.execute('SELECT 1 FROM reseller_accounts WHERE email=?',(email,)).fetchone() or c.execute("SELECT 1 FROM reseller_requests WHERE email=? AND state='pending'",(email,)).fetchone():
                        return self.send(202,{'ok':True,'message':'Solicitação recebida para análise, se elegível.'})
                    salt=secrets.token_hex(16)
                    c.execute("""INSERT INTO reseller_requests(parent_id,name,email,phone,salt,password_hash,annual,monthly,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?)""",(parent,name.strip(),email,phone.strip(),salt,reseller_hash(password,salt),int(annual),int(monthly),now))
                return self.send(202,{'ok':True,'message':'Solicitação recebida para análise, se elegível.'})
            if path=='/api/admin/reseller-requests':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                action=d.get('action')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=identity.get('group_id')
                    if viewer is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE id=? AND group_id=? AND enabled=1 AND generation=?',(identity['id'],viewer,identity['generation'])).fetchone():return self.send(401,{'error':'Sessão inválida'})
                    if action in ('invite','revoke'):
                        if action=='revoke':
                            c.execute('DELETE FROM reseller_invites WHERE owner=?',(viewer or 0,))
                            result={'ok':True,'token':None}
                        else:
                            token=secrets.token_urlsafe(32)
                            c.execute('INSERT OR IGNORE INTO reseller_invites(owner,token) VALUES (?,?)',(viewer or 0,token))
                            result={'ok':True,'token':c.execute('SELECT token FROM reseller_invites WHERE owner=?',(viewer or 0,)).fetchone()[0]}
                    elif action in ('approve','reject'):
                        ident=d.get('id')
                        if type(ident) is not int or ident<1:raise ValueError('Pedido inválido')
                        r=c.execute('SELECT * FROM reseller_requests WHERE id=?',(ident,)).fetchone()
                        if not r or (viewer is not None and r['parent_id']!=viewer):raise PermissionError('Pedido não autorizado')
                        if r['state']!='pending':raise ValueError('Pedido já analisado')
                        actor='admin' if viewer is None else 'reseller:'+str(viewer)
                        if action=='reject':
                            c.execute("UPDATE reseller_requests SET state='rejected',decided_at=?,decided_by=?,salt='',password_hash='' WHERE id=?",(now,actor,ident))
                            result={'ok':True}
                        else:
                            annual=d.get('annual');monthly=d.get('monthly')
                            if type(annual) is not bool or type(monthly) is not bool or not (annual or monthly):raise ValueError('Selecione ao menos uma modalidade')
                            if viewer is not None and ((annual and not credits.annual_enabled(c,viewer)) or (monthly and not credits.monthly_enabled(c,viewer))):raise PermissionError('Modalidade não autorizada; solicite aprovação do administrador')
                            parent=r['parent_id']
                            if parent is not None and not c.execute('SELECT 1 FROM reseller_accounts WHERE group_id=? AND enabled=1',(parent,)).fetchone():raise ValueError('Revenda superior suspensa')
                            if c.execute('SELECT 1 FROM client_groups WHERE name=?',(r['name'],)).fetchone():raise ValueError('Nome já utilizado; recuse ou solicite outro cadastro')
                            if c.execute('SELECT 1 FROM admin_identity WHERE email=?',(r['email'],)).fetchone() or c.execute('SELECT 1 FROM reseller_accounts WHERE email=?',(r['email'],)).fetchone():raise ValueError('E-mail já utilizado')
                            if CATALOG_V3 is None:return self.send(503,{'error':'Provedor indisponível; pedido mantido pendente'})
                            group=c.execute('INSERT INTO client_groups(name) VALUES (?)',(r['name'],)).lastrowid
                            c.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',(group,r['email'],r['salt'],r['password_hash']))
                            if parent is not None:c.execute('INSERT INTO reseller_parents(group_id,parent_id) VALUES (?,?)',(group,parent))
                            c.execute('INSERT INTO reseller_profiles(group_id,phone,created_at) VALUES (?,?,?)',(group,r['phone'],now))
                            credits.set_modalities(c,group,annual,monthly,now,viewer)
                            provider=CATALOG_V3.provider.identity(group)
                            c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,actor,'Cadastro aprovado por pedido '+str(ident),now))
                            c.execute("UPDATE reseller_requests SET state='approved',decided_at=?,decided_by=?,group_id=?,salt='',password_hash='' WHERE id=?",(now,actor,group,ident))
                            result={'ok':True,'group_id':group,'provider_identity':provider}
                    else:raise ValueError('Ação inválida')
                return self.send(200,result)
            if path=='/api/admin/subresellers':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                name=str(d.get('name','')).strip()
                email=str(d.get('email','')).strip().lower()
                password=d.get('password')
                if not 1<=len(name)<=80 or not valid_email(email) or not isinstance(password,str) or not 12<=len(password)<=256:
                    raise ValueError('Nome, e-mail válido e senha de 12 a 256 caracteres são obrigatórios')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    parent=None
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        parent=active['group_id']
                    annual=d.get('annual',False);monthly=d.get('monthly',False)
                    if type(annual) is not bool or type(monthly) is not bool:raise ValueError('Modalidades inválidas')
                    if parent is not None and ((annual and not credits.annual_enabled(c,parent)) or (monthly and not credits.monthly_enabled(c,parent))):
                        raise PermissionError('Você não possui a modalidade solicitada; peça liberação à revenda superior')
                    if c.execute('SELECT 1 FROM client_groups WHERE name=?',(name,)).fetchone():raise ValueError('Nome de grupo já utilizado')
                    if c.execute('SELECT 1 FROM admin_identity WHERE email=?',(email,)).fetchone() or c.execute('SELECT 1 FROM reseller_accounts WHERE email=?',(email,)).fetchone():raise ValueError('E-mail já utilizado')
                    group=c.execute('INSERT INTO client_groups(name) VALUES (?)',(name,)).lastrowid
                    salt=secrets.token_hex(16)
                    c.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',(group,email,salt,reseller_hash(password,salt)))
                    if parent is not None:c.execute('INSERT INTO reseller_parents(group_id,parent_id) VALUES (?,?)',(group,parent))
                    c.execute('INSERT INTO reseller_profiles(group_id,created_at) VALUES (?,?)',(group,now))
                    c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,'admin' if parent is None else 'reseller:'+str(parent),'Conta criada',now))
                    if annual or monthly:credits.set_modalities(c,group,annual,monthly,now,parent)
                    provider_identity=CATALOG_V3.provider.identity(group) if CATALOG_V3 is not None else None
                return self.send(201,{'ok':True,'group_id':group,'provider_identity':provider_identity})
            if path=='/api/admin/reseller-modalities':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                group=d.get('group_id')
                if type(group) is not int or not 1<=group<=2**63-1:raise ValueError('Revenda inválida')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=None
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        viewer=active['group_id']
                    credits.set_modalities(c,group,d.get('annual'),d.get('monthly'),now,viewer)
                return self.send(200,{'ok':True})
            if path=='/api/admin/reseller-detail':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                group=d.get('group_id');action=d.get('action')
                if type(group) is not int or not 1<=group<=2**63-1:raise ValueError('Revenda inválida')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    viewer=None
                    if identity['role']=='reseller':
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        viewer=active['group_id']
                    if not credits.can_manage(c,group,viewer):return self.send(403,{'error':'Somente sub-revendas diretas'})
                    if not c.execute('SELECT 1 FROM reseller_accounts WHERE group_id=?',(group,)).fetchone():return self.send(404,{'error':'Revenda não encontrada'})
                    if action=='edit':
                        name=d.get('name');phone=d.get('phone','')
                        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or not isinstance(phone,str) or len(phone)>60:raise ValueError('Dados inválidos')
                        if c.execute('SELECT 1 FROM client_groups WHERE name=? AND id!=?',(name.strip(),group)).fetchone():raise ValueError('Nome já utilizado')
                        c.execute('UPDATE client_groups SET name=? WHERE id=?',(name.strip(),group))
                        c.execute('INSERT INTO reseller_profiles(group_id,phone) VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET phone=excluded.phone',(group,phone.strip()))
                        event='Dados atualizados'
                    elif action=='reset':
                        password=d.get('password')
                        if not isinstance(password,str) or not 12<=len(password)<=256:raise ValueError('Senha de 12 a 256 caracteres obrigatória')
                        salt=secrets.token_hex(16)
                        c.execute('UPDATE reseller_accounts SET salt=?,password_hash=?,generation=generation+1 WHERE group_id=?',(salt,reseller_hash(password,salt),group))
                        event='Senha redefinida'
                    elif action=='financial_block':
                        if identity.get('delegated'):return self.send(403,{'error':'Bloqueio financeiro indisponível no acesso delegado'})
                        credits.set_manual_financial_block(c,group,viewer,d.get('enabled'),d.get('reason'),now)
                        event=None
                    elif action in ('enable','disable'):
                        c.execute('UPDATE reseller_accounts SET enabled=?,generation=generation+1 WHERE group_id=?',(int(action=='enable'),group))
                        event='Conta reativada' if action=='enable' else 'Conta suspensa'
                    else:raise ValueError('Ação inválida')
                    if event is not None:c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(group,'admin' if viewer is None else 'reseller:'+str(viewer),event,now))
                return self.send(200,{'ok':True})
            if path=='/api/admin/logout':
                _,session=self.raw_session()
                if session and session.get('delegated'):
                    with connect() as c:c.execute('INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)',(session['group_id'],'admin','Acesso delegado encerrado por logout',now))
                try:
                    cookies=SimpleCookie(self.headers.get('Cookie',''))
                    with LOCK:SESSIONS.pop(cookies['wv_session'].value,None)
                except KeyError:pass
                return self.send(200,{'ok':True},headers={'Set-Cookie':'wv_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'})
            if path=='/api/admin/provider':
                if not self.auth():return self.send(401,{'error':'Entre no painel'})
                if CATALOG_V3 is None:return self.send(503,{'error':'Provedor indisponível'})
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    guard_dns_change(c,{'role':'admin'},0,d)
                    result=CATALOG_V3.provider.change(d)
                    result['usage']=dns_usage(c,{'role':'admin'},0)
                return self.send(200,result)
            if path=='/api/admin/provider-login':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                code=device_code(d.get('code',''))
                action=d.get('action')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                    r=c.execute("""SELECT d.expires,d.blocked,d.playlist,COALESCE(m.archived,0) AS archived,
                        COALESCE(m.group_id,0) AS owner FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
                    if not r:return self.send(404,{'error':'TV não encontrada'})
                    if action=='disable':
                        c.execute('DELETE FROM provider_login_allowed WHERE code=?',(code,))
                    elif action=='enable':
                        if r['blocked'] or r['archived'] or r['expires']<=now or r['playlist']!='[]':raise ValueError('A TV precisa de licença ativa e não pode ter lista existente')
                        if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
                        if CATALOG_V3.playlist_rows(code) or CATALOG_V3.primary_removed(code):raise ValueError('A TV possui catálogo protegido')
                        c.execute('INSERT INTO provider_login_allowed VALUES (?,?) ON CONFLICT(code) DO UPDATE SET group_id=excluded.group_id',(code,r['owner']))
                    else:raise ValueError('Ação inválida')
                return self.send(200,{'ok':True})
            if path in ('/api/device/provider/connect','/api/device/provider/status'):
                if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
                token=d.get('token','')
                if not isinstance(token,str):raise ValueError('Token inválido')
                with connect() as c:
                    r=c.execute("""SELECT d.code,d.expires,d.blocked,d.playlist,COALESCE(m.archived,0) AS archived,
                        COALESCE(m.group_id,0) AS owner,a.group_id AS allowed
                        FROM devices d LEFT JOIN client_meta m ON m.code=d.code
                        LEFT JOIN provider_login_allowed a ON a.code=d.code WHERE d.tokenhash=?""",(digest(token),)).fetchone()
                    financial=bool(r and credits.device_financial_blocked(c,r['code'],now))
                if not r:return self.send(401,{'error':'Dispositivo não registrado'})
                if r['blocked'] or r['archived'] or financial or r['expires']<=now or r['owner']!=r['allowed'] or r['playlist']!='[]':
                    return self.send(403,{'error':'Conexão não autorizada pelo painel'})
                code=r['code']
                if path.endswith('/status'):
                    ident=d.get('id')
                    if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):return self.send(403,{'error':'Operação não autorizada'})
                    result=CATALOG_V3.status(code,ident)
                    if not result:return self.send(404,{'error':'Operação não encontrada'})
                    return self.send(200,{'state':result['state'],'count':result['count']})
                if not self.rate(('provider-login',code),5,600):return self.send(429,{'error':'Aguarde antes de tentar novamente'})
                if CATALOG_V3.provider.find_identity(d.get('provider',''))!=r['owner']:return self.send(403,{'error':'Provedor não autorizado'})
                if CATALOG_V3.playlist_rows(code) or CATALOG_V3.primary_removed(code):return self.send(403,{'error':'Catálogo protegido'})
                CATALOG_V3.scoped_provider_urls=scoped_provider_urls
                return self.send(202,CATALOG_V3.enqueue_scoped_provider(code,r['owner'],d.get('username'),d.get('password'),d.get('output','m3u8')))
            if path in ('/api/admin/playlists','/api/admin/catalog/import','/api/admin/catalog/status'):
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo indisponível'})
                code=device_code(d.get('code',''))
                action=d.get('action','list') if path.endswith('/playlists') else 'import' if path.endswith('/import') else 'status'
                ident=str(d.get('playlist',''))
                if action not in ('list','add','refresh','rename','remove','import','status'):raise ValueError('Ação inválida')
                if path.endswith('/playlists') and action in ('import','status'):raise ValueError('Ação inválida')
                # Keep ownership stable until the catalog operation is accepted.
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                    row=c.execute('SELECT d.code,COALESCE(m.archived,0) AS archived FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?',(code,)).fetchone()
                    if not row:return self.send(404,{'error':'TV não encontrada'})
                    if action not in ('list','status') and row['archived']:raise ValueError('Restaure o cliente da lixeira primeiro')
                    if action in ('add','refresh','import'):
                        self.check_reseller_catalog_url(identity,d.get('url'),c)
                    if action=='list':result=CATALOG_V3.playlist_rows(code);status=200
                    elif action=='status':
                        result=CATALOG_V3.status(CATALOG_V3.playlist_owner(code,ident),str(d.get('id',''))) or {'state':'none','count':0};status=200
                    elif action=='add':result=CATALOG_V3.add_playlist(code,d.get('name',''),d.get('url',''));status=202
                    elif action=='refresh':result=CATALOG_V3.enqueue(CATALOG_V3.playlist_owner(code,ident),d.get('url',''));status=202
                    elif action=='import':result=CATALOG_V3.enqueue(code,d.get('url',''));status=202
                    elif action=='rename':result=CATALOG_V3.rename_playlist(code,ident,d.get('name',''));status=200
                    else:result=CATALOG_V3.remove_playlist(code,ident);status=200
                    if action not in ('list','status'):
                        c.execute('DELETE FROM claimable_devices WHERE code=?',(code,))
                        c.execute('DELETE FROM provider_login_allowed WHERE code=?',(code,))
                return self.send(status,result)
            if path in ('/api/device/catalog/summary','/api/device/catalog/vod-browse','/api/device/catalog/page','/api/device/catalog/play','/api/device/playlists','/api/device/playlists/select','/api/device/playlists/refresh','/api/device/playlists/refresh-status','/api/device/xtream/categories','/api/device/xtream/page','/api/device/xtream/episodes','/api/device/xtream/play','/api/device/xtream/search','/api/device/xtream/resolve','/api/device/xtream/details','/api/device/xtream/epg','/api/device/xtream/view','/api/device/xtream/top','/api/device/catalog/home'):
                if CATALOG_V3 is None:return self.send(503,{'error':'Catálogo V3 indisponível'})
                token=str(d.get('token',''))
                with connect() as c:
                    device=c.execute('SELECT code,expires,blocked FROM devices WHERE tokenhash=?',(digest(token),)).fetchone()
                    if not device:return self.send(401,{'error':'Dispositivo não registrado'})
                    if device['blocked'] or device['expires']<=now or credits.device_financial_blocked(c,device['code'],now):return self.send(403,{'error':'Dispositivo sem licença ativa'})
                    c.execute('UPDATE devices SET seen=? WHERE code=?',(now,device['code']))
                if path=='/api/device/playlists':return self.send(200,[row for row in CATALOG_V3.playlist_rows(device['code']) if row['ready']])
                if path=='/api/device/playlists/select':return self.send(200,CATALOG_V3.select_playlist(device['code'],str(d.get('playlist',''))))
                if path=='/api/device/playlists/refresh':
                    if not self.rate(('refresh-list',device['code']),2,300):return self.send(429,{'error':'Aguarde antes de atualizar novamente'})
                    result=CATALOG_V3.refresh_selected(device['code'],expected_owner=d.get('playlist'),expected_revision=d.get('revision'))
                    if result.get('mode')=='xtream' and result.get('state')=='ready':
                        owner,revision=result['playlist'],result['revision']
                        HOME_CACHE.invalidate(owner,revision,'xtream')
                        PLAYLIST_EXPIRY.invalidate(CATALOG_V3,owner,revision)
                        if 'playlist' not in d and 'revision' not in d:
                            # Keep the response contract of clients without selected-list binding.
                            return self.send(200,{'state':'ready','mode':'xtream'})
                    return self.send(200,result)
                if path=='/api/device/playlists/refresh-status':
                    owner=CATALOG_V3.playlist_owner(device['code'],str(d.get('playlist','')))
                    job=CATALOG_V3.status(owner,str(d.get('id','')))
                    return self.send(200,{'state':job['state'],'count':job['count']} if job else {'state':'none','count':0})
                owner=CATALOG_V3.selected_owner(device['code']); store=CATALOG_V3.store
                def recheck_license():
                    # Provider calls can outlast an administrative change. Never
                    # return newly resolved media after a known revocation.
                    checked=int(time.time())
                    with connect() as c:
                        current=c.execute('SELECT code,expires,blocked FROM devices WHERE tokenhash=?',(digest(token),)).fetchone()
                        if not current or current['code']!=device['code']:
                            return 401,{'error':'Dispositivo não registrado'}
                        if current['blocked'] or current['expires']<=checked or credits.device_financial_blocked(c,current['code'],checked):
                            return 403,{'error':'Dispositivo sem licença ativa'}
                    return None
                if path=='/api/device/catalog/home':
                    kind=d.get('kind')
                    if kind not in ('movie','series'):return self.send(400,{'error':'Tipo inválido'})
                    revision=str(d.get('version',''))
                    if not self.rate(('home-curation',device['code'],kind),32 if d.get('home_fast') is True else 16,60):return self.send(429,{'error':'Aguarde para recarregar a Home'})
                    with store.connect() as catalog_db:active=CATALOG_V3._active(catalog_db,owner)
                    if not active or active['id']!=revision:return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                    mode=active['mode']
                    fast=d.get('home_fast') is True
                    if fast:
                        catalog=CATALOG_V3
                        items,cache,refreshing=HOME_CACHE.request(
                            (owner,revision,mode,kind),
                            lambda:home_background(catalog,owner,revision,mode,kind),wait=.085)
                        result=[]
                        for item in items:
                            item=dict(item)
                            ext=item.pop('_extension','')
                            safe=sanitize_home_snapshot([item],kind,disk=True)
                            if safe:
                                safe[0].pop('_extension',None)
                                if safe[0].get('logo'):item['snapshot_logo']=safe[0]['logo']
                            item['snapshot']=safe[0] if safe else None
                            item.pop('_public_logo',None)
                            item.pop('_private_fields',None)
                            if mode=='xtream':item['token']=CATALOG_V3.direct._token(owner,revision,kind,item['id'],ext)
                            result.append(item)
                    else:
                        result=home_candidates(CATALOG_V3,owner,revision,mode,kind)
                    with store.connect() as catalog_db:current=CATALOG_V3._active(catalog_db,owner)
                    if not current or (current['mode'],current['id'])!=(mode,revision) or CATALOG_V3.selected_owner(device['code'])!=owner:
                        return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                    denied=recheck_license()
                    if denied:return self.send(*denied)
                    payload={'version':revision,'items':result}
                    if fast:payload.update({'cache':cache,'refreshing':refreshing})
                    return self.send(200,payload)
                source=CATALOG_V3.direct_source(owner)
                if path=='/api/device/catalog/vod-browse':
                    revision,kind,category=d.get('version'),d.get('kind'),d.get('category')
                    if not isinstance(revision,str) or not isinstance(kind,str) or (category is not None and not isinstance(category,str)):
                        return self.send(400,{'error':'Consulta inválida'})
                    if not self.rate(('vod-browse',device['code']),120,60):
                        return self.send(429,{'error':'Aguarde antes de consultar mais títulos'})
                    args=dict(order=d.get('order','az'),query=d.get('query') or '',offset=d.get('offset',0),
                              limit=d.get('limit',60),recent_only=d.get('recent_only') is True)
                    if source:
                        if source[0]!=revision:return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                        result=CATALOG_V3.direct.vod_browse(owner,revision,source[1],kind,category,**args)
                    else:result=store.vod_browse(owner,revision,kind,category,**args)
                    with store.connect() as catalog_db:
                        current=CATALOG_V3._active(catalog_db,owner)
                    if not current or current['id']!=revision or CATALOG_V3.selected_owner(device['code'])!=owner:
                        return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                    denied=recheck_license()
                    return self.send(*denied) if denied else self.send(200,result)
                if path.startswith('/api/device/xtream/'):
                    if not source:return self.send(409,{'error':'Lista Xtream não selecionada'})
                    revision,config=source
                    if d.get('version')!=revision:return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                    direct=CATALOG_V3.direct
                    if path.endswith('/categories'):result=direct.categories(owner,revision,config,d.get('kind'))
                    elif path.endswith('/page'):result=direct.page(owner,revision,config,d.get('kind'),d.get('category'),offset=d.get('after',0),limit=d.get('limit',60),query=d.get('query') or '',order=d.get('order','provider'))
                    elif path.endswith('/episodes'):result=direct.episodes(owner,revision,config,d.get('item_token'))
                    elif path.endswith('/search'):result=direct.search(owner,revision,config,d.get('query',''),d.get('cursor'),d.get('limit',60))
                    elif path.endswith('/resolve'):result=direct.resolve_item(owner,revision,config,d.get('kind'),d.get('category'),d.get('id'),artwork=d.get('artwork') is True)
                    elif path.endswith('/details'):result=direct.details(owner,revision,config,d.get('kind'),d.get('category'),d.get('id'))
                    elif path.endswith('/epg'):
                        if d.get('day') is True:result=direct.day_epg(owner,revision,config,d.get('category'),d.get('id'),timezone_name=d.get('timezone'),offset_minutes=d.get('offset_minutes'),day_count=d.get('days',1))
                        else:result=direct.epg(owner,revision,config,d.get('category'),d.get('id'))
                    elif path.endswith('/view'):result=CATALOG_V3.record_view(owner,revision,d.get('ticket'))
                    elif path.endswith('/top'):result=CATALOG_V3.top_views(owner,revision,config,d.get('kind'))
                    else:
                        result={'url':direct.playback(owner,revision,config,d.get('item_token'))}
                        if d.get('category') is not None:
                            result['view_ticket']=direct.view_ticket_for_play(owner,revision,config,d.get('item_token'),d.get('category'))
                    # Reject a result fetched while an administrator changed or removed the selected list.
                    if CATALOG_V3.selected_owner(device['code'])!=owner or CATALOG_V3.direct_source(owner)!=source:return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                    denied=recheck_license()
                    if denied:return self.send(*denied)
                    if path.endswith('/play'):return self.tv_play_result(result,d,device,owner,revision,'xtream',token)
                    return self.send(200,result)
                if source:return self.send(409,{'error':'Use o modo Xtream do player'})
                if path.endswith('/summary'):
                    result=store.summary(owner);version=result['version']
                elif path.endswith('/page'):
                    result=store.page(owner,kind=d.get('kind'),category=d.get('category'),query=d.get('query'),after=d.get('after',0),limit=d.get('limit',60),version=d.get('version'))
                    version=result['version']
                else:
                    version=str(d.get('version',''))
                    url=store.playback_url(owner,version,d.get('seq',0))
                    if not url:return self.send(404,{'error':'Conteúdo não encontrado'})
                    result={'url':url}
                with store.connect() as catalog_db:
                    current=CATALOG_V3._active(catalog_db,owner)
                if (CATALOG_V3.selected_owner(device['code'])!=owner or
                    (current and current['mode']!='m3u') or
                    (current['id'] if current else None)!=version):
                    return self.send(409,{'error':'Lista alterada; atualize o catálogo'})
                denied=recheck_license()
                if denied:return self.send(*denied)
                if path.endswith('/play'):return self.tv_play_result(result,d,device,owner,version,'m3u',token)
                return self.send(200,result)
            if path=='/api/device/register':
                if not self.rate(('register',self.client_address[0]),30,600):return self.send(429,{'error':'Limite temporário'})
                code=secrets.token_hex(5).upper(); token=secrets.token_urlsafe(32)
                with connect() as c:
                    c.execute('INSERT INTO devices(code,tokenhash,seen) VALUES(?,?,?)',(code,digest(token),now))
                    c.execute('INSERT INTO billing_device_usage(code,registered_at) VALUES (?,?)',(code,now))
                    c.execute('INSERT INTO claimable_devices(code) VALUES (?)',(code,))
                return self.send(200,{'code':code,'mac':device_mac(code),'token':token})
            if path=='/api/device/status':
                token=str(d.get('token',''))
                with connect() as c:
                    r=c.execute('SELECT * FROM devices WHERE tokenhash=?',(digest(token),)).fetchone()
                    if not r:return self.send(401,{'error':'Dispositivo não registrado'})
                    c.execute('UPDATE devices SET seen=? WHERE code=?',(now,r['code']))
                    financial=credits.device_financial_blocked(c,r['code'],now)
                    if r['expires']>now and not r['blocked'] and not financial:
                        c.execute("INSERT INTO billing_device_usage(code,registered_at,first_used_at) VALUES (?,?,?) ON CONFLICT(code) DO UPDATE SET first_used_at=COALESCE(first_used_at,excluded.first_used_at)",(r['code'],now,now))
                    claimable=c.execute('SELECT 1 FROM claimable_devices WHERE code=? AND NOT EXISTS(SELECT 1 FROM client_meta WHERE code=?)',(r['code'],r['code'])).fetchone()
                    allowed=c.execute("""SELECT 1 FROM provider_login_allowed a LEFT JOIN client_meta m ON m.code=a.code
                        WHERE a.code=? AND a.group_id=COALESCE(m.group_id,0) AND COALESCE(m.archived,0)=0""",(r['code'],)).fetchone()
                status='blocked' if r['blocked'] or financial else ('pending' if not r['expires'] else ('expired' if r['expires']<=now else 'active'))
                legacy_playlist='[]' if CATALOG_V3 is not None and CATALOG_V3.primary_removed(r['code']) else r['playlist']
                result={'code':r['code'],'mac':device_mac(r['code']),'status':status,'expires':r['expires'],'revision':digest(legacy_playlist) if status=='active' else ''}
                if status=='pending' and claimable and not r['name'] and r['playlist']=='[]':
                    result['pairing_pin']=pairing_pin(r['tokenhash'],now//300)
                if status=='active' and CATALOG_V3 is not None:
                    owner=CATALOG_V3.selected_owner(r['code'])
                    with CATALOG_V3.store.connect() as c: a=CATALOG_V3._active(c,owner)
                    if a:
                        result.update({'catalog_v3':True,'revision':a['id'],'count':a['count'],'catalog_mode':a['mode'],'playlist_id':owner})
                        if a['mode']=='xtream' and d.get('playlist_expiry') is True:
                            result['playlist_exp_date']=PLAYLIST_EXPIRY.lookup(CATALOG_V3,owner,a['id'])
                        if d.get('home_warmup') is True and d.get('supports_v3') is True and (a['mode']!='xtream' or d.get('supports_xtream') is True):
                            catalog,revision,mode=CATALOG_V3,a['id'],a['mode']
                            for kind in ('movie','series'):
                                HOME_CACHE.request((owner,revision,mode,kind),
                                                   lambda kind=kind:home_background(catalog,owner,revision,mode,kind))
                    elif allowed and r['playlist']=='[]' and not CATALOG_V3.playlist_rows(r['code']) and not CATALOG_V3.primary_removed(r['code']):
                        result['provider_login']=True
                if status=='active' and d.get('catalog'):
                    if result.get('catalog_v3'):
                        if result.get('catalog_mode')=='xtream' and not d.get('supports_xtream'):return self.send(409,{'error':'Atualize o player para o modo Xtream'})
                        if not d.get('supports_v3'):return self.send(409,{'error':'Atualize o player para o catálogo V3'})
                    else:result['items']=json.loads(legacy_playlist)
                return self.send(200,result)
            if path=='/api/admin/client-groups':
                if not self.auth():return self.send(401,{'error':'Entre no painel'})
                action=d.get('action');name=str(d.get('name','')).strip()
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if action=='add':
                        if not 1<=len(name)<=80:raise ValueError('Nome inválido')
                        if c.execute('SELECT 1 FROM client_groups WHERE name=?',(name,)).fetchone():raise ValueError('Grupo já existe')
                        c.execute('INSERT INTO client_groups(name) VALUES (?)',(name,))
                    elif action=='rename':
                        if not 1<=len(name)<=80:raise ValueError('Nome inválido')
                        if c.execute('SELECT 1 FROM client_groups WHERE name=? AND id!=?',(name,int(d.get('id',0)))).fetchone():raise ValueError('Grupo já existe')
                        if not c.execute('UPDATE client_groups SET name=? WHERE id=?',(name,int(d.get('id',0)))).rowcount:raise ValueError('Grupo não encontrado')
                    else:raise ValueError('Ação inválida')
                return self.send(200,{'ok':True})
            if path=='/api/admin/reseller-accounts':
                if not self.auth():return self.send(401,{'error':'Entre como administrador'})
                action=d.get('action');group=int(d.get('group_id',0))
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if not c.execute('SELECT 1 FROM client_groups WHERE id=?',(group,)).fetchone():raise ValueError('Grupo não encontrado')
                    if action=='save':
                        email=str(d.get('email','')).strip().lower();password=str(d.get('password',''))
                        if not valid_email(email) or not 12<=len(password)<=256:raise ValueError('E-mail válido e senha de 12 a 256 caracteres são obrigatórios')
                        if c.execute('SELECT 1 FROM admin_identity WHERE email=?',(email,)).fetchone() or c.execute('SELECT 1 FROM reseller_accounts WHERE email=? AND group_id!=?',(email,group)).fetchone():raise ValueError('E-mail já utilizado')
                        salt=secrets.token_hex(16)
                        c.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET email=excluded.email,salt=excluded.salt,password_hash=excluded.password_hash,generation=generation+1',(group,email,salt,reseller_hash(password,salt)))
                        if CATALOG_V3 is not None:CATALOG_V3.provider.identity(group,credits.provider_config(c,group)['alias'])
                    elif action in ('enable','disable'):
                        if not c.execute('UPDATE reseller_accounts SET enabled=?,generation=generation+1 WHERE group_id=?',(int(action=='enable'),group)).rowcount:raise ValueError('Conta não encontrada')
                    else:raise ValueError('Ação inválida')
                return self.send(200,{'ok':True})
            if path=='/api/admin/clients':
                identity=self.identity()
                if not identity:return self.send(401,{'error':'Entre no painel'})
                action=d.get('action')
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if action=='claim':
                        if identity['role']!='reseller':return self.send(403,{'error':'Use o cadastro administrativo'})
                        active=c.execute('SELECT group_id FROM reseller_accounts WHERE id=? AND enabled=1 AND generation=?',(identity['id'],identity['generation'])).fetchone()
                        if not active:return self.send(401,{'error':'Sessão inválida'})
                        code=device_code(d.get('code',''));pin=d.get('pin')
                        name=d.get('name');contact=d.get('contact','')
                        if not re.fullmatch(r'[0-9A-F]{10}',code) or not isinstance(pin,str) or not re.fullmatch(r'[0-9]{8}',pin) or not isinstance(name,str) or not 1<=len(name.strip())<=100 or not isinstance(contact,str) or len(contact)>100:
                            raise ValueError('MAC, código de vínculo e nome válidos são obrigatórios')
                        if not self.rate(('claim-account',identity['id']),12,600) or not self.rate(('claim-device',code),8,600):return self.send(429,{'error':'Limite de tentativas; tente novamente mais tarde'})
                        row=c.execute("""SELECT d.tokenhash FROM devices d JOIN claimable_devices q ON q.code=d.code
                            WHERE d.code=? AND d.expires=0 AND d.blocked=0 AND d.name='' AND d.playlist='[]'
                            AND NOT EXISTS(SELECT 1 FROM client_meta m WHERE m.code=d.code)""",(code,)).fetchone()
                        if not row or not any(hmac.compare_digest(pin,pairing_pin(row['tokenhash'],slot)) for slot in (now//300,now//300-1)):
                            return self.send(403,{'error':'Dispositivo indisponível ou código de vínculo inválido'})
                        c.execute('INSERT INTO client_meta(code,group_id,category,contact) VALUES (?,?,?,?)',(code,active['group_id'],'unclassified',contact.strip()))
                        c.execute('UPDATE devices SET name=? WHERE code=?',(name.strip(),code))
                        c.execute('DELETE FROM claimable_devices WHERE code=?',(code,))
                        result={'ok':True,'code':code}
                    elif action in ('block','unblock'):
                        code=device_code(d.get('code',''))
                        if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                        if c.execute('SELECT 1 FROM client_meta WHERE code=? AND archived=1',(code,)).fetchone():raise ValueError('Restaure o cliente da lixeira primeiro')
                        before=credits.monthly_memberships(c,code,now)
                        if not c.execute('UPDATE devices SET blocked=? WHERE code=?',(int(action=='block'),code)).rowcount:return self.send(404,{'error':'TV não encontrada'})
                        credits.check_monthly_capacity(c,code,before,now)
                        c.execute('DELETE FROM claimable_devices WHERE code=?',(code,))
                        result={'ok':True}
                    else:result=None
                    if result is not None:
                        c.commit()
                        return self.send(200,result)
                    if action=='edit':
                        code=device_code(d.get('code',''));name=str(d.get('name','')).strip()
                        if not self.client_access(identity,code,c):return self.send(403,{'error':'Cliente não autorizado'})
                        if not c.execute('SELECT 1 FROM devices WHERE code=?',(code,)).fetchone():return self.send(404,{'error':'TV não encontrada'})
                        category=d.get('category','unclassified')
                        old_plan=c.execute('SELECT category FROM client_meta WHERE code=?',(code,)).fetchone()
                        old_category=old_plan['category'] if old_plan else 'unclassified'
                        if category not in ('unclassified','annual','monthly','trial'):raise ValueError('Categoria inválida')
                        if category!=old_category and ('trial' in (category,old_category)):raise ValueError('Use a ativação de teste ou a conversão para licença paga')
                        if identity['role']=='reseller':
                            previous_plan=c.execute('SELECT category FROM client_meta WHERE code=?',(code,)).fetchone()
                            if category!=(previous_plan['category'] if previous_plan else 'unclassified'):
                                raise PermissionError('O plano do cliente muda somente por ativação ou renovação autorizada')
                        if not 1<=len(name)<=100:raise ValueError('Nome inválido')
                        group=d.get('group_id')
                        if identity['role']=='reseller' and group!=identity['group_id']:return self.send(403,{'error':'Transferência exclusiva do administrador'})
                        if group is not None:
                            group=int(group)
                            if not c.execute('SELECT 1 FROM client_groups WHERE id=?',(group,)).fetchone():raise ValueError('Grupo não encontrado')
                        previous=c.execute('SELECT group_id FROM client_meta WHERE code=?',(code,)).fetchone()
                        if (previous['group_id'] if previous else None)!=group:
                            if CATALOG_V3 is not None:
                                with CATALOG_V3.store.connect() as catalog_db:
                                    pending=catalog_db.execute("SELECT 1 FROM import_jobs WHERE substr(owner,1,10)=? AND state IN ('queued','running') LIMIT 1",(code,)).fetchone()
                                if pending:raise ValueError('Aguarde a importação de listas antes de transferir o cliente')
                            c.execute('DELETE FROM provider_login_allowed WHERE code=?',(code,))
                        contact=str(d.get('contact','')).strip();notes=str(d.get('notes','')).strip()
                        if len(contact)>100 or len(notes)>1000:raise ValueError('Dados do cliente excedem o limite')
                        before=credits.monthly_memberships(c,code,now)
                        c.execute('UPDATE devices SET name=? WHERE code=?',(name,code))
                        c.execute('INSERT INTO client_meta(code,group_id,category,contact,notes) VALUES (?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET group_id=excluded.group_id,category=excluded.category,contact=excluded.contact,notes=excluded.notes',(code,group,category,contact,notes))
                        credits.check_monthly_capacity(c,code,before,now)
                        c.commit()
                        return self.send(200,{'ok':True})
                    if action not in ('archive','archive_expired','restore'):raise ValueError('Ação inválida')
                    if action=='archive_expired':
                        codes=[x['code'] for x in c.execute('SELECT d.code FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.expires>0 AND d.expires<=? AND COALESCE(m.archived,0)=0 AND (? IS NULL OR m.group_id=?)',(now,identity.get('group_id'),identity.get('group_id')))]
                    else:
                        raw=d.get('codes',[])
                        if not isinstance(raw,list) or not 1<=len(raw)<=500:raise ValueError('Selecione entre 1 e 500 dispositivos')
                        codes=list(dict.fromkeys(device_code(x) for x in raw))
                    if any(not self.client_access(identity,code,c) for code in codes):return self.send(403,{'error':'Cliente não autorizado'})
                    changed=0
                    for code in codes:
                        row=c.execute("SELECT d.blocked,COALESCE(m.category,'unclassified') AS category,COALESCE(m.archived,0) AS archived,COALESCE(m.was_blocked,0) AS was_blocked FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?",(code,)).fetchone()
                        if not row:raise ValueError('Dispositivo não encontrado')
                        if action=='restore' and row['archived']:
                            if row['category']=='monthly' and identity['role']!='admin':raise PermissionError('Restauração de mensalista exclusiva do administrador')
                            credits.restore_billing_device(c,code,now)
                            before=credits.monthly_memberships(c,code,now)
                            c.execute('UPDATE client_meta SET archived=0 WHERE code=?',(code,))
                            c.execute('UPDATE devices SET blocked=? WHERE code=?',(row['was_blocked'],code));changed+=1
                            credits.check_monthly_capacity(c,code,before,now)
                        elif action!='restore' and not row['archived']:
                            credits.archive_billing_device(c,code,now)
                            c.execute('INSERT INTO client_meta(code,archived,was_blocked) VALUES (?,1,?) ON CONFLICT(code) DO UPDATE SET archived=1,was_blocked=excluded.was_blocked',(code,row['blocked']))
                            c.execute('UPDATE devices SET blocked=1 WHERE code=?',(code,));changed+=1
                return self.send(200,{'changed':changed})
            if path=='/api/admin/update':
                if not self.auth():return self.send(401,{'error':'Entre no painel'})
                code=device_code(d.get('code','')); action=d.get('action')
                items=None
                if action=='playlist':
                    if not IMPORT_LOCK.acquire(blocking=False):return self.send(429,{'error':'Outra importação em andamento; tente novamente'})
                    try:
                        raw=download_catalog(str(d.get('url','')).strip()) if d.get('url') else str(d.get('m3u',''))
                        items=parse_m3u(raw)
                        del raw
                        if not items:raise ValueError('Nenhum item M3U HTTP(S) válido')
                    finally: IMPORT_LOCK.release()
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM devices WHERE code=?',(code,)).fetchone()
                    if not r:return self.send(404,{'error':'TV não encontrada'})
                    if action in ('activate','unblock') and c.execute('SELECT 1 FROM client_meta WHERE code=? AND archived=1',(code,)).fetchone():raise ValueError('Restaure o cliente da lixeira primeiro')
                    c.execute('DELETE FROM claimable_devices WHERE code=?',(code,))
                    if action=='activate':
                        if d.get('category')=='monthly' or ('category' not in d and c.execute("SELECT 1 FROM client_meta WHERE code=? AND category='monthly'",(code,)).fetchone()):raise ValueError('Use Ativação mensal para registrar 30 dias sem créditos')
                        if d.get('category')=='annual' and int(d.get('days',365))!=365:raise ValueError('Plano anual exige 365 dias')
                        days=int(d.get('days',365));
                        if not 1<=days<=730:raise ValueError('Validade deve ter entre 1 e 730 dias')
                        old_plan=c.execute('SELECT category FROM client_meta WHERE code=?',(code,)).fetchone()
                        is_trial=bool(old_plan and old_plan['category']=='trial')
                        if is_trial and d.get('category')!='annual':raise ValueError('Converta o teste em licença anual ou mensal')
                        expires=(now if is_trial else max(now,r['expires']))+days*DAY
                        c.execute('UPDATE devices SET name=?,expires=?,blocked=0 WHERE code=?',(str(d.get('name',''))[:100],expires,code))
                        if 'category' in d:
                            category=d['category']
                            if category not in ('unclassified','annual','monthly'):raise ValueError('Categoria inválida')
                            c.execute('INSERT INTO client_meta(code,category) VALUES (?,?) ON CONFLICT(code) DO UPDATE SET category=excluded.category',(code,category))
                            if category=='annual':
                                group=c.execute('SELECT group_id FROM client_meta WHERE code=?',(code,)).fetchone()[0]
                                c.execute('INSERT INTO admin_annual_events(group_id,code,created_at) VALUES (?,?,?)',(group,code,now))
                    elif action=='block':c.execute('UPDATE devices SET blocked=1 WHERE code=?',(code,))
                    elif action=='unblock':
                        before=credits.monthly_memberships(c,code,now)
                        c.execute('UPDATE devices SET blocked=0 WHERE code=?',(code,))
                        credits.check_monthly_capacity(c,code,before,now)
                    elif action=='playlist':
                        c.execute('UPDATE devices SET playlist=? WHERE code=?',(json.dumps(items,ensure_ascii=False),code))
                    else:raise ValueError('Ação inválida')
                return self.send(200,{'ok':True})
            return self.send(404,{'error':'Não encontrado'})
        except HTTPBodyBusy:raise
        except PermissionError as e:return self.send(403,{'error':str(e)[:150]})
        except (ValueError,TypeError,OverflowError) as e:return self.send(400,{'error':str(e)[:150]})
        except Exception:return self.send(500,{'error':'Erro interno'})

if __name__=='__main__':
    if RAILWAY and not VOLUME:raise SystemExit('Anexe um volume persistente ao serviço em /data.')
    DB.parent.mkdir(parents=True,exist_ok=True)
    if len(PASSWORD)<12:raise SystemExit('Defina WV_ADMIN_PASSWORD com pelo menos 12 caracteres.')
    init()
    CATALOG_V3=CatalogJobs(DB.parent/'catalog-v3.sqlite3'); CATALOG_V3.scoped_provider_urls=scoped_provider_urls; CATALOG_V3.migration_allowed=migration_allowed; provision_provider_identities(); CATALOG_V3.start()
    threading.Thread(target=billing_worker,daemon=True,name='billing-closure').start()
    host=os.environ.get('WV_BIND','127.0.0.1'); port=int(os.environ.get('PORT','8080')); print('WhoVision: http://%s:%d/admin'%(host,port),flush=True);BoundedHTTPServer((host,port),Handler).serve_forever()
