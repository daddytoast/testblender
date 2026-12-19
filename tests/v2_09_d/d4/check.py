"""Blender entry point in a clean profile. Do not import from the project."""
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
    checks.append(dict(check=label, expected=expected, actual=actual, passed=expected == actual))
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


script, package = sys.argv[sys.argv.index("--")+1:]
expect("version", (5, 1, 2), bpy.app.version)
expect("build", "ec6e62d40fa9", bpy.app.build_hash.decode())
project = Path(script).parents[3]
expect("isolated sys.path", [], [p for p in sys.path if Path(p).resolve().is_relative_to(project)])
before = sorted(bpy.data.objects.keys())
install(package, "nakladka_d4")
addon = sys.modules["nakladka_d4"]
expect("registered", True, hasattr(bpy.types, "NAKD4_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0):
    settings = bpy.context.scene.nakladka_d4

    def snapshot():
        return (settings.applied, [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd4.assembly(action=key, index=index)
    except RuntimeError as exc:
        if not reject:
            raise
        print("Rejected", key, exc)
        result = {'CANCELLED'}
    expect(key, True, ('CANCELLED' if reject else 'FINISHED') in result)
    bpy.context.view_layer.update()
    if reject:
        expect("atomic refusal", True, prior == snapshot())


def measure(boundaries, diameters, ids):
    scene = bpy.context.scene
    p = scene.nakladka_d4
    state = json.loads(p.applied)
    objects = {link.uid: link.obj for link in p.links}
    expect("applied order", ids, [r[0] for r in state["rows"]])
    expect("unique ids", len(ids), len(set(ids)))
    expect("objects", len(ids), sum(addon.TAG in o for o in scene.objects))
    inverse = objects[ids[-1]].matrix_world.inverted()
    factor = 1000*scene.unit_settings.scale_length
    ends = []
    for i, uid in enumerate(reversed(ids)):
        obj = objects[uid]
        expect("object and mesh binding", [uid, uid], [obj[addon.TAG], obj.data[addon.TAG]])
        points = [(inverse @ (obj.matrix_world @ v.co))*factor for v in obj.data.vertices]
        radii = [math.hypot(v.x, v.y) for v in points]
        expect("diameter mm", [diameters[i]]*2, [round(2*r, 3) for r in (min(radii), max(radii))])
        actual = sorted({round(v.z, 3) for v in points})
        expect("span mm", boundaries[i:i+2], actual)
        ends.append(actual)
    expect("common boundaries", [end[1] for end in ends[:-1]], [end[0] for end in ends[1:]])
    expect("world length mm", boundaries[-1], ends[-1][1]-ends[0][0])
    expect("applied length mm", boundaries[-1], state["total"])
    return objects


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, measure=measure,
                                       action=action, save=save))
