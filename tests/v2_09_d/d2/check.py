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
install(package, "nakladka_d2")
addon = sys.modules["nakladka_d2"]
expect("registered", True, hasattr(bpy.types, "NAKD2_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))
def action(key, reject=False):
    settings = bpy.context.scene.nakladka_d2

    def snapshot():
        return (settings.applied, [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd2.assembly(action=key)
    except RuntimeError as exc:
        if not reject:
            raise
        print("Rejected", key, exc)
        result = {'CANCELLED'}
    expect(key, True, ('CANCELLED' if reject else 'FINISHED') in result)
    bpy.context.view_layer.update()
    if reject:
        expect("atomic refusal", True, prior == snapshot())


def measure(length, depth):
    scene = bpy.context.scene
    p = scene.nakladka_d2
    state = json.loads(p.applied)
    factor = 1000*scene.unit_settings.scale_length
    expect("applied mm", [30, length, 44, 40, 30, depth], state["values"])
    expect("open and total", [length-depth, length-depth+40], [state["offset"], state["offset"]+40])
    expect("two parts", 2, sum(addon.TAG in o for o in scene.objects))
    expect("colors", True, tuple(p.tube.active_material.diffuse_color) != tuple(p.sleeve.active_material.diffuse_color))
    for role, diameter, low, high in (("tube", 30, 0, length), ("sleeve", 44, length-depth, length-depth+40)):
        obj = getattr(p, role)
        expect(role+" id", state[role], obj[addon.TAG])
        world = [obj.matrix_world @ v.co for v in obj.data.vertices]
        inverse = p.tube.matrix_world.inverted()
        points = [(inverse @ w)*factor for w in world]
        radii = [math.hypot(v.x, v.y) for v in points]
        expect(role+" diameter mm", [diameter]*2, [round(2*r, 3) for r in (min(radii), max(radii))])
        expect(role+" bases mm", [low, high], sorted({round(v.z, 3) for v in points}))


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, measure=measure,
                                       action=action, save=save))
