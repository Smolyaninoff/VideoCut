import json
from pathlib import Path
import tempfile
import unittest

try:
    import numpy as np
    from kidscut.overlap import compare_sequences
except ImportError:
    np = None

from kidscut.ffmpeg import FFmpeg
from kidscut.render import render


@unittest.skipIf(np is None, "требуются NumPy и OpenCV")
class SequenceTests(unittest.TestCase):
    def setUp(self):
        random = np.random.default_rng(42)
        self.sequence = random.integers(0, 256, (40, 48, 48), dtype=np.uint8)

    def test_partial_and_full_duplicate(self):
        first, second = self.sequence[:20], self.sequence[11:31]
        result = compare_sequences(first, second, 40, 40)
        self.assertEqual(result.frames, 18)
        self.assertGreater(result.confidence, 0.9)
        result = compare_sequences(first, first.copy(), 40, 40)
        self.assertEqual(result.frames, 40)
        self.assertEqual(compare_sequences(first, second, 10, 40).frames, 0)

    def test_unrelated_and_static_sequences_are_preserved(self):
        self.assertEqual(compare_sequences(self.sequence[:15], self.sequence[20:35], 30, 30).frames, 0)
        first = np.full((20, 48, 48), 100, np.uint8)
        second = np.full((20, 48, 48), 101, np.uint8)
        self.assertEqual(compare_sequences(first, second, 40, 40).frames, 0)
        repeated_motion = np.tile(self.sequence[:2], (10, 1, 1))
        self.assertEqual(compare_sequences(repeated_motion, repeated_motion, 40, 40).frames, 0)


@unittest.skipIf(np is None, "требуются NumPy и OpenCV")
class OverlapRenderTests(unittest.TestCase):
    def test_vfr_partial_and_full_mode(self):
        ff = FFmpeg()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            master = root / "master.mp4"
            ff.encode("-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3",
                      "-vf", "select=not(eq(mod(n\\,5)\\,0))",
                      "-fps_mode", "vfr", "-c:v", "libx264", "-crf", "0", "-threads", "2", master)
            clips = []
            for name, start, end in (("a", 0, 2), ("b", 1, 3)):
                output = root / f"{name}.mp4"
                ff.encode("-y", "-i", master, "-vf", f"trim=start={start}:end={end},setpts=PTS-STARTPTS",
                          "-fps_mode", "vfr", "-c:v", "libx264", "-crf", "0", "-threads", "2", output)
                clips.append(output)
            original = [p.read_bytes() for p in clips]
            warnings = []
            result = root / "auto.mp4"
            music = root / "music.wav"
            ff.encode("-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
                      "-c:a", "pcm_s16le", music)
            render(ff, clips, music, result, (90, 160), None, "cpu", 2, warnings.append)
            plan = json.loads(result.with_suffix(".plan.json").read_text())
            self.assertEqual(len(plan["scenes"]), 2)
            self.assertGreater(plan["scenes"][1]["source_start_frame"], 0)
            self.assertGreater(plan["scenes"][1]["overlap_confidence"], 0)
            self.assertLess(plan["duration_seconds"], 3.5)
            self.assertEqual(plan["audio_mode"], "music")
            audio = next(s for s in ff.probe(result)["streams"] if s["codec_type"] == "audio")
            self.assertAlmostEqual(float(audio["duration"]), plan["duration_seconds"], delta=0.05)
            self.assertEqual(original, [p.read_bytes() for p in clips])
            full = root / "full.mp4"
            render(ff, clips, None, full, (90, 160), None, "cpu", 2, warnings.append, duration_mode="full")
            plan_full = json.loads(full.with_suffix(".plan.json").read_text())
            self.assertEqual(plan_full["scenes"][1]["source_start_frame"], 0)
            self.assertGreater(plan_full["duration_seconds"], plan["duration_seconds"])
            disabled = root / "disabled.mp4"
            render(ff, clips, None, disabled, (90, 160), None, "cpu", 2, warnings.append, detect_overlap=False)
            plan_disabled = json.loads(disabled.with_suffix(".plan.json").read_text())
            self.assertEqual(plan_disabled["duration_frames"], plan_full["duration_frames"])
            duplicate = root / "duplicate.mp4"
            render(ff, [clips[0], clips[0]], None, duplicate, (90, 160), None, "cpu", 2, warnings.append)
            plan_duplicate = json.loads(duplicate.with_suffix(".plan.json").read_text())
            self.assertEqual(len(plan_duplicate["scenes"]), 1)
            self.assertEqual(len(plan_duplicate["removed_overlaps"]), 1)


if __name__ == "__main__":
    unittest.main()
