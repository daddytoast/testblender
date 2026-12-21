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
install(package, "nakladka_d82")
addon = sys.modules["nakladka_d82"]
expect("registered", True, hasattr(bpy.types, "NAKD82_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0, uid=""):
    settings = bpy.context.scene.nakladka_d82

    def snapshot():
        return (settings.applied, [(link.uid, link.obj) for link in settings.links],
                [[tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects if o.type == "MESH"], [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd82.assembly(action=key, index=index, template_id=uid)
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
    return json.loads(bpy.context.scene.nakladka_d82.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d82.links}


def near(label, expected, actual):
    expected, actual = list(expected), list(actual)
    ok = all(abs(e-a) <= .0001 for e, a in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=expected, actual=actual, passed=ok, tolerance=.0001))
    assert ok, checks[-1]


def book(key,uid="",title="",path=None,reject=False):
    try:
        if key=="LOAD":
            result=bpy.ops.nakd82.load(uid=uid)
        else:
            result=bpy.ops.nakd82.book(action=key,uid=uid,title=title,filepath=str(Path(path).absolute()) if path else "")
    except RuntimeError:
        if not reject:
            raise
        result={"CANCELLED"}
    expect(key,True,("CANCELLED" if reject else "FINISHED") in result)


def verify(hidden=False):
    from types import SimpleNamespace
    scene=bpy.context.scene
    result,reason=addon.current_bands(scene,state())
    labels=[]
    class Layout:
        def panel(self,*args,**kw):
            return self,self
        def label(self,text,**kw):
            labels.append(text)
        def box(self):
            return self
    addon.draw_bands(Layout(),scene,state())
    expect("visibility",not hidden,any("длина " in line for line in labels))
    if hidden:
        expect("hidden with reason",True,result is None and bool(reason) and reason in labels)
        return
    expect("warning",True,"Крепление и столкновения не проверены" in labels)
    expect("button",True,any("доступ пальца" in x for x in labels))
    expect("statuses",["unknown","unknown"],[state()["motion"],state()["realStatus"]])
    for row,want in zip(scene.nakladka_d82.rows,([[0,6,44],[14,40,44]],[[0,80,30]],[[0,5.1,60],[17.3,25.3,30]]),strict=True):
        item=result[row.uid]
        expect("reference only","requires_clarification",item["status"])
        near("intervals mm",sum(want,[]),sum(item["intervals"],[]))


    expect("axial labels",True,all(any(s in line for line in labels) for s in ("Вне проекций","Перекрытие по оси")))
    for row in scene.nakladka_d82.rows:
        uid=row.uid
        matrix=objects()[uid].matrix_world
        axis=matrix.to_3x3().col[2].normalized()
        sources=result[uid]["sources"]
        others={k:o for k,o in objects().items() if k!=uid and o.get(addon.OWNER)!=uid}
        expect("all other objects",sorted(others),sorted(sources))
        for key,obj in others.items():
            z=[((obj.matrix_world @ v.co)-matrix.translation).dot(axis)*addon.scale_mm(scene)
               for v in obj.data.vertices]
            low,high=sources[key]
            expect("mesh covered "+obj.name,True,low<=min(z)+.0001 and max(z)<=high+.0001)
    sleeve,tube,base=scene.nakladka_d82.rows
    if tube.alpha==30:
        import math
        near("tube below sleeve",[69],[result[tube.uid]["sources"][sleeve.uid][0]])
        near("tube outside",[12-4*math.sqrt(3),69],result[tube.uid]["segments"][0]["outside"][0])
        near("tube above adapter",[17.8],[result[base.uid]["sources"][tube.uid][0]])
        near("adapter outside",[17.3,17.8],result[base.uid]["segments"][1]["outside"][0])


runpy.run_path(script,init_globals=dict(bpy=bpy,addon=addon,expect=expect,action=action,save=save,
    objects=objects,state=state,book=book,verify=verify,extra=extra))
