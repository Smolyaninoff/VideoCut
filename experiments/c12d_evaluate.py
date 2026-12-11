"""Evaluate frozen C1.2c model and prior tuning on the fully labelled holdout."""
import argparse,json,sqlite3,math
from pathlib import Path
import joblib,numpy as np
from PIL import Image,ImageDraw
from sklearn.metrics import accuracy_score,balanced_accuracy_score,precision_score,recall_score,f1_score,roc_auc_score,average_precision_score,confusion_matrix,ndcg_score
from kidscut.preference_ranking import Candidate,rank_candidates

def rank_metrics(y,s,topics):
 p=[];nd=[];pairs=[]
 for t in sorted(set(topics)):
  ix=np.flatnonzero(topics==t)
  if len(ix)!=2: continue
  order=ix[np.argsort(-s[ix],kind='stable')];p.append(float(y[order[0]]))
  if sum(y[ix])>0:nd.append(float(ndcg_score(y[ix][None,:],s[ix][None,:],k=2)))
  if y[ix[0]]!=y[ix[1]]:
   delta=(s[ix[0]]-s[ix[1]])*(y[ix[0]]-y[ix[1]]);pairs.append(1. if delta>0 else .5 if delta==0 else 0.)
 return {'precision_at_1':float(np.mean(p)) if p else None,'p1_topics':len(p),'ndcg_at_2':float(np.mean(nd)) if nd else None,'ndcg_topics':len(nd),'pair_accuracy':float(np.mean(pairs)) if pairs else None,'differing_pairs':len(pairs)}

def classification(y,pred,score):
 result={'accuracy':accuracy_score(y,pred),'balanced_accuracy':balanced_accuracy_score(y,pred),'precision':precision_score(y,pred,zero_division=0),'recall':recall_score(y,pred,zero_division=0),'f1':f1_score(y,pred,zero_division=0),'confusion':confusion_matrix(y,pred,labels=[0,1]).tolist()}
 result['roc_auc']=roc_auc_score(y,score) if len(set(y))==2 else None;result['average_precision']=average_precision_score(y,score) if len(set(y))==2 else None
 return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('storage/assets/c12d_holdout'));p.add_argument('--features',type=Path,default=Path('storage/assets/c12d_features'));p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if not a.output.resolve().is_relative_to(Path('storage').resolve()) or a.output.exists():p.error('new output inside storage required')
 features=np.load(a.features/'features.npy',allow_pickle=False); meta=json.loads((a.features/'items.json').read_text());items=meta['items']; config=json.loads(Path('storage/assets/c12d_train/hybrid_semantic_config.json').read_text()); model=joblib.load('storage/assets/c12c_run2/model.joblib')
 db=sqlite3.connect(a.root/'ratings.sqlite3');labels={(t,s):v for t,s,v in db.execute('select topic,sha256,decision from ratings')};db.close()
 if any(labels.get((x['topic'],x['sha256'])) not in ('like','dislike') for x in items):raise ValueError('holdout ratings incomplete or skipped')
 if features.shape!=(len(items),514):raise ValueError('feature mismatch')
 y=np.array([labels[(x['topic'],x['sha256'])]=='like' for x in items],dtype=int);topics=np.array([x['topic'] for x in items]);cands=[Candidate(x['uid'],features[i,:512],x['semantic'],x['style'],x['colorfulness']) for i,x in enumerate(items)]
 scores={}
 for method in ('clip','preference','hybrid'):
  ordered,warn=rank_candidates(cands,strategy=method,estimator=model,clip_weight=config['selected_clip_weight']);
  if warn:raise RuntimeError(warn)
  lookup={r.asset_id:r for r in ordered};scores[method]=np.array([lookup[x['uid']].score for x in items])
 # C1.2b hard-gate classifier and prior logistic default and selected recall threshold.
 clip_pred=np.array([int(x['semantic']>=.15 and x['style']>=0 and x['colorfulness']>=.025) for x in items]);lr_pred=(scores['preference']>=.5).astype(int); tuned_pred=(scores['preference']>=config['preference_threshold']).astype(int)
 result={'n':len(y),'likes':int(sum(y)),'dislikes':int(len(y)-sum(y)),'prompt_protocol':'one pre-existing search query per topic; existing C1.2b style prompts','hybrid_weight':config['selected_clip_weight'],'preference_threshold':config['preference_threshold'],'ranking':{k:rank_metrics(y,v,topics) for k,v in scores.items()},'classification':{'clip':classification(y,clip_pred,scores['clip']),'logistic_default':classification(y,lr_pred,scores['preference']),'logistic_tuned':classification(y,tuned_pred,scores['preference'])},'items':[]}
 for i,x in enumerate(items):result['items'].append({**x,'label':int(y[i]),'scores':{k:float(v[i]) for k,v in scores.items()},'clip_prediction':int(clip_pred[i]),'lr_prediction':int(lr_pred[i]),'lr_tuned_prediction':int(tuned_pred[i])})
 a.output.mkdir(parents=True);(a.output/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)); src=json.loads((a.root/'ranked.json').read_text()); images={r['uid']:r['image'] for t in src['topics'] for r in t['candidates']}
 for topic in sorted(set(topics)):
  sheet=Image.new('RGB',(1400,400),'white');d=ImageDraw.Draw(sheet)
  for col,method in enumerate(('clip','preference','hybrid')):
   d.text((col*460+5,4),method,fill='black');indices=np.flatnonzero(topics==topic);indices=indices[np.argsort(-scores[method][indices],kind='stable')]
   for j,i in enumerate(indices):
    im=Image.open(images[items[i]['uid']]).convert('RGBA');im.thumbnail((150,150));ypos=25+j*180;sheet.paste(im,(col*460+5,ypos),im);d.multiline_text((col*460+165,ypos),f"{items[i]['uid']}\nowner: {'like' if y[i] else 'dislike'}\nscore: {scores[method][i]:.3f}",fill='black')
  sheet.save(a.output/f'{topic:02d}_comparison.jpg',quality=90)
 print(json.dumps({k:v for k,v in result.items() if k!='items'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
