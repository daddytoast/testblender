import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"assembly.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d6
sleeve, tube, adapter, button, lug = (ids[k] for k in ("sleeve","tube","adapter","button","lug"))
original = objects()
expect("IDs on reopen", sorted(ids.values()), sorted(original))
expect("draft", [adapter,tube,5,11,-17,0], addon.joints(p)[1])
pair = [adapter,tube,5,-3,30,0]
expect("applied", pair, state()["joints"][1])
center(button, (50,26,107.9422863))
bounds()
action("RESTORE")
expect("restore joint", pair, addon.joints(p)[1])
expect("no pending", False, addon.pending(p, state(), addon.scale_mm(scene)))
action("UPDATE")
action("ABOVE")
expect("retained", pair, addon.joints(p)[-1])
expect("new pair", [0]*4, addon.joints(p)[0][2:])
action("UPDATE")
action("DOWN")
expect("reorder retains pair", pair, addon.joints(p)[-1])
action("UPDATE")
action("DROP")
action("UPDATE")
expect("surviving objects", True, objects() == original)
action("SELECT", index=1)
action("BELOW")
panel_commands(True, True)
expect("no inherited settings", True, all(j[2:] == [0]*4 for j in addon.joints(p)))
action("RESTORE")
expect("recovered pair", pair, addon.joints(p)[1])
action("SELECT", index=1)
action("DOWN")
panel_commands(False, True)
expect("reversed pair zero", [tube, adapter,0,0,0,0], addon.joints(p)[1])
action("RESTORE")
obj = objects()[button]
location = obj.location.copy()
obj.location.x += 1
action("UPDATE", reject=True)
obj.location = location
link = next(link for link in p.links if link.uid == tube)
foreign = scene.objects["D52-test"]
link.obj = foreign
action("UPDATE", reject=True)
link.obj = original[tube]
p.rows[0].sides[0].center = 99
action("UPDATE", reject=True)
action("RESTORE")
action("UPDATE")
base = objects()[adapter].matrix_world.copy()
action("SELECT", index=2)
action("DROP")
panel_commands(False, True)
action("UPDATE")
expect("remaining IDs", sorted([sleeve,tube,button,lug]), sorted(objects()))
near("new base inherits pose", [x for r in base for x in r],
     [x for r in objects()[tube].matrix_world for x in r])
center(sleeve, (0,0,120))
center(button, (0,29,90))
bounds()
expect("previous version untouched", ["previous",1,2,3], [foreign["nakladka_d52_uid"],*foreign.location])
expect("undo flag", True, 'UNDO' in addon.NAKD6_OT_assembly.bl_options)
save("b.json", ids)
