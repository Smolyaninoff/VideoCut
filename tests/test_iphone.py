"""Синтетические проверки импорта iPhone без персональных медиа."""

from pathlib import Path
from shutil import which
from struct import pack
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image, ImageDraw
from pillow_heif import register_heif_opener

from kidscut.ffmpeg import FFmpeg, SIZES
from kidscut.render import read_media, render


class IPhoneTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.ff = FFmpeg()
        self.warnings = []
        self.output = self.root / "result.mp4"

    def render(self, *sources):
        return render(
            self.ff, list(sources), None, self.output, SIZES["preview"],
            30, "cpu", 2, self.warnings.append,
        )

    def frame(self):
        data = subprocess.check_output([
            self.ff.ffmpeg, "-v", "error", "-i", self.output, "-frames:v", "1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], timeout=30)
        return Image.frombytes("RGB", SIZES["preview"], data)

    def test_capture_order_and_filename_fallback(self):
        def clip(name, capture=None):
            path = self.root / name
            tags = ["-metadata", "com.apple.quicktime.location.ISO6709=+00.0+000.0/"]
            if capture:
                tags += ["-metadata", f"com.apple.quicktime.creationdate={capture}"]
            self.ff.encode(
                "-f", "lavfi", "-i", "color=s=32x32:r=30", "-frames:v", "2",
                "-c:v", "libx264", "-movflags", "use_metadata_tags", *tags, path,
            )
            return path

        later = clip("a.mov", "2020-01-01T10:01:00+00:00")
        earlier = clip("b.mov", "2020-01-01T11:00:00+01:00")
        unknown = clip("c.mov", "2020-01-01T06:00:00")
        self.assertEqual(set(self.ff.probe(earlier)["format"]["tags"]), {"com.apple.quicktime.creationdate"})
        for clips, mode, expected in (
            ([later, earlier], "capture", [earlier, later]),
            ([unknown, earlier, later], "capture", [later, earlier, unknown]),
            ([later, earlier], "input", [later, earlier]),
        ):
            with self.subTest(mode=mode, clips=len(clips)), patch("kidscut.render.assemble") as assemble:
                render(self.ff, clips, None, self.output, SIZES["preview"],
                       45, "cpu", 2, self.warnings.append, order=mode)
                self.assertEqual([item.path for item in assemble.call_args.args[1]], [path.resolve() for path in expected])
        self.assertTrue(any("порядок имён" in message for message in self.warnings))

    def test_jpeg_and_heif_rotation_and_original_integrity(self):
        register_heif_opener()
        image = Image.new("RGB", (192, 96), "red")
        ImageDraw.Draw(image).rectangle((96, 0, 191, 95), fill="blue")
        exif = Image.Exif()
        exif[274] = 6
        for suffix, codec in (("jpg", "JPEG"), ("heif", "HEIF"), ("heic", "HEIF")):
            with self.subTest(suffix=suffix):
                path = self.root / f"photo.{suffix}"
                image.save(path, format=codec, exif=exif.tobytes() if suffix == "heic" else exif)
                original = path.read_bytes()
                self.assertEqual(self.render(path).frames, 105)
                frame = self.frame()
                self.assertGreater(frame.getpixel((270, 240))[0], 160)
                self.assertGreater(frame.getpixel((270, 720))[2], 160)
                self.assertEqual(path.read_bytes(), original)

    def video(self, *, graph="color=lime:s=192x96:r=30", live=None):
        path = self.root / "source.mov"
        metadata = ["-movflags", "use_metadata_tags",
                    "-metadata", f"com.apple.quicktime.content.identifier={live}"] if live else []
        self.ff.encode(
            "-y", "-f", "lavfi", "-i", graph, "-frames:v", "3", "-c:v",
            "libx265", "-threads", "2", "-x265-params", "pools=1:frame-threads=1",
            "-tag:v", "hvc1", *metadata, path,
        )
        return path

    def test_hevc_and_display_matrix(self):
        original = self.video()
        rotated = self.root / "rotated.mov"
        self.ff.encode("-display_rotation", "90", "-i", original, "-c", "copy", rotated)
        self.assertEqual(self.render(rotated).frames, 3)
        frame = self.frame()
        self.assertGreater(frame.getpixel((270, 200))[1], 160)
        self.assertLess(frame.getpixel((10, 480))[1], 70)
        self.assertFalse(self.ff.probe(self.output)["streams"][0].get("side_data_list"))

    def test_hdr_ramps_tone_map_and_keep_highlight_detail(self):
        for transfer in ("smpte2084", "arib-std-b67"):
            with self.subTest(transfer=transfer):
                path = self.video(graph=(
                    "nullsrc=s=128x64:r=30,format=yuv420p10le,"
                    "geq=lum=64+876*X/127:cb=512:cr=512,"
                    f"setparams=range=limited:color_trc={transfer}:color_primaries=bt2020:colorspace=bt2020nc"
                ))
                self.assertEqual(self.render(path).frames, 3)
                frame = self.frame()
                levels = [frame.getpixel((x, 480))[0] for x in (30, 180, 350, 470, 510)]
                self.assertEqual(levels, sorted(levels))
                self.assertGreater(levels[-1] - levels[2], 5, levels)
                self.assertGreater(levels[-1] - levels[0], 100, levels)
                self.ff.encode("-i", self.output, "-f", "null", "-")

    def test_live_photo_identifier_pair_and_fallback(self):
        identifier = uuid4()
        video = self.video(live=identifier)
        photo = self.root / "other-name.jpg"
        Image.new("RGB", (192, 96), "red").save(photo)
        self.assertEqual(read_media(self.ff, video).live, identifier)
        with patch("kidscut.render.photo_live_id", return_value=identifier):
            self.assertEqual(self.render(photo, video).frames, 3)
            self.assertGreater(self.frame().getpixel((270, 480))[1], 150)
            self.assertEqual(self.render(photo).frames, 105)
            hdr = self.video(
                live=identifier,
                graph="color=white:s=128x64:r=30,format=yuv420p10le,"
                "setparams=range=limited:color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc",
            )
            with patch.object(self.ff, "hdr_error", return_value="HDR недоступен"):
                self.assertEqual(self.render(photo, hdr).frames, 105)
                self.assertTrue(any("HDR недоступен" in msg for msg in self.warnings))

    @unittest.skipUnless(which("exiftool"), "ExifTool не установлен")
    def test_live_photo_reads_apple_maker_note(self):
        identifier = uuid4()
        value = str(identifier).encode("ascii") + bytes(1)
        note = b"Apple iOS\0\0\1MM" + pack(">HHHIII", 1, 17, 2, len(value), 32, 0) + value
        exif = Image.Exif()
        exif[271] = "Apple"
        exif[34665] = {37500: note}
        for suffix, codec in (("jpg", "JPEG"), ("heic", "HEIF")):
            with self.subTest(suffix=suffix):
                register_heif_opener()
                photo = self.root / f"maker-note.{suffix}"
                Image.new("RGB", (192, 96), "red").save(photo, format=codec, exif=exif.tobytes())
                video = self.video(live=identifier)
                self.assertEqual(self.render(photo, video).frames, 3)

    def test_same_name_without_photo_metadata_remains_two_scenes(self):
        video = self.video(live=uuid4())
        photo = video.with_suffix(".jpg")
        Image.new("RGB", (192, 96), "red").save(photo)
        with patch("kidscut.render.photo_live_id", return_value=None):
            self.assertEqual(self.render(photo, video).scenes, 2)
