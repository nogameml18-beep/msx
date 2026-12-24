"""Tela inicial pública WhoVision.

Estrutura inspirada nas referências enviadas por Kauan, com marca, cores e
textos próprios do WhoVision. A mesma página atende o domínio do painel e o
domínio do aplicativo; apenas os destinos dos CTAs mudam por superfície.
"""
from html import escape
import json


CSS = r"""
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;min-height:100vh;color:#f7f5ff;
background:radial-gradient(900px 520px at 88% -8%,#3b1470 0,transparent 58%),
radial-gradient(760px 480px at -8% 18%,#21103f 0,transparent 55%),#050507;
font:16px/1.6 Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
.wrap{width:min(1120px,100%);margin:0 auto;padding:0 clamp(16px,4vw,42px) 56px}
header{position:sticky;top:0;z-index:20;display:flex;align-items:center;justify-content:space-between;
gap:14px;padding:13px 0;border-bottom:1px solid #ffffff14;background:#050507e8;backdrop-filter:blur(16px)}
.brand{font-size:1.58rem;font-weight:900;letter-spacing:-.05em;color:#fff;text-decoration:none;white-space:nowrap}
.brand b{color:#c6acff}.headActions{display:flex;align-items:center;gap:8px;flex-wrap:nowrap}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:54px;padding:12px 22px;
border:1px solid #454b60;border-radius:16px;background:#12131a;color:#f7f5ff;text-decoration:none;
font-weight:800;transition:transform .18s ease,border-color .18s ease,background .18s ease}
.btn:hover{transform:translateY(-1px);border-color:#9276cc}
.btn.primary{background:linear-gradient(105deg,#6d28d9,#c026d3);border-color:transparent;color:#fff;
box-shadow:0 16px 38px #7e22ce33}.resellerBtn{min-height:40px;padding:7px 14px;border-radius:999px;
background:#101018;font-size:.9rem;white-space:nowrap}.helpBtn{width:40px;min-height:40px;padding:0;
border-radius:999px;background:#2a2142;border-color:#7252b5;font-size:1.15rem}
.eyebrow{color:#c6acff;font-size:.74rem;font-weight:850;letter-spacing:.17em;text-transform:uppercase}
.notice{margin-top:28px;padding:clamp(22px,4vw,34px);border:1px solid #343442;border-left:4px solid #a855f7;
border-radius:24px;background:linear-gradient(150deg,#15151d,#0e0e13 72%);box-shadow:0 18px 44px #0008}
.notice h2{margin:7px 0 12px;font-size:clamp(1.55rem,4vw,2.25rem);line-height:1.12;letter-spacing:-.035em}
.notice p{margin:0;color:#c4c7d6;font-size:1.02rem}.notice p+p{margin-top:12px}
.hero{padding:58px 0 8px}.hero h1{max-width:880px;margin:14px 0 18px;
font-size:clamp(2.75rem,8vw,5.45rem);line-height:.98;letter-spacing:-.058em}
.sub{max-width:760px;margin:0 0 28px;color:#c4c7d6;font-size:clamp(1.05rem,2.4vw,1.22rem)}
.cta{display:flex;gap:12px;flex-wrap:wrap}.cta .btn{min-width:min(100%,250px)}
.status{display:flex;align-items:flex-start;gap:10px;margin:22px 0 0;color:#c4c7d6}
.status i{flex:0 0 auto;width:11px;height:11px;margin-top:8px;border-radius:50%;background:#42d98d;
box-shadow:0 0 0 6px #42d98d1c}

.portalLabel{margin-left:12px;color:#aeb4c8;font-size:.86rem;font-weight:750}
.carousel{position:relative;overflow:hidden;margin-top:22px;border:1px solid #454557;border-radius:28px;
background:#0b0b12;box-shadow:0 28px 72px #000a;isolation:isolate}
.carouselTrack{display:flex;transition:transform .55s cubic-bezier(.22,.8,.24,1);will-change:transform}
.slide{position:relative;flex:0 0 100%;min-height:clamp(460px,62vw,580px);display:grid;align-items:end;
overflow:hidden;padding:clamp(28px,5vw,54px) clamp(58px,8vw,92px) 64px;text-align:center}
.slide:before{content:"";position:absolute;inset:0;z-index:-2;background:
radial-gradient(680px 380px at 50% 8%,#7e22ce66,transparent 64%),
radial-gradient(520px 360px at 88% 92%,#c026d333,transparent 62%),
linear-gradient(160deg,#1b1230,#07080d 68%)}
.slide:after{content:"";position:absolute;inset:auto 0 0;z-index:-1;height:58%;
background:linear-gradient(transparent,#050507e8 72%)}
.slide:nth-child(2):before{background:radial-gradient(680px 380px at 18% 0,#2563eb55,transparent 62%),radial-gradient(560px 380px at 86% 88%,#c026d333,transparent 62%),linear-gradient(160deg,#101a33,#07080d 68%)}
.slide:nth-child(3):before{background:radial-gradient(680px 380px at 82% 0,#0891b255,transparent 62%),radial-gradient(560px 380px at 12% 90%,#7e22ce44,transparent 62%),linear-gradient(160deg,#0d1d2b,#07080d 68%)}
.slide:nth-child(4):before{background:radial-gradient(680px 380px at 50% 0,#db277755,transparent 62%),radial-gradient(560px 380px at 88% 90%,#7e22ce44,transparent 62%),linear-gradient(160deg,#2b1024,#07080d 68%)}
.slide:nth-child(5):before{background:radial-gradient(680px 380px at 18% 0,#0f766e55,transparent 62%),radial-gradient(560px 380px at 86% 90%,#7e22ce44,transparent 62%),linear-gradient(160deg,#0c2422,#07080d 68%)}
.slide:nth-child(6):before{background:radial-gradient(680px 380px at 82% 0,#9333ea66,transparent 62%),radial-gradient(560px 380px at 12% 90%,#2563eb33,transparent 62%),linear-gradient(160deg,#211036,#07080d 68%)}
.slideArt{position:absolute;top:clamp(34px,6vw,62px);left:50%;width:min(560px,76%);aspect-ratio:16/8;
transform:translateX(-50%);border:1px solid #ffffff2b;border-radius:26px;
background:linear-gradient(145deg,#ffffff14,#ffffff05);box-shadow:0 28px 70px #0009,inset 0 1px 0 #ffffff2b}
.slideArt:before{content:"";position:absolute;inset:16% 12%;border-radius:18px;
background:radial-gradient(340px 180px at 78% 0,#c026d355,transparent 65%),linear-gradient(135deg,#2a2142,#0d0d16)}
.slideArt:after{content:"";position:absolute;left:18%;right:42%;bottom:18%;height:12px;border-radius:999px;
background:#fff;box-shadow:0 26px 0 #ffffff55,0 48px 0 #ffffff33}
.slideIcon{position:absolute;z-index:1;top:50%;left:50%;display:grid;place-items:center;width:92px;height:92px;
transform:translate(-50%,-58%);border:1px solid #ffffff33;border-radius:28px;background:#171126d9;
color:#eadfff;font-size:2.15rem;font-weight:900;box-shadow:0 20px 48px #0009}
.slideCopy{position:relative;z-index:1;display:grid;justify-items:center;gap:12px}
.slideCopy .slideTitle{max-width:780px;margin:0;color:#fff;font-size:clamp(2rem,6vw,4rem);font-weight:900;line-height:1.02;letter-spacing:-.05em}
.slideCopy p{max-width:640px;margin:0;color:#d8dbe8;font-size:clamp(1rem,2.4vw,1.16rem)}
.slideBtn{min-height:48px;padding:10px 22px;border-radius:999px;background:#ffffff10;backdrop-filter:blur(10px)}
.carouselBtn{position:absolute;z-index:3;top:50%;display:grid;place-items:center;width:46px;height:46px;
transform:translateY(-50%);border:1px solid #ffffff33;border-radius:50%;background:#0b0b12b8;color:#fff;
font:inherit;font-size:1.65rem;cursor:pointer;backdrop-filter:blur(10px)}
.carouselBtn:hover{border-color:#c6acff;background:#2a2142}.carouselPrev{left:14px}.carouselNext{right:14px}
.carouselDots{position:absolute;z-index:3;left:50%;bottom:18px;display:flex;gap:8px;transform:translateX(-50%)}
.carouselDots button{width:28px;height:28px;padding:0;border:0;background:transparent;cursor:pointer}
.carouselDots button:before{content:"";display:block;width:9px;height:9px;margin:auto;border-radius:999px;background:#ffffff55;transition:width .2s ease,background .2s ease}
.carouselDots button[aria-current="true"]:before{width:26px;background:#e9d5ff}
.deviceCta{display:flex;align-items:center;justify-content:center;min-height:58px;margin-top:16px;padding:13px 24px;
border-radius:16px;background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff;text-decoration:none;
font-size:1.05rem;font-weight:900;box-shadow:0 18px 42px #7e22ce33;transition:opacity .2s ease,transform .2s ease}
.deviceCta.is-hidden{opacity:0;pointer-events:none;transform:translateY(12px)}
section[id]{scroll-margin-top:86px}
@media(max-width:700px){.portalLabel{display:none}.carousel{margin-top:16px;border-radius:24px}
.slide{min-height:540px;padding:28px 42px 62px}.slideArt{top:34px;width:82%}.slideIcon{width:76px;height:76px;border-radius:24px}
.carouselBtn{width:42px;height:42px}.carouselPrev{left:8px}.carouselNext{right:8px}
.deviceCta{position:fixed;z-index:18;left:16px;right:16px;bottom:calc(12px + env(safe-area-inset-bottom));margin:0}
body{padding-bottom:calc(88px + env(safe-area-inset-bottom))}}
@media(prefers-reduced-motion:reduce){.carouselTrack{transition:none}.deviceCta{transition:none}}

.mockup{position:relative;max-width:940px;margin:46px auto 8px;padding:0 54px 58px 0}
.tvFrame{padding:clamp(12px,2.4vw,22px);border:1px solid #343442;border-radius:28px;
background:linear-gradient(155deg,#171722,#0b0b10);box-shadow:0 30px 80px #000a}
.tvScreen{overflow:hidden;aspect-ratio:16/9;padding:clamp(16px,3.4vw,34px);border-radius:18px;
background:radial-gradient(620px 330px at 82% 0,#6d28d966,transparent 62%),
linear-gradient(125deg,#151021,#090a12 58%,#1d1038)}
.mockNav{display:flex;gap:18px;align-items:center;color:#d9d4ea;font-size:.78rem;font-weight:750}
.mockNav b{color:#fff;border-bottom:3px solid #c026d3;padding-bottom:5px}.mockBrand{margin-right:auto;
font-weight:900;letter-spacing:-.04em}.mockBrand span{color:#c6acff}
.mockTitle{width:min(48%,360px);height:clamp(18px,3.2vw,30px);margin-top:6%;border-radius:999px;background:#fff}
.mockLine{height:10px;margin-top:14px;border-radius:999px;background:#ffffff55}.mockLine.one{width:42%}
.mockLine.two{width:31%}.mockPlay{display:inline-flex;margin-top:22px;padding:8px 15px;border-radius:10px;
background:linear-gradient(105deg,#6d28d9,#c026d3);font-size:.82rem;font-weight:850}
.mockRail{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin-top:5%}
.mockRail i{aspect-ratio:4/5;border:2px solid transparent;border-radius:12px;background:linear-gradient(160deg,#4c1d95,#17112b)}
.mockRail i:first-child{border-color:#fff}.mockRail i:nth-child(2){background:linear-gradient(160deg,#155e75,#101827)}
.mockRail i:nth-child(3){background:linear-gradient(160deg,#9d174d,#24101f)}
.mockRail i:nth-child(4){background:linear-gradient(160deg,#365314,#131b10)}
.mockRail i:nth-child(5){background:linear-gradient(160deg,#0f766e,#0b1d1d)}
.phone{position:absolute;right:0;bottom:0;width:clamp(138px,24vw,208px);aspect-ratio:9/19;
padding:13px;border:1px solid #454557;border-radius:30px;background:#0b0b10;box-shadow:0 28px 64px #000c}
.phoneScreen{height:100%;padding:18px 13px;border-radius:21px;background:radial-gradient(220px 180px at 80% 0,#7e22ce66,transparent 65%),#11101a}
.phoneHero{height:34%;border-radius:14px;background:linear-gradient(145deg,#4c1d95,#17112b)}
.phoneLine{width:58%;height:9px;margin:16px 0;border-radius:999px;background:#fff}
.phoneRail{display:grid;grid-template-columns:repeat(3,1fr);gap:7px}.phoneRail i{aspect-ratio:3/4;border-radius:9px;
background:linear-gradient(160deg,#6d28d9,#17112b)}.phoneRail i:first-child{border:2px solid #fff}
section{padding-top:58px}.sectionHead{max-width:820px;margin-bottom:24px}
.sectionHead h2{margin:10px 0 0;font-size:clamp(2.15rem,6vw,3.7rem);line-height:1.02;letter-spacing:-.05em}
.steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.step,.device{border:1px solid #343442;border-radius:26px;background:linear-gradient(155deg,#15151e,#0e0e13 74%);
box-shadow:0 16px 42px #0007}.step{padding:26px}.stepNum{display:grid;place-items:center;width:52px;height:52px;
margin-bottom:22px;border-radius:50%;background:linear-gradient(135deg,#7e22ce,#d946ef);font-size:1.25rem;font-weight:900}
.step h3,.device h3{margin:0 0 9px;font-size:1.28rem;line-height:1.25;letter-spacing:-.02em}
.step p,.device p{margin:0;color:#c4c7d6}.devices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.device{display:grid;align-content:start;gap:0;padding:26px}.device .icon,.feature .icon{display:grid;place-items:center;
width:54px;height:54px;margin-bottom:20px;border:1px solid #5d477d;border-radius:16px;background:#2a2142;
color:#e2cfff;font-size:1.15rem;font-weight:900}.device .btn{justify-self:start;min-height:48px;margin-top:22px;
padding:10px 18px;border-radius:14px}.features{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
gap:30px 42px}.feature{display:grid;grid-template-columns:54px minmax(0,1fr);gap:18px;align-items:start}
.feature .icon{margin:0}.feature h3{margin:2px 0 7px;font-size:1.22rem;letter-spacing:-.02em}
.feature p{margin:0;color:#c4c7d6}.legal .btn{margin-top:22px}.resellerCard{margin-top:58px;
padding:clamp(28px,5vw,48px);border:1px solid #6d4aa8;border-radius:28px;
background:radial-gradient(620px 340px at 12% 0,#7e22ce55,transparent 62%),linear-gradient(145deg,#2a123f,#120d1d 72%);
box-shadow:0 24px 64px #0009}.resellerCard h2{margin:0 0 14px;font-size:clamp(2rem,6vw,3.5rem);
line-height:1.02;letter-spacing:-.05em}.resellerCard p{max-width:760px;margin:0 0 26px;color:#ddd6f3;font-size:1.06rem}

.infoGrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.infoCard{padding:26px;border:1px solid #343442;border-radius:26px;background:linear-gradient(155deg,#15151e,#0e0e13 74%);box-shadow:0 16px 42px #0007}
.infoCard h3{margin:0 0 9px;font-size:1.25rem;letter-spacing:-.02em}.infoCard p{margin:0;color:#c4c7d6}
.planCard{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:28px;align-items:center;padding:clamp(28px,5vw,44px);
border:1px solid #6d4aa8;border-radius:28px;background:radial-gradient(560px 320px at 8% 0,#7e22ce44,transparent 62%),linear-gradient(145deg,#1d1230,#0e0e15 74%)}
.planCard h2{margin:8px 0 10px;font-size:clamp(2rem,6vw,3.4rem);line-height:1;letter-spacing:-.05em}
.planCard p{max-width:680px;margin:0;color:#d8dbe8}.planFacts{display:grid;gap:10px;min-width:min(100%,250px)}
.planFacts span{padding:12px 16px;border:1px solid #ffffff24;border-radius:14px;background:#ffffff0d;font-weight:800}
.faq{display:grid;gap:12px}.faq details{border:1px solid #343442;border-radius:20px;background:linear-gradient(155deg,#15151e,#0e0e13 74%)}
.faq summary{padding:20px 22px;cursor:pointer;font-size:1.08rem;font-weight:850;letter-spacing:-.01em}
.faq details p{margin:0;padding:0 22px 20px;color:#c4c7d6}.faq details a{color:#e9d5ff;font-weight:800}
.footerLinks{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0}.footerLinks a{display:inline-flex;align-items:center;
min-height:42px;padding:8px 14px;border:1px solid #3b4053;border-radius:999px;background:#12131a;color:#f2efff;
text-decoration:none;font-weight:750}
@media(max-width:860px){.infoGrid{grid-template-columns:minmax(0,1fr)}.planCard{grid-template-columns:minmax(0,1fr)}}


.devicePicker{display:flex;gap:9px;overflow-x:auto;padding:2px 2px 14px;scrollbar-width:none}
.devicePicker::-webkit-scrollbar{display:none}.devicePicker button{flex:0 0 auto;min-height:46px;padding:9px 16px;
border:1px solid #454b60;border-radius:999px;background:#12131a;color:#d8dbe8;font:inherit;font-weight:800;cursor:pointer}
.devicePicker button[aria-selected="true"]{border-color:#c6acff;background:linear-gradient(105deg,#6d28d9,#c026d3);color:#fff}
.devicePanel{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:clamp(22px,5vw,54px);
align-items:center;padding:clamp(24px,5vw,44px);border:1px solid #454557;border-radius:28px;
background:radial-gradient(620px 360px at 12% 0,#7e22ce44,transparent 62%),linear-gradient(150deg,#171126,#0c0c13 72%);
box-shadow:0 26px 68px #0009;overflow:hidden}
.deviceStage{position:relative;display:grid;place-items:center;min-height:320px}
.deviceStage:before{content:"";position:absolute;width:78%;aspect-ratio:1;border-radius:50%;
background:radial-gradient(circle,#a855f755,transparent 68%);filter:blur(8px)}
.deviceMock{position:relative;width:min(100%,520px);aspect-ratio:16/9;padding:18px;border:1px solid #ffffff2e;
border-radius:26px;background:linear-gradient(145deg,#21163a,#0b0b12);box-shadow:0 30px 72px #000b;
transition:width .35s ease,aspect-ratio .35s ease,border-radius .35s ease}
.deviceMock:before{content:"";position:absolute;inset:14px;border-radius:18px;
background:radial-gradient(420px 220px at 82% 0,#c026d355,transparent 64%),linear-gradient(135deg,#2a2142,#0d0d16)}
.deviceMock:after{content:"";position:absolute;left:12%;right:46%;bottom:18%;height:11px;border-radius:999px;
background:#fff;box-shadow:0 25px 0 #ffffff55,0 46px 0 #ffffff33}
.deviceMockIcon{position:absolute;z-index:1;top:50%;left:50%;display:grid;place-items:center;width:88px;height:88px;
transform:translate(-50%,-62%);border:1px solid #ffffff33;border-radius:27px;background:#171126e6;
color:#eadfff;font-size:2rem;font-weight:900;box-shadow:0 20px 48px #0009}
.deviceMock[data-device="celular"]{width:min(100%,230px);aspect-ratio:9/16;border-radius:34px}
.deviceMock[data-device="navegador"]{aspect-ratio:16/10}.deviceMock[data-device="fire"]{border-color:#7c5cbf}
.deviceCopy h3{margin:0 0 12px;font-size:clamp(1.8rem,5vw,3rem);line-height:1.04;letter-spacing:-.045em}
.deviceCopy>p{margin:0 0 20px;color:#d8dbe8}.deviceSteps{display:grid;gap:10px;margin:0 0 24px;padding:0;list-style:none;counter-reset:device-step}
.deviceSteps li{position:relative;padding:12px 14px 12px 48px;border:1px solid #ffffff1f;border-radius:15px;background:#ffffff08;color:#e8e6f2}
.deviceSteps li:before{counter-increment:device-step;content:counter(device-step);position:absolute;left:12px;top:50%;
display:grid;place-items:center;width:26px;height:26px;transform:translateY(-50%);border-radius:50%;
background:linear-gradient(135deg,#7e22ce,#d946ef);font-size:.82rem;font-weight:900}
body.js-reveal .reveal{opacity:0;transform:translateY(24px);transition:opacity .65s ease,transform .65s ease}
body.js-reveal .reveal.is-visible{opacity:1;transform:none}
.slideArt{transform:translate(-50%,var(--parallax,0px))}
@media(max-width:860px){.devicePanel{grid-template-columns:minmax(0,1fr)}.deviceStage{min-height:270px}}
@media(prefers-reduced-motion:reduce){body.js-reveal .reveal{opacity:1;transform:none;transition:none}.deviceMock{transition:none}}

footer{margin-top:52px;padding-top:22px;border-top:1px solid #2c3040;color:#aeb4c8;font-size:.92rem}
footer strong{color:#f2efff}a:focus-visible{outline:3px solid #e3c6ff;outline-offset:3px}
@media(max-width:860px){.steps{grid-template-columns:minmax(0,1fr)}.devices,.features{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.wrap{padding-inline:16px}header{gap:8px}.brand{font-size:1.32rem}
.resellerBtn{padding-inline:11px;font-size:.84rem}.helpBtn{width:38px;min-height:38px}
.notice{margin-top:20px;padding:22px}.hero{padding-top:42px}.cta .btn{flex:1 1 100%}
.mockup{padding-right:34px;padding-bottom:46px}.tvFrame{width:calc(100% - 52px)}.mockPlay,.mockRail{display:none}.mockTitle{margin-top:22px}.mockNav{gap:10px;font-size:.66rem}
.mockNav span:not(.mockBrand){display:none}.phone{width:124px}.step,.device{padding:23px}
.feature{grid-template-columns:48px minmax(0,1fr);gap:14px}.feature .icon{width:48px;height:48px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.btn{transition:none}.btn:hover{transform:none}}
"""


def _header(panel_admin):
    return (
        '<header><a class="brand" href="/">Who<b>Vision</b></a>'
        '<span class="portalLabel">Portal do cliente</span>'
        '<nav class="headActions" aria-label="Atalhos">'
        '<a class="btn helpBtn" href="/ajuda" aria-label="Ajudas e Links" '
        'title="Ajudas e Links">?</a>'
        f'<a class="btn resellerBtn" href="{escape(panel_admin, quote=True)}">Área de revenda</a>'
        '</nav></header>'
    )


def _mockup():
    return (
        '<div class="mockup" aria-hidden="true"><div class="tvFrame"><div class="tvScreen">'
        '<div class="mockNav"><span class="mockBrand">Who<span>Vision</span></span>'
        '<b>Início</b><span>Ao vivo</span><span>Filmes</span><span>Séries</span></div>'
        '<div class="mockTitle"></div><div class="mockLine one"></div><div class="mockLine two"></div>'
        '<span class="mockPlay">▶ Assistir</span><div class="mockRail"><i></i><i></i><i></i><i></i><i></i></div>'
        '</div></div><div class="phone"><div class="phoneScreen"><div class="phoneHero"></div>'
        '<div class="phoneLine"></div><div class="phoneRail"><i></i><i></i><i></i></div>'
        '</div></div></div>'
    )


def _carousel(open_app):
    slides = (
        ("▣", "Android TV, TV Box e Fire TV",
         "Sua lista na tela grande, com navegação feita para o controle remoto.",
         "Acesse agora", "/ajuda?tutorial=android-android-tv-e-fire-tv"),
        ("APP", "Controle total no celular",
         "Perfis, favoritos e continuar assistindo sempre com você.",
         "Acesse agora", open_app),
        ("?", "Ajustes e soluções",
         "Tutoriais curtos para login, DNS, listas, capas, EPG e MSX.",
         "Acesse agora", "/ajuda"),
        ("TV", "Experiência LG via MSX",
         "Abra o WhoVision na LG webOS pelo Media Station X.",
         "Acesse agora", "/ajuda?tutorial=media-station-x"),
        ("TV", "Experiência Samsung via MSX",
         "Abra o WhoVision na Samsung Tizen pelo Media Station X.",
         "Acesse agora", "/ajuda?tutorial=media-station-x"),
        ("4", "Login novo e sub-dispositivos",
         "O mesmo cliente em outros aparelhos, com até 4 perfis.",
         "Acesse agora", "/ajuda?tutorial=login-tradicional-e-login-novo"),
    )
    total = len(slides)
    slide_html = "".join(
        '<article class="slide" data-carousel-slide role="group" '
        f'aria-roledescription="slide" aria-label="{index} de {total}">'
        f'<div class="slideArt" aria-hidden="true"><span class="slideIcon">{icon}</span></div>'
        f'<div class="slideCopy"><p class="slideTitle">{title}</p><p>{text}</p>'
        f'<a class="btn slideBtn" href="{escape(href, quote=True)}">{label}</a></div></article>'
        for index, (icon, title, text, label, href) in enumerate(slides, 1)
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
 var track=root.querySelector('[data-carousel-track]');
 var slides=Array.from(root.querySelectorAll('[data-carousel-slide]'));
 var dots=Array.from(root.querySelectorAll('[data-carousel-dot]'));
 var prev=root.querySelector('[data-carousel-prev]');
 var next=root.querySelector('[data-carousel-next]');
 var index=0,timer=null,paused=false,startX=null,startY=null;
 var reduced=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
 function render(){
  track.style.transform='translateX('+(-index*100)+'%)';
  slides.forEach(function(slide,i){
   var active=i===index;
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
 var cta=document.querySelector('[data-device-cta]');
 var targets=[document.getElementById('onde-funciona'),document.querySelector('.planCard'),document.querySelector('.faq'),document.querySelector('.resellerCard'),document.querySelector('footer')].filter(Boolean);
 if(cta&&targets.length&&'IntersectionObserver' in window){
  var visible=new Set();
  var observer=new IntersectionObserver(function(entries){
   entries.forEach(function(entry){
    if(entry.isIntersecting)visible.add(entry.target);else visible.delete(entry.target);
   });
   cta.classList.toggle('is-hidden',visible.size>0);
  },{threshold:.12});
  targets.forEach(function(target){observer.observe(target)});
 }

 var deviceData=__WV_DEVICE_DATA__;
 var deviceButtons=Array.from(document.querySelectorAll('[data-device-option]'));
 var deviceMock=document.querySelector('[data-device-mock]');
 var deviceIcon=document.querySelector('[data-device-icon]');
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
  if(deviceIcon)deviceIcon.textContent=data.icon;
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
 if(!reduced){
  var ticking=false;
  window.addEventListener('scroll',function(){
   if(ticking)return;ticking=true;
   requestAnimationFrame(function(){
    var offset=Math.max(-14,Math.min(14,window.scrollY*.018));
    root.style.setProperty('--parallax',offset+'px');
    ticking=false;
   });
  },{passive:true});
 }
 render();restart();
})();
</script>
"""


def home_html(kind, panel_host, app_host, pwa_head=""):
    """Home pública compartilhada, sem formulário e sem oferta inventada."""
    panel = "https://" + panel_host
    app = "https://" + app_host
    is_panel = kind == "panel"
    panel_admin = "/admin" if is_panel else panel + "/admin"
    open_app = app + "/tv" if is_panel else "/tv"
    download = app + "/download" if is_panel else "/download"
    canonical = (panel if is_panel else app) + "/"
    title = "WhoVision | Painel e aplicativo oficial" if is_panel else "WhoVision | Aplicativo oficial"
    description = (
        "WhoVision: tocador para listas M3U e Xtream, com painel para revendas, "
        "clientes, DNS e código do provedor."
    )

    steps = "".join((
        '<article class="step"><span class="stepNum">1</span><h3>Instale ou abra</h3>'
        '<p>Escolha o aparelho abaixo e abra o WhoVision.</p></article>',
        '<article class="step"><span class="stepNum">2</span><h3>Informe seu acesso</h3>'
        '<p>Código do provedor, usuário e senha — tradicional ou login novo. '
        'A DNS é resolvida pela revenda.</p></article>',
        '<article class="step"><span class="stepNum">3</span><h3>Entre e assista</h3>'
        '<p>Perfis, favoritos e continuar assistindo acompanham a conta.</p></article>',
    ))

    device_options = (
        ("android", "Android TV", "▣", "Android TV e TV Box",
         "Tela grande, controle remoto e entrada pelo código do provedor.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision na TV.",
          "Entre com código do provedor, usuário e senha."),
         "Como instalar no Android", "/ajuda?tutorial=android-android-tv-e-fire-tv"),
        ("fire", "Fire TV", "▶", "Fire TV",
         "Experiência de TV para Fire TV Stick e TVs compatíveis.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision no Fire TV.",
          "Entre com código do provedor, usuário e senha."),
         "Como usar na Fire TV", "/ajuda?tutorial=android-android-tv-e-fire-tv"),
        ("celular", "Celular", "APP", "Celular Android",
         "Perfis, favoritos e continuar assistindo no bolso.",
         ("Baixe o aplicativo oficial.", "Abra o WhoVision no celular.",
          "Entre com código do provedor, usuário e senha."),
         "Baixar o aplicativo", download),
        ("lg", "LG", "TV", "Smart TV LG via MSX",
         "Use o Media Station X na LG webOS, sem digitar a DNS.",
         ("Abra o Media Station X.", "Digite tv.whovision.online no Start Parameter.",
          "Mantenha o HTTPS ativado e confirme."),
         "Como instalar na LG", "/ajuda?tutorial=media-station-x"),
        ("samsung", "Samsung", "TV", "Smart TV Samsung via MSX",
         "Use o Media Station X na Samsung Tizen, sem digitar a DNS.",
         ("Abra o Media Station X.", "Digite tv.whovision.online no Start Parameter.",
          "Mantenha o HTTPS ativado e confirme."),
         "Como instalar na Samsung", "/ajuda?tutorial=media-station-x"),
        ("navegador", "Navegador", "WEB", "Navegador",
         "Abra direto no celular, tablet ou computador.",
         ("Abra o aplicativo no navegador.", "Informe código do provedor, usuário e senha.",
          "Escolha o perfil e assista."),
         "Abrir no navegador", open_app),
    )
    device_tabs = "".join(
        f'<button type="button" role="tab" data-device-option="{key}" '
        f'aria-selected="{"true" if index == 0 else "false"}">{label}</button>'
        for index, (key, label, *_rest) in enumerate(device_options)
    )
    first = device_options[0]
    first_steps = "".join(f"<li>{step}</li>" for step in first[5])
    devices = (
        f'<div class="devicePicker" role="tablist" aria-label="Escolha um dispositivo">{device_tabs}</div>'
        '<div class="devicePanel" data-device-panel role="tabpanel" aria-live="polite">'
        f'<div class="deviceStage"><div class="deviceMock" data-device-mock data-device="{first[0]}">'
        f'<span class="deviceMockIcon" data-device-icon>{first[2]}</span></div></div>'
        '<div class="deviceCopy"><span class="eyebrow">Portal WhoVision</span>'
        f'<h3 data-device-title>{first[3]}</h3><p data-device-text>{first[4]}</p>'
        f'<ol class="deviceSteps" data-device-steps>{first_steps}</ol>'
        f'<a class="btn primary" data-device-panel-cta href="{escape(first[7], quote=True)}">{first[6]}</a>'
        '</div></div>'
    )
    device_data = {
        key: {
            "icon": icon, "title": title, "text": text,
            "steps": list(steps), "cta": cta, "href": href,
        }
        for key, _label, icon, title, text, steps, cta, href in device_options
    }

    features = "".join((
        '<article class="feature"><span class="icon" aria-hidden="true">◎</span><div>'
        '<h3>M3U e Xtream</h3><p>Aceita a lista ou o acesso que você já tem.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">▣</span><div>'
        '<h3>Canais da sua lista</h3><p>Categorias, prévia e guia quando a lista fornece EPG.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">▦</span><div>'
        '<h3>Filmes e séries da sua lista</h3><p>Capas e episódios organizados a partir da lista.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">▶</span><div>'
        '<h3>Continuar assistindo</h3><p>Volte de onde parou, com favoritos por perfil.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">☺</span><div>'
        '<h3>Perfis da família</h3><p>Até 4 perfis, cada um com histórico e favoritos.</p></div></article>',
        '<article class="feature"><span class="icon" aria-hidden="true">⬢</span><div>'
        '<h3>Sua lista protegida</h3><p>Credenciais reais não precisam aparecer na tela do aparelho.</p></div></article>',
    ))

    body = (
        _header(panel_admin)
        + '<main>' + _carousel(open_app)
        + '<div class="notice"><span class="eyebrow">Aviso importante</span>'
        '<h2>O WhoVision é um tocador de mídia.</h2>'
        '<p>Não vendemos, fornecemos nem indicamos listas, canais, filmes ou séries. '
        'O aplicativo organiza e reproduz a lista configurada pelo próprio usuário, '
        'obtida de um provedor autorizado.</p>'
        '<p>Repudiamos listas ilegais ou piratas e apoiamos a proteção dos direitos autorais. '
        'O conteúdo adicionado é responsabilidade de quem o fornece e de quem o utiliza.</p></div>'

        + '<section class="hero" aria-labelledby="o-que-e"><span class="eyebrow">O que é o WhoVision</span>'
        '<h1 id="o-que-e">Sua lista M3U ou Xtream, em qualquer tela.</h1>'
        '<p class="sub">O WhoVision organiza a lista que você já tem com perfis, '
        'continuar assistindo e telas para TV e celular. Não vendemos listas, canais nem conteúdo.</p>'
        '<div class="cta">'
        f'<a class="btn primary" href="{escape(open_app, quote=True)}">Abrir o aplicativo</a>'
        f'<a class="btn" href="{escape(download, quote=True)}">Baixar o aplicativo</a></div>'
        '<p class="status"><i aria-hidden="true"></i><span>Entre com código do provedor, '
        'usuário e senha — sem digitar a DNS.</span></p>'
        '<p><a class="btn" href="#onde-funciona">Escolha um dispositivo</a></p></section>'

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


        + '<section aria-labelledby="plataforma"><div class="sectionHead">'
        '<span class="eyebrow">Plataforma otimizada</span>'
        '<h2 id="plataforma">Experiência no bolso, gestão profissional</h2></div>'
        '<div class="infoGrid">'
        '<article class="infoCard"><h3>Disponível em todo lugar</h3>'
        '<p>Android, Fire TV, Samsung/LG via MSX e navegador, com a mesma conta.</p></article>'
        '<article class="infoCard"><h3>Diferenciais WhoVision</h3>'
        '<p>Código do provedor sem digitar DNS, login novo, sincronização e lista protegida.</p></article>'
        '<article class="infoCard"><h3>Gestão para Master e Revenda</h3>'
        '<p>Clientes, créditos mensais, DNS, monitoramento e sub-dispositivos em um painel.</p></article>'
        '</div></section>'

        + '<section aria-labelledby="plano"><div class="planCard"><div>'
        '<span class="eyebrow">Plano simples</span><h2 id="plano">Mensal, sem complicação</h2>'
        '<p>Ativação e renovação pelo plano mensal de 30 dias, com créditos mensais '
        'para revendas e sem plano anual.</p></div>'
        '<div class="planFacts"><span>30 dias por ativação</span>'
        '<span>Até 4 sub-dispositivos</span><span>Até 4 perfis</span>'
        f'<a class="btn primary" href="{escape(panel_admin, quote=True)}">Área de revenda</a></div>'
        '</div></section>'

        + '<section aria-labelledby="faq"><div class="sectionHead">'
        '<span class="eyebrow">Perguntas frequentes</span><h2 id="faq">FAQ rápida</h2></div>'
        '<div class="faq">'
        '<details><summary>Preciso de uma lista para usar?</summary>'
        '<p>Sim. O WhoVision é o tocador; a lista M3U/Xtream vem do seu provedor autorizado. '
        '<a href="/ajuda?tutorial=entrar-no-aplicativo">Ver tutorial</a></p></details>'
        '<details><summary>Como o cliente entra no aplicativo?</summary>'
        '<p>Com código do provedor, usuário e senha tradicional ou login novo. '
        '<a href="/ajuda?tutorial=login-tradicional-e-login-novo">Ver tutorial</a></p></details>'
        '<details><summary>Em quais aparelhos funciona?</summary>'
        '<p>Android, Android TV, Fire TV, Samsung/LG via Media Station X e navegador. '
        '<a href="#onde-funciona">Escolher aparelho</a></p></details>'
        '<details><summary>Quantos aparelhos e perfis posso usar?</summary>'
        '<p>Até 4 sub-dispositivos e até 4 perfis por cliente, respeitando as telas do provedor. '
        '<a href="/ajuda?tutorial=clientes-e-sub-dispositivos">Ver tutorial</a></p></details>'
        '<details><summary>De onde vêm capas e EPG?</summary>'
        '<p>Da própria lista cadastrada. Se a lista não fornecer, o WhoVision não inventa o dado. '
        '<a href="/ajuda?tutorial=capas-ou-epg-nao-aparecem">Ver tutorial</a></p></details>'
        '</div></section>'

        + '<div class="notice"><h2>Uso responsável</h2>'
        '<p>O WhoVision não hospeda, vende nem distribui conteúdo audiovisual. '
        'Cada pessoa escolhe e configura a própria lista, e a origem e a legalidade '
        'dela não dependem do WhoVision.</p>'
        '<p>Ao usar o aplicativo, você declara que só reproduzirá conteúdo que tem '
        'o direito de acessar. Fontes sujeitas a ordem judicial de bloqueio poderão '
        'ser restringidas conforme a lei.</p></div>'

        + '<div class="notice legal"><span class="eyebrow">Direitos autorais</span>'
        '<h2>Encontrou conteúdo que viola direitos autorais?</h2>'
        '<p>Consulte as orientações oficiais e os canais de atendimento disponíveis '
        'na tela de ajuda. Informe a fonte, o titular do direito e, quando houver, '
        'o número do processo ou da decisão judicial.</p>'
        '<a class="btn" href="/ajuda?tutorial=proteja-o-acesso">Abrir Ajudas e Links</a></div>'

        + '<div class="resellerCard"><h2>Revende o WhoVision?</h2>'
        '<p>Na área de revenda você ativa e renova acessos do plano mensal de 30 dias, '
        'organiza clientes, sub-dispositivos, Masters, Revendas, créditos, DNS e '
        'código do provedor. O painel não vende nem distribui listas.</p>'
        f'<a class="btn primary" href="{escape(panel_admin, quote=True)}">Entrar no painel</a></div>'

        + '</main><footer><p><strong>Domínio oficial:</strong> '
        + escape(panel_host if is_panel else app_host)
        + '. Painel administrativo em ' + escape(panel_host)
        + ' e aplicativo em ' + escape(app_host) + '.</p>'
        '<nav class="footerLinks" aria-label="Links oficiais">'
        f'<a href="{escape(panel_admin, quote=True)}">Área de revenda</a>'
        f'<a href="{escape(open_app, quote=True)}">Abrir o aplicativo</a>'
        f'<a href="{escape(download, quote=True)}">Baixar o aplicativo</a>'
        '<a href="/ajuda">Ajudas e Links</a></nav>'
        '<p>WhoVision · Clientes e dispositivos · Revendas e créditos · '
        'DNS e código do provedor · Listas e catálogo</p></footer>'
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
