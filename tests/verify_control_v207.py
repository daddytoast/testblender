"""Run via Blender 5.1.2 -b --factory-startup --offline-mode with isolated BLENDER_USER_RESOURCES."""
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch

import bpy
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
PACKAGE=ROOT/"builds/nakladka_v2_07_addon.zip"
MODULE="nakladka_v2"


def check():
    assert bpy.app.version==(5,1,2)
    if not os.environ.get("BLENDER_USER_RESOURCES"):
        raise RuntimeError("Укажите отдельный временный BLENDER_USER_RESOURCES для теста установки.")
    with ZipFile(PACKAGE) as z:
        assert z.testzip() is None
        for path in z.namelist():
            assert z.read(path)==(ROOT/"addons/v2_07"/path).read_bytes()
    assert bpy.ops.preferences.addon_install(filepath=str(PACKAGE))=={"FINISHED"}
    assert bpy.ops.preferences.addon_enable(module=MODULE)=={"FINISHED"}
    import nakladka_v2 as addon
    assert Path(addon.__file__).resolve().is_relative_to(Path(os.environ["BLENDER_USER_RESOURCES"]).resolve())
    assert hasattr(bpy.types,"NAKLADKA_PT_main")
    # Independent reference, loaded after the package from the previous project stage.
    sys.path.insert(0,str(ROOT/"scripts"))
    from calf_adaptive import AdaptiveCalf
    from calf_parametric import CASES

    scene=bpy.context.scene
    cube=bpy.data.objects["Cube"]
    cube_data=cube.data
    cube_matrix=cube.matrix_world.copy()
    initial_objs=len(bpy.data.objects)
    initial_meshes=len(bpy.data.meshes)
    def measured(obj):
        count=len(obj.data.vertices)
        xyz=np.empty(3*count,dtype=np.float32)
        obj.data.vertices.foreach_get("co",xyz)
        return xyz.reshape(-1,96,3).astype(float)

    def inputs(params,args,reference="C"):
        for key,value in zip(addon.VALUES,(*args,reference)):
            setattr(params,key,value)

    def timed(op):
        start=time.perf_counter()
        assert op()=={"FINISHED"}
        return 1000*(time.perf_counter()-start)

    create_ms=timed(bpy.ops.nakladka.create)
    obj=bpy.context.active_object
    assert not bpy.ops.nakladka.create.poll()
    assert obj!=cube and obj.get(addon.MARK)
    obj.name="Моя правая голень"
    obj["пометка"]="сохранить"
    obj.location=(2,3,4)
    obj.rotation_euler=(.3,-.4,.15)
    for name in ("Серый","Вставка"):
        obj.data.materials.append(bpy.data.materials.new(name))
    obj.material_slots[0].link="OBJECT"
    obj.material_slots[0].material=bpy.data.materials["Серый"]
    obj.data.polygons[0].material_index=1
    bpy.context.view_layer.update()
    placement=obj.matrix_world.copy()
    timings=[]
    worst=np.zeros(4)
    mirror={}
    max_delta=0.
    for ref,case in [("C",k) for k in CASES]+[("D","reference")]:
        _,*args=CASES[case]
        inputs(obj.nakladka_params,args,ref)
        timings.append(timed(bpy.ops.nakladka.update))
        assert bpy.context.active_object==obj and obj.matrix_world==placement
        assert obj["пометка"]=="сохранить" and obj.material_slots[0].material.name=="Серый"
        assert obj.material_slots[0].link=="OBJECT" and obj.data.polygons[0].material_index==1
        assert len(bpy.data.objects)==initial_objs+1 and len(bpy.data.meshes)==initial_meshes+1
        physical=measured(obj)*1000
        delta=np.linalg.norm(physical-AdaptiveCalf(*args,reference=ref).grid(),axis=2).max()
        max_delta=max(max_delta,delta)
        assert delta<.0002,(case,delta)
        depth=-physical[:,0,2]
        p=np.linalg.norm(np.roll(physical,-1,axis=1)-physical,axis=2).sum(axis=1)
        actual=np.array([depth[-1]-depth[0],p[-1],max(p),depth[p.argmax()]])
        np.testing.assert_allclose(actual,list(obj["nakladka_measured_mm"])[:4],rtol=0,atol=.0002)
        worst=np.maximum(worst,abs(actual-args[:4]))
        assert np.all(worst<=[.1,.5,.5,1])
        if ref=="C" and case in ("reference","left"):
            mirror[case]=physical
    np.testing.assert_allclose(mirror["left"],mirror["reference"][:,(-np.arange(96))%96]*[-1,1,1],rtol=0,atol=.0001)

    # Convert in a nondefault scene and under a nonuniform object scale.
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=.001
    obj.scale=(.5,2,1.3)
    bpy.context.view_layer.update()
    placement=obj.matrix_world.copy()
    timed(bpy.ops.nakladka.update)
    assert obj.matrix_world==placement
    scaled=measured(obj)@np.array(placement.to_3x3()).T
    assert abs(np.linalg.norm(np.roll(scaled[-1],-1,axis=0)-scaled[-1],axis=1).sum()-220)<.5
    assert cube.matrix_world==cube_matrix and cube.data==cube_data
    assert scene.unit_settings.system=="METRIC" and abs(scene.unit_settings.scale_length-.001)<1e-8

    current=obj.data
    before=list(obj["nakladka_measured_mm"])
    def failed_commit(target,params,measured):
        target["nakladka_measured_mm"]=[0.,0.,0.,0.]
        raise RuntimeError("Искусственная ошибка записи")
    with patch.object(addon,"store_result",failed_commit):
        assert bpy.ops.nakladka.update()=={"CANCELLED"}
    assert obj.data==current and list(obj["nakladka_measured_mm"])==before
    assert len(bpy.data.meshes)==initial_meshes+1
    for field,value in [("length",-2),("lower",400),("peak",350)]:
        previous=getattr(obj.nakladka_params,field)
        setattr(obj.nakladka_params,field,value)
        assert bpy.ops.nakladka.update()=={"CANCELLED"} and obj.data==current
        setattr(obj.nakladka_params,field,previous)
    for value in (float("nan"),float("inf")):
        try:
            addon.AdaptiveCalf(value,220,360,105,"right")
        except ValueError:
            pass
        else:
            raise AssertionError(value)
    try:
        addon.AdaptiveCalf(350,220,360,105,"other")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid side")
    obj.nakladka_params.peak=160
    assert addon.outside(obj.nakladka_params)
    timed(bpy.ops.nakladka.update)
    assert abs(obj["nakladka_measured_mm"][3]-160)<1
    assert bpy.ops.nakladka.reset()=={"FINISHED"}
    assert obj["nakladka_measured_mm"][3]>159 and obj.nakladka_params.peak==105
    assert obj["nakladka_built_inputs"]!=addon.input_record(obj.nakladka_params)
    obj.nakladka_params.reference="D"
    obj.nakladka_params.side="left"
    timed(bpy.ops.nakladka.update)
    old_name=obj.name
    with tempfile.TemporaryDirectory() as tmp:
        path=str(Path(tmp)/"проверка.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path)=={"FINISHED"}
        assert bpy.ops.wm.open_mainfile(filepath=path)=={"FINISHED"}
        obj=bpy.data.objects[old_name]
        assert obj.nakladka_params.reference=="D" and obj.nakladka_params.side=="left"
        assert obj["nakladka_built_inputs"]==addon.input_record(obj.nakladka_params)
        assert obj["пометка"]=="сохранить" and obj.matrix_world==placement
        timed(bpy.ops.nakladka.update)
        # Background mode has no UI event loop. Make explicit undo checkpoints.
        bpy.context.preferences.edit.use_global_undo=True
        bpy.ops.ed.undo_push(message="До изменения")
        obj.nakladka_params.length=380
        timed(bpy.ops.nakladka.update)
        bpy.ops.ed.undo_push(message="После изменения")
        assert bpy.ops.ed.undo()=={"FINISHED"}
        assert abs(bpy.data.objects[old_name]["nakladka_measured_mm"][0]-350)<.1
        assert bpy.ops.ed.redo()=={"FINISHED"}
        assert abs(bpy.data.objects[old_name]["nakladka_measured_mm"][0]-380)<.1
    assert bpy.ops.preferences.addon_disable(module=MODULE)=={"FINISHED"}
    assert addon._draw_handle is None and all(addon.cancel_for_history not in h for h in (bpy.app.handlers.load_pre,bpy.app.handlers.undo_pre,bpy.app.handlers.redo_pre))
    assert not hasattr(bpy.types.Object,"nakladka_params") and not hasattr(bpy.types,"NAKLADKA_PT_main")
    assert bpy.data.objects[old_name].data.polygons
    assert bpy.ops.preferences.addon_enable(module=MODULE)=={"FINISHED"}
    assert bpy.data.objects[old_name].nakladka_params.length==380
    timed(bpy.ops.nakladka.update)
    sys.path.insert(0,str(Path(__file__).parent))
    from control_v207_checks import extended
    extended(addon,bpy.data.objects[old_name])
    print("PASS install, register, 8 cases, C/D, scale, materials, isolation, errors, persistence, undo/redo, unregister")
    print("TIMINGS ms create / update min median max",create_ms,min(timings),statistics.median(timings),max(timings))
    print("ERROR mm max coordinate distance",max_delta,"dimensions",worst.tolist())


if __name__=="__main__":
    check()
