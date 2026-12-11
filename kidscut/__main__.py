"""Команды doctor и render."""

import argparse
from pathlib import Path
import platform
import sys

from .ffmpeg import CPU, FPS, SIZES, FFmpeg, FFmpegError, run
from .render import render


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="KidsCut: локальный вертикальный видеомонтаж.")
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser("doctor", help="проверить инструменты и кодировщики")
    edit = commands.add_parser("render", help="смонтировать фото и клипы по порядку аргументов")
    for command in (doctor, edit):
        command.add_argument("--quality", choices=SIZES, default="full")
        command.add_argument("--threads", type=int, default=6)
    edit.add_argument("--seconds", type=float, help="целевая длительность в секундах")
    edit.add_argument("--duration-mode", choices=("auto", "full"), default="auto")
    edit.add_argument("--encoder", choices=("cpu", "auto"), default="cpu")
    edit.add_argument("--music", type=Path)
    edit.add_argument("--no-overlap", action="store_true", help="сохранить перекрытия между видео")
    edit.add_argument("--profile", choices=("square_vk", "vertical"))
    edit.add_argument("--layout", choices=("sidebar", "auto", "sidebar_vertical", "sidebar_top", "sidebar_center", "festive_frame", "sidebar_minimal", "sidebar_collage"))
    edit.add_argument("--title", default=None, help="заголовок в левой полосе")
    edit.add_argument("--title-orientation", choices=("horizontal", "vertical"), default="horizontal")
    edit.add_argument("--template", type=Path, help="путь к JSON-конфигурации sidebar")
    edit.add_argument("--theme", choices=("neutral", "winter", "autumn", "halloween", "drawing", "english", "animals", "mother_day"))
    edit.add_argument("--subtitle", default="", help="подзаголовок, например возрастная группа")
    edit.add_argument("--topic", default="", help="необязательная тема занятия для выбора композиции")
    edit.add_argument("--seed", type=int, help="seed воспроизводимого выбора композиции")
    edit.add_argument("--effects", choices=("off", "subtle", "normal"), default="subtle", help="интенсивность анимации")
    edit.add_argument("--animations", type=Path, help="локальный JSON анимационных слоёв")
    edit.add_argument("--effects-seed", type=int, default=0, help="seed декоративных эффектов")
    edit.add_argument("--allow-video-effects", action="store_true", help="разрешить полупрозрачные эффекты поверх видео")
    edit.add_argument("--order", choices=("input", "capture"), default="capture")
    edit.add_argument("--output", "-o", type=Path, required=True)
    edit.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads должен быть положительным целым числом")
    return args


def warn(message: str) -> None:
    print(f"Предупреждение: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    from .config import load_dotenv
    load_dotenv()
    args = parse_args(argv)
    try:
        ff = FFmpeg()
        size = SIZES[args.quality]
        if args.command == "render":
            formatted = bool(args.layout or args.theme or args.profile == "square_vk" or args.title is not None or args.template is not None or args.subtitle)
            if formatted and args.profile == "vertical":
                raise FFmpegError("Шаблон sidebar доступен для квадратного профиля.")
            sidebar = None
            if formatted:
                library = bool(args.theme or (args.layout and args.layout != "sidebar"))
                if library and args.template:
                    raise FFmpegError("Старый --template нельзя совмещать с выбором библиотеки тем и композиций.")
                if library:
                    from .design import load_design
                    aspect = None
                    if args.layout == "auto" or not args.layout:
                        for path in args.inputs:
                            try:
                                if path.suffix.lower() not in {'.mov', '.mp4'}:
                                    continue
                                data = ff.probe(path, 'mov')
                                stream = next(s for s in data['streams'] if s.get('codec_type') == 'video')
                                w, h = stream['width'], stream['height']
                                rotation = next((s.get('rotation', 0) for s in stream.get('side_data_list', []) if 'rotation' in s), 0)
                                aspect = (h / w) if abs(rotation) % 180 == 90 else (w / h)
                                break
                            except (FFmpegError, OSError, StopIteration, KeyError, TypeError, ZeroDivisionError):
                                continue
                    sidebar = load_design(args.layout if args.layout and args.layout != 'sidebar' else 'auto', args.theme or 'neutral', args.title or '', subtitle=args.subtitle, seed=args.seed, aspect=aspect, topic=args.topic)
                else:
                    from .sidebar import load_sidebar
                    title = '\n'.join(x for x in (args.title or '', args.subtitle) if x)
                    sidebar = load_sidebar(args.template, title, args.title_orientation)
                size = (720, 720) if args.quality == "preview" else (1440, 1440)
        if args.command == "doctor":
            print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}")
            for binary in (ff.ffmpeg, ff.ffprobe):
                print(run([binary, "-version"], timeout=15).splitlines()[0])
            print(f"Пробное кодирование {size[0]}×{size[1]}:")
            capabilities = ff.capabilities(size, args.threads)
            for encoder, error in capabilities.items():
                print(f"{encoder}: {'доступен' if error is None else error}")
            for name, transfer in (("PQ", "smpte2084"), ("HLG", "arib-std-b67")):
                print(f"HDR {name} → SDR: {ff.hdr_error(transfer) or 'доступно'}")
            return int(capabilities[CPU] is not None)

        result = render(
            ff, args.inputs, args.music, args.output, size, args.seconds,
            args.encoder, args.threads, warn, order=args.order, duration_mode=args.duration_mode, sidebar=sidebar, detect_overlap=not args.no_overlap,
            animations_path=args.animations, effects_intensity=args.effects, effects_seed=args.effects_seed,
            allow_video_effects=args.allow_video_effects,
        )
        audio = "музыка" if result.music else "тишина"
        print(f"{args.output} · {result.frames / FPS:.2f} с · сцен: {result.scenes} · {result.encoder} · {audio}")
        print(f"План: {args.output.with_suffix('.plan.json')}")
        return 0
    except (FFmpegError, OSError, ValueError, KeyError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
