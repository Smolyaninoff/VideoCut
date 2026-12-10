"""Локальная инвентаризация и выборка кадров коротких клипов."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import time


def sample_times(duration, count):
    if duration <= 0 or count <= 0:
        raise ValueError("Длительность и количество кадров должны быть положительными.")
    return [(index + 0.5) * duration / count for index in range(count)]


def inspect_file(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "format=duration:format_tags=com.apple.quicktime.creationdate:"
         "stream=codec_name,width,height,avg_frame_rate,color_transfer,color_primaries:"
         "stream_side_data=rotation", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=30,
    )
    data = json.loads(result.stdout)
    stream = data["streams"][0]
    duration = float(data["format"]["duration"])
    if duration <= 0:
        raise ValueError("Неизвестна длительность видео.")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"file": path.name, "sha256": digest, "duration": duration,
            "capture_time": data["format"].get("tags", {}).get("com.apple.quicktime.creationdate"),
            "video": stream}


def extract(path, destination, times):
    destination.mkdir(parents=True, exist_ok=True)
    for index, timestamp in enumerate(times):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-ss", str(timestamp),
             "-i", str(path), "-map", "0:v:0", "-frames:v", "1",
             "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
             "-update", "1", "-y", str(destination / f"{index + 1:02d}.png")],
            capture_output=True, check=True, timeout=60,
        )


def run(source, output, count):
    source, output = source.resolve(), output.resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Каталоги исходников и результатов должны быть раздельными.")
    paths = sorted((p for p in source.iterdir() if p.is_file() and p.suffix.lower() in {".mov", ".mp4"}),
                   key=lambda p: (p.name.casefold(), p.name))
    if not paths:
        raise ValueError("MOV/MP4 не найдены.")
    output.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    rows, errors = [], []
    for path in paths:
        try:
            row = inspect_file(path)
            row["sample_times"] = sample_times(row["duration"], count)
            extract(path, output / "frames" / row["sha256"], row["sample_times"])
            rows.append(row)
        except (ValueError, KeyError, IndexError, OSError, subprocess.SubprocessError) as exc:
            errors.append({"file": path.name, "error": str(exc)})
    elapsed = time.monotonic() - start
    manifest = {"schema": 1, "sampling": "uniform_midpoints", "count": count,
                "clips": rows, "errors": errors, "elapsed_seconds": elapsed}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    durations = [row["duration"] for row in rows]
    print(f"Клипов: {len(rows)}/{len(paths)}, ошибок: {len(errors)}, время: {elapsed:.2f} с")
    if durations:
        print(f"Длительность: {sum(durations):.2f} с, медиана: {statistics.median(durations):.2f} с")
    try:
        times = [datetime.fromisoformat(row["capture_time"]) for row in rows]
        if len(times) > 1 and all(t.utcoffset() is not None for t in times):
            times.sort()
            gaps = [(later - earlier).total_seconds() for earlier, later in zip(times, times[1:])]
            print(f"Медиана интервалов: {statistics.median(gaps):.2f} с, пауз более 30 с: {sum(g > 30 for g in gaps)}")
    except (TypeError, ValueError):
        print("Временные метки доступны не для всех клипов.")
    return len(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=3, choices=(3, 5))
    args = parser.parse_args()
    return int(bool(run(args.source, args.output, args.count)))


if __name__ == "__main__":
    raise SystemExit(main())
