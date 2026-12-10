import json
from pathlib import Path
import tempfile
import unittest

from kidscut.ffmpeg import FFmpeg, FFmpegError
from kidscut.render import render


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name)
        cls.ff = FFmpeg()
        cls.video = cls.root / "source.mp4"
        cls.music = cls.root / "music.wav"
        cls.ff.encode(
            "-y", "-f", "lavfi", "-i", "testsrc2=s=90x160:r=30:d=150",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=150",
            "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
            "-c:a", "aac", cls.video, timeout=180,
        )
        cls.ff.encode("-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                      "-c:a", "pcm_s16le", cls.music)

    def test_auto_and_full_long_music(self):
        for mode in ("auto", "full"):
            with self.subTest(mode=mode):
                output = self.root / f"{mode}.mp4"
                result = render(self.ff, [self.video], self.music, output,
                                (90, 160), None, "cpu", 2, lambda _: None,
                                duration_mode=mode)
                self.assertEqual(result.frames, 4500)
                data = self.ff.probe(output)
                self.assertAlmostEqual(float(data["format"]["duration"]), 150, delta=0.1)
                self.ff.encode("-i", output, "-f", "null", "-", timeout=300)
                plan = json.loads(output.with_suffix(".plan.json").read_text())
                self.assertEqual(plan["duration_mode"], mode)
                self.assertEqual(plan["duration_frames"], 4500)
                self.assertEqual(plan["scenes"][0]["source_end_frame"], 4500)
                self.assertEqual(plan["audio_mode"], "music")

    def test_plan_tracks_successful_scenes_only(self):
        short = self.root / "short.mp4"
        broken = self.root / "broken.mov"
        output = self.root / "two.mp4"
        self.ff.encode(
            "-y", "-f", "lavfi", "-i", "testsrc2=s=90x160:r=30:d=1",
            "-c:v", "libx264", "-threads", "2", short,
        )
        broken.write_text("invalid", encoding="ascii")
        warnings = []
        result = render(self.ff, [short, broken, short], None, output,
                        (90, 160), None, "cpu", 2, warnings.append, detect_overlap=False)
        plan = json.loads(output.with_suffix(".plan.json").read_text())
        self.assertEqual((result.scenes, result.frames), (2, 60))
        self.assertEqual([(x["timeline_start_frame"], x["timeline_end_frame"])
                          for x in plan["scenes"]], [(0, 30), (30, 60)])
        self.assertEqual(plan["scenes"][0]["media_id"], plan["scenes"][1]["media_id"])
        self.assertTrue(any("broken.mov" in message for message in warnings))

    def test_target_short_and_long(self):
        output = self.root / "target.mp4"
        warnings = []
        result = render(self.ff, [self.video], None, output, (90, 160), 2.5,
                        "cpu", 2, warnings.append)
        self.assertEqual(result.frames, 75)
        plan = json.loads(output.with_suffix(".plan.json").read_text())
        self.assertEqual((plan["duration_mode"], plan["duration_frames"]), ("target", 75))
        self.assertEqual(plan["scenes"][0]["timeline_end_frame"], 75)
        result = render(self.ff, [self.video], None, output, (90, 160), 180,
                        "cpu", 2, warnings.append)
        self.assertEqual(result.frames, 4500)
        self.assertTrue(any("Материала хватило" in warning for warning in warnings))
        with self.assertRaises(FFmpegError):
            render(self.ff, [self.video], None, output, (90, 160), float("nan"),
                   "cpu", 2, warnings.append)
        with self.assertRaises(FFmpegError):
            render(self.ff, [self.video], None, output, (90, 160), 20,
                   "cpu", 2, warnings.append, duration_mode="full")


if __name__ == "__main__":
    unittest.main()
