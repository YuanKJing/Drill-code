"""Opt-in operator recording; never changes robot calls or exposes files to the learner."""
import hashlib
import json
from pathlib import Path
import time

import numpy as np


def write_json(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, default=str) + '\n')
    tmp.replace(path)


class Recorder:
    def __init__(self, session, folder, metadata):
        import imageio.v2 as imageio
        self.session, self.folder = session, Path(folder)
        self.folder.mkdir(parents=True, exist_ok=False)
        self.meta = dict(metadata, status='running', started_at=time.time(), fps=10, frame_stride=5,
                         cameras=list(session.cameras), steps0=int(session.step_id))
        self.writer = imageio.get_writer(str(self.folder / 'video.mp4'), fps=10, codec='libx264',
                                        pixelformat='yuv420p', macro_block_size=16,
                                        output_params=['-movflags', '+faststart'])
        self.events = (self.folder / 'events.jsonl').open('a', buffering=1)
        self.frames = (self.folder / 'frames.jsonl').open('a', buffering=1)
        self.count, self.last, self.closed = 0, None, False
        write_json(self.folder / 'metadata.json', self.meta)
        self.emit({'event': 'operator_restore', 'note': 'New rollout: scene initialized/restored, not continuous with preceding rollout'})
        self.capture(force=True)

    def emit(self, event):
        row = dict(event, sim_step=int(self.session.step_id), wall_time=time.time())
        self.events.write(json.dumps(row, default=lambda x: x.tolist() if hasattr(x, 'tolist') else str(x)) + '\n')

    def capture(self, force=False):
        step = int(self.session.step_id)
        if step == self.last or (not force and (step-self.meta['steps0']) % 5):
            return
        from PIL import Image
        raw = self.session.env.get_raw_images()
        pictures = []
        for cam in self.session.cameras:
            im = Image.fromarray(np.asarray(raw[cam])[..., :3].astype(np.uint8))
            im = im.resize((384, 288))
            pictures.append(np.asarray(im))
        frame = np.concatenate(pictures, axis=1)
        self.writer.append_data(frame)
        self.frames.write(json.dumps({'frame':self.count, 'video_time':self.count/10,
                                     'sim_step':step,'wall_time':time.time()})+'\n')
        # Replace atomically so the operator never reads a partial JPEG.
        tmp = self.folder / 'live.tmp.jpg'
        Image.fromarray(frame).save(tmp, quality=82)
        tmp.replace(self.folder / 'live.jpg')
        self.count += 1
        self.last = step

    def finish(self, outcome, events):
        try:
            self.capture(force=True)
            self.emit({'event':'rollout_end', **outcome})
        finally:
            self.writer.close()
            self.closed = True
            self.events.close()
            self.frames.close()
        self.meta.update(status='complete', ended_at=time.time(), frames=self.count, **outcome)
        write_json(self.folder / 'metadata.json', self.meta)


def snapshot_program(root, dest):
    root, dest = Path(root), Path(dest)
    files = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink() or not p.is_file() or p.suffix not in ('.py', '.json', '.md'):
            continue
        if p.stat().st_size > 2_000_000:
            continue
        files[p.relative_to(root).as_posix()] = p.read_bytes()
    digest = hashlib.sha256(b''.join(n.encode()+b'\0'+b for n,b in files.items())).hexdigest()
    target = dest / digest
    if not target.exists():
        for name, data in files.items():
            path=target/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data)
    return digest
