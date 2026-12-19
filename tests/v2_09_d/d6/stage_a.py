from pathlib import Path
import math

scene = bpy.context.scene
p = scene.nakladka_d6
foreign = bpy.context.active_object
foreign["nakladka_d52_uid"] = "previous"
foreign.name = "D52-test"
foreign.location = (1,2,3)
scene.unit_settings.system = 'METRIC'
action("SELECT", index=1)
sleeve, tube, adapter = [r.uid for r in p.rows]


def metrics(projection, extent):
    data = state()
    near("length, projection, extent", (150,projection,extent),
         (data["total"],data["projection"],data["extent"]))
    bounds()


def tilted():
    center(tube, (5,-3,30), False)
    center(sleeve, (45,-3,99.2820323), False)
    center(sleeve, (65,-3,133.9230485))
    metrics(133.9230485, 144.9230485)


for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    action("SELECT", index=1)
    action("CREATE")
    metrics(150,150)
    center(adapter, (0,0,30))
    center(tube, (0,0,110))
    original = {uid: [tuple(v) for v in points(uid)] for uid in objects()}
    joint = p.rows[1]
    joint.dx, joint.dy, joint.alpha = 5,-3,30
    expect("same length pending", True, addon.pending(p, state(), addon.scale_mm(scene)))
    panel_commands()
    action("UPDATE")
    tilted()
    joint.alpha, joint.beta = 0,30
    action("UPDATE")
    center(sleeve, (5,57,133.9230485))
    bounds()
    action("RESET_JOINT")
    action("UPDATE")
    expect("straight vertices restored", True, original ==
           {uid: [tuple(v) for v in points(uid)] for uid in objects()})
    joint.dx, joint.dy, joint.alpha = 5,-3,30
    action("SELECT", index=0)
    p.rows[0].dx, p.rows[0].alpha = 10,-30
    action("UPDATE")
    center(sleeve, (53.660254,-3,94.2820323), False)
    center(sleeve, (53.660254,-3,134.2820323))
    bounds()
    action("RESET_JOINT")
    action("UPDATE")
    tilted()
    if scale == 1:
        action("SELECT", index=1)
        action("RESET_JOINT")
        action("REMOVE")


def side(kind, h, angle, reach):
    row = p.rows[p.active]
    row.new_side = kind
    action("SIDE_ADD")
    obj = row.sides[-1]
    obj.center, obj.angle, obj.reach = h, angle, reach
    obj.width, obj.height, obj.diameter = 6,4,8
    return obj.uid


button = side("BUTTON",10,90,7)
action("UPDATE")
center(button, (50,26,107.9422863))
expect("button owner", sleeve, objects()[button][addon.OWNER])
expect("unknown", ["unknown"]*4, [state()["motion"], state()["realStatus"],
                                  state()["sides"][0]["stroke"], state()["sides"][0]["fingerAccess"]])
lug = side("LUG",40,180,10)
action("UPDATE")
metrics(133.9230485, 133.9230485+16+math.sqrt(3))
action("SELECT", index=1)
action("PROFILE")
item = p.rows[1]
item.zones[0].length = 10
action("ADD_ZONE")
z = item.zones[1]
z.shape, z.length, z.top, z.bottom = "TAPER", 10.2, 50, 30
action("ADD_ZONE")
item.zones[2].length, item.zones[2].top = 5.1, 60
boss = side("BOSS",15.3,0,4)
action("UPDATE", reject=True)


def boss_end(r, h):
    center(boss, (5+r*math.sqrt(3)/2+h/2,-3,30-r/2+h*math.sqrt(3)/2), count=4)
    bounds()


for choice, radius in (("ABOVE",19),("BELOW",29)):
    item.sides[0].support = choice
    action("UPDATE")
    boss_end(radius,15.3)
item.sides[0].support = "AUTO"
item.sides[0].center = 7.65
action("UPDATE")
boss_end(21.5,7.65)
action("ZONE", index=1)
action("FLIP_ZONE")
action("UPDATE")
boss_end(26.5,7.65)
action("SIDE_DROP")
action("SIMPLIFY")
item.diameter, item.visible = 30,80
action("UPDATE")
base = objects()[adapter]
base.location = (18,-42,7)
base.rotation_euler = (.31,-.27,.63)
action("UPDATE")
metrics(133.9230485, 133.9230485+16+math.sqrt(3))
center(button, (50,26,107.9422863))
pose = state()["placement"]
action("UPDATE")
expect("no drift", pose, state()["placement"])
expect("foreign unchanged", [1,2,3], list(foreign.location))
action("SELECT", index=2)
panel_commands(False)
action("SELECT", index=1)
p.rows[1].alpha, p.rows[1].dy = -17,11
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", dict(sleeve=sleeve, tube=tube, adapter=adapter, button=button, lug=lug))
