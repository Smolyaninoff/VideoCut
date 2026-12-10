import json
import subprocess
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from experiments.eda import extract, inspect_file, run, sample_times
from tests.fixtures import generate


class EDATests(unittest.TestCase):
    def test_midpoints(self):
        self.assertEqual(sample_times(6, 3), [1, 3, 5])
        with self.assertRaises(ValueError):
            sample_times(0, 3)

    def test_missing_frame_does_not_replace_old_and_rerun_clears_stale(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            _, _, video, _ = generate(root / "input")
            dest = root / "frames"
            extract(video, dest, [0.2, 0.6, 1.0, 1.4, 1.8])
            extract(video, dest, [0.3, 0.9, 1.5])
            self.assertEqual(len(list(dest.glob("*.png"))), 3)
            with self.assertRaises(ValueError):
                extract(video, dest, [100.0])
            self.assertEqual(len(list(dest.glob("*.png"))), 3)

    def test_stream_duration_used_instead_of_container(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "clip.mov"
            source.write_bytes(b"synthetic")
            probe = {"format": {"duration": "30"}, "streams": [
                {"duration": "2", "codec_name": "h264"}
            ]}
            result = subprocess.CompletedProcess([], 0, stdout=json.dumps(probe), stderr="")
            with patch("experiments.eda.subprocess.run", return_value=result):
                self.assertEqual(inspect_file(source)["duration"], 2)

    def test_inventory_and_samples(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            _, _, video, _ = generate(root / "input")
            self.assertEqual(inspect_file(video)["video"]["codec_name"], "h264")
            self.assertEqual(run(root / "input", root / "output", 3), 0)
            self.assertEqual(len(list((root / "output" / "frames").rglob("*.png"))), 3)
            self.assertTrue((root / "output" / "manifest.json").is_file())
            with self.assertRaises(ValueError):
                run(root / "input", root / "input" / "output", 3)


if __name__ == "__main__":
    unittest.main()
