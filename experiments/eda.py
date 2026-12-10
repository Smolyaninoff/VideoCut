"""Локальная инвентаризация и выборка кадров коротких клипов."""

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
import shutil
from tempfile import TemporaryDirectory
from pathlib import Path
import statistics
import subprocess
import time

from kidscut.ffmpeg import FFmpegError


def sample_times(duration, count):
    if duration <= 0 or count <= 0:
        raise ValueError("Длительность и количество кадров должны быть положительными.")
    return [(index + 0.5) * duration / count for index in range(count)]


def inspect_file(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "format=duration:format_tags=com.apple.quicktime.creationdate:"
         "stream=codec_name,width,height,duration,avg_frame_rate,color_transfer,color_primaries,color_space,color_range:"
         "stream_side_data=rotation", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=30,
    )
    data = json.loads(result.stdout)
    stream = data["streams"][0]
    duration = float(stream["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Неизвестна длительность видео.")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"file": path.name, "sha256": digest, "duration": duration,
            "capture_time": data["format"].get("tags", {}).get("com.apple.quicktime.creationdate"),
            "video": stream}


def extract(path, destination, times):
    from kidscut.ffmpeg import FFmpeg, HDR_FILTERS

    data = FFmpeg().probe(path)
    stream = next(item for item in data["streams"] if item.get("codec_type") == "video")
    transfer = stream.get("color_transfer")
    hdr = transfer in {"smpte2084", "arib-std-b67"}
    if hdr:
        if (stream.get("color_primaries"), stream.get("color_space")) != ("bt2020", "bt2020nc"):
            raise ValueError("Неизвестный цветовой профиль HDR.")
        error = FFmpeg().hdr_error(transfer)
        if error:
            raise ValueError(error)
    side_data = stream.get("side_data_list", [])
    if any("DOVI" in item.get("side_data_type", "") for item in side_data):
        raise ValueError("Dolby Vision требует отдельной проверки базового слоя.")
    prefix = HDR_FILTERS + "," if hdr else ""
    filters = (prefix + "scale=320:320:force_original_aspect_ratio=decrease:"
               "force_divisible_by=2:reset_sar=1:out_primaries=bt709:"
               "out_transfer=bt709:out_color_matrix=bt709:out_range=tv,format=yuv420p")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".sampling-", dir=destination.parent) as tmp:
        staged = Path(tmp) / "frames"
        staged.mkdir()
        for index, timestamp in enumerate(times):
            frame = staged / f"{index + 1:02d}.png"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-ss", str(timestamp),
                 "-protocol_whitelist", "file", "-f", "mov", "-i", str(path),
                 "-map", "0:v:0", "-frames:v", "1", "-vf", filters,
                 "-update", "1", "-y", str(frame)],
                capture_output=True, check=True, timeout=60,
            )
            if not frame.is_file() or frame.stat().st_size == 0:
                # A VFR stream may end before the requested timestamp while
                # its last frame is still displayed. Use the preceding frame.
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-xerror", "-nostdin",
                     "-protocol_whitelist", "file", "-f", "mov", "-i", str(path),
                     "-map", "0:v:0", "-vf",
                     f"select=lte(t\\,{timestamp}),{filters},reverse",
                     "-frames:v", "1", "-update", "1", "-y", str(frame)],
                    capture_output=True, check=True, timeout=60,
                )
            if not frame.is_file() or frame.stat().st_size == 0:
                raise ValueError(f"Кадр {index + 1} не создан.")
        if destination.exists():
            shutil.rmtree(destination)
        staged.rename(destination)


def run(source, output, count):
    source, output = source.resolve(), output.resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Каталоги исходников и результатов должны быть раздельными.")
    paths = sorted((p for p in source.rglob("*") if p.is_file() and p.suffix.lower() in {".mov", ".mp4"}),
                   key=lambda p: (str(p.relative_to(source)).casefold(), str(p.relative_to(source))))
    if not paths:
        raise ValueError("MOV/MP4 не найдены.")
    output.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    rows, errors = [], []
    previous_path = output / "manifest.json"
    try:
        previous = json.loads(previous_path.read_text(encoding="utf-8"))
        previous_by_path = {row.get("relative_path", row["file"]): row for row in previous["clips"]}
    except (OSError, ValueError, KeyError, TypeError):
        previous_by_path = {}
    seen = {}
    for path in paths:
        try:
            row = inspect_file(path)
            relative = path.relative_to(source)
            parts = relative.parts
            row.update({
                "relative_path": relative.as_posix(),
                "category": parts[0] if len(parts) >= 3 else None,
                "topic": parts[1] if len(parts) >= 3 else None,
                "lesson_id": relative.parent.as_posix() if len(parts) >= 3 else ".",
                "clip_id": relative.as_posix(),
                "sampling_version": 2,
                "sample_times": sample_times(row["duration"], count),
            })
            if row["sha256"] in seen:
                row["duplicate_of"] = seen[row["sha256"]]
            else:
                seen[row["sha256"]] = row["clip_id"]
            frame_dir = output / "frames" / row["sha256"]
            expected = [frame_dir / f"{index + 1:02d}.png" for index in range(count)]
            old = previous_by_path.get(row["relative_path"], {})
            reuse = (
                old.get("sha256") == row["sha256"]
                and old.get("sampling_version") == 2
                and old.get("sample_times") == row["sample_times"]
                and sorted(frame_dir.glob("*.png")) == expected
                and all(frame.is_file() and frame.stat().st_size for frame in expected)
            )
            if not reuse and "duplicate_of" not in row:
                extract(path, frame_dir, row["sample_times"])
            elif not reuse and not all(frame.is_file() and frame.stat().st_size for frame in expected):
                extract(path, frame_dir, row["sample_times"])
            rows.append(row)
        except (ValueError, KeyError, IndexError, OSError, subprocess.SubprocessError, FFmpegError, StopIteration) as exc:
            errors.append({"file": path.relative_to(source).as_posix(), "error": str(exc)})
    elapsed = time.monotonic() - start
    summary = {
        "discovered": len(paths), "processed": len(rows), "errors": len(errors),
        "categories": dict(Counter(row["category"] or "без категории" for row in rows)),
        "lessons": dict(Counter(row["lesson_id"] for row in rows)),
        "duplicates": sum("duplicate_of" in row for row in rows),
    }
    manifest = {"schema": 1, "sampling": "uniform_midpoints", "count": count,
                "clips": rows, "errors": errors, "summary": summary, "elapsed_seconds": elapsed}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    duplicates = sum("duplicate_of" in row for row in rows)
    cross_lesson = sum(
        "duplicate_of" in row and row["lesson_id"] != next(
            other["lesson_id"] for other in rows if other["clip_id"] == row["duplicate_of"]
        ) for row in rows
    )
    print(f"Категорий: {len({row['category'] for row in rows if row['category']})}, "
          f"занятий: {len({row['lesson_id'] for row in rows})}, "
          f"дубликатов: {duplicates}, из других занятий: {cross_lesson}")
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
