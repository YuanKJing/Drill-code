"""LIBERO-PRO task catalog for the RAX 'libero' backend (jmy 2026-12-10). Pure configuration: no simulator imports.

The ten LIBERO-10 tasks in LIBERO-PRO's copy of LIBERO (original scenes, BDDL files of libero_10). One 7-joint arm with a
parallel-jaw gripper, LIBERO's operational-space controller (20 Hz). Harness names are short; OFFICIAL gives LIBERO's.

Layouts: layout k of collection 0 (exploration) is LIBERO's own initial-state sampling with numpy seed
SEED_BASE[0] + k (env.seed, env.reset: objects and fixtures placed in their BDDL regions). Formal layout k (collection 1)
is LIBERO's official initial state k of the task (libero_10 .pruned_init, 50 states, set as LIBERO's evaluation does:
seed 0, reset, set_init_state; jmy 12-10). Before 12-10 16:30 CST formal used sampled seeds 100000 + k. Collection 2 (demonstrations): layout k = the initial state (and fixture placement) of human demonstration
demo_k of the task's libero_10 hdf5. One step = one row of `libero_step` (the gripper-centre target pose and the gripper,
executed to convergence by the controller); the step limit is LIBERO's libero_10 evaluation limit (520), in rows.
"""
from pathlib import Path
import json
import os


def protocol():
    p = Path(__file__).with_name('protocol.json')
    return json.loads(p.read_text()) if p.is_file() else {}


def real_mode():
    """Information protocol of this installed copy (install.py --real-mode writes protocol.json)."""
    return protocol().get('real_mode') is True


def practice_budget():
    """Practice mode: {'units': U, 'rows_per_unit': R, ...} as services/robotwin/tasks.py; None when off."""
    p = protocol()
    return ({'units': p['practice_units'], 'rows_per_unit': p['rows_per_unit'],
             'whole_run_progress': bool(p.get('whole_run_progress')),
             'drill_required': bool(p.get('drill_required')),
             'no_rest': bool(p.get('no_rest'))} if p.get('practice_units') else None)


PORT = Path(os.environ.get('LIBERO_PORT_ROOT') or (Path.home() / 'libero'))
ROOT = Path(os.environ.get('LIBERO_ROOT') or (PORT / 'LIBERO-PRO'))
PYTHON = os.environ.get('LIBERO_PYTHON') or str(PORT / 'venv/bin/python')  # LIBERO venv + msgpack, imageio-ffmpeg
CONFIG = os.environ.get('LIBERO_CONFIG_PATH') or str(PORT / 'libero-config')
DATASETS = Path(os.environ.get('LIBERO_DATASETS') or (PORT / 'datasets/libero_10'))
OFFICIAL = {
    'kitchen4_bowl_drawer': 'KITCHEN_SCENE4_put_the_black_bowl_in_the_bottom_drawer_of_the_cabinet_and_close_it',
    'kitchen6_mug_microwave': 'KITCHEN_SCENE6_put_the_yellow_and_white_mug_in_the_microwave_and_close_it',
    'kitchen3_stove_moka': 'KITCHEN_SCENE3_turn_on_the_stove_and_put_the_moka_pot_on_it',
    'kitchen8_two_moka': 'KITCHEN_SCENE8_put_both_moka_pots_on_the_stove',
    'living2_soup_sauce_basket': 'LIVING_ROOM_SCENE2_put_both_the_alphabet_soup_and_the_tomato_sauce_in_the_basket',
    # jmy 12-10: the other five LIBERO-10 tasks
    'living1_soup_cheese_basket': 'LIVING_ROOM_SCENE1_put_both_the_alphabet_soup_and_the_cream_cheese_box_in_the_basket',
    'living2_cheese_butter_basket': 'LIVING_ROOM_SCENE2_put_both_the_cream_cheese_box_and_the_butter_in_the_basket',
    'living5_two_mugs_plates': 'LIVING_ROOM_SCENE5_put_the_white_mug_on_the_left_plate_and_put_the_yellow_and_white_mug_on_the_right_plate',
    'living6_mug_plate_pudding': 'LIVING_ROOM_SCENE6_put_the_white_mug_on_the_plate_and_put_the_chocolate_pudding_to_the_right_of_the_plate',
    'study1_book_caddy': 'STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_back_compartment_of_the_caddy'}
CAMERAS = ('agentview',)
IMAGE_SIZE = 256
ACTION_DIM = 8                      # gripper-centre xyz (m, world), quaternion wxyz, gripper 0 closed .. 1 open
STATE_DIM = 16                      # gripper-centre pose (7), gripper opening (1), gripper command (1), arm joints (7)
EXPLORATION_COLLECTION, FORMAL_COLLECTION, DEMO_COLLECTION = 0, 1, 2
SEED_BASE = {0: 3_000_000}
FORMAL_LAYOUTS = 50
STEP_LIMIT = 520                    # LIBERO's libero_10 evaluation limit, counted in rows
CONTROL_SECONDS = 0.05              # one controller step (20 Hz)
ROW_MAX_CONTROL_STEPS = 60          # a row ends at convergence or after 3 s
HOLD_CONTROL_STEPS = 10             # a hold row waits 0.5 s at the last target
SETTLE_CONTROL_STEPS = (10, 40)     # at the start: gripper opens, objects settle (LIBERO's evaluations wait 10 steps)
EPISODE_SECONDS = int(protocol().get('episode_seconds', 1800))
MAX_ACTION_ROWS = 20
FRAME_STRIDE = 1
CONTROL_HZ = 1                      # nominal: frames are reported per row


def task_names():
    return sorted(OFFICIAL)


def official(task):
    if task not in OFFICIAL:
        raise ValueError(f'Unknown LIBERO task: {task!r}; supported: {", ".join(task_names())}')
    return OFFICIAL[task]


def bddl(task):
    return ROOT / 'libero/libero/bddl_files/libero_10' / f'{official(task)}.bddl'


def init_states_file(task):
    return ROOT / 'libero/libero/init_files/libero_10' / f'{official(task)}.pruned_init'


def dataset(task):
    return DATASETS / f'{official(task)}_demo.hdf5'


def instruction(task):
    """LIBERO's language instruction (the BDDL file's :language line)."""
    for line in bddl(task).read_text().splitlines():
        if '(:language' in line:
            return line.split('(:language', 1)[1].strip().rstrip(')').strip()
    return official(task).split('_', 2)[2].replace('_', ' ')


def task_info(task):
    return {'name': task, 'official': official(task), 'prompt': instruction(task)}


def step_limit(task):
    official(task)
    return STEP_LIMIT


def check_collection(collection, layout_id):
    if collection not in (0, 1, 2):
        raise ValueError('collection must be 0 (exploration), 1 (formal) or 2 (demonstrations)')
    if collection == FORMAL_COLLECTION and not 0 <= int(layout_id) < FORMAL_LAYOUTS:
        raise ValueError(f'formal layouts are 0..{FORMAL_LAYOUTS - 1}')


# The success rule of each task in words, from LIBERO's goal predicates (BDDL :goal, checked by LIBERO's own
# _check_success). Disclosed in TASK.md so that the learner knows exactly what is checked.
SUCCESS = {
    'kitchen4_bowl_drawer': "the black bowl is inside the cabinet's bottom drawer (its centre inside the drawer's "
                            'interior box) and the bottom drawer is pushed fully closed.',
    'kitchen6_mug_microwave': 'the yellow and white mug is inside the microwave (its centre inside the heating '
                              "chamber's box) and the microwave door is shut (within about 0.3 degrees of closed).",
    'kitchen3_stove_moka': "the stove is on (its knob turned by at least 0.5 rad, about 30 degrees) and the moka pot "
                           "stands on the stove's cooking area (its centre over the burner region, touching the stove).",
    'kitchen8_two_moka': "both moka pots stand on the stove's cooking area (each centre over the burner region, touching "
                         'the stove) and the stove is on (its knob turned by at least 0.5 rad, about 30 degrees). '
                         'The stove is on at the start: it must still be on at the end.',
    'living2_soup_sauce_basket': 'the alphabet soup can and the tomato sauce bottle are both inside the basket (each '
                                 "centre inside the basket's interior box).",
    'living1_soup_cheese_basket': 'the alphabet soup can and the cream cheese box are both inside the basket (each '
                                  "centre inside the basket's interior box).",
    'living2_cheese_butter_basket': 'the cream cheese box and the butter are both inside the basket (each centre inside '
                                    "the basket's interior box).",
    'living5_two_mugs_plates': 'the white mug is on the left plate and the yellow and white mug is on the right plate '
                               "(each mug touching its plate, its centre not below the plate's and within 3 cm of it "
                               'horizontally).',
    'living6_mug_plate_pudding': 'the white mug is on the plate (touching it, its centre not below the plate\'s and within '
                                 '3 cm of it horizontally) and the chocolate pudding stands on the table in the 10 cm x '
                                 '10 cm area to the right of the plate (its centre inside that area, touching the table).',
    'study1_book_caddy': "the black book is inside the desk caddy's back compartment (its centre inside the "
                         "compartment's box).",
}
