import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"assembly.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d52
button, lug, boss = ids["button"], ids["lug"], ids["boss"]
sleeve, tube, adapter = ids["sleeve"], ids["tube"], ids["adapter"]
original = objects()
expect("IDs on reopen", True, set(original) == {sleeve,tube,adapter,button,lug,boss,*ids["screws"]})
expect("draft vs applied", [270, 90], [p.rows[0].sides[1].angle, state()["sides"][1]["angle"]])
outer(button, (0,1,0), (0,29,120))
action("RESTORE")
expect("restore", 90, p.rows[0].sides[1].angle)
expect("restored clean", False, addon.pending(p, state(), addon.scale_mm(scene)))
p.rows[0].sides[1].angle = 270
action("UPDATE")
outer(button, (0,-1,0), (0,-29,120))
expect("unchanged object bindings", True, objects() == original)
link = next(link for link in p.links if link.uid == button)
p.rows[0].sides[0].width = 16
link.obj = original[lug]
action("UPDATE", reject=True)
action("REMOVE", reject=True)
link.obj = original[button]
action("RESTORE")
for key, value in (("center", 41), ("reach", 0), ("width", -1)):
    setattr(p.rows[0].sides[0], key, value)
    action("UPDATE", reject=True)
    action("RESTORE")
obj = original[lug]
obj.location.y += 1
action("UPDATE", reject=True)
obj.location.y -= 1
obj.scale.x = 2
action("UPDATE", reject=True)
obj.scale.x = 1
shared = bpy.data.objects.new("Shared", obj.data)
scene.collection.objects.link(shared)
action("UPDATE", reject=True)
bpy.data.objects.remove(shared, do_unlink=True)
duplicate = obj.copy()
duplicate.data = obj.data.copy()
scene.collection.objects.link(duplicate)
action("UPDATE", reject=True)
bpy.data.objects.remove(duplicate, do_unlink=True)

leader = original[adapter]
leader.location = (30, -20, 10)
leader.rotation_euler.y = .8
bpy.context.view_layer.update()
base = leader.matrix_world.copy()
action("DOWN")
for _ in range(2):
    action("UPDATE")
    expect("base stable", True, original[adapter].matrix_world == base)
    outer(button, (0,-1,0), (0,-29,40))
    box(lug, [22,-6,63], [27,6,73])
    box(boss, [17,-3,6], [21,3,10])
expect("reordered bounds", [0, 150], state()["bounds"])
expect("local overhang retained", True, state()["sidePlan"][lug]["overhang"])
action("SELECT", index=2)
action("DROP")
expect("component deletion pending", True, boss in objects() and adapter in objects())
action("UPDATE")
expect("inherited base", True, original[sleeve].matrix_world == base)
expect("component and side removed", True, set(objects()) == set(original)-{adapter,boss})
outer(button, (0,-1,0), (0,-29,10))
action("DROP")
action("UPDATE")
expect("tube only", [tube], list(objects()))
foreign = scene.objects["Foreign"]
before = [tuple(v.co) for v in foreign.data.vertices]
others = sorted(o.name for o in scene.objects if addon.TAG not in o)
action("REMOVE")
expect("foreign objects", others, sorted(scene.objects.keys()))
expect("D5 tag", "D5-test", foreign["nakladka_d5_uid"])
expect("foreign mesh", before, [tuple(v.co) for v in foreign.data.vertices])
save("b.json", ids)
