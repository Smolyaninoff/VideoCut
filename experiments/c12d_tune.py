"""Tune exploratory hybrid weights and threshold only on previous OOF predictions."""
import argparse, json, hashlib
from pathlib import Path
import numpy as np

def tune(report):
 rows=report['rows']; c=report['predictions']['grouped/A/clip']; l=report['predictions']['grouped/B/logistic']
 clip={x['row']:x for x in c}; logistic={x['row']:x for x in l}
 if set(clip)!=set(logistic): raise ValueError('OOF rows differ')
 ids=sorted(clip); y=np.array([clip[i]['truth'] for i in ids]); assert all(clip[i]['truth']==logistic[i]['truth'] for i in ids)
 cs=np.clip(np.array([rows[i]['semantic'] for i in ids]),-1,1); cs=(cs+1)/2
 logits=np.clip(np.array([logistic[i]['score'] for i in ids]),-50,50); probs=1/(1+np.exp(-logits))
 topics=np.array([rows[i]['topic'] for i in ids]); scores=[]
 for weight in (0,.25,.5,.75,1):
  hybrid=weight*cs+(1-weight)*probs; vals=[]
  for topic in sorted(set(topics)):
   idx=np.flatnonzero(topics==topic)
   if len(idx)>=5: vals.append(float(np.mean(y[idx[np.argsort(-hybrid[idx],kind='stable')[:5]]])))
  scores.append({'clip_weight':weight,'precision_at_5':float(np.mean(vals))})
 best=max(scores,key=lambda x:(x['precision_at_5'],x['clip_weight']))
 thresholds=[float(t) for t in np.unique(probs) if np.mean(probs[y==1]>=t)>=.85]
 threshold=max(thresholds) if thresholds else None
 return {'scope':'old labelled OOF only; selected scores are exploratory and not independent evaluation','weight_grid':scores,'selected_clip_weight':best['clip_weight'],'threshold_recall_target':.85,'preference_threshold':threshold,'training_oof_recall':float(np.mean(probs[y==1]>=threshold)) if threshold is not None else None,'warning':'sigmoid of decision function is not calibrated probability; OOF fold scores may have different scales'}

def main():
 p=argparse.ArgumentParser(); p.add_argument('--report',type=Path,default=Path('storage/assets/c12c_run2/report.json')); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
 if not a.output.resolve().is_relative_to(Path('storage').resolve()): p.error('output must be inside storage')
 if a.output.exists(): p.error('output already exists')
 data=a.report.read_bytes(); result=tune(json.loads(data)); result['source_sha256']=hashlib.sha256(data).hexdigest(); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,indent=2)); print(json.dumps(result))
if __name__=='__main__': main()
