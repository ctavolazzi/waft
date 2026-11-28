"""
Short 5's top panel: drawn scenes, one per beat, instead of a crop of the run's footage.

The story is a real AI (Claude) choosing TheOne's moves inside WAFT (npc_lab/the_one_live.py, 39 cycles).
Every thought on screen is a sentence from runs/the_one_live/log.json, word for word; every reply from WAFT is
what WAFT logged; every number is read from the log. The one line of WAFT's code shown is quoted from
src/waft/core/being_decisions.py.

    panel(name, i, n, ctx) -> a 1080x860 RGB frame, frame i of n in the beat
"""
from __future__ import annotations

import json
import math
import random
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
W, H = 1080, 860
BLACK_FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
BOLD_FONT = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
MONO_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
INK, WHITE, YELLOW, RED, GREEN = (20, 18, 26), (255, 255, 255), (255, 221, 0), (235, 40, 45), (60, 200, 90)
PAPER = (246, 246, 243)
LIVE = HERE / "runs" / "the_one_live" / "log.json"


@lru_cache(None)
def F(size: int, kind: str = "black") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype({"black": BLACK_FONT, "bold": BOLD_FONT, "mono": MONO_FONT}[kind], size)


@lru_cache(None)
def log() -> list:
    return json.loads(LIVE.read_text())


def row(cycle: int) -> dict:
    return next(r for r in log() if r["cycle"] == cycle)


def sentence(cycle: int, starts: str) -> str:
    """One whole sentence of TheOne's logged thought: the one that starts with these words."""
    t = row(cycle)["thought"]
    k = t.index(starts)
    ends = [t.find(p, k) for p in (". ", "? ")] + [len(t)]
    end = min(e for e in ends if e >= 0)
    return t[k:end + 1].strip()


@lru_cache(None)
def sprite():
    sys.path.insert(0, str(HERE))
    import npc_lab
    return npc_lab.pixellab_cast([dict(npc_lab.THE_ONE)])["sprites"]["the_one"]


def one(facing="south", walk_frame=None, scale=9) -> Image.Image:
    pack = sprite()
    img = pack["walk"][facing][walk_frame % len(pack["walk"][facing])] if walk_frame is not None else pack["rot"][facing]
    img = img.crop(img.getbbox())
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)


def put(canvas, img, x, y):
    """Paste img with its bottom centre at (x, y)."""
    canvas.paste(img, (int(x - img.width / 2), int(y - img.height)), img)


@lru_cache(None)
def _plane(tint: tuple | None = None) -> Image.Image:
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    cx, cy = W / 2, H * 0.78
    for k in range(-24, 25):                       # the white plane's floor grid, fading into mist
        d.line([(cx + k * 60 - 900, cy + 450), (cx + k * 60 + 900, cy - 450)], fill=(228, 228, 222), width=1)
        d.line([(cx + k * 60 + 900, cy + 450), (cx + k * 60 - 900, cy - 450)], fill=(228, 228, 222), width=1)
    mist = Image.new("RGB", (W, H), PAPER)
    m = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(m)
    for k in range(30):
        r = int(900 * (1 - k / 30))
        md.ellipse([cx - r * 1.2, cy - r * 0.7, cx + r * 1.2, cy + r * 0.7], fill=int(255 * (k / 29) ** 0.7))
    img = Image.composite(img, mist, m)
    if tint:
        img = Image.blend(img, Image.new("RGB", (W, H), tint), 0.22)
    return img


def plane(tint=None) -> Image.Image:
    return _plane(tint).copy()


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def chip(d, x, y, text, f, fg=WHITE, bg=INK, pad=18, r=14):
    w = d.textlength(text, font=f)
    h = f.size
    d.rounded_rectangle([x - w / 2 - pad, y - h / 2 - pad * 0.7, x + w / 2 + pad, y + h / 2 + pad * 0.7], radius=r,
                        fill=bg)
    d.text((x, y), text, font=f, fill=fg, anchor="mm")


def wrap(d, text, f, width) -> list[str]:
    lines, cur = [], ""
    for w_ in text.split():
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    return lines + [cur] if cur else lines


def typed(text: str, p: float) -> str:
    """The text as typed so far: done by 80% of the beat."""
    return text[: int(len(text) * min(1.0, p / 0.8))]


def bubble(img, box, text, shown, color=INK, tail=(230, 640), font_size=50, label="THEONE THINKS:"):
    """A thought bubble with the AI's own words typing in."""
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 + 8, y0 + 10, x1 + 8, y1 + 10], radius=46, fill=(0, 0, 0))
    d.rounded_rectangle(box, radius=46, fill=WHITE, outline=color, width=8)
    for k, (r_, t) in enumerate(((26, 0.35), (17, 0.65), (10, 0.9))):          # the thought dots down to its head
        cx = x0 + 70 + (tail[0] - x0 - 70) * t
        cy = y1 + (tail[1] - y1) * t
        d.ellipse([cx - r_, cy - r_, cx + r_, cy + r_], fill=WHITE, outline=color, width=6)
    d.text((x0 + 40, y0 + 34), label, font=F(30, "bold"), fill=color)
    f = F(font_size, "bold")
    lines = wrap(d, text, f, x1 - x0 - 80)
    while len(lines) * font_size * 1.22 > y1 - y0 - 110 and font_size > 30:
        font_size -= 3
        f = F(font_size, "bold")
        lines = wrap(d, text, f, x1 - x0 - 80)
    left = len(shown)
    y = y0 + 84
    for ln in lines:
        part = ln[:max(0, left)]
        d.text((x0 + 40, y), part, font=f, fill=INK)
        left -= len(ln) + 1
        y += int(font_size * 1.22)


def terminal(img, box, lines, title="WAFT", font_size=34, cursor=True, i=0):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 + 8, y0 + 10, x1 + 8, y1 + 10], radius=22, fill=(0, 0, 0))
    d.rounded_rectangle(box, radius=22, fill=(16, 18, 24), outline=(70, 75, 90), width=4)
    d.rounded_rectangle([x0, y0, x1, y0 + 54], radius=22, fill=(40, 44, 56))
    d.rectangle([x0, y0 + 30, x1, y0 + 54], fill=(40, 44, 56))
    for k, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse([x0 + 22 + k * 34, y0 + 16, x0 + 44 + k * 34, y0 + 38], fill=c)
    d.text(((x0 + x1) / 2, y0 + 27), title, font=F(26, "bold"), fill=(200, 205, 220), anchor="mm")
    f = F(font_size, "mono")
    y = y0 + 76
    for text, col in lines:
        for ln in wrap(d, text, f, x1 - x0 - 50):
            d.text((x0 + 26, y), ln, font=f, fill=col)
            y += int(font_size * 1.3)
    if cursor and (i // 8) % 2 == 0:
        d.rectangle([x0 + 26, y + 4, x0 + 26 + font_size * 0.6, y + font_size], fill=(120, 255, 140))


def stamina_bar(d, x0, y0, x1, frac, label):
    d.rounded_rectangle([x0, y0, x1, y0 + 64], radius=18, fill=INK)
    col = GREEN if frac > 0.4 else (255, 190, 50) if frac > 0.12 else RED
    if frac > 0.005:
        d.rounded_rectangle([x0 + 7, y0 + 7, x0 + 7 + (x1 - x0 - 14) * frac, y0 + 57], radius=13, fill=col)
    d.text(((x0 + x1) / 2, y0 + 32), label, font=F(34), fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=INK)


def sweat(d, x, y, i):
    for j in range(3):
        sx, sy = x + j * 26, y + ((i * 4 + j * 13) % 44)
        d.ellipse([sx - 7, sy - 10, sx + 7, sy + 7], fill=(120, 190, 255), outline=(30, 60, 120), width=3)


def jar(img, cx, cy, s=1.0):
    """A brain in a jar: the model on its own."""
    d = ImageDraw.Draw(img, "RGBA")
    w, h = 300 * s, 360 * s
    d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], radius=int(60 * s),
                        fill=(170, 220, 255, 150), outline=INK, width=int(9 * s))
    d.rounded_rectangle([cx - w / 2 - 14 * s, cy - h / 2 - 50 * s, cx + w / 2 + 14 * s, cy - h / 2 + 6 * s],
                        radius=int(14 * s), fill=(110, 110, 125), outline=INK, width=int(8 * s))
    for bx, by, br in ((-62, 10, 74), (0, -18, 86), (64, 12, 72), (-28, 52, 62), (36, 54, 60)):
        d.ellipse([cx + (bx - br) * s, cy + (by - br) * s, cx + (bx + br) * s, cy + (by + br) * s],
                  fill=(255, 150, 175), outline=(170, 60, 95), width=int(6 * s))
    for k in range(5):
        x = cx + (-90 + k * 45) * s
        d.arc([x - 30 * s, cy - 40 * s, x + 30 * s, cy + 20 * s], 200, 340, fill=(170, 60, 95), width=int(6 * s))
    d.line([cx, cy - 100 * s, cx, cy + 100 * s], fill=(170, 60, 95), width=int(6 * s))
    d.ellipse([cx - w / 2 + 30 * s, cy - h / 2 + 40 * s, cx - w / 2 + 60 * s, cy + 40 * s], fill=(255, 255, 255, 120))


def die(img, cx, cy, size, angle, value):
    tile = Image.new("RGBA", (size + 20, size + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle([10, 10, size + 10, size + 10], radius=size // 6, fill=WHITE, outline=INK, width=8)
    pips = {1: [(0.5, 0.5)], 2: [(0.25, 0.25), (0.75, 0.75)], 3: [(0.25, 0.25), (0.5, 0.5), (0.75, 0.75)],
            4: [(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)],
            5: [(0.25, 0.25), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0.75, 0.75)],
            6: [(0.25, 0.22), (0.75, 0.22), (0.25, 0.5), (0.75, 0.5), (0.25, 0.78), (0.75, 0.78)]}[value]
    r = size * 0.08
    for px, py in pips:
        d.ellipse([10 + px * size - r, 10 + py * size - r, 10 + px * size + r, 10 + py * size + r], fill=INK)
    tile = tile.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(tile, (int(cx - tile.width / 2), int(cy - tile.height / 2)), tile)


def bed(img, x, y):
    d = ImageDraw.Draw(img)
    d.rectangle([x - 190, y - 40, x + 190, y + 10], fill=(150, 95, 60), outline=INK, width=6)
    d.rectangle([x - 200, y - 150, x - 170, y + 60], fill=(150, 95, 60), outline=INK, width=6)
    d.rectangle([x + 170, y - 90, x + 200, y + 60], fill=(150, 95, 60), outline=INK, width=6)
    d.rounded_rectangle([x - 165, y - 90, x - 60, y - 40], radius=18, fill=WHITE, outline=INK, width=5)
    d.rounded_rectangle([x - 70, y - 80, x + 168, y - 36], radius=12, fill=(90, 140, 230), outline=INK, width=5)


def padlock(img, cx, cy, s, shake):
    d = ImageDraw.Draw(img)
    cx += shake
    d.arc([cx - 70 * s, cy - 150 * s, cx + 70 * s, cy + 10 * s], 180, 360, fill=INK, width=int(26 * s))
    d.line([cx - 70 * s, cy - 70 * s, cx - 70 * s, cy - 10 * s], fill=INK, width=int(26 * s))
    d.line([cx + 70 * s, cy - 70 * s, cx + 70 * s, cy - 10 * s], fill=INK, width=int(26 * s))
    d.rounded_rectangle([cx - 110 * s, cy - 20 * s, cx + 110 * s, cy + 140 * s], radius=int(24 * s), fill=(255, 200, 40),
                        outline=INK, width=int(9 * s))
    d.ellipse([cx - 20 * s, cy + 30 * s, cx + 20 * s, cy + 70 * s], fill=INK)
    d.rectangle([cx - 8 * s, cy + 60 * s, cx + 8 * s, cy + 105 * s], fill=INK)


def big_text(img, lines, y, size=120):
    d = ImageDraw.Draw(img)
    for text, col in lines:
        f = F(size)
        while d.textlength(text, font=f) > W - 80:
            size -= 6
            f = F(size)
        d.text((W / 2, y), text, font=f, fill=col, anchor="mm", stroke_width=12, stroke_fill=INK)
        y += int(size * 1.15)


@lru_cache(None)
def npc(folder: str = "425a5f793036"):
    """Another cached Pixel Lab character (default Bram, from the town episodes)."""
    root = HERE / "pixellab" / folder
    meta = json.loads((root / "metadata.json").read_text())["states"][0]["frames"]
    return {d: Image.open(root / rel).convert("RGBA") for d, rel in meta["rotations"].items()}


def other(facing="south", scale=9, folder="425a5f793036") -> Image.Image:
    img = npc(folder)[facing]
    img = img.crop(img.getbbox())
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)


def say_bubble(img, x, y, text, size=52, fill=WHITE):
    """A speech bubble centred on (x, y), its tail pointing down."""
    d = ImageDraw.Draw(img)
    f = F(size, "black")
    w = d.textlength(text, font=f)
    d.rounded_rectangle([x - w / 2 - 30, y - size / 2 - 24, x + w / 2 + 30, y + size / 2 + 24], radius=30, fill=fill,
                        outline=INK, width=7)
    d.polygon([(x - 20, y + size / 2 + 20), (x + 20, y + size / 2 + 20), (x, y + size / 2 + 60)], fill=fill,
              outline=INK)
    d.text((x, y), text, font=f, fill=INK, anchor="mm")


def flames(d, i, x0, x1, base, height):
    for k in range(int((x1 - x0) / 46)):
        x = x0 + k * 46 + 23
        h = height * (0.6 + 0.4 * math.sin(i / 2 + k * 1.7)) * (0.8 + 0.4 * ((k * 37) % 5) / 5)
        for col, sc in (((235, 60, 30), 1.0), ((255, 150, 30), 0.7), ((255, 230, 90), 0.4)):
            d.polygon([(x - 34 * sc, base), (x + 34 * sc, base), (x + 6 * math.sin(i + k), base - h * sc)], fill=col)


# ---------------------------------------------------------------- the safe area (CT, 2026-11-28)
# Text only inside the box YouTube Shorts and Instagram Reels both leave clear (npc_lab/safe_zone.py): x 65 to 888,
# y from 288 (the panel starts at the top of the frame, so panel y = frame y). Centred on the box, not the screen.
# One caption plus at most one other piece of text on screen at a time: pictures may fill the frame, words may not.
X0, X1, Y0 = 65, 888, 288
CX = (X0 + X1) / 2                                   # 476.5
TW = X1 - X0 - 40                                    # widest a line of text may be


def safe_panel(name: str, i: int, n: int, ctx: dict):
    p = i / max(1, n - 1)
    rng = random.Random(i)
    M = HERE / "stickers" / "memes"
    if name == "news":
        img = plane((40, 40, 60))
        d = ImageDraw.Draw(img)
        k = ease(p * 4)
        x0, y0, x1, y1 = X0 + 10, Y0 + 12 + (1 - k) * 300, X1 - 10, 780 + (1 - k) * 300
        d.rectangle([x0 + 12, y0 + 14, x1 + 12, y1 + 14], fill=(0, 0, 0))
        d.rectangle([x0, y0, x1, y1], fill=WHITE, outline=INK, width=6)
        d.text((x0 + 40, y0 + 40), "NEW STUDY", font=F(32, "bold"), fill=RED)
        f = F(58)
        y = y0 + 95
        for ln in wrap(d, "Can LLMs Improve Their Own Harness?", f, x1 - x0 - 80):
            d.text((x0 + 40, y), ln, font=f, fill=INK)
            y += 70
        d.text((x0 + 40, y + 14), "Amazon · TU Dresden · Uni Hannover", font=F(30, "bold"), fill=(90, 90, 100))
        if p > 0.45:
            d.text((x0 + 40, y1 - 70), "AI ALONE: GAINS DIDN'T CARRY OVER", font=F(36), fill=RED)
        return img
    if name == "hook":
        r = row(36)
        img = plane((120, 0, 0))
        d = ImageDraw.Draw(img)
        stamina_bar(d, X0 + 30, Y0 + 10, X1 - 30, r["after"]["stamina"] / r["after"]["stamina_max"],
                    f"STAMINA {r['after']['stamina']:.0f}")
        put(img, one(), CX + rng.randint(-3, 3), 830)
        sweat(d, CX + 110, 530, i)
        return img
    if name == "jar":
        img = plane()
        jar(img, CX, 530, max(0.05, ease(p * 3)))
        chip(ImageDraw.Draw(img), CX, 800, "THE AI MODEL", F(50))
        return img
    if name == "labs":
        img = plane()
        d = ImageDraw.Draw(img)
        chip(d, CX, Y0 + 45, "THE RACE: HARNESSES", F(50), fg=YELLOW)
        for k, (label, y, col) in enumerate((("CLAUDE CODE", 470, (217, 119, 87)), ("CODEX", 600, (40, 40, 40)),
                                              ("ANTIGRAVITY", 730, (66, 133, 244)))):
            x = -300 + (CX + 300) * min(1.0, p * (1.3 + 0.25 * k))
            for j in range(4):
                d.line([x - 280 - j * 50, y - 12 + j * 8, x - 220 - j * 50, y - 12 + j * 8], fill=(150, 150, 150), width=5)
            chip(d, x, y, label, F(48), bg=col)
        return img
    if name == "human":
        img = plane()
        d = ImageDraw.Draw(img)
        me = ctx.get("me") and p > 0.3
        for (x0, x1), title, mark, col in (((X0 + 10, CX - 12), "AI ALONE", "X", RED),
                                           ((CX + 12, X1 - 10), "AI + ME" if me else "AI + HUMAN", "OK", GREEN)):
            x = (x0 + x1) / 2
            d.rounded_rectangle([x0, Y0 + 20, x1, 760], radius=30, fill=WHITE, outline=INK, width=8)
            d.text((x, Y0 + 85), title, font=F(46), fill=INK, anchor="mm")
            d.ellipse([x - 110, 430, x + 110, 650], fill=col, outline=INK, width=8)
            d.text((x, 540), mark, font=F(100), fill=WHITE, anchor="mm", stroke_width=6, stroke_fill=INK)
            if me and title == "AI + ME":
                d.text((x, 710), "(BROKE)", font=F(36), fill=INK, anchor="mm")
        return img
    if name == "plug":
        img = plane()
        d = ImageDraw.Draw(img)
        if p < 0.25:
            die(img, CX + p * 2400, 420 - p * 600, 150, i * 40, 1 + (i // 3) % 6)
        t = min(1.0, max(0.0, (p - 0.2) / 0.45))
        if t < 1:
            jar(img, 160 + (CX - 160) * t, 420 + (560 - 420) * t, 0.6 - 0.3 * t)
        else:
            glow = 1 + 0.08 * math.sin(i / 2)
            for k in range(4):
                r_ = (130 + k * 36) * glow
                d.ellipse([CX - r_, 650 - r_, CX + r_, 650 + r_], outline=(255, 200, 60), width=6)
        put(img, one(), CX, 840)
        return img
    if name == "counter":
        img = plane()
        d = ImageDraw.Draw(img)
        said = sum(1 for r in log() if r.get("waft_said") == "Learned a new skill")
        if ctx.get("final"):
            col = RED if (i // 4) % 2 == 0 else INK
            chip(d, CX, 560, f"SKILLS: {len(log()[-1]['after']['skills'])}", F(130), bg=col, pad=34, r=28)
        else:
            k = max(1, min(said, 1 + int(said * min(1, p / 0.85))))
            d.text((CX, 380), '"Learned a new skill"', font=F(50, "bold"), fill=INK, anchor="mm")
            d.text((CX, 590), f"x{k}", font=F(230), fill=YELLOW, anchor="mm", stroke_width=14, stroke_fill=INK)
        return img
    if name == "always":
        img = Image.new("RGB", (W, H), (6, 8, 22))
        d = ImageDraw.Draw(img)
        r = random.Random(3)
        for _ in range(140):
            x, y = r.randint(0, W), r.randint(0, H)
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 255))
        d.ellipse([430, 260, 1110, 940], fill=(246, 246, 243), outline=(170, 200, 255), width=10)
        for k in range(-6, 7):
            d.line([770 + k * 50 - 300, 600 + 300, 770 + k * 50 + 300, 600 - 300], fill=(220, 220, 214), width=2)
        d.text((700, 640), "WAFT", font=F(84), fill=(200, 200, 194), anchor="mm")
        put(img, one("north-east", None, 8), 240, 840)
        put(img, other("north-east", 8), 90, 900)
        say_bubble(img, 390, 360, "Wait, learning is fake?", 44)
        if p > 0.5:
            say_bubble(img, 330, 510, "Always has been.", 44, fill=(255, 240, 150))
        return img
    if name in ("yelling", "drake_real", "fine_real"):
        img = Image.new("RGB", (W, H), (12, 10, 16))
        d = ImageDraw.Draw(img)

        def meme_text(x, y, text, size, width, ink=False):
            f = F(size)
            lines = wrap(d, text.upper(), f, width)
            yy = y - (len(lines) - 1) * size * 0.62
            for ln in lines:
                d.text((x, yy), ln, font=f, fill=INK if ink else WHITE, anchor="mm",
                       stroke_width=0 if ink else 7, stroke_fill=INK)
                yy += size * 1.25

        if name == "yelling":
            im = Image.open(M / "woman_yelling_at_cat.jpg").convert("RGB")
            im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
            img.paste(im, (0, H - im.height))
            meme_text(270, 400, ctx["left"], 44, 390)
            if p > 0.4:
                meme_text(685, 400, ctx["right"], 44, 380)
            return img
        if name == "drake_real":
            im = Image.open(M / "drake.jpg").convert("RGB").resize((H, H), Image.LANCZOS)
            img.paste(Image.new("RGB", (W, H), WHITE))
            img.paste(im if p > 0.45 else im.crop((0, 0, H, H // 2)), (0, 0))
            meme_text(665, 350, ctx["no"], 56, 400, ink=True)
            if p > 0.45:
                meme_text(665, 650, ctx["yes"], 56, 400, ink=True)
            return img
        im = Image.open(M / "this_is_fine.jpg").convert("RGB")
        im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
        img.paste(im, (0, H - im.height))
        lab = ctx.get("label", "WAFT: POSITIVE EXPERIENCE")
        chip(d, CX, H - im.height + 50, lab, F(34 if len(lab) > 28 else 46), bg=GREEN)
        return img
    if name == "plan":
        img = plane((120, 0, 0))
        put(img, one("south-east", None, 7), 150, 850)
        text = ctx["thought"]
        bubble(img, (250, Y0 + 10, X1, 700), text, typed(text, p * 1.6), color=RED, label="THE PLAN:", tail=(200, 600),
               font_size=44)
        return img
    if name == "burn":
        rows = [r for r in log() if 18 <= r["cycle"] <= 37 and r["choice"] == "learn_skill"]
        r = rows[min(len(rows) - 1, int(p * len(rows)))]
        img = plane((140, 0, 0) if p > 0.5 else (90, 0, 0))
        d = ImageDraw.Draw(img)
        stamina_bar(d, X0 + 30, Y0 + 6, X1 - 30, r["after"]["stamina"] / r["after"]["stamina_max"],
                    f"STAMINA {r['after']['stamina']:.0f}")
        put(img, one("south", i // 2, 8), CX + rng.randint(-4, 4), 850)
        if p > 0.4:
            sweat(d, CX + 110, 560, i)
        return img
    if name in ("collapse", "pain"):
        img = plane((60, 60, 70))
        d = ImageDraw.Draw(img)
        put(img, one("south", scale=7).rotate(90, expand=True), CX, 850)
        sweat(d, CX + 130, 700, i)
        if name == "collapse":
            stamina_bar(d, X0 + 30, Y0 + 6, X1 - 30, 0.0, "STAMINA 0")
        else:
            a = max(r["after"]["pain"] for r in log() if 18 <= r["cycle"] <= 37)   # its peak while burning
            chip(d, CX, 480, f"PAIN {a:.3f}  ->  {row(37)['after']['pain']:.3f}", F(60), bg=RED, pad=24)
        return img
    if name == "sisyphus":
        img = plane((120, 80, 20))
        d = ImageDraw.Draw(img)
        d.polygon([(0, H), (0, 880), (W, 560), (W, H)], fill=(120, 110, 100))
        d.line([(0, 880), (W, 560)], fill=INK, width=8)
        slope = lambda x: 880 - 320 * x / W
        cyc = (p * 1.6) % 1.0
        up = cyc / 0.8 if cyc < 0.8 else 1 - (cyc - 0.8) / 0.2
        x = 120 + 460 * up
        r_ = 90
        bx = x + 115
        by = slope(bx) - r_ + 6
        ang = up * 400
        d.ellipse([bx - r_, by - r_, bx + r_, by + r_], fill=(150, 145, 140), outline=INK, width=8)
        d.line([bx, by, bx + r_ * 0.8 * math.cos(math.radians(ang)), by + r_ * 0.8 * math.sin(math.radians(ang))],
               fill=(90, 85, 80), width=8)
        put(img, one("east", i // 3 if cyc < 0.8 else None, 5), x, slope(x) + 10)
        if ctx.get("code"):
            chip(d, CX, Y0 + 50, 'experience["type"] = "positive"', F(36, "mono"), fg=(120, 255, 140))
        else:
            chip(d, CX, Y0 + 50, "ONE MUST IMAGINE THEONE HAPPY", F(40), fg=YELLOW)
        return img
    if name == "rule":
        img = plane()
        dd = ImageDraw.Draw(img)
        y = 440
        for text, col in ctx["lines"]:
            size = 110
            while dd.textlength(text, font=F(size)) > TW:
                size -= 4
            dd.text((CX, y), text, font=F(size), fill=col, anchor="mm", stroke_width=10, stroke_fill=INK)
            y += int(size * 1.3)
        return img
    if name == "made":
        img = plane()
        cmds = ctx["commands"]
        k = min(len(cmds), 1 + int(len(cmds) * min(1, p / 0.7)))
        lines = [(c, WHITE if j % 2 == 0 else (150, 160, 180)) for j, c in enumerate(cmds[:k])]
        lines.append((f"rendering frame {ctx['frame']} of {ctx['frames']}", (120, 255, 140)))
        terminal(img, (X0 + 5, Y0 + 5, X1 - 5, 845), lines, title="CLAUDE CODE", font_size=26, i=i)
        return img
    if name == "comment":
        img = plane()
        d = ImageDraw.Draw(img)
        chip(d, CX, Y0 + 45, "TOP COMMENT DECIDES", F(52), fg=YELLOW)
        x0, y0, x1, y1 = X0 + 10, 420, X1 - 10, 720
        d.rounded_rectangle([x0 + 8, y0 + 10, x1 + 8, y1 + 10], radius=30, fill=(0, 0, 0))
        d.rounded_rectangle([x0, y0, x1, y1], radius=30, fill=WHITE, outline=INK, width=8)
        d.ellipse([x0 + 36, y0 + 36, x0 + 126, y0 + 126], fill=(255, 140, 60), outline=INK, width=5)
        d.text((x0 + 150, y0 + 81), "you", font=F(42), fill=INK, anchor="lm")
        d.text((x0 + 44, y0 + 210), typed("Make it try ...", p * 1.3) + ("|" if (i // 8) % 2 == 0 else ""),
               font=F(56, "bold"), fill=INK, anchor="lm")
        put(img, one("south-west", None, 6), 980, 860)
        return img
    return None


# ---------------------------------------------------------------- the scenes

def panel(name: str, i: int, n: int, ctx: dict) -> Image.Image:
    out = safe_panel(name, i, n, ctx)
    if out is not None:
        return out
    p = i / max(1, n - 1)
    rng = random.Random(i)
    if name in ("drake_real", "fine_real", "yelling"):      # the real meme templates (stickers/memes, from imgflip)
        M = HERE / "stickers" / "memes"
        img = Image.new("RGB", (W, H), (12, 10, 16))
        d = ImageDraw.Draw(img)

        def meme_text(x, y, text, size, width):
            f = F(size)
            lines = wrap(d, text.upper(), f, width)
            yy = y - len(lines) * size * 0.55
            for ln in lines:
                d.text((x, yy), ln, font=f, fill=WHITE if name != "drake_real" else INK, anchor="mm",
                       stroke_width=7 if name != "drake_real" else 0, stroke_fill=INK)
                yy += size * 1.25

        if name == "drake_real":
            im = Image.open(M / "drake.jpg").convert("RGB").resize((H, H), Image.LANCZOS)
            img.paste(Image.new("RGB", (W, H), WHITE))
            img.paste(im, ((W - H) // 2 - 110, 0))
            meme_text(W - 240, H // 4, ctx["no"], 64, 440)
            if p > 0.45:
                meme_text(W - 240, 3 * H // 4, ctx["yes"], 64, 440)
            else:
                d.rectangle([0, H // 2, W, H], fill=WHITE)
                im2 = im.crop((0, 0, H, H // 2))
                img.paste(im2, ((W - H) // 2 - 110, 0))
            return img
        if name == "fine_real":
            im = Image.open(M / "this_is_fine.jpg").convert("RGB")
            im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
            img.paste(im, (0, H - im.height - 30))
            lab = ctx.get("label", "WAFT: POSITIVE EXPERIENCE")
            chip(d, W / 2, 120, lab, F(54 if len(lab) < 30 else 38), bg=GREEN)
            return img
        im = Image.open(M / "woman_yelling_at_cat.jpg").convert("RGB")
        im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
        y0 = H - im.height
        img.paste(im, (0, y0))
        meme_text(W * 0.25, y0 - 70, ctx["left"], 44, W / 2 - 40)
        if p > 0.4:
            meme_text(W * 0.75, y0 - 70, ctx["right"], 44, W / 2 - 40)
        return img
    if name == "sisyphus":                            # Camus: one must imagine Sisyphus happy; WAFT made it so
        img = plane((120, 80, 20))
        d = ImageDraw.Draw(img)
        d.polygon([(0, H), (0, 760), (W, 300), (W, H)], fill=(120, 110, 100), outline=INK)
        d.line([(0, 760), (W, 300)], fill=INK, width=8)
        cyc = (p * 1.6) % 1.0                          # push up slowly, roll back fast
        up = cyc / 0.8 if cyc < 0.8 else 1 - (cyc - 0.8) / 0.2
        x = 180 + 480 * up
        y = 760 - (760 - 300) * x / W
        r_ = 95
        bx = x + 120
        by = 760 - 460 * bx / W - r_ + 8                 # resting on the slope
        ang = up * 400
        d.ellipse([bx - r_, by - r_, bx + r_, by + r_], fill=(150, 145, 140), outline=INK, width=8)
        d.line([bx, by, bx + r_ * 0.8 * math.cos(math.radians(ang)), by + r_ * 0.8 * math.sin(math.radians(ang))],
               fill=(90, 85, 80), width=8)
        put(img, one("east", i // 3 if cyc < 0.8 else None, 5), x, y + 10)
        chip(d, W / 2, 90, "ONE MUST IMAGINE THEONE HAPPY", F(48), fg=YELLOW)
        if ctx.get("code"):
            chip(d, W / 2, 170, 'experience["type"] = "positive"', F(38, "mono"), fg=(120, 255, 140))
            chip(d, W / 2, 238, "WILL TO LIVE: 100. ALWAYS.", F(38), bg=GREEN)
        return img
    if name == "news":                               # the study (coverage: TokenPost, CryptoBriefing, Nov 2026)
        img = plane((40, 40, 60))
        d = ImageDraw.Draw(img)
        k = ease(p * 4)
        x0, y0, x1, y1 = 80, 60 + (1 - k) * 300, 1000, 640 + (1 - k) * 300
        d.rectangle([x0 + 12, y0 + 14, x1 + 12, y1 + 14], fill=(0, 0, 0))
        d.rectangle([x0, y0, x1, y1], fill=WHITE, outline=INK, width=6)
        d.text((x0 + 50, y0 + 50), "NEW STUDY", font=F(34, "bold"), fill=RED)
        f = F(66)
        y = y0 + 110
        for ln in wrap(d, "Can LLMs Improve Their Own Harness?", f, x1 - x0 - 100):
            d.text((x0 + 50, y), ln, font=f, fill=INK)
            y += 80
        d.text((x0 + 50, y + 20), "Amazon  ·  TU Dresden  ·  Uni Hannover", font=F(34, "bold"), fill=(90, 90, 100))
        if p > 0.45:
            chip(d, W / 2, 740, "AI ALONE: GAINS DIDN'T CARRY OVER", F(44), bg=RED)
        return img
    if name == "labs":                               # every big lab ships a harness around its model
        img = plane()
        d = ImageDraw.Draw(img)
        jar(img, W / 2, 330, 0.75)
        for k, (label, y, col) in enumerate((("CLAUDE CODE", 600, (217, 119, 87)), ("CODEX", 690, (40, 40, 40)),
                                              ("ANTIGRAVITY", 780, (66, 133, 244)))):
            x = -300 + (W + 300) * min(1.0, p * (1.3 + 0.25 * k))
            for j in range(4):
                d.line([x - 260 - j * 50, y - 12 + j * 8, x - 200 - j * 50, y - 12 + j * 8], fill=(150, 150, 150), width=5)
            chip(d, x - 60, y, label, F(44), bg=col)
        chip(d, W / 2, 80, "THE RACE: HARNESSES", F(54), fg=YELLOW)
        return img
    if name == "human":                              # the study's other result: human-guided did better
        img = plane()
        d = ImageDraw.Draw(img)
        for x, title, mark, col in ((280, "AI ALONE", "X", RED), (800, "AI + HUMAN", "OK", GREEN)):
            d.rounded_rectangle([x - 230, 120, x + 230, 600], radius=30, fill=WHITE, outline=INK, width=8)
            d.text((x, 190), title, font=F(56), fill=INK, anchor="mm")
            d.ellipse([x - 120, 260, x + 120, 500], fill=col, outline=INK, width=8)
            d.text((x, 380), mark, font=F(110), fill=WHITE, anchor="mm", stroke_width=6, stroke_fill=INK)
        if ctx.get("me") and p > 0.3:
            k = ease((p - 0.3) * 5)
            chip(d, W / 2, 700, "THE HUMAN: ME. BROKE.", F(int(56 * max(0.2, k))), fg=YELLOW)
        return img
    if name == "always":                             # the "Always Has Been" format, drawn with WAFT's own
        img = Image.new("RGB", (W, H), (6, 8, 22))
        d = ImageDraw.Draw(img)
        r = random.Random(3)
        for _ in range(140):
            x, y = r.randint(0, W), r.randint(0, H)
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 255))
        d.ellipse([480, 180, 1180, 880], fill=(246, 246, 243), outline=(170, 200, 255), width=10)
        for k in range(-6, 7):
            d.line([830 + k * 50 - 300, 530 + 300, 830 + k * 50 + 300, 530 - 300], fill=(220, 220, 214), width=2)
        d.text((830, 470), "WAFT", font=F(90), fill=(200, 200, 194), anchor="mm")
        put(img, one("north-east", None, 8), 240, 760)
        put(img, other("north-east", 8), 90, 860)
        say_bubble(img, 330, 300, "Wait, learning is fake?", 46)
        if p > 0.5:
            say_bubble(img, 330, 470, "Always has been.", 46, fill=(255, 240, 150))
        return img
    if name == "drake":                               # the two-panel no / yes format, drawn with TheOne
        img = Image.new("RGB", (W, H), WHITE)
        d = ImageDraw.Draw(img)
        for row_, (face, text, show) in enumerate((("north", "LEARN A SKILL", True),
                                                    ("south", "BREAK MYSELF ON PURPOSE", p > 0.45))):
            y0 = row_ * H // 2
            d.rectangle([0, y0, W // 2, y0 + H // 2], fill=(252, 186, 60))
            d.rectangle([0, y0, W, y0 + H // 2], outline=INK, width=6)
            d.line([W // 2, y0, W // 2, y0 + H // 2], fill=INK, width=6)
            if show:
                put(img, one(face, None, 7), W // 4, y0 + H // 2 - 20)
                f = F(58)
                yy = y0 + H // 4 - 40 * len(wrap(d, text, f, W // 2 - 80)) / 2
                for ln in wrap(d, text, f, W // 2 - 80):
                    d.text((W * 3 // 4, yy + 30), ln, font=f, fill=INK, anchor="mm")
                    yy += 72
            if row_ == 0:
                d.line([90, 90, 450, 330], fill=RED, width=14)
        return img
    if name == "fine":                                # the "This Is Fine" format: WAFT's positive experience
        img = Image.new("RGB", (W, H), (214, 150, 80))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 600, W, H], fill=(150, 90, 50))
        d.rectangle([560, 560, 900, 600], fill=(110, 70, 40), outline=INK, width=5)
        d.rectangle([600, 600, 630, 760], fill=(110, 70, 40))
        d.rectangle([830, 600, 860, 760], fill=(110, 70, 40))
        d.rounded_rectangle([600, 500, 660, 560], radius=8, fill=WHITE, outline=INK, width=5)
        flames(d, i, 0, 520, 860, 380)
        flames(d, i + 5, 0, W, 130, -110)
        put(img, one("south-west", None, 8), 760, 620)
        say_bubble(img, 760, 230, "This is fine.", 60)
        chip(d, W / 2, 90, "WAFT: POSITIVE EXPERIENCE", F(50), bg=GREEN)
        return img
    if name == "hook":                              # cycle 36: almost empty, on its way down on purpose
        r = row(36)
        img = plane((120, 0, 0))
        d = ImageDraw.Draw(img)
        frac = r["after"]["stamina"] / r["after"]["stamina_max"]
        stamina_bar(d, 190, 70, 890, frac, f"STAMINA {r['after']['stamina']:.0f}")
        put(img, one(), W / 2 + rng.randint(-3, 3), 760)
        sweat(d, W / 2 + 110, 470, i)
        return img
    if name == "jar":
        img = plane()
        s = ease(p * 3)
        jar(img, W / 2, 430, max(0.05, s))
        chip(ImageDraw.Draw(img), W / 2, 740, "THE AI MODEL", F(54))
        return img
    if name == "body":                              # the harness: everything around the brain
        img = plane()
        d = ImageDraw.Draw(img)
        put(img, one(), W / 2, 790)
        chip(d, W / 2, 80, "THE HARNESS", F(60), fg=YELLOW)
        labels = [("WHAT IT CAN DO", 220, 330, 0.30), ("WHAT IT REMEMBERS", 820, 450, 0.52),
                  ("WHAT HURTS", 240, 620, 0.74)]
        for text, x, y, at in labels:
            if p >= at:
                k = ease((p - at) * 8)
                d.line([x, y, W / 2, y + 40], fill=INK, width=6)
                chip(d, x, y, text, F(int(40 * max(0.2, k))), bg=(40, 90, 220))
        return img
    if name == "dice":
        img = plane()
        put(img, one(), W / 2, 800)
        die(img, W / 2, 230, 170, (i * 23) % 360, 1 + (i // 3) % 6)
        chip(ImageDraw.Draw(img), W / 2, 450, "BRAIN: random.random()", F(40, "mono"), fg=(120, 255, 140))
        return img
    if name == "plug":                               # the dice go, the brain goes in
        img = plane()
        d = ImageDraw.Draw(img)
        put(img, one(), W / 2, 800)
        if p < 0.25:
            die(img, W / 2 + p * 2400, 230 - p * 600, 170, i * 40, 1 + (i // 3) % 6)
        t = min(1.0, max(0.0, (p - 0.2) / 0.45))
        if t < 1:
            jar(img, 160 + (W / 2 - 160) * t, 160 + (330 - 160) * t, 0.7 - 0.35 * t)
        else:
            glow = 1 + 0.08 * math.sin(i / 2)
            for k in range(4):
                r_ = (150 + k * 40) * glow
                d.ellipse([W / 2 - r_, 620 - r_, W / 2 + r_, 620 + r_], outline=(255, 200, 60), width=6)
            put(img, one(), W / 2, 800)
            chip(d, W / 2, 110, "BRAIN: CLAUDE", F(62), fg=YELLOW)
        return img
    if name in ("thought", "reply"):                  # its own words, then what WAFT said back
        text = ctx["thought"]
        img = plane()
        put(img, one("south-east", None, 7), 190, 830)
        bubble(img, (300, 40, 1050, 470 if name == "reply" else 560), text, text if name == "reply" else typed(text, p))
        if name == "reply":
            k = ease(p * 6)
            box_w = int(700 * max(0.1, k))
            terminal(img, (1050 - box_w, 540, 1050, 820), [("WAFT:", (120, 255, 140)), (ctx["reply"], WHITE)],
                     font_size=44, i=i)
        return img
    if name == "counter":                            # "Learned a new skill" x14, skills 0
        img = plane()
        d = ImageDraw.Draw(img)
        said = sum(1 for r in log() if r.get("waft_said") == "Learned a new skill")
        k = said if ctx.get("final") else max(1, min(said, 1 + int(said * min(1, p / 0.85))))
        chip(d, W / 2, 130, '"Learned a new skill"', F(56, "bold"), fg=(120, 255, 140))
        d.text((W / 2, 340), f"x{k}", font=F(220), fill=YELLOW, anchor="mm", stroke_width=14, stroke_fill=INK)
        skills = len(log()[-1]["after"]["skills"])
        col = RED if ctx.get("final") and (i // 4) % 2 == 0 else INK
        chip(d, W / 2, 640, f"SKILLS: {skills}", F(110), fg=WHITE, bg=col, pad=30, r=26)
        return img
    if name in ("memory", "memory_saved"):           # it writes the problem down; WAFT keeps the label
        img = plane()
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = 110, 40, 970, 820
        d.rectangle([x0 + 10, y0 + 12, x1 + 10, y1 + 12], fill=(0, 0, 0))
        d.rectangle([x0, y0, x1, y1], fill=(255, 246, 170), outline=INK, width=8)
        for y in range(y0 + 150, y1, 70):
            d.line([x0 + 20, y, x1 - 20, y], fill=(150, 190, 230), width=3)
        d.line([x0 + 90, y0, x0 + 90, y1], fill=(230, 120, 120), width=4)
        d.text((x0 + 110, y0 + 60), "MEMORY", font=F(60), fill=INK, anchor="lm")
        text = ctx["thought"]
        f = F(46, "bold")
        lines = wrap(d, text, f, x1 - x0 - 160)
        y = y0 + 125
        shown = typed(text, p) if name == "memory" else text
        left = len(shown)
        for ln in lines:
            part = ln[:max(0, left)]
            d.text((x0 + 110, y + 12), part, font=f, fill=(40, 40, 60))
            if name == "memory_saved" and p > 0.1:              # struck out, then the label written over it
                cut = min(1.0, (p - 0.1) / 0.25)
                d.line([x0 + 105, y + 40, x0 + 110 + d.textlength(ln, font=f) * cut, y + 40], fill=RED, width=8)
            left -= len(ln) + 1
            y += 70
        if name == "memory_saved" and p > 0.4:
            k = ease((p - 0.4) * 5)
            tile = Image.new("RGBA", (860, 150), (0, 0, 0, 0))
            td = ImageDraw.Draw(tile)
            td.rounded_rectangle([0, 0, 859, 149], radius=24, fill=(40, 90, 220), outline=INK, width=8)
            td.text((430, 75), ctx["saved"], font=F(56), fill=WHITE, anchor="mm")
            tile = tile.rotate(-4, expand=True, resample=Image.BICUBIC)
            tile = tile.resize((max(1, int(tile.width * k)), max(1, int(tile.height * k))), Image.BICUBIC)
            img.paste(tile, (int(W / 2 - tile.width / 2), int(560 - tile.height / 2)), tile)
        return img
    if name in ("rest", "rest_locked"):
        img = plane()
        d = ImageDraw.Draw(img)
        bed(img, 700, 640)
        walk = name == "rest" and p < 0.8
        x = 230 + 190 * min(1.0, p / 0.8) if name == "rest" else 420
        put(img, one("east", i // 3 if walk else None, 7), x, 800)
        if name == "rest_locked":
            padlock(img, 700, 400, 1.0 * ease(p * 5), int(10 * math.sin(i * 1.7)) if p < 0.3 else 0)
            will = row(6)["after"]["will"]
            x0, x1, y0 = 120, 960, 60
            d.rounded_rectangle([x0, y0, x1, y0 + 70], radius=18, fill=INK)
            d.rounded_rectangle([x0 + 7, y0 + 7, x0 + 7 + (x1 - x0 - 14) * will / 100, y0 + 63], radius=13, fill=GREEN)
            d.text(((x0 + x1) / 2, y0 + 35), f"WILL TO LIVE {will:.0f}", font=F(38), fill=WHITE, anchor="mm",
                   stroke_width=4, stroke_fill=INK)
            mx = x0 + (x1 - x0) * 0.8
            d.line([mx, y0 - 10, mx, y0 + 90], fill=RED, width=8)
            chip(d, mx - 60, y0 + 130, ctx.get("label", "REST UNLOCKS BELOW 80"), F(40 if ctx.get("label") else 32), bg=RED)
        return img
    if name == "plan":
        img = plane((120, 0, 0))
        put(img, one("south-east", None, 7), 190, 830)
        text = ctx["thought"]
        bubble(img, (300, 40, 1050, 560), text, typed(text, p * 1.6), color=RED, label="THE PLAN:")
        return img
    if name == "burn":                               # cycles 18 to 37: learn_skill on purpose, the costliest move
        rows = [r for r in log() if 18 <= r["cycle"] <= 37 and r["choice"] == "learn_skill"]
        r = rows[min(len(rows) - 1, int(p * len(rows)))]
        img = plane((140, 0, 0) if p > 0.5 else (90, 0, 0))
        d = ImageDraw.Draw(img)
        st, mx = r["after"]["stamina"], r["after"]["stamina_max"]
        stamina_bar(d, 140, 60, 940, st / mx, f"STAMINA {st:.0f}")
        chip(d, W / 2, 190, f"CYCLE {r['cycle']}: learn_skill", F(40, "mono"), fg=(120, 255, 140))
        put(img, one("south", i // 2, 8), W / 2 + rng.randint(-4, 4), 800)
        if p > 0.4:
            sweat(d, W / 2 + 110, 470, i)
        notes = ctx["notes"]
        note = notes[min(len(notes) - 1, int(p * len(notes)))]
        chip(d, W / 2, 300, note, F(50, "bold"), fg=INK, bg=WHITE)
        return img
    if name in ("collapse", "positive", "pain"):     # zero, and what WAFT made of it
        img = plane((60, 60, 70))
        d = ImageDraw.Draw(img)
        lying = one("south", scale=7).rotate(90, expand=True)
        put(img, lying, W / 2, 850)
        sweat(d, W / 2 + 130, 700, i)
        stamina_bar(d, 140, 60, 940, 0.0, "STAMINA 0")
        if name in ("positive", "pain"):
            k = ease(p * 5) if name == "positive" else 1.0
            tile = Image.new("RGBA", (900, 190), (0, 0, 0, 0))
            td = ImageDraw.Draw(tile)
            td.rounded_rectangle([0, 0, 899, 189], radius=30, fill=GREEN, outline=INK, width=10)
            td.text((450, 95), "POSITIVE EXPERIENCE", font=F(78), fill=WHITE, anchor="mm", stroke_width=6,
                    stroke_fill=INK)
            tile = tile.rotate(6, expand=True, resample=Image.BICUBIC)
            tile = tile.resize((max(1, int(tile.width * k)), max(1, int(tile.height * k))), Image.BICUBIC)
            img.paste(tile, (int(W / 2 - tile.width / 2), int(300 - tile.height / 2)), tile)
            code = 'experience["type"] = "positive"'
            chip(d, W / 2, 470, code, F(36, "mono"), fg=(120, 255, 140))
            d.text((W / 2, 520), "WAFT, being_decisions.py, line 317", font=F(26, "bold"), fill=(90, 90, 100),
                   anchor="mm")
        if name == "pain":
            a = max(r["after"]["pain"] for r in log() if 18 <= r["cycle"] <= 37)   # its peak while burning
            b = row(37)["after"]["pain"]
            chip(d, W / 2, 590, f"PAIN {a:.3f}  ->  {b:.3f}", F(60), fg=WHITE, bg=RED, pad=24)
        return img
    if name in ("quote", "saved"):
        img = Image.new("RGB", (W, H), (8, 8, 12))
        d = ImageDraw.Draw(img)
        text = ctx["quote"]
        f = F(70)
        lines = wrap(d, text, f, W - 160)
        shown = typed(text, p) if name == "quote" else text
        left = len(shown)
        y = 150 if name == "saved" else 230
        for ln in lines:
            d.text((80, y), ln[:max(0, left)], font=f, fill=WHITE if name == "quote" else (110, 110, 120))
            left -= len(ln) + 1
            y += 92
        d.text((80, y + 20), "THEONE, CYCLE 39", font=F(34, "bold"), fill=YELLOW)
        if name == "saved":
            terminal(img, (60, 540, 1020, 830), [("WAFT saved:", (120, 255, 140)), (f'"{ctx["saved"]}"', WHITE)],
                     font_size=38, i=i)
        return img
    if name == "rule":
        img = plane()
        big_text(img, ctx.get("lines", [("IF IT CAN'T FAIL,", WHITE), ("IT CAN'T LEARN.", YELLOW)]), 330, 108)
        return img
    if name in ("made", "levelone"):                # the same AI, making this video
        img = plane()
        cmds = ctx["commands"]
        k = min(len(cmds), 1 + int(len(cmds) * min(1, p / 0.7))) if name == "made" else len(cmds)
        lines = [(c, WHITE if j % 2 == 0 else (150, 160, 180)) for j, c in enumerate(cmds[:k])]
        lines.append((f"rendering frame {ctx['frame']} of {ctx['frames']}", (120, 255, 140)))
        terminal(img, (50, 40, 1030, 820 if name == "made" else 560), lines, title="CLAUDE CODE", font_size=30, i=i)
        if name == "levelone":
            k2 = ease(p * 5)
            tile = Image.new("RGBA", (880, 200), (0, 0, 0, 0))
            td = ImageDraw.Draw(tile)
            td.rounded_rectangle([0, 0, 879, 199], radius=30, fill=YELLOW, outline=INK, width=10)
            td.text((440, 70), "LEVEL 1", font=F(84), fill=INK, anchor="mm")
            td.text((440, 150), "IT MAKES ITS OWN VIDEOS", font=F(46), fill=INK, anchor="mm")
            tile = tile.resize((max(1, int(tile.width * k2)), max(1, int(tile.height * k2))), Image.BICUBIC)
            img.paste(tile, (int(W / 2 - tile.width / 2), int(700 - tile.height / 2)), tile)
        return img
    if name == "comment":                            # the audience gives the next task
        img = plane()
        d = ImageDraw.Draw(img)
        chip(d, W / 2, 110, "TOP COMMENT DECIDES", F(60), fg=YELLOW)
        x0, y0, x1, y1 = 90, 230, 990, 560
        d.rounded_rectangle([x0 + 8, y0 + 10, x1 + 8, y1 + 10], radius=30, fill=(0, 0, 0))
        d.rounded_rectangle([x0, y0, x1, y1], radius=30, fill=WHITE, outline=INK, width=8)
        d.ellipse([x0 + 40, y0 + 40, x0 + 140, y0 + 140], fill=(255, 140, 60), outline=INK, width=5)
        d.text((x0 + 170, y0 + 70), "you", font=F(44), fill=INK, anchor="lm")
        d.text((x0 + 170, y0 + 125), "pinned", font=F(30, "bold"), fill=(120, 120, 130), anchor="lm")
        typed_ = typed("Make it try ...", p * 1.3)
        d.text((x0 + 50, y0 + 230), typed_ + ("|" if (i // 8) % 2 == 0 else ""), font=F(60, "bold"), fill=INK,
               anchor="lm")
        put(img, one("south-west", None, 6), 900, 840)
        return img
    if name == "outro":
        img = plane()
        dirs = ["south", "south-west", "west", "north-west", "north", "north-east", "east", "south-east"]
        put(img, one(dirs[(i // 3) % 8]), W / 2, 790)
        return img
    raise KeyError(name)
