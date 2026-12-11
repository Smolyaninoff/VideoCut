import unittest
try:
 import numpy as np
 from experiments.c12c import evaluate
except ImportError as exc:
 raise unittest.SkipTest('optional ML dependencies unavailable') from exc
class MetricsTests(unittest.TestCase):
 def test_single_class_and_small_topic(self):
  m=evaluate(np.array([0,0]),np.array([0,0]),np.array([.1,.2]),np.array([1,1]))
  self.assertIsNone(m['roc_auc']); self.assertIsNone(m['average_precision']); self.assertIsNone(m['precision_at_3']); self.assertEqual(m['confusion'],[[2,0],[0,0]])
 def test_binary_metrics(self):
  m=evaluate(np.array([1,0,1,0,0]),np.array([1,0,1,0,0]),np.array([.9,.2,.8,.1,.0]),np.ones(5,dtype=int))
  self.assertEqual(m['f1'],1); self.assertEqual(m['precision_at_3'],2/3); self.assertEqual(m['ndcg_at_5'],1)
