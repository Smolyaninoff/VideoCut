"""Local nested grouped evaluation of frozen CLIP preferences."""
import argparse, hashlib, json, sqlite3
from collections import Counter
from pathlib import Path
import joblib
import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.model_selection import StratifiedGroupKFold, GridSearchCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, balanced_accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, average_precision_score, confusion_matrix, ndcg_score
from experiments.clip_ranking import REVISION, image_info
from experiments.c12b_rank import fingerprint, duplicate

def evaluate(y,pred,score,topics):
    out=dict(accuracy=accuracy_score(y,pred),balanced_accuracy=balanced_accuracy_score(y,pred),precision=precision_score(y,pred,zero_division=0),recall=recall_score(y,pred,zero_division=0),f1=f1_score(y,pred,zero_division=0),confusion=confusion_matrix(y,pred,labels=[0,1]).tolist())
    out['roc_auc']=roc_auc_score(y,score) if len(set(y))==2 else None
    out['average_precision']=average_precision_score(y,score) if len(set(y))==2 else None
    for k in (3,5):
        vals=[]; nd=[]
        for t in set(topics):
            idx=np.flatnonzero(topics==t); order=idx[np.argsort(-score[idx],kind='stable')]; top=order[:k]
            if len(top)==k: vals.append(float(np.mean(y[top])))
            if len(idx)>=k and sum(y[idx])>0: nd.append(float(ndcg_score(y[idx][None,:],score[idx][None,:],k=k)))
        out[f'precision_at_{k}']=float(np.mean(vals)) if vals else None
        if k==5: out['ndcg_at_5']=float(np.mean(nd)) if nd else None
    return out

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('storage/assets/c12b')); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    if not a.output.resolve().is_relative_to(Path('storage').resolve()): p.error('output must be inside storage')
    if a.output.exists(): p.error('output already exists')
    report=json.loads((a.root/'ranked.json').read_text()); db=sqlite3.connect(a.root/'ratings.sqlite3'); labels={(t,s):v for t,s,v in db.execute('select topic,sha256,decision from ratings')}; db.close()
    rows=[]; X=[]; used=set(); missing=[]
    for t in report['topics']:
        for r in t['candidates']:
            key=(t['topic'],r['sha256']); label=labels.get(key)
            if label not in ('like','dislike'): continue
            ck='image|'+REVISION+'|white|pillow-10.4.0|'+r['sha256']; f=Path('storage/assets/c12a/results/cache')/(hashlib.sha256(ck.encode()).hexdigest()+'.npy')
            try:
                x=np.load(f,allow_pickle=False); assert x.shape==(512,) and np.isfinite(x).all()
                im,_=image_info(Path(r['image'])); r['_pixels']=fingerprint(im)
            except (OSError,ValueError,AssertionError): missing.append(r['uid']); continue
            used.add(key); rows.append(r); X.append(x)
    unmatched=[list(k) for k,v in labels.items() if v in ('like','dislike') and k not in used]
    if unmatched: raise ValueError(f'{len(unmatched)} labels without candidate or embedding; resolve before training')
    n=len(rows); parent=list(range(n))
    def find(i):
        while parent[i]!=i: parent[i]=parent[parent[i]]; i=parent[i]
        return i
    for i in range(n):
        for j in range(i):
            if duplicate(rows[i],rows[j]): parent[find(i)]=find(j)
    groups=np.array([find(i) for i in range(n)]); X=np.asarray(X); y=np.array([labels[(r['topic'],r['sha256'])]=='like' for r in rows],dtype=int); topics=np.array([r['topic'] for r in rows]); extra=np.array([[r['semantic'],r['style']] for r in rows]); Xb=np.hstack([X,extra]); results={}; predictions={}
    specs={'dummy':None,'logistic':(LogisticRegression(class_weight='balanced',max_iter=3000,random_state=42),{'logisticregression__C':[.01,.1,1,10]}),'linear_svm':(SVC(kernel='linear',class_weight='balanced'),{'svc__C':[.01,.1,1,10]}),'rbf_svm':(SVC(kernel='rbf',class_weight='balanced'),{'svc__C':[.1,1,10]})}
    splits=list(StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=42).split(X,y,groups))
    splits_topic=[]
    for t in sorted(set(topics)):
        test=np.flatnonzero(topics==t); train=np.flatnonzero((topics!=t)&~np.isin(groups,groups[test])); splits_topic.append((train,test))
    a.output.mkdir(parents=True)
    for scheme,ss in [('grouped',splits),('leave_topic_out',splits_topic)]:
        for feature,features in [('A',X),('B',Xb)]:
            for name in ('clip','dummy','logistic','linear_svm','rbf_svm'):
                if feature=='B' and name in ('clip','dummy'): continue
                folds=[]; allpred=[]
                for train,test in ss:
                    if len(set(y[train]))<2: continue
                    if name=='clip': score=(extra[test,0]+extra[test,1])/2; pred=np.array([int(rows[i]['semantic']>=.15 and rows[i]['style']>=0 and rows[i]['colorfulness']>=.025) for i in test]); params={}
                    elif name=='dummy':
                        m=DummyClassifier(strategy='prior').fit(features[train],y[train]); pred=m.predict(features[test]); score=m.predict_proba(features[test])[:,1]; params={}
                    else:
                        model,grid=specs[name]; pipe=make_pipeline(StandardScaler(),model)
                        inner=StratifiedGroupKFold(n_splits=3,shuffle=True,random_state=43)
                        m=GridSearchCV(pipe,grid,scoring='balanced_accuracy',cv=inner,error_score='raise',n_jobs=1).fit(features[train],y[train],groups=groups[train]); pred=m.predict(features[test]); score=m.decision_function(features[test]); params=m.best_params_
                    folds.append({'metrics':evaluate(y[test],pred,score,topics[test]),'params':params,'n':len(test)})
                    allpred.extend({'row':int(i),'truth':int(y[i]),'prediction':int(v),'score':float(s)} for i,v,s in zip(test,pred,score))
                key=f'{scheme}/{feature}/{name}'; results[key]=folds; predictions[key]=allpred; print(key,'folds',len(folds),flush=True)
    # Full-data model is for subsequent research only, never for evaluation.
    pipe=make_pipeline(StandardScaler(),LogisticRegression(class_weight='balanced',max_iter=3000,random_state=42)); grid=GridSearchCV(pipe,{'logisticregression__C':[.01,.1,1,10]},scoring='balanced_accuracy',cv=StratifiedGroupKFold(n_splits=3,shuffle=True,random_state=43)); grid.fit(Xb,y,groups=groups); joblib.dump(grid.best_estimator_,a.output/'model.joblib')
    clean=[]
    for i,r in enumerate(rows):
        r.pop('_pixels',None); clean.append({**r,'label':int(y[i]),'group':int(groups[i])})
    (a.output/'report.json').write_text(json.dumps({'clip_revision':REVISION,'seed':42,'labels':dict(Counter(labels.values())),'missing':missing,'rows':clean,'results':results,'predictions':predictions,'model':{'features':'B','estimator':'logistic','params':grid.best_params_}},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
