# -*- coding: utf-8 -*-
"""Verify the complete Group 1 → 2 → 3 → 4 → 5 print pipeline.

Run: blender -b --python-exit-code 1 --python scripts/verify_group5.py -- <out_dir>
"""
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy

from build_group1_axis import build as build_axis
from build_group2_profile import build as build_profile
from build_group3_shell import build_all_groups as build_shell, build_demo_object
from build_group4_inserts import ATTACHMENT, CUT_FEMALE, CUT_MALE, PART, REMOVE, SHELLS, preview
from build_group5_print import PRINT_NAME, build_print_pipeline, evaluate_output
from verify_group4 import inspect, mating_clear, same_surface


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def mounts(mesh):
    """Return original welded attachments, excluding joints added after the cut."""
    ids, kinds = mesh.attributes[ATTACHMENT].data, mesh.attributes[PART].data
    result = defaultdict(list)
    for face in mesh.polygons:
        if 0 < kinds[face.index].value < CUT_MALE:
            result[ids[face.index].value].append(face)
    require(0 not in result, "При разрезе потеряна метка закладной")
    return result


def verify_mounts(result, count):
    for half in result.halves:
        expected = mounts(half.data)
        require(len(expected) == 9, f"{half.name}: ожидалось девять исходных закладных")
        actual = {}
        for end in (("Низ", "Верх") if count == 2 else ("Низ",)):
            segment = result.segments[half.name + "_" + end]
            for key, faces in mounts(segment.data).items():
                require(key not in actual, f"{half.name}, закладная {key}: разрезана между сегментами")
                actual[key] = (end, segment.data, faces)
        require(set(actual) == set(expected), f"{half.name}: изменился состав закладных")
        for key, faces in expected.items():
            end, data, final = actual[key]
            if count == 2:
                distances = [(half.data.vertices[i].co - result.point).dot(result.normal)
                             for face in faces for i in face.vertices]
                limit = result.margin - 0.001
                require(min(distances) >= limit or max(distances) <= -limit,
                        f"{half.name}, закладная {key}: попала в зону разреза")
                target = "Верх" if min(distances) > 0 else "Низ"
                require(target == end, f"{half.name}, закладная {key}: неверный сегмент")
            require(same_surface(half.data, faces, data, final),
                    f"{half.name}, закладная {key}: изменились грани после разреза")


def verify_cut_joint_surface(obj):
    source = bpy.data.objects["Вход — " + obj.name].data
    target = obj.data
    marked = source.attributes[REMOVE].data
    types = target.attributes[PART].data
    kept = [p for p in source.polygons if not marked[p.index].value]
    restored = [p for p in target.polygons if types[p.index].value < CUT_MALE]
    return same_surface(source, kept, target, restored)


def verify_guard(shell):
    host, _, master, _, _, g3 = shell
    node = next(n for n in master.nodes if n.type == "GROUP" and n.node_tree.name == PRINT_NAME)
    angle = node.inputs["Наклон_шва_град"]
    original = angle.default_value
    angle.default_value = 0.0
    try:
        protected = evaluate_output(host, master, node.outputs["Перед_Низ"])
        diagnostic = evaluate_output(host, master, g3.outputs["Перед"],
                                     (("nk5_safe", node.outputs["Провер_ВСЕ_OK"], "BOOLEAN"),))
        try:
            require(not protected.vertices and not diagnostic.attributes["nk5_safe"].data[0].value,
                    "Группа 5 пропустила разрез по закладной")
        finally:
            bpy.data.meshes.remove(protected)
            bpy.data.meshes.remove(diagnostic)
    finally:
        angle.default_value = original


def run_case(label, parameters, count, expect_relocation=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    sources = bpy.data.collections.new("Исходники портов")
    scene.collection.children.link(sources)
    materials = [bpy.data.materials.new(name) for name in ("Оболочка", "Закладные")]
    materials[0].diffuse_color = (0.22, 0.42, 0.63, 1)
    materials[1].diffuse_color = (0.96, 0.42, 0.09, 1)
    shell = build_demo_object(build_axis(), build_profile(), build_shell())
    print(f"\n=== {label} {parameters} ===", flush=True)
    result = build_print_pipeline(shell, sources, materials, parameters)
    require(len(result.segments) == 2 * count, f"{label}: неверное число сегментов")
    if expect_relocation is not None:
        require(bool(result.relocations) == expect_relocation, f"{label}: неверный план переноса")
    print(f"Переносов: {len(result.relocations)}")
    for side, kind, phi, start, end, sign in result.relocations:
        target = "Верх" if sign > 0 else "Низ"
        print(f"  {SHELLS[side]}, тип {kind}, φ={phi}: Factor {start:.4f} → {end:.4f}, {target}")
    verify_mounts(result, count)

    use_joints = count == 2 and parameters.get("Соединения_торцов", True)
    for key, obj in result.segments.items():
        valid, features = inspect(obj)
        require(valid, f"{key}: некорректный меш")
        end = CUT_MALE if key.endswith("_Верх") else CUT_FEMALE
        expected = 1 if key.startswith("Перед") else 2
        require(features[end] == (expected if use_joints else 0), f"{key}: нарушено торцевое соединение")
        if use_joints:
            require(verify_cut_joint_surface(obj), f"{key}: изменилась поверхность вне сварочных портов")
    require(mating_clear(*result.halves), "Пересечение закладных Перед/Зад")
    if count == 2:
        for name in SHELLS:
            require(mating_clear(result.segments[name + "_Верх"], result.segments[name + "_Низ"]),
                    f"{name}: пересечение поперечных соединений")
    if label == "default":
        verify_guard(shell)
    bpy.data.objects.remove(shell[0], do_unlink=True)
    for obj in {*sources.objects, *result.halves} - set(result.segments.values()):
        obj.hide_render = True
        obj.hide_set(True)
    return result


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out_dir = Path(args[0]) if args else Path("/tmp/nk_preview5")
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = (
        ("fits_whole", {"Печать_Z_мм": 400.0}, 1, False),
        ("no_tilt", {"Наклон_шва_град": 0.0}, 2, True),
        ("steep_tilt", {"Наклон_шва_град": 22.0}, 2, None),
        ("no_joints", {"Соединения_торцов": False}, 2, True),
        ("default", {}, 2, True),
    )
    for label, params, count, relocation in cases:
        result = run_case(label, params, count, relocation)
        preview(list(result.segments.values()), filepath=out_dir.resolve() / f"group5_{label}.png",
                print_layout=True)
        print(f"{label}: OK")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir.resolve() / "group5_print.blend"))
    print("Провер_ВСЕ_OK=True")


if __name__ == "__main__":
    main()
