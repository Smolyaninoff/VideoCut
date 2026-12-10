"""Локальное сравнение последовательных и ограниченных иерархических группировок."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import statistics
import time

import numpy as np
from scipy.sparse import diags
from sklearn.cluster import AgglomerativeClustering

from experiments.grouping import group_lesson, load_data, visual_distances

TIME_THRESHOLD = 30
HSV_THRESHOLDS = (0.2, 0.3, 0.4, 0.5)
HASH_THRESHOLDS = (8, 16, 24, 32)
CLUSTER_THRESHOLDS = (0.3, 0.5, 0.7)


def combined_distance(a, b):
    hsv, dhash = visual_distances(a, b)
    return 0.5 * hsv + 0.5 * dhash / 64


def agglomerative(clips, threshold):
    """Average linkage по исходным временным группам, разрешены только соседи."""
    if not clips:
        return []
    initial = group_lesson(clips, "time", TIME_THRESHOLD)
    if len(initial) == 1:
        return initial
    mapping = {clip["id"]: clip for clip in clips}
    count = len(initial)
    distance = np.zeros((count, count))
    for i in range(count):
        for j in range(i + 1, count):
            d = statistics.mean(combined_distance(mapping[a], mapping[b])
                                for a in initial[i] for b in initial[j])
            distance[i, j] = distance[j, i] = d
    connectivity = diags([np.ones(count - 1), np.ones(count - 1)], [-1, 1],
                         shape=(count, count), format="csr")
    model = AgglomerativeClustering(
        n_clusters=None, distance_threshold=threshold, metric="precomputed",
        linkage="average", connectivity=connectivity,
    )
    labels = model.fit_predict(distance)
    groups = []
    previous = None
    finished = set()
    for label, temporal_group in zip(labels, initial):
        if label != previous:
            if label in finished:
                raise ValueError("Кластер нарушает хронологию.")
            if previous is not None:
                finished.add(previous)
            groups.append([])
            previous = label
        groups[-1].extend(temporal_group)
    return groups


def boundary_metrics(predicted, truth):
    """Точные границы между клипами. None означает неразмеченную границу."""
    if len(predicted) != len(truth):
        raise ValueError("Размеры разметки не совпадают.")
    valid = [(p, t) for p, t in zip(predicted, truth) if t is not None]
    if not valid:
        return {"count": 0, "precision": None, "recall": None, "f1": None}
    if any(p not in (0, 1) or t not in (0, 1) for p, t in valid):
        raise ValueError("Метки границ должны быть 0 или 1.")
    tp = sum(p == 1 and t == 1 for p, t in valid)
    fp = sum(p == 1 and t == 0 for p, t in valid)
    fn = sum(p == 0 and t == 1 for p, t in valid)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {"count": len(valid), "tp": tp, "fp": fp, "fn": fn,
            "precision": precision, "recall": recall, "f1": f1}


def quantiles(values):
    if not values:
        return None
    return dict(zip(("min", "p25", "median", "p75", "max"),
                    [float(x) for x in np.percentile(values, [0, 25, 50, 75, 100])]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("features", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    label_path = args.output / "boundary_labels.csv"
    # Preserve manual work on retries.
    if label_path.exists():
        raise FileExistsError("Таблица разметки уже существует; укажите новую папку результатов.")
    start = time.monotonic()
    lessons = load_data(args.manifest, args.features)
    totals = Counter()
    sensitivity = Counter()
    hsv_distances, hash_distances = [], []
    labels = []
    results = {}
    for lesson_id, clips in lessons.items():
        modes = {f"time_{t}": group_lesson(clips, "time", t) for t in (15, 30, 60)}
        modes["visual"] = group_lesson(clips, "visual")
        modes["hybrid_30"] = group_lesson(clips, "hybrid", 30)
        for threshold in CLUSTER_THRESHOLDS:
            modes[f"agglomerative_{threshold}"] = agglomerative(clips, threshold)
        for mode, groups in modes.items():
            totals[mode] += len(groups)
        for hsv_threshold in HSV_THRESHOLDS:
            for hash_threshold in HASH_THRESHOLDS:
                name = f"hsv_{hsv_threshold}_hash_{hash_threshold}"
                sensitivity[name] += len(group_lesson(
                    clips, "visual", hsv_threshold=hsv_threshold, hash_threshold=hash_threshold))
        for a, b in zip(clips, clips[1:]):
            hsv, dhash = visual_distances(a, b)
            hsv_distances.append(hsv)
            hash_distances.append(dhash)
            gap = (b["time"] - a["time"]).total_seconds() if a["time"] and b["time"] else None
            labels.append({"lesson_id": lesson_id, "previous_clip_id": a["id"],
                           "next_clip_id": b["id"], "gap_seconds": gap, "boundary": ""})
        results[lesson_id] = modes
    with label_path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["lesson_id", "previous_clip_id", "next_clip_id",
                                                     "gap_seconds", "boundary"])
        writer.writeheader()
        writer.writerows(labels)
    report = {
        "config": {"time_threshold": TIME_THRESHOLD, "hsv_thresholds": HSV_THRESHOLDS,
                   "hash_thresholds": HASH_THRESHOLDS, "cluster_thresholds": CLUSTER_THRESHOLDS,
                   "distance": "0.5 * HSV total variation + 0.5 * median Hamming / 64",
                   "linkage": "average", "seed": None},
        "data": {"manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
                 "features_sha256": hashlib.sha256(args.features.read_bytes()).hexdigest()},
        "lessons": results, "totals": dict(totals), "sensitivity": dict(sensitivity),
        "adjacent_hsv": quantiles(hsv_distances), "adjacent_dhash": quantiles(hash_distances),
        "elapsed_seconds": time.monotonic() - start,
    }
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Занятий: {len(lessons)}, границ: {len(labels)}, время: {report['elapsed_seconds']:.2f} с")
    print("Группы:", dict(totals))
    print("Расстояния HSV:", report["adjacent_hsv"])
    print("Расстояния dHash:", report["adjacent_dhash"])
    print("Чувствительность:", dict(sensitivity))


if __name__ == "__main__":
    main()
