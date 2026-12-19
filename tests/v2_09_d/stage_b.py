import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
uid = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"tube.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
settings = scene.nakladka_d1
expect("reopened fields", (32, 120, uid), (settings.diameter, settings.length, settings.uid))
measure(scene, 32, 120)
obj = settings.tube
obj.location = (1, 2, 3)
obj.rotation_euler.z = .4
bpy.context.view_layer.update()
placement = obj.matrix_world.copy()
settings.diameter, settings.length = 34, 130
expect("update after reopen", True, 'FINISHED' in bpy.ops.nakd1.update())
bpy.context.view_layer.update()
expect("placement and ID", True, placement == obj.matrix_world and obj[addon.TAG] == uid)
obj.location = (0, 0, 0)
obj.rotation_euler.z = 0
measure(scene, 34, 130)
others = sorted(o.name for o in scene.objects if o != obj)
expect("remove", True, 'FINISHED' in bpy.ops.nakd1.remove())
expect("only tube removed", others, sorted(scene.objects.keys()))
expect("binding released", True, not settings.uid and settings.tube is None)
expect("disable", True, 'FINISHED' in bpy.ops.preferences.addon_disable(module="nakladka_d1"))
expect("unregistered", False, hasattr(bpy.types.Scene, "nakladka_d1"))
install(legacy[0], "nakladka_v2")
expect("re-enable", True, 'FINISHED' in bpy.ops.preferences.addon_enable(module="nakladka_d1"))
expect("both panels", True, hasattr(bpy.types, "NAKD1_PT_shin") and hasattr(bpy.types, "NAKLADKA_PT_main"))
expect("no extra objects", others, sorted(scene.objects.keys()))
save("b.json", uid)
