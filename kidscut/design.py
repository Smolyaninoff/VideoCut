"""Библиотека независимых композиций и тем поверх существующего sidebar."""
import json
from pathlib import Path
import random

from PIL import Image

from .ffmpeg import FFmpegError
from .sidebar import load_sidebar

ROOT = Path(__file__).parent / 'presets'
LAYOUTS = ('sidebar_vertical', 'sidebar_top', 'sidebar_center', 'festive_frame', 'sidebar_minimal', 'sidebar_collage')
THEMES = ('neutral', 'winter', 'autumn', 'halloween', 'drawing', 'english', 'animals', 'mother_day')


def _read(kind, name, choices):
    if name not in choices:
        raise FFmpegError(f'Неизвестный {kind}: {name}')
    path = ROOT / kind / f'{name}.json'
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        if value.get('schema_version') != 1 or value.get('id') != name:
            raise ValueError('неверная версия или идентификатор')
        return path, value
    except (OSError, ValueError) as exc:
        raise FFmpegError(f'Ошибка конфигурации {kind}: {exc}') from exc


def _intersects(a, b):
    x,y,w,h = a
    X,Y,W,H = b
    return x < X+W and x+w > X and y < Y+H and y+h > Y


def _available(path, illustrations):
    result = []
    root = path.parent.resolve()
    for item in illustrations:
        try:
            target = (root / item['path']).resolve()
            if not target.is_relative_to(root) or target.suffix.lower() != '.png' or target.stat().st_size > 32*1024*1024:
                continue
            with Image.open(target) as image:
                if image.format != 'PNG' or image.width * image.height > 16_000_000 or getattr(image, 'n_frames', 1) != 1:
                    continue
                image.verify()
            result.append(item)
        except (OSError, ValueError, KeyError, TypeError, Image.DecompressionBombError):
            continue
    return result


def choose_layout(title, count, preferred, aspect=None, topic='', tags=(), seed=None):
    """Детерминированные правила; seed разнообразит близкие варианты, ML не используется."""
    scores = {name: 0 for name in LAYOUTS}
    for name in preferred:
        if name in scores:
            scores[name] += 2
    if count == 0:
        return 'sidebar_minimal', 'нет доступных иллюстраций'
    if len(title) > 24:
        scores['sidebar_vertical'] += 3
        scores['sidebar_minimal'] += 2
    if count >= 3:
        scores['sidebar_collage'] += 2
        scores['festive_frame'] += 1
    if aspect is not None and aspect > 1:
        scores['festive_frame'] += 2
    if topic and any(tag.casefold() in topic.casefold() for tag in tags):
        for name in preferred:
            if name in scores:
                scores[name] += 1
    best = max(scores.values())
    options = [name for name in LAYOUTS if scores[name] >= best - (1 if seed is not None else 0)]
    selected = random.Random(seed).choice(options) if seed is not None else options[0]
    return selected, f'правила: длина={len(title)}, иллюстраций={count}, ориентация={"альбомная" if aspect and aspect > 1 else "портретная или неизвестна"}, тема и предпочтения; seed={seed}'


def _contrast_color(text, background):
    def lum(hexcolor):
        v = [int(hexcolor[i:i+2],16)/255 for i in (1,3,5)]
        v = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in v]
        return .2126*v[0]+.7152*v[1]+.0722*v[2]
    def ratio(a,b):
        a,b = sorted((lum(a),lum(b)))
        return (b+.05)/(a+.05)
    if ratio(text, background) >= 4.5:
        return text
    return max(('#000000','#ffffff'), key=lambda c:ratio(c,background))


def load_design(layout, theme, title, *, subtitle='', seed=None, aspect=None, topic=''):
    theme_path, style = _read('themes', theme, THEMES)
    available = _available(theme_path, style.get('illustrations', []))
    reason = 'явный выбор'
    if layout == 'auto':
        layout, reason = choose_layout(title + subtitle, len(available), style.get('preferred_layouts', []), aspect, topic, style.get('tags', []), seed)
    _, geometry = _read('layouts', layout, LAYOUTS)
    video, title_rect = geometry['video_rect'], geometry['title_rect']
    if _intersects(video, title_rect):
        raise FFmpegError('Заголовок пересекает видео')
    slots = geometry['slots']
    for i, slot in enumerate(slots):
        rect = slot['rect']
        if _intersects(rect, video) or _intersects(rect, title_rect) or any(_intersects(rect, other['rect']) for other in slots[:i]):
            raise FFmpegError('Слоты композиции пересекаются')
    if len(title) > 120 or len(subtitle) > 60:
        raise FFmpegError('Название или подзаголовок слишком длинны')
    display_title = '\n'.join(x for x in (title, subtitle) if x)
    config = {k:style[k] for k in ('background','sidebar_color','secondary_color','text_color','stroke_color','fonts','font_min','font_max','background_pattern')}
    config.update(schema_version=1, name='sidebar', video_rect=video, title_rect=title_rect)
    config['text_color'] = _contrast_color(config['text_color'], config['sidebar_color'])
    config['stroke_width'] = style.get('stroke_width', .0015)
    assets = []
    if style.get('frame') and layout != 'sidebar_minimal':
        assets.append({'kind':'frame','path':style['frame'], 'rect': geometry['frame_slot'], 'z':0})
    for slot, item in zip(slots, available):
        assets.append({'kind':'sticker','path':item['path'],'asset_id':item['id'],'slot':slot['id'],'rect':slot['rect'],'z':1})
    config['assets'] = assets
    meta = {'id':layout,'version':geometry['schema_version'],'theme':theme,'seed':seed,'selection_reason':reason,
            'geometry':geometry,'title':title,'subtitle':subtitle,'topic':topic,
            'missing_assets':len(style.get('illustrations', []))-len(available),
            'unfilled_required_slots':[s['id'] for s in slots[len(available):] if s.get('required')]}
    return load_sidebar(theme_path, display_title, geometry['orientation'], config_override=config, design=meta)
