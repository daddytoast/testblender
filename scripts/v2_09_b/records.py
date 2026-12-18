"""Неизменяемые входные записи. Все ссылки глобальны в пределах снимка."""
from dataclasses import dataclass
from re import fullmatch
from types import MappingProxyType
from .frames import number, require
from .zones import Cut

VERSION = "2.09-B.2/1"
Ref = tuple[str, int]


def _registry():
    rules = {}
    groups = {
        ("mm", "positive"): """
        H Hc Ht Hp He H1 H2 D0 D1 D2 D3 D4 D5 D6 Dc Dt Dp Dn De Di Dr Db Ds
        W W_total B Lt Lb L_free L_pressed Dc_base Dc_total Dm_base Dm_total
        D_z15 D_z18 D_z20 D_z24 D_z28 D_z30 min_measured_D h1 h2 h3 h4 h5 h6
        max_length_reported wall_nominal Af Ap Am Al Wf J mounting_height
        hole_pitch diameter_nominal screw_diameter""",
        ("mm", "nonnegative"): """
        S T sA sB e p Zp Zb z_min E band_length band_slit_overlap row_B_z
        H_minus_Zp chain_sum screw_center_from_thread_end button_z_from_body
        neck_visible black_sleeve_length tube_stop_z H_total L_tube L_insert
        full_insertion_reported head_band_nominal_length head_band_usable_length
        g sum_H_minus_J q""",
        ("mm", "signed"): "Hf system_height offset",
        ("deg", "signed"): "row_phase tilt",
        ("count", "integer"): "N",
        ("raw", "text"): "H_raw",
    }
    for rule, names in groups.items():
        for name in names.split():
            require(name not in rules, "Повтор quantity")
            rules[name] = rule
    return MappingProxyType(rules)


QUANTITIES = _registry()


def word(x):
    return type(x) is str and bool(x.strip())


def check_id(key, namespace=None):
    require(word(key) and fullmatch(r"[a-z]+:[A-Za-z0-9_.-]+", key)
            and (not namespace or key.startswith(namespace + ":")), "Неверный ID")


def check_ref(ref, namespace):
    require(type(ref) is tuple and len(ref) == 2 and type(ref[1]) is int
            and ref[1] > 0, "Неверная ревизия ссылки")
    check_id(ref[0], namespace)


def sequence(values):
    require(type(values) is tuple, "Список снимка должен быть неизменяемым")
    return values


def unique(values):
    sequence(values)
    require(len(set(values)) == len(values), "Повтор ключа")


@dataclass(frozen=True)
class Source:
    ref: Ref
    path: str
    edition: str
    sha256: str

    def __post_init__(self):
        check_ref(self.ref, "src")
        require(word(self.path) and word(self.edition) and word(self.sha256)
                and fullmatch("[a-f0-9]{64}", self.sha256), "Неверный паспорт источника")


@dataclass(frozen=True)
class Field:
    ref: Ref
    source: Ref
    locator: str
    quantity: str
    raw: str | None
    value: float | str | None
    unit: str
    grade: str
    bases: tuple[str | None, str | None]
    state: str
    method: str
    uncertainty: float | None = None
    note: str | None = None
    row_status: str | None = None
    conflicts: tuple[Ref, ...] = ()
    inputs: tuple[Ref, ...] = ()

    def __post_init__(self):
        check_ref(self.ref, "field")
        check_ref(self.source, "src")
        require(all(word(s) for s in (self.locator, self.quantity, self.state, self.method)),
                "Нет смысла, состояния, метода или локатора")
        require(self.quantity in QUANTITIES, "Неизвестная величина")
        unit, rule = QUANTITIES[self.quantity]
        require(unit == self.unit, "Размерность")
        require(self.grade in ("M", "K", "P", "E", "R", "?"), "Происхождение")
        require(self.row_status in (None, "K", "K?", "спор"), "Статус строки")
        require(len(sequence(self.bases)) == 2 and
                all(x is None or word(x) for x in (*self.bases, self.raw, self.note)), "Базы или текст")
        require(self.uncertainty is None or (rule != "text" and number(self.uncertainty) >= 0),
                "Погрешность")
        unique(self.conflicts)
        sequence(self.inputs)
        for ref in self.conflicts + self.inputs:
            check_ref(ref, "field")
            require(ref != self.ref, "Ссылка поля на себя")
        require(bool(self.inputs) == (self.grade == "R"), "Входы расчёта")
        v = self.value
        require((v is None) == (self.grade == "?"), "null только для неизвестного поля")
        if v is None:
            return
        if rule == "text":
            require(word(v), "Сырая запись должна быть строкой")
            return
        number(v)
        if rule == "integer":
            require(type(v) is int and v > 0, "Ожидалось целое количество")
        if rule == "positive":
            require(v > 0, "Неположительный размер")
        if rule == "nonnegative":
            require(v >= 0, "Отрицательный размер")


@dataclass(frozen=True)
class Template:
    ref: Ref
    family: str | None
    recipe: str
    groups: tuple[str, ...]
    defaults: tuple[Ref, ...]
    source: Ref
    locator: str

    def __post_init__(self):
        check_ref(self.ref, "tpl")
        check_ref(self.source, "src")
        if self.family is not None:
            check_id(self.family, "family")
        unique(self.groups)
        for name in self.groups:
            check_id(name, "local")
        require(word(self.recipe) and word(self.locator), "Не задан вариант")
        for r in sequence(self.defaults):
            check_ref(r, "field")


@dataclass(frozen=True)
class Instance:
    ref: Ref
    template: Ref
    origin: str
    state: str
    fields: tuple[Ref, ...]
    group_map: tuple[tuple[str, str | None], ...]
    unknowns: tuple[str, ...] | None
    cuts: tuple[Cut, ...] = ()

    def __post_init__(self):
        check_ref(self.ref, "inst")
        check_ref(self.template, "tpl")
        require(self.origin in ("measured", "synthetic", "reference") and word(self.state),
                "Неверное происхождение или состояние")
        for r in sequence(self.fields):
            check_ref(r, "field")
        for pair in sequence(self.group_map):
            key, val = sequence(pair)
            check_id(key, "local")
            if val is not None:
                check_id(val, "group")
        require(all(type(c) is Cut for c in sequence(self.cuts)), "Тип исключения")
        if self.unknowns is not None:
            require(all(word(q) for q in sequence(self.unknowns)), "Неизвестные элементы")

    def key(self, kind, local_id):
        require(kind in ("port", "region") and word(local_id), "Локальный ключ")
        return self.ref, kind, local_id


def index(records, cls):
    result = {}
    for item in sequence(records):
        require(type(item) is cls and item.ref not in result, "Тип или дубликат ID")
        result[item.ref] = item
    return result


@dataclass(frozen=True)
class Snapshot:
    sources: tuple[Source, ...]
    fields: tuple[Field, ...]
    templates: tuple[Template, ...]
    instances: tuple[Instance, ...]
    groups: tuple[str, ...]
    version: str = VERSION

    def __post_init__(self):
        require(self.version == VERSION, "Неизвестная версия")
        sources = index(self.sources, Source)
        fields = index(self.fields, Field)
        templates = index(self.templates, Template)
        index(self.instances, Instance)
        unique(self.groups)
        for g in self.groups:
            check_id(g, "group")
        done = set()

        def visit(ref, path):
            require(ref in fields and ref not in path, "Потерянная ссылка или цикл R")
            if ref in done:
                return
            f = fields[ref]
            require(f.source in sources and all(r in fields for r in f.conflicts),
                    "Источник или свидетельство отсутствует")
            for dep in f.inputs:
                visit(dep, path | {ref})
                require(fields[dep].value is not None, "Расчёт по неизвестному полю")
            done.add(ref)

        for ref in fields:
            visit(ref, set())

        def parameters(refs):
            require(all(r in fields for r in refs), "Нет поля")
            unique(tuple(fields[r].quantity for r in refs))

        for t in self.templates:
            require(t.source in sources, "Нет источника шаблона")
            parameters(t.defaults)
        for i in self.instances:
            require(i.template in templates, "Нет ревизии шаблона")
            t = templates[i.template]
            parameters(i.fields)
            defaults = {fields[r].quantity:fields[r] for r in t.defaults}
            for r in i.fields:
                incoming = fields[r]
                existing = defaults.get(incoming.quantity)
                if existing and existing.ref != incoming.ref:
                    require(i.origin == "synthetic" and existing.grade in ("E", "?")
                            and incoming.grade in ("E", "?") and existing.bases == incoming.bases,
                            "Явно выберите одну версию измерения и её базы")
            keys = tuple(k for k, v in i.group_map)
            unique(keys)
            require(set(keys) == set(t.groups) and
                    all(v is None or v in self.groups for k, v in i.group_map), "Необъявленная группа")
            reached = set()
            pending = list(i.fields + t.defaults)
            while pending:
                dep = pending.pop()
                if dep not in reached:
                    reached.add(dep)
                    pending.extend(fields[dep].inputs)
            grades = {fields[r].grade for r in reached}
            if i.origin == "synthetic":
                require(grades <= {"E", "R", "?"}, "В синтетике только E/R/?")
            if i.origin == "measured":
                require("M" in grades and grades <= {"M", "R", "?"}, "Подмена измерений")

    def parameters(self, instance):
        require(instance in self.instances, "Чужой экземпляр")
        t = next(t for t in self.templates if t.ref == instance.template)
        by_ref = index(self.fields, Field)
        return t, {by_ref[r].quantity: by_ref[r] for r in t.defaults + instance.fields}
