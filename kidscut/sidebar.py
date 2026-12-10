"""Подготовка безопасной полосы и заголовка квадратного шаблона."""

from dataclasses import dataclass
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


def load_sidebar(path: Path | None, title: str, orientation: str) -> Sidebar:
    try:
        config = json.loads((path or PRESET).read_text(encoding="utf-8"))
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
        if x + w > config["video_rect"][0]:
            raise ValueError("заголовок пересекает окно видео")
        if not (0.01 <= config["font_min"] <= config["font_max"] <= 0.2):
            raise ValueError("неверный диапазон размера шрифта")
        fonts = config["fonts"]
        if not isinstance(fonts, list) or not fonts or any(
            not isinstance(font, str) or not font or "://" in font for font in fonts
        ):
            raise ValueError("укажите локальные имена или пути к шрифтам")
        if len(title) > 120 or any(ord(char) < 32 and char != "\n" for char in title):
            raise ValueError("название должно содержать до 120 символов")
        if orientation not in {"horizontal", "vertical"}:
            raise ValueError("неизвестная ориентация заголовка")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FFmpegError(f"Ошибка шаблона: {exc}") from exc
    return Sidebar(config, title, orientation)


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
    tx, _, tw, _ = sidebar.config["title_rect"]
    if math.ceil((tx + tw) * width) > left:
        raise FFmpegError("Заголовок пересекает окно видео после округления.")
    return left, top, right - left, bottom - top


def build_overlay(sidebar: Sidebar, size: tuple[int, int], output: Path) -> tuple[int, int, int, int]:
    left, top, video_width, video_height = geometry(sidebar, size)
    width, height = size
    overlay = Image.new("RGBA", (left, height), sidebar.config["sidebar_color"])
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
            stroke = max(1, round(width * 0.0015))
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
                break
        else:
            raise FFmpegError("Название не помещается в полосу. Сократите текст или измените шаблон.")
    overlay.save(output)
    return left, top, video_width, video_height
