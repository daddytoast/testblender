"""Статическая пара B.4. Только выбранное состояние или явно описанный стенд E."""
from dataclasses import dataclass, asdict
from fractions import Fraction as Q
from functools import lru_cache
from math import inf, nextafter

from . import codec, snapshot
from .assembly import common_frame
from .frames import Pose, I, require
from .records import Ref, check_ref, word
from .shapes import Shape, Box, Tube, Cylinder, Frustum, Profile
from .mesh4 import Mesh, mesh_pair, triangulate, bracket, LIMIT_MM
from .analytic4 import analytic, bounds, mask_boxes, permutation

VERSION = "2.09-B.4/2"
ENGINE = "static/2"
MIN_SIZE = 1e-12
Key = tuple[Ref,str,str]
FUNCTION = ("channel","access","service")
KNOWN = ("synthetic_exact","occupied_subset")


@dataclass(frozen=True)
class Stand:
    key: Key
    group: str
    state: str
    source: str
    shape: Shape | Mesh | None
    pose: Pose | None
    role: str = "material"
    assertion: str = "synthetic_exact"
    coverage: str = "complete"
    inventory: str = "complete"
    basis: str | None = None
    n: int = 0
    phase_deg: float = 0
    diagonal: int = 0


@dataclass(frozen=True)
class Select:
    key: Key
    group: str


@dataclass(frozen=True)
class Graph:
    ref: Ref
    digest: str
    document: str


def graph(project):
    return Graph(project.current.ref,project.current.digest,snapshot.dumps(project))


@dataclass(frozen=True)
class Joint:
    edge: Ref
    ports: tuple[Key,Key]
    pair: tuple[Key,Key]
    states: tuple[str,str]


@dataclass(frozen=True)
class Mask:
    ref: Ref
    binding: Joint
    region: Box
    pose: Pose
    basis: str | None


@dataclass(frozen=True)
class Query:
    ref: Ref
    first: tuple[Stand | Select,...]
    second: tuple[Stand | Select,...]
    assembly: Graph | None = None
    q_clearance: float = 2
    epsilon: float = 0.02
    budget: int = 1000000
    q_button: float | None = None
    joint: Joint | None = None
    mask: Mask | None = None
    obstacle_inventory: str = "unknown"
    obstacle_basis: str | None = None


@lru_cache(maxsize=16)
def read_graph(graph):
    p = snapshot.loads(graph.document)
    require(type(p) is snapshot.Project,"Ожидался проект graph/3")
    require((p.current.ref,p.current.digest)==(graph.ref,graph.digest),"stale assembly")
    require(p.current.result.chosen is not None,"Нет выбранного решения")
    return p


def check_pose(pose):
    if pose is not None:
        require(all(abs(x)<=LIMIT_MM for x in pose.t),"Перенос вне диапазона B.4")
    return pose


def check_geometry(shape,pose):
    check_pose(pose)
    if shape is None or isinstance(shape,Mesh):
        return  # координаты Mesh проверены конструктором
    if isinstance(shape,Box):
        sizes = shape.size
    elif isinstance(shape,Cylinder):
        sizes = (shape.radius,shape.length)
        if isinstance(shape,Tube):
            sizes += (shape.inner,shape.radius-shape.inner)
    elif isinstance(shape,Frustum):
        sizes = (shape.length,shape.bottom,shape.top)
    else:
        require(isinstance(shape,Profile),"Неизвестный тип геометрии")
        require(all(abs(z)<=LIMIT_MM for z,r in shape.stations),"Координата профиля B.4")
        sizes = tuple(r for z,r in shape.stations)+tuple(
            b[0]-a[0] for a,b in zip(shape.stations,shape.stations[1:]))
    require(all(v==0 or MIN_SIZE<=v<=LIMIT_MM for v in sizes),"Размер вне диапазона B.4")


def check_input(query):
    require(type(query) is Query,"Тип запроса")
    snapshot.immutable(query)
    q = codec._decode(Query,codec.parse(snapshot.encode(asdict(query))))
    check_ref(q.ref,"check")
    require(q.first and 0<=q.epsilon<q.q_clearance and q.budget>0,"Порог, бюджет или выборка")
    require(q.q_clearance<=LIMIT_MM,"Порог вне диапазона B.4")
    require(q.q_button in (None,0,5),"Состояние кнопки E")
    require(q.obstacle_inventory in ("complete","partial","unknown") and
            (q.obstacle_inventory!="complete" or word(q.obstacle_basis)),"Охват препятствий")
    project = read_graph(q.assembly) if q.assembly else None
    owners,items,meshes = {},{},{}
    for a in q.first+q.second:
        k = a.key
        check_ref(k[0],"inst")
        require(k[1]=="region" and word(k[2]) and word(a.group) and k not in items,"Ключ региона")
        require(owners.setdefault(k[0][0],k[0])==k[0],"Смешаны ревизии")
        items[k] = a
        if type(a) is Select:
            require(project is not None,"Нет входа graph/3")
            continue
        check_geometry(a.shape,a.pose)
        require(not project or all(n.owner[0]!=k[0][0] for n in project.current.inputs.nodes),
                "Подмена региона стендом")
        require(word(a.state) and word(a.source) and a.role in FUNCTION+(
            "material","shell","envelope","cavity","hole","unknown","candidate"),"Источник или роль")
        require(a.assertion in KNOWN+("approximation","unknown","outer_bound"),"Утверждение")
        if a.assertion in ("occupied_subset","outer_bound"):
            require(word(a.basis) and a.role==("material" if a.assertion=="occupied_subset"
                                                else "envelope"),"Нет предпосылки включения")
        require(all(x in ("complete","partial","unknown") for x in (a.coverage,a.inventory)),
                "Охват")
        if a.shape is None or a.pose is None:
            require(a.coverage==a.assertion=="unknown","Неизвестны форма/поза")
        if type(a.shape) is Mesh:
            require(meshes.setdefault(a.shape.ref,a.shape)==a.shape,"Подмена сетки")
        require((a.n==0 or 3<=a.n<=1024) and a.diagonal in (0,1)
                and abs(a.phase_deg)<=360,"Параметры сетки")
    if q.joint:
        j = q.joint
        check_ref(j.edge,"edge")
        require(j.pair[0] in [x.key for x in q.first] and j.pair[1] in [x.key for x in q.second]
                and j.pair[0][0]!=j.pair[1][0],"Сосед")
        for k,port,state in zip(j.pair,j.ports,j.states):
            x = items[k]
            require(type(x) is Stand and port[:2]==(k[0],"port") and word(port[2])
                    and state==x.state and x.role=="material","Связь E")
    if q.mask:
        check_geometry(q.mask.region,q.mask.pose)
        check_ref(q.mask.ref,"mask")
        require(q.mask.binding==q.joint,"Маска не соответствует связи")
    return q,project


def middle(length,start,end):
    if start is None or end is None:
        return None
    require(0<=start<=length and 0<=end<=length,"Глубина вне трубки")
    hi = Q(length)-Q(end)
    if hi<=start:
        return ()
    end = bracket(hi*hi)[0]
    return ((start,end),) if end>start else None


def context(p,owner):
    s = p.current.result.chosen
    recipe = next(x.recipe for x in p.current.inputs.nodes if x.owner==owner)
    if recipe=="plain":
        tube = snapshot.current_region(p,p.current.inputs,(owner,"region","tube"))
        edges = [next((c for c in s.connections if c.mate==(owner,"port",end)),None)
                 for end in ("start","end")]
        depths = tuple(c.d_tube if c else None for c in edges)
        return dict(ends=[c.ref if c else None for c in edges],depths=depths,
                    middle=middle(tube.shape.length,*depths) if tube.shape else None,
                    permission="unknown")
    if recipe in ("short","extended"):
        entry = next((w for w in s.windows if w[0]==owner),None)
        c = next((e for e in s.connections if e.mate==(owner,"port","free")),None)
        return dict(edge=c.ref if c else None,d=c.d_tube if c else None,
                    windows=[asdict(w) for w in entry[2:]] if entry else None)
    return None


def resolve(item,p):
    if type(item) is Stand:
        return item,None,dict(origin="E",scope="world",source=item.source)
    s = p.current.result.chosen
    owner = item.key[0]
    region = snapshot.current_region(p,p.current.inputs,item.key)
    require(item.group==region.group and any((owner,item.group) in g for g in s.groups),"Группа")
    meta = next(r for r in s.spatial if r.owner==owner)
    pos = next(x for x in s.positions if x.owner==owner)
    check_geometry(region.shape,region.pose)
    for node_pose in (pos.world,pos.relative):
        if node_pose:
            check_pose(node_pose)
            if region.pose:
                check_pose(node_pose.compose(region.pose))
    i = next(x for x in p.current.inputs.local.instances if x.ref==owner)
    info = dict(origin=i.origin,source=region.reason,inventory=meta.inventory,
                spatial_complete=s.spatial_complete,reasons=meta.reasons,
                group_map=meta.group_map,context=context(p,owner),local=asdict(region))
    # Выборка из модели не подтверждает полноту инвентаря всей детали.
    return Stand(item.key,item.group,i.state,region.reason,region.shape,region.pose,
                 region.role,region.assertion,region.coverage,"unknown"),pos,info


def scope(x,y):
    if x and y:
        return common_frame(x,y)
    node = x or y
    return "world" if not node or node.world else None


def classify(g,relation,q=2,epsilon=.02):
    if g is None:
        return "unknown"
    if relation in ("penetration","contact") and g==(0,0):
        return relation
    if relation=="separate" and g[0]>epsilon:
        if g[0]>=q:
            return "clear"
        if g[1]<q:
            return "insufficient"
    return "unknown"


def up(value):
    x = float(value)
    return nextafter(x,inf) if Q(x)<value else x


def ring_error(mesh,shape,n):
    """Реальные вершины, включая округление sin/cos. Радиальная оценка в каждом секторе."""
    if type(shape) in (Mesh,Box):
        return 0
    if not isinstance(shape,Cylinder):
        return None
    error = Q(0)
    for offset,r in ([(0,shape.radius)]+([(2*n,shape.inner)] if type(shape) is Tube else [])):
        ring = mesh.vertices[offset:offset+n]
        for a,b in zip(ring,ring[1:]+ring[:1]):
            x,y = map(Q,a[:2])
            u,v = map(Q,b[:2])
            c = x*v-y*u
            if c<=0:
                return None
            low = bracket(c*c/((u-x)**2+(v-y)**2))[0]
            high = bracket(x*x+y*y)[1]
            error = max(error,Q(r)-Q(low),Q(high)-Q(r))
    # Норма R по Гершгорину для Pose с допуском B.2, с запасом на проверку строк.
    return up(error*Q(1000000001,1000000000))


def surface(a):
    if type(a.shape) is Mesh:
        return a.shape,0
    ref = ("mesh:"+snapshot.digest(asdict(a)),a.key[0][1])
    mesh = triangulate(ref,a.shape,a.n or 32,a.phase_deg,a.diagonal)
    return mesh,ring_error(mesh,a.shape,a.n or 32)


def extend(interval,errors):
    if not interval or None in errors:
        return None
    delta = sum(map(Q,errors))
    if not delta:
        return interval
    lo = max(Q(0),Q(interval[0])-delta)
    return max(0,-up(-lo)),up(Q(interval[1])+delta)


def exclusion(q,a,b,poses,raw):
    mask = q.mask
    if not mask or mask.binding.pair!=(a.key,b.key):
        return dict(status=raw["modelStatus"],reason="no applicable mask",g=raw["g"])
    if not (word(mask.basis) and all(type(x.shape) is Box and x.assertion=="synthetic_exact"
            and not x.n for x in (a,b)) and all(p and p.R==I for p in (*poses,mask.pose))
            and raw["relation"]!="unknown"):
        return dict(status="unknown",reason="unproven mask, raw retained",g=None)
    state,rest,cut = mask_boxes(bounds(a.shape,poses[0]),bounds(b.shape,poses[1]),
                                bounds(mask.region,mask.pose))
    if state in ("disjoint","outside"):
        return dict(status=raw["modelStatus"],reason=state,g=raw["g"])
    def cell(box):
        return [[str(i),str(j)] for i,j in box]
    post = dict(reason=state,excluded=cell(cut),remaining=list(map(cell,rest)),
                status="excluded",g=None,basis=mask.basis,mask=mask.ref)
    if rest:
        box = max(rest,key=lambda part:sum(l<h for l,h in part))
        point = tuple((l+h)/2 for l,h in box)
        post.update(status="penetration" if all(l<h for l,h in box) else "contact",
                    g=dict(bounds=(0,0),witness=dict(a=tuple(map(float,point)),b=tuple(map(float,point)),
                           exact=tuple(map(str,point)),kind="box residual",scope="world",
                           pair=mask.binding.pair)))
    return post


def representation(item):
    if isinstance(item.shape,Mesh):
        return "direct_mesh"
    return "triangulation" if item.n else "analytic"


def mesh_reason(a,b,poses):
    if isinstance(a.shape,Mesh) or isinstance(b.shape,Mesh):
        return "direct mesh input"
    if a.n or b.n:
        return "explicit triangulation"
    if poses[0].R!=poses[1].R:
        return "different local axes"
    if not permutation(poses[0].R):
        return "no exact common signed permutation"
    return "unsupported aligned analytic configuration"


def pair(q,left,right):
    a,x,m = left
    b,y,n = right
    frame = scope(x,y)
    keys = a.key,b.key
    poses = tuple((getattr(node,frame).compose(item.pose) if node else item.pose)
                  if frame and item.pose else None for item,node in ((a,x),(b,y)))
    def descriptor(item,pose,meta):
        return dict(key=item.key,group=item.group,state=item.state,
                    requested=representation(item),
                    pose=asdict(pose) if pose else None,role=item.role,assertion=item.assertion,
                    inventory=item.inventory,coverage=item.coverage,context=meta,
                    primitive=type(item.shape).__name__,geometry=snapshot.digest(asdict(item)))
    descriptors = [descriptor(a,poses[0],m),descriptor(b,poses[1],n)]
    out = dict(pair=keys,regions=descriptors,coordinate_scope=frame,
               root=x.root if frame=="relative" else None)
    data = dict(g=None,b=None,gw=None,bw=None,relation="unknown",reason="missing region or pose")
    errors = None,None
    if not frame:
        data["reason"] = "no common frame"
    elif any(z.role not in ("material","shell","envelope")+FUNCTION for z in (a,b)):
        data["reason"] = "role is not an obstacle or static function"
    elif all(poses) and a.shape and b.shape and a.assertion!="unknown" and b.assertion!="unknown":
        raw = None if a.n or b.n else analytic(a.shape,poses[0],b.shape,poses[1])
        if raw:
            data,errors = raw,(0,0)
            out.update(method="analytic",selection="exact common signed permutation",
                       analysis_basis=poses[0].R)
        else:
            out.update(selection=mesh_reason(a,b,poses))
            try:
                (first,ea),(second,eb) = surface(a),surface(b)
            except ValueError as exc:
                data["reason"] = "unsupported: "+str(exc)
            else:
                errors = ea,eb
                for mesh,d,item in zip((first,second),descriptors,(a,b)):
                    if not isinstance(item.shape,Mesh):
                        d["generation"] = dict(n=None if isinstance(item.shape,Box) else item.n or 32,
                                               phase_deg=item.phase_deg,diagonal=item.diagonal)
                    d.update(mesh=mesh.ref,geometry=snapshot.digest(asdict(mesh)),
                             vertices=len(mesh.vertices),faces=len(mesh.faces))
                data = dict(mesh_pair(first,poses[0],second,poses[1],q.budget))
                out.update(method="mesh",topology=data["topology"],components=data["components"],
                           seed=data.get("seed"),visits=data["visits"])
    reason = data["reason"]
    opened = "open" in data.get("topology",())
    exact_axes = all(p and permutation(p.R) for p in poses)
    out.update(search_complete=data.get("search_complete",True if out.get("method")=="analytic" else None),
               stop="budget" if reason=="budget" else None,
               transform_basis="signed permutation" if exact_axes else "stored poses only")
    status = classify(data["g"],data["relation"],q.q_clearance,q.epsilon)
    reasons = [reason] if reason else []
    if status=="unknown":
        reasons.append("threshold, proximity or unresolved geometry")
    if data.get("placement","unknown")=="unknown":
        reasons.append("placement not established")
    def feature(d,index):
        return dict(key=d["key"],mesh=d.get("mesh"),geometry=d["geometry"],
                    face=index,primitive=d["primitive"])
    if data.get("proof"):
        point,i,j,side,edge,exact_point = data["proof"]
        out["crossing"] = dict(kind="strict edge through face interior",scope=frame,root=out["root"],
                               point=point,exact=exact_point,edge_owner="AB"[side],edge=edge,
                               featureA=feature(descriptors[0],i),featureB=feature(descriptors[1],j))
    def metric(which):
        interval,w = data.get(which),data.get(which+"w")
        surface_only = which=="b_surface"
        ref = None if surface_only else extend(interval,errors)
        witness = None
        if w:
            p,r,i,j,kind = w
            witness = dict(a=p,b=r,kind=kind,featureA=feature(descriptors[0],i),
                           featureB=feature(descriptors[1],j),scope=frame,root=out["root"])
        width = up(Q(interval[1])-Q(interval[0])) if interval else None
        expanded = up(Q(ref[1])-Q(ref[0])) if ref else None
        if interval and ref is None and not surface_only:
            reasons.append("no smooth bound")
        if expanded and expanded>.017:
            reasons.append(which+": width > 0.017 (mesh, search or topology)")
        pending = reason=="budget"
        arithmetic = data.get("arithmetic",width) if interval else None
        if reason=="unresolved topology" and which=="g":
            arithmetic = up(Q(data["b"][1])-Q(data["b"][0]))
        error = dict(meshA=0 if surface_only else errors[0],meshB=0 if surface_only else errors[1],
                     physical=None,transform=0 if interval and exact_axes else None,
                     search=width if pending or not interval else 0,
                     arithmetic=arithmetic)
        return dict(metric=which,bounds=interval,width=width,witness=witness,
                    reference=ref,reference_width=expanded,error=error)
    raw = dict(modelStatus=status,relation=data["relation"],placement=data.get("placement","unknown"),
               g=metric("g"),b=metric("b"))
    raw["b_surface"] = None
    if data.get("b_surface"):
        raw["b_surface"] = dict(metric("b_surface"),domain="supplied triangles only",
                                coverage="partial",scope=frame,search_complete=out["search_complete"])
        reasons.append("open surface, volume invalid")
    coverage = not opened and all(z.inventory==z.coverage=="complete" for z in (a,b))
    known = all(z.assertion in KNOWN and z.role!="envelope" for z in (a,b))
    if a.role in FUNCTION and b.role in FUNCTION:
        known = False
    envelope = any(z.role=="envelope" for z in (a,b))
    intersects = status in ("contact","penetration")
    functional = a.role in FUNCTION or b.role in FUNCTION
    if not coverage:
        reasons.append("incomplete coverage or inventory")
    if functional:
        reasons.append("fixed state, obstacle inventory: "+q.obstacle_inventory)
    reasons.append("no physical uncertainty bound")
    bound = raw["g"]["reference"]
    # Предпосылки E распространяются на исходную форму, а не произвольную замену.
    exact = all(e==0 for e in errors)
    # Только тождественная геометрия переносит доказательство знака.
    original = status if exact else classify(bound,"separate" if bound and bound[0]>0
                                              else "unknown",q.q_clearance,q.epsilon)
    out["source"] = dict(status=original,g=bound,b=raw["b"]["reference"],
                         basis="same geometry" if exact else "distance enclosure only" if bound
                         else "unavailable",domain="recorded poses")
    if original=="unknown":
        reasons.append("source shape unresolved")
    subset = bound[1] if bound and known else None
    outer = bound[0] if bound and all(z.assertion in ("outer_bound","synthetic_exact")
             and z.coverage=="complete" and (z.role!="envelope" or z.assertion=="outer_bound")
             for z in (a,b)) else None
    out.update(raw=raw,after=exclusion(q,a,b,poses,raw),coverage="complete" if coverage else "partial",
               validity="invalid" if opened or (reason and reason.startswith("invalid")) else "current",
               reasons=reasons,realStatus="possible_conflict" if envelope and intersects else "unknown",
               inclusion_E=dict(lower=outer,upper=subset),
               functional=("blocked" if known and intersects and exact else
                           "free" if known and coverage and bound and bound[0]>0
                           and q.obstacle_inventory=="complete" else "unknown") if functional else None)
    return out


def summary(pairs):
    use = [p for p in pairs if p["raw"]["g"]["bounds"] is not None]
    def minimum(index):
        if not use:
            return None
        p = min(use,key=lambda p:p["raw"]["g"]["bounds"][index])
        return dict(value=p["raw"]["g"]["bounds"][index],pair=p["pair"],
                    witness=p["raw"]["g"]["witness"])
    complete = bool(use) and len(use)==len(pairs) and all(p["coverage"]=="complete" for p in pairs)
    limit = [p["inclusion_E"]["upper"] for p in use if p["inclusion_E"]["upper"] is not None]
    lower = [p["inclusion_E"]["lower"] for p in use if p["inclusion_E"]["lower"] is not None]
    return dict(model_scope="represented geometry",known_model_min=dict(lower=minimum(0),upper=minimum(1)),
                source_statuses=[(p["pair"],p["source"]["status"]) for p in pairs],
                coverage="complete" if complete else "partial" if use else "unknown",
                total_E=dict(lower=min(lower) if complete and len(lower)==len(use) else 0,
                             upper=min(limit,default=None)),
                penetrations=[p["pair"] for p in pairs if p["raw"]["modelStatus"]=="penetration"],
                after_conflicts=[p["pair"] for p in pairs if p["after"]["status"] in
                                 ("penetration","contact")],realStatus="unknown")


def calculate(query):
    try:
        return _calculate(query)
    except OverflowError as exc:
        raise ValueError("Вычисление вне числового диапазона B.4") from exc


def _calculate(query):
    q,p = check_input(query)
    left,right = [resolve(x,p) for x in q.first],[resolve(x,p) for x in q.second]
    pairs = [pair(q,a,b) for a in left for b in right]
    functions = [r["functional"] for r in pairs if r["functional"]]
    state = ("blocked" if "blocked" in functions else "free" if functions and
             all(x=="free" for x in functions) else "unknown")
    header = dict(version=VERSION,algorithm=ENGINE,unit="mm",angle="deg",id=q.ref,
                  origin="graph/3 + explicit E" if p else "E",inputs=asdict(q),
                  precision="stored binary coordinates, exact predicates, outward bounds",
                  threshold=dict(q_clearance=q.q_clearance,epsilon=q.epsilon))
    header["domain"] = dict(max_mm=LIMIT_MM,min_dimension_mm=MIN_SIZE,
                            poses="stored binary",surface="supplied triangles only")
    return dict(**header,digest=snapshot.digest((header,pairs)),pairs=pairs,
                material=summary([r for r in pairs if not r["functional"]]),
                functional=state,motion="unknown",functional_reason=(
                    "fixed state only, no sweep" if functions else "no functional pairs, no sweep"),
                reasons=[] if pairs else ["empty obstacle selection"])


def dumps(query):
    return snapshot.encode(calculate(query))


def loads(text):
    doc = codec.parse(text)
    require(type(doc) is dict and doc.get("version")==VERSION and doc.get("algorithm")==ENGINE
            and "inputs" in doc,"Неизвестный формат")
    q = codec._decode(Query,doc["inputs"])
    require(dumps(q)==snapshot.encode(doc),"Недействительный результат B.4")
    return q


def validity(text,query):
    loads(text)
    return "current" if snapshot.encode(codec.parse(text))==dumps(query) else "stale"

