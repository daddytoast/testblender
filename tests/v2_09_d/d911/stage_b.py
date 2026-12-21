from pathlib import Path
from unittest.mock import patch
bpy.ops.wm.open_mainfile(filepath=str(Path.cwd()/"assembly.blend"),load_ui=False,use_scripts=False)
scene=bpy.context.scene
p=scene.nakladka_d911
verify()
old=set(objects())
book("IMPORT",path="copy.json")
book("LOAD",addon.book["items"][0]["id"])
action("UPDATE")
expect("fresh ids",True,old.isdisjoint(objects()))
verify()
action("UPDATE")
verify()
foreign=bpy.data.collections.new("Голень")
scene.collection.children.link(foreign)
cube=scene.objects["Cube"]
foreign.objects.link(cube)
action("SELECT",index=0)
action("DOWN")
before=len(bpy.data.collections)
with patch.object(addon,"band_stamp",side_effect=ValueError("test rollback")):
    action("UPDATE",reject=True)
expect("no leak",before,len(bpy.data.collections))
action("RESTORE")
verify()
action("REMOVE")
expect("foreign survives",True,cube.name in foreign.objects and foreign.name in scene.collection.children)
expect("no own groups",0,sum(addon.tree.KEY in c for c in bpy.data.collections))
save("b.json",{})
