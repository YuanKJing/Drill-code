"""Patch for services/benchmarks.py: the 'libero' registry entry (applied to a case's RAX copy by install.py)."""
ANCHOR = "ALL_ROBOT_TOOLS = frozenset().union(*(b.robot_tools for b in BENCHMARKS.values()))"
ENTRY = '''LIBERO_TOOLS = frozenset({
    'libero_status', 'libero_observe', 'libero_step', 'libero_hold', 'libero_pixel_to_position',
    'libero_rotation_math', 'libero_rest',
})
BENCHMARKS['libero'] = Benchmark(
    name='libero', label='LIBERO', adapter='services.libero.benchmark',
    robot_tools=LIBERO_TOOLS, geometry_tools=frozenset({'libero_pixel_to_position'}),
    unscoped_tools=frozenset({'libero_rotation_math'}),
    mutating=frozenset({'libero_step', 'libero_hold', 'libero_rest'}),
    previewable=frozenset(), status_tool='libero_status', observe_tool='libero_observe',
    tool_prefixes=('libero_',), episode_tool_prefixes=('libero_',),
    simulator_modules=('services.libero.server',), startup_seconds=300,
    robot={'benchmark': 'LIBERO', 'status': 'libero_status', 'observe': 'libero_observe',
           'step': 'libero_step', 'plan': '', 'pixel': 'libero_pixel_to_position', 'hz': 1,
           'overview_camera': 'agentview', 'overview': 'fixed, in front of the robot, looking down at the table',
           'cameras': ('agentview',), 'arms': 'single', 'wrist_images': 'none',
           'tracking_skill': 'robot-interface'},
    graded_score=False, method_skills=True, episode_reviews=False,
    planner_files=('services/libero/session.py', 'services/simulator/protocol.py'),
    vocabulary=r'libero_|\\bLIBERO\\b',
    task_nouns=r'\\b(bowl|drawer|cabinet|mug|microwave|stove|moka|pot|soup|sauce|basket)\\b',
    task_tag='LIBERO', score_label='Formal success rate (held-out layouts)',
    layout_note="LIBERO: formal plays LIBERO's 50 official initial states; exploration its own sampled seeds.",
    setup_defaults={'formal_episodes': 50, 'formal_workers': 2, 'formal_eval_seed': 1, 'exploration_start_seed': 100,
                    'demonstration_context': 'terminal_state', 'expert_demonstrations': 0},
    cli_defaults={'exploration_start_seed': 100, 'formal_episodes': 50, 'formal_workers': 2},
    fixed={'formal_eval_seed': (1, 'Formal always uses the held-out LIBERO layouts.'),
           'expert_content': ('full', 'LIBERO demonstrations are complete recordings.')},
)
'''
