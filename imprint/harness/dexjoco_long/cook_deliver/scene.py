"""Scene of bimanual_cook_deliver: cook-and-pack's scene (../../cook_pack/scene.py: the official microwave scene text,
the side table, the moved head camera, the official basket include) WITHOUT the boxed food. Written into a folder of
symbolic links to every entry of the official ``xmls`` folder, so every include and asset path resolves as it does
officially. Nothing official is edited or copied; cook-and-pack's builder is read, not changed."""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent.parent / 'cook_pack'
NAME = 'arena_arm_hand_cook_deliver.xml'


def _pack_scene():
    spec = importlib.util.spec_from_file_location('cook_pack_scene_for_deliver', PACK / 'scene.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(dest, xmls=None):
    pack = _pack_scene()
    xmls = Path(xmls or pack.OFFICIAL_XMLS)
    dest = Path(dest)
    text = (xmls / pack.SCENE).read_text()
    for anchor in (pack.ANCHOR, pack.TABLE_ANCHOR, pack.CAMERA_ANCHOR):
        assert text.count(anchor) == 1, 'official scene no longer has a line this builder expects: ' + anchor[:40]
    dest.mkdir(parents=True, exist_ok=True)          # nothing is ever deleted here
    for entry in sorted(xmls.iterdir()):
        if not (dest / entry.name).is_symlink():
            (dest / entry.name).symlink_to(entry.resolve())
    text = text.replace(pack.TABLE_ANCHOR, pack.TABLE_ANCHOR + '\n      ' + pack.side_table())   # cook-and-pack's side table
    text = text.replace(pack.CAMERA_ANCHOR, pack.EGO_CAMERA)                                    # and its head camera
    (dest / NAME).write_text(text.replace(pack.ANCHOR, pack.ANCHOR + '\n  <include file="bucket.xml" />'))
    return dest / NAME


if __name__ == '__main__':
    import sys
    print(build(sys.argv[1]))
