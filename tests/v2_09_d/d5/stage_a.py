import json
from pathlib import Path

scene = bpy.context.scene
p = scene.nakladka_d5
foreign = bpy.context.active_object
foreign["nakladka_d4_uid"] = "D4-test"
foreign.name = "Foreign"
scene.unit_settings.system = 'METRIC'
action("SELECT", index=2)
ids = [r.uid for r in p.rows]
plain = [[(0,42), (30,42)], [(30,30), (110,30)], [(110,44), (150,44)]]
profile = [[(0,60), (5,60), (5,50), (20,30), (30,30)], *plain[1:]]


def check_flip(item, objects):
    def mesh_state():
        mesh = objects[ids[2]].data
        return ([tuple(v.co) for v in mesh.vertices], [tuple(f.vertices) for f in mesh.polygons])

    original = mesh_state()
    applied = p.applied
    initial = [["CYL", 10, 30], ["TAPER", 15, 30, 50], ["CYL", 5, 60]]
    reversed_zones = [initial[0], ["TAPER", 15, 50, 30], initial[2]]
    action("ZONE", index=0)
    action("FLIP_ZONE", reject=True)
    action("ZONE", index=1)
    expect("before flip", initial, addon.zone_values(item))
    action("FLIP_ZONE")
    expect("only selected taper reversed", reversed_zones, addon.zone_values(item))
    expect("unchanged applied state and mesh", True, applied == p.applied and original == mesh_state())
    action("UPDATE")
    flipped = [[(0,60), (5,60), (5,30), (20,50), (20,30), (30,30)], *plain[1:]]
    expect("same objects after flip", True, objects == measure(ids, flipped, 150))
    expect("applied flipped zones", reversed_zones, json.loads(p.applied)["rows"][2][3])
    action("FLIP_ZONE")
    action("UPDATE")
    expect("original zones after second flip", initial, addon.zone_values(item))
    expect("same objects after second flip", True, objects == measure(ids, profile, 150))
    expect("original coordinates and faces", True, original == mesh_state())


for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    action("CREATE")
    action("CREATE", reject=True)
    objs = measure(ids, plain, 150)
    action("PROFILE")
    action("UPDATE")
    expect("same cylinder", True, objs == measure(ids, plain, 150))
    item = p.rows[2]
    item.zones[0].length, item.zones[0].top = 10, 30
    action("ADD_ZONE")
    z = item.zones[1]
    z.shape, z.length, z.bottom = "TAPER", 15, 50
    action("ADD_ZONE")
    item.zones[2].length, item.zones[2].top = 5, 60
    action("UP_ZONE")
    expect("zone moved", 60, item.zones[1].top)
    action("DOWN_ZONE")
    action("UPDATE")
    measure(ids, profile, 150)
    check_flip(item, objs)
    if scale == 1:
        action("SIMPLIFY")
        expect("simplification", (60, 30), (item.diameter, item.visible))
        action("RESTORE")
        action("SELECT", index=2)
        action("REMOVE")
        action("SIMPLIFY")
        p.rows[2].diameter = 42

item = p.rows[2]
item.zones[1].bottom = 0
action("UPDATE", reject=True)
for _ in range(3):
    action("DROP_ZONE")
action("UPDATE", reject=True)
action("RESTORE")
action("SELECT", index=2)
measure(ids, profile, 150)
objs[ids[0]].name = "My top"
p.rows[0].kind = "adapter"
p.rows[1].kind = "sleeve"
action("UPDATE")
expect("custom name", "My top", objs[ids[0]].name)
expect("generated name", True, "Втулка" in objs[ids[1]].name)
p.rows[0].kind, p.rows[1].kind = "sleeve", "tube"
action("UPDATE")
expect("custom retained", "My top", objs[ids[0]].name)
expect("generated restored", True, "Трубка" in objs[ids[1]].name)
leader = objs[ids[2]]
leader.location = (30, -20, 10)
leader.rotation_euler.y = .8
bpy.context.view_layer.update()
base = leader.matrix_world.copy()
action("UPDATE")
action("BELOW")
extra = p.rows[3].uid
action("UPDATE")
expect("repeated adapter", True, len(p.links) == 4 and extra not in ids)
action("UP")
action("UPDATE")
expect("base after reorder", True, leader.matrix_world == base)
action("DOWN")
action("UPDATE")
action("DROP")
action("UPDATE")
expect("base after removal", True, leader.matrix_world == base)
expect("same IDs and objects", True, objs == measure(ids, profile, 150))
p.rows[2].zones[1].bottom = 46
expect("pending with same totals", True, addon.pending(p, json.loads(p.applied), addon.scale_mm(scene)))
expect("draft envelope", (60, 30), addon.dimensions(addon.zone_values(p.rows[2])))
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", ids)
