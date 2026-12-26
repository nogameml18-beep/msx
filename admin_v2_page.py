"""Monthly admin shell. Existing authenticated APIs keep ownership and billing rules."""
import admin_pwa
import brand_assets
import help_page
from credits_page import DEVICE_IDENTIFIER_ATTRS, DEVICE_IDENTIFIER_JS
from mac_admin_password_page import SCRIPT as MAC_PASSWORD_SCRIPT

STYLE = """
:root{color-scheme:dark;--bg:#101016;--panel:#191923;--line:#333345;--muted:#aca9bb;--violet:#c9a8ff;--ink:#faf7ff;--strong:#743ec3;--green:#81e2ac;--amber:#ffe09b;--red:#ffb7c6;font:16px/1.5 system-ui,Arial,sans-serif}
*,*::before,*::after{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}[hidden]{display:none!important}button,input,select,textarea{font:inherit;color:inherit}button,a{touch-action:manipulation}input,select,textarea{min-width:0;width:100%;padding:9px 11px;background:#101017;border:1px solid #4b4a5e;border-radius:9px;min-height:44px}label{display:block;font-size:.89rem;color:#e0dbea;font-weight:600}label>input,label>select,label>textarea{margin-top:4px}
a{color:var(--violet)}button{min-height:44px;background:#222234;color:var(--ink);padding:8px 13px;border:1px solid #46445a;border-radius:9px;cursor:pointer;font-weight:650}button:disabled{opacity:.65;cursor:default}button.primary{background:#6d36b9;border-color:#995ed8;color:white}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible,textarea:focus-visible{outline:2px solid #e3c6ff;outline-offset:2px}
h1,h2,h3,p{margin:0}h1{font-size:clamp(1.5rem,4vw,2.2rem);line-height:1.15}h2{font-size:1.15rem}h3{font-size:1.05rem}.subtle,small{color:var(--muted)}small{font-size:.82rem}
.brand{display:inline-flex;align-items:center;gap:10px;font-size:1.3rem;line-height:1.3;font-weight:900;letter-spacing:-.035em;white-space:nowrap}.brand b{color:var(--violet)}.brandMark{width:40px;height:40px;flex:none;border-radius:10px}
#login{min-height:100vh;display:grid;place-items:center;padding:18px}.login-card{width:min(100%,430px)}
#app{display:grid;grid-template: "nav head" auto "nav main" 1fr / 207px minmax(0,1fr);min-height:100vh}.appHead{grid-area:head;border-bottom:1px solid var(--line);padding:14px clamp(16px,3.4vw,48px);display:flex;justify-content:space-between;align-items:center;gap:8px;min-width:0}.identity{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.mobileBrand{display:none}
#nav{grid-area:nav;position:sticky;top:0;height:100vh;align-self:start;display:flex;flex-direction:column;gap:9px;border-right:1px solid var(--line);padding:20px 13px;background:#15151f}.navBrand{padding:4px 10px 21px}
#nav button{display:flex;gap:10px;text-align:left;align-items:center;justify-content:flex-start;background:transparent;border-color:transparent;color:var(--muted)}#nav button[aria-current="page"]{color:#fff;background:#362650;border-color:#67498a}#nav button.activate{background:#703eb8;color:#fff;border-color:#9363c9}#nav button.activate[aria-current="page"]{background:#6732aa;border-color:#d3aaff}.navIcon{font-size:1.15em;font-weight:800;line-height:1}
main{grid-area:main;width:min(1150px,100%);padding:24px clamp(16px,3.4vw,48px) 55px;margin:0 auto;min-width:0}.stack{display:grid;gap:15px}.pageHead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}.pageHead p{color:var(--muted);margin-top:5px}.card{background:var(--panel);padding:clamp(14px,2.6vw,24px);border:1px solid var(--line);border-radius:15px}.balance{background:radial-gradient(ellipse at top right,#3f2564 0%,#211935 56%,#1b1a27 100%);border-color:#55406e}.balance strong{display:block;font-size:2rem;margin:3px 0;line-height:1.2}.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.metric{min-width:0;min-height:94px;text-align:left;display:flex;flex-direction:column;justify-content:center;gap:4px;overflow-wrap:anywhere;padding:11px}.metric strong{font-size:1.45rem}.metric[data-filter="active"] strong{color:var(--green)}.metric[data-filter="soon"] strong{color:var(--amber)}.metric[data-filter="expired"] strong{color:var(--red)}
.inline,.tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px}.recent{display:grid;gap:4px;margin-top:10px}.recent button{display:flex;justify-content:space-between;align-items:center;text-align:left;gap:8px;background:transparent;border-color:transparent;padding-inline:6px;min-width:0}.recent button+button{border-top-color:var(--line)}.recent span{overflow-wrap:anywhere}.recent .badge{flex-shrink:0}
.form{display:grid;gap:13px;max-width:620px}.form .primary{width:100%}.form details{border:1px solid var(--line);border-radius:9px;padding:8px 12px}.form details>label{margin-top:8px}summary{cursor:pointer;min-height:32px;display:list-item;padding:4px 0}.filterbar{display:flex;gap:6px;overflow-x:auto;padding:4px 3px 6px}.filterbar button{flex:0 0 auto;font-size:.86rem;padding-inline:11px;border-radius:100px}.filterbar button[aria-pressed="true"],.switch button[aria-pressed="true"]{background:#513376;border-color:#a274d2;color:white}
.clients{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}.client{min-width:0}.client h2{overflow-wrap:anywhere}.clientHead{display:flex;justify-content:space-between;align-items:flex-start;gap:6px}.badge{display:inline-block;border-radius:999px;background:#282338;border:1px solid #504660;padding:2px 7px;font-size:.75rem;color:#eee3ff;white-space:nowrap}.badge[data-status="active"]{color:var(--green)}.badge[data-status="expired"],.badge[data-status="blocked"]{color:var(--red)}.badge[data-status="soon"]{color:var(--amber)}.clientIdentity{margin:7px 0}.clientActions{display:grid;grid-template-columns:1.3fr 1fr 1fr 44px;gap:6px;margin-top:11px}.clientActions button{padding-inline:5px;font-size:.83rem}.mono{font-family:ui-monospace,Consolas,monospace;font-size:.8rem}.copyMac{min-height:36px;padding:4px 7px;font-family:inherit;font-size:.77rem}.pager{display:flex;align-items:center;justify-content:center;gap:8px;margin:12px 0}.empty{border:1px dashed var(--line);padding:16px;border-radius:12px;color:var(--muted)}
.switch{display:flex;gap:7px}.rows{display:grid;gap:8px}.entry{border-bottom:1px solid var(--line);padding:8px 2px;overflow-wrap:anywhere}.entry strong{display:block}.historyFilters{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
dialog{border-radius:14px;border:1px solid #655378;color:var(--ink);background:var(--panel);width:min(92vw,460px);max-height:85vh;padding:18px;overflow:auto}dialog::backdrop{background:rgba(4,3,9,.76)}dialog h2{margin:0 0 7px}dialog .actions{display:flex;gap:7px;flex-wrap:wrap;margin-top:13px}dialog .form{margin:0}#toast{position:fixed;bottom:16px;right:16px;max-width:min(92vw,460px);padding:11px 15px;z-index:20;border-radius:9px;border:1px solid #7f5da9;background:#372650;color:white;box-shadow:0 8px 24px #08040e99}#toast:empty{display:none}[data-error]{color:var(--red)}
@media(max-width:900px){.clients{grid-template-columns:minmax(0,1fr)}}@media(max-width:700px){#app{display:grid;grid-template:"head" auto "main" 1fr / minmax(0,1fr)}.appHead{padding:9px 16px}.mobileBrand{display:inline-flex}.identity{font-size:.83rem}.navBrand{display:none}#nav{position:fixed;z-index:10;inset:auto 0 0;height:auto;flex-direction:row;justify-content:space-around;padding:5px 6px calc(5px + env(safe-area-inset-bottom,0px));border:0;border-top:1px solid var(--line);gap:4px}#nav button{flex:1;justify-content:center;flex-direction:column;gap:3px;text-align:center;font-size:.76rem;padding:6px 3px;min-height:48px}.navIcon{font-size:1.22em}main{padding-bottom:calc(83px + env(safe-area-inset-bottom,0px))}#toast{bottom:calc(73px + env(safe-area-inset-bottom,0px));right:8px} .appHead small.identity{display:none}}

/* Premium administration: no external assets, no changes to API or billing. */
:root{--bg:#0b0d15;--panel:#151824;--line:#2c3040;--muted:#b1b5c7;--violet:#c6acff;--ink:#f6f5fb;--strong:#7447cc;--green:#92e4b3;--amber:#ffd48b;--red:#ffacbd;font-size:16px}
body{background:var(--bg);font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
button{transition:background-color .15s,border-color .15s;color:var(--ink);background:#222637;border-color:#3b4053}
html:not(.canInstall) [data-install]{display:none}
@media(display-mode:standalone){[data-install]{display:none}}
button.primary{background:#7040c5;border-color:#996cf0}
button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible,textarea:focus-visible{outline:2px solid #c6acff;outline-offset:3px}
input,select,textarea{background:#0e111c;border-color:#454b60;border-radius:10px}
input::placeholder{color:#959aae}label{color:#e8e6f2}
h1{font-size:clamp(1.65rem,3vw,2rem);letter-spacing:-.04em}h2{letter-spacing:-.02em}
#app{grid-template:"nav head" auto "nav main" 1fr / 224px minmax(0,1fr)}
#nav{background:#11131e;padding:22px 14px;gap:6px}
.navBrand{padding:9px 10px 24px}.navBrand small{display:block;margin-top:5px;font-size:.65rem;letter-spacing:.12em;font-weight:700}
.brand{font-size:1.42rem;letter-spacing:-.06em}
#nav button{border-radius:11px;padding:10px 12px;min-height:48px}
#nav button[aria-current="page"]{background:#2d2149;border-color:#7252b5;color:#fff}
#nav button.activate{background:#6640b4;border-color:#9067d5}
.appHead{background:#11131e;padding:12px clamp(18px,3vw,40px);min-height:65px}
.account{display:flex;flex:1;min-width:0;align-items:center;gap:12px}
.accountRole{font-size:.78rem;color:#e6dbff;font-weight:700;background:#2d2244;border:1px solid #574079;border-radius:999px;padding:4px 10px;white-space:nowrap}
.identity{display:block;color:var(--muted)}
#logout{margin-left:auto;padding:7px 16px}
#profileBtn{margin-left:auto;display:grid;place-items:center;width:44px;height:44px;min-height:44px;padding:0;border-radius:50%}
.profileHead{display:grid;gap:2px}.profileHead strong{font-size:1.05rem}
.profileLogout{display:flex;align-items:center;gap:8px;justify-content:center;width:100%}
main{width:min(1340px,100%);padding:26px clamp(18px,3vw,40px) 48px}
.stack{gap:18px}.crumb{color:var(--muted)}.stepNum{width:34px;height:34px;border:1px solid var(--line);border-radius:50%;display:grid;place-items:center;font-weight:700}.macSegs{display:flex;align-items:center;gap:6px}.macSegs input{text-align:center;text-transform:uppercase;font-family:ui-monospace,Consolas,monospace;font-size:1.05rem;padding:14px 4px;min-width:0}.macSegs span{color:var(--muted)}.pageHead{align-items:center}.pageHead p{font-size:.92rem}
.card{border-radius:18px;padding:clamp(14px,2vw,23px);box-shadow:0 3px 12px #05070d26}
.dashboardOverview{display:grid;grid-template-columns:minmax(190px,.85fr) minmax(0,2.15fr);gap:14px;align-items:stretch}
.balance{display:flex;flex-direction:column;justify-content:space-between;gap:20px;min-width:0;min-height:180px;background:linear-gradient(145deg,#292044,#1a182a 65%);border-color:#5d448a}
.sectionLabel{display:block;color:#d0bfff;letter-spacing:.1em;font-size:.67rem;font-weight:750;margin-bottom:9px}
.balance strong{font-size:clamp(1.65rem,3vw,2.5rem);overflow-wrap:anywhere;letter-spacing:-.045em}
.dashboardStats{min-width:0;display:flex;flex-direction:column;gap:10px}
.sectionHead{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.sectionHead small{font-size:.78rem}
.metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;flex:1}
.metric{background:#171b29;border:1px solid #34394d;border-top:2px solid #777c9b;border-radius:12px;min-height:104px;padding:12px;justify-content:space-between;gap:3px}
.metric .metricLabel{font-size:.82rem;font-weight:700;line-height:1.25}.metric strong{font-size:1.75rem;line-height:1.2;font-variant-numeric:tabular-nums;letter-spacing:-.04em}
.metric small{font-size:.7rem;line-height:1.3}
.metric[data-filter="active"]{border-top-color:#69b98d}.metric[data-filter="soon"]{border-top-color:#dbac65}
.metric[data-filter="expired"],.metric[data-filter="blocked"]{border-top-color:#ce7082}.metric[data-filter="blocked"] strong{color:var(--red)}
.metric[data-filter="all"]{border-top-color:#a488e8}.metric[data-filter="all"] strong{color:var(--violet)}
.recent{gap:0}.recent button{padding:12px 8px;border-radius:7px}.recent button+button{border-radius:0;border-top-color:var(--line)}
.searchCard{display:grid;gap:12px;padding:16px}.searchFields{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:12px}
.searchFields>label:only-child{grid-column:1/-1}.filterbar{flex-wrap:wrap;overflow:visible;padding:3px 0;gap:7px}
.filterbar button{min-height:40px;padding:6px 13px}.filterbar button[aria-pressed="true"],.switch button[aria-pressed="true"]{background:#48316d;border-color:#ab87ef}
.resultCount{padding:0 2px 8px;font-size:.86rem}
.client{padding:16px;min-width:0}.clientHead h2{font-size:1.04rem;line-height:1.35}.clientIdentity{margin:9px 0}
.badge{font-size:.72rem;background:#262536;border-color:#47445e;padding:3px 8px}
.badge[data-status="active"]{background:#16312a;border-color:#37664f}
.badge[data-status="soon"]{background:#3b2f1c;border-color:#70542c}
.badge[data-status="expired"],.badge[data-status="blocked"]{background:#392331;border-color:#78465a}
.clientActions{border-top:1px solid var(--line);padding-top:12px;margin-top:12px;grid-template-columns:minmax(0,1.5fr) minmax(0,.9fr) minmax(0,1.15fr) 44px}
.clientActions button{font-size:.8rem;line-height:1.25;min-width:0}
.form{max-width:680px}.form .primary{min-height:48px}.secondaryLink{display:flex;flex-direction:column;gap:3px;max-width:680px}.secondaryLink a{font-weight:700}
.switch{width:fit-content;max-width:100%;padding:4px;background:#111520;border:1px solid var(--line);border-radius:13px}.switch button{border-radius:9px;border-color:transparent;background:transparent}
.rows .entry{background:#111521;border:1px solid var(--line);border-radius:12px;padding:12px;display:grid;gap:5px}.entry .actions{margin-top:5px}
.empty{grid-column:1/-1}dialog{background:#191c2b;border-color:#655384;border-radius:18px;padding:20px;box-shadow:0 18px 70px #0008;max-height:85vh}
#login{background:radial-gradient(ellipse at 50% 0%,#25203c 0%,#0b0d15 60%)}.login-card{padding:28px;gap:20px;border-color:#453660;box-shadow:0 14px 48px #0005}
@media(hover:hover){button:not(:disabled):hover{border-color:#9276cc;background:#30304a}button.primary:not(:disabled):hover{background:#8053d8}#nav button.activate:hover{background:#8053d8}}
@media(max-width:1100px){.dashboardOverview{grid-template-columns:minmax(0,1fr)}.balance{min-height:132px;gap:10px;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center}.balance>small{grid-column:1/-1}.balance strong{margin:0}.clients{grid-template-columns:minmax(0,1fr)}}
@media(max-width:700px){#app{grid-template:"head" auto "main" 1fr / minmax(0,1fr)}.appHead{padding:10px 14px;min-height:60px}.appHead .account{justify-content:flex-end}.accountRole{font-size:.67rem;padding:4px 7px}.appHead .identity{display:none}.mobileBrand{font-size:1.2rem}#logout{padding:5px 10px;font-size:.83rem;min-height:44px}#nav{padding:5px 6px calc(5px + env(safe-area-inset-bottom,0px));gap:4px;height:auto;box-shadow:0 -5px 24px #05060c55}#nav button{min-height:51px;padding:5px 3px;font-size:.76rem;gap:3px;min-width:0}main{padding:19px 14px calc(88px + env(safe-area-inset-bottom,0px))}.pageHead{gap:8px}.pageHead>.primary{min-height:42px}.stack{gap:13px}.dashboardOverview{gap:12px}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{min-height:97px;padding:10px}.metric strong{font-size:1.55rem}.metric small{font-size:.72rem}.searchFields{grid-template-columns:minmax(0,1fr);gap:10px}.searchCard{padding:13px}.filterbar button{min-height:44px;padding-inline:10px}.clientActions{grid-template-columns:minmax(0,1.45fr) minmax(0,.85fr) minmax(0,1.05fr) 44px;gap:5px}.client{padding:13px}.recent button{padding:10px 3px}.recent small{font-size:.75rem}.login-card{padding:23px}}
@media(max-width:355px){.mobileBrand{font-size:1.1rem}.accountRole{font-size:.65rem;padding:3px 6px}.clientActions{grid-template-columns:repeat(2,minmax(0,1fr))}.clientActions button{min-height:44px}.balance{min-height:120px}}
@media(prefers-reduced-motion:reduce){button{transition:none}}


/* Editorial polish: strong grid hierarchy, intentional accent and real analytics. */
.topContext{display:flex;align-items:center;gap:9px;font-size:.78rem;color:var(--muted);white-space:nowrap}
.contextMark{display:grid;place-items:center;width:31px;height:31px;background:#24203c;border:1px solid #4c396e;border-radius:9px;color:#c6acff;font-size:1.2rem}
.topContext b{display:block;color:#f1edf9;font-size:.9rem;font-weight:700}
.appHead{gap:18px}.appHead .account{justify-content:flex-end;gap:10px;min-width:0}
.pageKicker{display:block;margin-bottom:4px;font-size:.65rem;letter-spacing:.13em;font-weight:750;color:#b59ae8}
.pageHead h1{font-size:clamp(1.7rem,3.3vw,2.28rem);font-weight:760}
#nav button[aria-current="page"]{box-shadow:inset 3px 0 0 #b28aff}
.balance{position:relative;overflow:hidden;background:radial-gradient(circle at 100% 0%,#6042a0 0,transparent 55%),linear-gradient(140deg,#3b2465,#201833 75%);border-color:#7455a9;isolation:isolate}
.balance:before,.balance:after{content:"";position:absolute;border:1px solid #bda4ff26;border-radius:50%;width:190px;height:190px;right:-70px;top:-72px;z-index:-1;pointer-events:none}
.balance:after{width:230px;height:230px;right:-95px;top:-95px}
.balance strong{font-weight:760;color:#fff}
.planChip{align-self:flex-start;width:fit-content;display:inline-flex;gap:6px;align-items:center;background:#ffffff12;border:1px solid #cab8ef42;border-radius:999px;padding:6px 10px;color:#e7dafb;font-size:.73rem;max-width:100%;font-weight:600}
.planChip span{color:#bce8c7;font-size:.62rem}
.metric{min-height:112px;background:linear-gradient(160deg,#1b1e2e,#151824);border-top-width:1px}
.metricTop{display:flex;align-items:flex-start;justify-content:space-between;gap:5px;width:100%;color:#ededf6}
.metricIcon{flex:0 0 auto;color:var(--muted)}
.metric[data-filter="active"] .metricIcon{color:var(--green)}.metric[data-filter="soon"] .metricIcon{color:var(--amber)}
.metric[data-filter="expired"] .metricIcon,.metric[data-filter="blocked"] .metricIcon{color:var(--red)}
.metric[data-filter="all"] .metricIcon{color:var(--violet)}
.metric strong{font-weight:760}.metric small{font-weight:500}
.dashboardLower{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(0,1fr);gap:14px;align-items:start}
.distributionCard{min-width:0}.distributionCard .sectionHead{align-items:flex-start;flex-wrap:nowrap}
.analyticsIcon{border:1px solid #5a467e;border-radius:9px;padding:3px 10px;color:#d5bbff;background:#28203c;font-weight:750;font-size:1.2rem}
.platformChart{display:grid;gap:15px;margin-top:18px}
.platformLabel{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;color:#e9e8ef;font-size:.84rem}
.platformLabel b{font-variant-numeric:tabular-nums;color:#d5bfff;font-size:.9rem}
.chartTrack{height:7px;border-radius:99px;background:#272b3a;overflow:hidden}
.chartTrack span{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#9062e4,#c4a1ff)}
.clientName{display:flex;align-items:center;gap:10px;min-width:0}.clientAvatar{display:grid;place-items:center;width:35px;height:35px;flex-shrink:0;color:#d7c5ff;background:#2d2345;border:1px solid #5d477d;border-radius:11px;font-size:.9rem;font-weight:750}
.clientHead{align-items:center}.clientHead h2{min-width:0}
.clientActions .primary{background:#6741b5}
#funds .rows .entry{border-left:3px solid #6e4faa}
@media(max-width:1100px){.dashboardLower{grid-template-columns:minmax(0,1fr)}.topContext{font-size:.7rem}.appHead{gap:10px}.balance .planChip{grid-column:1/-1}}
@media(max-width:700px){.topContext{display:none}.appHead{gap:7px}.appHead .account{gap:0}.pageKicker{font-size:.61rem}.metric{min-height:108px}.metricIcon{width:16px;height:16px}#nav button[aria-current="page"]{box-shadow:inset 0 2px 0 #b28aff}.dashboardLower{gap:12px}}


/* Client workspace: one screen for identity, contact, catalog and security. */
.clientOpen{background:transparent;border:0;padding:0;min-height:48px;text-align:left;max-width:100%;border-radius:10px;min-width:0}
.clientOpenText{display:flex;flex-direction:column;gap:3px;min-width:0;overflow-wrap:anywhere}
.clientOpenText b{font-size:1.04rem;line-height:1.3}.clientOpenText small{color:var(--violet);font-size:.75rem;font-weight:600}
.clientOpen:not(:disabled):hover{background:#242034}
.detailTrail{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.detailTrail button{background:transparent;border-color:var(--line);font-size:.88rem}
.detailHero{background:radial-gradient(ellipse at 100% 0,#423067 0,transparent 57%),#191b2a;border-color:#564476;display:grid;gap:18px}
.detailHeroTop{display:flex;align-items:center;gap:13px;min-width:0}.detailAvatar{width:64px;height:64px;border-radius:18px;background:#47346c;border:1px solid #8967c1;color:#f0e8ff;display:grid;place-items:center;font-size:1.7rem;font-weight:800;flex-shrink:0}
.detailHeroName{min-width:0;flex:1}.detailHeroName h1{font-size:clamp(1.5rem,3vw,2rem);overflow-wrap:anywhere;margin:1px 0 7px}.detailHeroName .inline{gap:6px}.detailHeroAction{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.detailFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:9px}.detailFacts>div{min-width:0;padding:12px;background:#111420b3;border:1px solid #3b354f;border-radius:11px;display:flex;flex-direction:column;gap:6px;overflow-wrap:anywhere}.detailFacts b{font-size:.93rem;font-weight:700}.detailFacts .mono{font-size:.82rem}.detailFacts small{font-size:.75rem}.detailFacts .copyMac{min-height:36px}
.detailWarning{color:var(--amber);font-size:.85rem}.detailColumns{display:grid;grid-template-columns:minmax(0,.95fr) minmax(0,1.05fr);gap:15px;align-items:start}.detailLeft{min-width:0}
.detailSection{min-width:0;display:grid;gap:16px}.detailSection .sectionLabel{margin-bottom:3px}.detailSection .subtle{font-size:.84rem;margin-top:4px}
.detailSection .form{max-width:none;gap:14px}.detailSection textarea{resize:vertical;min-height:82px}
.detailSaveRow{display:flex;gap:8px;align-items:center;justify-content:flex-end;flex-wrap:wrap}.detailSaveRow p{font-size:.85rem;color:var(--muted);flex:1}.detailSaveRow .primary{width:auto;min-width:142px}
.detailSecurityActions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.detailSecurityActions .dangerAction{grid-column:1/-1;color:var(--red);border-color:#75465c;background:#362332}
.checkRow{display:flex;gap:9px;align-items:center}.checkRow input{width:auto;min-height:auto;flex-shrink:0}.appConfigNote{border:1px solid #4c3b6a;border-radius:11px;padding:10px 12px;background:#221c36;color:#e2d9f1;font-size:.85rem;line-height:1.45}
.playlistSection>.sectionHead{align-items:flex-start}.playlistSection>.sectionHead h2{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.playlistPrivacy{display:flex;gap:8px;align-items:flex-start;background:#221c36;border:1px solid #4c3b6a;border-radius:11px;padding:10px 12px;color:#ceb4ff}.playlistPrivacy small{font-size:.78rem;line-height:1.45;color:#e2d9f1}
.clientQuickActions{grid-template-columns:repeat(3,minmax(0,1fr))!important}.clientQuickActions button{white-space:normal;min-height:44px}.playlistManager{width:min(760px,94vw);max-height:88vh;overflow:auto}.listManagerHero{padding:15px;background:linear-gradient(140deg,#302046,#181421);border:1px solid #5d467c;border-radius:15px;display:grid;gap:5px}.listManagerHero strong{font-size:1.18rem;overflow-wrap:anywhere}.listManagerToolbar{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px}.playlistAccess{margin:6px 0;border:1px solid #504063;border-radius:12px;padding:10px;background:#100e17}.playlistAccess summary{cursor:pointer;font-weight:700;color:#d9bcff}.playlistAccess[data-access-index] [data-access-body]{display:grid;gap:7px}.accessField{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 8px;padding:9px;background:#1b1725;border:1px solid #3d324e;border-radius:8px;min-width:0}.accessField small{grid-column:1/-1;color:#bba8d3;letter-spacing:.04em}.accessField .sourceValue{overflow-wrap:anywhere;word-break:break-word;font-size:.87rem;user-select:text;min-width:0}.accessField button{padding:4px 8px;min-height:34px;font-size:.77rem}.messageDialog{width:min(530px,94vw)}.messageCard{display:grid;gap:11px;padding:16px;background:linear-gradient(145deg,#241936,#15121c);border:1px solid #60457f;border-radius:15px}.messageCard strong{font-size:1.18rem}.messageCard textarea{resize:vertical;min-height:124px;line-height:1.5;background:#100e17;color:#f5efff}.messageActions{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}.messageActions button{min-height:46px}.waAction{background:#163d2c;color:#8df5ad;border-color:#398358;display:flex;align-items:center;justify-content:center;gap:7px}.waAction svg{width:22px;height:22px;flex-shrink:0}
.clientPremium{background:linear-gradient(150deg,#201a2e,#14121c 65%);border-color:#4a3c60;border-radius:18px;padding:16px;box-shadow:0 8px 26px #08060d36}.clientPremium .clientHead{align-items:center;gap:10px}.clientPremium .clientName{display:flex;align-items:center;gap:11px;min-width:0}.clientPremium .clientOpenText b{font-size:1.07rem}.clientStatus{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;flex-shrink:0}.clientStatus i{width:7px;height:7px;background:currentColor;border-radius:50%}.clientFacts{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.7fr);gap:8px;margin:12px 0}.clientFacts>div{min-width:0;display:flex;flex-direction:column;justify-content:center;gap:5px;padding:11px;background:#100e18;border:1px solid #372e47;border-radius:11px}.clientFacts small{font-size:.68rem;letter-spacing:.045em;color:#b9a9d2;font-weight:650}.clientFacts b{overflow-wrap:anywhere;font-size:.92rem;color:#f4efff}.clientFacts .clientListNumber{font-size:1.37rem;color:#d0afff;font-variant-numeric:tabular-nums}.clientMacFact{grid-column:1/-1}.clientMacFact>div{display:flex;align-items:center;justify-content:space-between;gap:6px;min-width:0}.clientMacFact .mono{font-size:.92rem;overflow-wrap:anywhere}.clientMacFact .copyMac{flex-shrink:0;min-height:34px}.clientValidity{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:12px;flex-wrap:wrap}.clientPrimaryActions{display:grid;grid-template-columns:minmax(0,1fr) 48px;gap:8px}.clientPrimaryActions button{min-height:48px;border-radius:11px}.premiumEdit{display:flex;align-items:center;justify-content:center;gap:8px;font-weight:750;background:linear-gradient(125deg,#6540ba,#8256d0)!important;border-color:#a67ae9!important}.clientPrimaryActions svg{width:20px;height:20px;flex-shrink:0}.clientTrashAction{display:grid;place-items:center;background:#361d28;color:#ff9bab;border-color:#784157}.clientTrashAction:hover{background:#502332!important;border-color:#e48098!important}.clientQuickActions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) 42px;gap:6px;margin-top:8px}.clientQuickActions button{padding:6px 3px;font-size:.78rem;min-height:40px;white-space:nowrap}.trashTop{background:#251a2d;border-color:#6c527d}.trashEntry{padding:13px!important;gap:8px!important}.trashEntry strong{overflow-wrap:anywhere}@media(max-width:355px){.clientPremium{padding:12px}.clientQuickActions{grid-template-columns:repeat(2,minmax(0,1fr))}.clientMacFact .mono{font-size:.83rem}}
.importNotice,.importFailure,.importProgress,.importOptions{display:grid;gap:7px;padding:12px;border:1px solid #49385f;border-radius:12px;background:#181424;min-width:0;overflow-wrap:anywhere}.importNotice{border-color:#67528b}.importFailure{background:#251a22;border-color:#693d4b}.importFailure strong{color:#ffd2d9}.importFailure details,.importOptions{font-size:.85rem}.importFailure details summary,.importOptions summary{cursor:pointer;color:#e7d6ff;font-weight:650}.importFailure details small{display:block;margin-top:8px}.importProgress progress{width:100%;height:8px;accent-color:#a879ef}.importProgress small,.importNotice small,.importFailure small{line-height:1.45}.importOptions[open] summary{margin-bottom:8px}
.playlistEntry{gap:8px!important;padding:14px!important;border-left:3px solid #8060be!important}.playlistTitle{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}.playlistTitle strong{min-width:0;overflow-wrap:anywhere}.playlistActions{margin-top:7px;gap:6px}.playlistActions button{font-size:.8rem;padding:7px 10px;min-height:44px}
@media(max-width:1100px){.detailColumns{grid-template-columns:minmax(0,1fr)}.detailHeroTop{flex-wrap:wrap}.detailHeroAction{margin-left:auto}}
.navShort{display:none}
.settingsGrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
.providerCode{font-family:ui-monospace,Consolas,monospace;font-size:clamp(2rem,7vw,3.1rem);font-weight:800;letter-spacing:.06em;line-height:1.15;overflow-wrap:anywhere;color:#fff}
.codeFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:9px}
.codeFacts>div{min-width:0;padding:11px;background:#111420b3;border:1px solid #3b354f;border-radius:11px;display:flex;flex-direction:column;gap:5px;overflow-wrap:anywhere}
.aliasChips{display:flex;flex-wrap:wrap;gap:6px}
.connectSteps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.connectStep{min-width:0;padding:13px;background:#111521;border:1px solid var(--line);border-radius:12px;display:grid;gap:6px;align-content:start;overflow-wrap:anywhere}
.stepNum{display:grid;place-items:center;width:28px;height:28px;border-radius:50%;background:#513376;border:1px solid #a274d2;color:#fff;font-weight:800}
.serverRow{display:grid;gap:8px}
.serverHead{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap}
.serverUrl{font-family:ui-monospace,Consolas,monospace;font-size:.86rem;overflow-wrap:anywhere;color:#e6dbff}
.serverActions{display:flex;flex-wrap:wrap;gap:6px}
.serverActions button{font-size:.83rem;padding:7px 11px}
button.danger{color:var(--red);border-color:#75465c;background:#362332}
.settingsForms{display:grid;gap:14px}
@media(max-width:900px){.settingsGrid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:700px){.navFull{display:none}.navShort{display:inline}#nav button{font-size:.68rem;padding:5px 1px;gap:2px}.connectSteps{grid-template-columns:minmax(0,1fr)}.serverActions button{flex:1 1 auto}}
@media(max-width:700px){.detailHero{gap:13px;padding:14px}.detailTrail small{display:none}.detailAvatar{width:48px;height:48px;border-radius:13px;font-size:1.25rem}.detailHeroName h1{font-size:1.5rem}.detailHeroTop{gap:10px}.detailHeroAction{width:100%;margin:0;display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr)}.detailHeroAction button{padding:7px 8px;font-size:.86rem}.detailFacts{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.detailFacts>div:first-child{grid-column:1/-1}.detailFacts>div{padding:10px;min-height:65px}.detailFacts .mono{font-size:.87rem}.detailColumns{gap:12px}.detailSection{gap:13px;padding:14px}.detailSaveRow .primary{width:100%}.playlistSection>.sectionHead>.primary{width:100%}.playlistActions button{flex:1 1 100px}.playlistTitle .badge{font-size:.65rem}.detailSecurityActions button{font-size:.82rem}}


/* Premium administrative surfaces: compact, responsive and accessible. */
.clientPremium{padding:14px!important;gap:10px!important;border-radius:18px;background:linear-gradient(135deg,#211b30,#15151f 65%)}
.clientFacts{gap:7px!important}.clientFacts>div{padding:9px 10px!important;border-radius:11px!important}.clientFacts small{font-size:.68rem!important}.clientFacts b{font-size:.94rem!important}.clientFacts .clientListNumber{font-size:1.3rem!important}.clientValidity{margin:0!important}
.clientPrimaryActions,.clientQuickActions{gap:7px!important}.clientQuickActions button{font-size:.82rem}
.playlistManager{max-height:calc(100dvh - 24px);padding:14px;width:min(720px,calc(100vw - 24px));overflow:auto}
.playlistManager .form{max-width:none;gap:10px}.playlistManager #operationTitle{position:sticky;top:-14px;margin:-14px -14px 0;padding:14px;background:#191722;z-index:2;border-bottom:1px solid #3b314c}
.playlistManager .actions:last-child{position:sticky;bottom:-14px;background:#191722;padding:9px;margin:0 -14px -14px;border-top:1px solid #3b314c;z-index:2}
.listManagerHero{padding:12px;gap:2px;grid-template-columns:minmax(0,1fr) auto;align-items:center}.listManagerHero .sectionLabel{grid-column:1/-1}.listManagerHero strong{font-size:1.05rem}.listManagerHero .mono{grid-column:1}.listManagerHero #managerListCount{grid-column:2;grid-row:2/4;font-size:.78rem}
.playlistEntry{padding:11px!important;gap:7px!important;border:1px solid #454052!important;border-left:3px solid #9872d3!important;border-radius:14px;background:#171622}
.playlistMeta{display:flex;gap:6px;flex-wrap:wrap;align-items:center}.playlistMeta>span{background:#242033;border-radius:7px;padding:3px 7px;font-size:.74rem;color:#d5c5ec}
.playlistAccess{padding:8px!important;margin:1px 0!important;border-radius:10px;background:#12111b}.playlistAccess summary{min-height:32px;font-size:.88rem}.playlistAccess[data-access-index] [data-access-body]{gap:5px}
.accessField{padding:7px 9px!important;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:2px 9px;background:#1d1a29;border:1px solid #383344}
.accessField small{grid-column:1;font-size:.69rem;letter-spacing:0}.accessField .sourceValue{grid-column:1;font-size:.83rem;line-height:1.4;word-break:normal;overflow-wrap:anywhere}
.accessField button{grid-column:2;grid-row:1/3;align-self:center;min-height:44px!important;padding:5px 9px;white-space:nowrap}
.accessField.accessUrl{grid-template-columns:minmax(0,1fr) auto}.accessField.accessUrl .sourceValue{grid-column:1/-1;grid-row:2;white-space:nowrap;overflow-x:auto;overflow-wrap:normal;word-break:normal;max-width:100%;padding:5px 0;scrollbar-width:thin}.accessField.accessUrl button{grid-row:1;min-height:36px!important}
.playlistActions{display:grid!important;grid-template-columns:repeat(auto-fit,minmax(105px,1fr));gap:6px}.playlistActions button{font-size:.77rem;padding:7px 6px;white-space:normal}.playlistActions [data-delete-playlist]{color:#ffb7c6;border-color:#744455;background:#2d1b27}
.resellerNetwork{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}.resellerPremium{display:grid;gap:12px;padding:14px;border:1px solid #494057;background:linear-gradient(135deg,#231c32,#161620 70%);border-radius:16px;min-width:0}
.resellerTop{display:flex;align-items:center;gap:9px;min-width:0;flex-wrap:wrap}.resellerTop strong{min-width:0;overflow-wrap:anywhere;flex:1;font-size:1.06rem}.resellerAvatar{display:grid;place-items:center;width:40px;height:40px;flex:0 0 40px;border-radius:12px;background:#35264d;color:#e5cbff;font-weight:800}
.resellerBalance{display:grid;grid-template-columns:repeat(auto-fit,minmax(116px,1fr));gap:7px}.resellerBalance>div{padding:10px;border:1px solid #3b314d;border-radius:10px;background:#15131e;display:grid;gap:2px;min-width:0}.resellerBalance b{font-size:1.25rem;overflow-wrap:anywhere;color:#e5d2ff}.resellerBalance small{font-size:.72rem}
.resellerMainActions{display:flex;flex-wrap:wrap;gap:7px;min-width:0}.resellerMainActions>*{flex:1 1 auto;min-width:0}.resellerMainActions details{position:relative}.resellerMainActions summary{cursor:pointer;display:flex;justify-content:center;align-items:center;min-height:44px;border:1px solid #8462bb;border-radius:9px;padding:7px 12px}.resellerMainActions details a{margin-top:6px}.resellerMainActions a{display:flex;justify-content:center;align-items:center;min-height:44px;text-decoration:none;border:1px solid #8462bb;background:#51338a;border-radius:9px;color:white;font-weight:700;padding:7px 12px}.resellerCreditActions{display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:6px}.resellerCreditActions button{font-size:.78rem;padding:6px}
.resellerLinks{display:flex;gap:8px;flex-wrap:wrap}.resellerLinks a{text-decoration:none;border:1px solid #41374e;padding:10px 12px;border-radius:9px;color:#d8c2f3;background:#191622;font-size:.82rem}
/* Janela de sincronização premium: vidro fosco, entrada/saída suaves, sem cobrir a navegação. */
#syncCenter{position:fixed;z-index:25;right:calc(16px + env(safe-area-inset-right,0px));bottom:calc(18px + env(safe-area-inset-bottom,0px));width:min(390px,calc(100vw - 32px));border:1px solid #a987e066;border-radius:20px;background:linear-gradient(150deg,#3a2563d9,#1b1729e6 62%,#14121fee);-webkit-backdrop-filter:blur(18px) saturate(1.5);backdrop-filter:blur(18px) saturate(1.5);box-shadow:0 18px 54px #05030d99,inset 0 1px 0 #ffffff1f;padding:14px 16px;max-height:min(65dvh,560px);overflow:auto;overscroll-behavior:contain;scrollbar-width:none;transition:opacity .38s ease,transform .45s cubic-bezier(.22,1,.36,1),width .38s ease,bottom .45s cubic-bezier(.22,1,.36,1),right .45s cubic-bezier(.22,1,.36,1),padding .38s ease;animation:syncIn .5s cubic-bezier(.22,1,.36,1)}
#syncCenter::-webkit-scrollbar{display:none}
@keyframes syncIn{from{opacity:0;transform:translateY(22px) scale(.97)}to{opacity:1;transform:none}}
#syncCenter[data-leaving="true"]{opacity:0;transform:translateY(18px) scale(.97);pointer-events:none}
#syncCenter[data-collapsed="true"]{width:auto;max-width:calc(100vw - 24px);padding:9px 12px;border-radius:999px}
.playlistManager #syncCenter,.playlistManager #syncCenter[data-expanded="true"]{position:sticky;bottom:48px;right:auto;transform:none;width:100%;max-height:38vh;padding:11px 13px;margin-top:8px;z-index:3;animation:none}
#syncCenter[data-expanded="true"]{bottom:50%;right:50%;transform:translate(50%,50%);width:min(420px,calc(100vw - 32px));padding:20px}
.syncHead{display:flex;align-items:center;justify-content:space-between;gap:10px}.syncHead strong{font-size:.95rem;letter-spacing:.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.syncActions{display:flex;gap:6px;flex:0 0 auto}.syncActions button{padding:5px 11px;font-size:.78rem;min-height:36px;border-radius:999px;border:1px solid #a987e055;background:#ffffff12;color:#efe7ff;transition:background .25s ease,border-color .25s ease}.syncActions button:hover{background:#ffffff22;border-color:#a987e099}
.syncJob{display:grid;gap:5px;padding:11px 0 3px;border-top:1px solid #ffffff1a;margin-top:10px;animation:syncJobIn .45s cubic-bezier(.22,1,.36,1)}
@keyframes syncJobIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.syncJob small{font-size:.78rem;color:#cfc3e8;font-variant-numeric:tabular-nums}.syncJob[data-state="failed"] strong{color:var(--red)}.syncJob[data-state="ready"] strong{color:var(--green)}
.syncBar{position:relative;height:7px;border-radius:999px;background:#ffffff1c;overflow:hidden}
.syncBarFill{position:relative;height:100%;border-radius:inherit;background:linear-gradient(90deg,#7c4dff,#b388ff 55%,#e0b0ff);box-shadow:0 0 14px #9d6bff88;transition:width .7s cubic-bezier(.22,1,.36,1);overflow:hidden}
.syncBarFill::after{content:"";position:absolute;inset:0;background:linear-gradient(105deg,transparent 25%,#ffffff66 50%,transparent 75%);transform:translateX(-100%);animation:syncShimmer 1.7s ease-in-out infinite}
.syncBar[data-indeterminate="true"] .syncBarFill{width:38%!important;animation:syncSlide 1.5s ease-in-out infinite}
@keyframes syncShimmer{to{transform:translateX(100%)}}
@keyframes syncSlide{0%{transform:translateX(-110%)}55%{transform:translateX(185%)}100%{transform:translateX(185%)}}
.syncPulse{display:inline-block;width:9px;height:9px;border-radius:50%;background:#c9a6ff;margin-right:8px;vertical-align:1px;animation:syncPulse 1.9s ease-in-out infinite}@keyframes syncPulse{50%{box-shadow:0 0 0 8px #b28cff1f;opacity:.55}}
@media(max-width:700px){#syncCenter{bottom:calc(84px + env(safe-area-inset-bottom,0px));right:calc(12px + env(safe-area-inset-right,0px));left:calc(12px + env(safe-area-inset-left,0px));width:auto}#syncCenter[data-expanded="true"]{left:50%;right:auto;transform:translate(-50%,50%);width:calc(100vw - 24px)}#syncCenter[data-collapsed="true"]{left:auto}.playlistManager{max-height:calc(100dvh - 28px)}}
@media(prefers-reduced-motion:reduce){#syncCenter,.syncJob{animation:none;transition:none}.syncPulse,.syncBarFill,.syncBarFill::after{animation:none;transition:none}}

/* Monitoramento em tempo real: último card da Home, atualizado sem recarregar. */
.monitoringCard{background:radial-gradient(ellipse at 100% 0,#2e2150 0,transparent 55%),linear-gradient(150deg,#1d1a2c,#14131d 70%);border-color:#4d3d6e;border-radius:18px;box-shadow:0 10px 30px #08060d40}
.monitoringHead{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap}
.monitoringHead h2{font-size:1.3rem}
.monitoringTotalBox{display:flex;align-items:center;gap:9px;padding:10px 14px;border:1px solid #3f5c4c;border-radius:13px;background:#12241b}
.monitoringTotalBox strong{font-size:1.7rem;line-height:1;color:var(--green);font-variant-numeric:tabular-nums}
.monitoringDot{flex:0 0 auto;width:10px;height:10px;border-radius:50%;background:#3ddc97;box-shadow:0 0 0 4px #3ddc9722;animation:monitoringPulse 1.8s ease-in-out infinite}
@keyframes monitoringPulse{50%{box-shadow:0 0 0 8px #3ddc9714;opacity:.65}}
.monitoringList{display:grid;gap:10px;margin-top:16px}
.monitoringRow{display:grid;grid-template-columns:minmax(150px,.9fr) minmax(190px,1.35fr) minmax(280px,1.5fr);gap:14px;align-items:center;padding:13px 14px;border:1px solid #3b3450;border-left:3px solid #3ddc97;border-radius:14px;background:#151422;min-width:0}
.monitoringWho{display:flex;align-items:center;gap:10px;min-width:0}.monitoringWho>div{display:grid;gap:1px;min-width:0}
.monitoringWho b,.monitoringWhat b{overflow-wrap:anywhere}
.monitoringWhat{display:grid;gap:3px;justify-items:start;min-width:0}
.monitoringKind{border:1px solid #5d477d;border-radius:999px;padding:2px 8px;background:#2a2142;color:#e2cfff;font-size:.72rem;font-weight:750;white-space:nowrap}
.monitoringMeta{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:0}
.monitoringMeta>div{min-width:0;padding:8px 10px;border:1px solid #332c47;border-radius:10px;background:#100f19}
.monitoringMeta dt{color:var(--muted);font-size:.68rem;font-weight:700;letter-spacing:.05em;text-transform:uppercase}
.monitoringMeta dd{margin:2px 0 0;font-weight:700;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.monitoringEmpty{display:grid;gap:3px;justify-items:center;text-align:center;padding:26px 16px;border:1px dashed #4a4066;border-radius:14px;background:#12111c;color:#e9e2f7}
.monitoringError{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:14px;padding:11px 13px;border:1px solid #693d4b;border-radius:12px;background:#251a22;color:#ffd7de}
.monitoringError button{min-height:40px}
@media(max-width:900px){.monitoringRow{grid-template-columns:minmax(0,1fr) minmax(0,1.3fr)}.monitoringMeta{grid-column:1/-1}}
@media(max-width:700px){.monitoringRow{grid-template-columns:minmax(0,1fr);gap:10px}.monitoringMeta{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.monitoringMeta>div{padding:7px}.monitoringMeta dd{font-size:.85rem}.monitoringTotalBox{padding:8px 11px}.monitoringTotalBox strong{font-size:1.4rem}}
@media(prefers-reduced-motion:reduce){.monitoringDot{animation:none}}

/* Sub-dispositivos e perfis do cliente (até 4 + 4, sem crédito extra). */
.subCard{background:radial-gradient(ellipse at 0 0,#33255c 0,transparent 55%),linear-gradient(150deg,#1d1a2c,#14131d 75%);border-color:#4d3d6e}
.subSlots{display:flex;gap:6px;align-items:center}
.subSlot{width:26px;height:8px;border-radius:999px;background:#2b2742;border:1px solid #453a66}
.subSlot[data-on="true"]{background:linear-gradient(90deg,#7c4dff,#c39bff);border-color:#8f6fe8;box-shadow:0 0 10px #9d6bff55}
.subGrid{display:grid;gap:10px;margin-top:14px}
.subRow{display:grid;gap:8px;padding:13px 14px;border:1px solid #3b3450;border-radius:14px;background:#151422;min-width:0}
.subRow[data-online="true"]{border-left:3px solid #3ddc97}
.subRow[data-blocked="true"]{opacity:.72;border-left:3px solid var(--red)}
.subHead{display:flex;align-items:center;gap:11px;min-width:0;flex-wrap:wrap}
.subAvatar{flex:0 0 auto;width:42px;height:42px;border-radius:50%;display:grid;place-items:center;font-weight:800;color:#fff;background:linear-gradient(140deg,#7c4dff,#b388ff)}
.subWho{display:grid;gap:1px;min-width:0;flex:1}
.subWho b{overflow-wrap:anywhere}
.subMeta{display:flex;gap:6px;flex-wrap:wrap}
.subMeta span{border:1px solid #453a66;border-radius:999px;padding:2px 9px;background:#1e1a30;font-size:.74rem;color:#d9ccf5;overflow-wrap:anywhere}
.subWatching{font-size:.88rem;color:#e9e2f7;overflow-wrap:anywhere}
.subActions{display:flex;gap:8px;flex-wrap:wrap}
.subActions button{min-height:40px}
.profileRow{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.profileChip{display:flex;align-items:center;gap:8px;border:1px solid #453a66;border-radius:999px;padding:5px 13px 5px 6px;background:#1e1a30}
.profileChip .subAvatar{width:30px;height:30px;font-size:.82rem}
@media(max-width:700px){.subActions button{flex:1}}
@media(prefers-reduced-motion:reduce){.subSlot{box-shadow:none}}


/* Cards premium e legíveis: menos texto, hierarquia clara e superfícies consistentes. */
body{font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;text-rendering:optimizeLegibility}
h1,h2,h3{letter-spacing:-.025em}h2{font-size:1.22rem;line-height:1.3}h3{line-height:1.35}
small{font-size:.86rem;line-height:1.45}.sectionLabel{font-size:.72rem;letter-spacing:.13em}
.appHead{position:sticky;top:0;z-index:9;background:#11131ee8;-webkit-backdrop-filter:blur(16px) saturate(1.35);backdrop-filter:blur(16px) saturate(1.35)}
#helpBtn{flex:0 0 auto;display:grid;place-items:center;width:46px;height:46px;min-height:46px;padding:0;border-radius:50%;background:#2a2142;border-color:#7252b5;color:#fff;font-size:1.3rem;font-weight:850}
#helpBtn[aria-current="page"]{background:#7447cc;border-color:#c6acff;box-shadow:0 0 0 3px #7447cc33}
.loginTop{display:flex;align-items:center;justify-content:space-between;gap:14px}
.card{border-color:#343a4f;border-radius:20px;background:linear-gradient(155deg,#1a1e2e,#121522 74%);box-shadow:0 14px 36px #05070d2e}
.metric{min-height:104px;padding:16px;border-radius:18px;background:linear-gradient(155deg,#1c2031,#141827 74%);box-shadow:0 10px 28px #05070d26}
.metric .metricLabel{font-size:.94rem;line-height:1.35}.metric strong{font-size:2rem;line-height:1.1}
.balance,.monitoringCard,.subCard,.detailHero{border-radius:22px}
.balance{background:radial-gradient(circle at 100% 0%,#6042a0 0,transparent 55%),linear-gradient(140deg,#3b2465,#201833 75%)}
.clientPremium{background:linear-gradient(150deg,#241c3a,#14121c 68%)}
.monitoringCard{background:radial-gradient(ellipse at 100% 0,#2e2150 0,transparent 55%),linear-gradient(150deg,#1d1a2c,#14131d 70%)}
.subCard{background:radial-gradient(ellipse at 0 0,#33255c 0,transparent 55%),linear-gradient(150deg,#1d1a2c,#14131d 75%)}
.detailHero{background:radial-gradient(ellipse at 100% 0,#423067 0,transparent 57%),#191b2a}
.clientPremium,.resellerPremium{border-radius:20px;padding:18px!important;box-shadow:0 14px 36px #05070d30}
.clientFacts>div,.resellerBalance>div,.detailFacts>div,.codeFacts>div{border-radius:14px;padding:12px}
.clientFacts small,.resellerBalance small,.detailFacts small,.codeFacts small{font-size:.74rem;letter-spacing:.055em}
.badge{font-size:.78rem;padding:4px 9px}.clientValidity small{font-size:.88rem}
.monitoringRow,.subRow,.playlistEntry,.entry{border-radius:16px}
.pageHead p{max-width:680px;font-size:.96rem;line-height:1.55}
#nav button{font-size:.98rem}
::-webkit-scrollbar{width:8px;height:8px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:#3b4053;border-radius:999px}::-webkit-scrollbar-thumb:hover{background:#7252b5}
.helpBack{justify-self:start}
@media(max-width:700px){#helpBtn{width:44px;height:44px;min-height:44px}.appHead{gap:8px}.accountRole{max-width:34vw;overflow:hidden;text-overflow:ellipsis}
#nav button{font-size:.72rem}.metric{min-height:98px;padding:14px}.metric strong{font-size:1.8rem}.clientPremium,.resellerPremium{padding:15px!important}}
@media(max-width:355px){.accountRole{display:none}.mobileBrand{font-size:1.08rem}}

/* Cliente fixado: pin discreto no topo do card, preferência do usuário. */
.clientHeadActions{display:flex;align-items:center;gap:7px;flex-shrink:0}
.pinClient{display:grid;place-items:center;width:44px;height:44px;min-height:44px;padding:0;border-radius:50%;background:#1d1930;border-color:#4a3c66;color:#b9a9d2}
.pinClient svg{width:20px;height:20px}
.pinClient[aria-pressed="true"]{background:linear-gradient(140deg,#7c4dff,#9d6bff);border-color:#c6acff;color:#fff;box-shadow:0 4px 16px #7c4dff55}
.pinClient[aria-pressed="true"] svg{fill:currentColor}
.pinClient:disabled{opacity:.55}
.clientPremium[data-pinned="true"]{border-color:#8f6fe8;box-shadow:0 10px 30px #7c4dff33}
@media(max-width:355px){.clientHead{gap:7px}.clientStatus{padding:4px 7px}}
/* Inicio padrao ativos (conteudo da referencia, identidade WhoVision) */
.homeSearch{flex:1;min-width:0;max-width:520px}.homeSearch input{border-radius:999px;padding-left:16px}
#bellBtn{position:relative;display:grid;place-items:center;width:44px;height:44px;min-height:44px;padding:0;border-radius:50%;flex:none}
#bellBadge{position:absolute;top:-4px;right:-4px;min-width:19px;height:19px;border-radius:999px;background:#e5484d;color:#fff;font-size:.68rem;font-weight:800;display:grid;place-items:center;padding:0 5px}
.homeHero{background:radial-gradient(circle at 100% 0%,#4a2d7a 0,transparent 55%),linear-gradient(150deg,#221a38,#151824 70%);border-color:#5d448a}
.homeBig{font-size:clamp(2.6rem,7vw,4rem);font-weight:800;line-height:1.05;letter-spacing:-.04em}
.homeBar{height:9px;border-radius:99px;background:#2a2438;overflow:hidden;margin:14px 0}.homeBar span{display:block;height:100%;background:linear-gradient(90deg,#57c98a,#92e4b3);border-radius:99px}
.homeTri{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.homeTri>div{border-left:3px solid #57c98a;padding-left:12px;min-width:0}
.homeTri>div:nth-child(2){border-color:#e0a458}.homeTri>div:nth-child(3){border-color:#e5484d}
.homeTri strong{display:block;font-size:1.7rem}.homeGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.homeMini{background:#12141f;border:1px solid var(--line);border-radius:14px;padding:16px;min-width:0}
.homeMini strong{display:block;font-size:2rem;line-height:1.15;margin:4px 0}
.homeAlert{background:#3a2a14;border:1px solid #8a6428;color:#ffe2b0;border-radius:14px;padding:16px}
.homeTable{width:100%;border-collapse:collapse}.homeTable th,.homeTable td{padding:11px 8px;border-bottom:1px solid var(--line);text-align:left}
.homeTable td:nth-child(2),.homeTable td:nth-child(3),.homeTable th:nth-child(2),.homeTable th:nth-child(3){text-align:right}
.homeBars{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;align-items:end;height:170px;margin-top:14px}
.homeBarCol{display:grid;gap:6px;justify-items:center;align-content:end;height:100%}.homeBarCol i{display:block;width:min(52px,80%);background:linear-gradient(180deg,#b28aff,#7447cc);border-radius:8px 8px 3px 3px;min-height:4px}
.navShort{display:none}
@media(max-width:700px){.navFull{display:none}.navShort{display:inline}.homeSearch{display:none}.account{display:none}.appHead{gap:6px;padding-inline:10px}#bellBtn{width:40px;height:40px;min-height:40px}.mobileBrand{font-size:1.05rem}
 #nav button.activate{flex:0 0 64px;background:linear-gradient(150deg,#8b5cf6,#6d36b9);border-radius:18px;transform:translateY(-14px);min-height:60px;box-shadow:0 10px 24px #6d36b966}
 .homeTri{gap:6px}.homeTri strong{font-size:1.35rem}}

"""

BODY = """
<section id="login"><div class="card stack login-card"><form id="loginForm" class="stack">
<div class="loginTop"><div class="brand">__WV_BRAND_MARK__<span class="brandText">Who<b>Vision</b></span></div></div><div><h1>Entrar no painel</h1><p class="subtle">Administração WhoVision</p></div>
<label>Usuário ou e-mail<input id="email" type="text" autocomplete="username" required placeholder="seu-usuario ou voce@exemplo.com"></label>
<label>Senha<input id="password" type="password" autocomplete="current-password" required></label>
<button class="primary">Entrar</button><p id="loginMsg" role="status" data-error></p>
</form><button type="button" data-install>Instalar WhoVision Web</button></div></section>
<div id="app" hidden>
<nav id="nav" aria-label="Navegação do painel">
<div class="navBrand"><div class="brand">__WV_BRAND_MARK__<span class="brandText">Who<b>Vision</b></span></div><small>PAINEL DE CONTROLE</small></div>
<button type="button" data-nav="home"><span class="navIcon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="M3 10l9-7 9 7v10H4V10m5 10v-7h6v7"/></svg></span>Início</button>
<button type="button" data-nav="clients"><span class="navIcon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M6 16c0-3 6-3 6 0m2-6h4m-4 4h4"/></svg></span>Clientes</button>
<button type="button" data-nav="activate" class="activate"><span class="navIcon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="M12 4v16M4 12h16"/></svg></span>Ativar</button>
<button type="button" data-nav="resellers"><span class="navIcon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="M3 10h18L18 4H6zM5 10v10h14V10m-9 10v-5h4v5"/></svg></span>Revendas</button>
<button type="button" data-nav="settings" aria-label="Configurações"><span class="navIcon" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M4.9 4.9l2.1 2.1m10 10 2.1 2.1m0-14.2-2.1 2.1m-10 10-2.1 2.1"/></svg></span><span class="navFull">Configurações</span><span class="navShort">Mais</span></button>
</nav>
<header class="appHead"><div class="brand mobileBrand">__WV_BRAND_MARK__<span class="brandText">Who<b>Vision</b></span></div><div class="topContext"><span class="contextMark" aria-hidden="true">◈</span><span>Área de trabalho <b id="currentPage"></b></span></div><label class="homeSearch"><span hidden>Buscar</span><input id="homeSearch" type="search" placeholder="Buscar MAC, cliente, usuário" autocomplete="off"></label><button type="button" id="bellBtn" aria-label="Notificações"><svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M10 21a2 2 0 0 0 4 0"/></svg><span id="bellBadge" hidden></span></button><div class="account"><span id="accountRole" class="accountRole"></span><small class="identity" id="accountEmail"></small></div><button type="button" id="helpBtn" aria-label="Ajudas e Links" title="Ajudas e Links">?</button><button type="button" id="profileBtn" aria-label="Meu perfil" title="Meu perfil"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6 8-6s8 2 8 6"/></svg></button></header>
<main id="page" aria-label="Área de trabalho"></main><p id="toast" role="status" aria-live="polite"></p>
</div>
<aside id="syncCenter" hidden aria-label="Sincronização de listas"></aside><dialog id="operation" aria-labelledby="operationTitle"></dialog>

"""

SCRIPT = r"""
'use strict';
const $=id=>document.getElementById(id);
let installPrompt=null;
function resetInstall(){
 installPrompt=null;
 document.documentElement.classList.remove('canInstall');
}
window.addEventListener('beforeinstallprompt',event=>{
 if(window.matchMedia('(display-mode: standalone)').matches)return;
 event.preventDefault();
 installPrompt=event;
 document.documentElement.classList.add('canInstall');
});
window.addEventListener('appinstalled',resetInstall);
async function installPanelApp(){
 if(!installPrompt)return;
 const prompt=installPrompt;
 resetInstall();
 try{await prompt.prompt()}
 catch{
  const message='Abra o menu do Chrome e toque em Instalar.';
  if($('login').hidden)tell(message);else $('loginMsg').textContent=message;
 }
}
window.addEventListener('load',async()=>{
 if(!window.isSecureContext || !('serviceWorker' in navigator))return;
 try{await navigator.serviceWorker.register('/admin/panel-sw.js',{scope:'/admin'})}
 catch{console.warn('WhoVision Web: registro do service worker indisponível.')}
});
const labels={active:'Ativo',soon:'A vencer',expired:'Vencido',blocked:'Bloqueado',pending:'Pendente'};
const platforms={android_mobile:'Android Mobile',android_tv:'Android TV',msx_lg:'LG',msx_samsung:'Samsung',msx_roku:'Roku (MSX)',msx:'MSX',msx_generic:'MSX',msx_fire_tv:'Fire TV'};
const pageTitles={home:'Visão geral',clients:'Clientes',activate:'Ativar cliente',resellers:'Revendas',settings:'Configurações',help:'Ajudas e Links'};
const choice=[['all','Todos'],['active','Ativos'],['soon','A vencer'],['expired','Vencidos'],['blocked','Bloqueados'],['pending','Pendentes']];
const operationTypes=[['all','Todas as operações'],['credit_add','Créditos adicionados'],['credit_remove','Créditos recolhidos'],['activation_monthly','Ativações'],['renewal','Renovações'],['monthly_credit_add','Créditos mensais adicionados'],['monthly_credit_renewal','Débito mensal de 30 dias'],['monthly_expiry_adjust','Ajuste de validade']];
const historyName={activation_annual:'Ativação (histórico)',activation_monthly:'Ativação (1 ano)',renewal:'Renovação',credit_add:'Crédito adicionado',credit_remove:'Crédito recolhido',monthly_credit_add:'Recarga mensal',monthly_credit_renewal:'Débito mensal',monthly_expiry_adjust:'Ajuste de vencimento'};
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=x=>Number(x||0).toLocaleString('pt-BR');
const date=x=>Number(x)>0?new Date(Number(x)*1000).toLocaleDateString('pt-BR'):'Sem validade';
const time=x=>Number(x)>0?new Date(Number(x)*1000).toLocaleString('pt-BR'):'';
const mark=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
const mac=d=>d.native_mac||d.mac||d.code;
const platform=d=>detailPlatform(d);
const dateNow=()=>Math.floor(Date.now()/1000);
const expiryDateBrt=x=>Number(x)>0?new Date((Number(x)-10800)*1000).toISOString().slice(0,10):'';
const monthlyCreditText=days=>(days/30).toLocaleString('pt-BR',{maximumFractionDigits:6})+' crédito'+(Math.abs(days)===30?'':'s');
const seen=d=>Math.max(Number(d.last_seen_at||0),Number(d.seen||0));
let page='home',account=null,devices=[],archivedDevices=[],trashPage=1,groups=[],wallet=null,network=[],summary=null,homeData=null,homeFetchTimer=0,selectedClientCode=null;
let filter='all',query='',groupFilter='',clientPage=1,historyPage=1,resellerView='network',historyFilter='',operationFilter='all',period='30d';
let version=0,toastTimer=0,searchFrame=0,activationDraft=null,renewals=new Map(),pinBusy=new Set();
let settingsData=null,settingsOwner='',detailFromList=false,pendingFocusClient=null;
let appNotice=null,appNoticeError='';
let copyrightReports=null,copyrightReportsError='';
let detailDraft=null,settingsDraft=null,sessionExpired=false;
const params=new URLSearchParams(location.search);
// SPA history: every page pushes a state; back/forward and deep links
// restore the right tab. A home guard entry means the first "back" on the
// home screen stays in the panel; leaving is only via the Sair button.
function routeState(){
 const path=location.pathname,q=new URLSearchParams(location.search);
 if(path==='/admin/monthly')return{page:'activate'};
 if(path==='/admin/resellers')return{page:'resellers',resellerView:'network'};
 if(path==='/admin/credits')return{page:'resellers',resellerView:'history'};
 if(path==='/admin/settings')return{page:'settings'};
 if(path==='/admin/ajuda')return{page:'help'};
 const view=q.get('view');
 if(view==='settings')return{page:'settings'};
 if(view==='ajuda'||view==='help')return{page:'help'};
 if(view==='clients')return{page:'clients',client:q.get('client')||null};
 if(view==='activate')return{page:'activate'};
 if(view==='resellers'||view==='groups')return{page:'resellers',resellerView:q.get('finance')==='history'?'history':'network'};
 return{page:'home'};
}
function urlFor(state){
 if(state.page==='clients')return '/admin?view=clients'+(state.client?'&client='+encodeURIComponent(state.client):'');
 if(state.page==='activate')return '/admin/monthly';
 if(state.page==='resellers')return state.resellerView==='history'?'/admin/credits':'/admin/resellers';
 if(state.page==='settings')return '/admin/settings';
 if(state.page==='help')return '/admin/ajuda';
 return '/admin';
}
function pushHistory(){
 const state={wv:1,page,client:selectedClientCode,resellerView};
 history.pushState(state,'',urlFor(state));
}
function applyState(state){
 captureWork();closeDialogs();
 page=state.page;selectedClientCode=state.client||null;
 if(state.resellerView)resellerView=state.resellerView;
 detailFromList=false;
 if(account){draw();window.scrollTo(0,0);
  if(pendingFocusClient&&page==='clients'&&!selectedClientCode){
   const code=pendingFocusClient;pendingFocusClient=null;
   Array.from($('page').querySelectorAll('[data-client]')).find(n=>n.dataset.client===code)?.querySelector('[data-client-action=detail]')?.focus();
  }
 }
}
window.addEventListener('popstate',e=>applyState(e.state?.wv?e.state:{wv:1,client:null,...routeState()}));
(function seedHistory(){
 const initial={wv:1,client:null,resellerView:'network',...routeState()};
 page=initial.page;selectedClientCode=initial.client||null;resellerView=initial.resellerView||'network';
 const initialUrl=location.pathname+location.search;
 history.replaceState({wv:1,page:'home',client:null,resellerView:'network'},'','/admin');
 history.pushState({wv:1,page:'home',client:null,resellerView:'network'},'','/admin');
 if(initial.page!=='home')history.pushState(initial,'',initialUrl);
})();
if(params.has('code')&&page==='activate')activationDraft={code:params.get('code')};
function status(d){return d.blocked||d.financial_blocked?'blocked':!d.expires?'pending':d.expires<=dateNow()?'expired':'active'}
function soon(d){return status(d)==='active'&&d.expires<=dateNow()+259200}
function group(d){return d.group_name||groups.find(g=>Number(g.id)===Number(d.group_id))?.name||'WhoVision'}
function busyButton(b,fn){if(b.disabled)return;b.disabled=true;return Promise.resolve().then(fn).finally(()=>{b.disabled=false})}
function tell(message){clearTimeout(toastTimer);$('toast').textContent=message;toastTimer=setTimeout(()=>$('toast').textContent='',4600)}
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
async function api(path,data){
 const options={cache:'no-store',credentials:'same-origin'};
 if(data!==undefined)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const response=await wvMacPasswordFetch('/api/admin/'+path,options);
 const result=await response.json();
 if(!response.ok){
  if(response.status===401&&path!=='login'&&account)showSessionExpired();
  const e=new Error(result.error||'Não foi possível concluir.');e.status=response.status;throw e}
 return result
}

const syncJobs=new Map();let syncExpanded=false,syncCollapsed=false,syncMinTimer=0,syncLeaveTimer=0;
const syncPhase={queued:'Na fila de sincronização',connecting:'Conectando ao provedor',xtream_auth:'Autenticando',xtream_live_categories:'Categorias ao vivo',xtream_movie_categories:'Categorias de filmes',xtream_series_categories:'Categorias de séries',indexing_live:'Indexando canais ao vivo',indexing_movies:'Indexando filmes',indexing_series:'Indexando séries',ingesting:'Recebendo lista',validating:'Validando catálogo',finalizing:'Publicando catálogo',waiting_rate_limit:'Aguardando limite do provedor',running:'Preparando catálogo',ready:'Lista sincronizada',failed:'Falha na sincronização',none:'Importação não localizada',superseded:'Importação substituída',untracked:'Publicação não confirmada'};
function syncHome(){
 const node=$('syncCenter'),dialog=$('operation');if(!node)return;
 const host=dialog?.open&&dialog.classList.contains('playlistManager')?dialog:document.body;
 if(node.parentElement!==host)host.appendChild(node);
}
function clearSync(){clearTimeout(syncMinTimer);syncJobs.clear();syncExpanded=false;syncCollapsed=false;syncHome();renderSync()}
function renderSync(){
 syncHome();const node=$('syncCenter');if(!node)return;
 if(!account||!syncJobs.size){
  if(!node.hidden&&node.dataset.leaving!=='true'){
   node.dataset.leaving='true';clearTimeout(syncLeaveTimer);
   syncLeaveTimer=setTimeout(()=>{if(!syncJobs.size){node.hidden=true;delete node.dataset.leaving;node.replaceChildren()}},380);
  }else if(node.hidden){node.replaceChildren()}
  return}
 clearTimeout(syncLeaveTimer);delete node.dataset.leaving;
 const jobs=[...syncJobs.values()],active=jobs.filter(j=>!j.done).length;
 node.hidden=false;node.dataset.expanded=String(syncExpanded&&!syncCollapsed);node.dataset.collapsed=String(syncCollapsed);
 const shown=syncCollapsed?[]:(syncExpanded?jobs:jobs.filter(j=>!j.done).slice(-1).concat(active?[]:jobs.slice(-1)));
 node.innerHTML='<div class="syncHead"><strong>'+(active?'<span class="syncPulse" aria-hidden="true"></span>':'')+
  (active?num(active)+' '+(active===1?'lista sincronizando':'listas sincronizando'):'Sincronização')+'</strong>'+
  '<span class="syncActions">'+(syncCollapsed?'':'<button type="button" id="syncToggle" aria-expanded="'+syncExpanded+'">'+(syncExpanded?'Minimizar':'Detalhes')+'</button>')+
  '<button type="button" id="syncCollapse" aria-expanded="'+(!syncCollapsed)+'" aria-label="'+(syncCollapsed?'Expandir janela de sincronização':'Recolher janela de sincronização')+'">'+(syncCollapsed?'Expandir':'Recolher')+'</button></span></div>'+
  shown.map(j=>{
   const pct=j.total>0?Math.min(100,Math.round(Math.min(j.received,j.total)/j.total*100)):null;
   return '<div class="syncJob" data-state="'+esc(j.state)+'"><strong>'+esc(j.label)+'</strong><small role="status">'+esc(j.message||syncPhase[j.phase]||syncPhase[j.state]||'Consultando servidor')+
   (j.count>0?' · '+num(j.count)+' itens':'')+(pct!==null&&!j.done?' · '+pct+'%':'')+'</small>'+
   (!j.done?'<div class="syncBar" role="progressbar" aria-label="Transferência da lista" '+(pct!==null?'aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+pct+'"':'data-indeterminate="true"')+'><div class="syncBarFill" style="width:'+(pct!==null?Math.max(pct,2):38)+'%"></div></div>':'')+
   (syncExpanded&&!j.done&&j.received>0?'<small>'+esc(importBytes(j.received))+(j.total>0?' de '+esc(importBytes(j.total)):' recebidos')+' · '+(j.total>0?'transferência':'tamanho final desconhecido')+'</small>':'')+
   (j.done?'<button type="button" data-sync-dismiss="'+esc(j.id)+'">Dispensar</button>':'')+'</div>'}).join('');
 const toggle=$('syncToggle');if(toggle)toggle.onclick=()=>{syncExpanded=!syncExpanded;clearTimeout(syncMinTimer);renderSync()};
 $('syncCollapse').onclick=()=>{syncCollapsed=!syncCollapsed;if(syncCollapsed)syncExpanded=false;clearTimeout(syncMinTimer);renderSync()};
 for(const b of node.querySelectorAll('[data-sync-dismiss]'))b.onclick=()=>{syncJobs.delete(b.dataset.syncDismiss);renderSync()};
}
function trackSync(code,job,label){
 if(!job||!job.id||!job.playlist||!['queued','running','ready','failed'].includes(job.state))return;
 if(syncJobs.has(job.id))return;
 const j={id:job.id,playlist:job.playlist,code,label:label||'Lista do cliente',state:job.state,phase:job.state,count:0,received:0,total:0,done:false};
 syncJobs.set(j.id,j);syncExpanded=true;syncCollapsed=false;clearTimeout(syncMinTimer);
 syncMinTimer=setTimeout(()=>{syncExpanded=false;renderSync()},2500);renderSync();
 const accountAtStart=account;
 async function poll(){
  if(!syncJobs.has(j.id)||account!==accountAtStart||!account)return;
  try{
   const result=await api('catalog/status',{code:j.code,playlist:j.playlist,id:j.id,progress_detail:true});
   if(!syncJobs.has(j.id)||account!==accountAtStart)return;
   j.state=result.state;j.phase=result.phase||result.state;j.message='';
   j.count=Math.max(0,Number(result.processed_items??result.count)||0);
   j.received=Math.max(0,Number(result.bytes_received)||0);j.total=Math.max(0,Number(result.bytes_total)||0);
   j.done=['ready','failed','none'].includes(result.state);
   if(result.state==='ready'&&result.phase&&result.phase!=='ready'){j.state='failed';j.message=syncPhase[result.phase]||'Publicação não confirmada'}
   if(result.state==='failed')j.message='Falha na sincronização. Veja os detalhes em Listas.';
   if(result.state==='none')j.message='Importação indisponível. Confira a lista no painel.';
   renderSync();
   if(j.done){try{await refresh();if(page==='clients'&&!selectedClientCode)drawRows()}catch(_){}return}
  }catch(e){
   if(!syncJobs.has(j.id)||account!==accountAtStart)return;
   if(e.status===401||e.status===403||e.status===404){j.state='failed';j.done=true;j.message='Não foi possível consultar esta importação.'}
   else j.message='Conexão temporariamente indisponível. Consultando novamente…';
   renderSync();if(j.done)return
  }
  setTimeout(poll,2500);
 }
 setTimeout(poll,350);
}

function showSessionExpired(){
 if(sessionExpired)return;sessionExpired=true;
 captureWork();closeDialogs();account=null;clearSync();stopMonitoring();
 $('app').hidden=true;$('login').hidden=false;
 $('loginMsg').textContent='Sessão expirada. Entre novamente para continuar de onde parou.';
 $('email').focus();
}
function clearListAccess(dialog){
 if(dialog)for(const box of dialog.querySelectorAll('[data-access-body]'))box.replaceChildren();
}
function closeDialogs(){
 for(const id of ['operation']){
  const dialog=$(id);
  if(dialog&&dialog.open&&!dialog.querySelector('button.primary:disabled')){clearListAccess(dialog);dialog.close()}
 }
}
function captureWork(){
 readDraft();
 if($('detailForm')&&selectedClientCode)
  detailDraft={code:selectedClientCode,name:$('detailName').value,phone:$('detailPhone').value,notes:$('detailNotes').value};
 if($('settingsAlias')||$('newServerUrl'))
  settingsDraft={alias:$('settingsAlias')?.value||'',label:$('newServerLabel')?.value||'',url:$('newServerUrl')?.value||''};
}
function normalizeUrl(input){
 const raw=input.value.trim();
 try{
  const u=new URL(raw);
  if(/^https?:[/][/]/i.test(raw)&&u.hostname&&!u.username&&!u.password&&!u.hash&&!/[\s\\]/.test(raw))return raw
 }catch(_){}
 input.setCustomValidity('Use uma URL M3U válida, começando com http:// ou https://.');
 input.reportValidity();return ''
}
function field(id,title,type='text',attrs=''){return '<label>'+esc(title)+'<input id="'+id+'" type="'+type+'" '+attrs+'></label>'}
function heading(t,sub='',action=''){return '<div class="pageHead"><div><span class="pageKicker">WHOVISION · GESTÃO</span><h1>'+esc(t)+'</h1>'+(sub?'<p>'+esc(sub)+'</p>':'')+'</div>'+action+'</div>'}
const empty=t=>'<p class="empty">'+esc(t)+'</p>';
const btn=(label,attrs='',primary=false)=>'<button type="button" '+(primary?'class="primary" ':'')+attrs+'>'+esc(label)+'</button>';
const opt=(value,label,selected)=>'<option value="'+esc(value)+'"'+(String(value)===String(selected)?' selected':'')+'>'+esc(label)+'</option>';
const el=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
function readDraft(){
 if(page!=='activate'||!$('activationCode'))return;
 activationDraft={code:$('activationCode').value,name:$('customer').value,
  phone:$('activationWhatsApp')?.value||''};
 // Playlist URLs and passwords are never retained off the form.
}
async function refresh(){
 const [ds,gs,stats]=await Promise.all([api('devices'),api('client-groups'),api('dashboard/summary').catch(()=>null)]);
 devices=ds.filter(d=>!d.archived);archivedDevices=ds.filter(d=>d.archived);groups=gs;summary=stats;
}
function applyBrand(){
 const brand=(account&&account.brand_name)||'WhoVision';
 document.querySelectorAll('#app .brandText').forEach(el=>{el.textContent=brand});
}
function openProfile(){
 const label=account.hierarchy_label||(account.role==='admin'?'Administrador':'Revenda');
 const delegated=!!account.delegated;
 modal('Meu perfil',
  '<div class="profileHead"><strong>'+esc(account.name||label)+'</strong><small>'+esc(label)+' · '+esc(account.username||account.email||'')+'</small></div>'+
  (delegated?'<p class="subtle">Acesso delegado: volte à sua conta para alterar senha e marca.</p>':
   field('profileUsername','Usuário de login','text','maxlength="32" autocomplete="username" value="'+esc(account.username||'')+'"')+
   field('profileEmail','E-mail (opcional)','email','maxlength="254" autocomplete="email" value="'+esc(account.email||'')+'"')+
   field('profileIdentityCurrent','Senha atual (para usuário/e-mail)','password','autocomplete="current-password"')+
   btn('Salvar usuário/e-mail','id="profileIdentitySave"',true)+
   field('profileBrand','Nome da marca','text','maxlength="60" autocomplete="off" value="'+esc(account.brand_name||'')+'"')+
   btn('Salvar marca','id="profileBrandSave"',true)+
   field('profileCurrent','Senha atual','password','autocomplete="current-password"')+
   field('profileNew','Nova senha (mínimo 8 caracteres)','password','autocomplete="new-password" minlength="8" maxlength="256"')+
   btn('Alterar senha','id="profilePasswordSave"',true))+
  '<p id="profileStatus" role="status"></p>'+
  '<button type="button" class="profileLogout" id="profileLogout"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>Sair</button>','',null);
 $('operationCancel').textContent='Fechar';
 const status=t=>{$('profileStatus').textContent=t};
 if(!delegated){
  $('profileIdentitySave').onclick=()=>busyButton($('profileIdentitySave'),async()=>{
   try{const r=await api('profile',{action:'identity',username:$('profileUsername').value.trim(),email:$('profileEmail').value.trim(),current_password:$('profileIdentityCurrent').value});
    account.username=r.username;account.email=r.email;$('accountEmail').textContent=r.username||r.email;$('profileIdentityCurrent').value='';status('Usuário/e-mail salvos.')}catch(e){status(e.message)}});
  $('profileBrandSave').onclick=()=>busyButton($('profileBrandSave'),async()=>{
   try{const r=await api('profile',{action:'brand',brand_name:$('profileBrand').value.trim()});
    account.brand_name=r.brand_name;applyBrand();status('Marca salva.')}catch(e){status(e.message)}});
  $('profilePasswordSave').onclick=()=>busyButton($('profilePasswordSave'),async()=>{
   try{await api('profile',{action:'password',current_password:$('profileCurrent').value,new_password:$('profileNew').value});
    $('profileCurrent').value='';$('profileNew').value='';status('Senha alterada. Outras sessões foram encerradas.')}catch(e){status(e.message)}});
 }
 $('profileLogout').onclick=()=>busyButton($('profileLogout'),async()=>{try{await api('logout',{});location.replace('/admin')}catch(e){status(e.message)}});
}
async function load(){
 account=await api('account');await refresh();$('accountEmail').textContent=account.username||account.email||'';$('accountRole').textContent=account.hierarchy_label||(account.role==='admin'?'Administrador':'Revenda');applyBrand();
 sessionExpired=false;$('login').hidden=true;$('app').hidden=false;draw();
}
function show(next,{focus=true,historyMode='push'}={}){
 captureWork();closeDialogs();
 const same=page===next&&!selectedClientCode;
 selectedClientCode=null;page=next;detailFromList=false;
 if(historyMode==='push'&&!same)pushHistory();
 draw();
 if(focus){const h=$('page').querySelector('h1');if(h){h.tabIndex=-1;h.focus({preventScroll:true})}window.scrollTo(0,0)}
}
function draw(){
 const epoch=++version;
 $('currentPage').textContent=pageTitles[page]||'';
 document.title=(selectedClientCode?'Ficha do cliente':pageTitles[page]||'Painel')+' · '+((account&&account.brand_name)||'WhoVision');
 document.querySelectorAll('[data-nav]').forEach(b=>{if(b.dataset.nav===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
 const helpButton=$('helpBtn');if(helpButton){if(page==='help')helpButton.setAttribute('aria-current','page');else helpButton.removeAttribute('aria-current')}
 if(page!=='home')stopMonitoring();
 if(page==='home')drawHome();
 if(page==='clients'){const d=devices.find(x=>x.code===selectedClientCode);if(d)drawClientDetail(d);else{selectedClientCode=null;drawClients()}}
 if(page==='activate')drawActivation();
 if(page==='resellers')drawResellers(epoch)
 if(page==='settings')drawSettings(epoch)
 if(page==='help')drawHelp()
}
function openClients(value='all',search='',owner=''){
 filter=value;query=search;groupFilter=owner;clientPage=1;show('clients')
}
const metricIcons={
 all:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
 active:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
 soon:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 expired:'<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
 blocked:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
 pending:'<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>'
};
function metricIcon(key){return '<svg class="metricIcon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+metricIcons[key]+'</svg>'}
function drawHelp(){
 $('page').innerHTML='<div class="stack"><button type="button" class="helpBack" id="helpBack">← Voltar</button>'+HELP_HTML+'</div>';
 if(window.wvBindHelp)window.wvBindHelp($('page'));
 $('helpBack').onclick=()=>{if(history.length>1)history.back();else show('home')};
}
function platformDistribution(){
 const totals=new Map();
 for(const d of devices){
  const name=detailPlatform(d);
  totals.set(name,(totals.get(name)||0)+1);
 }
 const rows=Array.from(totals.entries()).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'pt-BR'));
 return '<section class="card distributionCard"><div class="sectionHead"><div><h2>Plataformas</h2></div><span class="analyticsIcon" aria-hidden="true">▥</span></div>'+
 '<div class="platformChart">'+(rows.map(([name,count])=>{
  const share= Math.round(count*100/devices.length);
  return '<div class="platformRow" data-platform-count="'+count+'"><div class="platformLabel"><span>'+esc(name)+'</span><b>'+num(count)+'</b></div><div class="chartTrack" role="img" aria-label="'+esc(name)+': '+share+'% dos aparelhos"><span style="width:'+share+'%"></span></div></div>';
 }).join('')||empty('Nenhum aparelho cadastrado.'))+'</div></section>';
}
// Monitoramento: consome GET /api/admin/monitoring e atualiza só o interior
// do card (sem recarregar a página nem perder a posição de rolagem).
let monitoringTimer=0,monitoringBusy=false,monitoringLoaded=false;
const monitoringKinds={live:'Ao vivo',channel:'Ao vivo',ao_vivo:'Ao vivo',movie:'Filme',filme:'Filme',series:'Série',serie:'Série',episode:'Série',episodio:'Série',vod:'Vídeo',video:'Vídeo'};
function monitoringText(value){
 if(value&&typeof value==='object')value=value.name||value.title||value.label||'';
 return String(value??'').trim();
}
function monitoringStamp(value){
 if(value==null||value===''||typeof value==='boolean')return 0;
 const number=Number(value);
 if(Number.isFinite(number)&&number>0)return number>1e12?Math.floor(number/1000):Math.floor(number);
 const parsed=Date.parse(String(value));
 return Number.isFinite(parsed)?Math.floor(parsed/1000):0;
}
function monitoringClock(value){
 const stamp=monitoringStamp(value);
 return stamp?new Date(stamp*1000).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
}
function monitoringDuration(row,generated){
 let seconds=Number(row.watching_seconds??row.watching??row.elapsed_seconds??row.duration_seconds);
 if(!Number.isFinite(seconds)||seconds<0){
  const start=monitoringStamp(row.started_at??row.started??row.start_at);
  const end=monitoringStamp(row.last_activity_at??row.last_heartbeat_at??row.last_seen??row.last_activity??row.updated_at)||monitoringStamp(generated)||dateNow();
  seconds=start?Math.max(0,end-start):NaN;
 }
 if(!Number.isFinite(seconds))return '—';
 seconds=Math.floor(seconds);
 if(seconds<60)return seconds+' s';
 const minutes=Math.floor(seconds/60);
 if(minutes<60)return minutes+' min';
 const hours=Math.floor(minutes/60),rest=minutes%60;
 return rest?hours+' h '+String(rest).padStart(2,'0')+' min':hours+' h';
}
const monitoringStates={playing:'Assistindo',paused:'Pausado',buffering:'Carregando',idle:'Online sem reproduzir',stopped:'Parado'};
function monitoringKind(row,content){
 const raw=monitoringText(content?.kind||row.kind||row.type||row.content_kind).toLowerCase();
 return monitoringKinds[raw]||(raw?raw.charAt(0).toUpperCase()+raw.slice(1):'Conteúdo');
}
function monitoringRow(row,generated){
 row=row&&typeof row==='object'?row:{};
 const customer=monitoringText(row.customer)||monitoringText(row.customer_name)||monitoringText(row.name)||monitoringText(row.client)||'Cliente sem nome';
 const masked=monitoringText(row.mac_masked)||monitoringText(row.masked_mac)||monitoringText(row.mac)||monitoringText(row.device);
 const platformLabels={android_tv:'Android TV',android_mobile:'Android Mobile',android:'Android (app nativo)',fire_tv:'Fire TV',roku:'Roku',web:'Web',msx:'MSX',msx_lg:'LG (MSX)',msx_samsung:'Samsung (MSX)',msx_roku:'Roku (MSX)',msx_generic:'MSX',msx_fire_tv:'Fire TV (MSX)'};
 const platformLabel=platformLabels[monitoringText(row.platform)]||'';
 const appVersion=monitoringText(row.app_version).slice(0,40);
 const context=[monitoringText(row.profile),monitoringText(row.reseller_name),platformLabel,
  appVersion?'v'+appVersion:''].filter(Boolean).join(' · ');
 // Contrato real: content é objeto {kind,title,series_title,season,episode,
 // category,restricted} ou null; o formato simples (string) segue aceito.
 const detail=row.content&&typeof row.content==='object'?row.content:null;
 let content=detail?monitoringText(detail.series_title)||monitoringText(detail.title):
  monitoringText(row.content)||monitoringText(row.content_title)||monitoringText(row.title)||monitoringText(row.channel)||monitoringText(row.program);
 if(detail?.restricted&&!content)content='Conteúdo restrito';
 if(!content)content=detail?'Conteúdo não informado':'Nenhum conteúdo em reprodução';
 let episode=monitoringText(row.episode)||monitoringText(row.episode_title);
 if(detail&&(detail.season!=null||detail.episode!=null)){
  episode=[detail.season!=null?'T'+detail.season:'',detail.episode!=null?'E'+detail.episode:''].filter(Boolean).join(' ');
  const episodeTitle=monitoringText(detail.title);
  if(episodeTitle&&episodeTitle!==content)episode+=(episode?' — ':'')+episodeTitle;
 }
 const state=monitoringStates[monitoringText(row.state).toLowerCase()]||'';
 const surfaceLabels={preview:'Prévia',previa:'Prévia',docked:'Prévia',fullscreen:'Tela cheia',full_screen:'Tela cheia',tela_cheia:'Tela cheia',vod:'VOD'};
 const surfaceLabel=surfaceLabels[monitoringText(row.surface||detail?.surface).toLowerCase().replace(/[\s-]+/g,'_')]||'';
 const chip=detail||row.kind||row.type?monitoringKind(row,detail)+(surfaceLabel?' · '+surfaceLabel:'')+(state&&state!=='Assistindo'?' · '+state:''):(state||'Online');
 return '<article class="monitoringRow"><div class="monitoringWho"><span class="monitoringDot" aria-hidden="true"></span><div><b>'+esc(customer)+'</b>'+
  (masked?'<small class="mono">'+esc(masked)+'</small>':'')+(context?'<small>'+esc(context)+'</small>':'')+'</div></div>'+
  '<div class="monitoringWhat"><span class="monitoringKind">'+esc(chip)+'</span><b>'+esc(content)+'</b>'+
  (episode?'<small>'+esc(episode)+'</small>':'')+'</div>'+
  '<dl class="monitoringMeta"><div><dt>Assistindo há</dt><dd>'+esc(monitoringDuration(row,generated))+'</dd></div>'+
  '<div><dt>Início</dt><dd>'+esc(monitoringClock(row.started_at??row.started??row.start_at))+'</dd></div>'+
  '<div><dt>Última atividade</dt><dd>'+esc(monitoringClock(row.last_activity_at??row.last_heartbeat_at??row.last_seen??row.last_activity??row.updated_at))+'</dd></div></dl></article>';
}
function renderMonitoring(data){
 const body=$('monitoringBody');if(!body)return;
 const listed=Array.isArray(data)?data:Array.isArray(data?.online)?data.online:Array.isArray(data?.items)?data.items:Array.isArray(data?.sessions)?data.sessions:Array.isArray(data?.clients)?data.clients:[];
 const rows=listed.filter(row=>!row||typeof row!=='object'||row.online!==false);
 // Contrato real: total online é summary.online (summary.total inclui offline).
 const declared=Number(data?.summary?.online??data?.online_count??(data?.summary?NaN:data?.total??data?.count));
 const total=Number.isFinite(declared)&&declared>=rows.length?Math.floor(declared):rows.length;
 const generated=data?.server_time??data?.generated_at??data?.updated_at;
 monitoringLoaded=true;
 if($('monitoringTotal'))$('monitoringTotal').textContent=num(total);
 if($('monitoringTotalLabel'))$('monitoringTotalLabel').textContent=total===1?'cliente online':'clientes online';
 if($('monitoringUpdated'))$('monitoringUpdated').textContent='Atualizado às '+
  new Date((monitoringStamp(generated)||dateNow())*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',second:'2-digit'})+' · atualiza a cada 10 s';
 if($('monitoringError'))$('monitoringError').hidden=true;
 body.innerHTML=rows.length?rows.map(row=>monitoringRow(row,generated)).join(''):
  '<div class="monitoringEmpty"><strong>Nenhum cliente online agora.</strong><small>Quando alguém começar a assistir, aparece aqui automaticamente.</small></div>';
}
function monitoringFailed(){
 // Erro limpo: aviso com retry; a lista anterior (se houver) é preservada.
 if($('monitoringError'))$('monitoringError').hidden=false;
 if(!monitoringLoaded&&$('monitoringBody'))$('monitoringBody').innerHTML='';
}
async function refreshMonitoring(){
 if(monitoringBusy||!account||document.hidden||page!=='home'||!$('monitoringBody'))return;
 const body=$('monitoringBody'),owner=account;monitoringBusy=true;
 try{
  const data=await api('monitoring?status=online&limit=500');
  if(account!==owner||page!=='home'||$('monitoringBody')!==body)return;
  renderMonitoring(data);
 }catch(_){
  if(account===owner&&page==='home'&&$('monitoringBody')===body)monitoringFailed();
 }finally{monitoringBusy=false}
}
function stopMonitoring(){
 if(monitoringTimer&&typeof clearInterval==='function')clearInterval(monitoringTimer);
 monitoringTimer=0;
}
function armMonitoring(){
 stopMonitoring();
 if(typeof setInterval==='function')monitoringTimer=setInterval(refreshMonitoring,10000);
}
function startMonitoring(){
 monitoringLoaded=false;
 const retry=$('monitoringRetry');if(retry)retry.onclick=()=>refreshMonitoring();
 refreshMonitoring();
 armMonitoring();
}
document.addEventListener('visibilitychange',()=>{
 // Pausa com a aba oculta e retoma (com busca imediata) ao voltar.
 if(document.hidden){stopMonitoring();return}
 if(account&&page==='home'&&$('monitoringBody')){refreshMonitoring();armMonitoring()}
});
function monitoringCard(){
 return '<section class="card monitoringCard" id="monitoringCard" aria-labelledby="monitoringTitle">'+
  '<div class="monitoringHead"><div><span class="sectionLabel">TEMPO REAL</span><h2 id="monitoringTitle">Monitoramento</h2></div>'+
  '<small id="monitoringUpdated" hidden></small><div class="monitoringTotalBox"><span class="monitoringDot" aria-hidden="true"></span><strong id="monitoringTotal">—</strong>'+
  '<small id="monitoringTotalLabel">clientes online</small></div></div>'+
  '<div class="monitoringError" id="monitoringError" role="alert" hidden><span>Não foi possível atualizar o monitoramento agora.</span>'+
  '<button type="button" id="monitoringRetry">Tentar novamente</button></div>'+
  '<div class="monitoringList" id="monitoringBody" aria-label="Clientes online agora">'+
  '<div class="monitoringEmpty"><strong>Carregando monitoramento…</strong><small>Consultando quem está assistindo agora.</small></div></div></section>';
}
function drawHome(){
 const h=homeData||{};
 const tvs=h.tvs||{cadastradas:devices.length,funcionando:devices.filter(d=>status(d)==='active').length,vencem_7d:0,vencidas:devices.filter(d=>status(d)==='expired').length,pct_em_dia:devices.length?Math.round(100*devices.filter(d=>status(d)==='active').length/devices.length):100};
 const f=h.fatura||{ativos:0,em_teste:0,anuais:0,total_cents:null,due_date:null};
 const brl=c=>c===null||c===undefined?'—':(c/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
 const due=f.due_date?f.due_date.split('-').reverse().join('/'):'—';
 const precisa=h.precisa||[];
 const badge=$('bellBadge');if(badge){badge.hidden=!precisa.length;badge.textContent=precisa.length}
 const months=['jan','fev','mar','abr','mai','jun','jul','ago','set','out','nov','dez'];
 const acts=h.ativacoes_6m||[];const maxAct=Math.max(1,...acts.map(a=>a.count));
 const byCode={};for(const d of devices)byCode[d.code]=d;
 const mini=(label,value,hint)=>'<article class="homeMini"><small>'+esc(label)+'</small><strong>'+esc(value)+'</strong><small>'+esc(hint)+'</small></article>';
 $('page').innerHTML='<div class="stack">'+
  heading('Início','Suas TVs e as das suas sub-revendas. Atualizado '+new Date((h.updated_at||dateNow())*1000).toLocaleString('pt-BR')+'.',
   '<div class="inline">'+btn('+ Ativar','id="quickActivate"',true)+btn('Instalar','id="installPanel" data-install aria-label="Instalar WhoVision Web"')+'</div>')+
  '<section class="card homeHero"><small>TVs funcionando agora</small><div class="homeBig">'+num(tvs.funcionando)+'</div>'+
  '<div class="inline" style="justify-content:space-between"><span>de <b>'+num(tvs.cadastradas)+'</b> TVs cadastradas</span><span class="badge" data-status="active">'+num(tvs.pct_em_dia)+'% em dia</span></div>'+
  '<div class="homeBar" role="img" aria-label="'+num(tvs.pct_em_dia)+'% em dia"><span style="width:'+Math.min(100,Math.max(0,tvs.pct_em_dia))+'%"></span></div>'+
  '<div class="homeTri"><div><small>Funcionando</small><strong>'+num(tvs.funcionando)+'</strong></div>'+
  '<div><small>Vencem em 7 dias</small><strong>'+num(tvs.vencem_7d)+'</strong></div>'+
  '<div><small>Vencidas</small><strong>'+num(tvs.vencidas)+'</strong></div></div></section>'+
  '<section class="card"><div class="sectionHead"><div><h2>Para a fatura</h2><small>Contagem de agora; fecha no vencimento</small></div></div>'+
  '<div class="homeGrid metrics" style="margin-top:14px">'+mini('Ativos',num(f.ativos),'entram na cobrança')+
  mini('Em teste',num(f.em_teste),'ainda sem 12 h de uso; não é cobrado')+
  mini('Anuais com crédito',num(f.anuais),'pagas com crédito; fora da fatura')+'</div></section>'+
  (precisa.length?'<section class="card"><h2>Precisa de você</h2><div class="inline" style="justify-content:space-between;margin-top:10px"><span><b style="font-size:1.6rem;color:var(--violet)">'+num(precisa.length)+'</b> sub-revendas com créditos acabando (menos de 5)</span>'+btn('Colocar','id="homeColocar"')+'</div></section>':'')+
  (f.total_cents!==null&&f.due_date?'<div class="homeAlert" role="alert">⚠ Sua fatura vence em '+esc(due)+': valor previsto de '+esc(brl(f.total_cents))+' ('+num(f.ativos)+' ativos até agora). Sem pagamento até o vencimento, as TVs da sua revenda e das suas sub-revendas são bloqueadas no dia seguinte.</div>':'')+
  '<section class="card"><div class="inline" style="justify-content:space-between"><span>Ativos até agora</span><strong style="font-size:2rem">'+num(f.ativos)+'</strong></div>'+
  '<p class="subtle">Valor previsto '+esc(brl(f.total_cents))+', vence '+esc(due)+'.</p>'+
  '<button type="button" id="homeCalc" aria-expanded="false" style="background:transparent;border-color:transparent;color:var(--violet)">Entenda o cálculo dos ativos</button>'+
  '<p id="homeCalcBody" class="subtle" hidden>Fatura = ativos × preço por ativo'+(f.unit_cents?' ('+esc(brl(f.unit_cents))+' por ativo)':'')+(f.min_cents?(', com mínimo de '+esc(brl(f.min_cents))+' por mês'):'')+(f.courtesy?'. Cortesia ativa: não paga os ativos':'')+'. TVs em teste sem 12 h de uso e anuais pagas com crédito ficam fora da fatura. A contagem fecha no vencimento.</p></section>'+
  '<section class="card"><h2>Mais números</h2><div class="homeGrid" style="margin-top:14px">'+
  mini('Online agora',num(h.online_10min||0),'usaram nos últimos 10 min')+
  mini('Ativações no mês',num(h.ativacoes_mes||0),'neste mês')+
  mini('Fatura prevista até agora',brl(f.total_cents),num(f.ativos)+' ativos; vence '+due)+'</div></section>'+
  '<section class="card"><div class="sectionHead"><h2>Sub-revendas com mais TVs</h2><button type="button" id="homeVerTodas" style="background:transparent;border-color:transparent;color:var(--violet)">Ver todas</button></div>'+
  ((h.top_sub||[]).length?'<table class="homeTable"><thead><tr><th>Revenda</th><th>TVs</th><th>Limite</th></tr></thead><tbody>'+
   h.top_sub.map(r=>'<tr><td>'+esc(r.name)+'</td><td>'+num(r.tvs)+'</td><td>'+(r.limite?num(r.limite):'—')+'</td></tr>').join('')+'</tbody></table>':empty('Nenhuma sub-revenda ainda.'))+'</section>'+
  '<section class="card"><h2>Meu plano</h2><table class="homeTable"><tbody>'+
  '<tr><td>TVs por ativo</td><td><b>'+num(h.plano?.tvs_ativo||0)+'</b> TVs ('+(h.plano?.limite?('máximo '+num(h.plano.limite)):'sem máximo')+')</td></tr>'+
  '<tr><td>TVs por crédito anual</td><td><b>'+num(h.plano?.tvs_anual||0)+'</b></td></tr>'+
  '<tr><td>Trabalha com</td><td>'+esc(h.plano?.trabalha||'—')+'</td></tr>'+
  '<tr><td>Créditos anuais</td><td>'+(h.plano?.creditos_anuais===null||h.plano?.creditos_anuais===undefined?'<b>Ilimitado</b>':'<b>'+num(h.plano.creditos_anuais)+'</b> (1 crédito = 1 TV por 1 ano)')+'</td></tr>'+
  '</tbody></table></section>'+
  (acts.length?'<section class="card"><div class="sectionHead"><h2>Ativações por mês</h2><small>últimos 6 meses</small></div><div class="homeBars">'+
   acts.map(a=>'<div class="homeBarCol"><b>'+num(a.count)+'</b><i style="height:'+Math.max(4,Math.round(110*a.count/maxAct))+'px"></i><small>'+months[Number(a.month.slice(5,7))-1]+'</small></div>').join('')+'</div></section>':'')+
  '<section class="card"><div class="sectionHead"><h2>Últimos cadastros</h2><button type="button" id="homeVerTodos" style="background:transparent;border-color:transparent;color:var(--violet)">Ver todos</button></div>'+
  ((h.ultimos||[]).length?'<table class="homeTable"><thead><tr><th>MAC</th><th>Cliente</th><th>Revenda</th></tr></thead><tbody>'+
   h.ultimos.map(r=>'<tr><td><button type="button" data-recent="'+esc(r.code)+'" style="background:transparent;border-color:transparent;color:var(--violet);padding:2px;min-height:32px">'+esc(byCode[r.code]?mac(byCode[r.code]):r.code)+'</button></td><td>'+esc(r.name||'Sem nome')+'</td><td>'+esc(r.group_name)+'</td></tr>').join('')+'</tbody></table>':empty('Nenhum cadastro recente.'))+'</section>'+
  monitoringCard()+'</div>';
 $('quickActivate').onclick=()=>{activationDraft=null;show('activate')};
 const colocar=$('homeColocar');if(colocar)colocar.onclick=()=>show('resellers');
 const vt=$('homeVerTodas');if(vt)vt.onclick=()=>show('resellers');
 const vto=$('homeVerTodos');if(vto)vto.onclick=()=>openClients('all');
 const calc=$('homeCalc');if(calc)calc.onclick=()=>{const b=$('homeCalcBody');b.hidden=!b.hidden;calc.setAttribute('aria-expanded',String(!b.hidden))};
 startMonitoring();
 if(!homeData&&!homeFetchTimer){homeFetchTimer=setTimeout(()=>{homeFetchTimer=0;if(page!=='home'||!account||$('operation').open)return;api('billing-overview?view=receivables').then(ov=>{homeData=ov?.dashboard?.home||null;if(homeData&&page==='home'&&!$('operation').open)drawHome()}).catch(()=>{})},1200)}
}
function sortPinned(rows){
 // Fixados do próprio usuário primeiro, na ordem em que foram fixados;
 // os demais mantêm a ordem existente (último acesso). Ordenar aqui,
 // antes de paginar, impede fixado preso numa página posterior.
 return rows.map((d,i)=>[d,i]).sort((a,b)=>{
  const pa=a[0].pinned?0:1,pb=b[0].pinned?0:1;
  if(pa!==pb)return pa-pb;
  if(pa===0)return (Number(a[0].pin_order)||0)-(Number(b[0].pin_order)||0)||a[1]-b[1];
  return seen(b[0])-seen(a[0])||a[1]-b[1];
 }).map(x=>x[0]);
}
function visibleClients(){
 const q=mark(query).trim(),compact=/^[a-f0-9:\s-]+$/i.test(q)?q.replace(/[:\s-]/g,''):'';
 return sortPinned(devices.filter(d=>
  (filter==='all'||filter==='soon'&&soon(d)||status(d)===filter)&&
  (!groupFilter||(groupFilter==='owner'?d.group_id==null:String(d.group_id)===groupFilter))&&
  (!q||[d.name,mac(d),d.mac,d.code,group(d)].map(mark).some(m=>m.includes(q))||
   compact&&[d.mac,d.native_mac].filter(Boolean).some(m=>mark(m).replace(/[:-]/g,'').includes(compact)))))
}
function drawClients(){
 $('page').innerHTML='<div class="stack">'+heading('Clientes','',btn('Lixeira ('+num(archivedDevices.length)+')','id="clientTrash" class="trashTop"'))+
  '<section class="card searchCard"><div class="searchFields"><label>Buscar cliente<input id="search" type="search" placeholder="Nome, MAC ou revenda" autocomplete="off" value="'+esc(query)+'"></label>'+
  (account.role==='admin'?'<label>Revenda<select id="groupFilter">'+opt('','Todas as revendas',groupFilter)+opt('owner','WhoVision',groupFilter)+groups.map(g=>opt(g.id,g.name,groupFilter)).join('')+'</select></label>':'')+'</div>'+
  '<div class="filterbar" aria-label="Situação">'+choice.map(([v,t])=>btn(t,'data-filter="'+v+'" aria-pressed="'+(v===filter)+'"')).join('')+'</div></section>'+
  '<div id="rows"></div></div>';
 $('search').oninput=()=>{query=$('search').value;clientPage=1;if(!searchFrame)searchFrame=requestAnimationFrame(()=>{searchFrame=0;drawRows()})};
 $('clientTrash').onclick=()=>{trashPage=1;showClientTrash()};
 if($('groupFilter'))$('groupFilter').onchange=()=>{groupFilter=$('groupFilter').value;clientPage=1;drawRows()};
 drawRows()
}
const trashIcon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M9 6V4h6v2m-9 0 1 14h10l1-14M10 10v6m4-6v6"/></svg>';
const pinIcon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6l-1 7 3.5 3.5a1 1 0 0 1-.7 1.5H7.2a1 1 0 0 1-.7-1.5L10 10z"/><path d="M12 15v6"/></svg>';
const editIcon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m15 5 4 4M4 20l4-.8L20 7l-4-4L4 15z"/></svg>';
function clientCard(d){
 const state=status(d),count=Number.isSafeInteger(d.lists_count)&&d.lists_count>=0?num(d.lists_count):'—';
 const pinned=!!d.pinned,pinLabel=pinned?'Desafixar cliente':'Fixar cliente';
 return '<article class="card client clientPremium" data-client="'+esc(d.code)+'" data-pinned="'+pinned+'"><div class="clientHead">'+
  '<div class="clientName"><span class="clientAvatar" aria-hidden="true">'+esc(String(d.name||'?').trim().slice(0,1).toUpperCase()||'?')+'</span><div class="clientOpenText"><b>'+esc(d.name||'Sem nome')+'</b><small>'+esc(group(d))+'</small></div></div>'+
  '<div class="clientHeadActions"><span class="badge clientStatus" data-status="'+state+'"><i aria-hidden="true"></i>'+esc(labels[state])+'</span>'+
  '<button type="button" class="pinClient" data-client-action="pin" aria-pressed="'+pinned+'" aria-label="'+pinLabel+'" title="'+pinLabel+'"'+(pinBusy.has(d.code)?' disabled aria-busy="true"':'')+'>'+pinIcon+'</button></div></div>'+
  '<div class="clientFacts"><div class="clientMacFact"><small>MAC</small><div><b class="mono">'+esc(mac(d))+'</b>'+btn('Copiar','data-client-action="copy-mac" class="copyMac" aria-label="Copiar MAC"')+'</div></div>'+
  '<div><small>LISTAS</small><b class="clientListNumber" data-client-lists>'+esc(count)+'</b></div>'+
  '<div><small>APARELHO</small><b>'+esc(detailPlatform(d))+'</b>'+(d.platform_observed_at?'<small title="Versão informada em sessão autenticada">'+esc(d.app_version||date(d.platform_observed_at))+'</small>':'')+'</div></div>'+
  '<div class="clientValidity"><small>Validade: '+esc(date(d.expires))+'</small>'+(Number(d.sub_count)>0?'<span class="badge" data-status="active">'+num(d.sub_count)+'/'+num(d.max_sub_devices||4)+' sub-dispositivos'+(Number(d.sub_online)>0?' · '+num(d.sub_online)+' online':'')+'</span>':'')+(d.category==='trial'?'<span class="badge" data-status="active">Teste grátis</span>':d.category==='monthly'?'<span class="badge">Ativo · 1 ano</span>':'')+(soon(d)?'<span class="badge" data-status="soon">A vencer</span>':'')+'</div>'+
  '<div class="clientPrimaryActions"><button type="button" class="primary premiumEdit" data-client-action="detail" aria-label="Editar cliente">'+editIcon+' Editar cliente</button>'+
  '<button type="button" class="clientTrashAction" data-client-action="archive" aria-label="Excluir cliente" title="Mover para lixeira">'+trashIcon+'</button></div>'+
  '<div class="clientQuickActions">'+btn('Listas','data-client-action="m3u"')+btn('Mensagem','data-client-action="whatsapp"')+'</div></article>';
}
function redrawRowsKeepingPlace(code){
 const y=window.scrollY;drawRows();window.scrollTo(0,y);
 Array.from($('page').querySelectorAll('[data-client]')).find(n=>n.dataset.client===code)
  ?.querySelector('[data-client-action=pin]')?.focus({preventScroll:true});
}
async function togglePin(d){
 if(pinBusy.has(d.code))return;
 const target=!d.pinned,before={pinned:!!d.pinned,order:d.pin_order??null};
 pinBusy.add(d.code);
 // Otimista: move já, sem recarregar nem perder busca/filtro/foco.
 d.pinned=target;
 d.pin_order=target?Math.max(0,...devices.map(x=>Number(x.pin_order)||0))+1:null;
 if(target)clientPage=1;
 redrawRowsKeepingPlace(d.code);
 try{
  const result=await api('clients',{action:'pin',code:d.code,pinned:target});
  d.pinned=!!result.pinned;d.pin_order=result.pin_order??null;
  pinBusy.delete(d.code);redrawRowsKeepingPlace(d.code);
  tell(target?'Cliente fixado no topo.':'Cliente desafixado.');
 }catch(err){
  d.pinned=before.pinned;d.pin_order=before.order;
  pinBusy.delete(d.code);redrawRowsKeepingPlace(d.code);
  tell(err.message||'Não foi possível fixar o cliente.');
 }
}
function archiveClient(d){
 modal('Excluir cliente','<p>Você deseja mover <strong>'+esc(d.name||'Sem nome')+'</strong> para a lixeira?</p>'+
  '<p class="mono">'+esc(mac(d))+'</p><div class="importNotice"><strong>O acesso será bloqueado e o cliente sairá da lista ativa.</strong><small>O cadastro, listas e histórico permanecem guardados. A cobrança e a restauração seguem as regras do plano.</small></div>',
  'Mover para lixeira',async()=>{
   const result=await api('clients',{action:'archive',codes:[d.code]});
   if(!Number.isSafeInteger(result.changed)||result.changed<0)throw Error('Resposta de exclusão inválida.');
   await refresh();drawClients();tell('Cliente movido para a lixeira.');
  });
}
function showClientTrash(){
 const pages=Math.max(1,Math.ceil(archivedDevices.length/48));trashPage=Math.min(trashPage,pages);
 modal('Lixeira de clientes','<p class="subtle">Clientes excluídos ficam bloqueados. O histórico não é apagado.</p><div class="rows">'+
  (archivedDevices.slice((trashPage-1)*48,trashPage*48).map(d=>{
    const allowed=account.role==='admin'||d.category!=='monthly';
    return '<div class="entry trashEntry"><strong>'+esc(d.name||'Sem nome')+'</strong><small class="mono">'+esc(mac(d))+'</small>'+
     '<small>'+esc(detailPlatform(d))+' · '+esc(date(d.expires))+'</small>'+
     (allowed?btn('Restaurar cliente','data-restore-client="'+esc(d.code)+'"'):'<small>Restauração de mensalista pelo administrador.</small>')+'</div>';
  }).join('')||empty('A lixeira está vazia.'))+'</div>'+
  (pages>1?'<div class="pager">'+btn('Anterior','id="trashPrev" '+(trashPage===1?'disabled':''))+'<small>'+trashPage+' / '+pages+'</small>'+btn('Próxima','id="trashNext" '+(trashPage===pages?'disabled':''))+'</div>':''),'');
 if($('trashPrev'))$('trashPrev').onclick=()=>{trashPage--;showClientTrash()};
 if($('trashNext'))$('trashNext').onclick=()=>{trashPage++;showClientTrash()};
 for(const button of $('operation').querySelectorAll('[data-restore-client]'))button.onclick=()=>{
  const d=archivedDevices.find(x=>x.code===button.dataset.restoreClient);if(!d)return;
  modal('Restaurar cliente','<p>Restaurar <strong>'+esc(d.name||'Sem nome')+'</strong> e suas listas?</p><p class="subtle">A situação anterior e as regras de validade e cobrança serão respeitadas.</p>','Restaurar acesso',async()=>{
   await api('clients',{action:'restore',codes:[d.code]});await refresh();drawClients();tell('Cliente restaurado.');
  });
 };
}
function drawRows(){
 if(selectedClientCode&&page==='clients'){
  const d=devices.find(x=>x.code===selectedClientCode);
  if(!d){selectedClientCode=null;drawClients();return}
  if($('detailIdentity'))$('detailIdentity').innerHTML=clientIdentityMarkup(d);
  if($('detailSecurity'))$('detailSecurity').innerHTML=clientSecurityMarkup(d);
  if($('detailApp')&&!$('detailApp').contains(document.activeElement)){
   $('detailApp').innerHTML=clientAppMarkup(d);bindClientApp(d);
  }
  if($('detailPlaylists')?.reloadLists)$('detailPlaylists').reloadLists();
  return
 }
 if(!$('rows'))return;
 const rows=visibleClients(),count=Math.max(1,Math.ceil(rows.length/48));clientPage=Math.min(clientPage,count);
 $('rows').innerHTML='<p class="subtle resultCount" role="status">'+num(rows.length)+' '+(rows.length===1?'cliente':'clientes')+'</p><div class="clients">'+
  (rows.slice((clientPage-1)*48,clientPage*48).map(clientCard).join('')||empty('Nenhum cliente encontrado.'))+'</div>'+
  (count>1?'<div class="pager">'+btn('Anterior','data-client-page="-1" '+(clientPage===1?'disabled':''))+'<small>'+clientPage+' / '+count+'</small>'+btn('Próxima','data-client-page="1" '+(clientPage===count?'disabled':''))+'</div>':'');
}
function detailPlatform(d){
 if(!Number(d.platform_observed_at))return 'Não identificado';
 return Object.prototype.hasOwnProperty.call(platforms,d.platform)?(d.platform==='msx_generic'?'Cliente genérico':platforms[d.platform]):'Não identificado'
}
function clientIdentityMarkup(d){
 const state=soon(d)?'soon':status(d);
 const plan={monthly:'Ativo · 1 ano',annual:'Anual (histórico)',trial:'Teste grátis',unclassified:'Não definido'}[d.category]||'Não definido';
 return '<div class="detailHeroTop"><span class="detailAvatar" aria-hidden="true">'+esc(String(d.name||'?').trim().slice(0,1).toUpperCase()||'?')+'</span><div class="detailHeroName"><span class="pageKicker">FICHA DO CLIENTE</span><h1>'+esc(d.name||'Sem nome')+'</h1><div class="inline"><span class="badge" data-status="'+state+'">'+labels[state]+'</span><small>'+esc(group(d))+'</small></div></div><div class="detailHeroAction">'+(d.expires&&d.expires>Date.now()/1000?'':btn('Ativar cliente (1 ano)','data-client-action="renew"',true))+btn('Mensagem','data-client-action="whatsapp"')+'</div></div>'+
 '<div class="detailFacts"><div><small>MAC do dispositivo</small><div class="inline"><b class="mono">'+esc(mac(d))+'</b>'+btn('Copiar','data-client-action="copy-mac" class="copyMac" aria-label="Copiar MAC"')+'</div></div>'+
 '<div><small>Plataforma</small><b id="detailPlatformValue">'+esc(detailPlatform(d))+'</b></div>'+
 '<div><small>Versão do aplicativo</small><b id="detailInstalledVersion">'+esc(d.app_version||'Não informada')+'</b><small>Última versão confirmada pelo dispositivo</small></div><div><small>Validade</small><b>'+esc(date(d.expires))+'</b>'+
  ''+'</div><div><small>Plano</small><b>'+esc(plan)+'</b></div>'+
 '<div><small>Último acesso</small><b id="detailLastAccess">'+esc(time(seen(d))||'Não registrado')+'</b></div>'+
 '<div><small>Telas da lista</small><b>'+esc(Number.isSafeInteger(d.screens)&&d.screens>=1?d.screens+(d.screens===1?' tela':' telas'):'Não informado')+'</b></div>'+
 '<div><small>Validade da lista (provedor)</small><b>'+esc(Number(d.provider_expires)>0?date(d.provider_expires):'Não informado')+'</b></div></div>'+
 (d.financial_blocked?'<p class="detailWarning">Acesso suspenso por bloqueio financeiro da revenda.</p>':'');
}
function clientSecurityMarkup(d){
 const pin=d.parental_pin_enabled?'PIN parental ativo':d.parental_pin_configured?'PIN parental configurado e desativado':'PIN parental não configurado';
 return '<div class="sectionHead"><h2>Segurança e acesso</h2><span class="badge" data-status="'+(d.mac_password_protected?'active':'pending')+'">'+(d.mac_password_protected?'MAC protegido':'Sem senha do MAC')+'</span></div>'+
 '<p class="subtle">'+esc(pin)+'. Redefinir remove o PIN; o cliente cria um novo no aplicativo.</p>'+
 '<div class="detailSecurityActions">'+btn('Senha do MAC','data-client-action="mac-password"')+btn('Sincronização de perfis','data-client-action="cloud"')+
 btn('Redefinir PIN parental','data-client-action="reset-pin"'+(d.parental_pin_configured?'':' disabled title="Nenhum PIN configurado neste aparelho"'))+
 (d.native_mac&&status(d)==='active'&&d.has_catalog?btn('Reconectar aplicativo','data-client-action="reconnect"'):'')+
 btn(d.blocked?'Desbloquear aparelho':'Bloquear aparelho','data-client-action="block" class="dangerAction"')+'</div>';
}
function clientAppMarkup(d){
 const native=['android_tv','android_mobile'].includes(d.platform);
 const cfg=d.player_config&&typeof d.player_config==='object'?d.player_config:{};
 const dis=native?' disabled':'';
 const note=native
  ?'App nativo (Android): nesta versão ele não consome modo de interface, buffer, relay HTTPS nem player abaixo. As opções ficam desativadas para não prometer efeito; elas valem para web/MSX.'
  :Number(d.platform_observed_at)
   ?'Opções aplicadas ao cliente web/MSX no próximo contato do aplicativo.'
   :'Plataforma ainda não identificada: as opções valem para web/MSX; se o cliente usar o app nativo, elas podem não ter efeito.';
 const select=(id,label,options,value)=>'<label>'+esc(label)+'<select id="'+id+'"'+dis+'>'+
  options.map(([v,t])=>opt(v,t,value)).join('')+'</select></label>';
 return '<div class="sectionHead"><div><span class="sectionLabel">APLICATIVO</span><h2>Configuração do aparelho</h2></div></div>'+
 '<p class="appConfigNote">'+esc(note)+'</p>'+
 '<form id="detailAppForm" class="form" autocomplete="off">'+
 select('detailUiMode','Modo de interface (web/MSX)',[['auto','Automático'],['animated','Animado completo'],['performance','Modo desempenho']],d.ui_mode||'auto')+
 select('detailBufferMode','Buffer de reprodução (web/MSX)',[['low','Baixo'],['balanced','Equilibrado'],['high','Alto']],cfg.buffer_mode||'balanced')+
 select('detailAndroidPlayer','Player (web/Android web)',[['exoplayer','ExoPlayer'],['web','Web']],cfg.android_player||'exoplayer')+
 '<label class="checkRow"><input id="detailRelayHttps" type="checkbox"'+(cfg.https_relay===false?'':' checked')+dis+'> Relay HTTPS (web/MSX)</label>'+
 '<div class="detailSaveRow"><p id="detailAppStatus" role="status" aria-live="polite"></p>'+
 '<button type="submit" class="primary" id="detailAppSave"'+dis+'>Salvar configuração</button></div></form>';
}
function bindClientApp(d){
 const form=$('detailAppForm');if(!form)return;
 form.onsubmit=e=>{
  e.preventDefault();
  const submit=$('detailAppSave'),feedback=$('detailAppStatus');
  busyButton(submit,async()=>{
   feedback.textContent='Salvando…';
   try{
    await api('devices/'+encodeURIComponent(d.code)+'/config',{
     ui_mode:$('detailUiMode').value,
     player_config:{buffer_mode:$('detailBufferMode').value,
      https_relay:$('detailRelayHttps').checked,
      android_player:$('detailAndroidPlayer').value}});
    try{await refresh()}catch(_){}
    if(form.isConnected&&selectedClientCode===d.code){drawRows();const f=$('detailAppStatus');if(f)f.textContent='Configuração salva.'}
    tell('Configuração do aparelho salva.');
   }catch(err){if(form.isConnected)feedback.textContent=err.message}
  });
 };
}
function resetParentalPin(d){
 modal('Redefinir PIN parental',
  '<p>O PIN parental de <strong>'+esc(d.name||mac(d))+'</strong> será removido. O conteúdo protegido fica sem trava até o cliente criar um novo PIN no aplicativo.</p>',
  'Redefinir PIN',async()=>{
   await api(actionPath(d,'reset_pin'),{action:'reset_pin'});
   try{await refresh()}catch(_){}
   if(page==='clients')drawRows();
   tell('PIN parental removido. O cliente pode criar um novo no aplicativo.');
  });
}
function reconnectClient(d){
 if(!d.native_mac||status(d)!=='active'||!d.has_catalog)return;
 modal('Reconectar aplicativo',
  '<p>Use somente se este aparelho estiver com uma sessão antiga presa. A sessão anterior de <strong>'+esc(d.name||mac(d))+'</strong> será encerrada, permitindo que o aparelho cadastrado volte a entrar pelo MAC.</p><p>O cadastro, a validade, o catálogo e os perfis serão mantidos. Se a única lista concluída estiver desvinculada, ela será selecionada novamente sem reimportar. Se houver várias, selecione a desejada no gerenciamento de listas. Feche e reabra o aplicativo neste aparelho. Confirme apenas se estiver com ele em mãos.</p>',
  'Confirmar reconexão',async()=>{
   await api(actionPath(d,'force_logout'),{action:'force_logout',restore_playlist:true});
   tell('Reconexão autorizada. Reabra o aplicativo no aparelho cadastrado.');
  });
}
function clientDetailMarkup(d){
 return '<article class="stack clientDetail" data-client="'+esc(d.code)+'"><div class="detailTrail">'+btn('‹ Voltar aos clientes','id="detailBack"')+'<small>Clientes / Ficha do cliente</small></div>'+
 '<section class="card detailHero" id="detailIdentity">'+clientIdentityMarkup(d)+'</section>'+
 '<div class="detailColumns"><div class="stack detailLeft"><section class="card detailSection"><div class="sectionHead"><div><span class="sectionLabel">CADASTRO</span><h2>Dados do cliente</h2><p class="subtle">Informações de contato e identificação.</p></div></div>'+
 '<form id="detailForm" class="form" autocomplete="off">'+field('detailName','Nome do cliente','text','required maxlength="100" value="'+esc(d.name||'')+'"')+
 field('detailPhone','WhatsApp (opcional)','tel','maxlength="22" value="'+esc(d.customer_whatsapp||'')+'"')+
 '<label>Observações internas (opcional)<textarea id="detailNotes" rows="3" maxlength="1000" placeholder="Informações úteis para o atendimento">'+esc(d.notes||'')+'</textarea></label>'+
 '<div class="detailSaveRow"><p id="detailSaveStatus" role="status" aria-live="polite"></p><button type="submit" class="primary" id="detailSave">Salvar dados</button></div></form></section>'+
 '<section class="card detailSection" id="detailSecurity">'+clientSecurityMarkup(d)+'</section>'+
 '<section class="card detailSection" id="detailLoginAlias"><div class="sectionHead"><h2>Login do cliente</h2></div>'+
 '<p class="subtle">Opcional: crie um usuário e senha de login próprios para este cliente (ex.: doctor123). Os dados reais da lista não mudam e não são mostrados no aplicativo.</p>'+
 '<div id="loginAliasBody" aria-live="polite"><p>Carregando login…</p></div></section>'+
 '<section class="card detailSection subCard" id="detailSubDevices"><div class="sectionHead"><div><span class="sectionLabel">APARELHOS DA FAMÍLIA</span><h2>Sub-dispositivos e perfis</h2><p class="subtle">Até 4 aparelhos extras e 4 perfis por cliente, sem crédito adicional. As telas simultâneas do provedor continuam respeitadas.</p></div></div><div id="subDevicesBody" aria-live="polite"><p>Carregando aparelhos…</p></div></section>'+
 '<section class="card detailSection" id="detailApp">'+clientAppMarkup(d)+'</section></div>'+
 '<section class="card detailSection playlistSection"><div class="sectionHead"><div><span class="sectionLabel">CONTEÚDO</span><h2>Listas de reprodução <span id="detailPlaylistCount" class="badge" hidden></span></h2><p class="subtle">Gerencie as listas vinculadas ao aparelho.</p></div>'+btn('+ Adicionar lista','id="detailAddPlaylist"',true)+'</div>'+
 '<div class="playlistPrivacy"><span aria-hidden="true">◈</span><small>Por segurança, as URLs atuais não são exibidas. Você pode substituir uma lista sem apagar a versão válida durante a importação.</small></div>'+
 '<div class="rows" id="detailPlaylists" aria-live="polite" aria-busy="true"><p>Carregando listas…</p></div>'+
 '<div class="stack" id="dnsMigration"><h3>Migrar de servidor (DNS)</h3>'+
 '<p class="subtle">Troca só o DNS, mantendo o mesmo usuário e senha da lista. O destino precisa estar cadastrado e ativo; ele é validado antes e todo o conteúdo (canais, filmes, séries, capas e guia) é reimportado. A lista atual só é substituída quando a nova estiver completa — se falhar, nada muda. Favoritos e progresso são preservados.</p>'+
 '<div id="dnsMigrationBody" aria-live="polite"><p>Carregando servidores…</p></div></div></section></div></article>';
}
function openClientDetail(d){
 readDraft();page='clients';selectedClientCode=d.code;detailFromList=true;pushHistory();draw();
 const h=$('page').querySelector('h1');if(h){h.tabIndex=-1;h.focus({preventScroll:true})}
 window.scrollTo(0,0)
}

function bindDnsMigration(d){
 const body=$('dnsMigrationBody');if(!body)return;
 let groupId=0,rows=[],jobs=[],timer=0;
 const phaseLabel={queued:'Na fila',connecting:'Conectando ao novo servidor',validating:'Validando destino e catálogo',xtream_auth:'Autenticando no novo servidor',indexing_live:'Importando canais ao vivo',indexing_movies:'Importando filmes',indexing_series:'Importando séries',ingesting:'Recebendo lista',finalizing:'Publicando',waiting_rate_limit:'Aguardando limite do provedor',running:'Importando',ready:'Migração concluída',failed:'Falhou — lista anterior preservada'};
 const countsText=c=>c?('ao vivo '+num(c.live||0)+' · filmes '+num(c.movies??c.movie??0)+' · séries '+num(c.series||0)):'';
 async function poll(){
  if(!jobs.length||!body.isConnected)return;
  try{
   const data=await api('dns-migration',{action:'status',group_id:groupId,jobs});
   const el=$('dnsMigrationJobs');if(!el)return;
   el.innerHTML=data.jobs.map(j=>'<p>'+esc(phaseLabel[j.phase]||phaseLabel[j.state]||j.state)+
    (j.processed_counts?' · '+esc(countsText(j.processed_counts)):'')+
    (j.state==='ready'&&j.counts?' · '+esc(countsText(j.counts)):'')+
    (j.state==='failed'&&j.failure_reason?' · '+esc(j.failure_reason):'')+'</p>').join('');
   if(data.jobs.some(j=>j.state==='queued'||j.state==='running'))timer=setTimeout(poll,3000);
   else if(data.jobs.every(j=>j.state==='ready')){tell('Migração de DNS concluída.');refreshDetailLists(d)}
  }catch(e){const el=$('dnsMigrationJobs');if(el)el.textContent=e.message}
 }
 api('dns-migration',{action:'client',group_id:Number(d.group_id||0),code:d.code}).then(info=>{
  if(!body.isConnected)return;
  groupId=info.group_id;
  const enabled=(info.servers||[]).filter(x=>x.enabled);
  const current=(info.lists||[]).map(r=>'<p>'+esc(r.name)+' · '+esc(r.mode)+' · DNS atual: '+esc(r.current)+(r.pending?' · importação em andamento':'')+'</p>').join('');
  if(!info.lists.length){body.innerHTML='<p class="subtle">Nenhuma lista com origem salva para migrar.'+(info.unknown?' Há lista antiga sem origem verificável: substitua a origem da lista antes.':'')+'</p>';return}
  if(!enabled.length){body.innerHTML=current+'<p class="subtle">Nenhum DNS de destino cadastrado e ativo para a revenda deste cliente. Cadastre em Configurações e volte aqui.</p>';return}
  body.innerHTML=current+
   '<form id="dnsMigrationForm" class="form" autocomplete="off"><label>DNS de destino<select id="dnsMigrationNew" required>'+
   enabled.map(x=>'<option value="'+esc(x.id)+'">'+esc((x.label?x.label+' · ':'')+x.url)+'</option>').join('')+
   '</select></label><button class="primary" id="dnsMigrationPreview">Consultar e validar</button></form>'+
   '<div id="dnsMigrationRows" class="rows"></div><p id="dnsMigrationStatus" role="status"></p>'+
   '<button id="dnsMigrationStart" class="primary" hidden>Migrar selecionadas</button><div id="dnsMigrationJobs" aria-live="polite"></div>';
  $('dnsMigrationForm').onsubmit=e=>{e.preventDefault();busyButton($('dnsMigrationPreview'),async()=>{
   clearTimeout(timer);jobs=[];
   const data=await api('dns-migration',{action:'preview',group_id:groupId,code:d.code,new_id:Number($('dnsMigrationNew').value)});
   rows=data.rows;
   $('dnsMigrationRows').innerHTML=rows.map((r,i)=>'<label class="checkRow"><input type="checkbox" data-migration-row="'+i+'" '+(r.eligible?'checked':'disabled')+'> '+esc(r.name)+' · '+esc(r.current)+' → '+esc(data.destination)+(r.eligible?'':' · '+esc(r.reason))+'</label>').join('')||'<p>Nenhuma lista encontrada.</p>';
   $('dnsMigrationStatus').textContent=data.eligible?data.eligible+' lista(s) pronta(s) para migrar com o mesmo usuário e senha.':'Nenhuma lista elegível para este destino.';
   $('dnsMigrationStart').hidden=!data.eligible;
  }).catch(err=>{$('dnsMigrationStatus').textContent=err.message})};
  $('dnsMigrationStart').onclick=()=>busyButton($('dnsMigrationStart'),async()=>{
   const selected=Array.from(body.querySelectorAll('[data-migration-row]:checked')).map(cb=>{const r=rows[Number(cb.dataset.migrationRow)];return{owner:r.owner,revision:r.revision}});
   if(!selected.length)throw Error('Selecione ao menos uma lista.');
   if(!confirm('Migrar '+selected.length+' lista(s) para o novo DNS, mantendo o mesmo usuário e senha? A lista atual só é trocada quando a nova estiver completa.'))return;
   $('dnsMigrationStatus').textContent='Validando o destino com o mesmo usuário e senha…';
   const data=await api('dns-migration',{action:'enqueue',group_id:groupId,code:d.code,new_id:Number($('dnsMigrationNew').value),selected});
   jobs=data.jobs;$('dnsMigrationStart').hidden=true;
   $('dnsMigrationStatus').textContent=data.message||'Migração enfileirada.';
   poll();
  }).catch(err=>{$('dnsMigrationStatus').textContent=err.message});
 }).catch(e=>{if(body.isConnected)body.innerHTML='<p class="subtle">'+esc(e.message)+'</p>'});
}
function bindLoginAlias(d){
 const body=$('loginAliasBody');if(!body)return;
 const draw=info=>{
  if(!body.isConnected)return;
  const a=info.login_alias||{};
  body.innerHTML=
   (a.configured?'<p>Login novo <strong>'+esc(a.alias)+'</strong> · '+(a.enabled?'ativo':'desativado')+
    ' · '+(a.mode==='alias_only'?'somente login novo (tradicional recusado)':'login novo e tradicional')+
    (a.last_used_at?' · último uso '+esc(time(a.last_used_at)):'')+'</p>'
    :'<p class="subtle">Nenhum login novo configurado. O cliente entra com o usuário e senha reais da lista.</p>')+
   '<form id="loginAliasForm" class="form" autocomplete="off">'+
   field('loginAliasUser','Usuário de login','text','required maxlength="32" placeholder="ex.: doctor123" value="'+esc(a.alias||'')+'"')+
   field('loginAliasPass','Senha de login'+(a.configured?' (vazia mantém a atual)':''),'password','maxlength="128" autocomplete="new-password" placeholder="ex.: admin123"')+
   '<label>Quais logins funcionam<select id="loginAliasMode">'+
   '<option value="both"'+(a.mode!=='alias_only'?' selected':'')+'>Login novo e tradicional</option>'+
   '<option value="alias_only"'+(a.mode==='alias_only'?' selected':'')+'>Somente login novo</option></select></label>'+
   '<label class="checkRow"><input id="loginAliasEnabled" type="checkbox"'+(!a.configured||a.enabled?' checked':'')+'> Login novo ativo</label>'+
   '<div class="detailSaveRow"><p id="loginAliasStatus" role="status" aria-live="polite"></p>'+
   '<button type="submit" class="primary" id="loginAliasSave">'+(a.configured?'Salvar login':'Criar login novo')+'</button></div></form>'+
   (a.configured?'<div class="detailSecurityActions">'+
    btn(a.enabled?'Desativar login novo':'Ativar login novo','id="loginAliasToggle"')+
    btn('Remover login novo','id="loginAliasRemove" class="dangerAction"')+'</div>':'');
  $('loginAliasForm').onsubmit=e=>{
   e.preventDefault();
   const status=$('loginAliasStatus');
   busyButton($('loginAliasSave'),async()=>{
    status.textContent='Salvando…';
    try{
     const data=await api('login-alias',{action:'set',code:d.code,
      alias:$('loginAliasUser').value.trim(),password:$('loginAliasPass').value,
      mode:$('loginAliasMode').value,enabled:$('loginAliasEnabled').checked});
     draw(data);tell('Login do cliente salvo.');
    }catch(err){if(body.isConnected)status.textContent=err.message}
   });
  };
  const toggle=$('loginAliasToggle');
  if(toggle)toggle.onclick=()=>busyButton(toggle,async()=>{
   const data=await api('login-alias',{action:a.enabled?'disable':'enable',code:d.code});
   draw(data);tell(a.enabled?'Login novo desativado.':'Login novo ativado.');
  }).catch(err=>tell(err.message));
  const remove=$('loginAliasRemove');
  if(remove)remove.onclick=()=>{
   if(!confirm('Remover o login novo deste cliente? Ele volta a entrar só com o usuário e senha reais da lista.'))return;
   busyButton(remove,async()=>{
    const data=await api('login-alias',{action:'remove',code:d.code});
    draw(data);tell('Login novo removido.');
   }).catch(err=>tell(err.message));
  };
 };
 api('login-alias',{action:'get',code:d.code}).then(draw)
  .catch(e=>{if(body.isConnected)body.innerHTML='<p class="subtle">'+esc(e.message)+'</p>'});
}
function bindSubDevices(d){
 const body=$('subDevicesBody');if(!body)return;
 const kindLabel={live:'Ao vivo',movie:'Filme',series:'Série',vod:'Filme/Série'};
 const stateLabel={playing:'assistindo',paused:'pausado',buffering:'carregando',stopped:'parado'};
 const initial=n=>esc(String(n||'?').trim().slice(0,1).toUpperCase()||'?');
 const draw=info=>{
  if(!body.isConnected)return;
  const subs=info.sub_devices||[],maxSub=info.max_sub_devices||4,maxProf=info.max_profiles||4;
  const profiles=info.profiles||[],profilesTotal=info.profiles_total??profiles.length;
  const slots=Array.from({length:maxSub},(_,i)=>'<span class="subSlot" data-on="'+(i<subs.length)+'" aria-hidden="true"></span>').join('');
  const rows=subs.map(s=>{
   const w=s.watching;
   const watch=w?('<p class="subWatching">'+(s.online?'● ':'')+esc(kindLabel[w.kind]||w.kind||'Conteúdo')+' · <strong>'+esc(w.title||w.series_title||'')+'</strong>'+
    (w.season?' · T'+num(w.season)+' E'+num(w.episode||0):'')+' · '+esc(stateLabel[w.state]||w.state||'')+
    (w.watching_seconds?' · há '+num(Math.max(1,Math.round(w.watching_seconds/60)))+' min':'')+'</p>'):'';
   return '<article class="subRow" data-online="'+!!s.online+'" data-blocked="'+!!s.blocked+'">'+
    '<div class="subHead"><span class="subAvatar" aria-hidden="true">'+initial((s.profile&&s.profile.name)||s.name)+'</span>'+
    '<div class="subWho"><b>'+esc(s.name)+'</b><small class="mono">'+esc(s.mac)+'</small></div>'+
    '<span class="badge" data-status="'+(s.blocked?'blocked':s.online?'active':'pending')+'">'+(s.blocked?'Bloqueado':s.online?'Online agora':'Offline')+'</span></div>'+
    '<div class="subMeta">'+
    ((s.profile&&s.profile.name)?'<span>Perfil: '+esc(s.profile.name)+'</span>':'<span>Sem perfil em uso</span>')+
    (s.platform?'<span>'+esc(s.platform)+'</span>':'')+
    (s.app_version?'<span>App '+esc(s.app_version)+'</span>':'')+
    '<span>Último acesso: '+esc(time(s.last_seen_at)||'—')+'</span>'+
    '<span>Desde '+esc(time(s.created_at)||'—')+'</span></div>'+watch+
    '<div class="subActions">'+
    btn('Renomear','data-sub-action="rename" data-sub-id="'+esc(s.id)+'"')+
    btn(s.blocked?'Desbloquear':'Bloquear','data-sub-action="'+(s.blocked?'unblock':'block')+'" data-sub-id="'+esc(s.id)+'"')+
    btn('Remover','data-sub-action="revoke" data-sub-id="'+esc(s.id)+'" class="dangerAction"')+
    '</div></article>';
  }).join('');
  const profileChips=profiles.map(p=>'<span class="profileChip"><span class="subAvatar" aria-hidden="true">'+initial(p.name)+'</span><b>'+esc(p.name)+'</b>'+(p.kids?'<small>Infantil · PIN</small>':'')+'</span>').join('');
  body.innerHTML=
   '<div class="subHead"><div class="subSlots" role="img" aria-label="'+subs.length+' de '+maxSub+' vagas usadas">'+slots+'</div>'+
   '<b>'+subs.length+'/'+maxSub+' sub-dispositivos</b><small class="subtle">'+(maxSub-subs.length>0?(maxSub-subs.length)+' vaga(s) livre(s): o cliente entra em outro aparelho com o mesmo login e ele vira sub-dispositivo automaticamente.':'Todas as vagas em uso. Remova um aparelho para liberar outra vaga.')+'</small></div>'+
   '<div class="subGrid">'+(rows||'<div class="monitoringEmpty"><strong>Nenhum sub-dispositivo ainda</strong><small>Quando o cliente entrar com o mesmo login em outro aparelho, ele aparece aqui — sem gastar crédito.</small></div>')+'</div>'+
   '<h3 style="margin-top:18px">Perfis do aplicativo · '+profilesTotal+'/'+maxProf+'</h3>'+
   '<div class="profileRow">'+(profileChips||'<span class="subtle">Nenhum perfil criado no aplicativo ainda.</span>')+'</div>'+
   '<p class="subtle">Favoritos e progresso são por perfil e sincronizam entre o aparelho principal e os sub-dispositivos. Perfil infantil usa o PIN parental do cliente.</p>'+
   '<p id="subDevicesStatus" role="status" aria-live="polite"></p>';
  for(const b of body.querySelectorAll('[data-sub-action]')){
   b.onclick=()=>{
    const id=b.dataset.subId,action=b.dataset.subAction;
    const sub=subs.find(x=>x.id===id);
    let payload={action,code:d.code,sub_id:id};
    if(action==='rename'){
     const name=prompt('Novo nome deste aparelho:',sub?sub.name:'');
     if(name===null)return;
     if(!name.trim()){tell('Informe um nome.');return}
     payload.name=name.trim();
    }
    if(action==='block'&&!confirm('Bloquear '+(sub?sub.name:'este aparelho')+'? A sessão dele cai na hora e ele só volta se você desbloquear e o cliente entrar de novo.'))return;
    if(action==='revoke'&&!confirm('Remover '+(sub?sub.name:'este aparelho')+'? A vaga é liberada e ele precisará entrar de novo com o login do cliente para voltar.'))return;
    busyButton(b,async()=>{
     const data=await api('sub-devices',payload);
     draw(data);
     tell(action==='rename'?'Aparelho renomeado.':action==='block'?'Aparelho bloqueado.':action==='unblock'?'Aparelho desbloqueado.':'Aparelho removido; vaga liberada.');
    }).catch(err=>{const st=$('subDevicesStatus');if(st)st.textContent=err.message;tell(err.message)});
   };
  }
 };
 api('sub-devices',{action:'get',code:d.code}).then(draw)
  .catch(e=>{if(body.isConnected)body.innerHTML='<p class="subtle">'+esc(e.message)+'</p>'});
}

function drawClientDetail(d){
 $('currentPage').textContent='Ficha do cliente';
 $('page').innerHTML=clientDetailMarkup(d);
 if(detailDraft&&detailDraft.code===d.code){
  $('detailName').value=detailDraft.name;$('detailPhone').value=detailDraft.phone;
  $('detailNotes').value=detailDraft.notes;
 }
 $('detailBack').onclick=()=>{const code=selectedClientCode;
  if(detailFromList){pendingFocusClient=code;history.back();return}
  show('clients');Array.from($('page').querySelectorAll('[data-client]')).find(n=>n.dataset.client===code)?.querySelector('[data-client-action=detail]')?.focus()};
 const form=$('detailForm');
 form.onsubmit=e=>{
  e.preventDefault();const name=$('detailName').value.trim(),phone=$('detailPhone').value.trim(),notes=$('detailNotes').value.trim();
  if(!name){$('detailName').setCustomValidity('Informe o nome do cliente.');$('detailName').reportValidity();return}
  const submit=$('detailSave');const feedback=$('detailSaveStatus');
  busyButton(submit,async()=>{
   feedback.textContent='Salvando…';
   try{
    await api('clients',{action:'edit',code:d.code,name,customer_whatsapp:phone,notes});
    detailDraft=null;
    // No category, group, validity, credit, login or playlist change is sent.
    try{await refresh()}catch(_){if(form.isConnected)feedback.textContent='Dados salvos. Atualize a página para conferir.';tell('Cliente atualizado.');return}
    if(form.isConnected&&selectedClientCode===d.code){
     const updated=devices.find(x=>x.code===d.code);
     if(updated){$('detailName').value=updated.name||'';$('detailPhone').value=updated.customer_whatsapp||'';$('detailNotes').value=updated.notes||''}
     drawRows();feedback.textContent='Dados salvos.';
    }
    tell('Cliente atualizado.');
   }catch(err){if(form.isConnected)feedback.textContent=err.message}
  })
 };
 $('detailName').oninput=()=>$('detailName').setCustomValidity('');
 bindClientApp(d);
 bindLoginAlias(d);
 bindSubDevices(d);
 $('detailAddPlaylist').onclick=()=>addClientPlaylist(d);
 bindDnsMigration(d);
 const list=$('detailPlaylists');
 bindPlaylistRows(d,list,()=>list.isConnected&&selectedClientCode===d.code,true);
}
function refreshDetailLists(d){
 const list=$('detailPlaylists');
 if(page==='clients'&&selectedClientCode===d.code&&list?.isConnected&&list.reloadLists){list.reloadLists();return true}
 return false
}
function editPlaylistSource(d,r){
 modal('Substituir origem da lista','<p><strong>'+esc(r.name||'Lista')+'</strong></p><p class="subtle">A versão válida será mantida até que a nova origem seja validada.</p>'+
  field('detailSourceUrl','Nova URL M3U','url','required maxlength="4000" autocomplete="off" spellcheck="false"'),'Salvar nova origem',async()=>{
   const url=normalizeUrl($('detailSourceUrl'));if(!url)throw Error('Informe uma URL M3U válida.');
   const result=await api('playlists',{action:'refresh',code:d.code,playlist:r.id,url,apply_on_device:!!r.selected});trackSync(d.code,result,r.name||'Atualização de lista');
   tell('Nova origem enviada para validação.');if(!refreshDetailLists(d))setTimeout(()=>managePlaylists(d),0)
 });
 $('detailSourceUrl').oninput=()=>$('detailSourceUrl').setCustomValidity('')
}

function editExpiry(d){
 let quote=null,id=null;
 const original=Number(d.expires),today=expiryDateBrt(dateNow());
 modal('Alterar vencimento','<p><strong>'+esc(d.name||'Sem nome')+'</strong> · '+esc(mac(d))+'</p>'+
  '<div class="importNotice"><strong>30 dias = 1 crédito mensal</strong><small>'+ (d.category==='trial'?'Prorrogar o teste converte o cliente ao plano mensal e debita somente os dias adicionais. ':'')+'O saldo é contabilizado em dias inteiros. Reduzir a validade não gera estorno automático. A licença anual e faturas existentes não são alteradas.</small></div>'+
  field('expiryDate','Nova data de vencimento (Brasília)','date','required min="'+esc(today)+'" value="'+esc(expiryDateBrt(original))+'"')+
  btn('Calcular ajuste','id="previewExpiry"')+'<div id="expiryQuote" role="status" aria-live="polite"></div>',
  'Confirmar alteração',async()=>{
   if(!quote||!quote.can_apply||quote.date!==$('expiryDate').value)throw Error('Calcule o ajuste antes de confirmar.');
   const result=await api('clients',{action:'expiry_adjust',code:d.code,expected_expires:original,date:quote.date,quoted_expires:quote.expires,quoted_days:quote.charged_days,request_id:id});
   if(!result.ok)throw Error('Alteração não confirmada.');
   await refresh();drawRows();tell('Validade alterada. '+(result.charged_days?num(result.charged_days)+' dia(s) debitado(s).':'Sem débito de créditos.'));
  });
 const input=$('expiryDate'),submit=$('operationSubmit'),feedback=$('expiryQuote');
 submit.disabled=true;
 input.oninput=()=>{quote=null;id=null;submit.disabled=true;feedback.textContent=''};
 $('previewExpiry').onclick=()=>busyButton($('previewExpiry'),async()=>{
  if(!input.reportValidity())return;
  const selected=input.value;submit.disabled=true;quote=null;feedback.textContent='Calculando…';
  try{
   const q=await api('clients',{action:'expiry_quote',code:d.code,expected_expires:original,date:selected});
   if(input.value!==selected)return;
   quote=Object.assign(q,{date:selected});id=requestId();
   feedback.innerHTML='<div class="importNotice"><strong>Nova validade: '+esc(date(q.expires))+'</strong><small>'+
    (q.added_days?num(q.added_days)+' dias adicionais':'Nenhum dia adicional')+' · Débito: '+esc(monthlyCreditText(q.charged_days))+
    (q.available_days!==null?' · Saldo atual: '+esc(monthlyCreditText(q.available_days))+' ('+num(q.available_days)+' dias)':'')+
    (q.can_apply&&q.available_days!==null?' · Saldo após: '+esc(monthlyCreditText(q.available_days-q.charged_days)):'')+
    '</small>'+(q.reason?'<small>'+esc(q.reason)+'</small>':'')+'</div>';
   submit.disabled=!q.can_apply;
  }catch(err){feedback.textContent=err.message}
 });
}
function grantMonthlyDays(w){
 let id=null,signature='';
 modal('Adicionar pré-pago mensal','<p><strong>'+esc(w.name)+'</strong></p>'+
  '<div class="importNotice"><strong>Carteira pré-paga separada</strong><small>1 crédito pré-pago = 30 dias, debitado nas renovações mensais. É separado do saldo de créditos mensais da revenda e não permite duplicar cobrança por fatura. Novas renovações mensais da revenda com carteira ativa debitarão 30 dias.</small></div>'+
  field('dayGrantQty','Créditos pré-pagos (1 = 30 dias)','number','required min="1" max="1000000" step="1"')+
  field('dayGrantReason','Justificativa','text','required minlength="3" maxlength="250"'),'Adicionar créditos',async()=>{
   const quantity=Number($('dayGrantQty').value),reason=$('dayGrantReason').value.trim(),key=JSON.stringify([quantity,reason]);
   if(signature!==key){signature=key;id=requestId()}
   const result=await api('monthly',{action:'credit_grant',group_id:w.group_id,quantity,reason,request_id:id});
   tell('Pré-pago mensal adicionado. Saldo: '+monthlyCreditText(result.available_days));draw()
  });
}
function renameClientPlaylist(d,r){
 modal('Renomear lista',field('detailPlaylistName','Nome da lista','text','required maxlength="80" value="'+esc(r.name||'')+'"'),'Salvar nome',async()=>{
  const name=$('detailPlaylistName').value.trim();if(!name)throw Error('Informe um nome para a lista.');
  await api('playlists',{action:'rename',code:d.code,playlist:r.id,name});tell('Nome da lista atualizado.');if(!refreshDetailLists(d))setTimeout(()=>managePlaylists(d),0);
 })
}
function blockClient(d){
 modal(d.blocked?'Desbloquear aparelho':'Bloquear aparelho',
  '<p>'+(d.blocked?'O acesso poderá voltar se a licença estiver válida.':'O aparelho deixa de acessar o catálogo.')+'</p>',
  d.blocked?'Desbloquear':'Bloquear',async()=>{
   await api('clients',{action:d.blocked?'unblock':'block',code:d.code});await refresh();drawRows();tell('Situação atualizada.');
 });
}
function openActivation(d){
 activationDraft=d?{code:mac(d),name:d.name||'',phone:d.customer_whatsapp||''}:null;
 show('activate')
}
function drawActivation(){
 const d=activationDraft||{};
 const segs=String(d.code||'').replace(/[^0-9A-Fa-f]/g,'').toUpperCase().match(/.{1,2}/g)||[];
 const segInputs=[0,1,2,3,4,5].map(i=>'<input id="macSeg'+i+'" class="macSeg" maxlength="2" inputmode="text" autocomplete="off" autocapitalize="characters" spellcheck="false" aria-label="MAC parte '+(i+1)+'" value="'+esc(segs[i]||'')+'">').join('<span aria-hidden="true">:</span>');
 $('page').innerHTML='<div class="stack"><p class="crumb"><a href="/admin/clients">Clientes</a> / Ativar</p>'+
  heading('Ativar cliente','Três passos. A TV libera sozinha em alguns segundos. Se o cliente tiver usuário e senha da lista, ele também pode entrar sozinho na TV com o seu código de provedor <b id="activationProviderCode">…</b>.')+
  '<form id="activateForm" class="card form" autocomplete="off"><input type="hidden" id="activationCode" value="'+esc(d.code||'')+'">'+
  '<section id="actStep1"><p class="stepNum">1</p><h2>MAC da TV</h2><p class="subtle">É o código que aparece na tela da TV. Pode colar inteiro no primeiro quadrado.</p>'+
  '<div class="macSegs">'+segInputs+'</div>'+
  field('customer','Nome do cliente (opcional)','text','maxlength="100" placeholder="Ex.: João sala" value="'+esc(d.name||'')+'"')+
  field('activationWhatsApp','WhatsApp (opcional)','tel','maxlength="22" placeholder="(11) 98877-6655" value="'+esc(d.phone||'')+'"')+
  '<button type="button" class="primary full" id="actNext1">Continuar</button></section>'+
  '<section id="actStep2" hidden><p class="stepNum">2</p><h2>Lista do cliente</h2><p class="subtle">Cole a lista M3U ou a DNS do servidor cadastrada. A TV libera sozinha após a validação.</p>'+
  field('m3uUrl','Lista M3U / DNS (URL)','url','required maxlength="4000" inputmode="url" autocomplete="off" spellcheck="false" placeholder="https://servidor…/"')+
  '<details><summary>Mais opções</summary>'+field('newMacPassword','Senha do MAC (opcional)','password','minlength="8" maxlength="128" autocomplete="new-password"')+'</details>'+
  '<div class="row"><button type="button" id="actBack2">Voltar</button><button type="button" class="primary" id="actNext2">Continuar</button></div></section>'+
  '<section id="actStep3" hidden><p class="stepNum">3</p><h2>Confirmar ativação</h2><div id="actSummary" class="stack"></div>'+
  '<p class="subtle">Validade da ativação: <b>1 ano</b>. A cobrança da revenda é por ativos, na fatura mensal — cliente não tem renovação de 30 dias.</p>'+
  '<p id="activationStatus" role="status"></p><div class="row"><button type="button" id="actBack3">Voltar</button><button class="primary" id="activate">Ativar cliente (1 ano)</button></div></section></form>'+
  '<p class="card secondaryLink"><a href="/admin/trial">Liberar teste grátis</a><small>Configure um acesso de avaliação.</small></p>'+
  (account.role==='reseller'?'<section class="card">'+btn('Vincular TV com código','id="claim"')+'</section>':'')+'</div>';
 const code=$('activationCode'),url=$('m3uUrl');
 const segEls=[0,1,2,3,4,5].map(i=>$('macSeg'+i));
 const syncMac=()=>{code.value=segEls.map(x=>x.value.trim().toUpperCase()).filter(Boolean).join(':')};
 segEls.forEach((el,i)=>{el.oninput=()=>{let v=el.value.replace(/[^0-9A-Fa-f]/g,'').toUpperCase();
   if(v.length>2){const parts=v.match(/.{1,2}/g)||[];segEls.forEach((x,j)=>x.value=parts[j]||'');syncMac();segEls[Math.min(5,parts.length-1)].focus();return}
   el.value=v;syncMac();if(v.length===2&&i<5)segEls[i+1].focus()};
  el.onkeydown=e=>{if(e.key==='Backspace'&&!el.value&&i>0)segEls[i-1].focus()}});
 const showStep=n=>{[1,2,3].forEach(x=>$('actStep'+x).hidden=x!==n)};
 $('actNext1').onclick=()=>{syncMac();if(!normalizeCode(code.value)){$('activationStatus')&&($('activationStatus').textContent='');segEls[0].setCustomValidity('Informe um MAC válido.');segEls[0].reportValidity();segEls[0].setCustomValidity('');return}showStep(2);url.focus()};
 $('actBack2').onclick=()=>showStep(1);
 $('actNext2').onclick=()=>{if(!normalizeUrl(url))return;
  $('actSummary').innerHTML='<p>MAC: <b class="mono">'+esc(code.value)+'</b></p>'+($('customer').value.trim()?'<p>Cliente: <b>'+esc($('customer').value.trim())+'</b></p>':'')+'<p>Lista: <b>'+esc(url.value.trim())+'</b></p>';
  showStep(3)};
 $('actBack3').onclick=()=>showStep(2);
 api('settings').then(data=>{const el=$('activationProviderCode');if(el)el.textContent=(data&&data.code)||'—'}).catch(()=>{const el=$('activationProviderCode');if(el)el.textContent='—'});
 url.oninput=()=>url.setCustomValidity('');
 $('activateForm').onsubmit=e=>{
  e.preventDefault();const id=normalizeCode(code.value);
  if(!id){code.setCustomValidity('Informe um MAC válido ou o código da TV.');code.reportValidity();return}
  const m3u=normalizeUrl(url);if(!m3u)return;
  code.value=id;
  const p={action:'activate',code:id,m3u_url:m3u,server_first:true};
  if($('customer').value.trim())p.name=$('customer').value.trim();
  if($('activationWhatsApp').value.trim())p.customer_whatsapp=$('activationWhatsApp').value.trim();
  if($('newMacPassword').value)p.new_mac_password=$('newMacPassword').value;
  const key=JSON.stringify(p),at=$('activateForm');
  at.pendingActivationId=null;
  if(at.requestKey!==key){at.requestKey=key;at.requestId=requestId()}
  p.request_id=at.requestId;
  const proceed=()=>busyButton($('activate'),async()=>{
   try{
    const result=await api('monthly',p);at.requestKey=null;activationDraft=null;
    const msg=result.catalog_sync?'Lista enviada. A ativação será concluída automaticamente após a validação.':
      'Ativação registrada. Validade: '+date(result.expires)+'.';
    try{await refresh()}catch(_){}
    if(page==='activate'&&at.isConnected){
     at.reset();$('activationStatus').textContent=msg;
     if(result.catalog_sync)watchPaidActivation(at,result.catalog_sync);
    }
    if(result.catalog_sync)trackSync(result.catalog_sync.playlist,result.catalog_sync,p.name||'Ativação de cliente');
    tell(msg);
   }catch(err){
    if(at.isConnected)$('activationStatus').textContent=err.message;
    throw err;
   }
  });
  const existing=findPanelDevice(devices,id);
  if(existing&&status(existing)==='active'){
   modal('MAC já ativo',
    '<p><strong>'+esc(existing.name||mac(existing))+'</strong> ('+esc(mac(existing))+
    ') já está ativo até '+esc(date(existing.expires))+
    '. Continuar mantém a validade de 1 ano da ativação e substitui a lista atual pela nova URL.</p>',
    'Ativar e substituir lista',async()=>{await proceed()});
   return;
  }
  $('activationStatus').textContent='Registrando a solicitação…';
  proceed().catch(()=>{});
 };
 if($('claim'))$('claim').onclick=claim;
}
function watchPaidActivation(form,job){
 const started=Date.now();
 form.pendingActivationId=job.id;
 const alive=()=>form.isConnected&&form.pendingActivationId===job.id;
 async function poll(){
  if(!alive())return;
  try{
   const current=await api('catalog/status',{code:job.playlist,playlist:job.playlist,id:job.id});
   if(!alive())return;
   if(current.state==='ready'){
    try{await refresh()}catch(_){}
    if(alive())$('activationStatus').textContent='Ativação registrada. Lista validada.';
    return;
   }
   if(current.state==='failed'||current.state==='none'){
    $('activationStatus').textContent='A lista não foi validada. A validade anterior não mudou.';
    return;
   }
  }catch(_){}
  if(alive()&&Date.now()-started<300000)setTimeout(poll,2500);
 }
 setTimeout(poll,1500);
}
function modal(title,html,submitLabel,fn){
 const dialog=$('operation');
 if($('syncCenter')?.parentElement===dialog)document.body.appendChild($('syncCenter'));
 dialog.classList.remove('playlistManager','messageDialog');
 if(!dialog.open)dialog.returnFocus=document.activeElement;
 dialog.innerHTML='<form class="form" id="operationForm"><h2 id="operationTitle">'+esc(title)+'</h2>'+html+
  '<p id="operationStatus" role="status" data-error></p><div class="actions">'+btn('Cancelar','id="operationCancel"')+
  (submitLabel?'<button class="primary" id="operationSubmit">'+esc(submitLabel)+'</button>':'')+'</div></form>';
 dialog.onclose=()=>{for(const f of dialog.querySelectorAll('input,textarea'))f.value='';clearListAccess(dialog);if(dialog.returnFocus?.isConnected)dialog.returnFocus.focus();syncHome()};
 dialog.oncancel=e=>{if($('operationSubmit')?.disabled)e.preventDefault();else clearListAccess(dialog)};
 $('operationCancel').onclick=()=>{clearListAccess(dialog);dialog.close()};
 $('operationForm').onsubmit=e=>{e.preventDefault();if(!fn)return;const submit=$('operationSubmit'),cancel=$('operationCancel');
  busyButton(submit,async()=>{cancel.disabled=true;try{await fn();if(dialog.open){clearListAccess(dialog);dialog.close()}}catch(err){$('operationStatus').textContent=err.message}finally{cancel.disabled=false}})
 };
 if(!dialog.open)dialog.showModal();dialog.querySelector('input,select,button')?.focus();
 return dialog
}
function claim(){
 modal('Vincular TV pelo código',field('claimMac','MAC ou código da TV','text','required '+DEVICE_PATTERN)+
  field('claimPin','Código de vínculo (8 dígitos)','text','required inputmode="numeric" pattern="[0-9]{8}"')+
  field('claimName','Nome do cliente','text','required maxlength="100"'),'Vincular TV',async()=>{
   const code=normalizeCode($('claimMac').value);if(!code)throw Error('Informe um MAC válido.');
   await api('clients',{action:'claim',code,pin:$('claimPin').value,name:$('claimName').value});
   await refresh();tell('TV vinculada. Agora você pode ativar o cliente por 1 ano.');openActivation(devices.find(x=>normalizeCode(mac(x))===code))
 });
}
async function clipboard(text){
 if(navigator.clipboard?.writeText)try{await navigator.clipboard.writeText(text);tell('Copiado.');return}catch(_){}
 modal('Copiar', '<label>Conteúdo<textarea id="manualCopy" readonly>'+esc(text)+'</textarea></label>','');
 $('manualCopy').select()
}
function actionPath(d,action){return 'devices/'+encodeURIComponent(d.code)+'/actions'}
function renew(d){openActivation(d)}
function managePlaylists(d){
 const dialog=modal('Gerenciamento de listas',
  '<div class="listManagerHero"><span class="sectionLabel">CONTEÚDO DO CLIENTE</span><strong>'+esc(d.name||'Sem nome')+'</strong><small class="mono">'+esc(mac(d))+'</small>'+
  '<p class="subtle" id="managerListCount">Carregando listas…</p></div>'+
  '<div class="listManagerToolbar">'+btn('+ Adicionar lista','id="addClientPlaylist"',true)+btn('Atualizar','id="refreshClientPlaylists"')+'</div>'+
  ''+
  '<div class="rows" id="clientPlaylists" aria-live="polite" aria-busy="true"><p>Carregando listas…</p></div>','');
 dialog.classList.add('playlistManager');syncHome();
 const list=$('clientPlaylists');
 $('addClientPlaylist').onclick=()=>addClientPlaylist(d);
 $('refreshClientPlaylists').onclick=()=>list.reloadLists?.();
 bindPlaylistRows(d,list,()=>list.isConnected&&dialog.open,true);
}
function attemptedProfilesText(r){
 // Perfis de requisição tentados (ex.: UA/Accept) quando o backend
 // fornecer (attempted_profiles ou failure_attempts[].profile); sem o
 // campo, a causa fica exatamente como antes. Só rótulos curtos de
 // perfil passam: URL, credencial ou texto livre nunca são exibidos.
 if(!r||/perfis tentados/i.test(String(r.failure_reason||'')))return '';
 const raw=[r.attempted_profiles,r.profiles_tried,r.request_profiles,
   r.attempted_request_profiles,r.failure_profiles].find(Array.isArray)
  ||(Array.isArray(r.failure_attempts)
     ?r.failure_attempts.map(a=>a&&(a.profile||a.request_profile||a.profile_name)):[]);
 const labels={vlc:'VLC',libvlc:'VLC',browser:'navegador',navegador:'navegador',
  android:'Android',android_tv:'Android TV','android-tv':'Android TV',
  smart_tv:'Smart TV','smart-tv':'Smart TV',msx:'Media Station X',
  xtream:'Xtream',m3u:'M3U',curl:'curl',generic:'genérico',generico:'genérico',
  mobile:'mobile',desktop:'desktop',fire_tv:'Fire TV','fire-tv':'Fire TV',
  webos:'webOS',tizen:'Tizen',okhttp:'OkHttp',exoplayer:'ExoPlayer',
  ffmpeg:'FFmpeg',hls:'HLS',mpegts:'MPEG-TS',player:'player',tv:'TV'};
 const seen=new Set(),out=[];
 for(const item of raw){
  const value=typeof item==='string'?item
   :item&&(item.profile||item.request_profile||item.profile_name||item.name||item.id||item.label);
  if(typeof value!=='string')continue;
  const key=value.trim().toLowerCase();
  if(!/^[a-z][a-z0-9_-]{1,31}$/.test(key))continue;
  if(/password|senha|username|usuario|token|secret/.test(key))continue;
  const label=labels[key]||(/(vlc|browser|navegador|android|smart|msx|xtream|m3u|curl|generic|generico|mobile|desktop|fire|webos|tizen|okhttp|exoplayer|ffmpeg|hls|mpegts|player|accept|header|_tv|-tv|^tv)/.test(key)
   ?key.replace(/[_-]+/g,' '):null);
  if(label&&!seen.has(label)){seen.add(label);out.push(label)}
  if(out.length>=8)break;
 }
 return out.length?' Perfis tentados: '+out.join(', ')+'.':'';
}
function importBytes(value){
 const n=Number(value);if(!Number.isSafeInteger(n)||n<0)return '';
 return n>=1048576?(n/1048576).toLocaleString('pt-BR',{maximumFractionDigits:1})+' MB':(n/1024).toLocaleString('pt-BR',{maximumFractionDigits:1})+' KB';
}
function importProgress(r){
 if(!['queued','running'].includes(r.state))return '';
 const received=Number(r.import_bytes),expected=Number(r.import_bytes_total);
 if(!Number.isSafeInteger(received)||received<=0)return '';
 const known=Number.isSafeInteger(expected)&&expected>0;
 const pct=known?Math.min(100,Math.round(received/expected*100)):0;
 return '<div class="importProgress" data-import-progress><small>Transferência: '+esc(importBytes(received))+
   (known?' de '+esc(importBytes(expected))+' ('+pct+'%)':' recebidos')+'</small>'+
   '<progress aria-label="Transferência da lista" '+(known?'max="'+expected+'" value="'+Math.min(received,expected)+'"':'')+'></progress>'+
   '<small>Indexação e validação podem continuar após a transferência.</small></div>';
}
function importFailure(r){
 if(r.state!=='failed')return '';
 const status=Number(r.failure_http_status);
 const preserved=r.ready?' A versão anterior continua disponível.':'';
 let title='Não foi possível concluir a importação',hint='Confirme a URL original e tente novamente.';
 if(status===406){title='Origem recusou a solicitação (HTTP 406)';hint='O servidor remoto recusou a requisição do painel. Confirme se a URL é válida e se a origem aceita o acesso pelo servidor WhoVision. Repetir sem uma mudança na origem pode retornar o mesmo erro.'}
 else if(status===403){title='Acesso negado pela origem (HTTP 403)';hint='Verifique a autorização da lista antes de tentar novamente.'}
 else if(status===429){title='Limite temporário do provedor (HTTP 429)';hint='Aguarde o prazo indicado antes de reimportar.'}
 return '<div class="importFailure"><strong>'+esc(title)+'</strong><small>'+esc(hint+preserved)+'<span data-wait></span></small>'+
   '<details data-import-diagnostic><summary>Detalhes técnicos</summary>'+
   (r.playlist_rev?'<small>Revisão: '+esc(r.playlist_rev)+'</small>':'')+
   '<small>'+esc((r.failure_reason||'Não foi possível validar a lista')+attemptedProfilesText(r))+'</small></details></div>';
}
function bindAccessDetails(d,list,rows,alive){
 const boxes=Array.from(list.querySelectorAll('[data-access-index]'));
 for(const box of boxes){
  const r=rows[Number(box.dataset.accessIndex)],body=box.querySelector('[data-access-body]');
  box.addEventListener('toggle',async()=>{
   if(!box.open){body.replaceChildren();return}
   if(body.dataset.loading==='1'||body.childNodes.length)return;
   body.dataset.loading='1';body.textContent='Consultando dados autorizados…';
   try{
    const item=await api('playlist-access',{code:d.code,playlist:r.id});
    if(!alive()||!box.isConnected||!box.open)return;
    body.replaceChildren();
    const labels={saved:'URL original cadastrada',xtream:'Link M3U gerado dos dados Xtream',pending:'URL em preparação',failed:'URL da tentativa com falha'};
    body.append(el('small',labels[item.source_kind]||'Dados da lista'));
    for(const [key,label] of [['url','Link da lista M3U'],['dns','DNS / servidor'],['username','Usuário'],['password','Senha']]){
      const val=typeof item[key]==='string'&&item[key].length?item[key]:null;
      const field=el('div','');field.className='accessField'+(key==='url'?' accessUrl':'');
      const heading=el('small',label),value=el('span',val||'Não informado na URL');value.className='sourceValue';
      if(val){const copy=el('button','Copiar');copy.type='button';copy.setAttribute('aria-label','Copiar '+label);copy.onclick=()=>clipboard(val);field.append(heading,value,copy)}
      else field.append(heading,value);
      body.append(field);
    }
   }catch(err){
    if(alive()&&box.isConnected&&box.open)body.textContent=err.message||'Origem indisponível.';
   }finally{delete body.dataset.loading}
  });
 }
 // Entering the dedicated list manager requests the selected list only.
 // MAC-password-protected clients always use the explicit reveal control.
 if(list.id==='clientPlaylists'&&!d.mac_password_protected){
  const index=rows.findIndex(r=>r.selected);
  const first=index>=0?boxes[index]:rows.length===1?boxes[0]:null;
  if(first&&!list.dataset.initialAccess){list.dataset.initialAccess='1';first.open=true}
 }
}
function bindPlaylistRows(d,list,alive,inline=false){
 let readTimer=0,inFlight=false,lastRows='',queuedReload=false;
 function countdown(){
  if(!alive())return;
  let waiting=false;
  for(const b of list.querySelectorAll('[data-retry-until]')){
   const seconds=Math.max(0,Math.ceil((Number(b.dataset.retryUntil)-Date.now())/1000));
   b.disabled=!!seconds||b.dataset.sending==='1';
   b.closest('.entry').querySelector('[data-wait]').textContent=seconds?' — tente em '+seconds+'s':'';
   waiting=waiting||seconds>0;
  }
  if(waiting)setTimeout(countdown,1000);
 }
 function read(){
  clearTimeout(readTimer);if(!alive())return;if(inFlight){queuedReload=true;return}inFlight=true;
  let pending=false;
  api('playlists',{action:'list',code:d.code}).then(rows=>{
  if(!alive())return;
  if(!Array.isArray(rows))throw Error('Resposta de listas inválida.');
  if(list.id==='clientPlaylists'&&$('managerListCount'))$('managerListCount').textContent=num(rows.length)+' '+(rows.length===1?'lista':'listas');
  if(inline&&list.id==='detailPlaylists'&&$('detailPlaylistCount')){$('detailPlaylistCount').hidden=false;$('detailPlaylistCount').textContent=num(rows.length)}
  pending=rows.some(r=>['queued','running'].includes(r.state)||['validating','ready_partial'].includes(r.phase_status));
  const signature=JSON.stringify(rows);if(signature===lastRows)return;lastRows=signature;
  const states={queued:'Validando lista',running:'Indexando em segundo plano',failed:'Falha na importação',ready:'Concluído'};
  const phases={connecting:'Conectando ao provedor',xtream_auth:'Autenticando no provedor',xtream_live_categories:'Categorias ao vivo (Xtream)',xtream_movie_categories:'Categorias de filmes/VOD (Xtream)',xtream_series_categories:'Categorias de séries (Xtream)',indexing_live:'Indexando canais ao vivo',indexing_movies:'Indexando filmes/VOD',indexing_series:'Indexando séries',ingesting:'Baixando a lista',validating:'Validando o catálogo',finalizing:'Finalizando o catálogo',waiting_rate_limit:'Aguardando limite do provedor'};
  const countsText=c=>c?' · ao vivo '+num(c.live||0)+' · filmes '+num(c.movie??c.movies??0)+' · séries '+num(c.series||0):'';
  list.innerHTML=rows.length?rows.map((r,i)=>'<div class="entry'+(inline?' playlistEntry':'')+'"><div class="playlistTitle"><strong>'+esc(r.name||'Lista')+'</strong>'+
   (inline?'<span class="badge" data-status="'+(r.state==='failed'?'expired':r.selected?'active':'pending')+'">'+(r.state==='failed'?'Falha':r.selected?'Em uso':r.ready?'Disponível':['queued','running'].includes(r.state)?'Em preparação':'Cadastrada')+'</span>':'')+'</div>'+
   '<small>'+esc(r.state==='failed'?(r.ready?'Falha na atualização · versão anterior disponível':states.failed):r.phase_status==='ready_partial'?'Prévia disponível · indexando em segundo plano':['queued','running'].includes(r.state)?(phases[r.import_phase]||'Validando lista'):r.selected?'Concluído · em uso':r.ready?'Concluído':states[r.state]||'Cadastrada')+
   (['queued','running'].includes(r.state)?countsText(r.import_counts):'')+
   (Number.isSafeInteger(r.processed)&&r.processed>0?' · '+num(r.processed)+' itens':Number.isSafeInteger(r.count)&&r.count>0?' · '+num(r.count)+' itens':'')+'</small>'+
   (inline&&r.mode?'<div class="playlistMeta"><span>'+esc(r.mode==='xtream'?'Xtream':r.mode==='m3u'?'M3U':r.mode)+'</span></div>':'')+
   importProgress(r)+importFailure(r)+
   '<details class="playlistAccess" data-access-index="'+i+'"><summary>Link e dados de acesso</summary><div data-access-body aria-live="off"></div></details>'+
   '<div class="inline playlistActions">'+
   (r.ready&&!r.selected?btn('Usar lista','data-select-playlist="'+i+'"',true):'')+
   btn('Substituir URL','data-replace-playlist="'+i+'"')+(inline&&r.id!==d.code?btn('Renomear','data-rename-playlist="'+i+'"'):'')+
   (r.state==='failed'&&r.retry_job_id?btn('Reimportar','data-retry-playlist="'+i+'" data-retry-until="'+
    (Date.now()+1000*Math.max(0,Math.min(86400,Number(r.retry_after_seconds)||0)))+'" disabled'):'')+
   (r.state==='failed'&&r.can_confirm_shrink&&r.retry_job_id?btn('Importar mesmo assim','data-confirm-shrink="'+i+'"'):'')+
   btn('Excluir','data-delete-playlist="'+i+'" aria-label="'+esc('Excluir '+(r.name||'lista'))+'"')+'</div></div>').join(''):
   empty('Nenhuma lista cadastrada.');
  bindAccessDetails(d,list,rows,alive);
  for(const button of list.querySelectorAll('[data-select-playlist]'))button.onclick=()=>{
   const r=rows[Number(button.dataset.selectPlaylist)];if(!r||!r.ready||r.selected)return;
   modal('Usar lista','<p>Selecionar <strong>'+esc(r.name||'Lista')+'</strong> para este aparelho, sem reimportar o catálogo?</p>','Confirmar seleção',async()=>{
    await api('devices/'+encodeURIComponent(d.code)+'/config',{playlist_id:r.id});
    tell('Lista selecionada.');if(!refreshDetailLists(d))setTimeout(()=>managePlaylists(d),0)
   });
  };
  for(const button of list.querySelectorAll('[data-replace-playlist]'))button.onclick=()=>editPlaylistSource(d,rows[Number(button.dataset.replacePlaylist)]);
  for(const button of list.querySelectorAll('[data-rename-playlist]'))button.onclick=()=>renameClientPlaylist(d,rows[Number(button.dataset.renamePlaylist)]);
  for(const button of list.querySelectorAll('[data-delete-playlist]'))button.onclick=()=>removeClientPlaylist(d,rows[Number(button.dataset.deletePlaylist)]);
  for(const button of list.querySelectorAll('[data-retry-playlist]'))button.onclick=async()=>{
   if(button.disabled)return;
   const r=rows[Number(button.dataset.retryPlaylist)];
   button.dataset.sending='1';button.disabled=true;
   try{
    const result=await api('playlists',{action:'retry',code:d.code,playlist:r.id,job:r.retry_job_id});trackSync(d.code,result,r.name||'Reimportação');
    tell('Lista enfileirada para reimportação.');
   }catch(err){tell(err.message);if(button.isConnected){button.dataset.sending='0';button.disabled=false}}
   if(alive()){lastRows='';read()}
  };
  for(const button of list.querySelectorAll('[data-confirm-shrink]'))button.onclick=async()=>{
   const r=rows[Number(button.dataset.confirmShrink)];
   if(!confirm('O provedor retornou um catálogo muito menor'+countsText(r.received_counts)+' (anterior'+countsText(r.previous_counts)+'). Importar mesmo assim e substituir o catálogo atual?'))return;
   button.disabled=true;
   try{
    const result=await api('playlists',{action:'retry',code:d.code,playlist:r.id,job:r.retry_job_id,confirm_shrink:true});trackSync(d.code,result,r.name||'Reimportação');
    tell('Lista enfileirada para importar mesmo assim.');
   }catch(err){tell(err.message);if(button.isConnected)button.disabled=false}
   if(alive()){lastRows='';read()}
  };
  countdown();
  }).catch(err=>{if(alive()&&!lastRows){list.innerHTML=empty(err.message)+btn('Tentar novamente','data-list-reload');list.querySelector('[data-list-reload]').onclick=()=>read()}if(lastRows)pending=true}).finally(()=>{inFlight=false;list.removeAttribute('aria-busy');if(alive()&&queuedReload){queuedReload=false;read()}else if(alive()&&pending)readTimer=setTimeout(read,2200)});
 }
 list.reloadLists=()=>{lastRows='';read()};
 read();
}
async function importLocalM3u(d,name,url,file,apply){
 const stat=$('operationStatus');
 let ticket='',finished=false;
 try{
  const start=await api('catalog/file-prepare',{code:d.code,name,url,size:file.size,apply_on_device:apply});
  ticket=start.ticket;
  const step=start.chunk_bytes;
  if(typeof ticket!=='string'||!Number.isSafeInteger(step)||step<=0)throw Error('Resposta de upload inválida.');
  for(let offset=0;offset<file.size;){
   const end=Math.min(offset+step,file.size);
   stat.textContent='Enviando arquivo: '+Math.round(offset*100/file.size)+'%';
   let result=null;
   for(let attempt=0;attempt<3;attempt++){
    try{
     const headers={'Content-Type':'application/octet-stream','X-WV-Upload-Token':ticket,'X-WV-Upload-Offset':String(offset)};
     const response=await fetch('/api/admin/catalog/file-chunk',{method:'POST',cache:'no-store',credentials:'same-origin',headers,body:file.slice(offset,end)});
     if(response.status===503&&attempt<2){await new Promise(r=>setTimeout(r,750*(attempt+1)));continue}
     const body=await response.json().catch(()=>({}));
     if(!response.ok){const err=Error(body.error||'Falha no envio do bloco (HTTP '+response.status+').');err.final=true;throw err}
     result=body;break
    }catch(err){
     if(err.final||attempt===2)throw err;
     await new Promise(r=>setTimeout(r,750*(attempt+1)));
    }
   }
   if(!result||result.received!==end)throw Error('A confirmação do bloco não corresponde ao arquivo.');
   offset=end
  }
  stat.textContent='Arquivo recebido. Indexando canais, filmes e séries…';
  await api('catalog/file-finish',{ticket});finished=true;
  const deadline=Date.now()+20*60*1000;
  while(Date.now()<deadline){
   const status=await api('catalog/file-status',{ticket});
   if(status.state==='ready')return status;
   if(status.state==='failed')throw Error(status.message||'Não foi possível importar o arquivo.');
   await new Promise(r=>setTimeout(r,2000));
  }
  throw Error('A importação segue em processamento. Confira as listas do cliente antes de enviar novamente.');
 }catch(err){
  if(ticket&&!finished)try{await api('catalog/file-abort',{ticket})}catch(_){}
  throw err
 }
}
function addClientPlaylist(d){
 modal('Adicionar lista','<p class="subtle">A lista atual continua disponível durante a validação da nova.</p>'+
  field('addedListName','Nome da lista','text','required maxlength="80" autocomplete="off"')+
  field('addedListUrl','URL original M3U (HTTP/HTTPS, TS ou HLS)','url','required maxlength="4000" autocomplete="off" spellcheck="false"')+
  '<div class="importNotice"><strong>Importação pelo painel</strong><small>O servidor valida a URL e prepara o catálogo em segundo plano. No aplicativo, o acesso permanece por provedor, usuário e senha.</small></div>'+
  '<details class="importOptions" id="addedListOptions"><summary>Opção avançada: arquivo M3U já autorizado</summary>'+
  field('addedListFile','Arquivo M3U (opcional)','file','accept=".m3u,.m3u8,audio/x-mpegurl,application/vnd.apple.mpegurl"')+
  '<p class="subtle">Use apenas se você já tiver obtido o arquivo de forma autorizada. A URL continua obrigatória para identificar a origem.</p></details>'+
  '<label style="display:flex;align-items:center;gap:8px"><input style="width:auto;min-height:0" type="checkbox" id="addedListApply"> Usar a nova lista no aparelho após a validação</label>',
  'Adicionar lista',async()=>{
   const name=$('addedListName').value.trim();
   if(!name)throw Error('Informe um nome para a lista.');
   const url=normalizeUrl($('addedListUrl'));if(!url)throw Error('Informe uma URL M3U válida.');
   const file=$('addedListFile').files[0],apply=$('addedListApply').checked;
   if(file){
    const result=await importLocalM3u(d,name,url,file,apply);
    tell('Arquivo importado: '+num(result.count)+' itens.');try{await refresh();if(page==='clients'&&!selectedClientCode)drawRows()}catch(_){}if(!refreshDetailLists(d))setTimeout(()=>managePlaylists(d),0);
   }else{
    const result=await api('playlists',{action:'add',code:d.code,name,url,...(apply?{apply_on_device:true}:{})});trackSync(d.code,result,name);tell('Lista adicionada. A validação foi iniciada.');try{await refresh();if(page==='clients'&&!selectedClientCode)drawRows()}catch(_){}if(!refreshDetailLists(d)&&result?.state==='queued')setTimeout(()=>managePlaylists(d),0);
   }
  });
 $('addedListUrl').oninput=()=>$('addedListUrl').setCustomValidity('');
}
function removeClientPlaylist(d,r){
 modal('Excluir lista permanentemente','<p>Excluir <strong>'+esc(r.name||'esta lista')+'</strong>? O catálogo desta lista será apagado e não poderá ser recuperado.</p>'+
  '<p class="subtle">Se estiver em uso, outra lista pronta será selecionada, quando houver. A sessão e os perfis do cliente serão mantidos.</p>',
  'Excluir permanentemente',async()=>{
   await api('playlists',{action:'remove',code:d.code,playlist:r.id});
   try{await refresh();if(page==='clients')drawRows()}catch(_){refreshDetailLists(d)}
   tell('Lista excluída permanentemente.');if(!refreshDetailLists(d))setTimeout(()=>managePlaylists(d),0);
  });
}
function setPassword(d){
 modal('Senha do MAC','<p class="subtle">Protege alterações no painel sem mudar o acesso ao aplicativo.</p>'+
  field('clientMacPassword','Nova senha','password','required minlength="8" maxlength="128" autocomplete="new-password"')+
  (d.mac_password_protected?btn('Remover senha','id="removeMacPassword"'):''),
  'Salvar senha',async()=>{
   await api('clients',{action:'mac_password',code:d.code,new_mac_password:$('clientMacPassword').value});await refresh();drawRows();tell('Senha salva.');
  });
 if($('removeMacPassword'))$('removeMacPassword').onclick=()=>modal('Remover senha do MAC','<p>Este MAC deixará de exigir senha nas alterações protegidas.</p>','Remover senha',async()=>{
  await api('clients',{action:'mac_password',code:d.code,remove_mac_password:true});await refresh();drawRows();tell('Senha removida.');
 });
}
function cloudAccount(d){
 modal('Sincronização de perfis',
  '<p>Vincule somente aparelhos do mesmo cliente. O aparelho vinculado terá acesso aos perfis, favoritos e histórico compartilhados.</p>'+
  field('profileCloudOrigin','MAC do outro aparelho','text','required maxlength="32" autocomplete="off" spellcheck="false"')+
  '<div class="actions">'+btn('Separar aparelho da conta','id="cloudUnlink"')+'</div>',
  'Vincular à conta',async()=>{
   await api('clients',{action:'cloud_link',code:d.code,source:$('profileCloudOrigin').value.trim()});
   tell('Aparelho vinculado à conta de perfis.');
  });
 $('cloudUnlink').onclick=()=>modal('Separar aparelho','<p>O histórico fica nos outros aparelhos. Este aparelho terá uma conta de perfis separada.</p>',
  'Separar aparelho',async()=>{
   await api('clients',{action:'cloud_unlink',code:d.code});
   tell('Aparelho separado da conta.');
  });
}
const whatsappIcon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 11.7a8.6 8.6 0 0 1-12.7 7.5L3.5 20.5l1.3-4.3a8.6 8.6 0 1 1 15.8-4.5Z"/><path d="M8 7.5c.4-.2.8 0 1 .4l1.1 2.2c.2.4-.1.8-.6 1.2.7 1.4 1.7 2.4 3.1 3.1.4-.5.8-.8 1.2-.6l2.2 1.1c.4.2.6.6.4 1-.4.8-1.4 1.2-2.2 1-3.5-.8-6.8-4.1-7.6-7.6-.2-.8.2-1.8 1.4-1.8Z"/></svg>';
function whatsapp(d){
 const draft=d.whatsapp_draft;
 const number=String(d.customer_whatsapp||'');
 const hasPhone=/^[1-9][0-9]{7,14}$/.test(number)&&!!draft?.url;
 const message=draft?.message||('Olá '+(d.name||'')+', aqui é da WhoVision. Estamos à disposição.');
 const dialog=modal('Mensagem do cliente','<div class="messageCard"><span class="sectionLabel">ATENDIMENTO WHOVISION</span><strong>'+esc(d.name||'Sem nome')+'</strong>'+
  '<p class="subtle">'+(hasPhone?'Contato cadastrado · '+esc(number):'Sem número cadastrado. Você pode copiar a mensagem ou adicionar o contato em Editar cliente.')+'</p>'+
  '<label>Mensagem personalizada<textarea id="clientMessageText" rows="5" maxlength="3000">'+esc(message)+'</textarea></label>'+
  '<div class="messageActions">'+btn('Copiar mensagem','id="copyWhatsApp" class="primary"')+
  (hasPhone?'<button type="button" id="openWhatsApp" class="waAction">'+whatsappIcon+' Abrir WhatsApp</button>':'')+'</div>'+
  '<small class="subtle">Nenhuma mensagem é enviada automaticamente.</small></div>','');
 dialog.classList.add('messageDialog');
 $('copyWhatsApp').onclick=()=>clipboard($('clientMessageText').value);
 if(hasPhone)$('openWhatsApp').onclick=()=>{
  const text=$('clientMessageText').value.trim();if(!text){tell('Digite uma mensagem.');return}
  window.open('https://wa.me/'+number+'?text='+encodeURIComponent(text),'_blank','noopener,noreferrer')
 };
}

function settingsConfig(){
 if(!settingsData)return null;
 if(settingsOwner)return (settingsData.resellers||[]).find(r=>String(r.group_id)===settingsOwner)||null;
 return settingsData;
}
function fmtWhen(value){
 if(value==null||value==='')return '';
 const n=Number(value);
 const d=Number.isFinite(n)&&n>0?new Date(n>1e12?n:n*1000):new Date(value);
 return isNaN(d)?'':d.toLocaleString('pt-BR');
}
function dnsUrl(input){
 let raw=input.value.trim();
 if(raw&&!/^https?:\/\//i.test(raw))raw='http://'+raw;
 input.value=raw;
 return normalizeUrl(input);
}
function applySettingsResult(result){
 if(!result||typeof result!=='object')return;
 if(Array.isArray(result.resellers)||result.role){settingsData=result;}
 else{const cfg=settingsConfig();if(cfg)Object.assign(cfg,result);else settingsData=result;}
 if(settingsOwner&&!(settingsData.resellers||[]).some(r=>String(r.group_id)===settingsOwner))settingsOwner='';
}
async function settingsAction(payload,button){
 const body={...payload};
 if(settingsOwner){const cfg=settingsConfig();body.group_id=cfg?cfg.group_id:Number(settingsOwner);}
 const run=async()=>{applySettingsResult(await api('settings',body));
  if(payload.action==='add'||payload.action==='alias')settingsDraft=null;
  renderSettings();};
 if(button)await busyButton(button,run);else await run();
}
function drawSettings(epoch){
 $('page').innerHTML='<div class="stack">'+heading('Configurações','')+
  '<div id="settingsBody" class="stack" aria-live="polite"><p class="card">Carregando configurações…</p></div></div>';
 const noticeLoad=account&&account.role==='admin'
  ?api('app-notice').then(data=>{appNotice=data;appNoticeError=''})
    .catch(err=>{appNotice=null;appNoticeError=err.message})
  :Promise.resolve();
 const reportsLoad=account&&account.role==='admin'
  ?api('copyright-reports').then(data=>{copyrightReports=data.reports||[];copyrightReportsError=''})
    .catch(err=>{copyrightReports=null;copyrightReportsError=err.message})
  :Promise.resolve();
 Promise.all([api('settings'),noticeLoad,reportsLoad]).then(([data])=>{
  if(epoch!==version||!$('settingsBody'))return;
  settingsData=data;
  if(settingsOwner&&!(data.resellers||[]).some(r=>String(r.group_id)===settingsOwner))settingsOwner='';
  renderSettings();
 }).catch(err=>{
  if(epoch!==version||!$('settingsBody'))return;
  $('settingsBody').innerHTML='<section class="card stack"><p data-error>'+esc(err.message)+'</p>'+btn('Tentar novamente','id="settingsRetry"')+'</section>';
  $('settingsRetry').onclick=()=>drawSettings(version);
 });
}
function renderSettings(){
 const body=$('settingsBody');if(!body)return;
 const cfg=settingsConfig();
 if(!cfg){body.innerHTML=empty('Configuração não encontrada.');return}
 const isAdmin=account.role==='admin';
 const servers=(Array.isArray(cfg.servers)?cfg.servers:[]).slice().sort((a,b)=>(a.position??0)-(b.position??0));
 const activeServers=servers.filter(s=>s.enabled).length;
 const canChange=isAdmin||!!cfg.can_change_code;
 const changedAt=fmtWhen(cfg.code_changed_at);
 const nextAt=fmtWhen(cfg.next_code_change_at);
 const aliases=(Array.isArray(cfg.aliases)?cfg.aliases:[]).filter(a=>a&&a!==cfg.alias);
 const ownerSelect=isAdmin&&Array.isArray(settingsData.resellers)&&settingsData.resellers.length?
  '<section class="card"><label>Configuração de<select id="settingsOwner">'+
  opt('','Minha configuração (administrador)',settingsOwner)+
  settingsData.resellers.map(r=>opt(r.group_id,(r.name||'Revenda')+(r.code?' · '+r.code:''),settingsOwner)).join('')+
  '</select></label><small>Escolha uma revenda para ver e alterar o código e os servidores dela.</small></section>':'';
 const codeCard='<section class="card stack"><div class="sectionHead"><div><span class="sectionLabel">CÓDIGO DO PROVEDOR</span><h2>Código de acesso</h2></div>'+
  (cfg.code?btn('Copiar código','data-settings-action="copy-code"'):'')+'</div>'+
  '<p class="providerCode" id="providerCode">'+esc(cfg.code||'—')+'</p>'+
  (cfg.alias?'<p>Alias: <b>'+esc(cfg.alias)+'</b></p>':'<p class="subtle">Sem alias definido.</p>')+
  (aliases.length?'<div class="aliasChips" aria-label="Outros aliases">'+aliases.map(a=>'<span class="badge">'+esc(a)+'</span>').join('')+'</div>':'')+
  '<div class="codeFacts"><div><small>Última alteração do código</small><b>'+esc(changedAt||'Nunca alterado')+'</b></div>'+
  '<div><small>Próxima janela de troca</small><b>'+esc(cfg.can_change_code?'Disponível agora':nextAt||'—')+'</b></div></div>'+
  '<div class="settingsForms"><form id="aliasForm" class="form" autocomplete="off">'+
  field('settingsAlias','Alias do provedor','text','maxlength="60" value="'+esc(cfg.alias||'')+'" placeholder="Nome curto opcional"')+
  '<p id="aliasStatus" role="status"></p><button class="primary" id="aliasSave">Salvar alias</button></form>'+
  '<form id="codeForm" class="form" autocomplete="off">'+
  field('settingsNewCode','Novo código do provedor','text','required maxlength="60" '+(canChange?'':'disabled')+' placeholder="Digite o novo código"')+
  (canChange?(isAdmin&&!cfg.can_change_code?'<small>Como administrador, você pode trocar este código a qualquer momento'+(nextAt?'; a janela da revenda abre em '+esc(nextAt):'')+'.</small>':'<small>A troca está liberada.</small>')
   :'<small data-error>Troca bloqueada no momento.'+(nextAt?' Você poderá trocar novamente em '+esc(nextAt)+'.':'')+'</small>')+
  '<p id="codeStatus" role="status"></p><button class="primary" id="codeChange" '+(canChange?'':'disabled')+'>Trocar código</button></form></div></section>';
 const connectCard='<section class="card stack"><div><span class="sectionLabel">NO APLICATIVO</span><h2>Como o cliente conecta</h2>'+
  '<p class="subtle">Na tela de conexão do app, o cliente informa três dados:</p></div><div class="connectSteps">'+
  '<div class="connectStep"><span class="stepNum">1</span><b>Código do provedor</b><small>O código '+(cfg.code?'<b>'+esc(cfg.code)+'</b>':'acima')+', que aponta para os servidores DNS desta configuração.</small></div>'+
  '<div class="connectStep"><span class="stepNum">2</span><b>Usuário</b><small>O usuário da conta do cliente no servidor.</small></div>'+
  '<div class="connectStep"><span class="stepNum">3</span><b>Senha</b><small>A senha dessa mesma conta. Código, usuário e senha precisam ser os três corretos.</small></div>'+
  '</div></section>';
 const serverRows=servers.map((server,index)=>
  '<article class="entry serverRow"><div class="serverHead"><div><strong>'+esc(server.label||'Servidor DNS')+'</strong>'+
  '<span class="serverUrl">'+esc(server.url||'')+'</span></div>'+
  '<span class="badge" data-status="'+(server.enabled?'active':'pending')+'">'+(server.enabled?'Ativo':'Desativado')+'</span></div>'+
  '<div class="serverActions">'+
  btn('↑ Subir','data-settings-action="move-up" data-server-id="'+esc(server.id)+'" aria-label="Subir ' +esc(server.label||server.url)+'" '+(index===0?'disabled':''))+
  btn('↓ Descer','data-settings-action="move-down" data-server-id="'+esc(server.id)+'" aria-label="Descer '+esc(server.label||server.url)+'" '+(index===servers.length-1?'disabled':''))+
  btn('Editar','data-settings-action="edit" data-server-id="'+esc(server.id)+'"')+
  btn(server.enabled?'Desativar':'Ativar','data-settings-action="toggle" data-server-id="'+esc(server.id)+'"')+
  btn('Remover','data-settings-action="remove" data-server-id="'+esc(server.id)+'" class="danger"')+
  '</div></article>').join('');
 const dnsCard='<section class="card stack"><div class="sectionHead"><div><span class="sectionLabel">SERVIDORES DNS</span><h2>Servidores</h2></div>'+
  '<small>'+num(servers.length)+' cadastrado'+(servers.length===1?'':'s')+' · '+num(activeServers)+' ativo'+(activeServers===1?'':'s')+'</small></div>'+
  '<p class="subtle">O primeiro servidor ativo é o usado no aplicativo; a credencial do cliente não é tentada nos demais. Servidores desativados não são usados.</p>'+
  '<div class="rows">'+(serverRows||empty('Nenhum servidor DNS cadastrado. Adicione o primeiro abaixo.'))+'</div>'+
  '<form id="addServerForm" class="form" autocomplete="off"><h3>Adicionar servidor</h3>'+
  field('newServerLabel','Nome do servidor','text','maxlength="80" placeholder="Ex.: Principal"')+
  field('newServerUrl','Endereço (DNS/URL)','text','required maxlength="500" inputmode="url" spellcheck="false" placeholder="http://servidor:8080"')+
  '<p id="addServerStatus" role="status"></p><button class="primary" id="addServer">Adicionar servidor</button></form></section>';
 const notice=appNotice&&typeof appNotice==='object'?appNotice:{};
 const noticeCard=isAdmin?'<section class="card stack"><div><span class="sectionLabel">AVISO GLOBAL</span><h2>Aviso no aplicativo</h2>'+
  '<p class="subtle">Entregue no bootstrap web/MSX e Android web. O app nativo atual pode não exibir o aviso; ele continua mantido para os demais clientes.</p></div>'+
  (appNoticeError?'<p data-error>'+esc(appNoticeError)+'</p>':
  '<form id="appNoticeForm" class="form" autocomplete="off">'+
  '<label>Mensagem<textarea id="noticeMessage" rows="3" maxlength="1000" placeholder="Ex.: Nova versão disponível">'+esc(notice.message||'')+'</textarea></label>'+
  '<label>Público<select id="noticeTarget">'+
   opt('all','Todos',notice.target||'all')+opt('msx','Só MSX',notice.target||'all')+
   opt('android','Só Android',notice.target||'all')+'</select></label>'+
  field('noticeVersion','Versão Android recomendada (opcional)','text','maxlength="40" value="'+esc(notice.recommended_android_version||'')+'" placeholder="Ex.: 2.0.6"')+
  '<label class="checkRow"><input id="noticeActive" type="checkbox"'+(notice.active?' checked':'')+'> Aviso ativo</label>'+
  '<p id="noticeStatus" role="status"></p><button class="primary" id="noticeSave">Salvar aviso</button></form>')+'</section>':'';
 const reportStatus={received:'Recebida',reviewing:'Em análise',action_taken:'Providência tomada',rejected:'Rejeitada'};
 const reportsCard=isAdmin?'<section class="card stack"><div><span class="sectionLabel">DIREITOS AUTORAIS</span><h2>Denúncias</h2>'+
  '<p class="subtle">Recebidas pelo formulário público e visíveis somente para o Administrador.</p></div>'+
  (copyrightReportsError?'<p data-error>'+esc(copyrightReportsError)+'</p>':
   (copyrightReports&&copyrightReports.length?'<div class="rows">'+copyrightReports.map(r=>
    '<article class="entry"><div class="sectionHead"><strong>'+esc(r.protocol)+' · '+esc(r.work)+'</strong>'+
    '<span class="badge">'+esc(reportStatus[r.status]||r.status)+'</span></div>'+
    '<p><b>Titular:</b> '+esc(r.rights_holder)+'<br><b>Fonte:</b> '+esc(r.source)+
    (r.process_ref?'<br><b>Processo/decisão:</b> '+esc(r.process_ref):'')+
    '<br><b>Contato:</b> '+esc(r.name)+' · '+esc(r.contact)+
    '<br><b>Recebida em:</b> '+esc(time(r.created_at))+'</p><p>'+esc(r.description)+'</p>'+
    '<label>Status<select data-report-status="'+esc(r.id)+'">'+
    Object.keys(reportStatus).map(k=>opt(k,reportStatus[k],r.status)).join('')+'</select></label>'+
    btn('Salvar status','data-report-save="'+esc(r.id)+'"')+'</article>').join('')+'</div>'
    :'<p class="subtle">Nenhuma denúncia recebida.</p>'))+'</section>':'';
 body.innerHTML=ownerSelect+'<div class="settingsGrid"><div class="stack">'+codeCard+connectCard+'</div>'+dnsCard+'</div>'+noticeCard+reportsCard;
 body.querySelectorAll('[data-report-save]').forEach(button=>{button.onclick=()=>busyButton(button,async()=>{
  const id=Number(button.dataset.reportSave);
  const select=body.querySelector('[data-report-status="'+id+'"]');
  try{
   const result=await api('copyright-reports',{id,status:select.value});
   const row=(copyrightReports||[]).find(r=>Number(r.id)===id);
   if(row)row.status=result.report.status;
   renderSettings();tell('Status da denúncia atualizado.');
  }catch(err){tell(err.message)}
 })});
 if($('appNoticeForm'))$('appNoticeForm').onsubmit=e=>{
  e.preventDefault();
  busyButton($('noticeSave'),async()=>{
   try{
    appNotice=await api('app-notice',{message:$('noticeMessage').value.trim(),
     target:$('noticeTarget').value,active:$('noticeActive').checked,
     recommended_android_version:$('noticeVersion').value.trim()||null});
    appNoticeError='';renderSettings();tell('Aviso global salvo.');
   }catch(err){if($('noticeStatus'))$('noticeStatus').textContent=err.message}
  });
 };
 if(settingsDraft){
  if($('settingsAlias')&&settingsDraft.alias)$('settingsAlias').value=settingsDraft.alias;
  if($('newServerLabel'))$('newServerLabel').value=settingsDraft.label;
  if($('newServerUrl'))$('newServerUrl').value=settingsDraft.url;
 }
 if($('settingsOwner'))$('settingsOwner').onchange=()=>{settingsOwner=$('settingsOwner').value;renderSettings()};
 $('newServerUrl').oninput=()=>$('newServerUrl').setCustomValidity('');
 $('aliasForm').onsubmit=e=>{e.preventDefault();
  settingsAction({action:'alias',alias:$('settingsAlias').value.trim()},$('aliasSave'))
   .then(()=>tell('Alias salvo.')).catch(err=>{if($('aliasStatus'))$('aliasStatus').textContent=err.message;});};
 $('codeForm').onsubmit=e=>{e.preventDefault();
  const code=$('settingsNewCode').value.trim();if(!code)return;
  modal('Trocar código do provedor','<p>O código passará a ser <strong>'+esc(code)+'</strong>. Quem usa o código atual precisará informar o novo código no aplicativo.</p>',
   'Trocar código',async()=>{await settingsAction({action:'code',code});tell('Código do provedor atualizado.');});};
 $('addServerForm').onsubmit=e=>{e.preventDefault();
  const url=dnsUrl($('newServerUrl'));if(!url)return;
  settingsAction({action:'add',label:$('newServerLabel').value.trim(),url},$('addServer'))
   .then(()=>tell('Servidor adicionado.')).catch(err=>{if($('addServerStatus'))$('addServerStatus').textContent=err.message;});};
}
function editServer(server){
 modal('Editar servidor DNS',
  field('editServerLabel','Nome do servidor','text','maxlength="80" value="'+esc(server.label||'')+'"')+
  field('editServerUrl','Endereço (DNS/URL)','text','required maxlength="500" inputmode="url" spellcheck="false" value="'+esc(server.url||'')+'"'),
  'Salvar servidor',async()=>{
   const url=dnsUrl($('editServerUrl'));if(!url)throw Error('Informe um endereço válido.');
   await settingsAction({action:'edit',id:server.id,label:$('editServerLabel').value.trim(),url});
   tell('Servidor atualizado.');
  });
 $('editServerUrl').oninput=()=>$('editServerUrl').setCustomValidity('');
}
async function settingsButton(button){
 const cfg=settingsConfig();if(!cfg)return;
 const action=button.dataset.settingsAction;
 try{
  if(action==='copy-code'){await clipboard(cfg.code||'');return}
  const server=(cfg.servers||[]).find(s=>String(s.id)===button.dataset.serverId);
  if(!server)return;
  if(action==='edit'){editServer(server);return}
  if(action==='remove'){
   modal('Remover servidor DNS','<p>Remover <strong>'+esc(server.label||'este servidor')+'</strong> ('+esc(server.url||'')+')? Os clientes deixarão de usar este servidor.</p>',
    'Remover servidor',async()=>{await settingsAction({action:'remove',id:server.id});tell('Servidor removido.');});
   return;
  }
  if(action==='toggle'&&server.enabled){
   const active=(cfg.servers||[]).filter(r=>r.enabled).length;
   modal('Desativar servidor DNS',
    '<p>Desativar <strong>'+esc(server.label||'este servidor')+'</strong> ('+esc(server.url||'')+
    ')? Os clientes deste código deixam de usar este servidor.</p>'+
    (active<=1?'<p data-error>Este é o único DNS ativo do código: sem outro ativo, os clientes ficam sem acesso.</p>':''),
    'Desativar servidor',async()=>{
     await settingsAction({action:'toggle',id:server.id});tell('Servidor desativado.');});
   return;
  }
  if(action==='toggle')await settingsAction({action:'toggle',id:server.id},button);
  else if(action==='move-up')await settingsAction({action:'move',id:server.id,direction:'up'},button);
  else if(action==='move-down')await settingsAction({action:'move',id:server.id,direction:'down'},button);
  else return;
  tell('Configurações atualizadas.');
 }catch(err){tell(err.message)}
}
function drawResellers(epoch){
 const sw='<div class="switch" aria-label="Financeiro">'+btn('Masters e Revendas','data-finance="network" aria-pressed="'+(resellerView==='network')+'"')+
  btn('Extrato','data-finance="history" aria-pressed="'+(resellerView==='history')+'"')+'</div>';
 $('page').innerHTML='<div class="stack">'+heading('Revendas')+sw+'<section id="funds" class="stack" aria-live="polite"><p>Carregando…</p></section></div>';
 if(resellerView==='history')loadHistory(epoch);else loadNetwork(epoch)
}
async function loadNetwork(epoch){
 try{
  const data=await api('credits');if(epoch!==version||!$('funds'))return;
  network=Array.isArray(data.network)?data.network:[];
  wallet=data.wallets?.find(w=>Number(w.group_id)===Number(account.group_id))||null;
  const writable=account.role==='admin'||account.monthly_enabled||data.monthly_enabled;
  $('funds').innerHTML='<div class="pageHead"><div><h2>'+num(network.length)+' '+(network.length===1?'revenda':'revendas')+'</h2><small>'+num(network.filter(w=>w.enabled).length)+' ativas</small></div>'+
   (writable?btn(account.role==='admin'?'+ Novo Master':'+ Nova Revenda','id="newReseller"',true):'')+'</div><div class="resellerNetwork">'+(network.map(w=>{
    const direct=account.role==='admin'||Number(w.parent_id)===Number(account.group_id);
    return '<article class="resellerPremium"><div class="resellerTop"><span class="resellerAvatar" aria-hidden="true">'+esc(String(w.name||'?').slice(0,1).toUpperCase())+'</span><strong>'+esc(w.name)+'</strong><span class="badge">'+esc(w.hierarchy_label||(w.parent_id==null?'Master':'Revenda'))+'</span><span class="badge" data-status="'+(w.enabled?'active':'blocked')+'">'+(w.enabled?'Em dia':'Suspensa')+'</span></div>'+
     '<div class="resellerBalance"><div><small>Ativos</small><b>'+num(w.ativos??w.monthly_active??0)+'</b></div><div><small>Em teste ou anuais</small><b>'+num(w.teste_anuais??((w.trial_active||0)+(w.annual_active||0)))+'</b></div><div><small>Máx. de ativos</small><b>'+(w.monthly_limit===null||w.monthly_limit===undefined?'∞ sem limite':num(w.monthly_limit))+'</b></div><div><small>Créditos anuais</small><b>'+num(w.balance)+'</b></div><div><small>Fatura prevista</small><b>'+(w.fatura_cents===null||w.fatura_cents===undefined?'—':(w.fatura_cents/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'}))+'</b></div>'+
     (w.monthly_day_wallet?.enabled?'<div><small>Pré-pago mensal</small><b>'+esc(monthlyCreditText(w.monthly_day_wallet.available_days))+'</b><small>'+num(w.monthly_day_wallet.available_days)+' dias</small></div>':'')+'</div>'+
     (direct?'<div class="resellerMainActions"><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'">Gerenciar</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'">Abrir</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab='+encodeURIComponent('Árvore')+'">Ver árvore</a><details><summary aria-label="Mais opções">···</summary><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab=Clientes">TVs</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab='+encodeURIComponent('Provedor e DNS')+'">Provedor e DNS</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab=Financeiro">Financeiro</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&action=transfer">Passar créditos</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab=Financeiro">Bloquear</a><a href="/admin/reseller?group_id='+encodeURIComponent(w.group_id)+'&tab=Dados">Apagar</a></details>'+
       (account.role==='admin'&&w.enabled?btn('Entrar','data-delegate="'+esc(w.group_id)+'"'):'')+'</div><div class="resellerCreditActions">'+
       btn('+ Mensais','data-move="transfer" aria-label="Adicionar créditos mensais" data-wallet="'+esc(w.group_id)+'"')+
       btn('− Mensais','data-move="collect" aria-label="Recolher créditos mensais" data-wallet="'+esc(w.group_id)+'"')+
       (account.role==='admin'&&w.monthly_enabled?btn('+ Pré-pago','data-monthly-wallet="'+esc(w.group_id)+'" aria-label="Adicionar pré-pago mensal em dias"'):'')+
       btn('Excluir permanente','data-delete-reseller="'+esc(w.group_id)+'" aria-label="Excluir '+(w.hierarchy_label||'revenda')+' permanentemente"')+'</div>':'')+'</article>';
   }).join('')||empty('Nenhuma revenda disponível.'))+'</div><div class="resellerLinks"><a href="/admin/finance">Faturamento mensal</a><a href="/admin/reseller-requests">Pedidos de cadastro</a></div>';
  if($('newReseller'))$('newReseller').onclick=newReseller
 }catch(err){if(epoch===version&&$('funds'))$('funds').textContent=err.message}
}
function newReseller(){
 const childLabel=account.role==='admin'?'Master':'Revenda';
 modal('Novo '+childLabel,field('newName','Nome','text','required maxlength="100"')+
  field('newUsername','Usuário de login (vazio = automático)','text','maxlength="32" autocomplete="off" placeholder="ex.: master.centro"')+
  field('newEmail','E-mail (opcional)','email','maxlength="254" autocomplete="off"')+
  field('newPassword','Senha de acesso (mínimo 8 caracteres)','password','required minlength="8" maxlength="256" autocomplete="new-password"'),
  'Criar '+childLabel,async()=>{
   const created=await api('subresellers',{name:$('newName').value,username:$('newUsername').value.trim(),email:$('newEmail').value.trim(),password:$('newPassword').value,annual:false,monthly:true});
   tell(childLabel+' criado. Login: '+(created.username||'')+' · saldo inicial zero.');draw()
  });
}
async function deleteReseller(w){
 const impact=await api('reseller-delete?group_id='+encodeURIComponent(w.group_id));
 const label=impact.hierarchy_label||'Revenda';
 modal('Excluir '+label+' permanentemente',
  '<p><strong>'+esc(impact.name)+'</strong> será excluído para sempre. Esta ação não tem volta.</p>'+
  '<p>Sub-revendas: '+num(impact.sub_resellers)+' · Clientes na rede: '+num(impact.clients)+
  ' · Créditos mensais: '+num(impact.network_monthly_credits)+' · Pré-pago: '+num(impact.network_prepaid_days)+' dias'+
  ' · DNS: '+num(impact.dns)+' · Login novo: '+num(impact.login_alias)+' · Sub-dispositivos: '+num(impact.sub_devices)+'</p>'+
  '<label>O que acontece com a rede e os clientes?<select id="deleteMode">'+
  '<option value="transfer">Transferir para mim (rede e clientes sobem, só a conta some)</option>'+
  '<option value="cascade">Excluir junto (sub-revendas e clientes também somem)</option></select></label>'+
  '<p>Créditos e pré-pago são recolhidos para você com lançamento no histórico.</p>'+
  field('deleteName','Digite o nome exato: '+impact.name,'text','required autocomplete="off"')+
  field('deleteWord','Digite EXCLUIR','text','required autocomplete="off"')+
  field('deletePassword','Sua senha atual','password','required autocomplete="current-password"'),
  'Excluir permanentemente',async()=>{
   await api('reseller-delete',{group_id:w.group_id,mode:$('deleteMode').value,
    confirm_name:$('deleteName').value,confirm_word:$('deleteWord').value,
    current_password:$('deletePassword').value,request_id:requestId()});
   tell(label+' excluído permanentemente.');draw()
  });
}

function moveCredits(w,action){
 let id=null,key='';
 modal(action==='transfer'?'Adicionar créditos mensais':'Recolher créditos mensais','<p>'+esc(w.name)+' · Saldo mensal: '+num(w.monthly_credits??w.balance)+'</p>'+
  field('creditQty','Quantidade de créditos mensais','number','required min="1" max="1000000000" step="1"')+
  field('creditReason','Motivo','text','required minlength="3" maxlength="250"'), 'Confirmar',async()=>{
   const quantity=Number($('creditQty').value),reason=$('creditReason').value.trim(),signature=JSON.stringify([quantity,reason]);
   if(signature!==key){key=signature;id=requestId()}
   await api('credits',{action,group_id:w.group_id,quantity,reason,request_id:id});
   tell('Movimentação registrada.');draw()
  });
}
async function loadHistory(epoch){
 const qp=new URLSearchParams({type:operationFilter,period,page:String(historyPage)});
 if(historyFilter&&account.role==='admin')qp.set('reseller_id',historyFilter);
 try{
  const data=await api('credits/history?'+qp);if(epoch!==version||!$('funds'))return;
  historyPage=data.page||1;
  const choices=(xs,selected)=>xs.map(([v,l])=>opt(v,l,selected)).join('');
  const filterSelects='<div class="historyFilters">'+
   (account.role==='admin'?'<label>Revenda<select id="historyOwner">'+opt('','Todas as revendas',historyFilter)+(data.wallets||[]).map(w=>opt(w.id,w.name,historyFilter)).join('')+'</select></label>':'')+
   '<label>Operação<select id="historyKind">'+choices(operationTypes,operationFilter)+'</select></label>'+
   '<label>Período<select id="historyPeriod">'+choices([['7d','7 dias'],['30d','30 dias'],['all','Todo o período']],period)+'</select></label></div>';
  const entries=(data.rows||[]).map(r=>'<article class="entry"><strong>'+esc(historyName[r.type]||'Movimentação')+
   (r.amount_days!=null?' · '+esc((r.amount_days>0?'+':'')+monthlyCreditText(r.amount_days))+' ('+esc(num(r.amount_days))+' dias)':r.amount?' · '+esc((r.amount>0?'+':'')+r.amount)+' créditos':'')+'</strong><small>'+esc([r.reseller_name||'WhoVision',r.customer_name,time(r.created_at)].filter(Boolean).join(' · '))+'</small>'+
   (r.note?'<div>'+esc(r.note)+'</div>':'')+(r.balance_after_days!=null?'<small>Saldo mensal após: '+esc(monthlyCreditText(r.balance_after_days))+' ('+num(r.balance_after_days)+' dias)</small>':r.balance_after!=null?'<small>Saldo após: '+num(r.balance_after)+'</small>':'')+'</article>').join('');
  $('funds').innerHTML='<section class="card stack"><h2>Extrato</h2>'+filterSelects+'<div class="rows">'+(entries||empty('Nenhuma movimentação nesse período.'))+
   '</div><p class="subtle">'+num(data.count)+' registros</p><div class="pager">'+btn('Anterior','data-history-page="-1" '+(historyPage<=1?'disabled':''))+
   '<small>'+historyPage+' / '+data.pages+'</small>'+btn('Próxima','data-history-page="1" '+(historyPage>=data.pages?'disabled':''))+
   '</div><a href="/admin/credits/history">Abrir extrato completo e opções de exportação</a></section>';
  for(const [id,fn] of [['historyOwner',v=>historyFilter=v],['historyKind',v=>operationFilter=v],['historyPeriod',v=>period=v]])if($(id))$(id).onchange=()=>{fn($(id).value);historyPage=1;draw()}
 }catch(err){if(epoch===version&&$('funds'))$('funds').textContent=err.message}
}
document.addEventListener('keydown',e=>{if(e.target.id==='homeSearch'&&e.key==='Enter'){openClients('all',e.target.value)}});
document.addEventListener('click',e=>{
 if(e.target.closest&&e.target.closest('#bellBtn')){show('resellers');return}
 const b=e.target.closest('button');if(!b||b.disabled)return;
 if(b.hasAttribute('data-install')){installPanelApp();return}
 if(b.dataset.nav){show(b.dataset.nav);return}
 if(b.dataset.filter){if(page==='home'){openClients(b.dataset.filter);return}
  filter=b.dataset.filter;clientPage=1;document.querySelectorAll('.filterbar [data-filter]').forEach(n=>n.setAttribute('aria-pressed',String(n===b)));drawRows();return}
 if(b.dataset.clientPage){clientPage+=Number(b.dataset.clientPage);drawRows();return}
 if(b.dataset.recent){const d=devices.find(x=>x.code===b.dataset.recent);if(!d)return;
  if(status(d)==='pending')openActivation(d);else openClients('all',mac(d));return}
 if(b.dataset.clientAction){
  const d=devices.find(x=>x.code===b.closest('[data-client]')?.dataset.client);if(!d)return;
  const handlers={pin:()=>togglePin(d),detail:()=>openClientDetail(d),expiry:()=>editExpiry(d),archive:()=>archiveClient(d),'copy-mac':()=>clipboard(mac(d)),renew:()=>renew(d),m3u:()=>managePlaylists(d),whatsapp:()=>whatsapp(d),'mac-password':()=>setPassword(d),cloud:()=>cloudAccount(d),'reset-pin':()=>resetParentalPin(d),reconnect:()=>reconnectClient(d),block:()=>blockClient(d)};
  handlers[b.dataset.clientAction]?.();return
 }
 if(b.dataset.settingsAction){settingsButton(b);return}
 if(b.dataset.finance){if(resellerView===b.dataset.finance)return;resellerView=b.dataset.finance;pushHistory();draw();return}
 if(b.dataset.historyPage){historyPage+=Number(b.dataset.historyPage);draw();return}
 if(b.dataset.delegate){
  const w=network.find(x=>String(x.group_id)===b.dataset.delegate);
  if(w&&confirm('Você vai atuar com as permissões de '+w.name+'. Continuar?'))busyButton(b,async()=>{
   try{await api('delegation/start',{group_id:w.group_id});location.replace('/admin/resellers')}catch(err){tell(err.message)}
  });
  return
 }
 if(b.dataset.monthlyWallet){const w=network.find(x=>String(x.group_id)===b.dataset.monthlyWallet);if(w)grantMonthlyDays(w);return}
 if(b.dataset.deleteReseller){const w=network.find(x=>String(x.group_id)===b.dataset.deleteReseller);if(w)busyButton(b,async()=>{try{await deleteReseller(w)}catch(err){tell(err.message)}});return}
 if(b.dataset.move){const w=network.find(x=>String(x.group_id)===b.dataset.wallet);if(w)moveCredits(w,b.dataset.move)}
});
$('helpBtn').onclick=()=>show('help');
$('profileBtn').onclick=()=>openProfile();
$('loginForm').onsubmit=e=>{
 e.preventDefault();busyButton(e.submitter||$('loginForm').querySelector('button'),async()=>{
  try{await api('login',{login:$('email').value.trim(),password:$('password').value});$('loginMsg').textContent='';await load()}
  catch(err){$('loginMsg').textContent=err.message}
  finally{$('password').value=''}
 })
};
// Keep an open client list current without disturbing forms, filters or dialogs.
let clientRefreshBusy=false;
async function refreshVisibleClients(){
 if(clientRefreshBusy||!account||document.hidden||page!=='clients'||$('operation').open)return;
 const priorAccount=account,priorVersion=version,priorSelected=selectedClientCode;
 clientRefreshBusy=true;
 try{
  const rows=await api('devices');
  if(account!==priorAccount||page!=='clients'||selectedClientCode!==priorSelected||$('operation').open||version!==priorVersion)return;
  const signature=xs=>JSON.stringify(xs.map(d=>[d.code,d.name,d.expires,d.blocked,d.archived,d.category,d.group_id,d.lists_count,d.platform,d.app_version,d.platform_observed_at,d.financial_blocked,d.pinned,d.pin_order]));
  const next=rows.filter(d=>!d.archived);
  const changed=signature(devices)!==signature(next);
  devices=next;archivedDevices=rows.filter(d=>d.archived);
  if(priorSelected){
   const d=devices.find(x=>x.code===priorSelected);
   if(!d){drawRows();return}
   // Update only read-only facts: never recreate inputs, aliases or lists
   // on a heartbeat while the operator is editing the client.
   for(const [id,value] of [['detailPlatformValue',detailPlatform(d)],['detailInstalledVersion',d.app_version||'Não informada'],['detailLastAccess',time(seen(d))||'Não registrado']]){
    const el=$(id);if(el&&el.textContent!==value)el.textContent=value;
   }
  }else if(changed)drawRows();
 }catch(_){}finally{clientRefreshBusy=false}
}
setInterval(refreshVisibleClients,5000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshVisibleClients()});
load().catch(()=>{});
"""


def render():
    import json
    attrs = json.dumps(DEVICE_IDENTIFIER_ATTRS.strip(), ensure_ascii=False).replace("</", "<\\/")
    help_html = json.dumps(help_page.help_fragment(), ensure_ascii=False).replace('</', '<\\/')
    script = (DEVICE_IDENTIFIER_JS + '\nconst DEVICE_PATTERN='+attrs+';\nconst HELP_HTML='+help_html+';\n'
              + SCRIPT + '\n' + help_page.HELP_SCRIPT)
    html = ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            + admin_pwa.HEAD +
             '<title>WhoVision | Painel</title><style>'+STYLE+help_page.HELP_CSS+'</style></head><body>'+BODY.replace('__WV_BRAND_MARK__',brand_assets.mark_html())+
            '<script>'+MAC_PASSWORD_SCRIPT+'</script><script>'+script+'</script></body></html>')
    return html
