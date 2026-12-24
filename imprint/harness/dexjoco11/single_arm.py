"""Operator-only: the single-arm plumbing of a PRIVATE practice-harness copy (retarget.py --arms 1).

The six single-arm official tasks (hammer_nail, click_mouse, pick_bucket, pinch_tongs, fold_glasses, water_plant) have
ONE Franka Panda with ONE (right) Allegro hand: RAX gives a 23-value state [flange pos 3, quat wxyz 4, hand 16] and
takes 22-value rows [xyz 3, rotvec 3, hand 16]; cameras ``front`` or ``ego_right`` (the task's base camera) and
``wrist``; hand root body ``allegro_palm``. The harness and the runtime core it ships are written for two arms
(46 / 44 values). These rewrites are applied ONLY to a copy made for a single-arm task: a copy made for a dual-arm
task does not contain them, so the dual-arm tasks' code and shipped files stay byte for byte what they were.
``d11.install`` refuses a task whose arm count is not the copy's.

The learner-visible program interface is unchanged (the same five blocks, ``robot.move(n, R=, Rh=, hold=)`` /
``robot.hold(n)`` / ``robot.step(rows)``): the one arm is ``R`` with hand ``Rh``. **The unused arm arguments are
REJECTED, in one place**: ``newstruct.motion.plan`` raises ``ValueError`` when ``L`` or ``Lh`` is given (so
``robot.move(L=...)`` fails with that message in practice, in a rehearsal and in the formal run alike), and a row
that is not 22 values wide is refused by the runtime as before.

``NEWSTRUCT`` / ``HARNESS``: file -> [(old, new, count)] exact replacements, or (start, end, new) with ``end`` a later
anchor: the text from ``start`` up to ``end`` is replaced. ``TOKENS``: words replaced wherever they occur (>= 1).
"""
MOTION_SHA = '208a7d014245cb36faad7c204e8387720736ccc7eb1d9644a30ae0cca7b8424b'   # newstruct/motion.py these blocks replace
REJECT = 'this robot has one arm (R, with hand Rh): the left-arm arguments L and Lh are not accepted'

MOTION = [
    ('"""Motion helpers shared by every program: poses, the commanded state of both arms, and 44-d rows.\n', '\nfrom __future__',
     '"""Motion helpers shared by every program: poses, the commanded state of the arm, and 22-d rows.\n\n'
     'This robot has ONE arm. A RAX single-arm row is [xyz 3, rotvec 3, hand 16], one per 0.02 s control step; the\n'
     "environment's operational-space controller pulls the flange toward its commanded pose. A program keeps a commanded\n"
     'state ``Cmd`` (what it last asked for) and moves by interpolating it; a hand that is not moved keeps its grip.\n'
     'The arm is named ``R`` and its hand ``Rh``, as the right arm of the two-arm robots; ``L`` / ``Lh`` are rejected.\n"""\n'),
    ('ARMS = ("R", "L")\n', None, 'ARMS = ("R",)\n'),
    ('def parse_state(state) -> dict:\n', '@dataclass\nclass Cmd:\n',
     'def parse_state(state) -> dict:\n'
     '    """23-d proprio -> {\'R\': Pose, \'Rh\': 16} (measured)."""\n'
     '    s = np.asarray(state, float)\n'
     '    return {"R": Pose.from_pq(s[0:3], s[3:7]), "Rh": s[7:23].copy()}\n\n\n'),
    ('@dataclass\nclass Cmd:\n', 'def smooth(t: np.ndarray)',
     '@dataclass\nclass Cmd:\n'
     '    """Commanded flange pose and hand targets of the arm."""\n'
     '    R: Pose\n'
     '    Rh: np.ndarray\n'
     '    _rv: dict = field(default_factory=dict)  # last rotvec, for continuity\n\n'
     '    @staticmethod\n'
     '    def from_state(state) -> "Cmd":\n'
     '        s = parse_state(state)\n'
     '        return Cmd(s["R"], s["Rh"])\n\n'
     '    def copy(self) -> "Cmd":\n'
     '        return Cmd(Pose(self.R.pos.copy(), self.R.rot), self.Rh.copy(), dict(self._rv))\n\n'
     '    def _rotvec(self, arm: str, rot: Rotation) -> np.ndarray:\n'
     '        rv = rot.as_rotvec()\n'
     '        ref = self._rv.get(arm)\n'
     '        ang = np.linalg.norm(rv)\n'
     '        if ref is not None and ang > 1e-9:  # pick the equivalent rotvec closest to the previous one\n'
     '            alt = rv / ang * (ang - 2 * np.pi)\n'
     '            if np.linalg.norm(alt - ref) < np.linalg.norm(rv - ref):\n'
     '                rv = alt\n'
     '        self._rv[arm] = rv\n'
     '        return rv\n\n'
     '    def row(self) -> np.ndarray:\n'
     '        return np.concatenate([self.R.pos, self._rotvec("R", self.R.rot), self.Rh])\n\n\n'),
    ('def plan(cmd: Cmd, n: int,', 'def yaw_rot(yaw: float)',
     'def plan(cmd: Cmd, n: int, R: Pose | None = None, L=None, Rh=None, Lh=None) -> list[np.ndarray]:\n'
     '    """Rows that take ``cmd`` to the given targets over ``n`` control steps (minimum jerk); ``cmd`` is updated to the\n'
     '    targets. An arm pose / hand target not given keeps its command. This robot has one arm: ``L`` and ``Lh`` are\n'
     '    rejected."""\n'
     '    if L is not None or Lh is not None:\n'
     '        raise ValueError(%r)\n'
     '    n = max(1, int(n))\n'
     '    start = cmd.copy()\n'
     '    tgt_R = R or start.R\n'
     '    tgt_Rh = start.Rh if Rh is None else np.asarray(Rh, float)\n'
     '    s = smooth(np.arange(1, n + 1) / n)\n'
     '    slerp = Slerp([0, 1], Rotation.concatenate([start.R.rot, tgt_R.rot]))\n'
     '    rows = []\n'
     '    for u in s:\n'
     '        cmd.R = Pose(start.R.pos + u * (tgt_R.pos - start.R.pos), slerp(u))\n'
     '        cmd.Rh = start.Rh + u * (tgt_Rh - start.Rh)\n'
     '        rows.append(cmd.row())\n'
     '    cmd.R, cmd.Rh = tgt_R, tgt_Rh\n'
     '    return rows\n\n\n' % REJECT),
]
NEWSTRUCT = {
    'motion.py': MOTION,
    'runtime.py': [
        ('    if a.ndim != 2 or a.shape[1] != 44:\n        raise ValueError(f"rows must be 44-d (got shape {a.shape})")\n', None,
         '    if a.ndim != 2 or a.shape[1] != 22:\n        raise ValueError(f"rows must be 22-d (got shape {a.shape})")\n'),
        ('            array(row, 44)\n', None, '            array(row, 22)\n'),
        ('``state() step(rows) move(n, R=, L=, Rh=, Lh=, hold=) hold(n) world()', None,
         '``state() step(rows) move(n, R=, Rh=, hold=) hold(n) world()'),
    ],
    'robot.py': [
        ('``move(n, R=, L=, Rh=, Lh=, hold=)`` / ``hold(n)`` (interpolated moves of the commanded state ``cmd``)', None,
         '``move(n, R=, Rh=, hold=)`` / ``hold(n)`` (interpolated moves of the commanded state ``cmd``; one arm: ``L=`` / ``Lh=`` are rejected)'),
    ],
    'bridge/rax_robot.py': [
        ('.reshape(-1, 44)]', None, '.reshape(-1, 22)]'),
        ('[R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16, L hand 16]', None, '[flange pos 3, quat wxyz 4, hand 16]'),
    ],
    'sim.py': [
        ('    return np.concatenate([s[0:3], rv(s[3:7]), s[14:30], s[7:10], rv(s[10:14]), s[30:46]])\n', None,
         '    return np.concatenate([s[0:3], rv(s[3:7]), s[7:23]])  # single arm: 23-d state -> 22-d row\n'),
        ('{"state": obs["state"][:46], "prompt": prompt}', None, '{"state": obs["state"][:23], "prompt": prompt}'),
    ],
    'joint_return.py': [
        ("    names=[f'joint{i}_{side}' for side in ('right','left') for i in range(1,8)]\n"
         "    names+=list(raw._allegro_joint_right_names)+list(raw._allegro_joint_left_names)\n", None,
         "    names=[f'joint{i}' for i in range(1,8)]  # single arm\n"
         "    names+=list(raw._allegro_joint_names)\n"),
    ],
    'realmode.py': [
        ('"state": "46-d proprio: R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16, L hand 16",', None,
         '"state": "23-d proprio: flange pos 3, quat wxyz 4, hand 16 (one arm, named R; hand Rh)",'),
        ('"row": "44-d: R xyz 3, R rotvec 3, R hand 16, L xyz 3, L rotvec 3, L hand 16 (one 0.02 s step)",', None,
         '"row": "22-d: xyz 3, rotvec 3, hand 16 (one 0.02 s step)",'),
        # the env's own step counter includes RAX's pre-roll (click_mouse: 30 steps before the agent's first)
        ('    if ctx.task == "bimanual_block_stack6" or ctx.task in D11:\n        sim.raw.env_step = steps0\n', None,
         '    if ctx.task == "bimanual_block_stack6" or ctx.task in D11:\n'
         '        sim.raw.env_step = steps0 + (d11.SPECS[ctx.task].preroll if ctx.task in D11 else 0)\n'),
    ],
    'brief/demo.py': [
        ("Inputs rule. A demo's ``trajectory.npz`` holds ``state`` (T,1,D): columns 0:46 are the robot's proprioception\n", 'Joint order differs between the hands',
         "Inputs rule (one arm). A demo's ``trajectory.npz`` holds ``state`` (T,1,D): columns 0:23 are the robot's proprioception\n"
         '(0:3 flange pos, 3:7 flange quat wxyz, 7:23 Allegro joints); columns 23: are PRIVILEGED simulator object/scene\n'
         'state. ``load`` slices state[..., :23] on read and never keeps the rest; it also never opens ``replay.zarr``.\n'
         'Allowed: state[0:23], ``action`` (23 absolute commands: flange target pos + quat wxyz + 16 hand targets),\n'
         '``action_rotvec`` (22, the same with a rotation vector), ``timestamp``, the videos, and the robot\'s own MuJoCo\n'
         'model, used here for the Allegro forward kinematics (flange pose x hand-joint FK; no arm joints needed).\n\n'),
        ('SIDES = ("right", "left")\n', None, 'SIDES = ("right",)   # one arm: the right Allegro hand\n'),
        ('STATE_POS = {"right": slice(0, 3), "left": slice(7, 10)}\n'
         'STATE_QUAT = {"right": slice(3, 7), "left": slice(10, 14)}\n'
         'STATE_HAND = {"right": slice(14, 30), "left": slice(30, 46)}\n'
         'ACTION_POS = {"right": slice(0, 3), "left": slice(23, 26)}\n'
         'ACTION_QUAT = {"right": slice(3, 7), "left": slice(26, 30)}\n'
         'ACTION_HAND = {"right": slice(7, 23), "left": slice(30, 46)}\n', None,
         'STATE_POS = {"right": slice(0, 3)}\n'
         'STATE_QUAT = {"right": slice(3, 7)}\n'
         'STATE_HAND = {"right": slice(7, 23)}\n'
         'ACTION_POS = {"right": slice(0, 3)}\n'
         'ACTION_QUAT = {"right": slice(3, 7)}\n'
         'ACTION_HAND = {"right": slice(7, 23)}\n'),
        ('.reshape(len(z["state"]), -1)[:, :46].copy()  # proprio only', None, '.reshape(len(z["state"]), -1)[:, :23].copy()  # proprio only'),
        ('    assert state.shape[1] == 46, "proprio only: state[..., 0:46]"\n', None,
         '    assert state.shape[1] == 23, "proprio only: state[..., 0:23]"\n'),
        ('        action_rotvec = np.concatenate([action[:, 0:3], rv(action[:, 3:7]), action[:, 7:23], action[:, 23:26],\n'
         '                                        rv(action[:, 26:30]), action[:, 30:46]], axis=1)\n', None,
         '        action_rotvec = np.concatenate([action[:, 0:3], rv(action[:, 3:7]), action[:, 7:23]], axis=1)\n'),
    ],
    'brief/priors.py': [
        ('    for side in ("right", "left"):\n', None, '    for side in ("right",):\n'),
        ('world="MuJoCo world, z up, metres; right arm base at y=-0.4, left at y=+0.4",', None,
         'world="MuJoCo world, z up, metres; one arm (called right)",'),
    ],
    'brief/make_brief.py': [
        ('help="right=<name> / left=<name>")', None, 'help="right=<name> (the one hand)")'),
        ('    if set(hands) - {"right", "left"}:\n        ap.error("--hand-object takes right=<name> or left=<name>")\n', None,
         '    if set(hands) - {"right"}:\n        ap.error("--hand-object takes right=<name> (this robot has one hand)")\n'),
    ],
}
# words replaced wherever they stand in the runtime core that is shipped to the learner and in the brief tool
TOKENS = {
    'runtime.py': [('state46', 'state23')],
    'robot.py': [('46-d proprio', '23-d proprio'), ('44-d rows', '22-d rows')],
    'bridge/rax_robot.py': [('46-d', '23-d'), ('44-d', '22-d')],
    'brief/demo.py': [('(T,46)', '(T,23)'), ('(T,44)', '(T,22)')],
    'brief/priors.py': [('state[0:46]', 'state[0:23]'), ('state[46:]', 'state[23:]')],
    'brief/make_brief.py': [('state[0:46]', 'state[0:23]')],
}
HARNESS = {
    'build_skill.py': [
        ('"state": state.reshape(T, -1)[:, :46].copy(),  # proprio only; columns 46: are simulator state', None,
         '"state": state.reshape(T, -1)[:, :23].copy(),  # proprio only; columns 23: are simulator state (single arm)'),
        ('    videos = (("videos/ego.mp4", *VIDEO_FILES[1:]) if task == "bimanual_microwave_cook" or task in D11 else VIDEO_FILES)\n', None,
         '    videos = (f"videos/{official[\'base_camera\']}.mp4", "videos/wrist.mp4")  # single arm: the task\'s base camera and the wrist camera\n'),
        ('"trajectory.npz": "state (T,46) proprio, action (T,46), action_rotvec (T,44), timestamp (T,)",', None,
         '"trajectory.npz": "state (T,23) proprio, action (T,23), action_rotvec (T,22), timestamp (T,)",'),
        ('"videos/": ("ego.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4" if task == "bimanual_microwave_cook" or task in D11 else '
         '"random_camera.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4"),', None,
         '"videos/": f"{official[\'base_camera\']}.mp4 (scene camera), wrist.mp4",'),
        ('"dropped": ["trajectory.npz state columns 46: (simulator object/scene state)",', None,
         '"dropped": ["trajectory.npz state columns 23: (simulator object/scene state)",'),
        # the last word on every text file of the built skill (d11_skill.finish), before the files are hashed
        ('    operator["files"] = {p.relative_to(out).as_posix(): sha256(p) for p in sorted(out.rglob("*")) if p.is_file()}\n', None,
         '    D11S.finish(out, D11T, task)\n'
         '    operator["files"] = {p.relative_to(out).as_posix(): sha256(p) for p in sorted(out.rglob("*")) if p.is_file()}\n'),
    ],
}


def _apply(text, edits, rel):
    for old, end, new in edits:
        assert text.count(old) == 1, (rel, old[:70], text.count(old))
        if end is None:
            text = text.replace(old, new)
        else:
            a = text.index(old)
            assert text.count(end) >= 1 and text.index(end, a) > a, (rel, end)
            b = text.index(end, a + len(old))
            text = text[:a] + new + text[b:]
    return text


def apply(out):
    """Rewrite the private copy ``out`` (<root>/retargeted/imprint, already retargeted and arrange-patched) for one arm."""
    import hashlib
    from pathlib import Path
    out = Path(out)
    assert hashlib.sha256((out / 'newstruct/motion.py').read_bytes()).hexdigest() == MOTION_SHA, 'newstruct/motion.py changed'
    new, count = {}, 0
    for base, table in (('newstruct', NEWSTRUCT), ('harness/newstruct', HARNESS)):
        for rel, edits in table.items():
            new[base + '/' + rel] = _apply((out / base / rel).read_text(), edits, rel)
            count += len(edits)
    for rel, pairs in TOKENS.items():
        text = new.get('newstruct/' + rel) or (out / 'newstruct' / rel).read_text()
        for old, word in pairs:
            assert text.count(old) >= 1, (rel, old)
            text = text.replace(old, word)
            count += 1
        new['newstruct/' + rel] = text
    for rel, text in new.items():
        (out / rel).write_text(text)
    for rel in ('newstruct/motion.py', 'newstruct/runtime.py', 'newstruct/robot.py', 'newstruct/bridge/rax_robot.py', 'newstruct/deploy.py'):
        text = (out / rel).read_text()   # what a skill and a bundle ship
        for bad in ('44', '46', 'both arms', 'L hand', 'L pos'):
            assert bad not in text, (rel, bad)
    (out / 'SINGLE_ARM.txt').write_text('this copy serves single-arm tasks only (single_arm.py): 23-d state, 22-d rows, arm R\n')
    return count
