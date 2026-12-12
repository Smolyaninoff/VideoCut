import tempfile,unittest
from pathlib import Path
try:
 from PIL import Image,ImageDraw
 from assetlib.adaptive import split
except ImportError as e:raise unittest.SkipTest('optional dependencies') from e
class Tests(unittest.TestCase):
 def test_object_crossing_grid_is_not_cut(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sheet.png';im=Image.new('RGBA',(90,90));ImageDraw.Draw(im).rectangle((25,4,36,14),fill='red');im.save(p)
   result=split(p,Path(d)/'out');self.assertEqual(len(result),1);self.assertEqual(result[0]['box'],[25,4,37,15])
