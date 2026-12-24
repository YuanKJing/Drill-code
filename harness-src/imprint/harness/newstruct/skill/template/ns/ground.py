"""G: perception. ``locate(robot) -> world``: {object name: [x, y, z, qw, qx, qy, qz], ...} from the cameras.

Deployed (rehearsals, formal episodes), ``robot`` gives ``observe() -> (meta, rgb, depth)`` (per camera: HxWx3 uint8,
HxW float32 metres, nan = invalid), ``calibration()`` (camera intrinsics and world poses) and ``state()`` (46-d
proprio). In the simulator service the inner loop gives your blocks the true poses instead, under the names
``ns.py info`` lists; return the same names here so verify.py and primitives.py run unchanged in both places.
"""


def locate(robot):
    return {}
