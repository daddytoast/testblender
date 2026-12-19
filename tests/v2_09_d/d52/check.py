"""Blender entry point in a clean profile. Do not import from the project."""
import copy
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
    assert stored and all(c["passed"] is True and c["expected"] == c["actual"] for c in stored)


script, package = sys.argv[sys.argv.index("--")+1:]
expect("version", (5, 1, 2), bpy.app.version)
expect("build", "ec6e62d40fa9", bpy.app.build_hash.decode())
project = Path(script).parents[3]
expect("isolated sys.path", [], [p for p in sys.path if Path(p).resolve().is_relative_to(project)])
before = sorted(bpy.data.objects.keys())
install(package, "nakladka_d52")
addon = sys.modules["nakladka_d52"]
expect("registered", True, hasattr(bpy.types, "NAKD52_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0):
    settings = bpy.context.scene.nakladka_d52

    def snapshot():
        return (settings.applied, [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd52.assembly(action=key, index=index)
    except RuntimeError as exc:
        if not reject:
            raise
        print("Rejected", key, exc)
        result = {'CANCELLED'}
    expect(key, True, ('CANCELLED' if reject else 'FINISHED') in result)
    bpy.context.view_layer.update()
    if reject:
        expect("atomic refusal", True, prior == snapshot())


def state():
    return json.loads(bpy.context.scene.nakladka_d52.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d52.links}


def points(uid):
    scene = bpy.context.scene
    links = objects()
    inverse = links[state()["rows"][-1][0]].matrix_world.inverted()
    obj = links[uid]
    factor = 1000*scene.unit_settings.scale_length
    return [(inverse @ (obj.matrix_world @ v.co))*factor for v in obj.data.vertices]


def near(label, expected, actual):
    expect(label, list(expected), [round(x, 3) for x in actual])


def outer(uid, direction, expected):
    xyz = points(uid)
    projections = [sum(x*d for x, d in zip(v, direction)) for v in xyz]
    face = [v for v, dot in zip(xyz, projections) if max(projections)-dot < .001]
    expect("radial cap vertices", 128, len(face))
    near("outer center mm", expected, [sum(axis)/len(face) for axis in zip(*face)])


def box(uid, low, high):
    xyz = points(uid)
    expect("box vertices", 8, len(xyz))
    near("box low mm", low, [min(axis) for axis in zip(*xyz)])
    near("box high mm", high, [max(axis) for axis in zip(*xyz)])


def panel_commands():
    # Exercise the actual draw branches with the collapsible section expanded.
    from types import SimpleNamespace
    commands = []

    class Layout:
        enabled = True

        def row(self, **kw):
            return self

        column = box = row

        def panel(self, *args, **kw):
            return self, self

        def label(self, **kw):
            pass

        def prop(self, item, name, **kw):
            assert hasattr(item, name)

        def operator(self, name, **kw):
            assert name == "nakd52.assembly"
            op = SimpleNamespace()
            commands.append(op)
            return op

    addon.NAKD52_PT_shin.draw(SimpleNamespace(layout=Layout()), bpy.context)
    keys = [op.action for op in commands]
    for key in ("SIDE_ADD", "SIDE_SELECT", "SIDE_COPY", "SIDE_DROP", "UPDATE", "RESTORE"):
        expect("panel "+key, True, key in keys)
    expect("operator poll", True, bpy.ops.nakd52.assembly.poll())


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, action=action, save=save,
                                       objects=objects, state=state, outer=outer, box=box, near=near,
                                       points=points, panel_commands=panel_commands))
