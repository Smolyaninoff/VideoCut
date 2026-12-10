"""Запуск FFmpeg и проверка доступных кодировщиков."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

FPS = 30
SIZES = {"preview": (540, 960), "full": (1080, 1920)}
CPU = "libx264"
HARDWARE = {"darwin": "h264_videotoolbox", "win32": "h264_amf"}


class FFmpegError(Exception):
    """Ошибка запуска или обработки медиа."""


def executable(name: str) -> Path:
    setting = f"{name.upper()}_PATH"
    command = os.environ.get(setting) or name
    found = shutil.which(command)
    if found is None:
        raise FFmpegError(f"Не найден {name}. Добавьте его в PATH или задайте {setting}.")
    return Path(found).absolute()


def run(command: list, *, timeout: int = 120) -> str:
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"{Path(command[0]).name}: превышен таймаут {timeout} с.") from exc
    except subprocess.CalledProcessError as exc:
        lines = (exc.stderr or exc.stdout).strip().splitlines()
        detail = "\n".join(lines[:5]) or f"код {exc.returncode}"
        raise FFmpegError(detail) from exc
    except OSError as exc:
        raise FFmpegError(str(exc)) from exc
    return result.stdout


class FFmpeg:
    def __init__(self) -> None:
        self.ffmpeg = executable("ffmpeg")
        self.ffprobe = executable("ffprobe")

    def encode(self, *args, timeout: int = 300) -> str:
        return run(
            [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", *args],
            timeout=timeout,
        )

    def probe(self, path: Path, demuxer: str = "mov") -> dict:
        return json.loads(run([
            self.ffprobe, "-v", "error", "-protocol_whitelist", "file",
            "-f", demuxer, "-show_format", "-show_streams", "-of", "json", path,
        ], timeout=30))

    def check_encoder(self, encoder: str, size: tuple[int, int], threads: int) -> None:
        width, height = size
        self.encode(
            "-f", "lavfi", "-i", f"color=size={width}x{height}:rate={FPS}",
            "-filter_threads", str(threads), "-vf", "scale=reset_sar=1,format=yuv420p",
            "-frames:v", "3", *encoder_args(encoder, size, threads),
            "-f", "null", "-", timeout=30,
        )

    def capabilities(self, size: tuple[int, int], threads: int) -> dict[str, str | None]:
        candidates = [CPU]
        hardware = HARDWARE.get(sys.platform)
        if hardware:
            candidates.append(hardware)
        results = {}
        for encoder in candidates:
            try:
                self.check_encoder(encoder, size, threads)
                results[encoder] = None
            except FFmpegError as exc:
                results[encoder] = str(exc)
        return results


def encoder_args(encoder: str, size: tuple[int, int], threads: int) -> list[str]:
    args = ["-c:v", encoder, "-threads", str(threads), "-pix_fmt", "yuv420p"]
    if encoder == CPU:
        return [*args, "-preset", "veryfast", "-crf", "22"]
    if encoder == "h264_videotoolbox":
        args += ["-allow_sw", "0"]
    return [*args, "-b:v", "4M" if size == SIZES["preview"] else "10M"]
