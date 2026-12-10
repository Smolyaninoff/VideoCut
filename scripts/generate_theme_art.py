from pathlib import Path
from PIL import Image,ImageDraw
import math
root=Path('kidscut/presets/themes/assets')
colors={'winter':'#70adc9','autumn':'#c87936','halloween':'#e38d27','drawing':'#d78397','english':'#628aca','animals':'#ac8766','mother_day':'#d67d9c'}
for theme,col in colors.items():
 for idx in range(1,5):
  im=Image.new('RGBA',(320,320));d=ImageDraw.Draw(im); dark='#574653'; white='#fff9ed'
  if theme=='winter':
   if idx==1:
    for a in range(0,180,30):
     q=math.radians(a); dx=135*math.cos(q);dy=135*math.sin(q); d.line((160-dx,160-dy,160+dx,160+dy),fill=col,width=13)
   elif idx==2:
    d.ellipse((70,140,250,300),fill=white,outline=col,width=8);d.ellipse((102,35,218,155),fill=white,outline=col,width=8);d.ellipse((130,75,142,87),fill=dark);d.ellipse((178,75,190,87),fill=dark);d.polygon([(158,95),(205,108),(158,115)],fill='#e9a34b')
   elif idx==3:
    d.rectangle((145,240,175,300),fill='#967758');d.polygon([(160,20),(40,250),(280,250)],fill='#78aa8f');d.ellipse((145,8,175,38),fill='#ead27a')
   else:
    d.rounded_rectangle((90,40,230,285),radius=55,fill=col,outline=white,width=8);d.ellipse((55,145,145,230),fill=col);d.rectangle((95,245,225,290),fill=white)
  elif theme=='autumn':
   if idx==1:
    d.polygon([(160,20),(255,80),(285,160),(235,250),(160,300),(85,250),(35,160),(65,80)],fill=col,outline=white,width=8);d.line((160,40,160,285),fill='#f3d37e',width=10)
   elif idx==2:
    d.ellipse((75,85,245,280),fill='#d1a26d',outline=dark,width=7);d.pieslice((65,35,255,190),180,360,fill='#8b684e');d.rectangle((145,30,175,75),fill=dark)
   elif idx==3:
    d.rectangle((140,180,180,300),fill='#9d7856');d.ellipse((40,25,280,220),fill=col);d.ellipse((85,55,245,180),fill='#de9c4a')
   else:
    d.rounded_rectangle((115,155,205,290),radius=25,fill=white);d.pieslice((35,30,285,230),180,360,fill=col);d.ellipse((90,85,120,115),fill=white);d.ellipse((195,90,225,120),fill=white)
  elif theme=='halloween':
   if idx==1:
    d.ellipse((40,90,280,260),fill=col,outline=dark,width=8);d.rectangle((145,55,175,100),fill='#7c9855');d.polygon([(90,150),(120,125),(130,160)],fill=dark);d.polygon([(190,160),(200,125),(230,150)],fill=dark);d.arc((95,130,225,225),20,160,fill=dark,width=9)
   elif idx==2:
    d.polygon([(20,100),(95,130),(140,90),(160,125),(180,90),(225,130),(300,100),(265,200),(210,170),(160,220),(110,170),(55,200)],fill='#6c537c');d.ellipse((145,130,175,180),fill=dark)
   elif idx==3:
    for y in (95,125,155,185):d.line((130,y,45,y-40),fill=dark,width=11);d.line((190,y,275,y-40),fill=dark,width=11)
    d.ellipse((100,75,220,210),fill='#6e5679');d.ellipse((130,115,145,130),fill=white);d.ellipse((175,115,190,130),fill=white)
   else:
    d.ellipse((50,45,270,265),fill='#f6d779');d.ellipse((105,15,285,215),fill=(0,0,0,0))
  elif theme=='drawing':
   if idx==1:
    d.ellipse((35,55,285,260),fill='#eccb9c',outline=dark,width=6)
    for x,y,c in [(90,110,'#df6c77'),(150,90,'#6ea7c9'),(220,120,'#e6bb57'),(105,185,'#8dae82')]:d.ellipse((x-20,y-20,x+20,y+20),fill=c)
   elif idx==2:
    d.polygon([(65,260),(95,280),(235,70),(210,50)],fill='#b77a51');d.polygon([(210,50),(235,70),(260,25)],fill=col);d.ellipse((50,245,105,300),fill=dark)
   elif idx==3:
    d.polygon([(100,70),(200,70),(200,245),(150,295),(100,245)],fill=col,outline=dark,width=6);d.rectangle((100,90,200,125),fill=white)
   else:
    d.rounded_rectangle((65,60,255,255),radius=35,fill='#85b1ca');d.rectangle((105,35,215,75),fill=white);d.ellipse((110,105,210,205),fill=col)
  elif theme=='english':
   if idx==1:
    d.rounded_rectangle((45,45,275,275),radius=25,fill=col,outline=white,width=8);d.line((100,245,160,75,220,245),fill=white,width=18);d.line((125,185,195,185),fill=white,width=16)
   elif idx==2:
    d.rounded_rectangle((45,45,275,275),radius=25,fill='#db727a',outline=white,width=8);d.line((105,75,105,245),fill=white,width=18);d.arc((100,75,220,165),270,90,fill=white,width=18);d.arc((100,155,220,245),270,90,fill=white,width=18)
   elif idx==3:
    d.polygon([(35,65),(145,85),(160,110),(175,85),(285,65),(285,245),(175,265),(160,280),(145,265),(35,245)],fill=white,outline=col,width=10);d.line((160,110,160,275),fill=col,width=8)
   else:
    d.ellipse((45,45,275,275),fill='#e4bd62');d.arc((90,75,235,245),65,295,fill=white,width=20)
  elif theme=='animals':
   if idx==1:
    for x,y in [(80,100),(140,65),(200,65),(255,100)]:d.ellipse((x-25,y-30,x+25,y+30),fill=col)
    d.ellipse((80,140,240,270),fill=col)
   elif idx==2:
    d.ellipse((50,90,235,230),fill=col);d.polygon([(220,160),(290,100),(290,220)],fill=col);d.ellipse((100,130,115,145),fill=dark)
   elif idx==3:
    d.polygon([(60,110),(70,35),(130,85),(190,85),(250,35),(260,110)],fill=col);d.ellipse((55,75,265,265),fill=col);d.ellipse((110,140,125,155),fill=dark);d.ellipse((195,140,210,155),fill=dark)
   else:
    d.ellipse((85,15,135,180),fill=col);d.ellipse((185,15,235,180),fill=col);d.ellipse((65,95,255,280),fill=col);d.ellipse((115,150,130,165),fill=dark);d.ellipse((190,150,205,165),fill=dark)
  else:
   if idx==1:
    d.polygon([(160,280),(40,160),(40,95),(70,55),(120,50),(160,90),(200,50),(250,55),(280,95),(280,160)],fill=col)
   elif idx==2:
    for k in range(6):
     a=k*math.pi/3; x=160+75*math.cos(a);y=145+75*math.sin(a);d.ellipse((x-50,y-50,x+50,y+50),fill=col)
    d.ellipse((120,105,200,185),fill='#f5d477')
   elif idx==3:
    d.rectangle((70,115,250,270),fill=col,outline=white,width=7);d.rectangle((55,95,265,135),fill='#ebb0c4');d.rectangle((145,95,175,270),fill=white)
   else:
    d.ellipse((65,45,255,235),fill='#e3ba9a');d.ellipse((110,110,130,130),fill=dark);d.ellipse((190,110,210,130),fill=dark);d.arc((105,100,215,210),10,170,fill=dark,width=7)
  im.save(root/f'{theme}_{idx}.png',optimize=True)
# The neutral set is intentionally simple and independent of reference videos.
neutral = ['#c58f45', '#6c9d73', '#c46b68', '#698ca9']
for i, color in enumerate(neutral, 1):
    im = Image.new('RGBA', (320, 320))
    d = ImageDraw.Draw(im)
    if i == 1:
        points = []
        for n in range(10):
            radius = 140 if n % 2 == 0 else 65
            angle = -math.pi / 2 + n * math.pi / 5
            points.append((160 + radius * math.cos(angle), 160 + radius * math.sin(angle)))
        d.polygon(points, fill=color, outline='#fff7e8', width=7)
    elif i == 2:
        for k in range(6):
            angle = k * math.pi / 3
            x, y = 160 + 70 * math.cos(angle), 160 + 70 * math.sin(angle)
            d.ellipse((x - 48, y - 48, x + 48, y + 48), fill=color)
        d.ellipse((120, 120, 200, 200), fill='#fff5cb')
    elif i == 3:
        d.ellipse((35,35,285,285), fill=color, outline='#fff7e8', width=8)
        d.ellipse((98,112,118,132), fill='#352d35'); d.ellipse((202,112,222,132), fill='#352d35')
        d.arc((100,100,220,220),15,165,fill='#352d35',width=8)
    else:
        d.polygon([(160,285),(37,160),(37,95),(68,50),(120,45),(160,85),(200,45),(252,50),(283,95),(283,160)], fill=color, outline='#fff7e8', width=7)
    im.save(root / f'neutral_{i}.png', optimize=True)
