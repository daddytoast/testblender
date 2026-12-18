"""Описание конечных вариантов портов и канонической пары. Только стенды."""
from dataclasses import dataclass
from math import hypot, ulp, atan2, degrees
from types import MappingProxyType

from .frames import Pose, Vec, unit, cross, dot, number, require
from .records import Ref, word
from .templates import FLIP
from .gate import Key, strict

BODY = "local:body"
X = Pose(FLIP)
MATES = MappingProxyType({"receiver":"pyramid", "sleeve":"tube",
                          "threadIn":"threadOut", "custom":"custom"})
BAN = MappingProxyType({"4R57":"S14-P172-32a175362f", "4R57=WR":"S14-P173-3bc34e40f4"})
MK = "S13-P007-e6a237ac55"
PUMP = MappingProxyType({"4R180":"S14-P267-8d360464fa", "4R152":"S14-P270-71dd8f01d3"})


@dataclass(frozen=True)
class Frame:
    point: Vec | None = None
    normal: Vec | None = None
    guide: Vec | None = None
    evidence: tuple[Ref | None, Ref | None, Ref | None] = (None, None, None)

    def pose(self):
        if self.point is None or self.normal is None or self.guide is None:
            return None
        z = unit(self.normal)
        y = cross(z, unit(self.guide))
        if hypot(*y) <= 1e-12:
            return None
        y = unit(y)
        return strict(Pose(tuple(zip(cross(y, z), y, z)), self.point))


def frame(pose, src):
    if pose is None:
        return Frame()
    x, _, z = zip(*pose.R)
    return Frame(pose.t, z, x, (src,)*3)


@dataclass(frozen=True)
class Thread:
    standard: str | None
    diameter: float | None
    pitch: float | None
    profile: str | None
    hand: str | None
    execution: str | None


@dataclass(frozen=True)
class Port:
    id: str
    kind: str
    source: Ref
    group: str = BODY
    role: str | None = None
    face: Frame = Frame()
    mount: Frame = Frame()
    series: str | None = None
    nominal: float | None = None
    nominal_source: Ref | None = None
    observed: float | None = None
    thread: Thread | None = None
    contract: Ref | None = None
    variant: str | None = None
    state: str | None = None
    requires: str | None = None
    allowed: bool | None = None

    def check(self, sources, fields):
        require(word(self.id) and self.source in sources and self.role in (None,"in","out")
                and self.kind in (*MATES, *MATES.values()), "Тип, источник или роль порта")
        require(all(v is None or word(v) for v in
                    (self.series,self.variant,self.state,self.requires)), "Пустая характеристика")
        for f in (self.face, self.mount):
            for v, src in zip((f.point, f.normal, f.guide), f.evidence, strict=True):
                require((v is None and src is None) or (v is not None and src in sources),
                        "Нет основания элемента рамки")
            if f.normal is not None:
                require(abs(hypot(*f.normal)-1) <= 1e-12, "Нормаль порта")
            f.pose()
        require((self.nominal is None) == (self.nominal_source is None), "Источник номинала")
        if self.nominal is not None:
            f = fields.get(self.nominal_source)
            require(number(self.nominal)>0 and ((self.nominal_source in sources and
                    self.nominal_source[0] in ("src:bench","src:scenarios")) or
                    (f and f.quantity == "diameter_nominal" and f.value == self.nominal
                     and not f.conflicts and f.row_status not in ("спор","K?"))), "Нет номинала серии")
        if self.observed is not None:
            require(number(self.observed)>0, "Диаметр")
        if self.thread:
            t = self.thread
            require(self.kind in ("threadIn","threadOut") and t.hand in (None,"L","R")
                    and all(x is None or number(x)>0 for x in (t.diameter,t.pitch))
                    and all(x is None or word(x) for x in (t.standard,t.profile,t.execution)),
                    "Параметры резьбы")
        if self.contract:
            require(self.kind == "custom" and self.contract in sources, "Версия договора")


@dataclass(frozen=True)
class Settings:
    basis: str
    d_receiver: float | None = None
    u: float | None = None
    v: float | None = None
    phi_deg: float | None = None
    beta_deg: float | None = None
    alpha_deg: float | None = None
    tube_model: str | None = None
    measured: Pose | None = None

    def check(self):
        require(self.basis in ("face","included","measured") and
                self.tube_model in (None,"plane"), "Неизвестная база")
        require(self.d_receiver is None or number(self.d_receiver) >= 0, "Отрицательная глубина")
        require((self.basis == "measured") == (self.measured is not None), "Режим измерения")
        if self.measured:
            strict(self.measured)
            require(all(x is None for x in (self.d_receiver,self.u,self.v,self.phi_deg,
                    self.beta_deg,self.alpha_deg,self.tube_model)), "Лишние настройки измерения")

    def matrix(self):
        self.check()
        d = 0 if self.basis == "included" else self.d_receiver
        if None in (d,self.u,self.v,self.phi_deg,self.beta_deg,self.alpha_deg):
            return None
        c = Pose.rotation((0,0,1), self.phi_deg, (self.u,self.v,-d))
        return c.compose(Pose.rotation((0,1,0),self.beta_deg)).compose(
            Pose.rotation((1,0,0),self.alpha_deg)).compose(X)


@dataclass(frozen=True)
class Link:
    ref: Ref
    a: Ref
    b: Ref
    source: Ref
    settings: Settings
    mode: str = "proposed"
    pins: tuple[Key | None, Key | None] = (None, None)
    locks: tuple[str, ...] = ()
    grade: str = "E"


@dataclass(frozen=True)
class PlaneDepth:
    """Геометрия выражена в теле принимающей детали i, длины в мм."""
    status: str
    reason: str
    d_receiver: float | None
    source: Ref
    length: float | None
    origin: Vec | None = None
    normal: Vec | None = None
    tip: Vec | None = None
    tube_normal: Vec | None = None
    d_geo: float | None = None
    cosine: float | None = None
    d_tube: float | None = None
    raw_tube: float | None = None
    remainder: float | None = None
    roundoff_mm: float | None = None
    boundary_basis: str | None = None


def full_insertion(link, receiver, tube, length, mounts):
    """Распознаём точную конструкцию E, а не близость чисел."""
    s = link.settings
    if link.grade!="E" or None in (s.u,s.v,s.phi_deg,s.alpha_deg,s.beta_deg):
        return None
    if any((s.u,s.v,s.phi_deg,s.alpha_deg,s.beta_deg)):
        return None
    if receiver.pose()!=X or tube.pose() is None or tube.pose().R!=Pose().R:
        return None
    if s.basis=="face" and s.d_receiver==length:
        return "E: face, X, d=L"
    if s.basis!="included" or not mounts or mounts[1].pose()!=tube.pose():
        return None
    f = mounts[0]
    if f.normal is None:
        return None
    # Обратная оценка лишь предлагает угол. Все входные компоненты
    # должны совпасть с прямым построением без какого-либо допуска.
    beta = round(degrees(atan2(-f.normal[0],-f.normal[2])),9)
    rotation = Pose.rotation((0,1,0),beta)
    h = length*rotation.R[2][2]
    expected = Pose(rotation.R,(0,0,h)).compose(X)
    if (s.d_receiver==h and f==frame(expected,link.source) and
            tube.point[:2]==(0,0) and abs(beta)<90):
        return f"E: included, Ry({beta!r} deg) X, h=L cos(beta)"
    return None


def plane_depth(link, receiver, tube, relative, length, mounts=None):
    """Пересечение луча от торца вдоль -n_j с входной плоскостью face."""
    settings = link.settings
    d = settings.d_receiver
    inputs = (d,link.source,length)
    if settings.tube_model != "plane" or relative is None or d is None:
        missing = ("model" if settings.tube_model != "plane" else
                   "relative" if relative is None else "d_receiver")
        return PlaneDepth("unknown",missing,*inputs)
    for name,f in (("receiver",receiver),("tube",tube)):
        if f.point is None or f.normal is None:
            missing = "point" if f.point is None else "normal"
            return PlaneDepth("unknown",name+".face."+missing,*inputs)
    origin, normal = receiver.point, unit(receiver.normal)
    tip = relative.apply(tube.point)
    axis = unit(tuple(dot(row,tube.normal) for row in relative.R))
    geo = number(-dot(tuple(x-y for x,y in zip(tip,origin)),normal))
    cosine = -dot(axis,normal)
    args = (*inputs,origin,normal,tip,axis,geo,cosine)
    if geo < -1e-8:
        return PlaneDepth("conflict","отрицательная проекция",*args)
    if abs(geo-d)>1e-8:
        return PlaneDepth("conflict","d_receiver противоречит d_geo",*args)
    if abs(cosine)<=1e-8:
        return PlaneDepth("unknown","ось почти параллельна плоскости",*args)
    if cosine<0:
        return PlaneDepth("conflict","неверное направление оси",*args)
    if length is None:
        return PlaneDepth("unknown","L_tube",*args)
    # Вблизи нуля допустим только явно заданный E-ноль. Остаток виден в d_geo.
    if d == 0 and link.grade=="E":
        return PlaneDepth("defined","явный ноль E",*args,0.0,
                          raw_tube=number(geo/cosine),remainder=length-geo/cosine,
                          boundary_basis="E: d=0")
    if geo<=0:
        return PlaneDepth("unknown","знак глубины не подтверждён",*args)
    raw = number(geo/cosine)
    remain = number(length-raw)
    scale = max(1,length,raw,*(abs(x) for x in (*origin,*tip,*tube.point,*relative.t)))
    # Защитная полоса для нормировок, композиции и плохо обусловленного деления.
    error = number(1024*ulp(float(scale))/cosine)
    extra = dict(raw_tube=raw,remainder=remain,roundoff_mm=error)
    if remain < -error:
        return PlaneDepth("conflict","пересечение вне длины трубки",*args,**extra)
    if remain <= error:
        proof = full_insertion(link,receiver,tube,length,mounts)
        if not proof:
            return PlaneDepth("unknown","неопределённая граница L",*args,**extra)
        return PlaneDepth("defined","аналитическая граница E",*args,length,
                          boundary_basis=proof,**extra)
    return PlaneDepth("defined","d_geo/cosine",*args,raw,**extra)


@dataclass(frozen=True)
class Connection:
    ref: Ref
    receiver: Key
    mate: Key
    rule: str
    sources: tuple[Ref, ...]
    mode: str
    settings: Settings
    locks: tuple[str, ...]
    fit: str
    reasons: tuple[str, ...]
    orientation: str
    relative: Pose | None
    matrix: Pose | None
    d_tube: float | None
    states: tuple[str | None, str | None]
    grade: str
    depth: PlaneDepth | None
    physical: str = "unknown"
    permission: str = "unknown"


def fit(a, b, article_a=None, article_b=None):
    """Тип, не допуск. Сначала все доказанные исключения."""
    missing, conflicts = [], []
    for x, y in ((article_a,article_b),(article_b,article_a)):
        if x in BAN and y in ("2R49","2R50","4R95","4R98"):
            conflicts.append(BAN[x])
    if (MATES.get(a.kind) != b.kind and MATES.get(b.kind) != a.kind):
        conflicts.append("kind")
    if a.role is not None and a.role == b.role:
        conflicts.append("role")
    for p in (a,b):
        if p.allowed is False or (p.requires and p.state and p.requires != p.state):
            conflicts.append("constraint")
        if p.allowed is None or (p.requires and not p.state):
            missing.append("constraint")
    def compare(name, x, y):
        if x is None or y is None:
            missing.append(name)
        elif x != y:
            conflicts.append(name)
    if a.kind in ("sleeve","tube","receiver","pyramid"):
        compare("series",a.series,b.series)
        if a.kind in ("sleeve","tube") or a.nominal is not None or b.nominal is not None:
            compare("nominal",a.nominal,b.nominal)
    elif a.kind == "custom":
        compare("contract",a.contract,b.contract)
    else:
        for name in Thread.__dataclass_fields__:
            compare(name,getattr(a.thread,name,None),getattr(b.thread,name,None))
    return ("conflict" if conflicts else "unknown" if missing else "match",
            tuple(dict.fromkeys(conflicts+missing)))


def connect(link, left, right, a, b, lengths=None):
    status, reasons = fit(a,b,left.article,right.article)
    if status == "conflict":
        return None, reasons
    if a.kind not in MATES:
        a,b,left,right = b,a,right,left
    settings = link.settings
    c = settings.matrix()
    basis = "mount" if settings.basis == "included" else "face"
    i, j = getattr(a,basis).pose(), getattr(b,basis).pose()
    rel = settings.measured
    depth = None
    if c and i and j:
        rel = i.compose(c).compose(j.inverse())
    if a.kind=="sleeve":
        length = (lengths or {}).get(right.owner,right.length)
        depth = plane_depth(link,a.face,b.face,rel,length,(a.mount,b.mount))
        if depth.status!="defined":
            reasons += (depth.reason,)
    if rel is None:
        reasons += tuple(k for k, v in (("F_i",i),("F_j",j),("C",c)) if v is None)
    evidence = tuple(dict.fromkeys(x for x in (link.source,a.source,b.source,
                     a.nominal_source,b.nominal_source,a.contract,left.catalog,right.catalog,
                     *getattr(a,basis).evidence,*getattr(b,basis).evidence,
                     *a.face.evidence,*b.face.evidence) if x))
    return Connection(link.ref,(left.owner,"port",a.id),(right.owner,"port",b.id),
                      "pairs/1",evidence,link.mode,settings,link.locks,status,reasons,
                      "measured" if settings.measured else "defined" if rel else "unknown",
                      rel,c,depth.d_tube if depth else None,(a.state,b.state),
                      link.grade if rel else "unknown",depth), ()
