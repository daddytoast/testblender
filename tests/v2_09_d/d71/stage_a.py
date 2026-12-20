import shutil
from pathlib import Path

scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .001
p = scene.nakladka_d71
expect("empty library", [], addon.catalog["templates"])
expect("file operations outside Undo", False, 'UNDO' in addon.NAKD71_OT_library.bl_options)
action("SELECT",index=1)
action("CREATE")
start = p.applied
file_action("SAVE","Трубка")
simple = addon.catalog["templates"][0]
expect("plain cylinder", dict(kind="tube",profiled=False,zones=[["CYL",80,30]],sides=[]),simple["part"])
row = p.rows[1]
row.kind = "adapter"
row.dx, row.dy, row.alpha, row.beta = 5,-3,20,7
action("PROFILE")
row.zones[0].length = 10
action("ADD_ZONE")
z = row.zones[1]
z.shape, z.length, z.top, z.bottom = "TAPER",10.2,30,50
action("FLIP_ZONE")
action("ADD_ZONE")
row.zones[2].length, row.zones[2].top = 5.1,60
row.new_side = "BOSS"
action("SIDE_ADD")
boss = row.sides[0]
boss.center, boss.reach, boss.angle, boss.width, boss.height = 15.3,4,0,6,4
prior = addon.library_path().read_bytes()
file_action("SAVE","Ошибка опоры",reject=True)
expect("no invalid save", True, addon.library_path().read_bytes()==prior)
boss.support = "BELOW"
row.new_side = "BUTTON"
action("SIDE_ADD")
button = row.sides[1]
button.center, button.diameter, button.angle, button.reach = 8,8,127,7
p.rows[0].visible = -1
file_action("SAVE"," Адаптер №1 ")
p.rows[0].visible = 40
expect("save did not apply", True, start == p.applied)
template = addon.catalog["templates"][1]
uid = template["id"]
expect("name trimmed", "Адаптер №1", template["name"])
expect("taper top to bottom", [50,30], template["part"]["zones"][1][2:])
expect("no scene keys", ["kind","profiled","sides","zones"], sorted(template["part"]))
before = addon.library_path().read_bytes()
file_action("SAVE"," аДАПТЕР №1 ",reject=True)
expect("duplicate unchanged", True, before == addon.library_path().read_bytes())
action("UPDATE")
source = row.uid
source_ids = [s.uid for s in row.sides]
measure(source, source_ids[0])
pair = [p.rows[2].uid, source,5,-3,20,7]
expect("source joint", pair, addon.joints(p)[1])
panel_commands(query="АДАп")
action("INSERT_BELOW",uid=uid)
panel_commands(warning=True)
expect("split pair", [[0]*4,[0]*4], [j[2:] for j in addon.joints(p)[1:]])
action("RESTORE")
expect("restored", pair, addon.joints(p)[1])
action("SELECT",index=1)
action("INSERT_ABOVE",uid=uid)
first = p.rows[1].uid
action("INSERT_BELOW",uid=uid)
second = p.rows[2].uid
expect("insert order", [first,second,source], [r.uid for r in p.rows[1:4]])
expect("joint preserved", pair, addon.joints(p)[-1])
expect("new joints", [[0]*4]*3, [j[2:] for j in addon.joints(p)[:-1]])
ids = [source,first,second,uid,*source_ids]
for row in p.rows[1:3]:
    ids.extend(s.uid for s in row.sides)
    expect("side owners", [row.uid]*2, [s.owner for s in row.sides])
    expect("side settings", ["BELOW",127], [row.sides[0].support,row.sides[1].angle])
expect("unique UUIDs", 10, len(set(ids)))
action("UPDATE")
for row in p.rows[1:3]:
    measure(row.uid, row.sides[0].uid)
    expect("object owner", row.uid, objects()[row.sides[1].uid][addon.OWNER])
expect("unknown button", True, all(s["stroke"]==s["fingerAccess"]=="unknown"
                                  for s in state()["sides"] if s["kind"]=="BUTTON"))
p.rows[1].zones[0].length = 12
p.rows[1].sides[1].angle = 33
expect("second independent", [10,127], [p.rows[2].zones[0].length,p.rows[2].sides[1].angle])
expect("template unchanged", True, before == addon.library_path().read_bytes())
expect("draft pending", True, addon.pending(p,state(),addon.scale_mm(scene)))
shutil.copyfile(addon.library_path(), "parts.json")
expect("save blend", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json", dict(first=first,second=second,source=source,template=uid,simple=simple["id"]))
