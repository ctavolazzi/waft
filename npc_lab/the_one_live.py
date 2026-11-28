#!/usr/bin/env python3
"""
TheOne, live: WAFT's first Being with Claude as its brain, one cycle at a time, in the chat.

    python npc_lab/the_one_live.py new                         # hatch TheOne (fresh state)
    python npc_lab/the_one_live.py look                        # its state and what WAFT allows it to do now
    python npc_lab/the_one_live.py act explore "what I'm thinking"

WAFT runs everything exactly as in examples/run_helper_beings_autonomous.py (sleep, stamina, will to live,
pleasure and pain, skills, memories), except the one line that rolls weighted dice
(BeingDecisionSystem._weighted_choice): the choice comes from the brain instead, and only from the options
WAFT's own _filter_options allows at that moment. WAFT's _execute_decision applies the consequences.
Every cycle is logged to runs/the_one_live/log.json with the state before, the options, the choice, the
thought, what WAFT logged and the state after.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import pickle
import random
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
OUT = HERE / "runs" / __import__("os").environ.get("THE_ONE_RUN", "the_one_live")   # one folder per run
STATE, LOG = OUT / "being.pkl", OUT / "log.json"


def state(one) -> dict:
    return {"will": round(one.will_to_live, 2), "stamina": round(one.stamina, 2), "stamina_max": round(one.stamina_max, 2),
            "pleasure": round(one.pleasure, 3), "pain": round(one.pain, 3), "skills": dict(one.skills),
            "memories": [m["content"] for m in one.memories][-5:], "memory_count": len(one.memories),
            "decisions_left_before_sleep": one.decision_fatigue, "asleep": bool(one.is_sleeping),
            "goals": list(one.goals)}


def options(one) -> list[str]:
    from waft.core.being_decisions import BeingDecisionSystem
    if one.is_sleeping or one.decision_fatigue <= 0:
        return []
    ds = BeingDecisionSystem()
    return ds._filter_options(one, ds.DECISION_TYPES.copy()) or ["rest"]


def load():
    global FIXED
    data = pickle.loads(STATE.read_bytes())
    random.setstate(data["rng"])
    FIXED = data.get("fixed", False)
    return data["one"], data["cycle"]


FIXED = False                           # set by `new --fixed`: WAFT's loop with the three fixes (see act)


def save(one, cycle):
    STATE.write_bytes(pickle.dumps({"one": one, "cycle": cycle, "rng": random.getstate(), "fixed": FIXED}))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "look"
    if cmd == "new":
        global FIXED
        FIXED = "--fixed" in sys.argv
        from waft.being import BeingSystem
        OUT.mkdir(parents=True, exist_ok=True)
        random.seed(4)
        with contextlib.redirect_stdout(io.StringIO()):
            one = BeingSystem(project_path=Path(tempfile.mkdtemp(prefix="the_one_live_"))).get_or_create_the_one()
        save(one, 0)
        LOG.write_text("[]")
        print(json.dumps({"cycle": 0, "state": state(one), "options": options(one), "fixed": FIXED}, indent=1))
        return
    if cmd == "render":                     # the run on the white plane, for a video (runs/the_one_live/plane.mp4)
        return render()
    one, cycle = load()
    if cmd == "look":
        print(json.dumps({"cycle": cycle, "state": state(one), "options": options(one)}, indent=1))
        return
    if cmd != "act":
        sys.exit("use: new [--fixed] | look | act <decision> \"<thought>\" [skill name for learn_skill]")
    choice, thought = sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    skill = sys.argv[4] if len(sys.argv) > 4 else ""
    from waft.core.being_decisions import BeingDecisionSystem
    cycle += 1
    before = state(one)
    row = {"cycle": cycle, "before": before, "thought": thought}
    # WAFT's loop, step for step
    if one.is_sleeping:
        if not one.process_sleep():
            row.update(options=[], choice="asleep", waft_said="asleep")
            row["after"] = state(one)
            _log(row)
            save(one, cycle)
            print(json.dumps(row, indent=1))
            return
        row["woke"] = True
    one.regenerate_stamina()
    # fix 3: WAFT's example loop passes decisions_made 0, so deciding never tires the will; the fixed loop passes 1
    change = one.calculate_will_to_live_change({"decisions_made": 1 if FIXED else 0, "pain": one.pain,
                                                "pleasure": one.pleasure})
    one.will_to_live = max(0.0, min(100.0, one.will_to_live + change))
    allowed = options(one)
    row["options"] = allowed
    if one.decision_fatigue <= 0:
        one.enter_sleep()
        row.update(choice="must_sleep", waft_said="Decision fatigue depleted - being must sleep")
    elif choice not in allowed:
        sys.exit(f"WAFT does not allow '{choice}' right now. Allowed: {allowed}")
    else:
        ds = BeingDecisionSystem()
        with contextlib.redirect_stdout(io.StringIO()):
            ex = ds._execute_decision(one, choice)           # WAFT applies the consequences
        one.pleasure, one.pain = one.calculate_pleasure_pain(personality=one.personality, goals=one.goals,
                                                             experience=ex)
        if ex.get("type") == "positive":
            one.will_to_live = min(100.0, one.will_to_live + ex.get("intensity", 0.0) * 2.0)
        elif FIXED and ex.get("type") == "negative":     # fix 2: a bad experience costs will, as a good one adds it
            one.will_to_live = max(0.0, one.will_to_live - ex.get("intensity", 0.0) * 20.0)
        if choice == "learn_skill" and not ex.get("stamina_depleted") and one.skills:
            one.learn_skill(skill if skill in one.skills else list(one.skills)[0], "cognitive", level_increase=1.0)
        elif FIXED and choice == "learn_skill" and not ex.get("stamina_depleted"):
            # fix 1: WAFT only improved a skill the Being already had, and it is born with none; now the first one
            # is learned (named by the brain)
            one.learn_skill(skill or "first skill", "cognitive", level_increase=1.0)
        if choice == "record_memory":
            one.record_memory(f"Cycle {cycle}: {ex.get('description', choice)}", "experience")
        row.update(choice=choice, waft_said=ex.get("description"), quality=ex.get("quality"),
                   exhausted=bool(ex.get("stamina_depleted")), experience=ex.get("type"), skill_named=skill or None)
    row["after"] = state(one)
    _log(row)
    save(one, cycle)
    print(json.dumps({k: row[k] for k in ("cycle", "choice", "waft_said", "after") if k in row}, indent=1))
    print("now allowed:", options(one))


def render(per_cycle: int = 40):
    """Draw the logged run with npc_lab's white-plane renderer (the one Short 4 used), 24 fps, per_cycle frames
    a cycle. The log is put in the shape run_the_one() writes, so the renderer reads it unchanged."""
    sys.path.insert(0, str(HERE))
    import npc_lab
    log = json.loads(LOG.read_text())
    rows = []
    for r in log:
        a = r["after"]
        rows.append({"cycle": r["cycle"], "decision": r["choice"], "said": r.get("waft_said"),
                     "quality": r.get("quality"), "exhausted": bool(r.get("exhausted")), "will": a["will"],
                     "stamina": a["stamina"], "stamina_max": a["stamina_max"], "pleasure": a["pleasure"],
                     "pain": a["pain"], "skills": len(a["skills"]), "memories": a["memory_count"],
                     "asleep": a["asleep"], "fatigue": a["decisions_left_before_sleep"]})
    b = log[0]["before"]
    run = {"log": rows, "start": {"will_to_live": b["will"], "stamina": b["stamina"], "stamina_max": b["stamina_max"]}}
    pack = npc_lab.pixellab_cast([dict(npc_lab.THE_ONE)])["sprites"]["the_one"]
    info = npc_lab.render_plane_clip(run, pack, OUT / "plane.mp4", per_cycle=per_cycle)
    (OUT / "plane.json").write_text(json.dumps({**info, "per_cycle_frames": per_cycle, "cycles": len(rows)}, indent=1))
    print(json.dumps(info))


def _log(row):
    log = json.loads(LOG.read_text())
    log.append(row)
    LOG.write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
