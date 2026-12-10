import tempfile
from pathlib import Path
import unittest

from experiments.eda import inspect_file, run, sample_times
from tests.fixtures import generate


class EDATests(unittest.TestCase):
    def test_midpoints(self):
        self.assertEqual(sample_times(6, 3), [1, 3, 5])
        with self.assertRaises(ValueError):
            sample_times(0, 3)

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
