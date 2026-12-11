"""Small independent review round, with opt-in bounded Pixabay requests."""
import argparse, hashlib, json, os, time
from pathlib import Path
from kidscut.config import load_dotenv
from experiments.c12b_search import search, get
from experiments.clip_ranking import image_info
from experiments.c12b_rank import fingerprint, duplicate

TOPICS=[('Динозавры','cute dinosaur illustration'),('Космос','space cartoon illustration'),('Морские животные','sea animals cartoon'),('Транспорт','vehicles kids illustration'),('Фрукты','fruit cartoon illustration'),('Овощи','vegetables cartoon illustration'),('Бабочки','butterfly cartoon illustration'),('Весна','spring kids illustration'),('Домашние животные','cute pets illustration'),('Новый год','new year kids illustration'),('Радуга','rainbow illustration'),('Насекомые','insects cartoon illustration')]

def prepare(root):
 if (root/'ranked.json').exists(): raise FileExistsError('round already exists; preserve ratings and candidates')
 load_dotenv(); key=os.environ.get('PIXABAY_API_KEY')
 if not key: raise RuntimeError('PIXABAY_API_KEY unavailable')
 root.mkdir(parents=True,exist_ok=True); (root/'images').mkdir(exist_ok=True)
 old=json.loads(Path('storage/assets/c12b/ranked.json').read_text()); seen=[]
 for t in old['topics']:
  for r in t['candidates']:
   try: im,_=image_info(Path(r['image'])); r['_pixels']=fingerprint(im); seen.append(r)
   except (OSError,ValueError): pass
 topics=[]
 for i,(title,query) in enumerate(TOPICS,1):
  rows=[]
  try: hits=search('pixabay',query,Path('storage/assets/c12b'),key).get('hits',[])
  except Exception as e: print('topic',i,'search failed',type(e).__name__,getattr(e,'code',''),flush=True); topics.append({'topic':i,'title':title,'candidates':[]}); continue
  for x in hits[:6]:
   if len(rows)>=2: break
   ident=str(x['id']); dest=root/'images'/(ident+'.image')
   try:
    if not dest.exists(): dest.write_bytes(get(x['previewURL'],'cdn.pixabay.com'))
    im,info=image_info(dest); info['_pixels']=fingerprint(im)
    if any(duplicate(info,prior) for prior in seen): continue
    row={'topic':i,'uid':'pixabay:'+ident,'provider':'pixabay','image':str(dest),'source_url':x['pageURL'],'author':x.get('user'),'license_status':'unverified',**info}
    seen.append({**info}); row.pop('_pixels',None); rows.append(row)
   except (OSError,ValueError) as e: print('image failed',type(e).__name__,flush=True)
  topics.append({'topic':i,'title':title,'candidates':rows}); print('topic',i,'candidates',len(rows),flush=True); time.sleep(.5)
 (root/'ranked.json').write_text(json.dumps({'round':'independent_2026_12','purpose':'holdout','topics':topics},ensure_ascii=False,indent=2))

def main():
 p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); a=p.parse_args(); prepare(a.root)
if __name__=='__main__': main()
