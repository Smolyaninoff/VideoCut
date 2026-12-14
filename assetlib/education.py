"""Exact alphabet metadata operations, isolated from encoders and rendering."""
import json,unicodedata
from pathlib import Path
from assetlib.catalog import open_catalog

FIELDS=('asset_type','alphabet','letter','letter_case','initial_letter','contained_letters','educational_tags','name_ru','name_en','topics','objects','style','collection','source')
ALPHABETS={'cyrillic':'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ','latin':'ABCDEFGHIJKLMNOPQRSTUVWXYZ'}

def validate_letter(letter,alphabet):
 if alphabet not in ALPHABETS or not isinstance(letter,str):raise ValueError('unknown alphabet or letter')
 normalized=unicodedata.normalize('NFC',letter)
 if len(normalized)!=1 or normalized.upper() not in ALPHABETS[alphabet]:raise ValueError('letter does not belong to alphabet')
 return normalized.upper()

def contexts(meta):return [meta]+[c for c in meta.get('additional_contexts',[]) if isinstance(c,dict)]

def is_letter_image(meta):return any(str(c.get('asset_type','')).casefold() in ('letter','letter_image') for c in contexts(meta))

def has_letter(c,key,alphabet,letter):
 if c.get('alphabet')!=alphabet:return False
 value=c.get(key,[] if key=='contained_letters' else '')
 if key!='contained_letters':value=[value]
 if not isinstance(value,list):return False
 for x in value:
  try:
   if validate_letter(x,alphabet)==letter:return True
  except ValueError:pass
 return False

def letter_assets(root,letter,alphabet='cyrillic',letter_case=None,include_candidates=False):
 from assetlib.search import list_assets
 target=validate_letter(letter,alphabet)
 if letter_case not in (None,'upper','lower'):raise ValueError('letter_case must be upper or lower')
 result=[]
 for row in list_assets(root,include_candidates):
  meta=json.loads(row['metadata'])
  for c in contexts(meta):
   if str(c.get('asset_type','')).casefold() not in ('letter','letter_image'):continue
   if has_letter(c,'letter',alphabet,target) and (letter_case is None or c.get('letter_case') in (letter_case,'both')):
    result.append({'sha':row['sha'],'state':row['state'],'metadata':meta});break
 return sorted(result,key=lambda r:r['sha'])

def object_matches(meta,letter,alphabet):
 target=validate_letter(letter,alphabet)
 for c in contexts(meta):
  if str(c.get('asset_type','')).casefold() in ('letter','letter_image'):continue
  key='contained_letters' if alphabet=='cyrillic' and target in 'ЪЬЫ' else 'initial_letter'
  if has_letter(c,key,alphabet,target):return True
 return False

def fallback(letter,alphabet='cyrillic',letter_case='upper',font_path=None):
 target=validate_letter(letter,alphabet)
 if letter_case not in ('upper','lower'):raise ValueError('invalid case')
 font=Path(font_path) if font_path else None
 return {'kind':'local_font','text':target if letter_case=='upper' else target.lower(),'font_path':str(font) if font else None,'available':bool(font and font.is_file()),'requires_font_verification':True}

def validate_metadata(meta):
 for field in ('topics','objects','contained_letters','educational_tags'):
  if field in meta and (not isinstance(meta[field],list) or not all(isinstance(x,str) for x in meta[field])):raise ValueError('list of strings required')
 alphabet=meta.get('alphabet')
 if any(meta.get(f) for f in ('letter','initial_letter','contained_letters')) and not alphabet:raise ValueError('alphabet required for letter metadata')
 if alphabet is not None and alphabet not in ALPHABETS:raise ValueError('unknown alphabet')
 if alphabet:
  for field in ('letter','initial_letter'):
   if meta.get(field):validate_letter(meta[field],alphabet)
  for letter in meta.get('contained_letters',[]):validate_letter(letter,alphabet)
 if meta.get('letter_case') not in (None,'upper','lower','both'):raise ValueError('invalid letter_case')

def update_metadata(root,sha,patch,context_index=0):
 if not isinstance(patch,dict) or not patch or any(k not in FIELDS for k in patch):raise ValueError('unsupported metadata fields')
 for field in ('topics','objects','contained_letters','educational_tags'):
  if field in patch and (not isinstance(patch[field],list) or not all(isinstance(x,str) for x in patch[field])):raise ValueError('list of strings required')
 db=open_catalog(root)
 try:
  row=db.execute('SELECT metadata FROM assets WHERE sha=?',(sha,)).fetchone()
  if row is None:raise KeyError('unknown asset')
  meta=json.loads(row['metadata']); all_contexts=contexts(meta)
  if not isinstance(context_index,int) or context_index<0 or context_index>=len(all_contexts):raise ValueError('unknown metadata context')
  current=all_contexts[context_index];current.update(patch)
  validate_metadata(current)
  with db:db.execute('UPDATE assets SET metadata=? WHERE sha=?',(json.dumps(meta,ensure_ascii=False),sha))
 finally:db.close()

def render_fallback(letter,font_path,*,alphabet='cyrillic',letter_case='upper',size=256,color=(0,0,0,255)):
 """Render a local-font fallback to an RGBA image; caller verifies font and rights."""
 from PIL import Image,ImageDraw,ImageFont
 if not isinstance(size,int) or not 16<=size<=2048:raise ValueError('size outside allowed range')
 plan=fallback(letter,alphabet,letter_case,font_path)
 if not plan['available']:raise FileNotFoundError('local font unavailable')
 font=ImageFont.truetype(str(font_path),int(size*.72));probe=font.getmask(plan['text']);missing=font.getmask('\u0378')
 if probe.size==missing.size and bytes(probe)==bytes(missing):raise ValueError('font may not contain the requested glyph')
 im=Image.new('RGBA',(size,size),(0,0,0,0));draw=ImageDraw.Draw(im);box=draw.textbbox((0,0),plan['text'],font=font);x=(size-(box[2]-box[0]))/2-box[0];y=(size-(box[3]-box[1]))/2-box[1];draw.text((x,y),plan['text'],font=font,fill=color);return im

def explicit_lesson_letter(description):
 """Extract only explicit Russian 'буква X' mentions; ambiguous inputs stay unknown."""
 import re
 if not isinstance(description,str):raise ValueError('description must be text')
 text=unicodedata.normalize('NFC',description)
 pattern=r'''(?<!\w)букв[а-яё]*\s*[«"']?([А-ЯЁA-Zа-яёa-z])(?![А-ЯЁA-Zа-яёa-z])'''
 found=[]
 for mention in re.finditer(pattern,text,flags=re.IGNORECASE):
  prefix=text[max(0,mention.start()-40):mention.start()]
  if re.search(r'(?<!\w)не(?!\w)',prefix,flags=re.IGNORECASE):return None
  char=mention.group(1)
  alphabet='cyrillic' if char.upper() in ALPHABETS['cyrillic'] else 'latin'
  pair=(alphabet,validate_letter(char,alphabet))
  if pair not in found:found.append(pair)
 if len(found)!=1:return None
 return {'alphabet':found[0][0],'letter':found[0][1]}
