import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"tube.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d2
expect("saved fields", [30, 150, 44, 40, 30, 25], [getattr(p, k) for k in addon.FIELDS])
expect("saved ids", ids, [o[addon.TAG] for o in (p.tube, p.sleeve)])
measure(150, 25)
p.length = 100
p.depth = 20
action("UPDATE")
measure(100, 20)
foreign = scene.objects["Foreign"]
before = [tuple(v.co) for v in foreign.data.vertices]
others = sorted(o.name for o in scene.objects if addon.TAG not in o)
action("REMOVE_TUBE", reject=True)
action("REMOVE_SLEEVE")
expect("only tube", True, p.sleeve is None and p.tube[addon.TAG] == ids[0])
action("REMOVE_TUBE")
expect("empty", True, not p.applied and p.tube is None)
expect("foreign objects", others, sorted(scene.objects.keys()))
expect("D1 tag", "D1-test", foreign["nakladka_d1_uid"])
expect("foreign mesh", before, [tuple(v.co) for v in foreign.data.vertices])
save("b.json", ids)
