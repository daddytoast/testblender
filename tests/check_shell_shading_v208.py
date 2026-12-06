"""Controlled shading comparison, using the original study opened read-only."""
from pathlib import Path
import json
import bpy
import numpy as np
from mathutils import Vector

OUT=Path(__file__).resolve().parents[1]/"renders/V2_08_integration"
OUT.mkdir(exist_ok=True)
s=bpy.context.scene
objects={obj["method"]:obj for obj in s.objects if obj.get("case")=="reference"}
obj=objects["normal_plane"]
k=len(obj.data.vertices)//2
n=k-96
def get(mesh,attr,field,components):
    result=np.empty(len(attr)*components,dtype="f")
    attr.foreach_get(field,result)
    return result.reshape(-1,components)
def outer_xyz(mesh):
    return get(mesh,mesh.vertices,"co",3)[:k]
def outer_normals(mesh):
    return get(mesh,mesh.polygons,"normal",3)[:n]
base=outer_xyz(obj.data).copy()
flat=outer_normals(obj.data)
metrics={}
for mode,other in objects.items():
    metrics[mode]=[float(np.max(abs(base-outer_xyz(other.data)))),
                   float(np.max(abs(flat-outer_normals(other.data)))),
                   sum(f.use_smooth for f in list(other.data.polygons)[:n])]
normals=flat.reshape(-1,96,3).astype(float)
angle=np.rad2deg(np.arccos(np.clip((normals[1:]*normals[:-1]).sum(2),-1,1)))
metrics["neighbor_normals_degrees_median_max"]=[float(np.median(angle)),float(angle.max())]
for other in s.objects:
    other.hide_render=(other!=obj)
col=obj.users_collection[0]
col.hide_render=False
s.render.engine="CYCLES"
s.cycles.use_denoising=True
s.world=bpy.data.worlds.new("Студия")
s.world.color=(.32,)*3
cam=bpy.data.objects.new("Вид",bpy.data.cameras.new("Ортография"))
s.collection.objects.link(cam)
cam.data.type="ORTHO"
cam.data.clip_end=2000
cam.data.ortho_scale=375
s.camera=cam
sun=bpy.data.objects.new("Свет",bpy.data.lights.new("Свет","SUN"))
s.collection.objects.link(sun)
sun.data.energy=2.4
vec=Vector((1,1,.4))
rot=(-vec).to_track_quat("-Z","Y")
cam.location=Vector((0,0,-175))+vec.normalized()*800
cam.rotation_euler=rot.to_euler()
sun.rotation_euler=(-(rot@Vector((-.5,.65,1)))).to_track_quat("-Z","Y").to_euler()
s.render.resolution_percentage=100
s.render.resolution_x=320
s.render.resolution_y=480
for samples,smooth in ((6,False),(64,False),(64,True)):
    s.cycles.samples=samples
    flags=np.zeros(len(obj.data.polygons),dtype=bool)
    flags[:n]=smooth
    obj.data.polygons.foreach_set("use_smooth",flags)
    obj.data.update()
    s.render.filepath=str(OUT/f"shading_{samples}_{'smooth' if smooth else 'flat'}.png")
    bpy.ops.render.render(write_still=True)
np.testing.assert_array_equal(base,outer_xyz(obj.data))
(OUT/"shading.json").write_text(json.dumps(metrics,indent=2))
