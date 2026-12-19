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


def measure(scene, diameter, length):
    bpy.context.view_layer.update()
    settings = scene.nakladka_d1
    obj = settings.tube
    expect("single tube", 1, sum(addon.TAG in o for o in scene.objects))
    expect("ID", settings.uid, obj[addon.TAG])
    expect("mesh parameters", [diameter, length], [obj.data["diameter_mm"], obj.data["length_mm"]])
    units = scene.unit_settings
    factor = 1000*units.scale_length if units.system != 'NONE' else 1000
    points = [tuple(x*factor for x in obj.matrix_world @ v.co) for v in obj.data.vertices]
    radii = [math.hypot(x, y) for x, y, z in points]
    ends = sorted({round(z, 4) for x, y, z in points})
    expect("world bases mm", [0, length], ends)
    expect("world diameters mm", [diameter]*2, [round(2*r, 4) for r in (min(radii), max(radii))])
    expect("cap normals", [-1, 1], [round(p.normal.z) for p in obj.data.polygons if len(p.vertices)>4])


def reject(label, operator):
    try:
        result = operator()
    except RuntimeError as exc:
        print(label, exc)
        result = {'CANCELLED'}
    expect(label, True, 'CANCELLED' in result)


def save(filename, uid):
    with Path(filename).open("x") as stream:
        json.dump(dict(checks=checks, uid=uid, build=bpy.app.build_hash.decode()), stream,
                  ensure_ascii=False, indent=2, allow_nan=False)


script, package, *legacy = sys.argv[sys.argv.index("--")+1:]
expect("version", (5, 1, 2), bpy.app.version)
expect("build", "ec6e62d40fa9", bpy.app.build_hash.decode())
project = Path(script).parents[2]
expect("isolated sys.path", [], [p for p in sys.path if Path(p).resolve().is_relative_to(project)])
before = sorted(bpy.data.objects.keys())
install(package, "nakladka_d1")
addon = sys.modules["nakladka_d1"]
expect("registered", True, hasattr(bpy.types, "NAKD1_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))
runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, measure=measure,
                                       reject=reject, save=save, install=install, legacy=legacy))
