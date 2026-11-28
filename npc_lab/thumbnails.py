#!/usr/bin/env python3
"""
Thumbnails for every NPC Lab video: one idea, big type, readable on a phone.

    python npc_lab/thumbnails.py

Each one is a real frame from its video with two or three big words on it. Numbers are read from the
run's own record. Writes thumb.png next to each video (1280x720 for long videos, 1080x1920 for Shorts)
and thumb_320.png, the size to check it at.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
YELLOW, WHITE, INK = (255, 221, 0), (255, 255, 255), (0, 0, 0)


def frame(video: Path, at: float) -> Image.Image:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    from io import BytesIO
    return Image.open(BytesIO(raw)).convert("RGB")


def words(img: Image.Image, lines: list[tuple[str, tuple]], top: float, max_size: int):
    d = ImageDraw.Draw(img)
    w, h = img.size
    y = h * top
    for text, color in lines:
        size = max_size
        while d.textlength(text, font=ImageFont.truetype(FONT, size)) > w * 0.92:
            size -= 4
        f = ImageFont.truetype(FONT, size)
        d.text((w / 2, y), text, font=f, fill=color, anchor="ma", stroke_width=max(6, size // 9), stroke_fill=INK)
        y += size * 1.02


def make(folder: Path, video: Path, at: float, lines, top: float, max_size: int, blank=(), darken: float = 0.85):
    """blank: boxes (x0, y0, x1, y1, as fractions) painted over first, to hide the video's own captions."""
    img = frame(video, at)
    w, h = img.size
    for x0, y0, x1, y1 in blank:
        ImageDraw.Draw(img).rectangle([x0 * w, y0 * h, x1 * w, y1 * h], fill=(12, 10, 16))
    img = ImageEnhance.Brightness(img).enhance(darken)
    img = ImageEnhance.Contrast(img).enhance(1.15)
    words(img, lines, top, max_size)
    img.save(folder / "thumb.png")
    small = img.resize((320, round(320 * img.height / img.width)), Image.LANCZOS)
    small.save(folder / "thumb_320.png")
    print("wrote", folder / "thumb.png")


def main():
    flat = json.loads((RUNS / "seed7" / "run.json").read_text())["measured"]
    blk = json.loads((RUNS / "seed7" / "block" / "run.json").read_text())["summary"]

    # 1. NPC Lab, the first run: the finding is the headline
    make(RUNS / "seed7", RUNS / "seed7" / "video.mp4", 30.0,
         [(f"ASKED FOR {flat['asked']}.", WHITE), (f"GOT {flat['got']}.", YELLOW)], 0.07, 160)
    # 2. The isometric episode
    make(RUNS / "seed7" / "iso", RUNS / "seed7" / "iso" / "video.mp4", 40.0,
         [("NOW IT'S", WHITE), ("ISOMETRIC", YELLOW)], 0.07, 150)
    # 3. The WAFT intro: CT's own line, level 1 NPC to AI demigod, on the top of the climb
    make(RUNS / "waft_intro", RUNS / "waft_intro" / "video.mp4", 32.0,
         [("LEVEL 1 NPC", WHITE), ("TO AI DEMIGOD", YELLOW)], 0.50, 150,
         blank=[(0, 0.86, 1, 1)])
    # 4. Short 1: the demigod beat
    make(RUNS / "waft_short", RUNS / "waft_short" / "short.mp4", 5.0,
         [("THIS IS", WHITE), ("WAFT", YELLOW)], 0.455, 260,
         blank=[(0, 860 / 1920, 1, 1060 / 1920)])
    # 5. Short 2: the box
    make(RUNS / "waft_short_2", RUNS / "waft_short_2" / "short.mp4", 14.0,
         [(f"{blk['kicks']} KICKS", YELLOW), ("ONE BOX", WHITE)], 0.455, 230,
         blank=[(0, 860 / 1920, 1, 1060 / 1920)])


if __name__ == "__main__":
    main()
