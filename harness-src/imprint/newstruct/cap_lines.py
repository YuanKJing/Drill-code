"""The two lines of the shipped runtime core that hold the official 1500-step episode (constants only, no imports).

``robot.py`` and ``runtime.py`` are copied into every skill and every bundle and stay as they are. For a task variant
with a longer episode (harness/hanoi_wide/wide_layouts.py: ``EPISODE_CAP`` + ``TOLD_CAP``) the harness replaces what
these lines compute in place (newstruct/caps.py), and harness/newstruct/build_skill.py ships copies of the two files
with the lines rewritten for the task's cap. Both check that each ``old`` text occurs exactly once.
"""
OFFICIAL_CAP = 1500
OBS_CAP = 40  # observe calls a program may make in one episode of the practice robot (realmode.py)


def obs_cap(cap: int) -> int:
    """Observe calls per episode for a task whose episode has ``cap`` control steps: 40 up to 4200 steps (every task
    before bimanual_hanoi7_wide), in proportion to the episode beyond that (40 per 3000 steps, rounded to a
    multiple of 10: 100 for 7350 steps), so that a whole run of a longer task is not cut short by a limit that RAX's
    own episodes do not have."""
    return OBS_CAP if int(cap) <= 4200 else int(round(OBS_CAP * int(cap) / 3000 / 10.0)) * 10
# file of the runtime core -> (the text that holds the official cap, the same text for a cap of {cap})
SHIPPED = {
    "robot.py": ("STEP_CAP = 1500  # the official episode (control steps of 0.02 s)",
                 "STEP_CAP = {cap}  # this task's episode (control steps of 0.02 s)"),
    "runtime.py": ('    out["steps"] = 1500 - robot.remaining\n', '    out["steps"] = {cap} - robot.remaining\n'),
}
