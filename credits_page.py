HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Créditos</title>
<style>
:root{color-scheme:dark;--bg:#0b0a0f;--panel:#15131b;--line:#2b2735;--accent:#b879ff;--muted:#a5a0ae}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f2fa;font:16px system-ui}main{max-width:950px;margin:auto;padding:20px}a{color:var(--accent)}h1{font-size:26px;margin:16px 0}h2{font-size:18px;margin:0 0 12px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:12px}.wallet{padding:14px;border:1px solid var(--line);border-radius:10px}.balance{font-size:26px;font-weight:700;color:var(--accent);margin-top:8px}label{display:block;margin:12px 0 5px}input,select,button{font:inherit;color:inherit;border:1px solid var(--line);border-radius:8px;padding:12px;background:#201b2a;width:100%}button{background:#7540ba;border:0;font-weight:600;margin-top:16px}button:disabled{opacity:.5}small{color:var(--muted)}.entry{border-top:1px solid var(--line);padding:12px 0;overflow-wrap:anywhere}.positive{color:#44d69c}.negative{color:#ff9baf}#status{min-height:24px}.resellerCard{border:1px solid var(--line);border-left:4px solid #44d69c;border-radius:12px;padding:14px;margin:10px 0;background:#17151e;overflow-wrap:anywhere}.resellerCard.suspended{border-left-color:#ff687c}.resellerCard h3{margin:0 0 4px}.resellerStats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:12px 0}.resellerStats>div{background:#231e2b;padding:10px;border-radius:8px;min-width:0}.resellerStats strong{display:block;font-size:22px}.resellerActions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.resellerActions a{font-weight:600}.resellerActions details a{display:block;margin:8px 0}.resellerActions summary{cursor:pointer}.toolbar{display:flex;gap:8px;flex-wrap:wrap}.toolbar button,.toolbar a{width:auto;margin:0;padding:10px}.treeIndent{border-left:1px solid #423451;padding-left:10px}.statusActive{color:#44d69c}.statusSuspended{color:#ff687c}@media(min-width:680px){.resellerStats{grid-template-columns:repeat(4,minmax(0,1fr))}} [hidden]{display:none!important}
</style></head><body><main><a href="/admin">← Voltar ao painel</a><h1 id="pageTitle">Créditos e saldo</h1>
<p id="pageIntro"><small>Créditos de licença WhoVision. Consulte os saldos e as últimas 100 movimentações.</small></p>
<div id="status" role="status" aria-live="polite"></div>
<section class="panel" id="principal" hidden><h2>Seu saldo principal</h2><div class="balance" id="rootBalance"></div><p><small>1 crédito = 1 TV por 365 dias. O administrador tem créditos ilimitados. Revendas distribuem apenas créditos disponíveis.</small></p><div id="rootHistory"></div></section>
<section class="panel" id="walletPanel"><h2>Carteiras</h2><div id="wallets" class="grid"></div></section>
<section class="panel" id="network" hidden><h2>Minha rede de sub-revendas</h2><div class="toolbar"><button id="newReseller" type="button">+ Nova sub-revenda</button><a id="legacyGroups" href="/admin?view=groups" hidden>Grupos antigos</a><a href="/admin/credits">Créditos e saldo</a></div><form id="searchForm"><label for="searchNetwork">Buscar revenda</label><input id="searchNetwork" placeholder="Nome, e-mail, telefone ou provedor"><label for="sortNetwork">Organização</label><select id="sortNetwork"><option value="tree">Por hierarquia</option><option value="name">Por nome</option><option value="active">Por total de ativos</option><option value="direct">Somente diretas</option></select><button type="submit">Buscar</button></form><p id="networkCount"></p><div id="tree"></div><form id="create"><label for="newName">Nome da sub-revenda</label><input id="newName" required maxlength="80"><label for="newEmail">E-mail</label><input id="newEmail" required type="email" maxlength="254"><label for="newPassword">Senha inicial (mínimo 12 caracteres)</label><input id="newPassword" required type="password" minlength="12" maxlength="256" autocomplete="new-password"><label for="newMode">Modalidades comerciais</label><select id="newMode"><option value="none">Sem modalidade — aguardar autorização</option></select><p><small>Somente modalidades autorizadas na sua conta podem ser liberadas.</small></p><button id="createButton">Criar sub-revenda</button><button type="button" id="cancelCreate" hidden>Cancelar</button></form></section>
<section class="panel" id="adjust" hidden><h2>Movimentar créditos</h2><form id="form">
<label for="group">Revenda</label><select id="group" required></select>
<label for="kind">Operação</label><select id="kind"><option value="transfer">Passar créditos</option><option value="collect">Recolher créditos</option></select>
<label for="qty">Quantidade</label><input id="qty" type="number" min="1" max="1000000000" step="1" required>
<label for="reason">Justificativa</label><input id="reason" minlength="3" maxlength="250" required>
<button id="submit">Confirmar movimentação</button></form></section>
<section class="panel" id="license" hidden><p><a href="/admin/monthly">Ativação mensal (30 dias, sem créditos anuais)</a></p><h2>Ativação / renovação anual</h2><p>1 crédito por TV. A validade ativa será prorrogada por 365 dias.</p><label for="device">Cliente atribuído</label><select id="device"></select><button id="activate">Ativar / renovar com 1 crédito</button></section>
<section class="panel" id="entryPanel"><h2>Extrato recente</h2><div id="entries"></div></section>
</main><script>
const $=id=>document.getElementById(id);
let role='', pending=null, licensePending=null, ownGroup=null,networkData=[];
const networkOnly=location.pathname==='/admin/resellers';
if(networkOnly){$('pageTitle').textContent='Sub-revendas';$('pageIntro').textContent='Gerencie sua rede, modalidades, clientes e créditos.';$('create').hidden=true;$('cancelCreate').hidden=false;$('walletPanel').hidden=true;$('entryPanel').hidden=true}
$('newReseller').onclick=()=>{$('create').hidden=false;$('newName').focus();$('create').scrollIntoView({block:'start'})};
$('cancelCreate').onclick=()=>{$('create').reset();$('create').hidden=true};
const msg=s=>$('status').textContent=s;
async function api(path,body){
 const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json();
 if(!response.ok){let error=new Error(data.error||'Falha na operação');error.definite=response.status>=400&&response.status<500;throw error}
 return data;
}
function node(tag,value,cls){const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e}
async function load(){
 const data=await api('/api/admin/credits');
 const modes=$('newMode'),priorMode=modes.value,annual=role==='admin'||data.annual_enabled,monthly=role==='admin'||data.monthly_enabled;
 modes.replaceChildren();for(const [v,l,allowed] of [['none','Sem modalidade — aguardar autorização',true],['annual','Somente anual',annual],['monthly','Somente mensal',monthly],['both','Anual e mensal',annual&&monthly]]){if(allowed){const o=node('option',l);o.value=v;modes.append(o)}}
 if(Array.from(modes.options).some(o=>o.value===priorMode))modes.value=priorMode;
 $('wallets').replaceChildren();$('entries').replaceChildren();
 if(!data.wallets.length)$('wallets').append(node('p','Nenhuma carteira disponível.'));
 const selected=$('group').value;$('group').replaceChildren();
 for(const w of data.wallets){
  const card=node('div','','wallet');
  card.append(node('strong',w.name),node('div',w.balance.toLocaleString('pt-BR')+' créditos','balance'),node('small',w.enabled?'Ativa':'Suspensa'));
  if(w.provider_identity)card.append(node('small','Provedor: '+(w.provider_identity.alias||'nome a definir')+' · Código: '+w.provider_identity.code));
  $('wallets').append(card);
 }
 ownGroup=role==='reseller'?data.wallets[0]?.group_id:null;
 $('network').hidden=false;$('tree').replaceChildren();
 networkData=data.network;renderNetwork();
 for(const w of data.network){if(role==='admin'||w.parent_id===ownGroup){const opt=node('option',w.name+' ('+w.balance+' créditos)');opt.value=w.group_id;$('group').append(opt)}}
 $('legacyGroups').hidden=role!=='admin';
 if(selected)$('group').value=selected;
 if(!$('group').value&&$('group').options.length)$('group').selectedIndex=0;
 $('adjust').hidden=networkOnly||!$('group').options.length;
 $('principal').hidden=networkOnly||role!=='admin';
 if(role==='admin'){
  $('rootBalance').textContent='∞ Créditos ilimitados';
  $('rootHistory').replaceChildren();
  for(const x of data.root_history.slice(0,10))$('rootHistory').append(node('div',(x.kind==='fund'?'Recarga':x.kind==='transfer'?'Transferência':'Recolhimento')+' · '+x.reason+' · '+Math.abs(x.delta)+' créditos','entry'));
  $('group').required=$('kind').value!=='fund';$('group').disabled=$('kind').value==='fund';
 }else{
  ownGroup=data.wallets[0]?.group_id;
  const devices=await api('/api/admin/devices');
  $('device').replaceChildren();
  for(const d of devices.filter(d=>!d.archived&&!d.blocked)){
   const opt=node('option',(d.name||d.mac)+' · '+d.mac);opt.value=d.code;$('device').append(opt);
  }
  const requested=new URLSearchParams(location.search).get('code');
  if(requested&&Array.from($('device').options).some(o=>o.value===requested))$('device').value=requested;
  $('license').hidden=networkOnly||!data.annual_enabled;$('activate').disabled=!data.annual_enabled||!$('device').value;
 }
 if(!data.entries.length)$('entries').append(node('p','Nenhuma movimentação registrada.'));
 for(const e of data.entries){
  const row=node('div','','entry');
  row.append(node('strong',(e.delta>0?'+':'')+e.delta+' créditos',e.delta>0?'positive':'negative'),
   node('div',e.name+' · Saldo após operação: '+e.balance_after),
   node('div',e.reason),node('small',new Date(e.created_at*1000).toLocaleString('pt-BR')));
  $('entries').append(row);
 }
}
function renderNetwork(){
 const names=new Map(networkData.map(w=>[w.group_id,w.name])),children=new Map();
 for(const w of networkData){const key=w.parent_id; if(!children.has(key))children.set(key,[]);children.get(key).push(w)}
 const cmp=(a,b)=>a.name.localeCompare(b.name,'pt-BR'),active=w=>w.annual_active+w.monthly_active+w.other_active,sort=$('sortNetwork').value;
 const ordered=[],seen=new Set(),stack=(children.get(ownGroup)||[]).slice().sort(cmp).reverse().map(w=>[w,0]);
 while(stack.length){const [w,depth]=stack.pop();if(seen.has(w.group_id))continue;seen.add(w.group_id);ordered.push([w,depth]);for(const x of (children.get(w.group_id)||[]).slice().sort(cmp).reverse())stack.push([x,depth+1])}
 for(const w of networkData)if(!seen.has(w.group_id))ordered.push([w,0]);
 if(sort==='name'||sort==='active')ordered.sort((a,b)=>sort==='active'?active(b[0])-active(a[0])||cmp(a[0],b[0]):cmp(a[0],b[0]));
 const q=$('searchNetwork').value.trim().toLowerCase(),visible=ordered.filter(([w])=>(sort!=='direct'||w.parent_id===ownGroup)&&(!q||[w.name,w.email,w.phone,w.provider_identity?.alias,w.provider_identity?.code].join(' ').toLowerCase().includes(q)));
 $('tree').replaceChildren();$('networkCount').textContent=visible.length+' de '+networkData.length+' revendas';
 for(const [w,depth] of visible){
  const row=node('article','','resellerCard'+(w.enabled?'':' suspended'));if(sort==='tree'&&depth){row.classList.add('treeIndent');row.style.marginLeft=Math.min(depth,4)*8+'px'}
  row.append(node('h3',w.name),node('div',w.email),node('small','Sub-revenda de '+(w.parent_id===ownGroup&&ownGroup!==null?'você':names.get(w.parent_id)||'WhoVision')),node('p',w.enabled?'● Conta ativa':'● Suspensa',w.enabled?'statusActive':'statusSuspended'),node('div','Modalidades: '+(w.annual_enabled&&w.monthly_enabled?'Anual e mensal':w.annual_enabled?'Anual':w.monthly_enabled?'Mensal':'Nenhuma')));
  if(w.provider_identity)row.append(node('div','Provedor: '+(w.provider_identity.alias||'nome a definir')+' · Código: '+w.provider_identity.code));
  const stats=node('div','','resellerStats');for(const [label,val] of [['Anuais ativos',w.annual_active],['Mensais ativos',w.monthly_active],['Total ativo',active(w)],['Créditos anuais',w.balance]]){const m=node('div','');m.append(node('strong',String(val)),node('small',label));stats.append(m)}row.append(stats);
  if(w.other_active)row.append(node('small',w.other_active+' ativos sem plano definido'));
  row.append(node('p',w.total_clients+' TVs cadastradas · '+(children.get(w.group_id)||[]).length+' sub-revendas diretas'));
  const actions=node('div','','resellerActions'),url='/admin/reseller?group_id='+encodeURIComponent(w.group_id);
  const link=node('a','Abrir revenda');link.href=url;actions.append(link);
  if(role==='admin'&&w.enabled){const enter=node('button','Entrar');enter.type='button';enter.style.width='auto';enter.style.margin='0';enter.onclick=async()=>{if(!confirm('Entrar como '+w.name+'? Você atuará com as permissões desta revenda.'))return;enter.disabled=true;try{await api('/api/admin/delegation/start',{group_id:w.group_id});location.replace('/admin')}catch(e){msg(e.message);enter.disabled=false}};actions.append(enter)}
  if((children.get(w.group_id)||[]).length){const tree=node('a','Ver árvore');tree.href=url+'&tab=Sub-revendas';actions.append(tree)}
  const more=node('details','');more.append(node('summary','Mais opções'));for(const [label,tab] of [['Clientes','Clientes'],['Financeiro','Financeiro'],['Provedor e DNS','Provedor e DNS'],['Histórico','Histórico'],['Editar dados','Dados']]){const a=node('a',label);a.href=url+'&tab='+encodeURIComponent(tab);more.append(a)}actions.append(more);row.append(actions);$('tree').append(row);
 }
 if(!visible.length)$('tree').append(node('p','Nenhuma revenda encontrada.'));
}
$('searchForm').onsubmit=e=>{e.preventDefault();renderNetwork()};
$('searchNetwork').oninput=renderNetwork;$('sortNetwork').onchange=renderNetwork;
$('create').addEventListener('submit',async e=>{
 e.preventDefault();$('createButton').disabled=true;
 try{
  const created=await api('/api/admin/subresellers',{name:$('newName').value,email:$('newEmail').value,password:$('newPassword').value,annual:['annual','both'].includes($('newMode').value),monthly:['monthly','both'].includes($('newMode').value)});
  $('create').reset();if(networkOnly)$('create').hidden=true;try{await load()}catch(e){}msg('Sub-revenda criada com saldo inicial zero.'+(created.provider_identity?' Código individual: '+created.provider_identity.code:''));
 }catch(e){msg(e.message+' · Se o resultado for incerto, confira a rede antes de repetir.')}
 finally{$('newPassword').value='';$('createButton').disabled=false}
});
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
$('activate').addEventListener('click',async()=>{
 if(!licensePending){
  if(!$('device').value||!confirm('Consumir 1 crédito anual para '+$('device').selectedOptions[0].textContent+'?'))return;
  licensePending={action:'annual',group_id:ownGroup,code:$('device').value,reason:'Ativação ou renovação anual',request_id:requestId()};
 }
 $('activate').disabled=true;$('device').disabled=true;
 try{
  const r=await api('/api/admin/credits',licensePending);licensePending=null;
  try{await load()}catch(e){}
  msg('Licença registrada. Validade: '+new Date(r.expires*1000).toLocaleDateString('pt-BR'));
 }catch(e){if(e.definite)licensePending=null;msg(e.definite?e.message:'Resultado incerto. Use Tentar novamente para repetir sem nova cobrança.')}
 finally{$('device').disabled=!!licensePending;$('activate').disabled=!licensePending&&!$('device').value;$('activate').textContent=licensePending?'Tentar novamente':'Ativar / renovar com 1 crédito'}
});
$('form').addEventListener('submit',async event=>{
 event.preventDefault();
 if(!pending){
  const action=$('kind').value,group_id=action==='fund'?0:Number($('group').value),quantity=Number($('qty').value),reason=$('reason').value.trim();
  const target=action==='fund'?'saldo principal':$('group').selectedOptions[0]?.textContent;
  if(!target||!confirm('Confirmar '+$('kind').selectedOptions[0].textContent+': '+quantity+' créditos · '+target+'?'))return;
  pending={action,group_id,quantity,reason,request_id:requestId()};
 }
 $('submit').disabled=true;
 for(const id of ['group','kind','qty','reason'])$(id).disabled=true;
 try{
  await api('/api/admin/credits',pending);
  pending=null;$('qty').value='';$('reason').value='';
  try{await load();msg('Movimentação registrada com sucesso.')}catch(e){msg('Movimentação registrada. Atualize a página para consultar o saldo.')}
 }catch(e){if(e.definite){pending=null;msg(e.message)}else msg('Não foi possível confirmar o resultado. Use Tentar novamente para repetir a mesma operação sem duplicá-la.')}
 finally{
  $('submit').disabled=false;$('submit').textContent=pending?'Tentar novamente':'Confirmar movimentação';
  for(const id of ['group','kind','qty','reason'])$(id).disabled=!!pending;
  $('group').disabled=!!pending||$('kind').value==='fund';
 }
});
(async()=>{try{const account=await api('/api/admin/account');role=account.role;await load()}catch(e){msg('Não foi possível carregar os créditos. Entre novamente no painel.')}})();
</script></body></html>'''

DETAIL_HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Sub-revenda</title>
<style>
:root{color-scheme:dark;--bg:#0b0a0f;--panel:#15131b;--line:#2b2735;--accent:#b879ff;--muted:#a5a0ae}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f2fa;font:16px system-ui}main{max-width:1000px;margin:auto;padding:16px}a{color:var(--accent)}h1{font-size:26px;margin:8px 0}h2{font-size:18px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin:14px 0;overflow-wrap:anywhere}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:12px}.metric{padding:10px;border:1px solid var(--line);border-radius:10px}.value{font-size:24px;font-weight:700;color:var(--accent)}small{color:var(--muted)}.tabs,.actions{display:flex;gap:8px;flex-wrap:wrap}.tabs button{flex:1 0 auto}.tabs button[aria-selected=true]{border-color:var(--accent);color:var(--accent)}button,input,select{font:inherit;color:inherit;border:1px solid var(--line);border-radius:8px;padding:11px;background:#201b2a}button{cursor:pointer}button.primary{background:#7540ba;border:0}button:disabled{opacity:.5}input,select{width:100%;margin:4px 0 12px}label{display:block}.entry{padding:12px 0;border-top:1px solid var(--line)}.good{color:#44d69c}.bad{color:#ff687c}dialog{background:var(--panel);color:inherit;border:1px solid var(--line);border-radius:14px;width:min(440px,95vw)}dialog::backdrop{background:#000a}[hidden]{display:none!important}#status{min-height:24px}
</style></head><body><main><a href="/admin/resellers">← Sub-revendas</a><div id="status" role="status" aria-live="polite"></div><div id="content" hidden>
<section class="panel"><h1 id="name"></h1><div id="email"></div><p><small id="providerIdentity"></small></p><p><small id="parent"></small></p><p id="state"></p><div class="actions" id="actions" hidden><button class="primary" id="transfer">Passar créditos</button><button id="collect">Recolher</button><button id="delegate" hidden>Entrar como a revenda</button></div><div class="grid" id="metrics"></div></section>
<nav class="tabs" aria-label="Seções" id="tabs"></nav>
<section class="panel" id="body"></section></div>
<dialog id="movement"><form id="move"><h2 id="moveTitle"></h2><p id="available"></p><label for="qty">Quantidade</label><input id="qty" type="number" min="1" max="1000000000" step="1" required><label for="reason">Justificativa</label><input id="reason" required minlength="3" maxlength="250"><div class="actions"><button class="primary" id="moveSubmit">Confirmar</button><button type="button" id="closeMove">Fechar</button></div><p id="moveStatus" role="status"></p></form></dialog>
</main><script>
const $=id=>document.getElementById(id),group=Number(new URLSearchParams(location.search).get('group_id'));
let data,tab=new URLSearchParams(location.search).get('tab')||'Resumo',mode,pending=null,busy=false;if(!['Resumo','Clientes','Financeiro','Sub-revendas','Provedor e DNS','Histórico','Dados'].includes(tab))tab='Resumo';
function node(tag,value,cls){const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e}
function append(parent,...items){parent.append(...items)}
function msg(s){$('status').textContent=s}
async function api(path,body){const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok){const e=new Error(d.error||'Falha');e.definite=r.status>=400&&r.status<500;throw e}return d}
function date(n){return n?new Date(n*1000).toLocaleString('pt-BR'):'Não informado'}
function line(parent,label,value){const row=node('div','','entry');row.append(node('small',label),node('div',String(value)));parent.append(row)}
function entry(parent,title,subtitle){const row=node('div','','entry');row.append(node('strong',title),node('div',subtitle));parent.append(row)}
function btn(label,fn){const b=node('button',label);b.type='button';b.onclick=fn;return b}
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
function activity(){return [...data.history.map(x=>({t:x.action,at:x.created_at,actor:x.actor})),...data.entries.map(x=>({t:(x.delta>0?'+':'')+x.delta+' créditos · '+x.reason,at:x.created_at,actor:x.actor||''})),...(data.monthly_history||[]).map(x=>({t:(x.previous_expires<=x.created_at?'Ativação mensal':'Renovação mensal')+' · '+x.code,at:x.created_at,actor:x.actor}))].sort((a,b)=>b.at-a.at)}
async function load(){data=await api('/api/admin/reseller-detail?group_id='+group);$('content').hidden=false;$('name').textContent=data.name;$('email').textContent=data.email;$('providerIdentity').textContent=data.provider_identity?'Provedor '+(data.provider_identity.alias||'sem nome')+' · Código '+data.provider_identity.code+' · '+data.dns_count+' DNS':'Provedor indisponível';$('parent').textContent='Sub-revenda de '+data.parent_name;$('state').textContent=data.enabled?'● Ativa':'● Suspensa';$('state').className=data.enabled?'good':'bad';$('actions').hidden=!data.can_manage;$('delegate').hidden=!data.can_delegate;$('transfer').disabled=!data.enabled||(!data.unlimited&&!data.annual_enabled);
$('metrics').replaceChildren();for(const [label,value] of [['Mensais ativas',data.counts.monthly],['Anuais ativas',data.counts.annual],['Total de TVs ativas',data.counts.active],['Sem plano (ativas)',data.counts.active-data.counts.annual-data.counts.monthly],['Créditos anuais',data.balance],['Sub-revendas diretas',data.children.filter(x=>x.parent_id===group).length]]){const m=node('div','','metric');m.append(node('div',String(value),'value'),node('small',label));$('metrics').append(m)}render()}
$('delegate').onclick=async()=>{if(!confirm('Entrar como '+data.name+'? Você atuará com as permissões desta revenda.'))return;$('delegate').disabled=true;try{await api('/api/admin/delegation/start',{group_id:group});location.replace('/admin')}catch(e){msg(e.message);$('delegate').disabled=false}};
function render(){const tabs=['Resumo','Clientes','Financeiro','Sub-revendas','Provedor e DNS','Histórico','Dados'];$('tabs').replaceChildren();for(const t of tabs){const b=btn(t,()=>{tab=t;render()});b.setAttribute('aria-selected',String(t===tab));$('tabs').append(b)}const p=$('body');p.replaceChildren(node('h2',tab));if(tab==='Resumo'){line(p,'TVs cadastradas',data.counts.total);line(p,'TVs ativas',data.counts.active);line(p,'Anuais ativas',data.counts.annual);line(p,'Mensais ativas',data.counts.monthly);line(p,'Sem plano definido (ativas)',data.counts.active-data.counts.annual-data.counts.monthly);line(p,'Modalidades',data.annual_enabled&&data.monthly_enabled?'Anual e mensal':data.annual_enabled?'Anual':data.monthly_enabled?'Mensal':'Nenhuma');line(p,'Rede subordinada',data.children.length);line(p,'WhatsApp',data.phone||'Não informado');line(p,'Desde',date(data.created_at));if(data.can_manage){p.append(node('h2','Últimos acontecimentos'));const recent=activity().slice(0,8);for(const e of recent)entry(p,e.t,date(e.at)+(e.actor?' · '+e.actor:''));if(!recent.length)p.append(node('p','Sem acontecimentos registrados.'));p.append(btn('Ver histórico',()=>{tab='Histórico';render()}));p.append(btn('Editar dados',()=>{tab='Dados';render()}));p.append(node('h2','Dados para enviar'));const text='Olá, '+data.name+'! Seu acesso WhoVision está pronto.\\nPainel: '+location.origin+'/admin\\nE-mail: '+data.email+'\\nSenha: a que combinamos.'+(data.provider_identity?'\\nNome do provedor: '+(data.provider_identity.alias||'a definir')+'\\nCódigo do provedor: '+data.provider_identity.code:'')+'\\nCadastre os DNS autorizados em Provedor e DNS. Use apenas listas liberadas para seus clientes.';const pre=node('p',text);pre.style.whiteSpace='pre-line';p.append(pre,btn('Copiar mensagem',async()=>{try{await navigator.clipboard.writeText(text);msg('Mensagem copiada.')}catch(e){msg('Selecione e copie a mensagem manualmente.')}}));const phone=data.phone.replace(/\\D/g,'');if(phone){const a=node('a','Enviar pelo WhatsApp');a.href='https://wa.me/'+phone+'?text='+encodeURIComponent(text);a.target='_blank';a.rel='noopener noreferrer';p.append(document.createTextNode(' '),a)}}}
else if(tab==='Clientes'){if(!data.can_manage){p.append(node('p','Apenas o responsável direto ou administrador pode consultar detalhes.'));return}p.append(node('small','Até 200 clientes recentes desta revenda.'));const filter=node('select','');for(const [v,l] of [['all','Todos os planos'],['annual','Anuais'],['monthly','Mensais'],['unclassified','Sem plano definido']]){const o=node('option',l);o.value=v;filter.append(o)}const list=node('div','');function draw(){list.replaceChildren();const rows=data.clients.filter(d=>filter.value==='all'||d.category===filter.value);for(const d of rows)entry(list,d.name||d.code,d.code+' · '+(d.category==='annual'?'Anual':d.category==='monthly'?'Mensal':'Sem plano')+' · '+(d.archived?'Arquivado':d.blocked?'Bloqueado':d.expires>Date.now()/1000?'Ativo':d.expires?'Vencido':'Pendente')+' · '+date(d.expires));if(!rows.length)list.append(node('p','Nenhum cliente nesta modalidade.'))}filter.onchange=draw;p.append(filter,list);draw()}
else if(tab==='Financeiro'){line(p,'Saldo anual disponível',data.balance+' créditos');if(data.can_manage){const link=node('a','Consultar extrato mensal por competência');link.href='/admin/finance?scope='+group;p.append(link)} p.append(node('p','1 crédito = 1 TV por 365 dias. Atualizar ou trocar lista não gasta créditos.'));if(data.can_manage){for(const e of data.entries)entry(p,(e.delta>0?'+':'')+e.delta+' créditos · '+e.reason,date(e.created_at)+' · saldo '+e.balance_after)}else p.append(node('p','Extrato restrito ao responsável direto.'))}
else if(tab==='Sub-revendas'){const names=new Map(data.children.map(x=>[x.group_id,x.name]));for(const child of data.children){const a=node('a',child.name+' · '+child.balance+' créditos');a.href='/admin/reseller?group_id='+child.group_id;const row=node('div','','entry');row.append(a,node('div','Sub de '+(names.get(child.parent_id)||data.name)));p.append(row)}if(!data.children.length)p.append(node('p','Nenhuma sub-revenda.'))}
else if(tab==='Provedor e DNS'){if(!data.unlimited){p.append(node('p','A configuração individual é exclusiva da própria revenda ou do administrador geral.'));return}const a=node('a','Gerenciar provedor e DNS');a.href='/admin/reseller-provider?group_id='+group;p.append(a)}
else if(tab==='Histórico'){if(!data.can_manage){p.append(node('p','Histórico restrito ao responsável direto.'));return}const events=activity();for(const e of events)entry(p,e.t,date(e.at)+(e.actor?' · '+e.actor:''));if(!events.length)p.append(node('p','Sem movimentações registradas.'))}
else if(tab==='Dados'){line(p,'E-mail',data.email);if(data.can_grant_annual||data.can_grant_monthly){p.append(node('h2','Modalidades comerciais'));const plan=node('select','');const oldAnnual=!!data.annual_enabled,oldMonthly=!!data.monthly_enabled;for(const [v,l,a,m] of [['none','Nenhuma',false,false],['annual','Somente anual',true,false],['monthly','Somente mensal',false,true],['both','Anual e mensal',true,true]]){if((a!==oldAnnual&&!data.can_grant_annual)||(m!==oldMonthly&&!data.can_grant_monthly))continue;let o=node('option',l);o.value=v;plan.append(o)}plan.id='commercialMode';plan.value=oldAnnual?(oldMonthly?'both':'annual'):(oldMonthly?'monthly':'none');const savePlan=btn('Salvar modalidades',async()=>{if(busy||!confirm('Alterar as modalidades comerciais desta revenda?'))return;busy=true;savePlan.disabled=true;try{await api('/api/admin/reseller-modalities',{group_id:group,annual:['annual','both'].includes(plan.value),monthly:['monthly','both'].includes(plan.value)});await load();msg('Modalidades salvas.')}catch(e){msg(e.message)}finally{busy=false;savePlan.disabled=false}});p.append(plan,savePlan,node('small','A alteração não cancela licenças já ativas nem apaga créditos.'))}if(!data.can_manage)return;const name=node('input','');name.value=data.name;name.maxLength=80;const phone=node('input','');phone.value=data.phone;phone.maxLength=60;const pass=node('input','');pass.type='password';pass.autocomplete='new-password';pass.minLength=12;pass.maxLength=256;const edit=btn('Salvar dados',()=>manage({action:'edit',name:name.value,phone:phone.value},edit));const reset=btn('Redefinir senha',()=>{if(pass.value.length<12){msg('Senha deve ter no mínimo 12 caracteres.');return}if(confirm('Redefinir a senha e invalidar sessões?')){const value=pass.value;pass.value='';manage({action:'reset',password:value},reset)}});const toggle=btn(data.enabled?'Suspender conta':'Reativar conta',()=>{if(confirm('Confirmar alteração do acesso?'))manage({action:data.enabled?'disable':'enable'},toggle)});for(const [label,input] of [['Nome',name],['WhatsApp com código do país',phone],['Nova senha',pass]]){const l=node('label',label);l.append(input);p.append(l);if(input===phone)p.append(edit)}p.append(reset,document.createElement('br'),document.createElement('br'),toggle)}}
async function manage(payload,button){if(busy)return;busy=true;button.disabled=true;try{await api('/api/admin/reseller-detail',{group_id:group,...payload});try{await load();msg('Alteração registrada.')}catch(e){msg('Alteração registrada. Recarregue a página.')}}catch(e){msg(e.message)}finally{busy=false;button.disabled=false}}
function openMove(kind){if(pending)return;mode=kind;$('moveTitle').textContent=kind==='transfer'?'Passar créditos':'Recolher créditos';$('available').textContent='Saldo disponível: '+(kind==='collect'?data.balance:data.unlimited?'ilimitado':data.source_balance);$('qty').value='';$('reason').value='';$('moveStatus').textContent='';$('movement').showModal()}
$('transfer').onclick=()=>openMove('transfer');$('collect').onclick=()=>openMove('collect');$('closeMove').onclick=()=>{if(!pending&&!busy)$('movement').close()};$('movement').addEventListener('cancel',e=>{if(pending||busy)e.preventDefault()});
$('move').onsubmit=async e=>{e.preventDefault();if(busy)return;if(!pending){const quantity=Number($('qty').value);if(!Number.isSafeInteger(quantity)||quantity<1)return;pending={action:mode,group_id:group,quantity,reason:$('reason').value.trim(),request_id:requestId()}}busy=true;$('moveSubmit').disabled=true;$('qty').disabled=true;$('reason').disabled=true;try{await api('/api/admin/credits',pending);pending=null;$('movement').close();try{await load();msg('Movimentação registrada.')}catch(e){msg('Movimentação registrada. Recarregue a página.')}}catch(e){if(e.definite)pending=null;$('moveStatus').textContent=e.definite?e.message:'Resultado incerto. Repita a mesma operação para evitar duplicidade.'}finally{busy=false;$('moveSubmit').disabled=false;$('qty').disabled=!!pending;$('reason').disabled=!!pending;$('moveSubmit').textContent=pending?'Tentar novamente':'Confirmar'}};
load().catch(e=>msg(e.message));
</script></body></html>'''

PROVIDER_HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Provedor e DNS</title><style>
:root{color-scheme:dark;--bg:#0b0a0f;--panel:#15131b;--line:#2b2735;--accent:#b879ff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f2fa;font:16px system-ui}main{max-width:850px;margin:auto;padding:16px}a{color:var(--accent)}section{padding:16px;background:var(--panel);border:1px solid var(--line);border-radius:14px;margin:12px 0}h1{font-size:26px}h2{font-size:18px}label{display:block}input,button{font:inherit;border:1px solid var(--line);background:#201b2a;color:inherit;border-radius:8px;padding:11px}input{width:100%;margin:4px 0 12px}button{cursor:pointer}button.primary{background:#7540ba}button:disabled{opacity:.5}.row{padding:12px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}.actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.good{color:#44d69c}.bad{color:#ff687c}small{color:#a5a0ae}[hidden]{display:none!important}
</style></head><body><main><a href="/admin">← Voltar ao painel</a><h1>Provedor e DNS individual</h1><p><small>Configuração isolada desta revenda. Nesta etapa, cadastrar DNS não modifica listas, licenças ou o provedor global.</small></p><p id="status" role="status"></p><div id="content" hidden><section><h2>Como o cliente entra na TV</h2><p>Nome atual: <strong id="currentAlias"></strong></p><p>Código: <strong id="providerCode"></strong></p><p><small id="aliases"></small></p><form id="aliasForm"><label for="alias">Trocar nome do provedor</label><input id="alias" maxlength="20" minlength="3" pattern="[a-zA-Z0-9]{3,20}" required><p><small>Até três nomes exclusivos, incluindo os anteriores. Sem espaços, acentos ou somente números.</small></p><button class="primary">Salvar nome</button></form><form id="codeForm" hidden><label for="code">Novo código (administrador)</label><input id="code" maxlength="6" pattern="[1-9][0-9]{5}" inputmode="numeric" required><button>Alterar código</button></form></section>
<section><h2>Servidores cadastrados</h2><div id="rows"></div><p><small>O teste verifica credenciais Xtream autorizadas sem alterar a lista ou a licença. Em HTTP, as credenciais trafegam sem criptografia; prefira HTTPS.</small></p></section>
<section id="testPanel" hidden><h2>Testar conexão</h2><p id="testTarget"></p><form id="testForm"><label for="testUser">Usuário de teste</label><input id="testUser" required maxlength="256" autocomplete="off"><label for="testPassword">Senha de teste</label><input id="testPassword" type="password" required maxlength="256" autocomplete="off"><button id="testSubmit" class="primary">Testar credenciais</button> <button id="testCancel" type="button">Cancelar</button></form><p id="testStatus" role="status" aria-live="polite"></p></section><section><h2 id="formTitle">Adicionar DNS</h2><form id="dnsForm"><label for="url">Endereço HTTP(S)</label><input id="url" type="url" maxlength="512" required placeholder="https://servidor.example"><label for="label">Identificação (opcional)</label><input id="label" maxlength="80"><button class="primary" id="save">Adicionar DNS</button> <button type="button" id="cancel" hidden>Cancelar edição</button></form></section></div></main>
<script>
const $=id=>document.getElementById(id),group=Number(new URLSearchParams(location.search).get('group_id'));
let data,editing=null,busy=false,testId=null,testBusy=false;
function node(tag,text,cls){const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el}
function btn(label,fn){const b=node('button',label);b.type='button';b.onclick=fn;return b}
function msg(s){$('status').textContent=s}
async function api(body){const r=await fetch('/api/admin/reseller-provider'+(body?'':'?group_id='+group),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({group_id:group,...body})}:{});const d=await r.json();if(!r.ok)throw Error(d.error||'Falha');return d}
function clearEdit(){editing=null;$('dnsForm').reset();$('formTitle').textContent='Adicionar DNS';$('save').textContent='Adicionar DNS';$('cancel').hidden=true}
function render(){ $('content').hidden=false;$('alias').value=data.alias;$('currentAlias').textContent=data.alias||'Não definido';$('providerCode').textContent=data.code;$('aliases').textContent='Nomes reservados: '+(data.aliases.join(', ')||'nenhum')+' ('+data.aliases.length+'/3)';$('codeForm').hidden=!data.can_change_code;$('code').value=data.code;$('rows').replaceChildren();if(!data.servers.length)$('rows').append(node('p','Nenhum DNS cadastrado.'));for(const [i,r] of data.servers.entries()){const row=node('div','','row');row.append(node('strong',r.label||'Servidor '+(i+1)),node('div',r.url),node('small',r.enabled?'● Habilitado':'● Desabilitado',r.enabled?'good':'bad'));const a=node('div','','actions');const up=btn('↑',()=>save({action:'move',id:r.id,direction:'up'}));up.disabled=i===0;const down=btn('↓',()=>save({action:'move',id:r.id,direction:'down'}));down.disabled=i===data.servers.length-1;a.append(up,down,btn('Editar',()=>{editing=r.id;$('url').value=r.url;$('label').value=r.label;$('formTitle').textContent='Editar DNS';$('save').textContent='Salvar DNS';$('cancel').hidden=false;$('url').focus()}),btn('Testar',()=>{if(testBusy)return;testId=r.id;$('testPanel').hidden=false;$('testTarget').textContent=r.url;$('testForm').reset();$('testStatus').textContent='';$('testUser').focus()}),btn(r.enabled?'Desabilitar':'Habilitar',()=>save({action:'toggle',id:r.id})),btn('Remover',()=>{if(confirm('Remover somente esta configuração DNS?'))save({action:'remove',id:r.id})}));row.append(a);$('rows').append(row)}}
async function save(body){if(busy)return false;busy=true;try{data=await api(body);render();msg('Configuração salva.');return true}catch(e){msg(e.message);return false}finally{busy=false}}
$('aliasForm').onsubmit=e=>{e.preventDefault();save({action:'alias',alias:$('alias').value})};
$('codeForm').onsubmit=e=>{e.preventDefault();if(confirm('Alterar o código numérico? Os nomes reservados continuarão válidos.'))save({action:'code',code:$('code').value})};
$('dnsForm').onsubmit=async e=>{e.preventDefault();if(await save({action:editing===null?'add':'edit',id:editing,url:$('url').value,label:$('label').value}))clearEdit()};
$('cancel').onclick=clearEdit;
$('testCancel').onclick=()=>{if(testBusy)return;$('testForm').reset();$('testPanel').hidden=true;testId=null;$('testStatus').textContent=''};
$('testForm').onsubmit=async e=>{e.preventDefault();if(testBusy||testId===null)return;testBusy=true;$('testSubmit').disabled=true;$('testCancel').disabled=true;$('testStatus').textContent='Verificando conexão...';const payload={group_id:group,id:testId,username:$('testUser').value,password:$('testPassword').value};$('testPassword').value='';try{const r=await fetch('/api/admin/provider-test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}),j=await r.json();if(!r.ok)throw Error(j.error||'Falha no teste');$('testStatus').className=j.accepted?'good':'bad';$('testStatus').textContent=j.message+' · '+j.elapsed_ms+' ms'}catch(e){$('testStatus').className='bad';$('testStatus').textContent=e.message}finally{testBusy=false;$('testSubmit').disabled=false;$('testCancel').disabled=false}};
api().then(d=>{data=d;render()}).catch(e=>msg(e.message));
</script></body></html>'''

MONTHLY_HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Plano mensal</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0b0a0f;color:#f6f2fa;font:16px system-ui}main{max-width:850px;margin:auto;padding:16px}a{color:#b879ff}section{padding:16px;background:#15131b;border:1px solid #2b2735;border-radius:14px;margin:12px 0}h1{font-size:26px}h2{font-size:18px}label{display:block}select,input,button{font:inherit;border:1px solid #2b2735;background:#201b2a;color:inherit;border-radius:8px;padding:11px;max-width:100%}select,input{width:100%;margin:6px 0 12px}button{cursor:pointer}button.primary{background:#7540ba;width:100%}button:disabled{opacity:.5}.entry{padding:12px 0;border-top:1px solid #2b2735;overflow-wrap:anywhere}small{color:#a5a0ae}[hidden]{display:none!important}
</style></head><body><main><a href="/admin">← Voltar ao painel</a><h1>Ativação mensal</h1><p><a href="/admin/finance">Consultar extrato por competência</a></p><p>30 dias por operação. Não utiliza créditos anuais. A validade restante será preservada.</p><p id="status" role="status"></p><section id="license" hidden><h2>Ativar ou renovar cliente</h2><form id="form"><label for="device">Cliente / TV</label><select id="device" required></select><label for="name">Nome do cliente</label><input id="name" maxlength="100" required><button class="primary" id="activate">Confirmar 30 dias</button></form></section><section id="permissions" hidden><h2>Permissão mensal das revendas</h2><div id="accounts"></div></section><section><h2>Histórico mensal</h2><p id="total"></p><div id="history"></div></section></main><script>
const $=id=>document.getElementById(id);let pending=null,devices=[],busy=false;
function node(tag,t){const e=document.createElement(tag);e.textContent=t;return e}
function msg(t){$('status').textContent=t}
function date(t){return new Date(t*1000).toLocaleDateString('pt-BR')}
async function api(path,body){let r=await fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),j=await r.json();if(!r.ok){let e=Error(j.error||'Falha');e.definite=r.status>=400&&r.status<500;throw e}return j}
function fillName(){$('name').value=devices.find(d=>d.code===$('device').value)?.name||''}
async function load(){const data=await api('/api/admin/monthly');$('license').hidden=!data.enabled;if(!data.enabled)msg('Plano mensal não liberado para esta revenda.');
devices=(await api('/api/admin/devices')).filter(d=>!d.archived&&!d.blocked);let selected=$('device').value||new URLSearchParams(location.search).get('code');$('device').replaceChildren();for(const d of devices){let o=node('option',(d.name||d.mac)+' · '+d.mac);o.value=d.code;$('device').append(o)}if(devices.some(d=>d.code===selected))$('device').value=selected;fillName();$('activate').disabled=!devices.length;
$('permissions').hidden=!data.accounts;$('accounts').replaceChildren();for(const a of data.accounts||[]){let row=node('div','');row.className='entry';row.append(node('p',a.name+' · '+(a.enabled?'Mensal liberado':'Mensal não liberado')));let b=node('button',a.enabled?'Revogar mensal':'Liberar mensal');b.onclick=async()=>{if(busy||!confirm('Alterar permissão mensal desta revenda?'))return;busy=true;b.disabled=true;try{await api('/api/admin/monthly',{action:'permission',group_id:a.group_id,enabled:!a.enabled});await load();msg('Permissão atualizada.')}catch(e){msg(e.message)}finally{busy=false;b.disabled=false}};row.append(b);$('accounts').append(row)}
$('total').textContent=data.total+' operações mensais registradas';$('history').replaceChildren();for(const h of data.history){let r=node('div','');r.className='entry';r.append(node('strong',h.code+' · '+h.reseller),node('p','+30 dias · Nova validade: '+date(h.expires)),node('small',new Date(h.created_at*1000).toLocaleString('pt-BR')));$('history').append(r)}}
$('device').onchange=fillName;
$('form').onsubmit=async e=>{e.preventDefault();if(busy)return;if(!pending){if(!confirm('Acrescentar 30 dias sem consumir créditos anuais?'))return;pending={action:'activate',code:$('device').value,name:$('name').value,request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}}busy=true;$('activate').disabled=true;$('device').disabled=true;$('name').disabled=true;try{let r=await api('/api/admin/monthly',pending);pending=null;try{await load()}catch(_){}msg('Licença mensal registrada. Validade: '+date(r.expires))}catch(e){if(e.definite)pending=null;msg(e.definite?e.message:'Resultado incerto. Tente novamente sem duplicar a ativação.')}finally{busy=false;$('device').disabled=!!pending;$('name').disabled=!!pending;$('activate').disabled=!devices.length;$('activate').textContent=pending?'Tentar novamente':'Confirmar 30 dias'}};
load().catch(e=>msg(e.message));
</script></body></html>'''

FINANCE_HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Financeiro</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0b0a0f;color:#f6f2fa;font:16px system-ui}main{max-width:1000px;margin:auto;padding:16px}a{color:#b879ff}section{padding:16px;background:#15131b;border:1px solid #2b2735;border-radius:14px;margin:12px 0}h1{font-size:26px;margin-bottom:6px}h2{font-size:18px}label{display:block}input,select,button{font:inherit;border:1px solid #393047;background:#201b2a;color:inherit;border-radius:8px;padding:10px;max-width:100%}input,select{width:100%;margin:4px 0 12px}button{cursor:pointer}button:disabled{opacity:.5;cursor:default}.primary{background:#7540ba}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.metric{background:#211b2c;padding:12px;border-radius:9px;min-width:0}.metric strong{display:block;font-size:25px;color:#c5a2ff}.entry{padding:12px 0;border-top:1px solid #2b2735;overflow-wrap:anywhere}.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:space-between}small{color:#b3aabb}.muted{color:#b3aabb}[hidden]{display:none!important}
@media(min-width:720px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}}
</style></head><body><main><a href="/admin">← Voltar ao painel</a><h1>Financeiro</h1><p class="muted">Extrato mensal de licenças. Créditos anuais e operações mensais são independentes.</p><p><a href="/admin/credits">Extrato de créditos anuais</a> · <a href="/admin/monthly">Ativação mensal</a></p>
<section><form id="filter"><label for="period">Competência (horário de Brasília)</label><input id="period" type="month" required min="2000-01" max="2099-12"><label for="scope">Revenda</label><select id="scope" required></select><button class="primary" id="apply">Consultar extrato</button></form><p role="status" id="status"></p></section>
<div id="results" hidden><section><h2>Operações na competência</h2><div class="grid" id="totals"></div><p class="muted">Ativação / reativação: sem validade vigente no momento da operação. Renovação antecipada: licença ainda vigente. Cada operação registra 30 dias. Não representa valor pago ou faturado.</p></section>
<section><h2>Ativos agora (independente da competência)</h2><div class="grid" id="active"></div></section>
<section><h2>Resumo por revenda</h2><div id="groups"></div></section>
<section><h2>Movimentações registradas</h2><div id="history"></div><div class="row"><button id="prev">Anterior</button><small id="page"></small><button id="next">Próxima</button></div></section></div></main><script>
const $=id=>document.getElementById(id);let data=null,busy=false;
const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
const date=t=>new Date(t*1000).toLocaleString('pt-BR',{timeZone:'America/Bahia'});
function metrics(id,items){const target=$(id);target.replaceChildren();for(const [label,value] of items){const m=node('div','');m.className='metric';m.append(node('small',label),node('strong',Number(value).toLocaleString('pt-BR')));target.append(m)}}
function render(d){data=d;$('period').value=d.period;$('scope').replaceChildren();for(const s of d.choices){const o=node('option',s.label);o.value=s.value;$('scope').append(o)}$('scope').value=d.scope;
metrics('totals',[['Operações mensais',d.totals.operations],['TVs distintas',d.totals.devices],['Ativações / reativações',d.totals.activations],['Renovações antecipadas',d.totals.renewals]]);
metrics('active',[['Anuais ativos',d.active.annual],['Mensais ativos',d.active.monthly],['Sem plano definido',d.active.total-d.active.annual-d.active.monthly],['Total ativo',d.active.total]]);
$('groups').replaceChildren();for(const g of d.groups){const e=node('div','');e.className='entry';e.append(node('strong',g.name),node('p',g.operations+' operações · '+g.devices+' TVs'),node('small',g.activations+' ativações / reativações · '+g.renewals+' renovações antecipadas'));$('groups').append(e)}if(!d.groups.length)$('groups').append(node('p','Nenhuma operação nesta competência.'));
$('history').replaceChildren();for(const h of d.history){const e=node('div','');e.className='entry';e.append(node('strong',h.reseller+' · '+h.code),node('p',(h.kind==='activation'?'Ativação / reativação':'Renovação antecipada')+' · +30 dias'),node('small',date(h.created_at)+' · Validade: '+date(h.expires)));$('history').append(e)}if(!d.history.length)$('history').append(node('p','Nenhuma movimentação registrada.'));
$('page').textContent='Página '+d.page+' de '+d.pages;$('prev').disabled=d.page<=1;$('next').disabled=d.page>=d.pages;$('results').hidden=false}
async function load(period,scope,page){if(busy)return;busy=true;$('apply').disabled=true;$('prev').disabled=true;$('next').disabled=true;$('status').textContent='Consultando...';$('results').hidden=true;try{const q=new URLSearchParams({page:String(page||1)});if(period)q.set('period',period);if(scope)q.set('scope',scope);const r=await fetch('/api/admin/monthly-report?'+q,{cache:'no-store'}),d=await r.json();if(!r.ok)throw Error(d.error||'Falha na consulta');render(d);$('status').textContent='Extrato atualizado.'}catch(e){$('status').textContent=e.message+' · Refaça a consulta.'}finally{busy=false;$('apply').disabled=false}}
$('filter').onsubmit=e=>{e.preventDefault();load($('period').value,$('scope').value,1)};
$('prev').onclick=()=>{if(data&&data.page>1)load(data.period,data.scope,data.page-1)};
$('next').onclick=()=>{if(data&&data.page<data.pages)load(data.period,data.scope,data.page+1)};
const q=new URLSearchParams(location.search);load(q.get('period'),q.get('scope'),1);
</script></body></html>'''
