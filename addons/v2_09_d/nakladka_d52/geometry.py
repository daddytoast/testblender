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


PURPOSES = {"LUG": "Ухо втулки", "BOSS": "Выступ", "SCREW": "Головка винта", "BUTTON": "Кнопка замка"}
ROUND = {"SCREW", "BUTTON"}


def finite(value):
    return type(value) in (float, int) and abs(value) < 3.4028234e38 and math.isfinite(value)


def support(zones, height, choice):
    """At a step the lower section ends first and the upper one starts second."""
    profile = rings(zones)
    if not finite(height) or height < 0:
        raise ValueError("Центр должен находиться в пределах длины детали")
    # RNA FloatProperty stores each positive length and the center as float32.
    # Bound accumulated input rounding, capped below one displayed 0.001 mm step.
    levels = {z for z, _ in profile if
              abs(z-height) <= min(0.0001, max(z,height) * 2**-22)}
    if len(levels) > 1:
        raise ValueError("Центр близок к нескольким границам. Уточните размеры зон")
    if levels:
        height = levels.pop()
    if height > profile[-1][0]:
        raise ValueError("Центр должен находиться в пределах длины детали")
    diameters = [d for z, d in profile if z == height]
    if len(diameters) == 2:
        if choice not in ("ABOVE", "BELOW"):
            raise ValueError("Центр на уступе. Выберите опору выше или ниже")
        return diameters[choice == "ABOVE"]/2
    if diameters:
        return diameters[0]/2
    for (low, d0), (high, d1) in zip(profile, profile[1:]):
        if low < height < high:
            return (d0 + (d1-d0)*(height-low)/(high-low))/2
    raise ValueError("Опора вне профиля")


def side_plan(rows, spans, sides):
    profiles = {uid: zones for uid, _, _, zones in rows}
    bounds = [0, spans[rows[0][0]][1]]
    plan = {}
    for i, side in enumerate(sides, 1):
        try:
            uid, owner = side["uid"], side["owner"]
            if not uid or uid in profiles or uid in plan or owner not in profiles:
                raise ValueError("Проверьте ID и привязку")
            kind = side["kind"]
            if kind not in PURPOSES:
                raise ValueError("Неизвестное назначение")
            if not finite(side["angle"]):
                raise ValueError("Введите конечный угол")
            width = side["diameter"] if kind in ROUND else side["width"]
            height = width if kind in ROUND else side["height"]
            reach = side["reach"]
            if not all(finite(v) and v > 0 for v in (width, height, reach)):
                raise ValueError("Размеры и вылет должны быть положительными и конечными")
            h = side["center"]
            radius = support(profiles[owner], h, side["support"])
            start, end = spans[owner]
            low, high = start+h-height/2, start+h+height/2
            bounds = [min(bounds[0], low), max(bounds[1], high)]
            plan[uid] = dict(radius=radius, angle=side["angle"] % 360, center=h, width=width,
                             height=height, reach=reach, round=kind in ROUND, bounds=[low, high],
                             overhang=low < start or high > end)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"Элемент {i} · {PURPOSES.get(side.get('kind'), '?')}: {exc}") from exc
    return plan, bounds


def side_mesh(part, factor):
    """Extrude a flat tangential outline along the local outward normal."""
    angle = math.radians(part["angle"])
    c, s = math.cos(angle), math.sin(angle)
    w, h = part["width"]/2, part["height"]/2
    if part["round"]:
        outline = [(w*math.cos(math.tau*i/COUNT), h*math.sin(math.tau*i/COUNT))
                   for i in range(COUNT)]
    else:
        outline = [(-w,-h), (w,-h), (w,h), (-w,h)]
    vertices = []
    for r in (part["radius"], part["radius"] + part["reach"]):
        for tangent, dz in outline:
            xyz = (r*c-tangent*s, r*s+tangent*c, part["center"]+dz)
            vertices.append(tuple(math.copysign(coordinate(abs(x)/factor), x) for x in xyz))
    if len(set(vertices)) != len(vertices):
        raise ValueError("Размер меньше точности координат Blender")
    n = len(outline)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2*n))]
    for i in range(n):
        j = (i+1) % n
        faces.append((i, j, j+n, i+n))
    return vertices, faces
