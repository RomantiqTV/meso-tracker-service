"""The Hunting Board's image cards: the live card, the "Hunt complete" recap and the board header, drawn with Pillow in the app's look
(the overlay's orange title bar and brown frame, a parchment bounty scroll, the website's Lilita One / Fredoka / Nunito, Twemoji emblems).
All art is drawn here; no game assets. Every render takes only what the hunter chose to share: a missing field simply drops its tile or panel
and the layout closes up. Pure functions -> PNG bytes; hunts.py falls back to a text-only card if drawing ever fails.
Assets (app/assets/hunt): fonts (OFL 1.1) and emoji PNGs (CC-BY 4.0), see LICENSES.md there."""
import functools
import io
import json
import math
import os
import random
import unicodedata

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

S = 2                                       # drawn at 2x, scaled down: smooth edges without per-shape antialiasing
W = 1200
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "hunt")

OUTER, EDGE_HI, FRAME_TOP, FRAME_BOT = "#7a3b0c", "#ffb347", "#ffe6bd", "#e8801c"
INK, MUTED, HEAD = "#3b1d06", "#74553a", "#d9701a"
PARCH, PARCH_EDGE, PARCH_HI = "#fff4dc", "#e3b46a", "#fffbee"
GOLD, GOLD_DK = "#f0ae1a", "#a86a08"
SKY_TOP, SKY_BOT, SHADE = "#69c3fb", "#aadcff", "#2b78b8"
BTN = {"orange": ("#ffc65c", "#e8801c", "#7a3b0c"), "blue": ("#8fd4ff", "#3a9be0", "#1f5f94"), "green": ("#9ce08a", "#3a9a3a", "#1f5a1f"),
       "gold": ("#ffe48a", "#f0ae1a", "#a86a08"), "red": ("#ff9a8a", "#d63a2a", "#7d1f15"), "purple": ("#d7b4ff", "#8a55d6", "#4b2580"),
       "teal": ("#9df0dc", "#2fae8e", "#17614f")}
PACE = {"rising": ("HEATING UP", "#f08a1d", "#b85a0a", "🔥"), "steady": ("STEADY", "#f0ae1a", "#a86a08", "⚖️"),
        "falling": ("COOLING OFF", "#5fbbf8", "#2b78b8", "🧊"), "paused": ("ON A BREAK", "#a08a70", "#6b5640", "⏸️")}
BADGE_STYLE = {"Marathon": ("🏃", "#d9701a", "#8a3e06"), "Level up": ("⭐", "#f0ae1a", "#a86a08"), "Explorer": ("🧭", "#3a9be0", "#1f5f94"),
               "Finished strong": ("🔥", "#e8551c", "#8a2a06"), "Spawn sweeper": ("💀", "#8a55d6", "#4b2580")}


# ---------------------------------------------------------------------------------------------------------------------- kit
@functools.lru_cache(maxsize=64)
def font(name, size, weight=None):
    f = ImageFont.truetype(os.path.join(ASSETS, "fonts", name + ".ttf"), int(size * S))
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f


@functools.lru_cache(maxsize=4)
def _cmap(name):
    try:
        return frozenset(json.load(open(os.path.join(ASSETS, "fonts", name + ".cmap.json"))))
    except Exception:
        return frozenset(range(32, 127))


def fit(t, name="lilita-one"):
    """Text the font can draw: accents folded (é -> e), anything else dropped. Discord names can hold any script; the card text keeps the real name."""
    ok = _cmap(name)
    out = []
    for ch in str(t or ""):
        if ord(ch) in ok:
            out.append(ch)
            continue
        base = unicodedata.normalize("NFKD", ch)
        out.extend(c for c in base if ord(c) in ok)
    return " ".join("".join(out).split())


@functools.lru_cache(maxsize=64)
def _emoji_img(ch):
    code = "-".join(f"{ord(c):x}" for c in ch if ord(c) != 0xFE0F)
    try:
        return Image.open(os.path.join(ASSETS, "emoji", code + ".png")).convert("RGBA")
    except Exception:
        return None


def emoji(img, xy, ch, size):
    e = _emoji_img(ch)
    if e is None:
        return
    px = int(size * S)
    e = e.resize((px, px), Image.LANCZOS)
    x, y = s(*xy)
    img.alpha_composite(e, (int(x - px / 2), int(y - px / 2)))


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    a, b = hexrgb(a), hexrgb(b)
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def s(*v):
    return [x * S for x in v]


def vgrad(img, box, top, bot, radius=0):
    x0, y0, x1, y1 = (int(round(v)) for v in s(*box))
    if x1 <= x0 or y1 <= y0:
        return
    h = y1 - y0
    col = Image.new("RGB", (1, h))
    col.putdata([mix(top, bot, y / max(1, h - 1)) for y in range(h)])
    g = col.resize((x1 - x0, h), Image.NEAREST)
    mask = Image.new("L", g.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, g.size[0] - 1, g.size[1] - 1], radius * S, fill=255)
    img.paste(g, (x0, y0), mask)


def rrect(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle(s(*box), r * S, fill=fill, outline=outline, width=int(width * S))


def text(d, xy, t, f, fill, shadow=None, anchor="la", off=(0, 2)):
    x, y = s(*xy)
    if shadow:
        d.text((x + off[0] * S, y + off[1] * S), t, font=f, fill=shadow, anchor=anchor)
    d.text((x, y), t, font=f, fill=fill, anchor=anchor)


def outlined(d, xy, t, f, fill, stroke, w=3, anchor="la"):
    d.text(tuple(s(*xy)), t, font=f, fill=fill, anchor=anchor, stroke_width=int(w * S), stroke_fill=stroke)


def tw(d, t, f):
    return d.textlength(t, font=f) / S


def clip(d, t, f, maxw):
    """Shortens `t` with an ellipsis until it fits maxw."""
    if tw(d, t, f) <= maxw:
        return t
    while t and tw(d, t + "…", f) > maxw:
        t = t[:-1]
    return t.rstrip() + "…"


def drop_shadow(img, box, r, blur=10, alpha=110, dy=6):
    """A soft shadow under `box`, blurred on a layer just big enough for it (blurring the whole canvas was most of the drawing time)."""
    x0, y0, x1, y1 = box
    m = blur * 3 + abs(dy)
    lx, ly = int((x0 - m) * S), int((y0 - m) * S)
    w, h = int((x1 - x0 + 2 * m) * S), int((y1 - y0 + 2 * m) * S)
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([m * S, (m + dy) * S, (m + x1 - x0) * S, (m + y1 - y0 + dy) * S], r * S, fill=(44, 20, 4, alpha))
    sh = sh.filter(ImageFilter.GaussianBlur(blur * S))
    cx0, cy0 = max(0, -lx), max(0, -ly)
    cx1, cy1 = min(w, img.width - lx), min(h, img.height - ly)
    if cx1 > cx0 and cy1 > cy0:
        img.alpha_composite(sh.crop((cx0, cy0, cx1, cy1)), (lx + cx0, ly + cy0))


def star(d, cx, cy, r, fill):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * .45
        pts.append(tuple(s(cx + math.cos(a) * rr, cy + math.sin(a) * rr)))
    d.polygon(pts, fill=fill)


def coin(d, cx, cy, r):
    d.ellipse(s(cx - r, cy - r, cx + r, cy + r), fill=GOLD, outline=GOLD_DK, width=2 * S)
    d.ellipse(s(cx - r * .55, cy - r * .55, cx + r * .55, cy + r * .55), outline="#ffe48a", width=2 * S)


def window(img, d, H, title, pill, pill_kind="red", dot=True):
    rrect(d, (0, 0, W, H), 22, fill=OUTER)
    vgrad(img, (4, 4, W - 4, 66), EDGE_HI, FRAME_BOT, radius=18)
    d.rectangle(s(4, 46, W - 4, 66), fill=FRAME_BOT)
    coin(d, 38, 35, 16)
    outlined(d, (66, 35), title, font("lilita-one", 30), "#ffffff", OUTER, w=3, anchor="lm")
    top, bot, edge = BTN[pill_kind]
    pw = tw(d, pill, font("lilita-one", 22)) + (58 if dot else 36)
    vgrad(img, (W - 24 - pw, 17, W - 24, 53), top, bot, radius=18)
    rrect(d, (W - 24 - pw, 17, W - 24, 53), 18, outline=edge, width=2)
    if dot:
        d.ellipse(s(W - 24 - pw + 14, 28, W - 24 - pw + 28, 42), fill="#ffffff")
    text(d, (W - 24 - (pw - (22 if dot else 0)) / 2, 35), pill, font("lilita-one", 22), "#ffffff", shadow=edge, anchor="mm", off=(0, 1.5))
    vgrad(img, (4, 66, W - 4, H - 4), FRAME_TOP, "#ffd9a0", radius=18)
    d.rectangle(s(4, 66, W - 4, 90), fill=FRAME_TOP)


def scroll_roll(img, d, x0, x1, y, h=26):
    vgrad(img, (x0, y, x1, y + h), "#f3d9a4", "#c99a52", radius=h // 2)
    d.line(s(x0 + 14, y + h * .32, x1 - 14, y + h * .32), fill="#fff3d2", width=2 * S)
    rrect(d, (x0, y, x1, y + h), h // 2, outline="#8a5a1e", width=2)
    for kx in (x0 - 16, x1 + 2):
        vgrad(img, (kx, y + 3, kx + 14, y + h - 3), "#b0702a", "#6a3a10", radius=6)
        rrect(d, (kx, y + 3, kx + 14, y + h - 3), 6, outline="#4a2306", width=2)


def scroll(img, d, box):
    sx0, sy0, sx1, sy1 = box
    drop_shadow(img, box, 6, blur=12, alpha=120, dy=8)
    vgrad(img, box, PARCH_HI, PARCH, radius=6)
    rrect(d, box, 6, outline=PARCH_EDGE, width=3)
    scroll_roll(img, d, sx0 - 10, sx1 + 10, sy0 - 14)
    scroll_roll(img, d, sx0 - 10, sx1 + 10, sy1 - 12)


def medallion(img, d, cx, cy, r, ch, avatar=None):
    """The round medallion: the hunter's Discord avatar (when they show their Discord name) with the region emblem on a small badge at its edge,
    or the region emblem alone on sky blue."""
    d.ellipse(s(cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5), fill=OUTER)
    if avatar is None:
        vgrad(img, (cx - r, cy - r, cx + r, cy + r), SKY_TOP, SKY_BOT, radius=r)
        d.ellipse(s(cx - r, cy - r, cx + r, cy + r), outline="#ffe48a", width=3 * S)
        emoji(img, (cx, cy + 1), ch, r * 1.15)
        return
    px = int(2 * r * S)
    av = avatar.convert("RGBA").resize((px, px), Image.LANCZOS)
    mask = Image.new("L", (px, px), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, px - 1, px - 1], fill=255)
    av.putalpha(ImageChops.multiply(av.getchannel("A"), mask))                       # round, keeping any transparency the avatar had
    img.alpha_composite(av, (int((cx - r) * S), int((cy - r) * S)))
    d.ellipse(s(cx - r, cy - r, cx + r, cy + r), outline="#ffe48a", width=3 * S)
    br = r * .42                                                                    # the region badge, bottom-right on the rim
    bx, by = cx + r * .72, cy + r * .72
    d.ellipse(s(bx - br - 3, by - br - 3, bx + br + 3, by + br + 3), fill=OUTER)
    vgrad(img, (bx - br, by - br, bx + br, by + br), SKY_TOP, SKY_BOT, radius=br)
    d.ellipse(s(bx - br, by - br, bx + br, by + br), outline="#ffe48a", width=2 * S)
    emoji(img, (bx, by + .5), ch, br * 1.2)


def rank_badge(d, x, y, label, size=18):
    f = font("fredoka", size, 700)
    w = tw(d, label, f) + 58
    rrect(d, (x, y, x + w, y + 36), 18, fill=GOLD, outline=GOLD_DK, width=2)
    star(d, x + 22, y + 18, 11, "#ffffff")
    text(d, (x + 40, y + 18), label, f, "#ffffff", shadow=GOLD_DK, anchor="lm", off=(0, 1))
    return w


def sky_strip(img, d, box, lead, main, tail=None):
    x0, y0, x1, y1 = box
    vgrad(img, box, SKY_TOP, SKY_BOT, radius=10)
    rrect(d, box, 10, outline=SHADE, width=2)
    cy = (y0 + y1) / 2
    fl = font("fredoka", 17, 700)
    text(d, (x0 + 16, cy), lead, fl, "#ffffff", shadow=SHADE, anchor="lm", off=(0, 1.5))
    lx = x0 + 16 + tw(d, lead, fl) + 14
    tail_w = (tw(d, tail, font("fredoka", 16, 700)) + 24) if tail else 0
    fm = font("lilita-one", 28)
    text(d, (lx, cy), clip(d, main, fm, x1 - lx - 14 - tail_w), fm, "#ffffff", shadow=SHADE, anchor="lm", off=(0, 2))
    if tail:
        text(d, (x1 - 14, cy), tail, font("fredoka", 16, 700), "#ffffff", shadow=SHADE, anchor="rm", off=(0, 1.5))


def tile(img, d, box, label, value, kind):
    top, bot, edge = BTN[kind]
    drop_shadow(img, box, 12, blur=4, alpha=70, dy=3)
    vgrad(img, box, top, bot, radius=12)
    rrect(d, box, 12, outline=edge, width=3)
    x0, y0, x1, y1 = box
    d.line(s(x0 + 12, y0 + 5, x1 - 12, y0 + 5), fill=(255, 255, 255, 130), width=2 * S)
    cx = (x0 + x1) / 2
    text(d, (cx, y0 + 27), label, font("fredoka", 20, 700), "#ffffff", shadow=mix(edge, "#000000", .1), anchor="mm", off=(0, 1.5))
    fv = font("lilita-one", 40)
    outlined(d, (cx, y0 + 68), clip(d, value, fv, x1 - x0 - 16), fv, "#ffffff", mix(edge, "#000000", .15), w=3, anchor="mm")


def caption(d, xy, t, size=17):
    text(d, xy, t, font("fredoka", size, 700), MUTED)


def panel(d, box):
    rrect(d, box, 12, fill=PARCH_HI, outline=PARCH_EDGE, width=2)


def sparkline(img, d, box, vals, col, label):
    x0, y0, x1, y1 = box
    panel(d, box)
    caption(d, (x0 + 14, y0 + 10), label)
    lo, hi = min(vals) * .85, max(vals) * 1.04
    if hi <= lo:
        lo, hi = lo - 1, hi + 1
    px = lambda i: x0 + 16 + i * (x1 - x0 - 32) / (len(vals) - 1)          # noqa: E731
    py = lambda v: y1 - 12 - (v - lo) / (hi - lo) * (y1 - y0 - 48)           # noqa: E731
    pts = [(px(i), py(v)) for i, v in enumerate(vals)]
    area = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(area).polygon([tuple(s(*p)) for p in pts] + [tuple(s(pts[-1][0], y1 - 12)), tuple(s(pts[0][0], y1 - 12))], fill=(*hexrgb(col), 70))
    img.alpha_composite(area)
    d.line([tuple(s(*p)) for p in pts], fill=col, width=4 * S, joint="curve")
    ex, ey = pts[-1]
    d.ellipse(s(ex - 7, ey - 7, ex + 7, ey + 7), fill="#ffffff", outline=col, width=3 * S)


def exp_bar(img, d, box, pct, right=None):
    x0, y0, x1, y1 = box
    caption(d, (x0, y0 - 28), "LEVEL PROGRESS")
    if right:
        text(d, (x1, y0 - 28), right, font("fredoka", 18, 700), MUTED, anchor="ra")
    rrect(d, box, 9, fill="#4a2306")
    rrect(d, (x0 + 3, y0 + 3, x1 - 3, y1 - 3), 7, fill="#2a1404")
    vgrad(img, (x0 + 3, y0 + 3, x0 + 3 + (x1 - x0 - 6) * max(0, min(100, pct)) / 100, y1 - 3), "#fff36b", "#f0a810", radius=7)
    for i in range(1, 10):
        tx = x0 + 3 + (x1 - x0 - 6) * i / 10
        d.line(s(tx, y0 + 4, tx, y1 - 4), fill=(0, 0, 0, 60), width=1 * S)
    outlined(d, ((x0 + x1) / 2, (y0 + y1) / 2), f"{pct:.1f}%", font("lilita-one", 21), "#ffffff", "#4a2306", w=3, anchor="mm")


def seal(img, d, cx, cy, r, col, dark, icon, label=None, ribbons=True, lsize=17):
    if ribbons:
        for i, ang in enumerate((-20, 20)):
            a = math.radians(90 + ang)
            tx_, ty_ = cx + math.cos(a) * r * 1.55, cy + math.sin(a) * r * 1.55
            d.polygon([tuple(s(cx - 14 + i * 14, cy + 8)), tuple(s(cx + 2 + i * 14, cy + 8)), tuple(s(tx_ + 10, ty_)), tuple(s(tx_, ty_ - 12)),
                       tuple(s(tx_ - 10, ty_))], fill=dark)
    pts = []
    for k in range(28):
        a = 2 * math.pi * k / 28
        rr = r * (1.0 if k % 2 else 0.9)
        pts.append(tuple(s(cx + math.cos(a) * rr, cy + math.sin(a) * rr)))
    d.polygon(pts, fill=col)
    d.ellipse(s(cx - r * .76, cy - r * .76, cx + r * .76, cy + r * .76), outline=dark, width=3 * S)
    d.ellipse(s(cx - r * .68, cy - r * .68, cx + r * .68, cy + r * .68), fill=mix(col, "#ffffff", .12))
    if label:
        emoji(img, (cx, cy - r * .16), icon, r * .5)
        text(d, (cx, cy + r * .44), label, font("lilita-one", lsize), "#ffffff", shadow=dark, anchor="mm", off=(0, 1.5))
    else:
        emoji(img, (cx, cy), icon, r * .8)


def wrap(d, t, f, maxw, lines=2):
    """Word-wraps `t` into at most `lines` lines of maxw; the last one ends in an ellipsis if it still doesn't fit."""
    words, out = t.split(), []
    while words and len(out) < lines:
        line = words.pop(0)
        while words and tw(d, line + " " + words[0], f) <= maxw:
            line += " " + words.pop(0)
        out.append(line)
    if words:
        out[-1] = clip(d, out[-1] + " " + " ".join(words), f, maxw)
    return [clip(d, l, f, maxw) for l in out]


def best_find(img, d, x0, y0, x1, b):
    """The BEST FIND panel's contents: caption with the quantity on the right, the gem, the name on up to two lines."""
    caption(d, (x0 + 14, y0 + 12), "BEST FIND")
    text(d, (x1 - 14, y0 + 10), f"× {b['qty']}", font("lilita-one", 21), HEAD, anchor="ra")
    emoji(img, (x0 + 30, y0 + 62), "💎", 28)
    fb = font("fredoka", 16, 600)
    lines = wrap(d, fit(b["name"], "fredoka"), fb, x1 - x0 - 64)
    top = y0 + (62 if len(lines) == 1 else 50)
    for i, l in enumerate(lines):
        text(d, (x0 + 52, top + i * 22), l, fb, INK, anchor="lm")


def _png(img, H):
    out = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


def _canvas(H):
    img = Image.new("RGBA", (W * S, int(H * S)), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


# ---------------------------------------------------------------------------------------------------------------------- formatting
def num(x):
    x = float(x)
    a = abs(x)
    if a >= 1e9:
        return f"{x / 1e9:.2f}B"
    if a >= 1e6:
        return f"{x / 1e6:.2f}M"
    if a >= 1e4:
        return f"{x / 1e3:.1f}k"
    return f"{x:,.0f}"


def dur(seconds):
    m = int((seconds or 0) // 60)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def eta(h):
    return "99h+" if h >= 99 else dur(h * 3600)


def _header(img, d, sx0, sy0, who, rank, emblem_ch, strip_lead, map_name, tail, avatar=None):
    medallion(img, d, sx0 + 74, sy0 + 92, 49, emblem_ch, avatar)
    tx = sx0 + 150
    fn = font("lilita-one", 44)
    name = clip(d, who, fn, 520)
    text(d, (tx, sy0 + 78), name, fn, INK, anchor="ls")
    rank_badge(d, tx + tw(d, name, fn) + 16, sy0 + 46, rank.upper())
    sky_strip(img, d, (tx, sy0 + 96, tx + 590, sy0 + 142), strip_lead, map_name, tail)


# ---------------------------------------------------------------------------------------------------------------------- live card
def live_tiles(p):
    t = []
    if "exp_per_hour" in p:
        t.append(("EXP / HOUR", num(p["exp_per_hour"]), "blue"))
    if "mesos_per_hour" in p:
        t.append(("MESOS / HOUR", num(p["mesos_per_hour"]), "gold"))
    if "kills" in p:
        t.append(("KILLS", num(p["kills"]), "orange"))
    if "eta_h" in p:
        t.append(("NEXT LEVEL", eta(p["eta_h"]), "green"))
    if "items_per_hour" in p:
        t.append(("ITEMS / HOUR", num(p["items_per_hour"]), "purple"))
    if "net_per_hour" in p:
        t.append(("NET / HOUR", num(p["net_per_hour"]), "teal"))
    return t[:4]


def render_live(p, who, rank, emblem_ch, region, mood, pace, spark, avatar=None):
    """-> PNG bytes. p: the cleaned, shared-only payload; spark: [EXP/h (or mesos/h) per minute] or []."""
    tiles = live_tiles(p)
    who = fit(who) or "Hunter"
    # left column stack
    y = 222
    rows = []
    if tiles:
        rows.append(("tiles", y)); y += 98 + 46
    if "level_pct" in p:
        rows.append(("bar", y)); y += 32 + 18
    if len(spark) >= 2:
        rows.append(("spark", y)); y += 132 + 14 + 22
    side = []
    sy = 222
    if "best_find" in p:
        side.append(("best", sy)); sy += 98 + 16
    if "duration_s" in p:
        side.append(("time", sy)); sy += 120 + 16
    body = max(y, sy, 236)
    H = 104 + body + 36
    img, d = _canvas(H)
    window(img, d, H, "THE HUNTING BOARD", "LIVE")
    sx0, sx1, sy0, sy1 = 46, W - 46, 104, H - 30
    scroll(img, d, (sx0, sy0, sx1, sy1))
    _header(img, d, sx0, sy0, who, rank, emblem_ch, "HUNTING IN", fit(p.get("map"), "lilita-one") or "Maple World", (region or "").upper() or None, avatar)
    text(d, (sx0 + 30, sy0 + 178), clip(d, "“" + fit(mood, "nunito") + "”", font("nunito", 22, 700), 830), font("nunito", 22, 700), MUTED)
    lx0, lx1 = sx0 + 30, sx0 + 30 + 4 * 198 + 3 * 14
    for kind, ry in rows:
        if kind == "tiles":
            n = len(tiles)
            gap = 14
            twd = (lx1 - lx0 - gap * (n - 1)) / n
            for i, (lab, val, k) in enumerate(tiles):
                x = lx0 + i * (twd + gap)
                tile(img, d, (x, sy0 + ry, x + twd, sy0 + ry + 98), lab, val, k)
        elif kind == "bar":
            right = f"+{p['pct_per_hour']:.1f}% / hour" if "pct_per_hour" in p else None
            exp_bar(img, d, (lx0, sy0 + ry + 26, lx1, sy0 + ry + 58), p["level_pct"], right)
        elif kind == "spark":
            label = "PACE  ·  EXP / HOUR THIS HUNT" if "exp_per_hour" in p else "PACE  ·  MESOS / HOUR THIS HUNT"
            sparkline(img, d, (lx0, sy0 + ry + 14, lx1, sy0 + ry + 146), spark, PACE[pace][1], label)
    label, col, dark, icon = PACE[pace]
    seal(img, d, sx1 - 112, sy0 + 100, 70, col, dark, icon, label)
    bx0 = sx1 - 214
    for kind, ry in side:
        if kind == "best":
            panel(d, (bx0, sy0 + ry, sx1 - 24, sy0 + ry + 98))
            best_find(img, d, bx0, sy0 + ry, sx1 - 24, p["best_find"])
        elif kind == "time":
            panel(d, (bx0, sy0 + ry, sx1 - 24, sy0 + ry + 120))
            caption(d, (bx0 + 14, sy0 + ry + 14), "ON THE HUNT")
            text(d, (bx0 + 14, sy0 + ry + 38), dur(p["duration_s"]), font("lilita-one", 38), INK)
            text(d, (bx0 + 14, sy0 + ry + 94), "mesotracker.pro", font("fredoka", 15, 600), mix(MUTED, PARCH, .3))
    return _png(img, H)


# ---------------------------------------------------------------------------------------------------------------------- recap
def recap_tiles(p):
    t = []
    if "exp_total" in p:
        t.append(("EXP GAINED", num(p["exp_total"]), "blue"))
    if "mesos_total" in p:
        t.append(("MESOS", num(p["mesos_total"]), "gold"))
    if "kills" in p:
        t.append(("KILLS", num(p["kills"]), "orange"))
    if "items_total" in p:
        t.append(("LOOT", num(p["items_total"]), "purple"))
    return t


def render_recap(p, who, rank, emblem_ch, badges, spark, avatar=None):
    """-> PNG bytes. badges: the names from hunts.badges() ("Level up ×2", ...)."""
    who = fit(who) or "Hunter"
    tiles = recap_tiles(p)
    route = [fit(m, "fredoka") for m in (p.get("maps") or []) if fit(m, "fredoka")][:4]
    y = 222 if len(route) < 2 else 222
    rows = []
    if tiles:
        rows.append(("tiles", y)); y += 98 + 26
    if badges:
        rows.append(("badges", y)); y += 152
    if len(spark) >= 2:
        rows.append(("spark", y)); y += 124 + 18
    side, sy = [], 222
    if "net_total" in p:
        side.append(("net", sy)); sy += 98 + 16
    if "best_find" in p:
        side.append(("best", sy)); sy += 98 + 16
    if p.get("level_ups"):
        side.append(("levels", sy)); sy += 98 + 16
    body = max(y, sy, 236)
    H = 104 + body + 36
    img, d = _canvas(H)
    window(img, d, H, "HUNT COMPLETE", "RETURNED", pill_kind="green", dot=False)
    sx0, sx1, sy0, sy1 = 46, W - 46, 104, H - 30
    scroll(img, d, (sx0, sy0, sx1, sy1))
    tail = ("AFTER " + dur(p["duration_s"]).upper()) if "duration_s" in p else None
    _header(img, d, sx0, sy0, who, rank, emblem_ch, "RETURNED FROM", fit(p.get("map"), "lilita-one") or "the wilds", tail, avatar)
    if len(route) >= 2:
        yy = sy0 + 182
        caption(d, (sx0 + 30, yy - 12), "THE ROUTE")
        x = sx0 + 148
        f = font("fredoka", 18, 700)
        for i, m in enumerate(route):
            w = tw(d, m, f) + 28
            if x + w > sx1 - 240:
                break
            rrect(d, (x, yy - 16, x + w, yy + 16), 16, fill=PARCH_HI, outline=PARCH_EDGE, width=2)
            text(d, (x + w / 2, yy), m, f, INK, anchor="mm")
            x += w
            if i < len(route) - 1:
                for k in range(3):
                    d.ellipse(s(x + 10 + k * 12, yy - 3, x + 16 + k * 12, yy + 3), fill=MUTED)
                x += 50
    lx0, lx1 = sx0 + 30, sx0 + 30 + 4 * 198 + 3 * 14
    for kind, ry in rows:
        if kind == "tiles":
            n, gap = len(tiles), 14
            twd = (lx1 - lx0 - gap * (n - 1)) / n
            for i, (lab, val, k) in enumerate(tiles):
                x = lx0 + i * (twd + gap)
                tile(img, d, (x, sy0 + ry, x + twd, sy0 + ry + 98), lab, val, k)
        elif kind == "badges":
            caption(d, (lx0, sy0 + ry), "BADGES EARNED")
            step = (lx1 - lx0) / max(len(badges), 4)
            for i, b in enumerate(badges[:5]):
                key = next((k for k in BADGE_STYLE if b.startswith(k)), None)
                icon, col, dark = BADGE_STYLE.get(key, ("⭐", GOLD, GOLD_DK))
                cx = lx0 + step * (i + .5)
                seal(img, d, cx, sy0 + ry + 74, 44, col, dark, icon, None, ribbons=False)
                text(d, (cx, sy0 + ry + 136), b.upper(), font("lilita-one", 18), dark, anchor="mm")
        elif kind == "spark":
            sparkline(img, d, (lx0, sy0 + ry, lx1, sy0 + ry + 124), spark, "#f08a1d", "THE WHOLE HUNT  ·  EXP / HOUR" if "exp_total" in p else "THE WHOLE HUNT  ·  PACE")
    seal(img, d, sx1 - 112, sy0 + 100, 70, "#4cb944", "#1f7a34", "🏁", "COMPLETE")
    bx0 = sx1 - 214
    for kind, ry in side:
        panel(d, (bx0, sy0 + ry, sx1 - 24, sy0 + ry + 98))
        if kind == "net":
            caption(d, (bx0 + 14, sy0 + ry + 12), "NET AFTER POTIONS")
            v = p["net_total"]
            text(d, (bx0 + 14, sy0 + ry + 40), ("+" if v >= 0 else "") + num(v), font("lilita-one", 36), "#1f8a3a" if v >= 0 else "#c23a2a")
        elif kind == "best":
            best_find(img, d, bx0, sy0 + ry, sx1 - 24, p["best_find"])
        elif kind == "levels":
            n = int(p["level_ups"])
            caption(d, (bx0 + 14, sy0 + ry + 12), "LEVELS GAINED")
            for k in range(min(n, 3)):
                star(d, bx0 + 30 + k * 36, sy0 + ry + 62, 16, GOLD)
            text(d, (bx0 + 30 + min(n, 3) * 36, sy0 + ry + 62), f"+{n}", font("lilita-one", 32), GOLD_DK, anchor="lm")
    return _png(img, H)


# ---------------------------------------------------------------------------------------------------------------------- board
MAX_NOTES = 12


def planks(img, d, box):
    x0, y0, x1, y1 = box
    rnd = random.Random(7)
    ph, y = 58, y0
    while y < y1:
        tone = rnd.choice([("#a5642a", "#8a4f1e"), ("#9a5a24", "#7f4718"), ("#ad6c30", "#904f1c")])
        vgrad(img, (x0, y, x1, min(y1, y + ph)), tone[0], tone[1])
        for _ in range(5):
            gy, gx = y + rnd.uniform(8, ph - 8), rnd.uniform(x0, x1 - 200)
            d.line(s(gx, gy, gx + rnd.uniform(80, 260), gy + rnd.uniform(-2, 2)), fill=(70, 34, 10, 90), width=S)
        d.line(s(x0, min(y1, y + ph), x1, min(y1, y + ph)), fill="#5a2d0c", width=3 * S)
        y += ph
    rrect(d, box, 10, outline="#4a2306", width=4)


def note(img, cx, cy, h, tilt):
    """h: {who, map, emblem, rate (str or None), dur (str or None), pace, rank}."""
    nw, nh = 520, 168
    layer = Image.new("RGBA", (int((nw + 40) * S), int((nh + 40) * S)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ox, oy = 20, 20
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(s(ox + 4, oy + 8, ox + nw + 4, oy + nh + 8), 8 * S, fill=(30, 12, 2, 120))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6 * S)))
    vgrad(layer, (ox, oy, ox + nw, oy + nh), PARCH_HI, "#f6e2b8", radius=8)
    rrect(ld, (ox, oy, ox + nw, oy + nh), 8, outline=PARCH_EDGE, width=3)
    label, col, dark, icon = PACE[h["pace"]]
    rrect(ld, (ox, oy, ox + 12, oy + nh), 6, fill=col)
    medallion(layer, ld, ox + 66, oy + 70, 38, h["emblem"], h.get("avatar"))
    fn, fm = font("lilita-one", 32), font("fredoka", 21, 700)
    text(ld, (ox + 124, oy + 46), clip(ld, h["who"], fn, nw - 124 - 80), fn, INK, anchor="ls")
    text(ld, (ox + 124, oy + 76), clip(ld, h["map"], fm, nw - 124 - 24), fm, SHADE, anchor="ls")
    x = ox + 124
    if h.get("rate"):
        t = f"{h['rate']} EXP/h"
        w = tw(ld, t, font("fredoka", 19, 700)) + 30
        rrect(ld, (x, oy + 96, x + w, oy + 134), 19, fill="#3a9be0", outline="#1f5f94", width=2)
        text(ld, (x + w / 2, oy + 115), t, font("fredoka", 19, 700), "#ffffff", anchor="mm")
        x += w + 10
    if h.get("dur"):
        w = tw(ld, h["dur"], font("lilita-one", 22)) + 34
        rrect(ld, (x, oy + 96, x + w, oy + 134), 19, fill=PARCH_HI, outline=PARCH_EDGE, width=2)
        text(ld, (x + w / 2, oy + 115), h["dur"], font("lilita-one", 22), INK, anchor="mm")
    text(ld, (ox + 66, oy + 140), h["rank"].upper(), font("fredoka", 15, 700), MUTED, anchor="mm")
    seal(layer, ld, ox + nw - 40, oy + 46, 28, col, dark, icon, None, ribbons=False)
    ld.ellipse(s(ox + nw / 2 - 10, oy - 6, ox + nw / 2 + 10, oy + 14), fill="#d63a2a", outline="#7d1f15", width=2 * S)
    ld.ellipse(s(ox + nw / 2 - 4, oy - 1, ox + nw / 2 + 2, oy + 5), fill="#ffb0a0")
    layer = layer.rotate(tilt, resample=Image.BICUBIC, expand=False)
    img.alpha_composite(layer, (int((cx - (nw + 40) / 2) * S), int((cy - (nh + 40) / 2) * S)))


def render_board(hunters):
    """hunters: [{who, map, emblem, rate, dur, pace, rank}], longest hunt first. -> PNG bytes."""
    shown = hunters[:MAX_NOTES]
    rows = max(1, math.ceil(len(shown) / 2))
    H = 196 + rows * 196 + 40
    img, d = _canvas(H)
    n = len(hunters)
    window(img, d, H, "THE HUNTING BOARD", f"{n} HUNTING NOW" if n else "QUIET", pill_kind="red" if n else "gold", dot=bool(n))
    bx0, by0, bx1, by1 = 30, 86, W - 30, H - 24
    planks(img, d, (bx0, by0, bx1, by1))
    vgrad(img, (W / 2 - 250, by0 + 18, W / 2 + 250, by0 + 84), "#f3d9a4", "#d9b06a", radius=10)
    rrect(d, (W / 2 - 250, by0 + 18, W / 2 + 250, by0 + 84), 10, outline="#4a2306", width=3)
    for nx in (W / 2 - 236, W / 2 + 236):
        d.ellipse(s(nx - 5, by0 + 46, nx + 5, by0 + 56), fill="#6b6b6b", outline="#3a3a3a", width=S)
    text(d, (W / 2, by0 + 51), "NOW HUNTING IN MAPLE WORLD", font("lilita-one", 30), INK, anchor="mm")
    if not shown:
        note(img, W / 2, by0 + 200, dict(who="All quiet", map="Turn on Share my live hunt", emblem="🗺️", rate=None, dur=None, pace="steady", rank=""), 0)
    rnd = random.Random(3)
    for i, h in enumerate(shown):
        cx = W / 2 + (-282 if i % 2 == 0 else 282)
        if len(shown) % 2 == 1 and i == len(shown) - 1:
            cx = W / 2                                                                 # a lone last note sits in the middle
        note(img, cx, by0 + 200 + (i // 2) * 196, dict(h, who=fit(h["who"]) or "Hunter", map=fit(h["map"], "fredoka") or "Somewhere in Maple World"),
             rnd.uniform(-1.6, 1.6))
    return _png(img, H)
