"""V2.05 scene. Render matched pairs from the identical V2.04 rig."""
import base64
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from calf_math import ROOT,quads
from calf_parametric import CASES
from calf_adaptive import AdaptiveCalf
from build_calf_parametric import VIEWS
OUT=ROOT/"renders/V2_05"
PROBLEMS=("short","slim","high","low")


def sheet(view):
    body=['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1040" height="1000"><rect width="100%" height="100%" fill="#202830"/>']
    for i,key in enumerate(PROBLEMS):
        for j,version in enumerate(("before","after")):
            x=(2*(i%2)+j)*260
            y=i//2*500
            label="V2.04" if j==0 else "V2.05"
            image=base64.b64encode((OUT/f"{key}_{version}_{view}.png").read_bytes()).decode()
            body.append(f'<text x="{x+8}" y="{y+25}" font-family="sans-serif" font-size="16" fill="white">{CASES[key][0]} · {label}</text><text x="{x+8}" y="{y+48}" font-family="sans-serif" fill="#d0dae2">{VIEWS[view]}</text><image x="{x}" y="{y+60}" width="260" height="440" xlink:href="data:image/png;base64,{image}"/>')
    (OUT/f"compare_{view}.svg").write_text("".join(body)+"</svg>",encoding="utf-8")


def build():
    bpy.ops.wm.open_mainfile(filepath=str(ROOT/"builds/V2_04_calf_parametric.blend"))
    scene=bpy.context.scene
    material=bpy.data.objects["reference"].data.materials[0]
    cols={}
    for key,(title,*args) in CASES.items():
        old=bpy.data.collections[title]
        if key in PROBLEMS:
            old.name="04 · "+title
            cols[key,"before"]=old
        else:
            bpy.data.objects.remove(old.objects[0],do_unlink=True)
            bpy.data.collections.remove(old)
        rings=AdaptiveCalf(*args).grid()
        mesh=bpy.data.meshes.new("05 · "+title)
        mesh.from_pydata(rings.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
        mesh.update()
        mesh.materials.append(material)
        mesh.polygons.foreach_set("use_smooth",[True]*len(mesh.polygons))
        obj=bpy.data.objects.new("05_"+key,mesh)
        col=bpy.data.collections.new("05 · "+title)
        scene.collection.children.link(col)
        col.objects.link(obj)
        cols[key,"after"]=col
    def show(key,version):
        for pair,col in cols.items():
            col.hide_viewport=col.hide_render=pair!=(key,version)
    show("reference","after")
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"builds/V2_05_calf_adaptive.blend"))
    if "--renders" in sys.argv:
        OUT.mkdir(exist_ok=True,parents=True)
        for view in VIEWS:
            scene.camera=bpy.data.objects[view]
            direction=scene.camera.rotation_euler.to_quaternion() @ Vector((-.75,.65,1))
            bpy.data.objects["Студийный свет"].rotation_euler=(-direction).to_track_quat("-Z","Y").to_euler()
            for key in PROBLEMS:
                for version in ("before","after"):
                    show(key,version)
                    scene.render.filepath=str(OUT/f"{key}_{version}_{view}.png")
                    bpy.ops.render.render(write_still=True)
            sheet(view)


if __name__=="__main__":
    build()
