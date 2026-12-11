"""Evaluate manually labelled asset rankings; missing labels are not negatives."""
import argparse
import csv
import json
import math
from pathlib import Path

def metrics(order, labels, k):
    if k < 1: raise ValueError('k must be positive')
    if any(v not in (0, 1, 2) for v in labels.values()): raise ValueError('relevance must be 0, 1 or 2')
    selected=order[:k]
    if any(key not in labels for key in selected): return None
    if not selected: return None
    gains=[labels[key] for key in selected]
    dcg=sum((2**v-1)/math.log2(i+2) for i,v in enumerate(gains))
    ideal=sorted(labels.values(),reverse=True)[:len(selected)]
    idcg=sum((2**v-1)/math.log2(i+2) for i,v in enumerate(ideal))
    return {'precision_at_k':sum(v>0 for v in gains)/len(gains), 'ndcg_at_k':dcg/idcg if idcg else None, 'n':len(gains)}

def main():
    p=argparse.ArgumentParser(); p.add_argument('report',type=Path); p.add_argument('labels',type=Path); p.add_argument('--k',type=int,default=3); a=p.parse_args()
    report=json.loads(a.report.read_text()); labels={}
    with a.labels.open(newline='') as f:
        for row in csv.DictReader(f):
            if row['relevance'].strip(): labels[(int(row['topic']),row['asset_id'])]=int(row['relevance'])
    result={}
    for t in report['topics']:
        byid={key[1]:val for key,val in labels.items() if key[0]==t['topic']}
        orders={'api':[r['id'] for r in t['rows'] if 'semantic' in r],**t['rankings']}
        result[str(t['topic'])]={name:metrics(order,byid,a.k) for name,order in orders.items()}
    print(json.dumps(result,indent=2))
if __name__=='__main__': main()
