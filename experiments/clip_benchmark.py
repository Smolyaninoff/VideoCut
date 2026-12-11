"""CPU smoke benchmark on generated images; no private media."""
import argparse
import json
from pathlib import Path
import sys
try:
    import resource
except ImportError:
    resource = None
import time
from PIL import Image, ImageDraw
from experiments.clip_ranking import Backend, cache_vectors

def main():
    p=argparse.ArgumentParser(); p.add_argument('--model',required=True); p.add_argument('--cache',type=Path,required=True); a=p.parse_args()
    start=time.perf_counter(); model=Backend(a.model); load=time.perf_counter()-start
    images=[]
    for i in range(4):
        im=Image.new('RGB',(224,224),'white'); draw=ImageDraw.Draw(im); draw.ellipse((25+i*10,30,160+i*10,170),fill=('red','blue','green','orange')[i]); images.append(im)
    t=time.perf_counter(); text=model.texts(['a red circle','a blue circle']); text_time=time.perf_counter()-t
    t=time.perf_counter(); single=model.images(images[:1]); single_time=time.perf_counter()-t
    t=time.perf_counter(); batch=model.images(images); batch_time=time.perf_counter()-t
    t=time.perf_counter(); cache_vectors(a.cache,['smoke-1','smoke-2','smoke-3','smoke-4'],lambda idx:model.images([images[i] for i in idx])); first=time.perf_counter()-t
    t=time.perf_counter(); cache_vectors(a.cache,['smoke-1','smoke-2','smoke-3','smoke-4'],lambda idx:model.images([images[i] for i in idx])); repeat=time.perf_counter()-t
    print(json.dumps({'load_s':load,'text_s':text_time,'single_s':single_time,'batch_4_s':batch_time,'batch_images_per_s':4/batch_time,'cache_first_s':first,'cache_repeat_s':repeat,'peak_rss_bytes':(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024)) if resource else None,'image_shape':list(batch.shape),'text_shape':list(text.shape),'first_dot_products':(single @ text.T).tolist()}))
if __name__=='__main__': main()
