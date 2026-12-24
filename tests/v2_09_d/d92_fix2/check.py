"""Blender entry point in a clean profile. Do not import from the project."""
import copy
import shutil
import json
import math
import os
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
import bpy

checks = []


def expect(label, expected, actual):
    checks.append(dict(check=label, expected=copy.deepcopy(expected), actual=copy.deepcopy(actual), passed=expected == actual))
    if expected != actual:
        raise AssertionError(checks[-1])


def install(path, module):
    expect(module+" install", True, 'FINISHED' in bpy.ops.preferences.addon_install(filepath=path))
    expect(module+" enable", True, 'FINISHED' in bpy.ops.preferences.addon_enable(module=module))
    expect(module+" isolated", True, Path(sys.modules[module].__file__).resolve().is_relative_to(Path.cwd()))


def save(filename, uid):
    with Path(filename).open("x") as stream:
        json.dump(dict(checks=checks, uid=uid, build=bpy.app.build_hash.decode()), stream,
                  ensure_ascii=False, indent=2, allow_nan=False)


    stored = json.loads(Path(filename).read_text())["checks"]
    assert stored and all(c["passed"] is True and (
        all(abs(x-y) <= c["tolerance"] for x,y in zip(c["expected"], c["actual"], strict=True))
        if "tolerance" in c else c["expected"] == c["actual"]) for c in stored)


script, package, *extra = sys.argv[sys.argv.index("--")+1:]
expect("version", (5, 1, 2), bpy.app.version)
expect("build", "ec6e62d40fa9", bpy.app.build_hash.decode())
project = Path(script).parents[3]
expect("isolated sys.path", [], [p for p in sys.path if Path(p).resolve().is_relative_to(project)])
config = Path(bpy.utils.user_resource('CONFIG', create=True)).resolve()
expect("isolated CONFIG", True, config.is_relative_to(Path.cwd()))
previous = os.environ.get("OPT01_PREVIOUS")
if previous:
    # OPT-01 fingerprints every declared A output for B. Work only on private copies.
    for name in ("assembly.blend",):
        target = Path.cwd()/name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(Path(previous)/name, target)
        expect("A input "+name, True, target.read_bytes() == (Path(previous)/name).read_bytes())
before = sorted(bpy.data.objects.keys())
if not previous:
    path = config/"nakladka"/"parts.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text('{"version":1,"templates":[]}')
install(package, "nakladka_d92_fix2")
addon = sys.modules["nakladka_d92_fix2"]
expect("registered", True, hasattr(bpy.types, "NAKD92_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0, uid=""):
    settings = bpy.context.scene.nakladka_d92

    def snapshot():
        return (settings.applied, [(link.uid, link.obj) for link in settings.links],
                [[tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects if o.type == "MESH"], [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd92.assembly(action=key, index=index, template_id=uid)
    except RuntimeError as exc:
        if not reject:
            raise
        print("Rejected", key, exc)
        result = {'CANCELLED'}
    expect(key, True, ('CANCELLED' if reject else 'FINISHED') in result)
    bpy.context.view_layer.update()
    if reject or key.startswith("INSERT_"):
        expect("scene unchanged", True, prior == snapshot())


def state():
    return json.loads(bpy.context.scene.nakladka_d92.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d92.links}


def near(label, expected, actual):
    expected, actual = list(expected), list(actual)
    ok = all(abs(e-a) <= .0001 for e, a in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=expected, actual=actual, passed=ok, tolerance=.0001))
    assert ok, checks[-1]


def book(key,uid="",title="",path=None,reject=False):
    try:
        if key=="LOAD":
            result=bpy.ops.nakd92.load(uid=uid)
        else:
            result=bpy.ops.nakd92.book(action=key,uid=uid,title=title,filepath=str(Path(path).absolute()) if path else "")
    except RuntimeError:
        if not reject:
            raise
        result={"CANCELLED"}
    expect(key,True,("CANCELLED" if reject else "FINISHED") in result)


def loops():
    return addon.contours(bpy.context.scene,bpy.context.view_layer)


def choose(option=None):
    token=json.dumps(option) if option else ""
    expect("select",True,"FINISHED" in bpy.ops.nakd92.inspect(token=token))


def sync():
    addon.rig.tick()
    bpy.context.view_layer.update()
    note=bpy.context.scene.nakladka_d92.sync_note
    expect("sync","",note)


def verify():
    from mathutils import Vector
    scene=bpy.context.scene
    p=scene.nakladka_d92
    r=p.controller
    rig=addon.rig
    bones=r.pose.bones
    expect("single armature",1,sum(o.type=="ARMATURE" for o in scene.objects))
    expect("controller count",5,len(bones))
    expect("no controller meshes",13,len(objects()))
    expect("unit scales",True,all(tuple(o.scale)==(1,1,1) for o in objects().values()))
    expect("unknown",["unknown","unknown"],[state()["motion"],state()["realStatus"]])
    for name,i in ((rig.LOW,2),(rig.SEAT,1),(rig.HIGH,0),(rig.LOCK,0)):
        world=r.matrix_world@bones[name].matrix
        body=objects()[p.rows[i].uid].matrix_world
        near("pivot "+name,body.translation,world.translation)
        near("axis "+name,body.col[2][:3],world.col[2][:3])
    tube=objects()[p.rows[2].uid]
    length=bones[rig.LENGTH]
    near("end of tube",objects()[p.rows[1].uid].matrix_world.translation,r.matrix_world@length.tail)
    near("top of receiver",tube.matrix_world@Vector((0,0,23)),r.matrix_world@length.head)
    lock=p.rows[0]
    btn=objects()[lock.sides[0].uid]
    coords=[btn.matrix_world@v.co for v in btn.data.vertices[-128:]]
    near("button follows lock",objects()[lock.uid].matrix_world@Vector((0,-34,21)),
         [sum(a)/128 for a in zip(*coords)])
    for row in p.rows[1:3]:
        for side in row.sides:
            obj=objects()[side.uid]
            expect("screw follows owner",True,obj.matrix_world==objects()[row.uid].matrix_world and obj[addon.OWNER]==row.uid)
    expect("current contours",True,len(loops())>0)


runpy.run_path(script,init_globals=dict(bpy=bpy,addon=addon,expect=expect,action=action,save=save,
    objects=objects,state=state,book=book,verify=verify,extra=extra,loops=loops,near=near,sync=sync))
