"""Encode fixed search-query prompts and existing image embeddings, without labels."""
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from experiments.clip_ranking import Backend,REVISION,cache_vectors,image_info
from experiments.c12b_rank import POS,NEG
from experiments.c12d_prepare import TOPICS

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('storage/assets/c12d_holdout'));p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if not a.output.resolve().is_relative_to(Path('storage').resolve()) or a.output.exists(): p.error('new output inside storage required')
 r=json.loads((a.root/'ranked.json').read_text()); cache=Path('storage/assets/c12a/results/cache'); model=Backend('storage/models/clip-vit-b32'); texts=[q for _,q in TOPICS]+POS+NEG
 tv=cache_vectors(cache,['text|'+REVISION+'|'+s for s in texts],lambda idx:model.texts([texts[i] for i in idx])); xs=[]; items=[]
 for topic in r['topics']:
  for item in topic['candidates']:
   im,info=image_info(Path(item['image']))
   if info['sha256']!=item['sha256']: raise ValueError('image changed')
   k='image|'+REVISION+'|white|pillow-10.4.0|'+item['sha256']; v=cache_vectors(cache,[k],lambda idx:model.images([im]))[0]
   semantic=float(v@tv[topic['topic']-1]); style=float(np.mean(tv[12:19]@v)-np.mean(tv[19:]@v))
   xs.append(np.concatenate([v,[semantic,style]])); items.append({'topic':topic['topic'],'uid':item['uid'],'sha256':item['sha256'],'semantic':semantic,'style':style,'colorfulness':float(np.mean(np.max(np.asarray(im.resize((32,32)),dtype=np.int16),axis=2)-np.min(np.asarray(im.resize((32,32)),dtype=np.int16),axis=2))/255)})
 a.output.mkdir(parents=True);np.save(a.output/'features.npy',np.asarray(xs,dtype=np.float32),allow_pickle=False);(a.output/'items.json').write_text(json.dumps({'clip_revision':REVISION,'prompts':[q for _,q in TOPICS],'items':items},ensure_ascii=False,indent=2));print('encoded',len(items))
if __name__=='__main__':main()
