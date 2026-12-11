"""Import manually obtained local PNG/SVG; SVG held for safe conversion."""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('storage/assets/c12b')); p.add_argument('--topic',type=int,choices=range(1,8),required=True); p.add_argument('--source',default='manual'); p.add_argument('--author',default='unknown'); p.add_argument('--collection',default='manual'); p.add_argument('--license',default='unverified'); p.add_argument('files',nargs='+',type=Path); a=p.parse_args()
    root=a.root.resolve(); root.mkdir(parents=True,exist_ok=True); dest=root/'manual'; dest.mkdir(exist_ok=True)
    listing=root/f'{a.topic:02d}_candidates.json'; rows=json.loads(listing.read_text()) if listing.exists() else []
    for path in a.files:
        data=path.read_bytes()
        if len(data)>10_000_000: print(path.name,'too large'); continue
        suffix=path.suffix.lower()
        if suffix not in ('.png','.svg'): print(path.name,'unsupported'); continue
        if suffix=='.png':
            with Image.open(path) as im:
                if im.format!='PNG' or im.width*im.height>25_000_000: raise ValueError('invalid PNG')
                im.verify()
        digest=hashlib.sha256(data).hexdigest(); out=dest/(digest+suffix)
        if not out.exists(): out.write_bytes(data)
        uid='manual:'+digest
        if not any(r['uid']==uid for r in rows):
            rows.append({'uid':uid,'topic':a.topic,'provider':a.source,'provider_id':digest,'query':'manual','source_url':None,'author':a.author,'collection':a.collection,'style':'unknown','license':a.license,'license_status':'unverified','original_transparency':'unknown','image':str(out) if suffix=='.png' else None,'svg_pending_safe_conversion':suffix=='.svg'})
        print(path.name,'imported' if suffix=='.png' else 'stored; SVG conversion required')
    listing.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
