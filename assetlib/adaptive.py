"""Multi-threshold grid-aware segmentation; ambiguous output must be reviewed."""
import hashlib,json
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageOps

def split(path,output,n=3,threshold=8,padding=8):
 output=Path(output)
 if output.exists():raise FileExistsError('output exists')
 if n not in (3,4) or not 0<=threshold<255 or padding<0:raise ValueError('invalid parameters')
 with Image.open(path) as src:
  if 'A' not in src.getbands() or src.width*src.height>25_000_000:raise ValueError('transparent image required')
  im=src.convert('RGBA')
 rgba=np.asarray(im).copy();alpha=rgba[:,:,3]; h,w=alpha.shape;cell=w*h/(n*n);min_area=max(20,int(cell*.003))
 low_count,low,low_stats,_=cv2.connectedComponentsWithStats((alpha>threshold).astype('uint8'),connectivity=8)
 if low_count>20000:raise ValueError('too many alpha components; manual review required')
 high_threshold=min(254,max(threshold+1,16));_,high,high_stats,high_centres=cv2.connectedComponentsWithStats((alpha>high_threshold).astype('uint8'),connectivity=8)
 seed_cell={}
 for i in range(1,len(high_stats)):
  if high_stats[i,cv2.CC_STAT_AREA]>=min_area:
   x,y=high_centres[i];seed_cell[i]=min(n-1,int(y*n/h))*n+min(n-1,int(x*n/w))
 # A strong component spanning substantial portions of adjacent cells can be
 # an inseparable merge; flag it even when higher threshold does not split it.
 possible_merges=[]
 for k in seed_cell:
  x,y,cw,ch,area=map(int,high_stats[k]);region=high[y:y+ch,x:x+cw]==k
  if cw <= w/n and ch <= h/n:continue
  yy,xx=np.nonzero(region);yy=yy+y;xx=xx+x
  cells=(np.minimum(n-1,(yy*n//h))*n+np.minimum(n-1,(xx*n//w))).astype(int)
  counts=np.bincount(cells,minlength=n*n);significant=np.flatnonzero(counts>=area*.3)
  if len(significant)>1:possible_merges.append([int(c) for c in significant])
 # A low-threshold component spanning strong seeds in several cells is partitioned
 # by distance to those seeds; this preserves original alpha at the separation.
 assigned=np.full((h,w),-1,dtype=np.int16);issues=[[] for _ in range(n*n)]
 for cells in possible_merges:
  for cell_index in cells:issues[cell_index].append('strong_component_possible_merge')
 for i in range(1,len(low_stats)):
  x,y,cw,ch,area=map(int,low_stats[i]);region=(low[y:y+ch,x:x+cw]==i);strong=high[y:y+ch,x:x+cw]
  ids=[int(k) for k in np.unique(strong[region]) if int(k) in seed_cell];cells={seed_cell[k] for k in ids}
  if len(cells)>1:
   zero=np.ones((ch,cw),dtype=np.uint8);seed_index=np.zeros((ch,cw),dtype=np.int16)
   for k in ids:mask=strong==k;zero[mask]=0;seed_index[mask]=seed_cell[k]+1
   _,nearest=cv2.distanceTransformWithLabels(zero,cv2.DIST_L2,5,labelType=cv2.DIST_LABEL_PIXEL)
   lookup=np.zeros(int(nearest.max())+1,dtype=np.int16);lookup[nearest[zero==0]]=seed_index[zero==0];target=lookup[nearest]-1
   assigned[y:y+ch,x:x+cw][region]=target[region]
   for c in cells:issues[c].append('multithreshold_separation_review')
  else:
   if cells:cell_index=next(iter(cells))
   else:
    xcentre=x+cw/2;ycentre=y+ch/2;cell_index=min(n-1,int(ycentre*n/h))*n+min(n-1,int(xcentre*n/w))
   assigned[y:y+ch,x:x+cw][region]=cell_index
 # Recover weak translucent pixels only adjacent to foreground, never global noise.
 valid=assigned>=0
 if valid.any():
  distance,nearest=cv2.distanceTransformWithLabels((~valid).astype('uint8'),cv2.DIST_L2,5,labelType=cv2.DIST_LABEL_PIXEL)
  lookup=np.zeros(int(nearest.max())+1,dtype=np.int16);lookup[nearest[valid]]=assigned[valid]+1
  recover=(~valid)&(alpha>0)&(distance<=2.0);assigned[recover]=lookup[nearest[recover]]-1
 output.mkdir(parents=True);proposals=[];areas=[]
 for idx in range(n*n):
  keep=assigned==idx;ys,xs=np.where(keep);areas.append(int(keep.sum()))
  if not len(xs):issues[idx].append('empty');continue
  left,right=int(xs.min()),int(xs.max())+1;top,bottom=int(ys.min()),int(ys.max())+1
  if keep.sum()<min_area:issues[idx].append('small_fragment')
  if right-left>w/n*1.6 or bottom-top>h/n*1.6:issues[idx].append('oversized_possible_merge')
  crop=rgba[top:bottom,left:right].copy();crop[:,:,3]=np.where(keep[top:bottom,left:right],crop[:,:,3],0)
  out=ImageOps.expand(Image.fromarray(crop,'RGBA'),border=padding,fill=(0,0,0,0));name=f'{idx+1:03d}.png';dest=output/name;out.save(dest);proposals.append({'file':name,'box':[left,top,right,bottom],'size':list(out.size),'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'issues':issues[idx]})
 report={'status':'ambiguous' if any(issues) else 'ready_for_review','threshold':threshold,'strong_threshold':high_threshold,'minimum_area':min_area,'issues':{str(i+1):v for i,v in enumerate(issues) if v},'proposals':proposals,'note':'visual review required'}
 (output/'review.json').write_text(json.dumps(report,indent=2));return proposals

def confirm_review(output,files,reviewer):
 """Explicit human confirmation of algorithmically separated boundaries only."""
 output=Path(output);p=output/'review.json';report=json.loads(p.read_text())
 if not reviewer.strip() or not files or len(set(files))!=len(files):raise ValueError('reviewer and unique file names required')
 by_name={r['file']:r for r in report.get('proposals',[])};updates=[]
 for name in files:
  item=by_name.get(name)
  if item is None or Path(name).name!=name:raise ValueError('unknown proposal')
  path=output/name
  if hashlib.sha256(path.read_bytes()).hexdigest()!=item.get('sha256'):raise ValueError('proposal changed; regenerate')
  issues=item.get('issues',[])
  if not issues or any(x not in ('multithreshold_separation_review','grid_boundary_review','component_review') for x in issues):raise ValueError('only boundary review may be confirmed; correct other errors first')
  updates.append((item,list(issues)))
 for item,old in updates:
  item['manual_review']={'reviewer':reviewer,'resolved_issues':old};item['issues']=[];report.get('issues',{}).pop(str(int(item['file'][:3])),None)
 report['status']='ambiguous' if report.get('issues') else 'ready_for_review'
 p.write_text(json.dumps(report,indent=2))
