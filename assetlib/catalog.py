"""Local provenance catalog; imports copy bytes and never modify source files."""
import hashlib,io,json,sqlite3,math,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps

MAX_BYTES=32*1024*1024
SVG_TAGS={'svg','g','path','rect','circle','ellipse','line','polyline','polygon','defs','linearGradient','radialGradient','stop','clipPath'}
SVG_ATTRS={'viewBox','width','height','x','y','x1','y1','x2','y2','cx','cy','r','rx','ry','d','points','fill','stroke','stroke-width','opacity','fill-opacity','stroke-opacity','transform','offset','stop-color','stop-opacity','fill-rule','stroke-linecap','stroke-linejoin','xmlns','version'}

def open_catalog(root):
 root=Path(root);root.mkdir(parents=True,exist_ok=True);(root/'blobs').mkdir(exist_ok=True)
 db=sqlite3.connect(root/'catalog.sqlite3');db.row_factory=sqlite3.Row
 db.execute('CREATE TABLE IF NOT EXISTS assets (sha TEXT PRIMARY KEY, filename TEXT NOT NULL, format TEXT NOT NULL, animated INTEGER NOT NULL, frames INTEGER NOT NULL, metadata TEXT NOT NULL, state TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL)');db.commit();return db

def preview(data,suffix):
 if len(data)>MAX_BYTES: raise ValueError('file exceeds size limit')
 if suffix.lower()=='.svg':
  data=data.lstrip()
  if data.startswith(b'<?xml'):
   end=data.find(b'?>')
   if end<0: raise ValueError('invalid SVG declaration')
   data=data[end+2:]
  if b'<!' in data or b'<?' in data: raise ValueError('SVG declarations are not supported')
  tree=ET.fromstring(data)
  for el in tree.iter():
   if el.tag.split('}')[-1] not in SVG_TAGS: raise ValueError('unsafe SVG element')
   for k,v in el.attrib.items():
    if k.split('}')[-1] not in SVG_ATTRS or 'url(' in v.lower() or any(x in v.lower() for x in ('http:','https:','file:','data:','javascript:')): raise ValueError('unsafe SVG attribute')
  import resvg_py
  data=resvg_py.svg_to_bytes(svg_string=data.decode('utf-8'),width=512,height=512,skip_system_fonts=True)
 with Image.open(io.BytesIO(data)) as im:
  fmt=im.format; n=getattr(im,'n_frames',1); w,h=im.size
  if w*h>25_000_000 or n>150: raise ValueError('image exceeds resource limits')
  if suffix.lower()!='.svg' and fmt not in ('PNG','WEBP','GIF','JPEG'): raise ValueError('unsupported image format')
  total=0
  if n>1:
   for i in range(n): im.seek(i);im.load();total+=im.info.get('duration',0)
   if total>10000 or max(w,h)>512: raise ValueError('animation exceeds renderer limits')
  im.seek(0); im.load(); rgba=ImageOps.exif_transpose(im).convert('RGBA'); bg=Image.new('RGBA',rgba.size,'white');return Image.alpha_composite(bg,rgba).convert('RGB'), ('SVG' if suffix.lower()=='.svg' else fmt),n,(w,h)

def fingerprint(im):
 a=np.asarray(im.resize((32,32)).convert('RGB'),dtype=np.int16);g=np.asarray(im.convert('L').resize((9,8)));h=sum(int(v)<<i for i,v in enumerate((g[:,1:]>g[:,:-1]).flat));return a,h

def import_asset(root,path,metadata,*,detect_near=True):
 root=Path(root);path=Path(path);metadata=dict(metadata)
 from assetlib.education import validate_metadata
 validate_metadata(metadata)
 collection=metadata.get('collection')
 if isinstance(collection,str) and collection.strip().lower() in ('pixabay','clipart','clipart.free','openverse','openclipart','wikimedia'):
  metadata['provider_category']=collection;metadata['collection']='unknown'
 if path.stat().st_size>MAX_BYTES:raise ValueError('file exceeds size limit')
 data=path.read_bytes();sha=hashlib.sha256(data).hexdigest()
 review=path.parent/'review.json'
 if review.exists():
  report=json.loads(review.read_text());items={x['file']:x for x in report.get('proposals',[])};entry=items.get(path.name,{})
  if report.get('status') not in ('ready_for_review','ambiguous') or entry.get('issues') or entry.get('sha256')!=sha:raise ValueError('segmentation not cleared: manual review required')
 im,fmt,n,(w,h)=preview(data,path.suffix)
 db=open_catalog(root)
 try:
  row=db.execute('SELECT sha FROM assets WHERE sha=?',(sha,)).fetchone()
  if row:
   existing=db.execute('SELECT metadata FROM assets WHERE sha=?',(sha,)).fetchone(); meta=json.loads(existing['metadata']); contexts=meta.setdefault('additional_contexts',[])
   if metadata and metadata not in contexts: contexts.append(metadata);db.execute('UPDATE assets SET metadata=? WHERE sha=?',(json.dumps(meta,ensure_ascii=False),sha));db.commit()
   return {'status':'exact_duplicate','sha':sha}
  pixels,hsh=fingerprint(im)
  for row in (db.execute('SELECT sha,filename FROM assets') if detect_near else []):
   other=root/'blobs'/row['filename']; oi,*_=preview(other.read_bytes(),other.suffix);op,oh=fingerprint(oi)
   if (hsh^oh).bit_count()<=4 and np.mean(np.abs(pixels-op))<4: return {'status':'near_duplicate','sha':sha,'duplicate_of':row['sha']}
  ext='.svg' if fmt=='SVG' else '.'+fmt.lower();name=sha+ext;dest=root/'blobs'/name
  if not dest.exists(): dest.write_bytes(data)
  db.execute('INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?)',(sha,name,fmt,int(n>1),n,json.dumps(metadata,ensure_ascii=False),'candidate',w,h));db.commit()
  return {'status':'imported','sha':sha}
 finally:db.close()

def approve(root,sha,*,license_name,license_url,source,reviewer):
 return approve_batch(root,[sha],license_name=license_name,license_url=license_url,source=source,reviewer=reviewer)

def inspect_file(root,row,min_dimension=512,*,purpose=None,slot=None,export=None,max_upscale=1.0):
 """Inspect bytes, not provider metadata; SVG is vector and has no intrinsic pixel resolution."""
 if purpose is not None:
  limits={'decor':128,'object':256,'character':256,'large':512,'frame':0}
  if purpose not in limits:raise ValueError('unknown purpose')
  min_dimension=limits[purpose]
  if purpose=='frame' and export is None:raise ValueError('frame requires export resolution')
 if not math.isfinite(max_upscale) or max_upscale<1:raise ValueError('max_upscale must be finite and at least one')
 metadata=json.loads(row['metadata']);is_preview=metadata.get('round') in ('c12b','c12d_holdout')
 path=Path(root)/'blobs'/row['filename'];data=path.read_bytes()
 if hashlib.sha256(data).hexdigest()!=row['sha']:raise ValueError('catalog file integrity mismatch')
 if row['format']=='SVG':return {'width':None,'height':None,'transparent_fraction':None,'resolution_status':'vector_scalable','production_suitable':True}
 with Image.open(io.BytesIO(data)) as im:
  im.seek(0);im.load();rgba=ImageOps.exif_transpose(im).convert('RGBA');hist=rgba.getchannel('A').histogram();total=rgba.width*rgba.height
  fraction=sum(hist[:255])/total;visible=sum(hist[1:])/total
  target=export if purpose=='frame' else slot
  if target is not None and (len(target)!=2 or min(target)<=0):raise ValueError('invalid slot or export size')
  needed=((max if purpose=='frame' else min)(target[0]/rgba.width,target[1]/rgba.height)) if target else None
  scale_ok=needed is None or needed<=max_upscale
  ok=min(rgba.size)>=min_dimension and visible>0 and scale_ok and not is_preview
  return {'width':rgba.width,'height':rgba.height,'transparent_fraction':fraction,'visible_fraction':visible,'source_is_preview':is_preview,'purpose':purpose,'required_min_dimension':min_dimension,'slot':slot,'export':export,'required_upscale':needed,'max_upscale':max_upscale,'resolution_status':'sufficient' if ok else 'too_small_or_upscale','production_suitable':ok}

def approve_batch(root,shas,*,license_name,license_url,source,reviewer,min_dimension=512,purpose=None,slot=None,export=None,max_upscale=1.0):
 if purpose is None and min_dimension < 512:raise ValueError('minimum dimension cannot be below 512 without purpose')
 if not shas or len(set(shas))!=len(shas):raise ValueError('unique asset identifiers required')
 if not all(isinstance(s,str) and s.strip() for s in (license_name,license_url,source,reviewer)):raise ValueError('rights evidence and reviewer required')
 db=open_catalog(root)
 try:
  updates=[]
  for sha in shas:
   row=db.execute('SELECT * FROM assets WHERE sha=?',(sha,)).fetchone()
   if not row:raise KeyError('unknown asset')
   quality=inspect_file(root,row,min_dimension,purpose=purpose,slot=slot,export=export,max_upscale=max_upscale)
   if not quality['production_suitable']:raise ValueError('asset resolution not confirmed sufficient; approval refused')
   meta=json.loads(row['metadata']);meta['rights']={'license':license_name,'evidence':license_url,'source':source,'reviewer':reviewer};meta['quality_at_approval']=quality;updates.append((json.dumps(meta,ensure_ascii=False),sha))
  with db:db.executemany("UPDATE assets SET metadata=?,state='approved' WHERE sha=?",updates)
 finally:db.close()
