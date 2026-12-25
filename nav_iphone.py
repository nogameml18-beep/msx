"""Navegação rápida e sem tela branca no iPhone (e mobile em geral).

Relato de Kauan (25/12): tocar num botão demora para abrir e arrastar
para o lado revela uma tela branca. O shell já tinha fundo escuro, mas
o overscroll lateral do iOS mostra o canvas padrão, o toque não tinha
feedback até o render síncrono terminar e capas/blur competiam com a
navegação na thread principal.

Só apresentação e agendamento: nenhuma rota, login, catálogo, EPG,
buffer ou player muda. Vale para o shell web (/tv) e para o classic
do MSX (paridade), com os efeitos pesados restritos a ponteiro grosso.
"""

MARKER = "wv-nav-iphone"

CSS = """
/* wv-nav-iphone: canvas sempre escuro, sem pan lateral da página. */
html{background:#07060c!important;color-scheme:dark}
body{background:#07060c;overscroll-behavior:none;overflow-x:clip;max-width:100%}
.stage,.main,#catalog,#content{background:#07060c;max-width:100%;min-width:0}
.rail,.continueRail,.channelRail,.liveScroll,.wvDayPrograms,.topNav,.wvRail{
 overscroll-behavior-x:contain;-webkit-overflow-scrolling:touch;
 scrollbar-width:none;background:transparent}
.rail::-webkit-scrollbar,.continueRail::-webkit-scrollbar,
.channelRail::-webkit-scrollbar,.liveScroll::-webkit-scrollbar{display:none}
@media (pointer:coarse){
 html,body{touch-action:pan-y pinch-zoom}
 button,a,[role="button"],.tile,.nav{
  touch-action:manipulation;-webkit-tap-highlight-color:transparent}
 .rail,.continueRail,.channelRail,.liveScroll,.wvDayPrograms,.wvRail{
  touch-action:pan-x pan-y}
 /* Feedback imediato no toque, antes de qualquer render. */
 button.wv-tap,.tile.wv-tap,.nav.wv-tap{
  transform:scale(.97);opacity:.82;transition:transform .08s,opacity .08s}
 .nav.wv-nav-pending{background:linear-gradient(115deg,#7424dc,#c43de6);
  color:#fff}
 /* Render progressivo: fora da tela não custa layout/pintura. */
 .tile,.wvCard{content-visibility:auto;contain-intrinsic-size:auto 220px}
 .section{content-visibility:auto;contain-intrinsic-size:auto 320px}
 /* Blur de vidro é o efeito mais caro no Safari iOS durante a rolagem. */
 .top,#topNav,#mobileNav,.wvSheet,.wvDialog,.dialog,header{
  -webkit-backdrop-filter:none!important;backdrop-filter:none!important}
 img{decoding:async}
}
@media (prefers-reduced-motion:reduce){
 button.wv-tap,.tile.wv-tap,.nav.wv-tap{transform:none;transition:none}
}
"""

SCRIPT = """
<script>
/* wv-nav-iphone */
(function(){
 if(window.__wvNavIphone)return;window.__wvNavIphone=true;
 function closest(el,sel){
  while(el&&el!==document){
   if(el.matches&&el.matches(sel))return el;
   el=el.parentNode;
  }
  return null;
 }
 /* Feedback no pointerdown: o dedo vê resposta antes do clique/render. */
 document.addEventListener('pointerdown',function(e){
  var nav=closest(e.target,'[data-nav]');
  var btn=nav||closest(e.target,'button,.tile,[role="button"]');
  if(!btn)return;
  btn.classList.add('wv-tap');
  setTimeout(function(){btn.classList.remove('wv-tap')},380);
  if(nav&&!nav.classList.contains('active')){
   var peers=document.querySelectorAll('[data-nav]');
   for(var i=0;i<peers.length;i++)
    peers[i].classList.toggle('wv-nav-pending',peers[i]===nav);
  }
 },true);
 /* Capas fora do caminho do clique: decode assíncrono e lazy fora do
    hero, aplicado em lotes por frame para não travar a navegação. */
 var queue=[],scheduled=false;
 function flush(){
  scheduled=false;
  var batch=queue.splice(0,60);
  for(var i=0;i<batch.length;i++){
   var img=batch[i];
   if(!img.isConnected)continue;
   img.decoding='async';
   if(!img.loading&&!closest(img,'.hero,.wvHero'))img.loading='lazy';
  }
  if(queue.length)schedule();
 }
 function schedule(){
  if(scheduled)return;scheduled=true;
  if(window.requestAnimationFrame)requestAnimationFrame(flush);
  else setTimeout(flush,16);
 }
 function scan(root){
  if(!root||!root.querySelectorAll)return;
  var imgs=root.querySelectorAll('img:not([data-wv-nav])');
  for(var i=0;i<imgs.length;i++){
   imgs[i].setAttribute('data-wv-nav','1');queue.push(imgs[i]);
  }
  if(queue.length)schedule();
 }
 function start(){
  scan(document);
  if(window.MutationObserver){
   new MutationObserver(function(mutations){
    for(var i=0;i<mutations.length;i++){
     var added=mutations[i].addedNodes;
     for(var j=0;j<added.length;j++)
      if(added[j].nodeType===1)scan(added[j]);
    }
   }).observe(document.body,{childList:true,subtree:true});
  }
 }
 /* Nunca deixar a página deslocada para o lado (tela branca do iOS). */
 var fixing=false;
 window.addEventListener('scroll',function(){
  if(fixing||!window.scrollX)return;
  fixing=true;
  window.scrollTo(0,window.scrollY);
  fixing=false;
 },{passive:true});
 if(document.readyState==='loading')
  document.addEventListener('DOMContentLoaded',start);
 else start();
})();
</script>
"""


def apply(html):
    if MARKER in html:
        return html
    if "</head>" not in html or "</body>" not in html:
        return html
    if 'name="theme-color"' not in html:
        html = html.replace(
            "</head>",
            '<meta name="theme-color" content="#07060c"></head>', 1)
    html = html.replace("</head>", f"<style>{CSS}</style></head>", 1)
    return html.replace("</body>", SCRIPT + "</body>", 1)
