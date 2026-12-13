import argparse,json,sqlite3
from pathlib import Path
from assetlib.catalog import import_asset,approve,approve_batch,inspect_file,open_catalog
from assetlib.search import list_assets,search,cohesive,vectors

DEFAULT=Path('storage/assets/library_c13')
def import_likes(root):
 stats={}; misses=0
 for base in (Path('storage/assets/c12b'),Path('storage/assets/c12d_holdout')):
  data=json.loads((base/'ranked.json').read_text());db=sqlite3.connect(base/'ratings.sqlite3');likes={(t,s) for t,s in db.execute("select topic,sha256 from ratings where decision='like'")};db.close();seen=set()
  for topic in data['topics']:
   for r in topic['candidates']:
    key=(topic['topic'],r['sha256'])
    if key not in likes:continue
    seen.add(key)
    meta={'topics':[topic.get('title',str(topic['topic']))],'objects':[],'style':r.get('style_label','unknown'),'collection':'unknown','provider_category':r.get('collection','unknown'),'source':r.get('source_url'),'author':r.get('author'),'license':r.get('license','unverified'),'review':'liked; rights unverified','round':base.name,'original_uid':r['uid']}
    try: result=import_asset(root,Path(r['image']),meta);stats[result['status']]=stats.get(result['status'],0)+1
    except (OSError,ValueError) as e: print('import failed',r['uid'],type(e).__name__);misses+=1
  misses+=len(likes-seen)
 print(json.dumps({'status':stats,'missing':misses}))

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=DEFAULT);sub=p.add_subparsers(dest='cmd',required=True)
 sub.add_parser('import-likes'); imp=sub.add_parser('import');imp.add_argument('file',type=Path);imp.add_argument('--metadata',type=Path,required=True)
 appr=sub.add_parser('approve');appr.add_argument('sha');appr.add_argument('--license',required=True);appr.add_argument('--evidence',required=True);appr.add_argument('--source',required=True);appr.add_argument('--reviewer',required=True)
 prep=sub.add_parser('prepare-sheets');prep.add_argument('--sheet',type=Path,action='append',required=True);prep.add_argument('--manifest',type=Path,action='append',required=True);prep.add_argument('--output',type=Path,required=True)
 conf=sub.add_parser('confirm-segmentation');conf.add_argument('directory',type=Path);conf.add_argument('files',nargs='+');conf.add_argument('--reviewer',required=True)
 rev=sub.add_parser('review-batch');rev.add_argument('shas',nargs='+');rev.add_argument('--reviewer',required=True)
 batch=sub.add_parser('import-folder');batch.add_argument('folder',type=Path);batch.add_argument('--manifest',type=Path,required=True);batch.add_argument('--contact',type=Path,required=True)
 apb=sub.add_parser('approve-batch');apb.add_argument('shas',nargs='+');apb.add_argument('--license',required=True);apb.add_argument('--evidence',required=True);apb.add_argument('--source',required=True);apb.add_argument('--reviewer',required=True)
 inspect=sub.add_parser('inspect');inspect.add_argument('sha')
 for cmd in (inspect,apb,appr):
  cmd.add_argument('--purpose',choices=('decor','object','character','large','frame'));cmd.add_argument('--slot',nargs=2,type=int);cmd.add_argument('--export',nargs=2,type=int);cmd.add_argument('--max-upscale',type=float,default=1.0)
 li=sub.add_parser('list');li.add_argument('--candidates',action='store_true')
 ind=sub.add_parser('index');ind.add_argument('--candidates',action='store_true')
 se=sub.add_parser('search');se.add_argument('--candidates',action='store_true');se.add_argument('--limit',type=int,default=10);se.add_argument('--object',action='append',required=True);se.add_argument('--min-score',type=float,default=-1);se.add_argument('--hybrid',action='store_true');se.add_argument('--topic');se.add_argument('--type');se.add_argument('--collection');se.add_argument('--letter');se.add_argument('--alphabet',choices=('cyrillic','latin'),default='cyrillic')
 letters=sub.add_parser('letters');letters.add_argument('letter');letters.add_argument('--alphabet',choices=('cyrillic','latin'),default='cyrillic');letters.add_argument('--case',choices=('upper','lower'));letters.add_argument('--candidates',action='store_true');letters.add_argument('--font',type=Path)
 update=sub.add_parser('update-metadata');update.add_argument('sha');update.add_argument('--patch',type=Path,required=True);update.add_argument('--context',type=int,default=0)
 spl=sub.add_parser('split');spl.add_argument('file',type=Path);spl.add_argument('--output',type=Path,required=True);spl.add_argument('--mode',choices=('components','3x3','4x4','adaptive-3x3','adaptive-4x4'),default='components');spl.add_argument('--padding',type=int,default=4)
 a=p.parse_args()
 if a.cmd=='import-likes':return import_likes(a.root)
 if a.cmd=='import':print(json.dumps(import_asset(a.root,a.file,json.loads(a.metadata.read_text())),ensure_ascii=False));return
 if a.cmd=='approve':approve_batch(a.root,[a.sha],license_name=a.license,license_url=a.evidence,source=a.source,reviewer=a.reviewer,purpose=a.purpose,slot=a.slot,export=a.export,max_upscale=a.max_upscale);print('approved');return
 if a.cmd=='prepare-sheets':
  from assetlib.batch import prepare_sheets
  print(json.dumps(prepare_sheets(a.root,a.sheet,a.manifest,a.output),ensure_ascii=False,indent=2));return
 if a.cmd=='confirm-segmentation':
  from assetlib.adaptive import confirm_review
  confirm_review(a.directory,a.files,a.reviewer);print('segmentation review recorded; rights not confirmed');return
 if a.cmd=='review-batch':
  from assetlib.batch import review_batch
  review_batch(a.root,a.shas,a.reviewer);print('visually reviewed',len(a.shas));return
 if a.cmd=='import-folder':
  from assetlib.batch import import_manifest,contact_sheet
  if a.contact.exists():raise FileExistsError('contact sheet already exists')
  result=import_manifest(a.root,a.folder,a.manifest);contact_sheet(a.root,result,a.contact);print(json.dumps(result,ensure_ascii=False,indent=2));return
 if a.cmd=='approve-batch':approve_batch(a.root,a.shas,license_name=a.license,license_url=a.evidence,source=a.source,reviewer=a.reviewer,purpose=a.purpose,slot=a.slot,export=a.export,max_upscale=a.max_upscale);print('approved',len(a.shas));return
 if a.cmd=='inspect':
  db=open_catalog(a.root)
  try:
   row=db.execute('SELECT * FROM assets WHERE sha=?',(a.sha,)).fetchone()
   if row is None:raise KeyError('unknown asset')
   print(json.dumps(inspect_file(a.root,row,purpose=a.purpose,slot=a.slot,export=a.export,max_upscale=a.max_upscale),indent=2))
  finally:db.close()
  return
 if a.cmd=='letters':
  from assetlib.education import letter_assets,fallback
  found=letter_assets(a.root,a.letter,a.alphabet,a.case,a.candidates);print(json.dumps({'results':found,'fallback':fallback(a.letter,a.alphabet,a.case or 'upper',a.font) if not found else None},ensure_ascii=False,indent=2));return
 if a.cmd=='update-metadata':
  from assetlib.education import update_metadata
  update_metadata(a.root,a.sha,json.loads(a.patch.read_text()),context_index=a.context);print('metadata updated');return
 if a.cmd=='list':print(json.dumps(list_assets(a.root,a.candidates),ensure_ascii=False,indent=2));return
 if a.cmd=='index':
  from experiments.clip_ranking import Backend
  rows=list_assets(a.root,a.candidates)
  if rows:vectors(rows,a.root,Backend('storage/models/clip-vit-b32'))
  print('indexed',len(rows));return
 if a.cmd=='search':
  found=search(a.root,a.object,include_candidates=a.candidates,limit=a.limit,min_score=a.min_score,hybrid=a.hybrid,topic=a.topic,asset_type=a.type,collection=a.collection,letter=a.letter,alphabet=a.alphabet);print(json.dumps({'results':found,'cohesive':cohesive(found)},ensure_ascii=False,indent=2));return
 if a.cmd=='split':
  from assetlib.split import split_sheet
  if a.mode.startswith('adaptive-'):
   from assetlib.adaptive import split
   result=split(a.file,a.output,n=int(a.mode[-3]),padding=a.padding)
  else: result=split_sheet(a.file,a.output,mode=a.mode,padding=a.padding)
  print(json.dumps(result,ensure_ascii=False));return
if __name__=='__main__':main()
