"""Task-only configuration of bimanual_microwave_serve; no reference actions or grasp parameters.

The official ``bimanual_microwave_cook`` scene, randomization and controller, with the episode going on after START:
cook, then serve. Every number a stage is judged by is in this file (the official ones are read from the official
environment at run time and only quoted here).
"""
TASK = 'bimanual_microwave_serve'
OFFICIAL_TASK = 'bimanual_microwave_cook'   # scene, reset draws, controller, stage-4 predicate, the three demonstrations
OFFICIAL_CAP = 1100                         # the official task's own cap; this task ends at STEP_CAP instead
N_STAGES = 8
STAGES = ('door open', 'food inside the microwave', 'door closed with the food inside', 'START pressed (cooked)',
          'door open again', 'food out of the microwave', 'food resting on the serving mark, released',
          'door closed again, hands clear')

# Physical reference (operator_reference.py, README section C): five complete episodes of 2548, 2639, 3284, 3841 and
# 4108 control steps. Cap = the longest x the stacking task's headroom (11000 / 7980 = 1.3784) = 5662.7, rounded to
# the nearest 100 as there. The 3841- and 4108-step episodes need fingertip strokes and are not reproduced by the
# native session; from the longest that is (3284) the rule gives 4500, from the shortest (2548) 3500.
REFERENCE_STEPS = 4108
HEADROOM = 11000 / 7980
STEP_CAP = 5700
assert STEP_CAP == round(REFERENCE_STEPS * HEADROOM / 100) * 100

# Serving mark: a thin dark square drawn on the table top (a site of the table body, so it rises with the table and
# keeps its place relative to the table and the microwave). World xy of its centre, half side, half thickness.
# Right of the microwave and of the food's start cells (centre x -0.35..-0.25, y -0.40..-0.30, footprint to y -0.48),
# 0.48 m from the right arm's base axis (-0.75, -0.4), 0.95 m from the door hinge (-0.27, 0.39), whose leaf and handle
# sweep a 0.455 m radius; whole inside the scene camera's image at reset.
MARK_XY = (-0.30, -0.56)
MARK_HALF = 0.05
MARK_HALF_THICKNESS = 0.0002
MARK_RGBA = (0.1, 0.1, 0.1, 0.8)

# Stage thresholds.
DOOR_CLOSED = 1e-2      # |hinge angle| below this, rad: the official value (official env, _compute_success)
INSIDE_MARGIN = 0.01    # m around the interior box int_p0..int_pz: the official value (hot_dog_inside_microwave)
DOOR_OPEN = 0.785       # stages 1 and 5: hinge angle <= -DOOR_OPEN (45 degrees; the hinge runs 0 .. -1.6 rad)
OUT_MARGIN = 0.0        # stage 6: food centre outside the exterior box ext_p0..ext_pz grown by this
ON_MARK_Z = 0.045       # stage 7: food centre at most this above the table top (lying: 0.031-0.032; on end: 0.072)
LINEAR_TOL = 0.01       # stage 7/8: food slower than this, m/s (the stacking task's value)
ANGULAR_TOL = 0.2       # stage 7/8: food turning slower than this, rad/s (the stacking task's value)
# Stage 8 must hold for this many consecutive control steps. The stacking task's final check is a same-step
# predicate (block_stack/env_methods.py: no counter), so the value is 1.
FINAL_HOLD_STEPS = 1

PROMPT = ('Open the microwave door, place the food inside the microwave, close the door, and press the start button. '
          'Then open the door again, take the food out, put it down on the marked serving area on the table, release '
          'it, and close the door. The eight sub-goals count in this order: (1) the door is open by at least 45 '
          'degrees; (2) the food is inside the microwave; (3) the door is closed with the food inside; (4) the start '
          'button is pressed; (5) the door is open again by at least 45 degrees; (6) the food is out of the '
          'microwave; (7) the food lies still on the marked serving area and no hand touches it; (8) the door is '
          'closed again, with the food still on the marked area and both hands clear of the food and the door. The '
          'task is complete at sub-goal 8.')
# The one sentence of TASK.md about the demonstrations (they were recorded on the official task).
DEMO_NOTE = ('The three expert demonstrations were recorded on the official task bimanual_microwave_cook: they cover '
             'only sub-goals 1 to 4 (open the door, put the food inside, close the door, press the start button) and '
             'stop there. There is no demonstration of sub-goals 5 to 8.')
