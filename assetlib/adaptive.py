"""Propose object crops by assigning alpha components to nearest grid centres."""
import json
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageOps

def split(path,output,n=3,threshold=8,padding=8):
 output=Path(output)
 if output.exists():raise FileExistsError('output exists')
 if n not in (3,4) or not 0<=threshold<255 or padding<0:raise ValueError('invalid parameters')
 im=Image.open(path).convert('RGBA');a=np.asarray(im.getchannel('A'));mask=(a>threshold).astype('uint8');count,labels,stats,centres=cv2.connectedComponentsWithStats(mask,connectivity=8)
 assignments=[[] for _ in range(n*n)]
 for i in range(1,count):
  x,y=centres[i];col=min(n-1,int(x*n/im.width));row=min(n-1,int(y*n/im.height));assignments[row*n+col].append(i)
 output.mkdir(parents=True);proposals=[];rgba=np.asarray(im).copy()
 for idx,ids in enumerate(assignments):
  keep=np.isin(labels,ids); ys,xs=np.where(keep)
  if not len(xs):continue
  left,right=int(xs.min()),int(xs.max())+1;top,bottom=int(ys.min()),int(ys.max())+1
  crop=rgba[top:bottom,left:right].copy();crop[:,:,3]=np.where(keep[top:bottom,left:right],crop[:,:,3],0)
  out=ImageOps.expand(Image.fromarray(crop,'RGBA'),border=padding,fill=(0,0,0,0));name=f'{idx+1:03d}.png';out.save(output/name);proposals.append({'file':name,'box':[left,top,right,bottom],'size':list(out.size)})
 (output/'review.json').write_text(json.dumps({'status':'unreviewed','threshold':threshold,'proposals':proposals},indent=2));return proposals
