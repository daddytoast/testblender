"""Локальные рецепты. Результат привязан к полной версии своих входов."""
from dataclasses import dataclass
from .frames import Pose, require, number, vector, dot
from .records import Ref, unique, word, check_ref
from .shapes import Box, Cylinder, Part, Profile, Shape, bounds
from .zones import tube_windows, Window

ROLES = ("material", "envelope", "mating", "access", "motion", "forbidden", "candidate")
FLIP = ((1, 0, 0), (0, -1, 0), (0, 0, -1))


@dataclass(frozen=True)
class Port:
    id: str
    kind: str
    group: str
    face: Pose | None
    mount: Pose | None = None
    nominal: float | None = None
    reason: str = "Эффективная база и номинал серии не подтверждены"

    def __post_init__(self):
        require(self.kind in ("tube", "sleeve", "pyramid", "receiver", "threadOut", "custom")
                and word(self.id) and word(self.group), "Тип порта")
        require(all(p is None or isinstance(p, Pose) for p in (self.face, self.mount)),
                "Неверная рамка")
        require(self.nominal is None or number(self.nominal) > 0, "Номинал")
        if self.face is None or self.mount is None:
            require(word(self.reason), "Причина отсутствия базы")


@dataclass(frozen=True)
class Region:
    id: str
    role: str
    group: str
    shape: Shape | None
    pose: Pose | None
    assertion: str
    coverage: str
    permission: str
    reason: str

    def __post_init__(self):
        require(word(self.id) and word(self.group) and word(self.reason), "Описание региона")
        require(self.role in ROLES and self.permission in ("unknown", "forbidden"),
                "Роль или разрешение")
        require(self.assertion in ("synthetic_exact", "occupied_subset", "outer_bound",
                                   "approximation", "unknown"), "Тип утверждения")
        require(self.coverage in ("complete", "partial", "unknown"), "Охват")
        if self.shape is None or self.pose is None:
            require(self.assertion == self.coverage == "unknown", "Неизвестный регион")
        require(self.pose is None or type(self.pose) is Pose, "Рамка региона")
        require(self.shape is None or isinstance(self.shape, Shape), "Тип тела")
        if self.assertion in ("occupied_subset", "outer_bound"):
            raise ValueError("В B.2 нет протокола подтверждения физических границ")
        if self.role == "forbidden":
            require(self.permission == "forbidden", "Запрет обязателен")

    def extent(self):
        if self.shape is None or self.pose is None:
            return None
        return bounds((Part(self.shape, self.pose),))


@dataclass(frozen=True)
class Attachment:
    host: Ref | None = None
    point: tuple | None = None
    normal: tuple | None = None
    phase_deg: float | None = None

    def __post_init__(self):
        if self.host is not None:
            check_ref(self.host, "inst")
        for key in ("point", "normal"):
            if getattr(self, key) is not None:
                object.__setattr__(self, key, vector(getattr(self, key)))
        if self.normal is not None:
            require(abs(dot(self.normal, self.normal)-1) <= 1e-10, "Нужна единичная нормаль")
        if self.phase_deg is not None:
            number(self.phase_deg)


@dataclass(frozen=True)
class LocalModel:
    owner: Ref
    template: Ref
    state: str
    recipe: str
    evidence: tuple[Ref, ...]
    ports: tuple[Port, ...] | None
    regions: tuple[Region, ...] | None
    inventory: tuple[tuple[str, str], ...]
    metrics: tuple[tuple[str, object], ...]
    windows: tuple[Window, ...]
    attachment: Attachment | None

    def region(self, name):
        return next(r for r in self.regions or () if r.id == name)


FAMILIES = {
    "plain": "T01", "extended": "T01", "short": "T01", "long": "D01",
    "compact": "D01", "series": "D01", "sleeve": "V01", "male": "G01",
    "female": "G01", "lock": "L01", "valve": "P01", "rotator": "R01",
    "offset": "E01", "foot": "F01", "knee": "K01", "shock": "S01",
    "pump": None, "connector": None,
}


# Поля, без которых нельзя достоверно локализовать основной профиль рецепта.
_REQUIRED = {
    "extended": "h1 h2", "short": "h1", "series": "H",
    "long": "H h1 h2 h3 h4 D1 D2 D3 D4 D5 D_z30 sA row_B_z",
    "compact": "H h1 h4 D1 D2 D4 D5 D_z15 D_z18 D_z20 sA row_B_z",
    "sleeve": "H h1 h2 h3 h4 D1 D2 D4 D_z20 D_z24 D_z28 W S e He B",
    "male": "H Hc Ht Dt Dc Dp Hp Zp",
    "female": "H Hc Ht Dt Dc N S",
    "lock": "H Hc Ht Dt Dc_base Dp Hp Zb E T L_free L_pressed",
    "valve": "D1 D2 Dt Ht H1 H2 T",
    "rotator": "H h1 h2 h3 h4 h5 h6 D1 D2 D3 D4 D5 D6",
    "offset": "offset tilt W H",
}


def build(snapshot, item):
    template, params = snapshot.parameters(item)
    recipe = template.recipe
    require(recipe in FAMILIES, "Неизвестный рецепт")
    family = FAMILIES[recipe]
    require(template.family == ("family:"+family if family else None), "Не то семейство")
    synthetic = item.origin == "synthetic"
    require(not item.cuts or synthetic, "В B.2 исключения задаёт синтетический опыт")
    require(not item.cuts or recipe in ("extended", "short"), "Исключение вне трубки")
    if recipe in ("plain", "short", "series", "offset", "foot"):
        require(synthetic, "Вариант только для синтетики")
    v = {k: f.value for k, f in params.items()}
    ports, regions, windows, metrics = [], [], (), {}
    attachment = None
    main = "local:body"
    incomplete = set()
    no_fix = recipe in ("foot", "lock", "valve")

    def port(name, kind, z, lower=False, group=main, frame=None):
        if frame is None and z is not None:
            frame = Pose(FLIP if lower else Pose().R, (0, 0, z))
        ports.append(Port(name, kind, group, frame))

    def region(name, reason, shape=None, z=0, *, role="envelope", group=main,
               pose=None, exact=False, ban=False):
        if shape is None:
            incomplete.add(role)
        elif pose is None:
            pose = Pose(t=(0, 0, z))
        require(not exact or (synthetic and shape is not None), "Точность только на синтетике")
        assertion = "synthetic_exact" if exact else "approximation" if shape else "unknown"
        coverage = "complete" if exact else "partial" if shape else "unknown"
        permission = "forbidden" if ban or no_fix or role == "forbidden" else "unknown"
        regions.append(Region(name, role, group, shape, pose, assertion, coverage,
                              permission, reason))

    def screws(prefix, count, z, group=main):
        metrics[prefix+"_hardware"] = (z, v.get("p"), v.get("screw_diameter"))
        for j in range(count):
            region(f"{prefix}.{j+1}", "Профиль головки и фактический вылет неизвестны",
                   group=group, ban=True)
        region(prefix+".tool", "Траектория инструмента неизвестна", group=group,
               role="access", ban=True)

    def profile(stations):
        if any(z is None or diameter is None for z, diameter in stations):
            return None
        return Profile(tuple((z, diameter/2) for z, diameter in stations))

    def cylinder(diameter, length):
        if diameter is None or length is None:
            return None
        return Cylinder(diameter/2, length)

    h = v.get("H")
    require((item.origin == "reference") == (recipe in ("knee", "shock", "pump", "connector")),
            "Неверный класс экземпляра")
    if recipe in ("knee", "shock", "pump", "connector"):
        require(item.origin == "reference" and not params and item.unknowns,
                "Справочная запись без геометрии")
        return LocalModel(item.ref, template.ref, item.state, recipe, (), None, None,
                          tuple((role, "unknown") for role in ROLES), (), (), None)
    missing = tuple(k for k in _REQUIRED.get(recipe, "").split() if v.get(k) is None)
    if missing:
        # Известные входы остаются в снимке. Не угадывать опорные рамки по неполному рецепту.
        return LocalModel(item.ref, template.ref, item.state, recipe, tuple(f.ref for f in params.values()),
                          None, None, tuple((role, "unknown") for role in ROLES),
                          (("missing", missing),), (), None)
    if recipe == "plain":
        length = v.get("L_tube")
        port("start", "tube", 0, True)
        port("end", "tube", length)
        require(length != 0, "Пустая трубка")
        if length is not None:
            shape = cylinder(v.get("D0"), length)
            region("tube", "Наружный цилиндр с дисками, стенка неизвестна",
                   shape, exact=shape is not None)
        else:
            region("tube", "Длина неизвестна")
        region("bore", "Канал не восстановлен", role="material")
    elif recipe in ("extended", "short"):
        short = recipe == "short"
        first, length, d = v.get("h1"), v.get("L_tube"), v.get("L_insert")
        step = first if short else v.get("h2")
        if short:
            require("h2" not in v or v["h2"] == first, "У короткой головки h2=h1")
        require(short or step > first, "Нужна удлинённая головка")
        total, a, b = tube_windows(first, step, length, d, item.cuts, synthetic=synthetic)
        require(v.get("H_total") in (None, total), "Противоречие H_total")
        metrics.update(H_total=total, h2=step, occupied_along_tube=d)
        windows = (a, b)
        port("head", "receiver", 0, True)
        port("free", "tube", total)
        diam = v.get("D2")
        region("head", "Условный внешний цилиндр по D2, точный переход неизвестен",
               cylinder(diam, first))
        if not short:
            region("neck", "Ø на переходах не проверен",
                   cylinder(v.get("D3"), step-first), first)
            screws("adjust", 4, v.get("S"))
        else:
            region("hardware", "Нет обмера короткого исполнения")
        if length != 0:
            region("tube", "Внешний габарит, концентричность не подтверждена",
                   cylinder(v.get("D0"), length), step)
        region("seat", "Фактические посадочные поверхности неизвестны", role="mating")
        for window, diameter in ((a, v.get("D3")), (b, v.get("D0"))):
            if window.after is None:
                region(window.name, "Граница или исключение неизвестны", role="candidate")
            for n, (lo, hi) in enumerate(window.after or ()):
                region(f"{window.name}.{n+1}", "Номинальный диапазон до очной проверки",
                       cylinder(diameter, hi-lo), lo, role="candidate")
    elif recipe == "series":
        require(h is not None and h >= 40, "Гипотеза длинной серии неприменима")
        metrics["hypothesis_length"] = h-40
        if v.get("screw_diameter") is not None:
            require(all(v.get(k) is not None for k in ("sA","sB","p","D2","row_phase")),
                    "Неполный численный стенд винтов")
            # Только стенд E. Число винтов и стартовая фаза заданы рецептом, не карточкой A.
            for row, z, phase in (("a", v["sA"], 0), ("b", h-v["sB"], v["row_phase"])):
                for j in range(4):
                    radial = Pose.rotation((0,1,0), 90, (v["D2"]/2, 0, z))
                    frame = Pose.rotation((0,0,1), phase+90*j).compose(radial)
                    region(f"screw.{row}.{j+1}", "Условный выступ стенда E",
                           cylinder(v["screw_diameter"],v["p"]), pose=frame, ban=True, exact=True)
        port("a", "receiver", 0, True)
        port("b", "receiver", h)
        region("body", "Длина серии не задаёт профиль")
        if h > 40:
            region("middle", "H−40 только E", role="candidate")
    elif recipe in ("long", "compact"):
        port("a", "receiver", 0, True)
        port("b", "receiver", h)
        metrics["screw_rows"] = (v["sA"], v["row_B_z"], v.get("row_phase"), v.get("p"))
        if recipe == "long":
            stations = ((0, v["D1"]), (v["h1"], v["D2"]), (v["h2"], v["D3"]),
                        (30, v["D_z30"]), (v["h3"], v["D3"]),
                        (v["h4"], v["D4"]), (h, v["D5"]))
            region("body", "Интерполяция трёх Ø33 не подтверждает прямизну", profile(stations))
            region("band", "Границы прямого пояска неизвестны", role="candidate")
        else:
            region("endA", "Условная кромка A", profile(((0, v["D1"]), (v["h1"], v["D2"]))))
            region("endB", "Условная кромка B", profile(((v["h4"], v["D4"]), (h, v["D5"]))))
            region("middle", "z_min — только исходная метка. Интерполяция запрещена", ban=True)
            metrics["samples"] = tuple((z, v[f"D_z{z}"]) for z in (15, 18, 20))
        # Число винтов рядов не подтверждено карточкой. Отдельные места E.
        for name, z in (("rowA", v["sA"]), ("rowB", v["row_B_z"])):
            screws(name, 1, z)
        region("other_screws", "Число и азимуты остальных винтов неизвестны", ban=True)
        region("seats", "Два приёмника, внутренний контур неизвестен", role="mating")
    elif recipe == "sleeve":
        port("in", "sleeve", 0, True)
        port("out", "receiver", h)
        stations = ((0, v["D4"]), (v["h1"], v["D4"]), (v["h2"], v["D_z20"]),
                    (24, v["D_z24"]), (v["h3"], v["D_z28"]), (v["h4"], v["D2"]), (h, v["D1"]))
        region("body", "Интерполяция, заполнены отверстия", profile(stations))
        edge = v["W"]-v["D4"]/2
        reach = edge-v["D4"]/2
        overlap = max(0, min(v["h3"], v["S"])-v["h2"])
        metrics.update(ear_edge_if_centered=edge, overlap=overlap,
                       residual=v["h3"]-v["h2"]-overlap, actual_insertion=None)
        region("ear", "Только при симметричной противоположной стенке",
               Box((reach, v["B"], v["He"])), pose=Pose(t=(edge-reach/2, 0, v["e"]+v["He"]/2)),
               ban=True)
        region("slot", "Прорезь и зажим исключены", role="forbidden")
        region("bore", "Lt не задаёт d", role="mating")
        screws("adjust", 4, None)
    elif recipe in ("male", "female", "lock"):
        male = recipe != "female"
        port("thread", "threadOut", 0, True)
        port("end", "pyramid" if male else "receiver", h)
        region("thread", "Внешний диаметр без витков", cylinder(v["Dt"], v["Ht"]))
        region("body", "Диск без точных переходов или полостей",
               cylinder(v["Dc_base"] if recipe == "lock" else v["Dc"], v["Hc"]), v["Ht"])
        region("fit", "Фактическое сопряжение неизвестно", role="mating")
        if male:
            base = v["Zp"] if recipe == "male" else h-v["Hp"]
            region("pyramid", "Условный квадрат по ширине, профиль неизвестен",
                   Box((v["Dp"], v["Dp"], h-base)), pose=Pose(t=(0, 0, (base+h)/2)))
        if recipe == "male":
            metrics.update(chain=v["Ht"]+v["Hc"]+v["Hp"], residual=h-v["Zp"],
                           thread_body=v["Ht"]+v["Hc"])
        elif recipe == "female":
            screws("adjust", v["N"], v["S"])
        else:
            require(v["L_free"]-v["L_pressed"] == v["T"], "Противоречие хода кнопки")
            metrics.update(button_axis_z=v["Zb"], unsigned_offset=v["E"], offset_sign=None,
                           q_projection=((0, v["L_free"]), (v["T"], v["L_pressed"])))
            region("button", "От местной стенки. Азимут, знак E и форма стенки неизвестны")
            region("bulge", "Локальное расширение корпуса неизвестно")
            region("stroke", "Нажатие внутрь вдоль оси кнопки, известны только концы", role="motion")
            region("finger", "Доступ пальца и отпускание", role="access")
            region("lock", "Крепление исключено", role="forbidden")
    elif recipe == "valve":
        attachment = Attachment()
        region("thread", "От свободного торца, условная рамка", cylinder(v["Dt"], v["Ht"]))
        region("base", "Габарит основания", cylinder(v["D2"], v["H2"]), v["Ht"])
        region("outer", "Габарит наружной части", cylinder(v["D1"], v["H1"]), v["Ht"]+v["H2"])
        region("disc", "Диаметр известен, начальный уровень и толщина неизвестны")
        metrics.update(q_displacement=((0, 0), (v["T"], -v["T"])), installed_height=None)
        region("stroke", "Нажатие по −Z. Огибающая хода неизвестна", role="motion")
        region("finger", "Область нажатия неизвестна", role="access")
        region("air", "Проход воздуха неизвестен", role="access")
        region("valve", "Не перекрывать клапан", role="forbidden")
    elif recipe == "rotator":
        foot, socket = "local:foot", "local:socket"
        port("receiver", "receiver", 0, True, foot)
        port("tube", "sleeve", h, group=socket)
        levels = [0]+[v[f"h{i}"] for i in range(1, 7)]+[h]
        for j, (lo, hi, name) in enumerate(zip(levels, levels[1:], ("D1","D2","D3","D4","D5","D5","D6"))):
            if j == 4:
                region("section.5", "Условный переход D4 к D5", profile(((lo, v["D4"]), (hi, v["D5"]))),
                       group=socket, ban=True)
            else:
                region(f"section.{j+1}", name+" — ступенчатое приближение",
                       cylinder(v[name], hi-lo), lo, group=foot if j < 2 else socket, ban=True)
        screws("adjust", 1, None, foot)
        region("ear", "W включает винт, вылет и начало неизвестны", group=socket, ban=True)
        region("clamp_screw", "Размер головки неизвестен", group=socket, ban=True)
        region("relative", "Шейка не задаёт ход", role="motion", group=foot, ban=True)
        region("cover", "Деформация манжеты неизвестна", role="motion", group=socket, ban=True)
        region("tube_fit", "Упор условный", role="mating", group=socket)
        metrics.update(theta_limits=None, stroke=None)
    elif recipe == "offset":
        require(0 < abs(v["tilt"]) < 180 and v["offset"] != 0, "Нужны смещение и наклон")
        port("a", "custom", 0, True)
        port("b", "custom", h, frame=Pose.rotation((0, 1, 0), v["tilt"], (v["offset"], 0, h)))
        region("bridge", "Синтетический бокс между рамками",
               Box((abs(v["offset"])+v["W"], v["W"], h)),
               pose=Pose(t=(v["offset"]/2, 0, h/2)), exact=True)
    elif recipe == "foot":
        port("top", "pyramid", 0)
        metrics.update(rim_z=None if v.get("Hf") is None else -v["Hf"],
                       rim_width=v.get("Wf"), projection=None)
        if all(v.get(k) is not None for k in ("Am", "Al", "Ap", "Af")):
            metrics.update(projection=((-v["Am"], v["Al"]), (-v["Ap"], v["Af"])),
                           opening=(v["Ap"]+v["Af"], v["Am"]+v["Al"]))
        region("open", "Вертикальные экстремумы открытой конструкции неизвестны")
        region("foot", "Вся стопа, включая область под пирамидкой", role="forbidden")
        region("deformation", "Деформация неизвестна", role="motion")

    for children in (ports, regions):
        unique(tuple(child.id for child in children))
        require(all(c.group in template.groups for c in children), "Чужая локальная группа")
    inventory = {role: "partial" if any(r.role == role for r in regions) else "unknown"
                 for role in ROLES}
    if synthetic and item.unknowns == ():
        for role in ROLES:
            selected = [r for r in regions if r.role == role]
            if selected and role not in incomplete and all(r.coverage == "complete" for r in selected):
                inventory[role] = "complete"
    return LocalModel(item.ref, template.ref, item.state, recipe, tuple(f.ref for f in params.values()),
                      tuple(ports), tuple(regions), tuple(inventory.items()),
                      tuple(metrics.items()), windows, attachment)
