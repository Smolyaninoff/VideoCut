"""Быстрые синтетические ролики эффектов без исходников занятия."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from kidscut.animations import prepare_layers, render_layers
from kidscut.design import load_design
from kidscut.ffmpeg import FFmpeg
from kidscut.render import render

EFFECTS = ('snow','hearts','leaves','stars','confetti','fade','sway')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-dir',type=Path,default=Path('outputs/animation_previews'))
    p.add_argument('--effect',choices=EFFECTS,help='только выбранный эффект')
    p.add_argument('--duration',type=int,default=6,choices=range(5,11))
    p.add_argument('--seed',type=int,default=42)
    args=p.parse_args(); args.output_dir.mkdir(parents=True,exist_ok=True)
    ff=FFmpeg(); sidebar=load_design('sidebar_center','neutral','Пример')
    with TemporaryDirectory() as tmp:
        work=Path(tmp)
        source=work/'source.mp4'
        ff.encode('-y','-f','lavfi','-i',f'testsrc2=s=160x240:r=30:d={args.duration}',
                  '-c:v','libx264','-threads','2','-preset','ultrafast',source)
        base=work/'base.mp4'
        render(ff,[source],None,base,(360,360),None,'cpu',2,lambda x:print(x),
               sidebar=sidebar,detect_overlap=False,effects_intensity='off')
        manifest=work/'base.ffconcat'; manifest.write_text('ffconcat version 1.0\nfile base.mp4\n')
        shutil.copyfile(Path('kidscut/presets/themes/assets/neutral_1.png'),work/'sticker.png')
        for name in ([args.effect] if args.effect else EFFECTS):
            spec={'kind':name,'seed':args.seed,'start_time':0,'end_time':args.duration}
            if name in ('fade','sway'):
                spec.update(kind='asset',path='sticker.png',position=[.035,.04,.18,.25],
                            fade_in=1.5,fade_out=1.5,motion='sway' if name=='sway' else 'none')
            config=work/'effects.json';config.write_text(json.dumps({'version':1,'layers':[spec]}))
            layers=prepare_layers(config,sidebar,'normal',args.seed,args.duration,print)
            output=args.output_dir/f'{name}.mp4'
            render_layers(ff,manifest,output,args.duration*30,(360,360),layers,sidebar,'normal','libx264',2)
            print(output)


if __name__=='__main__': main()
