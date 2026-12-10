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
    edit.add_argument("--layout", choices=("sidebar",))
    edit.add_argument("--title", default=None, help="заголовок в левой полосе")
    edit.add_argument("--title-orientation", choices=("horizontal", "vertical"), default="horizontal")
    edit.add_argument("--template", type=Path, help="путь к JSON-конфигурации sidebar")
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
    args = parse_args(argv)
    try:
        ff = FFmpeg()
        size = SIZES[args.quality]
        if args.command == "render":
            formatted = args.layout == "sidebar" or args.profile == "square_vk" or args.title is not None or args.template is not None
            if formatted and args.profile == "vertical":
                raise FFmpegError("Шаблон sidebar доступен для квадратного профиля.")
            sidebar = None
            if formatted:
                from .sidebar import load_sidebar
                sidebar = load_sidebar(args.template, args.title or "", args.title_orientation)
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
