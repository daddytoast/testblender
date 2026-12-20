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


script, package = sys.argv[sys.argv.index("--")+1:]
expect("version", (5, 1, 2), bpy.app.version)
expect("build", "ec6e62d40fa9", bpy.app.build_hash.decode())
project = Path(script).parents[3]
expect("isolated sys.path", [], [p for p in sys.path if Path(p).resolve().is_relative_to(project)])
config = Path(bpy.utils.user_resource('CONFIG', create=True)).resolve()
expect("isolated CONFIG", True, config.is_relative_to(Path.cwd()))
previous = os.environ.get("OPT01_PREVIOUS")
if previous:
    # OPT-01 fingerprints every declared A output for B. Work only on private copies.
    for name in ("main.json", "mixed.json", "one.json", "assembly.blend"):
        target = Path.cwd()/name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(Path(previous)/name, target)
        expect("A input "+name, True, target.read_bytes() == (Path(previous)/name).read_bytes())
before = sorted(bpy.data.objects.keys())
if not previous:
    path = config/"nakladka"/"parts.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text('{"version":1,"templates":[]}')
install(package, "nakladka_d73")
addon = sys.modules["nakladka_d73"]
expect("registered", True, hasattr(bpy.types, "NAKD73_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def file_action(key, title="", uid="", reject=False):
    try:
        result = bpy.ops.nakd73.library(action=key, title=title, template_id=uid)
    except RuntimeError:
        if not reject:
            raise
        result = {'CANCELLED'}
    expect("library "+key, True, ('CANCELLED' if reject else 'FINISHED') in result)


def action(key, reject=False, index=0, uid=""):
    settings = bpy.context.scene.nakladka_d73

    def snapshot():
        return (settings.applied, [(link.uid, link.obj) for link in settings.links],
                [[tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects if o.type == "MESH"], [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd73.assembly(action=key, index=index, template_id=uid)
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
    return json.loads(bpy.context.scene.nakladka_d73.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d73.links}


def near(label, expected, actual):
    expected, actual = list(expected), list(actual)
    ok = all(abs(e-a) <= .0001 for e, a in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=expected, actual=actual, passed=ok, tolerance=.0001))
    assert ok, checks[-1]


def measure(uid, d, h, below=False, reject=False):
    try:
        result = bpy.ops.nakd73.measure(uid=uid,diameter=d,length=h,below=below)
    except RuntimeError:
        if not reject:
            raise
        result = {'CANCELLED'}
    expect("measure "+uid, True, ('CANCELLED' if reject else 'FINISHED') in result)


def book(key,uid="",title="",path=None,reject=False):
    try:
        if key=="LOAD":
            result=bpy.ops.nakd73.load(uid=uid)
        else:
            result=bpy.ops.nakd73.book(action=key,uid=uid,title=title,filepath=str(Path(path).absolute()) if path else "")
    except RuntimeError:
        if not reject:
            raise
        result={"CANCELLED"}
    expect(key,True,("CANCELLED" if reject else "FINISHED") in result)


def verify():
    scene=bpy.context.scene
    p=scene.nakladka_d73
    sleeve,tube,base=p.rows
    boss=base.sides[0]
    button=sleeve.sides[0]
    expect("owners",[base.uid,sleeve.uid],[boss.owner,button.owner])
    expect("object owners",[base.uid,sleeve.uid],[objects()[v.uid][addon.OWNER] for v in (boss,button)])
    expect("profile",["TAPER",50,30,"BELOW"],[base.zones[1].shape,base.zones[1].top,base.zones[1].bottom,boss.support])
    expect("button",[8,10,7,90],[button.diameter,button.center,button.reach,button.angle])
    expect("unknown",["unknown"]*2,[state()["sides"][0][k] for k in ("stroke","fingerAccess")])
    expect("joints",[[tube.uid,sleeve.uid,10,0,-30,0],[base.uid,tube.uid,5,-3,30,0]],addon.joints(p))
    inv=objects()[base.uid].matrix_world.inverted()
    def vertices(uid):
        o=objects()[uid]
        return [(inv @ (o.matrix_world @ v.co))*(1000*scene.unit_settings.scale_length) for v in o.data.vertices]
    near("boss",[29]*4,sorted(v.x for v in vertices(boss.uid))[-4:])
    near("top",[53.660254,-3,129.5820323],[sum(a)/128 for a in zip(*vertices(sleeve.uid)[-128:])])
    near("button center",[53.660254,26,99.5820323],[sum(a)/128 for a in zip(*vertices(button.uid)[-128:])])
    near("length",[145.3],[state()["total"]])


def panel():
    from types import SimpleNamespace
    ops=[]
    class Layout:
        def row(self,**kw):
            return self
        column=box=row
        def panel(self,*args,**kw):
            return self,self
        def label(self,**kw):
            pass
        def prop(self,item,name,**kw):
            assert hasattr(item,name)
        def operator(self,name,**kw):
            op=SimpleNamespace(name=name)
            ops.append(op)
            return op
    wm=bpy.context.window_manager
    wm.nakladka_d73_filter="гОЛень"
    addon.NAKD73_PT_shin.draw(SimpleNamespace(layout=Layout()),bpy.context)
    expect("filtered",1,sum(op.name=="nakd73.load" for op in ops))
    expect("commands",sorted(addon.BOOK_ACTIONS),sorted(op.action for op in ops if op.name=="nakd73.book"))
    wm.nakladka_d73_filter=""
    expect("undo", [True,False],["UNDO" in op.bl_options for op in (addon.NAKD73_OT_load,addon.NAKD73_OT_book)])


runpy.run_path(script, init_globals=dict(bpy=bpy,addon=addon,expect=expect,action=action,save=save,
    objects=objects,state=state,measure=measure,file_action=file_action,panel=panel,near=near,book=book,verify=verify))
