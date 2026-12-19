import json
from pathlib import Path

scene = bpy.context.scene
p = scene.nakladka_d3
foreign = bpy.context.active_object
foreign["nakladka_d1_uid"] = "D1-test"
foreign["nakladka_d2_uid"] = "D2-test"
foreign.name = "Foreign"
scene.unit_settings.system = 'METRIC'
expect("defaults", [42, 30, 30, 80, 44, 40], [getattr(p, key) for key in addon.FIELDS])
for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    p.adapter_visible, p.tube_visible, p.tube_diameter = 30, 80, 30
    action("CREATE")
    action("CREATE", reject=True)
    ids = {role: getattr(p, role)[addon.TAG] for role in addon.PARTS}
    expect("world origin", (0, 0, 0), tuple(p.adapter.matrix_world.translation))
    measure([0, 30, 110, 150], [42, 30, 44], ids)
    p.tube_visible = 130
    expect("pending total", 200, addon.measurements(p)[1]["sleeve"].end)
    expect("previous total", 150, json.loads(p.applied)["total"])
    action("UPDATE")
    measure([0, 30, 160, 200], [42, 30, 44], ids)
    p.adapter_visible = 35
    action("UPDATE")
    measure([0, 35, 165, 205], [42, 30, 44], ids)
    p.tube_diameter = 32
    action("UPDATE")
    measure([0, 35, 165, 205], [42, 32, 44], ids)
    p.adapter.name = "Base"
    p.adapter.location = tuple(v/(1000*scale) for v in (30, -20, 10))
    p.adapter.rotation_euler.y = .8
    bpy.context.view_layer.update()
    placement = p.adapter.matrix_world.copy()
    for _ in range(2):
        action("UPDATE")
        expect("leader unchanged", True, placement == p.adapter.matrix_world)
        measure([0, 35, 165, 205], [42, 32, 44], ids)
    expect("units", scale, round(scene.unit_settings.scale_length, 6))
    if scale == 1:
        action("REMOVE")

for key, value in (("adapter_visible", 0), ("tube_visible", -2), ("sleeve_diameter", 0),
                   ("tube_diameter", float("inf")), ("sleeve_visible", float("nan"))):
    initial = getattr(p, key)
    setattr(p, key, value)
    action("UPDATE", reject=True)
    setattr(p, key, initial)

old = p.sleeve.location.copy()
p.sleeve.location.x += 1
action("UPDATE", reject=True)
p.sleeve.location = old
p.adapter.scale.z = 2
action("UPDATE", reject=True)
p.adapter.scale.z = 1
tube = p.tube
p.tube = p.adapter
action("UPDATE", reject=True)
p.tube = tube
shared = bpy.data.objects.new("Shared", p.tube.data)
scene.collection.objects.link(shared)
action("UPDATE", reject=True)
action("REMOVE", reject=True)
bpy.data.objects.remove(shared, do_unlink=True)
duplicate = p.sleeve.copy()
duplicate.data = p.sleeve.data.copy()
scene.collection.objects.link(duplicate)
action("UPDATE", reject=True)
action("REMOVE", reject=True)
bpy.data.objects.remove(duplicate, do_unlink=True)
action("UPDATE")
measure([0, 35, 165, 205], [42, 32, 44], ids)
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", ids)
