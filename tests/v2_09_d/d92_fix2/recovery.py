import os,sys,bpy,json,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'addons/v2_09_d'))
import nakladka_d92_fix2 as a
a.register()
s=bpy.context.scene
p=s.nakladka_d92
o=bpy.ops.nakd92
assert o.book(action='IMPORT',filepath=str(Path(__file__).with_name('control.json').resolve()))=={'FINISHED'}
assert o.load(uid=a.book['items'][0]['id'])=={'FINISHED'}
assert o.assembly(action='CREATE')=={'FINISHED'}
bpy.context.view_layer.update()
assert o.rig()=={'FINISHED'}
r=p.controller
g=a.rig
bpy.ops.object.mode_set(mode="POSE")
r.data.bones.active=r.data.bones[g.LOW]
b=r.pose.bones
b[g.LOW].rotation_euler.y=0.25
bpy.context.view_layer.update()
print('active',g.active_lines(),bpy.app.timers.is_registered(g.tick))
print(g.tick(),p.rows[2].alpha,p.sync_note)
assert abs(p.rows[2].alpha-14.324)<.001 and not g._fault
bpy.app.timers.unregister(g.tick)
b[g.LENGTH].scale.y=1.25
bpy.context.view_layer.update()
assert bpy.app.timers.is_registered(g.tick)
g.tick()
assert p.rows[2].zones[0].length==150
b[g.SEAT].rotation_euler.z=math.pi/4
assert o.reconnect()=={'FINISHED'}
assert p.rows[1].twist==45
from unittest.mock import patch
with patch.object(g,'moving',return_value=True):
 b[g.LENGTH].scale.y=1
 g.tick()
 assert p.rows[2].zones[0].length==150
g.tick()
assert p.rows[2].zones[0].length==120
print("RECOVERY PASS")
