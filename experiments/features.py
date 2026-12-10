"""Локальное извлечение и кеширование классических признаков кадров."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import tempfile

import cv2
import numpy as np

VERSION = 1
SIZE = 256


def frame_features(frame):
    image = cv2.resize(frame, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    hist /= hist.sum()
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    dhash = f"{int(''.join('1' if bit else '0' for bit in bits), 2):016x}"
    return {
        "hsv_histogram": hist.flatten().tolist(),
        "brightness": float(gray.mean() / 255),
        "contrast": float(gray.std() / 255),
        "dark_fraction": float(np.mean(gray < 32)),
        "bright_fraction": float(np.mean(gray > 223)),
        "laplacian_variance": float(cv2.Laplacian(gray, cv2.CV_64F).var()),
        "dhash": dhash,
    }, gray


def clip_features(paths):
    features, images = [], []
    for path in paths:
        frame = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Не удалось декодировать кадр {path.name}.")
        item, gray = frame_features(frame)
        features.append(item)
        images.append(gray)
    if not features:
        raise ValueError("Кадры не найдены.")
    scalar_fields = ("brightness", "contrast", "dark_fraction", "bright_fraction", "laplacian_variance")
    aggregate = {field: float(np.mean([item[field] for item in features])) for field in scalar_fields}
    aggregate["hsv_histogram"] = np.mean([item["hsv_histogram"] for item in features], axis=0).tolist()
    changes = [float(np.mean(cv2.absdiff(a, b)) / 255) for a, b in zip(images, images[1:])]
    aggregate["interframe_change"] = float(np.mean(changes)) if changes else None
    return {"frames": features, "aggregate": aggregate}


def process(manifest_path, cache_dir):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    hits = 0
    rows, errors = [], []
    for clip in manifest["clips"]:
        try:
            if clip.get("sampling_version") != 2:
                raise ValueError("Требуется заново выполнить EDA с цветовой нормализацией версии 2.")
            directory = manifest_path.parent / "frames" / clip["sha256"]
            paths = [directory / f"{i + 1:02d}.png" for i in range(len(clip["sample_times"]))]
            if sorted(p.name for p in directory.glob("*.png")) != [p.name for p in paths]:
                raise ValueError("Набор кадров не соответствует manifest.")
            fingerprint = hashlib.sha256()
            fingerprint.update(f"{VERSION}:{SIZE}:{cv2.__version__}:{np.__version__}".encode())
            fingerprint.update(json.dumps(clip["sample_times"]).encode())
            fingerprint.update(clip["sha256"].encode())
            for path in paths:
                fingerprint.update(hashlib.sha256(path.read_bytes()).digest())
            key = fingerprint.hexdigest()
            cache = cache_dir / f"{key}.json"
            result = None
            try:
                cached = json.loads(cache.read_text(encoding="utf-8"))
                aggregate = cached["aggregate"]
                required = ("brightness", "contrast", "dark_fraction", "bright_fraction", "laplacian_variance", "hsv_histogram", "interframe_change")
                values = [aggregate[field] for field in required if field not in ("hsv_histogram", "interframe_change")]
                if aggregate["interframe_change"] is not None:
                    values.append(aggregate["interframe_change"])
                histogram = aggregate["hsv_histogram"]
                valid_frames = (
                    len(cached["frames"]) == len(paths)
                    and all(isinstance(frame["dhash"], str) and len(frame["dhash"]) == 16 for frame in cached["frames"])
                )
                if (cached.get("cache_key") == key and len(histogram) == 128
                        and np.all(np.isfinite(np.asarray(histogram, dtype=float)))
                        and np.all(np.isfinite(np.asarray(values, dtype=float))) and valid_frames):
                    result = cached
                    hits += 1
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            if result is None:
                result = clip_features(paths)
                result.update({"cache_key": key, "version": VERSION, "size": SIZE,
                               "sample_times": clip["sample_times"], "source_sha256": clip["sha256"]})
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=cache_dir, delete=False) as out:
                    try:
                        json.dump(result, out, ensure_ascii=False)
                        temp_path = Path(out.name)
                    except Exception:
                        Path(out.name).unlink(missing_ok=True)
                        raise
                temp_path.replace(cache)
            aggregate = result["aggregate"]
            row = {field: clip.get(field) for field in ("category", "topic", "lesson_id", "clip_id", "file", "sha256", "duplicate_of")}
            row.update({field: value for field, value in aggregate.items() if field != "hsv_histogram"})
            row["dhashes"] = " ".join(frame["dhash"] for frame in result["frames"])
            row.update({f"hsv_{index:03d}": value for index, value in enumerate(aggregate["hsv_histogram"])})
            rows.append(row)
        except (ValueError, KeyError, TypeError, OSError, cv2.error) as exc:
            errors.append({"file": clip.get("clip_id", clip.get("file")), "error": str(exc)})
    columns = ["category", "topic", "lesson_id", "clip_id", "file", "sha256", "duplicate_of",
               "brightness", "contrast", "dark_fraction", "bright_fraction",
               "laplacian_variance", "interframe_change", "dhashes"] + [f"hsv_{i:03d}" for i in range(128)]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=cache_dir, delete=False) as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        table_path = Path(out.name)
    table_path.replace(cache_dir / "features.csv")
    (cache_dir / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Клипов: {len(rows)}/{len(manifest['clips'])}, из кеша: {hits}, ошибок: {len(errors)}")
    return len(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    raise SystemExit(int(bool(process(args.manifest, args.cache))))
