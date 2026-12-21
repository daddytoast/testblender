from pathlib import Path
scene=bpy.context.scene
p=scene.nakladka_d911
scene.unit_settings.system="METRIC"
scene.unit_settings.scale_length=.001
book("IMPORT",path=extra[0])
book("LOAD",addon.book["items"][0]["id"])
action("CREATE")
expect("visible sum",233,state()["total"])
verify()
for a,b,t in ((5,0,0),(5,-4,45),(-5,5,90)):
    p.rows[2].alpha,p.rows[2].beta,p.rows[1].twist=a,b,t
    action("UPDATE")
    verify()
    if not b:
        near("compensation",[-5,0],state()["corrections"][p.rows[0].uid])
book("SAVE",title="Копия")
book("EXPORT",addon.book["items"][-1]["id"],path="copy.json")
action("SELECT",index=0)
action("DOWN")
expect("new neighbor","unknown",p.rows[1].mode)
expect("retained",-5,p.rows[2].alpha)
action("UPDATE")
root,groups=addon.tree.inspect(scene,state())
expect("reordered",[r.uid for r in p.rows],[g[addon.tree.ROW] for g in root.children])
book("LOAD",addon.book["items"][-1]["id"])
action("UPDATE")
verify()
option=next(addon.selection.options(state()))
choose(option)
expect("rings",2,len(loops()))
group=addon.tree.inspect(scene,state())[1][option[0]]
group.hide_viewport=True
bpy.context.view_layer.update()
expect("hidden",0,len(loops()))
group.hide_viewport=False
bpy.context.view_layer.update()
expect("visible",2,len(loops()))
expect("saved",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json",{})
