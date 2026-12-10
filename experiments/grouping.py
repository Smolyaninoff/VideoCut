"""Последовательные baseline группировки клипов внутри занятий."""

import argparse
from collections import defaultdict
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import statistics
import time

THRESHOLDS = (15, 30, 60)


def parse_time(value):
    try:
        result = datetime.fromisoformat(value)
        return result if result.utcoffset() is not None else None
    except (ValueError, TypeError):
        return None


def visual_distances(a, b):
    histogram = sum(abs(x - y) for x, y in zip(a["histogram"], b["histogram"])) / 2
    hashes = [(x ^ y).bit_count() for x, y in zip(a["hashes"], b["hashes"])]
    return histogram, statistics.median(hashes)


def group_lesson(clips, mode, seconds=30, hsv_threshold=0.3, hash_threshold=16):
    if mode not in {"time", "visual", "hybrid"}:
        raise ValueError("Неизвестный алгоритм.")
    groups = []
    for index, clip in enumerate(clips):
        split = index == 0
        if index:
            previous = clips[index - 1]
            gap = None
            if previous["time"] is not None and clip["time"] is not None:
                gap = (clip["time"] - previous["time"]).total_seconds()
            if gap is not None and gap < 0:
                raise ValueError("Нарушена хронология.")
            hsv_distance, hash_distance = visual_distances(previous, clip)
            visual_split = hsv_distance > hsv_threshold or hash_distance > hash_threshold
            # При неизвестном времени временная граница неизвестна, визуальный
            # сигнал используется в гибриде, входной порядок остаётся стабильным.
            time_split = gap is not None and gap > seconds
            split = {"time": time_split, "visual": visual_split,
                     "hybrid": time_split or visual_split}[mode]
        if split:
            groups.append([])
        groups[-1].append(clip["id"])
    return groups


def load_data(manifest_path, features_path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with features_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    features = {}
    for row in rows:
        key = row["clip_id"] or row["file"]
        if key in features:
            raise ValueError("Повторяющийся clip_id в CSV.")
        histogram = [float(row[f"hsv_{i:03d}"]) for i in range(128)]
        hashes = [int(value, 16) for value in row["dhashes"].split()]
        if (len(hashes) != 3 or any(value < 0 or value >= 1 << 64 for value in hashes)
                or any(not math.isfinite(value) or value < 0 for value in histogram)
                or not math.isclose(sum(histogram), 1.0, abs_tol=0.001)):
            raise ValueError("Некорректные HSV или dHash.")
        features[key] = (histogram, hashes)
    lessons = defaultdict(list)
    for row in manifest["clips"]:
        clip_id = row.get("clip_id") or row["file"]
        if clip_id not in features:
            raise ValueError("Для клипа отсутствуют признаки в CSV.")
        histogram, hashes = features.pop(clip_id)
        lessons[row.get("lesson_id") or "."].append({
            "id": clip_id, "time": parse_time(row.get("capture_time")),
            "histogram": histogram, "hashes": hashes,
        })
    if features:
        raise ValueError("CSV содержит клипы, отсутствующие в manifest.")
    for clips in lessons.values():
        # При недостающей дате оставляем исходный порядок manifest целиком.
        if all(clip["time"] is not None for clip in clips):
            clips.sort(key=lambda clip: clip["time"])
        else:
            for clip in clips:
                clip["time"] = None
    return lessons


def run(manifest_path, features_path, output_path, hsv_threshold=0.3, hash_threshold=16):
    start = time.monotonic()
    lessons = load_data(manifest_path, features_path)
    output = {"schema": 1, "hsv_threshold": hsv_threshold, "hash_threshold": hash_threshold,
              "time_thresholds": list(THRESHOLDS), "lessons": {}}
    totals = defaultdict(int)
    for lesson_id, clips in lessons.items():
        results = {"visual": group_lesson(clips, "visual", hsv_threshold=hsv_threshold,
                                          hash_threshold=hash_threshold)}
        for seconds in THRESHOLDS:
            for mode in ("time", "hybrid"):
                results[f"{mode}_{seconds}"] = group_lesson(
                    clips, mode, seconds, hsv_threshold, hash_threshold,
                )
        for name, groups in results.items():
            totals[name] += len(groups)
        output["lessons"][lesson_id] = {
            "time_available": all(clip["time"] is not None for clip in clips),
            "groups": results,
        }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Занятий: {len(lessons)}, клипов: {sum(map(len, lessons.values()))}, "
          f"время: {time.monotonic() - start:.2f} с")
    print("Сумма групп:", ", ".join(f"{key}={totals[key]}" for key in sorted(totals)))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("features", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--hsv-threshold", type=float, default=0.3)
    parser.add_argument("--hash-threshold", type=int, default=16)
    args = parser.parse_args()
    if not math.isfinite(args.hsv_threshold) or not 0 <= args.hsv_threshold <= 1:
        parser.error("HSV-порог должен быть от 0 до 1")
    if not 0 <= args.hash_threshold <= 64:
        parser.error("Порог dHash должен быть от 0 до 64")
    run(args.manifest, args.features, args.output, args.hsv_threshold, args.hash_threshold)
