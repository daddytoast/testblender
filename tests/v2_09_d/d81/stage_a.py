from pathlib import Path
scene=bpy.context.scene
p=scene.nakladka_d81
foreign=bpy.context.active_object
foreign["nakladka_d73_uid"]="old"
foreign.name="Foreign"
parts=addon.library_path().read_bytes()
catalog=addon.pilot.PATH.read_bytes()
book("IMPORT",path=extra[0])
raw=addon.book_path().read_bytes()
book("LOAD",addon.book["items"][0]["id"])
action("CREATE")
verify()
p.rows[1].visible=82
verify(True)
action("UPDATE")
expect("recomputed",[[0,82,30]],addon.current_bands(scene,state())[0][p.rows[1].uid]["intervals"])
p.rows[1].visible=80
base=objects()[p.rows[-1].uid]
action("UPDATE")
expect("current before base move", True, addon.current_bands(scene,state())[0] is not None)
base.location=(.05,.08,.04)
expect("base translation stale", None, addon.current_bands(scene,state())[0])
action("UPDATE")
expect("current after translation", True, addon.current_bands(scene,state())[0] is not None)
base.rotation_euler=(.3,-.4,.15)
expect("base rotation stale", None, addon.current_bands(scene,state())[0])
action("UPDATE")
verify()
expect("libraries untouched",True,parts==addon.library_path().read_bytes() and raw==addon.book_path().read_bytes()
       and catalog==addon.pilot.PATH.read_bytes())
expect("foreign","old",foreign["nakladka_d73_uid"])
expect("saved",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json",{})
