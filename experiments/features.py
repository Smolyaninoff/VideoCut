"""Локальное извлечение и кеширование классических признаков кадров."""

import argparse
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
    for clip in manifest["clips"]:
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
        if cache.is_file():
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached.get("cache_key") == key:
                hits += 1
                continue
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
    print(f"Клипов: {len(manifest['clips'])}, из кеша: {hits}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    process(args.manifest, args.cache)
