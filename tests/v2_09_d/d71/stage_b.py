import os
import json
from pathlib import Path

ids = json.loads((Path(os.environ["OPT01_PREVIOUS"])/"a.json").read_text())["uid"]
uid = ids["template"]
path = addon.library_path()
expect("new process library", ["Трубка","Адаптер №1"], [e["name"] for e in addon.catalog["templates"]])
action("SELECT")
for i in range(3):
    action("DROP")
panel_commands(empty=True)
action("INSERT_ABOVE",uid=uid)
p = bpy.context.scene.nakladka_d71
expect("first in empty", [1,"adapter",0], [len(p.rows), p.rows[0].kind, len(addon.joints(p))])
action("CREATE")
measure(p.rows[0].uid,p.rows[0].sides[0].uid)


def reopen():
    bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
    p = bpy.context.scene.nakladka_d71
    expect("preserved instance IDs", [ids[k] for k in ("first","second","source")],
           [r.uid for r in p.rows[1:4]])
    expect("draft fields", [12,33,10,127], [v for r in p.rows[1:3]
                                           for v in (r.zones[0].length,r.sides[1].angle)])
    for row in p.rows[1:3]:
        measure(row.uid, row.sides[0].uid)
    expect("applied independent", [10,127], [state()["rows"][1][3][0][1],state()["sides"][1]["angle"]])
    return p


p = reopen()
applied = p.applied
raw = path.read_bytes()
file_action("RENAME"," трубКА ",uid,reject=True)
expect("collision preserves file", True, path.read_bytes()==raw)
path.write_bytes(raw+b" ")
file_action("DELETE",uid=uid,reject=True)
expect("external edit preserved",True,path.read_bytes()==raw+b" ")
file_action("REFRESH")
file_action("RENAME","Запасной",uid)
expect("rename with stable ID","Запасной",addon.library.find(addon.catalog,uid)["name"])
file_action("DELETE",uid=uid)
expect("only simple remains",[ids["simple"]],[e["id"] for e in addon.library.load(path)[0]["templates"]])
expect("no scene writes", True,p.applied==applied and p.rows[1].sides[1].angle==33)
p = reopen()
action("UPDATE")
measure(ids["second"],p.rows[2].sides[0].uid)
expect("edited instance applied",12,state()["rows"][1][3][0][1])
good = path.read_bytes()
path.write_bytes(b'{')
file_action("REFRESH",reject=True)
file_action("SAVE","test",reject=True)
action("UPDATE")
expect("broken file untouched",True,path.read_bytes()==b"{")
path.write_bytes(good)
file_action("REFRESH")
save("b.json",ids)
