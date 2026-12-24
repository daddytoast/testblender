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


PURPOSES = {"LUG": "Боковое ушко втулки", "BOSS": "Выступ", "SCREW": "Головка винта", "BUTTON": "Кнопка замка"}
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
                labels=("Диаметр","Диаметр","Вылет") if kind in ROUND else ("Ширина","Высота","Вылет")
                bad=next(label for label,v in zip(labels,(width,height,reach)) if not finite(v) or v<=0)
                raise ValueError(f"Проверьте поле «{bad}». Нужно число больше 0 мм.")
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


def transform(frame, vector):
    origin, rotation = frame
    return tuple(p + sum(a*b for a, b in zip(row, vector)) for p, row in zip(origin, rotation))


ROLES = {"plain":"Обычная деталь","lock":"Замок с пирамидкой","collar":"Втулка",
         "receiver":"Трубка с адаптером","base":"Нижняя пирамидка","module":"Специальный модуль"}
MODES = {"fixed":"Жёсткий","unknown":"Не уточнён","seat":"Втулка на трубке",
         "pyramid":"Пирамидка вручную","auto":"Пирамидка · выровнять замок",
         "special":"Угол нижнего модуля","legacy":"Уточните стык v1"}
DEFAULT_PAIR = ("unknown",0,0,0,0,0,0,0)


def product(a,b):
    return tuple(tuple(sum(x*y for x,y in zip(row,col)) for col in zip(*b)) for row in a)


def spin(deg):
    c,s=math.cos(math.radians(deg)),math.sin(math.radians(deg))
    return ((c,-s,0),(s,c,0),(0,0,1))


def tilt(alpha,beta):
    a,b=map(math.radians,(alpha,beta))
    ca,sa,cb,sb=math.cos(a),math.sin(a),math.cos(b),math.sin(b)
    return ((ca,-sa*sb,sa*cb),(0,cb,sb),(-sa,-ca*sb,ca*cb))


def align(rotation):
    # Shortest swing from local +Z to the base axis expressed in the lower frame.
    x,y,z=rotation[2]
    if 1+z < 1e-10:
        raise ValueError("Оси противоположны · выберите ручную регулировку")
    k=1/(1+z)
    return ((1-x*x*k,-x*y*k,x),(-x*y*k,1-y*y*k,y),(-x,-y,z))


def check_pairs(rows,joints,legacy=False):
    if len(joints)!=len(rows)-1:
        raise ValueError("Проверьте число стыков")
    for i,pair in enumerate(joints):
        low,high,mode,a,b,twist,angle,az,dx,dy,lr,hr=pair
        if ([low,high]!=[rows[i+1][0],rows[i][0]] or lr not in ROLES or hr not in ROLES
                or (i and joints[i-1][-2]!=hr) or mode not in MODES
                or not all(map(finite,(a,b,twist,angle,az,dx,dy)))):
            raise ValueError("Проверьте данные стыка")
        if mode=="legacy":
            if legacy and not (twist or angle or az):
                continue
            raise ValueError("Уточните стыки v1 до применения")
        indexed = mode in ("auto","pyramid") and (lr,hr)==("collar","lock")
        if indexed and twist not in (0,90,180,270):
            raise ValueError("Поворот замка должен быть кратен 90° от 0 до 270°")
        if dx or dy or (mode!="pyramid" and (a or b)) or (mode!="seat" and not indexed and twist):
            raise ValueError("Запрещённое смещение или вращение")
        if not 0<=twist<=360 or (mode!="special" and (angle or az)):
            raise ValueError("Проверьте осевой и встроенный углы")
        if mode=="special" and (lr!="module" or angle not in (10,20,30)):
            raise ValueError("Укажите нижний специальный модуль и угол 10, 20 или 30°")
        if (lr,hr)==("receiver","collar") and mode not in ("seat","unknown","fixed"):
            raise ValueError("Для этой пары доступна соосная посадка")
        if mode=="seat" and not (rows[i][1]=="sleeve" and rows[i+1][1]=="tube"):
            raise ValueError("Для посадки выберите втулку над трубкой")
        if mode=="auto" and (i or len(rows)!=4 or [j[2] for j in joints]!=["auto","seat","pyramid"]
                or [hr,lr,joints[1][-2],joints[2][-2]]!=["lock","collar","receiver","base"]
                or [r[1] for r in rows]!=["adapter","sleeve","tube","adapter"]):
            raise ValueError("Автовыравнивание только для контрольной цепочки")


def chain(rows,joints,corrections=None):
    spans=sections(rows)
    check_pairs(rows,joints)
    origin,rotation=(0,0,0),spin(0)
    frames={}
    for i in reversed(range(len(rows))):
        uid=rows[i][0]
        frames[uid]=origin,rotation
        origin=transform(frames[uid],(0,0,dimensions(rows[i][3])[1]))
        if i==0:
            return frames,origin,spans
        mode,a,b,twist,angle,az=joints[i-1][2:8]
        if mode=="auto":
            change=align(rotation)
            x,y,z=rotation[2]
            a,b=map(math.degrees,(math.atan2(x,z),math.atan2(y,math.hypot(x,z))))
        elif mode=="special":
            change=product(product(spin(az),tilt(angle,0)),spin(-az))
        elif mode=="seat":
            change=spin(twist)
        else:
            change=tilt(a,b)
        if mode in ("auto","pyramid") and twist:
            # Index the lock around its own axis after resolving tilt.
            change=product(change,spin(twist))
        if corrections is not None and mode in ("auto","pyramid"):
            corrections[rows[i-1][0]]=(a,b)
        rotation=product(rotation,change)


def assembly(rows, joints, sides, factor):
    corrections = {}
    frames, top, spans = chain(rows, joints, corrections)
    plan, _ = side_plan(rows, spans, sides)
    meshes = {uid: revolve(zones, factor) for uid, _, _, zones in rows}
    for i, side in enumerate(sides, 1):
        uid = side["uid"]
        frames[uid] = frames[side["owner"]]
        try:
            meshes[uid] = side_mesh(plan[uid], factor)
        except ValueError as exc:
            raise ValueError(f"Элемент {i} · {PURPOSES[side['kind']]}: {exc}") from exc
    bounds = [[math.inf, -math.inf] for _ in range(3)]
    for uid, (vertices, _) in meshes.items():
        for vertex in vertices:
            point = transform(frames[uid], tuple(v*factor for v in vertex))
            for axis, value in zip(bounds, point):
                if not math.isfinite(value):
                    raise ValueError("Проверьте координаты сборки")
                axis[0], axis[1] = min(axis[0], value), max(axis[1], value)
    metrics = dict(corrections=corrections,total=spans[rows[0][0]][1], projection=top[2], top=top,
                   bounds=bounds, extent=bounds[2][1]-bounds[2][0])
    return frames, meshes, plan, metrics
