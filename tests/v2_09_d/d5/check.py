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
install(package, "nakladka_d5")
addon = sys.modules["nakladka_d5"]
expect("registered", True, hasattr(bpy.types, "NAKD5_PT_shin"))
expect("no automatic creation", before, sorted(bpy.data.objects.keys()))


def action(key, reject=False, index=0):
    settings = bpy.context.scene.nakladka_d5

    def snapshot():
        return (settings.applied, [(o.name, o.data, tuple(tuple(r) for r in o.matrix_world))
                                  for o in bpy.context.scene.objects])

    bpy.context.view_layer.update()
    prior = snapshot()
    try:
        result = bpy.ops.nakd5.assembly(action=key, index=index)
    except RuntimeError as exc:
        if not reject:
            raise
        print("Rejected", key, exc)
        result = {'CANCELLED'}
    expect(key, True, ('CANCELLED' if reject else 'FINISHED') in result)
    bpy.context.view_layer.update()
    if reject:
        expect("atomic refusal", True, prior == snapshot())


def topology(obj, expected, factor):
    from collections import defaultdict
    mesh = obj.data
    coords = [v.co*factor for v in mesh.vertices]
    edges = defaultdict(list)
    neighbors = defaultdict(set)
    caps = []
    volume = 0
    for polygon in mesh.polygons:
        face = list(polygon.vertices)
        if len(face) == 128:
            caps.append(round(coords[face[0]].z, 3))
        else:
            assert len(face) == 4
        for a, b in zip(face, face[1:]+face[:1]):
            edges[tuple(sorted((a, b)))].append((a, b))
            neighbors[a].add(b)
            neighbors[b].add(a)
        a = coords[face[0]]
        for j in range(1, len(face)-1):
            b, c = coords[face[j]], coords[face[j+1]]
            assert (b-a).cross(c-a).length > 0
            volume += a.dot(b.cross(c))/6
    expect("only exterior caps", [0, expected[-1][0]-expected[0][0]], sorted(caps))
    expect("opposite edge uses", True, len(edges) == len(mesh.edges) and
           all(len(e) == 2 and e[0] == e[1][::-1] for e in edges.values()))
    seen, pending = set(), [0]
    while pending:
        v = pending.pop()
        if v not in seen:
            seen.add(v)
            pending.extend(neighbors[v]-seen)
    expect("connected and unique", True, len(seen) == len(coords) == len(set(map(tuple, coords))))
    # Integrate each polygonal frustum. Equal heights contribute zero at a shoulder.
    reference = 128*math.sin(math.tau/128)/24 * sum(
        (z2-z1)*(d1*d1+d1*d2+d2*d2) for (z1,d1),(z2,d2) in zip(expected, expected[1:]))
    passed = volume > 0 and math.isclose(volume, reference, rel_tol=2e-6)
    checks.append(dict(check="signed volume mm3", expected=reference, actual=volume,
                       relativeTolerance=2e-6, passed=passed))
    assert passed, checks[-1]


def measure(ids, profiles, total):
    scene = bpy.context.scene
    p = scene.nakladka_d5
    state = json.loads(p.applied)
    objects = {link.uid: link.obj for link in p.links}
    expect("applied order", ids, [r[0] for r in state["rows"]])
    expect("objects", len(ids), sum(addon.TAG in o for o in scene.objects))
    expect("applied total", total, state["total"])
    inverse = objects[ids[-1]].matrix_world.inverted()
    factor = 1000*scene.unit_settings.scale_length
    all_z = []
    for uid, expected in zip(reversed(ids), profiles, strict=True):
        obj = objects[uid]
        expect("object and mesh binding", [uid, uid], [obj[addon.TAG], obj.data[addon.TAG]])
        coords = [(inverse @ (obj.matrix_world @ v.co))*factor for v in obj.data.vertices]
        expect("vertex count", 128*len(expected), len(coords))
        actual = []
        for i in range(0, len(coords), 128):
            ring = coords[i:i+128]
            values = {(round(v.z, 3), round(2*math.hypot(v.x, v.y), 3)) for v in ring}
            assert len(values) == 1, values
            actual.append(values.pop())
        expect("rings z, diameter mm", expected, actual)
        all_z.extend(v.z for v in coords)
        topology(obj, expected, factor)
    expect("world length mm", total, round(max(all_z)-min(all_z), 3))
    return objects


runpy.run_path(script, init_globals=dict(bpy=bpy, addon=addon, expect=expect, measure=measure,
                                       action=action, save=save))
