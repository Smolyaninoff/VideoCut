"""Bounded, opt-in API research; secrets never written to cache or logs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from kidscut.config import load_dotenv

QUERIES = [ ['bullfinch','winter bird','red bird'], ['mushroom basket','mushroom','autumn leaves'], ['halloween pumpkin','cute pumpkin','halloween'], ['flower bouquet','flowers','flower'], ['bear sled','teddy bear','sled'], ['alphabet shapes','alphabet','shapes'], ['mother child','mother baby','family'] ]
HOSTS={'pixabay':'pixabay.com','clipart':'clipart.free'}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=build_opener(NoRedirect())

def get(url, host, limit=3_000_000):
    p=urlparse(url)
    if p.scheme!='https' or p.hostname!=host or p.username or p.password or p.port not in (None,443): raise ValueError('unapproved URL')
    with opener.open(Request(url,headers={'User-Agent':'KidsCut research/1.0','Accept':'application/json,image/png,image/jpeg'}),timeout=30) as f:
        data=f.read(limit+1)
    if len(data)>limit: raise ValueError('response too large')
    return data

def search(provider,query,root,key):
    params={'q':query}
    if provider=='pixabay': params.update(image_type='illustration',safesearch='true',per_page=30)
    else: params.update(license='cc0')
    ident=hashlib.sha256(json.dumps([provider,params],sort_keys=True).encode()).hexdigest()
    cache=root/'responses'/f'{ident}.json'; cache.parent.mkdir(parents=True,exist_ok=True)
    if cache.exists() and time.time()-cache.stat().st_mtime < 86400: return json.loads(cache.read_text())
    args=dict(params,key=key)
    endpoint='https://pixabay.com/api/' if provider=='pixabay' else 'https://clipart.free/api/clipart/search'
    data=json.loads(get(endpoint+'?'+urlencode(args),HOSTS[provider])); cache.write_text(json.dumps(data,ensure_ascii=False))
    return data

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); p.add_argument('--pixabay-per-topic',type=int,default=4); p.add_argument('--clipart-per-topic',type=int,default=9); a=p.parse_args()
    if not 0<=a.pixabay_per_topic<=4 or not 0<=a.clipart_per_topic<=12: p.error('research caps exceeded')
    load_dotenv(); a.root.mkdir(parents=True,exist_ok=True); (a.root/'images').mkdir(exist_ok=True)
    for topic,queries in enumerate(QUERIES,1):
        listing=a.root/f'{topic:02d}_candidates.json'
        previous=json.loads(listing.read_text()) if listing.exists() else []
        manual=[r for r in previous if r.get('uid','').startswith('manual:')]
        rows=[]; seen=set()
        for provider in ('pixabay','clipart'):
            key=os.environ.get('PIXABAY_API_KEY' if provider=='pixabay' else 'CLIPART_FREE_API_KEY')
            if not key: print(provider,topic,'key unavailable'); continue
            downloaded=0; cap=a.pixabay_per_topic if provider=='pixabay' else a.clipart_per_topic
            for qi,q in enumerate(queries[:2] if provider == 'pixabay' else queries):
                query_downloaded=0
                try: data=search(provider,q,a.root,key)
                except Exception as exc:
                    print(provider,topic,'search failed',type(exc).__name__,getattr(exc,'code','')); continue
                for item in data.get('hits' if provider=='pixabay' else 'results',[]):
                    ident=str(item['id'] if provider=='pixabay' else item['slug']); uid=provider+':'+ident
                    if uid in seen: continue
                    seen.add(uid)
                    url=item.get('previewURL') if provider=='pixabay' else item.get('png_urls',{}).get('400')
                    row={'uid':uid,'topic':topic,'provider':provider,'provider_id':ident,'query':q,'source_url':item.get('pageURL') or item.get('page_url'),'author':item.get('user') or item.get('creator'),'collection':item.get('category') or provider,'style':'unknown','license':item.get('license','unverified'),'license_status':'unverified','original_transparency':'unknown','image':None}
                    previous=Path('storage/assets/c12a/images')/(ident+'.png') if provider=='pixabay' else None
                    if previous is not None and previous.is_file(): row['image']=str(previous)
                    elif url:
                        host='cdn.pixabay.com' if provider=='pixabay' else 'clipart.free'
                        dest=a.root/'images'/(hashlib.sha256(uid.encode()).hexdigest()+'.image')
                        try:
                            if dest.exists(): row['image']=str(dest); query_downloaded+=1
                            elif downloaded < cap and (provider != 'clipart' or query_downloaded < 3):
                                dest.write_bytes(get(url,host)); row['image']=str(dest); downloaded+=1; query_downloaded+=1
                        except Exception as exc: print(provider,topic,'image failed',type(exc).__name__,getattr(exc,'code',''))
                    rows.append(row)
                time.sleep(.2)
            print('topic',topic,provider,'metadata',sum(r['provider']==provider for r in rows),'images',downloaded,flush=True)
        listing.write_text(json.dumps(rows+manual,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
