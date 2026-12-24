"""Fixed observation helpers (numpy/OpenCV): decode an official observe reply, robot state, RGB-D to world points.

Reply layout (as decoded by working learner code in the probe runs): content[0] is text JSON with `attachments`
[{camera, kind: rgb|depth, content_index}], `state` (flange xyz + quaternion wxyz, then hand joints),
`camera_intrinsics`, `camera_poses`, `depth[camera].meters_per_unit`; images are base64 PNGs or file paths.
"""
import base64
import json
from pathlib import Path


def decode(reply):
    import cv2
    import numpy as np
    d = json.loads(next(b['text'] for b in reply['content'] if b.get('type') == 'text'))
    images = {}
    for a in d.get('attachments', []):
        block = reply['content'][a['content_index']]
        if 'data' in block:
            image = cv2.imdecode(np.frombuffer(base64.b64decode(block['data']), np.uint8), cv2.IMREAD_UNCHANGED)
        else:
            path = block.get('path') or block.get('file_path')
            image = cv2.imread(path, cv2.IMREAD_UNCHANGED) if path else None
        if image is not None:
            images[(a['camera'], a['kind'])] = image if a['kind'] == 'depth' else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    d['arrays'] = images
    return d


def archived(response_json):
    """An observation saved by RAX (calls/NNNNNN/response.json with image_NN.png beside it), for offline replay."""
    import cv2
    path = Path(response_json); reply = json.loads(path.read_text())
    d = json.loads(reply['content'][0]['text']); images = {}
    for a in d.get('attachments', []):
        image = cv2.imread(str(path.parent / f"image_{a['content_index']:02d}.png"), cv2.IMREAD_UNCHANGED)
        if image is not None:
            images[(a['camera'], a['kind'])] = image if a['kind'] == 'depth' else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    d['arrays'] = images
    return d


def flange(obs):
    """(xyz, quaternion wxyz) of the measured flange."""
    s = obs['state']
    return list(s[:3]), list(s[3:7])


def hand(obs):
    return list(obs['state'][7:])


def world_points(obs, camera):
    """H x W x 3 world coordinates of the camera's depth image (OpenGL camera: -Z forward, +Y up)."""
    import numpy as np
    depth = obs['arrays'][(camera, 'depth')].astype(float) * obs['depth'][camera]['meters_per_unit']
    K = np.array(obs['camera_intrinsics'][camera]['matrix']); pose = obs['camera_poses'][camera]
    v, u = np.indices(depth.shape)
    local = np.stack(((u - K[0, 2]) * depth / K[0, 0], -(v - K[1, 2]) * depth / K[1, 1], -depth), axis=-1)
    return local @ quat_matrix(pose['quaternion_wxyz']).T + np.array(pose['position_m'])


def quat_matrix(q):
    import numpy as np
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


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
    mask = mask & np.isfinite(pts).all(2) & (np.linalg.norm(pts, axis=2) < max_range)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype('uint8'))
    if n <= 1:
        return None
    j = 1 + int(np.argmax(stats[1:, 4]))
    if stats[j, 4] < min_pixels:
        return None
    return pts[labels == j]
