import json,tempfile,unittest
from pathlib import Path
try:
 import numpy as np
 from experiments.c12c import evaluate
 from experiments.c12b_review import init_db,save
 from experiments.c12d_tune import tune
except ImportError as exc: raise unittest.SkipTest('optional ML dependencies') from exc
class RoundTests(unittest.TestCase):
 def test_precision_five_and_six(self):
  y=np.array([1,0,0,0,0,0]); t=np.ones(6,dtype=int)
  self.assertEqual(evaluate(y,y,np.array([6,5,4,3,2,1]),t)['precision_at_5'],.2)
  self.assertEqual(evaluate(y,y,np.array([1,6,5,4,3,2]),t)['precision_at_5'],0)
  self.assertEqual(evaluate(y[:5],y[:5],np.arange(5),t[:5])['precision_at_5'],.2)
 def test_round_databases_separate(self):
  with tempfile.TemporaryDirectory() as d:
   a=init_db(Path(d)/'a.sqlite'); b=init_db(Path(d)/'b.sqlite'); item={'topic':1,'sha256':'same','uid':'x'}
   save(a,item,'like'); save(b,item,'dislike'); self.assertEqual(a.execute('select decision from ratings').fetchone()[0],'like'); self.assertEqual(b.execute('select decision from ratings').fetchone()[0],'dislike'); a.close(); b.close()
 def test_tune_ignores_outside_fields(self):
  rows=[{'topic':1,'semantic':.2+i*.01} for i in range(6)]; preds=[{'row':i,'truth':int(i%2==0),'score':float(i)} for i in range(6)]
  report={'rows':rows,'predictions':{'grouped/A/clip':preds,'grouped/B/logistic':preds},'holdout':{'labels':'not read'}}
  result=tune(report); self.assertGreaterEqual(result['training_oof_recall'],.85); self.assertEqual(len(result['weight_grid']),5)
