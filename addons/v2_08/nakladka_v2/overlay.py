"""Screen-space dimension labels attached to the generated quad rings."""
import bpy
import blf
import numpy as np
from mathutils import Vector
from bpy_extras.view3d_utils import location_3d_to_region_2d
from .core.calf_math import ANGLES


def dimensions(obj,scene):
    mesh=obj.data
    if len(mesh.vertices)%ANGLES or len(mesh.vertices)<2*ANGLES:
        return []
    flat=np.empty(3*len(mesh.vertices),dtype=np.float32)
    mesh.vertices.foreach_get("co",flat)
    matrix=np.asarray(obj.matrix_world)
    k = mesh.get("outer_count", len(mesh.vertices))
    if k < 2*ANGLES or k > len(mesh.vertices) or k % ANGLES:
        return []
    world=flat[:3*k].reshape(-1,ANGLES,3)@matrix[:3,:3].T+matrix[:3,3]
    scale=1000*(scene.unit_settings.scale_length if scene.unit_settings.system!="NONE" else 1.)
    n=np.cross(world[0,24]-world[0,0],world[0,48]-world[0,0])
    if not np.linalg.norm(n):
        return []
    d=(world.mean(axis=1)-world[0].mean(axis=0))@(n/np.linalg.norm(n))*scale
    p=np.linalg.norm(np.roll(world,-1,axis=1)-world,axis=2).sum(axis=1)*scale
    k=p.argmax()
    return [("Верх",p[0],world[0,0]),("Максимум",p[k],world[k,0]),
            ("Низ",p[-1],world[-1,0]),("Длина",abs(d[-1]),world[-1,48]),
            ("До пика",abs(d[k]),world[k,48])]


def draw(target):
    ctx=bpy.context
    obj=target(ctx)
    if not obj or not obj.nakladka_params.show_sizes or obj.mode!="OBJECT" or not obj.visible_get(viewport=ctx.space_data):
        return
    used=[]
    blf.size(0,14)
    blf.color(0,1,.93,.62,1)
    for label,value,anchor in dimensions(obj,ctx.scene):
        pos=location_3d_to_region_2d(ctx.region,ctx.region_data,Vector(anchor))
        if pos is None:
            continue
        x,y=pos
        while any(abs(x-u)<140 and abs(y-v)<18 for u,v in used):
            y+=18
        used.append((x,y))
        blf.position(0,x+4,y,0)
        blf.draw(0,f"{label}: {value:.2f} мм")
