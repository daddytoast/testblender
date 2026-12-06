"""Build the 3 mm study scene. Other thicknesses are serialized in verification."""
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calf_shell import *

FILE=ROOT/"builds/V2_08_shell_study.blend"
OUT=ROOT/"renders/V2_08"


def construct(key,t,method,step=2.5,n=96):
    start=time.perf_counter()
    data=solid(key,t,method=="solid_simple") if method.startswith("solid") else build(key,t,method,step,n)
    obj=mesh_obj(f"{key} · {method} · {t:g} мм",*data,method,t,key)
    obj["build_seconds"]=time.perf_counter()-start
    return obj


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=.001
    scene.unit_settings.length_unit="MILLIMETERS"
    from mathutils import Vector
    for area in bpy.context.screen.areas:
        if area.type=="VIEW_3D":
            s=area.spaces.active
            s.clip_end=4000
            s.region_3d.view_distance=670
            s.region_3d.view_location=(0,0,-175)
            s.region_3d.view_rotation=Vector((-1,-1,-.28)).to_track_quat("-Z","Y")
            s.region_3d.view_perspective="ORTHO"
            s.overlay.show_overlays=False
    for key in CASES08:
        for method in (["normal_plane","radial","solid_simple","solid_complex","normal_raw"] if key in ("reference","windows350") else ["normal_plane"]):
            obj=construct(key,3,method)
            col=bpy.data.collections.new(obj.name)
            scene.collection.children.link(col)
            col.objects.link(obj)
            col.hide_viewport=col.hide_render=not(key=="reference" and method=="normal_plane")
    OUT.mkdir(exist_ok=True,parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(FILE))


if __name__=="__main__":
    main()
