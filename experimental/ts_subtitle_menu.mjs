/** Lab menu adapter. Does not change playback or enable any unqualified engine.
 * The caller owns the actual settings modal and session validity. */
export function bindSubtitleMenu({observer,preferences,scope,isCurrent}){
 if(!observer||!preferences||typeof isCurrent!=='function')throw Error('Invalid subtitle menu binding');
 function rows(tracks){
  if(!isCurrent()||!Array.isArray(tracks))return [];
  const live=observer.session;
  if(!live)return [];
  const result=[{index:null,label:'Desativadas',selected:observer.selected===null,disabled:false}];
  const names={por:'Português',eng:'Inglês',spa:'Espanhol',fra:'Francês',deu:'Alemão',ita:'Italiano',jpn:'Japonês',und:'Idioma não identificado'};
  for(let index=0;index<tracks.length;index++){
   const track=tracks[index],same=live.tracks[index];
   const supported=track?.kind==='dvb'&&same?.pid===track.pid&&same?.compositionPage===track.compositionPage&&same?.ancillaryPage===track.ancillaryPage&&same?.language===track.language&&observer.supports(index);
   const label=(names[track.language]||track.language||names.und)+' · '+(track.kind==='dvb'?'DVB':track.kind==='teletext'?'Teletexto':'Formato desconhecido');
   result.push({index,label:label+(supported?'':' · indisponível'),selected:observer.selected===index,disabled:!supported});
  }
  return result;
 }
 function select(index,epoch){
  if(!isCurrent()||observer.session?.epoch!==epoch)return {accepted:false,saved:false};
  if(index!==null&&!observer.supports(index))return {accepted:false,saved:false};
  const track=index===null?null:observer.session.tracks[index];
  if(!observer.select(index,epoch))return {accepted:false,saved:false};
  return {accepted:true,saved:preferences.write(scope,track)};
 }
 return {rows,select};
}
