#!/usr/bin/env python3
"""
WAFT short: the WAFT intro recut as a vertical YouTube Short, brain rot style.

    python npc_lab/waft_short.py

1080 x 1920, 30 fps, about 55 s. Top half: the WAFT intro's picture. Bottom half: the NPC town
walking, as "gameplay". Big captions in the middle, one beat at a time.

Sound, all of it made here:
  - voice: Kokoro v1.0 (Apache 2.0, runs on the CPU, no key), the same free voice the RDA pipeline uses.
    The lines are CT's own sentences from the WAFT intro script, cut down.
  - music: an original chiptune loop written in this file. It stops and starts on purpose.
  - effects: real recordings where an openly licensed one was found on Wikimedia Commons
    (npc_lab/sounds/, credits in sounds/CREDITS.json); the rest are synthesized here.

Needs: waft_intro.py and npc_lab.py --iso to have run (their videos are the picture), and
pip install kokoro-onnx (the model is fetched once into ~/.cache/rda/kokoro, as in the RDA pipeline).
Out: npc_lab/runs/waft_short/short.mp4 and cover.png.
"""
from __future__ import annotations

import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "runs" / "waft_short"
INTRO = HERE / "runs" / "waft_intro" / "video.mp4"
ISO = HERE / "runs" / "seed7" / "iso" / "video.mp4"
KOKORO = Path.home() / ".cache" / "rda" / "kokoro"
W, H, FPS, SR = 1080, 1920, 30, 48000
TOP_H, BAND_Y, BOT_Y = 860, 860, 1060
FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
YELLOW, WHITE, INK = (255, 221, 0), (255, 255, 255), (0, 0, 0)
VOICE, SPEED = "af_heart", 1.18
SOUNDS = HERE / "sounds"
# name: (file, start s, length s, peak)
REAL = {
    "explosion": ("Explosion_10.ogg", 0.0, 2.2, 0.9),
    "boom": ("Sonic-boom-massive-sound.ogg", 0.0, 1.3, 0.95),
    "chaching": ("Cash_register.ogg", 0.35, 1.4, 0.7),
    "buzzer": ("Buzzer.wav", 0.0, 1.2, 0.55),
    "airhorn": ("Sound_of_American_Train_Horn_Nathan_Airchime_K5LA.ogg", 0.0, 1.6, 0.8),
    "foghorn": ("Fog_signal_Bremerhaven.ogg", 0.0, 2.0, 0.9),
}

# One beat per line: (what the voice says, where the picture comes from in the WAFT intro
# (seconds, and how far right to look), effects at the start, effects at the end, music on/off,
# words to put in yellow). Picture "iso" is the NPC town; "book" and "black" are drawn here.
BEATS = [
    ("This is WAFT.",                                 (1.0, 150),   ["boom"], [],          "on",  {"WAFT"}),
    ("Wave Agent Framework and Tools.",               (3.0, 150),   ["whoosh"], [],        "on",  set()),
    ("A ripple of discovery through the repo.",       (7.0, 150),   ["whoosh"], [],        "on",  {"ripple"}),
    ("You hatch an agent from a tiny little egg.",    (12.2, 150),  ["crack"], ["pop"],    "on",  {"egg"}),
    ("It claws its way through tasks, checks and balances.", (19.0, 300), ["whoosh"], [], "on",  {"claws"}),
    ("From level one NPC, to AI demigod.",            (28.5, 300),  ["riser"], ["airhorn"], "on", {"demigod"}),
    ("I built it on my ancient MacBook,",             (36.0, 150),  ["whoosh"], [],        "on",  {"ancient"}),
    ("trying to make local AI improve itself.",       (42.0, 150),  [], [],                "on",  set()),
    ("I was unsuccessful.",                           (53.0, 150),  ["scratch"], ["bruh"], "off", {"unsuccessful"}),
    ("But the experiments built the harness.",        ("iso", 0),   ["boom"], [],          "on",  {"harness"}),
    ("I also wrote a novel.",                         (89.0, 150),  ["ding"], [],          "on",  {"novel"}),
    ("WAFT didn't write it. I did.",                  (100.5, 150), [], ["boom"],          "on",  {"did."}),
    ("Did I just press a button and say, AI, generate me a book?", (125.0, 150), ["whoosh"], [], "on", {"button"}),
    ("No. Absolutely not.",                           (126.5, 150), ["buzzer"], [],        "off", {"No."}),
    ("I tracked every scene and every character in a spreadsheet.", (133.0, 150), ["whoosh"], [], "on", {"spreadsheet."}),
    ("Then smashed them together in a Claude Code particle accelerator.", (237.0, 150), ["riser"], ["explosion"], "on",
     {"particle", "accelerator."}),
    ("There's no microwaves in my brain.",            (299.0, 150), ["glitch"], [],        "on",  {"microwaves"}),
    ("None that I know of, anyway.",                  (303.5, 150), [], ["crickets"],      "off", set()),
    ("Three years. Over ten million words.",          (322.0, 150), ["boom"], ["boom"],    "on",  {"years.", "million"}),
    ("My book, Surviving the Singularity, is available now.", ("book", 0), ["chaching"], [], "on",
     {"Surviving", "Singularity,"}),
    ("Anyway.",                                       ("black", 0), [], ["foghorn"],       "off", {"Anyway."}),
    ("See you in the next one.",                      ("iso", 12),  ["pop"], ["airhorn"],  "on",  set()),
]


# ---------------------------------------------------------------- sound

def t_(sec: float) -> np.ndarray:
    return np.arange(int(sec * SR)) / SR


def env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / decay)


def noise(sec: float, rng=np.random.default_rng(7)) -> np.ndarray:
    return rng.uniform(-1, 1, int(sec * SR))


def lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    a = math.exp(-2 * math.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):              # one-pole: fine for short clips
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def sweep_sine(f0: float, f1: float, sec: float, curve: float = 1.0) -> np.ndarray:
    t = t_(sec)
    f = f0 + (f1 - f0) * (t / sec) ** curve
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def saw(freq, sec: float) -> np.ndarray:
    ph = np.cumsum(np.broadcast_to(freq, int(sec * SR)) / SR)
    return 2 * (ph % 1) - 1


def norm(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = np.max(np.abs(x)) or 1
    return x / m * peak


def sfx_bank() -> dict[str, np.ndarray]:
    b = {}
    n = int(1.4 * SR)
    boom = sweep_sine(70, 32, 1.4, 0.4) * env(n, 0.003, 0.45)
    boom = np.tanh(boom * 3) + lowpass(noise(1.4), 300) * env(n, 0.002, 0.08) * 0.8
    b["boom"] = norm(boom)
    blasts = []
    for k in range(3):
        sec = 0.16 if k < 2 else 0.5
        vib = 1 + 0.01 * np.sin(2 * np.pi * 6 * t_(sec))
        tone = sum(saw(f * vib, sec) for f in (233, 236.5, 466, 349))
        e = np.minimum(1, t_(sec) / 0.01) * np.minimum(1, (sec - t_(sec)) / 0.03)
        blasts += [np.tanh(tone * e * 0.8), np.zeros(int(0.06 * SR))]
    b["airhorn"] = norm(np.concatenate(blasts), 0.75)
    sec = 0.55
    wob = 600 + 500 * np.sin(2 * np.pi * 9 * t_(sec) + 1.5)
    b["scratch"] = norm((saw(wob, sec) * 0.6 + noise(sec) * 0.5) * env(int(sec * SR), 0.005, 0.25), 0.7)
    sec = 0.45
    sh = np.sin(np.pi * t_(sec) / sec) ** 2
    b["whoosh"] = norm(lowpass(noise(sec), 2500) * sh, 0.45)
    b["pop"] = norm(sweep_sine(900, 180, 0.06) * env(int(0.06 * SR), 0.001, 0.02), 0.7)
    sec = 1.2
    b["ding"] = norm(sum(np.sin(2 * np.pi * f * t_(sec)) * a for f, a in ((1320, 1), (2970, 0.5), (4400, 0.25)))
                     * env(int(sec * SR), 0.002, 0.35), 0.55)
    sec = 0.7
    sq = np.sign(np.sin(2 * np.pi * 110 * t_(sec))) + np.sign(np.sin(2 * np.pi * 116 * t_(sec)))
    b["buzzer"] = norm(sq * np.minimum(1, (sec - t_(sec)) / 0.05), 0.5)
    clicks = np.zeros(int(0.5 * SR))
    for k, at in enumerate((0.0, 0.09, 0.15, 0.28, 0.33)):
        i = int(at * SR)
        c = noise(0.02) * env(int(0.02 * SR), 0.0005, 0.004)
        clicks[i:i + len(c)] += c * (0.6 + 0.1 * k)
    b["crack"] = norm(clicks, 0.7)
    sec = 2.0
    ex = lowpass(noise(sec), 900) * env(int(sec * SR), 0.004, 0.5) + sweep_sine(60, 28, sec, 0.5) * env(int(sec * SR), 0.003, 0.6)
    b["explosion"] = norm(np.tanh(ex * 2.5))
    sec = 0.9
    rise = sweep_sine(200, 1800, sec, 2) * 0.3 + lowpass(noise(sec), 3000) * 0.5
    b["riser"] = norm(rise * (t_(sec) / sec) ** 2, 0.5)
    sec = 0.5
    chunk = sweep_sine(1500, 300, 0.05)
    g = np.concatenate([chunk * (1 if k % 2 else 0.4) for k in range(10)])
    b["glitch"] = norm(np.sign(g) * 0.5 + g * 0.5, 0.35)
    sec = 2.2
    chirp = np.zeros(int(sec * SR))
    for at in (0.1, 0.7, 1.3, 1.9):
        for k in range(3):
            i = int((at + k * 0.05) * SR)
            c = np.sin(2 * np.pi * 4500 * t_(0.03)) * env(int(0.03 * SR), 0.002, 0.01)
            chirp[i:i + len(c)] += c
    b["crickets"] = norm(chirp, 0.3)
    sec = 1.1
    bell = sum(np.sin(2 * np.pi * f * t_(sec)) * a for f, a in ((2093, 1), (2637, 0.8), (3136, 0.6))) * env(int(sec * SR), 0.002, 0.3)
    drawer = np.zeros_like(bell)
    k = noise(0.12) * env(int(0.12 * SR), 0.001, 0.04)
    drawer[:len(k)] += k
    b["chaching"] = norm(np.concatenate([np.zeros(int(0.12 * SR)), bell])[:len(bell)] + drawer, 0.6)
    # real recordings, openly licensed, from Wikimedia Commons (credits in sounds/CREDITS.json);
    # each one replaces the code-made sound of the same name when its file is there
    for name, (f, start, sec, gain) in REAL.items():
        path = SOUNDS / f
        if path.exists():
            x = load_audio(path)[int(start * SR):int((start + sec) * SR)]
            fade = min(len(x), int(0.08 * SR))
            x[-fade:] *= np.linspace(1, 0, fade)
            b[name] = norm(x, gain) if name != "boom" else norm(norm(x, 0.7) + b["boom"][:len(x)] * 0.6
                                                                if len(b["boom"]) >= len(x) else x, gain)
    return b


def load_audio(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64).copy()


def music_loop(beats: int, bpm: float = 150) -> np.ndarray:
    """An original chiptune loop: kick, snare, hats, a square bass and an arpeggio, A minor."""
    spb = 60 / bpm
    total = np.zeros(int(beats * spb * SR) + SR)
    kick = sweep_sine(150, 45, 0.18, 0.5) * env(int(0.18 * SR), 0.001, 0.07)
    snare = noise(0.14) * env(int(0.14 * SR), 0.001, 0.05) * 0.5
    hat = noise(0.03) * env(int(0.03 * SR), 0.0005, 0.008) * 0.25
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (261.63, 329.63, 392.0), (196.0, 246.94, 293.66)]

    def put(x, at, gain=1.0):
        i = int(at * SR)
        total[i:i + len(x)] += x[:max(0, len(total) - i)] * gain

    for beat in range(beats):
        at = beat * spb
        put(kick, at, 0.9)
        if beat % 2 == 1:
            put(snare, at)
        put(hat, at + spb / 2)
        root, third, fifth = chords[(beat // 4) % 4]
        for k, f in enumerate((root / 2, root / 2, root, root / 2)):
            if k == (beat % 4):
                sq = np.sign(np.sin(2 * np.pi * f * t_(spb * 0.9))) * env(int(spb * 0.9 * SR), 0.002, 0.25)
                put(sq, at, 0.18)
        for k, f in enumerate((root * 2, third * 2, fifth * 2, third * 2)):
            note = np.sign(np.sin(2 * np.pi * f * t_(spb / 4))) * env(int(spb / 4 * SR), 0.001, 0.06)
            put(note, at + k * spb / 4, 0.07)
    return total


def speak(kokoro, text: str, voice: str = VOICE, speed: float = SPEED) -> np.ndarray:
    samples, rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    x = np.asarray(samples, dtype=np.float64)
    return np.interp(np.arange(int(len(x) * SR / rate)) * rate / SR, np.arange(len(x)), x)


def stutter(x: np.ndarray, sec: float = 0.11, times: int = 3) -> np.ndarray:
    head = x[:int(sec * SR)]
    return np.concatenate([head] * times + [x])


# ---------------------------------------------------------------- picture

def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def frames_from(video: Path, start: float, count: int, crop: str, size: tuple[int, int], loop: bool = False):
    cmd = ["ffmpeg", "-loglevel", "error"] + (["-stream_loop", "-1"] if loop else []) + [
        "-ss", f"{start:.3f}", "-i", str(video), "-frames:v", str(count),
        "-vf", f"fps={FPS},{crop},scale={size[0]}:{size[1]}:flags=neighbor",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    last = Image.new("RGB", size, (20, 20, 26))
    for _ in range(count):
        raw = p.stdout.read(size[0] * size[1] * 3)
        if len(raw) == size[0] * size[1] * 3:
            last = Image.frombytes("RGB", size, raw)
        yield last
    p.stdout.close()
    p.wait()


def caption_chunks(text: str, n_frames: int) -> list[tuple[int, str]]:
    words = text.split()
    chunks, cur = [], []
    for w_ in words:
        cur.append(w_)
        if len(cur) == 2 or w_.endswith((".", ",", "?")):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    weights = [len(c) + 3 for c in chunks]
    out, at = [], 0
    for c, wgt in zip(chunks, weights):
        out.append((at, c))
        at += int(n_frames * wgt / sum(weights))
    return out


def draw_caption(img: Image.Image, text: str, age: int, yellow: set[str]):
    d = ImageDraw.Draw(img)
    scale = 1.0 + 0.25 * max(0, 1 - age / 4)                 # pop in
    words = text.upper().split()
    size = 118
    while size > 60 and d.textlength(" ".join(words), font=font(size)) > W - 90:
        size -= 4                                          # shrink to fit the width
    f = font(int(size * scale))
    widths = [d.textlength(w_ + " ", font=f) for w_ in words]
    x = W / 2 - sum(widths) / 2
    y = BAND_Y + 100
    for w_, wd, orig in zip(words, widths, text.split()):
        col = YELLOW if orig in yellow or orig.strip(".,?") in yellow else WHITE
        d.text((x, y), w_, font=f, fill=col, anchor="lm", stroke_width=12, stroke_fill=INK)
        x += wd


def book_card(i: int) -> Image.Image:
    img = Image.new("RGB", (W, TOP_H), (24, 22, 30))
    d = ImageDraw.Draw(img)
    k = min(1.0, i / 8)
    bw, bh = int(380 * k), int(540 * k)
    cx, cy = W // 2, TOP_H // 2
    if bw > 10:
        d.rectangle([cx - bw // 2 + 14, cy - bh // 2 + 14, cx + bw // 2 + 14, cy + bh // 2 + 14], fill=INK)
        d.rectangle([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2], fill=(46, 104, 84), outline=INK, width=6)
    if k >= 1:
        for j, word in enumerate(["SURVIVING", "THE", "SINGULARITY"]):
            d.text((cx, cy - 90 + j * 80), word, font=font(58), fill=WHITE, anchor="mm", stroke_width=5, stroke_fill=INK)
        d.text((cx, TOP_H - 50), "survivingthesingularity.com", font=font(44), fill=YELLOW, anchor="mm",
               stroke_width=5, stroke_fill=INK)
    return img


def shaken(img: Image.Image, amount: float, zoom: float) -> Image.Image:
    if amount <= 0 and zoom <= 1.0:
        return img
    w, h = img.size
    zw, zh = int(w / zoom), int(h / zoom)
    dx = int(np.random.uniform(-amount, amount))
    dy = int(np.random.uniform(-amount, amount))
    x0 = max(0, min(w - zw, (w - zw) // 2 + dx))
    y0 = max(0, min(h - zh, (h - zh) // 2 + dy))
    return img.crop((x0, y0, x0 + zw, y0 + zh)).resize((w, h), Image.NEAREST)


# ---------------------------------------------------------------- main

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    from kokoro_onnx import Kokoro
    kokoro = Kokoro(str(KOKORO / "kokoro-v1.0.onnx"), str(KOKORO / "voices-v1.0.bin"))
    bank = sfx_bank()
    bank["bruh"] = norm(speak(kokoro, "bruh.", voice="am_michael", speed=0.75), 0.8)
    bank.setdefault("foghorn", bank["boom"])

    # lay out the timeline: each beat lasts as long as its line, plus a little air
    plan, at = [], 0.0
    for k, (line, src, fx_in, fx_out, music, yellow) in enumerate(BEATS):
        vo = speak(kokoro, line)
        if k == 0:
            vo = np.concatenate([speak(kokoro, "This is")[: int(0.45 * SR)],
                                 stutter(speak(kokoro, "WAFT."), 0.12, 3)])
        tail = 0.55 if fx_out else 0.18
        if line == "Anyway.":
            tail = 1.0
        dur = len(vo) / SR + tail
        plan.append(dict(line=line, src=src, fx_in=fx_in, fx_out=fx_out, music=music, yellow=yellow,
                         start=at, dur=dur, vo=vo))
        at += dur
    total = at + 0.4
    n_total = int(total * FPS)
    print(f"timeline {total:.1f} s, {len(plan)} beats")

    # ---- audio
    mix = np.zeros(int(total * SR) + SR)
    music = music_loop(int(total * 150 / 60) + 8)
    hits = []                                              # (time, strength) for the picture to shake on

    def put(x, sec, gain):
        i = int(sec * SR)
        mix[i:i + len(x)] += x[:max(0, len(mix) - i)] * gain

    mus = np.zeros_like(mix)
    for b in plan:
        i0, i1 = int(b["start"] * SR), int((b["start"] + b["dur"]) * SR)
        if b["music"] == "on":
            mus[i0:i1] = music[i0:i1]
        else:                                              # the music stops dead, with a tape-stop on the way out
            stop = min(i1 - i0, int(0.25 * SR))
            seg = music[i0:i0 + stop * 2:2][:stop] * np.linspace(1, 0, stop)
            mus[i0:i0 + len(seg)] = seg
    mix += mus * 0.32
    for b in plan:
        put(b["vo"], b["start"] + 0.06, 1.0)
        for s in b["fx_in"]:
            put(bank[s], b["start"], 0.55)
            hits.append((b["start"], 1.0 if s in ("boom", "explosion", "airhorn", "foghorn") else 0.4))
        for s in b["fx_out"]:
            when = b["start"] + len(b["vo"]) / SR + 0.05
            put(bank[s], when, 0.55)
            hits.append((when, 1.0 if s in ("boom", "explosion", "airhorn", "foghorn") else 0.4))
    mix = np.tanh(mix * 1.1) * 0.9
    wav = OUT / "mix.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix[:int(total * SR)], -1, 1) * 32767).astype("<i2").tobytes())

    # ---- picture
    raw = OUT / "picture.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                           "-crf", "21", str(raw)], stdin=subprocess.PIPE)
    # the isometric episode's town footage only (it starts after 26.8 s of intro and runs 30 s),
    # cut to its own file so the loop never reaches the episode's cards
    town = OUT / "town.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "27.0", "-t", "29.5", "-i", str(ISO),
                    "-an", "-c:v", "libx264", "-crf", "16", str(town)], check=True)
    town_start = 0.0
    bottom = frames_from(town, 0.0, n_total, "crop=700:560:290:120", (W, H - BOT_Y), loop=True)
    hit_frames = {}
    for t, s in hits:
        f0 = int(t * FPS)
        for k in range(8):
            hit_frames[f0 + k] = max(hit_frames.get(f0 + k, 0), s * (1 - k / 8))
    np.random.seed(7)
    cover = None
    for b in plan:
        n = int(round((b["start"] + b["dur"]) * FPS)) - int(round(b["start"] * FPS))
        f_start = int(round(b["start"] * FPS))
        src = b["src"]
        if src[0] == "iso":
            top = frames_from(town, src[1], n, "crop=820:656:230:40", (W, TOP_H), loop=True)
        elif src[0] in ("book", "black"):
            top = None
        else:
            top = frames_from(INTRO, src[0], n, f"crop=979:624:{src[1]}:0", (W, TOP_H))
        chunks = caption_chunks(b["line"], max(1, int(len(b["vo"]) / SR * FPS)))
        frozen = None
        for i in range(n):
            fi = f_start + i
            canvas = Image.new("RGB", (W, H), (12, 10, 16))
            if src[0] == "book":
                panel = book_card(i)
            elif src[0] == "black":
                panel = Image.new("RGB", (W, TOP_H), (0, 0, 0))
            else:
                panel = next(top)
            if b["line"] == "I was unsuccessful.":           # freeze and drain the colour on the scratch
                frozen = frozen or panel.convert("L").convert("RGB")
                panel = frozen
            hit = hit_frames.get(fi, 0)
            panel = shaken(panel, 26 * hit, 1 + 0.12 * hit + 0.015 * math.sin(fi / 9))
            canvas.paste(panel, (0, 0))
            if src[0] != "black":
                canvas.paste(next(bottom), (0, BOT_Y))
            else:
                next(bottom)
            ImageDraw.Draw(canvas).rectangle([0, BAND_Y, W, BOT_Y], fill=(12, 10, 16))
            if hit > 0.6:                                  # a white flash on the big hits
                canvas = Image.blend(canvas, Image.new("RGB", (W, H), WHITE), 0.35 * hit)
            current = [c for c in chunks if c[0] <= i]
            if current and i < len(b["vo"]) / SR * FPS + 8:
                start_f, text = current[-1]
                draw_caption(canvas, text, i - start_f, b["yellow"])
            if src[0] == "black":
                d = ImageDraw.Draw(canvas)
                d.text((W / 2, TOP_H / 2), "ANYWAY.", font=font(170), fill=WHITE, anchor="mm",
                       stroke_width=14, stroke_fill=INK)
            ff.stdin.write(canvas.tobytes())
            if b["line"].startswith("From level one") and i == n - 10:
                cover = canvas.copy()
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")

    short = OUT / "short.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-i", str(wav),
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-shortest", "-movflags", "+faststart", str(short)], check=True)
    raw.unlink()
    wav.unlink()
    town.unlink()
    if cover is not None:
        cover.save(OUT / "cover.png")
    print(f"done: {short}")


if __name__ == "__main__":
    main()
