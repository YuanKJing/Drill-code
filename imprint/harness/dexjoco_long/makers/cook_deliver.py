def maker(sim, after, variation):
    """bimanual_cook_deliver (sub-goals: 1 door open, 2 hot dog inside, 3 door closed with the hot dog inside, 4 START
    pressed, 5 door open again, 6 hot dog out of the microwave, 7 hot dog in the basket and released, 8 basket
    lifted): what an operator at the table would set by hand after the first ``after`` of them, 1..7:
    - the door: open at 57 to 72 degrees after 1, 2, 5, 6 and 7 (the threshold is 45; cook-and-pack's range), closed
      after 3 and 4;
    - the hot dog: after 2 to 5 lying inside the microwave (cook-and-pack's range: x -0.16 .. -0.04, y 0.14 .. 0.23,
      6 cm above its height on the table so that it drops onto the plate, yaw turned by up to 30 degrees); after 6
      lying on the table where the reset of the layout had it, moved by up to 2 cm and turned by up to 20 degrees (out
      of the microwave, not in the basket: the place the demonstrations pick it up from); after 7 lying on the bottom
      of the basket, within 2 cm of the middle, along the basket's long side turned by up to 30 degrees;
    - the stage record says ``after`` (START pressed, sub-goal 4, leaves no other trace in the scene).
    The basket is never moved (its height at reset is the reference of sub-goal 8) and its handle lies on the rim."""
    from .realmode import _scene
    raw = sim.raw
    scene = _scene(sim)  # the layout as the reset left it
    dog = [float(v) for v in scene["hot_dog"]]
    rng = _rng("bimanual_cook_deliver", [round(float(v), 4) for v in (*dog[:3], *scene["basket"][:2])], int(after), int(variation))
    out = {"deliver_progress": [float(after)], "handle_angle": [0.0]}
    out["door_angle"] = [-float(rng.uniform(1.0, 1.25))] if after in (1, 2, 5, 6, 7) else [0.0]
    if 2 <= after <= 5:
        out["hot_dog"] = [float(rng.uniform(-0.16, -0.04)), float(rng.uniform(0.14, 0.23)), dog[2] + 0.06,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 6, np.pi / 6)))]
    elif after == 6:
        out["hot_dog"] = [dog[0] + float(rng.uniform(-0.02, 0.02)), dog[1] + float(rng.uniform(-0.02, 0.02)), dog[2] + 0.002,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 9, np.pi / 9)))]
    elif after == 7:
        corners = np.asarray(raw._data.site_xpos[raw._basket_ref_site_ids], float)   # the basket's eight reference sites
        middle = corners[:, :2].mean(axis=0)
        long_side = corners[4, :2] - corners[0, :2]                                  # sites 0 and 4: the two ends of one bottom edge
        along = float(np.arctan2(long_side[1], long_side[0]))
        half = 0.5 * float(raw._model.geom_size[raw._model.body_geomadr[raw._hot_dog_body_id] + 1][2])   # the hot dog's collision box
        yaw = along + float(rng.uniform(-np.pi / 6, np.pi / 6))
        out["hot_dog"] = [float(middle[0]) + float(rng.uniform(-0.02, 0.02)), float(middle[1]) + float(rng.uniform(-0.02, 0.02)),
                          float(corners[:, 2].min()) + 0.006 + 2 * half + 0.004,
                          float(np.cos(yaw / 2)), 0.0, 0.0, float(np.sin(yaw / 2))]
    return out
