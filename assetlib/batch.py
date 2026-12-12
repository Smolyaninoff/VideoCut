"""Import reviewed generated sets from explicit manifest, without assigning rights."""
import json
from pathlib import Path
from PIL import Image,ImageDraw
from assetlib.catalog import import_asset,open_catalog

def import_manifest(root,directory,manifest):
 directory=Path(directory).resolve();data=json.loads(Path(manifest).read_text());common=data.get('set',{});items=data['items'];results=[]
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
  if not isinstance(item.get('name'),str) or not item['name'].strip() or not isinstance(item.get('tags'),list) or not all(isinstance(x,str) for x in item['tags']):raise ValueError('name and tags required')
 # Validate complete manifest before mutation.
 for item in items:
  meta={**common,'name':item['name'],'asset_type':item.get('type','illustration'),'objects':item['tags'],'topics':item.get('topics',[]),'provenance_type':common.get('provenance_type','unspecified')}
  result=import_asset(root,directory/item['file'],meta);results.append({'file':item['file'],**result})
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
