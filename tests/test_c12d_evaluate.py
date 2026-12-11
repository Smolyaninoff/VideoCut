import unittest
try:
 import numpy as np
 from experiments.c12d_evaluate import rank_metrics,classification
except ImportError as exc:raise unittest.SkipTest('optional ML dependencies') from exc
class MetricsTests(unittest.TestCase):
 def test_pairs_and_ndcg(self):
  y=np.array([1,0,1,1,0,0]);topics=np.array([1,1,2,2,3,3]);s=np.array([.8,.1,.2,.3,.2,.1])
  m=rank_metrics(y,s,topics);self.assertEqual(m['precision_at_1'],2/3);self.assertEqual(m['pair_accuracy'],1);self.assertEqual(m['differing_pairs'],1);self.assertEqual(m['ndcg_topics'],2)
 def test_classification_matrix(self):
  y=np.array([0,1]);m=classification(y,np.array([1,1]),np.array([.8,.9]));self.assertEqual(m['confusion'],[[0,1],[0,1]])
