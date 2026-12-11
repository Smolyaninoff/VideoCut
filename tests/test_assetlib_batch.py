import json,tempfile,unittest
from pathlib import Path
try:
 from PIL import Image,ImageDraw
 from assetlib.split import split_sheet
 from assetlib.batch import import_manifest,contact_sheet
 from assetlib.catalog import open_catalog,approve_batch,inspect_file
 from assetlib.search import search
except ImportError as e:raise unittest.SkipTest('optional asset dependencies') from e

class Tests(unittest.TestCase):
 def test_grid_padding(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'sheet.png';im=Image.new('RGBA',(90,90),(0,0,0,0));ImageDraw.Draw(im).rectangle((31,31,34,34),fill='red');im.save(p)
   output=Path(d)/'parts';result=split_sheet(p,output,mode='3x3',padding=2);self.assertEqual(result['components'],1)
   with Image.open(output/'005.png') as crop:self.assertEqual(crop.size,(8,8))
   output2=Path(d)/'parts4';self.assertGreaterEqual(split_sheet(p,output2,mode='4x4')['components'],1)
 def test_batch_and_rights(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);src=d/'src';src.mkdir();root=d/'lib'
   image=Image.new('RGBA',(512,512),(255,0,0,0));image.putpixel((10,10),(255,0,0,255));image.save(src/'a.png');Image.new('RGBA',(30,30),(0,0,255,255)).save(src/'b.png')
   manifest=d/'set.json';manifest.write_text(json.dumps({'set':{'source':'ChatGPT','collection':'winter set','style':'watercolor','provenance_type':'generated'},'items':[{'file':'a.png','name':'bird','tags':['bird']},{'file':'b.png','name':'moon','tags':['moon']}]}))
   results=import_manifest(root,src,manifest);self.assertEqual(len(results),2);contact_sheet(root,results,d/'review.png');self.assertTrue((d/'review.png').exists())
   db=open_catalog(root);row=db.execute('SELECT * FROM assets WHERE sha=?',(results[0]['sha'],)).fetchone();quality=inspect_file(root,row);meta=json.loads(row['metadata']);self.assertEqual(meta['source'],'ChatGPT');self.assertEqual(meta['collection'],'winter set');self.assertEqual(meta['objects'],['bird']);self.assertNotIn('license',meta);self.assertGreater(quality['transparent_fraction'],.99);db.close()
   with self.assertRaises(ValueError):approve_batch(root,[r['sha'] for r in results],license_name='owned',license_url='proof',source='ChatGPT',reviewer='owner')
   db=open_catalog(root);self.assertEqual(db.execute("SELECT count(*) FROM assets WHERE state='approved'").fetchone()[0],0);db.close()
   approve_batch(root,[results[0]['sha']],license_name='owned',license_url='proof',source='ChatGPT',reviewer='owner')
 def test_threshold_empty(self):
  class Backend:
   def images(self,ims):
    import numpy as np
    a=np.zeros((len(ims),512),dtype='float32');a[:,0]=1;return a
   def texts(self,txt):
    import numpy as np
    a=np.zeros((len(txt),512),dtype='float32');a[:,1]=1;return a
  with tempfile.TemporaryDirectory() as d:
   from assetlib.catalog import import_asset
   d=Path(d);p=d/'x.png';Image.new('RGBA',(512,512),'red').save(p);import_asset(d/'lib',p,{})
   result=search(d/'lib',['unrelated'],include_candidates=True,min_score=.5,backend=Backend(),cache=d/'cache');self.assertEqual(result['unrelated'],[])
