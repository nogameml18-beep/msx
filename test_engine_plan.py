"""Selecao automatica de reprodutor por plataforma/capacidade."""
import pathlib, unittest
ROOT=pathlib.Path(__file__).parent
class EnginePlanTests(unittest.TestCase):
 def test_plan_e_diagnostico(self):
  for name in ("server.py","msx_classic.html"):
   src=(ROOT/name).read_text()
   for marker in ("function wvEnginePlan(v,hls,ts)","platform='iOS Safari'","platform='MSX/TV'",
                  "platform='Windows'","ManagedMediaSource","engine:'hls-native'",
                  "engine:'hls-js'","engine:'ts-native'","engine:'mpegts-js'",
                  "metric.engineReason=enginePlan.reason","m.engineReason?' · '+m.engineReason:''",
                  "enginePlan.engine==='hls-native'","enginePlan.engine==='ts-native'"):
    self.assertIn(marker,src,(name,marker))
if __name__=="__main__": unittest.main()
