import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageStat
from kidscut.design import LAYOUTS, THEMES, _available, _intersects, choose_layout, load_design
from kidscut.ffmpeg import FFmpeg, FFmpegError
from kidscut.sidebar import build_overlay, geometry


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)

    def test_all_layouts_themes_and_protected_slots(self):
        for layout in LAYOUTS:
            for theme in THEMES:
                with self.subTest(layout=layout, theme=theme):
                    design=load_design(layout,theme,'Развитие речи',subtitle='2–3 года')
                    meta=design.design
                    self.assertEqual((meta['id'],meta['theme']), (layout,theme))
                    slots=meta['geometry']['slots']
                    self.assertFalse(_intersects(meta['geometry']['title_rect'],meta['geometry']['video_rect']))
                    for i,slot in enumerate(slots):
                        self.assertFalse(_intersects(slot['rect'],meta['geometry']['video_rect']))
                        self.assertFalse(_intersects(slot['rect'],meta['geometry']['title_rect']))
                        self.assertFalse(any(_intersects(slot['rect'], other['rect']) for other in slots[:i]))
                    assets=[x['path'] for x in design.config['assets'] if x['kind']=='sticker']
                    self.assertEqual(len(assets),len(set(assets)))
                    self.assertFalse(meta['missing_assets'])
                    geometry(design,(720,720))

    def test_long_cyrillic_and_preview_full(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                design=load_design(layout,'winter','Развивающее занятие',subtitle='2–3 года')
                info={}
                p=self.root/(layout+'a.png'); q=self.root/(layout+'b.png')
                build_overlay(design,(720,720),p,font_info=info)
                build_overlay(design,(1440,1440),q)
                self.assertIn('name',info)
                a=Image.open(p).convert('RGBA'); b=Image.open(q).resize((720,720),Image.Resampling.LANCZOS).convert('RGBA')
                bg=Image.new('RGBA',(720,720),'#203040')
                delta=ImageChops.difference(Image.alpha_composite(bg,a).convert('RGB'),Image.alpha_composite(bg,b).convert('RGB'))
                self.assertLess(max(ImageStat.Stat(delta).mean),4)
                x,y,w,h=geometry(design,(720,720))
                self.assertEqual(a.getpixel((x+w//2,y+h//2))[3],0)

    def test_auto_reproducibility_and_zero_assets(self):
        self.assertEqual(choose_layout('Очень длинное название занятия',4,['sidebar_top'],seed=42),
                         choose_layout('Очень длинное название занятия',4,['sidebar_top'],seed=42))
        with patch('kidscut.design._available', return_value=[]):
            design=load_design('auto','winter','Занятие',seed=42)
        self.assertEqual(design.design['id'],'sidebar_minimal')
        self.assertIn('нет доступных',design.design['selection_reason'])
        used=[]
        p=self.root/'empty.png'
        build_overlay(design,(720,720),p,used_assets=used)
        self.assertEqual(used,[])
        self.assertEqual(Image.open(p).getpixel((400,400))[3],0)

    def test_long_auto_title_and_overflow(self):
        title = 'Познавательные и развивающие занятия для малышей'
        design = load_design('auto', 'winter', title, subtitle='2–3 года')
        self.assertIn(design.design['id'], ('sidebar_vertical', 'sidebar_minimal'))
        build_overlay(design, (720,720), self.root/'long.png')
        with self.assertRaises(FFmpegError):
            load_design('sidebar_center', 'winter', 'А' * 121)

    def test_available_checks_corrupt_and_rejects_escape(self):
        path=self.root/'theme.json'
        Image.new('RGBA',(10,10),'red').save(self.root/'ok.png')
        (self.root/'bad.png').write_text('broken')
        items=[{'id':str(i),'path':p} for i,p in enumerate(('ok.png','bad.png','missing.png','../escape.png'))]
        self.assertEqual([x['path'] for x in _available(path,items)], ['ok.png'])

    def test_cli_writes_design_and_preserves_duration(self):
        ff=FFmpeg(); src=self.root/'source.mp4'; output=self.root/'out.mp4'
        ff.encode('-y','-f','lavfi','-i','color=red:s=90x160:r=30:d=0.4','-c:v','libx264','-threads','2',src)
        result=subprocess.run([sys.executable,'-m','kidscut','render','--layout','festive_frame','--theme','winter','--seed','42',
                               '--title','Весёлое занятие','--subtitle','2–3 года','--quality','preview','--threads','2','--no-overlap','-o',str(output),str(src)],capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stderr)
        plan=json.loads(output.with_suffix('.plan.json').read_text())
        self.assertEqual(plan['layout']['id'],'festive_frame')
        self.assertEqual(plan['layout']['theme'],'winter')
        self.assertEqual(plan['layout']['seed'],42)
        self.assertEqual(plan['layout']['subtitle'],'2–3 года')
        self.assertEqual(len(plan['layout']['assets']),5)
        self.assertEqual(plan['duration_frames'],12)
        self.assertIn('name',plan['layout']['font'])
        ff.encode('-v','error','-xerror','-i',output,'-f','null','-')

if __name__ == '__main__':
    unittest.main()
