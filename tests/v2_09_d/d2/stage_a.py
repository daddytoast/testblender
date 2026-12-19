from pathlib import Path

scene = bpy.context.scene
p = scene.nakladka_d2
foreign = bpy.context.active_object
foreign["nakladka_d1_uid"] = "D1-test"
foreign.name = "Foreign"
scene.unit_settings.system = 'METRIC'
action("SLEEVE", reject=True)
for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    p.length, p.depth = 100, 20
    action("TUBE")
    action("TUBE", reject=True)
    action("SLEEVE")
    action("SLEEVE", reject=True)
    measure(100, 20)
    p.tube.name, p.sleeve.name = "First", "Second"
    ids = [obj[addon.TAG] for obj in (p.tube, p.sleeve)]
    p.length = 150
    action("UPDATE")
    measure(150, 20)
    p.depth = 25
    action("UPDATE")
    measure(150, 25)
    p.tube.location = tuple(v/(1000*scale) for v in (30, -20, 10))
    p.tube.rotation_euler.y = .8
    for _ in range(2):
        action("UPDATE")
        measure(150, 25)
    expect("preserved ids", ids, [obj[addon.TAG] for obj in (p.tube, p.sleeve)])
    expect("units", scale, round(scene.unit_settings.scale_length, 6))
    if scale == 1:
        action("REMOVE_SLEEVE")
        action("REMOVE_TUBE")

for key, value in (("depth", 41), ("depth", 0), ("length", 24), ("outer", 30),
                   ("diameter", 32), ("nominal", 31), ("height", float("nan"))):
    initial = getattr(p, key)
    setattr(p, key, value)
    action("UPDATE", reject=True)
    expect("no auto nominal", value if key == "nominal" else 30, p.nominal)
    setattr(p, key, initial)
    measure(150, 25)

old = p.sleeve.location.copy()
p.sleeve.location.x += 1
action("UPDATE", reject=True)
p.sleeve.location = old
shared = bpy.data.objects.new("Shared", p.tube.data)
scene.collection.objects.link(shared)
action("UPDATE", reject=True)
bpy.data.objects.remove(shared, do_unlink=True)
duplicate = p.sleeve.copy()
duplicate.data = p.sleeve.data.copy()
scene.collection.objects.link(duplicate)
action("UPDATE", reject=True)
bpy.data.objects.remove(duplicate, do_unlink=True)
action("UPDATE")
measure(150, 25)
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"tube.blend")))
save("a.json", ids)
