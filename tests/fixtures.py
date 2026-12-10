"""Синтетические материалы, которые можно создать на любой целевой платформе."""

import argparse
from pathlib import Path

from kidscut.ffmpeg import FFmpeg


def generate(directory: Path) -> tuple[Path, Path, Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    ff = FFmpeg()
    jpeg = directory / "01 фото.jpg"
    png = directory / "02 square's photo.png"
    video = directory / "03 клип.mov"
    music = directory / "фон.wav"
    ff.encode(
        "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30",
        "-frames:v", "1", "-threads", "1", "-c:v", "mjpeg", "-update", "1", jpeg,
    )
    ff.encode(
        "-y", "-f", "lavfi", "-i", "color=c=red:s=192x192:r=30",
        "-frames:v", "1", "-threads", "1", "-c:v", "png", "-update", "1", png,
    )
    ff.encode(
        "-y", "-f", "lavfi", "-i", "color=c=lime:s=128x192:r=24:d=2.125",
        "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=2.125",
        "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-metadata", "title=private fixture", video,
    )
    ff.encode(
        "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
        "-c:a", "pcm_s16le", music,
    )
    return jpeg, png, video, music


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Сгенерировать тестовые фото, клип и звук.")
    parser.add_argument("directory", type=Path)
    for path in generate(parser.parse_args().directory):
        print(path)
