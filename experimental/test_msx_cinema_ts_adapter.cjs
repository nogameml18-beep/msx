const assert=require('node:assert/strict');
const create=require('./msx_cinema_ts_adapter.cjs');
(async()=>{
  let checks=0;
  const check=(v,m)=>{assert.ok(v,m);checks++};
  function fixture(options){
    const events=[],engine={ready:false,duration:90,confirmedPosition:0,drawn:0,
      open:async function(url){events.push(['open',url]);this.ready=true},
      play:async function(){events.push(['play'])},pause:async function(){events.push(['pause'])},
      seek:async function(n){events.push(['seek',n]);this.drawn++;this.confirmedPosition=n},
      close:async function(){events.push(['close'])}};
    const host={startPlayback(){events.push(['start'])},setPosition(n){events.push(['confirmed',n])},error(){events.push(['error'])},setEnded(value,commit){events.push(['ended',value,commit])}};
    const gain={gain:{value:1}};return {engine,events,gain,player:create(engine,host,'https://fixture.invalid/authorized.ts',gain,options)};
  }
  let f=fixture();await f.player.ready();await f.player.ready();
  check(f.events.filter(x=>x[0]==='open').length===1,'open once');
  check(f.events.filter(x=>x[0]==='start').length===1,'start once');
  await f.player.play();await f.player.pause();
  check(f.events.some(x=>x[0]==='play')&&f.events.some(x=>x[0]==='pause'),'commands forwarded');
  let release;f.engine.seek=n=>new Promise(resolve=>{release=()=>{f.engine.drawn++;f.engine.confirmedPosition=n;resolve()}});
  const pending=f.player.setPosition(30);await Promise.resolve();await Promise.resolve();
  check(f.player.getPosition()===0,'no target before frame');
  check(!f.events.some(x=>x[0]==='confirmed'),'no host acknowledgement before frame');
  release();await pending;
  check(f.player.getPosition()===30,'confirmed position');
  check(f.events.some(x=>x[0]==='confirmed'&&x[1]===30),'host acknowledgement');
  await f.player.stop();await f.player.stop();await f.player.play();
  check(f.events.filter(x=>x[0]==='close').length===1,'close once');
  check(f.events.filter(x=>x[0]==='play').length===1,'no reopen after stop');
  f=fixture();await f.player.ready();f.engine.seek=async()=>{throw Error('decode failed')};
  check(await f.player.setPosition(25)===false,'seek failure');
  check(!f.events.some(x=>x[0]==='confirmed'),'no false confirmation');
  check(f.events.filter(x=>x[0]==='error').length===1&&f.events.filter(x=>x[0]==='close').length===1,'fail closed');
  f=fixture();await f.player.ready();f.engine.seek=async()=>{f.engine.drawn++;f.engine.confirmedPosition=5};
  check(await f.player.setPosition(60)===false,'wrong frame rejected');
  check(!f.events.some(x=>x[0]==='confirmed'),'no wrong frame acknowledgement');
  f=fixture();await f.player.ready();let late;
  f.engine.seek=n=>new Promise(resolve=>{late=()=>{f.engine.drawn++;f.engine.confirmedPosition=n;resolve()}});
  const inflight=f.player.setPosition(40);await Promise.resolve();await Promise.resolve();await f.player.stop();late();await inflight;
  check(!f.events.some(x=>x[0]==='confirmed'),'late seek ignored after stop');
  f=fixture();f.engine.open=async()=>{throw Error('unsupported')};
  check(await f.player.ready()===false,'unsupported engine');
  check(!f.events.some(x=>x[0]==='start'),'no playback on failed open');
  f=fixture();await f.player.ready();f.engine.drawn=1;f.engine.confirmedPosition=25;
  f.engine.seek=async()=>{};
  check(await f.player.setPosition(25)===false,'stale frame cannot acknowledge seek');
  check(!f.events.some(x=>x[0]==='confirmed'),'no stale acknowledgement');
  f=fixture();f.player.setVolume(35);check(f.gain.gain.value===0.35&&f.player.getVolume()===35,'gain tracks volume');
  f.player.setMuted(true);check(f.gain.gain.value===0&&f.player.isMuted(),'mute');
  f.player.setVolume(75);check(f.gain.gain.value===0,'muted volume change');
  f.player.setMuted(false);check(f.gain.gain.value===0.75&&!f.player.isMuted(),'restore volume');
  check(f.player.getSpeed()===1,'no fake speed');
  f=fixture();await f.player.ready();
  Object.assign(f.engine,{drawn:4,confirmedPosition:89.7,position:89.7,paused:true,session:{}});
  f.player.getUpdateData();check(!f.events.some(x=>x[0]==='ended'),'near end pause is not completion');
  f.engine.position=90;f.player.getUpdateData();check(!f.events.some(x=>x[0]==='ended'),'active session is not completion');
  f.engine.session=null;f.engine.confirmedPosition=50;f.player.getUpdateData();check(!f.events.some(x=>x[0]==='ended'),'no completion with stale frame');
  f.engine.confirmedPosition=89.7;const endData=f.player.getUpdateData();f.player.getUpdateData();
  check(f.events.filter(x=>x[0]==='ended'&&x[1]===true&&x[2]===true).length===1,'natural end once');
  check(endData.position===89.7,'final position remains actual decoded frame');
  await f.player.play();check(!f.events.some(x=>x[0]==='play'),'no accidental replay after EOF');
  await f.player.stop();f.player.getUpdateData();check(f.events.filter(x=>x[0]==='ended').length===1,'no late EOF');
  f=fixture({resumePosition:35});let resume;
  f.engine.seek=n=>new Promise(resolve=>{resume=()=>{f.engine.drawn++;f.engine.confirmedPosition=n;resolve()}});
  const opening=f.player.ready();await Promise.resolve();await Promise.resolve();await Promise.resolve();
  check(typeof resume==='function','checkpoint seek begins during initialization');
  check(!f.events.some(x=>x[0]==='start'),'no playback before confirmed resume');
  check(f.player.getPosition()===0,'no fictitious checkpoint');
  resume();await opening;
  check(f.player.getPosition()===35,'actual checkpoint confirmed');
  check(f.events.filter(x=>x[0]==='start').length===1,'resume starts once');
  check(f.events.some(x=>x[0]==='confirmed'&&x[1]===35),'resume position announced');
  for(const position of [0,9,85,100,NaN]){
    f=fixture({resumePosition:position});await f.player.ready();
    check(!f.events.some(x=>x[0]==='seek'),'invalid or completed checkpoint ignored');
    check(f.events.some(x=>x[0]==='start'),'fresh playback retained');
  }
  f=fixture({resumePosition:35});f.engine.seek=async()=>{f.engine.drawn++;f.engine.confirmedPosition=4};
  check(await f.player.ready()===false,'incorrect resume frame fails closed');
  check(!f.events.some(x=>x[0]==='start'),'no start on unconfirmed resume');
  f=fixture({resumePosition:35});let lateResume;
  f.engine.seek=n=>new Promise(resolve=>{lateResume=()=>{f.engine.drawn++;f.engine.confirmedPosition=n;resolve()}});
  const canceled=f.player.ready();await Promise.resolve();await Promise.resolve();await Promise.resolve();
  await f.player.stop();lateResume();await canceled;
  check(!f.events.some(x=>x[0]==='start'||x[0]==='confirmed'),'stop cancels pending resume');
  printResumeEvidence();
  function printResumeEvidence(){console.log('WV_MSX_CINEMA_CONFIRMED_INITIAL_RESUME PASS')}
  console.log('WV_MSX_CINEMA_TS_ADAPTER_CONTRACT PASS '+checks+' assertions');
  return checks;
})().catch(e=>{console.error(e);process.exitCode=1;throw e});
