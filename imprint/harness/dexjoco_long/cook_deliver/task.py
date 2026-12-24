"""Task-only configuration of bimanual_cook_deliver; no reference actions or grasp parameters.

Cook, then deliver. The scene of ``bimanual_cook_pack`` without the boxed food: the official
``bimanual_microwave_cook`` scene, robot, controller and reset, the side table to the right of the robot and the red
basket of the official single-arm task ``pick_bucket`` on it, the head camera where cook-and-pack has it. The hot dog
is cooked, taken out of the microwave again, put into the basket, and the basket is lifted by its handle with the hot
dog inside: every later sub-goal needs the state the earlier ones produce (in cook-and-pack the box and the basket can
be handled before the microwave). Every number a stage is judged by is in this file (the official ones are read from
the official environments at run time and only quoted here).
"""
TASK = 'bimanual_cook_deliver'
OFFICIAL_TASK = 'bimanual_microwave_cook'   # scene, reset draws, controller, stage-4 predicate, demonstrations
PACK_TASK = 'pick_bucket'                   # the basket and the two predicates of stages 7 and 8
OFFICIAL_CAP = 1100                         # the official microwave task's own cap; this task ends at STEP_CAP
N_STAGES = 8
STAGES = ('door open', 'hot dog inside the microwave', 'door closed with the hot dog inside', 'START pressed (cooked)',
          'door open again', 'hot dog out of the microwave', 'hot dog inside the basket, released',
          'basket lifted by its handle with the hot dog inside')

# Step cap, by cook-and-pack's rule: the longest complete episode of the operator reference (README, feasibility) x
# the stacking task's headroom (11000 / 7980 = 1.3784), rounded up to the next 100.
REFERENCE_STEPS = 3919  # deliver_reference.py, eight development layouts: complete on 6, in 2876 .. 3919 steps (README)
HEADROOM = 11000 / 7980
STEP_CAP = 5500         # 3919 x 1.3784 = 5402.1, rounded up to the next 100 (to the nearest 100, as cook-and-pack rounds: 5400)
import math as _math
assert STEP_CAP == _math.ceil(REFERENCE_STEPS * HEADROOM / 100) * 100

# Stage thresholds.
DOOR_CLOSED = 1e-2      # |hinge angle| below this, rad: the official value (official env, _compute_success)
INSIDE_MARGIN = 0.01    # m around the interior box int_p0..int_pz: the official value (hot_dog_inside_microwave)
DOOR_OPEN = 0.785       # stages 1 and 5: hinge angle <= -DOOR_OPEN (45 degrees; the hinge runs 0 .. -1.6 rad)
OUT_MARGIN = 0.0        # stage 6: hot dog centre outside the microwave's exterior box ext_p0..ext_pz grown by this
                        # (microwave_serve's stage 6)
BASKET_LIFT = 0.15      # stage 8: every basket bottom site this far above its height at reset, m (official pick_bucket)

# The basket stands where cook-and-pack has it: the centre of the official pick_bucket range (single-arm world, arm
# base axis at (-0.75, 0)) rotated by BASKET_ROT_DEG about the RIGHT arm's base axis (-0.75, -0.40) of this scene, on
# the side table (the table top extended to the right: y -0.80 .. -1.30, x -1.00 .. 0.05, same height and friction,
# part of the table body). Jitter: uniform in a square of half side XY_JITTER, yaw +-YAW_JITTER_DEG (the official
# pick_bucket ranges). The draw is cook-and-pack's own first three numbers: the same layout seed gives the same
# table height, hot dog pose AND basket pose as in cook-and-pack.
RIGHT_BASE_AXIS = (-0.75, -0.40)
PICK_BUCKET_BASE_AXIS = (-0.75, 0.0)
PICK_BUCKET_BASKET_XY = (-0.175, -0.225)   # centre of the official basket range x -0.20..-0.15, y -0.25..-0.20
BASKET_ROT_DEG = -70.0


def _about_base(xy, deg):
    c, s_ = _math.cos(_math.radians(deg)), _math.sin(_math.radians(deg))
    dx, dy = xy[0] - PICK_BUCKET_BASE_AXIS[0], xy[1] - PICK_BUCKET_BASE_AXIS[1]
    return (RIGHT_BASE_AXIS[0] + c * dx - s_ * dy, RIGHT_BASE_AXIS[1] + s_ * dx + c * dy)


BASKET_XY = _about_base(PICK_BUCKET_BASKET_XY, BASKET_ROT_DEG)   # about (-0.765, -1.017)
BASKET_YAW_DEG = BASKET_ROT_DEG
XY_JITTER = 0.025
YAW_JITTER_DEG = 10.0
SIDE_TABLE_POS = (-0.325, -1.05, 0.89)    # table-body frame (world x + 0.15): world x -1.00 .. 0.05, y -1.30 .. -0.80
SIDE_TABLE_HALF = (0.525, 0.25, 0.03)

# Rest test of the practice harness's judge (deliver_judge.py): the hot dog and the basket slower than these (the
# stacking task's values; a hot dog lying in the microwave has the rest test's own limits there), the door and the
# basket handle turning slower than ANGULAR_TOL.
LINEAR_TOL = 0.01       # m/s
ANGULAR_TOL = 0.2       # rad/s

# Learner-visible wording. No simulator coordinates: where things are is said as a person at the robot would say it.
PROMPT = ('Open the microwave door, place the hot dog inside the microwave, close the door, and press the start '
          'button. Then open the door again, take the hot dog out of the microwave, put it into the red basket on the '
          'side table to the right of the robot, let go of it, and lift the basket by its handle. The eight sub-goals '
          'count in this order: (1) the door is open by at least 45 degrees; (2) the hot dog is inside the microwave; '
          '(3) the door is closed with the hot dog inside; (4) the start button is pressed; (5) the door is open '
          'again by at least 45 degrees; (6) the hot dog is out of the microwave; (7) the hot dog is inside the '
          'basket and no hand touches it; (8) the basket, with the hot dog inside, is lifted at least 15 cm above '
          'where it stood. The task is complete at sub-goal 8; the hand may still hold the handle then.')
# The one sentence of TASK.md about the demonstrations.
DEMO_NOTE = ('The three expert demonstrations were recorded on the official task bimanual_microwave_cook, without the '
             'side table and the basket and with the head camera at another position than in this task: they cover '
             'only sub-goals 1 to 4 (open the door, put the hot dog inside, close the door, press the start button) '
             'and stop there. There is no demonstration of sub-goals 5 to 8.')
