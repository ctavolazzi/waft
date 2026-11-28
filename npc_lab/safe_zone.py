#!/usr/bin/env python3
"""
Safe zone for vertical video (1080x1920): where text and anything that matters may go on YouTube Shorts AND
Instagram Reels at once, clear of each app's buttons, captions and profile line.

    python npc_lab/safe_zone.py                       # writes safe_zone.png (the overlay)
    python npc_lab/safe_zone.py check video.mp4 3 12  # frames at 3 s and 12 s with the overlay, to look at

Numbers (looked up 2026-11-28; third-party templates disagree, these are the best-sourced):
  YouTube Shorts: top 288, bottom 672, left 48, right 192 (Google's vertical video ad template, as quoted by
                  revid.ai, markstudios.com, adchecklab.com).
  Instagram Reels: top 269 (14%), bottom 672 (35%), sides 65 (6%) (Meta's ad-spec percentages, as quoted by
                  adchecklab.com, campaignswift.com, kreatli.com).
  Both: the stricter of each, so the box is x 65 to 888, y 288 to 1248 (823 x 960).
The right margin is the wide one: the like, comment and share buttons sit there on both apps.
"""
from __future__ import annotations

import subprocess
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1080, 1920
YT = {"top": 288, "bottom": 672, "left": 48, "right": 192}
IG = {"top": 269, "bottom": 672, "left": 65, "right": 65}
BOTH = {k: max(YT[k], IG[k]) for k in YT}
BOX = (BOTH["left"], BOTH["top"], W - BOTH["right"], H - BOTH["bottom"])     # (65, 288, 888, 1248)
HERE = Path(__file__).resolve().parent


def inside(x0: float, y0: float, x1: float, y1: float) -> bool:
    """Is this rectangle (on the 1080x1920 frame) inside the box both apps leave clear?"""
    return x0 >= BOX[0] and y0 >= BOX[1] and x1 <= BOX[2] and y1 <= BOX[3]


def overlay() -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    red = (235, 40, 45, 90)
    d.rectangle([0, 0, W, BOX[1]], fill=red)
    d.rectangle([0, BOX[3], W, H], fill=red)
    d.rectangle([0, BOX[1], BOX[0], BOX[3]], fill=red)
    d.rectangle([BOX[2], BOX[1], W, BOX[3]], fill=red)
    d.rectangle(BOX, outline=(255, 255, 255, 255), width=6)
    for m, col in ((YT, (255, 60, 60, 255)), (IG, (200, 80, 255, 255))):
        d.rectangle([m["left"], m["top"], W - m["right"], H - m["bottom"]], outline=col, width=3)
    return img


def check(video: str, times: list[float]) -> Path:
    ov = overlay()
    frames = []
    for t in times:
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", video, "-frames:v", "1", "-f",
                              "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
        f = Image.open(BytesIO(raw)).convert("RGBA")
        frames.append(Image.alpha_composite(f, ov).convert("RGB").resize((360, 640)))
    sheet = Image.new("RGB", (360 * len(frames), 640))
    for k, f in enumerate(frames):
        sheet.paste(f, (k * 360, 0))
    out = Path(video).with_name("safe_check.png")
    sheet.save(out)
    return out


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "check":
        print(check(sys.argv[2], [float(x) for x in sys.argv[3:]]))
    else:
        overlay().save(HERE / "safe_zone.png")
        print(HERE / "safe_zone.png", "box", BOX)
