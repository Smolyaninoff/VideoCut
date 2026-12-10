"""Статические сравнения композиций и тем без видеорендера."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont, ImageOps

from kidscut.design import LAYOUTS, THEMES, load_design
from kidscut.sidebar import build_overlay, geometry


def preview(sidebar, source, output):
    size = (720, 720)
    left, top, width, height = geometry(sidebar, size)
    canvas = Image.new('RGBA', size, sidebar.config['background'])
    fit = ImageOps.contain(source.convert('RGB'), (width, height), Image.Resampling.LANCZOS)
    canvas.alpha_composite(fit.convert('RGBA'), (left+(width-fit.width)//2, top+(height-fit.height)//2))
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'overlay.png'
        build_overlay(sidebar, size, path)
        canvas.alpha_composite(Image.open(path).convert('RGBA'), (0,0))
    canvas.convert('RGB').save(output)


def contact(items, output, columns):
    tile, label = 360, 32
    rows = (len(items)+columns-1)//columns
    sheet = Image.new('RGB', (columns*tile, rows*(tile+label)), '#ffffff')
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('Arial Bold.ttf', 20)
    except OSError:
        font = ImageFont.load_default()
    for i, (name, path) in enumerate(items):
        x, y = (i%columns)*tile, (i//columns)*(tile+label)
        with Image.open(path) as image:
            sheet.paste(image.resize((tile,tile), Image.Resampling.LANCZOS), (x,y))
        draw.text((x+8,y+tile+5),name,fill='#222222',font=font)
    sheet.save(output)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',type=Path, help='локальный кадр; по умолчанию синтетический')
    parser.add_argument('--output-dir',type=Path,default=Path('outputs/design_previews'))
    parser.add_argument('--theme',default='winter',choices=THEMES)
    parser.add_argument('--title',default='Развивающее занятие')
    args=parser.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    if args.image:
        with Image.open(args.image) as image:
            source=ImageOps.exif_transpose(image).convert('RGB')
    else:
        source=Image.new('RGB',(480,640),'#cbe4ed')
        draw=ImageDraw.Draw(source)
        draw.rectangle((0,450,480,640),fill='#b9d6ad')
        draw.ellipse((80,100,390,410),fill='#e8ca9c')
        draw.rectangle((145,460,340,570),fill='#ba8c6e')
        draw.text((130,300),'TEST FRAME',fill='#354d5c')
    items=[]
    for name in LAYOUTS:
        path=args.output_dir/f'{name}.png'
        preview(load_design(name,args.theme,args.title),source,path)
        items.append((name,path))
    contact(items,args.output_dir/'layouts_contact.png',3)
    items=[]
    for name in THEMES:
        path=args.output_dir/f'theme_{name}.png'
        preview(load_design('sidebar_center',name,args.title),source,path)
        items.append((name,path))
    contact(items,args.output_dir/'themes_contact.png',4)
    print(args.output_dir / 'layouts_contact.png')
    print(args.output_dir / 'themes_contact.png')


if __name__ == '__main__':
    main()
