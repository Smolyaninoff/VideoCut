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
            from kidscut.ffmpeg import FFmpeg
            probe = FFmpeg().probe(video)
            with patch("kidscut.ffmpeg.FFmpeg.probe", return_value=probe), patch("experiments.eda.subprocess.run"):
                with self.assertRaises(ValueError):
                    extract(video, dest, [0.5])
            self.assertEqual(len(list(dest.glob("*.png"))), 3)
            extract(video, dest, [100.0])
            self.assertEqual(len(list(dest.glob("*.png"))), 1)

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

    def test_recursive_duplicates_and_reuse(self):
        import shutil
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            first = root / "input" / "категория" / "тема"
            _, _, video, _ = generate(first)
            other = root / "input" / "категория" / "другая"
            other.mkdir(parents=True)
            shutil.copyfile(video, other / "копия.mov")
            output = root / "output"
            self.assertEqual(run(root / "input", output, 3), 0)
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(len(manifest["clips"]), 2)
            self.assertEqual(sum("duplicate_of" in row for row in manifest["clips"]), 1)
            self.assertTrue(all(row["category"] == "категория" for row in manifest["clips"]))
            with patch("experiments.eda.extract", side_effect=AssertionError("unexpected resampling")):
                self.assertEqual(run(root / "input", output, 3), 0)

    def test_missing_stream_duration(self):
        result = subprocess.CompletedProcess([], 0, stdout=json.dumps({
            "format": {"duration": "30"}, "streams": [{"codec_name": "h264"}]
        }), stderr="")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "clip.mov"
            path.write_bytes(b"synthetic")
            with patch("experiments.eda.subprocess.run", return_value=result):
                with self.assertRaises(KeyError):
                    inspect_file(path)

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
