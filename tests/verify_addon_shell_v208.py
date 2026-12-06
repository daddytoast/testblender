"""Install ZIP in a fresh offline Blender. Run regression or shell matrix."""
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from zipfile import ZipFile

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "renders/V2_08_integration"
ZIP = ROOT / "builds/nakladka_v2_08_addon.zip"
sys.path[:0] = [str(ROOT/"tests"),str(ROOT/"scripts")]


def regression(tmp):
    # Reuse the unmodified V2.07 tests. Redirect their hard-coded artifact
    # paths into this fixture, including the CSV written by the old test.
    import verify_control_v207 as old
    import control_v207_checks as extra
    (tmp/"addons").mkdir()
    shutil.copytree(ROOT/"addons/v2_08", tmp/"addons/v2_07")
    (tmp/"builds").mkdir()
    shutil.copy(ROOT/"builds/nakladka_v2_06_addon.zip",tmp/"builds")
    with patch.object(old,"ROOT",tmp), patch.object(old,"PACKAGE",ZIP), patch.object(extra,"ROOT",tmp):
        old.check()


def coordinates(mesh):
    a = np.empty(3*len(mesh.vertices), dtype="f")
    mesh.vertices.foreach_get("co", a)
    return a.reshape(-1,3)


def legacy(tmp):
    path = tmp/"v207.blend"
    cmd = f"""import bpy
bpy.ops.preferences.addon_install(filepath={str(ROOT/'builds/nakladka_v2_07_addon.zip')!r})
bpy.ops.preferences.addon_enable(module='nakladka_v2')
p=bpy.context.scene.nakladka_params
p.side='left'
p.reference='D'
p.manual_upper=True
p.upper=330
bpy.ops.nakladka.create()
bpy.ops.wm.save_as_mainfile(filepath={str(path)!r})"""
    subprocess.run([bpy.app.binary_path,"-b","--factory-startup","--offline-mode","--python-exit-code","1","--python-expr",cmd],
                   env=dict(os.environ,BLENDER_USER_RESOURCES=str(tmp/"old")),check=True)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    obj = bpy.context.active_object
    old = coordinates(obj.data)
    assert obj.nakladka_params.side == "left" and obj.nakladka_params.upper == 330
    assert not obj.nakladka_params.shell_enabled and obj.nakladka_params.thickness == 3
    assert bpy.ops.nakladka.update() == {"FINISHED"}
    np.testing.assert_array_equal(coordinates(obj.data), old)


def matrix(tmp):
    from calf_parametric import CASES
    assert bpy.ops.preferences.addon_install(filepath=str(ZIP)) == {"FINISHED"}
    assert bpy.ops.preferences.addon_enable(module="nakladka_v2") == {"FINISHED"}
    import nakladka_v2 as addon
    assert Path(addon.__file__).resolve().is_relative_to(Path(os.environ["BLENDER_USER_RESOURCES"]))
    legacy(tmp)
    obj = bpy.context.active_object
    units = bpy.context.scene.unit_settings
    units.system = "METRIC"
    units.scale_length = .001
    name = obj.name
    counts = len(bpy.data.objects),len(bpy.data.meshes)
    cases = {key:(*row[1:],"C",None) for key,row in CASES.items()}
    cases["D"] = (350,220,360,105,"right","D",None)
    for top in (260,350):
        cases[f"top{top}"] = (350,220,360,105,"right","C",top)
    for top in (260,302,350):
        cases[f"windows{top}"] = (400,200,390,120,"right","C",top)
    assert len(cases)==14
    path = str(tmp/"matrix.blend")
    bpy.context.preferences.filepaths.save_version=0
    rows = []
    for key, args in cases.items():
        p = obj.nakladka_params
        p.shell_enabled = False
        for field,value in zip(addon.VALUES, args[:6]):
            setattr(p,field,value)
        p.manual_upper = args[-1] is not None
        if p.manual_upper:
            p.upper = args[-1]
        assert bpy.ops.nakladka.update()=={"FINISHED"}
        outer = coordinates(obj.data)
        dims = list(obj["nakladka_measured_mm"])
        p.shell_enabled = True
        for t in (1.5,2,2.5,3,4,5):
            obj.nakladka_params.thickness = t
            start = time.perf_counter()
            assert bpy.ops.nakladka.update()=={"FINISHED"},(key,t)
            build_s = time.perf_counter()-start
            assert "shell_last_check" not in obj.data
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path)
            obj = bpy.data.objects[name]
            assert obj.nakladka_params.shell_enabled and obj.nakladka_params.thickness==t
            actual = coordinates(obj.data)
            k = len(outer)
            assert len(actual)==2*k and k==obj.data["outer_count"]
            np.testing.assert_array_equal(actual[:k],outer)
            np.testing.assert_array_equal(obj["nakladka_measured_mm"],dims)
            overlay = addon.overlay.dimensions(obj,bpy.context.scene)
            np.testing.assert_allclose([overlay[i][1] for i in (3,2,1,4,0)],dims,rtol=0,atol=.0002)
            depth=np.empty(2*k,dtype="f")
            obj.data.attributes["source_depth_mm"].data.foreach_get("value",depth)
            assert np.isfinite(depth).all() and (np.diff(depth[k:].reshape(-1,96),axis=0)>0).all()
            assert obj.data.attributes["outer_normal_anatomical"].domain=="POINT"
            if t==3:
                with bpy.data.libraries.load(str(ROOT/"builds/V2_08_shell_study.blend")) as (src,dst):
                    dst.objects=[f"{key} · normal_plane · 3 мм"]
                archived = dst.objects[0]
                np.testing.assert_allclose(actual,coordinates(archived.data),rtol=0,atol=.00005)
                data=archived.data
                bpy.data.objects.remove(archived,do_unlink=True)
                bpy.data.meshes.remove(data)
            start = time.perf_counter()
            assert bpy.ops.nakladka.check_shell()=={"FINISHED"},(key,t)
            deep_s = time.perf_counter()-start
            lo,hi,volume=obj.data["shell_last_check"]
            assert max(abs(lo-t),abs(hi-t))<=.1 and volume>0,(key,t,lo,hi)
            assert counts==(len(bpy.data.objects),len(bpy.data.meshes))
            rows.append([key,t,lo,hi,volume,build_s,deep_s,*dims])
            print("SHELL",key,t,lo,hi,flush=True)
    with (OUT/"matrix.csv").open("w",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow("form thickness_mm min_mm max_mm volume_mm3 build_s check_s length_mm lower_mm max_perimeter_mm peak_mm upper_mm".split())
        writer.writerows(rows)
    lifecycle(addon,obj)


def lifecycle(addon,obj):
    ctx=bpy.context
    p=obj.nakladka_params
    mesh=obj.data
    for invalid in (1.49,5.01,0,-1):
        p.thickness=invalid
        assert bpy.ops.nakladka.update()=={"CANCELLED"} and obj.data==mesh
    p.auto=True
    for t in (3,2,2.5,4):
        p.thickness=t
    assert bpy.app.timers.is_registered(addon.flush_pending)
    bpy.ops.ed.undo_push(message="Перед обновлением оболочки")
    with patch.object(addon.time,"monotonic",return_value=1e15):
        assert addon.flush_pending() is None
    addon.cancel_pending()
    assert obj.data["thickness_mm"]==4
    name=obj.name
    assert bpy.ops.ed.undo()=={"FINISHED"} and bpy.data.objects[name].data["thickness_mm"]==5
    assert bpy.ops.ed.redo()=={"FINISHED"} and bpy.data.objects[name].data["thickness_mm"]==4
    obj=bpy.data.objects[name]
    obj.nakladka_params.auto=False
    obj.location=(4,9,-2)
    obj.rotation_euler=(.3,-.4,.15)
    obj.scale=(-.5,2,1.3)
    ctx.scene.unit_settings.scale_length=.01
    ctx.view_layer.update()
    placement=obj.matrix_world.copy()
    assert bpy.ops.nakladka.update()=={"FINISHED"} and obj.matrix_world==placement
    assert bpy.ops.nakladka.check_shell()=={"FINISHED"}
    lo,hi,_=obj.data["shell_last_check"]
    assert lo>3.9 and hi<4.1
    overlay=addon.overlay.dimensions(obj,ctx.scene)
    np.testing.assert_allclose([overlay[i][1] for i in (3,2,1,4,0)],obj["nakladka_measured_mm"],rtol=0,atol=.001)
    # Introduce a defect only in the temporary scene and check rejection.
    obj.data.vertices[0].co=obj.data.vertices[1].co
    assert bpy.ops.nakladka.check_shell()=={"CANCELLED"}
    obj.nakladka_params.shell_enabled=False
    assert bpy.ops.nakladka.update()=={"FINISHED"} and not bpy.ops.nakladka.check_shell.poll()
    assert not bpy.app.timers.is_registered(addon.flush_pending)
    assert bpy.ops.preferences.addon_disable(module="nakladka_v2")=={"FINISHED"} and addon._draw_handle is None
    print("SHELL LIFECYCLE PASS",flush=True)


def failure_cases(tmp):
    assert bpy.ops.preferences.addon_install(filepath=str(ZIP)) == {"FINISHED"}
    assert bpy.ops.preferences.addon_enable(module="nakladka_v2") == {"FINISHED"}
    import nakladka_v2 as addon
    ctx=bpy.context
    p=ctx.scene.nakladka_params
    p.shell_enabled=True
    p.thickness=5.1
    counts=(len(bpy.data.meshes),len(bpy.data.objects))
    assert bpy.ops.nakladka.create()=={"CANCELLED"}
    assert counts==(len(bpy.data.meshes),len(bpy.data.objects))
    p.thickness=3
    assert bpy.ops.nakladka.create()=={"FINISHED"}
    obj=ctx.active_object
    mesh=obj.data
    counts=(len(bpy.data.meshes),len(bpy.data.objects))
    with patch.object(addon.shell,"check_rings",side_effect=ValueError("Ошибка проверки колец")):
        assert bpy.ops.nakladka.update()=={"CANCELLED"} and obj.data==mesh
    assert counts==(len(bpy.data.meshes),len(bpy.data.objects))
    obj.nakladka_params.auto=True
    obj.nakladka_params.thickness=5.5
    with patch.object(addon.time,"monotonic",return_value=1e15):
        assert addon.flush_pending() is None
    addon.cancel_pending()
    assert obj.nakladka_params.thickness==5.5 and obj.data==mesh and mesh["thickness_mm"]==3
    obj.scale=(1.5,)*3
    ctx.view_layer.update()
    assert bpy.ops.nakladka.check_shell()=={"FINISHED"}
    lo,hi,_=mesh["shell_last_check"]
    assert 4.4<lo<hi<4.6
    obj.scale=(0,1,1)
    ctx.view_layer.update()
    obj.nakladka_params.auto=False
    obj.nakladka_params.thickness=3
    assert bpy.ops.nakladka.update()=={"CANCELLED"} and obj.data==mesh
    assert bpy.ops.nakladka.check_shell()=={"CANCELLED"}
    assert counts==(len(bpy.data.meshes),len(bpy.data.objects))
    print("SHELL INVALID INPUT, SCALE AND ATOMICITY PASS")


if __name__=="__main__":
    assert bpy.app.version==(5,1,2) and not bpy.app.online_access
    assert os.environ.get("BLENDER_USER_RESOURCES")
    with ZipFile(ZIP) as z:
        assert z.testzip() is None
        assert all(z.read(n)==(ROOT/"addons/v2_08"/n).read_bytes() for n in z.namelist())
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        {"regression":regression,"matrix":matrix,"failures":failure_cases}[sys.argv[-1]](Path(work))
