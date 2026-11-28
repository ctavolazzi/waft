#!/usr/bin/env python3
"""
NPC Lab: one file that makes WAFT run a town of NPCs, then turns what the
harness actually did into a PDF you can read and a video you can watch.

    python npc_lab/npc_lab.py --seed 7 --npcs 8 --ticks 240
    python npc_lab/npc_lab.py --seed 7 --iso      # the same run, isometric, Pixel Lab sprites

Pixel Lab: set PIXELLAB_API_KEY. NPCs and tiles are cached in npc_lab/pixellab/, so they are
paid for once.

Out, in npc_lab/runs/seed<seed>/:
    run.json     every position, conversation and finding, as recorded
    report.pdf   the write-up
    video.mp4    1280x720, 24 fps, no sound
    cover.png    a still for the thumbnail

Needs: ffmpeg, and pip install pillow weasyprint markdown httpx pydantic (plus
whatever else `import waft` asks for on your machine).

Rules this file keeps:
  - The simulation is WAFT's own (waft.ai_town). Nothing here decides what an NPC does.
  - Every line on screen and in the PDF is computed from the recording.
  - Sprites are drawn in code from each NPC's genome. make_sprites() is the one
    place to swap in another sprite maker (Pixel Lab, for one) later.
  - The world is a real photo, pixelated. Credits are in backdrops/CREDITS.json.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import colorsys
import hashlib
import io
import json
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import os
import math
import zipfile
import warnings
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "src"))
warnings.filterwarnings("ignore")

W, H = 1280, 720          # video size
LW, LH = 640, 360         # the pixel-art canvas, shown at 2x
FPS = 24
FRAMES_PER_TICK = 4
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
NAMES = ["Ada", "Bram", "Cleo", "Dov", "Esme", "Finn", "Greta", "Hugo",
         "Ines", "Jory", "Kit", "Lark", "Moss", "Nell", "Odo", "Pia"]


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


# ---------------------------------------------------------------- 1. the harness

BLOCK_R, BLOCK_PUSH, BLOCK_FRICTION = 4.0, 4.8, 0.85
STACK_R, STACK_SPEED = 3.0, 1.5        # a box sliding into a resting box this close and this fast lands on it


def run_harness(seed: int, n: int, ticks: int, block: bool = False, boxes: int = 0) -> dict:
    """Run WAFT's town and record what it does. No behaviour is added here, with one switch:
    block=True puts a block in the town. The block obeys simple physics (an NPC that steps into it
    kicks it the way it was stepping; it slides, slows and bounces off the edges). WAFT still decides
    every action; the only change is that "explore", which WAFT's NPCs choose on their own, now heads
    for the block instead of a random spot.

    boxes=2 (or more): the same, with several boxes and one more rule. A box sliding faster than
    STACK_SPEED into a resting box with nothing on it lands on top (a stack). Kicking a stack knocks the
    top box off. Explore heads for the nearest box."""
    from waft.ai_town import TownAgent, TownWorld
    from waft.core.agent.state import AgentConfig

    random.seed(seed)
    names = random.sample(NAMES, n)
    work = Path(tempfile.mkdtemp(prefix="npc_lab_"))

    def config(name: str, agent_id: str | None = None) -> AgentConfig:
        kw = dict(role="townsperson", goal="live in the town", backstory=f"{name} lives here.")
        if agent_id:
            kw["agent_id"] = agent_id
        return AgentConfig(**kw)

    # Probe: make the NPCs the way WAFT's own README shows (no ids given).
    probe = TownWorld("probe")
    probe_ids = []
    for name in names:
        agent = TownAgent(config(name), work, name)
        probe_ids.append(agent.state.agent_id)
        probe.add_agent(agent)
    step = asyncio.run(agent.step({"nearby_agents": [], "conversation": None, "tick": 0}))
    probe_result = {"asked": n, "got": len(probe.agents), "ids": probe_ids,
                    "unique_ids": len(set(probe_ids)),
                    "step_keys": sorted(step.keys()), "step_has_action": "action" in step,
                    "step_act_action": (step.get("act") or {}).get("action")}

    # The run: same harness, but each NPC is handed its own id.
    random.seed(seed)
    random.sample(NAMES, n)
    world = TownWorld(f"seed{seed}")
    cast = []
    for i, name in enumerate(names):
        agent = TownAgent(config(name, f"npc_{i:02d}_{name.lower()}"), work, name)
        world.add_agent(agent)
        genome = hashlib.sha256(json.dumps(
            {"name": name, "personality": agent.personality}, sort_keys=True).encode()).hexdigest()
        cast.append({"id": agent.state.agent_id, "name": name, "genome": genome,
                     "personality": {k: round(v, 3) for k, v in agent.personality.items()}})

    manager = world.conversation_manager
    name_of = {c["id"]: c["name"] for c in cast}
    ball = {"x": 50.0, "y": 50.0, "vx": 0.0, "vy": 0.0}
    kicks = []
    if block:
        import types
        rng = random.Random(seed)
        for agent in world.agents.values():
            plain = agent.act

            async def act(self, decision, _plain=plain):
                if decision.get("action") != "explore":
                    return await _plain(decision)
                tx, ty = ball["x"] + rng.uniform(-3, 3), ball["y"] + rng.uniform(-3, 3)
                self.position["x"] += (tx - self.position["x"]) * 0.3     # WAFT's own explore step size
                self.position["y"] += (ty - self.position["y"]) * 0.3
                return {"action": "explore", "target": {"x": tx, "y": ty}, "new_position": self.position}
            agent.act = types.MethodType(act, agent)
    rng_b = random.Random(seed * 31 + 1)
    crates = [{"x": rng_b.uniform(30, 70), "y": rng_b.uniform(30, 70), "vx": 0.0, "vy": 0.0, "on": None}
              for _ in range(boxes)]
    events = []
    if boxes:
        import types
        rng = random.Random(seed)
        for agent in world.agents.values():
            plain = agent.act

            async def act(self, decision, _plain=plain):
                if decision.get("action") != "explore":
                    return await _plain(decision)
                ground = [b for b in crates if b["on"] is None]
                near = min(ground, key=lambda b: math.hypot(b["x"] - self.position["x"], b["y"] - self.position["y"]))
                tx, ty = near["x"] + rng.uniform(-3, 3), near["y"] + rng.uniform(-3, 3)
                self.position["x"] += (tx - self.position["x"]) * 0.3     # WAFT's own explore step size
                self.position["y"] += (ty - self.position["y"]) * 0.3
                return {"action": "explore", "target": {"x": tx, "y": ty}, "new_position": self.position}
            agent.act = types.MethodType(act, agent)
    frames, conversations, seen = [], [], {}

    def crate_physics(tick: int, before: dict):
        top_of = {id(b["on"]): b for b in crates if b["on"] is not None}
        for c in cast:
            ax, ay = before[c["id"]]
            pos = world.agents[c["id"]].position
            dx, dy = pos["x"] - ax, pos["y"] - ay
            step = math.hypot(dx, dy)
            if step <= 0.01:
                continue
            for b in crates:
                if b["on"] is not None or math.hypot(pos["x"] - b["x"], pos["y"] - b["y"]) >= BLOCK_R:
                    continue
                top = top_of.get(id(b))
                if top is not None:                      # kicking a stack knocks the top box off
                    top["on"] = None
                    top["x"], top["y"] = b["x"] + dx / step * 5, b["y"] + dy / step * 5
                    top["vx"], top["vy"] = dx / step * BLOCK_PUSH * 0.6, dy / step * BLOCK_PUSH * 0.6
                    top_of.pop(id(b))
                    events.append({"tick": tick, "what": "knocked", "who": c["name"]})
                b["vx"], b["vy"] = dx / step * BLOCK_PUSH, dy / step * BLOCK_PUSH
                b["last"] = c["name"]
                kicks.append({"tick": tick, "who": c["name"]})
        for b in crates:
            if b["on"] is not None:
                b["x"], b["y"] = b["on"]["x"], b["on"]["y"]
                continue
            b["x"] += b["vx"]
            b["y"] += b["vy"]
            speed = math.hypot(b["vx"], b["vy"])
            for other in crates:
                if other is b or other["on"] is not None or id(other) in top_of:
                    continue
                if math.hypot(b["x"] - other["x"], b["y"] - other["y"]) < STACK_R and \
                        math.hypot(other["vx"], other["vy"]) < 0.3:
                    if speed >= STACK_SPEED and id(b) not in top_of:
                        b["on"], b["vx"], b["vy"] = other, 0.0, 0.0
                        b["x"], b["y"] = other["x"], other["y"]
                        top_of[id(other)] = b
                        events.append({"tick": tick, "what": "stacked", "speed": round(speed, 2), "who": b.get("last")})
                    else:                                # too slow: it just bumps and stops
                        b["vx"] = b["vy"] = 0.0
                    break
            b["vx"] *= BLOCK_FRICTION
            b["vy"] *= BLOCK_FRICTION
            for k, v in (("x", "vx"), ("y", "vy")):
                if not 0 <= b[k] <= 100:
                    b[v] = -b[v]
                    b[k] = min(100.0, max(0.0, b[k]))

    def snapshot() -> dict:
        snap = {c["id"]: [round(world.agents[c["id"]].position["x"], 2),
                          round(world.agents[c["id"]].position["y"], 2),
                          manager.active_conversations.get(c["id"])] for c in cast}
        if block:
            snap["_block"] = [round(ball["x"], 2), round(ball["y"], 2)]
        if boxes:
            snap["_boxes"] = [[round(b["x"], 2), round(b["y"], 2), 0 if b["on"] is None else 1] for b in crates]
        return snap

    def physics(tick: int, before: dict):
        for c in cast:
            ax, ay = before[c["id"]]
            pos = world.agents[c["id"]].position
            dx, dy = pos["x"] - ax, pos["y"] - ay
            step = math.hypot(dx, dy)
            if step > 0.01 and math.hypot(pos["x"] - ball["x"], pos["y"] - ball["y"]) < BLOCK_R:
                ball["vx"], ball["vy"] = dx / step * BLOCK_PUSH, dy / step * BLOCK_PUSH
                kicks.append({"tick": tick, "who": c["name"]})
        ball["x"] += ball["vx"]
        ball["y"] += ball["vy"]
        ball["vx"] *= BLOCK_FRICTION
        ball["vy"] *= BLOCK_FRICTION
        for k, v in (("x", "vx"), ("y", "vy")):
            if not 0 <= ball[k] <= 100:
                ball[v] = -ball[v]
                ball[k] = min(100.0, max(0.0, ball[k]))

    async def go():
        frames.append(snapshot())
        for tick in range(1, ticks + 1):
            before = {c["id"]: (world.agents[c["id"]].position["x"], world.agents[c["id"]].position["y"])
                      for c in cast}
            await world.tick()
            if block:
                physics(tick, before)
            if boxes:
                crate_physics(tick, before)
            for cid, conv in manager.conversations.items():
                if cid not in seen:
                    seen[cid] = {"id": cid, "start": tick, "end": None,
                                 "who": [name_of[p] for p in conv.participants],
                                 "lines": [[m.agent_name, m.content] for m in conv.messages]}
                    conversations.append(seen[cid])
                elif seen[cid]["end"] is None and not conv.is_active():
                    seen[cid]["end"] = tick
                    seen[cid]["lines"] = [[m.agent_name, m.content] for m in conv.messages]
            frames.append(snapshot())

    asyncio.run(go())
    for c in cast:
        agent = world.agents[c["id"]]
        c["memories"] = len(agent.memories)
        c["relationships"] = len(agent.relationships)
        c["tried_to_talk"] = sum(1 for j in agent.state.journal if j.get("type") == "Reflection"
                                 and j.get("content", {}).get("action") == "seek_conversation")
    return {"seed": seed, "ticks": ticks, "probe": probe_result, "cast": cast, "kicks": kicks, "block": block, "boxes": boxes, "events": events,
            "frames": frames, "conversations": conversations,
            "waft_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                          capture_output=True, text=True).stdout.strip()}


def probe_waft_pdf() -> dict:
    """Ask WAFT's own PDF builder for a one-line PDF and record what happens."""
    try:
        from waft.document_builder import DocumentBuilder
        out = Path(tempfile.mkdtemp(prefix="npc_lab_pdf_")) / "probe.pdf"
        DocumentBuilder.lab_notes(title="Probe", content="<p>probe</p>").save(out)
        return {"ok": out.exists(), "error": None}
    except Exception as exc:  # the point is to record it, whatever it is
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------- 2. findings

def measure(run: dict, pdf_probe: dict) -> dict:
    cast, frames, convs = run["cast"], run["frames"], run["conversations"]
    n, probe = len(cast), run["probe"]
    names = [c["name"] for c in cast]

    shapes = Counter()
    for conv in convs:
        for _, text in conv["lines"]:
            shapes[re.sub("|".join(map(re.escape, names)), "<name>", text)] += 1
    talked = Counter(name for conv in convs for name in conv["who"])
    pairs = Counter(" and ".join(sorted(conv["who"])) for conv in convs)
    lengths = [conv["end"] - conv["start"] for conv in convs if conv["end"]]

    walked, moved_talking = {}, 0.0
    for c in cast:
        total = 0.0
        for a, b in zip(frames, frames[1:]):
            step = ((b[c["id"]][0] - a[c["id"]][0]) ** 2 + (b[c["id"]][1] - a[c["id"]][1]) ** 2) ** 0.5
            total += step
            if a[c["id"]][2] and b[c["id"]][2]:
                moved_talking += step
        walked[c["name"]] = round(total, 1)

    m = {
        "asked": probe["asked"], "got": probe["got"], "unique_ids": probe["unique_ids"],
        "conversations": len(convs), "lines": sum(shapes.values()), "line_shapes": dict(shapes),
        "never_talked": [x for x in names if x not in talked],
        "top_pair": pairs.most_common(1)[0] if pairs else None,
        "mean_length_ticks": round(sum(lengths) / len(lengths), 1) if lengths else None,
        "longest_ticks": max(lengths) if lengths else None,
        "walked": walked, "moved_while_talking": round(moved_talking, 2),
        "relationships_recorded": sum(c["relationships"] for c in cast),
        "memories_recorded": sum(c["memories"] for c in cast),
        "tried_to_talk": sum(c["tried_to_talk"] for c in cast),
        "pdf_probe": pdf_probe,
    }

    lines = [f"I asked WAFT for {m['asked']} NPCs. It gave me {m['got']}."]
    if m["unique_ids"] < m["asked"]:
        lines.append(f"{m['asked']} NPCs, {m['unique_ids']} ID. Each new one replaced the last.")
    lines.append(f"With their own IDs: {m['conversations']} conversations in {run['ticks']} ticks.")
    if m["lines"]:
        lines.append(f"{m['lines']} lines spoken. {len(shapes)} different sentences.")
    if m["conversations"]:
        lines.append(f"Relationship scores written by the harness: {m['relationships_recorded']}.")
    if m["tried_to_talk"] and not m["conversations"]:
        lines.append(f"They tried to start a conversation {m['tried_to_talk']} times. The town heard 0.")
    if m["never_talked"] and m["conversations"]:
        lines.append(f"Never talked to anyone: {', '.join(m['never_talked'])}.")
    if not pdf_probe["ok"]:
        lines.append("WAFT's own PDF builder crashed. This report was made around it.")
    m["headlines"] = lines
    return m


# ---------------------------------------------------------------- 3. sprites

DOWN = ["...hhhhhh...", "..hhhhhhhh..", "..hssssssh..", "..sesssses..", "..ssssssss..", "...ssssss...",
        "..tttttttt..", ".tttttttttt.", "stttttttttts", "stttttttttts", "..tttttttt..",
        "..pppppppp..", "..ppp..ppp..", "..ppp..ppp..", "..ppp..ppp..", "..bbb..bbb.."]
UP = DOWN[:2] + ["..hhhhhhhh..", "..hhhhhhhh..", "..hhhhhhhh..", "...hhhhhh..."] + DOWN[6:]
SIDE = ["...hhhhhh...", "..hhhhhhhh..", "..hhhsssss..", "..hhhssses..", "..hhssssss..", "...hsssss...",
        "...tttttt...", "...tttttt...", "...ttsttt...", "...ttsttt...", "...tttttt...",
        "...pppppp...", "...pppppp...", "...ppp.pp...", "...ppp.pp...", "...bbb.bb..."]
SIDE_STEP = SIDE[:12] + ["..ppp..ppp..", "..pp....pp..", ".ppp....ppp.", ".bbb....bbb."]


def make_sprites(member: dict) -> dict:
    """Draw one NPC from its genome: {direction: [stand, step, step]} at 14x18."""
    g = bytes.fromhex(member["genome"])
    skin = [(255, 219, 172), (241, 194, 125), (224, 172, 105), (198, 134, 66), (141, 85, 36), (92, 56, 30)][g[0] % 6]
    hair = [(30, 24, 20), (84, 52, 30), (150, 96, 40), (214, 170, 80), (170, 60, 40), (120, 120, 130),
            (235, 235, 225), (60, 70, 130)][g[1] % 8]
    hsv = lambda h, s, v: tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h, s, v))
    shirt = hsv(g[2] / 255, 0.55 + g[3] / 850, 0.85)
    pants = hsv(g[4] / 255, 0.45, 0.42)
    colors = {"h": hair, "s": skin, "e": (25, 20, 30), "t": shirt, "p": pants, "b": (40, 30, 30)}
    member["colors"] = {"shirt": shirt, "hair": hair}

    def paint(rows: list[str]) -> Image.Image:
        img = Image.new("RGBA", (14, 18), (0, 0, 0, 0))
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch != ".":
                    img.putpixel((x + 1, y + 1), colors[ch] + (255,))
        solid = img.copy()
        for y in range(18):
            for x in range(14):
                if solid.getpixel((x, y))[3] == 0 and any(
                        0 <= x + dx < 14 and 0 <= y + dy < 18 and solid.getpixel((x + dx, y + dy))[3]
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    img.putpixel((x, y), (18, 14, 22, 255))
        return img

    def step(rows: list[str], left: bool) -> list[str]:
        out = [list(r) for r in rows]
        cols = range(0, 6) if left else range(6, 12)
        for y in range(12, 16):
            for x in cols:
                out[y][x] = rows[y + 1][x] if y < 15 else "."
        return ["".join(r) for r in out]

    right = [paint(SIDE), paint(SIDE_STEP), paint(SIDE)]
    return {"down": [paint(DOWN), paint(step(DOWN, True)), paint(step(DOWN, False))],
            "up": [paint(UP), paint(step(UP, True)), paint(step(UP, False))],
            "right": right,
            "left": [im.transpose(Image.FLIP_LEFT_RIGHT) for im in right]}


# ---------------------------------------------------------------- 4. the world

def make_world() -> tuple[Image.Image, dict]:
    """A real photo, pixelated, with a ground to stand on."""
    credits = json.loads((HERE / "backdrops" / "CREDITS.json").read_text())[0]
    photo = Image.open(HERE / "backdrops" / credits["file"]).convert("RGB")
    scale = max(LW / photo.width, LH / photo.height)
    photo = photo.resize((round(photo.width * scale) + 1, round(photo.height * scale) + 1))
    left, top = (photo.width - LW) // 2, (photo.height - LH) // 2
    photo = photo.crop((left, top, left + LW, top + LH))
    small = photo.resize((LW // 2, LH // 2)).quantize(28, dither=Image.Dither.NONE).convert("RGB")
    world = small.resize((LW, LH), Image.NEAREST)
    r, g, b = small.crop((0, LH // 4, LW // 2, LH // 2)).resize((1, 1)).getpixel((0, 0))
    ground = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ground)
    for i in range(12):                      # bands get darker toward the camera
        y0 = 196 + i * (LH - 196) // 12
        k = 0.62 - i * 0.025
        d.rectangle([0, y0, LW, LH], fill=(int(r * k), int(g * k), int(b * k), 235))
    world.paste(ground, (0, 0), ground)
    return world, credits


def place(x: float, y: float) -> tuple[int, int, int]:
    """Town coordinates (0..100) to canvas pixels and a sprite size."""
    depth = y / 100
    return int(LW / 2 + (x - 50) * (3.2 + 2.4 * depth)), int(212 + depth * 132), 2 if depth < 0.5 else 3


# ---------------------------------------------------------------- 5. the video

def outlined(draw: ImageDraw.ImageDraw, xy, text: str, f, fill=(255, 255, 255), anchor="la"):
    draw.text(xy, text, font=f, fill=fill, anchor=anchor, stroke_width=max(2, f.size // 12), stroke_fill=(12, 10, 18))


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=f) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    return out + [line]


def card(world: Image.Image, text: str, small: str = "") -> Image.Image:
    img = world.resize((W, H), Image.NEAREST).point(lambda v: v * 0.28)
    d = ImageDraw.Draw(img)
    f = font(76)
    lines = [ln for part in text.split("|") for ln in wrap(d, part, f, W - 160)]   # | forces a break
    y = H / 2 - len(lines) * 46
    for line in lines:
        outlined(d, (W / 2, y), line, f, anchor="ma")
        y += 92
    if small:
        outlined(d, (W / 2, H - 80), small, font(34), fill=(255, 214, 110), anchor="ma")
    return img


def render(run: dict, m: dict, world: Image.Image, sprites: dict, out: Path) -> list[Path]:
    cast, frames, convs = run["cast"], run["frames"], run["conversations"]
    video = out / "video.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-movflags", "+faststart", str(video)], stdin=subprocess.PIPE)
    hold = lambda img, seconds: [ff.stdin.write(img.tobytes()) for _ in range(int(seconds * FPS))]

    hold(card(world, m["headlines"][0], f"WAFT {run['waft_commit']}   seed {run['seed']}"), 3.5)
    if m["unique_ids"] < m["asked"]:
        hold(card(world, m["headlines"][1]), 3.5)
    hold(card(world, f"So I gave them their own IDs and ran {run['ticks']} ticks."), 3)

    starts = {}
    for conv in convs:
        starts.setdefault(conv["start"], []).append(conv)
    facing = {c["id"]: "down" for c in cast}
    caption, caption_until, stills = None, 0, []
    f_name, f_hud, f_cap = font(22), font(34), font(46)
    total = (len(frames) - 1) * FRAMES_PER_TICK

    for i in range(total):
        tick, sub = divmod(i, FRAMES_PER_TICK)
        a, b, t = frames[tick], frames[tick + 1], sub / FRAMES_PER_TICK
        if sub == 0 and tick + 1 in starts:
            caption, caption_until = starts[tick + 1][-1], i + int(3.2 * FPS)
        canvas = world.copy()
        draw = ImageDraw.Draw(canvas)
        labels = []
        talking = sum(1 for c in cast if b[c["id"]][2]) // 2
        order = sorted(cast, key=lambda c: a[c["id"]][1])
        for c in order:
            (ax, ay, _), (bx, by, conv_id) = a[c["id"]], b[c["id"]]
            x, y = ax + (bx - ax) * t, ay + (by - ay) * t
            moving = abs(bx - ax) + abs(by - ay) > 0.01
            if moving:
                facing[c["id"]] = ("right" if bx > ax else "left") if abs(bx - ax) > abs(by - ay) else (
                    "down" if by > ay else "up")
            elif conv_id:                       # face whoever they are talking to
                other = next(o for o in cast if o["id"] != c["id"] and b[o["id"]][2] == conv_id)
                facing[c["id"]] = "right" if b[other["id"]][0] > bx else "left"
            sx, sy, size = place(x, y)
            frame_no = (1 + (i // 3) % 2) if moving else 0
            sprite = sprites[c["id"]][facing[c["id"]]][frame_no]
            sprite = sprite.resize((14 * size, 18 * size), Image.NEAREST)
            draw.ellipse([sx - 6 * size, sy - 2 * size, sx + 6 * size, sy + 2 * size], fill=(14, 12, 20))
            canvas.paste(sprite, (sx - 7 * size, sy - 18 * size), sprite)
            if conv_id and (i // 8) % 2 == 0:   # a small speech mark while a conversation is open
                bx0, by0 = sx + 5 * size, sy - 23 * size
                draw.rectangle([bx0, by0, bx0 + 5 * size, by0 + 4 * size], fill=(250, 250, 245), outline=(18, 14, 22))
                for k in range(3):
                    draw.point((bx0 + size + k * size + size // 2, by0 + 2 * size), fill=(18, 14, 22))
            labels.append((sx * 2, (sy - 18 * size) * 2 - 6, c["name"], c["colors"]["shirt"]))

        big = canvas.resize((W, H), Image.NEAREST)
        d = ImageDraw.Draw(big)
        for lx, ly, name, color in labels:
            outlined(d, (lx, ly), name, f_name, fill=tuple(min(255, v + 70) for v in color), anchor="mb")
        outlined(d, (28, 22), f"TICK {tick + 1} / {run['ticks']}", f_hud)
        outlined(d, (W - 28, 22), f"talking: {talking} pair{'s' if talking != 1 else ''}", f_hud, anchor="ra")
        if caption and i < caption_until and caption["lines"]:
            which = 0 if i < caption_until - int(1.6 * FPS) or len(caption["lines"]) < 2 else 1
            who, text = caption["lines"][which]
            d.rectangle([0, H - 96, W, H], fill=(12, 10, 18))
            outlined(d, (W / 2, H - 48), f"{who}: {text}", f_cap, fill=(255, 214, 110), anchor="mm")
        ff.stdin.write(big.tobytes())
        if i in (total // 4, total // 2, 3 * total // 4):
            stills.append(out / f"still_{len(stills) + 1}.png")
            big.save(stills[-1])
        if i == total // 2:
            cover = big.copy()

    for line in m["headlines"][2:]:
        hold(card(world, line), 3.5)
    hold(card(world, "The PDF has the whole log.", "report.pdf"), 3)
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")

    d = ImageDraw.Draw(cover)
    d.rectangle([0, H - 190, W, H], fill=(12, 10, 18))
    outlined(d, (W / 2, H - 95), f"ASKED FOR {m['asked']} NPCs. GOT {m['got']}.", font(64), fill=(255, 214, 110), anchor="mm")
    cover.save(out / "cover.png")
    return stills


# ---------------------------------------------------------------- 6. the PDF

def data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def write_pdf(run: dict, m: dict, sprites: dict, credits: dict, stills: list[Path], out: Path,
              extra_html: str = "", title: str = "", rerun: str = "") -> str:
    title = title or f"NPC Lab, seed {run['seed']}"
    cast_rows = "".join(
        f"<tr><td><img class='spr' src='{data_uri(sprites[c['id']]['down'][0].resize((56, 72), Image.NEAREST))}'></td>"
        f"<td><b>{c['name']}</b><br><code>{c['genome'][:12]}</code></td>"
        f"<td>{'<br>'.join(f'{k} {v}' for k, v in c['personality'].items())}</td>"
        f"<td>{m['walked'][c['name']]}</td><td>{c['tried_to_talk']}</td><td>{c['memories']}</td><td>{c['relationships']}</td></tr>"
        for c in run["cast"])
    conv_rows = "".join(
        f"<tr><td>{c['start']}</td><td>{c['end'] or 'still open'}</td><td>{' and '.join(c['who'])}</td>"
        f"<td>{'<br>'.join(f'{w}: {t}' for w, t in c['lines'])}</td></tr>" for c in run["conversations"])
    shapes = "".join(f"<li>{n} times: <i>{s.replace('<', '&lt;')}</i></li>" for s, n in m["line_shapes"].items())
    pdf = m["pdf_probe"]
    pdf_note = ("WAFT's DocumentBuilder made this file." if pdf["ok"] else
                f"WAFT's DocumentBuilder was asked for a one-line PDF and failed with: <code>{pdf['error']}</code>. "
                "The same HTML was sent straight to WeasyPrint, the library DocumentBuilder uses.")
    html = f"""
<style>
 @page {{ size: Letter; margin: 0.8in; }}
 body {{ font-family: 'DejaVu Sans', sans-serif; font-size: 10.5pt; line-height: 1.45; color: #16131c; }}
 h1 {{ font-size: 26pt; margin: 0 0 4pt; }} h2 {{ font-size: 14pt; margin-top: 20pt; border-bottom: 2px solid #16131c; }}
 table {{ border-collapse: collapse; width: 100%; font-size: 9pt; }} td, th {{ border: 1px solid #bbb; padding: 4pt; vertical-align: top; text-align: left; }}
 .big li {{ font-size: 13pt; font-weight: bold; margin-bottom: 5pt; }} .spr {{ image-rendering: pixelated; width: 42pt; }}
 .still {{ width: 100%; margin-top: 8pt; }} code {{ font-size: 8.5pt; }} .meta {{ color: #555; }}
</style>
<h1>{title}</h1>
<p class="meta">WAFT commit {run['waft_commit']} · {len(run['cast'])} NPCs · {run['ticks']} ticks · made by npc_lab/npc_lab.py</p>
<h2>What happened</h2>
<ul class="big">{''.join(f'<li>{line}</li>' for line in m['headlines'])}</ul>
{extra_html}
<h2>What was run</h2>
<p>WAFT's own town simulation (<code>waft.ai_town</code>: TownWorld and TownAgent). This script chose the names and the
seed, called <code>world.tick()</code> {run['ticks']} times, and wrote down every position and every conversation.
It did not decide anything an NPC did.</p>
<p><b>First try, the way WAFT's README makes NPCs:</b> {m['asked']} asked for, {m['got']} in the town afterward,
{m['unique_ids']} distinct ID among the {m['asked']} that were made (<code>{run['probe']['ids'][0]}</code>).
<b>Second try:</b> each NPC was handed its own ID. Everything below is the second try.</p>
<p><b>What the town reads:</b> <code>TownWorld.tick()</code> looks for <code>result.get("action")</code>.
One step's result, checked in this run, has the keys <code>{', '.join(run['probe']['step_keys'])}</code>;
"action" among them: <b>{run['probe']['step_has_action']}</b>. The NPC's action was under
<code>result["act"]["action"]</code> (<code>{run['probe']['step_act_action']}</code> in that step).</p>
<h2>The cast</h2>
<table><tr><th></th><th>Name, genome</th><th>Personality (set by WAFT)</th><th>Distance walked</th><th>Tried to talk</th><th>Memories</th><th>Relationship scores</th></tr>{cast_rows}</table>
<p>Sprites are drawn in code from the genome, a SHA-256 of the name and personality.</p>
<h2>Numbers</h2>
<table>
<tr><td>Conversations</td><td>{m['conversations']}</td></tr>
<tr><td>Times an NPC chose "seek_conversation" (from its own journal)</td><td>{m['tried_to_talk']}</td></tr>
<tr><td>Lines spoken</td><td>{m['lines']}</td></tr>
<tr><td>Mean length of a finished conversation</td><td>{m['mean_length_ticks']} ticks (longest {m['longest_ticks']})</td></tr>
<tr><td>Pair that talked most</td><td>{f"{m['top_pair'][0]}, {m['top_pair'][1]} times" if m['top_pair'] else 'none'}</td></tr>
<tr><td>Never talked</td><td>{', '.join(m['never_talked']) or 'nobody'}</td></tr>
<tr><td>Distance moved while in a conversation, all NPCs</td><td>{m['moved_while_talking']}</td></tr>
<tr><td>Memories stored, all NPCs</td><td>{m['memories_recorded']}</td></tr>
<tr><td>Relationship scores stored, all NPCs</td><td>{m['relationships_recorded']}</td></tr>
</table>
<h2>Every sentence anyone said, names removed</h2><ul>{shapes or '<li>Nothing was said.</li>'}</ul>
<h2>Stills from the video</h2>{''.join(f"<img class='still' src='{data_uri(Image.open(s).resize((960, 540)))}'>" for s in stills)}
<h2>Every conversation</h2>
<table><tr><th>Start tick</th><th>End tick</th><th>Who</th><th>What was said</th></tr>{conv_rows}</table>
<h2>How this file was made</h2><p>{pdf_note}</p>
<h2>Credits</h2>
<p>Landscape: photo by {credits['author']} on Unsplash, {credits['page']} (pixelated and darkened here).</p>
<p>Run it again: <code>python npc_lab/npc_lab.py --seed {run['seed']} --npcs {len(run['cast'])} --ticks {run['ticks']}{rerun}</code></p>
"""
    target = out / "report.pdf"
    if pdf["ok"]:
        from waft.document_builder import DocumentBuilder
        DocumentBuilder.lab_notes(title=title, content=html).save(target)
        return "waft.DocumentBuilder"
    from weasyprint import HTML
    HTML(string=html).write_pdf(str(target))
    return "weasyprint"


# ---------------------------------------------------------------- 7. isometric, with Pixel Lab

PL_API = "https://api.pixellab.ai/v2"
DIRS8 = ["south", "south-east", "east", "north-east", "north", "north-west", "west", "south-west"]
HAIR_NAMES = ["black", "dark brown", "light brown", "blonde", "red", "grey", "white", "navy blue"]
SKIN_NAMES = ["very light", "light", "tan", "olive", "brown", "dark brown"]
TILES = {"grass": "soft green meadow grass on top of dark soil",
         "path": "worn grey cobblestone path",
         "block": "a small red wooden toy crate"}
GRID = 12                 # the town's 100 x 100 becomes 12 x 12 tiles
TW, TH = 32, 16           # one tile's top face, in canvas pixels


def pl(method: str, path: str, body: dict | None = None, raw: bool = False):
    """Call Pixel Lab. On CT's machine set PIXELLAB_API_KEY; in the cloud the proxy adds the key."""
    key = os.environ.get("PIXELLAB_API_KEY", "proxy-injected")
    data = json.dumps(body).encode() if body is not None else None
    for _ in range(80):
        req = urllib.request.Request(PL_API + path, data=data, method=method, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                payload = r.read()
                return payload if raw else json.loads(payload)
        except urllib.error.HTTPError as exc:
            msg = exc.read().decode(errors="replace")
            if exc.code == 429 or "concurrent" in msg.lower():
                time.sleep(15)            # the plan allows 8 jobs at once; wait for a slot
                continue
            raise RuntimeError(f"Pixel Lab {method} {path}: {exc.code} {msg[:400]}")
    raise RuntimeError(f"Pixel Lab stayed busy: {method} {path}")


def pl_wait(job_ids: list[str]) -> list[dict]:
    done = {}
    while len(done) < len(job_ids):
        for j in job_ids:
            if j in done:
                continue
            job = pl("GET", f"/background-jobs/{j}")
            if job["status"] == "failed":
                raise RuntimeError(f"Pixel Lab job {j} failed: {json.dumps(job)[:400]}")
            if job["status"] == "completed":
                done[j] = job
        if len(done) < len(job_ids):
            time.sleep(8)
    return [done[j] for j in job_ids]


def generations_left() -> float:
    return pl("GET", "/balance")["subscription"]["generations"]


def hue_name(h: float) -> str:
    for edge, name in [(0.04, "red"), (0.10, "orange"), (0.17, "yellow"), (0.25, "lime green"), (0.42, "green"),
                       (0.50, "teal"), (0.57, "sky blue"), (0.68, "blue"), (0.77, "purple"), (0.88, "magenta"),
                       (0.96, "pink"), (1.01, "red")]:
        if h < edge:
            return name
    return "red"


def describe(member: dict) -> str:
    """The Pixel Lab prompt, read off the same genome bytes the code sprites use (or the member's own prompt)."""
    if member.get("prompt"):
        return member["prompt"]
    g = bytes.fromhex(member["genome"])
    return (f"a villager with {SKIN_NAMES[g[0] % 6]} skin, {HAIR_NAMES[g[1] % 8]} hair, "
            f"a {hue_name(g[2] / 255)} shirt and dark {hue_name(g[4] / 255)} trousers")


def pixellab_cast(cast: list[dict]) -> dict:
    """Get each NPC from Pixel Lab: 8 isometric rotations plus a walk in 8 directions.
    Cached by genome in npc_lab/pixellab/, so a re-run spends nothing."""
    root = HERE / "pixellab"
    todo = [c for c in cast if not (root / c["genome"][:12] / "meta.json").exists()]
    log = {"started": time.time(), "generations_before": None, "generations_after": None, "new": len(todo)}
    if todo:
        log["generations_before"] = generations_left()
        made = {}
        for c in todo:                                   # 1 generation each
            r = pl("POST", "/create-character-with-8-directions", {
                "description": describe(c), "image_size": {"width": 48, "height": 48},
                "view": "low top-down", "isometric": True, "seed": int(c["genome"][:7], 16)})
            made[c["id"]] = r
            print(f"      {c['name']}: drawing ({describe(c)})")
        pl_wait([r["background_job_id"] for r in made.values()])
        walks = []
        for c in todo:                                   # 8 generations each, one per direction
            r = pl("POST", "/characters/animations", {
                "character_id": made[c["id"]]["character_id"], "mode": "template",
                "template_animation_id": "walking", "animation_name": "walking", "isometric": True})
            walks += r["background_job_ids"]
            print(f"      {c['name']}: walking")
        pl_wait(walks)
        for c in todo:
            folder = root / c["genome"][:12]
            folder.mkdir(parents=True, exist_ok=True)
            blob = pl("GET", f"/characters/{made[c['id']]['character_id']}/zip", raw=True)
            zipfile.ZipFile(io.BytesIO(blob)).extractall(folder)
            (folder / "meta.json").write_text(json.dumps({
                "name": c["name"], "prompt": describe(c), "character_id": made[c["id"]]["character_id"],
                "fetched": time.strftime("%Y-%m-%d")}, indent=1))
        log["generations_after"] = generations_left()
    log["seconds"] = round(time.time() - log["started"])
    sprites = {}
    for c in cast:
        folder = root / c["genome"][:12]
        meta = json.loads((folder / "metadata.json").read_text())["states"][0]["frames"]
        load = lambda rel: Image.open(folder / rel).convert("RGBA")
        sprites[c["id"]] = {"rot": {d: load(meta["rotations"][d]) for d in DIRS8},
                            "walk": {d: [load(f) for f in meta["animations"]["walking"][d]] for d in DIRS8},
                            "meta": json.loads((folder / "meta.json").read_text())}
    return {"sprites": sprites, "log": log}


def pixellab_tiles() -> dict:
    root = HERE / "pixellab" / "tiles"
    root.mkdir(parents=True, exist_ok=True)
    spent = 0
    for name, prompt in TILES.items():
        f = root / f"{name}.png"
        if f.exists():
            continue
        before = generations_left()
        small = name == "block"                           # the block is half a tile, a full cube
        r = pl("POST", "/create-isometric-tile", {
            "description": prompt, "image_size": {"width": 24 if small else 32, "height": 24 if small else 32},
            "isometric_tile_size": 16 if small else 32, "isometric_tile_shape": "block" if small else "thin tile",
            "seed": 7})
        job_id = r.get("background_job_id") or r.get("job_id")
        tile_id = r.get("tile_id") or r.get("id")
        job = pl_wait([job_id])[0] if job_id else {}
        found = re.search(r'"base64":\s*"(?:data:image/png;base64,)?([A-Za-z0-9+/=]{200,})"', json.dumps(job))
        if not found and tile_id:
            found = re.search(r'"base64":\s*"(?:data:image/png;base64,)?([A-Za-z0-9+/=]{200,})"',
                              json.dumps(pl("GET", f"/isometric-tiles/{tile_id}")))
        if not found:
            raise RuntimeError(f"no tile image in Pixel Lab's answer: {json.dumps(r)[:300]}")
        f.write_bytes(base64.b64decode(found.group(1)))
        spent += before - generations_left()
    return {n: Image.open(root / f"{n}.png").convert("RGBA") for n in TILES} | {"_spent": spent}


def iso_xy(u: float, v: float, theta: float, squash: float) -> tuple[float, float]:
    """Town grid (u, v, 0..GRID) to canvas offset from the centre. theta 0 and squash 1 is a flat map
    seen from above; theta 45 degrees and squash 0.5 is isometric."""
    s = TW / math.sqrt(2)
    u, v = u - GRID / 2, v - GRID / 2
    return ((u * math.cos(theta) - v * math.sin(theta)) * s,
            (u * math.sin(theta) + v * math.cos(theta)) * s * squash)


def facing8(du: float, dv: float) -> str:
    sx, sy = du - dv, (du + dv) * 0.5             # how a step looks on screen once isometric
    a = math.degrees(math.atan2(sy, sx)) % 360
    return ["east", "south-east", "south", "south-west", "west", "north-west", "north", "north-east"][
        int((a + 22.5) // 45) % 8]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def back_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def feet(img: Image.Image) -> tuple[int, int]:
    box = img.getbbox()
    return ((box[0] + box[2]) // 2, box[3]) if box else (img.width // 2, img.height)


def render_iso(run: dict, m: dict, world: Image.Image, flat_sprites: dict, pls: dict, tiles: dict,
               out: Path, flat_video: Path) -> tuple[list[Path], dict]:
    cast, frames = run["cast"], run["frames"]
    sprites, log = pls["sprites"], pls["log"]
    sky = world.copy()
    ImageDraw.Draw(sky).rectangle([0, 0, LW, LH], fill=None)
    ox, oy = LW // 2, LH // 2 + 4
    body = out / "iso_body.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(body)],
        stdin=subprocess.PIPE)
    put = lambda img: ff.stdin.write(img.convert("RGB").tobytes())
    hold = lambda img, seconds: [put(img) for _ in range(int(seconds * FPS))]
    f_name, f_hud, f_lab = font(22), font(34), font(52)
    gm = (tiles["grass"].resize((1, 1)).getpixel((0, 0)), tiles["path"].resize((1, 1)).getpixel((0, 0)))
    path_cells = {(i, j) for i in range(GRID) for j in range(GRID) if i == GRID // 2 or j == GRID // 2 - 1}
    tile_top = tiles["grass"].getbbox()[1]

    def ground(canvas, theta, squash, built=None):
        d = ImageDraw.Draw(canvas)
        for i in range(GRID):
            for j in range(GRID):
                if built is not None and built.get((i, j)) is not None:
                    continue
                pts = [iso_xy(a, b, theta, squash) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                col = gm[1] if (i, j) in path_cells else gm[0]
                shade = 0.92 if (i + j) % 2 else 1.0
                d.polygon([(ox + x, oy + y) for x, y in pts], fill=tuple(int(c * shade) for c in col[:3]),
                          outline=tuple(int(c * 0.7) for c in col[:3]))
        if built:
            for (i, j), drop in sorted(built.items(), key=lambda kv: kv[0][0] + kv[0][1]):
                if drop is None:
                    continue
                x, y = iso_xy(i, j, math.pi / 4, 0.5)
                tile = tiles["path"] if (i, j) in path_cells else tiles["grass"]
                canvas.paste(tile, (int(ox + x - TW / 2), int(oy + y - tile_top - drop)), tile)

    def npc_layer(canvas, tick_pos, theta, squash, swap=None, step_i=0, facing=None, moving=None):
        d = ImageDraw.Draw(canvas)
        labels = []
        for c in sorted(cast, key=lambda c: tick_pos[c["id"]][0] + tick_pos[c["id"]][1]):
            u, v = tick_pos[c["id"]][0] * GRID / 100, tick_pos[c["id"]][1] * GRID / 100
            x, y = iso_xy(u, v, theta, squash)
            fx, fy = int(ox + x), int(oy + y)
            k = 1.0 if swap is None else swap.get(c["id"], 1.0)   # >0 old sprite shrinking, <0 new one growing
            if k > 0 and swap is not None or (swap is None and facing is None):
                spr = flat_sprites[c["id"]]["down"][0]
                size = max(1, int(28 * (k if swap is not None else 1)))
                spr = spr.resize((max(1, size * 14 // 18), size), Image.NEAREST)
                canvas.paste(spr, (fx - spr.width // 2, fy - spr.height), spr)
                labels.append((fx, fy - spr.height - 3, c))
            else:
                g = -k if swap is not None else 1.0
                d_ = facing[c["id"]] if facing else "south"
                if moving and moving.get(c["id"]):
                    frames_ = sprites[c["id"]]["walk"][d_]
                    spr = frames_[(step_i // 3) % len(frames_)]
                else:
                    spr = sprites[c["id"]]["rot"][d_]
                if g != 1.0:
                    spr = spr.resize((max(1, int(spr.width * g)), max(1, int(spr.height * g))), Image.NEAREST)
                ax, ay = feet(spr)
                d.ellipse([fx - 9, fy - 3, fx + 9, fy + 3], fill=(14, 12, 20))
                canvas.paste(spr, (fx - ax, fy - ay), spr)
                box = spr.getbbox() or (0, 0, 0, 0)
                labels.append((fx, fy - ay + box[1] - 3, c))
        return labels

    def finish(canvas, labels, hud_tick=None, label=None, talking=None):
        big = canvas.resize((W, H), Image.NEAREST)
        d = ImageDraw.Draw(big)
        for lx, ly, c in labels:
            outlined(d, (lx * 2, ly * 2), c["name"], f_name,
                     fill=tuple(min(255, v + 70) for v in c["colors"]["shirt"]), anchor="mb")
        if hud_tick is not None:
            outlined(d, (28, 22), f"TICK {hud_tick} / {run['ticks']}", f_hud)
            outlined(d, (W - 28, 22), f"talking: {talking} pair{'s' if talking != 1 else ''}", f_hud, anchor="ra")
        if label:
            d.rectangle([0, H - 96, W, H], fill=(12, 10, 18))
            outlined(d, (W / 2, H - 48), label, f_lab, fill=(255, 214, 110), anchor="mm")
        return big

    spent = (log["generations_before"] - log["generations_after"]) if log["generations_before"] else None
    used = f"{spent:g} Pixel Lab generations" if spent is not None else "Pixel Lab, from the cache"
    hold(card(world, "Now make it isometric."), 2.5)
    hold(card(world, "Pixel Lab drew all 8. Every direction.",
              f"{used}, {log['seconds'] // 60} min {log['seconds'] % 60} s" if spent is not None else used), 3)

    # turntable: each NPC turns through its 8 directions, then walks a lap
    for i in range(int(5 * FPS)):
        img = world.resize((W, H), Image.NEAREST).point(lambda v: v * 0.28).convert("RGBA")
        d = ImageDraw.Draw(img)
        for k, c in enumerate(cast):
            dirn = DIRS8[(i // 4 + k) % 8]
            spr = sprites[c["id"]]["rot"][dirn] if i < 2.5 * FPS else \
                sprites[c["id"]]["walk"][dirn][(i // 3) % len(sprites[c["id"]]["walk"][dirn])]
            spr = spr.resize((spr.width * 2, spr.height * 2), Image.NEAREST)
            cx = int(W * (k + 0.5) / len(cast))
            ax, ay = feet(spr)
            img.paste(spr, (cx - ax, 430 - ay), spr)
            outlined(d, (cx, 470), c["name"], font(26), fill=tuple(min(255, v + 70) for v in c["colors"]["shirt"]), anchor="ma")
        outlined(d, (W / 2, 90), "8 NPCs x 8 directions" if i < 2.5 * FPS else "plus a walk, 6 frames each way",
                 font(56), anchor="ma")
        put(img)

    start = {c["id"]: frames[0][c["id"]] for c in cast}
    beats = [("WAFT's town is a flat 100 x 100 square.", 2.5, 0, 0),
             ("Turn it 45 degrees.", 2.0, 1, 0),
             ("Squash it to half height.", 2.0, 1, 1)]
    for label, secs, rot, sq in beats:
        n = int(secs * FPS)
        for i in range(n):
            t = ease(i / (n - 1)) if (rot and not sq and label.startswith("Turn")) or (sq and label.startswith("Squash")) else 1
            theta = (math.pi / 4) * (t if label.startswith("Turn") else (1 if rot else 0))
            squash = 1 - 0.5 * (t if label.startswith("Squash") else 0)
            canvas = world.copy().convert("RGBA")
            ground(canvas, theta, squash)
            labels = npc_layer(canvas, start, theta, squash)
            put(finish(canvas, labels, label=label))

    order = sorted(((i, j) for i in range(GRID) for j in range(GRID)), key=lambda c: c[0] + c[1])
    n = int(2.5 * FPS)
    for f in range(n):
        built = {}
        for i, j in order:
            t0 = (i + j) / (2 * GRID) * 0.7
            p = (f / (n - 1) - t0) / 0.3
            if p > 0:
                built[(i, j)] = int((1 - back_out(p)) * 40)
        canvas = world.copy().convert("RGBA")
        ground(canvas, math.pi / 4, 0.5, built)
        put(finish(canvas, npc_layer(canvas, start, math.pi / 4, 0.5), label="Pixel Lab tiles."))
    full = {(i, j): 0 for i in range(GRID) for j in range(GRID)}

    n = int(1.5 * FPS)
    for f in range(n):
        p = f / (n - 1)
        swap = {}
        for k, c in enumerate(cast):
            q = (p - k * 0.06) / 0.4
            swap[c["id"]] = 1 - q * 2 if q < 0.5 else -back_out((q - 0.5) * 2) if q < 1 else -1.0
            if q <= 0:
                swap[c["id"]] = 1.0
        canvas = world.copy().convert("RGBA")
        ground(canvas, math.pi / 4, 0.5, full)
        put(finish(canvas, npc_layer(canvas, start, math.pi / 4, 0.5, swap=swap, facing={c["id"]: "south" for c in cast}),
                   label="Pixel Lab NPCs."))
    base = world.copy().convert("RGBA")
    ground(base, math.pi / 4, 0.5, full)
    still = base.copy()
    hold(finish(still, npc_layer(still, start, math.pi / 4, 0.5, facing={c["id"]: "south" for c in cast}),
                label="That's isometric."), 1.8)

    # the same recording, played back isometric
    facing = {c["id"]: "south" for c in cast}
    per_tick, stills = 3, []
    total = (len(frames) - 1) * per_tick
    for i in range(total):
        tick, sub = divmod(i, per_tick)
        a, b, t = frames[tick], frames[tick + 1], sub / per_tick
        pos, moving = {}, {}
        for c in cast:
            (ax, ay, _), (bx, by, conv) = a[c["id"]], b[c["id"]]
            pos[c["id"]] = (ax + (bx - ax) * t, ay + (by - ay) * t)
            moving[c["id"]] = abs(bx - ax) + abs(by - ay) > 0.01
            if moving[c["id"]]:
                facing[c["id"]] = facing8(bx - ax, by - ay)
        canvas = base.copy()
        labels = npc_layer(canvas, pos, math.pi / 4, 0.5, step_i=i, facing=facing, moving=moving)
        talking = sum(1 for c in cast if b[c["id"]][2]) // 2
        big = finish(canvas, labels, hud_tick=tick + 1, talking=talking)
        put(big)
        if i in (total // 4, total // 2, 3 * total // 4):
            stills.append(out / f"iso_still_{len(stills) + 1}.png")
            big.save(stills[-1])
        if i == total // 2:
            cover = big.copy()

    same = (f"Same seed. Still {m['conversations']} conversations." if m["conversations"] == 0
            else f"Same seed. {m['conversations']} conversations.")
    hold(card(world, same), 3)
    hold(card(world, "Better looking, though."), 2.5)
    hold(card(world, "The PDF has the whole log.", "report.pdf"), 2.5)
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")

    # open on 4 seconds of last episode's real footage, labelled, then this body
    video = out / "video.mp4"
    intro = []
    if flat_video.exists():
        intro = ["-ss", "11", "-t", "4", "-i", str(flat_video)]
        filt = ("[0:v]drawbox=y=ih-96:w=iw:h=96:color=0x0c0a12:t=fill,"
                f"drawtext=fontfile={FONT}:text='LAST TIME':fontcolor=0xffd66e:fontsize=52:"
                "x=(w-tw)/2:y=h-48-th/2:borderw=4:bordercolor=0x0c0a12,setsar=1[a];"
                "[1:v]setsar=1[b];[a][b]concat=n=2:v=1[v]")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *intro, "-i", str(body), "-filter_complex", filt,
                        "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                        "-movflags", "+faststart", str(video)], check=True)
        body.unlink()
    else:
        body.rename(video)

    d = ImageDraw.Draw(cover)
    d.rectangle([0, H - 190, W, H], fill=(12, 10, 18))
    outlined(d, (W / 2, H - 95), "I MADE IT ISOMETRIC", font(72), fill=(255, 214, 110), anchor="mm")
    cover.save(out / "cover.png")
    return stills, {"generations": spent, "seconds": log["seconds"], "tiles_generations": tiles["_spent"]}


def render_town_clip(run: dict, world: Image.Image, pls: dict, tiles: dict, path: Path, per_tick: int = 3) -> dict:
    """The isometric town on its own (no cards): NPCs, the block, a kick counter. 1280x720, 24 fps."""
    cast, frames, sprites = run["cast"], run["frames"], pls["sprites"]
    ox, oy = LW // 2, LH // 2 + 4
    path_cells = {(i, j) for i in range(GRID) for j in range(GRID) if i == GRID // 2 or j == GRID // 2 - 1}
    tile_top = tiles["grass"].getbbox()[1]
    base = world.copy().convert("RGBA")
    for i, j in sorted(((i, j) for i in range(GRID) for j in range(GRID)), key=lambda c: c[0] + c[1]):
        x, y = iso_xy(i, j, math.pi / 4, 0.5)
        tile = tiles["path"] if (i, j) in path_cells else tiles["grass"]
        base.paste(tile, (int(ox + x - TW / 2), int(oy + y - tile_top)), tile)
    kicks_at = {}
    for k in run.get("kicks", []):
        kicks_at.setdefault(k["tick"], []).append(k["who"])
    events_at = {e["tick"]: e for e in run.get("events", [])}
    shout, stacks = None, 0
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(path)],
        stdin=subprocess.PIPE)
    facing = {c["id"]: "south" for c in cast}
    flash, count, f_name, f_hud, f_kick = {}, 0, font(22), font(34), font(30)
    total = (len(frames) - 1) * per_tick
    for i in range(total):
        tick, sub = divmod(i, per_tick)
        a, b, t = frames[tick], frames[tick + 1], sub / per_tick
        if sub == 0 and tick + 1 in kicks_at:
            for who in kicks_at[tick + 1]:
                flash[who] = i
                count += 1
        if sub == 0 and tick + 1 in events_at:
            e = events_at[tick + 1]
            shout = ("STACKED!" if e["what"] == "stacked" else f"{e['who'].upper()} KNOCKED IT OVER", i)
            stacks += e["what"] == "stacked"
        canvas = base.copy()
        d = ImageDraw.Draw(canvas)
        things = []
        for c in cast:
            (ax, ay, _), (bx, by, _) = a[c["id"]], b[c["id"]]
            u, v = (ax + (bx - ax) * t) * GRID / 100, (ay + (by - ay) * t) * GRID / 100
            moving = abs(bx - ax) + abs(by - ay) > 0.01
            if moving:
                facing[c["id"]] = facing8(bx - ax, by - ay)
            spr = sprites[c["id"]]["walk"][facing[c["id"]]][(i // 3) % 6] if moving else \
                sprites[c["id"]]["rot"][facing[c["id"]]]
            things.append((u + v, "npc", c, u, v, spr))
        if "_block" in a:
            (ax, ay), (bx, by) = a["_block"], b["_block"]
            u, v = (ax + (bx - ax) * t) * GRID / 100, (ay + (by - ay) * t) * GRID / 100
            speed = math.hypot(bx - ax, by - ay)
            things.append((u + v, "block", None, u, v, min(8, speed * 2)))
        for k_, ((ax, ay, al), (bx, by, bl)) in enumerate(zip(a.get("_boxes", []), b.get("_boxes", []))):
            u, v = (ax + (bx - ax) * t) * GRID / 100, (ay + (by - ay) * t) * GRID / 100
            speed = math.hypot(bx - ax, by - ay)
            things.append((u + v + 0.01 * bl, "block", None, u, v, (0 if bl else min(8, speed * 2), bl)))
        labels = []
        for _, kind, c, u, v, extra in sorted(things, key=lambda x: x[0]):
            x, y = iso_xy(u, v, math.pi / 4, 0.5)
            fx, fy = int(ox + x), int(oy + y)
            if kind == "block":
                bounce, level = extra if isinstance(extra, tuple) else (extra, 0)
                hop = int(abs(math.sin(i * 0.9)) * bounce)
                if not level:
                    d.ellipse([fx - 8, fy - 3, fx + 8, fy + 3], fill=(14, 12, 20))
                blk = tiles["block"]
                lift = level * 13                         # a stacked box sits one box-height up
                canvas.paste(blk, (fx - blk.width // 2, fy - blk.height + 4 - hop - lift), blk)
                continue
            ax_, ay_ = feet(extra)
            d.ellipse([fx - 9, fy - 3, fx + 9, fy + 3], fill=(14, 12, 20))
            canvas.paste(extra, (fx - ax_, fy - ay_), extra)
            box = extra.getbbox() or (0, 0, 0, 0)
            labels.append((fx, fy - ay_ + box[1] - 3, c))
        big = canvas.resize((W, H), Image.NEAREST)
        d = ImageDraw.Draw(big)
        for lx, ly, c in labels:
            outlined(d, (lx * 2, ly * 2), c["name"], f_name,
                     fill=tuple(min(255, v + 70) for v in c["colors"]["shirt"]), anchor="mb")
            if c["name"] in flash and i - flash[c["name"]] < 14:
                outlined(d, (lx * 2, ly * 2 - 28 - (i - flash[c["name"]]) * 2), "KICK!", f_kick,
                         fill=(255, 214, 110), anchor="mb")
        outlined(d, (28, 22), f"TICK {tick + 1} / {run['ticks']}", f_hud)
        outlined(d, (W - 28, 22), f"kicks: {count}" + (f"   stacks: {stacks}" if run.get("boxes") else ""), f_hud,
                 fill=(255, 214, 110), anchor="ra")
        if shout and i - shout[1] < 3 * FPS:
            outlined(d, (700, 170), shout[0], font(44), fill=(255, 214, 110), anchor="mm")   # inside both Short crops
        ff.stdin.write(big.convert("RGB").tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")
    return {"kicks": count, "seconds": total / FPS}


def iso_pdf_section(run: dict, pls: dict, spend: dict) -> str:
    rows = "".join(
        f"<tr><td><img class='spr' src='{data_uri(pls['sprites'][c['id']]['rot']['south'])}'></td>"
        f"<td><b>{c['name']}</b></td><td>{pls['sprites'][c['id']]['meta']['prompt']}</td>"
        f"<td><code>{pls['sprites'][c['id']]['meta']['character_id'][:8]}</code></td></tr>" for c in run["cast"])
    sheet = Image.new("RGBA", (68 * 8, 68 * len(run["cast"])), (235, 235, 230, 255))
    for r, c in enumerate(run["cast"]):
        for k, dname in enumerate(DIRS8):
            spr = pls["sprites"][c["id"]]["rot"][dname]
            sheet.paste(spr, (68 * k, 68 * r), spr)
    g = spend["generations"]
    return f"""
<h2>This episode: going isometric</h2>
<p>The simulation is the same recording as before: WAFT's town, seed {run['seed']}, {run['ticks']} ticks. Only the
picture changed. Each NPC's look was turned into a text prompt read off its genome (skin, hair, shirt and trouser
colours), and Pixel Lab drew it isometric in 8 directions, then drew a walk for each direction (6 frames).</p>
<p>The ground is a {GRID} x {GRID} grid of two Pixel Lab isometric tiles. The projection is the textbook one: turn the
flat map 45 degrees, then squash it to half height. The video shows those two steps happening.</p>
<table>
<tr><td>Pixel Lab generations spent on NPCs this run</td><td>{g if g is not None else '0 (all from the cache)'}</td></tr>
<tr><td>Pixel Lab generations spent on tiles this run</td><td>{spend['tiles_generations']}</td></tr>
<tr><td>Time waiting on Pixel Lab</td><td>{spend['seconds'] // 60} min {spend['seconds'] % 60} s</td></tr>
<tr><td>Pixel Lab settings</td><td>create-character-with-8-directions, 48 x 48, low top-down, isometric; walk from the
"walking" template, isometric. Tiles: create-isometric-tile, 32 px, thin tile, seed 7</td></tr>
</table>
<table><tr><th></th><th>NPC</th><th>Prompt sent to Pixel Lab</th><th>Pixel Lab id</th></tr>{rows}</table>
<p>All 8 directions, south first, clockwise:</p>
<img style="width:100%; image-rendering: pixelated" src="{data_uri(sheet)}">
"""


# ---------------------------------------------------------------- 8. TheOne: one Being, alone

def run_the_one(seed: int, cycles: int) -> dict:
    """WAFT's first Being, alone, for some cycles. The loop is WAFT's own, step for step, from
    examples/run_helper_beings_autonomous.py: sleep if asleep, regenerate stamina, apply the cycle's will-to-live
    change, let BeingDecisionSystem choose (weighted dice), turn the experience into pleasure and pain, raise
    will to live on a positive experience, improve a skill it already has on learn_skill, store a memory on
    record_memory, and on "fatigue depleted" go to sleep. Nothing is added; the Being has no position, so
    where it walks in the video is only a picture of "explore"."""
    import contextlib
    from waft.being import BeingSystem
    from waft.core.being_decisions import BeingDecisionSystem

    random.seed(seed)
    proj = Path(tempfile.mkdtemp(prefix="npc_lab_the_one_"))
    with contextlib.redirect_stdout(io.StringIO()):
        bs = BeingSystem(project_path=proj)
        one = bs.get_or_create_the_one()
    ds = BeingDecisionSystem()
    start = {k: getattr(one, k) for k in ("will_to_live", "luck", "decision_fatigue", "decision_quota_max",
                                          "stamina", "stamina_max", "personality_type")}
    start["skills"], start["goals"] = dict(one.skills), list(one.goals)
    log = []

    async def life():
        for cycle in range(1, cycles + 1):
            row = {"cycle": cycle}
            if one.is_sleeping:
                if not one.process_sleep():
                    row["decision"] = "asleep"
                    log.append({**row, **_state(one)})
                    continue
                row["woke"] = True
            one.regenerate_stamina()
            change = one.calculate_will_to_live_change({"decisions_made": 0, "pain": one.pain,
                                                        "pleasure": one.pleasure})
            one.will_to_live = max(0.0, min(100.0, one.will_to_live + change))
            try:
                r = await ds.make_decision(one)
                d, ex = r["decision_type"], r["experience"]
                one.pleasure, one.pain = one.calculate_pleasure_pain(
                    personality=one.personality, goals=one.goals, experience=ex)
                if ex.get("type") == "positive":
                    one.will_to_live = min(100.0, one.will_to_live + ex.get("intensity", 0.0) * 2.0)
                if d == "learn_skill" and not ex.get("stamina_depleted") and one.skills:
                    one.learn_skill(list(one.skills)[0], "cognitive", level_increase=1.0)
                if d == "record_memory":
                    one.record_memory(f"Cycle {cycle}: {ex.get('description', d)}", "experience")
                row.update(decision=d, said=ex.get("description"), quality=ex.get("quality"),
                           exhausted=bool(ex.get("stamina_depleted")))
            except ValueError as exc:
                if "fatigue" in str(exc).lower():
                    one.enter_sleep()
                    row["decision"] = "must_sleep"
                else:
                    row["decision"] = "blocked"
            log.append({**row, **_state(one)})

    with contextlib.redirect_stdout(io.StringIO()):
        asyncio.run(life())
    counts = Counter(r["decision"] for r in log)
    said = Counter(r.get("said") for r in log if r.get("said"))
    zero = next((r["cycle"] for r in log if r["stamina"] <= 0.01), None)
    return {"seed": seed, "cycles": cycles, "start": start, "log": log, "counts": dict(counts),
            "said": dict(said), "final": {**_state(one), "skills_dict": dict(one.skills),
                                          "memories_text": [m["content"] for m in one.memories],
                                          "dead": one.check_death()},
            "stamina_zero_at": zero, "rest_unlocks_below": 80.0,
            "will_min": min(r["will"] for r in log), "will_max": max(r["will"] for r in log),
            "waft_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                          capture_output=True, text=True).stdout.strip()}


def _state(one) -> dict:
    return {"will": round(one.will_to_live, 2), "stamina": round(one.stamina, 2),
            "stamina_max": round(one.stamina_max, 2), "pleasure": round(one.pleasure, 3),
            "pain": round(one.pain, 3), "skills": len(one.skills), "memories": len(one.memories),
            "asleep": bool(one.is_sleeping), "fatigue": one.decision_fatigue}



def render_plane_clip(run: dict, pack: dict, path: Path, per_cycle: int = 6, seed: int = 4) -> dict:
    """TheOne on an endless white plane: the egg hatches, then one beat per cycle showing what WAFT logged.
    1280x720, 24 fps. Everything the readout says comes from the run's log."""
    rng = random.Random(seed)
    sprite_rot, sprite_walk = pack["rot"], pack["walk"]
    W2, H2 = LW, LH
    cx, cy = W2 // 2, int(H2 * 0.72)                       # low enough that TheOne's head clears the readout
    fade = Image.new("L", (W2, H2), 0)                      # white mist toward every edge: no walls, no horizon
    fd = ImageDraw.Draw(fade)
    for k in range(40):
        a = int(255 * (k / 39) ** 1.6)
        rx, ry = int(W2 * 0.75 * (1 - k / 40)) + 40, int(H2 * 0.85 * (1 - k / 40)) + 20
        fd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=255 - a)
    mist = Image.new("RGB", (W2, H2), (246, 246, 243))

    def plane(cam_u, cam_v):
        img = Image.new("RGB", (W2, H2), (246, 246, 243))
        d = ImageDraw.Draw(img)
        base_u, base_v = math.floor(cam_u), math.floor(cam_v)
        for k in range(-16, 17):
            for axis in (0, 1):
                pts = []
                for t in (-16, 16):
                    u = base_u + (k if axis == 0 else t) - cam_u
                    v = base_v + (t if axis == 0 else k) - cam_v
                    pts.append((cx + (u - v) * TW / 2, cy + (u + v) * TH / 2))
                d.line(pts, fill=(222, 222, 216), width=1)
        return Image.composite(mist, img, fade)

    pos = [0.0, 0.0]
    target = [0.0, 0.0]
    cam = [0.0, 0.0]
    facing = "south"
    floaters = []                                          # (text, colour, born frame)
    frames_out = []
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(path)],
        stdin=subprocess.PIPE)
    f_hud, f_float, f_big = font(26), font(26), font(40)
    log = run["log"]
    start = run["start"]

    def chip(d, x, y, text, f, fg=(255, 255, 255), bg=(24, 22, 32)):
        w_ = d.textlength(text, font=f)
        d.rounded_rectangle([x - w_ / 2 - 14, y - 20, x + w_ / 2 + 14, y + 20], radius=10, fill=bg)
        d.text((x, y), text, font=f, fill=fg, anchor="mm")
        return w_ + 28

    def hud(d, row):
        """One clean row of dark chips and a stamina bar under it (CT: the text "overlaps ... hard to read")."""
        vals = [f"CYCLE {row['cycle'] if row else 0}", f"WILL {(row['will'] if row else start['will_to_live']):.0f}",
                f"SKILLS {row['skills'] if row else 0}", f"MEMORIES {row['memories'] if row else 0}"]
        widths = [d.textlength(v, font=f_hud) + 28 for v in vals]
        x = W / 2 - (sum(widths) + 12 * 3) / 2
        for v, w_ in zip(vals, widths):
            chip(d, x + w_ / 2, 84, v, f_hud)
            x += w_ + 12
        st = row["stamina"] if row else start["stamina"]
        frac = max(0.0, min(1.0, st / start["stamina_max"]))
        x0, x1, y0 = W / 2 - 200, W / 2 + 200, 118
        d.rounded_rectangle([x0, y0, x1, y0 + 30], radius=10, fill=(24, 22, 32))
        col = (90, 220, 120) if frac > 0.4 else (255, 200, 60) if frac > 0.1 else (235, 60, 60)
        if frac > 0.01:
            d.rounded_rectangle([x0 + 4, y0 + 4, x0 + 4 + (x1 - x0 - 8) * frac, y0 + 26], radius=7, fill=col)
        d.text((W / 2, y0 + 15), "STAMINA 0" if frac <= 0.01 else "STAMINA", font=font(18),
               fill=(255, 255, 255), anchor="mm")

    def draw_being(canvas, i, moving, sleepy, exhausted, scale=1.0):
        spr = sprite_walk[facing][(i // 3) % len(sprite_walk[facing])] if moving else sprite_rot[facing]
        scale *= 2                                         # big enough to read on a phone
        spr = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))), Image.NEAREST)
        if sleepy:
            spr = Image.blend(Image.new("RGBA", spr.size, (40, 40, 70, 0)), spr, 0.65)
        fx, fy = cx + (pos[0] - cam[0] - (pos[1] - cam[1])) * TW / 2, cy + (pos[0] - cam[0] + pos[1] - cam[1]) * TH / 2
        bob = int(math.sin(i / 2) * 1) if exhausted and not moving else 0
        d = ImageDraw.Draw(canvas)
        d.ellipse([fx - 20, fy - 6, fx + 20, fy + 6], fill=(205, 205, 198))
        ax, ay = feet(spr)
        canvas.paste(spr, (int(fx - ax), int(fy - ay + bob)), spr)
        box = spr.getbbox() or (0, 0, 0, 0)
        return int(fx), int(fy - ay + box[1])

    # 1. the egg (about 2.5 s)
    n_egg = int(2.6 * FPS)
    for i in range(n_egg):
        t = i / n_egg
        canvas = plane(0, 0).convert("RGBA")
        d = ImageDraw.Draw(canvas)
        shell, ink = (238, 232, 214), (40, 36, 48)
        ex, ey = cx, cy
        d.ellipse([ex - 28, ey - 8, ex + 28, ey + 8], fill=(205, 205, 198))
        if t < 0.6:
            wob = int(math.sin(i * 1.4) * (1 + 5 * t)) if t > 0.2 else 0
            d.ellipse([ex - 26 + wob, ey - 68, ex + 26 + wob, ey], fill=shell, outline=ink, width=3)
            for sx, sy in ((-10, -46), (8, -30), (-4, -18), (12, -54), (-14, -26)):
                d.rectangle([ex + sx + wob, ey + sy, ex + sx + wob + 2, ey + sy + 2], fill=(170, 150, 110))
            if t > 0.35:
                k = int((t - 0.35) / 0.25 * 7)
                pts = [(ex - 24 + j * 7 + wob, ey - 36 + (5 if j % 2 else -5)) for j in range(k + 1)]
                if len(pts) > 1:
                    d.line(pts, fill=ink, width=2)
        else:
            p = (t - 0.6) / 0.4
            lift = p * 200
            d.chord([ex - 26, ey - 68 - lift, ex + 26, ey - lift], 180, 360, fill=shell, outline=ink, width=3)
            draw_being(canvas, i, False, False, False, scale=max(0.05, back_out(min(1, p * 2.2))))
            d.chord([ex - 26, ey - 68, ex + 26, ey], 0, 180, fill=shell, outline=ink, width=3)
        big = canvas.convert("RGB").resize((W, H), Image.NEAREST)
        bd = ImageDraw.Draw(big)
        hud(bd, None)
        if t > 0.7:
            chip(bd, W / 2, 190, "THE ONE", f_big, fg=(255, 214, 110))
        ff.stdin.write(big.tobytes())

    # 2. one beat per cycle
    stamina_zero_flash = None
    for row in log:
        dec = row["decision"]
        if dec == "explore":
            ang = rng.uniform(0, 2 * math.pi)
            target = [pos[0] + math.cos(ang) * 2.5, pos[1] + math.sin(ang) * 2.5]
        f0 = len(frames_out)
        label = {"learn_skill": ("+1 SKILL?", (255, 214, 110)), "record_memory": ("Recorded a memory", (150, 200, 255)),
                 "explore": ("discovered opportunities" if not row.get("exhausted") else "missed opportunities",
                             (200, 255, 200)),
                 "must_sleep": ("out of decisions: sleep", (200, 190, 255)), "asleep": ("Z z z", (200, 190, 255))}.get(dec)
        if label:
            text = f"{label[0]}  (skills: {row['skills']})" if dec == "learn_skill" else label[0]
            floaters = [(text, label[1], f0)]               # one label at a time: the newest

        if row["stamina"] <= 0.01 and stamina_zero_flash is None:
            stamina_zero_flash = f0
        for k in range(per_cycle):
            i = f0 + k
            frames_out.append(i)
            moving = dec == "explore" and math.hypot(target[0] - pos[0], target[1] - pos[1]) > 0.05
            if moving:
                du, dv = target[0] - pos[0], target[1] - pos[1]
                step = min(1.0, 0.45)
                pos[0] += du * step
                pos[1] += dv * step
                facing = facing8(du, dv)
            cam[0] += (pos[0] - cam[0]) * 0.25
            cam[1] += (pos[1] - cam[1]) * 0.25
            canvas = plane(cam[0], cam[1]).convert("RGBA")
            hx, hy = draw_being(canvas, i, moving, dec in ("asleep", "must_sleep"), row.get("exhausted", False))
            big = canvas.convert("RGB").resize((W, H), Image.NEAREST)
            bd = ImageDraw.Draw(big)
            if row.get("exhausted") or row["stamina"] <= 0.01:
                for j in range(2):                         # sweat
                    sx, sy = hx * 2 + 50 + j * 18, hy * 2 + 20 + ((i * 3 + j * 9) % 30)
                    bd.ellipse([sx - 4, sy - 6, sx + 4, sy + 4], fill=(120, 190, 255), outline=(30, 60, 120))
            fy2 = int((cy + (pos[0] - cam[0] + pos[1] - cam[1]) * TH / 2) * 2)
            for text, col, born in floaters:
                age = i - born
                if 0 <= age < 14:                          # under the feet, so it never meets the readout
                    chip(bd, hx * 2, fy2 + 34 + min(age, 3) * 2, text, f_float, fg=col)
            if stamina_zero_flash is not None and 0 <= i - stamina_zero_flash < 36:
                chip(bd, W / 2, 190, "STAMINA 0", f_big, fg=(255, 90, 90))
            hud(bd, row)
            ff.stdin.write(big.tobytes())
        floaters = [f for f in floaters if len(frames_out) - f[2] < 18]
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")
    return {"seconds": round((n_egg + len(frames_out)) / FPS, 2), "egg_seconds": round(n_egg / FPS, 2),
            "per_cycle_seconds": per_cycle / FPS}


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--npcs", type=int, default=8)
    ap.add_argument("--ticks", type=int, default=240)
    ap.add_argument("--iso", action="store_true", help="the isometric episode, with Pixel Lab sprites and tiles")
    ap.add_argument("--the-one", action="store_true", help="WAFT's first Being alone on a white plane (episode 4)")
    args = ap.parse_args()
    out = HERE / "runs" / f"seed{args.seed}"
    out.mkdir(parents=True, exist_ok=True)
    if args.iso:
        return main_iso(args, out)
    if args.the_one:
        return main_the_one(seed=4, cycles=100)

    print("1/5 running WAFT's town")
    run = run_harness(args.seed, args.npcs, args.ticks)
    print("2/5 asking WAFT's PDF builder for a PDF")
    m = measure(run, probe_waft_pdf())
    for line in m["headlines"]:
        print("     ", line)
    print("3/5 drawing sprites and the world")
    sprites = {c["id"]: make_sprites(c) for c in run["cast"]}
    world, credits = make_world()
    print("4/5 rendering the video")
    stills = render(run, m, world, sprites, out)
    print("5/5 writing the PDF")
    made_by = write_pdf(run, m, sprites, credits, stills, out)
    (out / "run.json").write_text(json.dumps({**run, "measured": m, "pdf_made_by": made_by}, indent=1, default=str))
    print(f"done: {out}/video.mp4  {out}/report.pdf  {out}/cover.png  {out}/run.json")


THE_ONE = {"id": "the_one", "name": "TheOne", "genome": hashlib.sha256(b"waft:the_one:v2").hexdigest(),
           "prompt": "a small child-sized spirit in a simple white hooded robe with gold trim, glowing gold face, "
                     "big dark eyes"}


def main_the_one(seed: int, cycles: int):
    out = HERE / "runs" / "the_one"
    out.mkdir(parents=True, exist_ok=True)
    print(f"1/3 TheOne lives {cycles} cycles (WAFT's own loop)")
    run = run_the_one(seed, cycles)
    print("2/3 Pixel Lab sprite (cached after the first time)")
    pack = pixellab_cast([dict(THE_ONE)])["sprites"]["the_one"]
    print("3/3 the white plane")
    run["render"] = render_plane_clip(run, pack, out / "plane.mp4", seed=seed)
    (out / "run.json").write_text(json.dumps(run, indent=1, default=str))
    print(f"done: {out}/plane.mp4  {out}/run.json   {run['counts']}")


def main_iso(args, flat_out: Path):
    out = flat_out / "iso"
    out.mkdir(parents=True, exist_ok=True)
    print("1/6 running WAFT's town")
    run = run_harness(args.seed, args.npcs, args.ticks)
    m = measure(run, probe_waft_pdf())
    flat = {c["id"]: make_sprites(c) for c in run["cast"]}
    world, credits = make_world()
    print("2/6 Pixel Lab: NPCs")
    pls = pixellab_cast(run["cast"])
    print("3/6 Pixel Lab: tiles")
    tiles = pixellab_tiles()
    print("4/6 rendering the isometric video")
    stills, spend = render_iso(run, m, world, flat, pls, tiles, out, flat_out / "video.mp4")
    print("5/6 writing the PDF")
    made_by = write_pdf(run, m, flat, credits, stills, out, extra_html=iso_pdf_section(run, pls, spend),
                        title=f"NPC Lab, seed {run['seed']}: isometric", rerun=" --iso")
    print("6/6 saving the recording")
    (out / "run.json").write_text(json.dumps({**run, "measured": m, "pixellab": spend, "pdf_made_by": made_by},
                                             indent=1, default=str))
    print(f"done: {out}/video.mp4  {out}/report.pdf  {out}/cover.png")


if __name__ == "__main__":
    main()
