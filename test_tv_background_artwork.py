"""Isolated TV artwork budget and debounce against the embedded script."""
import shutil
import subprocess
import unittest

import server


@unittest.skipUnless(shutil.which('node'), 'Node is needed to execute the JS without a browser.')
class TvBackgroundArtworkTests(unittest.TestCase):
    def test_remote_idle_gates_and_shares_two_offscreen_slots(self):
        html = server.ASSETS['msx-tv.html']
        art = html[html.index('function wvSchedulePoster('):html.index('function homeDeferCover(')]
        state = html[html.index('var tvArrowAt='):html.index('function homeQuietFlush(')]
        polling = html[html.index('function tvBackgroundPaused('):html.index('cinemaClockPoll=setInterval(')]
        probe = """
const {strict:assert}=require('assert');
let now=100,homeCameraQuiet=550,tv=true,playing=false,cinemaExitCommitted=false;
let document={activeElement:null},performance={now:()=>now};
let rev='r1',profileDevice='p1',profileId='family1',token='session',window={};
const tvEnabled=()=>tv,homeLogicalFocus=()=>document.activeElement;
let releaseStatus;
const homeWhenQuiet=()=>new Promise(resolve=>{releaseStatus=resolve});
let serial=0,pending=new Map();
const setTimeout=(fn,delay)=>{const id=++serial;pending.set(id,{fn,at:now+delay});return id};
const clearTimeout=id=>pending.delete(id);
const go=at=>{now=at;for(const [id,job] of pending)if(job.at<=at){pending.delete(id);job.fn()}};
function mockImg(){
 let listeners={};
 return {_wvPosterSrc:'https://image.tmdb.org/t/p/w185/test.jpg',isConnected:true,complete:false,
  getAttribute(){return this.src},removeAttribute(){delete this.src},
  addEventListener(key,cb){listeners[key]=cb},
  removeEventListener(key){delete listeners[key]},emit(key){this.complete=true;if(listeners[key])listeners[key]()}};
}
(async()=>{
 const first=mockImg(),second=mockImg(),third=mockImg();
 assert.equal(tvWarmOffscreenPoster(first),null);
 assert.equal(first.src,undefined);
 assert.equal(tvBackgroundPaused(),true);
 const normal={status:'active'},blocked={status:'blocked'},forced={status:'active',force_logout_at:100};
 assert.equal(tvIdleStatus(blocked),blocked);
 assert.equal(tvIdleStatus(forced),forced);
 const held=tvIdleStatus(normal);
 assert.notEqual(held,normal);

 let owner={},seen=0;
 document.activeElement=first;
 homeEditorQuiet=400;
 tvScheduleFocusPreview(owner,first,()=>{seen++});
 go(390);assert.equal(seen,0);
 homeEditorQuiet=690;
 go(401);assert.equal(seen,0);
 go(549);assert.equal(tvWarmOffscreenPoster(first),null);
 go(550);releaseStatus(true);assert.equal(await held,normal);

 const a=tvWarmOffscreenPoster(first),b=tvWarmOffscreenPoster(second);
 assert.equal(tvPosterPrefetch.length,2);
 assert.equal(tvWarmOffscreenPoster(third),null);
 first.emit('load');await a;
 const c=tvWarmOffscreenPoster(third);
 assert(c);assert.equal(tvPosterPrefetch.length,2);
 go(690);assert.equal(seen,1);
 go(4550);await b;await c;
 assert.equal(second.src,undefined);assert.equal(third.src,undefined);
 assert.equal(tvPosterPrefetch.length,0);
 // An image with no src reports complete=true in Chromium. The real
 // offscreen lane must await the bounded scheduler, not that DOM flag.
 let flights=[];
 window.WvArtworkQueue={shared:{image:(img,src,valid)=>new Promise(resolve=>{
     flights.push({resolve,valid});assert(valid());img.src=src;
 })}};
 const fourth=mockImg(),fifth=mockImg(),sixth=mockImg();
 fourth.complete=fifth.complete=sixth.complete=true;
 const d=tvWarmOffscreenPoster(fourth),e=tvWarmOffscreenPoster(fifth);
 await Promise.resolve();
 assert.equal(flights.length,2);
 assert.equal(tvWarmOffscreenPoster(sixth),null);
 assert.equal(tvPosterPrefetch.length,2);
 flights[0].resolve(true);await d;
 assert.equal(tvPosterPrefetch.length,1);
 flights[1].resolve(true);await e;
 assert.equal(tvPosterPrefetch.length,0);
 // Restricted artwork is specific to the current profile even within one device.
 const restricted=mockImg();restricted._wvPrivateArtwork=true;
 const privateFlight=tvWarmOffscreenPoster(restricted);
 await Promise.resolve();
 assert.equal(flights.length,3);assert(flights[2].valid());
 profileId='family2';assert.equal(flights[2].valid(),false);
 flights[2].resolve(false);await privateFlight;
 assert.equal(tvPosterPrefetch.length,0);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
        run = subprocess.run(
            ['node', '-'],
            input=art + state + polling + probe,
            text=True,
            capture_output=True,
            timeout=5,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
