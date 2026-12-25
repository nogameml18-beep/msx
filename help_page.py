"""Conteúdo compartilhado da tela pública e interna “Ajudas e Links”.

A mesma fonte alimenta a página pública ``/ajuda`` e a tela interna do
painel, para os tutoriais não divergirem. Só entram rotas já existentes do
WhoVision; nenhum link ou função é inventado aqui.
"""
from html import escape
import re
import unicodedata


HELP_CSS = r"""
.wvHelp{--help-bg:#0b0d15;--help-panel:#151824;--help-panel2:#1a1e2e;--help-line:#343a4f;
--help-muted:#bcc1d4;--help-ink:#f7f5ff;--help-violet:#c6acff;--help-strong:#7447cc;
color:var(--help-ink);font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
.wvHelp *{box-sizing:border-box}
.wvHelpHero{display:grid;gap:10px;margin:0 0 22px}
.wvHelpKicker{color:var(--help-violet);font-size:.72rem;font-weight:800;letter-spacing:.16em;text-transform:uppercase}
.wvHelpHero h1{margin:0;font-size:clamp(2rem,5vw,3.4rem);line-height:1.02;letter-spacing:-.045em}
.wvHelpHero p{margin:0;max-width:680px;color:var(--help-muted);font-size:1.02rem;line-height:1.6}
.wvHelpQuick{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:22px 0}
.wvHelpQuick a{display:grid;gap:5px;min-height:104px;padding:18px;border:1px solid #4a3d68;border-radius:20px;
background:linear-gradient(145deg,#241b3d,#151824 72%);color:var(--help-ink);text-decoration:none;
box-shadow:0 14px 36px #05070d33;transition:transform .18s ease,border-color .18s ease,background .18s ease}
.wvHelpQuick a:hover{transform:translateY(-2px);border-color:#9276cc;background:linear-gradient(145deg,#2d2150,#171b29 72%)}
.wvHelpQuick strong{font-size:1.02rem;letter-spacing:-.01em}
.wvHelpQuick span{color:var(--help-muted);font-size:.9rem;line-height:1.45}
.wvHelpQuick b{color:var(--help-violet);font-size:.82rem}
.wvHelpTools{display:grid;gap:12px;margin:26px 0 16px}
.wvHelpSearch{display:grid;gap:7px;font-weight:700}
.wvHelpSearch input{width:100%;min-height:52px;padding:12px 16px;border:1px solid var(--help-line);border-radius:16px;
background:#0e111c;color:var(--help-ink);font:inherit;box-shadow:inset 0 1px 0 #ffffff0d}
.wvHelpSearch input::placeholder{color:#9aa1b7}
.wvHelpFilters{display:flex;gap:8px;flex-wrap:wrap}
.wvHelpFilters button{min-height:44px;padding:8px 15px;border:1px solid var(--help-line);border-radius:999px;
background:#171b29;color:var(--help-muted);font:inherit;font-weight:750;cursor:pointer}
.wvHelpFilters button[aria-pressed="true"]{background:var(--help-strong);border-color:#a67ae9;color:#fff}
.wvHelpGrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
.wvHelpCard{overflow:hidden;border:1px solid var(--help-line);border-radius:20px;
background:linear-gradient(155deg,var(--help-panel2),var(--help-panel) 68%);box-shadow:0 12px 32px #05070d2e}
.wvHelpCard summary{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:13px;align-items:center;
min-height:92px;padding:17px 18px;cursor:pointer;list-style:none}
.wvHelpCard summary::-webkit-details-marker{display:none}
.wvHelpIcon{display:grid;place-items:center;width:44px;height:44px;border:1px solid #5d477d;border-radius:14px;
background:#2a2142;color:#e2cfff;font-size:1.15rem;font-weight:850}
.wvHelpCardTitle{display:grid;gap:3px;min-width:0}
.wvHelpCardTitle strong{font-size:1.02rem;line-height:1.3;letter-spacing:-.01em}
.wvHelpCardTitle span{color:var(--help-muted);font-size:.9rem;line-height:1.45}
.wvHelpChevron{color:var(--help-violet);font-size:1.35rem;line-height:1;transition:transform .18s ease}
.wvHelpCard[open] .wvHelpChevron{transform:rotate(45deg)}
.wvHelpBody{padding:0 20px 20px 75px;color:#e8e6f2;line-height:1.62}
.wvHelpBody ol{margin:0;padding-left:1.25rem;display:grid;gap:8px}
.wvHelpBody p{margin:12px 0 0;color:var(--help-muted)}
.wvHelpLinks{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}
.wvHelpLinks a{display:inline-flex;align-items:center;min-height:42px;padding:8px 13px;border:1px solid #5d477d;
border-radius:999px;background:#241b3d;color:#eadfff;text-decoration:none;font-weight:750;font-size:.9rem}
.wvHelpEmpty{grid-column:1/-1;padding:28px;border:1px dashed #4a4066;border-radius:20px;text-align:center;color:var(--help-muted)}
.wvHelp :focus-visible{outline:3px solid #e3c6ff;outline-offset:3px}
@media(max-width:820px){.wvHelpQuick{grid-template-columns:minmax(0,1fr)}.wvHelpQuick a{min-height:0}.wvHelpGrid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.wvHelpHero h1{font-size:2.15rem}.wvHelpCard summary{grid-template-columns:40px minmax(0,1fr) auto;padding:15px;min-height:84px}
.wvHelpIcon{width:40px;height:40px;border-radius:12px}.wvHelpBody{padding:0 17px 18px}.wvHelpFilters button{flex:1 1 auto}}
@media(prefers-reduced-motion:reduce){.wvHelpQuick a,.wvHelpChevron{transition:none}.wvHelpQuick a:hover{transform:none}}
"""


HELP_SCRIPT = r"""
(function(){
 function norm(value){return String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
 function bindHelp(scope){var base=scope||document;if(!base||typeof base.querySelectorAll!=='function')return;
 base.querySelectorAll('[data-wv-help]').forEach(function(root){
  if(root.dataset.bound)return;root.dataset.bound='1';
  var search=root.querySelector('[data-help-search]');
  var cards=Array.from(root.querySelectorAll('[data-help-card]'));
  var filters=Array.from(root.querySelectorAll('[data-help-filter]'));
  var empty=root.querySelector('[data-help-empty]');
  var category='all';
  function apply(){
   var query=norm(search&&search.value).trim(),visible=0;
   cards.forEach(function(card){
    var show=(category==='all'||card.dataset.category===category)&&(!query||norm(card.dataset.search+' '+card.textContent).includes(query));
    card.hidden=!show;if(show)visible++;
   });
   if(empty)empty.hidden=visible!==0;
  }
  var initialQuery='',initialTutorial='';
  try{var params=new URLSearchParams(window.location.search);initialQuery=params.get('busca')||params.get('q')||'';initialTutorial=params.get('tutorial')||''}catch(e){}
  if(search&&initialQuery)search.value=initialQuery;
  if(search)search.addEventListener('input',apply);
  filters.forEach(function(button){button.addEventListener('click',function(){
   category=button.dataset.helpFilter;
   filters.forEach(function(item){item.setAttribute('aria-pressed',String(item===button))});
   apply();
  })});
  root.querySelectorAll('[data-help-back]').forEach(function(link){
   link.addEventListener('click',function(event){
    if(window.history.length>1){event.preventDefault();window.history.back()}
   });
  });
  apply();
  if(initialTutorial){var target=cards.find(function(card){return card.dataset.helpId===initialTutorial});if(target){target.open=true;target.scrollIntoView({block:'center'})}}else if(initialQuery){var first=cards.find(function(card){return !card.hidden});if(first)first.open=true}
 });
 }
 window.wvBindHelp=bindHelp;
 bindHelp(document);
})();
"""


def _slug(value):
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")


def _card(category, icon, title, summary, steps, links=(), note=""):
    items = "".join(f"<li>{escape(step)}</li>" for step in steps)
    link_html = ""
    if links:
        link_html = '<div class="wvHelpLinks">' + "".join(
            f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'
            for label, url in links
        ) + "</div>"
    note_html = f"<p>{escape(note)}</p>" if note else ""
    search = escape(f"{category} {title} {summary}", quote=True)
    return (
        f'<details class="wvHelpCard" data-help-card data-help-id="{_slug(title)}" data-category="{escape(category, quote=True)}" '
        f'data-search="{search}"><summary><span class="wvHelpIcon" aria-hidden="true">{escape(icon)}</span>'
        f'<span class="wvHelpCardTitle"><strong>{escape(title)}</strong><span>{escape(summary)}</span></span>'
        '<span class="wvHelpChevron" aria-hidden="true">+</span></summary>'
        f'<div class="wvHelpBody"><ol>{items}</ol>{note_html}{link_html}</div></details>'
    )


def help_fragment(panel_base="", app_base="https://tv.whovision.online"):
    """Fragmento reutilizável; ``panel_base`` vazio gera links relativos."""
    panel = panel_base.rstrip("/")
    app = app_base.rstrip("/")
    cards = "".join((
        _card("comecar", "1", "Primeiros passos no painel", "Entre e encontre o essencial.",
              ("Abra o painel e entre com seu usuário ou e-mail e senha.",
               "Use Início para ver clientes, créditos e monitoramento.",
               "Use Ativar para liberar ou renovar um acesso mensal de 30 dias."),
              (("Entrar no painel", panel + "/admin"),)),
        _card("comecar", "▶", "Entrar no aplicativo", "Código do provedor, usuário e senha.",
              ("Abra o aplicativo WhoVision no aparelho.",
               "Informe o código do provedor da revenda.",
               "Digite o usuário e a senha enviados para o cliente e confirme."),
              (("Abrir o aplicativo", app + "/tv"), ("Baixar Android", app + "/download")),
              "O cliente não precisa digitar a DNS: ela é resolvida pelo código do provedor."),
        _card("comecar", "TV", "Media Station X", "Endereço curto para a TV.",
              ("Abra o Media Station X na TV.",
               "No Start Parameter, digite tv.whovision.online.",
               "Mantenha o HTTPS ativado e confirme sem adicionar /msx/start.json."),
              (("Abrir o aplicativo", app + "/tv"),)),
        _card("painel", "◎", "Clientes e sub-dispositivos", "Até 4 aparelhos extras por cliente.",
              ("Abra Clientes e toque no cliente desejado.",
               "Confira validade, listas, login e aparelhos vinculados na ficha.",
               "Em Sub-dispositivos e perfis, renomeie, bloqueie ou remova um aparelho quando necessário."),
              (("Abrir clientes", panel + "/admin?view=clients"),),
              "Sub-dispositivos não consomem crédito extra; as telas simultâneas do provedor continuam valendo."),
        _card("painel", "◆", "Master, Revenda e créditos", "Hierarquia simples, plano só mensal.",
              ("Administrador gerencia Masters; Master gerencia suas Revendas; abaixo, todos aparecem como Revenda.",
               "Em Revendas, confira créditos mensais e pré-pago mensal.",
               "Cada ativação ou renovação corresponde a 30 dias."),
              (("Abrir revendas", panel + "/admin/resellers"),)),
        _card("painel", "⌘", "DNS e código do provedor", "A DNS fica ligada à revenda.",
              ("Abra Configurações no painel.",
               "Cadastre a DNS do servidor e mantenha ativa a que deve responder.",
               "Passe ao cliente somente o código do provedor, usuário e senha."),
              (("Abrir configurações", panel + "/admin/settings"),),
              "Com mais de uma DNS ativa da mesma revenda, o WhoVision pode tentar a próxima se a principal estiver indisponível."),
        _card("painel", "≣", "Listas e importação", "Catálogo, capas e guia vêm da lista.",
              ("Na ficha do cliente, abra Listas e adicione a lista M3U/Xtream.",
               "Aguarde a sincronização terminar antes de testar no aparelho.",
               "Se falhar, leia a etapa e a causa mostradas antes de reimportar."),
              (("Abrir clientes", panel + "/admin?view=clients"),),
              "Capas, metadados e EPG são puxados da lista cadastrada; o WhoVision não inventa programação."),
        _card("painel", "●", "Monitoramento", "Quem está online e o que assiste.",
              ("Abra o Início do painel.",
               "Veja o card Monitoramento no final da página.",
               "Confira cliente, conteúdo, estado e tempo de reprodução."),
              (("Abrir o painel", panel + "/admin"),)),
        _card("aplicativo", "↔", "Login tradicional e login novo", "O mesmo cliente em qualquer aparelho.",
              ("Tradicional: use o usuário e a senha gerados pelo servidor da DNS.",
               "Login novo: use o usuário e a senha próprios definidos na ficha do cliente.",
               "Em aparelho novo, o acesso válido vira sub-dispositivo automaticamente."),
              (("Abrir o aplicativo", app + "/tv"),),
              "No modo “Somente login novo”, o login tradicional é recusado."),
        _card("aplicativo", "▣", "Android, Android TV e Fire TV", "Instalação e primeiro acesso.",
              ("Baixe o aplicativo somente pela página oficial de download.",
               "Instale e abra o WhoVision.",
               "Entre com código do provedor, usuário e senha."),
              (("Baixar Android", app + "/download"), ("Abrir no navegador", app + "/tv"))),
        _card("aplicativo", "☺", "Perfis", "Até 4 perfis por cliente.",
              ("Depois de entrar, escolha quem vai assistir.",
               "Crie ou edite perfis dentro do limite de quatro.",
               "Favoritos e progresso ficam separados por perfil.")),
        _card("problemas", "?", "Login não entra", "Confira código, senha e validade.",
              ("Confirme se o código do provedor é o da revenda certa.",
               "Digite novamente usuário e senha, sem espaços extras.",
               "No painel, confira se o cliente está ativo, dentro da validade e sem bloqueio."),
              (("Abrir clientes", panel + "/admin?view=clients"),)),
        _card("problemas", "!", "Lista não importa", "Use a causa mostrada no painel.",
              ("Abra a ficha do cliente e veja a etapa da sincronização.",
               "Confira se a lista está ativa no provedor e se usuário/senha continuam válidos.",
               "Corrija a origem antes de reimportar; repetir sem mudar nada pode repetir o erro.")),
        _card("problemas", "▧", "Capas ou EPG não aparecem", "A fonte é a própria lista.",
              ("Aguarde a importação terminar e reabra o aplicativo.",
               "Confira se a lista fornece capas e fonte de EPG.",
               "Se a lista não trouxer o dado, o WhoVision mostra o estado vazio em vez de inventar conteúdo.")),
        _card("problemas", "↻", "MSX não abre", "Confira o endereço da TV.",
              ("Use somente tv.whovision.online no Start Parameter.",
               "Mantenha HTTPS ativado, sem https://, barra final ou /msx/start.json.",
               "Feche o Media Station X, abra novamente e teste a conexão da TV.")),
        _card("seguranca", "⬢", "Proteja o acesso", "Não exponha credenciais.",
              ("Nunca envie captura com usuário, senha ou MAC visíveis.",
               "Digite a senha do painel somente no domínio oficial.",
               "Se uma senha aparecer em foto ou vídeo, troque-a no provedor e atualize o cadastro.")),
    ))
    filters = "".join(
        f'<button type="button" data-help-filter="{value}" aria-pressed="{"true" if value == "all" else "false"}">{label}</button>'
        for value, label in (
            ("all", "Tudo"), ("comecar", "Começar"), ("painel", "Painel"),
            ("aplicativo", "Aplicativo"), ("problemas", "Problemas"),
            ("seguranca", "Segurança"),
        )
    )
    return (
        '<div class="wvHelp" data-wv-help>'
        '<div class="wvHelpHero"><span class="wvHelpKicker">WhoVision</span>'
        '<h1>Ajudas e Links</h1><p>Tutoriais curtos do painel e do aplicativo, sem rodeio.</p></div>'
        '<div class="wvHelpQuick">'
        f'<a href="{escape(panel + "/admin", quote=True)}"><b>PAINEL</b><strong>Entrar no painel</strong><span>Clientes, revendas, DNS e monitoramento.</span></a>'
        f'<a href="{escape(app + "/tv", quote=True)}"><b>APLICATIVO</b><strong>Abrir o aplicativo</strong><span>Android, TV, Fire TV e navegador.</span></a>'
        f'<a href="{escape(app + "/download", quote=True)}"><b>DOWNLOAD</b><strong>Baixar para Android</strong><span>Somente pela página oficial.</span></a>'
        '</div>'
        '<div class="wvHelpTools"><label class="wvHelpSearch">Buscar na ajuda'
        '<input type="search" data-help-search placeholder="Ex.: DNS, login novo, MSX, capas" autocomplete="off"></label>'
        f'<div class="wvHelpFilters" aria-label="Categorias da ajuda">{filters}</div></div>'
        f'<div class="wvHelpGrid">{cards}'
        '<p class="wvHelpEmpty" data-help-empty hidden>Nenhum tutorial encontrado. Tente outra palavra.</p>'
        '</div></div>'
    )


def help_html(panel_host, app_host, surface=None):
    """Página pública completa, compartilhada pelos dois domínios oficiais."""
    panel = "https://" + panel_host
    app = "https://" + app_host
    back_href = "/admin" if surface == "panel" else "/"
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<title>Ajudas e Links | WhoVision</title>'
        '<meta name="description" content="Tutoriais e links oficiais do painel e do aplicativo WhoVision.">'
        '<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;color:#f7f5ff;'
        'background:radial-gradient(900px 520px at 85% -10%,#3b1470 0,transparent 60%),'
        'radial-gradient(720px 460px at 0 0,#1b0f3a 0,transparent 55%),#07080b;'
        'font:16px/1.6 Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}'
        '.wrap{width:min(1120px,100%);margin:0 auto;padding:22px clamp(16px,4vw,42px) 56px}'
        'header{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:8px 0 34px}'
        '.brand{font-size:1.65rem;font-weight:900;letter-spacing:-.045em;color:#fff;text-decoration:none}.brand b{color:#c6acff}'
        '.headActions{display:flex;gap:9px;align-items:center;flex-wrap:wrap}'
        '.headBtn{display:inline-flex;align-items:center;justify-content:center;min-height:46px;padding:10px 17px;'
        'border:1px solid #454b60;border-radius:999px;background:#171b29;color:#f7f5ff;text-decoration:none;font-weight:800}'
        '.headBtn.primary{background:linear-gradient(105deg,#6d28d9,#c026d3);border-color:transparent;color:#fff}'
        '.helpBtn{width:46px;padding:0;font-size:1.25rem;background:#2a2142;border-color:#7252b5}'
        'footer{margin-top:42px;padding-top:20px;border-top:1px solid #2c3040;color:#bcc1d4;font-size:.9rem}'
        'a:focus-visible{outline:3px solid #e3c6ff;outline-offset:3px}'
        '@media(max-width:560px){header{align-items:flex-start}.headActions{width:100%}.headBtn{flex:1;white-space:nowrap;padding-inline:12px}.headBtn.primary{flex:1.35}.helpBtn{flex:0 0 46px;padding:0}}'
        + HELP_CSS +
        '</style></head><body><div class="wrap">'
        '<header><a class="brand" href="/">Who<b>Vision</b></a><nav class="headActions" aria-label="Atalhos">'
        f'<a class="headBtn" href="{escape(back_href, quote=True)}" data-help-back>Voltar</a>'
        '<a class="headBtn helpBtn" href="/ajuda" aria-label="Ajudas e Links" aria-current="page" title="Ajudas e Links">?</a>'
        f'<a class="headBtn primary" href="{escape(panel + "/admin", quote=True)}">Entrar no painel</a>'
        '</nav></header><main>'
        + help_fragment(panel, app) +
        '</main><footer>WhoVision · Ajudas e Links oficiais</footer></div>'
        '<script>' + HELP_SCRIPT + '</script></body></html>'
    )
