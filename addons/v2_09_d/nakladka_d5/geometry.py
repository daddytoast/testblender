"""Outer sections in mm. Components and zones are specified from the top."""
import math
from struct import pack, unpack

DEFAULTS = {"sleeve": (44, 40), "tube": (30, 80), "adapter": (42, 30)}
COUNT = 128


def rings(zones):
    """Cylinder: [type, length, diameter]. Taper: [type, length, top, bottom]."""
    if not zones:
        raise ValueError("Добавьте зону профиля")
    result = []
    z = 0.0
    for zone in reversed(zones):
        if not zone or (zone[0], len(zone)) not in (("CYL", 3), ("TAPER", 4)):
            raise ValueError("Проверьте тип и мерки зоны")
        if not all(type(v) in (float, int) and 0 < v < 3.4028234e38 and math.isfinite(v)
                   for v in zone[1:]):
            raise ValueError("Длины и диаметры должны быть положительными и конечными")
        length, top = zone[1:3]
        bottom = zone[-1]
        if not result or result[-1][1] != bottom:
            result.append((z, bottom))
        if z + length <= z or not math.isfinite(z + length):
            raise ValueError("Слишком большой перепад длин зон")
        z += length
        result.append((z, top))
    return result


def dimensions(zones):
    profile = rings(zones)
    return max(d for _, d in profile), profile[-1][0]


def sections(rows):
    if not rows:
        raise ValueError("Добавьте хотя бы один участок")
    spans = {}
    start = 0.0
    for uid, kind, profiled, zones in reversed(rows):
        if not isinstance(uid, str) or not uid or uid in spans:
            raise ValueError("Отсутствует или повторяется ID участка")
        if kind not in DEFAULTS:
            raise ValueError("Неизвестный тип участка")
        _, length = dimensions(zones)
        if not profiled and (len(zones) != 1 or zones[0][0] != "CYL"):
            raise ValueError("Ожидался один цилиндр")
        end = start + length
        if not math.isfinite(end) or end <= start:
            raise ValueError("Проверьте диапазон видимых длин")
        spans[uid] = (start, end)
        start = end
    return spans


def coordinate(value):
    if not 0 <= value <= 3e38:
        raise ValueError("Размер за пределами координат Blender")
    return unpack("f", pack("f", value))[0]


def revolve(zones, factor):
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Проверьте масштаб сцены")
    profile = rings(zones)
    circle = [(math.cos(math.tau*i/COUNT), math.sin(math.tau*i/COUNT)) for i in range(COUNT)]
    vertices = []
    faces = [tuple(reversed(range(COUNT)))]
    for index, (height, diameter) in enumerate(profile):
        z = coordinate(height/factor)
        radius = coordinate(diameter/(2*factor))
        if radius < 1e-37:
            raise ValueError("Слишком малый диаметр")
        ring = [(coordinate(abs(x)*radius)*math.copysign(1, x),
                 coordinate(abs(y)*radius)*math.copysign(1, y), z) for x, y in circle]
        if index:
            previous = vertices[-COUNT:]
            if height != profile[index-1][0] and z == previous[0][2]:
                raise ValueError("Слишком короткая зона для масштаба сцены")
            start = len(vertices)-COUNT
            for i, point in enumerate(ring):
                if point == previous[i]:
                    raise ValueError("Уступ меньше точности координат Blender")
                a, b = start+i, start+(i+1) % COUNT
                faces.append((a, b, b+COUNT, a+COUNT))
        vertices.extend(ring)
    faces.append(tuple(range(len(vertices)-COUNT, len(vertices))))
    return vertices, faces
