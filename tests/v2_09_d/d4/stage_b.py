import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"assembly.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d4
expect("draft IDs", ids, [row.uid for row in p.rows])
expect("draft fields", [["sleeve", 70, 40], ["adapter", 42, 25], ["adapter", 42, 30]],
       [row[1:] for row in addon.draft(p)])
state = json.loads(p.applied)
expect("saved applied lengths", [40, 20, 30], [row[-1] for row in state["rows"]])
expect("pending", True, addon.pending(p, state, addon.scale_mm(scene)))
parts = measure([0, 30, 50, 90], [42, 42, 70], ids)
expect("saved translation", [30, -20, 10], [round(x, 4) for x in parts[ids[-1]].matrix_world.translation])
expect("saved rotation", .8, round(parts[ids[-1]].rotation_euler.y, 5))
action("RESTORE")
expect("restore", state["rows"], addon.draft(p))
p.rows[1].visible = 25
action("UPDATE")
expect("same objects", True, parts == measure([0, 30, 55, 95], [42, 42, 70], ids))
foreign = scene.objects["Foreign"]
before = [tuple(v.co) for v in foreign.data.vertices]
others = sorted(o.name for o in scene.objects if addon.TAG not in o)
action("REMOVE")
expect("empty", True, not p.applied and not p.links)
expect("foreign objects", others, sorted(scene.objects.keys()))
expect("D3 tag", "D3-test", foreign["nakladka_d3_uid"])
expect("foreign mesh", before, [tuple(v.co) for v in foreign.data.vertices])
for _ in range(3):
    action("DROP")
action("CREATE", reject=True)
action("BELOW")
expect("first row", 1, len(p.rows))
save("b.json", ids)
