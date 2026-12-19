from pathlib import Path

scene = bpy.context.scene
settings = scene.nakladka_d1
ops = bpy.ops.nakd1
expect("defaults", (30, 100), (settings.diameter, settings.length))
foreign = bpy.context.active_object
foreign_mesh = foreign.data
original = [tuple(v.co) for v in foreign_mesh.vertices]
scene.unit_settings.system = 'METRIC'
for scale in (1, .001):
    scene.unit_settings.scale_length = scale
    settings.diameter, settings.length = 30, 100
    expect("add", True, 'FINISHED' in ops.add())
    obj = settings.tube
    uid = settings.uid
    expect("new id", True, bool(uid))
    measure(scene, 30, 100)
    reject("duplicate add", ops.add)
    obj.name = "Переименовано"
    settings.diameter, settings.length = 32, 120
    expect("update", True, 'FINISHED' in ops.update())
    expect("same tube", True, settings.tube == obj and uid == settings.uid)
    measure(scene, 32, 120)
    expect("units", ('METRIC', round(scale, 5)), (scene.unit_settings.system, round(scene.unit_settings.scale_length, 5)))
    if scale == 1:
        expect("remove", True, 'FINISHED' in ops.remove())

mesh = obj.data
for key, value in (("diameter", 0), ("length", -2), ("length", float("nan")), ("diameter", float("inf"))):
    setattr(settings, key, value)
    reject("invalid "+key+" "+str(value), ops.update)
    expect("preserved mesh", True, obj.data == mesh)
    settings.diameter, settings.length = 32, 120

copy = obj.copy()
copy.data = mesh.copy()
scene.collection.objects.link(copy)
reject("conflicting ID", ops.update)
reject("conflicting ID removal", ops.remove)
expect("conflict intact", True, obj.data == mesh and copy in scene.objects[:])
bpy.data.objects.remove(copy, do_unlink=True)
shared = bpy.data.objects.new("Shared", mesh)
scene.collection.objects.link(shared)
reject("shared mesh update", ops.update)
reject("shared mesh removal", ops.remove)
bpy.data.objects.remove(shared, do_unlink=True)
settings.tube = None
reject("lost binding", ops.update)
settings.tube = obj
obj.scale.x = 2
reject("nonrigid transform", ops.update)
obj.scale.x = 1
expect("foreign object intact", True, foreign.data == foreign_mesh and original == [tuple(v.co) for v in foreign_mesh.vertices])
measure(scene, 32, 120)
expect("save", True, 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"tube.blend")))
save("a.json", uid)
