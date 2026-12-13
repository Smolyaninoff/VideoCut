"""CPU CLIP indexing and semantic retrieval for local, permission-gated assets."""
import json
import hashlib
import re
from pathlib import Path
import numpy as np
from experiments.clip_ranking import Backend,REVISION,cache_vectors
from assetlib.catalog import open_catalog,preview

CACHE=Path('storage/assets/c12a/results/cache')

def list_assets(root,include_candidates=False):
 db=open_catalog(root)
 try:
  rows=[dict(r) for r in db.execute('SELECT * FROM assets'+('' if include_candidates else " WHERE state='approved'"))]
  for row in rows:
   meta=json.loads(row['metadata'])
   if meta.get('round') in ('c12b','c12d_holdout') and meta.get('collection') not in (None,'','unknown'):
    meta['original_provider_category']=meta['collection'];meta['collection']='unknown'
   row['metadata']=json.dumps(meta,ensure_ascii=False)
  return rows
 finally:db.close()

def vectors(rows,root,backend,cache=CACHE,batch_size=4):
 if batch_size<1: raise ValueError('invalid batch size')
 all_vectors=[]
 for start in range(0,len(rows),batch_size):
  batch=rows[start:start+batch_size];keys=[('svg512|' if r['format']=='SVG' else 'image|')+REVISION+'|white|pillow-10.4.0|'+r['sha'] for r in batch]
  def compute(indices):
   images=[]
   for i in indices:
    r=batch[i];path=Path(root)/'blobs'/r['filename'];data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=r['sha']:raise ValueError('catalog file integrity mismatch')
    im,*_=preview(data,path.suffix);images.append(im)
   return backend.images(images)
  # Verify bytes even for cache hits, without decoding images.
  for r in batch:
   with (Path(root)/'blobs'/r['filename']).open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=r['sha']:raise ValueError('catalog file integrity mismatch')
  all_vectors.append(cache_vectors(cache,keys,compute))
 return np.concatenate(all_vectors) if all_vectors else np.empty((0,512),dtype=np.float32)

def search(root,queries,*,include_candidates=False,limit=10,backend=None,cache=CACHE,min_score=-1,hybrid=False,topic=None,asset_type=None,collection=None,letter=None,alphabet='cyrillic'):
 if not -1<=min_score<=1:raise ValueError('min_score must be between -1 and 1')
 if not queries or any(not x.strip() for x in queries):raise ValueError('at least one nonempty query required')
 from assetlib.education import is_letter_image,object_matches,validate_letter
 if letter is not None:validate_letter(letter,alphabet)
 rows=list_assets(root,include_candidates)
 rows=[r for r in rows if not is_letter_image(json.loads(r['metadata'])) and (letter is None or object_matches(json.loads(r['metadata']),letter,alphabet))]
 if not rows:return {q:[] for q in queries}
 backend=backend or Backend('storage/models/clip-vit-b32'); vec=vectors(rows,root,backend,cache)
 texts=cache_vectors(cache,['text|'+REVISION+'|'+q for q in queries],lambda idx:backend.texts([queries[i] for i in idx]))
 out={}
 for query,t in zip(queries,texts):
  scores=vec@t;results=[]
  for i,r in enumerate(rows):
   if scores[i]<min_score:continue
   meta=json.loads(r['metadata']);contexts=[meta]+[x for x in meta.get('additional_contexts',[]) if isinstance(x,dict)]
   def tokens(v):
    if isinstance(v,list):v=' '.join(str(x) for x in v)
    return set(re.findall(r'[^\W_]+',str(v or '').casefold()))
   def match(needle,values):
    q=tokens(needle);return len(q & tokens(values))/len(q) if q else 0
   obj=max((match(query,[str(c.get('name','')),str(c.get('name_ru','')),str(c.get('name_en',''))]+list(c.get('objects',[]) or [])+list(c.get('educational_tags',[]) or [])) for c in contexts),default=0)
   theme=max((match(topic,list(c.get('topics',[]) or [])+list(c.get('educational_tags',[]) or [])) for c in contexts),default=0)
   typ=float(bool(asset_type) and any(str(c.get('asset_type','')).casefold()==asset_type.casefold() for c in contexts))
   coll=float(bool(collection) and any(str(c.get('collection','')).casefold()==collection.casefold() for c in contexts))
   score=(.55*((float(scores[i])+1)/2)+.25*obj+.1*theme+.05*typ+.05*coll) if hybrid else float(scores[i])
   results.append({'sha':r['sha'],'score':score,'semantic':float(scores[i]),'object_match':obj,'topic_match':theme,'type_match':typ,'collection_match':coll,'state':r['state'],'metadata':meta})
  out[query]=sorted(results,key=lambda x:(-x['score'],x['sha']))[:limit]
 return out

def cohesive(results,limit=4):
 # Greedy per-object semantic rank, then bonus for previously selected collection/style.
 selected=[];used=set()
 for query,rows in results.items():
  def value(r):
   meta=r['metadata'];legacy=bool(meta.get('round') in ('c12b','c12d_holdout'));bonus=sum(.08 for field in ('collection','style') if not (field=='collection' and legacy) and str(meta.get(field) or '').strip().lower() not in ('','unknown','pixabay','clipart','clipart.free','openverse','openclipart','wikimedia') and any(meta.get(field)==s['metadata'].get(field) for s in selected));return r['score']+bonus
  eligible=[r for r in rows if r['sha'] not in used]
  if eligible and len(selected)<limit:
   best=max(eligible,key=lambda r:(value(r),r['sha']));selected.append({**best,'query':query});used.add(best['sha'])
 return selected
