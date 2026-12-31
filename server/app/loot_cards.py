"""Offline Discord cards. All layout measurements are in output pixels."""
from functools import lru_cache
from io import BytesIO
from itertools import islice
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parent / "assets" / "cards"
W, S = 900, 2
INK = "#19142f"
WHITE = "#fff9ef"
GOLD = "#ffda77"
MINT = "#76f1ce"
SOFT = "#c6bce5"


@lru_cache(maxsize=96)
def _font(size, display):
    name = "lilita-one" if display else "nunito"
    f = ImageFont.truetype(str(ROOT / (name + ".ttf")), size * S)
    if not display:
        f.set_variation_by_axes([850])
    return f


def _clean(value):
    if value is None:
        return ""
    try:
        return " ".join(str(value)[:512].split())
    except ValueError:  # Python's integer conversion limit
        return "…"


def _load(path):
    if path:
        try:
            with Image.open(path) as im:
                return im.convert("RGBA")
        except (OSError, ValueError):
            pass


def _box(*coords):
    return tuple(round(v * S) for v in coords)


class _Card:
    def __init__(self, height):
        self.h = height
        self.im = Image.new("RGB", (W*S, height*S), INK)
        self.d = ImageDraw.Draw(self.im)
        self.sprites = []
        for y in range(height*S):
            t = max(0, 1-y/(400*S))
            self.d.line((0,y,W*S,y), (25+int(33*t),20+int(21*t),47+int(51*t)))

    def rect(self, x, y, w, h, r, color, edge=None, width=1):
        self.d.rounded_rectangle(_box(x,y,x+w,y+h), r*S, color, edge, width*S)

    def circle(self, x, y, r, color, edge=None, width=1):
        self.d.ellipse(_box(x-r,y-r,x+r,y+r), color, edge, width*S)

    def star(self, x, y, r, color=GOLD):
        self.d.polygon(_box(x,y-r,x+.27*r,y-.27*r,x+r,y,x+.27*r,y+.27*r,
                            x,y+r,x-.27*r,y+.27*r,x-r,y,x-.27*r,y-.27*r), color)

    def glow(self, x, y, radius, color):
        mask = Image.new("L", self.im.size)
        ImageDraw.Draw(mask).ellipse(_box(x-radius,y-radius,x+radius,y+radius),210)
        self.im.paste(color, (0,0,*self.im.size), mask.filter(ImageFilter.GaussianBlur(radius*S*.55)))

    def label(self, value, x, y, width, size, color=WHITE, display=False,
              align="left", minimum=22, shadow=False):
        text = _clean(value)
        if not text:
            return
        def measure(s):
            a,b,c,d = f.getbbox(s)
            return max(c-a, f.getlength(s)), d-b
        for n in range(size, min(size,minimum)-1, -1):
            f = _font(n,display)
            w,h = measure(text)
            if w <= width*S and h <= size*S:
                break
        if w > width*S or h > size*S:
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo+hi+1)//2
                w,h = measure(text[:mid]+"…")
                if w <= width*S and h <= size*S:
                    lo = mid
                else:
                    hi = mid-1
            text = text[:lo].rstrip()+"…"
        a,b,c,d = f.getbbox(text)
        px = x*S-a-{"left":0,"center":.5,"right":1}[align]*(c-a)
        py = y*S-(b+d)/2
        if shadow:
            self.d.text((px,py+3*S),text,font=f,fill="#140e2b")
        self.d.text((px,py),text,font=f,fill=color)

    def sprite(self, image, x, y, width, height, portrait=False):
        if image is None:
            return
        scale = max(1,min(width//image.width,height//image.height))
        if scale > 1:
            image = image.resize((image.width*scale,image.height*scale),Image.Resampling.NEAREST)
        if image.width > width or image.height > height:
            left = max(0,round((image.width-width)*.40))
            top = max(0,round((image.height-height)*.93))
            image = image.crop((left,top,min(image.width,left+width),min(image.height,top+height)))
            if portrait:
                mask = Image.new("L", image.size)
                ImageDraw.Draw(mask).ellipse((0,0,image.width-1,image.height-1),255)
                image = Image.composite(image,Image.new("RGBA",image.size),mask)
        self.sprites.append((image,round(x-image.width/2),round(y-image.height/2)))

    def png(self):
        self.rect(8,8,W-16,self.h-16,24,None,"#79649e",2)
        im = self.im.resize((W,self.h),Image.Resampling.LANCZOS)
        for sprite,x,y in self.sprites:
            im.paste(sprite,(x,y),sprite)
        buf = BytesIO()
        im.save(buf,"PNG",optimize=True)
        if buf.tell() >= 1_000_000:
            buf = BytesIO()
            im.quantize(256,dither=Image.Dither.NONE).save(buf,"PNG",optimize=True)
        return buf.getvalue()


def _medallion(c, image, qty, offset):
    x,y = 169,166+offset
    c.glow(x,y,142,"#8844ac")
    c.circle(x,y,133,None,"#aa74bf",2)
    c.circle(x,y,123,"#472655","#ffbb60",5)
    c.circle(x,y,111,"#eb843d","#fff3ac",3)
    for i in range(0,360,20):
        c.d.pieslice(_box(x-107,y-107,x+107,y+107),i,i+10,"#ffad49")
    c.glow(x,y,78,"#fff184")
    for dx,dy,r in [(-109,-79,17),(104,-90,10),(120,57,19),(-127,35,10),
                    (-84,98,7),(137,-40,5),(-134,-110,5),(76,-122,5)]:
        c.star(x+dx,y+dy,r,"#fff1ac")
    if image:
        c.sprite(image,x,y-4,162,156)
    else:
        c.label("?",x,y-5,140,137,"#643558",True,"center")
    c.rect(x-58,259+offset,116,46,23,INK,GOLD,3)
    c.label("×"+(_clean(qty) or "1"),x,281+offset,96,31,GOLD,True,"center")


def _title(c, name, y):
    name = _clean(name) or "Unknown item"
    if _font(43,True).getlength(name) <= 514*S:
        c.label(name,340,y,514,61,WHITE,True,shadow=True)
        return
    if len(name)>100:
        name = name[:99]+'?'
    f = _font(36,True)
    def cost(i):
        return max(f.getlength(name[:i]),f.getlength(name[i:])) + (0 if name[i].isspace() else 115*S)
    split = min(range(1,len(name)),key=cost)
    for line,dy in [(name[:split],-21),(name[split:],21)]:
        c.label(line,340,y+dy,514,39,WHITE,True,shadow=True)


def drop_card(who, item, qty, value_text, rate_text, map_name, item_png,
              mob_png=None, mob_name=None):
    """Render one loot announcement and return encoded PNG bytes."""
    mob = _load(mob_png)
    mob_name, place = _clean(mob_name), _clean(map_name)
    footer = bool(mob or mob_name or place)
    band = max(94,min(214,mob.height+20) if mob else 0)
    c = _Card(326+band if footer else 420)
    stats = [(k,_clean(v)) for k,v in (("VALUE",value_text),("DROP RATE",rate_text)) if _clean(v)]
    offset = 0 if footer else 47
    _medallion(c,_load(item_png),qty,offset)
    dy = offset + (0 if stats else 46)
    c.star(352,49+dy,13)
    c.label("RARE DROP",377,49+dy,230,30,GOLD,True)
    c.rect(548,48+dy,289,2,1,"#856188")
    c.star(846,49+dy,6)
    _title(c,item,115+dy)
    c.label("Found by",340,185+dy,128,27,SOFT)
    c.label(who,473,185+dy,381,32,MINT,True)
    if stats:
        widths = [514]
        if len(stats) == 2:
            # Let a long value borrow unused room from the adjacent field.
            needs = [max(160, round(_font(32,True).getlength(v)/S)+36) for _,v in stats]
            first = max(160,min(338,249+max(0,needs[0]-249)-max(0,needs[1]-249)))
            widths = [first,498-first]
        x = 340
        for (key,value),width in zip(stats,widths):
            c.rect(x,220+offset,width,83,15,"#191431","#524170",2)
            c.label(key,x+17,243+offset,width-34,20,SOFT)
            c.label(value,x+17,278+offset,width-34,32,GOLD if key=="VALUE" else WHITE,True)
            x += width+16
    if footer:
        cy = 320+band//2
        c.rect(28,320,844,2,1,"#564471")
        left = 44
        if mob:
            space = min(236,max(74,mob.width))
            c.sprite(mob,left+space/2,cy,space,band-16)
            left += space+14
        both = bool(mob_name and place)
        if mob_name:
            c.label(mob_name,left,cy,(452 if both else 852)-left,29,WHITE,True)
        if place:
            x = 494 if both else left+15
            c.circle(x,cy-5,12,MINT)
            c.d.polygon(_box(x-10,cy+1,x+10,cy+1,x,cy+16),MINT)
            c.circle(x,cy-5,5,INK)
            c.label(place,x+24,cy,830-x,27,SOFT)
    return c.png()


def board_card(rows, total):
    """Render up to ten players in the ranking order supplied."""
    rows = list(rows)[:10]
    c = _Card(170+100*len(rows) if rows else 382)
    c.glow(720,0,148,"#643e90")
    c.star(55,46,13)
    c.label("LEADERBOARD",80,46,350,26,GOLD,True)
    c.label("Monster Collection",42,101,614,57,WHITE,True,shadow=True)
    c.rect(674,39,184,87,18,"#241939","#8665a8",2)
    c.label(total,766,68,162,38,MINT,True,"center")
    c.label("SPECIES",766,104,156,20,SOFT,False,"center")
    if not rows:
        c.rect(30,155,840,195,20,"#251d40","#584376",2)
        for x,y,r in [(108,222,15),(142,265,7),(792,282,15),(758,240,7)]:
            c.star(x,y,r)
        c.label("No collectors yet",450,226,620,42,WHITE,True,"center")
        c.label("Collect a monster to claim first place!",450,282,650,28,SOFT,False,"center")
    for i,(name,count,paths) in enumerate(rows):
        y = 150+i*100
        accent = [GOLD,"#e1e3ff","#ffb18a"][i] if i<3 else SOFT
        c.rect(28,y,844,90,19,"#493044" if not i else "#30264d",
               "#ebac56" if not i else "#51416c",2)
        c.circle(78,y+45,27,accent if i<3 else "#211a39")
        c.label(i+1,78,y+44,46,31,INK if i<3 else SOFT,True,"center")
        images = [im for path in (paths or []) if (im:=_load(path)) is not None][:3]
        width = 308
        c.label(name,128,y+34,width,34,WHITE,True)
        c.rect(128,y+64,width,10,5,"#17122c")
        ratio = min(total,max(0,count))/total if total and total>0 else 0
        if ratio:
            c.rect(128,y+64,max(10,round(width*ratio)),10,5,MINT if i else GOLD)
        for j,im in enumerate(reversed(images)):
            c.sprite(im,661-j*87,y+45,80,78,True)
        c.rect(715,y+17,2,56,1,"#675478")
        c.label(count,791,y+44,126,39,GOLD if not i else MINT,True,"center")
    return c.png()


def _hunter_tile(c, x, y, monster, path, holder, kills):
    claimed = holder is not None
    cx = x + 101
    c.rect(x,y,202,226,18,"#392c5b" if claimed else "#28213f",
           "#80619e" if claimed else "#483b64",2)
    mob = _load(path)
    if mob:
        mob.thumbnail((176,116), Image.Resampling.NEAREST)
        if not claimed:
            mob.putalpha(mob.getchannel("A").point(lambda a: a * .62))
        scale = min(176 // mob.width, 116 // mob.height)
        cy = y + 66
        base = cy + mob.height * scale / 2
        radius = max(26, mob.width * scale * .38)
        c.d.ellipse(_box(cx-radius,base-5,cx+radius,base+5), "#1e1834")
        c.sprite(mob,cx,cy,176,116)
    else:
        c.circle(cx,y+66,34,INK,"#635180",2)
        c.label("?",cx,y+66,54,48,SOFT,True,"center")
    c.label(monster,cx,y+139,186,25,WHITE if claimed else SOFT,True,"center",20)
    c.rect(x+7,y+158,188,61,12,"#201936")
    if claimed:
        c.label(holder,cx,y+174,178,25,MINT,True,"center",20)
        unit = "kill" if kills == 1 else "kills"
        c.label(f"{kills:,} {unit}",cx,y+203,178,26,GOLD,True,"center",20)
    else:
        c.label("Unclaimed",cx,y+188,178,23,SOFT,False,"center")


def kill_board(entries, page, pages):
    """Render one page of monster records in the supplied order."""
    entries = list(islice(entries, 24))
    rows = (len(entries) + 3) // 4
    c = _Card(166 + 238 * max(1, rows))
    c.glow(720,0,148,"#643e90")
    c.star(55,46,13)
    c.label("LEADERBOARD",80,46,350,26,GOLD,True)
    c.label("Top Hunters by Monster",42,101,603,55,WHITE,True,shadow=True)
    c.rect(662,48,196,68,18,"#241939","#8665a8",2)
    c.label(f"Page {page} of {pages}",760,82,176,30,MINT,True,"center",20)
    if not entries:
        c.rect(28,150,844,212,20,"#251d40","#584376",2)
        c.label("No monsters on this page",450,256,780,38,SOFT,True,"center")
    for i, entry in enumerate(entries):
        row, col = divmod(i, 4)
        _hunter_tile(c, 28 + 214*col, 150 + 238*row, *entry)
    return c.png()
