"""Tela inicial pública WhoVision.

Vitrine discreta no espírito das referências enviadas por Kauan, com marca,
cores e textos próprios. A home mostra benefícios e o aplicativo; detalhes de
funcionamento ficam em Ajudas e Links. A mesma página atende o domínio do
painel e o do aplicativo; apenas os destinos dos CTAs mudam por superfície.
"""
from html import escape
import json


CSS = r"""
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;min-height:100vh;color:#f7f5ff;
background:radial-gradient(900px 520px at 88% -8%,#3b1470 0,transparent 58%),
radial-gradient(760px 480px at -8% 18%,#21103f 0,transparent 55%),#050507;
font:16px/1.55 Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
.wrap{width:min(1120px,100%);margin:0 auto;
padding:0 max(clamp(18px,4.5vw,42px),env(safe-area-inset-left)) 52px
max(clamp(18px,4.5vw,42px),env(safe-area-inset-right))}
header{position:sticky;top:0;z-index:20;display:flex;align-items:center;justify-content:space-between;
gap:12px;padding:12px 2px;border-bottom:1px solid #ffffff14;background:#050507e8;backdrop-filter:blur(16px)}
.brand{font-size:1.5rem;font-weight:900;letter-spacing:-.05em;color:#fff;text-decoration:none;white-space:nowrap}
.brand b{color:#c6acff}.headActions{display:flex;align-items:center;gap:8px;flex-wrap:nowrap}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:52px;padding:11px 22px;
border:1px solid #454b60;border-radius:15px;background:#12131a;color:#f7f5ff;text-decoration:none;
font-weight:800;transition:transform .18s ease,border-color .18s ease,background .18s ease}
.btn:hover{transform:translateY(-1px);border-color:#9276cc}
.btn.primary{background:linear-gradient(105deg,#6d28d9,#c026d3);border-color:transparent;color:#fff;
box-shadow:0 16px 38px #7e22ce33}.resellerBtn{min-height:38px;padding:6px 13px;border-radius:999px;
background:#101018;font-size:.87rem;white-space:nowrap}.helpBtn{width:38px;min-height:38px;padding:0;
border-radius:999px;background:#2a2142;border-color:#7252b5;font-size:1.1rem}
.eyebrow{color:#c6acff;font-size:.72rem;font-weight:850;letter-spacing:.17em;text-transform:uppercase}
.notice{margin-top:24px;padding:clamp(20px,4vw,30px);border:1px solid #343442;border-left:4px solid #a855f7;
border-radius:22px;background:linear-gradient(150deg,#15151d,#0e0e13 72%);box-shadow:0 18px 44px #0008}
.notice h2{margin:6px 0 10px;font-size:clamp(1.35rem,3.6vw,1.9rem);line-height:1.15;letter-spacing:-.03em}
.notice p{margin:0;color:#c4c7d6;font-size:.99rem}.notice p+p{margin-top:10px}
.hero{padding:48px 0 4px}.hero h1{max-width:820px;margin:12px 0 16px;
font-size:clamp(2.4rem,7vw,4.6rem);line-height:1;letter-spacing:-.055em}
.sub{max-width:720px;margin:0 0 26px;color:#c4c7d6;font-size:clamp(1.02rem,2.4vw,1.18rem)}
.cta{display:flex;gap:12px;flex-wrap:wrap}.cta .btn{min-width:min(100%,240px)}

/* Cena do aplicativo (mockup reconhecível, sem capas ou dados fictícios) */
.appScene{position:relative;overflow:hidden;border-radius:16px;text-align:left;
background:radial-gradient(520px 280px at 84% -10%,#7e22ce66,transparent 62%),
linear-gradient(130deg,#17102a,#090a12 58%,#1d1038)}
.appNav{display:flex;align-items:center;gap:14px;padding:12px 16px 0;color:#cfc9e6;
font-size:.72rem;font-weight:750;white-space:nowrap}
.appNav .logo{margin-right:auto;color:#fff;font-size:.92rem;font-weight:900;letter-spacing:-.04em}
.appNav .logo b{color:#c6acff}.appNav .on{color:#fff;border-bottom:3px solid #c026d3;padding-bottom:4px}
.appHero{position:relative;margin:12px 16px 0;height:44%;min-height:96px;border-radius:13px;overflow:hidden;
background:radial-gradient(420px 200px at 82% 0,#c026d366,transparent 64%),
linear-gradient(120deg,#3b1470,#150d2b 62%,#0b0b16)}
.appHero .badge{position:absolute;left:14px;top:12px;padding:3px 9px;border-radius:999px;
background:#ffffff1f;color:#f3e8ff;font-size:.6rem;font-weight:850;letter-spacing:.12em}
.appHero .play{position:absolute;left:14px;bottom:12px;display:inline-flex;align-items:center;gap:7px;
padding:7px 13px;border-radius:9px;background:linear-gradient(105deg,#6d28d9,#c026d3);
color:#fff;font-size:.74rem;font-weight:850}
.appHero .dots{position:absolute;right:14px;bottom:16px;display:flex;gap:5px}
.appHero .dots i{width:6px;height:6px;border-radius:99px;background:#ffffff55}
.appHero .dots i:first-child{width:16px;background:#fff}
.appRailLabel{margin:14px 16px 8px;color:#f2efff;font-size:.8rem;font-weight:850}
.appRail{display:flex;gap:10px;padding:0 16px 16px;align-items:flex-end}
.topItem{display:flex;align-items:flex-end;gap:2px}
.topItem .num{font-size:2.5rem;font-weight:900;line-height:.78;color:transparent;
-webkit-text-stroke:2px #c6acff}
.topItem .poster{width:44px;aspect-ratio:2/3;border-radius:8px;border:1px solid #ffffff2b;
background:linear-gradient(160deg,#4c1d95,#17112b)}
.topItem:nth-child(2) .poster{background:linear-gradient(160deg,#155e75,#101827)}
.topItem:nth-child(3) .poster{background:linear-gradient(160deg,#9d174d,#24101f)}
.topItem:nth-child(4) .poster{background:linear-gradient(160deg,#365314,#131b10)}
.topItem:nth-child(5) .poster{background:linear-gradient(160deg,#0f766e,#0b1d1d)}

/* Carrossel: um slide legível por vez (fade sequencial, sem sobreposição) */
.carousel{position:relative;overflow:hidden;margin-top:20px;border:1px solid #454557;border-radius:26px;
background:#0b0b12;box-shadow:0 28px 72px #000a;isolation:isolate}
.carouselTrack{position:relative;height:clamp(500px,64vw,600px)}
.slide{position:absolute;inset:0;display:grid;grid-template-rows:minmax(0,1fr) auto;gap:18px;
padding:clamp(22px,4.5vw,40px) clamp(52px,7vw,84px) 56px;text-align:center;
opacity:0;visibility:hidden;pointer-events:none;
transition:opacity .24s ease,visibility 0s linear .24s}
.slide.is-active{opacity:1;visibility:visible;pointer-events:auto;
transition:opacity .3s ease .24s,visibility 0s}
.slide:before{content:"";position:absolute;inset:0;z-index:-1;background:
radial-gradient(680px 380px at 50% -6%,#7e22ce55,transparent 64%),
linear-gradient(165deg,#1b1230,#07080d 70%)}
.slide:nth-child(2):before{background:radial-gradient(680px 380px at 16% -6%,#2563eb44,transparent 62%),linear-gradient(165deg,#101a33,#07080d 70%)}
.slide:nth-child(3):before{background:radial-gradient(680px 380px at 84% -6%,#db277744,transparent 62%),linear-gradient(165deg,#2b1024,#07080d 70%)}
.slide:nth-child(4):before{background:radial-gradient(680px 380px at 50% -6%,#0f766e44,transparent 62%),linear-gradient(165deg,#0c2422,#07080d 70%)}
.slideScene{justify-self:center;width:min(640px,100%);height:100%;min-height:0;
border:1px solid #ffffff2b;border-radius:20px;box-shadow:0 26px 64px #0009}
.slideScene.phoneScene{width:min(250px,72%);border-radius:30px}
.slideCopy{display:grid;justify-items:center;gap:9px}
.slideCopy .slideTitle{max-width:720px;margin:0;color:#fff;
font-size:clamp(1.7rem,5vw,3rem);font-weight:900;line-height:1.04;letter-spacing:-.045em}
.slideCopy p{max-width:600px;margin:0;color:#d8dbe8;font-size:clamp(.97rem,2.4vw,1.1rem)}
.slideBtn{min-height:46px;padding:9px 21px;border-radius:999px;background:#ffffff10;backdrop-filter:blur(10px)}
.carouselBtn{position:absolute;z-index:3;top:42%;display:grid;place-items:center;width:44px;height:44px;
transform:translateY(-50%);border:1px solid #ffffff33;border-radius:50%;background:#0b0b12b8;color:#fff;
font:inherit;font-size:1.55rem;cursor:pointer;backdrop-filter:blur(10px)}
.carouselBtn:hover{border-color:#c6acff;background:#2a2142}.carouselPrev{left:12px}.carouselNext{right:12px}
.carouselDots{position:absolute;z-index:3;left:50%;bottom:16px;display:flex;gap:6px;transform:translateX(-50%)}
.carouselDots button{width:26px;height:26px;padding:0;border:0;background:transparent;cursor:pointer}
.carouselDots button:before{content:"";display:block;width:8px;height:8px;margin:auto;border-radius:999px;
background:#ffffff55;transition:width .2s ease,background .2s ease}
.carouselDots button[aria-current="true"]:before{width:24px;background:#e9d5ff}
.deviceCta{display:flex;align-items:center;justify-content:center;min-height:56px;margin-top:14px;
padding:12px 24px;border-radius:16px;background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff;
text-decoration:none;font-size:1.03rem;font-weight:900;box-shadow:0 18px 42px #7e22ce33}
section[id]{scroll-margin-top:82px}

/* Mockup TV + celular */
.mockup{position:relative;max-width:940px;margin:42px auto 6px;padding:0 46px 52px 0}
.tvFrame{padding:clamp(10px,2vw,18px);border:1px solid #343442;border-radius:26px;
background:linear-gradient(155deg,#171722,#0b0b10);box-shadow:0 30px 80px #000a}
.tvScreen{aspect-ratio:16/9}
.phone{position:absolute;right:0;bottom:0;width:clamp(140px,24vw,204px);aspect-ratio:9/18.5;
padding:11px;border:1px solid #454557;border-radius:30px;background:#0b0b10;box-shadow:0 28px 64px #000c}
.phoneScreen{height:100%;border-radius:21px}
.phoneScreen .appNav{padding:12px 13px 0}.phoneScreen .appNav span:not(.logo){display:none}
.whoTitle{margin:16px 14px 12px;font-size:.92rem;font-weight:900;letter-spacing:-.02em}
.avatars{display:flex;gap:9px;padding:0 14px}
.avatars i{width:34px;height:34px;border-radius:11px;background:linear-gradient(145deg,#7e22ce,#2a2142)}
.avatars i:nth-child(2){background:linear-gradient(145deg,#0ea5b7,#12303a)}
.avatars i:nth-child(3){background:linear-gradient(145deg,#db2777,#38102a)}
.avatars i:nth-child(4){border:2px dashed #6b6486;background:transparent}
.contLabel{margin:18px 14px 8px;color:#f2efff;font-size:.76rem;font-weight:850}
.contCard{margin:0 14px 10px;height:52px;border-radius:11px;position:relative;overflow:hidden;
background:linear-gradient(120deg,#4c1d95,#17112b)}
.contCard:nth-of-type(2){background:linear-gradient(120deg,#155e75,#101827)}
.contCard i{position:absolute;left:0;bottom:0;height:4px;width:62%;background:linear-gradient(90deg,#a855f7,#e879f9)}

section{padding-top:52px}.sectionHead{max-width:820px;margin-bottom:22px}
.sectionHead h2{margin:9px 0 0;font-size:clamp(1.9rem,5.4vw,3.2rem);line-height:1.04;letter-spacing:-.048em}
.steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}
.step{padding:24px;border:1px solid #343442;border-radius:24px;
background:linear-gradient(155deg,#15151e,#0e0e13 74%);box-shadow:0 16px 42px #0007}
.stepNum{display:grid;place-items:center;width:48px;height:48px;margin-bottom:18px;border-radius:50%;
background:linear-gradient(135deg,#7e22ce,#d946ef);font-size:1.15rem;font-weight:900}
.step h3{margin:0 0 8px;font-size:1.18rem;line-height:1.25;letter-spacing:-.02em}
.step p{margin:0;color:#c4c7d6}
.devicePicker{display:flex;gap:8px;overflow-x:auto;padding:2px 2px 13px;scrollbar-width:none}
.devicePicker::-webkit-scrollbar{display:none}.devicePicker button{flex:0 0 auto;min-height:44px;
padding:8px 15px;border:1px solid #454b60;border-radius:999px;background:#12131a;color:#d8dbe8;
font:inherit;font-weight:800;cursor:pointer}
.devicePicker button[aria-selected="true"]{border-color:#c6acff;
background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff}
.devicePanel{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);
gap:clamp(20px,5vw,50px);align-items:center;padding:clamp(22px,5vw,40px);
border:1px solid #454557;border-radius:26px;
background:radial-gradient(620px 360px at 12% 0,#7e22ce3d,transparent 62%),
linear-gradient(150deg,#171126,#0c0c13 72%);box-shadow:0 26px 68px #0009;overflow:hidden}
.deviceStage{position:relative;display:grid;place-items:center;min-height:290px}
.deviceStage:before{content:"";position:absolute;width:76%;aspect-ratio:1;border-radius:50%;
background:radial-gradient(circle,#a855f74d,transparent 68%);filter:blur(8px)}
.deviceMock{position:relative;width:min(100%,520px);aspect-ratio:16/9.6;
border:1px solid #ffffff2e;border-radius:20px;box-shadow:0 30px 72px #000b;
transition:width .35s ease,aspect-ratio .35s ease,border-radius .35s ease}
.deviceMock[data-device="celular"]{width:min(100%,225px);aspect-ratio:9/15.5;border-radius:30px}
.deviceMock[data-device="navegador"]{aspect-ratio:16/10.4}
.deviceCopy h3{margin:0 0 10px;font-size:clamp(1.6rem,4.6vw,2.6rem);line-height:1.05;letter-spacing:-.042em}
.deviceCopy>p{margin:0 0 18px;color:#d8dbe8}
.deviceSteps{display:grid;gap:9px;margin:0 0 22px;padding:0;list-style:none;counter-reset:device-step}
.deviceSteps li{position:relative;padding:11px 13px 11px 46px;border:1px solid #ffffff1f;
border-radius:14px;background:#ffffff08;color:#e8e6f2}
.deviceSteps li:before{counter-increment:device-step;content:counter(device-step);position:absolute;
left:11px;top:50%;display:grid;place-items:center;width:25px;height:25px;transform:translateY(-50%);
border-radius:50%;background:linear-gradient(135deg,#7e22ce,#d946ef);font-size:.8rem;font-weight:900}
.features{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px 40px}
.feature{display:grid;grid-template-columns:50px minmax(0,1fr);gap:16px;align-items:start}
.feature .icon{display:grid;place-items:center;width:50px;height:50px;border:1px solid #5d477d;
border-radius:15px;background:#2a2142;color:#e2cfff;font-size:1.1rem;font-weight:900}
.feature h3{margin:2px 0 6px;font-size:1.14rem;letter-spacing:-.02em}
.feature p{margin:0;color:#c4c7d6}
.planCard{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:26px;align-items:center;
padding:clamp(26px,5vw,40px);border:1px solid #6d4aa8;border-radius:26px;
background:radial-gradient(560px 320px at 8% 0,#7e22ce3d,transparent 62%),
linear-gradient(145deg,#1d1230,#0e0e15 74%)}
.planCard h2{margin:8px 0 10px;font-size:clamp(1.8rem,5.4vw,3rem);line-height:1.02;letter-spacing:-.048em}
.planCard p{max-width:640px;margin:0;color:#d8dbe8}
.planFacts{display:grid;gap:9px;min-width:min(100%,240px)}
.planFacts span{padding:11px 15px;border:1px solid #ffffff24;border-radius:13px;
background:#ffffff0d;font-weight:800;text-align:center}
.faq{display:grid;gap:10px}
.faq details{border:1px solid #343442;border-radius:18px;
background:linear-gradient(155deg,#15151e,#0e0e13 74%)}
.faq summary{padding:16px 19px;cursor:pointer;font-size:1.02rem;font-weight:850;letter-spacing:-.01em}
.faq details p{margin:0;padding:0 19px 17px;color:#c4c7d6}
.faq details a{color:#e9d5ff;font-weight:800}
.resellerCard{margin-top:52px;padding:clamp(26px,5vw,44px);border:1px solid #6d4aa8;border-radius:26px;
background:radial-gradient(620px 340px at 12% 0,#7e22ce4d,transparent 62%),
linear-gradient(145deg,#2a123f,#120d1d 72%);box-shadow:0 24px 64px #0009}
.resellerCard h2{margin:0 0 12px;font-size:clamp(1.8rem,5.4vw,3rem);line-height:1.04;letter-spacing:-.048em}
.resellerCard p{max-width:720px;margin:0 0 24px;color:#ddd6f3;font-size:1.03rem}
body.js-reveal .reveal{opacity:0;transform:translateY(22px);transition:opacity .6s ease,transform .6s ease}
body.js-reveal .reveal.is-visible{opacity:1;transform:none}
footer{margin-top:48px;padding-top:20px;border-top:1px solid #2c3040;color:#aeb4c8;font-size:.92rem}
footer strong{color:#f2efff}
.footerLinks{display:flex;gap:9px;flex-wrap:wrap;margin:14px 0}
.footerLinks a{display:inline-flex;align-items:center;min-height:40px;padding:7px 13px;
border:1px solid #3b4053;border-radius:999px;background:#12131a;color:#f2efff;
text-decoration:none;font-weight:750}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:3px solid #e3c6ff;outline-offset:3px}
@media(max-width:860px){.steps{grid-template-columns:minmax(0,1fr)}
.features{grid-template-columns:minmax(0,1fr)}
.devicePanel{grid-template-columns:minmax(0,1fr)}.deviceStage{min-height:250px}
.planCard{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){header{gap:8px}.brand{font-size:1.3rem}
.resellerBtn{padding-inline:10px;font-size:.82rem}.helpBtn{width:36px;min-height:36px}
.carousel{border-radius:22px}.carouselTrack{height:540px}
.slide{padding:20px 40px 52px;gap:14px}
.carouselBtn{width:40px;height:40px}.carouselPrev{left:7px}.carouselNext{right:7px}
.appNav{gap:10px;font-size:.66rem}.appNav .hideMobile{display:none}
.appHero{min-height:84px}.topItem .num{font-size:2rem}.topItem .poster{width:36px}
.topItem:nth-child(5){display:none}
.notice{margin-top:18px;padding:20px}.hero{padding-top:38px}.cta .btn{flex:1 1 100%}
.mockup{padding-right:30px;padding-bottom:44px}.tvFrame{width:calc(100% - 46px)}
.mockup .appNav span:nth-child(4){display:none}
.phone{width:122px}.whoTitle{font-size:.8rem}.avatars i{width:26px;height:26px}
.step{padding:21px}.feature{grid-template-columns:46px minmax(0,1fr);gap:13px}
.feature .icon{width:46px;height:46px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}
.btn,.slide,.deviceMock{transition:none}.btn:hover{transform:none}
body.js-reveal .reveal{opacity:1;transform:none;transition:none}}
"""


def _header(panel_admin):
    return (
        '<header><a class="brand" href="/">Who<b>Vision</b></a>'
        '<nav class="headActions" aria-label="Atalhos">'
        '<a class="btn helpBtn" href="/ajuda" aria-label="Ajudas e Links" '
        'title="Ajudas e Links">?</a>'
        f'<a class="btn resellerBtn" href="{escape(panel_admin, quote=True)}">Área de revenda</a>'
        '</nav></header>'
    )


def _app_scene(extra_class="", phone=False):
    """Miniatura reconhecível do aplicativo, só com arte abstrata premium."""
    if phone:
        return (
            f'<div class="appScene {extra_class}" aria-hidden="true">'
            '<div class="appNav"><span class="logo">Who<b>Vision</b></span></div>'
            '<p class="whoTitle">Quem vai assistir?</p>'
            '<div class="avatars"><i></i><i></i><i></i><i></i></div>'
            '<p class="contLabel">Continuar assistindo</p>'
            '<div class="contCard"><i></i></div><div class="contCard"><i></i></div>'
            '</div>'
        )
    top = "".join(
        f'<span class="topItem"><span class="num">{n}</span><span class="poster"></span></span>'
        for n in range(1, 6)
    )
    return (
        f'<div class="appScene {extra_class}" aria-hidden="true">'
        '<div class="appNav"><span class="logo">Who<b>Vision</b></span>'
        '<span class="on">Início</span><span>Ao vivo</span><span>Filmes</span>'
        '<span class="hideMobile">Séries</span><span class="hideMobile">Futebol</span></div>'
        '<div class="appHero"><span class="badge">DESTAQUE</span>'
        '<span class="play">▶ Assistir</span>'
        '<span class="dots"><i></i><i></i><i></i></span></div>'
        '<p class="appRailLabel">Top 10 Filmes</p>'
        f'<div class="appRail">{top}</div></div>'
    )


def _mockup():
    return (
        '<div class="mockup">'
        f'<div class="tvFrame">{_app_scene("tvScreen")}</div>'
        f'<div class="phone">{_app_scene("phoneScreen", phone=True)}</div>'
        '</div>'
    )


def _carousel(open_app, download):
    slides = (
        (False, "Na tela grande",
         "Android TV, TV Box e Fire TV, com navegação feita para o controle remoto.",
         "Acesse agora", "#onde-funciona"),
        (True, "No seu celular",
         "Seus perfis e o continuar assistindo sempre com você.",
         "Acesse agora", download),
        (False, "Na sua Smart TV",
         "Samsung e LG com a mesma experiência WhoVision.",
         "Acesse agora", "#onde-funciona"),
        (True, "Para toda a família",
         "Cada pessoa com seu perfil, favoritos e histórico.",
         "Acesse agora", open_app),
    )
    total = len(slides)
    slide_html = "".join(
        '<article class="slide' + (" is-active" if index == 1 else "") + '" '
        'data-carousel-slide role="group" '
        f'aria-roledescription="slide" aria-label="{index} de {total}">'
        + _app_scene("slideScene phoneScene" if phone else "slideScene", phone=phone)
        + f'<div class="slideCopy"><p class="slideTitle">{title}</p><p>{text}</p>'
        f'<a class="btn slideBtn" href="{escape(href, quote=True)}">{label}</a></div></article>'
        for index, (phone, title, text, label, href) in enumerate(slides, 1)
    )
    dots = "".join(
        f'<button type="button" data-carousel-dot aria-label="Ir para o slide {index}" '
        f'aria-current="{"true" if index == 1 else "false"}"></button>'
        for index in range(1, total + 1)
    )
    return (
        '<div class="carousel" data-carousel role="region" aria-roledescription="carrossel" '
        'aria-label="Destaques WhoVision" tabindex="0">'
        f'<div class="carouselTrack" data-carousel-track>{slide_html}</div>'
        '<button class="carouselBtn carouselPrev" type="button" data-carousel-prev '
        'aria-label="Slide anterior">‹</button>'
        '<button class="carouselBtn carouselNext" type="button" data-carousel-next '
        'aria-label="Próximo slide">›</button>'
        f'<div class="carouselDots" aria-label="Escolher slide">{dots}</div></div>'
        '<a class="deviceCta" data-device-cta href="#onde-funciona">Escolha um dispositivo</a>'
    )


CAROUSEL_SCRIPT = r"""
<script>
(function(){
 var root=document.querySelector('[data-carousel]');if(!root)return;
 var slides=Array.from(root.querySelectorAll('[data-carousel-slide]'));
 var dots=Array.from(root.querySelectorAll('[data-carousel-dot]'));
 var prev=root.querySelector('[data-carousel-prev]');
 var next=root.querySelector('[data-carousel-next]');
 var index=0,timer=null,paused=false,startX=null,startY=null;
 var reduced=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
 function render(){
  slides.forEach(function(slide,i){
   var active=i===index;
   slide.classList.toggle('is-active',active);
   slide.setAttribute('aria-hidden',String(!active));
   slide.querySelectorAll('a,button').forEach(function(el){el.tabIndex=active?0:-1});
  });
  dots.forEach(function(dot,i){dot.setAttribute('aria-current',String(i===index))});
 }
 function go(value){index=(value+slides.length)%slides.length;render();restart()}
 function stop(){if(timer){clearInterval(timer);timer=null}}
 function restart(){
  stop();
  if(reduced||paused||document.hidden)return;
  timer=setInterval(function(){index=(index+1)%slides.length;render()},6000);
 }
 function pause(value){paused=value;if(paused)stop();else restart()}
 prev.addEventListener('click',function(){go(index-1)});
 next.addEventListener('click',function(){go(index+1)});
 dots.forEach(function(dot,i){dot.addEventListener('click',function(){go(i)})});
 root.addEventListener('keydown',function(event){
  if(event.key==='ArrowLeft'){event.preventDefault();go(index-1)}
  if(event.key==='ArrowRight'){event.preventDefault();go(index+1)}
  if(event.key==='Home'){event.preventDefault();go(0)}
  if(event.key==='End'){event.preventDefault();go(slides.length-1)}
 });
 root.addEventListener('mouseenter',function(){pause(true)});
 root.addEventListener('mouseleave',function(){pause(false)});
 root.addEventListener('focusin',function(){pause(true)});
 root.addEventListener('focusout',function(event){
  if(!root.contains(event.relatedTarget))pause(false);
 });
 root.addEventListener('pointerdown',function(event){
  startX=event.clientX;startY=event.clientY;pause(true);
 },{passive:true});
 root.addEventListener('pointerup',function(event){
  if(startX===null)return;
  var dx=event.clientX-startX,dy=event.clientY-startY;
  startX=null;startY=null;
  if(Math.abs(dx)>48&&Math.abs(dx)>Math.abs(dy)*1.4)go(index+(dx<0?1:-1));
  pause(false);
 },{passive:true});
 root.addEventListener('pointercancel',function(){startX=null;startY=null;pause(false)},{passive:true});
 document.addEventListener('visibilitychange',restart);

 var deviceData=__WV_DEVICE_DATA__;
 var deviceButtons=Array.from(document.querySelectorAll('[data-device-option]'));
 var deviceMock=document.querySelector('[data-device-mock]');
 var deviceTitle=document.querySelector('[data-device-title]');
 var deviceText=document.querySelector('[data-device-text]');
 var deviceSteps=document.querySelector('[data-device-steps]');
 var deviceCta=document.querySelector('[data-device-panel-cta]');
 function selectDevice(key,focus){
  var data=deviceData[key];if(!data)return;
  deviceButtons.forEach(function(button){
   var active=button.dataset.deviceOption===key;
   button.setAttribute('aria-selected',String(active));
   button.tabIndex=active?0:-1;
   if(active&&focus)button.focus();
  });
  if(deviceMock)deviceMock.dataset.device=key;
  if(deviceTitle)deviceTitle.textContent=data.title;
  if(deviceText)deviceText.textContent=data.text;
  if(deviceSteps){
   deviceSteps.innerHTML='';
   data.steps.forEach(function(step){
    var item=document.createElement('li');item.textContent=step;deviceSteps.appendChild(item);
   });
  }
  if(deviceCta){deviceCta.textContent=data.cta;deviceCta.href=data.href}
 }
 deviceButtons.forEach(function(button,index){
  button.tabIndex=index===0?0:-1;
  button.addEventListener('click',function(){selectDevice(button.dataset.deviceOption,false)});
  button.addEventListener('keydown',function(event){
   var next=null;
   if(event.key==='ArrowRight')next=(index+1)%deviceButtons.length;
   if(event.key==='ArrowLeft')next=(index-1+deviceButtons.length)%deviceButtons.length;
   if(event.key==='Home')next=0;
   if(event.key==='End')next=deviceButtons.length-1;
   if(next!==null){event.preventDefault();selectDevice(deviceButtons[next].dataset.deviceOption,true)}
  });
 });

 var revealItems=Array.from(document.querySelectorAll(
  '.notice,.hero,.mockup,section,.resellerCard'));
 if(!reduced&&'IntersectionObserver' in window){
  document.body.classList.add('js-reveal');
  revealItems.forEach(function(item){item.classList.add('reveal')});
  var revealObserver=new IntersectionObserver(function(entries){
   entries.forEach(function(entry){
    if(entry.isIntersecting){
     entry.target.classList.add('is-visible');
     revealObserver.unobserve(entry.target);
    }
   });
  },{threshold:.12,rootMargin:'0px 0px -6% 0px'});
  revealItems.forEach(function(item){revealObserver.observe(item)});
 }
 render();restart();
})();
</script>
"""


def home_html(kind, panel_host, app_host, pwa_head=""):
    """Home pública discreta, sem formulário e sem oferta inventada."""
    panel = "https://" + panel_host
    app = "https://" + app_host
    is_panel = kind == "panel"
    panel_admin = "/admin" if is_panel else panel + "/admin"
    open_app = app + "/tv" if is_panel else "/tv"
    download = app + "/download" if is_panel else "/download"
    canonical = (panel if is_panel else app) + "/"
    title = "WhoVision | Painel e aplicativo oficial" if is_panel else "WhoVision | Aplicativo oficial"
    description = (
        "WhoVision: o tocador para a sua lista, na TV e no celular, "
        "com perfis e continuar assistindo."
    )

    steps = "".join((
        '<article class="step"><span class="stepNum">1</span><h3>Instale ou abra</h3>'
        '<p>Escolha o seu aparelho abaixo e abra o WhoVision.</p></article>',
        '<article class="step"><span class="stepNum">2</span><h3>Entre com seu acesso</h3>'
        '<p>Use os dados de acesso que você recebeu.</p></article>',
        '<article class="step"><span class="stepNum">3</span><h3>Assista</h3>'
        '<p>Escolha o perfil e continue de onde parou.</p></article>',
    ))

    device_options = (
        ("android", "Android TV", "Android TV e TV Box",
         "Tela grande, com navegação feita para o controle remoto.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision na TV.",
          "Entre com seu acesso."),
         "Como instalar no Android", "/ajuda?tutorial=android-android-tv-e-fire-tv"),
        ("fire", "Fire TV", "Fire TV",
         "A experiência WhoVision no Fire TV Stick e em TVs compatíveis.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision no Fire TV.",
          "Entre com seu acesso."),
         "Como usar na Fire TV", "/ajuda?tutorial=android-android-tv-e-fire-tv"),
        ("celular", "Celular", "Celular Android",
         "Seus perfis e o continuar assistindo sempre com você.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision no celular.",
          "Entre com seu acesso."),
         "Baixar o aplicativo", download),
        ("lg", "LG", "Smart TV LG",
         "A mesma experiência WhoVision na sua LG.",
         ("Siga o tutorial da sua TV.", "Abra o WhoVision na tela.",
          "Entre com seu acesso."),
         "Como instalar na LG", "/ajuda"),
        ("samsung", "Samsung", "Smart TV Samsung",
         "A mesma experiência WhoVision na sua Samsung.",
         ("Siga o tutorial da sua TV.", "Abra o WhoVision na tela.",
          "Entre com seu acesso."),
         "Como instalar na Samsung", "/ajuda"),
        ("navegador", "Navegador", "Navegador",
         "Abra direto no celular, tablet ou computador.",
         ("Abra o aplicativo no navegador.", "Entre com seu acesso.",
          "Escolha o perfil e assista."),
         "Abrir no navegador", open_app),
    )
    device_tabs = "".join(
        f'<button type="button" role="tab" data-device-option="{key}" '
        f'aria-selected="{"true" if index == 0 else "false"}">{label}</button>'
        for index, (key, label, *_rest) in enumerate(device_options)
    )
    first = device_options[0]
    first_steps = "".join(f"<li>{step}</li>" for step in first[4])
    devices = (
        f'<div class="devicePicker" role="tablist" aria-label="Escolha um dispositivo">{device_tabs}</div>'
        '<div class="devicePanel" data-device-panel role="tabpanel" aria-live="polite">'
        f'<div class="deviceStage">{_app_scene("deviceMock", phone=False).replace(
            "<div class=", "<div data-device-mock data-device=\"" + first[0] + "\" class=", 1)}'
        '</div>'
        '<div class="deviceCopy"><span class="eyebrow">WhoVision</span>'
        f'<h3 data-device-title>{first[2]}</h3><p data-device-text>{first[3]}</p>'
        f'<ol class="deviceSteps" data-device-steps>{first_steps}</ol>'
        f'<a class="btn primary" data-device-panel-cta href="{escape(first[6], quote=True)}">{first[5]}</a>'
        '</div></div>'
    )
    device_data = {
        key: {"title": title, "text": text, "steps": list(steps),
              "cta": cta, "href": href}
        for key, _label, title, text, steps, cta, href in device_options
    }

    features = "".join((
        '<article class="feature"><span class="icon" aria-hidden="true">▶</span><div>'
        '<h3>Canais da sua lista</h3><p>Organizados por categoria, prontos para assistir.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">▦</span><div>'
        '<h3>Filmes e séries</h3><p>Capas bonitas e episódios no lugar certo.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">↻</span><div>'
        '<h3>Continuar assistindo</h3><p>Volte de onde parou, em qualquer aparelho.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">☺</span><div>'
        '<h3>Perfis da família</h3><p>Até 4 perfis, cada um com seus favoritos.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">★</span><div>'
        '<h3>Favoritos</h3><p>Os seus preferidos sempre à mão.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">⬢</span><div>'
        '<h3>Sua lista protegida</h3><p>Seus dados de acesso não ficam expostos na tela.</p></div></article>',
    ))

    body = (
        _header(panel_admin)
        + '<main>' + _carousel(open_app, download)
        + '<div class="notice"><span class="eyebrow">Aviso importante</span>'
        '<h2>O WhoVision é um tocador de mídia.</h2>'
        '<p>Não vendemos, fornecemos nem indicamos listas, canais, filmes ou séries. '
        'O aplicativo organiza e reproduz a lista configurada pelo próprio usuário, '
        'obtida de um provedor autorizado. Repudiamos listas ilegais e apoiamos '
        'a proteção dos direitos autorais.</p></div>'

        + '<section class="hero" aria-labelledby="o-que-e"><span class="eyebrow">O que é o WhoVision</span>'
        '<h1 id="o-que-e">Sua lista, em qualquer tela.</h1>'
        '<p class="sub">Canais, filmes e séries da sua lista, organizados com perfis '
        'e continuar assistindo — na TV e no celular.</p>'
        '<div class="cta">'
        f'<a class="btn primary" href="{escape(open_app, quote=True)}">Abrir o aplicativo</a>'
        f'<a class="btn" href="{escape(download, quote=True)}">Baixar o aplicativo</a></div></section>'

        + _mockup()

        + '<section aria-labelledby="como-funciona"><div class="sectionHead">'
        '<span class="eyebrow">Como funciona</span><h2 id="como-funciona">Comece em três passos</h2></div>'
        f'<div class="steps">{steps}</div></section>'

        + '<section aria-labelledby="onde-funciona"><div class="sectionHead">'
        '<span class="eyebrow">Onde funciona</span><h2 id="onde-funciona">Escolha o seu aparelho</h2></div>'
        f'{devices}</section>'

        + '<section aria-labelledby="por-dentro"><div class="sectionHead">'
        '<span class="eyebrow">Por dentro do aplicativo</span>'
        '<h2 id="por-dentro">Tudo no lugar, do jeito que você assiste</h2></div>'
        f'<div class="features">{features}</div></section>'

        + '<section aria-labelledby="plano"><div class="planCard"><div>'
        '<span class="eyebrow">Plano simples</span><h2 id="plano">Mensal, sem complicação</h2>'
        '<p>Um plano mensal de 30 dias, renovado quando você quiser.</p></div>'
        '<div class="planFacts"><span>30 dias por ativação</span>'
        '<span>Até 4 perfis</span>'
        f'<a class="btn primary" href="{escape(panel_admin, quote=True)}">Área de revenda</a></div>'
        '</div></section>'

        + '<section aria-labelledby="faq"><div class="sectionHead">'
        '<span class="eyebrow">Perguntas frequentes</span><h2 id="faq">Perguntas rápidas</h2></div>'
        '<div class="faq">'
        '<details><summary>Preciso de uma lista para usar?</summary>'
        '<p>Sim. O WhoVision é o tocador; a lista vem do seu provedor autorizado. '
        '<a href="/ajuda">Ver ajuda</a></p></details>'
        '<details><summary>Como entro no aplicativo?</summary>'
        '<p>Com os dados de acesso que você recebeu. '
        '<a href="/ajuda">Ver ajuda</a></p></details>'
        '<details><summary>Em quais aparelhos funciona?</summary>'
        '<p>Android, Android TV, Fire TV, Smart TV Samsung e LG, e no navegador. '
        '<a href="#onde-funciona">Escolher aparelho</a></p></details>'
        '<details><summary>Posso usar em mais de um aparelho?</summary>'
        '<p>Sim, a sua conta acompanha você nas telas da casa. '
        '<a href="/ajuda">Ver ajuda</a></p></details>'
        '</div></section>'

        + '<div class="notice"><h2>Uso responsável</h2>'
        '<p>O WhoVision não hospeda, vende nem distribui conteúdo audiovisual. '
        'Cada pessoa escolhe e configura a própria lista, e a origem e a legalidade '
        'dela não dependem do WhoVision. Fontes sujeitas a ordem judicial de bloqueio '
        'poderão ser restringidas conforme a lei.</p></div>'

        + '<div class="resellerCard"><h2>Revende o WhoVision?</h2>'
        '<p>Ative e renove acessos do plano mensal e organize os seus clientes '
        'em um só lugar. O painel não vende nem distribui listas.</p>'
        f'<a class="btn primary" href="{escape(panel_admin, quote=True)}">Entrar no painel</a></div>'

        + '</main><footer><p><strong>WhoVision oficial</strong> · '
        + escape(panel_host if is_panel else app_host) + '</p>'
        '<nav class="footerLinks" aria-label="Links oficiais">'
        f'<a href="{escape(panel_admin, quote=True)}">Área de revenda</a>'
        f'<a href="{escape(open_app, quote=True)}">Abrir o aplicativo</a>'
        f'<a href="{escape(download, quote=True)}">Baixar o aplicativo</a>'
        '<a href="/ajuda">Ajudas e Links</a></nav></footer>'
    )

    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<title>{escape(title)}</title><meta name="description" content="{escape(description, quote=True)}">'
        f'<link rel="canonical" href="{escape(canonical, quote=True)}">'
        '<meta property="og:type" content="website">'
        f'<meta property="og:title" content="{escape(title, quote=True)}">'
        f'<meta property="og:description" content="{escape(description, quote=True)}">'
        f'<meta property="og:url" content="{escape(canonical, quote=True)}">'
        + (pwa_head if is_panel else "")
        + '<style>' + CSS + '</style></head><body><div class="wrap">'
        + body + '</div>' + CAROUSEL_SCRIPT.replace(
            '__WV_DEVICE_DATA__', json.dumps(device_data, ensure_ascii=False)) + '</body></html>'
    )
