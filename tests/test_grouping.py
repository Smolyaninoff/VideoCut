import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from experiments.grouping import group_lesson, load_data, visual_distances


class GroupingTests(unittest.TestCase):
    def clip(self, name, seconds, hist=None, hashes=None):
        return {"id": name, "time": None if seconds is None else
                datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds),
                "histogram": hist or [1, 0], "hashes": hashes or [0, 0, 0]}

    def test_time_threshold_and_hybrid(self):
        clips = [self.clip("a", 0), self.clip("b", 15),
                 self.clip("c", 31), self.clip("d", 100, [0, 1])]
        self.assertEqual(group_lesson(clips, "time", 15), [["a", "b"], ["c"], ["d"]])
        self.assertEqual(group_lesson(clips, "visual"), [["a", "b", "c"], ["d"]])
        self.assertEqual(group_lesson(clips, "hybrid", 30), [["a", "b", "c"], ["d"]])
        self.assertEqual(group_lesson([self.clip("a", None), self.clip("b", None, [0, 1])], "hybrid"),
                         [["a"], ["b"]])

    def test_dhash_median(self):
        a = self.clip("a", 0)
        b = self.clip("b", 1, hashes=[(1 << 20) - 1, (1 << 18) - 1, 0])
        self.assertEqual(visual_distances(a, b), (0, 18))
        self.assertEqual(group_lesson([a, b], "visual"), [["a"], ["b"]])

    def test_lessons_are_separate_and_chronological(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "manifest.json"
            features = root / "features.csv"
            manifest.write_text(json.dumps({"clips": [
                {"clip_id": "b", "lesson_id": "one", "capture_time": "2020-01-01T10:01:00+00:00"},
                {"clip_id": "c", "lesson_id": "two", "capture_time": "2020-01-01T10:00:00+00:00"},
                {"clip_id": "a", "lesson_id": "one", "capture_time": "2020-01-01T10:00:00+00:00"},
            ]}))
            fields = ["clip_id", "file", "dhashes"] + [f"hsv_{i:03d}" for i in range(128)]
            with features.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for name in ("a", "b", "c"):
                    writer.writerow({"clip_id": name, "file": "", "dhashes": "0 0 0",
                                     **{f"hsv_{i:03d}": int(i == 0) for i in range(128)}})
            lessons = load_data(manifest, features)
            self.assertEqual([x["id"] for x in lessons["one"]], ["a", "b"])
            self.assertEqual([x["id"] for x in lessons["two"]], ["c"])
            data = json.loads(manifest.read_text())
            data["clips"][0]["capture_time"] = None
            manifest.write_text(json.dumps(data))
            lessons = load_data(manifest, features)
            self.assertEqual([x["id"] for x in lessons["one"]], ["b", "a"])
            self.assertTrue(all(x["time"] is None for x in lessons["one"]))


if __name__ == "__main__":
    unittest.main()
