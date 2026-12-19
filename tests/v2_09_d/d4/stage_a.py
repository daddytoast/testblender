import json
from pathlib import Path

scene = bpy.context.scene
p = scene.nakladka_d4
foreign = bpy.context.active_object
foreign["nakladka_d3_uid"] = "D3-test"
foreign.name = "Foreign"
scene.unit_settings.system = 'METRIC'
expect("example", [["sleeve", 44, 40], ["tube", 30, 80], ["adapter", 42, 30]],
       [row[1:] for row in addon.draft(p)])
action("SELECT", index=1)
sleeve, tube, adapter = [r.uid for r in p.rows]
for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    action("CREATE")
    action("CREATE", reject=True)
    objs = measure([0, 30, 110, 150], [42, 30, 44], [sleeve, tube, adapter])
    expect("three colors", 3, len({tuple(o.active_material.diffuse_color) for o in objs.values()}))
    expect("units", scale, round(scene.unit_settings.scale_length, 6))
    if scale == 1:
        action("REMOVE")

p.rows[0].diameter = 70
action("UPDATE")
measure([0, 30, 110, 150], [42, 30, 70], [sleeve, tube, adapter])
p.rows[1].visible = 130
p.rows[2].diameter = 60
action("UPDATE")
measure([0, 30, 160, 200], [60, 30, 70], [sleeve, tube, adapter])
action("DROP")
measure([0, 30, 160, 200], [60, 30, 70], [sleeve, tube, adapter])
action("UPDATE")
measure([0, 30, 70], [60, 70], [sleeve, adapter])
p.new_kind = "adapter"
action("ABOVE")
second = p.rows[1].uid
expect("new ID", True, second not in (sleeve, tube, adapter))
p.rows[1].visible = 20
action("UPDATE")
parts = measure([0, 30, 50, 90], [60, 42, 70], [sleeve, second, adapter])
action("DOWN")
expect("reorder pending", True, addon.pending(p, json.loads(p.applied), addon.scale_mm(scene)))
action("UPDATE")
swapped = measure([0, 20, 50, 90], [42, 60, 70], [sleeve, adapter, second])
expect("same objects after reorder", True, swapped == parts)
action("UP")
action("RESTORE")
expect("restored order", [sleeve, adapter, second], [r.uid for r in p.rows])
leader = parts[second]
leader.location = (30, -20, 10)
leader.rotation_euler.y = .8
bpy.context.view_layer.update()
base = leader.matrix_world.copy()
action("SELECT", index=2)
action("DROP")
action("UPDATE")
measure([0, 30, 70], [60, 70], [sleeve, adapter])
expect("new bottom preserves base", True, base == parts[adapter].matrix_world)
action("DROP")
action("UPDATE")
measure([0, 40], [70], [sleeve])
expect("one sleeve preserves base", True, base == parts[sleeve].matrix_world)
action("DROP")
action("UPDATE", reject=True)
action("RESTORE")
p.new_kind = "adapter"
action("BELOW")
action("BELOW")
p.rows[1].visible = 20
ids = [r.uid for r in p.rows]
expect("fresh IDs", True, not set(ids[1:]).intersection((adapter, tube, second)))
for _ in range(2):
    action("UPDATE")
    objects = measure([0, 30, 50, 90], [42, 42, 70], ids)
    expect("no drift", True, base == objects[ids[-1]].matrix_world)
for key, value in (("visible", 0), ("diameter", -1), ("visible", float("nan")), ("diameter", float("inf"))):
    initial = getattr(p.rows[1], key)
    setattr(p.rows[1], key, value)
    action("UPDATE", reject=True)
    setattr(p.rows[1], key, initial)
obj = objects[sleeve]
obj.name = "Top"
old = obj.location.copy()
obj.location.x += 1
action("UPDATE", reject=True)
obj.location = old
obj.scale.z = 2
action("UPDATE", reject=True)
obj.scale.z = 1
p.links[0].obj = None
action("UPDATE", reject=True)
p.links[0].obj = obj
shared = bpy.data.objects.new("Shared", obj.data)
scene.collection.objects.link(shared)
action("UPDATE", reject=True)
action("REMOVE", reject=True)
bpy.data.objects.remove(shared, do_unlink=True)
duplicate = obj.copy()
duplicate.data = obj.data.copy()
scene.collection.objects.link(duplicate)
action("UPDATE", reject=True)
action("REMOVE", reject=True)
bpy.data.objects.remove(duplicate, do_unlink=True)
action("UPDATE")
measure([0, 30, 50, 90], [42, 42, 70], ids)
p.rows[1].visible = 25
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", ids)
