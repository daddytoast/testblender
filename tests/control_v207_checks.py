"""Focused numerical, scene lifecycle and compatibility checks for 2.7."""
import csv
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
import bpy
import numpy as np
from study_calf_adaptive import waves
from verify_calf_reference import inspect_topology

ROOT=Path(__file__).resolve().parents[1]


def extended(addon,obj):
    ctx=bpy.context
    params=obj.nakladka_params
    scene=ctx.scene
    obj.scale=(1,1,1)
    obj.rotation_euler=(0,0,0)
    ctx.view_layer.update()
    assert addon._draw_handle is not None
    for handlers in (bpy.app.handlers.load_pre,bpy.app.handlers.undo_pre,bpy.app.handlers.redo_pre):
        assert handlers.count(addon.cancel_for_history)==1
    bpy.ops.nakladka.reset()
    params.auto=True
    params.show_sizes=True
    def tick():
        # Dispatch a due tick in background mode, which has no interactive event loop.
        with patch.object(addon.time,"monotonic",return_value=1e15):
            assert addon.flush_pending() is None
        addon.cancel_pending()

    def apply(o,**changes):
        previous=o.data
        for key,value in changes.items():
            setattr(o.nakladka_params,key,value)
        tick()
        return {"FINISHED"} if previous!=o.data else {"CANCELLED"}
    results=[]
    for length,lower,maximum,peak,tops in [
        (350,220,360,105,[260,270,280,291,302,309,320,331,340,345,350]),
        (300,200,310,90,[240,285,300]),(350,260,320,105,[280,308]),
        (350,220,360,70,[280,340]),(350,220,360,150,[280,340])]:
        for top in tops:
            assert apply(obj,length=length,lower=lower,maximum=maximum,peak=peak,upper=top,manual_upper=True)=={"FINISHED"}
            data=list(obj["nakladka_measured_mm"])
            assert np.all(abs(np.array(data)-[length,lower,maximum,peak,top]) <= [.1,.5,.5,1,.5]),data
            inspect_topology(obj.data)
            model=addon.ControlledCalf(length,lower,maximum,peak,"right",upper=top)
            depths=np.arange(0,length+.01,.25)
            rings=model.rings(depths,384)
            perim=model.values(depths)[:,0]
            idx=perim.argmax()
            assert depths[idx]==peak and np.all(np.diff(perim[:idx+1])>0) and np.all(np.diff(perim[idx:])<0)
            assert np.min(model.values(depths)[:,3:])>0
            bounds=np.column_stack((-rings[:,:,0].min(1),rings[:,:,0].max(1),-rings[:,:,1].min(1),rings[:,:,1].max(1)))
            ws=waves(depths,bounds)
            h=.01
            pts=model.rings(peak+h*np.arange(-3,4),96)
            jump=np.max(np.linalg.norm((-5*pts[2]+4*pts[1]-pts[0]+5*pts[4]-4*pts[5]+pts[6])/h**2,axis=1))
            assert jump<1e-5
            labels=addon.overlay.dimensions(obj,scene)
            np.testing.assert_allclose([labels[i][1] for i in [3,2,1,4,0]],data,atol=.0002,rtol=0)
            results.append([length,lower,maximum,peak,top,*data,len(ws),ws[0][3] if ws else 0,jump])
    out=ROOT/"renders/V2_07"
    out.mkdir(exist_ok=True,parents=True)
    with (out/"upper_trials.csv").open("w",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow("L lower maximum peak upper mesh_L mesh_lower mesh_max mesh_peak mesh_upper waves max_wave_mm second_derivative_jump".split())
        writer.writerows(results)
    mesh=obj.data
    for bad in [360,400,0,-1]:
        assert apply(obj,upper=bad)=={"CANCELLED"} and obj.data==mesh and params.upper==bad
    params.auto=False
    assert apply(obj,upper=330)=={"CANCELLED"} and obj.data==mesh
    params.auto=True
    count=(len(bpy.data.objects),len(bpy.data.meshes))
    for k in range(25):
        assert apply(obj,upper=300+k)=={"FINISHED"}
    assert count==(len(bpy.data.objects),len(bpy.data.meshes))
    previous=obj.data
    for v in range(25):
        params.upper=301+v
    assert obj.data==previous and bpy.app.timers.is_registered(addon.flush_pending)
    tick()
    assert obj.data!=previous
    params.upper=325
    duplicate=obj.copy()
    scene.collection.objects.link(duplicate)
    ctx.view_layer.objects.active=duplicate
    previous=obj.data
    tick()
    assert duplicate.data==previous and obj.data==previous
    duplicate.nakladka_params.upper=301
    bpy.data.objects.remove(duplicate,do_unlink=True)
    ctx.view_layer.objects.active=obj
    tick()
    assert obj.data==previous
    params.upper=324
    tick()
    bpy.ops.ed.undo_push(message="Перед изменением верха")
    assert apply(obj,upper=333)=={"FINISHED"}
    obj.nakladka_params.upper=334
    name=obj.name
    assert bpy.ops.ed.undo()=={"FINISHED"}
    assert abs(bpy.data.objects[name]["nakladka_measured_mm"][4]-324)<.5
    assert bpy.ops.ed.redo()=={"FINISHED"}
    obj=bpy.data.objects[name]
    assert abs(obj["nakladka_measured_mm"][4]-333)<.5
    assert addon._pending is None and not bpy.app.timers.is_registered(addon.flush_pending)
    with tempfile.TemporaryDirectory() as work:
        path=Path(work)/"control.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        bpy.ops.wm.open_mainfile(filepath=str(path))
        obj=bpy.data.objects[name]
        assert obj.nakladka_params.auto and obj.nakladka_params.show_sizes and obj.nakladka_params.upper==333
        assert addon._pending is None and not bpy.app.timers.is_registered(addon.flush_pending)
        legacy=Path(work)/"legacy.blend"
        source=f"""import bpy
bpy.ops.preferences.addon_install(filepath={str(ROOT/'builds/nakladka_v2_06_addon.zip')!r})
bpy.ops.preferences.addon_enable(module='nakladka_v2')
bpy.ops.nakladka.create()
bpy.context.active_object.nakladka_params.side='left'
bpy.ops.nakladka.update()
bpy.ops.wm.save_as_mainfile(filepath={str(legacy)!r})"""
        subprocess.run([bpy.app.binary_path,"-b","--factory-startup","--offline-mode","--python-exit-code","1","--python-expr",source],
                       env=dict(os.environ,BLENDER_USER_RESOURCES=str(Path(work)/"old_profile")),check=True)
        bpy.ops.wm.open_mainfile(filepath=str(legacy))
        old=bpy.context.active_object
        assert old.nakladka_params.side=="left" and not old.nakladka_params.manual_upper and not old.nakladka_params.auto
        vertices=[v.co[:] for v in old.data.vertices]
        assert bpy.ops.nakladka.update()=={"FINISHED"}
        np.testing.assert_array_equal(vertices,[v.co[:] for v in old.data.vertices])
    print("V207 checks",len(results),"cases; max wave",max(r[-2] for r in results),"C2 estimate",max(r[-1] for r in results))
