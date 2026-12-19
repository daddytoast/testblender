import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"assembly.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d3
expect("saved fields", [42, 35, 32, 130, 44, 40], [getattr(p, k) for k in addon.FIELDS])
expect("saved translation", [30, -20, 10], [round(x, 4) for x in p.adapter.matrix_world.translation])
expect("saved rotation", .8, round(p.adapter.rotation_euler.y, 5))
measure([0, 35, 165, 205], [42, 32, 44], ids)
p.tube_visible = 80
action("UPDATE")
measure([0, 35, 115, 155], [42, 32, 44], ids)
foreign = scene.objects["Foreign"]
before = [tuple(v.co) for v in foreign.data.vertices]
others = sorted(o.name for o in scene.objects if addon.TAG not in o)
action("REMOVE")
expect("empty", True, not p.applied and all(getattr(p, role) is None for role in addon.PARTS))
expect("foreign objects", others, sorted(scene.objects.keys()))
expect("D1 tag", "D1-test", foreign["nakladka_d1_uid"])
expect("D2 tag", "D2-test", foreign["nakladka_d2_uid"])
expect("foreign mesh", before, [tuple(v.co) for v in foreign.data.vertices])
save("b.json", ids)
