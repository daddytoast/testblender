"""Run inside isolated Blender only."""
import sys
import resource
from pathlib import Path
from dataclasses import asdict, replace
from math import dist

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path.cwd()))
import bpy
from scripts.v2_09_b import bridge5, snapshot
from scripts.v2_09_b.codec import parse
from scripts.v2_09_c.l2 import adapter as a
from tests.v2_09_c.cases import fixture, M3, Pose, Binding

stage, folder = sys.argv[sys.argv.index("--")+1:]
root = Path(folder)
assert bpy.app.version == (5, 1, 2) and __debug__
f = fixture(third=6, selection=(M3,))
checks = {}


def expect(case, title, want, got, tol=None):
    ok = want == got if tol is None else dist(want, got) <= tol
    checks.setdefault(f"L2-{case:02}", []).append(dict(test=title, expected=want,
        actual=got, tolerance=tol, passed=ok))
    if not ok:
        raise AssertionError((case, title, want, got))


def reject(case, reason, operation):
    try:
        operation()
    except ValueError as exc:
        expect(case, "rejected", reason, str(exc))
    else:
        raise AssertionError(("expected rejection", reason))


def save(name, value):
    with (root/name).open("x") as stream:
        stream.write(value if isinstance(value, str) else snapshot.encode(value))


def persist(name, old, scene_input):
    # The complete static query is in result.inputs.
    save(name+".static.json", old.result)
    save(name+".proof.json", old.proof)
    save(name+".reader.json", old.records[0])
    save(name+".frame.json", asdict(old.registration))
    save(name+".c.json", old.c)
    save(name+".fixture.json", asdict(scene_input))


def reload():
    def text(k):
        return (Path(bpy.data.filepath).parent/("base."+k+".json")).read_text()
    assert text("fixture") == snapshot.encode(asdict(f))
    return a.Evidence(text("c"), text("static"), text("proof"), (text("reader"),),
                      bridge5.registration_loads(text("frame")))


def compare(case, label, old, live, c, b, model):
    got = a.check(old, live)
    expected = dict(**a.SCOPE, c=c, b5=b, modelStatus=model,
                    status="current" if c == b == "current" else "stale")
    expect(case, label, expected, got)


def measure(case, old, center, model):
    doc = parse(old.result)
    pair, = doc["pairs"]
    raw = pair["raw"]
    expect(case, "pair", ["static/2", "world", model, "unknown", "unknown"],
           [doc["algorithm"], pair["coordinate_scope"], raw["modelStatus"],
            pair["realStatus"], doc["motion"]])
    vertices = doc["inputs"]["second"][0]["shape"]["vertices"]
    ranges = [(min(axis), max(axis)) for axis in zip(*vertices)]
    expect(case, "reader size mm", [2]*3, [h-l for l,h in ranges], 1e-5)
    expect(case, "reader center mm", center, [(l+h)/2 for l,h in ranges], 1e-5)
    bounds = raw["g"]["bounds"]
    if model == "clear":
        for i, g in enumerate(bounds):
            expect(case, "g boundary "+str(i), [4], [g], 1e-5)
    else:
        expect(case, "g", [0,0], bounds)
        expect(case, "relation", "penetration", raw["relation"])
    w = raw["g"]["witness"]
    distance = dist(w["a"], w["b"])
    expect(case, "witness mm", [bounds[0]], [distance], 1e-8)


def create():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    vertices = [(x*.001,y*.001,z*.001) for z in (-1,1)
                for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    quads = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    faces = [t for i,j,k,l in quads for t in ((i,j,k),(i,k,l))]
    mesh = bpy.data.meshes.new("E cube")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Obstacle", mesh)
    obj["b5_id"], obj["revision"], obj["source"] = a.ID, 1, a.SOURCE
    scene.collection.objects.link(obj)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    base = a.export(a.capture(f))
    compare(1, "original", base, a.capture(f), "current", "current", "clear")
    proof = parse(base.records[0])["proof"]
    expect(1, "closed positive volume and scale", [True, True, 1000, 12],
           [proof["closed_edges"], proof["signed_mm3"] > 0, proof["k_mm_BU"], len(mesh.polygons)])
    measure(1, base, [0,0,0], "clear")
    persist("base", base, f)
    bpy.ops.wm.save_as_mainfile(filepath=str(root/"base.blend"))
    save("original.json", checks)

    moved = replace(f, joint=replace(f.joint, delta=Pose(t=(-5,.5,.25))))
    live = a.capture(moved)
    expect(2, "M3 center mm", (1,.5,.25), live.query.first[0].pose.t)
    expect(2, "reader fixed", True, base.records == live.records)
    compare(2, "old", base, live, "stale", "stale", "unknown")
    new = a.export(live)
    compare(2, "new", new, a.capture(moved), "current", "current", "penetration")
    measure(2, new, [0,0,0], "penetration")
    persist("delta", new, moved)

    revised = a.capture(replace(f, rev=2))
    compare(3, "revision only", base, revised, "stale", "current", "unknown")
    expect(3, "same B inputs", True, revised.query == a.capture(f).query)
    lost = replace(f, bindings=f.bindings[:2]+(Binding(M3,None,None),))
    missing = a.capture(lost)
    expect(3, "expected but unbound", dict(**a.SCOPE, expected=[a.KEY], c="stale",
           b5="not_run", status="unknown", modelStatus="unknown", reason="unknown binding"),
           a.check(base, missing))
    save("variants.json", dict(revised=parse(revised.c), unbound=parse(missing.c)))

    live = a.capture(f)
    for field in ("query", "records", "registration"):
        reject(4, "missing current "+field, lambda: a.check(base, replace(live, **{field: None})))
    bad = replace(live.registration, world_from_graph_mm=Pose(t=(30,0,0)))
    reject(4, "only explicitly co-registered origins and axes are supported",
           lambda: a.check(base, replace(live, registration=bad)))
    broken = snapshot.encode(dict(parse(base.proof), sha256="0"*64))
    reject(4, "bridge signature", lambda: a.check(replace(base, proof=broken), live))


def reopen():
    base = reload()
    compare(5, "fresh read", base, a.capture(f), "current", "current", "clear")
    obj = a.obstacle()
    original_name, selected = obj.name, obj.select_get()
    obj.name = "Renamed"
    obj.select_set(not selected)
    compare(5, "rename and selection", base, a.capture(f), "current", "current", "clear")
    obj.name = original_name
    obj.select_set(selected)
    duplicate = obj.copy()
    bpy.context.scene.collection.objects.link(duplicate)
    reject(5, "duplicate obstacle ID", lambda: a.capture(f))
    bpy.data.objects.remove(duplicate, do_unlink=True)
    obj["b5_id"] = "other"
    reject(5, "missing obstacle ID", lambda: a.capture(f))
    obj["b5_id"] = a.ID

    obj.location = (.005,.0005,.00025)
    live = a.capture(f)
    compare(6, "old", base, live, "current", "stale", "unknown")
    reject(6, "stand mismatch", lambda: a.check(base, replace(live, records=base.records)))
    new = a.export(live)
    compare(6, "new", new, a.capture(f), "current", "current", "penetration")
    measure(6, new, [5,.5,.25], "penetration")
    persist("object", new, f)


{"create":create, "reopen":reopen}[stage]()
save(stage+".json", dict(checks=checks, blender=bpy.app.version_string, build=bpy.app.build_hash.decode(), peak_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, **a.SCOPE))
print(stage, "PASS", list(checks))
