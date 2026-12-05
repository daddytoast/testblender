"""Build the V2.03 comparison in a new file, retaining the original B and rig."""
import base64
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from calf_anatomy import Anatomy, ROOT
from calf_math import quads

OUT = ROOT / "renders/V2_03"
BLEND = ROOT / "builds/V2_03_calf_anatomy.blend"
VIEWS = {"front":"Спереди","back":"Сзади","medial":"Медиально","lateral":"Латерально",
         "front_diag":"Передняя диагональ","back_diag":"Задняя диагональ","grazing":"Скользящий свет"}


def sheet(view):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1260" height="664" viewBox="0 0 1260 664"><rect width="1260" height="664" fill="#22282d"/>']
    for i,(label,title) in enumerate(zip("BCD",["Исходная форма","Анатомический вариант","Стилизованный вариант"])):
        raw = base64.b64encode((OUT/f"{label}_{view}.png").read_bytes()).decode()
        parts.append(f'<image x="{i*420}" y="64" width="420" height="600" xlink:href="data:image/png;base64,{raw}"/><text x="{i*420+16}" y="27" fill="white" font-family="sans-serif" font-size="21">{label} · {title}</text><text x="{i*420+16}" y="50" fill="#ced7df" font-family="sans-serif">{VIEWS[view]}</text>')
    (OUT/f"BCD_{view}.svg").write_text("".join(parts)+"</svg>",encoding="utf-8")


def build():
    bpy.ops.wm.open_mainfile(filepath=str(ROOT/"builds/V2_02_calf_reference.blend"))
    scene = bpy.context.scene
    # Remove earlier alternatives and guides only in this in-memory scene.
    for name in ("A — PCHIP","Опорные сечения","Диагностические направляющие"):
        col = bpy.data.collections[name]
        for obj in list(col.objects):
            bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.collections.remove(col)
    cols = {"B": bpy.data.collections["B — C2"]}
    material = bpy.data.objects["B — правая голень"].data.materials[0]
    for key,title in [("C","Анатомическая"),("D","Стилизованная")]:
        col = bpy.data.collections.new(f"{key} — {title}")
        scene.collection.children.link(col)
        cols[key] = col
        rings = Anatomy(key).grid()
        mesh = bpy.data.meshes.new(key+" — наружная поверхность")
        mesh.from_pydata(rings.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
        mesh.update()
        mesh.polygons.foreach_set("use_smooth",[True]*len(mesh.polygons))
        mesh.materials.append(material)
        obj = bpy.data.objects.new(key+" — правая голень",mesh)
        col.objects.link(obj)
    def show(key):
        for other,col in cols.items():
            col.hide_viewport = col.hide_render = other!=key
    show("C")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))
    if "--renders" in sys.argv:
        OUT.mkdir(exist_ok=True,parents=True)
        sun = bpy.data.objects["Студийный свет"]
        for view in VIEWS:
            cam = bpy.data.objects["back_diag" if view=="grazing" else view]
            scene.camera = cam
            local = (0.99,0.12,0.08) if view=="grazing" else (-0.75,0.65,1.0)
            direction = cam.rotation_euler.to_quaternion() @ Vector(local)
            sun.rotation_euler = (-direction).to_track_quat("-Z","Y").to_euler()
            for key in cols:
                show(key)
                scene.render.filepath = str(OUT/f"{key}_{view}.png")
                bpy.ops.render.render(write_still=True)
            sheet(view)


if __name__=="__main__":
    build()
