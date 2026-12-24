def maker(sim, after, variation):
    """bimanual_microwave_serve (sub-goals: 1 door open, 2 food inside, 3 door closed with the food inside, 4 START
    pressed, 5 door open again, 6 food out of the microwave, 7 food on the serving mark and released, 8 door closed
    again): what an operator at the table would set by hand after the first ``after`` of them, 1..7:
    - the door: open at 57 to 72 degrees after 1, 2, 5, 6 and 7 (the threshold is 45; as for cook-and-pack), closed
      after 3 and 4;
    - the food: after 2 to 5 lying inside the microwave, around the place learners' programs and the references left
      it (cook-and-pack's range: x -0.16 .. -0.04, y 0.14 .. 0.23, 6 cm above its height on the table so that it
      drops onto the plate, yaw turned by up to 30 degrees); after 6 lying on the table where the reset of the layout
      had it, moved by up to 2 cm and turned by up to 20 degrees (out of the microwave, not on the mark: the place the
      demonstrations pick it up from); after 7 lying on the marked serving area, within 2 cm of its middle, turned by
      up to 30 degrees;
    - the stage record says ``after`` (START pressed, sub-goal 4, leaves no other trace in the scene)."""
    from .realmode import _scene
    raw = sim.raw
    scene = _scene(sim)  # the layout as the reset left it
    dog = [float(v) for v in scene["hot_dog"]]
    rng = _rng("bimanual_microwave_serve", [round(v, 4) for v in dog[:3]], int(after), int(variation))
    out = {"serve_progress": [float(after)]}
    out["door_angle"] = [-float(rng.uniform(1.0, 1.25))] if after in (1, 2, 5, 6, 7) else [0.0]
    if 2 <= after <= 5:
        out["hot_dog"] = [float(rng.uniform(-0.16, -0.04)), float(rng.uniform(0.14, 0.23)), dog[2] + 0.06,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 6, np.pi / 6)))]
    elif after == 6:
        out["hot_dog"] = [dog[0] + float(rng.uniform(-0.02, 0.02)), dog[1] + float(rng.uniform(-0.02, 0.02)), dog[2] + 0.002,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 9, np.pi / 9)))]
    elif after == 7:
        mark = raw._data.site_xpos[raw._mark_site_id]
        out["hot_dog"] = [float(mark[0]) + float(rng.uniform(-0.02, 0.02)), float(mark[1]) + float(rng.uniform(-0.02, 0.02)), dog[2] + 0.002,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 6, np.pi / 6)))]
    return out
