"""CPU CLIP indexing and semantic retrieval for local, permission-gated assets."""
import json
import hashlib
from pathlib import Path
import numpy as np
from experiments.clip_ranking import Backend,REVISION,cache_vectors
from assetlib.catalog import open_catalog,preview

CACHE=Path('storage/assets/c12a/results/cache')

def list_assets(root,include_candidates=False):
 db=open_catalog(root)
 try:return [dict(r) for r in db.execute('SELECT * FROM assets'+('' if include_candidates else " WHERE state='approved'"))]
 finally:db.close()

def vectors(rows,root,backend,cache=CACHE):
 images=[];keys=[]
 for r in rows:
  path=Path(root)/'blobs'/r['filename'];data=path.read_bytes()
  if hashlib.sha256(data).hexdigest()!=r['sha']:raise ValueError('catalog file integrity mismatch')
  im,*_=preview(data,path.suffix);images.append(im)
  # Identical raster bytes and white compositing reuse C1.2 cache; SVG needs its own preprocessing key.
  key=('svg512|' if r['format']=='SVG' else 'image|')+REVISION+'|white|pillow-10.4.0|'+r['sha'];keys.append(key)
 return cache_vectors(cache,keys,lambda idx:backend.images([images[i] for i in idx]))

def search(root,queries,*,include_candidates=False,limit=10,backend=None,cache=CACHE):
 if not queries or any(not x.strip() for x in queries):raise ValueError('at least one nonempty query required')
 rows=list_assets(root,include_candidates)
 if not rows:return {q:[] for q in queries}
 backend=backend or Backend('storage/models/clip-vit-b32'); vec=vectors(rows,root,backend,cache)
 texts=cache_vectors(cache,['text|'+REVISION+'|'+q for q in queries],lambda idx:backend.texts([queries[i] for i in idx]))
 out={}
 for query,t in zip(queries,texts):
  scores=vec@t;out[query]=[{'sha':rows[i]['sha'],'score':float(scores[i]),'state':rows[i]['state'],'metadata':json.loads(rows[i]['metadata'])} for i in sorted(range(len(rows)),key=lambda i:(-scores[i],rows[i]['sha']))[:limit]]
 return out

def cohesive(results,limit=4):
 # Greedy per-object semantic rank, then bonus for previously selected collection/style.
 selected=[];used=set()
 for query,rows in results.items():
  def value(r):
   meta=r['metadata'];bonus=sum(.08 for field in ('collection','style') if meta.get(field) not in (None,'','unknown') and any(meta.get(field)==s['metadata'].get(field) for s in selected));return r['score']+bonus
  eligible=[r for r in rows if r['sha'] not in used]
  if eligible and len(selected)<limit:
   best=max(eligible,key=lambda r:(value(r),r['sha']));selected.append({**best,'query':query});used.add(best['sha'])
 return selected
