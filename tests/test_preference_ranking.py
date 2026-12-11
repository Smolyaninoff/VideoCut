import unittest
from kidscut.preference_ranking import Candidate,rank_candidates
class Model:
 def decision_function(self,X): return [x[0] for x in X]
class Tests(unittest.TestCase):
 def test_filters_before_score(self):
  a=Candidate('bad',[1]*512,.1,.3,.2);b=Candidate('ok',[0]*512,.2,.1,.2)
  r,w=rank_candidates([a,b],strategy='hybrid',estimator=Model());self.assertEqual(r[0].asset_id,'ok');self.assertTrue(r[1].reasons);self.assertIsNone(w)
 def test_missing_model_fallback(self):
  c=Candidate('a',[0]*512,.3,.1,.2); r,w=rank_candidates([c],strategy='hybrid');self.assertIsNotNone(w);self.assertAlmostEqual(r[0].score,.2)
 def test_bad_features(self):
  with self.assertRaises(ValueError): rank_candidates([Candidate('x',[0],.1,.2,.3)])
