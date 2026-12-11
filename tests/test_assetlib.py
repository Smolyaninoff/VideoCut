import json,tempfile,unittest
from pathlib import Path
try:
 import numpy as np
 from PIL import Image,ImageDraw
 from assetlib.catalog import import_asset,approve,preview
 from assetlib.search import list_assets,search,cohesive
except ImportError as e:raise unittest.SkipTest('optional asset dependencies unavailable') from e
class FakeBackend:
 def images(self,imgs):
  out=np.zeros((len(imgs),512),dtype=np.float32);out[:,0]=1;return out
 def texts(self,texts):
  out=np.zeros((len(texts),512),dtype=np.float32);out[:,0]=1;return out
class Tests(unittest.TestCase):
 def test_gating_and_dedup(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'lib';f=Path(d)/"кириллица ' a.png";Image.new('RGBA',(512,512),(255,0,0,255)).save(f);meta={'topics':['space'],'style':'book','collection':'one'}
   x=import_asset(root,f,meta);self.assertEqual(x['status'],'imported');self.assertEqual(import_asset(root,f,meta)['status'],'exact_duplicate');self.assertEqual(list_assets(root),[])
   with self.assertRaises(ValueError):approve(root,x['sha'],license_name='',license_url='u',source='s',reviewer='r')
   approve(root,x['sha'],license_name='CC0',license_url='evidence',source='own',reviewer='owner');self.assertEqual(len(list_assets(root)),1)
   result=search(root,['a red object'],backend=FakeBackend(),cache=Path(d)/'cache');self.assertEqual(result['a red object'][0]['sha'],x['sha']);self.assertEqual(len(cohesive(result)),1)
   class NoCompute(FakeBackend):
    def images(self,imgs): raise AssertionError('embedding unexpectedly recomputed')
    def texts(self,texts): raise AssertionError('text unexpectedly recomputed')
   from unittest.mock import patch
   with patch('assetlib.search.preview',side_effect=AssertionError('cached image was decoded')):
    self.assertEqual(search(root,['a red object'],backend=NoCompute(),cache=Path(d)/'cache'),result)
 def test_unsafe_svg_and_corrupt(self):
  with self.assertRaises(ValueError):preview(b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>','.svg')
  with self.assertRaises(ValueError):preview(b'<svg xmlns="http://www.w3.org/2000/svg"><image href="https://evil"/></svg>','.svg')
  with self.assertRaises(OSError):preview(b'broken','.png')
 def test_near_duplicate(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'lib'; a=Path(d)/'a.png';b=Path(d)/'b.png';Image.new('RGB',(16,16),(100,0,0)).save(a);Image.new('RGB',(16,16),(101,0,0)).save(b)
   import_asset(root,a,{});self.assertEqual(import_asset(root,b,{})['status'],'near_duplicate')

class FormatTests(unittest.TestCase):
 def test_gif_webp_and_svg(self):
  import io
  frames=[Image.new('RGBA',(10,10),(255,0,0,255)),Image.new('RGBA',(10,10),(0,0,255,255))]
  buf=io.BytesIO();frames[0].save(buf,format='GIF',save_all=True,append_images=frames[1:],duration=100,loop=0)
  _,fmt,n,_=preview(buf.getvalue(),'.gif');self.assertEqual((fmt,n),('GIF',2))
  buf=io.BytesIO();frames[0].save(buf,format='WEBP');self.assertEqual(preview(buf.getvalue(),'.webp')[1],'WEBP')
  buf=io.BytesIO();frames[0].convert('RGB').save(buf,format='JPEG');self.assertEqual(preview(buf.getvalue(),'.jpg')[1],'JPEG')
  try: import resvg_py
  except ImportError: return
  _,fmt,_,_=preview(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="red"/></svg>','.svg');self.assertEqual(fmt,'SVG')
 def test_split_alpha_components(self):
  try: from assetlib.split import split_sheet
  except ImportError: self.skipTest('opencv absent')
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sheet.png';im=Image.new('RGBA',(40,20),(0,0,0,0));draw=ImageDraw.Draw(im);draw.rectangle((1,1,7,7),fill='red');draw.rectangle((25,2,31,8),fill='blue');im.save(p)
   output=Path(d)/'proposals';r=split_sheet(p,output);self.assertEqual(r['components'],2);self.assertTrue(json.loads((output/'review.json').read_text())['status']=='unreviewed')
