"""Propose transparent objects for mandatory visual review."""
from pathlib import Path
import json
import hashlib
import cv2
import numpy as np
from PIL import Image,ImageOps

def crop_alpha(im,padding=4):
 if padding<0: raise ValueError('padding must be nonnegative')
 box=im.getchannel('A').getbbox()
 if not box:return None
 return ImageOps.expand(im.crop(box),border=padding,fill=(0,0,0,0))

def split_sheet(path,output,mode='components',padding=4):
 path=Path(path);output=Path(output)
 if output.exists():raise FileExistsError('choose a new output directory')
 if mode not in ('components','3x3','4x4'):raise ValueError('unsupported mode')
 if padding<0:raise ValueError('padding must be nonnegative')
 with Image.open(path) as im:
  if im.format!='PNG' or 'A' not in im.getbands():raise ValueError('only transparent PNG supported')
  if im.width*im.height>25_000_000:raise ValueError('image too large')
  rgba=ImageOps.exif_transpose(im).convert('RGBA'); boxes=[]
  if mode=='components':
   mask=(np.asarray(rgba.getchannel('A'))>8).astype('uint8');_,_,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=8)
   boxes=[[int(x),int(y),int(x+w),int(y+h)] for x,y,w,h,area in stats[1:] if area>=20]
  else:
   n=int(mode[0]);boxes=[[x*rgba.width//n,y*rgba.height//n,(x+1)*rgba.width//n,(y+1)*rgba.height//n] for y in range(n) for x in range(n)]
  if len(boxes)>200:raise ValueError('too many components')
  output.mkdir(parents=True);proposals=[]
  for i,box in enumerate(boxes):
   crop=crop_alpha(rgba.crop(box),padding)
   if crop is not None:
    name=f'{i+1:03d}.png';crop.save(output/name);proposals.append({'file':name,'source_box':box,'sha256':hashlib.sha256((output/name).read_bytes()).hexdigest(),'issues':['grid_boundary_review' if mode!='components' else 'component_review']})
 (output/'review.json').write_text(json.dumps({'source':str(path),'status':'ambiguous','mode':mode,'padding':padding,'issues':{str(int(x['file'][:3])):x['issues'] for x in proposals},'proposals':proposals},indent=2));return {'components':len(proposals),'review_required':True}
