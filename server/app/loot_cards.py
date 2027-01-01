"""Offline Discord cards. All layout measurements are in output pixels."""
import math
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


# One look per inventory tab: background (bottom, top), frame edge, heading, accents, panel colours and the frame behind the item.
# An item whose tab is not known gets the plain purple card (None).
THEMES = {
    None: dict(head="RARE DROP", bg=("#19142f", "#3a2962"), edge="#79649e", accent=GOLD, who=MINT, soft=SOFT, rule="#856188", line="#564471",
               panel=("#191431", "#524170"), glow="#8844ac", halo="#aa74bf", rim="#ffbb60", plate="#472655", disk="#eb843d", shine="#fff3ac",
               ray="#ffad49", core="#fff184", spark="#fff1ac", shape="circle", motif=None),
    "Equip": dict(head="RARE EQUIP", bg=("#1c1018", "#6a1f2d"), edge="#c4606a", accent="#ffd36b", who="#ffb0a0", soft="#e6c3c6", rule="#a2525c",
                  line="#70343f", panel=("#1f1119", "#7c3a46"), glow="#c9374b", halo="#d9737c", rim="#dfe6f2", plate="#3b2430", disk="#a92f43",
                  shine="#ffd36b", ray="#c2445a", core="#ffb27a", spark="#ffe3b0", shape="shield", motif="blades"),
    "Use": dict(head="RARE USE ITEM", bg=("#0c1b33", "#14566f"), edge="#4fb6cf", accent="#7ff0ff", who="#9dffc9", soft="#b7d9e8", rule="#3f8ea8",
                line="#2b6079", panel=("#0d2038", "#2f7891"), glow="#2aa9d6", halo="#6fd3ea", rim="#c9f6ff", plate="#12405c", disk="#1f8fb5",
                shine="#b8f6ff", ray="#35a9c9", core="#d8fbff", spark="#d5fbff", shape="circle", motif="bubbles"),
    "Setup": dict(head="RARE SET-UP ITEM", bg=("#102016", "#2f5c34"), edge="#79b665", accent="#d8f27a", who="#ffe08a", soft="#c9dfbd",
                  rule="#5f8f4e", line="#43683a", panel=("#122418", "#4d7a42"), glow="#5aa84a", halo="#93c77c", rim="#d9a865", plate="#6b4526",
                  disk="#5d9a4a", shine="#f1ffb8", ray="#74b35b", core="#f4ffc9", spark="#efffc0", shape="square", motif="planks"),
    "Etc": dict(head="RARE ETC ITEM", bg=("#1d150e", "#6b4718"), edge="#c9954a", accent="#ffc45c", who="#8ff0d2", soft="#e4d0ad", rule="#9a743c",
                line="#6e5128", panel=("#221a10", "#80602f"), glow="#c07d22", halo="#d8a85a", rim="#ffd27a", plate="#4a3418", disk="#a86d22",
                shine="#ffe6a3", ray="#c4842c", core="#ffefb5", spark="#ffe9b0", shape="hexagon", motif="hexes"),
    "Cash": dict(head="RARE CASH ITEM", bg=("#23102c", "#8a1f6e"), edge="#ff8fd0", accent="#ffe27a", who="#a8f4ff", soft="#f1c6e4",
                 rule="#c05a9f", line="#82356c", panel=("#2a1032", "#a3458a"), glow="#ff4fb4", halo="#ff9bd5", rim="#ffe27a", plate="#6d1c5c",
                 disk="#e8479f", shine="#fff0b0", ray="#ff74bd", core="#fff3c4", spark="#fff2bd", shape="burst", motif="coins"),
}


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
    def __init__(self, height, theme=None):
        self.theme = theme or THEMES[None]
        self.h = height
        bottom, top = (tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in self.theme["bg"])
        self.im = Image.new("RGB", (W*S, height*S), bottom)
        self.d = ImageDraw.Draw(self.im)
        self.sprites = []
        for y in range(height*S):
            t = max(0, 1-y/(400*S))
            self.d.line((0,y,W*S,y), tuple(a+int((b-a)*t*.65) for a,b in zip(bottom,top)))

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
        self.rect(8,8,W-16,self.h-16,24,None,self.theme["edge"],2)
        im = self.im.resize((W,self.h),Image.Resampling.LANCZOS)
        for sprite,x,y in self.sprites:
            im.paste(sprite,(x,y),sprite)
        buf = BytesIO()
        im.save(buf,"PNG",optimize=True)
        if buf.tell() >= 1_000_000:
            buf = BytesIO()
            im.quantize(256,dither=Image.Dither.NONE).save(buf,"PNG",optimize=True)
        return buf.getvalue()


def _outline(shape, x, y, r):
    """The frame's corner points around (x, y); r is the half width."""
    if shape == "shield":
        return [(x+r*a, y+r*b) for a,b in ((0,-1.06),(.93,-.80),(.93,.08),(.74,.54),(.42,.86),(0,1.09),(-.42,.86),(-.74,.54),(-.93,.08),(-.93,-.80))]
    if shape == "hexagon":
        return [(x+r*1.08*math.cos(math.radians(a)), y+r*1.08*math.sin(math.radians(a))) for a in range(-90,270,60)]
    if shape == "burst":
        return [(x+r*(1.1 if i%2==0 else .93)*math.cos(math.radians(i*11.25-90)), y+r*(1.1 if i%2==0 else .93)*math.sin(math.radians(i*11.25-90)))
                for i in range(32)]
    return [(x+r*math.cos(math.radians(a)), y+r*math.sin(math.radians(a))) for a in range(0,360,3)]


def _frame(c, x, y, r, fill, edge, width):
    shape = c.theme["shape"]
    if shape == "square":
        c.rect(x-r*.95, y-r*.95, r*1.9, r*1.9, r*.2, fill, edge, width)
        return
    points = [(px*S, py*S) for px,py in _outline(shape,x,y,r)]
    c.d.polygon(points, fill=fill)
    c.d.line(points+points[:2], fill=edge, width=width*S, joint="curve")


def _motif(c):
    """A faint pattern on the right of the card, drawn before anything else."""
    kind = c.theme["motif"]
    if not kind:
        return
    layer = Image.new("L", c.im.size)
    d = ImageDraw.Draw(layer)
    line = lambda pts, w=2: d.line([(px*S,py*S) for px,py in pts], fill=34, width=w*S, joint="curve")
    oval = lambda x,y,r,w=2: d.ellipse(_box(x-r,y-r,x+r,y+r), outline=34, width=w*S)
    if kind == "blades":                                  # two crossed swords
        for sx in (-1,1):
            at = lambda a,b: (772+sx*a, 112+b)
            line([at(-92,-92),at(58,58)],11)
            line([at(34,66),at(66,34)],11)
            line([at(50,50),at(86,86)],15)
    elif kind == "bubbles":
        for x,y,r in ((822,74,38),(766,132,19),(846,168,13),(722,62,11),(868,262,24),(690,190,8),(786,30,9),(640,36,14)):
            oval(x,y,r,3)
            oval(x-r*.35,y-r*.35,max(2,r*.16),2)
    elif kind == "planks":
        for i,y in enumerate(range(34,c.h,46)):
            line([(590,y),(884,y)],3)
            line([(660+(i%3)*80,y),(660+(i%3)*80,y+46)],3)
    elif kind == "hexes":
        for row,y in enumerate(range(20,190,51)):
            for x in range(660+(row%2)*30,900,60):
                pts = [(x+33*math.cos(math.radians(a)), y+33*math.sin(math.radians(a))) for a in range(-90,271,60)]
                line(pts,3)
    elif kind == "coins":
        for x,y,r in ((815,70,40),(758,128,27),(852,152,21),(706,52,16),(866,268,26),(660,30,11)):
            oval(x,y,r,4)
            oval(x,y,r*.62,2)
    c.im.paste(c.theme["accent"], (0,0,*c.im.size), layer)


def _medallion(c, image, qty, offset):
    t = c.theme
    x,y = 169,166+offset
    c.glow(x,y,142,t["glow"])
    _frame(c,x,y,133,None,t["halo"],2)
    _frame(c,x,y,123,t["plate"],t["rim"],5)
    _frame(c,x,y,111,t["disk"],t["shine"],3)
    if t["shape"] in ("circle","burst"):
        r = 107 if t["shape"] == "circle" else 96
        for i in range(0,360,20):
            c.d.pieslice(_box(x-r,y-r,x+r,y+r),i,i+10,t["ray"])
    else:
        _frame(c,x,y,88,t["ray"],t["shine"],1)
    c.glow(x,y,78,t["core"])
    for dx,dy,r in [(-109,-79,17),(104,-90,10),(120,57,19),(-127,35,10),
                    (-84,98,7),(137,-40,5),(-134,-110,5),(76,-122,5)]:
        c.star(x+dx,y+dy,r,t["spark"])
    if image:
        c.sprite(image,x,y-4,162,156)
    else:
        c.label("?",x,y-5,140,137,"#643558",True,"center")
    c.rect(x-58,259+offset,116,46,23,t["bg"][0],t["accent"],3)
    c.label("×"+(_clean(qty) or "1"),x,281+offset,96,31,t["accent"],True,"center")


def _avatar(c, data, x, y, size):
    """A round picture centred on (x, y). -> False when the data is not a readable picture."""
    try:
        with Image.open(BytesIO(data)) as im:
            if im.width * im.height > 4_000_000:
                return False
            face = im.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    except Exception:
        return False
    mask = Image.new("L", (size*4, size*4))
    ImageDraw.Draw(mask).ellipse((0, 0, size*4-1, size*4-1), 255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    c.circle(x, y, size/2+3, c.theme["who"])
    c.sprites.append((Image.composite(face, Image.new("RGBA", face.size), mask), round(x-size/2), round(y-size/2)))
    return True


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
              mob_png=None, mob_name=None, tab=None, avatar_png=None):
    """Render one loot announcement and return encoded PNG bytes."""
    mob = _load(mob_png)
    mob_name, place = _clean(mob_name), _clean(map_name)
    footer = bool(mob or mob_name or place)
    band = max(94,min(214,mob.height+20) if mob else 0)
    t = THEMES.get(tab, THEMES[None])
    c = _Card(326+band if footer else 420, t)
    _motif(c)
    stats = [(k,_clean(v)) for k,v in (("VALUE",value_text),("DROP RATE",rate_text)) if _clean(v)]
    offset = 0 if footer else 47
    _medallion(c,_load(item_png),qty,offset)
    dy = offset + (0 if stats else 46)
    c.star(352,49+dy,13,t["accent"])
    c.label(t["head"],377,49+dy,330,30,t["accent"],True)
    after = 389+round(_font(30,True).getlength(t["head"])/S)
    c.rect(after,48+dy,837-after,2,1,t["rule"])
    c.star(846,49+dy,6,t["accent"])
    _title(c,item,115+dy)
    c.label("Found by",340,185+dy,128,27,t["soft"])
    left = 473
    if avatar_png and _avatar(c,avatar_png,left+23,185+dy,40):
        left += 56
    c.label(who,left,185+dy,854-left,32,t["who"],True)
    if stats:
        widths = [514]
        if len(stats) == 2:
            # Let a long value borrow unused room from the adjacent field.
            needs = [max(160, round(_font(32,True).getlength(v)/S)+36) for _,v in stats]
            first = max(160,min(338,249+max(0,needs[0]-249)-max(0,needs[1]-249)))
            widths = [first,498-first]
        x = 340
        for (key,value),width in zip(stats,widths):
            c.rect(x,220+offset,width,83,15,*t["panel"],2)
            c.label(key,x+17,243+offset,width-34,20,t["soft"])
            c.label(value,x+17,278+offset,width-34,32,t["accent"] if key=="VALUE" else WHITE,True)
            x += width+16
    if footer:
        cy = 320+band//2
        c.rect(28,320,844,2,1,t["line"])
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
            c.circle(x,cy-5,12,t["who"])
            c.d.polygon(_box(x-10,cy+1,x+10,cy+1,x,cy+16),t["who"])
            c.circle(x,cy-5,5,t["bg"][0])
            c.label(place,x+24,cy,830-x,27,t["soft"])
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
