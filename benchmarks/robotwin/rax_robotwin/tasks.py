"""RoboTwin 2.0 task catalog for the RAX 'robotwin' backend (jmy, 2026-11-15). Pure configuration: no simulator imports.

Each official task exists in two harness variants: `<task>` = the clean scene (task config demo_clean) and
`<task>_random` = the official domain randomization (demo_randomized: cluttered table, random background and
lighting, table height +-3 cm). RAX adapts `<task>` -> `<task>_random` natively, which is RoboTwin's clean-to-
randomized (C2R) setting. Embodiment aloha-agilex (two 6-joint arms with parallel grippers), as the leaderboard.

Layouts: layout k of collection c is the k-th seed, counting from SEED_BASE[c], on which RoboTwin's own expert
succeeds (the official evaluation protocol). Collection 1 (formal) starts at 100000, the official evaluation seeds
(eval seed 0); exploration and demonstrations use disjoint ranges. One step = one `take_action` call (a planned motion
to the row's end-effector targets), and the step limit is the official per-task limit, as on the leaderboard.
"""
from pathlib import Path
import json
import os



def protocol():
    p = Path(__file__).with_name('protocol.json')
    return json.loads(p.read_text()) if p.is_file() else {}


def real_mode():
    """Information protocol of this installed copy (install.py --real-mode writes protocol.json; jmy 2026-11-21)."""
    return protocol().get('real_mode') is True


def practice_budget():
    """Practice mode (jmy 2026-11-24): {'units': U, 'rows_per_unit': R} -- the budget in whole-run units, one unit
    being R executed rows (a whole run of the carried program on the clean scene); None when off."""
    p = protocol()
    return ({'units': p['practice_units'], 'rows_per_unit': p['rows_per_unit'],
             'whole_run_progress': bool(p.get('whole_run_progress')),
             'drill_required': bool(p.get('drill_required')),
             'no_rest': bool(p.get('no_rest'))} if p.get('practice_units') else None)


ROOT = Path(os.environ.get('ROBOTWIN_ROOT') or (Path.home() / 'RoboTwin'))
TASKS = ('place_empty_cup', 'stack_blocks_two', 'place_object_basket', 'beat_block_hammer', 'handover_block',
         'lift_pot', 'place_a2b_left', 'adjust_bottle', 'pick_dual_bottles', 'place_container_plate',
         'stack_blocks_three', 'blocks_ranking_rgb', 'place_dual_shoes',  # jmy 2026-11-22, harder tasks
         'hanging_mug', 'put_bottles_dustbin', 'place_cans_plasticbox', 'blocks_ranking_size', 'stack_bowls_three',
         'put_object_cabinet',  # jmy 12-09, Simulation task list
         # Full RoboTwin 2.0 benchmark (50 official tasks)
         'click_alarmclock', 'click_bell', 'dump_bin_bigbin', 'grab_roller', 'handover_mic', 'move_can_pot',
         'move_pillbottle_pad', 'move_playingcard_away', 'move_stapler_pad', 'open_laptop', 'open_microwave',
         'pick_diverse_bottles', 'place_a2b_right', 'place_bread_basket', 'place_bread_skillet', 'place_burger_fries',
         'place_can_basket', 'place_fan', 'place_mouse_pad', 'place_object_scale', 'place_object_stand',
         'place_phone_stand', 'place_shoe', 'press_stapler', 'rotate_qrcode', 'scan_object', 'shake_bottle',
         'shake_bottle_horizontally', 'stack_bowls_two', 'stamp_seal', 'turn_switch')
RANDOM_SUFFIX = '_random'
CAMERAS = ('head_camera', 'front_camera', 'left_camera', 'right_camera')
ACTION_DIM = 16                     # per arm: wrist xyz (m, world), quaternion wxyz, gripper 0 closed .. 1 open
STATE_DIM = 30                      # left/right wrist pose (7 + 7), grippers (2), joint positions (14: 6 + 1 per arm)
EXPLORATION_COLLECTION, FORMAL_COLLECTION, DEMO_COLLECTION = 0, 1, 2
SEED_BASE = {0: 3_000_000, 1: 100_000, 2: 5_000_000}
FORMAL_LAYOUTS = 100
EPISODE_SECONDS = int(protocol().get('episode_seconds', 1800))  # wall-clock limit per episode (task_timeouts); a
# protocol may raise it (jmy 11-27, Part E: the simulator's rebuilds, not robot time, made it bind)
MAX_ACTION_ROWS = 20                # rows per step call (each row is a whole planned motion)
FRAME_STRIDE = 1
CONTROL_HZ = 1                      # nominal: frames are reported per row (one planned motion each)


def task_names():
    return sorted([*TASKS, *(t + RANDOM_SUFFIX for t in TASKS)])


def official(task):
    """Harness task -> (RoboTwin task name, task config)."""
    if task in TASKS:
        return task, 'demo_clean'
    if task.endswith(RANDOM_SUFFIX) and task[:-len(RANDOM_SUFFIX)] in TASKS:
        return task[:-len(RANDOM_SUFFIX)], 'demo_randomized'
    raise ValueError(f'Unknown RoboTwin task: {task!r}; supported: {", ".join(task_names())}')


def task_info(task):
    name, config = official(task)
    return {'name': name, 'config': config, 'prompt': instruction(name)}


def instruction(name):
    """The task's public one-line description (description/task_instruction/<task>.json), else the name."""
    import json
    path = ROOT / 'description' / 'task_instruction' / f'{name}.json'
    try:
        data = json.loads(path.read_text())
        return str(data.get('full_description') or data.get('description') or name.replace('_', ' '))
    except (OSError, ValueError):
        return name.replace('_', ' ')


def step_limit(name):
    import yaml
    limits = yaml.safe_load((ROOT / 'env_cfg' / 'task_config' / '_eval_step_limit.yml').read_text())
    return int(limits.get(name, 1000))


def check_collection(collection, layout_id):
    if collection not in SEED_BASE:
        raise ValueError('collection must be 0 (exploration), 1 (formal) or 2 (demonstrations)')
    if collection == FORMAL_COLLECTION and not 0 <= int(layout_id) < FORMAL_LAYOUTS:
        raise ValueError(f'formal layouts are 0..{FORMAL_LAYOUTS - 1}')


# The success rule of each task in words, from RoboTwin's own check_success (z is world height; the table top is near
# z = 0.74 m in the clean scene). Disclosed in TASK.md so that the learner knows exactly what is checked.
SUCCESS = {
    'place_empty_cup': 'the cup stands on the coaster (its centre within 3.5 cm of the coaster centre horizontally and '
                       '1.5 cm vertically) and both grippers are open.',
    'stack_blocks_two': 'the second block rests on top of the first (within 2.5 cm horizontally of the first block, '
                        '5 cm higher, within 1.2 cm) and both grippers are open.',
    'place_object_basket': 'the object is inside the basket, touching the basket and not the table, the basket has been '
                           'lifted at least 2 cm and stays upright, and the object is raised at least 2 cm and within '
                           'about 15 cm of the basket centre.',
    'beat_block_hammer': "the hammer's head touches the block, within 2 cm horizontally of the block's top centre.",
    'handover_block': 'the block, passed from one gripper to the other, sits on the target pad (within 3 cm '
                      'horizontally and 1 cm vertically of its centre) and the right gripper is open.',
    'lift_pot': 'both grippers hold the pot at its two handles (each within 3 cm of a handle), the pot is raised above '
                'z = 0.82 m and stays upright.',
    'place_a2b_left': 'the first object stands 8-20 cm to the left of the second object (same depth within 5 cm) and '
                      'both grippers are open.',
    'adjust_bottle': 'the lying bottle is picked up by the arm on its side and held above z = 0.90 m, moved at least '
                     '15 cm towards that side (x < -0.15 m for the left arm, x > 0.15 m for the right arm).',
    'pick_dual_bottles': 'each arm holds one bottle above z = 0.89 m, within 10 cm horizontally of a point in front '
                         'of the robot (left bottle near x = -0.06 m, right bottle near x = 0.06 m, both near '
                         'y = -0.105 m).',
    'place_container_plate': 'the container rests on the plate (within 5 cm horizontally and 3 cm vertically of the '
                             'plate) and both grippers are open.',
    'stack_blocks_three': 'the green block rests on the red block and the blue block on the green block (each within '
                          '2.5 cm horizontally of the block below and 5 cm higher, within 1.2 cm) and both grippers '
                          'are open.',
    'blocks_ranking_rgb': 'the red, green and blue blocks stand in a row from left to right (x increasing: red, then '
                          'green, then blue), each neighbour within 13 cm in x and 3 cm in y of the next, and both '
                          'grippers are open.',
    'place_dual_shoes': 'both shoes lie in the shoebox with their tips pointing left (orientation within about 0.07 '
                        'per quaternion component of wxyz [0.5, 0.5, -0.5, -0.5]), the shoe that starts on the left '
                        '(x < 0) within 5 cm of (x, y) = (0, -0.17) m and the other within 5 cm of (0, -0.09) m, each about 1 cm above '
                        'the box (within 3 cm), and both grippers are open.',
    'hanging_mug': "the mug hangs on the rack: the mug's hanging point (its handle) is within 2 cm horizontally of "
                   "the middle of the rack's hook and above z = 0.86 m, and the right gripper is open.",
    'put_bottles_dustbin': 'every bottle is inside the dustbin to the left of the table (each within 22 cm in x and '
                           '32.5 cm in y of (x, y) = (-0.45, 0) m and between z = 0.2 m and 0.7 m).',
    'place_cans_plasticbox': "both cans stand in the plastic box (each within 4 cm horizontally of one of the box's "
                             'two compartments) and both grippers are open.',
    'blocks_ranking_size': 'the three blocks stand in a row from left to right in order of size, largest first (x '
                           'increasing), each neighbour within 13 cm in x and 3 cm in y of the next, and both '
                           'grippers are open.',
    'put_object_cabinet': "the object is in the cabinet's drawer: within 5 cm in x and in y of the drawer's placing point, "
                          'between 0.7 cm and 12 cm above the height it started at, and the gripper of the arm on the '
                          "object's side (x > 0: right, else left) is open.",
    'stack_bowls_three': 'the three bowls are stacked (each within 4 cm horizontally of the one below, at most 2 cm '
                         'above the heights 0.74, 0.77 and 0.81 m above the floor, shifted with the table) and both '
                         'grippers are open.',
    # jmy 12-21, full RoboTwin bench: each from the task's check_success
    'click_alarmclock': "the gripper of the arm on the clock's side (x < 0: left, else right) is closed and a gripper "
                        "touches the alarm clock within 3 cm (in x, in y and in z) of its top button.",
    'click_bell': "the gripper of the arm on the bell's side (x < 0: left, else right) is closed and a gripper touches "
                  'the bell within 2.5 cm (in x and in y) and 3 cm (in z) of its top centre.',
    'dump_bin_bigbin': 'the small desk trash bin is held up (its origin above z = 1.0 m) and all five garbage balls '
                       'are between z = 0.13 m and 0.25 m (inside the big dustbin on the floor to the left of the '
                       'table).',
    'grab_roller': 'both grippers are closed and the roller is raised above z = 0.80 m.',
    'handover_mic': 'the microphone is handed over: the gripper of the arm on the side it started on (x > 0: right, '
                    "else left) is open, the other arm's gripper is closed, a gripper touches the microphone, and the "
                    "microphone's functional point is above z = 0.92 m and on the receiving arm's side (x < 0 for the "
                    'left arm, x > 0 for the right arm).',
    'move_can_pot': 'the can stands upright beside the pot on the side it started on (x > 0: right of the pot): at '
                    'most 20 cm from the pot in x and within 3.5 cm of it in y, Euler angles (sxyz) x within 15 '
                    "degrees of 90 and y within 15 degrees of 0, its origin at most 1 mm above the pot's, and both "
                    'grippers are open.',
    'move_pillbottle_pad': "the pill bottle stands on the pad (within 3 cm of the pad's centre in x and in y, its "
                           'origin within 5 mm of z = 0.741 m, shifted with the table) and both grippers are open.',
    'move_playingcard_away': 'the playing cards are more than 23 cm to the side of the centre line (|x| > 0.23 m) '
                             'and both grippers are open.',
    'move_stapler_pad': "the stapler lies on the pad (within 2 cm of the pad's centre in x and in y and 1 cm in z) "
                        'with the four components of its orientation quaternion equal in magnitude (within 0.02), and '
                        'both grippers are open.',
    'open_laptop': "the laptop's lid is opened to at least 40% of its hinge range (it starts at 20%) and the gripper "
                   "tip of the arm facing the laptop (left when the laptop's own x axis points towards +x, else right) "
                   "is within 10 cm of the lid's contact point.",
    'open_microwave': "the microwave's door is opened to at least 60% of its hinge's upper limit.",
    'pick_diverse_bottles': 'each arm holds one bottle above z = 0.89 m, within 10 cm horizontally of a point in '
                            'front of the robot (left bottle near x = -0.06 m, right bottle near x = 0.06 m, both '
                            'near y = -0.105 m).',
    'place_a2b_right': 'the first object stands 8-20 cm to the right of the second object (same depth within 5 cm) '
                       'and both grippers are open.',
    'place_bread_basket': 'every bread is in the basket (within 5 cm of the basket centre in x and in y, above '
                          'z = 0.73 m, shifted with the table) and both grippers are open.',
    'place_bread_skillet': "the bread is in the skillet (within 3.5 cm in x and in y of the skillet's functional "
                           'point) and both the bread and that point are above z = 0.76 m (shifted with the table).',
    'place_burger_fries': "the hamburger and the fries are on the tray, each within 8 cm horizontally of its own spot "
                          "(the hamburger at the tray's first functional point, the fries at its second), and both "
                          'grippers are open.',
    'place_can_basket': 'the can is inside the basket, touching the basket and not the table, the basket has been '
                        'lifted at least 2 cm and stays upright, and the can is raised at least 2 cm and within about '
                        '15 cm of the basket centre.',
    'place_fan': "the fan stands on the pad (within 4 cm of the pad's centre in x, y and z) with its orientation "
                 'within 0.05 per quaternion component of wxyz [0.707, 0.707, 0, 0], and both grippers are open.',
    'place_mouse_pad': "the mouse lies on the pad (within 1.5 cm in x and 1.2 cm in y of the pad's centre), aligned "
                       'with it (of its orientation quaternion wxyz, |y*z| or |w*x| within 0.015 of 0.49), and both '
                       'grippers are open.',
    'place_object_scale': "the object is on the scale (within 3.5 cm horizontally of the scale's functional point and "
                          "at most 1 cm below it) and the gripper of the arm on the object's starting side (x > 0: "
                          'right, else left) is open.',
    'place_object_stand': "the object is on the display stand (within 3 cm of the stand's centre in x and in y) and "
                          'both grippers are open.',
    'place_phone_stand': "the phone rests on the stand (its functional point within 4.5 cm in x, 4 cm in y and 4 cm "
                         "in z of the stand's functional point) and both grippers are open.",
    'place_shoe': 'the shoe lies with its tip pointing left (orientation within 0.07 per quaternion component of wxyz '
                  '[0.5, 0.5, -0.5, -0.5]) within 5 cm in x and 2 cm in y of (x, y) = (0, -0.08) m, and both '
                  'grippers are open.',
    'press_stapler': 'a gripper touches the stapler within 3 cm (in x, in y and in z) of its pressing point on top.',
    'rotate_qrcode': "the QR-code sign's orientation is within 0.05 per quaternion component of wxyz [0.707, 0.707, "
                     '0, 0], it rests on the table (origin below z = 0.75 m, shifted with the table), and both '
                     'grippers are open.',
    'scan_object': "both grippers are closed and the object is in front of the scanner's head (its functional "
                   "point): 0-7 cm from it along the head's +z axis and within 2.5 cm of that axis (in each world "
                   'coordinate).',
    'shake_bottle': 'the bottle is lifted: its origin is above z = 0.80 m (shifted with the table).',
    'shake_bottle_horizontally': 'the bottle is lifted: its origin is above z = 0.80 m (shifted with the table).',
    'stack_bowls_two': 'the two bowls are stacked (within 4 cm horizontally of each other, at most 2 cm above the '
                       'heights 0.74 and 0.77 m above the floor, shifted with the table) and both grippers are open.',
    'stamp_seal': "the seal stands on the coloured target square (within 1 cm of its centre in x and in y) and both "
                  'grippers are open.',
    'turn_switch': 'the switch is turned to the end of its range (its joint within 0.05 of its upper limit).'}
