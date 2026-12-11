import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
try:
    import numpy as np
    from experiments.c12b_rank import duplicate, eligibility
    from experiments.c12b_review import init_db, save
    from experiments.c12b_search import search
except ImportError as exc:
    raise unittest.SkipTest('optional experimental dependencies unavailable') from exc

class C12bTests(unittest.TestCase):
    def test_duplicates_cross_source(self):
        a={'sha256':'a','dhash':'0000','_pixels':np.zeros((2,2,3),dtype=np.int16)}
        b={'sha256':'b','dhash':'0001','_pixels':np.ones((2,2,3),dtype=np.int16)}
        self.assertTrue(duplicate(a,b)); b['_pixels']+=100; self.assertFalse(duplicate(a,b)); b['sha256']='a'; self.assertTrue(duplicate(a,b))
    def test_hard_gates(self):
        self.assertIn('low style',eligibility({'semantic':.99,'style':-.01,'colorfulness':.8}))
        self.assertIn('monochrome',eligibility({'semantic':.99,'style':.2,'colorfulness':0}))
        self.assertEqual(eligibility({'semantic':.3,'style':.1,'colorfulness':.2}),[])
    def test_upsert_and_context(self):
        with tempfile.TemporaryDirectory() as d:
            db=init_db(Path(d)/'ratings.sqlite3'); item={'topic':1,'sha256':'hash','uid':'a'}
            save(db,item,'like'); save(db,item,'dislike'); save(db,{**item,'topic':2},'skip')
            self.assertEqual(db.execute('SELECT topic,decision FROM ratings ORDER BY topic').fetchall(),[(1,'dislike'),(2,'skip')])
            with self.assertRaises(ValueError): save(db,item,'bad')
            db.close()
    def test_cached_no_secret(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch('experiments.c12b_search.get',return_value=b'{"hits": []}') as network:
                self.assertEqual(search('pixabay','bird',root,'private-key'),{'hits':[]})
                self.assertEqual(search('pixabay','bird',root,'private-key'),{'hits':[]})
                self.assertEqual(network.call_count,1)
            self.assertNotIn('private-key',next((root/'responses').glob('*')).read_text())
if __name__=='__main__': unittest.main()
