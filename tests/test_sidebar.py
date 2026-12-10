import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image, ImageChops

from kidscut.ffmpeg import FFmpeg, FFmpegError
from kidscut.sidebar import build_overlay, geometry, load_sidebar


class SidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name)
        cls.ff = FFmpeg()

    def cli(self, *args):
        return subprocess.run(
            [__import__("sys").executable, "-m", "kidscut", "render", *map(str, args)],
            capture_output=True, encoding="utf-8", timeout=180,
        )

    def frame(self, path):
        raw = subprocess.check_output([
            self.ff.ffmpeg, "-v", "error", "-i", path, "-frames:v", "1",
            "-pix_fmt", "rgb24", "-f", "image2pipe", "-vcodec", "png", "-",
        ])
        from io import BytesIO
        return Image.open(BytesIO(raw)).convert("RGB")

    def test_title_bounds_and_validation(self):
        for orientation in ("horizontal", "vertical"):
            with self.subTest(orientation=orientation):
                preset = load_sidebar(None, "КОМПЛЕКСНОЕ\nРАЗВИТИЕ", orientation)
                path = self.root / f"{orientation}.png"
                x, _, _, _ = build_overlay(preset, (720, 720), path)
                image = Image.open(path)
                self.assertEqual(image.size, (x, 720))
                background = Image.new("RGBA", image.size, preset.config["sidebar_color"])
                bbox = ImageChops.difference(image.convert("RGB"), background.convert("RGB")).getbbox()
                self.assertIsNotNone(bbox)
                self.assertLessEqual(bbox[2], x)
                self.assertGreaterEqual(bbox[0], 18)
                self.assertLessEqual(bbox[2], 162)
                self.assertGreaterEqual(bbox[1], 245)
                self.assertLessEqual(bbox[3], 447)
        blank = load_sidebar(None, "", "horizontal")
        build_overlay(blank, (720, 720), self.root / "blank.png")
        with self.assertRaises(FFmpegError):
            build_overlay(load_sidebar(None, "Д" * 120, "horizontal"), (720, 720), self.root / "long.png")
        no_font = dict(blank.config, fonts=["/nonexistent/kidscut-font.ttf"])
        font_config = self.root / "no-font.json"
        font_config.write_text(json.dumps(no_font))
        with self.assertRaises(FFmpegError):
            build_overlay(load_sidebar(font_config, "Текст", "horizontal"), (720, 720), self.root / "no-font.png")
        bad = dict(blank.config, video_rect=[0.1, 0, 0.9, 1])
        config = self.root / "bad.json"
        config.write_text(json.dumps(bad))
        with self.assertRaises(FFmpegError):
            load_sidebar(config, "название", "horizontal")

    def test_square_profiles_aspects_and_legacy_vertical(self):
        for width, height in ((144, 192), (90, 160), (160, 90)):
            source = self.root / f"source-{width}-{height}.mp4"
            self.ff.encode(
                "-y", "-f", "lavfi", "-i", f"color=red:s={width}x{height}:r=30:d=0.2",
                "-c:v", "libx264", "-threads", "2", source,
            )
            output = self.root / f"output-{width}-{height}.mp4"
            result = self.cli("--profile", "square_vk", "--quality", "preview", "--title", "Я сам", "-o", output, source)
            self.assertEqual(result.returncode, 0, result.stderr)
            frame = self.frame(output)
            self.assertEqual(frame.size, (720, 720))
            box = frame.crop((180, 10, 710, 710))
            red = box.point(lambda value: value)
            pixels = red.load()
            xs, ys = [], []
            for y in range(0, box.height, 4):
                for x in range(0, box.width, 4):
                    r, g, b = pixels[x, y]
                    if r > 170 and g < 80 and b < 80:
                        xs.append(x)
                        ys.append(y)
            self.assertTrue(xs and ys)
            measured = (max(xs) - min(xs) + 4) / (max(ys) - min(ys) + 4)
            self.assertAlmostEqual(measured, width / height, delta=0.03)
            self.assertLess(frame.getpixel((90, 400))[0], 220)
            self.ff.encode("-i", output, "-f", "null", "-")
        output = self.root / "full.mp4"
        result = self.cli("--profile", "square_vk", "--title", "Я сам", "-o", output, source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.frame(output).size, (1440, 1440))
        data = json.loads(output.with_suffix(".plan.json").read_text())
        self.assertEqual(data["layout"]["title"], "Я сам")
        preview = self.frame(self.root / f"output-{width}-{height}.mp4")
        full_scaled = self.frame(output).resize((720, 720), Image.Resampling.LANCZOS)
        difference = ImageChops.difference(preview, full_scaled)
        stat = __import__("PIL.ImageStat", fromlist=["Stat"]).Stat(difference)
        self.assertLess(max(stat.mean), 4)
        legacy = self.root / "legacy.mp4"
        result = self.cli("--quality", "preview", "-o", legacy, source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.frame(legacy).size, (540, 960))

    def test_sidebar_stable_across_cuts_and_original_audio_removed(self):
        clips = []
        for name, color in (("a", "red"), ("b", "blue")):
            source = self.root / f"{name}.mp4"
            self.ff.encode(
                "-y", "-f", "lavfi", "-i", f"color={color}:s=144x192:r=30:d=0.5",
                "-f", "lavfi", "-i", "sine=frequency=880:duration=0.5",
                "-c:v", "libx264", "-threads", "2", "-c:a", "aac", source,
            )
            clips.append(source)
        output = self.root / "cuts.mp4"
        result = self.cli("--profile", "square_vk", "--quality", "preview", "--title",
                          "Развитие речи", "-o", output, *clips)
        self.assertEqual(result.returncode, 0, result.stderr)
        def sample(seconds):
            from io import BytesIO
            data = subprocess.check_output([
                self.ff.ffmpeg, "-v", "error", "-ss", str(seconds), "-i", output,
                "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-",
            ])
            return Image.open(BytesIO(data)).convert("RGB").crop((0, 0, 180, 720))
        stat = __import__("PIL.ImageStat", fromlist=["Stat"]).Stat(
            ImageChops.difference(sample(0.2), sample(0.7))
        )
        self.assertLess(max(stat.mean), 2)
        pcm = subprocess.check_output([
            self.ff.ffmpeg, "-v", "error", "-i", output, "-map", "0:a:0", "-f", "s16le", "-",
        ])
        self.assertTrue(pcm)
        self.assertEqual(max(pcm), 0)

    def test_rotated_video_and_user_config(self):
        source = self.root / "rotation-src.mp4"
        rotated = self.root / "rotation.mp4"
        self.ff.encode("-y", "-f", "lavfi", "-i", "color=red:s=160x90:r=30:d=0.2",
                       "-c:v", "libx264", "-threads", "2", source)
        self.ff.encode("-display_rotation", "90", "-i", source, "-c", "copy", rotated)
        config = dict(load_sidebar(None, "", "horizontal").config, sidebar_color="#123456")
        config_path = self.root / "custom.json"
        config_path.write_text(json.dumps(config))
        output = self.root / "custom.mp4"
        result = self.cli("--layout", "sidebar", "--quality", "preview", "--template", config_path,
                          "--title", "Кириллица", "--title-orientation", "vertical", "-o", output, rotated)
        self.assertEqual(result.returncode, 0, result.stderr)
        frame = self.frame(output)
        self.assertGreater(frame.getpixel((445, 60))[0], 170)
        r, g, b = frame.getpixel((20, 20))
        self.assertLess(abs(r - 18) + abs(g - 52) + abs(b - 86), 30)
        self.ff.encode("-i", output, "-f", "null", "-")


if __name__ == "__main__":
    unittest.main()
