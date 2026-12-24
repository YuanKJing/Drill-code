"""Task-only configuration of bimanual_cook_pack; no reference actions or grasp parameters.

Cook, then pack. The official ``bimanual_microwave_cook`` scene, robot, controller and reset, plus the two objects of
the official single-arm task ``pick_bucket`` (the red shopping basket with its swinging handle and the boxed food)
on the free right-hand side of the table. Every number a stage is judged by is in this file (the official ones are
read from the official environments at run time and only quoted here).
"""
TASK = 'bimanual_cook_pack'
OFFICIAL_TASK = 'bimanual_microwave_cook'   # scene, reset draws, controller, stage-4 predicate, demonstrations
PACK_TASK = 'pick_bucket'                   # the objects and the two predicates of stages 5 and 6
OFFICIAL_CAP = 1100                         # the official microwave task's own cap; this task ends at STEP_CAP
N_STAGES = 6
STAGES = ('door open', 'hot dog inside the microwave', 'door closed with the hot dog inside', 'START pressed (cooked)',
          'boxed food inside the basket, released', 'basket lifted by its handle with the boxed food inside')

# Step cap: the longest complete episode of the operator reference (README) x the stacking task's headroom
# (11000 / 7980 = 1.3784), rounded to the nearest 100.
REFERENCE_STEPS = 1884
HEADROOM = 11000 / 7980
STEP_CAP = 2600
assert STEP_CAP == round(REFERENCE_STEPS * HEADROOM / 100) * 100

# Stage thresholds.
DOOR_CLOSED = 1e-2      # |hinge angle| below this, rad: the official value (official env, _compute_success)
INSIDE_MARGIN = 0.01    # m around the interior box int_p0..int_pz: the official value (hot_dog_inside_microwave)
DOOR_OPEN = 0.785       # stage 1: hinge angle <= -DOOR_OPEN (45 degrees; the hinge runs 0 .. -1.6 rad)
BASKET_LIFT = 0.15      # stage 6: every basket bottom site this far above its height at reset, m (official pick_bucket)

# Added objects. The microwave scene has no free reachable place for them (the demonstrations' right hand sweeps the
# whole right-hand side of the official table below basket height: README, "clearance"), so they stand on a side
# table: an extension of the table top to the right (y -0.80 .. -1.30, x -1.00 .. 0.05), same height and friction,
# part of the table body (it rises with the table). Start poses = the centres of the official pick_bucket ranges
# (single-arm world, arm base axis at (-0.75, 0)) rotated about the RIGHT arm's base axis (-0.75, -0.40) of this
# scene: the box by BOX_ROT_DEG, the basket by BASKET_ROT_DEG. Each object keeps its official orientation relative
# to the arm (yaw = its rotation angle). Jitter: uniform in a square of half side XY_JITTER, yaw +-YAW_JITTER_DEG,
# the official pick_bucket ranges (5 cm squares, +-10 degrees).
import math as _math
RIGHT_BASE_AXIS = (-0.75, -0.40)
PICK_BUCKET_BASE_AXIS = (-0.75, 0.0)
PICK_BUCKET_BASKET_XY = (-0.175, -0.225)   # centre of the official basket range x -0.20..-0.15, y -0.25..-0.20
PICK_BUCKET_BOX_XY = (-0.325, 0.175)       # centre of the official box range x -0.35..-0.30, y 0.15..0.20
BOX_ROT_DEG = -70.0
BASKET_ROT_DEG = -70.0


def _about_base(xy, deg):
    c, s_ = _math.cos(_math.radians(deg)), _math.sin(_math.radians(deg))
    dx, dy = xy[0] - PICK_BUCKET_BASE_AXIS[0], xy[1] - PICK_BUCKET_BASE_AXIS[1]
    return (RIGHT_BASE_AXIS[0] + c * dx - s_ * dy, RIGHT_BASE_AXIS[1] + s_ * dx + c * dy)


BASKET_XY = _about_base(PICK_BUCKET_BASKET_XY, BASKET_ROT_DEG)   # about (-0.765, -1.017)
BOX_XY = _about_base(PICK_BUCKET_BOX_XY, BOX_ROT_DEG)            # about (-0.440, -0.740)
BASKET_YAW_DEG = BASKET_ROT_DEG
BOX_YAW_DEG = BOX_ROT_DEG
XY_JITTER = 0.025
YAW_JITTER_DEG = 10.0
# Side table (table-body frame: world x + 0.15): centre and half sizes of the added top.
SIDE_TABLE_POS = (-0.325, -1.05, 0.89)    # world x -1.00 .. 0.05, y -1.30 .. -0.80
SIDE_TABLE_HALF = (0.525, 0.25, 0.03)

# Rest test of the practice harness's judge (pack_judge.py): the hot dog, the boxed food and the basket slower than
# these (the stacking task's values), the door and the basket handle turning slower than ANGULAR_TOL.
LINEAR_TOL = 0.01       # m/s
ANGULAR_TOL = 0.2       # rad/s

# Learner-visible wording. No simulator coordinates: where things are is said as a person at the robot would say it.
PROMPT = ('Open the microwave door, place the hot dog inside the microwave, close the door, and press the start '
          'button. Then pick up the boxed food that stands at the right-hand end of the table, put it into the red '
          'basket on the side table to the right of the robot, let go of it, and lift the basket by its handle. The '
          'six sub-goals count in this order: (1) the door is open by at least 45 degrees; (2) the hot dog is inside '
          'the microwave; (3) the door is closed with the hot dog inside; (4) the start button is pressed; (5) the '
          'boxed food is inside the basket and no hand touches it; (6) the basket, with the boxed food inside, is '
          'lifted at least 15 cm above where it stood. The task is complete at sub-goal 6; the hand may still hold '
          'the handle then.')
# The one sentence of TASK.md about the demonstrations.
DEMO_NOTE = ('The three expert demonstrations were recorded on the official task bimanual_microwave_cook, without the '
             'side table, the basket and the boxed food and with the head camera at another position than in this '
             'task: they cover only sub-goals 1 to 4 (open the door, put the hot dog inside, close the door, press '
             'the start button) and stop there. There is no demonstration of sub-goals 5 and 6.')
