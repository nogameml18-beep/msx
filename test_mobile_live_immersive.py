"""Regression for mobile immersive controls and compact Home."""
import subprocess
import tempfile
import unittest
from pathlib import Path
import cinema_fullscreen_osd as mobile
import server
from test_cinema_fullscreen_osd import HARNESS

class MobileLiveImmersive(unittest.TestCase):
    def test_native_bridge_and_tap_outside(self):
        script=mobile.RUNTIME.split('<script>',1)[1].rsplit('</script>',1)[0]
        harness=HARNESS.replace('__RUNTIME__',script.replace('WV_BUILD_HASH','0123456789'))
        harness=harness[:harness.index('(async()=>{')]+r'''
const calls=[];
let drawer=null;
const get=document.getElementById;
document.getElementById=id=>id==='wvLiveChannelDrawer'?drawer:get(id);
window.WhoVisionNative={setLiveFullscreen(v){calls.push(v);return true}};
window.wvMobileEnterFull();
assert(calls.join(',')==='true','native immersive requested immediately');
innerWidth=800;innerHeight=400;handlers.resize();
assert(!order.includes('fs'),'native immersive must not use WebView fullscreen');
let closed=0;
drawer={id:'wvLiveChannelDrawer',querySelector:()=>({click(){closed++;drawer=null}})};
handlers.click({target:video,preventDefault(){},stopPropagation(){}});
assert(closed===1&&!drawer,'surface tap closes guide');
window.wvMobileExitFull();
assert(calls.join(',')==='true,false','native orientation restored');
console.log('OK');process.exit(0);
'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.cjs'; p.write_text(harness)
            r=subprocess.run(['node',str(p)],capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_compact_counts_and_poster_geometry(self):
        html=server.ASSETS['msx-tv.html']
        self.assertIn('categoryTrigger.textContent=catTitle.textContent;',html)
        self.assertIn('wvGuideCategoryCount',html)
        self.assertIn('wvGuideArrow{display:flex',mobile.STYLE)
        self.assertIn('aspect-ratio:2/3',mobile.STYLE)
        self.assertIn('rank{display:none!important}',mobile.STYLE)
        self.assertIn('wvLiveCategoryRows',mobile.STYLE)
        self.assertNotIn('wvGuideCategoryCount',server.ASSETS['tv-layout-legacy.html'])

if __name__=='__main__': unittest.main()
