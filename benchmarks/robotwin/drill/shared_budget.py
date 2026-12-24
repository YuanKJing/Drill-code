"""Arm YW (jmy 12-21): ywang's manual-flex32 v2.1 shared budget on RoboTwin. Installed only in YW cells
(services/robotwin/shared_budget.py); on only when protocol.json has `shared_units`.

One budget of `shared_units` episode-equivalent units (exact fractions) for native episodes and the practice client
(port of ywang's imprint/newstruct/shared_budget.py at ae70ff2: stdlib, flock, crash-safe writes). The supervisor
admits a native exploration episode or rehearsal (1 unit, keyed by its exploration index) before RAX counts it; the
status shows the budget and caps exploration_remaining by it (ywang's hooks). The practice client asks for its units
before anything runs (`robotwin_rest` op=charge: a whole run 1, a segment of k of the N phases of its program in the
agent workspace k/N); a request needing more than the unreserved remainder is refused and runs nothing. Operator
restores, observations and judgements are recorded by the simulator, not budgeted. Motion from a restored state
needs a charge made for it (before or after that restore) and, after a practice request ends (op=practice_end), a
new one; the rows each charge covers are recorded for audit. The ledger is <session root>/shared_budget.json, outside
the agent's workspace. Formal episodes never call this module.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
import fcntl
import json
import os
from pathlib import Path
import uuid

from services.robotwin import tasks as TK

MARKER = "shared_budget.json"
REST = "robotwin_rest"
OPS = ("store", "restore", "judge", "list", "charge", "practice_end", "practice_start", "practiced")


def total():
    """The session's shared units, or None (arm not YW)."""
    return TK.protocol().get("shared_units")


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
            if data is None:  # first use: the protocol's total (prepare_rt writes no file into the session root)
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


def validate(name, arguments):
    """robotwin_rest with the practice ops (charge: steps of / of the program's phases, cmd); else the native rule."""
    from services.robotwin import tools as T
    from services.simulator.io import reject_unless
    if not (total() and name == REST):
        return T.validate_request(name, arguments)
    reject_unless(isinstance(arguments, dict), "arguments must be an object")
    unknown = set(arguments) - {"op", "name", "target", "steps", "of", "cmd", "program"}
    reject_unless(not unknown, f"Unknown arguments: {sorted(unknown)}")
    op = arguments.get("op")
    reject_unless(op in OPS, f"op must be one of {', '.join(OPS)}")
    if op in ("store", "restore", "practiced"):
        name_ = arguments.get("name")
        reject_unless(isinstance(name_, str) and 1 <= len(name_) <= 40 and all(c.isalnum() or c in "_.-" for c in name_),
                      "name is required: 1..40 characters of A-Za-z0-9_.-")
    if op == "judge":
        reject_unless(type(arguments.get("target")) is int and 0 <= arguments["target"] <= 10, "judge needs an integer target")
    if op == "charge":
        k, n = arguments.get("steps"), arguments.get("of")
        reject_unless(type(k) is int and type(n) is int and 1 <= k <= n <= 200,
                      "charge needs integers 1 <= steps <= of: the phases this request runs, of the program's phases")
        reject_unless(isinstance(arguments.get("cmd", ""), str) and len(arguments.get("cmd", "")) <= 40, "cmd: a short label")
        reject_unless(isinstance(arguments.get("program"), str) and 0 < len(arguments["program"]) <= 200,
                      "charge needs program: the workspace-relative program directory")


def rest(backend, arguments):
    """The robotwin_rest call of a YW cell: practice ops inside an exploration episode."""
    sim, op = backend.sim, arguments["op"]
    if not sim.active:
        raise RuntimeError("No active RoboTwin episode; start an episode first")
    if not backend._exploring():
        raise PermissionError("Practice runs only inside an exploration episode")
    episode, root = sim.episode_id, backend.config.root
    if op == "charge":
        workspace = (Path(root) / "agent-workspace").resolve()
        strategy = (workspace / arguments["program"]).resolve() / "strategy.json"
        if not strategy.is_relative_to(workspace) or not strategy.is_file():
            raise ValueError("charge: program must be a directory with strategy.json inside the workspace")
        phases = len(json.loads(strategy.read_text()).get("steps") or [])
        if arguments["of"] != phases:
            raise ValueError(f"charge: of must be the program's phase count ({phases})")
        try:
            key = SharedBudget(root).charge(Fraction(arguments["steps"], arguments["of"]), arguments.get("cmd", ""), episode)
        except Refused as error:
            raise RuntimeError(str(error)) from None  # nothing ran
        if getattr(backend, "_yw_pending", None) == episode:  # covers the restore made just before
            backend._yw_pending, backend._yw_open = None, key
        else:  # covers the next restore
            backend._yw_credit = (episode, key)
        return {"charged": str(Fraction(arguments["steps"], arguments["of"])), "shared_episode_budget": SharedBudget(root).state()}, []
    if op == "practice_start":  # practice_cli practice (tune) announces itself; nothing is due in this arm
        return {"inner_loop": {}}, []
    if op == "practice_end":  # the scene is a practice state: further motion needs a new request
        backend._yw_pending, backend._yw_open, backend._yw_credit = episode, None, None
        return {"ended": True}, []
    result = sim.request("rest", action=op, name=arguments.get("name", ""), target=arguments.get("target"))
    if op == "list":
        result = {**result, "episode_start": f"ep{getattr(backend, '_episode_layout', 'x')}s0"}
    if op != "restore":
        return result, []
    backend._evaluation = None
    credit = getattr(backend, "_yw_credit", None)
    if credit and credit[0] == episode:
        backend._yw_credit, backend._yw_pending, backend._yw_open = None, None, credit[1]
    else:
        backend._yw_pending, backend._yw_open = episode, None
    packet, images = backend._observation_packet(sim.request("observe"))
    packet["rest"] = result
    return packet, images


def motion_gate(backend, name, arguments):
    """Before a motion call of an exploration episode: refused from an uncharged restored state; counted under its charge."""
    if not total() or not backend._exploring():
        return
    episode = backend.sim.episode_id
    if getattr(backend, "_yw_pending", None) == episode:
        raise RuntimeError("This scene is a practice state (restored by the operator or left by a practice request): "
                           "motion here runs only under a practice request (.agents/skills/manual-flex/tools/rm.py), "
                           "which charges it; or start a new episode")
    key = getattr(backend, "_yw_open", None)
    if key:
        SharedBudget(backend.config.root).add_rows(key, len(arguments.get("actions") or []))  # hold: 0 rows
