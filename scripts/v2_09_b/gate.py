"""Входной контроль B.3. Свидетельства B.2 остаются неизменными."""
from dataclasses import replace
from operator import sub
from types import MappingProxyType

from .frames import I, cross, dot, require, Pose
from .records import Ref, check_ref, unique
from .templates import FAMILIES, build

VERSION = "2.09-B.3/2"
Key = tuple[Ref, str, str]
PAIRS = frozenset((r, "family:"+f if f else None) for r, f in FAMILIES.items())
REFERENCE = frozenset(("shock", "pump", "knee", "connector"))


def strict(p):
    require(type(p) is Pose, "Ожидалась Pose")
    for rows in (p.R, tuple(zip(*p.R))):
        require(all(abs(dot(a, b)-I[i][j]) <= 1e-12
                    for i, a in enumerate(rows) for j, b in enumerate(rows))
                and abs(dot(rows[0], cross(*rows[1:]))-1) <= 1e-12,
                "Недопустимая погрешность при импорте")
    return p


def resolve(models, owner, key, kind, group, occupied=()):
    check_ref(owner, "inst")
    require(kind in ("port", "region") and type(key) is tuple and len(key) == 3,
            "Неверный ключ")
    check_ref(key[0], "inst")
    require(key[:2] == (owner, kind) and owner in models, "Владелец, версия или вид")
    model = models[owner]
    require(model.owner == owner, "Чужая модель")
    items = model.ports if kind == "port" else model.regions
    unique(tuple(x.id for x in items or ()))
    item = next((x for x in items or () if x.id == key[2]), None)
    require(item is not None and item.group == group, "Нет ID или неверная группа")
    require(key not in occupied, "Порт занят")
    return item


# Для A проверяется именно арифметика записи в контексте её карточки.
RULES = MappingProxyType({
    "band_length": ("h3 h2", sub),
    "band_slit_overlap": ("S h3 h2", lambda s, h, b: min(s, h)-b),
    "row_B_z": ("H sB", sub),
    "min_measured_D": ("D_z15 D_z18 D_z20", min),
    "H_minus_Zp": ("H Zp", sub),
    "chain_sum": ("Ht Hc Hp", lambda a, b, c: a+b+c),
    "screw_center_from_thread_end": ("S Ht", sub),
    "T": ("L_free L_pressed", sub),
    "button_z_from_body": ("Zb Ht", sub),
    "neck_visible": ("h2 h1", sub),
    "black_sleeve_length": ("h4 h3", sub),
    "tube_stop_z": ("H Lt", sub),
    "wall_nominal": ("D0 Di", lambda a, b: (a-b)/2),
    "head_band_nominal_length": ("h2 h1", sub),
    "sum_H_minus_J": ("H H J", lambda a, b, j: a+b-j),
})
BASES = MappingProxyType({
    "field:L01-001.L_free": ("местная стенка", "кнопка свободна"),
    "field:L01-001.L_pressed": ("местная стенка", "кнопка нажата"),
    "field:L01-001.Zb": ("торец резьбы", "ось кнопки"),
    "field:V01-001.Lt": ("торец втулки", "дно посадки"),
    "field:pair.J": ("внешний торец резьбы 010", "внешний торец резьбы 008"),
})


def verify_result(f, fields, selected):
    require(f.quantity in RULES, "unknown R")
    spec, fn = RULES[f.quantity]
    prefix = f.ref[0].removesuffix("."+f.quantity)
    names = tuple(prefix+"."+q for q in spec.split())
    if f.quantity == "sum_H_minus_J":
        names = ("field:G01-001.H", "field:G01-002.H", "field:pair.J")
        require(prefix == "field:pair", "Неизвестная пара")
    args = tuple(fields[k] for k in f.inputs)
    require(tuple(x.ref[0] for x in args) == names and
            tuple(x.quantity for x in args) == tuple(spec.split()), "Чужие зависимости R")
    require(all(x.ref in selected for x in args), "stale R")
    require(f.bases == (None, None), "Неизвестная база результата")
    for x in args:
        require(x.source == f.source and x.bases == BASES.get(x.ref[0], (None, None)),
                "Смешение источников или баз")
        if f.source == ("src:measure", 1):
            require(x.grade == "M" and x.ref[1] == f.ref[1] == 1, "Версия свидетельства A")
        else:
            require(f.quantity == "row_B_z" and x.grade == "E" and x.state == f.state,
                    "Нет подтверждённой функции для этого контекста")
    require(fn(*(x.value for x in args)) == f.value, "Противоречивый R")


def validate(s):
    for t in s.templates:
        require((t.recipe, t.family) in PAIRS, "Неизвестная пара рецепт/семейство")
        if t.recipe in REFERENCE:
            require(not t.defaults and not t.groups, "У резерва нет геометрии")
    fields = {f.ref: f for f in s.fields}
    for t in s.templates:
        for k in t.defaults:
            if fields[k].grade == "R":
                verify_result(fields[k], fields, t.defaults)
    models = {}
    for item in s.instances:
        _, params = s.parameters(item)
        active = {f.ref for f in params.values()}
        for f in params.values():
            if f.grade == "R":
                verify_result(f, fields, active)
        model = build(s, item)
        for port in model.ports or ():
            for pose in (port.face, port.mount):
                if pose is not None:
                    strict(pose)
        models[item.ref] = model
    for f in s.fields:
        if f.grade == "R" and f.source == ("src:measure", 1):
            verify_result(f, fields, fields)
    return MappingProxyType(models)


def edit_row(s, owner, height):
    """Только E, H и row_B_z получают новые ссылки, sB не меняется."""
    validate(s)
    item = next((i for i in s.instances if i.ref == owner), None)
    require(item is not None and item.origin == "synthetic", "Только опыт E")
    _, params = s.parameters(item)
    h, b, r = (params[k] for k in ("H", "sB", "row_B_z"))
    require(h.grade == b.grade == "E" and r.grade == "R", "Только E и R")
    if height == h.value:
        return s
    def newer(f, value, **kw):
        return replace(f, ref=(f.ref[0], f.ref[1]+1), value=value, raw=str(value), **kw)
    nh = newer(h, height)
    nr = newer(r, RULES["row_B_z"][1](height, b.value), inputs=(nh.ref, b.ref))
    changes = {h.ref: nh.ref, r.ref: nr.ref}
    revised = replace(item, ref=(owner[0], owner[1]+1),
                      fields=tuple(changes.get(k, k) for k in item.fields))
    result = replace(s, fields=s.fields+(nh, nr),
                     instances=tuple(revised if i == item else i for i in s.instances))
    validate(result)
    return result
