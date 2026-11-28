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

import json
import os
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
EPISODE = int(sys.argv[1]) if len(sys.argv) > 1 else 2     # also seeds the body sounds
OUT = HERE / "runs" / f"waft_short_{EPISODE}"
INTRO = HERE / "runs" / "waft_intro" / "video.mp4"
ISO = HERE / "runs" / "seed7" / "iso" / "video.mp4"
KOKORO = Path.home() / ".cache" / "rda" / "kokoro"
W, H, FPS, SR = 1080, 1920, 30, 48000
TOP_H, BAND_Y, BOT_Y = 860, 860, 1060
FONT = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
YELLOW, WHITE, INK = (255, 221, 0), (255, 255, 255), (0, 0, 0)
# the box YouTube Shorts and Instagram Reels both leave clear (npc_lab/safe_zone.py): words stay inside it
CAP_X, CAP_W = 476, 790
VOICE, SPEED = "af_heart", 1.43     # CT: "Slow the speech down slightly ... maybe half"
INTRO_SPEED = 1.48                     # the familiar intro, faster (CT: "snappier ... sped up")
SOUNDS = HERE / "sounds"
SOUNDBOARD = Path(os.environ.get("SOUNDBOARD", HERE.parent.parent / "video-octopus" / "soundboard"))
STICKERS = HERE / "stickers"          # Unsplash photos cut out as stickers (credits in stickers/CREDITS.json)
# a hard cut to a full-screen photo after the line, with its sound (CT: "all of a sudden it cuts to a sad cat
# and the sad violin sound plays")
CUTAWAY = {"and I was unsuccessful.": ("photos/sad_cat.jpg", "violin_short", 1.0)}   # CT: "3 seconds is a long time"
if EPISODE == 3:
    CUTAWAY["knocked it over."] = ("photos/shocked_dog.jpg", "boom", 0.8)
if EPISODE >= 4:
    CUTAWAY = {"Skills: zero.": ("photos/confused_dog.jpg", "bruh", 0.8),
               "It never left 100.": ("photos/tired_dog.jpg", "sad_trombone_short", 1.2)}
# stickers that fly in over the picture on a line
STICKER_ON = {"It gave me one.": "shocked_dog", "Zero conversations.": "confused_dog", "kicks.": "soccer_dog"}
if EPISODE == 3:
    STICKER_ON = {"kicks.": "soccer_dog", "So did they do it?": "confused_dog", "Anyway.": "sad_cat"}
if EPISODE >= 4:
    STICKER_ON = {"Anyway.": "sad_cat"}
if EPISODE == 5:
    # the real memes (CT, 2026-11-28: "you're using stock animal photos instead of popular memes"), from imgflip
    CUTAWAY = {"and I was unsuccessful.": ("memes/sad_pablo_escobar_top.jpg", "sad_violin", 1.0),
               "Skills: zero.": ("memes/hide_the_pain_harold_top.jpg", "bruh", 0.9),
               "Its pain went down.": ("memes/surprised_pikachu.jpg", "crowd_gasp", 1.0)}
    STICKER_ON = {"Anyway.": "memes/roll_safe.jpg"}
# lines spoken in TheOne's own voice: its logged thoughts, read word for word
VOICE_FOR: dict[str, str] = {}
# a long, steady sound sits lower than a hit, so the voice stays on top (CT: the voice louder than the effects)
FX_GAIN = {"typing": -6.0, "drumroll": -3.0, "crickets": -2.0, "dun_dun_dun": -4.0}
# name: (file, start s, length s, peak)
REAL = {
    "explosion": ("Explosion_10.ogg", 0.0, 2.2, 0.9),
    "boom": ("Sonic-boom-massive-sound.ogg", 0.0, 1.3, 0.95),
    "chaching": ("Cash_register.ogg", 0.35, 1.4, 0.7),
    "buzzer": ("Buzzer.wav", 0.0, 1.2, 0.55),
    "airhorn": ("Sound_of_American_Train_Horn_Nathan_Airchime_K5LA.ogg", 0.0, 1.6, 0.8),
    "foghorn": ("Fog_signal_Bremerhaven.ogg", 0.0, 2.0, 0.9),
}

# Short 2 (CT, 2026-11-28: "even snappier ... it doesn't have a whole lot of substance ... give them a
# block to kick around"). Every number in a line is read from a run's own record, never typed in.
FLAT = HERE / "runs" / "seed7" / "video.mp4"
BLOCK = HERE / "runs" / "seed7" / "block" / "town.mp4"
BOXES = HERE / "runs" / "seed7" / "boxes" / "town.mp4"
PLANE = HERE / "runs" / "the_one" / "plane.mp4"
TOP_Y0 = 40                                     # where the plane's crop starts: its readout sits near the top
LIVE_PLANE = HERE / "runs" / "the_one_live" / "plane.mp4"     # the run with Claude as TheOne's brain
WORLD = HERE / "runs" / "the_one_live" / "world.mp4"         # TheOne's 3D world (npc_lab/world3d/render.js)
GAMEPLAY = WORLD if EPISODE == 5 and WORLD.exists() else LIVE_PLANE if EPISODE == 5 else PLANE if EPISODE >= 4 else BOXES if EPISODE == 3 else BLOCK


def intro_beats() -> list:
    """The same every video (CT: "I do like that it's like a familiar intro"); his words."""
    return [
        ("This is WAFT.", ("intro", 1.0, 150), ["boom"], [], "on", {"WAFT"}),
        ("WAFT hatches agents from an egg", ("intro", 12.6, 150), ["crack"], ["pop"], "on", {"egg"}),
        ("and levels them up to AI demigod.", ("intro", 30.0, 300), ["suspense" if EPISODE >= 5 else "riser"],
         ["airhorn"], "on", {"demigod."}),
        ("I built it on an ancient MacBook to test local AI,", ("intro", 37.0, 150), ["whoosh"], [], "on",
         {"ancient"}),
        ("and I was unsuccessful.", ("intro", 53.0, -1), ["scratch"], ["bruh"], "off", {"unsuccessful."}),
        ("So now I test it in public.", ("boxes" if EPISODE >= 3 else "block", 6.0, 301), ["boom"], [], "on",
         {"public."}),
    ]


def build_beats_3() -> list:
    """Episode 3 (CT, 2026-11-28): "Last video I told my WAFT agents to kick around a box. This time, I told
    them to... stack two boxes?" and "Explain how this is being simulated in technically accurate detail but
    also brainrotted". Every claim below is what the code does; every number is read from the run."""
    run = json.loads((HERE / "runs" / "seed7" / "boxes" / "run.json").read_text())
    s_ = run["summary"]
    cur = s_["curiosity"]
    stacks = [e for e in s_["events"] if e["what"] == "stacked"]
    knocks = [e for e in s_["events"] if e["what"] == "knocked"]
    say = lambda n: NUMBER_WORDS.get(n, str(n))
    stack_t = stacks[0]["tick"] * 3 / 24 + 0.5 if stacks else 30.0
    # the hook first: the new task in the first seconds, on the stack itself (CT: the hook came at 15.6 s)
    # the hook in CT's format (2026-11-28): "I had my agents do X and you'll never guess what ..."
    before = stack_t - 1.6                       # a moment before the stack: the tease mustn't show the answer
    beats = [("I had my agents stack two boxes, and you'll never guess what happened.", ("boxes", before, 301, "hold"),
              ["boom"], [], "on", {"stack", "two", "never", "guess"})] + intro_beats() + [
        ("Last video, I told my agents to kick around a box.", ("block", 20.0, 301), ["@small"], [], "on",
         {"box."}),
        ("Every tick, each agent loops. Observe. Decide. Act. Reflect.", ("boxes", 10.0, 301), ["@small"],
         ["@sting"], "on", {"Observe.", "Decide.", "Act.", "Reflect."}),
        ("Decide is a dice roll. Curiosity over point six? Twenty percent chance to explore.", ("boxes", 14.0, 150),
         ["@small"], ["@sting"], "on", {"dice", "six?", "explore."}),
        ("Explore? Walk thirty percent closer to a box.", ("boxes", 18.0, 150), ["@small"], [], "on",
         {"thirty"}),
        ("Within four units? Kick.", ("boxes", 21.0, 301), [], ["@big"], "on", {"kick."}),
        ("Boxes lose fifteen percent speed per tick.", ("boxes", 23.0, 150), ["@small"],
         [], "on", {"fifteen"}),
        ("Fast box hits still box? Stack. My rule, not theirs.", ("boxes", 25.0, 301), [], ["@big"], "on",
         {"Stack.", "rule,"}),
        ("So did they do it?", ("boxes", 30.0, 301), ["@small"], [], "on", {"it?"}),
        (f"{run['ticks']} ticks. {s_['kicks']} kicks.", ("boxes", 34.0, 301), ["@big"], [], "on",
         {f"{s_['kicks']}"}),
    ]
    if stacks:
        st = stacks[0]
        beats.append((f"{say(len(stacks)).capitalize()} stack{'s' if len(stacks) != 1 else ''}. Tick {st['tick']}.",
                      ("boxes", st["tick"] * 3 / 24 + 0.5, 301, "hold"), ["@big"], [], "on", {"stack.", "stacks."}))
        if cur.get(st["who"], 1) <= 0.6:
            beats.append((f"By {st['who']}. Who can't even explore.",
                          ("boxes", st["tick"] * 3 / 24 + 0.5, 301, "hold"), [], ["@sting"], "on", {st["who"] + "."}))
        later = [k for k in knocks if k["tick"] >= st["tick"]]
        if later:
            k = later[0]
            most = max(cur, key=cur.get) == k["who"]
            beats.append((f"{say(k['tick'] - st['tick']).capitalize()} ticks later, {k['who']}"
                          f"{', the most curious one,' if most else ''} knocked it over.",
                          ("boxes", k["tick"] * 3 / 24 - 0.2, 301), [], [], "off", {k["who"] + ",", "over."}))
    else:
        beats.append(("Zero stacks.", ("boxes", 30.0, 301), [], ["@sting"], "off", {"Zero"}))
    # every number slams onto the picture as it's said, with a hit (CT: "we lost a lot of its brain rot quality")
    STAMPS.update({
        "Every tick, each agent loops. Observe. Decide. Act. Reflect.": ["TICK", "OBSERVE", "DECIDE", "ACT", "REFLECT"],
        "Decide is a dice roll. Curiosity over point six? Twenty percent chance to explore.":
            ["random.random()", "CURIOSITY > 0.6", "20%"],
        "Explore? Walk thirty percent closer to a box.": ["EXPLORE", "30%"],
        "Within four units? Kick.": ["< 4 UNITS", "KICK!"],
        "Boxes lose fifteen percent speed per tick.": ["-15%", "PER TICK"],
        "Fast box hits still box? Stack. My rule, not theirs.": ["FAST + STILL", "STACK", "MY RULE"],
        f"{run['ticks']} ticks. {s_['kicks']} kicks.": [str(run["ticks"]), str(s_["kicks"])],
    })
    if stacks:
        STAMPS[f"{say(len(stacks)).capitalize()} stack{'s' if len(stacks) != 1 else ''}. Tick {stacks[0]['tick']}."] = \
            [str(len(stacks)), f"TICK {stacks[0]['tick']}"]
    beats += [
        ("No plan. Just dice and friction.", ("boxes", 40.0, 301), ["@small"], [], "on",
         {"dice", "friction."}),
        ("Give my agents their next task. Comment below.", ("boxes", 44.0, 301), ["@big"], [], "on",
         {"task.", "Comment"}),
        ("My novel, Surviving the Singularity. Link in my bio.", ("book", 0, 0), ["chaching"], [], "on",
         {"Surviving", "Singularity."}),
        ("Anyway.", ("black", 0, 0), [], ["foghorn"], "off", {"Anyway."}),
        # a sign-off never used before (videos/waft-series.md in _workbench keeps the list)
        ("Thank you for watching, and watch out for the Beatles.", ("boxes", 46.0, 301), ["@small"], [], "on",
         {"Beatles."}),
    ]
    return beats


def build_beats_4() -> list:
    """Episode 4, revised 2026-11-28 after CT's "still too all over the place": one storyline as a chain of
    questions (why zero skills? can it rest? can it reach demigod?), a short intro that says what WAFT is, and a
    sound with a meaning on each beat. The agent is WAFT's own first Being, TheOne, run with WAFT's own loop.
    Every number is read from runs/the_one/run.json."""
    r = json.loads((HERE / "runs" / "the_one" / "run.json").read_text())
    c, said, fin = r["counts"], r["said"], r["final"]
    say = lambda n: NUMBER_WORDS.get(n, str(n))
    at = lambda cycle: 2.6 + (cycle - 1) * 6 / 24         # where a cycle starts in the clip (after the egg)
    first = lambda d: next(x["cycle"] for x in r["log"] if x["decision"] == d)
    tries, learned, zero_at = c.get("learn_skill", 0), said.get("Learned a new skill", 0), r["stamina_zero_at"]
    below = int(r["rest_unlocks_below"])
    assert fin["skills"] == 0 and "rest" not in c and r["will_min"] == r["will_max"] == 100, "the script no longer fits the run"
    L = {
        "hook": f"My AI tried to learn a skill {tries} times. It has {say(fin['skills'])} skills. Why?",
        "dice": "Every cycle it rolls dice: learn, explore, or remember.",
        "logged": f"It picked learn {tries} times. WAFT logged, learned a new skill, {learned} times.",
        "why": "Why? WAFT only levels up skills you already have. It was born with none.",
        "worse": f"It gets worse. Stamina hit zero at cycle {zero_at}. Can it rest?",
        "rest": f"Rest only unlocks when its will to live drops below {below}. It never left 100.",
        "matters": "Smart AI doesn't matter if the rules around it are broken. That's a harness. "
                   "That's what I'm fixing, in public.",
        "next": "Next video, I give it one skill. Can it reach demigod? Comment what it should learn.",
    }
    beats = [
        (L["hook"], ("plane", at(first("learn_skill")) + 0.1, 150, "hold"), ["scratch"], [], "off", {str(tries), "Why?"}),
        ("This is WAFT.", ("intro", 1.0, 150), ["boom"], [], "on", {"WAFT"}),
        ("My harness: the rules an AI agent lives by.", ("intro", 3.0, 150), [], [], "on", {"harness:", "rules"}),
        ("I hatch agents from an egg and try to level them up to demigod.", ("intro", 30.0, 300), ["crack"],
         ["airhorn"], "on", {"egg", "demigod."}),
        ("So I hatched one. Alone. On an infinite white plane.", ("plane", 0.5, 150), ["crack"], ["crickets"], "off",
         {"one.", "Alone."}),
        (L["dice"], ("plane", at(2), 150), [], [], "on", {"dice:"}),
        (L["logged"], ("plane", at(first("learn_skill")), 150), [], [], "on", {str(tries), str(learned)}),
        (f"Skills: {say(fin['skills'])}.", ("plane", at(12), 150), [], [], "off", {f"{say(fin['skills'])}."}),
        (L["why"], ("plane", at(20), 150), ["whoosh"], [], "on", {"Why?", "none."}),
        (L["worse"], ("plane", at(zero_at) - 1.2, 150), ["dun_dun_dun"], [], "on", {"worse.", "zero", "rest?"}),
        (L["rest"], ("plane", at(zero_at) + 2, 150), [], [], "off", {"100."}),
        (L["matters"], ("plane", at(60), 150), ["boom"], ["applause"], "on",
         {"rules", "broken.", "harness.", "public."}),
        (L["next"], ("plane", at(70), 150), ["level_up"], [], "on", {"one", "demigod?", "Comment"}),
        ("My novel, Surviving the Singularity. Link in my bio.", ("book", 0, 0), ["chaching"], [], "on",
         {"Surviving", "Singularity."}),
        ("Anyway.", ("black", 0, 0), [], ["metal_pipe"], "off", {"Anyway."}),
        ("Thank you for watching, and don't be afraid of snakes.", ("plane", at(80), 150), [], ["pop"], "on",
         {"snakes."}),
    ]
    STAMPS.update({
        L["hook"]: [f"{tries} TRIES", f"{fin['skills']} SKILLS", "WHY?"],
        L["dice"]: ["LEARN", "EXPLORE", "REMEMBER"],
        L["logged"]: [str(tries), '"Learned a new skill"', f"x{learned}"],
        f"Skills: {say(fin['skills'])}.": ["SKILL ISSUE"],
        L["why"]: ["ERROR", "Task failed successfully"],
        L["worse"]: ["IT GETS WORSE", "STAMINA 0", "REST?"],
        L["rest"]: [f"WILL < {below}", "WILL 100"],
        L["matters"]: ["BROKEN RULES", "HARNESS", "IN PUBLIC"],
        L["next"]: ["1 SKILL?", "DEMIGOD?", "COMMENT"],
    })
    STAMP_SOUND.update({L["dice"]: "pop", L["logged"]: "correct", f"Skills: {say(fin['skills'])}.": "wrong",
                        L["why"]: "error", L["rest"]: "pop", L["worse"]: "heartbeat"})
    return beats

def build_beats_5() -> list:
    """Episode 5, revised (CT, 2026-11-28: "the ad feels out of place ... a few things that are confusing ... no
    stakes ... no coverage of current events or what the top labs are doing ... not using popular memes").
    The peg: "Can LLMs Improve Their Own Harness?" (Amazon, TU Dresden, Uni Hannover; covered by TokenPost and
    CryptoBriefing, Nov 2026): harnesses a model revised alone didn't carry their gains to new games, and
    human-guided ones did better. So the stakes: CT is the human; can he level a harness up in public? The run
    is Claude as TheOne's brain (npc_lab/the_one_live.py). Memes are the formats (Always Has Been, Drake, This
    Is Fine) drawn with WAFT's own sprites. Every number is read from runs/the_one_live/log.json."""
    import scenes_5 as sc
    log = sc.log()
    said = sum(1 for r in log if r.get("waft_said") == "Learned a new skill")
    assert said == 14 and not log[-1]["after"]["skills"], "the script no longer fits the run"
    assert all(r["after"]["will"] == 100 for r in log), "the script says will never moved"
    cmds = ["$ python npc_lab/the_one_live.py new",
            '$ python npc_lab/the_one_live.py act explore "' + sc.sentence(1, "I just hatched") + '"',
            '$ python npc_lab/the_one_live.py act learn_skill "' + sc.sentence(18, "If I burn") + '"',
            "$ python npc_lab/the_one_live.py render",
            "$ python npc_lab/waft_short.py 5"]
    S = lambda name, **ctx: ("scene", name, ctx)
    L = {
        "study": "Amazon researchers say AI can't fix its own harness.",
        "hook": "So I put a real AI inside mine, and you'll never guess what happened.",
        "jar": "An AI model is a brain in a jar. The harness is its body.",
        "labs": "Every big lab is racing to build one.",
        "human": "And the study found harnesses got better when a human helped.",
        "me": "So I'm the human. Can a broke guy level one up, in public?",
        "plug": "Round one: I gave WAFT a real brain, Claude. One goal: level up.",
        "learn": "It tried to learn. WAFT said, learned a new skill. Fourteen times.",
        "zero": "Skills: zero.",
        "always": "Learning in WAFT? Fake. Always has been.",
        "rest": "So it tried to rest. WAFT said no. Too happy to rest.",
        "plan": "So it locked in and made a plan.",
        "drake": "Break itself on purpose. If it hurts, maybe it can rest.",
        "burn": "Cycle after cycle, it crashed out on purpose.",
        "zeroed": "Zero.",
        "filed": "And WAFT called it...",
        "positive": "a positive experience.",
        "pain": "Its pain went down.",
        "camus": "Camus said one must imagine Sisyphus happy.",
        "hardcoded": "WAFT hard-coded it.",
        "bug": "But if nothing can go wrong, nothing gets learned. That's the bug.",
        "made": "Oh, and the same AI edited this video.",
        "next": "Round two, I fix it. Top comment picks its first test.",
        "book": "This is the change that's coming. I wrote a novel about getting through it. "
                "Surviving the Singularity. Link in my bio.",
    }
    beats = [(L["study"], S("news"), ["record_scratch"], [], "off", {"Amazon", "can't"}),
             (L["hook"], S("hook"), ["suspense"], [], "off", {"real", "never", "guess"})]
    beats += intro_beats()
    beats += [
        (L["jar"], S("jar"), ["pop"], [], "on", {"brain", "jar.", "body."}),
        (L["labs"], S("labs"), ["whoosh"], [], "on", {"racing"}),
        (L["human"], S("human"), ["ding"], [], "on", {"human"}),
        (L["me"], S("human", me=True), ["bruh"], [], "on", {"human.", "broke", "public?"}),
        (L["plug"], S("plug"), ["glitch"], ["magic"], "on", {"Claude.", "level", "up."}),
        (L["learn"], S("counter"), [], [], "on", {"learned", "Fourteen"}),
        (L["zero"], S("counter", final=True), ["wrong"], [], "off", {"zero."}),
        (L["always"], S("always"), [], ["dun_dun_dun"], "off", {"Fake.", "Always"}),
        (L["rest"], S("yelling", left="TheOne: let me rest", right="WAFT: you're too happy"), [], ["buzzer"], "on",
         {"no.", "happy"}),
        (L["plan"], S("plan", thought=sc.sentence(18, "If I burn")), [], [], "on", {"plan."}),
        (L["drake"], S("drake_real", no="Learn a skill", yes="Break myself on purpose"), [], ["vine_boom"], "on",
         {"purpose.", "hurts,"}),
        (L["burn"], S("burn", notes=[sc.sentence(19, "Keep burning"), sc.sentence(21, "Halfway"),
                                     sc.sentence(22, "Pain is barely"), sc.sentence(36, "Next one"),
                                     sc.sentence(37, "This is the one")]),
         ["drumroll"], [], "on", {"crashed", "purpose."}),
        (L["zeroed"], S("collapse"), [], [], "off", {"Zero."}),
        (L["filed"], S("collapse"), [], [], "off", {"called"}),
        (L["positive"], S("fine_real", label="POV: YOUR HARNESS SAYS YOU'RE THRIVING"), ["tada"], ["laugh_track"], "on",
         {"positive"}),
        (L["pain"], S("pain"), [], [], "on", {"pain", "down."}),
        (L["camus"], S("sisyphus"), ["suspense"], [], "on", {"Camus", "Sisyphus", "happy."}),
        (L["hardcoded"], S("sisyphus", code=True), [], ["vine_boom"], "on", {"hard-coded"}),
        (L["bug"], S("rule", lines=[("NOTHING CAN GO WRONG,", WHITE), ("NOTHING GETS LEARNED.", YELLOW)]),
         [], [], "on", {"bug.", "wrong,", "learned."}),
        (L["made"], S("made", commands=cmds), ["glitch"], [], "on", {"edited"}),
        (L["next"], S("comment"), ["level_up"], ["notification"], "on", {"fix", "Top", "comment"}),
        (L["book"], ("book", 0, 0), ["chaching"], [], "on", {"change", "Surviving", "Singularity."}),
        ("Anyway.", ("black", 0, 0), [], ["bonk"], "off", {"Anyway."}),
        ("Thank you for watching, and we'll see you on the flip-flop, clip-clop.", S("outro"), [], ["boing"], "on",
         {"flip-flop,", "clip-clop."}),
    ]
    STAMPS.update({L["learn"]: ["~correct"] * 4, L["plug"]: ["HE'S JUST A LITTLE GUY"],
                   L["burn"]: ["CRASH OUT"], L["zeroed"]: ["-1000 AURA"]})
    STAMP_SOUND.update({L["plug"]: "pop", L["plan"]: "vine_boom", L["burn"]: "glitch", L["zeroed"]: "bruh"})
    # where a stamp sits on each scene, clear of that scene's own words
    STAMP_AT.update({L["plug"]: 360, L["burn"]: 440, L["zeroed"]: 470})
    return beats


def build_beats() -> list:
    if EPISODE == 5:
        return build_beats_5()
    if EPISODE >= 4:
        return build_beats_4()
    if EPISODE >= 3:
        return build_beats_3()
    """(line, (picture, start s, crop x), effects in, effects out, music, yellow words)."""
    flat = json.loads((HERE / "runs" / "seed7" / "run.json").read_text())["measured"]
    blk = json.loads((HERE / "runs" / "seed7" / "block" / "run.json").read_text())["summary"]
    base = json.loads((HERE.parent / "self_improvement_baseline.json").read_text())
    better = json.loads((HERE.parent / "self_improvement_improved.json").read_text())
    passed0, passed1 = sum(x["passed"] for x in base), sum(x["passed"] for x in better)
    q0, q1 = {x["quality"] for x in base}, {x["quality"] for x in better}
    curious = [n for n in blk["by_npc"] if blk["curiosity"][n] > 0.6]       # WAFT lets only these explore
    by_curious = sum(blk["by_npc"][n] for n in curious)
    say = lambda n: NUMBER_WORDS.get(n, str(n))
    # the intro is the same every video (CT: "I do like that it's like a familiar intro"); his words
    beats = [
        ("This is WAFT.", ("intro", 1.0, 150), ["boom"], [], "on", {"WAFT"}),
        ("WAFT hatches agents from an egg", ("intro", 12.6, 150), ["crack"], ["pop"], "on", {"egg"}),
        ("and levels them up to AI demigod.", ("intro", 30.0, 300), ["riser"], ["airhorn"], "on", {"demigod."}),
        ("I built it on an ancient MacBook to test local AI,", ("intro", 37.0, 150), ["whoosh"], [], "on",
         {"ancient"}),
        ("and I was unsuccessful.", ("intro", 53.0, -1), ["scratch"], ["bruh"], "off", {"unsuccessful."}),
        ("So now I test it in public.", ("block", 6.0, 301), ["boom"], [], "on", {"public."}),
    ]
    # the body: its sounds are picked per video (@big, @small, @sting), so no two videos hit the same spots
    beats += [
        ("Last video, I told my agents to kick around a box, and this is what happened.", ("block", 1.0, 301),
         ["@small"], [], "on", {"box,", "happened."}),
        (f"{blk['kicks']} kicks.", ("block", 20.0, 301), ["@big"], [], "on", {str(blk["kicks"])}),
    ]
    if len(curious) >= 2:
        beats.append((f"{curious[0]} and {curious[1]}, the curious ones, did {by_curious}.", ("block", 30.0, 301),
                      ["@small"], ["@sting"], "on", {curious[0], "curious", str(by_curious) + "."}))
    beats += [
        (f"I asked it for {say(flat['asked'])} NPCs.", ("flat", 1.0, -1), ["@small"], [], "on", {say(flat["asked"])}),
        (f"It gave me {say(flat['got'])}.", ("flat", 4.0, -1), [], ["@big"], "off", {say(flat["got"]) + "."}),
        (f"They tried to talk {flat['tried_to_talk']} times.", ("flat", 30.0, -1), ["@small"], [], "on",
         {str(flat["tried_to_talk"])}),
        (f"{say(flat['conversations']).capitalize()} conversations.", ("flat", 33.0, -1), [], ["@sting"], "off",
         {say(flat["conversations"]).capitalize()}),
        ("I also wrote a novel. WAFT didn't.", ("intro", 100.5, 150), ["@small"], ["@big"], "on",
         {"novel.", "didn't."}),
        ("Surviving the Singularity. Available now.", ("book", 0, 0), ["chaching"], [], "on",
         {"Surviving", "Singularity."}),
        ("Anyway.", ("black", 0, 0), [], ["foghorn"], "off", {"Anyway."}),
        ("Give my agents a task.", ("block", 40.0, 301), ["@big"], [], "on", {"task."}),
        ("Comment below what you'd like to see them attempt next.", ("block", 42.0, 301), ["@small"], ["@sting"],
         "on", {"Comment", "next."}),
    ]
    return beats


def world_hud(img: Image.Image, t: float) -> Image.Image:
    """The live run's readout on the 3D strip: the cycle showing at time t, timed as world3d/render.js laid them."""
    import scenes_5 as sc
    log = sc.log()
    secs = json.loads((HERE / "runs" / "the_one_live" / "world.json").read_text())["seconds"]
    row = log[min(len(log) - 1, int((t % secs) / secs * len(log)))]
    a = row["after"]
    d = ImageDraw.Draw(img)
    f = font(30)
    vals = [f"CYCLE {row['cycle']}", f"WILL {a['will']:.0f}", f"SKILLS {len(a['skills'])}"]
    widths = [d.textlength(v, font=f) + 32 for v in vals]
    x = CAP_X - (sum(widths) + 12 * (len(vals) - 1)) / 2
    for v, w_ in zip(vals, widths):
        d.rounded_rectangle([x, 22, x + w_, 70], radius=12, fill=(24, 22, 32))
        d.text((x + w_ / 2, 46), v, font=f, fill=WHITE, anchor="mm")
        x += w_ + 12
    frac = max(0.0, min(1.0, a["stamina"] / a["stamina_max"]))
    x0, x1 = CAP_X - 230, CAP_X + 230
    d.rounded_rectangle([x0, 84, x1, 120], radius=12, fill=(24, 22, 32))
    col = (90, 220, 120) if frac > 0.4 else (255, 200, 60) if frac > 0.1 else (235, 60, 60)
    if frac > 0.01:
        d.rounded_rectangle([x0 + 5, 89, x0 + 5 + (x1 - x0 - 10) * frac, 115], radius=9, fill=col)
    d.text((CAP_X, 102), "ASLEEP" if a["asleep"] else "STAMINA" if frac > 0.01 else "STAMINA 0", font=font(22),
           fill=WHITE, anchor="mm")
    return img


def cutaway_for(line: str):
    """The cutaway for a line: matched on how the line ends, so a line with names or numbers in it still hits."""
    return next((v for k, v in CUTAWAY.items() if line.endswith(k)), None)


STAMP_SOUND: dict[str, str] = {}        # line -> the one sound its stamps make (a sound should mean something)
STAMPS: dict[str, list[str]] = {}       # line -> words that slam onto the picture while it is said
STAMP_AT: dict[str, int] = {}           # line -> the stamp's height on the panel, when not the default


NUMBER_WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven",
                8: "eight", 9: "nine", 10: "ten"}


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
    # an original sad violin: a slow falling minor phrase, bowed (harmonics, vibrato, bow noise) with a room
    notes = [(659.3, 0.45), (622.3, 0.3), (587.3, 0.3), (523.3, 1.0)]        # E5, D#5, D5, C5
    phrase = []
    for k, (f0, sec) in enumerate(notes):
        tt = t_(sec)
        vib = 1 + 0.006 * np.sin(2 * np.pi * 5.6 * tt) * np.minimum(1, tt / 0.25)
        slide = 1 + 0.03 * np.exp(-tt / 0.06) if k else 1
        ph = 2 * np.pi * np.cumsum(f0 * vib * slide) / SR
        tone = sum(np.sin(h * ph) / h ** 1.1 for h in range(1, 12))
        bow = np.minimum(1, tt / 0.08) * np.minimum(1, (sec - tt) / 0.06 + 0.3)
        phrase.append(tone * bow + lowpass(noise(sec), 3000) * 0.03 * bow)
    v = np.concatenate(phrase)
    room = np.zeros(len(v) + int(0.35 * SR))
    for delay, g in ((0.0, 1.0), (0.031, 0.35), (0.047, 0.3), (0.089, 0.22), (0.13, 0.15), (0.21, 0.1)):
        i = int(delay * SR)
        room[i:i + len(v)] += v * g
    b["violin"] = norm(room * np.minimum(1, np.linspace(3, 0, len(room))), 0.8)
    short = []                                          # the same violin, one second: two notes and a sag
    for k, (f0, sec) in enumerate([(659.3, 0.22), (523.3, 0.62)]):
        tt = t_(sec)
        vib = 1 + 0.007 * np.sin(2 * np.pi * 6 * tt)
        sag = 1 - 0.02 * (tt / sec) if k else 1
        ph = 2 * np.pi * np.cumsum(f0 * vib * sag) / SR
        tone = sum(np.sin(h * ph) / h ** 1.1 for h in range(1, 12))
        short.append(tone * np.minimum(1, tt / 0.03) * np.minimum(1, (sec - tt) / 0.05 + 0.2))
    vs = np.concatenate(short)
    wah = []                                             # sad trombone, short: wah, waaah
    for k, (f0, sec, bend) in enumerate([(294, 0.32, 0.0), (262, 0.85, -0.05)]):
        tt = t_(sec)
        ph = 2 * np.pi * np.cumsum(f0 * (1 + bend * tt / sec) * (1 + 0.005 * np.sin(2 * np.pi * 5 * tt))) / SR
        tone = sum(np.sin(h * ph) / h ** 0.9 for h in range(1, 10))
        shape = 0.5 + 0.5 * np.sin(np.pi * np.minimum(1, tt / (sec * 0.9)))
        wah.append(tone * shape * np.minimum(1, tt / 0.03) * np.minimum(1, (sec - tt) / 0.06))
    b["sad_trombone_short"] = norm(np.concatenate(wah), 0.7)
    b["violin_short"] = norm(np.concatenate([vs, np.zeros(int(0.12 * SR))]) * np.r_[np.ones(len(vs)), np.linspace(1, 0, int(0.12 * SR))], 0.8)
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


def phonk_loop(beats: int, bpm: float = 140) -> np.ndarray:
    """An original phonk-style beat: a cowbell riff, a sliding distorted 808, a clap on 3, rolling hats.
    Written here; no sample from any record."""
    spb = 60 / bpm
    total = np.zeros(int(beats * spb * SR) + SR)

    def put(x, at, gain=1.0):
        i = int(at * SR)
        total[i:i + len(x)] += x[:max(0, len(total) - i)] * gain

    def cowbell(f, sec=0.22):
        tt = t_(sec)
        tone = np.sign(np.sin(2 * np.pi * f * tt)) * 0.6 + np.sign(np.sin(2 * np.pi * f * 1.48 * tt)) * 0.4
        return lowpass(tone, 3500) * env(int(sec * SR), 0.001, 0.07)

    def bass(f0, f1, sec):
        ph = 2 * np.pi * np.cumsum(np.linspace(f0, f1, int(sec * SR)) ** 1) / SR
        return np.tanh(np.sin(ph) * 3) * np.minimum(1, t_(sec) / 0.005) * np.exp(-t_(sec) / (sec * 0.9))

    kick = sweep_sine(160, 40, 0.2, 0.4) * env(int(0.2 * SR), 0.001, 0.08)
    clap = np.concatenate([noise(0.012) * 0.6, noise(0.012) * 0.8, noise(0.1)]) * \
        np.concatenate([np.ones(int(0.024 * SR)), np.exp(-t_(0.1) / 0.04)])       # three quick slaps, a tail
    hat = noise(0.025) * env(int(0.025 * SR), 0.0005, 0.006) * 0.3
    riff = [622.3, 622.3, 554.4, 622.3, 740.0, 622.3, 554.4, 466.2]        # D#5 minor-ish, 8 sixteenths a bar
    roots = [77.8, 77.8, 69.3, 92.5]                                       # D#2, D#2, C#2, F#2
    for beat in range(beats):
        at = beat * spb
        bar, pos = divmod(beat, 4)
        if pos in (0, 2) or (pos == 3 and bar % 2):
            put(kick, at, 0.8)
        if pos == 2:
            put(clap, at, 0.5)
        for h in range(4 if bar % 4 == 3 and pos == 3 else 2):              # a hat roll at the end of a phrase
            put(hat, at + h * spb / (4 if bar % 4 == 3 and pos == 3 else 2))
        put(cowbell(riff[(beat * 2) % 8]), at, 0.22)
        put(cowbell(riff[(beat * 2 + 1) % 8]), at + spb / 2, 0.18)
        if pos == 0:
            r = roots[bar % 4]
            put(bass(r, r, spb * 2.6), at, 0.45)
            put(bass(r * 1.5, r, spb * 1.2), at + spb * 2.8, 0.3)            # the slide
    return total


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


NATURAL = 1.1      # Kokoro's own speed setting: near natural, so every sound keeps its full shape


def speak(kokoro, text: str, voice: str = VOICE, speed: float = SPEED) -> np.ndarray:
    """Say it at a natural pace, then speed the whole clip up evenly (CT, 2026-11-28: "the speech is choppy now.
    It needs to be smooth"). Asking Kokoro itself for 1.5x squeezes some sounds to almost nothing, which is what
    sounded choppy. Rubber Band (built into ffmpeg) stretches time evenly and keeps the pitch; soxr does the
    24 to 48 kHz resample cleanly (linear interpolation had added harshness)."""
    samples, rate = kokoro.create(text, voice=voice, speed=min(speed, NATURAL), lang="en-us")
    x = np.asarray(samples, dtype=np.float32)
    tempo = max(1.0, speed / NATURAL)
    chain = (f"rubberband=tempo={tempo:.3f}:pitchq=quality:transients=mixed:detector=soft:formant=preserved,"
             if tempo > 1.001 else "") + f"aresample={SR}:resampler=soxr"
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
                          "-af", chain, "-f", "f32le", "-ac", "1", "-"], input=x.tobytes(),
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).astype(np.float64).copy()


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
    while size > 48 and d.textlength(" ".join(words), font=font(int(size * scale))) > CAP_W:
        size -= 4                                          # shrink to fit the width, pop-in included
    f = font(int(size * scale))
    widths = [d.textlength(w_ + " ", font=f) for w_ in words]
    x = CAP_X - sum(widths) / 2
    y = BAND_Y + 100
    for k_, (w_, wd, orig) in enumerate(zip(words, widths, text.split())):
        # three colours at once (the format): key words yellow, the rest alternating white and cyan
        col = YELLOW if orig in yellow or orig.strip(".,?") in yellow else (WHITE, (90, 230, 255))[k_ % 2]
        d.text((x, y), w_, font=f, fill=col, anchor="lm", stroke_width=12, stroke_fill=INK)
        x += wd


BOOK_COVER = STICKERS / "book_cover.jpg"    # CT's real cover, from ctavolazzi/survivingthesingularity


def book_card(i: int) -> Image.Image:
    """The real book cover slamming in (CT: "Add the image of surviving the singularity"). No web address on
    screen or in the voice (CT, 2026-11-28): the link goes on the post or the profile."""
    img = Image.new("RGB", (W, TOP_H), (24, 22, 30))
    cover = Image.open(BOOK_COVER).convert("RGB")
    k = lab_back_out(min(1.0, i / 7))
    h = int((TOP_H - 320) * max(0.05, k))                 # the cover's own title stays inside the safe box
    cv = cover.resize((max(1, int(cover.width * h / cover.height)), max(1, h)), Image.LANCZOS)
    tilt = (1 - min(1.0, i / 7)) * -8
    shadow = Image.new("RGBA", (cv.width + 40, cv.height + 40), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([24, 24, cv.width + 24, cv.height + 24], fill=(0, 0, 0, 170))
    framed = shadow.copy()
    framed.paste(cv, (10, 10))
    framed = framed.rotate(tilt, expand=True, resample=Image.BICUBIC)
    img.paste(framed, (CAP_X - framed.width // 2, 565 - framed.height // 2), framed)
    return img


def lab_back_out(t: float) -> float:
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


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
    # real recordings from the soundboard (CT: "it's not using like popular sounds ... coded sounds instead of
    # sounds from the soundboard"): every sound on the board by its own name, and the familiar names pointed at
    # the real ones. Credits: video-octopus/soundboard/CREDITS.md (Freesound CC0 unless it says otherwise).
    if SOUNDBOARD.exists():
        catalog = json.loads((SOUNDBOARD / "catalog.json").read_text())
        for c_ in catalog:
            if c_["kind"] == "recording":
                bank[c_["id"]] = load_audio(SOUNDBOARD / c_["file"])
        for name, real in {"boom": "vine_boom", "scratch": "record_scratch", "bruh": "bruh", "airhorn": "airhorn",
                           "crack": "egg_crack", "pop": "pop", "whoosh": "whoosh", "buzzer": "wrong",
                           "ding": "correct", "chaching": "cash_register", "crickets": "crickets",
                           "sad_trombone_short": "sad_trombone", "glitch": "glitch", "bonk_s": "bonk",
                           "explosion": "explosion"}.items():
            if real in bank:
                bank[name] = bank[real]

    # pick this video's body sounds: one air horn per video at most (it lives in the intro), never the same
    # sound twice in a row, and the spot moves (start, end, or none) so the timing never repeats exactly
    import random as _random
    rng = _random.Random(EPISODE)
    pools = {"@big": ["boom", "explosion", "glitch"], "@small": ["whoosh", "pop", "ding", "glitch", "crack"],
             "@sting": ["ding", "buzzer", "crickets", "bruh", "scratch", "chaching"]}
    last = [None]

    def pick(token):
        choice = rng.choice([x for x in pools[token] if x != last[0]])
        last[0] = choice
        return choice

    beats = []
    for line, src, fx_in, fx_out, music, yellow in build_beats():
        tokens = [x for x in fx_in + fx_out if x.startswith("@")]
        fixed_in = [x for x in fx_in if not x.startswith("@")]
        fixed_out = [x for x in fx_out if not x.startswith("@")]
        for tok in tokens:
            if rng.random() < 0.2:
                continue                                   # sometimes nothing: silence is a hit too
            (fixed_in if rng.random() < 0.5 else fixed_out).append(pick(tok))
        beats.append((line, src, fixed_in, fixed_out, music, yellow))
    assert sum(x == "airhorn" for b in beats for x in b[2] + b[3]) <= 1, "one air horn per video"

    # lay out the timeline: each beat lasts as long as its line, plus a little air
    plan, at = [], 0.0
    for k, (line, src, fx_in, fx_out, music, yellow) in enumerate(beats):
        intro = line in {b[0] for b in intro_beats()}
        vo = speak(kokoro, line, voice=VOICE_FOR.get(line, VOICE), speed=INTRO_SPEED if intro else
                   SPEED if line not in VOICE_FOR else 1.2)
        if line == "This is WAFT.":
            vo = np.concatenate([speak(kokoro, "This is", speed=INTRO_SPEED)[: int(0.36 * SR)],
                                 stutter(speak(kokoro, "WAFT.", speed=INTRO_SPEED), 0.1, 3)])
        tail = 0.18 if fx_out else 0.02
        cut_ = cutaway_for(line)
        if cut_:
            fx_out = [x for x in fx_out if x != "bruh"] + [cut_[1]]
            tail = cut_[2]
        if line == "Anyway.":
            tail = 0.45
        dur = len(vo) / SR + tail
        words = STAMPS.get(line, [])
        talk_s = len(vo) / SR
        stamps = [(at + 0.06 + talk_s * k_ / len(words), w_) for k_, w_ in enumerate(words)]
        plan.append(dict(line=line, src=src, fx_in=fx_in, fx_out=fx_out, music=music, yellow=yellow,
                         start=at, dur=dur, vo=vo, stamps=stamps))
        at += dur
    total = at + 0.4
    n_total = int(total * FPS)
    print(f"timeline {total:.1f} s, {len(plan)} beats")
    for b in plan:
        print(f"   {b['start']:5.1f}  {b['dur']:4.2f}s  voice {len(b['vo']) / SR:4.2f}s  {b['line'][:60]}")

    # ---- audio: three stems at set levels (CT: "The sound effects are in some cases louder than the voiceover")
    n_s = int(total * SR) + SR
    vo, fx, mus = np.zeros(n_s), np.zeros(n_s), np.zeros(n_s)
    music = phonk_loop(int(total * 140 / 60) + 8) if EPISODE >= 3 else music_loop(int(total * 150 / 60) + 8)
    hits = []                                              # (time, strength) for the picture to shake on
    VO_RMS = 0.10                                          # every line is set to the same loudness
    FX_CLEAR, FX_UNDER = -3.0, -7.0                       # effects vs voice, in dB: between lines, and over speech

    def loudest(x, win=0.1):
        w = int(win * SR)
        return max(float(np.sqrt(np.mean(x[i:i + w] ** 2))) for i in range(0, max(1, len(x) - w), w // 2)) or 1e-9

    def put(stem, x, sec):
        i = int(sec * SR)
        stem[i:i + len(x)] += x[:max(0, len(stem) - i)]

    for b in plan:
        line = b["vo"] / (np.sqrt(np.mean(b["vo"][np.abs(b["vo"]) > 0.01] ** 2)) or 1) * VO_RMS
        put(vo, line, b["start"] + 0.06)
    stamp_sounds = ["pop", "bonk_s", "pop", "glitch"]
    bank.setdefault("bonk_s", norm(np.sin(2 * np.pi * np.cumsum(np.linspace(900, 500, int(0.25 * SR))) / SR)
                                   * np.exp(-np.arange(int(0.25 * SR)) / SR / 0.05), 0.7))
    for b in plan:
        for k_, (when, _) in enumerate(b["stamps"]):
            name_ = b["stamps"][k_][1][1:] if b["stamps"][k_][1].startswith("~") else \
                STAMP_SOUND.get(b["line"], stamp_sounds[k_ % len(stamp_sounds)])
            x = bank[name_][: int(0.5 * SR)].copy()
            x[-int(0.08 * SR):] *= np.linspace(1, 0, int(0.08 * SR))   # a stamp is a hit, half a second at most
            put(fx, x * VO_RMS * 10 ** (FX_UNDER / 20) / loudest(x), when)
            hits.append((when, 0.45))
    for b in plan:
        events = [(s_, b["start"]) for s_ in b["fx_in"]] + \
                 [(s_, b["start"] + len(b["vo"]) / SR + 0.05) for s_ in b["fx_out"]]
        for s_, when in events:
            x = bank[s_]
            cap_s = (cutaway_for(b["line"]) or (None, None, 2.4))[2] + 0.3 if s_ in b["fx_out"] else 2.4
            if len(x) > cap_s * SR:                          # long recordings stop before they bury the next line
                x = x[: int(cap_s * SR)].copy()
                fade = int(0.2 * SR)
                x[-fade:] *= np.linspace(1, 0, fade)
            i0 = int(when * SR)
            over = np.any(np.abs(vo[i0:i0 + len(x)]) > 0.02)
            target = VO_RMS * 10 ** ((FX_UNDER if over else FX_CLEAR) / 20 + FX_GAIN.get(s_, 0) / 20)
            put(fx, x * target / loudest(x), when)
            hits.append((when, 1.0 if s_ in ("boom", "explosion", "airhorn", "foghorn") else 0.4))
    for b in plan:
        i0, i1 = int(b["start"] * SR), int((b["start"] + b["dur"]) * SR)
        if b["music"] == "on":
            mus[i0:i1] = music[i0:i1]
        else:                                              # the music stops dead, with a tape-stop on the way out
            stop = min(i1 - i0, int(0.25 * SR))
            seg = music[i0:i0 + stop * 2:2][:stop] * np.linspace(1, 0, stop)
            mus[i0:i0 + len(seg)] = seg
    # the music and the effects duck while the voice talks (an envelope follower on the voice)
    k = int(0.04 * SR)
    talk = np.convolve((np.abs(vo) > 0.01).astype(float), np.ones(k) / k, mode="same").clip(0, 1)
    # the music is part of the energy (CT: "The music is almost inaudible"): 10 dB under the voice, ducked ~2 dB
    mus *= VO_RMS * 10 ** (-6 / 20) / (np.sqrt(np.mean(music ** 2)) or 1)
    mus *= 1 - 0.3 * talk                                     # about 3 dB lower only while the voice talks
    fx *= 1 - 0.25 * talk
    mix = vo + fx + mus
    peak = np.max(np.abs(mix)) or 1
    if peak > 0.95:
        mix *= 0.95 / peak

    # measure it: effects vs voice, in 400 ms windows
    w = int(0.4 * SR)
    db = lambda x: 20 * np.log10(max(float(np.sqrt(np.mean(x ** 2))), 1e-9))
    windows = [(db(vo[i:i + w]), db(fx[i:i + w])) for i in range(0, n_s - w, w // 2)]
    voiced = [v for v, f in windows if v > -40]
    median_vo = float(np.median(voiced))
    worst_over = max(f - v for v, f in windows if v > median_vo - 6)      # windows with real speech in them
    spots = sorted(((f - v, k * 0.2) for k, (v, f) in enumerate(windows) if v > median_vo - 6), reverse=True)[:3]
    print("closest effect-to-voice windows (dB, at s):", [(round(d, 1), round(t, 1)) for d, t in spots])
    louds = sorted(((f - median_vo, k * 0.2) for k, (v, f) in enumerate(windows)), reverse=True)[:3]
    print("loudest effect windows (dB vs voice median, at s):", [(round(d, 1), round(t, 1)) for d, t in louds])
    loudest_fx = max(f for v, f in windows) - median_vo
    print(f"levels: effects over speech at most {worst_over:+.1f} dB vs the voice; "
          f"loudest effect {loudest_fx:+.1f} dB vs the voice's median")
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
    bottom_start = 0.0
    if EPISODE == 3:
        run3 = json.loads((HERE / "runs" / "seed7" / "boxes" / "run.json").read_text())
        knock = [e for e in run3["summary"]["events"] if e["what"] == "knocked"]
        line = next((b for b in plan if b["line"].endswith("knocked it over.")), None)
        if knock and line:
            clip_len = run3["summary"]["render"]["seconds"]
            bottom_start = (knock[0]["tick"] * 3 / 24 - line["start"] - 0.4) % clip_len
    bottom = frames_from(GAMEPLAY, bottom_start, n_total,
                         "crop=1080:860:0:0" if GAMEPLAY == WORLD else
                         "crop=800:640:240:20" if EPISODE >= 4 else "crop=700:560:290:120", (W, H - BOT_Y), loop=True)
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
        videos = {"intro": INTRO, "flat": FLAT, "block": BLOCK, "boxes": BOXES, "plane": PLANE}
        if src[0] in ("book", "black", "scene"):
            top = None
        else:
            cw = round(624 * W / TOP_H)                   # 784: the panel's own shape, so nothing is stretched
            cx_ = int(max(0, min(1280 - cw, src[2] + 489 - cw // 2)))
            view = (f"crop=1280:640:0:0,scale={W}:-2:flags=neighbor,pad={W}:{TOP_H}:0:(oh-ih)/2:color=0x0c0a10"
                    if src[2] < 0 else f"crop={cw}:624:{cx_}:{TOP_Y0 if src[0] == 'plane' else 0}")
            held = len(src) > 3 and src[3] == "hold"              # a still: nothing after this moment leaks in
            top = frames_from(videos[src[0]], src[1], 1 if held else n, view, (W, TOP_H), loop=True)
            if held:
                still = next(top)
                top = iter([still] * n)
        chunks = caption_chunks(b["line"], max(1, int(len(b["vo"]) / SR * FPS)))
        frozen = None
        vo_frames = int(len(b["vo"]) / SR * FPS) + 3
        cut = cutaway_for(b["line"])
        if cut:
            photo = Image.open(STICKERS / cut[0]).convert("RGB")
            sc = max(W / photo.width, H / photo.height)
            photo = photo.resize((int(photo.width * sc) + 1, int(photo.height * sc) + 1), Image.LANCZOS)
            photo = photo.crop(((photo.width - W) // 2, (photo.height - H) // 2,
                                (photo.width - W) // 2 + W, (photo.height - H) // 2 + H))
            if "sad" in cut[0]:
                photo = Image.blend(photo, Image.new("RGB", (W, H), (40, 60, 110)), 0.18)  # a cold, sad tint
        sticker_name = next((v for k, v in STICKER_ON.items() if b["line"].endswith(k)), None)
        sticker = Image.open(STICKERS / (sticker_name if "." in sticker_name else f"{sticker_name}.png")).convert("RGBA") \
            if sticker_name else None
        if sticker is not None and "." in sticker_name:               # a rectangular meme: give it a frame
            framed = Image.new("RGBA", (sticker.width + 24, sticker.height + 24), (255, 255, 255, 255))
            framed.paste(sticker, (12, 12))
            sticker = framed
        if sticker:
            sw = 640 if "." in sticker_name else 420                  # a meme reads bigger than a cutout
            sticker = sticker.resize((sw, int(sw * sticker.height / sticker.width)), Image.LANCZOS)
            side = rng.choice([-1, 1])                     # which side it lands on changes every video
            tilt = rng.uniform(8, 16) * -side
        for i in range(n):
            if cut and i >= vo_frames:                     # the hard cut: the whole screen is the photo
                k = (i - vo_frames) / max(1, n - vo_frames)
                z = 1 + 0.08 * k
                zw, zh = int(W / z), int(H / z)
                frame_ = photo.crop(((W - zw) // 2, (H - zh) // 2, (W - zw) // 2 + zw, (H - zh) // 2 + zh))
                ff.stdin.write(frame_.resize((W, H), Image.LANCZOS).tobytes())
                next(bottom)
                if top is not None:
                    next(top)
                continue
            fi = f_start + i
            canvas = Image.new("RGB", (W, H), (12, 10, 16))
            if src[0] == "book":
                panel = book_card(i)
            elif src[0] == "black":
                panel = Image.new("RGB", (W, TOP_H), (0, 0, 0))
            elif src[0] == "scene":
                import scenes_5
                panel = scenes_5.panel(src[1], i, n, {**src[2], "frame": fi + 1, "frames": n_total})
            else:
                panel = next(top)
            if b["line"] == "and I was unsuccessful.":           # freeze and drain the colour on the scratch
                frozen = frozen or panel.convert("L").convert("RGB")
                panel = frozen
            hit = hit_frames.get(fi, 0)
            panel = shaken(panel, 26 * hit, 1 + 0.12 * hit + 0.015 * math.sin(fi / 9))
            canvas.paste(panel, (0, 0))
            if src[0] != "black":
                strip = next(bottom)
                if GAMEPLAY == WORLD:                          # the run's readout over the 3D world, cycle by cycle
                    strip = world_hud(strip.copy(), fi / FPS)
                canvas.paste(strip, (0, BOT_Y))
            else:
                next(bottom)
            ImageDraw.Draw(canvas).rectangle([0, BAND_Y, W, BOT_Y], fill=(12, 10, 16))
            if hit > 0.6:                                  # a white flash on the big hits
                canvas = Image.blend(canvas, Image.new("RGB", (W, H), WHITE), 0.35 * hit)
            if sticker is not None:                        # fly in with an overshoot, wobble, fly out
                p_in = lab_back_out(min(1, i / 7))
                p_out = max(0, (i - (n - 6)) / 6)
                cx = W / 2 + side * 320 + side * (1 - p_in) * 900 + side * p_out * 900
                cy = 680 + 12 * math.sin(i / 3)          # low in the top panel: the words above stay readable
                rot = sticker.rotate(tilt + 4 * math.sin(i / 4), expand=True, resample=Image.BICUBIC)
                canvas.paste(rot, (int(cx - rot.width / 2), int(cy - rot.height / 2)), rot)
            live = [(t0, w_) for t0, w_ in b["stamps"] if t0 * FPS <= fi and not w_.startswith("~")]
            if live:                                       # the current stamp slams in: big, tilted, a pop of scale
                t0, word = live[-1]
                age = fi - t0 * FPS
                sc = 1 + 0.6 * max(0, 1 - age / 4)
                size = (int(150 * sc) if len(word) < 6 else int(96 * sc)) if EPISODE < 4 else \
                    (int(104 * sc) if len(word) < 6 else int(66 * sc))         # episode 4: between readout and head
                f_ = font(size)
                dd = ImageDraw.Draw(canvas)
                while dd.textlength(word, font=f_) > CAP_W - 40 and size > 40:
                    size -= 6
                    f_ = font(size)
                tw = int(dd.textlength(word, font=f_)) + 60
                th = size + 50
                tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
                td = ImageDraw.Draw(tile)
                colors = [(255, 221, 0), (235, 30, 35), (40, 200, 255), (120, 255, 120)]
                bg = colors[(len(live) - 1) % len(colors)]
                td.rounded_rectangle([0, 0, tw - 1, th - 1], radius=18, fill=bg + (255,), outline=(0, 0, 0, 255), width=8)
                td.text((tw / 2, th / 2), word, font=f_, fill=INK if bg != (235, 30, 35) else WHITE, anchor="mm")
                tile = tile.rotate(((len(live) * 37) % 13) - 6, expand=True, resample=Image.BICUBIC)
                stamp_y = STAMP_AT.get(b["line"], 232 if EPISODE >= 4 else 330)   # episode 4: the gap above its head
                canvas.paste(tile, (int(CAP_X - tile.width / 2), int(stamp_y - tile.height / 2)), tile)
            current = [c for c in chunks if c[0] <= i]
            if current and i < len(b["vo"]) / SR * FPS + 8:
                start_f, text = current[-1]
                draw_caption(canvas, text, i - start_f, b["yellow"])
            if src[0] == "black":
                d = ImageDraw.Draw(canvas)
                d.text((CAP_X, TOP_H / 2 + 80), "ANYWAY.", font=font(150), fill=WHITE, anchor="mm",
                       stroke_width=14, stroke_fill=INK)
            ff.stdin.write(canvas.tobytes())
            if b["line"].startswith(("One stack", "33 kicks")) and i == n - 3:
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
    if cover is not None:
        cover.save(OUT / "cover.png")
    print(f"done: {short}")


if __name__ == "__main__":
    main()
