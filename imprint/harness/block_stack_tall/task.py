"""Task-only configuration; no reference actions or grasp parameters.

Parameterized copy of ../block_stack/task.py (six cubes): N cubes of side SIDE, everything else derived or equal.
``install.py --n/--side/--cap`` rewrites exactly the three lines N, SIDE, STEP_CAP for feasibility variants.
"""
N = 9
SIDE = 0.06
STEP_CAP = 16500  # 11970-step physical reference (9 x 1330) x 1.3784, the six-layer task's headroom
TASK = 'bimanual_block_stack%d' % N + ('' if abs(SIDE - 0.06) < 1e-9 else '_s%d' % round(SIDE * 1000))
DENSITY = 0.08 / 0.06 ** 3  # the six-layer task's cube: 80 g, 6 cm
MASS = round(DENSITY * SIDE ** 3, 6)
FRICTION = (1.2, 0.005, 0.0001)
COLORS = [('red',(0.85,0.08,0.06,1)),('orange',(1,0.35,0.02,1)),('yellow',(0.95,0.8,0.04,1)),('green',(0.08,0.65,0.16,1)),('blue',(0.05,0.25,0.9,1)),('purple',(0.55,0.08,0.75,1)),
          ('pink',(1,0.45,0.75,1)),('cyan',(0.05,0.8,0.85,1)),('brown',(0.42,0.22,0.07,1)),('white',(0.95,0.95,0.95,1)),('gray',(0.45,0.45,0.45,1)),('black',(0.04,0.04,0.04,1))]
# First six: the six-layer task's two rows (columns 0.18 m apart, rows 0.20 m apart, right-hand side of the table).
# Then the same grid continued by one row outward and one row toward the target, leaving out the cells where the
# reference measured a problem: (0.06,-0.72) is beyond the right arm's reach, a cube on (-0.12,-0.12) is under the
# hand that places the first layer. Cells 10-12 exist for the installer's variants only; reaching for (0.06,-0.12)
# past a nine-cube tower knocked the tower over. Independent +/-15mm draws, +/-8 degrees.
START_XY = [(-0.30,-0.32),(-0.12,-0.32),(0.06,-0.32),(-0.30,-0.52),(-0.12,-0.52),(0.06,-0.52),
            (-0.30,-0.72),(-0.12,-0.72),(-0.30,-0.12),(-0.48,-0.12),(0.06,-0.12),(-0.48,-0.72)]
TARGET_XY = (-0.18,0.0)
XY_JITTER = 0.015
YAW_DEG = 8.0
XY_TOL = 0.012
HEIGHT_TOL = 0.008
LINEAR_TOL = 0.01
ANGULAR_TOL = 0.2
NUMBER_WORD = {7:'seven',8:'eight',9:'nine',10:'ten',11:'eleven',12:'twelve'}[N]
PROMPT = 'Stack all %s colored cubes in the marked target area into one stable tower, bottom to top: %s. Release each placed cube. At completion both hands must be clear of every cube and the entire tower must be still.' % (NUMBER_WORD, ', '.join(n for n, _ in COLORS[:N]))
