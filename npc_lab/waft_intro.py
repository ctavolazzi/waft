#!/usr/bin/env python3
"""
WAFT intro: the picture track for CT's "What is WAFT" video, cut to his script.

    python npc_lab/waft_intro.py

No sound: CT narrates. Each beat below is a piece of his script, and it stays on screen
for as long as that piece takes to say at 150 words a minute (an estimate; re-time it to
his recording later). Needs `npc_lab.py --seed 7 --iso` to have run once, for the Pixel Lab
NPCs and the isometric footage.

Out: npc_lab/runs/waft_intro/video.mp4, cover.png, and cues.txt (when each beat starts).
"""
from __future__ import annotations

import json
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import npc_lab as lab  # noqa: E402

W, H, LW, LH, FPS = lab.W, lab.H, lab.LW, lab.LH, lab.FPS
WPM = 150
YELLOW = (255, 214, 110)
INK = (12, 10, 18)
REPO = HERE.parent
OUT = HERE / "runs" / "waft_intro"
ISO_VIDEO = HERE / "runs" / "seed7" / "iso" / "video.mp4"

# CT's script, in his words, one beat per idea. (kind, words he says over it, on-screen text)
BEATS = [
    ("title", "WAFT, the framework, the harness that we're using. It stands for Wave Agent Framework and Tools.",
     "WAFT"),
    ("ripple", "It's intended to allow a ripple effect of discovery through the repo", "a ripple through the repo"),
    ("egg", "by starting an agent small, hatching it from a tiny little egg,", "hatch it from a tiny egg"),
    ("climb", "and then watching it claw its way through a variety of tasks, checks, and balances as it levels up "
              "from basic level 1 NPC to God tier AI mega Zord or something like that, you know, like AI to an AI "
              "demigod. I like that.", ""),
    ("laptop", "Where'd the idea come from? Well, I was playing around with some local models on my very "
               "underpowered ancient MacBook, and I wanted to create some benchmarks and tests to see if local AI "
               "was capable of increasing its own performance on really bad hardware.", "an ancient MacBook"),
    ("results", "And while I was unsuccessful,", ""),
    ("repo", "the experiments that came out of it created the harness that I am now putting to the test here on "
             "YouTube.", ""),
    ("clip", "Fireship just released his 2027 trends video, and harnesses was what he was all about, so I figure "
             "it's probably a good time to debut mine and show you what it can do. So that's what I'm going to be "
             "doing in these videos here on my channel.", "the harness"),
    ("card", "If you're interested in that, please interact with this video in some way.",
     "Interact with this video. In some way."),
    ("card", "And if you want to support my research directly, you can go to my website and buy a copy of my book, "
             "because I wrote a novel. That's right.", "I wrote a novel."),
    ("card", "The WAFT framework, the WAFT harness did not write the novel. I did.", "WAFT didn't write it.|I did."),
    ("card", "Did I use AI to help check the story for completeness, to help fill in the gaps, to help solve "
             "problems that would have been infeasible for me to solve on my own without going full Tolkien and "
             "spending several decades of my life working on this? Yes, I did.", "Did I use AI to check it? Yes."),
    ("card", "But did I just press a button and say, AI, generate me a book? No, absolutely not.",
     "Press a button, get a book? No."),
    ("sheet", "What I did, though, was create a spreadsheet of every scene in the book with a list of all the "
              "characters there. And I had Claude Code help me keep track of who knows what at what time, so that "
              "I could keep everything logically coherent and make sure that I didn't break the continuity of my "
              "own 100,000 word story.", "every scene, every character"),
    ("sheet2", "I mean, hell, even George R.R. Martin has a guy who helps him keep track of the lore of his series, "
               "because how could one person hold all of that inside of their head? And if you can, props. Teach "
               "me how, because I can't. So I had AI make me a spreadsheet and used that to track the changes that "
               "I was making to the book as I was dictating it. And you know what? It did a pretty good job. It "
               "was pretty cool, actually.", "who knows what, when"),
    ("card", "I have a degree in journalism. I've written a lot of stuff in my life, the old-fashioned way, pen and "
             "paper, in a dive bar, drunk as piss, the correct way, the right way to do it, the accurate, honest "
             "way.", "Pen. Paper. Dive bar."),
    ("clip", "But this, you know, this was, I gotta admit, this was kind of cool. I even simulated some of the "
             "scenes in text, and could probably do it with this framework, actually, now that I think about that. "
             "I should probably do that.", "simulate the scenes?"),
    ("folders", "But anyway, each of the characters got their own folder, which was filled with backstory. Their "
                "motives, their goals, their desires, their hopes and dreams, the essence of their soul.",
     "every character got a folder"),
    ("collider", "And then I smashed them together like particles in a Claude Code particle accelerator. That was "
                 "really interesting, because it kind of felt like I was playing a video game.",
     "a Claude Code particle accelerator"),
    ("cut", "At some points, I was a little bit confused and overwhelmed by what I was witnessing, and I had to "
            "stop, but it was very beneficial. It helped me flesh out some bad ideas and cut them before they "
            "became a problem for me later on.", "bad ideas, cut early"),
    ("card", "All in all, I would say it was an incredibly useful but also harrowing process, because like the "
             "artists and everyone else, I have now experienced firsthand how completely and utterly replaceable "
             "I feel.", "Useful. Harrowing."),
    ("card", "I feel like it's a short hop, skip, and a jump until we get AI doing all of the things and having its "
             "own taste, smart enough to have its own taste. How about that? AI being smart enough to have its own "
             "taste.", "AI with its own taste."),
    ("foil", "But for now, I'm still the one in charge of what I like and what I don't like. There's no microwaves "
             "in my brain. None that I know of, anyway.", "no microwaves in my brain"),
    ("numbers", "Three years worth of work, over 10 million words dictated and whittled down, hundreds of millions "
                "of processing tokens to ensure that if I said in one place that someone said something and then "
                "said in another place that they said something different, that I could correct those things and "
                "keep it all coherent, but then also just exploring and experimenting with what the thing could do "
                "with those spreadsheets and with the tools that I developed and designed.", ""),
    ("book", "Ta-da! My book, Surviving the Singularity, is available now.", ""),
    ("card", "Anyway, again, anyway will be a recurring theme in my videos, I'm sure.", "ANYWAY."),
    ("clip", "I'm gonna play this thing out and see what type of research I can get up to with these tools. So if "
             "you're interested in that, please, you know, if you're interested in that, you know what to do.", ""),
    ("card", "I appreciate you being here, and see you in the next one.", "See you in the next one."),
]


def seconds(text: str) -> float:
    return max(2.5, len(text.split()) / WPM * 60)


def dark(world: Image.Image, k: float = 0.28) -> Image.Image:
    return world.point(lambda v: v * k).convert("RGBA")


def up(canvas: Image.Image) -> Image.Image:
    return canvas.resize((W, H), Image.NEAREST)


def bottom(img: Image.Image, text: str) -> Image.Image:
    if text:
        d = ImageDraw.Draw(img)
        d.rectangle([0, H - 96, W, H], fill=INK)
        lab.outlined(d, (W / 2, H - 48), text, lab.font(50), fill=YELLOW, anchor="mm")
    return img


def scaled(spr: Image.Image, k: float) -> Image.Image:
    return spr.resize((max(1, int(spr.width * k)), max(1, int(spr.height * k))), Image.NEAREST)


def paste_feet(canvas, spr, x, y):
    fx, fy = lab.feet(spr)
    canvas.paste(spr, (int(x - fx), int(y - fy)), spr)


class Film:
    def __init__(self, path: Path):
        self.n = 0
        self.ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
             "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)

    def put(self, img: Image.Image):
        self.ff.stdin.write(img.convert("RGB").tobytes())
        self.n += 1

    def close(self):
        self.ff.stdin.close()
        if self.ff.wait() != 0:
            raise SystemExit("ffmpeg failed")


def clip_frames(start: float, count: int):
    """Frames from the isometric episode's town footage."""
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{start:.2f}", "-i", str(ISO_VIDEO),
                          "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         stdout=subprocess.PIPE)
    for _ in range(count):
        raw = p.stdout.read(W * H * 3)
        if len(raw) < W * H * 3:
            break
        yield Image.frombytes("RGB", (W, H), raw)
    p.stdout.close()
    p.wait()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    run = lab.run_harness(7, 8, 240)
    cast = run["cast"]
    for c in cast:
        lab.make_sprites(c)                       # sets each NPC's colours from its genome
    world, _ = lab.make_world()
    pls = lab.pixellab_cast(cast)                 # cached by the isometric run: spends nothing
    if pls["log"]["new"]:
        print("note: Pixel Lab drew", pls["log"]["new"], "NPCs that were not cached")
    spr = pls["sprites"]
    hero = next(c for c in cast if c["name"] == "Kit")
    kit = spr[hero["id"]]
    iso_len = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "csv=p=0", str(ISO_VIDEO)], capture_output=True, text=True).stdout)
    # the town part of the isometric episode sits between its intro and its end cards
    clip_at = [iso_len * 0.45, iso_len * 0.62, iso_len * 0.75]
    real = {
        "py_files": int(subprocess.run(["git", "-C", str(REPO), "ls-files", "*.py"], capture_output=True,
                                       text=True).stdout.count("\n")),
        "baseline": json.loads((REPO / "self_improvement_baseline.json").read_text()),
        "improved": json.loads((REPO / "self_improvement_improved.json").read_text()),
    }
    film = Film(OUT / "video.mp4")
    cues, clip_no, rng = [], 0, random.Random(7)
    cover = None

    for kind, said, shown in BEATS:
        n = int(seconds(said) * FPS)
        cues.append((film.n / FPS, kind, said))

        if kind == "title":
            for i in range(n):
                c = dark(world, 0.22)
                d = ImageDraw.Draw(c, "RGBA")
                for r in range(6):
                    rad = ((i * 1.6 + r * 34) % 210)
                    a = int(255 * (1 - rad / 210))
                    d.ellipse([LW / 2 - rad, LH / 2 - rad * 0.5, LW / 2 + rad, LH / 2 + rad * 0.5],
                              outline=(110, 200, 230, a), width=2)
                img = up(c)
                d = ImageDraw.Draw(img)
                lab.outlined(d, (W / 2, H / 2 - 40), "WAFT", lab.font(190), anchor="mm")
                lab.outlined(d, (W / 2, H / 2 + 90), "Wave Agent Framework and Tools", lab.font(44),
                             fill=YELLOW, anchor="mm")
                if i == n // 2:
                    cover = img.copy()
                film.put(img)

        elif kind == "ripple":
            names = sorted({p.split("/")[0] for p in subprocess.run(
                ["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True).stdout.split("\n")
                if "/" in p and not p.startswith(".")})
            names = [x for x in names if len(x) < 22][:24]
            spots = [(70 + (k % 4) * 150, 40 + (k // 4) * 48) for k in range(len(names))]
            for i in range(n):
                c = dark(world, 0.22)
                d = ImageDraw.Draw(c, "RGBA")
                rad = i / n * 520
                for w_ in range(3):
                    rr = rad - w_ * 40
                    if rr > 0:
                        d.ellipse([20 - rr, LH / 2 - rr, 20 + rr, LH / 2 + rr], outline=(110, 200, 230), width=2)
                img = up(c)
                d = ImageDraw.Draw(img)
                for (x, y), name in zip(spots, names):
                    dist = math.hypot(x - 20, y - LH / 2)
                    lit = rad > dist
                    lab.outlined(d, (x * 2, y * 2 + 10), name + "/", lab.font(24),
                                 fill=(150, 235, 255) if lit else (90, 90, 100), anchor="la")
                film.put(bottom(img, shown))

        elif kind == "egg":
            shell = (240, 232, 210)
            for i in range(n):
                t = i / n
                c = dark(world, 0.3)
                d = ImageDraw.Draw(c, "RGBA")
                d.rectangle([0, 270, LW, LH], fill=(40, 52, 40))
                cx, cy = LW // 2, 270
                box = [cx - 26, cy - 68, cx + 26, cy]
                if t < 0.55:
                    wob = int(math.sin(i * 1.3) * (1 + 4 * t)) if t > 0.15 else 0
                    d.ellipse([box[0] + wob, box[1], box[2] + wob, box[3]], fill=shell, outline=INK, width=2)
                    for sx, sy in ((-10, -46), (8, -30), (-4, -18), (12, -54), (-14, -26)):
                        d.rectangle([cx + sx + wob, cy + sy, cx + sx + wob + 2, cy + sy + 2], fill=(150, 120, 90))
                    if t > 0.3:
                        cracks = int((t - 0.3) / 0.25 * 7)
                        pts = [(cx - 24 + k * 7 + wob, cy - 36 + (5 if k % 2 else -5)) for k in range(cracks + 1)]
                        if len(pts) > 1:
                            d.line(pts, fill=INK, width=2)
                else:
                    p = (t - 0.55) / 0.45
                    lift = p * 420
                    d.chord([box[0], box[1] - lift, box[2], box[3] - lift], 180, 360, fill=shell, outline=INK, width=2)
                    paste_feet(c, scaled(kit["rot"]["south"], 1.6 * max(0.05, lab.back_out(min(1, p * 2.5)))),
                               cx, cy - 12)
                    d.chord(box, 0, 180, fill=shell, outline=INK, width=2)
                img = up(c)
                if t > 0.7:
                    lab.outlined(ImageDraw.Draw(img), (W / 2, 120), "LEVEL 1 NPC", lab.font(60), fill=YELLOW,
                                 anchor="mm")
                film.put(bottom(img, shown))

        elif kind == "climb":
            gates = ["SYNTAX TEAR", "LOGIC FRACTURE", "SAFETY VOID", "HALLUCINATION"]
            steps = [(90 + k * 120, 300 - k * 52) for k in range(5)]
            for i in range(n):
                t = i / n
                c = dark(world, 0.3)
                d = ImageDraw.Draw(c, "RGBA")
                for k, (x, y) in enumerate(steps):
                    d.rectangle([x - 40, y, x + 40, y + 10], fill=(70, 80, 95), outline=INK)
                seg = min(4.0, t / 0.8 * 4)
                k = int(seg)
                f = seg - k
                if k < 4:
                    (x0, y0), (x1, y1) = steps[k], steps[k + 1]
                    x = x0 + (x1 - x0) * f
                    y = y0 + (y1 - y0) * f - math.sin(f * math.pi) * 30
                    frames = kit["walk"]["east"]
                    s = frames[(i // 3) % len(frames)]
                else:
                    x, y = steps[4]
                    s = kit["rot"]["south"]
                if k >= 4:
                    glow = 18 + 4 * math.sin(i * 0.4)
                    d.ellipse([x - glow, y - 50 - glow, x + glow, y - 50 + glow], fill=(255, 214, 110, 90))
                paste_feet(c, scaled(s, 1.3), x, y)
                img = up(c)
                d = ImageDraw.Draw(img)
                for g, name in enumerate(gates):
                    gx, gy = steps[g + 1]
                    passed = seg >= g + 1
                    lab.outlined(d, (gx * 2, (gy + 16) * 2), name, lab.font(24),
                                 fill=(140, 230, 140) if passed else (230, 120, 110), anchor="ma")
                level = "AI DEMIGOD" if k >= 4 else f"LEVEL {k + 1}"
                lab.outlined(d, (W / 2, 70), level, lab.font(70), fill=YELLOW, anchor="mm")
                lab.outlined(d, (W - 24, H - 130), "the checks are WAFT's own (Scint Gym)", lab.font(24),
                             fill=(200, 200, 210), anchor="ra")
                film.put(bottom(img, "tasks, checks, and balances"))

        elif kind == "laptop":
            puffs = [(rng.uniform(-20, 20), rng.uniform(0, 1)) for _ in range(14)]
            for i in range(n):
                c = dark(world, 0.3)
                d = ImageDraw.Draw(c, "RGBA")
                cx, cy = LW // 2, 250
                d.polygon([(cx - 110, cy), (cx + 110, cy), (cx + 130, cy + 22), (cx - 130, cy + 22)],
                          fill=(170, 172, 178), outline=INK)
                d.rectangle([cx - 100, cy - 130, cx + 100, cy], fill=(60, 62, 68), outline=INK, width=2)
                d.rectangle([cx - 92, cy - 122, cx + 92, cy - 8], fill=(18, 22, 30))
                for k, (dx, ph) in enumerate(puffs):
                    p = ((i / FPS) * 0.35 + ph) % 1
                    r = 6 + p * 16
                    x, y = cx + 80 + dx + p * 30, cy - 10 - p * 170
                    d.ellipse([x - r, y - r, x + r, y + r], fill=(150, 150, 155, int(160 * (1 - p))))
                img = up(c)
                d = ImageDraw.Draw(img)
                d.text((W / 2 - 170, 2 * (cy - 112)), "$ python WAFT-Llama-CPP-Test.py", font=lab.font(18),
                       fill=(140, 230, 140))
                dots = "." * (1 + (i // 8) % 3)
                d.text((W / 2 - 170, 2 * (cy - 112) + 30), f"thinking{dots}", font=lab.font(18), fill=(140, 230, 140))
                film.put(bottom(img, shown))

        elif kind == "results":
            b = sum(x["passed"] for x in real["baseline"])
            a = sum(x["passed"] for x in real["improved"])
            qb = sorted({x["quality"] for x in real["baseline"]})
            qa = sorted({x["quality"] for x in real["improved"]})
            img = up(dark(world, 0.22))
            d = ImageDraw.Draw(img)
            lab.outlined(d, (W / 2, 140), f"Tests passed: {b} of 4  >  {a} of 4", lab.font(58), anchor="mm")
            lab.outlined(d, (W / 2, 260), f"Quality: {', '.join(map(str, qb))}  >  {', '.join(map(str, qa))}",
                         lab.font(58), fill=(230, 120, 110), anchor="mm")
            lab.outlined(d, (W / 2, 380), "self_improvement_baseline.json vs improved.json, in the WAFT repo",
                         lab.font(26), fill=(200, 200, 210), anchor="mm")
            [film.put(img) for _ in range(max(n, int(3.5 * FPS)))]

        elif kind == "repo":
            img = up(dark(world, 0.22))
            d = ImageDraw.Draw(img)
            lab.outlined(d, (W / 2, H / 2 - 30), f"{real['py_files']:,} Python files", lab.font(96), anchor="mm")
            lab.outlined(d, (W / 2, H / 2 + 70), "counted in the WAFT repo, 2026-11-28", lab.font(30),
                         fill=YELLOW, anchor="mm")
            [film.put(img) for _ in range(n)]

        elif kind == "clip":
            got = 0
            for frame in clip_frames(clip_at[clip_no % 3], n):
                film.put(bottom(frame, shown) if shown else frame)
                got += 1
            for _ in range(n - got):
                film.put(up(dark(world)))
            clip_no += 1

        elif kind == "card":
            img = lab.card(world, shown)
            [film.put(img) for _ in range(n)]

        elif kind in ("sheet", "sheet2"):
            rows, cols = 14, len(cast)
            marks = [[rng.random() < 0.35 for _ in range(cols)] for _ in range(80)]
            for i in range(n):
                c = dark(world, 0.25)
                d = ImageDraw.Draw(c, "RGBA")
                x0, y0, cw, ch = 130, 60, 52, 20
                for k, member in enumerate(cast):
                    s = scaled(spr[member["id"]]["rot"]["south"], 0.5)
                    paste_feet(c, s, x0 + k * cw + cw // 2, y0 - 2)
                scroll = (i / FPS) * (1.2 if kind == "sheet" else 2.2)
                for r in range(rows):
                    row = int(scroll) + r
                    y = y0 + r * ch - (scroll % 1) * ch
                    if y < y0:
                        continue
                    d.rectangle([x0 - 80, y, x0 + cols * cw, y + ch], outline=(60, 64, 76))
                    d.text((x0 - 74, y + 4), f"scene {row + 1}", fill=(170, 170, 180))
                    for k in range(cols):
                        if marks[row % 80][k]:
                            col = cast[k]["colors"]["shirt"]
                            hot = kind == "sheet2" and (row * 7 + k * 3 + i // 12) % 23 == 0
                            d.rectangle([x0 + k * cw + 6, y + 4, x0 + (k + 1) * cw - 6, y + ch - 4],
                                        fill=(255, 214, 110) if hot else col)
                film.put(bottom(up(c), shown))

        elif kind == "folders":
            for i in range(n):
                c = dark(world, 0.25)
                d = ImageDraw.Draw(c, "RGBA")
                for k, member in enumerate(cast):
                    appear = lab.back_out(min(1, max(0, (i / n * 1.6 - k * 0.1) * 3)))
                    if appear <= 0:
                        continue
                    x, y = 80 + (k % 4) * 160, 120 + (k // 4) * 150
                    fw, fh = int(90 * appear), int(64 * appear)
                    d.rectangle([x - fw // 2, y - fh // 2 - 8, x - fw // 2 + fw // 3, y - fh // 2], fill=(214, 170, 80))
                    d.rectangle([x - fw // 2, y - fh // 2, x + fw // 2, y + fh // 2], fill=(236, 196, 100), outline=INK)
                    if appear > 0.5:
                        paste_feet(c, scaled(spr[member["id"]]["rot"]["south"], 0.75 * appear), x, y + fh // 2 - 4)
                img = up(c)
                d = ImageDraw.Draw(img)
                for k, member in enumerate(cast):
                    x, y = 80 + (k % 4) * 160, 120 + (k // 4) * 150
                    if i / n * 1.6 - k * 0.1 > 0.3:
                        lab.outlined(d, (x * 2, (y + 42) * 2), member["name"], lab.font(26), anchor="ma")
                film.put(bottom(img, shown))

        elif kind in ("collider", "cut"):
            cx, cy, R = LW // 2, LH // 2 - 10, 120
            sparks = []
            for i in range(n):
                c = dark(world, 0.22)
                d = ImageDraw.Draw(c, "RGBA")
                d.ellipse([cx - R, cy - R * 0.55, cx + R, cy + R * 0.55], outline=(80, 110, 150), width=3)
                tt = i / FPS
                for k, member in enumerate(cast):
                    direction = 1 if k % 2 else -1
                    ang = direction * tt * (2.2 + k * 0.1) + k * math.pi / 4
                    x, y = cx + math.cos(ang) * R, cy + math.sin(ang) * R * 0.55
                    gone = kind == "cut" and k in (2, 5) and tt > 1.5 + k * 0.3
                    if gone:
                        fall = (tt - 1.5 - k * 0.3) * 160
                        y += fall
                        d.line([x - 10, y - 10, x + 10, y + 10], fill=(230, 80, 70), width=3)
                        d.line([x - 10, y + 10, x + 10, y - 10], fill=(230, 80, 70), width=3)
                    paste_feet(c, scaled(spr[member["id"]]["rot"]["south"], 0.6), x, y + 12)
                if i % 9 == 0:
                    for _ in range(14):
                        a = rng.uniform(0, 2 * math.pi)
                        sparks.append([cx + R, cy, math.cos(a) * rng.uniform(1, 4), math.sin(a) * rng.uniform(1, 4), 18])
                for s in sparks:
                    s[0] += s[2]; s[1] += s[3]; s[4] -= 1
                    if s[4] > 0:
                        d.rectangle([s[0], s[1], s[0] + 1, s[1] + 1], fill=(255, 230, 150))
                sparks = [s for s in sparks if s[4] > 0]
                film.put(bottom(up(c), shown))

        elif kind == "foil":
            for i in range(n):
                t = i / n
                c = dark(world, 0.3)
                d = ImageDraw.Draw(c, "RGBA")
                d.rectangle([0, 270, LW, LH], fill=(40, 52, 40))
                s = scaled(kit["rot"]["south"], 2.0)
                cx, cy = LW // 2, 270
                paste_feet(c, s, cx, cy)
                box = s.getbbox()
                head = cy - (lab.feet(s)[1] - box[1])
                land = head + 6
                y = land - (1 - lab.back_out(min(1, max(0, (t - 0.15) / 0.35)))) * 220
                pts = [(cx - 20, y), (cx + 20, y), (cx + 4, y - 30), (cx - 2, y - 34)]
                d.polygon(pts, fill=(196, 200, 208), outline=INK)
                d.line([(cx - 8, y - 4), (cx + 2, y - 26)], fill=(245, 248, 255), width=2)
                film.put(bottom(up(c), shown))

        elif kind == "numbers":
            lines = [("3 YEARS", "of work"), ("10 MILLION+ WORDS", "dictated and whittled down"),
                     ("HUNDREDS OF MILLIONS", "of tokens, keeping it coherent")]
            for i in range(n):
                img = up(dark(world, 0.22))
                d = ImageDraw.Draw(img)
                for k, (big, small) in enumerate(lines):
                    if i >= k * n // 3:
                        y = 150 + k * 170
                        lab.outlined(d, (W / 2, y), big, lab.font(78), anchor="mm")
                        lab.outlined(d, (W / 2, y + 62), small, lab.font(30), fill=YELLOW, anchor="mm")
                film.put(img)

        elif kind == "book":
            for i in range(n):
                t = i / n
                c = dark(world, 0.25)
                d = ImageDraw.Draw(c, "RGBA")
                k = lab.back_out(min(1, t * 2.2))
                bw, bh = int(120 * k), int(170 * k)
                cx, cy = LW // 2 - 140, LH // 2 - 10
                if bw > 4:
                    d.rectangle([cx - bw // 2 + 6, cy - bh // 2 + 6, cx + bw // 2 + 6, cy + bh // 2 + 6], fill=INK)
                    d.rectangle([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2], fill=(46, 104, 84), outline=INK, width=2)
                    d.rectangle([cx - bw // 2, cy - bh // 2, cx - bw // 2 + 8, cy + bh // 2], fill=(34, 80, 64))
                img = up(c)
                d = ImageDraw.Draw(img)
                if k > 0.9:
                    for j, word in enumerate(["SURVIVING", "THE", "SINGULARITY"]):
                        lab.outlined(d, (2 * cx + 6, 2 * cy - 70 + j * 52), word, lab.font(30), anchor="mm")
                if t > 0.3:
                    lab.outlined(d, (W / 2 + 330, H / 2 - 60), "Surviving the", lab.font(58), anchor="mm")
                    lab.outlined(d, (W / 2 + 330, H / 2 + 10), "Singularity", lab.font(72), anchor="mm")
                    lab.outlined(d, (W / 2 + 330, H / 2 + 110), "survivingthesingularity.com", lab.font(34),
                                 fill=YELLOW, anchor="mm")
                film.put(img)

    film.close()
    if cover is not None:
        d = ImageDraw.Draw(cover)
        cover.save(OUT / "cover.png")
    with open(OUT / "cues.txt", "w") as f:
        for at, kind, said in cues:
            f.write(f"{int(at // 60)}:{at % 60:04.1f}  {said}\n")
    print(f"done: {OUT}/video.mp4  ({film.n / FPS:.1f} s)")


if __name__ == "__main__":
    main()
