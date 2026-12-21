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
    for name in ("assembly.blend","copy.json"):
        target = Path.cwd()/name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(Path(previous)/name, target)
        expect("A input "+name, True, target.read_bytes() == (Path(previous)/name).read_bytes())
before = sorted(bpy.data.objects.keys())
if not previous:
    path = config/"nakladka"/"parts.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text('{"version":1,"templates":[]}')
install(package, "nakladka_d911")
addon = sys.modules["nakladka_d911"]
expect("registered", True, hasattr(bpy.types, "NAKD911_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0, uid=""):
    settings = bpy.context.scene.nakladka_d911

    def snapshot():
        return (settings.applied, [(link.uid, link.obj) for link in settings.links],
                [[tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects if o.type == "MESH"], [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd911.assembly(action=key, index=index, template_id=uid)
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
    return json.loads(bpy.context.scene.nakladka_d911.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d911.links}


def near(label, expected, actual):
    expected, actual = list(expected), list(actual)
    ok = all(abs(e-a) <= .0001 for e, a in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=expected, actual=actual, passed=ok, tolerance=.0001))
    assert ok, checks[-1]


def book(key,uid="",title="",path=None,reject=False):
    try:
        if key=="LOAD":
            result=bpy.ops.nakd911.load(uid=uid)
        else:
            result=bpy.ops.nakd911.book(action=key,uid=uid,title=title,filepath=str(Path(path).absolute()) if path else "")
    except RuntimeError:
        if not reject:
            raise
        result={"CANCELLED"}
    expect(key,True,("CANCELLED" if reject else "FINISHED") in result)


def loops():
    return addon.contours(bpy.context.scene,bpy.context.view_layer)


def choose(option=None):
    token=json.dumps(option) if option else ""
    expect("select",True,"FINISHED" in bpy.ops.nakd911.inspect(token=token))


def verify():
    from mathutils import Vector
    import math
    scene=bpy.context.scene
    p=scene.nakladka_d911
    root,groups=addon.tree.inspect(scene,state())
    expect("order",[r.uid for r in p.rows],[c[addon.tree.ROW] for c in root.children])
    expect("13 objects",13,len(objects()))
    expect("one tree",1,len([c for c in scene.collection.children if addon.tree.KEY in c]))
    for i,r in enumerate(p.rows,1):
        group=groups[r.uid]
        expect("prefix",True,group.name.startswith(f"{i:02} · "))
        expect("body then sides",[r.uid]+[v.uid for v in r.sides],[o[addon.TAG] for o in group.objects])
        for index,o in enumerate(group.objects):
            expect("object prefix",True,o.name.startswith(f"{index:02} · "))
            expect("private",True,tuple(o.users_collection)==(group,))
        for side in r.sides:
            expect("owner",r.uid,objects()[side.uid][addon.OWNER])
    a,b,c,d=p.rows
    scale=addon.scale_mm(scene)
    lock,collar,tube,base=[objects()[r.uid].matrix_world for r in p.rows]
    for high,low,L in ((lock,collar,40),(collar,tube,143),(tube,base,12)):
        near("contacts",high.translation*scale,(low@Vector((0,0,L/scale)))*scale)
    near("axes",tube.col[2][:3],collar.col[2][:3])
    near("vertical",base.col[2][:3],lock.col[2][:3])
    if c.beta==0:
        t=math.radians(c.alpha)
        near("center",(183*math.sin(t),0,12+183*math.cos(t)),(base.inverted()@lock.translation)*scale)
    for row,h,turn in ((b,30,b.twist),(c,9,0)):
        for i,v in enumerate(row.sides):
            obj=objects()[v.uid]
            xyz=[(tube.inverted()@(obj.matrix_world@pt.co))*scale for pt in obj.data.vertices[-128:]]
            t=math.radians(i*90+turn)
            near("screw "+v.uid,[24*math.cos(t),24*math.sin(t),h+(143 if row==b else 0)],
                 [sum(x)/128 for x in zip(*xyz)])
    expect("unknown",["unknown","unknown"],[state()["motion"],state()["realStatus"]])


runpy.run_path(script,init_globals=dict(bpy=bpy,addon=addon,expect=expect,action=action,save=save,
    objects=objects,state=state,book=book,verify=verify,extra=extra,choose=choose,loops=loops,near=near))
