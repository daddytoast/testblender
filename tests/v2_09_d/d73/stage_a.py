from pathlib import Path
import json

scene=bpy.context.scene
scene.unit_settings.system="METRIC"
scene.unit_settings.scale_length=1
p=scene.nakladka_d73
foreign=bpy.context.active_object
foreign["nakladka_d72_uid"]="old"
catalog=addon.pilot.PATH.read_bytes()
action("SELECT",index=1)
file_action("SAVE","Трубка")
personal=addon.library_path().read_bytes()
p.rows[1].dx,p.rows[1].dy,p.rows[1].alpha=5,-3,30
action("SELECT",index=0)
p.rows[0].dx,p.rows[0].alpha=10,-30
p.rows[0].new_side="BUTTON"
action("SIDE_ADD")
v=p.rows[0].sides[0]
v.center,v.angle,v.reach,v.diameter=10,90,7,8
action("SELECT",index=2)
action("PROFILE")
r=p.rows[2]
r.zones[0].length,r.zones[0].top=10,30
action("ADD_ZONE")
z=r.zones[1]
z.shape,z.length,z.top,z.bottom="TAPER",10.2,50,30
action("ADD_ZONE")
r.zones[2].length,r.zones[2].top=5.1,60
r.new_side="BOSS"
action("SIDE_ADD")
v=r.sides[0]
v.center,v.reach,v.width,v.height=15.3,4,6,4
book("SAVE",title="Ошибка",reject=True)
v.support="BELOW"
action("CREATE")
verify()
base=objects()[r.uid]
base.location=(.05,-.03,.01)
base.rotation_euler=(.3,-.4,.15)
action("UPDATE")
book("SAVE",title="Голень №1")
main=addon.book["items"][0]["id"]
book("EXPORT",main,path="main.json")
for path in (addon.library_path(),addon.book_path(),addon.pilot.PATH):
    book("EXPORT",main,path=path,reject=True)
p.rows[1].visible=82
prior=p.applied
book("SAVE",title="Копия")
expect("current draft",82,addon.book["items"][-1]["positions"][1]["part"]["zones"][0][1])
expect("no apply",True,prior==p.applied)
expect("scene",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
for _ in range(3):
    action("DROP")
book("SAVE",title="Пусто",reject=True)
action("INSERT_ABOVE",uid=addon.catalog["templates"][0]["id"])
book("SAVE",title="Одна")
one=addon.book["items"][-1]["id"]
book("EXPORT",one,path="one.json")
card=next(k for k,c in addon.cards.items() if c["article"]=="11A11/A")
for length in ("18","24"):
    measure(card,"41",length,below=True)
p.rows[1].visible=21
book("SAVE",title="Две карточки")
mixed=addon.book["items"][-1]["id"]
book("EXPORT",mixed,path="mixed.json")
panel()
expect("protected",True,personal==addon.library_path().read_bytes() and catalog==addon.pilot.PATH.read_bytes())
expect("foreign","old",foreign["nakladka_d72_uid"])
save("a.json",dict(main=main))
