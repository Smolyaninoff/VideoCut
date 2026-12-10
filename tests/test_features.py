import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from experiments.features import clip_features, frame_features, process


class FeatureTests(unittest.TestCase):
    def test_constant_and_sharp_images(self):
        black = np.zeros((64, 64, 3), dtype=np.uint8)
        feature, _ = frame_features(black)
        self.assertAlmostEqual(sum(feature["hsv_histogram"]), 1)
        self.assertEqual(feature["brightness"], 0)
        self.assertEqual(feature["dark_fraction"], 1)
        self.assertEqual(feature["laplacian_variance"], 0)
        self.assertEqual(feature["dhash"], "0000000000000000")
        bright = np.full_like(black, 255)
        feature, _ = frame_features(bright)
        self.assertEqual(feature["bright_fraction"], 1)
        split = black.copy()
        split[:, 32:] = 255
        feature, _ = frame_features(split)
        self.assertGreater(feature["laplacian_variance"], 0)

    def test_cache_invalidation_and_dynamics(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            frames = root / "frames" / ("a" * 64)
            frames.mkdir(parents=True)
            for index, value in enumerate((0, 100, 200), 1):
                cv2.imwrite(str(frames / f"{index:02d}.png"), np.full((32, 32, 3), value, np.uint8))
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"clips": [{"sha256": "a" * 64,
                                "sampling_version": 2, "sample_times": [1, 2, 3]}]}))
            result = clip_features(sorted(frames.glob("*.png")))
            self.assertAlmostEqual(result["aggregate"]["interframe_change"], 100 / 255)
            cache = root / "cache"
            process(manifest, cache)
            self.assertEqual(len(list(cache.glob("[0-9a-f]" * 64 + ".json"))), 1)
            process(manifest, cache)
            self.assertEqual(len(list(cache.glob("[0-9a-f]" * 64 + ".json"))), 1)
            next(cache.glob("[0-9a-f]" * 64 + ".json")).write_text("{broken")
            self.assertEqual(process(manifest, cache), 0)
            cv2.imwrite(str(frames / "02.png"), np.full((32, 32, 3), 101, np.uint8))
            process(manifest, cache)
            self.assertEqual(len(list(cache.glob("[0-9a-f]" * 64 + ".json"))), 2)
            (frames / "04.png").touch()
            self.assertEqual(process(manifest, cache), 1)
            self.assertEqual(len(json.loads((cache / "errors.json").read_text())), 1)


if __name__ == "__main__":
    unittest.main()
