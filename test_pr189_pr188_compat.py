"""PR #189 must compose with #188's stricter series poster policy."""
import subprocess
import unittest
import cinema_epg_capas_cache as cache

# Exact anchors from production #187 and from #188, respectively.
HOME_187 = "img.onload=function(){if(!img._wvFireSuspended){placeholder.hidden=true;img.style.visibility='visible'}};"
HOME_188 = "img.onload=function(){if(!img._wvFireSuspended){if(i.kind==='series'&&img.naturalWidth>img.naturalHeight){img.onerror();return}placeholder.hidden=true;img.style.visibility='visible'}};"
GRID_187 = "poster.onload=function(){if(poster.naturalWidth){placeholder.hidden=true;frame.classList.remove('wvCoverFrameMissing');poster.style.visibility='visible'}};"
GRID_188 = "poster.onload=function(){if(poster.naturalWidth){if(i.kind==='series'&&poster.naturalWidth>poster.naturalHeight){poster.onerror();return}placeholder.hidden=true;frame.classList.remove('wvCoverFrameMissing');poster.style.visibility='visible'}};"
TAIL = """
if(!active||!token||!homeView()||!v3||
if(wvHomeArtworkPendingBytes+blob.size>2097152)return;
(total>2097152||count>24)
function directPost(action,args){return post('xtream/'+action,Object.assign({token:token,version:v3.version},args))}
</body>
"""


class ComposeCoverTransforms(unittest.TestCase):
    def test_both_known_templates_keep_strict_series_portrait(self):
        for home, grid in [(HOME_187, GRID_187), (HOME_188, GRID_188)]:
            with self.subTest(home=home):
                transformed = cache.apply(home + "\n" + grid + TAIL)
                h, g = transformed.splitlines()[:2]
                js = """
let i={kind:'series'},placeholder={hidden:false}, errors=0;
const frame={classList:{remove(){}}};
function make(w,h){return {naturalWidth:w,naturalHeight:h,style:{},onerror(){errors++}}}
let img=make(110,100),poster=make(110,100);
""" + h + "\n" + g + """
img.onload();poster.onload();
if(errors!==2||placeholder.hidden||img.style.visibility!=='hidden'||poster.style.visibility!=='hidden')throw Error('series still shown');
errors=0;placeholder.hidden=false;i.kind='movie';
img.naturalWidth=130;poster.naturalWidth=130;img.onload();poster.onload();
if(errors!==2||placeholder.hidden)throw Error('movie still shown');
errors=0;i.kind='series';img.naturalWidth=80;poster.naturalWidth=80;
img.onload();poster.onload();
if(errors!==0||!placeholder.hidden||img.style.visibility!=='visible'||poster.style.visibility!=='visible')throw Error('portrait rejected');
placeholder.hidden=false;img._wvFireSuspended=true;img.onload();
if(placeholder.hidden)throw Error('suspended image painted');
"""
                result = subprocess.run(['node', '-e', js], capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_unknown_or_duplicate_anchor_fails_closed(self):
        for home in ["unknown", HOME_187+HOME_188, HOME_187+HOME_187]:
            with self.subTest(home=home), self.assertRaises(ValueError):
                cache.apply(home+'\n'+GRID_187+TAIL)

if __name__=='__main__':
    unittest.main()
