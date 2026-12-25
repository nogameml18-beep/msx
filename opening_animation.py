"""Abertura imersiva WhoVision renderizada pelo próprio aplicativo.

Sem vídeo, sem poster e sem download: a abertura é CSS/SVG/canvas embutidos
no shell do app, então ela toca em toda abertura fria (atalho iOS/Android,
refresh completo, MSX) sem depender de autoplay nem de decode de MP4.
Navegação interna não recarrega o documento, logo não repete; voltar do
app switcher (bfcache) também não.
"""
import re

import brand_assets

# A abertura não pede nenhum asset: nada de vídeo/poster para baixar.
ASSET_PATHS = frozenset()
DURATION_MS = 2800

_HEAD = """
<!--wv-opening-animation-->
<style id="wv-opening-animation-css">
#wvOpeningAnimation{position:fixed;top:0;right:0;bottom:0;left:0;
 z-index:2147483000;overflow:hidden;background:#070412;color:#fff;
 font-family:Arial,Helvetica,sans-serif;opacity:1;visibility:visible;
 transition:opacity .45s ease,visibility .45s ease;
 -webkit-animation:wvOpeningSafety .45s ease 3.6s forwards;
 animation:wvOpeningSafety .45s ease 3.6s forwards;
 -webkit-tap-highlight-color:transparent;touch-action:manipulation}
#wvOpeningAnimation.wvOpeningDone{opacity:0;visibility:hidden;pointer-events:none}
#wvOpeningAnimation canvas.wvOpeningCanvas{position:absolute;top:0;left:0;
 width:100%;height:100%;display:block}
#wvOpeningAnimation .wvOpeningGlow{position:absolute;left:50%;top:46%;
 width:130vmin;height:130vmin;margin:-65vmin 0 0 -65vmin;border-radius:50%;
 background:radial-gradient(circle,rgba(138,63,252,.34) 0,rgba(88,28,180,.16) 38%,transparent 68%);
 -webkit-animation:wvOpeningGlow 2.8s ease-out both;
 animation:wvOpeningGlow 2.8s ease-out both}
#wvOpeningAnimation .wvOpeningWave{position:absolute;left:-25%;width:150%;
 height:34vh;border-radius:50%;pointer-events:none;opacity:.55;
 background:radial-gradient(ellipse at center,transparent 52%,rgba(167,98,255,.28) 66%,transparent 74%)}
#wvOpeningAnimation .wvOpeningWaveA{bottom:-14vh;
 -webkit-animation:wvOpeningWave 2.8s ease-in-out both;
 animation:wvOpeningWave 2.8s ease-in-out both}
#wvOpeningAnimation .wvOpeningWaveB{top:-16vh;opacity:.35;
 -webkit-animation:wvOpeningWave 2.8s ease-in-out reverse both;
 animation:wvOpeningWave 2.8s ease-in-out reverse both}
#wvOpeningAnimation .wvOpeningCard{position:absolute;width:15vmin;height:22vmin;
 max-width:118px;max-height:176px;border-radius:12px;opacity:0;
 border:1px solid rgba(196,150,255,.45);
 background:linear-gradient(160deg,rgba(167,98,255,.5),rgba(38,16,76,.92) 62%);
 box-shadow:0 18px 44px rgba(0,0,0,.55),0 0 26px rgba(138,63,252,.35);
 -webkit-animation:wvOpeningCard 2.8s cubic-bezier(.22,.8,.3,1) both;
 animation:wvOpeningCard 2.8s cubic-bezier(.22,.8,.3,1) both}
#wvOpeningAnimation .wvOpeningCard:after{content:"";position:absolute;left:50%;top:50%;
 margin:-11px 0 0 -8px;border-style:solid;border-width:11px 0 11px 17px;
 border-color:transparent transparent transparent rgba(255,255,255,.9)}
#wvOpeningAnimation .wvOpeningCard1{left:6%;top:16%;-webkit-animation-delay:.05s;animation-delay:.05s;--wvX:26vw;--wvY:16vh;--wvR:-16deg}
#wvOpeningAnimation .wvOpeningCard2{right:6%;top:13%;-webkit-animation-delay:.16s;animation-delay:.16s;--wvX:-26vw;--wvY:18vh;--wvR:15deg}
#wvOpeningAnimation .wvOpeningCard3{left:10%;bottom:13%;-webkit-animation-delay:.27s;animation-delay:.27s;--wvX:22vw;--wvY:-18vh;--wvR:12deg}
#wvOpeningAnimation .wvOpeningCard4{right:10%;bottom:16%;-webkit-animation-delay:.38s;animation-delay:.38s;--wvX:-22vw;--wvY:-16vh;--wvR:-13deg}
#wvOpeningAnimation .wvOpeningCenter{position:absolute;left:0;right:0;top:50%;
 padding:0 24px;text-align:center;
 -webkit-transform:translateY(-54%);transform:translateY(-54%)}
#wvOpeningAnimation .wvOpeningMark{width:104px;height:104px;margin:0 auto;
 border-radius:26px;background:#11091c;border:1px solid rgba(196,150,255,.5);
 box-shadow:0 0 0 1px rgba(167,98,255,.25),0 22px 60px rgba(0,0,0,.6),0 0 64px rgba(138,63,252,.55);
 -webkit-animation:wvOpeningMark 2.8s cubic-bezier(.2,.9,.3,1) both;
 animation:wvOpeningMark 2.8s cubic-bezier(.2,.9,.3,1) both}
#wvOpeningAnimation .wvOpeningMark svg{display:block;width:100%;height:100%}
#wvOpeningAnimation .wvOpeningWord{margin:22px 0 0;font-size:44px;line-height:1;
 font-weight:800;font-style:italic;letter-spacing:-.04em;color:#fff;
 text-shadow:0 6px 34px rgba(138,63,252,.65);
 -webkit-animation:wvOpeningWord 2.8s ease-out both;
 animation:wvOpeningWord 2.8s ease-out both}
#wvOpeningAnimation .wvOpeningWord b{color:#c18cff;font-weight:800}
#wvOpeningAnimation .wvOpeningTag{margin:12px 0 0;font-size:12px;font-weight:700;
 letter-spacing:.34em;color:rgba(231,218,255,.82);text-transform:uppercase;
 -webkit-animation:wvOpeningWord 2.8s ease-out .12s both;
 animation:wvOpeningWord 2.8s ease-out .12s both}
#wvOpeningAnimation .wvOpeningBar{width:min(300px,62vw);height:4px;margin:30px auto 0;
 border-radius:99px;background:rgba(255,255,255,.16);overflow:hidden}
#wvOpeningAnimation .wvOpeningBar i{display:block;height:100%;width:0;border-radius:99px;
 background:linear-gradient(90deg,#8a3ffc,#c18cff);
 box-shadow:0 0 16px rgba(167,98,255,.9);
 -webkit-animation:wvOpeningBar 2.55s cubic-bezier(.3,.7,.3,1) .15s both;
 animation:wvOpeningBar 2.55s cubic-bezier(.3,.7,.3,1) .15s both}
#wvOpeningAnimation .wvOpeningSkip{position:absolute;left:0;right:0;margin:0;
 bottom:calc(20px + env(safe-area-inset-bottom,0px));padding:0 18px;
 color:rgba(255,255,255,.6);font-size:12px;font-weight:500;letter-spacing:.04em;
 text-align:center;pointer-events:none;opacity:0;
 -webkit-animation:wvOpeningSkip 2.8s ease .9s both;
 animation:wvOpeningSkip 2.8s ease .9s both}
@media(orientation:portrait){
 #wvOpeningAnimation .wvOpeningMark{width:96px;height:96px}
 #wvOpeningAnimation .wvOpeningWord{font-size:38px}
 #wvOpeningAnimation .wvOpeningCard{width:19vmin;height:28vmin}
}
@media(max-height:480px){
 #wvOpeningAnimation .wvOpeningMark{width:72px;height:72px;border-radius:19px}
 #wvOpeningAnimation .wvOpeningWord{font-size:30px;margin-top:14px}
 #wvOpeningAnimation .wvOpeningBar{margin-top:18px}
}
.entryBrand .brand{display:flex;align-items:center;justify-content:center;gap:16px}
.entryBrand .brandMark{width:58px;height:58px;flex:none;border-radius:14px}
@media(max-width:560px){.entryBrand .brand{gap:10px}.entryBrand .brandMark{width:42px;height:42px;border-radius:10px}}
@-webkit-keyframes wvOpeningSafety{to{opacity:0;visibility:hidden;pointer-events:none}}
@keyframes wvOpeningSafety{to{opacity:0;visibility:hidden;pointer-events:none}}
@-webkit-keyframes wvOpeningGlow{0%{opacity:0;-webkit-transform:scale(.55)}45%{opacity:1}100%{opacity:.9;-webkit-transform:scale(1.12)}}
@keyframes wvOpeningGlow{0%{opacity:0;transform:scale(.55)}45%{opacity:1}100%{opacity:.9;transform:scale(1.12)}}
@-webkit-keyframes wvOpeningWave{0%{-webkit-transform:translateY(4vh) scaleX(.94);opacity:0}35%{opacity:.55}100%{-webkit-transform:translateY(-2vh) scaleX(1.06);opacity:.4}}
@keyframes wvOpeningWave{0%{transform:translateY(4vh) scaleX(.94);opacity:0}35%{opacity:.55}100%{transform:translateY(-2vh) scaleX(1.06);opacity:.4}}
@-webkit-keyframes wvOpeningCard{0%{opacity:0;-webkit-transform:translate(0,0) rotate(var(--wvR)) scale(.8)}28%{opacity:.95}72%{opacity:.9}100%{opacity:0;-webkit-transform:translate(var(--wvX),var(--wvY)) rotate(0deg) scale(.34)}}
@keyframes wvOpeningCard{0%{opacity:0;transform:translate(0,0) rotate(var(--wvR)) scale(.8)}28%{opacity:.95}72%{opacity:.9}100%{opacity:0;transform:translate(var(--wvX),var(--wvY)) rotate(0deg) scale(.34)}}
@-webkit-keyframes wvOpeningMark{0%{opacity:0;-webkit-transform:scale(.55) translateY(26px)}42%{opacity:1;-webkit-transform:scale(1.06) translateY(0)}58%{-webkit-transform:scale(1)}100%{opacity:1;-webkit-transform:scale(1)}}
@keyframes wvOpeningMark{0%{opacity:0;transform:scale(.55) translateY(26px)}42%{opacity:1;transform:scale(1.06) translateY(0)}58%{transform:scale(1)}100%{opacity:1;transform:scale(1)}}
@-webkit-keyframes wvOpeningWord{0%,34%{opacity:0;-webkit-transform:translateY(16px)}58%,100%{opacity:1;-webkit-transform:translateY(0)}}
@keyframes wvOpeningWord{0%,34%{opacity:0;transform:translateY(16px)}58%,100%{opacity:1;transform:translateY(0)}}
@-webkit-keyframes wvOpeningBar{0%{width:0}100%{width:100%}}
@keyframes wvOpeningBar{0%{width:0}100%{width:100%}}
@-webkit-keyframes wvOpeningSkip{0%{opacity:0}100%{opacity:1}}
@keyframes wvOpeningSkip{0%{opacity:0}100%{opacity:1}}
@media(prefers-reduced-motion:reduce){
 #wvOpeningAnimation{transition:opacity .2s ease;
  -webkit-animation:wvOpeningSafety .2s ease 1s forwards;
  animation:wvOpeningSafety .2s ease 1s forwards}
 #wvOpeningAnimation .wvOpeningGlow,#wvOpeningAnimation .wvOpeningWave,
 #wvOpeningAnimation .wvOpeningCard,#wvOpeningAnimation .wvOpeningMark,
 #wvOpeningAnimation .wvOpeningWord,#wvOpeningAnimation .wvOpeningTag,
 #wvOpeningAnimation .wvOpeningBar i,#wvOpeningAnimation .wvOpeningSkip{
  -webkit-animation:none!important;animation:none!important}
 #wvOpeningAnimation .wvOpeningCard,#wvOpeningAnimation .wvOpeningWave{display:none}
 #wvOpeningAnimation .wvOpeningBar i{width:100%}
 #wvOpeningAnimation .wvOpeningSkip{opacity:.7}
}
</style>
<noscript><style>#wvOpeningAnimation{display:none!important}</style></noscript>
"""

_BODY = """
<div id="wvOpeningAnimation" aria-hidden="true">
  <canvas class="wvOpeningCanvas"></canvas>
  <div class="wvOpeningGlow"></div>
  <div class="wvOpeningWave wvOpeningWaveA"></div>
  <div class="wvOpeningWave wvOpeningWaveB"></div>
  <div class="wvOpeningCard wvOpeningCard1"></div>
  <div class="wvOpeningCard wvOpeningCard2"></div>
  <div class="wvOpeningCard wvOpeningCard3"></div>
  <div class="wvOpeningCard wvOpeningCard4"></div>
  <div class="wvOpeningCenter">
    <div class="wvOpeningMark"><svg viewBox="0 0 100 100" aria-hidden="true"><path d="M18 24 L38 76 L50 46 L42 24 Z" fill="#ffffff"/><path d="M54 30 L84 50 L54 70 Z" fill="#a762ff"/></svg></div>
    <p class="wvOpeningWord">Who<b>Vision</b></p>
    <p class="wvOpeningTag">Ao vivo · Filmes · Séries</p>
    <div class="wvOpeningBar"><i></i></div>
  </div>
  <p class="wvOpeningSkip"></p>
</div>
<script>
(function(){
  var root=document.getElementById('wvOpeningAnimation');
  if(!root)return;
  var finished=false,timers=[],raf=0;
  function later(fn,ms){timers.push(window.setTimeout(fn,ms))}
  function cleanup(){
    for(var i=0;i<timers.length;i++)window.clearTimeout(timers[i]);
    timers=[];
    if(raf&&window.cancelAnimationFrame)window.cancelAnimationFrame(raf);
    raf=0;
    if(document.removeEventListener){
      document.removeEventListener('keydown',skip,true);
      document.removeEventListener('pointerdown',skip,true);
      document.removeEventListener('touchstart',skip,true);
      document.removeEventListener('mousedown',skip,true);
    }
    if(window.removeEventListener)
      window.removeEventListener('pageshow',onPageShow);
  }
  function finish(){
    if(finished)return;
    finished=true;
    cleanup();
    root.className+=' wvOpeningDone';
    window.setTimeout(function(){
      if(root.parentNode)root.parentNode.removeChild(root);
    },480);
  }
  function skip(event){
    if(event){
      if(event.preventDefault)event.preventDefault();
      if(event.stopPropagation)event.stopPropagation();
    }
    finish();
  }
  function onPageShow(event){
    // Voltou do app switcher/bfcache: nunca repetir nem prender a tela.
    if(event&&event.persisted)finish();
  }
  if(document.addEventListener){
    document.addEventListener('keydown',skip,true);
    document.addEventListener('pointerdown',skip,true);
    document.addEventListener('touchstart',skip,true);
    document.addEventListener('mousedown',skip,true);
  }
  if(window.addEventListener)window.addEventListener('pageshow',onPageShow);

  var reduced=false;
  try{reduced=!!(window.matchMedia&&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches)}catch(e){}
  var coarse=false;
  try{coarse=!!(window.matchMedia&&
    window.matchMedia('(pointer: coarse)').matches)}catch(e){}
  var hint=root.getElementsByClassName('wvOpeningSkip')[0];
  if(hint)hint.textContent=coarse?'Toque para pular':
    'Pressione uma tecla para pular';

  // Partículas/estrelas leves em canvas; sem canvas, o CSS já sustenta a cena.
  if(!reduced){
    try{
      var canvas=root.getElementsByTagName('canvas')[0];
      var ctx=canvas&&canvas.getContext&&canvas.getContext('2d');
      if(ctx&&window.requestAnimationFrame){
        var w=window.innerWidth||360,h=window.innerHeight||640;
        var dpr=Math.min(window.devicePixelRatio||1,2);
        canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
        ctx.setTransform(dpr,0,0,dpr,0,0);
        var stars=[],count=Math.min(90,Math.round(w*h/14000));
        for(var i=0;i<count;i++)stars.push({
          x:Math.random()*w,y:Math.random()*h,
          r:Math.random()*1.6+.4,s:Math.random()*.35+.08,
          p:Math.random()*6.28});
        var start=0;
        var draw=function(now){
          if(finished)return;
          if(!start)start=now;
          var t=(now-start)/1000;
          ctx.clearRect(0,0,w,h);
          for(var j=0;j<stars.length;j++){
            var st=stars[j];
            var y=(st.y-t*st.s*22)%h;if(y<0)y+=h;
            var a=.25+.55*Math.abs(Math.sin(t*1.4+st.p));
            ctx.beginPath();
            ctx.arc(st.x,y,st.r,0,6.2832);
            ctx.fillStyle='rgba(216,190,255,'+a.toFixed(3)+')';
            ctx.fill();
          }
          if(t<2.9)raf=window.requestAnimationFrame(draw);
        };
        raf=window.requestAnimationFrame(draw);
      }
    }catch(e){}
  }
  later(finish,reduced?750:2800);
  later(finish,3600);
})();
</script>
"""


def apply(html):
    """Injeta abertura imersiva + marca/manifest do app uma única vez."""
    if "wv-opening-animation" in html:
        return html
    if "</head>" not in html or "<body" not in html:
        raise ValueError("Shell do aplicativo sem head/body para a abertura")
    head = brand_assets.APP_HEAD + _HEAD
    html = html.replace("</head>", head + "</head>", 1)
    html = re.sub(r"(<body\b[^>]*>)", r"\1" + _BODY, html, count=1)
    # Logomarca V+play ao lado do wordmark na tela de login/ativação.
    html = html.replace(
        '<header class="entryBrand"><div class="brand">Who<b>Vision</b></div>',
        '<header class="entryBrand"><div class="brand">'
        + brand_assets.mark_html()
        + '<span>Who<b>Vision</b></span></div>',
        1,
    )
    return html
