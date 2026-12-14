"""Import reviewed generated sets from explicit manifest, without assigning rights."""
import json
import hashlib
from pathlib import Path
from PIL import Image,ImageDraw
from assetlib.catalog import import_asset,open_catalog

def import_manifest(root,directory,manifest,*,detect_near=True):
 directory=Path(directory).resolve();data=json.loads(Path(manifest).read_text());common=data.get('set',{});items=data['items'];results=[]
 review_path=directory/'review.json'
 if review_path.exists():
  report=json.loads(review_path.read_text())
  if report.get('status') not in ('ready_for_review','ambiguous'):raise ValueError('segmentation not cleared: manual review required')
  expected={x['file']:x for x in report.get('proposals',[])}
  for item in items:
   file=directory/item['file'];record=expected.get(item['file'],{})
   if record.get('issues'):raise ValueError('ambiguous segmentation: manual review required')
   if file.name!=item['file'] or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()!=record.get('sha256'):raise ValueError('segmentation result missing or modified')
 if not isinstance(items,list) or not items:raise ValueError('manifest items required')
 for field in ('source','collection','style'):
  if not isinstance(common.get(field),str) or not common[field].strip():raise ValueError('set source, collection and style required')
 if common['collection'].strip().lower() in ('pixabay','clipart','clipart.free','openverse','openclipart','wikimedia'):raise ValueError('provider is not an artistic collection')
 names=set()
 for item in items:
  name=item['file'];relative=Path(name)
  if relative.name!=name or relative.suffix.lower()!='.png' or name in names:raise ValueError('each item must name a unique PNG file')
  names.add(name);path=(directory/relative).resolve()
  if not path.is_relative_to(directory) or not path.is_file():raise ValueError('file missing or outside input directory')
  name=item.get('name') or item.get('name_ru') or item.get('name_en');tags=item.get('tags',[])
  if not isinstance(name,str) or not name.strip() or not isinstance(tags,list) or not all(isinstance(x,str) for x in tags):raise ValueError('name and tags invalid')
 # Validate complete manifest before mutation.
 for item in items:
  meta={**common,'name':item.get('name') or item.get('name_ru') or item.get('name_en'),'asset_type':item.get('type','illustration'),'objects':item.get('tags',[]),'topics':item.get('topics',[]),'provenance_type':common.get('provenance_type','unspecified')}
  for field in ('asset_type','alphabet','letter','letter_case','initial_letter','contained_letters','educational_tags','name_ru','name_en'):
   if field in item:meta[field]=item[field]
   elif field in common:meta[field]=common[field]
  result=import_asset(root,directory/item['file'],meta,detect_near=detect_near);results.append({'file':item['file'],**result})
 return results

def contact_sheet(root,results,output):
 output=Path(output)
 if output.exists():raise FileExistsError('choose a new contact sheet')
 rows=[r for r in results if r['status'] in ('imported','exact_duplicate')];db=open_catalog(root)
 try:
  sheet=Image.new('RGB',(800,max(1,(len(rows)+3)//4)*200),'white');draw=ImageDraw.Draw(sheet)
  for i,r in enumerate(rows):
   row=db.execute('SELECT filename FROM assets WHERE sha=?',(r['sha'],)).fetchone()
   with Image.open(Path(root)/'blobs'/row['filename']) as im:
    im=im.convert('RGBA');im.thumbnail((180,150));x=(i%4)*200;y=(i//4)*200;sheet.paste(im,(x,y),im);draw.text((x,y+155),r['sha'][:12],fill='black')
  output.parent.mkdir(parents=True,exist_ok=True);sheet.save(output)
 finally:db.close()

def review_batch(root,shas,reviewer):
 if not shas or len(set(shas))!=len(shas) or not reviewer.strip():raise ValueError('unique assets and reviewer required')
 db=open_catalog(root)
 try:
  updates=[]
  for sha in shas:
   row=db.execute('SELECT metadata FROM assets WHERE sha=?',(sha,)).fetchone()
   if row is None:raise KeyError('unknown asset')
   meta=json.loads(row['metadata']);meta['visual_review']={'status':'accepted','reviewer':reviewer};updates.append((json.dumps(meta,ensure_ascii=False),sha))
  with db:db.executemany('UPDATE assets SET metadata=? WHERE sha=?',updates)
 finally:db.close()

def prepare_sheets(root,sheets,manifests,output):
 from assetlib.adaptive import split
 output=Path(output)
 if output.exists():raise FileExistsError('output already exists')
 if not sheets or len(sheets)!=len(manifests):raise ValueError('each sheet needs one manifest')
 # Fail before splitting if source/manifest is absent.
 for s,m in zip(sheets,manifests):
  if not Path(s).is_file() or not Path(m).is_file():raise ValueError('missing sheet or manifest')
 output.mkdir(parents=True);result=[]
 for i,(sheet,manifest) in enumerate(zip(sheets,manifests),1):
  target=output/f'{i:03d}';split(sheet,target,n=3);entries=import_manifest(root,target,manifest);contact_sheet(root,entries,output/f'{i:03d}_contact.png');result.append(entries)
 (output/'import_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));return result
