import json,tempfile,unittest
from pathlib import Path
try:
 from PIL import Image,ImageDraw
 from assetlib.catalog import import_asset,open_catalog,inspect_file,approve_batch
 from assetlib.batch import review_batch,prepare_sheets
 from assetlib.search import search
except ImportError as e:raise unittest.SkipTest('optional dependencies') from e
class Tests(unittest.TestCase):
 def test_sizes_and_review(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'lib';p=Path(d)/'f.png';Image.new('RGBA',(300,400),'red').save(p);r=import_asset(root,p,{});db=open_catalog(root);row=db.execute('select * from assets').fetchone()
   self.assertTrue(inspect_file(root,row,purpose='object')['production_suitable']);self.assertFalse(inspect_file(root,row,purpose='large')['production_suitable']);self.assertFalse(inspect_file(root,row,purpose='object',slot=(600,800),max_upscale=1.5)['production_suitable']);self.assertFalse(inspect_file(root,row,purpose='frame',export=(720,720))['production_suitable']);db.close()
   review_batch(root,[r['sha']],'owner');db=open_catalog(root);row=db.execute('select * from assets').fetchone();self.assertEqual(row['state'],'candidate');self.assertEqual(json.loads(row['metadata'])['visual_review']['status'],'accepted');db.close()
   approve_batch(root,[r['sha']],license_name='owner verified',license_url='proof',source='self',reviewer='owner',purpose='object')
 def test_hybrid_russian_english(self):
  import numpy as np
  class Backend:
   def images(self,imgs):
    a=np.zeros((len(imgs),512),dtype='float32');a[:,0]=1;return a
   def texts(self,txt):
    a=np.zeros((len(txt),512),dtype='float32');a[:,0]=1;return a
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);im=Image.new('RGBA',(512,512),'white');ImageDraw.Draw(im).rectangle((1,1,100,100),fill='red');p=d/'a.png';im.save(p)
   x=import_asset(d/'lib',p,{'name':'Снегирь','objects':['bullfinch'],'topics':['зима'],'collection':'winter_watercolor','asset_type':'object'})
   for q in ('Снегирь','bullfinch'):
    r=search(d/'lib',[q],include_candidates=True,backend=Backend(),cache=d/'cache',hybrid=True,topic='зима',asset_type='object',collection='winter_watercolor');self.assertEqual(r[q][0]['object_match'],1);self.assertEqual(r[q][0]['type_match'],1)
 def test_multiple_sheets(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);sheets=[];manifests=[]
   for i in range(2):
    p=d/f'{i}.png';im=Image.new('RGBA',(90,90));draw=ImageDraw.Draw(im)
    for cell in range(9):
     x=cell%3*30+3;y=cell//3*30+3;draw.rectangle((x,y,x+12,y+12),fill=('red','blue')[i])
    im.save(p);sheets.append(p)
    m=d/f'{i}.json';m.write_text(json.dumps({'set':{'source':'ChatGPT','collection':f'set{i}','style':'watercolor'},'items':[{'file':f'{j:03}.png','name':'object','tags':['x']} for j in range(1,10)]}));manifests.append(m)
   r=prepare_sheets(d/'library',sheets,manifests,d/'output');self.assertEqual(len(r),2);self.assertTrue((d/'output/002_contact.png').exists())
