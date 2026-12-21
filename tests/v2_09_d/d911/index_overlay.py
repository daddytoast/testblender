import os,sys,json,bpy
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[2]/"addons/v2_09_d"))
import nakladka_d911 as a
a.register()
s=bpy.context.scene
p=s.nakladka_d911
o=bpy.ops.nakd911
assert o.book(action='IMPORT',filepath=str((here/"control.json").resolve()))=={'FINISHED'}
assert o.load(uid=a.book['items'][0]['id'])=={'FINISHED'}
assert o.assembly(action='CREATE')=={'FINISHED'}
bpy.context.view_layer.update()
from mathutils import Vector
import random,math
Z=Vector((0,0,1))
rng=random.Random(910)
def upd():
 assert o.assembly(action='UPDATE')=={'FINISHED'}
 bpy.context.view_layer.update()
objs={i.uid:i.obj for i in p.links}
root,groups=a.tree.inspect(s,json.loads(p.applied))
assert [len(groups[r.uid].objects) for r in p.rows]==[2,5,5,1]
base=objs[p.rows[-1].uid]
base.location=(.02,-.03,.01)
base.rotation_euler=(.3,-.25,.84)
ids=[set(q.as_pointer() for q in groups[r.uid].objects) for r in p.rows]
from mathutils import Matrix
from copy import deepcopy
lock,seat,tube,_=p.rows
seat.twist=45
tube.alpha=5
tube.beta=-4
L=objs[lock.uid]
btn=objs[lock.sides[0].uid]
def same(m,n):
 assert max(abs(x-y) for r,t in zip(m,n) for x,y in zip(r,t))<2e-6
for mode in ('auto','pyramid'):
 lock.mode=mode
 if mode=='pyramid':lock.alpha=3; lock.beta=-2
 for deg in (0,90,180,270,0):
  lock.lock_turn=str(deg)
  assert lock.twist==deg and lock.lock_turn==str(deg)
  upd()
  if deg==0:
   ref=L.matrix_world.copy()
   rel=ref.inverted()@btn.matrix_world
   fixed={k:q.matrix_world.copy() for k,q in objs.items() if q not in (btn,L)}
  same(L.matrix_world,ref@Matrix.Rotation(math.radians(deg),4,'Z'))
  same(btn.matrix_world,L.matrix_world@rel)
  for k,m in fixed.items():same(objs[k].matrix_world,m)
  item=dict(a.capture(s),id='a'*32,name='test')
  K=a.kits
  data=K.decode(K.encode(K.document([item],K.ONE),K.ONE),K.ONE)
  assert data['items'][0]['joints'][0][5]==deg
 for bad in (45,89.999999999,360,-90):
  doc=deepcopy(data)
  doc['items'][0]['joints'][0][5]=bad
  try: K.decode(json.dumps(doc).encode(),K.ONE)
  except ValueError:pass
  else:raise AssertionError(bad)
print('Index PASS')
p.use_width=True
layer=bpy.context.view_layer
def loops():return a.contours(s,layer)
for w in ('','0','-1','inf','nan','1000','x'):
 p.width_mm=w
 assert not loops()
for w in ('20','5,0'):
 p.width_mm=w
 rings=loops()
 print('width',w,'rings',len(rings))
 assert len(rings)>=2
 visible=0
 for r in p.rows:
  obj=objs[r.uid]
  obj.hide_set(True)
  layer.update()
  n=len(rings)-len(loops())
  print(r.role,n)
  visible+=int(n>0)
  obj.hide_set(False)
  layer.update()
 assert w=='20' or visible>1
 assert len(loops())==len(rings)
seat.twist=60
assert not loops()
upd()
assert loops()
p.use_width=False
assert not loops()
print('Overlay PASS')
