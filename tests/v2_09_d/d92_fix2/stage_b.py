from pathlib import Path
bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
scene=bpy.context.scene
p=scene.nakladka_d92
rig=addon.rig
sync()
verify()
r=p.controller
near("reopen",[45,90,233],[p.rows[1].twist,p.rows[0].twist,state()["total"]])
bpy.context.view_layer.objects.active=r
r.select_set(True)
bpy.ops.object.mode_set(mode="POSE")
expect("pose mode","POSE",bpy.context.mode)
def identities():
    return [(v.obj.as_pointer(),v.obj.data.as_pointer(),v.obj.data.materials[0].as_pointer()) for v in p.links]
initial_ids=identities()
r.pose.bones[rig.LENGTH].scale.y=1.25
expect("live length",True,"150.00" in rig.readout(p,rig.LENGTH)[0])
expect("live delta",True,"+30.00" in rig.readout(p,rig.LENGTH)[1])
expect("live lock",True,"90°" in rig.readout(p,rig.LOCK)[1])
expect("live seat",True,"45.00" in rig.readout(p,rig.SEAT)[0])
rig.pause()
rig.sync(scene)
expect("no writes while paused",233,state()["total"])
rig.resume()
sync()
near("length",[150,263],[p.rows[2].zones[0].length,state()["total"]])
r.pose.bones[rig.LENGTH].scale.y=1
sync()
verify()
bpy.ops.object.mode_set(mode="OBJECT")
tube=p.rows[2]
tube.zones[0].top=31
sync()
expect("ambiguous",True,r.pose.bones[rig.LENGTH].lock_scale[1])
tube.zones[0].top=30
sync()
expect("stable meshes and materials",initial_ids,identities())
expect("same armature",True,r==p.controller)
bpy.ops.nakd92.rig()
expect("disabled",0,sum(o.type=="ARMATURE" for o in scene.objects))
bpy.ops.nakd92.rig()
bpy.context.view_layer.update()
verify()
bpy.ops.nakd92.rig()
addon.unregister()
expect("timer removed",False,bpy.app.timers.is_registered(rig.tick))
addon.register()
expect("timer active",True,bpy.app.timers.is_registered(rig.tick))
expect("overlay handler",1,bpy.app.handlers.load_pre.count(addon.clear_choices))
save("b.json",{})
