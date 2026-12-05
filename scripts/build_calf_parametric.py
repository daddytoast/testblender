"""Build the eight experimental cases; --renders writes four equal-scale sheets."""
import base64
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from calf_math import ROOT, quads
from calf_parametric import ParametricCalf, CASES

OUT=ROOT/"renders/V2_04"
SCENE=ROOT/"builds/V2_04_calf_parametric.blend"
VIEWS={"front":"Спереди","back":"Сзади","lateral":"Справа по мировой X","front_diag":"Передняя диагональ"}


def sheet(view):
    body=['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1040" height="1000" viewBox="0 0 1040 1000"><rect width="100%" height="100%" fill="#202830"/>']
    for i,(key,(label,*args)) in enumerate(CASES.items()):
        x,y=i%4*260,i//4*500
        image=base64.b64encode((OUT/f"{key}_{view}.png").read_bytes()).decode()
        body.append(f'<text x="{x+10}" y="{y+25}" font-family="sans-serif" font-size="17" fill="white">{label}</text><text x="{x+10}" y="{y+47}" font-family="sans-serif" font-size="14" fill="#cad4df">{VIEWS[view]} · L {args[0]} мм</text><image x="{x}" y="{y+60}" width="260" height="440" xlink:href="data:image/png;base64,{image}"/>')
    (OUT/f"compare_{view}.svg").write_text("".join(body)+"</svg>",encoding="utf-8")


def build():
    bpy.ops.wm.open_mainfile(filepath=str(ROOT/"builds/V2_03_calf_anatomy.blend"))
    scene=bpy.context.scene
    material=bpy.data.objects["C — правая голень"].data.materials[0]
    for col in list(scene.collection.children):
        if col.name!="Камеры и свет":
            for obj in list(col.objects):
                bpy.data.objects.remove(obj,do_unlink=True)
            bpy.data.collections.remove(col)
    cols={}
    for key,(title,*args) in CASES.items():
        model=ParametricCalf(*args)
        rings=model.grid()
        mesh=bpy.data.meshes.new(title)
        mesh.from_pydata(rings.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
        mesh.update()
        mesh.polygons.foreach_set("use_smooth",[True]*len(mesh.polygons))
        mesh.materials.append(material)
        obj=bpy.data.objects.new(key,mesh)
        col=bpy.data.collections.new(title)
        scene.collection.children.link(col)
        col.objects.link(obj)
        cols[key]=col
        for param,value in zip(("Длина, мм","Нижний обхват, мм","Максимум, мм","Глубина максимума, мм","Сторона"),args):
            obj[param]=value
    def show(key):
        for other,col in cols.items():
            col.hide_viewport=col.hide_render=other!=key
    show("reference")
    for cam in [o for o in scene.objects if o.type=="CAMERA"]:
        cam.location.z-=25
        cam.data.ortho_scale=440
    scene.render.resolution_x=260
    scene.render.resolution_y=440
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(SCENE))
    if "--renders" in sys.argv:
        OUT.mkdir(exist_ok=True,parents=True)
        for view in VIEWS:
            cam=bpy.data.objects[view]
            scene.camera=cam
            sun=bpy.data.objects["Студийный свет"]
            direction=cam.rotation_euler.to_quaternion() @ Vector((-.75,.65,1))
            sun.rotation_euler=(-direction).to_track_quat("-Z","Y").to_euler()
            for key in CASES:
                show(key)
                scene.render.filepath=str(OUT/f"{key}_{view}.png")
                bpy.ops.render.render(write_still=True)
            sheet(view)


if __name__=="__main__":
    build()
