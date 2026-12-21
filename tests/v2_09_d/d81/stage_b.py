from pathlib import Path
bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
scene=bpy.context.scene
p=scene.nakladka_d81
verify()
scene.unit_settings.system="METRIC"
scene.unit_settings.scale_length=.001
verify(True)
scene.unit_settings.scale_length=1
link=next(l for l in p.links if l.uid==p.rows[1].uid)
obj=link.obj
link.obj=None
verify(True)
link.obj=scene.objects["Foreign"]
verify(True)
link.obj=obj
location=obj.location.copy()
obj.location.x+=1
verify(True)
obj.location=location
verify()
mesh=obj.data
mesh.vertices[3].co.x+=.001
mesh.update()
verify(True)
expect("no library files",False,addon.book_path().exists() or addon.library_path().exists())
expect("foreign","old",scene.objects["Foreign"]["nakladka_d73_uid"])
save("b.json",{})
