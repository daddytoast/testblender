# -*- coding: utf-8 -*-
"""Verify the baked Group 4 artifact with Blender 5.1."""
from collections import Counter
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_group4_inserts import (CLAMP, CUT_FEMALE, CUT_MALE, LONG_FEMALE, LONG_MALE,
                                  MAGNET_BACK, MAGNET_FRONT, PART, REMOVE, ROOT,
                                  SHELLS, GROUP_NAME, mesh_bvh)


def components(items, neighbors):
    remaining = set(items)
    count = 0
    while remaining:
        count += 1
        pending = [remaining.pop()]
        while pending:
            for adjacent in neighbors(pending.pop()):
                if adjacent in remaining:
                    remaining.remove(adjacent)
                    pending.append(adjacent)
    return count


def inspect(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        nonmanifold = sum(not edge.is_manifold for edge in bm.edges)
        volume = bm.calc_volume(signed=True)
        islands = components(bm.verts, lambda v: (e.other_vert(v) for e in v.link_edges))
        orientations = all(e.is_contiguous for e in bm.edges)
        layer = bm.faces.layers.int.get(PART)
        features = Counter()
        if layer:
            for label in {f[layer] for f in bm.faces if f[layer]}:
                faces = [f for f in bm.faces if f[layer] == label]
                features[label] = components(faces, lambda f: (
                    other for edge in f.edges for other in edge.link_faces if other != f))
        corners = [set(p.vertices) for p in obj.data.polygons]
        tree = mesh_bvh(obj.data)
        overlap = sum(i < j and not corners[i] & corners[j] for i, j in tree.overlap(tree))
        print(f"{obj.name}: незамкнутые={nonmanifold}, объём={volume:.2f} мм³, "
              f"компоненты={islands}, пересечения={overlap}, нормали={orientations}, модификаторы={len(obj.modifiers)}, закладные={dict(features)}")
        return (nonmanifold == 0 and volume > 0 and islands == 1
                and orientations and overlap == 0 and not obj.modifiers), features
    finally:
        bm.free()


def same_surface(before, before_faces, after, after_faces, *, allow_extra=False):
    """Match the original polygon boundaries independent of vertex indices."""
    ids = {i for face in after_faces for i in face.vertices}
    tree = KDTree(len(ids))
    for i in ids:
        tree.insert(after.vertices[i].co, i)
    tree.balance()

    def coordinate(index):
        return tuple(round(c, 5) for c in after.vertices[index].co)

    expected_ids = {i for face in before_faces for i in face.vertices}
    mapped = {i: tree.find(before.vertices[i].co) for i in expected_ids}
    if any(distance > 0.0002 for _, _, distance in mapped.values()):
        return False

    def face_key(coords):
        smallest = min(range(len(coords)), key=coords.__getitem__)
        ordered = coords[smallest:] + coords[:smallest]
        return min(tuple(ordered), (ordered[0], *reversed(ordered[1:])))

    before_keys = Counter(face_key([coordinate(mapped[i][1]) for i in face.vertices])
                          for face in before_faces)
    after_keys = Counter(face_key([coordinate(i) for i in face.vertices]) for face in after_faces)
    if allow_extra:
        return not (before_keys - after_keys)
    return before_keys == after_keys


def preserved_surface(obj):
    original = bpy.data.objects.get("Вход — " + obj.name)
    if original is None:
        return False
    source = original.data
    ports = source.attributes[REMOVE].data
    kept = [p for p in source.polygons if not ports[p.index].value]
    return same_surface(source, kept, obj.data, obj.data.polygons, allow_extra=True)


def mating_clear(first, second):
    a, b = first.data, second.data
    marks_a, marks_b = a.attributes[PART].data, b.attributes[PART].data
    overlap = mesh_bvh(a).overlap(mesh_bvh(b))
    intersections = sum(bool(marks_a[i].value or marks_b[j].value) for i, j in overlap)
    print(f"{first.name} / {second.name}: пересечения закладных в сборке={intersections}")
    return intersections == 0


def verify(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    shells = {obj.get("nk4_shell"): obj for obj in scene.objects if "nk4_shell" in obj
              and not obj.hide_get()}
    clamps = {obj.get("nk4_clamp_half"): obj for obj in scene.objects if "nk4_clamp_half" in obj}
    ok = set(shells) == set(clamps) == set(SHELLS)
    mesh_objects = list(shells.values()) + list(clamps.values())
    ok &= len({obj.data for obj in mesh_objects}) == 4 and all(obj.type == "MESH" for obj in mesh_objects)
    expected = ({CLAMP: 2, MAGNET_FRONT: 4, LONG_MALE: 3},
                {CLAMP: 2, MAGNET_BACK: 4, LONG_FEMALE: 3})
    for side, name in enumerate(SHELLS):
        if name in shells:
            shell = shells[name]
            shell_ok, features = inspect(shell)
            attr = shell.data.attributes.get("nk4_node_ok")
            node_ok = bool(attr and len(attr.data) and all(v.value for v in attr.data))
            print(f"{name}: проверка нодов={node_ok}, типы и число закладных={features == expected[side]}")
            ok &= shell_ok and node_ok and features == expected[side] and preserved_surface(shell)
        if name in clamps:
            clamp_ok, features = inspect(clamps[name])
            ok &= clamp_ok and not features
    segments = {obj["nk4_segment"]: obj for obj in scene.objects if "nk4_segment" in obj
                and not obj.name.startswith("Вход — ")}
    expected_segments = {name + "_" + end: (CUT_FEMALE if end == "Низ" else CUT_MALE, n)
                         for name, n in zip(SHELLS, (1, 2)) for end in ("Низ", "Верх")}
    ok &= set(segments) == set(expected_segments)
    for name, (feature, n) in expected_segments.items():
        if name in segments:
            segment_ok, features = inspect(segments[name])
            ok &= segment_ok and features[feature] == n and preserved_surface(segments[name])
    if set(shells) == set(SHELLS) and set(segments) == set(expected_segments):
        ok &= mating_clear(shells[SHELLS[0]], shells[SHELLS[1]])
        for name in SHELLS:
            ok &= mating_clear(segments[name + "_Верх"], segments[name + "_Низ"])
    ok &= GROUP_NAME in bpy.data.node_groups
    return ok


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    path = Path(args[0]).resolve() if args else ROOT / "builds/group4_inserts.blend"
    passed = verify(path)
    print(f"Провер_ВСЕ_OK={passed}", flush=True)
    if not passed:
        raise RuntimeError("Проверка Группы 4 завершилась ошибкой")


if __name__ == "__main__":
    main()
