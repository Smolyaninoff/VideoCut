"""Propose isolated transparent objects; outputs require human review."""
from pathlib import Path
import json
import cv2
import numpy as np
from PIL import Image,ImageOps

def split_sheet(path,output):
 path=Path(path);output=Path(output)
 if output.exists():raise FileExistsError('choose a new output directory')
 with Image.open(path) as im:
  if im.format!='PNG' or 'A' not in im.getbands():raise ValueError('only transparent PNG supported')
  if im.width*im.height>25_000_000:raise ValueError('image too large')
  rgba=ImageOps.exif_transpose(im).convert('RGBA');alpha=np.asarray(rgba.getchannel('A'));mask=(alpha>8).astype('uint8')
  count,_,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=8);boxes=[]
  for x,y,w,h,area in stats[1:]:
   if area>=20:boxes.append([int(x),int(y),int(w),int(h),int(area)])
  if len(boxes)>200:raise ValueError('too many components')
  output.mkdir(parents=True)
  for i,(x,y,w,h,_) in enumerate(boxes):rgba.crop((x,y,x+w,y+h)).save(output/f'{i+1:03d}.png')
 (output/'review.json').write_text(json.dumps({'source':str(path),'status':'unreviewed','boxes':boxes},indent=2));return {'components':len(boxes),'review_required':True}
