"""Потоковые декоративные слои на общем таймлайне монтажа."""
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageStat

from .ffmpeg import FPS, FFmpegError, encoder_args

RATE = 15
MAX_SIDE = 360
KINDS = {'snow', 'hearts', 'leaves', 'stars', 'confetti', 'asset'}
THEME_EFFECTS = {'winter': 'snow', 'autumn': 'leaves', 'mother_day': 'hearts', 'halloween': 'stars'}


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'неверное значение {name}')
    return value


def _path(root, name, extensions):
    if not isinstance(name, str) or not name or '://' in name or Path(name).is_absolute():
        raise ValueError('путь должен быть локальным и относительным')
    path = (root / name).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in extensions:
        raise ValueError('путь выходит из каталога конфигурации или формат не поддерживается')
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('файл анимации превышает 32 МиБ')
    return path


def _brightness(image):
    sample=image.convert('RGBA').resize((16,16),Image.Resampling.BOX)
    return ImageStat.Stat(ImageChops.multiply(sample.convert('L'),sample.getchannel('A'))).mean[0] / 255


class AnimatedAsset:
    """Pillow декодирует отдельные кадры по запросу; кеш ограничен восемью кадрами."""
    def __init__(self, layer, root):
        root = root.resolve()
        self.images = []
        self.image = None
        self.cache = OrderedDict()
        self.durations = []
        self.hashes = []
        self.brightness = []
        if 'frames' in layer:
            names = layer['frames']
            if not isinstance(names, list) or not 1 <= len(names) <= 150:
                raise ValueError('последовательность должна содержать 1–150 PNG')
            self.images = [_path(root, n, {'.png'}) for n in names]
            frame_duration = _number(layer.get('frame_duration', .1), 'frame_duration', 1/100, 10)
            self.durations = [frame_duration] * len(names)
            for path in self.images:
                with Image.open(path) as image:
                    if image.format != 'PNG' or max(image.width,image.height) > 512 or getattr(image, 'n_frames', 1) != 1:
                        raise ValueError('ожидается статический PNG не более 512×512')
                    image.load()
                    self.brightness.append(_brightness(image))
                self.hashes.append(hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            path = _path(root, layer.get('path'), {'.gif', '.webp', '.png'})
            self.image = Image.open(path)
            if self.image.format not in {'GIF', 'WEBP', 'PNG'} or max(self.image.width,self.image.height) > 512:
                raise ValueError('неподдерживаемое изображение или размер более 512×512')
            count = getattr(self.image, 'n_frames', 1)
            if count > 150:
                raise ValueError('анимация содержит более 150 кадров')
            for index in range(count):
                self.image.seek(index)
                self.image.load()
                self.durations.append(max(.01, float(self.image.info.get('duration', 100)) / 1000))
                self.brightness.append(_brightness(self.image))
            self.image.seek(0)
            self.hashes = [hashlib.sha256(path.read_bytes()).hexdigest()]
        self.ends = []
        for duration in self.durations:
            self.ends.append(duration + (self.ends[-1] if self.ends else 0))
        if self.ends[-1] > 10:
            raise ValueError('длина анимационного цикла превышает 10 с')

    def close(self):
        if getattr(self, 'image', None) is not None:
            self.image.close()
            self.image = None

    def __del__(self):
        self.close()

    def frame(self, elapsed, loop, box, rotation):
        if elapsed < 0 or (not loop and elapsed >= self.ends[-1]):
            return None
        elapsed = elapsed % self.ends[-1] if loop else elapsed
        index = min(bisect_right(self.ends, elapsed), len(self.ends)-1)
        key = (index, box, rotation)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if self.image is not None:
            self.image.seek(index)
            frame = self.image.convert('RGBA')
        else:
            with Image.open(self.images[index]) as image:
                frame = image.convert('RGBA')
        scale = min(box[0]/frame.width, box[1]/frame.height)
        frame = frame.resize((max(1,round(frame.width*scale)), max(1,round(frame.height*scale))), Image.Resampling.LANCZOS)
        frame = frame.rotate(rotation, Image.Resampling.BICUBIC, expand=True)
        frame.thumbnail(box, Image.Resampling.LANCZOS)
        self.cache[key] = frame
        if len(self.cache) > 8:
            self.cache.popitem(last=False)
        return frame


@dataclass
class Layer:
    spec: dict
    asset: AnimatedAsset | None = None


def prepare_layers(config_path, sidebar, intensity, seed, duration, warn, allow_video=False):
    if intensity not in {'off','subtle','normal'}:
        raise FFmpegError('Неизвестная интенсивность анимации')
    if intensity == 'off':
        return []
    root = Path.cwd().resolve()
    if config_path:
        config_path = config_path.resolve()
        root = config_path.parent
        try:
            data = json.loads(config_path.read_text(encoding='utf-8'))
            if data.get('version') != 1 or not isinstance(data.get('layers'), list):
                raise ValueError('ожидается version 1 и список layers')
            entries = data['layers']
            if len(entries) > 24:
                raise ValueError('не более 24 анимационных слоёв')
        except (OSError, ValueError, TypeError) as exc:
            raise FFmpegError(f'Ошибка конфигурации анимаций: {exc}') from exc
    else:
        theme = sidebar.design.get('theme') if sidebar and sidebar.design else None
        effect = THEME_EFFECTS.get(theme)
        entries = [{'kind':effect}] if effect else []
    layers=[]
    for i, original in enumerate(entries):
        try:
            if not isinstance(original, dict):
                raise ValueError('слой должен быть объектом')
            spec = dict(original)
            kind = spec.get('kind')
            if kind not in KINDS:
                raise ValueError('неизвестный тип анимации')
            start = _number(spec.get('start_time', 0), 'start_time', 0, 86400)
            end = _number(spec.get('end_time', duration), 'end_time', 0, 86400)
            if end <= start:
                raise ValueError('end_time должен быть больше start_time')
            if start >= duration:
                raise ValueError('слой начинается за пределами ролика')
            default_position = [0,0,sidebar.config['video_rect'][0],1] if sidebar and not allow_video else [0,0,1,1]
            position = spec.get('position', default_position)
            if 'slot' in spec:
                if not sidebar or not sidebar.design:
                    raise ValueError('именованный слот требует композицию библиотеки')
                position = next((x['rect'] for x in sidebar.design['geometry']['slots'] if x['id'] == spec['slot']), None)
            if not isinstance(position, list) or len(position) != 4:
                raise ValueError('position должен быть [x,y,w,h]')
            x,y,w,h = [_number(v, 'position', 0, 1) for v in position]
            if w <= 0 or h <= 0 or x+w > 1 or y+h > 1:
                raise ValueError('позиция выходит за пределы холста')
            loop=spec.get('loop', True)
            if not isinstance(loop, bool):
                raise ValueError('loop должен быть boolean')
            motion=spec.get('motion', 'none')
            if motion not in {'none', 'sway'}:
                raise ValueError('неизвестное движение')
            layer_seed=spec.get('seed',seed+i)
            if isinstance(layer_seed,bool) or not isinstance(layer_seed,int) or abs(layer_seed)>2**53:
                raise ValueError('seed должен быть целым числом')
            video=spec.get('allow_video',allow_video)
            if not isinstance(video,bool):
                raise ValueError('allow_video должен быть boolean')
            video = video and allow_video
            count=spec.get('particle_count', 9 if intensity=='subtle' else 17)
            if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 40:
                raise ValueError('particle_count должен быть от 1 до 40')
            color=spec.get('color')
            if color is not None and (not isinstance(color,str) or len(color)!=7 or color[0]!='#' or any(c not in '0123456789abcdefABCDEF' for c in color[1:])):
                raise ValueError('color должен быть #RRGGBB')
            spec.update(kind=kind, start_time=start, end_time=min(end,duration), position=position,
                        scale=_number(spec.get('scale',1), 'scale', .05, 2),
                        rotation=_number(spec.get('rotation',0), 'rotation', -360, 360),
                        opacity=_number(spec.get('opacity', .65 if intensity=='subtle' else .8), 'opacity', 0, 1),
                        loop=loop, z_index=_number(spec.get('z_index',0), 'z_index', -1000, 1000),
                        seed=layer_seed, fade_in=_number(spec.get('fade_in',.5), 'fade_in', 0, 60),
                        fade_out=_number(spec.get('fade_out',.5), 'fade_out', 0, 60),
                        motion=motion, allow_video=video, particle_count=count,
                        speed=_number(spec.get('speed',.035), 'speed', .005, .15))
            if video:
                spec['opacity'] = min(spec['opacity'], .35)
            asset = AnimatedAsset(spec, root) if kind == 'asset' else None
            if asset:
                pairs=list(zip(range(len(asset.brightness)-1),range(1,len(asset.brightness))))
                if loop and len(asset.brightness)>1:
                    pairs.append((len(asset.brightness)-1,0))
                if any(abs(asset.brightness[a]-asset.brightness[b]) > .45 and min(asset.durations[a],asset.durations[b]) < .25 for a,b in pairs):
                    asset.close()
                    raise ValueError('обнаружено резкое высококонтрастное мигание')
                spec['sha256'] = asset.hashes
            layers.append(Layer(spec,asset))
        except (OSError, ValueError, TypeError, KeyError, Image.DecompressionBombError) as exc:
            warn(f'Анимационный слой {i+1} пропущен: {exc}')
    return sorted(layers, key=lambda x:x.spec['z_index'])


def _particles(layer, canvas, time, intensity):
    s=layer.spec; width,height=canvas.size; x,y,w,h=s['position']
    left,top,bw,bh=x*width,y*height,w*width,h*height
    draw=ImageDraw.Draw(canvas)
    count=s['particle_count']
    rng=random.Random(s['seed'])
    color={'snow':(255,255,255), 'hearts':(224,105,145), 'leaves':(199,109,57),
           'stars':(242,192,87),'confetti':(134,164,218)}[s['kind']]
    if s.get('color'):
        color=tuple(bytes.fromhex(s['color'][1:]))
    for _ in range(count):
        px=rng.random(); phase=rng.random(); speed=s['speed']*(.75+rng.random()*.5); drift=rng.random()*math.tau
        xx=left+bw*((px+.025*math.sin(time*.7+drift))%1)
        progress=phase+(time*speed if s['kind']!='hearts' else -time*speed)
        if not s['loop'] and not 0 <= progress < 1:
            continue
        yy=top+bh*(progress%1)
        if s['rotation']:
            angle=math.radians(s['rotation']); cx=left+bw/2; cy=top+bh/2
            dx,dy=xx-cx,yy-cy
            xx=cx+dx*math.cos(angle)-dy*math.sin(angle)
            yy=cy+dx*math.sin(angle)+dy*math.cos(angle)
        radius=max(1,round(min(width,height)*(.005+rng.random()*.006)*s['scale']))
        rgba=color+(220,)
        if s['kind']=='snow': draw.ellipse((xx-radius,yy-radius,xx+radius,yy+radius),fill=rgba)
        elif s['kind']=='hearts':
            draw.ellipse((xx-radius,yy-radius,xx,yy),fill=rgba);draw.ellipse((xx,yy-radius,xx+radius,yy),fill=rgba)
            draw.polygon(((xx-radius,yy-radius/3),(xx+radius,yy-radius/3),(xx,yy+radius)),fill=rgba)
        elif s['kind']=='leaves': draw.ellipse((xx-radius,yy-radius/2,xx+radius,yy+radius/2),fill=rgba)
        elif s['kind']=='stars':
            draw.line((xx-radius,yy,xx+radius,yy),fill=rgba,width=2);draw.line((xx,yy-radius,xx,yy+radius),fill=rgba,width=2)
        else: draw.rectangle((xx-radius,yy-radius/2,xx+radius,yy+radius/2),fill=rgba)


def make_frame(layers, time, size, sidebar, intensity):
    width,height=size
    result=Image.new('RGBA',size)
    for layer in layers:
        s=layer.spec; elapsed=time-s['start_time']; duration=s['end_time']-s['start_time']
        if elapsed < 0 or elapsed >= duration: continue
        fade=min(1., elapsed/s['fade_in'] if s['fade_in'] else 1., (duration-elapsed)/s['fade_out'] if s['fade_out'] else 1.)
        alpha=max(0.,min(1.,fade*s['opacity']))
        if not alpha: continue
        image=Image.new('RGBA',size)
        if layer.asset:
            x,y,w,h=s['position']; box=(max(1,round(w*width*s['scale'])),max(1,round(h*height*s['scale'])))
            frame=layer.asset.frame(elapsed,s['loop'],box,s['rotation'])
            if frame is None: continue
            sway=math.sin(elapsed*1.2)*min(width,height)*.006 if s['motion']=='sway' else 0
            px=round(x*width+(w*width-frame.width)/2+sway);py=round(y*height+(h*height-frame.height)/2)
            image.alpha_composite(frame,(px,py))
        else:
            _particles(layer,image,elapsed,intensity)
        mask=image.getchannel('A').point(lambda a: round(a*alpha))
        x,y,w,h=s['position']
        bounds=Image.new('L',size)
        ImageDraw.Draw(bounds).rectangle((math.floor(x*width),math.floor(y*height),math.ceil((x+w)*width)-1,math.ceil((y+h)*height)-1),fill=255)
        mask=ImageChops.multiply(mask,bounds)
        if sidebar:
            from .sidebar import geometry
            left,top,vw,vh=geometry(sidebar,size)
            draw=ImageDraw.Draw(mask)
            if not s['allow_video']:
                draw.rectangle((left-4,top-4,left+vw+3,top+vh+3),fill=0)
            tx,ty,tw,th=sidebar.config['title_rect']
            draw.rectangle((math.floor(tx*width)-4,math.floor(ty*height)-4,math.ceil((tx+tw)*width)+3,math.ceil((ty+th)*height)+3),fill=0)
        elif not s['allow_video']:
            mask=Image.new('L',size)
        image.putalpha(mask)
        result.alpha_composite(image)
    if any(layer.spec['allow_video'] for layer in layers):
        alpha=result.getchannel('A')
        if sidebar:
            from .sidebar import geometry
            left,top,vw,vh=geometry(sidebar,size)
            rect=(left,top,left+vw,top+vh)
        else:
            rect=(0,0,width,height)
        alpha.paste(alpha.crop(rect).point(lambda a: min(a,89)),rect)
        result.putalpha(alpha)
    return result


def render_layers(ff, manifest, output, frames, size, layers, sidebar, intensity, encoder, threads):
    """Отправляет 15 fps RGBA в FFmpeg, не сохраняя последовательность на диск."""
    ratio=min(1.,MAX_SIDE/max(size)); low=(max(2,round(size[0]*ratio/2)*2),max(2,round(size[1]*ratio/2)*2))
    filtergraph=f'[1:v]scale={size[0]}:{size[1]}:flags=bilinear[fx];[0:v][fx]overlay=0:0:eof_action=repeat:format=auto,format=yuv420p[v]'
    command=[str(ff.ffmpeg),'-hide_banner','-loglevel','error','-xerror','-y',
             '-filter_complex_threads',str(threads),'-f','concat','-safe','1','-protocol_whitelist','file','-i',str(manifest),
             '-f','rawvideo','-pixel_format','rgba','-video_size',f'{low[0]}x{low[1]}','-framerate',str(RATE),'-i','pipe:0',
             '-filter_complex',filtergraph,'-map','[v]','-an','-frames:v',str(frames),*map(str,encoder_args(encoder,size,threads)),
             '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv',str(output)]
    with tempfile.TemporaryFile() as errors:
        try:
            process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=errors)
            try:
                for index in range(math.ceil(frames*RATE/FPS)):
                    process.stdin.write(make_frame(layers,index/RATE,low,sidebar,intensity).tobytes())
                process.stdin.close()
                code=process.wait(timeout=max(300,frames//FPS*30))
            except BaseException:
                process.kill(); process.wait()
                raise
            if code:
                errors.seek(0); detail=errors.read(2048).decode('utf-8','replace')
                raise FFmpegError(f'Ошибка анимационного слоя: {detail}')
        except (OSError, subprocess.SubprocessError) as exc:
            raise FFmpegError(f'Не удалось обработать анимацию: {exc}') from exc
