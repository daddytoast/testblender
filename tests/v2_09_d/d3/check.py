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
install(package, "nakladka_d3")
addon = sys.modules["nakladka_d3"]
expect("registered", True, hasattr(bpy.types, "NAKD3_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False):
    settings = bpy.context.scene.nakladka_d3

    def snapshot():
        return (settings.applied, [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd3.assembly(action=key)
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
    p = scene.nakladka_d3
    state = json.loads(p.applied)
    factor = 1000*scene.unit_settings.scale_length
    expect("three parts", 3, sum(addon.TAG in o for o in scene.objects))
    expect("stored ids", ids, state["ids"])
    expect("three unique ids", 3, len(set(ids.values())))
    inverse = p.adapter.matrix_world.inverted()
    colors = set()
    ends = []
    for index, role in enumerate(("adapter", "tube", "sleeve")):
        obj = getattr(p, role)
        expect(role+" binding", [role, ids[role]], [obj[addon.ROLE], obj[addon.TAG]])
        colors.add(tuple(obj.active_material.diffuse_color))
        points = [(inverse @ (obj.matrix_world @ v.co))*factor for v in obj.data.vertices]
        radii = [math.hypot(v.x, v.y) for v in points]
        expect(role+" diameter mm", [diameters[index]]*2, [round(2*r, 3) for r in (min(radii), max(radii))])
        actual = sorted({round(v.z, 3) for v in points})
        expect(role+" visible span mm", boundaries[index:index+2], actual)
        ends.append(actual)
    expect("three colors", 3, len(colors))
    expect("common boundaries", [ends[0][1], ends[1][1]], [ends[1][0], ends[2][0]])
    expect("measured length mm", boundaries[-1], ends[-1][1]-ends[0][0])
    expect("applied length mm", boundaries[-1], state["total"])


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, measure=measure,
                                       action=action, save=save))
