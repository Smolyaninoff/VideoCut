"""Local visual analysis of out-of-fold predictions."""
import argparse,json
from pathlib import Path
from collections import Counter
from PIL import Image,ImageDraw
import numpy as np

def main():
 p=argparse.ArgumentParser(); p.add_argument('directory',type=Path); a=p.parse_args(); r=json.loads((a.directory/'report.json').read_text()); rows=r['rows']
 for scheme in ('grouped','leave_topic_out'):
  print('\n',scheme)
  for key,folds in r['results'].items():
   if not key.startswith(scheme): continue
   def summary(metric):
    v=[x['metrics'][metric] for x in folds if x['metrics'][metric] is not None]; return f'{np.mean(v):.3f}±{np.std(v):.3f}' if v else 'n/a'
   print(key, 'balanced',summary('balanced_accuracy'),'ap',summary('average_precision'),'p5',summary('precision_at_5'))
 for t in range(1,8):
  names=['clip','logistic','linear_svm','rbf_svm']; canvas=Image.new('RGB',(1800,850),'white'); draw=ImageDraw.Draw(canvas)
  for col,name in enumerate(names):
   feature='A' if name=='clip' else 'B'; key=f'leave_topic_out/{feature}/{name}'; pred=[p for p in r['predictions'][key] if rows[p['row']]['topic']==t]; pred.sort(key=lambda p:-p['score']); draw.text((col*450+5,5),name,fill='black')
   for j,prediction in enumerate(pred[:5]):
    row=rows[prediction['row']]; im=Image.open(row['image']).convert('RGBA'); im.thumbnail((130,130)); y=30+j*160; canvas.paste(im,(col*450+5,y),im); draw.multiline_text((col*450+145,y),f"{row['uid']}\nowner: {'like' if prediction['truth'] else 'dislike'}\nscore: {prediction['score']:.3f}",fill='black')
  canvas.save(a.directory/f'{t:02d}_top5.jpg',quality=90)
 print('sources',Counter((row['provider'],row['label']) for row in rows))
if __name__=='__main__': main()
