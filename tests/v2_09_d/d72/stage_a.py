from pathlib import Path
from types import SimpleNamespace
import shutil
import json

scene=bpy.context.scene
p=scene.nakladka_d72
wm=bpy.context.window_manager
ids=list(addon.cards)
uid=ids[3]
path=addon.library_path()
original=path.read_bytes()
source=addon.pilot.PATH.read_bytes()
for q,f,n in (("11a11","ALL",2),("metIZ","ALL",2),("дВоЙноЙ","D01",2),("","V01",3)):
    expect("search "+q,n,len(addon.pilot.search(addon.cards,q,f)))
action("SELECT",index=1)
p.rows[1].dx=5
action("CREATE")
bpy.ops.nakd72.card(uid=ids[-1])
panel(0)
bpy.ops.nakd72.card(uid=uid)
panel(2)


def snapshot():
    return (p.applied,addon.draft(p),addon.joints(p),p.active,
            [(o.name,o.data,tuple(map(tuple,o.matrix_world))) for o in scene.objects])


before=snapshot()
for i in (3,6,7):
    form=SimpleNamespace(uid=ids[i],diameter="stale",length="stale")
    context=SimpleNamespace(window_manager=SimpleNamespace(invoke_props_dialog=lambda *a,**k:{"RUNNING_MODAL"}))
    addon.NAKD72_OT_measure.invoke(form,context,None)
    expect("blank "+ids[i],["",""],[form.diameter,form.length])
    addon.NAKD72_OT_measure.cancel(form,context)
expect("cancel",True,before==snapshot())
for k in ids[8:]:
    measure(k,"34","19",reject=True)
measure(uid,"","20",reject=True)
measure(uid,"-1","20",reject=True)
expect("invalid unchanged",True,before==snapshot())
measure(uid,"41,5","18.5")
first=p.rows[p.active].uid
measure(uid,"41.5","24",below=True)
second=p.rows[p.active].uid
expect("order",[first,second],[r.uid for r in p.rows[1:3]])
expect("unique",3,len({uid,first,second}))
expect("preserved and new joints",[0,0,0,5],[j[2] for j in addon.joints(p)])
expect("applied unchanged",True,before[0]==p.applied and before[-1]==snapshot()[-1])
action("UPDATE")
p.rows[1].visible=23
expect("independent",24,p.rows[2].visible)
expect("untouched",True,original==path.read_bytes() and source==addon.pilot.PATH.read_bytes())
expect("save",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
shutil.copyfile(path,"parts.json")
for i in range(5):
    action("DROP")
panel(1)
measure(uid,"38","21")
expect("empty",1,len(p.rows))
save("a.json",dict(first=first,second=second,card=uid))
