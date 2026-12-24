def maker(sim, after, variation):
    """The cube tower tasks (bimanual_block_stack6, bimanual_block_stack9): the first ``after`` cubes of the task's
    order stand on each other in the marked target area, as a careful operator would stack them by hand: the tower's
    axis within 4 mm of the target centre, each cube within 2 mm of that axis (the task's tolerance is 12 mm to the
    target and 12 mm between neighbours), level, turned about the vertical by any angle up to 45 degrees (a cube
    looks the same every quarter turn), each set down 0.5 mm above the one below. The other cubes stay where the
    reset of the layout put them. World poses, as ``realmode._place`` takes them for this task."""
    from .realmode import _scene
    raw = sim.raw
    scene = _scene(sim)
    names = list(raw._block_names)
    side = 2.0 * float(raw._model.geom(names[0] + "_geom").size[2])
    rng = _rng(sim.task, [round(float(v), 4) for n in names for v in scene[n][:2]], int(after), int(variation))
    axis = np.asarray(raw.target[:2], float) + rng.uniform(-0.004, 0.004, 2)
    out = {}
    for i, name in enumerate(names[:after]):
        off = rng.uniform(-0.002, 0.002, 2)
        yaw = float(rng.uniform(-np.pi / 4, np.pi / 4))
        out[name] = [float(axis[0] + off[0]), float(axis[1] + off[1]), float(raw.target[2]) + side * (i + 0.5) + 0.0005 * (i + 1),
                     float(np.cos(yaw / 2)), 0.0, 0.0, float(np.sin(yaw / 2))]
    return out
