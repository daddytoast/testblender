"""OPT-01 launcher and the reopen/edit stage. Stage A never imports this file."""
from pathlib import Path
import json
import math
import os
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
OUT = Path("/home/dev/nakladka-catalogs/c2_l2/l2")
BLENDER = Path("/home/dev/apps/blender-5.1.2-linux-x64/blender")


def reopen():
    import bpy
    from mathutils import Vector
    from tests.v2_09_c.l2.c2_scene import (
        adapter, base, checks, cube, expect, geometry, mesh, parse, report, save,
    )

    previous = Path(os.environ["OPT01_PREVIOUS"])
    bpy.ops.wm.open_mainfile(filepath=str(previous/"far.blend"), load_ui=False, use_scripts=False)
    f = base()
    far = json.loads((previous/"far.json").read_text())
    old = far["series"]
    first = mesh.publish(f, old)
    expect("reopened status", ["current"]*3, [first[k] for k in ("c", "b5", "status")])
    expect("reopened control", "clear", first["control"]["modelStatus"])
    expect("all records", 3, first["verifiedRecords"])
    expect("reader after reopen", True, mesh.read_scene() == old["data"]["reader"])

    obj = adapter.obstacle()
    angle = math.radians(15)
    target = (40*math.cos(angle)+.4, 40*math.sin(angle)+.3, .25)
    inverse = obj.matrix_world.inverted()
    for vertex, world in zip(obj.data.vertices, cube(target), strict=True):
        vertex.co = inverse @ Vector(world)
    obj.data.update()
    bpy.context.view_layer.update()
    current = mesh.read_scene()
    geo = geometry(current, target)
    before = parse(old["data"]["reader"])
    after = parse(current)
    for key in ("owner", "world_BU", "mesh", "scene", "system", "scale", "source"):
        expect(key, before["inputs"][key], after["inputs"][key])
    expect("topology", before["proof"]["triangles_sha"], after["proof"]["triangles_sha"])
    expect("world vertices changed", True, geo["mmSha"] != far["geometry"]["mmSha"])
    stale = mesh.publish(f, old)
    expect("former zero and sweep", ["current", "stale", "stale", None, None],
           [stale[k] for k in ("c", "b5", "status", "control", "sweep")])
    expect("former control fully checked", 1, stale["bridgeChecks"])
    series = mesh.evaluate(f)
    expect("same C plan", old["data"]["plan"], series["data"]["plan"])
    expect("new reader", True, series["data"]["reader"] == current)
    view = mesh.publish(f, series)
    expect("new publication", ["current"]*3, [view[k] for k in ("c", "b5", "status")])
    sweep = view["sweep"]
    rows = {r["angleDeg"]: r for r in sweep["rows"]}
    expect("queue includes 15", True, 15 in sweep["anglesDeg"])
    for degrees in (-30, 0, 15, 30):
        expect(str(degrees)+" degrees", "penetration" if degrees == 15 else "clear", rows[degrees]["status"])
    expect("conflict retained", True, any(r["angleDeg"] == 15 for r in sweep["conflicts"]))
    expect("scope", [False, "unknown", "unknown"],
           [sweep[k] for k in ("allSamplesClear", "motion", "realStatus")])
    # The M3 center is interior to both solids. Test it against actual axis-aligned mesh bounds.
    center = (40*math.cos(angle), 40*math.sin(angle), 0)
    vertices = mesh.shell_reader.derive(after["inputs"])[1]
    margins = []
    for axis, x in zip(vertices.T, center):
        expect("axis-aligned cube faces", 2, len(set(axis)))
        margins.append(min(x-min(axis), max(axis)-x))
    expect("M3 center strictly inside MESH", True, bool(min(margins) > 0))
    expect("M3 center matches analytic pose", True, math.dist(center, rows[15]["centerMm"]) < 1e-8)
    save("near.json", dict(series=series, checks=checks, geometry=geo, interiorMarginsMm=margins,
                           reopened=report(first), stale=report(stale), publication=report(view)))


# Resolve each profile inside the OPT attempt, then replace the launcher with Blender.
LAUNCH = """
import os, sys
from pathlib import Path
for key in ('HOME','TMPDIR','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME',
            'XDG_STATE_HOME','XDG_RUNTIME_DIR','BLENDER_USER_RESOURCES'):
    path = Path.cwd()/key
    path.mkdir(mode=0o700)
    os.environ[key] = str(path)
os.execv(sys.argv[1], sys.argv[1:])
"""


def main():
    from scripts.opt01_runner import Runner, Step

    scene = HERE.with_name("c2_scene.py")
    sources = [scene, ROOT/"tests/v2_09_c/run_c2.py", ROOT/"scripts/opt01_runner.py",
               *sorted((ROOT/"scripts/v2_09_b").glob("*.py"))]
    sources.extend(ROOT/"scripts/v2_09_c"/name for name in (
        "sampling.py", "adaptive.py", "pose.py", "l2/adapter.py", "l2/adaptive_mesh.py"))
    flags = ("--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
             "--python-exit-code", "1", "-P")
    steps = []
    for name, script, outputs in (("A", scene, ("far.blend", "far.json")), ("B", HERE, ("near.json",))):
        command = (sys.executable, "-B", "-c", LAUNCH, str(BLENDER), *flags, str(script))
        dependencies = tuple(sources) if name == "A" else (*sources, HERE)
        steps.append(Step(name, command, dependencies, (BLENDER,), outputs, 180,
                          env={"OPENBLAS_NUM_THREADS": "1"}))
    runner = Runner(OUT, steps, blender=("5.1.2", "ec6e62d40fa9"))
    mode, = sys.argv[1:]
    result = runner.status() if mode == "status" else runner.run(mode)
    print(json.dumps(result))
    return int(result["state"] != "complete")


if __name__ == "__main__":
    if "-P" in sys.argv:
        reopen()
    else:
        raise SystemExit(main())
