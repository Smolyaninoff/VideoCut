import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from kidscut.ffmpeg import CPU, SIZES, FFmpeg, FFmpegError
from kidscut.render import read_media, render
from tests.fixtures import generate


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory(prefix="kidscut тест '")
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        cls.ff = FFmpeg()
        cls.jpeg, cls.png, cls.video, cls.music = generate(cls.work)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "kidscut", *args],
            capture_output=True, encoding="utf-8", timeout=240, check=False,
        )

    def assert_cli_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def pcm(self, output):
        data = subprocess.check_output([
            self.ff.ffmpeg, "-v", "error", "-i", output, "-map", "0:a:0",
            "-ac", "1", "-f", "s16le", "-",
        ], timeout=30)
        return struct.unpack(f"<{len(data) // 2}h", data)

    def band(self, samples, frequency):
        window = samples[48_000 * 8:48_000 * 8 + 4_800]
        step = 2 * math.pi * frequency / 48_000
        return abs(sum(
            sample * complex(math.cos(step * i), math.sin(step * i))
            for i, sample in enumerate(window)
        ))

    def test_preview_cli_mixed_sources_music_and_decode(self):
        output = self.work / "готово ' preview.mp4"
        result = self.cli(
            "render", "--quality", "preview", "--threads", "2", "--seconds", "45", "--music",
            self.music, "-o", output, self.jpeg, self.png, self.video,
        )
        self.assert_cli_ok(result)
        self.assertIn("9.13 с", result.stdout)
        self.assertIn("Материала хватило", result.stderr)
        video, audio = self.ff.probe(output)["streams"]
        self.assertEqual((video["width"], video["height"]), (540, 960))
        self.assertEqual(video["nb_frames"], "274")
        self.assertEqual((audio["codec_name"], audio["channels"]), ("aac", 2))
        self.assertNotIn("private fixture", output.read_bytes().decode("latin-1"))
        self.ff.encode("-i", output, "-f", "null", "-")

        # During the video scene the looped 440 Hz music remains, the clip's 880 Hz tone is absent.
        samples = self.pcm(output)
        self.assertGreater(self.band(samples, 440), 100_000)
        self.assertLess(self.band(samples, 880), self.band(samples, 440) * 0.02)

        # The square photo is centered and fully visible inside the darker background.
        frame = subprocess.check_output([
            self.ff.ffmpeg, "-v", "error", "-ss", "4", "-i", output,
            "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], timeout=30)
        center = (480 * 540 + 270) * 3
        self.assertGreater(frame[center], 200)
        self.assertLess(frame[center + 1], 40)
        self.assertLess(max(frame[:3]), 60)

    def test_full_cpu_has_silent_aac_and_decodes(self):
        output = self.work / "full.mp4"
        result = self.cli("render", "--threads", "2", "-o", output, self.video)
        self.assert_cli_ok(result)
        self.assertIn("Экспорт с тишиной", result.stderr)
        video, _ = self.ff.probe(output)["streams"]
        self.assertEqual((video["width"], video["height"]), (1080, 1920))
        self.assertEqual(max(map(abs, self.pcm(output))), 0)
        self.ff.encode("-i", output, "-f", "null", "-")

    def test_invalid_input_and_music_leave_valid_photo(self):
        output = self.work / "partial.mp4"
        broken = self.work / "broken.jpg"
        broken.write_text("invalid JPEG", encoding="ascii")
        result = self.cli(
            "render", "--quality", "preview", "--music", self.work / "missing.wav",
            "-o", output, broken, self.jpeg,
        )
        self.assert_cli_ok(result)
        self.assertIn("broken.jpg", result.stderr)
        self.assertIn("Экспорт с тишиной", result.stderr)
        self.assertEqual(self.ff.probe(output)["streams"][0]["nb_frames"], "105")

    def test_failure_does_not_replace_previous_output_or_source(self):
        output = self.work / "previous.mp4"
        output.write_bytes(b"previous")
        result = self.cli("render", "--quality", "preview", "-o", output, self.work / "missing.png")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output.read_bytes(), b"previous")
        original = self.video.read_bytes()
        result = self.cli("render", "-o", self.video, self.video)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.video.read_bytes(), original)

    def test_auto_retries_cpu_after_hardware_render_failure(self):
        output = self.work / "fallback.mp4"
        warnings = []
        check = self.ff.check_encoder
        encode = self.ff.encode

        def fail_hardware(*args, **kwargs):
            if "h264_amf" in args:
                raise FFmpegError("synthetic encoder failure")
            return encode(*args, **kwargs)

        with (
            patch("kidscut.render.HARDWARE", {sys.platform: "h264_amf"}),
            patch.object(self.ff, "check_encoder", side_effect=lambda e, s, t: check(e, s, t) if e == CPU else None),
            patch.object(self.ff, "encode", side_effect=fail_hardware),
        ):
            result = render(
                self.ff, [self.jpeg], None, output, SIZES["preview"], 45, "auto", 2, warnings.append,
            )
        self.assertEqual(result.encoder, CPU)
        self.assertTrue(any("Повтор на CPU" in warning for warning in warnings))
        self.assertEqual(list(self.work.glob(".kidscut-*")), [])

    def test_default_target_is_exact_with_enough_material(self):
        output = self.work / "45s.mp4"
        sources = [self.jpeg, self.video, self.png] * 5
        result = self.cli("render", "--quality", "preview", "--threads", "2", "--seconds", "45", "--no-overlap", "-o", output, *sources)
        self.assert_cli_ok(result)
        self.assertIn("45.00 с", result.stdout)
        self.assertEqual(self.ff.probe(output)["streams"][0]["nb_frames"], "1350")

    def test_mp4_without_audio_and_shorter_than_a_frame(self):
        source = self.work / "sports.mp4"
        output = self.work / "single_frame.mp4"
        self.ff.encode(
            "-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=120",
            "-frames:v", "1", "-c:v", CPU, source,
        )
        result = self.cli("render", "--quality", "preview", "-o", output, source)
        self.assert_cli_ok(result)
        self.assertEqual(self.ff.probe(output)["streams"][0]["nb_frames"], "1")
        self.ff.encode("-i", output, "-f", "null", "-")

    def test_probe_rejects_mislabeled_playlist(self):
        fake = self.work / "playlist.mp4"
        fake.write_text("ffconcat version 1.0\nfile '03 клип.mov'\n", encoding="utf-8")
        with self.assertRaises(FFmpegError):
            read_media(self.ff, fake)


if __name__ == "__main__":
    unittest.main()
