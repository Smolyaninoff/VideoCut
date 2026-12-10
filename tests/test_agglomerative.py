from datetime import datetime, timedelta, timezone
import csv
import json
from pathlib import Path
import tempfile
import unittest

from experiments.agglomerative import agglomerative, boundary_metrics, combined_distance, quantiles
from experiments.boundaries import evaluate


class AgglomerativeTests(unittest.TestCase):
    def clip(self, name, seconds, color=0, bits=0):
        hist = [0.0, 0.0]
        hist[color] = 1.0
        return {"id": name, "time": datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds),
                "histogram": hist, "hashes": [bits, bits, bits]}

    def test_neighbors_and_temporal_groups(self):
        clips = [self.clip("a", 0), self.clip("b", 1), self.clip("c", 50, 1),
                 self.clip("d", 100), self.clip("e", 101)]
        self.assertEqual(agglomerative(clips, 0.1), [["a", "b"], ["c"], ["d", "e"]])
        self.assertEqual(agglomerative(clips, 0.9), [["a", "b", "c", "d", "e"]])
        self.assertEqual(agglomerative([clips[0]], 0.5), [["a"]])
        self.assertEqual(agglomerative([], 0.5), [])

    def test_hash_hamming_normalization(self):
        self.assertAlmostEqual(combined_distance(self.clip("a", 0), self.clip("b", 1, bits=3)), 1 / 64)
        self.assertEqual(quantiles([0, 1, 2])["median"], 1)

    def test_boundary_evaluation_uses_ids_and_partial_labels(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            report = root / "report.json"
            report.write_text(json.dumps({"lessons": {"lesson": {
                "test": [["a", "b"], ["c"], ["d"]]
            }}}))
            labels = root / "labels.csv"
            with labels.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["lesson_id", "previous_clip_id", "next_clip_id", "boundary"])
                writer.writerow(["lesson", "a", "b", "0"])
                writer.writerow(["lesson", "b", "c", "1"])
                writer.writerow(["lesson", "c", "d", ""])
            result = evaluate(report, labels, "test")
            self.assertEqual(result["count"], 2)
            self.assertEqual(result["f1"], 1.0)
            with labels.open("a") as stream:
                stream.write("lesson,a,b,1\n")
            with self.assertRaises(ValueError):
                evaluate(report, labels, "test")

    def test_boundary_metrics(self):
        metrics = boundary_metrics([1, 1, 0, 0], [1, 0, 1, None])
        self.assertEqual((metrics["tp"], metrics["fp"], metrics["fn"]), (1, 1, 1))
        self.assertEqual((metrics["precision"], metrics["recall"], metrics["f1"]), (0.5, 0.5, 0.5))
        self.assertIsNone(boundary_metrics([0], [0])["f1"])
        self.assertEqual(boundary_metrics([0], [None])["count"], 0)
        with self.assertRaises(ValueError):
            boundary_metrics([1], [1, 0])


if __name__ == "__main__":
    unittest.main()
