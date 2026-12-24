"""Arm YW on RoboDojo (jmy 12-23): ywang's manual-flex v2.1 shared budget, port of the RoboTwin YW module
(jmy/20261221_robotwin_a63/files/yw/shared_budget.py). Installed only in YW cells (services/robodojo/shared_budget.py);
on only when services/robodojo/drill.json has `shared_units`.

One budget of `shared_units` episode-equivalent units (exact fractions) for native episodes and the practice client
(ledger code as ywang's imprint/newstruct/shared_budget.py at ae70ff2: stdlib, flock, crash-safe writes). The
supervisor admits a native exploration episode or rehearsal (1 unit, keyed by its exploration index) before RAX counts
it; the status shows the budget and caps exploration_remaining by it. The practice client asks for its units before
anything runs (`robodojo_rest` op=charge: a whole run 1, a segment of k of the N phases of its program in the agent
workspace k/N); a request needing more than the unreserved remainder is refused and runs nothing. Operator restores,
observations and judgements are recorded by the simulator, not budgeted. Motion from a restored state needs a charge
made for it (before or after that restore) and, after a practice request ends (op=practice_end), a new one; the robot
steps each charge covers are recorded for audit. The ledger is <session root>/shared_budget.json, outside the agent's
workspace. Formal episodes never call this module.

RoboDojo wiring: the interactive episode's robot calls pass the frontend (ResearchFrontend.robot -> `robot` here),
which knows the supervisor's active episode; a rehearsal's bundle reaches the backend directly, and there
`backend_gate` refuses `robodojo_rest` (practice only inside interactive exploration episodes).
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
import fcntl
import json
import os
from pathlib import Path
import uuid

MARKER = "shared_budget.json"
REST = "robodojo_rest"
OPS = ("store", "restore", "judge", "list", "charge", "practice_end", "practice_start", "practiced")
MOTION = frozenset({"robodojo_step", "robodojo_step_eef", "robodojo_free_space_move", "robodojo_execute_motion_plan"})
SETTINGS = Path(__file__).with_name("drill.json")


def total():
    """The session's shared units, or None (arm not YW)."""
    try:
        return json.loads(SETTINGS.read_text()).get("shared_units")
    except (OSError, ValueError):
        return None


class Refused(RuntimeError):
    pass


class SharedBudget:
    def __init__(self, root):
        self.path = Path(root) / MARKER

    @contextmanager
    def transaction(self):
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = json.loads(self.path.read_text()) if self.path.exists() else None
            if data is None:  # first use: the protocol's total (prepare writes no file into the session root)
                data = dict(version=1, total=str(Fraction(total())), native={}, practice={}, events=[])
                self.write(data)
            yield data

    def write(self, data):
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    @staticmethod
    def values(data):
        native = len(data["native"])
        used = sum((Fraction(r["charged"]) for r in data["practice"].values()), Fraction())
        left = Fraction(data["total"]) - native - used
        return native, used, Fraction(0), left

    def event(self, data, kind, **fields):
        data["events"].append(dict(t=datetime.now(timezone.utc).isoformat(), event=kind, **fields))
        self.write(data)

    def state(self):
        with self.transaction() as data:
            n, u, r, left = self.values(data)

            def num(v):
                return int(v) if v.denominator == 1 else float(v)
            return dict(shared_total_units=num(Fraction(data["total"])), total_units=num(Fraction(data["total"])),
                        native_used=n, used_units=num(u), reserved_units=num(r), remaining_units=num(left),
                        remaining_exact=str(left))

    def admit_native(self, index):
        with self.transaction() as data:
            key = str(index)
            if key in data["native"]:
                return
            if self.values(data)[3] < 1:
                raise Refused(f"Shared {total()}-unit budget: fewer than one unreserved unit remains; no episode started")
            data["native"][key] = 1
            self.event(data, "native_admission", index=index)

    def charge(self, amount, cmd, episode):
        """Admit and charge one practice request at once (it is charged its units even if it fails early)."""
        amount = Fraction(amount)
        with self.transaction() as data:
            left = self.values(data)[3]
            if amount > left:
                raise Refused(f"Shared budget: request needs {amount}, {left} unreserved units remain; nothing ran")
            key = uuid.uuid4().hex
            data["practice"][key] = dict(charged=str(amount), cmd=cmd, episode=episode, rows=0)
            self.event(data, "practice_charge", id=key, charged=str(amount), cmd=cmd, episode=episode)
            return key

    def add_rows(self, key, rows):
        with self.transaction() as data:
            if key in data["practice"]:
                data["practice"][key]["rows"] += int(rows)
                self.write(data)


# ------------------------------------------------------------------ hooks (supervisor, frontend, backend of a YW cell)
def native_admission(root, index):
    if total():
        SharedBudget(root).admit_native(index)


def public_status(root, value):
    if total():
        state = SharedBudget(root).state()
        value["shared_episode_budget"] = state
        value["exploration_remaining"] = min(value["exploration_remaining"], int(Fraction(state["remaining_exact"])))


def extend(definition):
    """The robodojo_rest tool definition with the practice ops (charge, practice_end) in a YW cell."""
    if not total():
        return definition
    schema = definition["inputSchema"]
    return {**definition, "description": definition["description"] + (
        " op=charge steps of program: the practice client's request (manual-flex tools/rm.py) for the shared budget, "
        "steps/of of the program's phases, before any motion from a restored state; op=practice_end: the request ended."),
        "inputSchema": {**schema, "properties": {
            **schema["properties"], "op": {"type": "string", "enum": list(OPS)},
            "steps": {"type": "integer", "minimum": 1, "maximum": 200}, "of": {"type": "integer", "minimum": 1, "maximum": 200},
            "cmd": {"type": "string", "maxLength": 40}, "program": {"type": "string", "maxLength": 200}}}}


def validate(arguments):
    """robodojo_rest arguments of a YW cell (charge: steps of / of the program's phases, cmd, program)."""
    from services.simulator.io import reject_unless
    reject_unless(isinstance(arguments, dict), "arguments must be an object")
    unknown = set(arguments) - {"op", "name", "target", "settle", "steps", "of", "cmd", "program"}
    reject_unless(not unknown, f"Unknown arguments: {sorted(unknown)}")
    op = arguments.get("op")
    reject_unless(op in OPS, f"op must be one of {', '.join(OPS)}")
    if op == "charge":
        k, n = arguments.get("steps"), arguments.get("of")
        reject_unless(type(k) is int and type(n) is int and 1 <= k <= n <= 200,
                      "charge needs integers 1 <= steps <= of: the phases this request runs, of the program's phases")
        reject_unless(isinstance(arguments.get("cmd", ""), str) and len(arguments.get("cmd", "")) <= 40, "cmd: a short label")
        reject_unless(isinstance(arguments.get("program"), str) and 0 < len(arguments["program"]) <= 200,
                      "charge needs program: the workspace-relative program directory")


def interactive(root):
    """Whether the session's active episode is an interactive exploration episode (the supervisor's state.json)."""
    try:
        return (json.loads((Path(root) / "state.json").read_text()).get("active") or {}).get("mode") == "interactive"
    except (OSError, ValueError):
        return False


def backend_gate(backend, name, arguments):
    """NativeBackend.call of a YW cell: rest states and practice only in interactive exploration episodes (a rehearsal's
    bundle reaches the backend without the frontend, so its restores could not be charged)."""
    if total() and name == REST and not interactive(backend.config.root):
        raise PermissionError("Practice runs only inside an interactive exploration episode")


def _text(value):
    return {"content": [{"type": "text", "text": json.dumps(value, allow_nan=False, default=str)}]}


def _steps(frontend):
    sim = getattr(getattr(frontend.s.backend, "robot", None), "sim", None)
    return getattr(sim, "step_id", None)


def robot(frontend, name, arguments, forward):
    """ResearchFrontend.robot of a YW cell (the interactive episode's robot calls): the practice ops, restore
    bookkeeping and the motion gate; everything else goes to `forward` (the native robot call) unchanged."""
    if not total():
        return forward(name, arguments)
    s = frontend.s
    active = s.state.get("active") or {}
    episode, root = active.get("episode"), s.config.root
    if name == REST:
        validate(arguments)
        op = arguments["op"]
        if active.get("mode") != "interactive":
            raise PermissionError("Practice runs only inside an interactive exploration episode; start_episode first")
        if op == "charge":
            workspace = Path(frontend.workspace).resolve()
            strategy = (workspace / arguments["program"]).resolve() / "strategy.json"
            if not strategy.is_relative_to(workspace) or not strategy.is_file():
                raise ValueError("charge: program must be a directory with strategy.json inside the workspace")
            phases = len(json.loads(strategy.read_text()).get("steps") or [])
            if arguments["of"] != phases:
                raise ValueError(f"charge: of must be the program's phase count ({phases})")
            amount = Fraction(arguments["steps"], arguments["of"])
            try:
                key = SharedBudget(root).charge(amount, arguments.get("cmd", ""), episode)
            except Refused as error:
                raise RuntimeError(str(error)) from None  # nothing ran
            if getattr(frontend, "_yw_pending", None) == episode:  # covers the restore made just before
                frontend._yw_pending, frontend._yw_open = None, key
            else:  # covers the next restore
                frontend._yw_credit = (episode, key)
            return _text({"charged": str(amount), "shared_episode_budget": SharedBudget(root).state()})
        if op == "practice_start":  # practice_cli practice (tune) announces itself; nothing is due in this arm
            return _text({"inner_loop": {}})
        if op == "practice_end":  # the scene is a practice state: further motion needs a new request
            frontend._yw_pending, frontend._yw_open, frontend._yw_credit = episode, None, None
            return _text({"ended": True})
        result = forward(name, {k: v for k, v in arguments.items() if k in ("op", "name", "target", "settle")})
        if result.get("isError"):
            return result
        if op == "list":
            value = json.loads(result["content"][0]["text"])
            value["episode_start"] = f"ep{s.config.exploration_seeds[episode - 1]}s0"
            result = {**result, "content": [{"type": "text", "text": json.dumps(value)}, *result["content"][1:]]}
        if op == "restore":
            credit = getattr(frontend, "_yw_credit", None)
            if credit and credit[0] == episode:
                frontend._yw_credit, frontend._yw_pending, frontend._yw_open = None, None, credit[1]
            else:
                frontend._yw_pending, frontend._yw_open = episode, None
        return result
    if name in MOTION and not (name == "robodojo_free_space_move" and arguments.get("preview_only") is True):
        if getattr(frontend, "_yw_pending", None) == episode:
            raise RuntimeError("This scene is a practice state (restored by the operator or left by a practice request): "
                               "motion here runs only under a practice request (.agents/skills/manual-flex/tools/rm.py), "
                               "which charges it; or start a new episode")
        key, before = getattr(frontend, "_yw_open", None), _steps(frontend)
        result = forward(name, arguments)
        after = _steps(frontend)
        if key and before is not None and after is not None:
            SharedBudget(root).add_rows(key, max(0, after - before))
        return result
    return forward(name, arguments)
