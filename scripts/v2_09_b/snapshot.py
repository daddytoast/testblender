"""Атомарные снимки. При чтении журнал воспроизводится из исходных входов."""
from dataclasses import dataclass, asdict, replace, fields, is_dataclass
from hashlib import sha256
import json

from . import codec
from .assembly import Assembly, Result, local_node, presentation, solve
from .frames import number, require
from .gate import validate, resolve
from .records import Ref, check_ref

VERSION = "2.09-B.3/3"
ENGINE = "graph/3"


def encode(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True,
                      separators=(",",":"))+"\n"


def digest(data):
    return sha256(encode(data).encode()).hexdigest()


def immutable(value):
    if is_dataclass(value):
        for f in fields(value):
            immutable(getattr(value,f.name))
    elif type(value) is tuple:
        for x in value:
            immutable(x)
    else:
        require(value is None or type(value) in (str,int,float,bool),"Изменяемые данные")


def typed(a):
    require(type(a) is Assembly, "Требуется сборка")
    immutable(a)
    return codec._decode(Assembly,codec.parse(encode(asdict(a))))


@dataclass(frozen=True)
class Revision:
    ref: Ref
    inputs: Assembly
    digest: str
    result: Result
    invalidated: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class Rejected:
    base: Ref
    draft: Assembly
    digest: str
    reason: str
    result: Result | None
    validity: str = "stale"


@dataclass(frozen=True)
class Project:
    history: tuple[Revision, ...]
    rejected: tuple[Rejected, ...] = ()
    migration: tuple[str, ...] = ()

    @property
    def current(self):
        return self.history[-1]

    @property
    def previous(self):
        return self.history[-2] if len(self.history)>1 else None

    def validity(self, draft):
        return "current" if self.current.digest == fingerprint(draft) else "stale"


def fingerprint(a):
    return digest((VERSION,ENGINE,asdict(a)))


def start(a, name="asm:bench"):
    check_ref((name,1),"asm")
    a = typed(a)
    result = solve(a)
    require(result.status!="conflict","Исходный конфликт")
    return Project((Revision((name,1),a,fingerprint(a),result),))


MIGRATION = ("2.09-B.2/1 → "+VERSION, "mm → mm", "Ref unchanged",
             "unknown: graph, anchors, world, mount", "stale: connection windows")


def migrate(old):
    models = validate(old)
    a = Assembly(old,tuple(local_node(old,i,models[i.ref]) for i in old.instances),(),
                 tuple(i.ref for i in old.instances))
    return replace(start(a),migration=MIGRATION)


def by_id(seq, attr="ref"):
    return {getattr(x,attr)[0]:x for x in seq}


def transition(project, a):
    """Проверить ревизии объектов до публикации результатов."""
    prev = project.current.inputs
    for attr in ("fields","sources","templates"):
        old = {x.ref:x for x in getattr(prev.local,attr)}
        new = {x.ref:x for x in getattr(a.local,attr)}
        require(all(k in new and encode(asdict(v))==encode(asdict(new[k])) for k,v in old.items()),
                "Потеря или перезапись "+attr)
    old_items, new_items = by_id(prev.local.instances),by_id(a.local.instances)
    for k in old_items.keys() & new_items.keys():
        i,j = old_items[k],new_items[k]
        require(i==j or (j.ref[1]==i.ref[1]+1 and i.origin==j.origin=="synthetic"
                         and i.template==j.template), "Подмена экземпляра")
    deleted = []
    for attr, key in (("nodes","owner"),("links","ref")):
        old = by_id(getattr(prev,attr),key)
        new = by_id(getattr(a,attr),key)
        ever = {getattr(x,key)[0] for r in project.history for x in getattr(r.inputs,attr)}
        for k,x in new.items():
            ref = getattr(x,key)
            if k not in old:
                require(k not in ever and ref[1]==1,"Повтор ID")
                continue
            y = old[k]
            if x==y:
                continue
            require(ref[1]==getattr(y,key)[1]+1,"Нужна новая ревизия "+k)
            if attr=="nodes":
                require((x.recipe,x.article)==(y.recipe,y.article),"Замена требует нового ID")
                require(tuple(sorted((p.id,p.kind,p.group) for p in x.ports or ()))==
                        tuple(sorted((p.id,p.kind,p.group) for p in y.ports or ())),
                        "Смена состава портов требует нового ID")
                require(all(any(r.id==m.id and r.role==m.role and r.group==m.group
                            for r in x.regions or ()) for m in y.regions or ()
                            if m.role in ("motion","access","forbidden")), "Потеря функции")
            else:
                require((x.a[0],x.b[0])==(y.a[0],y.b[0]),"Нужна новая связь")
                require(set(y.locks)<=set(x.locks),"Обычная правка не снимает замки")
                for lock in y.locks:
                    if lock=="pins":
                        require(tuple(k[1:] for k in x.pins if k)==tuple(k[1:] for k in y.pins),
                                "Заблокированы концы")
                    else:
                        require(getattr(x.settings,lock)==getattr(y.settings,lock),
                                "Заблокировано "+lock)
                if y.mode=="manual":
                    require(x.mode=="manual","Потеря ручного режима")
        deleted.extend(getattr(old[k],key) for k in sorted(old.keys()-new.keys()))
    anchors = by_id(a.anchors,"owner")
    for h in prev.anchors:
        if h.fixed and h.owner[0] in by_id(a.nodes,"owner"):
            require(h.owner[0] in anchors and anchors[h.owner[0]].pose==h.pose
                    and anchors[h.owner[0]].fixed,"Сдвиг фиксатора")
    return tuple(deleted)


def edit(project, draft):
    draft = typed(draft)
    fp = fingerprint(draft)
    base = project.current
    if fp==base.digest or any(r.base==base.ref and r.digest==fp for r in project.rejected):
        return project
    result = None
    try:
        removed = transition(project,draft)
        result = solve(draft)
        require(result.status!="conflict","Конфликт графа")
    except ValueError as exc:
        failure = Rejected(base.ref,draft,fp,str(exc),result)
        return replace(project,rejected=project.rejected+(failure,))
    revision = Revision((base.ref[0],base.ref[1]+1),draft,fp,result,removed)
    return replace(project,history=project.history+(revision,))


def document(project):
    rev = project.current
    return dict(schema=VERSION,algorithm=ENGINE,units="mm",current=rev.ref,
                previous=project.previous.ref if project.previous else None,
                migration=project.migration,history=[asdict(x) for x in project.history],
                rejected=[asdict(x) for x in project.rejected],
                view=presentation(rev.inputs,rev.result.chosen))


def dumps(project):
    return json.dumps(document(project),default=asdict,ensure_ascii=False,
                      sort_keys=True,allow_nan=False,indent=2)+"\n"


def loads(text):
    root = codec.parse(text)
    require(type(root) is dict, "Корень JSON")
    if set(root)=={"snapshot","derived"}:
        old = codec.loads(text)
        validate(old)
        return old
    require(root.get("algorithm")!="graph/1",
            "Исторический graph/1. Для нового проекта используйте import_v1_inputs")
    require(root.get("algorithm")!="graph/2",
            "Исторический graph/2. Для нового проекта используйте import_v2_inputs")
    require(root.get("schema")==VERSION and root.get("algorithm")==ENGINE,
            "Неизвестный формат или алгоритм")
    try:
        project = None
        for record in root["history"]:
            a = codec._decode(Assembly,record["inputs"])
            if project is None:
                project = migrate(a.local) if root["migration"] else start(a,record["ref"][0])
            else:
                project = edit(project,a)
            for failure in root["rejected"]:
                if failure["base"]==record["ref"]:
                    project = edit(project,codec._decode(Assembly,failure["draft"]))
        require(project and dumps(project)==codec._encode(root),"Нарушена целостность снимка")
        return project
    except (TypeError,KeyError,IndexError,AttributeError) as exc:
        raise ValueError("Повреждён документ") from exc


def import_v1_inputs(text):
    """Только входы текущей редакции. Результаты и журнал graph/1 остаются в оригинале."""
    return _historical_inputs(text,1)


def import_v2_inputs(text):
    """Оригинал graph/2 сохраняется отдельно. Переносится только проверенный ввод."""
    return _historical_inputs(text,2)


def _historical_inputs(text, version):
    doc = codec.parse(text)
    require(type(doc) is dict and doc.get("schema")==f"2.09-B.3/{version}"
            and doc.get("algorithm")==f"graph/{version}" and doc.get("units")=="mm",
            f"Требуется исходный документ graph/{version}")
    try:
        history = doc["history"]
        require(type(history) is list and history and type(doc["current"]) is list,
                "Нет активной ревизии")
        ref = tuple(doc["current"])
        check_ref(ref,"asm")
        require(ref[1]==len(history),"Несогласованная ревизия")
        for i,record in enumerate(history,1):
            check_ref(tuple(record["ref"]),"asm")
            require(record["ref"]==[ref[0],i] and record["digest"]==digest(
                    (doc["schema"],doc["algorithm"],record["inputs"])),"Устаревший ввод")
        raw = history[-1]["inputs"]
        for section in (("links","anchors","mounts") if version==1 else ()):
            for entry in raw[section]:
                require("grade" not in entry,"Лишнее поле graph/1")
                entry["grade"] = "E"
        a = codec._decode(Assembly,raw)
        require(solve(a).status!="conflict","Конфликт при повторном решении")
        return a
    except (TypeError,KeyError,IndexError,AttributeError) as exc:
        raise ValueError("Повреждён исторический ввод") from exc


def current_region(project, draft, key):
    """Доступ только к региону B.2 данной редакции, без подстановки Mark или старых окон."""
    require(project.validity(draft)=="current","stale")
    solution = project.current.result.chosen
    require(solution is not None,"Нет выбранного решения")
    state = next((r for node in solution.spatial for r in node.regions or () if r.key==key),None)
    require(state is not None,"Нет региона B.2 в решении")
    return resolve(validate(draft.local),key[0],key,"region",state.group)

def add_node(a, node):
    """Добавить независимый стенд E. Связи задаются отдельно."""
    require(node.owner[1]==1 and node.owner[0] not in by_id(a.nodes,"owner"),"Нужен новый ID")
    return replace(a,nodes=a.nodes+(node,),order=a.order+(node.owner,))


def duplicate(a, owner, new_id):
    n = next((n for n in a.nodes if n.owner==owner),None)
    require(n is not None, "Нет оригинала")
    ref = (new_id,1)
    item = next((i for i in a.local.instances if i.ref==owner),None)
    if item:
        require(item.origin=="synthetic","Нет нового физического измерения")
        a = replace(a,local=replace(a.local,instances=a.local.instances+(replace(item,ref=ref),)))
    return add_node(a,replace(n,owner=ref,initial=None))


def remove_node(a, owner, disconnect):
    """Удалить только при явно перечисленных затрагиваемых рёбрах."""
    require(owner in a.order and set(disconnect)=={e.ref for e in a.links if owner in (e.a,e.b)},
            "Нужно указать удаляемые связи")
    require(all(owner not in (m.host,m.child) for m in a.mounts)
            and all(b.key[0]!=owner for b in a.buttons)
            and all(h.owner!=owner for h in a.anchors), "Сначала снять привязки")
    s = replace(a.local,instances=tuple(i for i in a.local.instances if i.ref!=owner))
    return replace(a,local=s,nodes=tuple(n for n in a.nodes if n.owner!=owner),
                   order=tuple(k for k in a.order if k!=owner),
                   links=tuple(e for e in a.links if e.ref not in disconnect))


def replace_node(a, old, new, disconnect):
    return add_node(remove_node(a,old,disconnect),new)

def resize_tube(a, owner, length):
    """Черновик для T01 E. Источник глубины — только связь."""
    require(number(length)>=0,"Отрицательная длина")
    item = next((i for i in a.local.instances if i.ref==owner),None)
    require(item is not None and item.origin=="synthetic","Только T01 E")
    t,params = a.local.parameters(item)
    require(t.recipe in ("extended","short") and "L_tube" in params,"Нужна головка T01 E")
    old = params["L_tube"]
    if length==old.value:
        return a
    require(old.ref in item.fields and not t.defaults,"Нужны собственные поля T01")
    next_rev = max(f.ref[1] for f in a.local.fields if f.ref[0]==old.ref[0])+1
    f = replace(old,ref=(old.ref[0],next_rev),value=length,raw=str(length),grade="E")
    omit = {params[k].ref for k in ("H_total","L_insert") if k in params}
    new = replace(item,ref=(owner[0],owner[1]+1),fields=tuple(
        f.ref if x==old.ref else x for x in item.fields if x not in omit))
    s = replace(a.local,fields=a.local.fields+(f,),
                instances=tuple(new if i==item else i for i in a.local.instances))

    def rebind(k):
        return new.ref if k==owner else k

    def revise(e):
        if owner not in (e.a,e.b):
            return e
        return replace(e,ref=(e.ref[0],e.ref[1]+1),a=rebind(e.a),b=rebind(e.b),
                       pins=tuple((rebind(k[0]),*k[1:]) if k else None for k in e.pins))

    def redraw(n):
        if n.owner!=owner:
            return n
        current = local_node(s,new)
        faces = {p.id:p.face for p in current.ports}
        require(all(p.id!="free" or p.mount.point is None for p in n.ports),
                "Заново задать зависимую эффективную базу")
        return replace(n,owner=new.ref,regions=current.regions,
                       ports=tuple(replace(p,face=faces[p.id]) for p in n.ports))

    return replace(a,local=s,nodes=tuple(map(redraw,a.nodes)),order=tuple(map(rebind,a.order)),
                   links=tuple(map(revise,a.links)),
                   anchors=tuple(replace(h,owner=rebind(h.owner)) for h in a.anchors),
                   mounts=tuple(replace(m,host=rebind(m.host)) for m in a.mounts))
