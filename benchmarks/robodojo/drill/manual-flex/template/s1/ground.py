"""G: perception and grounding. LOCATORS[name](obs, spec_object, theta) -> state dict or None.

A state has at least `center` [x, y, z] (environment-origin metres); add `extent`, `yaw`, `confidence` and anything
checks need. Locators read only the observation and the spec object's cues; no stored scene coordinates.
"""
import obs as O


def color_depth(obs, spec_object, theta):
    """Largest region inside the object's HSV range in its camera, lifted to world points with depth."""
    import numpy as np
    cue = spec_object['cues']; camera = cue.get('camera', 'cam_high')
    rgb = obs['arrays'].get((camera, 'rgb'))
    if rgb is None:
        return None
    pts = O.masked_points(obs, camera, O.hsv_mask(rgb, cue['hsv_lo'], cue['hsv_hi']))
    if pts is None:
        return None
    lo, hi = np.quantile(pts, 0.02, axis=0), np.quantile(pts, 0.98, axis=0)
    return {'center': np.median(pts, axis=0).round(4).tolist(), 'extent': (hi - lo).round(4).tolist(),
            'top': float(hi[2]), 'pixels': int(len(pts)), 'confidence': min(1.0, len(pts) / 400)}


LOCATORS = {'color_depth': color_depth}
