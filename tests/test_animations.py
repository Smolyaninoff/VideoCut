import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image, features
from kidscut.animations import AnimatedAsset, make_frame, prepare_layers
from kidscut.design import LAYOUTS, load_design
from kidscut.ffmpeg import FFmpeg
from kidscut.render import render
from kidscut.sidebar import geometry


class AnimationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.design=load_design('sidebar_center','winter','Занятие')
        self.frames=[]
        for name,color in [('red',(255,0,0,255)),('green',(0,255,0,255))]:
            image=Image.new('RGBA',(40,40));
            for x in range(10,30):
                for y in range(10,30): image.putpixel((x,y),color)
            self.frames.append(image)
            image.save(self.root/(name+'.png'))
        self.frames[0].save(self.root/'animation.gif',save_all=True,append_images=[self.frames[1]],duration=[100,300],loop=0,disposal=2,transparency=0)

    def config(self, entries):
        path=self.root/'effects.json'
        path.write_text(json.dumps({'version':1,'layers':entries}),encoding='utf-8')
        return path

    def layers(self, entries, *, allow=False, intensity='normal'):
        warnings=[]
        layers=prepare_layers(self.config(entries),self.design,intensity,42,3,warnings.append,allow_video=allow)
        return layers,warnings

    def test_gif_transparency_variable_timing_loop(self):
        layers,warnings=self.layers([{'kind':'asset','path':'animation.gif','position':[0,0,.2,.3], 'fade_in':0,'fade_out':0}])
        self.assertEqual(warnings,[])
        asset=layers[0].asset
        red=asset.frame(.05,True,(40,40),0)
        green=asset.frame(.15,True,(40,40),0)
        again=asset.frame(.45,True,(40,40),0)
        self.assertEqual(red.getpixel((0,0))[3],0)
        self.assertGreater(red.getpixel((20,20))[0],200)
        self.assertGreater(green.getpixel((20,20))[1],200)
        self.assertEqual(again.getpixel((20,20)),red.getpixel((20,20)))
        self.assertIsNone(asset.frame(.41,False,(40,40),0))

    def test_png_sequence_timing_and_webp(self):
        a=AnimatedAsset({'frames':['red.png','green.png'],'frame_duration':.2},self.root)
        self.assertGreater(a.frame(.1,True,(40,40),0).getpixel((20,20))[0],200)
        self.assertGreater(a.frame(.25,True,(40,40),0).getpixel((20,20))[1],200)
        if features.check('webp'):
            try:
                self.frames[0].save(self.root/'test.webp',save_all=True,append_images=[self.frames[1]],duration=[100,300],loop=0,lossless=True)
                with Image.open(self.root/'test.webp') as probe:
                    if getattr(probe,'n_frames',1)<2: self.skipTest('декодер WebP без анимации')
                b=AnimatedAsset({'path':'test.webp'},self.root)
                self.assertEqual(len(b.durations),2)
                self.assertEqual(b.durations,[.1,.3])
                self.assertGreater(b.frame(.15,True,(40,40),0).getpixel((20,20))[1],200)
            except OSError:
                self.skipTest('анимированный WebP недоступен')

    def test_effects_timeline_seed_protection_and_off(self):
        for kind in ('snow','hearts','leaves','stars','confetti'):
            layers,warnings=self.layers([{'kind':kind,'start_time':1,'end_time':2.5,'fade_in':0,'fade_out':0}])
            self.assertEqual(warnings,[])
            self.assertIsNone(make_frame(layers,.5,(360,360),self.design,'normal').getbbox())
            a=make_frame(layers,1.3,(360,360),self.design,'normal')
            b=make_frame(layers,1.3,(360,360),self.design,'normal')
            self.assertEqual(a.tobytes(),b.tobytes())
            x,y,w,h=geometry(self.design,(360,360))
            self.assertIsNone(a.crop((x,y,x+w,y+h)).getbbox())
            self.assertIsNone(make_frame(layers,2.6,(360,360),self.design,'normal').getbbox())
        layers,_=self.layers([{'kind':'snow','opacity':1}],allow=True)
        img=make_frame(layers,1,(360,360),self.design,'normal')
        x,y,w,h=geometry(self.design,(360,360))
        self.assertLessEqual(img.crop((x,y,x+w,y+h)).getchannel('A').getextrema()[1],89)
        layers,_=self.layers([{'kind':'snow'}],intensity='off')
        self.assertEqual(layers,[])

    def test_all_layouts_title_protected_and_assets_fail_soft(self):
        path=self.config([{'kind':'asset','path':'missing.gif'}, {'kind':'asset','path':'bad.gif'}, {'kind':'snow'}])
        (self.root/'bad.gif').write_bytes(b'broken')
        for name in LAYOUTS:
            design=load_design(name,'winter','Занятие')
            warnings=[]
            layers=prepare_layers(path,design,'normal',0,3,warnings.append)
            self.assertEqual(len(warnings),2)
            a=make_frame(layers,1,(360,360),design,'normal')
            x,y,w,h=design.config['title_rect']; rect=(round(x*360),round(y*360),round((x+w)*360),round((y+h)*360))
            self.assertIsNone(a.crop(rect).getbbox())

    def test_strong_flashing_is_skipped(self):
        black=Image.new('RGB',(30,30),'black'); white=Image.new('RGB',(30,30),'white')
        black.save(self.root/'flash.gif',save_all=True,append_images=[white],duration=[80,80],loop=0)
        layers,warnings=self.layers([{'kind':'asset','path':'flash.gif'}])
        self.assertEqual(layers,[])
        self.assertTrue(any('мигание' in warning for warning in warnings))

    def test_render_global_timeline_duration_and_plan(self):
        ff=FFmpeg(); src=self.root/'src.mp4'; out=self.root/'output.mp4'
        ff.encode('-y','-f','lavfi','-i','color=blue:s=80x80:r=30:d=1','-c:v','libx264','-threads','2',src)
        entries=[{'kind':'asset','frames':['red.png','green.png'],'frame_duration':.3,'position':[.03,.04,.16,.2],
                  'fade_in':0,'fade_out':0,'motion':'sway','start_time':0,'end_time':2}]
        warns=[]
        result=render(ff,[src,src],None,out,(180,180),None,'cpu',2,warns.append,sidebar=self.design,
                      detect_overlap=False,animations_path=self.config(entries),effects_intensity='normal',effects_seed=5)
        plan=json.loads(out.with_suffix('.plan.json').read_text())
        self.assertEqual(result.frames,60);self.assertEqual(plan['animation_status'],'applied')
        self.assertEqual(plan['animations'][0]['seed'],5)
        self.assertEqual(plan['duration_frames'],60)
        data=subprocess.check_output([ff.ffmpeg,'-v','error','-ss','1.05','-i',out,'-frames:v','1','-f','image2pipe','-vcodec','png','-'])
        from io import BytesIO
        frame=Image.open(BytesIO(data)).convert('RGB')
        # At 1.05 seconds the sequence is green; a reset at the 1 s cut would be red.
        r,g,b=frame.getpixel((18,20));self.assertGreater(g,r+30)
        ff.encode('-v','error','-xerror','-i',out,'-f','null','-')

if __name__=='__main__': unittest.main()
