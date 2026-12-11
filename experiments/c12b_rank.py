"""Experimental topic/style ranking with hard eligibility and cross-provider deduplication."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from experiments.clip_ranking import Backend, REVISION, TOPICS, image_info, cache_vectors

POS=["a colorful hand painted illustration from a children's picture book",'cute colorful watercolor cartoon character for preschool children','friendly cheerful colorful animal sticker with soft colors','decorative isolated colorful illustration for children','a charming illustrated educational sticker for young children','colorful professionally drawn cartoon clipart','playful children book illustration with warm colors']
NEG=['black and white vintage engraving of an animal','a realistic wildlife photograph','a monochrome silhouette icon','a historical ink drawing','a black and white line art coloring page','a corporate logo or symbol','a photographic stock image with watermark','a creepy scary horror character','a monochrome pictogram']

def fingerprint(im):
    rgb=im.resize((32,32)).convert('RGB')
    return np.asarray(rgb,dtype=np.int16)

def duplicate(a,b):
    return a['sha256']==b['sha256'] or ((int(a['dhash'],16)^int(b['dhash'],16)).bit_count()<=4 and np.mean(np.abs(a['_pixels']-b['_pixels'])) < 4)

def eligibility(row, sem_min=.15, style_min=0, color_min=.025):
    reasons=[]
    if row['semantic'] < sem_min: reasons.append('low semantic')
    if row['style'] < style_min: reasons.append('low style')
    if row['colorfulness'] < color_min: reasons.append('monochrome')
    return reasons

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); p.add_argument('--model',type=Path,required=True); p.add_argument('--cache',type=Path,default=Path('storage/assets/c12a/results/cache')); p.add_argument('--semantic-min',type=float,default=.15); p.add_argument('--style-min',type=float,default=0); a=p.parse_args()
    model=Backend(a.model); texts=sum(TOPICS,[])+POS+NEG
    tv=cache_vectors(a.cache,['text|'+REVISION+'|'+s for s in texts],lambda idx:model.texts([texts[i] for i in idx])); results=[]
    for topic in range(1,8):
        rows=json.loads((a.root/f'{topic:02d}_candidates.json').read_text()); accepted=[]; rejected=[]
        for r in rows:
            if not r['image']: continue
            try:
                im,info=image_info(Path(r['image'])); pix=fingerprint(im); r.update(info); r['_pixels']=pix
                r['colorfulness']=float(np.mean(np.max(pix,axis=2)-np.min(pix,axis=2))/255)
                prior=next((x for x in accepted if duplicate(r,x)),None)
                if prior:
                    r['duplicate_of']=prior['uid']; rejected.append(r); continue
                accepted.append(r)
            except (OSError,ValueError) as e:
                r['error']=type(e).__name__; rejected.append(r)
        for i in range(0,len(accepted),4):
            batch=accepted[i:i+4]; imgs=[image_info(Path(r['image']))[0] for r in batch]
            keys=['image|'+REVISION+'|white|pillow-10.4.0|'+r['sha256'] for r in batch]
            vec=cache_vectors(a.cache,keys,lambda idx:model.images([imgs[j] for j in idx]))
            for r,v in zip(batch,vec):
                r['prompt_scores']=(v @ tv[(topic-1)*4:topic*4].T).tolist()
                r['semantic']=float(np.mean(r['prompt_scores']))
                r['style']=float(np.mean(v @ tv[28:35].T)-np.mean(v @ tv[35:].T))
                r['reasons']=eligibility(r,a.semantic_min,a.style_min)
                r['score']=.5*r['semantic']+.5*r['style']
        ranked=sorted((r for r in accepted if not r['reasons']),key=lambda r:(-r['score'],r['uid']))
        sheet=Image.new('RGB',(1875,1090),'white'); d=ImageDraw.Draw(sheet)
        for col,(title,order) in enumerate([('Pixabay: API order',[r for r in accepted if r['provider']=='pixabay']),('Clipart.Free: API order',[r for r in accepted if r['provider']=='clipart']),('Eligible: topic + style',ranked)]):
            d.text((col*625+5,5),title,fill='black')
            for j,r in enumerate(order[:6]):
                im=Image.open(r['image']).convert('RGBA'); im.thumbnail((140,140)); y=35+j*175
                sheet.paste(im,(col*625+5,y),im)
                text=f"{r['provider']} | {r['provider_id']}\nS {r['semantic']:.3f} style {r['style']:.3f}\ncolor {r['colorfulness']:.3f}\nlicense: unverified\n{', '.join(r['reasons']) or 'eligible'}"
                d.multiline_text((col*625+155,y),text,fill='black',spacing=4)
        sheet.save(a.root/f'{topic:02d}_comparison.jpg',quality=90)
        for r in accepted+rejected: r.pop('_pixels',None)
        results.append({'topic':topic,'candidates':accepted,'duplicates_and_errors':rejected,'ranked_ids':[r['uid'] for r in ranked]})
        print('topic',topic,'unique',len(accepted),'duplicate/errors',len(rejected),'eligible',len(ranked),flush=True)
    (a.root/'ranked.json').write_text(json.dumps({'model_revision':REVISION,'thresholds':{'semantic':a.semantic_min,'style':a.style_min,'colorfulness':.025},'topics':results},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
