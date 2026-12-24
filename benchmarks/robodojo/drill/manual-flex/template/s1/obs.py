"""Fixed observation helpers for RoboDojo (numpy/OpenCV): decode a `robodojo_observe` reply, robot state, RGB-D to
world points.

Reply layout: content[0] is text JSON with `attachments` [{camera, kind: rgb|depth, content_index}] (cameras
cam_high, cam_left_wrist, cam_right_wrist), `states` (14: 6 joints + gripper per arm, left then right),
`eef_positions` / `eef_quaternions_wxyz` (per arm, environment-origin metres, wxyz), `camera_parameters[camera]`
(`intrinsic_matrix`, `camera_to_world_usd`: 4x4, USD camera: +Y up, -Z forward), `depth[camera].meters_per_unit`,
`episode_limits`, `episode_ended`; images are base64 PNGs in the following content blocks.
`decode` adds `state`: [left wrist xyz, left quaternion wxyz, right wrist xyz, right quaternion wxyz, left gripper,
right gripper] (grippers 0 closed .. 1 open) and `arrays[(camera, 'rgb'|'depth')]`.
"""
import base64
import json
from pathlib import Path


def _attach(d, load):
    import cv2
    images = {}
    for a in d.get('attachments', []):
        image = load(a['content_index'])
        if image is not None:
            images[(a['camera'], a['kind'])] = image if a['kind'] == 'depth' else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    d['arrays'] = images
    p, q, s = d.get('eef_positions') or [[0] * 3] * 2, d.get('eef_quaternions_wxyz') or [[1, 0, 0, 0]] * 2, d.get('states') or [0] * 14
    d['state'] = list(p[0]) + list(q[0]) + list(p[1]) + list(q[1]) + [float(s[6]), float(s[13])]
    return d


def decode(reply):
    import cv2
    import numpy as np
    d = json.loads(next(b['text'] for b in reply['content'] if b.get('type') == 'text'))
    if d.get('episode_ended'):
        raise RuntimeError('episode ended')

    def load(i):
        block = reply['content'][i]
        if 'data' not in block:
            return None
        return cv2.imdecode(np.frombuffer(base64.b64decode(block['data']), np.uint8), cv2.IMREAD_UNCHANGED)
    return _attach(d, load)


def archived(response_json):
    """An observation saved by RAX (calls/NNNNNN/response.json with image_NN.png beside it), for offline replay."""
    import cv2
    path = Path(response_json)
    d = json.loads(json.loads(path.read_text())['content'][0]['text'])
    return _attach(d, lambda i: cv2.imread(str(path.parent / f'image_{i:02d}.png'), cv2.IMREAD_UNCHANGED))


def wrist(obs, arm):
    """(xyz, quaternion wxyz, gripper) of `arm` ('left' or 'right')."""
    s = obs['state']
    k = 0 if arm == 'left' else 7
    return list(s[k:k + 3]), list(s[k + 3:k + 7]), float(s[14 if arm == 'left' else 15])


def world_points(obs, camera):
    """H x W x 3 world coordinates of the camera's depth image (USD camera: +Y up, -Z forward)."""
    import numpy as np
    depth = obs['arrays'][(camera, 'depth')].astype(float) * obs['depth'][camera]['meters_per_unit']
    cam = obs['camera_parameters'][camera]
    K, T = np.array(cam['intrinsic_matrix']), np.array(cam['camera_to_world_usd'])
    v, u = np.indices(depth.shape)
    local = np.stack(((u - K[0, 2]) * depth / K[0, 0], -(v - K[1, 2]) * depth / K[1, 1], -depth), axis=-1)
    return local @ T[:3, :3].T + T[:3, 3]


def hsv_mask(rgb, lo, hi):
    """HSV range mask (OpenCV ranges); lo[0] > hi[0] wraps around red."""
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    if lo[0] > hi[0]:
        a = cv2.inRange(hsv, np.array(lo, np.uint8), np.array((179, hi[1], hi[2]), np.uint8))
        b = cv2.inRange(hsv, np.array((0, lo[1], lo[2]), np.uint8), np.array(hi, np.uint8))
        return (a | b) > 0
    return cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8)) > 0


def masked_points(obs, camera, mask, max_range=4.0, min_pixels=15):
    """World points of a mask, keeping the largest connected component; None if too small."""
    import cv2
    import numpy as np
    pts = world_points(obs, camera)
    mask = mask & np.isfinite(pts).all(2) & (obs['arrays'][(camera, 'depth')] > 0) & (np.linalg.norm(pts, axis=2) < max_range)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype('uint8'))
    if n <= 1:
        return None
    j = 1 + int(np.argmax(stats[1:, 4]))
    if stats[j, 4] < min_pixels:
        return None
    return pts[labels == j]
