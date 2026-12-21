"""Profiles and Home presentation for the shared WhoVision television HTML."""

STYLE = """
<style>
.profileScreen.wvParityProfiles{background:#100b18;border:1px solid #352347;border-radius:18px}
.wvParityProfiles h1{color:#fbf5ff}
.wvParityProfiles .profileAvatar{border:2px solid #bf90ff}
.wvParityProfiles:not(.wvProfilesEditing) .wvProfileEdit{display:none}
.wvParityProfiles .profileGrid .profileChoice{min-width:0}
.wvParityProfiles .wvProfileManage{padding:9px 14px;border:1px solid #af79ef;background:#2d1747;color:white;border-radius:8px;margin:8px 0}
.wvParityProfiles .wvProfileManage:focus{outline:3px solid #fff;outline-offset:2px}
.wvParityProfiles .wvProfileTelemetry{display:block;color:#c9afec;font-size:13px;margin:8px 0}
.wvProfileStartTools{display:flex;justify-content:center;align-items:center;margin-top:14px}
.wvProfileStartTools button{min-height:44px;margin:0 5px;padding:8px 13px;border:1px solid #9e6bd3;
 color:#fff;background:#2d1747;border-radius:8px}
.wvProfileStartTools button:focus{outline:3px solid #fff;outline-offset:2px}
.wvProfileStartNote{color:#d5baf1;font-size:14px;margin-top:10px}
body.wvParityHome .continueTile .continueTrack{height:4px;background:#594268}
body.wvParityHome .continueTile .continueFill{background:#af74ff}
body.wvParityHome .continueTile small.wvResumeTime{color:#dac5f5}
@media(max-width:900px) and (orientation:portrait){
 .wvParityProfiles.profileScreen{box-sizing:border-box;width:auto;margin-left:10px;margin-right:10px;padding-left:10px;padding-right:10px}
 .wvParityProfiles .profileChoice{min-height:44px}
}
</style>
"""

JS = r"""
function wvParityProfileScope(){
 return !/\b(?:windows|win32|win64|winnt|uwp|winrt|roku|vidaa)\b/i.test(
    String(navigator.platform||'')+' '+String(navigator.userAgent||''))
}
if(wvParityProfileScope())window.WvParityProfileLaunch=function(action){
 if(!active||playing||action!=='add'&&action!=='manage')return;
 go('profiles');
 if(action==='add'){if(profiles.length<5)profileForm(null);return}
 var control=$('content').querySelector('.wvProfileManage');if(control){control.click();control.focus()}
};
function wvParityProfileActions(shell,grid){
 if(!wvParityProfileScope())return;
 shell.classList.add('wvParityProfiles');grid.id='wvParityProfileGrid';
 shell.appendChild(el('small','caption wvProfileTelemetry',
    (WvHomePreload.active()?'Carregando catálogo · ':'')+
    profiles.length+(profiles.length===1?' perfil disponível':' perfis disponíveis')));
 var manage=btn('Gerenciar perfis',function(){
   var open=shell.classList.toggle('wvProfilesEditing');
   manage.setAttribute('aria-expanded',String(open));
   manage.textContent=open?'Concluir':'Gerenciar perfis';
 },'wvProfileManage');
 manage.setAttribute('aria-expanded','false');
 manage.setAttribute('aria-controls',grid.id);
 shell.appendChild(manage)
}
"""

WEEKLY = r"""
 if(direct&&wvParityProfileScope()){
  homeWhenQuiet().then(function(quiet){
   if(!quiet||!valid())return null;
   return boundedCheck('xtream/top',{token:token,version:v3.version,kind:'movie',days:7,parental_filter:true},5500)
  }).then(function(items){
   if(!valid()||!Array.isArray(items))return;
   var rows=homePaintableRows(scopeRows(items.filter(function(i){return i&&i.views>0}),'movie'));
   if(rows.length){wvWeeklyFilms=true;renderRows(movieLane,'Top filmes da semana',rows,true);homeNavInvalidate()}
  }).catch(function(){})
 }
"""

STARTUP = r"""
  if(profiles.length&&typeof window.WvParityProfileLaunch==='function'){
   var footer=node('div','wvProfileStartTools'),actions=[];
   function action(label,id){
    var control=node('button','',label);control.type='button';
    control.onclick=function(){
     if(run!==current||current.selected||!current.valid())return;
     current.selected=true;current.profileAction=id;
     if(finish)finish(current)
    };
    actions.push(control);footer.appendChild(control)
   }
   if(profiles.length<5)action('Adicionar','add');
   action('Gerenciar perfis','manage');
   current.profileActions=actions;current.profilePreferred=preferred;
   panel.appendChild(footer);
   panel.appendChild(node('p','wvProfileStartNote','Escolha um perfil para continuar.'));
  }
"""

def with_tv_parity_home(html):
    edits = (
        ('</head>', STYLE+'</head>'),
        ('function vodHome(c,valid,direct,legacy){', 'function vodHome(c,valid,direct,legacy){var wvWeeklyFilms=false;'),
        ("renderRows(lanes[kind],kind==='movie'?'Top 10 filmes':'Top 10 séries',rows,true);",
         "if(kind!=='movie'||!wvWeeklyFilms)renderRows(lanes[kind],kind==='movie'?'Top 10 filmes':'Top 10 séries',rows,true);"),
        (' if(wvHomeView&&wvHomeView.root===c){var view=wvHomeView;view.refresh=', WEEKLY+
         ' if(wvHomeView&&wvHomeView.root===c){var view=wvHomeView;view.refresh='),
        ("  root.setAttribute('aria-busy','true');root.setAttribute('inert','');",
         STARTUP+"  root.setAttribute('aria-busy','true');root.setAttribute('inert','');"),
        ("  remove(job);if(job.valid())job.focus()",
         "  remove(job);if(job.valid()){job.focus(job.profileAction);if(job.profileAction&&window.WvParityProfileLaunch)window.WvParityProfileLaunch(job.profileAction)}"),
        ("  var buttons=run.buttons,pos=buttons.indexOf(document.activeElement);",
         r"""
  var actions=run.profileActions||[],isAction=actions.indexOf(document.activeElement),vertical=/^(?:Arrow)?(?:Up|Down)$/.test(e)||code===38||code===40;
  if(actions.length&&vertical){if(isAction!==-1)run.buttons[run.profilePreferred||0].focus();else actions[0].focus();return}
  var buttons=isAction!==-1?actions:run.buttons,pos=buttons.indexOf(document.activeElement);
"""),
        ('function profileScreen(){', JS+'\nfunction profileScreen(){'),
        ("card.appendChild(btn('Editar',function(){profileForm(p)},'seeAll'))",
         "card.appendChild(btn('Editar',function(){profileForm(p)},'seeAll wvProfileEdit'))"),
        ("shell.appendChild(grid);shell.appendChild(entryLayoutPreference());",
         "shell.appendChild(grid);wvParityProfileActions(shell,grid);shell.appendChild(entryLayoutPreference());"),
        ("function homeView(){return msxCinema",
         "if(wvParityProfileScope())document.body.classList.add('wvParityHome');\nfunction homeView(){return msxCinema"),
        ("var caption=el('small','caption',label+(i.completed",
         "var caption=el('small','caption wvResumeTime',label+(i.completed"),
    )
    for old,new in edits:
        if html.count(old)!=1:
            raise ValueError('WhoVision profile/Home anchor changed: '+old[:90])
        html=html.replace(old,new,1)
    return html
