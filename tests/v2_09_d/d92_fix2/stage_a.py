import math,json
from pathlib import Path
from unittest.mock import patch
scene=bpy.context.scene
scene.unit_settings.system="METRIC"
scene.unit_settings.scale_length=.001
p=scene.nakladka_d92
book("IMPORT",path=extra[0])
raw=addon.book_path().read_bytes()
book("LOAD",addon.book["items"][0]["id"])
action("CREATE")
p.use_width=True
p.width_mm="5"
expect("enable",True,"FINISHED" in bpy.ops.nakd92.rig())
bpy.context.view_layer.update()
rig=addon.rig
r=p.controller
b=r.pose.bones
lock,seat,tube,_=p.rows
verify()
expect("initial",233,state()["total"])
seat.twist=45
lock.lock_turn="90"
tube.alpha,tube.beta=5,-4
sync()
near("panel to bones",[45,90,5,-4],[math.degrees(v) for v in (b[rig.SEAT].rotation_euler.z,
     b[rig.LOCK].rotation_euler.z,b[rig.LOW].rotation_euler.y,-b[rig.LOW].rotation_euler.x)])
verify()
before=p.applied
old=b[rig.SEAT].rotation_euler.z
b[rig.SEAT].rotation_euler.z=0
rig.sync(scene,modal=True)
expect("gesture pending",True,before==p.applied and not loops())
b[rig.SEAT].rotation_euler.z=old
sync()
expect("cancel",True,before==p.applied and seat.twist==45)
b[rig.LOW].rotation_euler=(math.radians(-3),math.radians(-2),0)
b[rig.LOCK].rotation_euler.z=math.radians(178)
b[rig.SEAT].rotation_euler.z=math.radians(30)
sync()
near("bones to panel",[-2,3,180,30],[tube.alpha,tube.beta,lock.twist,seat.twist])
lock.mode="pyramid"
sync()
b[rig.HIGH].rotation_euler=(math.radians(-1),math.radians(2),0)
sync()
near("upper manual",[2,1],[lock.alpha,lock.beta])
verify()
lock.mode="auto"
sync()
expect("auto", [0,0],[lock.alpha,lock.beta])
b[rig.SEAT].rotation_euler.z=math.radians(45)
b[rig.LOCK].rotation_euler.z=math.radians(87)
sync()
near("indexed",[45,90],[seat.twist,lock.twist])
profile=addon.zone_values(tube)
sides=addon.draft_sides(p)
b[rig.LENGTH].scale.y=1.25
sync()
near("extension",[150,263],[tube.zones[0].length,state()["total"]])
expect("unchanged receiver",profile[1:],addon.zone_values(tube)[1:])
expect("unchanged screws",sides,addon.draft_sides(p))
verify()
tube.zones[0].length=120
sync()
near("restore",[1,120,233],[b[rig.LENGTH].scale.y,tube.zones[0].length,state()["total"]])
verify()
before=p.applied
for _ in range(10):
    sync()
expect("no drift",True,before==p.applied and r==p.controller)
seat.twist=44
b[rig.LOCK].rotation_euler.z=0
rig.sync(scene)
expect("draft wins",True,seat.twist==44 and lock.twist==90 and before==p.applied and bool(p.sync_note))
seat.twist=45
b[rig.LENGTH].scale.y=-1
rig.sync(scene)
expect("invalid rollback",True,p.applied==before and b[rig.LENGTH].scale.y==1)
b[rig.LOCK].rotation_euler.z=0
with patch.object(addon,"apply",side_effect=ValueError("test")):
    rig.sync(scene)
expect("apply rollback",True,p.applied==before and lock.twist==90)
seat.twist=46
sync()
seat.twist=45
sync()
verify()
snapshot=addon.capture(scene)
expect("no controls in JSON",False,r.name in json.dumps(snapshot,ensure_ascii=False))
expect("v3",3,addon.kits.document([])["version"])
expect("library unchanged",True,raw==addon.book_path().read_bytes())
expect("save",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json",{})
