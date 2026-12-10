"""Измерение пиков RSS потокового слоя на локальном синтетическом видео."""
import argparse
import json
from pathlib import Path
import resource
import time

from kidscut.animations import prepare_layers, render_layers
from kidscut.design import load_design
from kidscut.ffmpeg import FFmpeg


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seconds',type=int,required=True)
    p.add_argument('--directory',type=Path,default=Path('outputs/animation_benchmark'))
    args=p.parse_args(); root=args.directory.resolve(); root.mkdir(parents=True,exist_ok=True)
    if args.seconds <= 0 or args.seconds > 180: raise ValueError('seconds должен быть от 1 до 180')
    source=root/'source.mp4'
    if not source.is_file(): raise FileNotFoundError('Сначала создайте source.mp4 (720×720, 30 fps) в каталоге benchmark')
    manifest=root/'base.ffconcat'; manifest.write_text('ffconcat version 1.0\nfile source.mp4\n')
    sidebar=load_design('sidebar_center','winter','Проверка')
    layers=prepare_layers(None,sidebar,'subtle',42,args.seconds,print)
    before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    started=time.perf_counter()
    render_layers(FFmpeg(),manifest,root/f'bench_{args.seconds}.mp4',args.seconds*30,(720,720),layers,sidebar,'subtle','libx264',2)
    result={'seconds':args.seconds,'render_seconds':round(time.perf_counter()-started,2),
            'self_peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            'self_peak_before_bytes':before,'child_peak_rss_bytes':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            'platform_note':'macOS ru_maxrss bytes; child peak is not combined simultaneous RSS'}
    (root/f'bench_{args.seconds}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__': main()
