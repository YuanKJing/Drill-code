"""Patch for services/benchmarks.py: the 'robotwin' registry entry (applied to a case's RAX copy by install.py)."""
ANCHOR = "ALL_ROBOT_TOOLS = frozenset().union(*(b.robot_tools for b in BENCHMARKS.values()))"
ENTRY = '''ROBOTWIN_TOOLS = frozenset({
    'robotwin_status', 'robotwin_observe', 'robotwin_step', 'robotwin_hold', 'robotwin_pixel_to_position',
    'robotwin_rotation_math', 'robotwin_rest',
})
BENCHMARKS['robotwin'] = Benchmark(
    name='robotwin', label='RoboTwin', adapter='services.robotwin.benchmark',
    robot_tools=ROBOTWIN_TOOLS, geometry_tools=frozenset({'robotwin_pixel_to_position'}),
    unscoped_tools=frozenset({'robotwin_rotation_math'}),
    mutating=frozenset({'robotwin_step', 'robotwin_hold', 'robotwin_rest'}),
    previewable=frozenset(), status_tool='robotwin_status', observe_tool='robotwin_observe',
    tool_prefixes=('robotwin_',), episode_tool_prefixes=('robotwin_',),
    simulator_modules=('services.robotwin.server',), startup_seconds=1200,
    robot={'benchmark': 'RoboTwin', 'status': 'robotwin_status', 'observe': 'robotwin_observe',
           'step': 'robotwin_step', 'plan': '', 'pixel': 'robotwin_pixel_to_position', 'hz': 1,
           'overview_camera': 'head_camera', 'overview': 'head, above and behind the arms',
           'cameras': ('head_camera', 'front_camera', 'left_camera', 'right_camera'), 'arms': 'dual',
           'wrist_images': '`left_camera`, `right_camera`',
           'tracking_skill': 'robot-interface'},
    graded_score=False, method_skills=True, episode_reviews=False,
    planner_files=('services/robotwin/session.py', 'services/simulator/protocol.py'),
    vocabulary=r'robotwin_|\\bRoboTwin\\b|\\baloha\\b',
    task_nouns=r'\\b(cup|coaster|blocks?|basket|hammer|pot|bottles?|plate|container)\\b',
    task_tag='RoboTwin', score_label='Formal success rate (held-out layouts)',
    layout_note='RoboTwin: formal plays the official evaluation seeds (expert-checked); exploration its own seeds.',
    setup_defaults={'formal_episodes': 100, 'formal_workers': 2, 'formal_eval_seed': 1, 'exploration_start_seed': 100,
                    'demonstration_context': 'terminal_state', 'expert_demonstrations': 0},
    cli_defaults={'exploration_start_seed': 100, 'formal_episodes': 100, 'formal_workers': 2},
    fixed={'formal_eval_seed': (1, 'Formal always uses the held-out RoboTwin layouts.'),
           'expert_content': ('full', 'RoboTwin expert episodes are complete recordings.')},
)
'''
