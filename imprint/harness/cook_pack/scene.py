"""Scene of bimanual_cook_pack: the official microwave scene text with the official basket and boxed-food includes
added (two include lines), written into a folder of symbolic links to every entry of the official ``xmls`` folder so
that every include and asset path resolves as it does officially. Nothing official is edited or copied."""
from pathlib import Path

OFFICIAL_XMLS = Path(__import__('os').environ.get('LONG_DEXJOCO_SRC') or __import__('os').environ.get('DRILL_DEXJOCO_SRC') or (Path.home() / 'rax/DexJoCo')) / 'dexjoco/dexjoco/sim/envs/xmls'   # the checkout the runtime python imports
SCENE = 'arena_arm_hand_microwave_cook.xml'
NAME = 'arena_arm_hand_cook_pack.xml'
ANCHOR = '<include file="robocasa_microwave.xml" />'
BOX = 'boxed_food_0.xml'
BOX_COPY = 'boxed_food_0_cook_pack.xml'
# The hot dog's and the boxed food's files use the same mesh, texture and material names; the boxed food's are renamed
# in a generated copy of its (20-line) file. Geometry, masses and paths are the official text.
RENAMES = (('model_normalized_0_vis', 'boxed_food_0_mesh_vis'), ('"image0"', '"boxed_food_0_image0"'), ('"auto"', '"boxed_food_0_auto"'))
ADDED = '<include file="bucket.xml" />\n  <include file="%s" />' % BOX_COPY


TABLE_ANCHOR = '<site name="table_top" pos="0 0 0.92" size="0.002 0.002 0.002" rgba="0 0 0 0"/>'
CAMERA_ANCHOR = '<camera name="back" pos="-1.3 0.0 2.2" quat="0.6532815 0.2705981 -0.2705981 -0.6532815" fovy="45" />'
# The learner's ego camera. The official one (pos -1.3 0 2.2, 45 degrees down, fovy 45) does not see the side table, so
# THIS task's scene moves it: same name ("back", so the environment, RAX, the practice observer and the video tools use
# it unchanged), further back, higher and a little to the right, wider (fovy 62), looking at the middle of both tops. Microwave front with
# door and buttons, hot dog, boxed food, basket and both hands at reset are in the image (README, "camera").
EGO_CAMERA = '<camera name="back" pos="-1.65 -0.15 2.75" xyaxes="-0.1088 -0.9941 0 0.7810 -0.0855 0.6187" fovy="62" />'


def side_table():
    """Two geoms of the table body (so they rise with the table): the added top's collision box, with the official
    table top's height, thickness and friction, and its visual."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('cook_pack_task', Path(__file__).with_name('task.py'))
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    pos, half = ' '.join(map(str, cfg.SIDE_TABLE_POS)), ' '.join(map(str, cfg.SIDE_TABLE_HALF))
    return ('<geom name="side_table_collision" type="box" size="%s" pos="%s" friction="1 0.005 0.0001" group="3"/>\n      '
            '<geom name="side_table_visual" type="box" size="%s" pos="%s" contype="0" conaffinity="0" group="1" '
            'rgba="0.62 0.48 0.33 1"/>' % (half, pos, half, pos))


def build(dest, xmls=OFFICIAL_XMLS):
    dest = Path(dest)
    text = (Path(xmls) / SCENE).read_text()
    assert text.count(ANCHOR) == 1, 'official scene no longer has the include line this builder expects'
    dest.mkdir(parents=True, exist_ok=True)          # nothing is ever deleted here
    for entry in sorted(Path(xmls).iterdir()):
        if not (dest / entry.name).is_symlink():
            (dest / entry.name).symlink_to(entry.resolve())
    box = (Path(xmls) / BOX).read_text()
    for old, new in RENAMES:
        assert old in box, old
        box = box.replace(old, new)
    (dest / BOX_COPY).write_text(box)
    assert text.count(TABLE_ANCHOR) == 1, 'official scene no longer has the table_top site this builder expects'
    assert '<body name="table" pos="-0.15 0 0">' in text
    text = text.replace(TABLE_ANCHOR, TABLE_ANCHOR + '\n      ' + side_table())
    assert text.count(CAMERA_ANCHOR) == 1
    text = text.replace(CAMERA_ANCHOR, EGO_CAMERA)
    (dest / NAME).write_text(text.replace(ANCHOR, ANCHOR + '\n  ' + ADDED))
    return dest / NAME


if __name__ == '__main__':
    import sys
    print(build(sys.argv[1]))
