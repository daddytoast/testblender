"""Явная выборка полей A, контрольные свидетельства K и независимые сценарии E."""
from hashlib import sha256
from pathlib import Path
from scripts.v2_09_b.records import (Source, Field, Template, Instance, Snapshot,
                                    QUANTITIES, require)
from scripts.v2_09_b.templates import FAMILIES
from scripts.v2_09_b.codec import parse
from scripts.v2_09_b.zones import Cut

ROOT = Path(__file__).resolve().parents[2]
A = ROOT / "docs/V2_09_A/handoff_v02"
B = Path("/home/dev/nakladka-catalogs")
B0 = B / "research_v2_09_b0"
B1 = B / "design_v2_09_b1"
CARDS = {
    "V01-001": ("sleeve", "Вылет винтов, фаза и проход"),
    "D01-001": ("long", "Непрерывность Ø33, головки и фаза"),
    "D01-002": ("compact", "Центр между уступами и истинный минимум"),
    "G01-001": ("male", "Переходы и базы H, Zp, Hp"),
    "G01-002": ("female", "Внутренняя форма приёмника и винты"),
    "L01-001": ("lock", "Знак E, азимут и доступ"),
    "P01-001": ("valve", "Нормаль, посадка, диск и канал"),
    "R01-001": ("rotator", "Контур уха, нагрузка и пределы"),
    "T01-002": ("extended", "Длина, вложение, переходы и винты"),
}
# Формулы воспроизводят происхождение значений R в A, без вычисления посадки.
DERIVED = {
    "band_length": ("h3−h2", "h3 h2"),
    "band_slit_overlap": ("min(S,h3)−h2 для данного замера", "S h3 h2"),
    "row_B_z": ("H−sB", "H sB"),
    "min_measured_D": ("min из трёх", "D_z15 D_z18 D_z20"),
    "H_minus_Zp": ("H−Zp", "H Zp"),
    "chain_sum": ("Ht+Hc+Hp", "Ht Hc Hp"),
    "screw_center_from_thread_end": ("S−Ht", "S Ht"),
    "T": ("L_free−L_pressed", "L_free L_pressed"),
    "button_z_from_body": ("Zb−Ht", "Zb Ht"),
    "neck_visible": ("h2−h1", "h2 h1"),
    "black_sleeve_length": ("h4−h3", "h4 h3"),
    "tube_stop_z": ("H−Lt", "H Lt"),
    "wall_nominal": ("(D0−Di)/2", "D0 Di"),
    "head_band_nominal_length": ("h2−h1", "h2 h1"),
}
BASES = {
    "L01-001.H": ("торец резьбы", "торец пирамидки"),
    "L01-001.W_total": ("граница корпуса", "край кнопки"),
    "L01-001.Zb": ("торец резьбы", "ось кнопки"),
    "L01-001.E": ("ось корпуса", "ось кнопки, знак неизвестен"),
    "L01-001.L_free": ("местная стенка", "кнопка свободна"),
    "L01-001.L_pressed": ("местная стенка", "кнопка нажата"),
    "P01-001.T": ("диск свободен", "диск нажат"),
    "T01-002.L_tube": ("h2", "свободный торец"),
    "T01-002.H_total": ("торец приёмника", "свободный торец"),
    "V01-001.Lt": ("торец втулки", "дно посадки"),
    "pair.J": ("внешний торец резьбы 010", "внешний торец резьбы 008"),
    "pair.g": ("Dc 010", "Dc 008"),
}


def ref(name):
    return "field:"+name, 1


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def source(key, path, edition):
    locator = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    return Source(("src:"+key, 1), str(locator), edition, file_hash(path))


def synthetic():
    """Величины в мм. ID — фиксированные имена опытов без зависимости от порядка."""
    yield "plain", "plain", dict(D0=20, L_tube=80), ()
    yield "short", "short", dict(h1=12, D2=36, D0=22, L_tube=40, L_insert=10), ()
    for name, length, d, cuts in (
        ("open", 100, 33, ()), ("full", 33, 33, ()), ("zero", 100, 0, ()),
        ("unknown", 100, None, ()), ("missing", None, 33, ()),
        ("cut", 100, 33, (Cut("access", "B", (60, 65)), Cut("tool", "B", (80, 85)))),
    ):
        yield name, "extended", dict(D1=28, D2=40, D3=33, D0=30, h1=15, h2=45,
                                     S=8, p=8, L_tube=length, L_insert=d), cuts
    yield "limit", "series", dict(H=40), ()
    yield "series60", "series", dict(H=60, D2=44, sA=5, sB=5, p=8,
                                     row_phase=0, screw_diameter=6), ()
    yield "offset", "offset", dict(H=40, W=12, offset=10, tilt=8), ()
    for tag, hf in (("plus", 6), ("level", 0), ("minus", -6)):
        for suffix, width in (("Unknown", None), ("Known", 3)):
            yield tag+suffix, "foot", dict(Hf=hf, Af=40, Ap=20, Am=15, Al=25, Wf=width), ()


def catalog_fields():
    # Только ручные свидетельства. Никакого разбора CSV в рабочем API.
    for key, quantity, value, locator, status, other in (
        ("system", "system_height", 25, "S14-P278-c1e0925582 6A20=10 системная", "K", None),
        ("mount", "mounting_height", 43, "S14-P278-c1e0925582 6A20=10 монтажная", "K", None),
        ("eu", "hole_pitch", 36, "S11-P059-41b297f52c 7H13CE европейский", "спор", "ru"),
        ("ru", "hole_pitch", 38.2, "S11-P059-e1c8010a32 7H13CE российский", "спор", "eu"),
        ("title", "diameter_nominal", 30, "S14-P142-d91ff3ff5a заголовок 2R57/58", "спор", "table"),
        ("table", "diameter_nominal", 34, "S14-P208-a6be083f1d таблица 2R57/58", "спор", "title"),
        ("unresolved", "diameter_nominal", None, "S14-P142-d91ff3ff5a номинал не выбран", "спор", None),
        ("negative", "system_height", -7, "S13-P020-9755b449dd РСУ-002 и РСУ-003", "K", None),
    ):
        yield Field(ref("catalog."+key), ("src:search", 1), locator, quantity,
                    str(value) if value is not None else None, value, "mm",
                    "K" if value is not None else "?", (None, None), "каталог",
                    "Отдельное свидетельство, не параметр образца", row_status=status,
                    conflicts=(ref("catalog."+other),) if other else ())


def fixture():
    data = parse((A/"data/components.json").read_text())
    sources = [source("measure", A/"data/components.json", data["schema_version"]),
               source("families", A/"data/families.json", "0.2-proposal"),
               source("search", B0/"03_components.csv", "B.0"),
               source("scenarios", Path(__file__).resolve(), "B.2/1"),
               source("knee", A/"data/knee_catalog.json", "0.1-proposal"),
               source("design", B1/"03_geometry_design.md", "B.1"),
               source("recipe", ROOT/"scripts/v2_09_b/templates.py", "B.2/1")]
    for module in ("frames", "shapes", "zones", "records", "codec"):
        sources.append(source("module."+module, ROOT/("scripts/v2_09_b/"+module+".py"), "B.2/1"))
    fields, templates, instances = [], [], []
    names = {c["id"] for c in data["components"]}
    require(names == CARDS.keys(), "Изменился состав A")

    def add(name, recipe, origin, selected, unknowns, src, locator, cuts=()):
        family = FAMILIES[recipe]
        groups = ("local:foot", "local:socket") if recipe == "rotator" else ("local:body",)
        if origin == "reference":
            groups = ()
        template = Template(("tpl:"+name, 1), "family:"+family if family else None,
                            recipe, groups, (), ("src:"+src, 1), locator)
        templates.append(template)
        instances.append(Instance(("inst:"+name, 1), template.ref, origin, name,
                                  tuple(selected), tuple((g, None) for g in groups), unknowns, cuts))

    for entry in data["components"]:
        name = entry["id"]
        recipe, question = CARDS[name]
        card = A/entry["source"]
        sources.append(source("card."+name, card, "handoff_v02/"+card.stem))
        selected = []
        for key, p in entry["fields"].items():
            value, grade = p["value"], p["status"]
            method, deps = DERIVED[key] if grade == "R" else ("карточка A", "")
            code = name+"."+key
            conflict = {"H":"chain_sum", "chain_sum":"H", "Hp":"H_minus_Zp",
                        "H_minus_Zp":"Hp"}.get(key) if name == "G01-001" else None
            f = Field(ref(code), ("src:measure", 1), name+"/fields/"+key+" "+p["source"],
                      key, None if value is None else str(value), value, p["unit"], grade,
                      BASES.get(code, (None, None)), "обмер A", method, p["uncertainty_mm"],
                      p.get("note"), conflicts=(ref(name+"."+conflict),) if conflict else (),
                      inputs=tuple(ref(name+"."+k) for k in deps.split()))
            fields.append(f)
            selected.append(f.ref)
        add(name, recipe, "measured", selected, (question,), "card."+name, entry["source"])

    pair, = data["assembly_observations"]
    for key in ("J", "g", "sum_H_minus_J"):
        p = pair[key]
        derived = p["status"] == "R"
        fields.append(Field(ref("pair."+key), ("src:measure", 1), "assembly_observations/"+key,
                            key, str(p["value"]), p["value"], p["unit"], p["status"],
                            BASES.get("pair."+key, (None, None)), "G01-001 + G01-002, обмер A",
                            "H1+H2−J" if derived else "контроль пары", note=p["note"],
                            inputs=tuple(ref(n) for n in ("G01-001.H","G01-002.H","pair.J"))
                            if derived else ()))
    fields.extend(catalog_fields())
    for name, recipe, values, cuts in synthetic():
        selected = []
        for key, value in values.items():
            f = Field(ref(name+"."+key), ("src:scenarios", 1), "synthetic/"+name+"/"+key,
                      key, str(value) if value is not None else None, value, QUANTITIES[key][0],
                      "E" if value is not None else "?", BASES.get("T01-002."+key, (None, None)),
                      name, "условие опыта B.2")
            fields.append(f)
            selected.append(f.ref)
        add(name, recipe, "synthetic", selected, None, "scenarios", "synthetic/"+name, cuts)
    for recipe, src, locator in (("shock","families","shock"), ("pump","families","vacuum_pump"),
                                 ("knee","knee","entries"), ("connector","design","разъёмы")):
        add(recipe, recipe, "reference", (), ("Геометрия и движения неизвестны",), src, locator)
    return Snapshot(tuple(sources), tuple(fields), tuple(templates), tuple(instances), ())
