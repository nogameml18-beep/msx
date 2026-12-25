"""Páginas públicas legais e de ativação do WhoVision.

Textos próprios, escritos a partir do funcionamento real do sistema:
o WhoVision é um tocador/organizador da lista configurada pelo usuário,
não vende nem fornece listas ou conteúdo, e a ativação da TV usa o MAC
virtual + código de vínculo de 8 dígitos que a própria tela exibe.
Nenhum contato fictício é publicado: denúncias de direitos autorais são
recebidas por formulário e lidas somente pelo Administrador no painel.
"""
from html import escape

import brand_assets

UPDATED = "24 de dezembro de 2026"

CSS = r"""
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;min-height:100vh;color:#f7f5ff;
background:radial-gradient(900px 520px at 88% -8%,#3b1470 0,transparent 58%),
radial-gradient(760px 480px at -8% 18%,#21103f 0,transparent 55%),#050507;
font:16px/1.65 Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
.wrap{width:min(920px,100%);margin:0 auto;
padding:0 max(clamp(18px,4.5vw,42px),env(safe-area-inset-left)) 52px
max(clamp(18px,4.5vw,42px),env(safe-area-inset-right))}
header{position:sticky;top:0;z-index:20;display:flex;align-items:center;
justify-content:space-between;gap:12px;padding:12px 2px;
border-bottom:1px solid #ffffff14;background:#050507e8;backdrop-filter:blur(16px)}
.brand{display:inline-flex;align-items:center;gap:10px;font-size:1.5rem;
font-weight:900;letter-spacing:-.05em;color:#fff;text-decoration:none;white-space:nowrap}
.brand b{color:#c6acff}.brandMark{width:40px;height:40px;flex:none;border-radius:10px}
.resellerBtn{display:inline-flex;align-items:center;justify-content:center;
min-height:38px;padding:6px 13px;border:1px solid #454b60;border-radius:999px;
background:#101018;color:#f7f5ff;text-decoration:none;font-size:.87rem;
font-weight:800;white-space:nowrap}
.back{display:inline-flex;align-items:center;gap:6px;margin:26px 0 0;
color:#c6acff;text-decoration:none;font-weight:750}
.eyebrow{color:#c6acff;font-size:.72rem;font-weight:850;letter-spacing:.17em;
text-transform:uppercase}
h1{margin:10px 0 8px;font-size:clamp(2rem,6vw,3.4rem);line-height:1.05;
letter-spacing:-.045em}
.updated{color:#aeb4c8;margin:0 0 28px}
.card{padding:clamp(20px,4vw,34px);border:1px solid #343442;border-radius:24px;
background:linear-gradient(155deg,#15151d,#0e0e13 72%);box-shadow:0 18px 44px #0008}
.card h2{margin:30px 0 8px;font-size:1.28rem;letter-spacing:-.02em}
.card h2:first-child{margin-top:0}
.card p,.card li{color:#c9ccda}.card p{margin:8px 0}
.card ul{margin:8px 0;padding-left:22px}.card li{margin:5px 0}
.card a{color:#c6acff}
.notice{margin:0 0 22px;padding:clamp(18px,3.5vw,26px);border:1px solid #343442;
border-left:4px solid #a855f7;border-radius:20px;
background:linear-gradient(150deg,#15151d,#0e0e13 72%)}
.notice h2{margin:6px 0 8px;font-size:clamp(1.2rem,3.4vw,1.6rem);line-height:1.15}
.notice p{margin:6px 0;color:#c4c7d6}
.steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;
margin:22px 0}
.step{padding:20px;border:1px solid #343442;border-radius:20px;
background:linear-gradient(155deg,#15151d,#0e0e13 72%)}
.stepNum{display:grid;place-items:center;width:38px;height:38px;border-radius:50%;
background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff;font-weight:900;
margin-bottom:12px}
.step h2{margin:0 0 6px;font-size:1.05rem}.step p{margin:0;color:#c4c7d6}
form{display:grid;gap:16px}
.field{display:grid;gap:7px}
label{font-weight:780;color:#f2efff}
label small{display:block;color:#aeb4c8;font-weight:500;margin-top:2px}
input,textarea{width:100%;min-height:52px;padding:12px 14px;border:1px solid #454b60;
border-radius:14px;background:#101018;color:#f7f5ff;font:inherit}
textarea{min-height:120px;resize:vertical}
input:focus-visible,textarea:focus-visible,a:focus-visible,button:focus-visible{
outline:3px solid #e3c6ff;outline-offset:2px}
.check{display:flex;gap:12px;align-items:flex-start;color:#c9ccda}
.check input{width:22px;min-height:22px;height:22px;margin-top:3px;flex:none;
accent-color:#a855f7}
.primary{display:inline-flex;align-items:center;justify-content:center;
min-height:54px;padding:13px 24px;border:0;border-radius:15px;
background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff;font:inherit;
font-weight:900;cursor:pointer;box-shadow:0 16px 38px #7e22ce33}
.primary[disabled]{opacity:.65;cursor:wait}
.status{min-height:1.6em;margin:0;color:#c9ccda}
.status[data-error="true"]{color:#fda4af}
.status[data-ok="true"]{color:#86efac}
.hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
footer{margin-top:48px;padding-top:20px;border-top:1px solid #2c3040;
color:#aeb4c8;font-size:.92rem}
footer strong{color:#f2efff}
.footerLinks{display:flex;gap:9px;flex-wrap:wrap;margin:14px 0}
.footerLinks a{display:inline-flex;align-items:center;min-height:40px;
padding:7px 13px;border:1px solid #343442;border-radius:999px;color:#f2efff;
text-decoration:none;background:#101018}
@media(max-width:700px){.steps{grid-template-columns:minmax(0,1fr)}
.primary{width:100%}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""

SCRIPT = r"""
(function(){
 function bind(id,path,build,ok){
  var form=document.getElementById(id);if(!form)return;
  var status=form.querySelector('.status'),button=form.querySelector('button[type=submit]');
  form.addEventListener('submit',function(ev){
   ev.preventDefault();if(button.disabled)return;
   var data=build(form);if(!data)return;
   button.disabled=true;button.setAttribute('aria-busy','true');
   status.removeAttribute('data-error');status.removeAttribute('data-ok');
   status.textContent='Enviando…';
   fetch(path,{method:'POST',cache:'no-store',credentials:'same-origin',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
   .then(function(r){return r.json().catch(function(){return{}}).then(function(body){
     return{ok:r.ok,status:r.status,body:body}})})
   .then(function(r){
     if(r.ok){ok(form,r.body,status)}
     else{
       status.dataset.error='true';
       status.textContent=(r.body&&r.body.error)||'Não foi possível concluir. Confira os dados e tente novamente.';
       var pass=form.querySelector('input[type=password]');
       if(pass&&(r.status===401||r.status===403))pass.value='';
     }
   }).catch(function(){
     status.dataset.error='true';
     status.textContent='Sem conexão com o servidor. Confira a internet e tente novamente.';
   }).then(function(){button.disabled=false;button.removeAttribute('aria-busy')});
  });
 }
 function val(form,id){var n=form.querySelector('#'+id);return n?n.value.trim():''}
 bind('reportForm','/api/public/copyright-reports',function(form){
   return{name:val(form,'reportName'),contact:val(form,'reportContact'),
    rights_holder:val(form,'reportHolder'),source:val(form,'reportSource'),
    work:val(form,'reportWork'),process:val(form,'reportProcess'),
    description:val(form,'reportDescription'),
    declaration:form.querySelector('#reportDeclaration').checked,
    website:val(form,'reportWebsite')};
 },function(form,body,status){
   form.reset();status.dataset.ok='true';
   status.textContent='Denúncia recebida'+(body.protocol?' (protocolo '+body.protocol+')':'')+
    '. Ela será analisada pelo Administrador; se faltar alguma informação, entraremos em contato pelo e-mail informado.';
 });
 bind('activateForm','/api/public/activate-tv',function(form){
   return{mac:val(form,'activateMac'),pin:val(form,'activatePin'),
    provider:val(form,'activateProvider'),username:val(form,'activateUsername'),
    password:form.querySelector('#activatePassword').value};
 },function(form,body,status){
   form.querySelector('#activatePassword').value='';
   status.dataset.ok='true';
   status.textContent=body.message||'Vínculo enviado. Volte para a TV: ela recebe a ativação automaticamente.';
 });
 var mac=document.getElementById('activateMac');
 if(mac){mac.addEventListener('input',function(){
   var raw=mac.value.replace(/[^0-9a-fA-F]/g,'').slice(0,12).toUpperCase();
   mac.value=raw.replace(/(.{2})(?=.)/g,'$1:');
 })}
})();
"""


def _footer(host):
    return (
        '<footer><p><strong>WhoVision oficial</strong> · ' + escape(host) + '</p>'
        '<nav class="footerLinks" aria-label="Links oficiais">'
        '<a href="/privacidade">Privacidade</a>'
        '<a href="/termos">Termos de uso</a>'
        '<a href="/denuncias">Denúncias</a>'
        '<a href="/ativar">Ativar TV</a>'
        '</nav></footer>'
    )


def _shell(title, description, panel_host, app_host, surface, body,
           script=False, path="/"):
    host = panel_host if surface == "panel" else app_host
    panel_admin = "https://" + panel_host + "/admin"
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<title>{escape(title)} | WhoVision</title>'
        f'<meta name="description" content="{escape(description, quote=True)}">'
        + brand_assets.HEAD
        + brand_assets.social_head(
            host, title + " | WhoVision", description, "https://" + host + path)
        + '<style>' + CSS + '</style></head><body><div class="wrap">'
        '<header><a class="brand" href="/">' + brand_assets.mark_html()
        + '<span>Who<b>Vision</b></span></a>'
        f'<a class="resellerBtn" href="{escape(panel_admin, quote=True)}">Área de revenda</a>'
        '</header>'
        '<a class="back" href="/">← Voltar</a>'
        + body
        + _footer(host)
        + '</div>'
        + ('<script>' + SCRIPT + '</script>' if script else '')
        + '</body></html>'
    )


def _legal_head(eyebrow, title):
    return (
        f'<p class="eyebrow">{escape(eyebrow)}</p><h1>{escape(title)}</h1>'
        f'<p class="updated">Última atualização: {UPDATED}.</p>'
    )


def terms_html(panel_host, app_host, surface):
    body = _legal_head("Termos de uso", "Termos de uso") + """
<article class="card">
<h2>1. O que é o WhoVision</h2>
<p>O WhoVision é um tocador e organizador de mídia. Ele reproduz e organiza
a lista que o próprio usuário configura, obtida de um provedor autorizado.
O WhoVision não vende, não fornece, não hospeda, não distribui e não indica
listas, canais, filmes ou séries.</p>
<p>Ao usar o aplicativo, o site ou o painel, você concorda com estes termos.
Se não concordar, não utilize o serviço.</p>

<h2>2. Conta, ativação e plano</h2>
<ul>
<li>A ativação vincula um aparelho identificado pelo MAC exibido na tela,
com o código de vínculo mostrado pelo aplicativo, ou pelo código do
provedor com usuário e senha da lista.</li>
<li>Quando o painel oferece um login novo para o cliente, ele substitui a
digitação do usuário e da senha reais da lista, sem alterar os dados da
lista no provedor.</li>
<li>Cada cliente pode usar até 4 perfis no aplicativo e vincular até
4 sub-dispositivos à mesma conta, sem crédito adicional por sub-dispositivo,
respeitadas as telas contratadas com o provedor da lista.</li>
<li>O plano do WhoVision é mensal, de 30 dias por ativação ou renovação.
A validade vigente é a exibida no aplicativo e no painel.</li>
<li>Em /ativar, quem tem a própria lista pode testar grátis por 7 dias
corridos, uma vez por aparelho e por lista. Durante o teste o aparelho não
fica vinculado a nenhum painel (Administrador, Master ou Revenda), não
consome crédito e vale só no aparelho ativado, com até 4 perfis;
sub-dispositivos liberam após a ativação paga. O vínculo com um painel e a
cobrança do plano mensal só acontecem na ativação paga. Ao fim do teste o
acesso encerra sem cobrança automática; os dados do teste ficam guardados
por 30 dias para conversão e depois a lista e as credenciais são apagadas,
restando apenas um registro em hash para impedir novo teste abusivo.</li>
<li>Preços, formas de pagamento e condições comerciais são combinados com
quem vendeu o acesso. O site do WhoVision não vende listas nem conteúdo.</li>
</ul>

<h2>3. Uso permitido</h2>
<ul>
<li>Usar somente listas e conteúdo que você tem direito de acessar.</li>
<li>Manter suas credenciais em sigilo e não compartilhá-las além das telas
e aparelhos permitidos.</li>
<li>Usar o painel apenas para administrar os próprios clientes, quando
você for Administrador, Master ou Revenda autorizado.</li>
</ul>

<h2>4. Uso proibido</h2>
<ul>
<li>Configurar, oferecer ou revender listas ilegais ou conteúdo sem
autorização dos titulares de direitos.</li>
<li>Tentar burlar ativação, limites de telas, perfis, sub-dispositivos,
bloqueios ou medidas de segurança.</li>
<li>Atacar, sobrecarregar, sondar ou acessar sem autorização o serviço,
contas de terceiros ou dados de outros clientes.</li>
<li>Usar o WhoVision para fraude, spam ou qualquer atividade ilícita.</li>
</ul>
<p>O descumprimento pode levar à suspensão ou ao encerramento do acesso,
sem prejuízo das medidas legais cabíveis.</p>

<h2>5. Conteúdo e provedor da lista</h2>
<p>Canais, filmes, séries, capas, sinopses e programação vêm da lista
configurada pelo usuário e do provedor dela. O WhoVision não controla a
origem, a legalidade, a qualidade, a grade ou a disponibilidade desse
conteúdo. Problemas de lista, conta vencida no provedor, limite de telas
ou servidor fora do ar devem ser resolvidos com quem forneceu a lista.</p>
<p>Fontes sujeitas a ordem judicial de bloqueio poderão ser restringidas
conforme a lei.</p>

<h2>6. Disponibilidade</h2>
<p>Trabalhamos para manter o serviço estável, mas ele depende de internet,
aparelho compatível, provedor da lista e infraestrutura de terceiros.
Manutenções, atualizações e falhas externas podem interromper o acesso
temporariamente. Recursos podem evoluir, mudar de lugar ou ser
descontinuados, preservadas as regras do plano vigente.</p>

<h2>7. Direitos autorais e denúncias</h2>
<p>A marca, o software e a identidade visual do WhoVision pertencem aos
seus titulares. O conteúdo reproduzido pertence aos respectivos titulares
e é acessado pela lista do usuário.</p>
<p>Titulares de direitos ou representantes podem denunciar uma fonte pelo
<a href="/denuncias">formulário de Denúncias</a>, informando a fonte ou o
identificador, o titular e, quando houver, o processo ou a decisão
relacionada. Denúncias falsas ou abusivas podem gerar responsabilidade
para quem as enviar.</p>

<h2>8. Privacidade</h2>
<p>O tratamento de dados pessoais segue a
<a href="/privacidade">Política de Privacidade</a>.</p>

<h2>9. Contato</h2>
<p>Para suporte da sua conta, fale com quem vendeu o seu acesso. Revendas
falam com o Administrador pelo painel. Para direitos autorais, use o
<a href="/denuncias">formulário de Denúncias</a>.</p>

<h2>10. Alterações e lei aplicável</h2>
<p>Estes termos podem ser atualizados; a data no topo indica a versão
vigente. O uso continuado após a publicação significa concordância com a
nova versão. Aplica-se a legislação brasileira.</p>
</article>
"""
    return _shell("Termos de uso", "Termos de uso do WhoVision.",
                  panel_host, app_host, surface, body, path="/termos")


def privacy_html(panel_host, app_host, surface):
    body = _legal_head("Privacidade", "Política de Privacidade") + """
<article class="card">
<h2>1. Quem trata os dados</h2>
<p>Esta política explica quais dados o WhoVision trata para funcionar como
tocador e organizador da lista configurada pelo usuário, administrar
acessos no painel e proteger o serviço. O WhoVision não vende listas nem
conteúdo audiovisual.</p>

<h2>2. Dados que tratamos</h2>
<ul>
<li><strong>Aparelho e conta:</strong> MAC virtual ou nativo, código
interno do aparelho, nome do cliente ou do aparelho quando cadastrado,
plataforma e versão do aplicativo, última atividade, validade e bloqueio
do plano, revenda responsável e sub-dispositivos vinculados (MAC, nome,
plataforma, versão, perfil em uso e último acesso).</li>
<li><strong>Painel:</strong> nome, usuário de login, e-mail quando
informado, telefone ou WhatsApp quando cadastrado, nome da marca,
hierarquia (Administrador, Master ou Revenda), créditos, histórico de
operações e registros de auditoria das ações no painel.</li>
<li><strong>Cliente:</strong> nome, contato, WhatsApp e observações quando
a revenda ou o Administrador cadastra essas informações na ficha.</li>
<li><strong>Lista configurada:</strong> endereço do servidor (DNS), código
do provedor e usuário e senha da lista quando ela é configurada ou
importada, além do catálogo, capas e programação recebidos dessa lista.</li>
<li><strong>Uso do aplicativo:</strong> perfis (nome, avatar e tipo),
favoritos, continuar assistindo (posição e duração), configurações e,
para o Monitoramento do painel, o conteúdo em reprodução, categoria,
temporada e episódio quando houver, estado (assistindo, pausado ou
carregando), posição, duração, plataforma, versão e horário da última
atividade. Conteúdo adulto sinalizado é ocultado no Monitoramento.</li>
<li><strong>Denúncias:</strong> nome, contato, titular representado, fonte
ou identificador denunciado, obra, processo ou decisão quando informado
e a descrição enviada no formulário.</li>
<li><strong>Dados técnicos:</strong> endereço IP usado para segurança e
limite de tentativas, tipo de aparelho e navegador quando informados pelo
aplicativo, e registros técnicos mínimos de erro e segurança. Senhas e
tokens não são escritos nesses registros.</li>
</ul>

<h2>3. Como protegemos credenciais</h2>
<ul>
<li>As fontes de lista do catálogo e os trabalhos de importação são
selados com criptografia autenticada AES-GCM antes de serem gravados.</li>
<li>Senhas do painel e do login novo são guardadas somente como hash com
salt; o PIN parental também é guardado como hash.</li>
<li>Tokens de aparelho e de sub-dispositivo são guardados como hash.</li>
<li>A credencial real da lista não é exibida no aplicativo; quando existe
login novo, a resolução para a credencial real acontece só no servidor.</li>
<li>O acesso ao painel é separado por hierarquia: cada Master ou Revenda
vê somente a própria rede e os próprios clientes.</li>
</ul>
<p>Nenhum sistema é absolutamente seguro. Não envie capturas de tela com
usuário, senha ou MAC visíveis; se isso acontecer, troque a senha no
provedor da lista.</p>

<h2>4. Para que usamos os dados</h2>
<ul>
<li>Ativar aparelhos, validar o plano mensal e vincular sub-dispositivos.</li>
<li>Importar, organizar e reproduzir a lista configurada pelo usuário.</li>
<li>Sincronizar perfis, favoritos e continuar assistindo entre aparelhos.</li>
<li>Mostrar no painel, para quem administra a conta, clientes online e o
que estão assistindo.</li>
<li>Prevenir fraude e abuso, limitar tentativas, auditar ações do painel
e apurar denúncias.</li>
<li>Operar o teste grátis de 7 dias com a própria lista sem vínculo com
painel: guardamos apenas hashes do MAC e da identidade da lista para
impedir repetição abusiva, sem expor credenciais. Após 30 dias do fim do
teste sem conversão, a lista e as credenciais do teste são apagadas.</li>
<li>Cumprir obrigações legais e ordens de autoridades competentes.</li>
</ul>

<h2>5. Com quem compartilhamos</h2>
<ul>
<li><strong>Provedor da lista:</strong> recebe o usuário e a senha da lista
e os pedidos de catálogo, programação e reprodução, porque é ele quem
fornece o conteúdo configurado pelo usuário.</li>
<li><strong>Serviço de metadados:</strong> quando a lista não traz capa ou
sinopse, título e identificadores da obra podem ser consultados em serviço
de metadados (TMDB) apenas como complemento. A senha da lista não é
enviada a esse serviço.</li>
<li><strong>Quem administra sua conta:</strong> a revenda responsável e o
Administrador veem os dados necessários para suporte, ativação e
Monitoramento, dentro da hierarquia do painel.</li>
<li><strong>Infraestrutura:</strong> hospedagem e banco de dados que
operam o serviço.</li>
<li><strong>Autoridades e titulares de direitos:</strong> quando houver
obrigação legal, ordem competente ou necessidade de apurar uma denúncia,
compartilhamos somente o necessário.</li>
</ul>
<p>Não vendemos dados pessoais e não usamos cookies de publicidade no
site ou no painel.</p>

<h2>6. Cookies e armazenamento no aparelho</h2>
<p>O painel usa um cookie de sessão necessário para manter o login, com
proteções HttpOnly e SameSite e, em HTTPS, Secure. O aplicativo guarda no
aparelho o token da sessão, configurações e cache de catálogo e capas
para abrir mais rápido. Limpar os dados do aplicativo pode exigir entrar
novamente.</p>

<h2>7. Por quanto tempo guardamos</h2>
<ul>
<li>Dados da conta, do aparelho e da lista: enquanto o acesso existir e
for necessário para operar, dar suporte e cumprir obrigações.</li>
<li>Presença do Monitoramento: apagada após 7 dias sem atividade do
aparelho.</li>
<li>Vínculo temporário da ativação da TV: minutos, até a TV receber a
sessão ou o prazo expirar.</li>
<li>Denúncias, auditoria e histórico financeiro: pelo tempo necessário
para apuração, segurança, contabilidade e prazos legais.</li>
</ul>
<p>Excluir um cliente ou uma conta remove os dados operacionais ligados a
ele, mas registros de auditoria e financeiros podem ser mantidos quando a
lei ou a segurança exigirem.</p>

<h2>8. Seus direitos (LGPD)</h2>
<p>Você pode pedir confirmação do tratamento, acesso, correção,
anonimização, bloqueio ou exclusão de dados desnecessários, portabilidade
quando aplicável, informação sobre compartilhamentos e revogação de
consentimento quando o tratamento depender dele.</p>
<p>Para exercer esses direitos, fale com quem vendeu o seu acesso; a
revenda encaminha o pedido ao Administrador pelo painel. Podemos pedir
informações para confirmar sua identidade antes de atender.</p>

<h2>9. Crianças e adolescentes</h2>
<p>O serviço é destinado a adultos e responsáveis. Perfis infantis são
criados pelo titular da conta, que é responsável por supervisionar o uso
e por configurar o PIN parental quando quiser restringir conteúdo.</p>

<h2>10. Transferências e alterações</h2>
<p>O provedor da lista escolhido pelo usuário, o serviço de metadados e a
infraestrutura podem processar dados fora do Brasil, conforme o serviço
utilizado. Esta política pode ser atualizada; a data no topo indica a
versão vigente.</p>
</article>
"""
    return _shell("Política de Privacidade",
                  "Política de Privacidade do WhoVision.",
                  panel_host, app_host, surface, body, path="/privacidade")


def reports_html(panel_host, app_host, surface):
    body = _legal_head("Denúncias", "Denúncias de direitos autorais") + """
<div class="notice"><span class="eyebrow">Aviso importante</span>
<h2>O WhoVision é um tocador de mídia.</h2>
<p>Não vendemos, fornecemos nem indicamos listas, canais, filmes ou séries.
O aplicativo organiza e reproduz a lista configurada pelo próprio usuário.
Se uma fonte viola direitos autorais, envie os dados abaixo para análise do
Administrador.</p></div>
<article class="card">
<form id="reportForm" novalidate>
<div class="field"><label for="reportName">Seu nome</label>
<input id="reportName" name="name" maxlength="120" required autocomplete="name"></div>
<div class="field"><label for="reportContact">E-mail para contato
<small>Usado somente para tratar desta denúncia.</small></label>
<input id="reportContact" name="contact" type="email" maxlength="254" required autocomplete="email"></div>
<div class="field"><label for="reportHolder">Titular dos direitos
<small>Quem detém os direitos ou quem você representa.</small></label>
<input id="reportHolder" name="rights_holder" maxlength="160" required></div>
<div class="field"><label for="reportSource">Fonte ou identificador denunciado
<small>Endereço, nome da fonte ou identificador que permita localizar o material. Não envie senhas.</small></label>
<input id="reportSource" name="source" maxlength="500" required></div>
<div class="field"><label for="reportWork">Obra ou conteúdo afetado</label>
<input id="reportWork" name="work" maxlength="300" required></div>
<div class="field"><label for="reportProcess">Processo ou decisão (opcional)
<small>Número do processo ou referência da decisão, quando houver.</small></label>
<input id="reportProcess" name="process" maxlength="300"></div>
<div class="field"><label for="reportDescription">Descrição
<small>Explique onde o material aparece e por que ele viola os direitos informados.</small></label>
<textarea id="reportDescription" name="description" maxlength="4000" required></textarea></div>
<div class="hp" aria-hidden="true"><label for="reportWebsite">Site</label>
<input id="reportWebsite" name="website" tabindex="-1" autocomplete="off"></div>
<label class="check"><input id="reportDeclaration" type="checkbox" required>
<span>Declaro, de boa-fé, que sou o titular dos direitos ou estou autorizado
a agir em nome dele, e que as informações enviadas são verdadeiras.</span></label>
<p class="status" role="status" aria-live="polite"></p>
<button class="primary" type="submit">Enviar denúncia</button>
</form>
</article>
"""
    return _shell("Denúncias", "Denúncias de direitos autorais do WhoVision.",
                  panel_host, app_host, surface, body, script=True,
                  path="/denuncias")


def activate_html(panel_host, app_host, surface):
    body = _legal_head("Ativar TV", "Ativar sua TV") + """
<div class="notice"><span class="eyebrow">Aviso importante</span>
<h2>O WhoVision é um tocador de mídia.</h2>
<p>Não vendemos, fornecemos nem indicamos listas, canais, filmes ou séries.
Use os dados de acesso da sua lista, obtidos de um provedor autorizado.</p></div>
<div class="steps">
<article class="step"><span class="stepNum">1</span>
<h2>Abra na TV</h2>
<p>Abra o WhoVision na TV e veja o MAC e o código de vínculo de 8 dígitos
exibidos na tela de ativação.</p></article>
<article class="step"><span class="stepNum">2</span>
<h2>Informe os dados</h2>
<p>Digite aqui o MAC, o código de vínculo e o código do provedor com o
usuário e a senha da sua lista.</p></article>
<article class="step"><span class="stepNum">3</span>
<h2>Volte para a TV</h2>
<p>A TV recebe o vínculo automaticamente e prepara a sua lista. Mantenha a
TV ligada e conectada à internet.</p></article>
</div>
<article class="card">
<form id="activateForm" novalidate>
<div class="field"><label for="activateMac">MAC da TV
<small>Exatamente como aparece na tela da TV.</small></label>
<input id="activateMac" name="mac" maxlength="17" required
inputmode="text" autocomplete="off" spellcheck="false"
placeholder="02:00:00:00:00:00"></div>
<div class="field"><label for="activatePin">Código de vínculo
<small>Os 8 dígitos exibidos na TV. O código muda periodicamente; use o atual.</small></label>
<input id="activatePin" name="pin" maxlength="8" required
inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{8}"
placeholder="00000000"></div>
<div class="field"><label for="activateProvider">Código do provedor</label>
<input id="activateProvider" name="provider" maxlength="512" required
autocomplete="off" spellcheck="false" autocapitalize="off"></div>
<div class="field"><label for="activateUsername">Usuário</label>
<input id="activateUsername" name="username" maxlength="256" required
autocomplete="username" spellcheck="false" autocapitalize="off"></div>
<div class="field"><label for="activatePassword">Senha
<small>A senha é usada somente para validar o acesso e não fica exposta nesta página.</small></label>
<input id="activatePassword" name="password" type="password" maxlength="256" required
autocomplete="current-password"></div>
<p class="status" role="status" aria-live="polite"></p>
<button class="primary" type="submit">Ativar TV</button>
</form>
</article>
"""
    return _shell("Ativar TV", "Ative o WhoVision na sua TV.",
                  panel_host, app_host, surface, body, script=True,
                  path="/ativar-tv")


PAGES = {
    "/privacidade": privacy_html,
    "/termos": terms_html,
    "/denuncias": reports_html,
    "/ativar-tv": activate_html,
}
