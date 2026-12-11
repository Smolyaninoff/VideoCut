"""Local, experimental CLIP ranking. Inputs and outputs must remain private."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageOps, ImageDraw, UnidentifiedImageError

MODEL = 'openai/clip-vit-base-patch32'
REVISION = 'bf8895cff1da285aa497db31204d14464adcaa7c'
POS = ["cute children's book illustration", 'beautiful colorful cartoon clipart', 'soft watercolor illustration for children', 'adorable cartoon character', 'colorful preschool educational illustration', 'decorative illustration with an isolated subject', "professionally drawn children's sticker"]
NEG = ['realistic photograph', 'vintage engraving', 'historical document', 'black and white illustration', 'minimalist monochrome icon', 'primitive line drawing', 'logo', 'pixel art', 'stock photo with watermark']
TOPICS = [
 ['a bullfinch bird', 'a red-breasted bullfinch sitting on a branch', 'a cute winter bird illustration', "a bullfinch children's book illustration"],
 ['a basket of mushrooms', 'an autumn basket with mushrooms and leaves', 'cute mushroom basket illustration', "autumn mushrooms children's book illustration"],
 ['Halloween pumpkins', 'cute Halloween characters and pumpkins', 'a friendly Halloween illustration for children', 'cartoon Halloween decorations'],
 ['a bouquet of flowers', 'colorful flowers in a bouquet', 'a cute floral illustration', "flower bouquet children's book illustration"],
 ['a teddy bear on a sled', 'a cute bear riding a sled in winter', 'a teddy bear sledding in snow', "bear on a sled children's book illustration"],
 ['English alphabet letters and shapes', 'colorful letters and geometric shapes', 'alphabet and shapes for preschool children', 'educational cartoon letters and shapes'],
 ['a mother and child', 'a mother hugging her child', 'cute mother and baby illustration', "mother and child children's book illustration"]]

def normalize(x):
    a = np.asarray(x, dtype=np.float32)
    n = np.linalg.norm(a, axis=-1, keepdims=True)
    if np.any(~np.isfinite(n)) or np.any(n == 0):
        raise ValueError('non-finite or zero embedding')
    return a / n

def similarity(a, b):
    return normalize(a) @ normalize(b).T

def unit_score(x, lo, hi):
    if hi <= lo: raise ValueError('invalid range')
    return float(np.clip((x-lo)/(hi-lo), 0, 1))

def image_info(path):
    data = path.read_bytes()
    with Image.open(path) as im:
        im.load()
        fmt, size = im.format, im.size
        has_alpha = 'A' in im.getbands() or 'transparency' in im.info
        im = ImageOps.exif_transpose(im).convert('RGBA')
        alpha = np.asarray(im.getchannel('A'))
        transparent = float(np.mean(alpha < 255))
        visible = float(np.mean(alpha > 0))
        bg = Image.new('RGBA', im.size, (255,255,255,255))
        rgb = Image.alpha_composite(bg, im).convert('RGB')
        gray = np.asarray(rgb.convert('L').resize ( (9,8) ))
        dhash = sum(int(v) << i for i,v in enumerate((gray[:,1:] > gray[:,:-1]).flat))
    return rgb, {'sha256':hashlib.sha256(data).hexdigest(), 'format':fmt, 'width':size[0], 'height':size[1], 'has_alpha':has_alpha, 'transparent_fraction':transparent, 'visible_fraction':visible, 'aspect':size[0]/size[1], 'dhash':format(dhash,'016x')}

def mark_near_duplicates(rows):
    for i, row in enumerate(rows):
        row['near_duplicates'] = [other['id'] for other in rows[:i] if (int(row['dhash'],16) ^ int(other['dhash'],16)).bit_count() <= 4 and row['sha256'] != other['sha256']]

def rank(rows, sem_min=0.15, style_min=0.0, weights=(.4,.4,.2)):
    if len(weights)!=3 or any(v<0 for v in weights) or sum(weights)<=0: raise ValueError('invalid weights')
    total=sum(weights)
    for r in rows:
        # fixed theoretical cosine ranges, not per-query min-max
        s=unit_score(r['semantic'], -1, 1)
        t=unit_score(r['style'], -2, 2)
        r['combined']=(s+t)/2
        r['hybrid']=(weights[0]*s+weights[1]*t+weights[2]*r['technical'])/total
        r['reasons']=[]
        if r['semantic'] < sem_min: r['reasons'].append('semantic below threshold')
        if r['style'] < style_min: r['reasons'].append('style below threshold')
        if r.get('duplicate_of'): r['reasons'].append('duplicate')
    return {key: sorted(rows, key=lambda x:(-x[key], x['order'])) for key in ('semantic','combined','hybrid')}

class Backend:
    def __init__(self, model_dir):
        weight_path = Path(model_dir) / 'model.safetensors'
        expected = '99d28a652e6ec46629ab7047a0ac82c69b1fe11e0ce672c43af65d3a9a3fc05d'
        try:
            with weight_path.open('rb') as f:
                digest = hashlib.file_digest(f, 'sha256').hexdigest()
            if digest != expected:
                raise RuntimeError('CLIP model weight checksum mismatch')
        except OSError as exc:
            raise RuntimeError('CLIP local weights unavailable') from exc
        try:
            import torch
            from transformers import CLIPModel, CLIPProcessor
            self.torch=torch
            self.processor=CLIPProcessor.from_pretrained(model_dir, local_files_only=True)
            self.model=CLIPModel.from_pretrained(model_dir, local_files_only=True, use_safetensors=True).eval().to('cpu')
        except (ImportError, OSError) as exc:
            raise RuntimeError('CLIP dependencies or local model unavailable: '+str(exc)) from exc
    def texts(self, texts):
        with self.torch.inference_mode():
            v=self.model.get_text_features(**self.processor(text=texts, padding=True, truncation=True, return_tensors='pt'))
        return normalize(v.numpy())
    def images(self, images):
        with self.torch.inference_mode():
            v=self.model.get_image_features(**self.processor(images=images, return_tensors='pt'))
        return normalize(v.numpy())

def cache_vectors(cache, keys, values_fn):
    cache.mkdir(parents=True, exist_ok=True)
    result=[None]*len(keys); missing=[]
    for i,k in enumerate(keys):
        p=cache/(hashlib.sha256(k.encode()).hexdigest()+'.npy')
        try:
            v=np.load(p, allow_pickle=False)
            if v.shape != (512,) or not np.isfinite(v).all(): raise ValueError()
            result[i]=normalize(v)
        except (OSError,ValueError): missing.append((i,p))
    if missing:
        vals=values_fn([i for i,_ in missing])
        for (i,p),v in zip(missing,vals):
            np.save(p,v,allow_pickle=False); result[i]=v
    return np.stack(result) if result else np.empty((0,512),dtype=np.float32)

def run(args):
    base=Path(args.candidates); output=Path(args.output); output.mkdir(parents=True,exist_ok=True)
    start=time.perf_counter(); model=Backend(args.model); load=time.perf_counter()-start
    cache=output/'cache'; texts=sum(TOPICS,[])+POS+NEG
    textvec=cache_vectors(cache,['text|'+REVISION+'|'+s for s in texts], lambda idx:model.texts([texts[i] for i in idx]))
    allrows=[]; times=[]
    for topic,prompts in enumerate(TOPICS,1):
        source=json.loads((base/f'{topic:02d}_candidates.json').read_text())
        rows=[]; ims=[]; hashes={}
        for order,item in enumerate(source):
            path=Path(args.images)/f"{item['id']}.png"
            try: im,info=image_info(path)
            except (OSError,UnidentifiedImageError,ValueError) as exc:
                rows.append({'id':str(item['id']),'order':order,'error':str(exc)}); continue
            ident=str(item['id']); dup=hashes.get(info['sha256']); hashes.setdefault(info['sha256'],ident)
            info.update(id=ident,order=order,path=str(path),duplicate_of=dup,license_status='unverified', original_transparency='unknown')
            rows.append(info); ims.append((info,im))
        start=time.perf_counter()
        for startidx in range(0,len(ims),args.batch):
            batch=ims[startidx:startidx+args.batch]
            keys=['image|'+REVISION+'|white|pillow-10.4.0|'+r['sha256'] for r,_ in batch]
            vectors=cache_vectors(cache,keys,lambda idx:model.images([batch[i][1] for i in idx]))
            for (r,_),v in zip(batch,vectors):
                scores=v @ textvec[(topic-1)*4:topic*4].T
                r['prompt_scores']=scores.tolist(); r['semantic']=float(np.mean(scores))
                pos=textvec[28:35] @ v; neg=textvec[35:] @ v
                r['positive_style']=float(pos.mean()); r['negative_style']=float(neg.mean()); r['style']=float(pos.mean()-neg.mean())
                r['technical']=.5*min(r['width']*r['height']/(150*150),1)+.5*min(r['transparent_fraction']*4,1)
        times.append(time.perf_counter()-start)
        valid=[r for r in rows if 'semantic' in r]
        # dHash matches are only candidates for manual review, never automatic deletion.
        mark_near_duplicates(valid)
        rankings=rank(valid,args.semantic_min,args.style_min,tuple(args.weights))
        orders=[valid,rankings['semantic'],rankings['combined'],rankings['hybrid']]
        sheet=Image.new('RGB',(1400,900),'white'); draw=ImageDraw.Draw(sheet)
        for col,(label,ordered) in enumerate(zip(['API','semantic','semantic + style','hybrid'],orders)):
            draw.text((col*350+5,5),'Pixabay | '+label,fill='black')
            for j,r in enumerate(ordered[:5]):
                im=Image.open(r['path']).convert('RGBA'); im.thumbnail((130,130))
                sheet.paste(im,(col*350+5,35+j*170),im)
                desc=f"{r['id']}  S {r['semantic']:.3f}\nstyle {r['style']:.3f} tech {r['technical']:.2f}\nhybrid {r['hybrid']:.3f}\nlicense: unverified\nalpha: {r['transparent_fraction']:.2f} preview\n{', '.join(r['reasons']) or 'eligible'}"
                draw.multiline_text((col*350+140,35+j*170),desc,fill='black',spacing=3)
        sheet.save(output/f'{topic:02d}_comparison.jpg',quality=90)
        allrows.append({'topic':topic,'rows':rows,'rankings':{k:[r['id'] for r in v] for k,v in rankings.items()},'eligible':[r['id'] for r in rankings['hybrid'] if not r['reasons']]})
    (output/'report.json').write_text(json.dumps({'model':MODEL,'revision':REVISION,'background':'white','load_seconds':load,'topic_inference_seconds':times,'weights':args.weights,'thresholds':[args.semantic_min,args.style_min],'topics':allrows},indent=2,ensure_ascii=False))
    labels=output/'owner_labels.csv'
    if not labels.exists():
        with labels.open('w',newline='') as f:
            w=csv.writer(f); w.writerow(['asset_id','topic','relevance','visual_style','preferred','comment'])
            for t in allrows:
                for r in t['rows']: w.writerow([r['id'],t['topic'],'','','',''])
    print(json.dumps({'model_load_seconds':load,'topic_seconds':times,'output':str(output)}))

def main():
    p=argparse.ArgumentParser(); p.add_argument('--model',required=True); p.add_argument('--candidates',required=True); p.add_argument('--images',required=True); p.add_argument('--output',required=True); p.add_argument('--batch',type=int,default=4); p.add_argument('--semantic-min',type=float,default=.15); p.add_argument('--style-min',type=float,default=0); p.add_argument('--weights',type=float,nargs=3,default=[.4,.4,.2]); args=p.parse_args()
    if args.batch < 1: p.error('batch must be positive')
    run(args)
if __name__=='__main__': main()
