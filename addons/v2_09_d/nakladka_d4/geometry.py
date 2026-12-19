"""Visible coaxial sections in millimetres. Input order is top to bottom."""
import math

DEFAULTS = {"sleeve": (44, 40), "tube": (30, 80), "adapter": (42, 30)}


def sections(rows):
    if not rows:
        raise ValueError("Добавьте хотя бы один участок")
    spans = {}
    start = 0.0
    for uid, kind, diameter, length in reversed(rows):
        if not isinstance(uid, str) or not uid or uid in spans:
            raise ValueError("Отсутствует или повторяется ID участка")
        if kind not in DEFAULTS:
            raise ValueError("Неизвестный тип участка")
        # Blender may clamp infinite input to the largest RNA float.
        if not all(type(v) in (float, int) and 0 < v < 3.4028234e38 and math.isfinite(v)
                   for v in (diameter, length)):
            raise ValueError("Нужны положительные конечные размеры")
        end = start + length
        if not math.isfinite(end) or end <= start:
            raise ValueError("Проверьте диапазон видимых длин")
        spans[uid] = (start, end)
        start = end
    return spans


def cylinder(radius_mm, length_mm, mm_per_unit):
    radius = radius_mm / mm_per_unit
    bottom, top = 0, length_mm / mm_per_unit
    if not all(1e-37 <= size <= 3e38 for size in (radius, top-bottom)):
        raise ValueError("Размеры выходят за диапазон координат Blender")
    count = 128
    angles = [math.tau*i/count for i in range(count)]
    vertices = [(radius*math.cos(a), radius*math.sin(a), z) for z in (bottom, top) for a in angles]
    faces = [tuple(reversed(range(count))), tuple(range(count, 2*count))]
    for i in range(count):
        j = (i+1) % count
        faces.append((i, j, j+count, i+count))
    return vertices, faces
