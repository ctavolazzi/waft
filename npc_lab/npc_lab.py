#!/usr/bin/env python3
"""
NPC Lab: one file that makes WAFT run a town of NPCs, then turns what the
harness actually did into a PDF you can read and a video you can watch.

    python npc_lab/npc_lab.py --seed 7 --npcs 8 --ticks 240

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

def run_harness(seed: int, n: int, ticks: int) -> dict:
    """Run WAFT's town and record what it does. No behaviour is added here."""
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
    frames, conversations, seen = [], [], {}

    def snapshot() -> dict:
        return {c["id"]: [round(world.agents[c["id"]].position["x"], 2),
                          round(world.agents[c["id"]].position["y"], 2),
                          manager.active_conversations.get(c["id"])] for c in cast}

    async def go():
        frames.append(snapshot())
        for tick in range(1, ticks + 1):
            await world.tick()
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
    return {"seed": seed, "ticks": ticks, "probe": probe_result, "cast": cast,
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
    lines = wrap(d, text, f, W - 160)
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


def write_pdf(run: dict, m: dict, sprites: dict, credits: dict, stills: list[Path], out: Path) -> str:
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
<h1>NPC Lab, seed {run['seed']}</h1>
<p class="meta">WAFT commit {run['waft_commit']} · {len(run['cast'])} NPCs · {run['ticks']} ticks · made by npc_lab/npc_lab.py</p>
<h2>What happened</h2>
<ul class="big">{''.join(f'<li>{line}</li>' for line in m['headlines'])}</ul>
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
<p>Run it again: <code>python npc_lab/npc_lab.py --seed {run['seed']} --npcs {len(run['cast'])} --ticks {run['ticks']}</code></p>
"""
    target = out / "report.pdf"
    if pdf["ok"]:
        from waft.document_builder import DocumentBuilder
        DocumentBuilder.lab_notes(title=f"NPC Lab, seed {run['seed']}", content=html).save(target)
        return "waft.DocumentBuilder"
    from weasyprint import HTML
    HTML(string=html).write_pdf(str(target))
    return "weasyprint"


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--npcs", type=int, default=8)
    ap.add_argument("--ticks", type=int, default=240)
    args = ap.parse_args()
    out = HERE / "runs" / f"seed{args.seed}"
    out.mkdir(parents=True, exist_ok=True)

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


if __name__ == "__main__":
    main()
