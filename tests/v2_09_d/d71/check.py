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
    for name in ("parts.json", "assembly.blend"):
        target = config/"nakladka"/name if name == "parts.json" else Path.cwd()/name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(Path(previous)/name, target)
        expect("A input "+name, True, target.read_bytes() == (Path(previous)/name).read_bytes())
before = sorted(bpy.data.objects.keys())
install(package, "nakladka_d71")
addon = sys.modules["nakladka_d71"]
expect("registered", True, hasattr(bpy.types, "NAKD71_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def file_action(key, title="", uid="", reject=False):
    try:
        result = bpy.ops.nakd71.library(action=key, title=title, template_id=uid)
    except RuntimeError:
        if not reject:
            raise
        result = {'CANCELLED'}
    expect("library "+key, True, ('CANCELLED' if reject else 'FINISHED') in result)


def action(key, reject=False, index=0, uid=""):
    settings = bpy.context.scene.nakladka_d71

    def snapshot():
        return (settings.applied, [(link.uid, link.obj) for link in settings.links],
                [[tuple(v.co) for v in o.data.vertices] for o in bpy.context.scene.objects if o.type == "MESH"], [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd71.assembly(action=key, index=index, template_id=uid)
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
    return json.loads(bpy.context.scene.nakladka_d71.applied)


def objects():
    return {link.uid: link.obj for link in bpy.context.scene.nakladka_d71.links}


def near(label, expected, actual):
    expected, actual = list(expected), list(actual)
    ok = all(abs(e-a) <= .0001 for e, a in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=expected, actual=actual, passed=ok, tolerance=.0001))
    assert ok, checks[-1]


def measure(uid, boss):
    factor = bpy.context.scene.unit_settings.scale_length*1000
    inverse = objects()[uid].matrix_world.inverted()
    def vertices(key):
        obj = objects()[key]
        return [(inverse @ (obj.matrix_world @ v.co))*factor for v in obj.data.vertices]
    z = [v.z for v in vertices(uid)]
    face = sorted(v.x for v in vertices(boss))[-4:]
    near("length and four outer X vertices", [25.3,29,29,29,29], [max(z)-min(z),*face])


def panel_commands(warning=False, empty=False, query=""):
    # Exercise the actual draw branches with the collapsible section expanded.
    from types import SimpleNamespace
    commands, labels, fields = [], [], []

    class Layout:
        enabled = True

        def row(self, **kw):
            return self

        column = box = row

        def panel(self, *args, **kw):
            return self, self

        def label(self, **kw):
            labels.append(kw["text"])

        def prop(self, item, name, **kw):
            fields.append(name)
            assert hasattr(item, name)

        def operator(self, name, **kw):
            assert name in ("nakd71.assembly", "nakd71.library")
            op = SimpleNamespace()
            commands.append(op)
            return op

    bpy.context.window_manager.nakladka_d71_search = query
    addon.NAKD71_PT_shin.draw(SimpleNamespace(layout=Layout()), bpy.context)
    keys = [op.action for op in commands]
    expect("loss warning", warning, "Будет утрачен настроенный стык" in labels)
    for key in ("REFRESH", "RENAME", "DELETE", "INSERT_ABOVE"):
        expect("panel "+key, True, key in keys)
    for key in ("SAVE","INSERT_BELOW"):
        expect("panel "+key, not empty, key in keys)
    expect("search field", True, "nakladka_d71_search" in fields)
    if query:
        expect("filter", ["Адаптер №1"], [x for x in labels if x in ("Адаптер №1","Трубка")])
    bpy.context.window_manager.nakladka_d71_search = ""
    expect("operator poll", True, bpy.ops.nakd71.assembly.poll() and bpy.ops.nakd71.library.poll())


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, action=action, save=save,
                                       objects=objects, state=state, measure=measure, file_action=file_action,
                                       panel_commands=panel_commands))
