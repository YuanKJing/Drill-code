"""Trusted auto-research backend for RoboTwin (jmy level 2); same interface as services/dexjoco/backend.py, from
which the packet assembly, frame saving, pixel geometry and evaluation are taken unchanged. No motion preview.
Runs in the host harness interpreter and never imports mani_skill or sapien."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import numpy as np

from services.dexjoco.backend import DexjocoBackend
from services.robotwin import tasks as TK
from services.robotwin import tools as T
from services.robotwin.process import RobotwinProcess
from services.simulator.io import action_execution_scope

import services.dexjoco.backend as _DB


def units_left(root):
    """Rollout units left in practice mode (None when off)."""
    b = TK.practice_budget()
    path = Path(root) / "robot-time.json"
    if not b:
        return None
    rows = sum(e.get("rows", 0) for e in json.loads(path.read_text())["episodes"].values()) if path.is_file() else 0
    return b["units"] - rows / b["rows_per_unit"]


def units_used_up(root):
    """True when the session's rollout units are spent (practice mode; read by the patched frontend, which closes
    exploration only between episodes, as when the episodes are used up). Less than half a unit left counts as spent:
    it cannot hold a rehearsal (fix 2026-11-25)."""
    b = TK.practice_budget()
    path = Path(root) / "robot-time.json"
    if not b or not path.is_file():
        return False
    rows = sum(e.get("rows", 0) for e in json.loads(path.read_text())["episodes"].values())
    return rows / b["rows_per_unit"] >= b["units"] - 0.5



# jmy 2026-12-07, version V1 (failure ledger): four fixes, each on only when its protocol flag is set.
ESCALATE_TRIES = 2  # in-place tries at one step, all failed, in one whole run: the step's motion is wrong, not a parameter
VALIDATE_PASS, VALIDATE_MIN = 0.9, 5  # V5 (jmy 12-13): submit needs `validate` to pass 90% of >= 5 kept episode starts


def submit_gate(state, root, bundle, episodes_left):
    """`submit_gate`: while budget remains, a bundle is submitted only after its last `submit_runs` (3; V2 5) whole runs
    (rehearsals, each on a new layout) all succeeded. With no budget left, any rehearsed bundle may be submitted."""
    if not (TK.protocol() or {}).get("submit_gate"):
        return
    need = int((TK.protocol() or {}).get("submit_runs", 3))
    runs = [bool((r.get("evaluation") or {}).get("task_complete")) for r in state.get("results", [])
            if r.get("mode") == "rehearsal" and r.get("bundle") == bundle]
    left = units_left(root)
    budget = episodes_left > 0 and (left is None or left >= 2)
    if budget and not (len(runs) >= need and all(runs[-need:])):
        _mech(root, event="submit_refused", bundle=bundle, runs=len(runs), last=runs[-need:])
        raise RuntimeError(f"Not validated: bundle {bundle} has {len(runs)} whole run(s), last results {runs[-need:]}. While "
                           f"budget remains, submit only a bundle whose last {need} whole runs (rehearse) all succeeded; "
                           "rehearse it again, or fix it and validate the new bundle.")
    if budget and (TK.protocol() or {}).get("validate_submit"):  # V5 (jmy 12-13): and the system's replay from kept starts
        mech = Path(root) / "mechanism.jsonl"
        rows = [json.loads(l) for l in mech.read_text().splitlines() if l.strip()] if mech.is_file() else []
        reg = max((r["time"] for r in rows if r.get("event") == "register_checked"), default=0)
        val = next((r for r in reversed(rows) if r.get("event") == "validated" and r["time"] > reg), None)
        if val is None or val["n"] < VALIDATE_MIN or val["ok"] < VALIDATE_PASS * val["n"]:
            _mech(root, event="submit_refused", bundle=bundle, validated=val)
            raise RuntimeError(
                "Not validated from kept starts: " + ("no `practice_cli.py validate` since the last register" if val is None
                else f"{val['ok']} of {val['n']} kept starts passed") + f". While budget remains, submit only after `validate` "
                f"(in an exploration episode, after registering the program) passes {VALIDATE_PASS:.0%} of at least "
                f"{VALIDATE_MIN} kept starts; drill the layouts it lists as failed first.")
    _mech(root, event="submit_checked", bundle=bundle, runs=len(runs), passed=sum(runs))


def escalation_gate(root):
    """`escalate`: after a whole run in which a step's in-place tries all failed, the next whole run waits until a
    segment was tried from a kept rest state (any restore since the escalation), while 2.5 units or more are left."""
    path = Path(root) / "escalation.json"
    if not (TK.protocol() or {}).get("escalate") or not path.is_file():
        return
    esc = json.loads(path.read_text())
    if esc.get("cleared"):
        return
    left = units_left(root)
    mech = Path(root) / "mechanism.jsonl"
    rows = [json.loads(l) for l in mech.read_text().splitlines() if l.strip()] if mech.is_file() else []
    if any(r.get("event") == "restore" and r.get("time", 0) > esc["time"] for r in rows) or (left is not None and left < 2.5):
        esc["cleared"] = time.time()
        path.write_text(json.dumps(esc))
        _mech(root, event="escalation_cleared", step=esc["step"], units_left=left)
        return
    _mech(root, event="gate_refused", tool="rehearse", step=esc["step"])
    raise RuntimeError(f"Step {esc['step']} is escalated: in the last whole run its in-place tries all failed, so its "
                       "motion, not a parameter, is wrong. Before the next whole run, write a second motion for it and "
                       "compare both from a kept start before that step (practice_cli.py trial --rest <tag> --steps "
                       "<the segment's steps> --target <k> --repeat 3 --variants '[{...current}, {...new}]'); keep the "
                       "better one; then rehearse.")


def check_fix_gate(source, root):
    """`check_fix`: after a whole run that failed while every check passed, register waits for a changed verify.py."""
    path = Path(root) / "check-miss.json"
    if not (TK.protocol() or {}).get("check_fix") or not path.is_file():
        return
    miss = json.loads(path.read_text())
    if miss.get("cleared"):
        return
    import hashlib
    verify = Path(source) / "verify.py"
    now = hashlib.sha256(verify.read_bytes()).hexdigest() if verify.is_file() else None
    if now is not None and now == miss.get("verify_sha"):
        _mech(root, event="register_refused", problems=["check miss not addressed"])
        raise RuntimeError(f"A whole run ({miss['run']}) failed while every check passed: a check is too lenient. Fix "
                           "the check in verify.py that should have caught it (compare the run's final images with what "
                           "the check reads), then register.")
    miss["cleared"] = time.time()
    path.write_text(json.dumps(miss))
    _mech(root, event="check_miss_cleared")

def _mech(root, **event):
    """Mechanism record (jmy 2026-11-27, harness v2): what the system did and when, for the analysis."""
    with (Path(root) / "mechanism.jsonl").open("a") as f:
        f.write(json.dumps({"time": time.time(), **event}) + "\n")


def _loop(root, update=None):
    """The system-triggered inner loop's state: due after a whole run that stopped inside the task (v2)."""
    path = Path(root) / "inner-loop.json"
    state = json.loads(path.read_text()) if path.is_file() else {"due": False, "active": False}
    if update:
        state.update(update)
        path.write_text(json.dumps(state))
    return state


def repair_hold(root):
    """V3 (jmy 12-11): the system's repair of the last failed whole run comes before the next whole run, so `rehearse`
    waits for it too (in V2 only the agent's own episodes did, and the agents that only rehearsed never practised)."""
    if not (TK.protocol() or {}).get("repair"):
        return
    state = _loop(root)
    if state.get("due") and not state.get("active"):
        _mech(root, event="gate_refused", tool="rehearse")
        raise RuntimeError(f"The last whole run stopped after {state.get('after')} of {state.get('of')} sub-goals; the "
                           "system repairs it first: start an exploration episode and run `python3 .agents/skills/"
                           "practice-and-adapt/practice_cli.py practice` (it runs without you); then rehearse.")


def _refs(args, out):
    if isinstance(args, str) and args.startswith("$"):
        out.add(args[1:])
    elif isinstance(args, dict):
        for v in args.values():
            _refs(v, out)
    elif isinstance(args, list):
        for v in args:
            _refs(v, out)
    return out


COMPONENT_FILES = {"structure": ["strategy.json"], "perception": ["ground.py"], "primitive": ["primitives.py"],
                   "check": ["verify.py", "spec.json"], "parameter": ["params.json"]}


def _file_hashes(source, component):
    import hashlib
    return {n: hashlib.sha256((Path(source) / n).read_bytes()).hexdigest()[:16] if (Path(source) / n).is_file() else None
            for n in COMPONENT_FILES.get(component, [])}


def _diagnosis_gate(source, root):
    """v2 part 3 (jmy 11-28): an open analyst diagnosis must be addressed before the next register: a change in the
    component's file(s), or memory/analyst_response.md naming the diagnosis id with the reason not to."""
    path = Path(root) / "analyst-pending.json"
    if not path.is_file():
        return
    d = json.loads(path.read_text())
    changed = _file_hashes(source, d["component"]) != d["hashes"]
    response = Path(source).parent.parent / "memory/analyst_response.md"
    declined = response.is_file() and d["id"] in response.read_text()
    if not (changed or declined):
        _mech(root, event="register_refused", problems=[f"open diagnosis {d['id']}"])
        raise RuntimeError(f"Open analyst diagnosis {d['id']} (segment {d.get('segment')}, step {d.get('step')}, "
                           f"{d['component']}): change {' or '.join(COMPONENT_FILES[d['component']])}, or write "
                           f"memory/analyst_response.md with the id {d['id']} and why you do not.")
    path.unlink()
    _mech(root, event="diagnosis_addressed", id=d["id"], how="changed" if changed else "declined")


def check_program(source, root):
    """Protocol check of a program at register (v2): segments are declared ("rest_after"), the last target is the
    operator's total, and every float parameter a step reads has a search spec (std > 0 and a range)."""
    if not (TK.protocol() or {}).get("register_check"):
        return
    source = Path(source)
    if (TK.protocol() or {}).get("free_program"):  # V4 (jmy 12-12): the program's form is free; only the checks are required
        import hashlib
        helper, problems = source / "drill.py", []
        if not helper.is_file() or hashlib.sha256(helper.read_bytes()).hexdigest() != TK.protocol().get("drill_sha"):
            problems.append("copy .agents/skills/practice-and-adapt/drill.py unchanged into the program's directory")
        if not any("check(" in p.read_text(errors="ignore") for p in source.rglob("*.py") if p.name != "drill.py"):
            problems.append("the program never calls drill.check(ctx, name, ok) at a sub-goal")
        if problems:
            _mech(root, event="register_refused", problems=problems)
            raise RuntimeError("Program (protocol): " + "; ".join(problems))
        try:
            rel = str(source.resolve().relative_to((Path(root) / "agent-workspace").resolve()))
        except ValueError:
            rel = str(source)
        _loop(root, {"program": rel})
        _mech(root, event="register_checked", source=str(source))
        return
    if (TK.protocol() or {}).get("analyst"):
        _diagnosis_gate(source, root)
    steps = json.loads((source / "strategy.json").read_text())["steps"]
    params = json.loads((source / "params.json").read_text())
    problems = []
    targets = [s["rest_after"] for s in steps if "rest_after" in s]
    of = _loop(root).get("of")
    if not targets:
        problems.append('no segments: put "rest_after": <operator target> on the last step of each segment')
    elif of is not None and targets[-1] != of:
        problems.append(f"segment targets {targets} do not end at the operator's total {of}")
    brief = Path(root) / "agent-workspace/runtime/experts/brief.json"
    priors = json.loads(brief.read_text()).get("priors", {}) if brief.is_file() else {}
    if (TK.protocol() or {}).get("brief_check") and brief.is_file():  # jmy 11-28: segments as the system's brief
        want = json.loads(brief.read_text())["structure"].get("targets_at_boundaries")
        if want and targets != want:
            problems.append(f"segment targets {targets} differ from the brief's {want} (runtime/experts/brief.json)")
    used = {n for s in steps for n in _refs(s.get("args", {}), set())}
    bare = sorted(n for n in used if isinstance(params.get(n), dict) and type(params[n].get("value")) is float
                  and not (params[n].get("std") and isinstance(params[n].get("range"), list))
                  and params[n].get("prior") not in priors)
    if bare:
        problems.append(f"float parameters without a search spec (std and range in params.json): {bare}")
    if (TK.protocol() or {}).get("stage_search"):  # jmy 12-01: every stage's main action can be retried in place
        lacking = [s.get("id") for s in steps if "rest_after" in s and not (s.get("search") and s.get("recover"))]
        if lacking:
            problems.append(f"stage-ending steps without `search` and `recover`: {lacking} (declare the parameters that "
                            "decide whether the stage lands, and how to get back to the step's start)")
        nostd = sorted({n for s in steps for n in s.get("search", []) if not (params.get(n) or {}).get("std")})
        if nostd:
            problems.append(f"`search` parameters without std in params.json (the in-place tries step by std): {nostd}")
    if (TK.protocol() or {}).get("prior_search"):  # jmy 12-01: the in-place search starts from the demonstrated values
        ends = [s for s in steps if "rest_after" in s]  # jmy 12-03: only stages the demonstrations give values for
        given = {k for k in range(1, len(ends) + 1)
                 if any(p.startswith(f"segment{k}.") and not p.endswith(".frames") for p in priors)}
        unlinked = [s.get("id") for k, s in enumerate(ends, 1) if k in given
                    and not any((params.get(n) or {}).get("prior") in priors for n in s.get("search", []))]
        if unlinked:
            problems.append(f"stage-ending steps whose `search` has no demonstrated value (`prior` in brief.json): {unlinked}")
        for n in sorted({n for s in steps for n in s.get("search", []) if (params.get(n) or {}).get("prior") in priors}):
            demo, spec = priors[params[n]["prior"]], params[n]
            if not isinstance(spec.get("value"), (int, float)) or abs(spec["value"] - demo["mean"]) > 3 * demo["std"]:
                problems.append(f"{n} = {spec.get('value')} is not within 3 std of its demonstrated value "
                                f"{params[n]['prior']} ({demo['mean']} +- {demo['std']})")
            if not spec.get("std") or not 0.5 * demo["std"] <= spec["std"] <= 2 * demo["std"]:
                problems.append(f"{n}: std {spec.get('std')} is not the demonstrated spread ({demo['std']}, x0.5..x2)")
    check_fix_gate(source, root)  # jmy 12-07 V1
    want = (TK.protocol() or {}).get("runtime_sha")
    if want:
        import hashlib
        rt = source / "runtime.py"
        if not rt.is_file() or hashlib.sha256(rt.read_bytes()).hexdigest() != want:
            problems.append("runtime.py is not the system's runtime (.agents/skills/component-system/s1/runtime.py)")
    if problems:
        _mech(root, event="register_refused", problems=problems)
        raise RuntimeError("Program format (protocol): " + "; ".join(problems))
    _mech(root, event="register_checked", source=str(source))


def with_stages(root, value):
    """jmy 12-01: a run's stage record (the runtime's `end` lines in the run's stdout: first failed subgoal, blocked gate,
    in-place tries) goes into the reply and into agent-workspace/memory/stage_log.jsonl; the runtime itself cannot
    write there (it runs in the controller's copy of the workspace)."""
    try:
        name = Path((value.get("artifacts") or {})["directory"]).name
        lines = (Path(root) / "published/runs" / name / "stdout.log").read_text(errors="ignore").splitlines()
        keys = ("first_failed_subgoal", "blocking_subgoal", "gate_blocked", "ladders", "rollbacks", "completed_steps", "episode_over")
        runs = [{k: e.get(k) for k in keys} for e in (json.loads(l[6:]) for l in lines if l.startswith("S1LOG "))
                if e.get("s1") == "end"]
        if not runs and (TK.protocol() or {}).get("free_program"):  # V4: drill.check lines only
            steps = [e for e in (json.loads(l[6:]) for l in lines if l.startswith("S1LOG ")) if e.get("s1") == "step"]
            if steps:
                runs = [{"first_failed_subgoal": next((e["subgoal"] for e in steps if not e.get("ok")), None),
                         "completed_steps": sum(bool(e.get("ok")) for e in steps), "episode_over": None,
                         "passed_subgoals": [e["subgoal"] for e in steps if e.get("ok")]}]
        missed = value.get("task_complete") is False and not any(r["first_failed_subgoal"] or r["episode_over"] for r in runs)
        record = {"time": time.time(), "run": name, "task_complete": value.get("task_complete"), "runs": runs,
                  "checks_missed_failure": missed}
        memory = Path(root) / "agent-workspace/memory"
        memory.mkdir(exist_ok=True)
        with open(memory / "stage_log.jsonl", "a") as f:
            f.write(json.dumps(record, default=str) + "\n")
        extra = _v1_records(root, name, runs, missed, value)
    except (KeyError, OSError, ValueError, TypeError):
        return value
    return value | {"stages": runs[-3:]} | ({"checks_missed_failure": True} if missed else {}) | extra


def _v1_records(root, name, runs, missed, value):
    """V1 (jmy 12-07): what the reply of a failed whole run adds, and the pending gates it opens."""
    proto, extra = TK.protocol() or {}, {}
    weak = proto.get("escalate_rescued")  # V5 (jmy 12-13): a step that passed only after tries or a rollback is weak too
    if proto.get("escalate") and (value.get("task_complete") is False or weak):
        tries = {}
        for r in runs:
            for l in r.get("ladders") or []:
                tries.setdefault(l.get("step"), []).append(bool(l.get("ok")))
        stuck = [s for s, oks in tries.items() if len(oks) >= ESCALATE_TRIES and (weak or not any(oks))]
        stuck += [b["from"] for r in runs for b in r.get("rollbacks") or [] if weak and b.get("from") not in stuck]
        if stuck:
            esc = {"step": stuck[0], "time": time.time(), "run": name, "tries": len(tries.get(stuck[0], []))}
            (Path(root) / "escalation.json").write_text(json.dumps(esc))
            _mech(root, event="escalated", **esc)
            extra["escalation"] = {"step": stuck[0], "next": ("it passed only after in-place tries or a rollback, or not at all" if weak
                                   else "its in-place tries all failed") + ": change its motion (write a "
                                   "second one and compare both with practice_cli trial from a kept start), not its "
                                   "parameters; the next whole run waits for that trial"}
    if proto.get("check_fix") and missed:
        import hashlib
        found = sorted((Path(root) / "published/runs" / name).rglob("verify.py"))
        sha = hashlib.sha256(found[0].read_bytes()).hexdigest() if found else None
        (Path(root) / "check-miss.json").write_text(json.dumps({"time": time.time(), "run": name, "verify_sha": sha}))
        _mech(root, event="check_miss", run=name, verify_found=bool(found))
        extra["check_miss"] = ("every check passed but the task failed: fix the lenient check in verify.py first; "
                               "register waits for a changed verify.py")
    return extra


class RobotwinBackend(DexjocoBackend):
    evaluates_from_record = True

    def __init__(self, config):
        from services.mcp_contract import Contract
        self.config = config
        self.info = TK.task_info(config.task)
        root = Path(config.root) / "native"
        root.mkdir(mode=0o700, exist_ok=True)
        self.contract = Contract.from_config(config, isolated=True)
        self.observation_profile = self.contract.observation_profile
        self.frame_workspace = root / "workspace"
        self.frame_root = self.frame_workspace / "runtime" / "frames"
        self.sim = RobotwinProcess(output_root=root / "results")
        self.preview = None
        self._evaluation = None
        self._raw = None
        self._environment_spec = None

    def tools(self):
        return [t for t in self.contract.select(T.tool_definitions()) if t["name"] in self.contract.robot_names
                and (t["name"] != T.REST or (TK.practice_budget() and not TK.practice_budget().get("no_rest")))]

    # ------------------------------------------- charged robot time (practice mode, jmy 2026-11-24)
    def _ledger_path(self):
        return Path(self.config.root) / "robot-time.json"

    def _live_charges(self):
        try:
            state = json.loads((self.sim.output_dir / "sim" / "operator_state.json").read_text())
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        return state.get("episode_id"), state.get("charges") or {}

    def _record_charges(self):
        """Keep the charges of the current exploration episode (rows, robot and operator seconds) in the ledger."""
        if not TK.practice_budget() or (self._environment_spec or {}).get("episode_mode") != "exploration":
            return
        live = self._live_charges()
        if not live or not live[1]:
            return
        path = self._ledger_path()
        ledger = json.loads(path.read_text()) if path.is_file() else {"episodes": {}}
        ledger["episodes"][live[0]] = live[1]
        path.write_text(json.dumps(ledger, indent=1))

    def _budget(self):
        """(units used, unit budget); one unit = rows_per_unit executed rows; restores and judgements are recorded only."""
        self._record_charges()
        path, b = self._ledger_path(), TK.practice_budget()
        rows = sum(e.get("rows", 0) for e in json.loads(path.read_text())["episodes"].values()) if path.is_file() else 0
        return round(rows / b["rows_per_unit"], 6), b["units"]  # jmy 12-13 fix: 2 decimals read a trial of 16 rows at 10,000
        # rows per unit as no motion, and practice voided it

    def _require_budget(self):
        if TK.practice_budget() and (self._environment_spec or {}).get("episode_mode") == "exploration":
            used, limit = self._budget()
            if used >= limit:
                raise RuntimeError(f"The rollout budget is used up ({used:.2f} of {limit} units); finish and submit")

    @staticmethod
    def validate(name, arguments):
        T.validate_request(name, arguments)

    def call(self, name, arguments):
        with action_execution_scope(self.sim, name):
            return self._call(name, arguments)

    def _call(self, name, arguments):
        self.contract.require_robot(name, arguments)
        T.validate_request(name, arguments)
        if name == T.STATUS:
            return self._status(), []
        if name == T.REST:
            if not TK.practice_budget():
                raise PermissionError("Rest states are not available in this session")
            if not self.sim.active:
                raise RuntimeError("No active RoboTwin episode; start an episode first")
            if arguments["op"] == "practice_start":  # v2: the inner loop starts; motion is open to it
                state = _loop(self.config.root, {"active": True})
                _mech(self.config.root, event="practice_start", due=state.get("due"))
                return {"inner_loop": state}, []
            name = str(arguments.get("name", ""))
            if arguments["op"] == "practiced" and name.startswith("validate."):  # V5: practice_cli validate's result
                ok, n = (int(x) for x in name.split(".")[1:3])
                _mech(self.config.root, event="validated", ok=ok, n=n)
            elif arguments["op"] == "practiced" and (TK.protocol() or {}).get("inner_loop_trigger"):
                _loop(self.config.root, {"due": False, "active": False})
                _mech(self.config.root, event="practiced", stopped=arguments.get("name"))
            if arguments["op"] == "store" and str(arguments.get("name", "")).startswith("auto.") \
                    and (TK.protocol() or {}).get("free_program"):  # V4 (jmy 12-12): drill.check kept a passed check
                check = arguments["name"][5:]
                name = f"ep{getattr(self, '_episode_layout', 'x')}c.{check}"[:40]
                result = self.sim.request("rest", action="store", name=name, target=None)
                self._kept_checks = [k for k in getattr(self, "_kept_checks", []) if k[0] != check] + [[check, name]]
                _mech(self.config.root, event="kept", check=check, name=name)
                return {"kept": name}, []
            if arguments["op"] == "restore":
                self._require_budget()
                _mech(self.config.root, event="restore", name=arguments.get("name"))  # jmy 12-07: escalation gate
            result = self.sim.request("rest", action=arguments["op"], name=arguments.get("name", ""),
                                      target=arguments.get("target"))
            self._evaluation = None
            if arguments["op"] == "practiced" and (TK.protocol() or {}).get("analyst"):  # v2 part 3: the isolated analyst
                from services.robotwin import analyst
                try:
                    diagnosis, record = analyst.run(self.config.root)
                except Exception as error:  # noqa: BLE001 - the analyst must not break the inner loop
                    diagnosis, record = None, {"error": repr(error)[:300]}
                if diagnosis and diagnosis.get("component") in COMPONENT_FILES:  # open until addressed at register
                    code = Path(self.config.root) / "agent-workspace/code/s1"
                    diagnosis["id"] = f"d{int(time.time()) % 1000000}"
                    (Path(self.config.root) / "analyst-pending.json").write_text(json.dumps(
                        {**diagnosis, "hashes": _file_hashes(code, diagnosis["component"]), "time": time.time()}))
                _mech(self.config.root, event="analyst", diagnosis=diagnosis, **record)
                result = {**result, "analyst": diagnosis}
            if arguments["op"] != "restore":
                return result, []
            packet, images = self._observation_packet(self.sim.request("observe"))
            packet["rest"] = result
            return packet, images
        if name == T.ROTATION_MATH:
            return T.rotation_math(arguments), []
        sim = self.sim
        if not sim.active:
            raise RuntimeError("No active RoboTwin episode; start an episode first")
        before = (sim.episode_id, sim.step_id)
        if name == T.OBSERVE:
            return self._observation_packet(sim.request("observe"))
        if name == T.PIXEL_TO_POSITION:
            if not self._geometry():
                raise PermissionError("Pixel-to-position is unavailable with RGB-only observations")
            return self._pixel_to_position(arguments), []
        self._require_budget()
        self._loop_gate(name)
        self._runtime_gate()
        try:
            if name == T.STEP:
                result = sim.request("chunk_step", actions=np.asarray(arguments["actions"], dtype=np.float64))
            elif name == T.HOLD:
                result = sim.request("hold", steps=int(arguments["steps"]))
            else:
                raise ValueError(f"Unknown RoboTwin tool: {name}")
        finally:
            if (sim.episode_id, sim.step_id) != before:
                self._evaluation = None
        return self._motion_packet(result)

    def _cameras(self):
        return list((self.sim.metadata or {}).get("cameras") or TK.CAMERAS)

    def _status(self):
        sim = self.sim
        return {"active": sim.active, "finished": sim.finished, "task": self.config.task,
                "episode_id": sim.episode_id, "step_id": sim.step_id if sim.episode_id else None,
                "environment_spec": self._environment_spec, "instruction": self.info["prompt"],
                "robot": "two 6-joint arms with parallel-jaw grippers (aloha-agilex)",
                "action_layout": T.action_layout(), "state_layout": T.state_layout(),
                "cameras": self._cameras(), "max_action_rows": T.MAX_ACTION_ROWS,
                "step_semantics": "one row = one planned motion = one step of the step limit",
                **({"rollout_budget_units": dict(zip(("used", "limit"), self._budget()))} if TK.practice_budget() else {}),
                **({"inner_loop": {**_loop(self.config.root), "episode_seconds": TK.EPISODE_SECONDS,
                                   "allowance_units": round(max(0.0, (lambda u, l: (l - u - 2) / 3)(*self._budget())), 2)}}
                   if (TK.protocol() or {}).get("inner_loop_trigger") else {})}

    def _save_sequence(self, records, contents, transition, *, kind="robotwin"):
        return super()._save_sequence(records, contents, transition, kind=kind)

    def _motion_packet(self, result):
        # DexjocoBackend reads CONTROL_HZ and FRAME_STRIDE from its own modules: same values for this backend's frames
        saved = (_DB.TK, _DB.T)
        _DB.TK, _DB.T = TK, T
        try:
            return super()._motion_packet(result)
        finally:
            _DB.TK, _DB.T = saved

    def _pixel_to_position(self, arguments):
        saved = _DB.T
        _DB.T = T
        try:
            return super()._pixel_to_position(arguments)
        finally:
            _DB.T = saved

    def start(self, *, formal, seed):
        if not formal and TK.practice_budget():
            self._record_charges()
            used, limit = self._budget()
            if used >= limit:
                raise RuntimeError(f"The rollout budget is used up ({used:.2f} of {limit} units); submit")
        self._evaluation = None
        self._raw = None
        c = self.config
        collection = c.formal_collection if formal else c.eval_seed
        TK.check_collection(collection, int(seed))
        if self.sim.process is not None:
            try:
                if self.sim.active:
                    self.sim.finish("formal_episode" if formal else "reset")
            finally:
                self.sim.stop()
        mode = "formal" if formal else "exploration"
        run_id = f"{c.task}_{mode}_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}_{uuid.uuid4().hex[:8]}"
        reset = self.sim.start(task=c.task, collection=collection, layout_id=int(seed), run_id=run_id,
                               sim_gpu=c.sim_gpu, startup_timeout=1200, include_depth=self._geometry(),
                               episode_timeout_seconds=int(c.formal.wall_seconds),
                               real_mode=TK.real_mode() and not formal)
        limit = int(reset["native_step_limit"])
        self._episode_layout = int(seed)  # V3: the kept start of this episode is ep<layout>s0 (session keep_episode_starts)
        self._kept_checks = []  # V4: [check, kept name] stored by drill.check in this episode, in order
        self._environment_spec = {"benchmark": "robotwin", "episode_mode": mode, "episode_step_limit": limit,
                                  "native_step_limit": limit,
                                  "startup_seconds": round(self.sim.startup_seconds or 0.0, 1)}
        packet, images = self._observation_packet(self.sim.request("observe"))
        from services.mcp_reply import _agent_safe
        packet.update(reset=_agent_safe({"episode_id": reset["episode_id"], "step_id": reset["step_id"]}),
                      environment_spec=self._environment_spec, artifact_id=self.sim.run_id,
                      artifact_storage="service_managed_not_agent_accessible")
        return packet, images

    def _exploring(self):
        return self.sim.active and (self._environment_spec or {}).get("episode_mode") == "exploration"

    def _runtime_gate(self):
        """Final design (jmy 11-29): exploration motion runs the system's S1 runtime (gates, in-place retries)."""
        want = (TK.protocol() or {}).get("runtime_sha")
        if not want or not self._exploring():
            return
        import hashlib
        path = Path(self.config.root) / "agent-workspace/code/s1/runtime.py"
        have = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        if have != want:
            _mech(self.config.root, event="runtime_refused")
            raise RuntimeError("code/s1/runtime.py is not the system's runtime: copy "
                               ".agents/skills/component-system/s1/runtime.py into code/s1/ (it adds gates and in-place retries)")

    def _loop_gate(self, name):
        """v2: while the inner loop is due, motion and evaluate in an exploration episode wait for `practice`."""
        if not (TK.protocol() or {}).get("inner_loop_trigger") or not self._exploring():
            return
        state = _loop(self.config.root)
        if state.get("due") and not state.get("active") and state.get("interactive"):  # never a rehearsal's motion
            _mech(self.config.root, event="gate_refused", tool=name)
            raise RuntimeError(f"The inner loop is due: the last whole run stopped after {state.get('after')} of "
                               f"{state.get('of')} sub-goals. Run `python3 .agents/skills/practice-and-adapt/"
                               "practice_cli.py practice` first (it runs without you, on the system's budget); "
                               "then continue.")

    def drill_gate(self):
        """Arm DR (jmy 2026-11-25): from the second exploration episode on, the agent's `evaluate` needs at least one
        operator judgement in the episode (practice_cli drill, stage or trial) while 1.5 units or more are left.
        v2 (inner_loop_trigger): evaluate waits for a due inner loop."""
        self._loop_gate("evaluate")
        if not (TK.practice_budget() or {}).get("drill_required") or not self.sim.active \
                or (self._environment_spec or {}).get("episode_mode") != "exploration":
            return
        used, limit = self._budget()  # also records the live charges
        live, path = self._live_charges(), self._ledger_path()
        episodes = json.loads(path.read_text())["episodes"] if path.is_file() else {}
        earlier = [k for k in episodes if not live or k != live[0]]
        if (TK.protocol() or {}).get("practice_required"):  # jmy 11-26: the inner loop runs in every exploration episode
            if live and not live[1].get("practice_runs") and limit - used >= 1.5:
                raise RuntimeError("The inner loop runs first: in every exploration episode, run practice_cli.py practice "
                                   "before evaluate while 1.5 units or more are left; see practice-and-adapt")
            return
        need = int((TK.protocol() or {}).get("min_judgements", 1))
        if earlier and live and live[1].get("judgements", 0) < need and limit - used >= 1.5:
            raise RuntimeError("Practise first: from the second exploration episode on, run practice_cli.py practice "
                               "(or drill / trial) in this episode before evaluate; see practice-and-adapt")

    def evaluate(self, agent_assessment=None, confidence=None):
        # Real mode: the verdict is the episode's one end label, so evaluating ends the episode first.
        if TK.real_mode() and self.sim.active and self._environment_spec.get("episode_mode") != "formal":
            self.sim.finish("evaluate")
        value = super().evaluate(agent_assessment, confidence)
        if (TK.practice_budget() or {}).get("whole_run_progress"):  # d3-aligned arm: the operator's count at the end
            try:
                state = json.loads((self.sim.output_dir / "sim" / "operator_state.json").read_text())
                done, of = state.get("end_progress") or (None, None)
                value.update(progress=done, of=of)
                if (TK.protocol() or {}).get("inner_loop_trigger") and done is not None \
                        and (self._environment_spec or {}).get("episode_mode") == "exploration":
                    store = (TK.protocol() or {}).get("rest_store")
                    kept = len(list(Path(store).glob("*.json"))) if store and Path(store).is_dir() else 0
                    used, limit = self._budget()
                    due = bool(done < of and kept and limit - used >= 3)
                    _loop(self.config.root, {"due": due, "active": False, "after": done, "of": of,
                                              "start": f"ep{getattr(self, '_episode_layout', None)}s0",
                                              "kept": list(getattr(self, "_kept_checks", []))})
                    _mech(self.config.root, event="whole_run", progress=done, of=of, due=due, units_left=round(limit - used, 2))
                    if due:
                        value["inner_loop"] = (f"due: the system runs the inner loop on the segment after sub-goal {done} "
                                               "at the start of your next exploration episode (motion and evaluate wait "
                                               "for `practice_cli.py practice`)")
                if (TK.protocol() or {}).get("practice_advice"):
                    advice = self._advice(done, of)
                    if advice:
                        value["advice"] = advice
            except (OSError, ValueError, TypeError):
                pass
        return value

    def _advice(self, done, of):
        """jmy 11-27: the inner loop is not required; the whole-run reply suggests it when a segment test is the cheaper
        evidence: the run stopped inside the task and that segment has kept start states, or the same stopping point
        came twice without practice in between; after a pass, to check the version on the other kept layouts."""
        path = Path(self.config.root) / "whole-runs.json"
        runs = json.loads(path.read_text()) if path.is_file() else []
        live = self._live_charges()
        practised = bool(live and live[1].get("practice_runs"))
        runs.append({"progress": done, "of": of, "practised": practised})
        path.write_text(json.dumps(runs))
        store = (TK.protocol() or {}).get("rest_store")
        kept = len(list(Path(store).glob("*.json"))) if store and Path(store).is_dir() else 0
        used, limit = self._budget()
        if done is None or of is None or not kept or limit - used < 3:
            return None
        same = 0
        for r in reversed(runs):
            if r["progress"] != done or (r["practised"] and same):
                break
            same += 1
        cost = "a whole run costs 1 unit and tests it once; `practice` tests it from kept starts on several layouts for its rows only and searches its parameters"
        if done < of and same >= 2 and not practised:
            return (f"The last {same} whole runs all stopped after {done} of {of} sub-goals: the segment after sub-goal "
                    f"{done} is the question. {cost[0].upper() + cost[1:]}. Practise it next.")
        if done < of and not practised:
            return (f"This run stopped after {done} of {of} sub-goals. For the segment that failed, {cost}.")
        if done == of and not practised and kept > 1:
            return ("This run passed. Before relying on this version, `practice` can check each segment on the other kept "
                    "layouts for their rows only.")
        return None

    def close(self):
        try:
            self._record_charges()
        except Exception:  # noqa: BLE001 - a ledger problem must not keep the simulator alive
            pass
        try:
            if self.sim.active:
                self.sim.finish("close")
        finally:
            self.sim.stop()
