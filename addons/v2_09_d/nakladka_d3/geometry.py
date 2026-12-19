"""Outer cylinders from visible measurements only, in millimetres."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Section:
    diameter: float
    start: float
    end: float


def sections(adapter_diameter, adapter_visible, tube_diameter, tube_visible,
             sleeve_diameter, sleeve_visible):
    result = {}
    start = 0.0
    for role, diameter, length in (("adapter", adapter_diameter, adapter_visible),
                                   ("tube", tube_diameter, tube_visible),
                                   ("sleeve", sleeve_diameter, sleeve_visible)):
        if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in (diameter, length)):
            raise ValueError("Нужны три видимых участка с положительными конечными размерами")
        end = start + length
        if not math.isfinite(end) or end <= start:
            raise ValueError("Проверьте диапазон видимых длин")
        result[role] = Section(diameter, start, end)
        start = end
    return result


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
