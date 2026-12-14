import json,tempfile,unittest
from pathlib import Path
try:
 import numpy as np
 from PIL import Image,ImageDraw
 from assetlib.catalog import import_asset,open_catalog
 from assetlib.education import letter_assets,object_matches,fallback,update_metadata,validate_letter
 from assetlib.search import search
 from assetlib.batch import import_manifest
except ImportError as e:raise unittest.SkipTest('optional dependencies unavailable') from e
class Backend:
 def images(self,imgs):
  x=np.zeros((len(imgs),512),dtype='float32');x[:,0]=1;return x
 def texts(self,txt):
  x=np.zeros((len(txt),512),dtype='float32');x[:,0]=1;return x
class Tests(unittest.TestCase):
 def test_exact_unicode_and_yo(self):
  from assetlib.education import ALPHABETS
  self.assertEqual(len(ALPHABETS['cyrillic']),33)
  for ch in ALPHABETS['cyrillic']:self.assertEqual(validate_letter(ch.lower(),'cyrillic'),ch)
  self.assertEqual(validate_letter('е','cyrillic'),'Е');self.assertEqual(validate_letter('ё','cyrillic'),'Ё');self.assertNotEqual(validate_letter('е','cyrillic'),validate_letter('E','latin'))
  with self.assertRaises(ValueError):validate_letter('P','cyrillic')
  with self.assertRaises(ValueError):validate_letter('П','latin')
  self.assertEqual(validate_letter('е\u0308','cyrillic'),'Ё')
  from assetlib.education import validate_metadata
  with self.assertRaises(ValueError):validate_metadata({'letter':'P','alphabet':'cyrillic'})
  with self.assertRaises(ValueError):validate_metadata({'initial_letter':'П'})
 def test_composed_lesson_description(self):
  from assetlib.education import explicit_lesson_letter
  self.assertEqual(explicit_lesson_letter('Изучаем букву П и рисуем пингвина.'),{'alphabet':'cyrillic','letter':'П'})
  self.assertEqual(explicit_lesson_letter('Буква Ё, украшаем ёлку.'),{'alphabet':'cyrillic','letter':'Ё'})
  self.assertEqual(explicit_lesson_letter('Изучаем букву P и рисуем пингвина.'),{'alphabet':'latin','letter':'P'})
  self.assertIsNone(explicit_lesson_letter('Изучаем букву Е и букву Ё.'))
  self.assertIsNone(explicit_lesson_letter('Рисуем пингвина.'))
  self.assertIsNone(explicit_lesson_letter('Сегодня не изучаем букву П.'))
 def test_inside_letters(self):
  for x in 'ЪЬЫ':self.assertTrue(object_matches({'alphabet':'cyrillic','contained_letters':[x]},x,'cyrillic'))
  self.assertFalse(object_matches({'alphabet':'cyrillic','initial_letter':'Е'},'Ё','cyrillic'))
 def test_import_metadata_and_search(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'lib';d=Path(d);im=Image.new('RGBA',(40,40),'white');ImageDraw.Draw(im).rectangle((1,1,10,10),fill='red');p=d/'a.png';im.save(p)
   meta={'asset_type':'letter','alphabet':'cyrillic','letter':'П','letter_case':'upper'};result=import_asset(root,p,meta);sha=result['sha']
   self.assertEqual(len(letter_assets(root,'п',include_candidates=True)),1);self.assertEqual(letter_assets(root,'П'),[]);self.assertEqual(letter_assets(root,'П',letter_case='lower',include_candidates=True),[])
   self.assertEqual(letter_assets(root,'P','latin',include_candidates=True),[])
   self.assertEqual(search(root,['animal'],include_candidates=True,backend=Backend(),cache=d/'cache')['animal'],[])
   self.assertEqual(fallback('П',font_path=d/'missing')['available'],False)
   from assetlib.education import render_fallback
   with self.assertRaises(FileNotFoundError):render_fallback('П',d/'missing')
   db=open_catalog(root);self.assertEqual(db.execute('select count(*) from assets').fetchone()[0],1);db.close()
 def test_duplicate_context_tags_and_composed_description(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);root=d/'lib';im=Image.new('RGBA',(30,30),'white');ImageDraw.Draw(im).rectangle((4,4,14,14),fill='black');p=d/'x.png';im.save(p)
   first=import_asset(root,p,{'name_ru':'пингвин','objects':['penguin'],'topics':['животные']});second=import_asset(root,p,{'asset_type':'object','alphabet':'cyrillic','initial_letter':'П','name_en':'penguin','educational_tags':['буква П']});self.assertEqual(second['status'],'exact_duplicate')
   q=search(root,['penguin'],include_candidates=True,backend=Backend(),cache=d/'cache',hybrid=True,letter='П',topic='животные');self.assertEqual(len(q['penguin']),1)
   class NoCompute(Backend):
    def images(self,imgs):raise AssertionError('image encoding repeated')
    def texts(self,txt):raise AssertionError('text encoding repeated')
   self.assertEqual(search(root,['penguin'],include_candidates=True,backend=Backend(),cache=d/'cache',letter='P',alphabet='latin')['penguin'],[])
   update_metadata(root,first['sha'],{'objects':['bird','penguin']});update_metadata(root,first['sha'],{'educational_tags':['новый тег']},context_index=1)
   self.assertEqual(len(search(root,['penguin'],include_candidates=True,backend=NoCompute(),cache=d/'cache',hybrid=True,letter='П',topic='животные')['penguin']),1)
   db=open_catalog(root);row=db.execute('select metadata from assets').fetchone();self.assertEqual(db.execute('select count(*) from assets').fetchone()[0],1);db.close();meta=json.loads(row[0]);self.assertEqual(meta['objects'],['bird','penguin']);self.assertEqual(meta['additional_contexts'][0]['educational_tags'],['новый тег'])
 def test_manifest_individual_fields(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);Image.new('RGBA',(20,20),'red').save(d/'a.png');m=d/'m.json';m.write_text(json.dumps({'set':{'source':'owner','collection':'letters','style':'drawn','alphabet':'cyrillic'},'items':[{'file':'a.png','name':'буква Ё','tags':['ё'],'asset_type':'letter','letter':'Ё','letter_case':'upper','name_ru':'Ё'}]}));r=import_manifest(d/'lib',d,m);self.assertEqual(len(letter_assets(d/'lib','Ё',include_candidates=True)),1);self.assertEqual(letter_assets(d/'lib','Е',include_candidates=True),[])

class BothCasesTests(unittest.TestCase):
 def test_both_is_found_for_either_case_without_changing_old_semantics(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.png';Image.new('RGBA',(30,30),'red').save(p);root=Path(d)/'lib'
   import_asset(root,p,{'asset_type':'letter','alphabet':'cyrillic','letter':'Ё','letter_case':'both'})
   self.assertEqual(len(letter_assets(root,'Ё',letter_case='upper',include_candidates=True)),1)
   self.assertEqual(len(letter_assets(root,'Ё',letter_case='lower',include_candidates=True)),1)
   self.assertEqual(letter_assets(root,'Е',letter_case='lower',include_candidates=True),[])

class NearVersionTests(unittest.TestCase):
 def test_explicit_version_preserves_similar_but_deduplicates_exact(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);a=d/'a.png';b=d/'b.png';Image.new('RGB',(16,16),(100,0,0)).save(a);Image.new('RGB',(16,16),(101,0,0)).save(b);root=d/'lib'
   import_asset(root,a,{});self.assertEqual(import_asset(root,b,{},detect_near=False)['status'],'imported');self.assertEqual(import_asset(root,b,{},detect_near=False)['status'],'exact_duplicate')
