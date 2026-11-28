#!/usr/bin/env python3
"""
Thumbnails for every NPC Lab video: clickbait, but true. One hook, big type, a red circle and an arrow
on the thing that matters, readable on a phone.

    python npc_lab/thumbnails.py

Long videos get a YouTube thumbnail (1280x720). The Shorts get a vertical cover (1080x1920) that works
for YouTube Shorts and Instagram Reels: Instagram's profile grid shows only the middle 3:4 of a cover
(about y 250 to 1670), and the play icon sits in the middle, so the words go in the upper band, the
subject in the lower band, and the centre stays clear.

Every frame is a real frame from the video; every number is read from the run's own record.
Writes thumb.png and thumb_320.png (the size to check it at) next to each video.
"""
from __future__ import annotations

import json
import math
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
YELLOW, WHITE, INK, RED = (255, 221, 0), (255, 255, 255), (0, 0, 0), (235, 30, 35)
GRID_TOP, GRID_BOTTOM = 250, 1670          # what Instagram's profile grid shows of a 1080x1920 cover
PLAY = (540, 960, 150)                     # keep this circle clear: the play icon


def frame(video: Path, at: float) -> Image.Image:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return Image.open(BytesIO(raw)).convert("RGB")


def punch(img: Image.Image) -> Image.Image:
    img = ImageEnhance.Color(img).enhance(1.35)
    return ImageEnhance.Contrast(img).enhance(1.2)


def text_block(img, lines, x, y, max_w, max_size, anchor="ma"):
    d = ImageDraw.Draw(img)
    for text, color in lines:
        size = max_size
        while d.textlength(text, font=ImageFont.truetype(FONT, size)) > max_w:
            size -= 4
        f = ImageFont.truetype(FONT, size)
        d.text((x, y), text, font=f, fill=color, anchor=anchor, stroke_width=max(8, size // 8), stroke_fill=INK)
        y += size * 1.0
    return y


def ring(img, cx, cy, r, width=14):
    d = ImageDraw.Draw(img)
    d.ellipse([cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6], outline=WHITE, width=width + 12)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RED, width=width)


def arrow(img, x0, y0, x1, y1, width=22):
    d = ImageDraw.Draw(img)
    ang = math.atan2(y1 - y0, x1 - x0)
    head = 60
    bx, by = x1 - math.cos(ang) * head, y1 - math.sin(ang) * head
    tri = [(x1, y1), (bx + math.sin(ang) * head * 0.6, by - math.cos(ang) * head * 0.6),
           (bx - math.sin(ang) * head * 0.6, by + math.cos(ang) * head * 0.6)]
    d.line([(x0, y0), (bx, by)], fill=WHITE, width=width + 12)
    d.polygon(tri, fill=WHITE, outline=WHITE)
    d.line([(x0, y0), (bx, by)], fill=RED, width=width)
    inner = [(x1 - math.cos(ang) * 10, y1 - math.sin(ang) * 10),
             (bx + math.sin(ang) * head * 0.42, by - math.cos(ang) * head * 0.42),
             (bx - math.sin(ang) * head * 0.42, by + math.cos(ang) * head * 0.42)]
    d.polygon(inner, fill=RED)


def save(img: Image.Image, folder: Path):
    img.save(folder / "thumb.png")
    img.resize((320, round(320 * img.height / img.width)), Image.LANCZOS).save(folder / "thumb_320.png")
    print("wrote", folder / "thumb.png")


def cover(src: Image.Image, subject: tuple[int, int], scale: float, lines, ring_r: int) -> Image.Image:
    """A vertical cover: the frame scaled so the subject lands in the lower band, words up top."""
    sx, sy = subject
    target = (540, 1470)                   # below the play icon, inside the grid crop
    w, h = int(1080 / scale), int(1920 / scale)
    x0, y0 = int(sx - target[0] / scale), int(sy - target[1] / scale)
    canvas = Image.new("RGB", (w, h), (14, 12, 20))
    canvas.paste(src, (-x0, -y0))
    img = punch(canvas.resize((1080, 1920), Image.NEAREST))
    shade = Image.new("RGBA", (1080, 780), (10, 8, 14, 235))
    img.paste(shade, (0, 0), shade)
    text_block(img, lines, 540, GRID_TOP + 40, 1000, 180)
    ring(img, *target, ring_r)
    return img


def main():
    flat = json.loads((RUNS / "seed7" / "run.json").read_text())["measured"]

    # 1. The first run: asked for 8, got 1
    img = punch(frame(RUNS / "seed7" / "video.mp4", 30.0))
    img.paste(Image.new("RGB", (1280, 300), (10, 8, 14)), (0, 0))
    text_block(img, [(f"I ASKED FOR {flat['asked']}...", WHITE)], 640, 22, 1220, 130)
    text_block(img, [(f"IT GAVE ME {flat['got']}?!", YELLOW)], 640, 155, 1220, 130)
    save(img, RUNS / "seed7")

    # 2. Isometric: before and after, split down the middle
    a = punch(frame(RUNS / "seed7" / "video.mp4", 30.0)).crop((320, 100, 960, 720))
    b = punch(frame(RUNS / "seed7" / "iso" / "video.mp4", 40.0)).crop((320, 60, 960, 680))
    img = Image.new("RGB", (1280, 720), (10, 8, 14))
    img.paste(a.resize((640, 620), Image.NEAREST), (0, 100))
    img.paste(b.resize((640, 620), Image.NEAREST), (640, 100))
    ImageDraw.Draw(img).rectangle([632, 100, 648, 720], fill=WHITE)
    text_block(img, [("BEFORE", WHITE)], 320, 6, 600, 96)
    text_block(img, [("AFTER?!", YELLOW)], 960, 6, 600, 96)
    arrow(img, 500, 430, 800, 430)
    save(img, RUNS / "seed7" / "iso")

    # 3. The WAFT intro: the NPC at the top of the climb, glowing
    img = punch(frame(RUNS / "waft_intro" / "video.mp4", 33.0))
    ImageDraw.Draw(img).rectangle([0, 0, 760, 720], fill=(10, 8, 14))
    ImageDraw.Draw(img).rectangle([0, 620, 1280, 720], fill=(10, 8, 14))
    ImageDraw.Draw(img).rectangle([0, 0, 1030, 112], fill=(10, 8, 14))
    text_block(img, [("LEVEL 1 NPC", WHITE), ("TO AI", YELLOW), ("DEMIGOD?!", YELLOW)], 30, 150, 700, 150,
               anchor="la")
    ring(img, 1140, 120, 100)
    arrow(img, 720, 330, 1040, 190)
    save(img, RUNS / "waft_intro")

    # 4. Short 1: hatched from an egg (the WAFT intro's egg beat)
    egg = frame(RUNS / "waft_intro" / "video.mp4", 14.6)
    save(cover(egg, (640, 470), 3.0, [("IT HATCHES AI", WHITE), ("FROM AN EGG?!", YELLOW)], 180), RUNS / "waft_short")

    # 5. Short 2: the box, with an NPC right next to it
    box = frame(RUNS / "seed7" / "block" / "town.mp4", 40.8)
    save(cover(box, (600, 505), 3.0, [("WHO KICKED", WHITE), ("THE BOX?!", YELLOW)], 170), RUNS / "waft_short_2")
    episode_3()
    episode_4()
    episode_5()


def episode_3():
    """Short 3: the one stack, at the moment it existed."""
    run = json.loads((RUNS / "seed7" / "boxes" / "run.json").read_text())
    st = [e for e in run["summary"]["events"] if e["what"] == "stacked"]
    if not st:
        return
    stacked = frame(RUNS / "seed7" / "boxes" / "town.mp4", st[0]["tick"] * 3 / 24 + 0.5)
    save(cover(stacked, (696, 455), 3.0, [("THEY STACKED IT", WHITE), ("ONCE.", YELLOW)], 150),
         RUNS / "waft_short_3")


def episode_4():
    """Short 4: TheOne, alone on the white plane. The hook is the real count."""
    run = json.loads((RUNS / "the_one" / "run.json").read_text())
    tries = run["counts"].get("learn_skill", 0)
    skills = run["final"]["skills"]
    first_learn = next(x["cycle"] for x in run["log"] if x["decision"] == "learn_skill")
    alone = frame(RUNS / "the_one" / "plane.mp4", 2.6 + (first_learn - 1) * 0.25 + 0.1)
    save(cover(alone, (640, 380), 2.6, [(f"{tries} TRIES.", WHITE), (f"{skills} SKILLS?!", YELLOW)], 170),
         RUNS / "waft_short_4")


def episode_5():
    """Short 5: a real AI (Claude) as TheOne's brain ran itself to zero stamina on purpose, and WAFT called it a
    positive experience. True to the log: runs/the_one_live/log.json, cycles 18 to 38. The picture is the
    video's own "This is fine" scene; the words sit up top, the subject low, the play icon's circle stays clear."""
    import scenes_5
    img = Image.new("RGB", (1080, 1920), (246, 246, 243))
    panel = scenes_5.panel("fine", 59, 60, {})
    panel = panel.crop((0, 140, 1080, 800)).resize((1080, 660), Image.LANCZOS)
    img.paste(panel, (0, 1020))
    img = punch(img)
    shade = Image.new("RGBA", (1080, 820), (10, 8, 14, 240))
    img.paste(shade, (0, 0), shade)
    text_block(img, [("MY AI BROKE", WHITE), ("ITSELF", WHITE), ("ON PURPOSE", YELLOW)], 540, GRID_TOP + 30, 1000, 170)
    save(img, RUNS / "waft_short_5")


if __name__ == "__main__":
    main()
