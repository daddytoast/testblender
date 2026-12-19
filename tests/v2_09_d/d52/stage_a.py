from pathlib import Path

scene = bpy.context.scene
p = scene.nakladka_d52
foreign = bpy.context.active_object
foreign["nakladka_d5_uid"] = "D5-test"
foreign.name = "Foreign"
scene.unit_settings.system = 'METRIC'
action("SELECT", index=0)
sleeve, tube, adapter = [r.uid for r in p.rows]
expect("empty by default", [0, 0, 0], [len(r.sides) for r in p.rows])


def add(kind, center, angle, reach, **sizes):
    item = p.rows[p.active]
    item.new_side = kind
    action("SIDE_ADD")
    side = item.sides[item.active_side]
    side.center, side.angle, side.reach = center, angle, reach
    for key, value in sizes.items():
        setattr(side, key, value)
    return side.uid


for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    action("CREATE")
    expect("plain assembly", [150, 3], [state()["total"], len(objects())])
    lug = add("LUG", 20, 0, 5, width=12, height=10)
    panel_commands()
    action("UPDATE")
    box(lug, [22, -6, 125], [27, 6, 135])
    expect("owner", sleeve, objects()[lug][addon.OWNER])
    expect("scale", scale, round(scene.unit_settings.scale_length, 6))
    if scale == 1:
        action("REMOVE")
        action("SIDE_DROP")

button = add("BUTTON", 10, 90, 7, diameter=8)
action("UPDATE")
outer(button, (0,1,0), (0,29,120))
button_data = state()["sides"][1]
expect("button at rest", ["BUTTON", "rest", "unknown", "unknown"],
       [button_data[k] for k in ("kind","state","stroke","fingerAccess")])
screws = [add("SCREW", 5, 0, 8, diameter=6)]
for angle in (90, 180, -90):
    action("SIDE_COPY")
    copy = p.rows[0].sides[-1]
    copy.angle = angle
    screws.append(copy.uid)
expect("unique copies", 4, len(set(screws)))
expect("independent angles", [0,90,180,270], [s.angle for s in p.rows[0].sides][2:])
action("UPDATE")
for uid, direction in zip(screws, [(1,0,0),(0,1,0),(-1,0,0),(0,-1,0)]):
    outer(uid, direction, (direction[0]*30, direction[1]*30, 115))
before = objects()
action("SIDE_SELECT", index=3)
action("SIDE_DROP")
dropped = screws.pop(1)
expect("removal pending", True, dropped in objects())
action("UPDATE")
expect("only one screw removed", True, set(objects()) == set(before)-{dropped})
expect("copy objects retained", True, all(before[uid] == objects()[uid] for uid in screws))
p.rows[0].sides[0].center = 38
action("UPDATE")
box(lug, [22,-6,143], [27,6,153])
expect("axial and outer", [150, [0,153], True],
       [state()["total"], state()["bounds"], state()["sidePlan"][lug]["overhang"]])
p.rows[0].diameter = 48
action("UPDATE")
box(lug, [24,-6,143], [29,6,153])
p.rows[0].diameter = 44

action("SELECT", index=2)
action("PROFILE")
item = p.rows[2]
item.zones[0].length, item.zones[0].top = 10, 30
action("ADD_ZONE")
z = item.zones[1]
z.shape, z.length, z.bottom = "TAPER", 15, 50
action("ADD_ZONE")
item.zones[2].length, item.zones[2].top = 5, 60
boss = add("BOSS", 8, 0, 4, width=6, height=4)
action("UPDATE")
box(boss, [23,-3,6], [27,3,10])
side = item.sides[0]
side.center = 5
action("UPDATE", reject=True)
for selection, radius in (("BELOW", 30), ("ABOVE", 25)):
    side.support = selection
    action("UPDATE")
    box(boss, [radius,-3,3], [radius+4,3,7])
# Exercise the independently rounded RNA values before restoring the flip fixture.
item.zones[1].length, item.zones[1].top, item.zones[1].bottom = 10.2, 50, 30
item.zones[2].length = 5.1
side.center, side.support = 15.3, "AUTO"
step = item.zones[1].length + item.zones[2].length
expect("RNA rounding at step", True, 0 < side.center - step < .0001)
prior_vertices = [tuple(v) for v in points(boss)]
action("UPDATE", reject=True)
expect("AUTO step leaves vertices intact", prior_vertices, [tuple(v) for v in points(boss)])
for center, choice, radius in ((15.3, "ABOVE", 15), (15.3, "BELOW", 25),
                               (15.299, "AUTO", 24.99902), (15.301, "AUTO", 15),
                               (25.3, "AUTO", 15)):
    side.center, side.support = center, choice
    action("UPDATE")
    part = state()["sidePlan"][boss]
    expect(f"support {center} {choice}", radius, round(part["radius"], 5))
    expect("center unchanged", side.center, part["center"])
    box(boss, [round(radius, 3), -3, round(center-2, 3)],
        [round(radius+4, 3), 3, round(center+2, 3)])
side.center = 25.301
action("UPDATE", reject=True)
item.zones[1].length, item.zones[1].top, item.zones[1].bottom = 15, 30, 50
item.zones[2].length = 5
side.center, side.support = 8, "AUTO"
action("ZONE", index=1)
action("FLIP_ZONE")
action("UPDATE")
box(boss, [17,-3,6], [21,3,10])
expect("one row per axial part", 3, len(state()["rows"]))
action("SELECT", index=0)
p.rows[0].sides[1].angle = 270
expect("pending angle", True, addon.pending(p, state(), addon.scale_mm(scene)))
outer(button, (0,1,0), (0,29,120))
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", dict(sleeve=sleeve, tube=tube, adapter=adapter, button=button, lug=lug, boss=boss, screws=screws))
