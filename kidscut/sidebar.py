"""Подготовка безопасной полосы и заголовка квадратного шаблона."""

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont

from .ffmpeg import FFmpegError

PRESET = Path(__file__).parent / "presets" / "sidebar.json"


@dataclass(frozen=True)
class Sidebar:
    config: dict
    title: str
    orientation: str
    asset_root: Path = PRESET.parent
    design: dict | None = None


def load_sidebar(path: Path | None, title: str, orientation: str, *, config_override=None, design=None) -> Sidebar:
    try:
        config = config_override if config_override is not None else json.loads((path or PRESET).read_text(encoding="utf-8"))
        if config["schema_version"] != 1 or config["name"] != "sidebar":
            raise ValueError("неизвестная версия или название шаблона")
        for field in ("background", "sidebar_color", "text_color", "stroke_color"):
            if not isinstance(config[field], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", config[field]):
                raise ValueError(f"{field} должен быть цветом #RRGGBB")
        for field in ("video_rect", "title_rect"):
            rect = config[field]
            if not isinstance(rect, list) or len(rect) != 4:
                raise ValueError(f"{field} должен содержать четыре координаты")
            if any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) for value in rect):
                raise ValueError(f"{field} содержит неверные координаты")
            x, y, w, h = rect
            if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1 or y + h > 1:
                raise ValueError(f"{field} выходит за границы холста")
        x, y, w, h = config["title_rect"]
        vx, vy, vw, vh = config["video_rect"]
        if x < vx + vw and x + w > vx and y < vy + vh and y + h > vy:
            raise ValueError("заголовок пересекает окно видео")
        if not (0.01 <= config["font_min"] <= config["font_max"] <= 0.2):
            raise ValueError("неверный диапазон размера шрифта")
        fonts = config["fonts"]
        if not isinstance(fonts, list) or not fonts or any(
            not isinstance(font, str) or not font or "://" in font for font in fonts
        ):
            raise ValueError("укажите локальные имена или пути к шрифтам")
        if len(title) > (181 if design else 120) or any(ord(char) < 32 and char != "\n" for char in title):
            raise ValueError("название или подзаголовок слишком длинны")
        if orientation not in {"horizontal", "vertical"}:
            raise ValueError("неизвестная ориентация заголовка")
        assets = config.get("assets", [])
        if not isinstance(assets, list) or len(assets) > 32:
            raise ValueError("assets должен быть списком максимум из 32 элементов")
        for asset in assets:
            if not isinstance(asset, dict) or asset.get("kind") not in {"background", "frame", "sticker"}:
                raise ValueError("неверный тип ассета")
            name = asset.get("path")
            if not isinstance(name, str) or not name or Path(name).is_absolute() or "://" in name or Path(name).suffix.lower() != ".png":
                raise ValueError("ассет должен быть локальным PNG относительно шаблона")
            rect = asset.get("rect")
            if not isinstance(rect, list) or len(rect) != 4 or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in rect):
                raise ValueError("неверные координаты ассета")
            x, y, w, h = rect
            if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1 or y + h > 1:
                raise ValueError("ассет выходит за границы холста")
            for key, default, low, high in (("opacity", 1, 0, 1), ("rotation", 0, -360, 360), ("z", 0, -1000, 1000)):
                value = asset.get(key, default)
                if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not low <= value <= high:
                    raise ValueError(f"неверное значение {key}")
            root = (path or PRESET).resolve().parent
            if not (root / name).resolve().is_relative_to(root):
                raise ValueError("путь ассета выходит из каталога шаблона")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FFmpegError(f"Ошибка шаблона: {exc}") from exc
    return Sidebar(config, title, orientation, (path or PRESET).resolve().parent, design)


def geometry(sidebar: Sidebar, size: tuple[int, int]) -> tuple[int, int, int, int]:
    width, height = size
    x, y, w, h = sidebar.config["video_rect"]
    left = round(x * width / 2) * 2
    top = round(y * height / 2) * 2
    right = round((x + w) * width / 2) * 2
    bottom = round((y + h) * height / 2) * 2
    if left < 2 or right > width or bottom > height or right - left < 2 or bottom - top < 2:
        raise FFmpegError("Окно видео слишком мало для заданного разрешения.")
    # Avoid a one-pixel overlap introduced by chroma-aligned rounding.
    tx, ty, tw, th = sidebar.config["title_rect"]
    if (math.floor(tx * width) < right and math.ceil((tx + tw) * width) > left
            and math.floor(ty * height) < bottom and math.ceil((ty + th) * height) > top):
        raise FFmpegError("Заголовок пересекает окно видео после округления.")
    return left, top, right - left, bottom - top


def build_overlay(sidebar: Sidebar, size: tuple[int, int], output: Path, *, warn=lambda _: None, used_assets=None, font_info=None) -> tuple[int, int, int, int]:
    left, top, video_width, video_height = geometry(sidebar, size)
    width, height = size
    assets = sidebar.config.get("assets", [])
    overlay = Image.new("RGBA", (width if assets or sidebar.design else left, height), sidebar.config["background"])
    ImageDraw.Draw(overlay).rectangle((0, 0, left - 1, height), fill=sidebar.config["sidebar_color"])
    if sidebar.design:
        start = tuple(bytes.fromhex(sidebar.config["sidebar_color"][1:]))
        end = tuple(bytes.fromhex(sidebar.config["secondary_color"][1:]))
        draw = ImageDraw.Draw(overlay)
        for row in range(height):
            t = row / max(1, height - 1)
            draw.line((0, row, left - 1, row), fill=tuple(round(a * (1-t) + b*t) for a,b in zip(start,end)) + (255,))
        if sidebar.config.get("background_pattern") == "dots":
            tx, ty, tw, th = sidebar.config["title_rect"]
            for px in range(round(width * .025), left, max(8, round(width * .045))):
                for py in range(round(height * .025), height, max(8, round(height * .045))):
                    if tx * width <= px <= (tx+tw)*width and ty*height <= py <= (ty+th)*height:
                        continue
                    radius = max(1, round(width * .003))
                    draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=sidebar.config["background"])
        tx, ty, tw, th = sidebar.config["title_rect"]
        draw.rectangle((math.floor(tx*width), math.floor(ty*height),
                        math.ceil((tx+tw)*width)-1, math.ceil((ty+th)*height)-1),
                       fill=sidebar.config["sidebar_color"])
    if assets or sidebar.design:
        tx, ty, tw, th = sidebar.config["title_rect"]
        for asset in sorted(assets, key=lambda a: a.get("z", 0)):
            path = (sidebar.asset_root / asset["path"]).resolve()
            try:
                if not path.is_relative_to(sidebar.asset_root):
                    raise ValueError("путь вне каталога шаблона")
                if path.stat().st_size > 32 * 1024 * 1024:
                    raise ValueError("PNG превышает 32 МиБ")
                content = path.read_bytes()
                from io import BytesIO
                with Image.open(BytesIO(content)) as opened:
                    if opened.format != "PNG" or opened.width * opened.height > 16_000_000 or getattr(opened, "n_frames", 1) != 1:
                        raise ValueError("ожидается статический PNG размером не более 16 Мп")
                    image = opened.convert("RGBA")
                x, y, w, h = asset["rect"]
                box = (max(1, round(w * width)), max(1, round(h * height)))
                scale = min(box[0] / image.width, box[1] / image.height)
                image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
                image = image.rotate(asset.get("rotation", 0), resample=Image.Resampling.BICUBIC, expand=True)
                image.thumbnail(box, Image.Resampling.LANCZOS)
                image.putalpha(image.getchannel("A").point(lambda a: round(a * asset.get("opacity", 1))))
                layer = Image.new("RGBA", (width, height))
                px = round(x * width) + (box[0] - image.width) // 2
                py = round(y * height) + (box[1] - image.height) // 2
                layer.alpha_composite(image, (px, py))
                mask = layer.getchannel("A")
                draw = ImageDraw.Draw(mask)
                draw.rectangle((left, top, left + video_width - 1, top + video_height - 1), fill=0)
                draw.rectangle((math.floor(tx * width), math.floor(ty * height), math.ceil((tx + tw) * width) - 1, math.ceil((ty + th) * height) - 1), fill=0)
                layer.putalpha(mask)
                overlay.alpha_composite(layer)
                if used_assets is not None:
                    used_assets.append({**asset, "sha256": hashlib.sha256(content).hexdigest()})
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                warn(f"Ассет «{asset['path']}» недоступен или повреждён: {exc}. Продолжаем без него.")
        alpha = overlay.getchannel("A")
        ImageDraw.Draw(alpha).rectangle((left, top, left + video_width - 1, top + video_height - 1), fill=0)
        overlay.putalpha(alpha)
    text = sidebar.title.strip()
    if text:
        x, y, w, h = sidebar.config["title_rect"]
        box_x, box_y = round(x * width), round(y * height)
        box_w, box_h = math.floor(w * width), math.floor(h * height)
        if sidebar.orientation == "vertical":
            available_width, available_height = box_h, box_w
        else:
            available_width, available_height = box_w, box_h
        draw = ImageDraw.Draw(overlay)
        font_name = None
        for candidate in sidebar.config["fonts"]:
            try:
                ImageFont.truetype(candidate, max(1, round(width * 0.03)))
                font_name = candidate
                break
            except OSError:
                continue
        if font_name is None:
            raise FFmpegError("Шрифт не найден. Укажите установленный кириллический шрифт в конфигурации шаблона.")
        for font_size in range(round(sidebar.config["font_max"] * width), max(1, math.ceil(sidebar.config["font_min"] * width)) - 1, -1):
            font = ImageFont.truetype(font_name, font_size)
            stroke = max(1, round(width * sidebar.config.get("stroke_width", 0.0015)))
            lines = []
            for paragraph in text.split("\n"):
                line = ""
                for word in paragraph.split():
                    candidate = f"{line} {word}".strip()
                    if draw.textbbox((0, 0), candidate, font=font, stroke_width=stroke)[2] > available_width:
                        if line:
                            lines.append(line)
                        line = word
                    else:
                        line = candidate
                lines.append(line)
            content = "\n".join(lines)
            bbox = draw.multiline_textbbox((0, 0), content, font=font, stroke_width=stroke, spacing=stroke * 2, align="center")
            bbox = (math.floor(bbox[0]), math.floor(bbox[1]), math.ceil(bbox[2]), math.ceil(bbox[3]))
            text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            if text_w <= available_width and text_h <= available_height:
                text_layer = Image.new("RGBA", (text_w, text_h), (0, 0, 0, 0))
                ImageDraw.Draw(text_layer).multiline_text(
                    (-bbox[0], -bbox[1]), content, font=font, fill=sidebar.config["text_color"],
                    stroke_width=stroke, stroke_fill=sidebar.config["stroke_color"],
                    spacing=stroke * 2, align="center",
                )
                if sidebar.orientation == "vertical":
                    text_layer = text_layer.transpose(Image.Transpose.ROTATE_90)
                px = box_x + (box_w - text_layer.width) // 2
                py = box_y + (box_h - text_layer.height) // 2
                overlay.alpha_composite(text_layer, (px, py))
                if font_info is not None:
                    font_info.update(name=font_name, size_pixels=font_size, stroke_pixels=stroke,
                                     text_color=sidebar.config["text_color"], stroke_color=sidebar.config["stroke_color"])
                break
        else:
            raise FFmpegError("Название не помещается в полосу. Сократите текст или измените шаблон.")
    overlay.save(output)
    return left, top, video_width, video_height
