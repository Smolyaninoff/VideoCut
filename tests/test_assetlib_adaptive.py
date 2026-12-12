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

class MultiThresholdTests(unittest.TestCase):
 def test_weak_bridge_separated_and_rejected(self):
  import json
  from assetlib.batch import import_manifest
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p=root/'sheet.png';im=Image.new('RGBA',(90,90));draw=ImageDraw.Draw(im)
   draw.rectangle((4,4,22,22),fill=(255,0,0,255));draw.rectangle((34,4,52,22),fill=(0,0,255,255));draw.line((22,12,34,12),fill=(255,255,255,12),width=1);im.putpixel((3,10),(255,0,0,4));im.save(p)
   out=root/'out';split(p,out);report=json.loads((out/'review.json').read_text());self.assertEqual(report['status'],'ambiguous');self.assertIn('multithreshold_separation_review',report['issues']['1']);self.assertIn('multithreshold_separation_review',report['issues']['2'])
   a=Image.open(out/'001.png').convert('RGBA');self.assertIn(4,list(a.getchannel('A').getdata()))
   manifest=root/'manifest.json';manifest.write_text(json.dumps({'set':{'source':'generated','collection':'test','style':'test'},'items':[{'file':'001.png','name':'a','tags':['a']}]}))
   with self.assertRaises(ValueError):import_manifest(root/'lib',out,manifest)
   from assetlib.catalog import import_asset
   with self.assertRaises(ValueError):import_asset(root/'lib',out/'001.png',{})
   from assetlib.adaptive import confirm_review
   confirm_review(out,['001.png'],'owner')
   self.assertEqual(import_manifest(root/'lib',out,manifest)[0]['status'],'imported')
 def test_small_fragment_flagged(self):
  import json
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sheet.png';im=Image.new('RGBA',(90,90));im.putpixel((2,2),(255,0,0,255));im.save(p);out=Path(d)/'out';split(p,out);r=json.loads((out/'review.json').read_text());self.assertIn('small_fragment',r['issues']['1']);self.assertIn('empty',r['issues']['2'])
 def test_strong_merge_flag_and_manual_guard(self):
  import json
  from assetlib.adaptive import confirm_review
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sheet.png';im=Image.new('RGBA',(90,90));ImageDraw.Draw(im).rectangle((5,5,55,25),fill=(255,0,0,255));im.save(p);out=Path(d)/'out';split(p,out);r=json.loads((out/'review.json').read_text());self.assertTrue(any('strong_component_possible_merge' in flags for flags in r['issues'].values()))
   with self.assertRaises(ValueError):confirm_review(out,['001.png'],'owner')
 def test_hash_tamper_blocks_import(self):
  import json
  from assetlib.batch import import_manifest
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p=root/'sheet.png';im=Image.new('RGBA',(90,90));draw=ImageDraw.Draw(im)
   for j in range(9):
    x=j%3*30+3;y=j//3*30+3;draw.rectangle((x,y,x+12,y+12),fill='red')
   im.save(p);out=root/'out';split(p,out);(out/'001.png').write_bytes(b'tampered')
   m=root/'manifest.json';m.write_text(json.dumps({'set':{'source':'generated','collection':'test','style':'test'},'items':[{'file':'001.png','name':'a','tags':['a']}]}))
   with self.assertRaises(ValueError):import_manifest(root/'lib',out,m)
