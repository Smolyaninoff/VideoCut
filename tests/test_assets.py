import json
from pathlib import Path
import tempfile
import unittest
import subprocess
from io import BytesIO

from PIL import Image, ImageChops, ImageStat

from kidscut.ffmpeg import FFmpeg, FFmpegError
from kidscut.render import render
from kidscut.sidebar import build_overlay, load_sidebar


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.config = dict(load_sidebar(None, '', 'horizontal').config)
        Image.new('RGBA', (80, 40), (255, 0, 0, 128)).save(self.root / 'red.png')
        Image.new('RGBA', (80, 40), (0, 0, 255, 255)).save(self.root / 'blue.png')

    def load(self, assets):
        self.config['assets'] = assets
        path = self.root / 'theme.json'
        path.write_text(json.dumps(self.config), encoding='utf-8')
        return load_sidebar(path, 'Текст', 'horizontal')

    def test_layers_alpha_proportions_safe_areas_and_preview(self):
        assets = [
            {'kind': 'background', 'path': 'red.png', 'rect': [0, 0, 1, 1], 'z': 0},
            {'kind': 'frame', 'path': 'red.png', 'rect': [0, 0, 1, 1], 'z': 1},
            {'kind': 'sticker', 'path': 'blue.png', 'rect': [0.02, 0.05, 0.2, 0.2], 'opacity': 0.5, 'rotation': 90, 'z': 3},
            {'kind': 'sticker', 'path': 'red.png', 'rect': [0.02, 0.05, 0.2, 0.2], 'z': 2},
        ]
        sidebar = self.load(assets)
        used = []
        paths = [self.root / 'preview.png', self.root / 'full.png']
        build_overlay(sidebar, (720, 720), paths[0], used_assets=used)
        build_overlay(sidebar, (1440, 1440), paths[1])
        preview = Image.open(paths[0]).convert('RGBA')
        self.assertEqual(preview.getpixel((400, 300))[3], 0)
        self.assertGreater(preview.getpixel((86, 100))[2], 100)
        # A 2:1 image rotated 90 degrees remains 1:2 inside its square box.
        self.assertGreater(preview.getpixel((86, 50))[2], preview.getpixel((30, 50))[2] + 20)
        self.assertGreater(preview.getpixel((86, 170))[2], preview.getpixel((30, 170))[2] + 20)
        self.assertEqual(len(used), 4)
        self.assertEqual([x['z'] for x in used], [0, 1, 2, 3])
        self.assertTrue(all(len(x['sha256']) == 64 for x in used))
        scaled = Image.open(paths[1]).resize((720, 720), Image.Resampling.LANCZOS)
        background = Image.new('RGBA', (720, 720), '#334455')
        a = Image.alpha_composite(background, preview).convert('RGB')
        b = Image.alpha_composite(background, scaled).convert('RGB')
        self.assertLess(max(ImageStat.Stat(ImageChops.difference(a, b)).mean), 3)
        # Title safe zone matches an identical no-asset composition.
        build_overlay(load_sidebar(None, 'Текст', 'horizontal'), (720, 720), self.root / 'base.png')
        base = Image.open(self.root / 'base.png')
        self.assertEqual(ImageChops.difference(preview.crop((18,245,162,446)), base.crop((18,245,162,446))).getbbox(), None)

    def test_missing_corrupt_and_escape(self):
        (self.root / 'broken.png').write_text('invalid')
        assets = [{'kind':'sticker', 'path':p, 'rect':[0.02,0.05,0.2,0.2]} for p in ('missing.png','broken.png','blue.png')]
        warnings, used = [], []
        build_overlay(self.load(assets), (720,720), self.root/'out.png', warn=warnings.append, used_assets=used)
        self.assertEqual(len(warnings), 2)
        self.assertEqual(len(used), 1)
        with self.assertRaises(FFmpegError):
            self.load([{'kind':'frame','path':'../escape.png','rect':[0,0,1,1]}])

    def test_render_records_assets_and_fallback(self):
        ff = FFmpeg()
        src = self.root / 'source.mp4'
        ff.encode('-y','-f','lavfi','-i','color=red:s=90x160:r=30:d=0.3','-c:v','libx264','-threads','2',src)
        assets = [{'kind':'sticker','path':'blue.png','rect':[0.02,0.05,0.2,0.2]},
                  {'kind':'sticker','path':'missing.png','rect':[0.02,0.7,0.2,0.2]}]
        warnings = []
        output = self.root / 'result.mp4'
        render(ff, [src, src], None, output, (720,720), None, 'cpu', 2, warnings.append,
               sidebar=self.load(assets), detect_overlap=False)
        plan = json.loads(output.with_suffix('.plan.json').read_text())
        self.assertEqual(len(plan['layout']['assets']), 1)
        self.assertTrue(any('missing.png' in x for x in warnings))
        ff.encode('-v','error','-xerror','-i',output,'-f','null','-')
        def image_at(time):
            data = subprocess.check_output([ff.ffmpeg, '-v', 'error', '-ss', str(time), '-i', output,
                                            '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', '-'])
            return Image.open(BytesIO(data)).convert('RGB').crop((0, 0, 180, 720))
        difference = ImageChops.difference(image_at(0.1), image_at(0.4))
        self.assertLess(max(ImageStat.Stat(difference).mean), 2)

    def test_bundled_presets(self):
        for name in ('neutral','winter','autumn'):
            with self.subTest(name=name):
                preset = Path('kidscut/presets') / f'sidebar_{name}.json'
                warnings, used = [], []
                build_overlay(load_sidebar(preset, 'Занятие', 'horizontal'), (720,720), self.root/f'{name}.png', warn=warnings.append, used_assets=used)
                self.assertEqual(warnings, [])
                self.assertEqual(len(used), 3)

if __name__ == '__main__':
    unittest.main()
