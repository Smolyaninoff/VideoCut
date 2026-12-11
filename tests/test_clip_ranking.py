import tempfile
import unittest
from pathlib import Path
try:
    import numpy as np
    from PIL import Image
    from experiments.clip_ranking import normalize, similarity, unit_score, rank, image_info, cache_vectors, Backend, mark_near_duplicates
except ImportError as exc:
    raise unittest.SkipTest("optional CLIP dependencies unavailable") from exc

class RankingTests(unittest.TestCase):
    def test_normalize_similarity(self):
        np.testing.assert_allclose(normalize([[3,4]]), [[.6,.8]])
        np.testing.assert_allclose(similarity([[1,0]], [[0,1],[1,0]]), [[0,1]])
        with self.assertRaises(ValueError): normalize([0,0])
    def test_score_and_refusal(self):
        self.assertEqual(unit_score(4,-1,1),1)
        rows=[dict(semantic=.1,style=-.1,technical=1,order=0),dict(semantic=.3,style=.1,technical=0,order=1)]
        ranked=rank(rows)
        self.assertTrue(rows[0]['reasons']); self.assertFalse(rows[1]['reasons'])
        self.assertEqual([r for r in ranked['hybrid'] if not r['reasons']], [rows[1]]); self.assertEqual(rank([])['hybrid'],[])
        self.assertEqual(rank(rows)['hybrid'],rank(rows)['hybrid'])
    def test_images(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.png'; im=Image.new('RGBA',(8,8),(255,0,0,0)); im.putpixel((0,0),(0,0,255,255)); im.save(p)
            rgb,info=image_info(p)
            self.assertEqual(rgb.getpixel((1,1)),(255,255,255)); self.assertTrue(info['has_alpha'])
            self.assertEqual(info['visible_fraction'],1/64)
            self.assertEqual(info['sha256'],image_info(p)[1]['sha256'])
            p.write_bytes(b'broken')
            with self.assertRaises(OSError): image_info(p)
    def test_cache(self):
        with tempfile.TemporaryDirectory() as d:
            c=Path(d); calls=[]
            def compute(i): calls.append(i); return np.ones((len(i),512),dtype=np.float32)/np.sqrt(512)
            a=cache_vectors(c,['one','two'],compute); b=cache_vectors(c,['one','two'],compute)
            np.testing.assert_allclose(a,b); self.assertEqual(len(calls),1)
            next(c.glob('*.npy')).write_bytes(b'broken')
            cache_vectors(c,['one','two'],compute); self.assertEqual(len(calls),2)
    def test_near_duplicates(self):
        rows = [dict(id='a',dhash='0000',sha256='1'), dict(id='b',dhash='0001',sha256='2'), dict(id='c',dhash='ffff',sha256='3')]
        mark_near_duplicates(rows)
        self.assertEqual(rows[1]['near_duplicates'], ['a'])
        self.assertEqual(rows[2]['near_duplicates'], [])
    def test_missing_model(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError): Backend(d)
if __name__=='__main__': unittest.main()

class MetricTests(unittest.TestCase):
    def test_metrics_missing_and_ideal(self):
        from experiments.clip_metrics import metrics
        self.assertIsNone(metrics(['a','b'], {'a':2}, 2))
        result=metrics(['a','b'], {'a':2,'b':0}, 2)
        self.assertEqual(result['precision_at_k'], .5)
        self.assertEqual(result['ndcg_at_k'], 1)
