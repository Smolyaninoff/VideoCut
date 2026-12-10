"""Запуск FFmpeg и проверка доступных кодировщиков."""

import json
import os
from functools import lru_cache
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
            "-f", demuxer, "-show_entries",
            "stream:stream_tags=:format=duration,format_name:"
            "format_tags=com.apple.quicktime.content.identifier,com.apple.quicktime.creationdate",
            "-of", "json", path,
        ], timeout=30))

    @lru_cache(maxsize=8)
    def hdr_error(self, transfer: str) -> str | None:
        try:
            self.encode(
                "-f", "lavfi", "-i", "color=white:s=32x32,format=yuv420p10le,"
                f"setparams=range=limited:color_primaries=bt2020:color_trc={transfer}:colorspace=bt2020nc",
                "-vf", HDR_FILTERS, "-frames:v", "1", "-f", "null", "-", timeout=20,
            )
        except FFmpegError as exc:
            return f"FFmpeg не прошёл пробное преобразование HDR → SDR ({transfer}): {exc}"
        return None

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


HDR_FILTERS = (
    "scale=intent=perceptual:out_primaries=bt709:out_transfer=bt709:"
    "out_color_matrix=bt709:out_range=tv,format=yuv420p,"
    "sidedata=mode=delete:type=MASTERING_DISPLAY_METADATA,"
    "sidedata=mode=delete:type=CONTENT_LIGHT_LEVEL,"
    "sidedata=mode=delete:type=DYNAMIC_HDR_PLUS,"
    "sidedata=mode=delete:type=DOVI_METADATA,"
    "sidedata=mode=delete:type=DOVI_RPU_BUFFER"
)
