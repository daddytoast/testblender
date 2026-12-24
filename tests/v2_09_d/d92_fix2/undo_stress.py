import os,sys,bpy,json,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'addons/v2_09_d'))
import nakladka_d92_fix2 as a
a.register()
bpy.ops.wm.open_mainfile(filepath=os.environ['TEST_BLEND'],load_ui=False,use_scripts=False)
def test():
 s=bpy.context.scene
 p=s.nakladka_d92
 bpy.context.view_layer.update()
 assert not p.sync_note,p.sync_note
 assert len(p.links)==13
 assert all(len(l.obj.data.materials)==1 and l.obj.data.materials[0] for l in p.links)
 return round(json.loads(p.applied)['total'],3)
def pose(n):
 s=bpy.context.scene
 p=s.nakladka_d92
 r=p.controller
 r.pose.bones[a.rig.LENGTH].scale.y=1+n/120
 r.pose.bones[a.rig.SEAT].rotation_euler.z=math.radians(15*n)
 a.rig.sync(s)
 assert test()==233+n
r=bpy.context.scene.nakladka_d92.controller
bpy.context.view_layer.objects.active=r
r.select_set(True)
bpy.ops.object.mode_set(mode='POSE')
print('init',test())
bpy.ops.ed.undo_push(message="start")
for i in range(1,11):
 pose(i)
 bpy.ops.ed.undo_push(message='step'+str(i))
print('poll',bpy.ops.ed.undo.poll())
for i in range(10):
 assert 'FINISHED' in bpy.ops.ed.undo()
 a.rig.sync(bpy.context.scene)
 assert test()==242-i,test()
for i in range(10):
 assert 'FINISHED' in bpy.ops.ed.redo()
 a.rig.sync(bpy.context.scene)
 assert test()==234+i,test()
print('UNDO REDO PASS')
