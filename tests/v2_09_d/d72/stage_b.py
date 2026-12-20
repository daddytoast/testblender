import os
import json
from pathlib import Path

ids=json.loads((Path(os.environ["OPT01_PREVIOUS"])/"a.json").read_text())["uid"]
path=addon.library_path()
raw=path.read_bytes()
source=addon.pilot.PATH.read_bytes()
addon.cards.clear()
bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
scene=bpy.context.scene
p=scene.nakladka_d72
expect("draft",23,p.rows[1].visible)
for i,(key,h) in enumerate((("first",18.5),("second",24)),1):
    row=p.rows[i]
    expect("ID",ids[key],row.uid)
    info=json.loads(row.provenance)
    c=info["card"]
    expect("origin",[ids["card"],1,"S09",True,None,None,41.5,h],
           [c["id"],c["revision"],c["source"],info["incomplete"],c["fields"]["outer"]["value"],
            c["fields"]["visible"]["value"],info["measured"]["outer"],info["measured"]["visible"]])
    obj=objects()[row.uid]
    vertices=[obj.matrix_world @ v.co for v in obj.data.vertices]
    near("mesh mm",[41.5,41.5,h],[(max(a)-min(a))*1000*scene.unit_settings.scale_length for a in zip(*vertices)])
action("RESTORE")
expect("restore",18.5,p.rows[1].visible)
action("SELECT",index=1)
p.rows[1].visible=21
action("UPDATE")
p.rows[1].visible=22
action("RESTORE")
expect("local vs original",[21,18.5],[p.rows[1].visible,json.loads(p.rows[1].provenance)["measured"]["visible"]])
expect("no file writes",True,raw==path.read_bytes() and source==addon.pilot.PATH.read_bytes())
action("SELECT",index=1)
file_action("SAVE","Копия")
data=addon.library.load(path)[0]
expect("strict v1",[1,["kind","profiled","sides","zones"]],[data["version"],sorted(data["templates"][0]["part"])])
action("INSERT_BELOW",uid=data["templates"][0]["id"])
expect("no provenance","",p.rows[p.active].provenance)
expect("catalog intact",True,source==addon.pilot.PATH.read_bytes())
save("b.json",ids)
