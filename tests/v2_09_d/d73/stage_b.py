from pathlib import Path
import json
from types import SimpleNamespace

scene=bpy.context.scene
scene.unit_settings.system="METRIC"
scene.unit_settings.scale_length=.001
p=scene.nakladka_d73
addon.cards.clear()
expect("no source files",[False,False],[addon.library_path().exists(),addon.book_path().exists()])
for name in ("main","mixed","one"):
    book("IMPORT",path=name+".json")
main,mixed,one=[i["id"] for i in addon.book["items"]]
expect("new template ID",True,main!=json.loads(Path("main.json").read_text())["items"][0]["id"])
expect("import only",False,p.initialized)
book("LOAD",main)
action("CREATE")
verify()
base=objects()[p.rows[-1].uid]
near("identity",[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],[x for row in base.matrix_world for x in row])
ids=set(objects())
p.rows[1].visible=89
def snapshot():
    return (p.active,addon.capture(scene),p.applied,dict(objects()),addon.book_path().read_bytes())
prior=snapshot()
ctx=SimpleNamespace(scene=scene,window_manager=SimpleNamespace(invoke_confirm=lambda *a,**k:{"CANCELLED"}))
expect("cancel",True,"CANCELLED" in addon.NAKD73_OT_load.invoke(SimpleNamespace(uid=one),ctx,None))
book("IMPORT",path="main.json",reject=True)
Path("bad.json").write_text('{"bad":1}')
book("IMPORT",path="bad.json",reject=True)
expect("unchanged",True,prior==snapshot())
book("LOAD",main)
expect("fresh IDs",True,not ids.intersection([r.uid for r in p.rows]+[s.uid for r in p.rows for s in r.sides]))
expect("still applied",True,prior[2]==p.applied and set(objects())==ids)
action("RESTORE")
verify()
book("LOAD",mixed)
for r,start,current in zip(p.rows[1:],(18,24),(21,24)):
    info=json.loads(r.provenance)
    expect("source",["11A11/A",True,start,current], [info["card"]["article"],info["incomplete"],info["measured"]["visible"],r.visible])
expect("personal copy",["tube",80,""],[p.rows[0].kind,p.rows[0].visible,p.rows[0].provenance])
book("LOAD",one)
expect("single",[1,[]],[len(p.rows),addon.joints(p)])
p.rows[0].visible=92
book("UPDATE",one)
book("RENAME",one,"Одна новая")
expect("stable",92,addon.kits.find(addon.book,one)["positions"][0]["part"]["zones"][0][1])
book("DELETE",one)
expect("independent",92,p.rows[0].visible)
action("RESTORE")
verify()
book("DELETE",main)
bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
scene=bpy.context.scene
p=scene.nakladka_d73
expect("draft vs applied",[82,80],[p.rows[1].visible,state()["rows"][1][3][0][1]])
action("RESTORE")
verify()
pose=[x for row in objects()[p.rows[-1].uid].matrix_world for x in row]
book("IMPORT",path="main.json")
book("LOAD",addon.book["items"][-1]["id"])
action("UPDATE")
near("base preserved",pose,[x for row in objects()[p.rows[-1].uid].matrix_world for x in row])
verify()
expect("foreign",True,any(o.get("nakladka_d72_uid")=="old" for o in scene.objects))
addon.book_path().write_bytes(b'{')
book("REFRESH",reject=True)
book("SAVE",title="X",reject=True)
action("UPDATE")
file_action("SAVE","Независимо")
expect("corrupt preserved",True,addon.book_path().read_bytes()==b'{')
save("b.json",{})
