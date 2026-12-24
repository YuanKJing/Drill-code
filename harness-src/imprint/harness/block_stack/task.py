"""Task-only configuration; no reference actions or grasp parameters."""
TASK = 'bimanual_block_stack6'
N = 6
SIDE = 0.06
MASS = 0.08
FRICTION = (1.2, 0.005, 0.0001)
STEP_CAP = 11000  # 7980-step physical reference + 37.84% headroom
COLORS = [('red',(0.85,0.08,0.06,1)),('orange',(1,0.35,0.02,1)),('yellow',(0.95,0.8,0.04,1)),('green',(0.08,0.65,0.16,1)),('blue',(0.05,0.25,0.9,1)),('purple',(0.55,0.08,0.75,1))]
# All placements within both-arm workspace. Independent +/-15mm draws, +/-8 degrees.
START_XY = [(-0.30,-0.32),(-0.12,-0.32),(0.06,-0.32),(-0.30,-0.52),(-0.12,-0.52),(0.06,-0.52)]
TARGET_XY = (-0.18,0.0)
XY_JITTER = 0.015
YAW_DEG = 8.0
XY_TOL = 0.012
HEIGHT_TOL = 0.008
LINEAR_TOL = 0.01
ANGULAR_TOL = 0.2
PROMPT = 'Stack all six colored cubes in the marked target area into one stable tower, bottom to top: red, orange, yellow, green, blue, purple. Release each placed cube. At completion both hands must be clear of every cube and the entire tower must be still.'
