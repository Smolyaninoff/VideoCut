"""Export labelled frozen embeddings; never trains a classifier."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import numpy as np
from experiments.clip_ranking import REVISION

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('storage/assets/c12b')); p.add_argument('--cache',type=Path,default=Path('storage/assets/c12a/results/cache')); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    root=a.root.resolve(); out=a.output.resolve()
    if not out.is_relative_to(Path('storage').resolve()): p.error('output must be inside ignored storage')
    report=json.loads((root/'ranked.json').read_text()); db=sqlite3.connect(root/'ratings.sqlite3')
    labels={(topic,sha):decision for topic,sha,decision in db.execute('SELECT topic,sha256,decision FROM ratings')}; db.close()
    X=[]; y=[]; info=[]; missing=0
    for t in report['topics']:
        for r in t['candidates']:
            decision=labels.get((t['topic'],r['sha256']))
            if decision not in ('like','dislike'): continue
            key='image|'+REVISION+'|white|pillow-10.4.0|'+r['sha256']; path=a.cache/(hashlib.sha256(key.encode()).hexdigest()+'.npy')
            try:
                x=np.load(path,allow_pickle=False)
                if x.shape!=(512,) or not np.isfinite(x).all(): raise ValueError('bad embedding')
            except (OSError,ValueError): missing+=1; continue
            X.append(x); y.append(int(decision=='like')); info.append({'topic':t['topic'],'uid':r['uid'],'sha256':r['sha256'],'provider':r['provider']})
    out.mkdir(parents=True,exist_ok=True)
    if (out/'features.npz').exists() or (out/'manifest.json').exists():
        raise FileExistsError('output already exists; choose a new directory')
    np.savez_compressed(out/'features.npz',X=np.array(X,dtype=np.float32).reshape(-1,512),y=np.array(y,dtype=np.int8))
    (out/'manifest.json').write_text(json.dumps({'model_revision':REVISION,'n':len(y),'missing':missing,'items':info},indent=2))
    print('labelled',len(y),'missing embeddings',missing,'classifiers trained: 0')
if __name__=='__main__': main()
