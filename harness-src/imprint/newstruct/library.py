"""Residual library (DESIGN.md step ⑤, level 3): per-phase parameter offsets Δθ found by the inner loop's search
on many layouts, looked up at deployment from the perceived layout, with no search at test time.

Features of a layout come from the world the program perceives: (x, y, cos yaw, sin yaw) of each named object
(``objects``; default every 7-d pose in the world). Lookup: ``nn`` (nearest solved layout), ``knn`` (mean of the k
nearest), ``median`` (one offset for every layout).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .motion import Pose


def features(world: dict, objects=None) -> np.ndarray:
    world = {k: np.asarray(v, float) for k, v in world.items() if isinstance(v, (list, tuple, np.ndarray))}
    names = objects or sorted(k for k, v in world.items() if v.shape == (7,))
    f = []
    for n in names:
        p = Pose.from_array(world[n])
        y = p.yaw()
        f += [p.pos[0], p.pos[1], 0.1 * np.cos(y), 0.1 * np.sin(y)]  # 0.1 m per unit of heading
    return np.asarray(f, float)


class Library:
    def __init__(self, entries=None, objects=None):
        self.entries = entries or []  # [{"features": [...], "delta": {phase: {param: value}}}]
        self.objects = objects

    @staticmethod
    def build(results: list, objects=None) -> "Library":
        """From ``solve_layout`` results that reached official success (their 'world0' must be present)."""
        ent = [{"features": features(r["world0"], objects).tolist(), "delta": r["delta"]}
               for r in results if r.get("official_success") and "world0" in r]
        return Library(ent, objects)

    def save(self, path):
        Path(path).write_text(json.dumps({"objects": self.objects, "entries": self.entries}))

    @staticmethod
    def load(path) -> "Library":
        d = json.loads(Path(path).read_text())
        return Library(d["entries"], d.get("objects"))

    def lookup(self, world: dict, method: str = "nn", k: int = 3) -> dict:
        """{phase: {param: delta}} for the perceived layout ``world``."""
        if not self.entries:
            return {}
        if method == "median":
            return self._combine(self.entries, np.median)
        f = features(world, self.objects)
        d = np.array([np.linalg.norm(np.asarray(e["features"]) - f) for e in self.entries])
        order = np.argsort(d)
        if method == "nn":
            return self.entries[int(order[0])]["delta"]
        return self._combine([self.entries[i] for i in order[:k]], np.mean)

    @staticmethod
    def _combine(entries, fn) -> dict:
        out = {}
        phases = {p for e in entries for p in e["delta"]}
        for p in phases:
            names = {n for e in entries for n in e["delta"].get(p, {})}
            out[p] = {}
            for n in names:
                vals = [np.asarray(e["delta"][p][n], float) for e in entries if n in e["delta"].get(p, {})]
                # layouts that needed no search for this phase contribute a zero offset
                vals += [np.zeros_like(vals[0])] * sum(1 for e in entries if n not in e["delta"].get(p, {}))
                out[p][n] = fn(np.stack(vals), axis=0).tolist()
        return out
