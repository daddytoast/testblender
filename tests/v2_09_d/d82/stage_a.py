from pathlib import Path
scene=bpy.context.scene
p=scene.nakladka_d82
foreign=bpy.context.active_object
foreign["nakladka_d73_uid"]="old"
foreign.name="Foreign"
parts=addon.library_path().read_bytes()
catalog=addon.pilot.PATH.read_bytes()
import hashlib
expect("input SHA","69b12d30041c5e0ddd94f0865a91096f280a61fbaef15fa77956d24bdf79d7b9",hashlib.sha256(Path(extra[0]).read_bytes()).hexdigest())
book("IMPORT",path=extra[0])
raw=addon.book_path().read_bytes()
book("LOAD",addon.book["items"][0]["id"])
action("CREATE")
verify()
prior=state()["bands"]
p.rows[1].alpha=22
verify(True)
action("UPDATE")
verify()
expect("tilt changes projections",True,state()["bands"]!=prior)
p.rows[1].alpha=30
action("UPDATE")
base=objects()[p.rows[-1].uid]
base.location=(.05,.08,.04)
base.rotation_euler=(.3,-.4,.15)
verify(True)
action("UPDATE")
verify()
expect("rigid invariance",True,state()["bands"]==prior)
expect("unchanged",True,raw==addon.book_path().read_bytes() and parts==addon.library_path().read_bytes()
       and catalog==addon.pilot.PATH.read_bytes())
expect("saved",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
save("a.json",{})
