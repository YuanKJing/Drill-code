"""Operator-only: adds ``stage --after k`` (a scene the operator arranges by hand) to a PRIVATE practice-harness copy.

    python3 -B patch_arrange.py --dest <root>/retargeted/imprint

The practice service so far makes the start state of a later segment only by running the learner's own earlier phases
(``stage --upto``), so a later sub-goal can be practised only after every earlier one works, only on the layouts where
that run succeeded, and the state goes stale when an earlier phase is edited. With this patch the operator can also set
the scene of any training layout as it stands after the task's first k sub-goals (arrange.py), without the robot:

- ``stage --program P --after k [--layout L3-0 | --seed 3] [--variation j]`` returns a state id, runs nothing and
  counts no unit; the operator's time is charged at each rollout from the state like any restore (500 steps + 300 per
  object moved), and the rollout itself counts its share of the phases as before;
- a rollout from such a state starts at the first rest boundary of the program it is run with that declares k
  sub-goals done (resolved at every rollout, so the state survives any edit of the program), with zero episode steps
  consumed and both arms at home;
- ``practice`` uses such states for the boundary they belong to;
- ``sweep --program P [layouts]`` runs every piece of the program once per layout, each from its own start scene (the
  first from the layout's reset, the piece after k sub-goals from the operator's arrangement), judged at its end:
  together at most one whole episode of robot motion per layout, and a failure in one piece does not hide the later
  ones (a whole run stops at its first failed step, so later steps' problems are found one at a time);
- a judged rollout that is not at rest says what the operator sees moving or touched (``not_at_rest``).

It also corrects the rest test for a hot dog lying inside the microwave (see ``REST`` below).

Each rewrite asserts the number of places it expects; nothing is written unless all match. The copy this is applied
to is made by ../cook_pack/prepare_checkout.py (retarget_newstruct.py); shared code is not touched.
"""
import argparse
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

REALMODE = [
    ('    if job.get("objects"):\n        _place(sim, session, job["objects"])\n',
     '    if job.get("objects"):\n        _place(sim, session, job["objects"])\n'
     '    if job.get("arrange"):  # a scene the operator sets by hand (arrange.py): no robot motion\n'
     '        from .arrange import objects as arranged, steady\n'
     '        _place(sim, session, arranged(ctx.task, sim, job["arrange"]))\n'
     '        steady(sim, session, _objects(sim))\n', 1),
    ('    def _put_state(self, lid, index, steps, objects, chain, created_by, robot_joints=None) -> str:\n',
     '    def _put_state(self, lid, index, steps, objects, chain, created_by, robot_joints=None, arrange=None) -> str:\n', 1),
    ('                            "chain": chain, "created_by": created_by, "robot_joints": robot_joints}\n        return sid\n',
     '                            "chain": chain, "created_by": created_by, "robot_joints": robot_joints,\n'
     '                            **({"arrange": arrange} if arrange else {})}\n        return sid\n\n'
     '    def start_of(self, view, state) -> int:\n'
     '        """The phase a rollout from ``state`` starts at: its stored index, or, for a scene the operator arranged\n'
     '        (``stage --after k``), the first rest boundary of THIS program that declares k sub-goals done."""\n'
     '        a = state.get("arrange")\n'
     '        if not a:\n'
     '            return state["phase_index"]\n'
     '        from . import judge\n'
     '        hit = [s for s in judge.segment_table(view, self.svc.task) if s["a"] > 0 and s["start_after"] == a["after"]]\n'
     '        if not hit:\n'
     '            raise ValueError(f"no rest boundary of {view.rel} declares {a[\'after\']} sub-goals done: a scene the "\n'
     '                             f"operator arranged after {a[\'after\']} sub-goals starts at such a boundary")\n'
     '        return hit[0]["a"]\n', 1),
    ('                   **({"confirmation": confirmation} if confirmation else {})}\n',
     '                   **({"confirmation": confirmation} if confirmation else {})}\n'
     '            if state.get("arrange"):\n'
     '                job["arrange"] = state["arrange"]\n', 1),
    ('        if cmd == "stage":\n            index = view.boundary(req.get("upto"))\n'
     '            return rollout_units(0, index, n) if index else Fraction(0)\n'
     '        state = self.state(req.get("state"))  # trial\n'
     '        stop, _ = Practice._through(None, view, state["phase_index"], req.get("through"))\n',
     '        if cmd == "stage":\n            if req.get("after") is not None:\n                return Fraction(0)\n'
     '            index = view.boundary(req.get("upto"))\n'
     '            return rollout_units(0, index, n) if index else Fraction(0)\n'
     '        state = self.state(req.get("state"))  # trial\n'
     '        stop, _ = Practice._through(None, view, self.start_of(view, state), req.get("through"))\n', 1),
    ('        return runs * rollout_units(state["phase_index"], stop, n, self.open_end)\n',
     '        return runs * rollout_units(self.start_of(view, state), stop, n, self.open_end)\n', 1),
    # sweep: a new d3 command
    ('            "d3": ("ping", "info", "run", "batch", "deploy", "stage", "trial", "practice", "digest")}\n',
     '            "d3": ("ping", "info", "run", "batch", "deploy", "stage", "trial", "sweep", "practice", "digest")}\n', 1),
    ('        if cmd == "tune":\n            return Fraction(req["_limit_units"])\n        view = View(',
     '        if cmd == "tune":\n            return Fraction(req["_limit_units"])\n'
     '        if cmd == "sweep":  # every piece of the program once per layout: at most one whole episode each\n'
     '            return Fraction(len(self.layout_ids(req)))\n        view = View(', 1),
    ('        if self.d3 is not None and cmd in ("stage", "trial", "practice", "digest"):\n            return self.d3.bound(req)\n',
     '        if self.d3 is not None and cmd in ("stage", "trial", "sweep", "practice", "digest"):\n            return self.d3.bound(req)\n', 1),
    ('                         "trial": self.d3.trial if self.d3 else self._trial,\n',
     '                         "trial": self.d3.trial if self.d3 else self._trial,\n'
     '                         "sweep": self.d3.sweep if self.d3 else None,\n', 1),
]

D3 = [
    ('        if cmd == "stage":\n            view.boundary(req.get("upto"))\n            real.layout_ids(req)\n'
     '            return real.bound_episode(0, True)\n',
     '        if cmd == "stage":\n            real.layout_ids(req)\n'
     '            if req.get("after") is not None:\n'
     '                self.arranged_boundary(table, req, view)\n                return 0\n'
     '            view.boundary(req.get("upto"))\n'
     '            return real.bound_episode(0, True)\n', 1),
    ('            state = real.state(req.get("state"))\n'
     '            if state["phase_index"] >= len(view.phases):\n'
     '                raise ValueError(f"state {req.get(\'state\')!r} starts after the last phase of {view.rel}")\n'
     '            self.through(view, table, state["phase_index"], req.get("through"))\n',
     '            state = real.state(req.get("state"))\n'
     '            first = real.start_of(view, state)\n'
     '            if first >= len(view.phases):\n'
     '                raise ValueError(f"state {req.get(\'state\')!r} starts after the last phase of {view.rel}")\n'
     '            self.through(view, table, first, req.get("through"))\n', 1),
    ('        start = state["phase_index"]\n        stop, label, target = self.through(',
     '        start = real.start_of(view, state)\n        stop, label, target = self.through(', 1),
    ('        table = judge.segment_table(view, self.task)\n        index = view.boundary(req.get("upto"))\n',
     '        table = judge.segment_table(view, self.task)\n'
     '        if req.get("after") is not None:\n'
     '            return self.arrange(req, rel, view, table)\n'
     '        index = view.boundary(req.get("upto"))\n', 1),
    ('    def trial(self, req, use) -> dict:\n',
     '    def arranged_boundary(self, table, req, view):\n'
     '        """(k, segment) of a ``stage --after k`` request, validated: the operator can arrange the scene after k\n'
     '        sub-goals of this task, and the program has a rest boundary that declares k sub-goals done."""\n'
     '        from . import arrange\n'
     '        k = req.get("after")\n'
     '        if not arrange.supports(self.task):\n'
     '            raise ValueError(f"stage --after: the operator has no arrangement for {self.task}")\n'
     '        if type(k) is not int or not 1 <= k <= arrange.largest(self.task):\n'
     '            raise ValueError(f"stage --after: the number of sub-goals already done, 1..{arrange.largest(self.task)}")\n'
     '        hit = [s for s in table if s["a"] > 0 and s["start_after"] == k]\n'
     '        if not hit:\n'
     '            raise ValueError(f"stage --after {k}: no rest boundary of {view.rel} declares {k} sub-goals done "\n'
     '                             f"(declared: {[s[\'start_after\'] for s in table]})")\n'
     '        return k, hit[0]\n\n'
     '    def arrange(self, req, rel, view, table) -> dict:\n'
     '        """``stage --after k``: the id of the scene the operator arranges by hand (arrange.py). Nothing runs."""\n'
     '        real = self.real\n'
     '        k, seg = self.arranged_boundary(table, req, view)\n'
     '        lid = real.layout_ids(req)[0]\n'
     '        spec = {"after": k, "variation": int(req.get("variation") or 0)}\n'
     '        sid = self.arranged_state(lid, k, spec["variation"], seg["a"])\n'
     '        return {"program": rel, "phase": view.phases[seg["a"]]["name"], "layout": lid, "rollouts": 0, "steps": 0,\n'
     '                "checks": [], "stored": True, "state": sid, "arranged": True, "after": k,\n'
     '                "variation": spec["variation"], "charged": 0, "progress": k, "target": k, "ok": True}\n\n'
     '    def trial(self, req, use) -> dict:\n', 1),
    ('        if cmd == "digest":\n            return 0\n',
     '        if cmd == "digest":\n            return 0\n'
     '        if cmd == "sweep":\n'
     '            ids = real.layout_ids(req)\n'
     '            if len(ids) > 8:\n'
     '                raise ValueError("sweep: at most 8 layouts per request")\n'
     '            pieces, _ = self.sweep_plan(view, table)\n'
     '            return len(ids) * len(pieces) * real.bound_episode(0, True)\n', 1),
    ('            out.update(static=jd["end"]["static"], hands_clear=jd["end"]["hands_clear"],\n'
     '                       completed_segment=complete)\n',
     '            out.update(static=jd["end"]["static"], hands_clear=jd["end"]["hands_clear"],\n'
     '                       completed_segment=complete)\n'
     '            if jd["end"].get("rest_reason"):  # what the operator sees moving or touched; never a pose\n'
     '                out["not_at_rest"] = jd["end"]["rest_reason"]\n', 1),
    ('    # ------------------------------------------------------------------ whole runs\n',
     '    # ------------------------------------------------------------------ sweep\n'
     '    def sweep_plan(self, view, table):\n'
     '        """(pieces [(k, start, stop, target)], skipped boundary names). One piece per number k of sub-goals that a\n'
     '        rest boundary of the program declares done and that the scene can be set to (0: the reset of the layout;\n'
     '        k >= 1: the operator\'s arrangement): from the first boundary declaring k to the next boundary that\n'
     '        declares more (or the end of the program), judged against what that boundary declares."""\n'
     '        from . import arrange\n'
     '        if not arrange.supports(self.task):\n'
     '            raise ValueError(f"sweep: the operator has no arrangement for {self.task}")\n'
     '        top, moves = arrange.largest(self.task), table[-1]["end_after"]\n'
     '        pieces, skipped = [], []\n'
     '        for k in sorted({s["start_after"] for s in table}):\n'
     '            first = next(s for s in table if s["start_after"] == k)\n'
     '            if k > top:\n'
     '                skipped.append(first["name"])\n'
     '                continue\n'
     '            later = next((s for s in table if s["start_after"] > k), None)\n'
     '            pieces.append((k, first["a"], later["a"] if later else None, later["start_after"] if later else moves))\n'
     '        return pieces, skipped\n\n'
     '    def arranged_state(self, lid, k, variation, index) -> str:\n'
     '        real, spec = self.real, {"after": int(k), "variation": int(variation)}\n'
     '        sid = next((i for i, s in real.states.items() if s["layout_id"] == lid and s.get("arrange") == spec), None)\n'
     '        if sid is None:\n'
     '            return real._put_state(lid, index, 0, None, [], {"cmd": "arrange", **spec}, arrange=spec)\n'
     '        real.states[sid]["phase_index"] = index\n'
     '        return sid\n\n'
     '    def sweep(self, req, use) -> dict:\n'
     '        """Every piece of the program once on each layout, each from its own start scene (``sweep_plan``), judged\n'
     '        at its end; a failure in one piece does not hide the later ones. Nothing is stored."""\n'
     '        real = self.real\n'
     '        root, rel, view = self.program(req)\n'
     '        table = judge.segment_table(view, self.task)\n'
     '        pieces, skipped = self.sweep_plan(view, table)\n'
     '        variation = int(req.get("variation") or 0)\n'
     '        layouts, total = [], 0\n'
     '        for lid in real.layout_ids(req):\n'
     '            rows = []\n'
     '            for k, a, stop, target in pieces:\n'
     '                sid = real.initial(lid) if k == 0 else self.arranged_state(lid, k, variation, a)\n'
     '                row = self.rollout(root, rel, view, table, sid, a, stop, None, use, kind="sweep", store=False,\n'
     '                                   target=target)\n'
     '                rows.append({"after": k, "from_phase": view.phases[a]["name"],\n'
     '                             "to": view.phases[stop]["name"] if stop is not None else "end", "state": sid,\n'
     '                             **{x: row[x] for x in ("ok", "progress", "target", "rest", "first_failed_check", "steps",\n'
     '                                                    "units", "static", "hands_clear", "completed_segment",\n'
     '                                                    "not_at_rest", "time_limit", "error", "frames") if x in row},\n'
     '                             "failed_checks": [c for c in row["checks"] if not c["passed"]]})\n'
     '                total += 1\n'
     '            layouts.append({"layout": lid, "passed": sum(bool(r["ok"]) for r in rows), "of": len(rows),\n'
     '                            "first_failed_piece": next((r["from_phase"] for r in rows if not r["ok"]), None),\n'
     '                            "pieces": rows})\n'
     '        return {"program": rel, "variation": variation, "layouts": layouts, "rollouts": total,\n'
     '                **({"not_swept": skipped} if skipped else {})}\n\n'
     '    # ------------------------------------------------------------------ whole runs\n', 1),
    ('            return [(sid, v) for sid, v in real.states.items() if v["phase_index"] == s["a"]\n',
     '            return [(sid, v) for sid, v in real.states.items() if v["phase_index"] == s["a"]\n'
     '                    and (not v.get("arrange") or v["arrange"]["after"] == s["start_after"])\n', 1),
]

CLIENT = [
    ('    ap.add_argument("--upto", help="stage: the rest boundary (a phase name) to store a state at")\n',
     '    ap.add_argument("--upto", help="stage: the rest boundary (a phase name) to store a state at")\n'
     '    ap.add_argument("--after", type=int, help="stage: instead of --upto, the operator arranges the scene by hand as it is after this many sub-goals")\n'
     '    ap.add_argument("--variation", type=int, default=0, help="stage --after: another arrangement of the same layout (0, 1, 2, ...)")\n', 1),
    ('        if not a.upto:\n            ap.error("stage needs --upto <phase>")\n        req.update(upto=a.upto, log=a.log or None)\n',
     '        if a.after is not None:\n            req.update(after=a.after, variation=a.variation)\n'
     '        elif not a.upto:\n            ap.error("stage needs --upto <phase> or --after <k>")\n'
     '        else:\n            req.update(upto=a.upto, log=a.log or None)\n', 1),
    ('    ap.add_argument("cmd", choices=["ping", "info", "run", "batch", "deploy", "stage", "trial", "practice", "digest"])\n',
     '    ap.add_argument("cmd", choices=["ping", "info", "run", "batch", "deploy", "stage", "trial", "sweep", "practice", "digest"])\n', 1),
    ('    if a.cmd in ("run", "deploy", "stage", "trial", "practice", "digest"):\n',
     '    if a.cmd in ("run", "deploy", "stage", "trial", "sweep", "practice", "digest"):\n', 1),
    ('    if a.cmd in ("run", "batch", "deploy", "stage"):\n',
     '    if a.cmd == "sweep":\n        req["variation"] = a.variation\n'
     '    if a.cmd in ("run", "batch", "deploy", "stage", "sweep"):\n', 1),
    ('    python3 rm.py stage  --program code/ns --upto <phase> [--layout L3-0 | --seed 3]\n',
     '    python3 rm.py stage  --program code/ns --upto <phase> [--layout L3-0 | --seed 3]\n'
     '    python3 rm.py stage  --program code/ns --after <k> [--layout L3-0 | --seed 3] [--variation 0]\n'
     '    python3 rm.py sweep  --program code/ns [--layout L3-0 | --layouts L3-0 L4-0 | --seed 3 --draw 2] [--variation 0]\n', 1),
]

# The rest test reads instantaneous speeds. A hot dog lying on the microwave floor never gets below the thresholds in
# this simulator: it jitters in place at 0.01-0.03 m/s and up to 1.3 rad/s with no net displacement (probe 2026-12-13;
# in the cook_pack session of 2026-12-08, 13 of 28 local rollouts reached their target and were judged "not ok" for
# this reason alone). An operator would say it lies there: inside the microwave the limits are 0.05 m/s and 3 rad/s.
REST = [
    ('            if lin >= REST_LIN:\n                why.append(f"{name} is moving ({lin:.3f} m/s)")\n'
     '            elif ang >= REST_ANG:\n',
     '            lying = (name == "hot_dog" and sim.env_name in ("bimanual_microwave_cook", "bimanual_cook_pack")\n'
     '                     and bool(sim.raw.hot_dog_inside_microwave(margin=0.01)))\n'
     '            if lin >= (0.05 if lying else REST_LIN):\n                why.append(f"{name} is moving ({lin:.3f} m/s)")\n'
     '            elif ang >= (3.0 if lying else REST_ANG):\n', 1),
]

# The learner-visible side: NEWSTRUCT_FAST=sweep-v1 adds FAST.md (FAST_SWEEP.md) to the d3 skill and one line at the
# top of SKILL.md; NEWSTRUCT_FAST=sweep-par3-v1 also appends FAST_WORKERS.md. NEWSTRUCT_SUBAGENTS=<n> is passed to
# RAX's own configuration (--subagents), which then offers its multi-agent-exploration skill.
SCENES = {"bimanual_cook_pack": "After sub-goals 1 and 2 the door stands open at 57 to 72 degrees, afterwards it is closed; "
                                "from sub-goal 2 on the hot dog lies somewhere on the microwave floor; after sub-goal 5 the "
                                "boxed food stands in the basket."}
# (the builder's own variable ``cap`` is the task's step cap: the hook must not reuse the name)
BUILD = [
    ('    (out / "SKILL.md").write_text(text)\n    if variant in REAL:',
     '    fast = os.environ.get("NEWSTRUCT_FAST", "")\n'
     '    if fast:  # arranged scenes, sweep and workers (stage_arrange/patch_arrange.py)\n'
     '        workers = {"sweep-v1": 0, "sweep-par3-v1": 3}.get(fast)\n'
     '        scenes = ' + repr(SCENES) + '\n'
     '        if workers is None or variant != "d3" or task not in scenes:\n'
     '            raise ValueError(f"NEWSTRUCT_FAST={fast!r}: sweep-v1 or sweep-par3-v1 on a d3 build of {sorted(scenes)}")\n'
     '        TOP = json.loads(re.search(r"^TOP = (\\{.*\\})$", (HERE.parent.parent / "newstruct/arrange.py").read_text(), re.M).group(1))\n'
     '        doc = (HERE / "skill" / "FAST_SWEEP.md").read_text().replace("<this-skill>", ".agents/skills/" + name)\n'
     '        doc = doc.replace("<<TOP>>", str(TOP[task])).replace("<<SCENES>>", scenes[task])\n'
     '        if workers:\n'
     '            doc += (HERE / "skill" / "FAST_WORKERS.md").read_text().replace("<<CAP>>", str(workers))\n'
     '        assert "<<" not in doc and "<this-skill>" not in doc\n'
     '        (out / "FAST.md").write_text(doc)\n'
     '        text = ("> **Read FAST.md before you plan.** In this session the operator can set the scene as it stands after any "\n'
     '                "sub-goal, `sweep` tests every piece of the program from its own start scene for one unit"\n'
     '                + (f", and up to {workers} subagents can work on the pieces at the same time" if workers else "") + ".\\n\\n") + text\n'
     '    (out / "SKILL.md").write_text(text)\n    if variant in REAL:', 1),
]
LAUNCH = [
    ('--agent-cli "$AGENT" ', '--agent-cli "$AGENT" ${NEWSTRUCT_SUBAGENTS:+--subagents "$NEWSTRUCT_SUBAGENTS"} ', 1),
    ("(f' experience={experience}' if experience else '')",
     "(f' experience={experience}' if experience else '') + (' fast=' + os.environ['NEWSTRUCT_FAST'] if os.environ.get('NEWSTRUCT_FAST') else '')"
     " + (' subagents=' + os.environ['NEWSTRUCT_SUBAGENTS'] if os.environ.get('NEWSTRUCT_SUBAGENTS') else '')", 1),
]

FILES = {'harness/newstruct/build_skill.py': BUILD, 'harness/newstruct/launch_newstruct.sh': LAUNCH, 'newstruct/realmode.py': REALMODE, 'newstruct/practice.py': REST, 'newstruct/d3.py': D3, 'harness/newstruct/tools/rm_d3.py': CLIENT}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True, help='<root>/retargeted/imprint (a private copy)')
    a = p.parse_args()
    dest = a.dest.resolve()
    assert (dest.parent / 'RETARGETED.json').exists() or (dest / 'RETARGETED.json').exists(), 'not a private retargeted copy'
    marker = dest / 'ARRANGE_PATCHED.txt'
    assert not marker.exists(), 'already patched'
    new = {}
    for rel, edits in FILES.items():
        text = (dest / rel).read_text()
        for old, repl, count in edits:
            found = text.count(old)
            assert found == count, f'{rel}: expected {count} of {old[:70]!r}, found {found}'
            text = text.replace(old, repl)
        new[rel] = text
    for rel, text in new.items():
        (dest / rel).write_text(text)
    shutil.copy(HERE / 'arrange.py', dest / 'newstruct/arrange.py')
    for name in ('FAST_SWEEP.md', 'FAST_WORKERS.md'):
        shutil.copy(HERE / name, dest / 'harness/newstruct/skill' / name)
    digest = {rel: hashlib.sha256((dest / rel).read_bytes()).hexdigest()[:16] for rel in (*FILES, 'newstruct/arrange.py', 'harness/newstruct/skill/FAST_SWEEP.md', 'harness/newstruct/skill/FAST_WORKERS.md')}
    marker.write_text(''.join(f'{k} {v}\n' for k, v in digest.items()))
    print('patched', dest, digest)


if __name__ == '__main__':
    main()
