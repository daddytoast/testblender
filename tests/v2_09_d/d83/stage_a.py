from pathlib import Path
scene=bpy.context.scene
p=scene.nakladka_d83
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
before=sorted(bpy.data.objects.keys())
expect("initial",[False,"",0],[p.use_width,p.width_mm,len(loops())])
opts=list(addon.selection.options(state()))
expect("owners",[r.uid for r in p.rows]+[p.rows[-1].uid],[o[0] for o in opts])
near("four intervals",[14,40,44,5.07179718,69,30,17.3,17.8,30,0,5.1,60],
     [v for o in opts for v in o[1:4]])
tube=opts[1]
choose(tube)
verify()
choose()
expect("clear",0,len(loops()))
choose(tube)
a,b=tube[1:3]
near("tube",[63.92820282,37.03589859],[b-a,(a+b)/2])
expect("center display",True,any("37.0358986" in s for s in panel()))
p.use_width=True
p.width_mm="20"
near("open range",[15.07179718,59],addon.selection.centers(a,b,20))
expect("short adapter",None,addon.selection.centers(*opts[2][1:3],20))
expect("width display",True,any("15.0718 … 59" in s for s in panel()))
p.rows[1].visible=82
expect("draft hidden",True,not loops() and not any("Середина" in s for s in panel()))
p.rows[1].visible=80
obj=objects()[tube[0]]
obj.hide_set(True)
expect("invisible",0,len(loops()))
obj.hide_set(False)
other=bpy.data.scenes.new("Other")
expect("other scene",0,len(addon.contours(other,other.view_layers[0])))
bpy.data.scenes.remove(other)
base=objects()[p.rows[-1].uid]
base.location=(.05,.08,.04)
base.rotation_euler=(.3,-.4,.15)
expect("pose pending",0,len(loops()))
action("UPDATE")
verify()
expect("no objects",before,sorted(bpy.data.objects.keys()))
expect("saved",True,"FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"assembly.blend")))
obj.data.vertices[2].co.x+=.001
obj.data.update()
expect("mesh stale",True,not loops() and not any("Середина" in s for s in panel()))
p.rows[1].visible=84
action("UPDATE")
expect("changed geometry clears",False,scene.session_uid in addon._choices)
expect("unchanged",True,raw==addon.book_path().read_bytes() and parts==addon.library_path().read_bytes()
       and catalog==addon.pilot.PATH.read_bytes())
save("a.json",{})
