"""Конечный поиск назначений и перенос рамок вдоль графа."""
from collections import deque
from dataclasses import dataclass, replace, fields
from math import atan2, hypot
from itertools import product

from .connections import (BODY, MK, PUMP, Frame, Port, Link, Connection, PlaneDepth,
                          Settings, X, connect, frame)
from .frames import Pose, require
from .records import Snapshot, Ref, unique, check_ref, check_id, word
from .gate import Key, resolve, strict, validate
from .zones import tube_windows

MM = 1e-8
RAD = 1e-10


@dataclass(frozen=True)
class Mark:
    id: str
    role: str
    group: str
    pose: Pose | None


@dataclass(frozen=True)
class Node:
    owner: Ref
    recipe: str
    groups: tuple[str, ...]
    ports: tuple[Port, ...] | None
    regions: tuple[Mark, ...] | None
    source: Ref
    article: str | None = None
    catalog: Ref | None = None
    state: str | None = None
    orientation_deg: float | None = None
    initial: Pose | None = None
    radius: float | None = None
    length: float | None = None


@dataclass(frozen=True)
class Anchor:
    owner: Ref
    pose: Pose
    fixed: bool
    source: Ref
    grade: str = "E"


@dataclass(frozen=True)
class SideMount:
    child: Ref
    host: Ref
    group: str
    frame: Frame
    correction: Pose
    source: Ref
    grade: str = "E"


@dataclass(frozen=True)
class Button:
    key: Key
    sign: int
    azimuth_deg: float
    source: Ref


@dataclass(frozen=True)
class Assembly:
    local: Snapshot
    nodes: tuple[Node, ...]
    links: tuple[Link, ...]
    order: tuple[Ref, ...]
    anchors: tuple[Anchor, ...] = ()
    mounts: tuple[SideMount, ...] = ()
    buttons: tuple[Button, ...] = ()
    side: str | None = None
    budget: int = 10000
    mirror_E: bool = False
    anatomy: Pose | None = None


def local_node(s, item, model=None):
    """Порты из рецепта. Кандидаты A/B определяются только после выбора связи."""
    if model is None:
        model = validate(replace(s,instances=(item,)))[item.ref]
    t, _ = s.parameters(item)
    def face(p):
        f = frame(p.face,t.source)
        if item.origin=="measured":
            # Условная ось локальной модели не подтверждает фазу установки.
            f = replace(f,guide=None,evidence=(*f.evidence[:2],None))
        return f
    ports = None if model.ports is None else tuple(
        Port(p.id,p.kind,t.source,p.group,face=face(p)) for p in model.ports)
    marks = None if model.regions is None else tuple(
        Mark(r.id,r.role,r.group,r.pose) for r in model.regions
        if not (model.windows and r.role == "candidate"))
    return Node(item.ref,t.recipe,t.groups,ports,marks,t.source)


def check_local(node, s, item, model):
    t, _ = s.parameters(item)
    require((node.recipe,node.groups,node.source)==(t.recipe,t.groups,t.source),
            "Нет соответствия локальной модели")
    expected = local_node(s,item,model)
    require(node.regions == expected.regions, "Потеря или изменение региона")
    require((node.ports is None)==(expected.ports is None) and
            len(node.ports or ()) == len(expected.ports or ()), "Состав портов")
    for p in node.ports or ():
        original = resolve({item.ref:model},item.ref,item.key("port",p.id),"port",p.group)
        base = next(v for v in expected.ports if v.id==p.id)
        # В E допускается скрыть компоненту торца вместе со ссылкой, но не изменить её.
        require(p.kind == original.kind and all(
            value is None or (value,src)==(expected_value,expected_src)
            for value,src,expected_value,expected_src in zip(
                (p.face.point,p.face.normal,p.face.guide),p.face.evidence,
                (base.face.point,base.face.normal,base.face.guide),base.face.evidence,
                strict=True)), "Подмена торца")
        if item.origin != "synthetic":
            require(p == base, "Подмена базы A")
    require(node.article is None and node.radius is None and node.length is None,
            "Подмена локальной модели")


def check_rig(n):
    require(n.recipe in ("rig","cylinder","service") and n.regions is not None
            and n.ports is not None and n.groups, "Нет описания стенда")
    if n.recipe == "cylinder":
        require(n.radius and n.radius>0 and n.length and n.length>0, "Размер цилиндра")
    else:
        require(n.radius is None and n.length is None, "Нет цилиндра")
    if n.article in PUMP:
        require(n.recipe=="service" and not n.ports and len(n.groups)==2, "Резерв насоса")
        if n.article == "4R152":
            require(n.state in ("attached","removed"), "Состояние насоса")
        else:
            require(n.state is None and n.orientation_deg is None, "Нет режима снятия")
    else:
        require(n.recipe!="service", "Неизвестный насос")
    if n.article in ("МК-008","МК-008-01"):
        lower = "pyramid" if n.article=="МК-008" else "sleeve"
        require({p.id:p.kind for p in n.ports} == {"upper":"pyramid","lower":lower},
                "Исполнение МК-008")


def check(a):
    models = validate(a.local)
    sources = {s.ref for s in a.local.sources}
    data = {f.ref:f for f in a.local.fields}
    items = {i.ref:i for i in a.local.instances}
    nodes = {n.owner:n for n in a.nodes}
    unique(tuple(n.owner[0] for n in a.nodes))
    unique(a.order)
    require(set(a.order)==nodes.keys() and items.keys() <= nodes.keys(), "Состав и порядок")
    require(a.side in (None,"left","right") and a.budget >= 0, "Сторона или бюджет")
    if a.anatomy:
        strict(a.anatomy)
    if a.mirror_E:
        require(a.side is not None and all(i.origin=="synthetic" for i in items.values())
                and all(not n.article and all(not p.kind.startswith("thread") for p in n.ports or ())
                        for n in a.nodes), "Только зеркало стенда E без резьбы")
    for n in a.nodes:
        check_ref(n.owner,"inst")
        require(n.source in sources and (n.catalog is None or n.catalog in sources), "Источник узла")
        if n.article:
            require(n.catalog == ("src:search",1) and n.catalog in sources, "Нет локатора B.0")
        unique(n.groups)
        for g in n.groups:
            check_id(g,"local")
        if n.initial:
            strict(n.initial)
        if n.owner in models:
            check_local(n,a.local,items[n.owner],models[n.owner])
        else:
            check_rig(n)
        for kind, children in (("port",n.ports),("region",n.regions)):
            unique(tuple(p.id for p in children or ()))
            for p in children or ():
                require(p.group in n.groups and word(p.id), "Нет локальной группы")
                if kind=="port":
                    p.check(sources,data)
                else:
                    require(word(p.role), "Роль области")
                    if p.pose:
                        strict(p.pose)
    unique(tuple(e.ref[0] for e in a.links))
    taken = set()
    for e in a.links:
        check_ref(e.ref,"edge")
        require(e.grade=="E","Нет подтверждённого измерения позы M")
        require(e.source in sources and e.a!=e.b and e.a in nodes and e.b in nodes,
                "Владелец или версия связи")
        require(e.mode in ("proposed","manual","declared"), "Режим связи")
        unique(e.locks)
        require(set(e.locks) <= {"pins",*(f.name for f in fields(Settings))}, "Неизвестный замок")
        if "pins" in e.locks or e.mode!="proposed" or e.settings.measured:
            require(all(e.pins),"Требуются точные концы")
        e.settings.check()
        for owner, key in zip((e.a,e.b),e.pins,strict=True):
            n = nodes[owner]
            require(n.recipe not in ("valve","service"),"Не осевой узел")
            if owner in items and items[owner].origin=="measured":
                require(e.settings.measured is None,"Ручная матрица E не задаёт позу пары A")
                require(e.settings.d_receiver is None and e.settings.tube_model is None,
                        "Глубина для реального экземпляра не подтверждена")
            if key:
                p = next((p for p in n.ports or () if p.id==key[2]),None)
                resolve(nodes,owner,key,"port",p.group if p else None,taken)
                taken.add(key)
    unique(tuple(h.owner for h in a.anchors))
    for h in a.anchors:
        require(h.grade=="E","Нет измеренного якоря M")
        require(h.owner in nodes and h.source in sources, "Якорь")
        strict(h.pose)
    unique(tuple(m.child for m in a.mounts))
    for m in a.mounts:
        require(m.grade=="E","Нет измеренной боковой привязки M")
        require(m.child in nodes and nodes[m.child].recipe=="valve" and m.host in nodes
                and nodes[m.host].recipe!="valve" and m.group in nodes[m.host].groups
                and m.source in sources and all(h.owner!=m.child for h in a.anchors),
                "Владелец привязки")
        Port("side","custom",m.source,face=m.frame).check(sources,data)
        strict(m.correction)
    unique(tuple(b.key for b in a.buttons))
    for b in a.buttons:
        owner = b.key[0]
        resolve(nodes,owner,b.key,"region",BODY)
        require(nodes[owner].recipe=="lock" and b.key[2]=="button" and b.sign in (-1,1)
                and b.source in sources, "Знак или область кнопки")
    return nodes,models


@dataclass(frozen=True)
class Position:
    owner: Ref
    root: Ref
    relative: Pose | None
    world: Pose | None
    path: tuple[Ref, ...]
    method: str = "local_root"
    grade: str = "unknown"
    sources: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class Residual:
    owner: Ref
    first: tuple[Ref, ...]
    second: tuple[Ref, ...]
    delta: Pose
    mm: float
    radians: float
    reason: str


def residual(p, other, path, reason):
    base = p.world if p.world is not None else p.relative
    d = base.inverse().compose(other)
    r = d.R
    sine = hypot(r[2][1]-r[1][2],r[0][2]-r[2][0],r[1][0]-r[0][1])/2
    angle = atan2(sine,(sum(r[i][i] for i in range(3))-1)/2)
    return Residual(p.owner,p.path,path,d,hypot(*d.t),angle,reason)


def propagate(a, nodes, edges):
    graph = {k:[] for k in nodes}
    sources = {e.ref:e.sources for e in edges}
    for e in edges:
        if e.relative:
            i,j = e.receiver[0], e.mate[0]
            graph[i].append((e.ref,j,e.relative))
            graph[j].append((e.ref,i,e.relative.inverse()))
    anchors = {h.owner:h for h in a.anchors}
    positions, checks, used = {}, [], set()
    roots = sorted(nodes,key=lambda k:(0 if k in anchors and anchors[k].fixed
                                      else 1 if k in anchors else 2,k))
    for root in roots:
        if root in positions:
            continue
        base = anchors[root].pose if root in anchors else None
        positions[root] = Position(root,root,Pose(),base,(root,))
        if base:
            h = anchors[root]
            positions[root] = replace(positions[root],method="fixed" if h.fixed else "anchor",
                                      grade=h.grade,sources=(h.source,))
        queue = deque([root])
        while queue:
            i = queue.popleft()
            p = positions[i]
            for ref,j,delta in sorted(graph[i]):
                if ref in used:
                    continue
                used.add(ref)
                path = p.path+(ref,j)
                rel = p.relative.compose(delta)
                world = base.compose(rel) if base else None
                if j in positions:
                    checks.append(residual(positions[j],world or rel,path,"cycle"))
                else:
                    positions[j] = Position(j,root,rel,world,path,"edge","E",
                                            tuple(dict.fromkeys(p.sources+sources[ref])))
                    queue.append(j)
    for k,h in sorted(anchors.items()):
        p = positions[k]
        if k != p.root and h.fixed:
            target = Position(k,k,Pose(),h.pose,(k,))
            checks.append(residual(target,p.world,p.path,"anchors"))
            positions[k] = replace(p,world=h.pose,method="fixed",grade=h.grade,
                                   sources=tuple(dict.fromkeys(p.sources+(h.source,))))
    for m in a.mounts:
        f = m.frame.pose()
        p = positions[m.host]
        evidence = tuple(dict.fromkeys(p.sources+(m.source,)+tuple(
            src for src in m.frame.evidence if src)))
        if f:
            offset = f.compose(m.correction)
            positions[m.child] = Position(m.child,p.root,p.relative.compose(offset),
                p.world.compose(offset) if p.world else None,p.path+(m.child,),
                "side",m.grade,evidence)
        else:
            positions[m.child] = Position(m.child,p.root,None,None,p.path+(m.child,),
                                          "side_incomplete","unknown",evidence)
    return tuple(positions[k] for k in sorted(nodes)), tuple(checks)

def rigid_groups(a, nodes, edges):
    parts = {(k,g):{(k,g)} for k,n in nodes.items() for g in n.groups}
    def merge(i,j):
        merged = parts[i] | parts[j]
        for x in merged:
            parts[x] = merged
    def endpoint(key):
        n = nodes[key[0]]
        return n.owner, next(p.group for p in n.ports if p.id==key[2])
    for e in edges:
        merge(endpoint(e.receiver),endpoint(e.mate))
    for m in a.mounts:
        merge((m.child,BODY),(m.host,m.group))
    labels = {(i.ref,g):v for i in a.local.instances for g,v in i.group_map if v}
    assigned = {}
    for key,label in labels.items():
        merge(key,assigned.setdefault(label,key))
    for k,n in nodes.items():
        if n.recipe=="rotator":
            require((k,"local:foot") not in parts[k,"local:socket"], "Жёсткий мост R01")
    for group in parts.values():
        require(len({labels[x] for x in group if x in labels})<=1,"Разные заданные группы")
    return tuple(sorted({tuple(sorted(v)) for v in parts.values()}))


def windows(s, edges):
    depth = {c.mate[0]:c.d_tube for c in edges if c.mate[2]=="free"}
    result = []
    for item in s.instances:
        t, fields = s.parameters(item)
        if t.recipe in ("extended","short"):
            v = {k:f.value for k,f in fields.items()}
            if v.get("h1") is None or t.recipe=="extended" and v.get("h2") is None:
                continue
            h, first, second = tube_windows(v["h1"], v.get("h2",v["h1"]), v.get("L_tube"),
                depth.get(item.ref),item.cuts,synthetic=item.origin=="synthetic")
            result.append((item.ref,h,first,second))
    return tuple(result)


def symmetric(n, a):
    """Доказательство только для идеального цилиндра E с двумя одинаковыми торцами."""
    if (n.recipe!="cylinder" or n.regions or len(n.groups)!=1 or len(n.ports)!=2 or n.article
            or any(h.owner==n.owner for h in a.anchors)
            or any(m.host==n.owner for m in a.mounts)):
        return False
    p,q = sorted(n.ports,key=lambda p:p.id)
    if (p.allowed is not True or p.kind!="tube" or p.variant or p.mount!=Frame()
            or replace(p,id=q.id,face=q.face)!=q):
        return False
    ends = {Pose(X.R,(0,0,-n.length/2)),Pose(t=(0,0,n.length/2))}
    return {p.face.pose(),q.face.pose()} == ends


@dataclass(frozen=True)
class RegionState:
    key: Key
    group: str
    role: str
    shape_known: bool
    pose_known: bool
    coverage: str
    assertion: str
    permission: str


@dataclass(frozen=True)
class SpatialState:
    owner: Ref
    template: Ref | None
    world_known: bool
    relative_known: bool
    group_map: tuple
    inventory: tuple
    regions: tuple[RegionState, ...] | None
    window_edge: Ref | None
    reasons: tuple[str, ...]


def common_frame(first, second):
    """Только определённость системы координат. Никаких проверок тел."""
    if first.world is not None and second.world is not None:
        return "world"
    if first.root==second.root and first.relative is not None and second.relative is not None:
        return "relative"
    return None


def spatial_states(a,nodes,models,positions,edges,intervals):
    items = {i.ref:i for i in a.local.instances}
    windows_by_owner = {k:(first,second) for k,_,first,second in intervals}
    for p in positions:
        n = nodes[p.owner]
        model = models.get(p.owner)
        reasons = []
        if p.world is None:
            reasons.append("world_unknown")
        if p.relative is None:
            reasons.append("relative_unknown")
        if n.recipe in ("knee","pump","shock","connector","service"):
            reasons.append("reference_only")
        if n.recipe=="rotator":
            reasons.append("motion_unknown")
        if any(c.fit!="match" for c in edges if p.owner in (c.receiver[0],c.mate[0])):
            reasons.append("fit_unknown")
        group_map = items[p.owner].group_map if model else tuple((g,None) for g in n.groups)
        if not group_map or any(target is None for _,target in group_map):
            reasons.append("group_map_incomplete")
        inventory = model.inventory if model else ()
        if not inventory or any(state!="complete" for _,state in inventory):
            reasons.append("inventory_incomplete")
        regions = None
        if model and model.regions is not None:
            regions = tuple(RegionState((p.owner,"region",r.id),r.group,r.role,
                            r.shape is not None,r.pose is not None,r.coverage,
                            r.assertion,r.permission) for r in model.regions
                            if not (model.windows and r.role=="candidate"))
        if not regions:
            reasons.append("no_region_geometry")
        elif any(not r.shape_known or not r.pose_known or r.coverage!="complete" for r in regions):
            reasons.append("regions_incomplete")
        edge = None
        if n.recipe in ("short","extended"):
            edge = next((c.ref for c in edges if c.mate==(p.owner,"port","free")),None)
            if p.owner not in windows_by_owner or any(
                    w.status=="unknown" for w in windows_by_owner[p.owner]):
                reasons.append("windows_incomplete")
        yield SpatialState(p.owner,model.template if model else None,p.world is not None,
                           p.relative is not None,group_map,inventory,regions,edge,tuple(reasons))


@dataclass(frozen=True)
class Solution:
    connections: tuple[Connection, ...]
    positions: tuple[Position, ...]
    residuals: tuple[Residual, ...]
    groups: tuple
    windows: tuple
    spatial: tuple[SpatialState, ...]
    spatial_complete: bool


@dataclass(frozen=True)
class Failure:
    path: tuple
    reasons: tuple[str, ...]
    residuals: tuple[Residual, ...] = ()
    depth: PlaneDepth | None = None


@dataclass(frozen=True)
class Result:
    status: str
    chosen: Solution | None
    alternatives: tuple[Solution, ...]
    excluded: tuple[Failure, ...]
    explored: int
    incomplete: tuple[str, ...]


def solve(a):
    nodes,models = check(a)
    lengths = {}
    for item in a.local.instances:
        _,params = a.local.parameters(item)
        if "L_tube" in params:
            lengths[item.ref] = params["L_tube"].value
    links = sorted(a.links,key=lambda e:e.ref)
    excluded, variants, incomplete = [], [], []
    visited = 0

    def choices(k,pin):
        n = nodes[k]
        if n.ports is None:
            incomplete.append(k[0]+":ports")
        return sorted((p for p in n.ports or () if pin is None or p.id==pin[2]),key=lambda p:p.id)

    def visit(edges, used, selected, path):
        nonlocal visited
        if len(edges)==len(links):
            try:
                groups = rigid_groups(a,nodes,edges)
                intervals = windows(a.local,edges)
            except ValueError as exc:
                excluded.append(Failure(path,(str(exc),)))
                return
            positions, checks = propagate(a,nodes,edges)
            if any(r.mm>MM or r.radians>RAD for r in checks):
                excluded.append(Failure(path,("closure",),checks))
                return
            states = tuple(spatial_states(a,nodes,models,positions,edges,intervals))
            complete = bool(states) and all(not x.reasons for x in states)
            variants.append(Solution(edges,positions,checks,groups,intervals,states,complete))
            return
        link = links[len(edges)]
        one,two = (choices(k,p) for k,p in zip((link.a,link.b),link.pins))
        if not one or not two:
            excluded.append(Failure(path+((link.ref,),),("ports",)))
        for p,q in product(one,two):
            if visited >= a.budget:
                incomplete.append("budget")
                return
            visited += 1
            keys = ((link.a,"port",p.id),(link.b,"port",q.id))
            route = path+((link.ref,*keys),)
            if used.intersection(keys):
                excluded.append(Failure(route,("occupied",)))
                continue
            options = {k:v.variant for k,v in ((link.a,p),(link.b,q)) if v.variant}
            if any(selected.get(k,v)!=v for k,v in options.items()):
                excluded.append(Failure(route,("variant",)))
                continue
            c, why = connect(link,nodes[link.a],nodes[link.b],p,q,lengths)
            if c is None:
                excluded.append(Failure(route,why))
                continue
            if c.depth and c.depth.status=="conflict":
                excluded.append(Failure(route,(c.depth.reason,),depth=c.depth))
                continue
            visit(edges+(c,),used.union(keys),selected|options,route)

    visit((),set(),{},())
    def result(status,chosen=None):
        return Result(status,chosen,tuple(variants),tuple(excluded),visited,tuple(dict.fromkeys(incomplete)))
    if incomplete:
        return result("unknown")
    if not variants:
        return result("conflict")
    unknown = any(c.fit=="unknown" for s in variants for c in s.connections)
    if unknown:
        # Единственный явно выбранный путь может нести измеренную позу при unknown fit.
        manual = len(variants)==1 and all(c.fit=="match" or c.orientation=="measured"
                                        for c in variants[0].connections)
        return result("unknown", variants[0] if manual else None)
    if len(variants)>1:
        if any(c.relative is None or c.orientation=="unknown"
               for s in variants for c in s.connections):
            return result("unknown")
        def signature(s):
            return tuple((key[0],None if symmetric(nodes[key[0]],a) else key[2])
                         for c in s.connections for key in (c.receiver,c.mate))
        if len({signature(s) for s in variants})>1:
            return result("ambiguous")
        return result("equivalent",variants[0])
    if not links or any(c.orientation=="unknown" for c in variants[0].connections):
        return result("unknown",variants[0])
    return result("unique",variants[0])


def reflect(p):
    if p is None:
        return None
    sign = (-1,1,1)
    return Pose(tuple(tuple(x*sign[i]*sign[j] for j,x in enumerate(row))
                      for i,row in enumerate(p.R)),tuple(x*s for x,s in zip(p.t,sign)))


def presentation(a, solution):
    """Отражение обеих систем координат только для явного E."""
    show = reflect if a.mirror_E else lambda p:p
    def placement(p):
        return replace(p,relative=show(p.relative),world=show(p.world))
    result = dict(side=a.side, anatomy=show(a.anatomy), nodes=[], buttons=[], services=[],
                  positions=tuple(placement(p) for p in solution.positions) if solution else None)
    if solution:
        result["relations"] = tuple((e.ref,show(e.relative),show(e.matrix))
                                    for e in solution.connections)
    for n in a.nodes:
        result["nodes"].append(dict(owner=n.owner,
            locator=MK if n.article in ("МК-008","МК-008-01") else PUMP.get(n.article),
            permission="forbidden" if n.recipe in
            ("foot","lock","valve") else "unknown",
            ports=None if n.ports is None else tuple((p.id,show(p.face.pose()),show(p.mount.pose()))
                                                  for p in n.ports),
            regions=None if n.regions is None else tuple(replace(r,pose=show(r.pose)) for r in n.regions)))
        if n.article in PUMP:
            mechanical = n.article=="4R180"
            result["services"].append(dict(owner=n.owner,locator=PUMP[n.article],
                interfaces=("disc","pyramid interface") if mechanical else ("plate4","plate4"),
                channels=None if mechanical else 2,operation="torsion/shock" if mechanical else None,
                limits=None,orientation_deg=n.orientation_deg,service=n.state,trajectory=None))
        if n.recipe=="rotator":
            result["services"].append(dict(owner=n.owner,stroke=None,angle=None))
        if n.recipe=="lock":
            b = next((b for b in a.buttons if b.key[0]==n.owner),None)
            result["buttons"].append((n.owner,b.sign if b else None,b.azimuth_deg if b else None))
    return result
