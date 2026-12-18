"""Контрпримеры аудита. Те же вызовы для graph/1 и graph/2."""
from dataclasses import replace
from scripts.v2_09_b.assembly import Anchor, solve
from scripts.v2_09_b.connections import Frame, Settings, frame
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.snapshot import edit, start
from tests.v2_09_b.fixtures_b3 import E, X, chain, cylinder, functions, owner, z
from tests.v2_09_b.test_b3 import manual, ports, pos, real_pair, update_edge


def included(d=33):
    a = chain()
    v = a.nodes[-1].ports[0]
    a = ports(a,2,replace(v,mount=frame(Pose(X.R,(0,0,33)),E)))
    a = ports(a,1,a.nodes[1].ports[0],replace(a.nodes[1].ports[1],mount=frame(z(145),E)))
    return update_edge(a,settings=replace(a.links[-1].settings,basis="included",d_receiver=d))


def no_phase():
    a = cylinder()
    return update_edge(a,settings=replace(a.links[-1].settings,phi_deg=None))


def no_face(a):
    return ports(a,2,replace(a.nodes[2].ports[0],face=Frame()))


def n04():
    a = update_edge(real_pair(),settings=Settings("measured",measured=z(42)),mode="manual")
    return replace(a,anchors=(Anchor(owner("V01-001"),Pose(),True,E),))


def reset_locks():
    a = manual()
    b = update_edge(a,ref=("edge:tube",3),locks=())
    p = edit(start(a),b)
    c = update_edge(p.current.inputs,ref=("edge:tube",p.current.inputs.links[-1].ref[1]+1),
                    settings=replace(a.links[-1].settings,phi_deg=17))
    return edit(p,c)


def probes():
    rows = []
    def record(name,inputs,expected,actual,detail):
        rows.append(dict(id=name,group="audit",inputs=inputs,expected=expected,actual=actual,
                         detail=detail,status="PASS" if actual==expected else "FAIL"))
    r = solve(no_phase())
    record("N01","cylinder phi=null",("unknown",2,False),
           (r.status,len(r.alternatives),r.chosen is not None),
           [c.orientation for c in r.alternatives[0].connections])
    for name,a in (("N02",included(10)),("N03",no_face(included(10)))):
        r = solve(a)
        s = r.chosen
        detail = (dict(z=pos(s,"v").world.t,depth=s.connections[-1].d_tube,
                       B=s.windows[0][3].after) if s else [x.reasons for x in r.excluded])
        if name=="N02":
            record(name,"included 33 vs 10","conflict",r.status,detail)
        else:
            record(name,"included 10 face=null",(None,None),
                   (s.connections[-1].d_tube,s.windows[0][3].after),detail)
    try:
        s = solve(n04()).chosen
        record("N04","A + bench 42","rejected",s.connections[0].orientation,
               pos(s,"T01-002").world.t)
    except ValueError as exc:
        record("N04","A + bench 42","rejected","rejected",str(exc))
    p = reset_locks()
    link = p.current.inputs.links[-1]
    record("N05","drop locks then phi17",(35,("pins","phi_deg")),
           (link.settings.phi_deg,link.locks),len(p.rejected))
    r = solve(functions(None))
    record("N08","P01 guide=null",False,getattr(r.chosen,"spatial_complete",None),
           (r.status,pos(r.chosen,"P01-001").world))
    return rows

from math import sqrt
import json
from scripts.v2_09_b.assembly import common_frame
from scripts.v2_09_b.snapshot import (loads, dumps, current_region, import_v1_inputs,
                                      migrate, ENGINE, VERSION)
from tests.v2_09_b.fixtures import B, fixture
from tests.v2_09_b.fixtures_b3 import resize, link, rig, scene, port
from tests.v2_09_b.test_b3 import (run_all, examples, measured, eccentric, T, R)
from tests.v2_09_b.test_gate import Log


def hide(a, node, part):
    """Исключить одну опору face вместе с её источником, оставив mount."""
    old = a.nodes[node].ports
    p = old[-1]
    src = list(p.face.evidence)
    src[("point","normal","guide").index(part)] = None
    masked = replace(p.face,evidence=tuple(src),**{part:None})
    return ports(a,node,*old[:-1],replace(p,face=masked))


def inclined(angle=60, height=15, d=15):
    a = included(d)
    m = Pose.rotation((0,1,0),angle,(0,0,height)).compose(X)
    return ports(a,2,replace(a.nodes[2].ports[0],mount=frame(m,E)))


def reverse(a):
    return replace(a,links=tuple(replace(e,a=e.b,b=e.a,pins=e.pins[::-1])
                                 for e in reversed(a.links)),
                   anchors=(Anchor(owner("v"),z(112),True,E),))


def mismatch():
    a = included()
    p = start(a,"asm:depth")
    # Сначала законная правка представления, чтобы проверить также previous.
    p = edit(p,replace(a,order=a.order[::-1]))
    draft = update_edge(p.current.inputs,ref=("edge:tube",2),
                        settings=replace(a.links[-1].settings,d_receiver=10))
    return p,edit(p,draft)


def depth_failure(result):
    return next(f.depth for f in result.excluded if f.depth)


def competitor():
    a = cylinder()
    b,c = a.nodes[1].ports
    return ports(replace(a,links=a.links[:1]),1,replace(b,allowed=None),c)


def f01(log):
    case = log.case
    a = no_phase()
    def summary(b):
        r = solve(b)
        return (r.status,len(r.alternatives),r.chosen is None,
                tuple(pos(s,"r").world is None for s in r.alternatives))
    case("F01","N01 · нет эквивалентности","φ=null",("unknown",2,True,(True,True)),lambda:summary(a))
    for part in ("guide","normal","point"):
        b = hide(cylinder(),2,part)
        case("F01","Неполная рамка соседа",part,("unknown",2,True,(True,True)),lambda:summary(b))
        case("F01","Причина неполной позы",part,True,lambda:all(
             c.relative is None and "F_i" in c.reasons for s in solve(b).alternatives
             for c in s.connections if c.ref[0]=="edge:r"))
    for mark,status in ((None,"equivalent"),("ear","ambiguous"),("button","ambiguous")):
        case("F01","Геометрия и функции",mark,(status,2,"a" if mark is None else None),
             lambda:((r:=solve(cylinder(mark))).status,len(r.alternatives),
                     r.chosen.connections[0].mate[2] if r.chosen else None))
    case("F01","Недоказанный конкурент","match + unknown",("unknown",None,("match","unknown")),
         lambda:((r:=solve(competitor())).status,r.chosen,tuple(
             s.connections[0].fit for s in r.alternatives)))
    case("F01","Первый найден, бюджет исчерпан",1,("unknown",None,1,("budget",)),
         lambda:((r:=solve(replace(competitor(),budget=1))).status,r.chosen,len(r.alternatives),r.incomplete))
    for b in (a,cylinder(),cylinder("ear"),competitor()):
        case("F01","Чтение и другой порядок",solve(b).status,True,lambda:
             loads(dumps(start(replace(b,order=b.order[::-1])))).current.result==solve(b))


def f02(log):
    case = log.case
    expected = ((45,60),(65,112))
    def report(a):
        s = solve(a).chosen
        c = s.connections[-1]
        return pos(s,"v").world.t[2],c.depth.d_geo,c.d_tube,s.windows[0][3].after
    case("F02","Контроль included","L100 d33",(112,33,33,expected),lambda:report(included()),T)
    case("F02","Погрешность показания не заменяет геометрию","33+5e−9",
         (33+5e-9,33.0,33.0),lambda:((c:=solve(included(33+5e-9)).chosen.connections[-1])
         .settings.d_receiver,c.depth.d_geo,c.d_tube))
    case("F02","Превышение цифрового допуска","33+2e−8","conflict",
         lambda:solve(included(33+2e-8)).status)
    p,q = mismatch()
    reject = q.rejected[-1]
    case("F02","N02 · обе глубины и причина","33 против 10",
         ("conflict",10,33.0,"d_receiver противоречит d_geo"),lambda:(
         reject.result.status,(d:=depth_failure(reject.result)).d_receiver,d.d_geo,d.reason))
    case("F02","Откат без публикации B135","edit", (True,True,"stale",10,True),
         lambda:(q.current==p.current,q.previous==p.previous,q.validity(reject.draft),
                 reject.draft.links[-1].settings.d_receiver,loads(dumps(q))==q))
    for label,b in (("N03",no_face(included())),("receiver.point",hide(included(),2,"point")),
                    ("receiver.normal",hide(included(),2,"normal")),
                    ("tube.point",hide(included(),1,"point")),("tube.normal",hide(included(),1,"normal"))):
        s = solve(b).chosen
        case("F02","Поза отдельно от B",label,
             (112.0,33,E,None,"unknown",((15,45),),None),lambda:(pos(s,"v").world.t[2],
             (c:=s.connections[-1]).depth.d_receiver,c.depth.source,c.d_tube,
             c.depth.status,s.windows[0][2].after,s.windows[0][3].after))
    case("F02","Без ориентира плоскости","included, face.guide=null",
         (112,33,33,expected),lambda:report(hide(included(),2,"guide")),T)
    a = chain(d=15)
    a = update_edge(a,settings=replace(a.links[-1].settings,beta_deg=60))
    for basis,b in (("face",a),("included",inclined())):
        s = solve(b).chosen
        d = s.connections[-1].depth
        case("F02","Проекция и длина",basis,(15,0.5,30,((45,60),(65,115))),
             lambda:(d.d_geo,d.cosine,d.d_tube,s.windows[0][3].after),T)
        # Нормаль трубки равна X Ry(60) X Z для face и Ry(60) Z для included.
        case("F02","Точки в теле v",basis,((0,0,0),(0,0,15)),lambda:(d.origin,d.tip),T)
        case("F02","Нормали в теле v",basis,((0,0,-1),((1 if basis=="included" else -1)*sqrt(3)/2,0,0.5)),
             lambda:(d.normal,d.tube_normal),R)
    case("F02","Наклон скрыт в mount","угол C нулевой до Rx(π)",(1,0.5),
         lambda:((c:=solve(inclined()).chosen.connections[-1]).matrix.R[2][2]*-1,c.depth.cosine),R)
    for angle,height,d,why in ((120,15,15,"неверное направление оси"),
                               (0,-2,2,"отрицательная проекция"),
                               (60,70,70,"пересечение вне длины трубки")):
        case("F02","Неприменимая геометрия",(angle,height),("conflict",why),
             lambda:((r:=solve(inclined(angle,height,d))).status,depth_failure(r).reason))
    case("F02","Почти параллельно",89.999999999,("unknown",None,None),
         lambda:((s:=solve(inclined(89.999999999)).chosen).connections[-1].depth.status,
                 s.connections[-1].d_tube,s.windows[0][3].after))
    case("F02","Нет d даже при известной mount","null",("unknown",None,None),
         lambda:((s:=solve(included(None)).chosen).connections[-1].depth.status,
                 s.connections[-1].d_tube,s.windows[0][3].after))
    case("F02","Конечная длина неизвестна","точечный стенд",("unknown","L_tube",None),
         lambda:((c:=solve(point_pair()).chosen.connections[0]).depth.status,c.depth.reason,c.d_tube))
    for length,d,status,after in ((100,0,"preliminary",((45,60),(65,145.0))),
                                  (33,33,"absent",()),(0,0,"absent",()),
                                  (120,33,"preliminary",((45,60),(65,132.0)))):
        case("F02","Граница окна",(length,d),(status,after),lambda:(
             (w:=solve(resize(chain(d=d),length)).chosen.windows[0][3]).status,w.after))
    case("F02","Почти нулевая проекция при E0","−1e−12",0.0,
         lambda:solve(inclined(0,-1e-12,0)).chosen.connections[-1].d_tube)
    case("F02","Зафиксированная v112","L120",20,lambda:next(
         f.residuals[0].mm for f in solve(resize(chain(fixed=True),120)).excluded if f.residuals),T)
    case("F02","Обратный обход от втулки","included",(112,33,33,expected),
         lambda:report(reverse(included())),T)
    g = Pose.rotation((2,3,7),37,(17,9,83))
    case("F02","Общее G","наклонный included",(15,30,((45,60),(65,115))),
         lambda:((s:=solve(replace(inclined(),anchors=(Anchor(owner("p"),g,True,E),))).chosen)
                 .connections[-1].depth.d_geo,s.connections[-1].d_tube,s.windows[0][3].after),T)


def point_pair():
    a = chain(d=15)
    return scene((rig("l",port("in","sleeve",X,30)),rig("r",port("end","tube",Pose(),30))),
                 (link("pair","l","r",a.links[-1].settings),))


def f03(log):
    case,bad = log.case,log.bad
    bad("F03","N04 · матрица E для реальной пары","src:bench 42",lambda:solve(n04()))
    a = measured()
    s = loads(dumps(start(a))).current.result.chosen
    c = s.connections[0]
    case("F03","Явный стенд","measured_E",("measured","E","unknown","unknown","unknown"),
         lambda:(c.orientation,c.grade,c.fit,c.physical,c.permission))
    case("F03","Матрица и контрольная точка","(1,2,3)",((3,7,42),(4,9,45)),
         lambda:(c.relative.t,pos(s,"b").world.apply((1,2,3))),T)
    for source in (("src:ghost",1),("src:bench",2)):
        bad("F03","Нет точного источника",source,lambda:solve(update_edge(a,source=source)))
    bad("F03","Нельзя заявить M","связь",lambda:solve(update_edge(a,grade="M")))
    bad("F03","Нельзя заявить M","якорь",lambda:solve(replace(a,anchors=(
        replace(a.anchors[0],grade="M"),))))
    bad("F03","Неверная версия якоря","bench 2",lambda:solve(replace(a,anchors=(
        replace(a.anchors[0],source=("src:bench",2)),))))
    b = functions()
    bad("F03","Нельзя заявить M","боковая привязка",lambda:solve(replace(b,mounts=(
        replace(b.mounts[0],grade="M"),))))
    bad("F03","Неверная версия привязки","bench 2",lambda:solve(replace(b,mounts=(
        replace(b.mounts[0],source=("src:bench",2)),))))
    case("F03","Исходные поля A","152 поля", (152,True),lambda:preservation())
    case("F03","Реальная пара","без общих измерений",("unknown",None,None,None,None),
         lambda:((r:=solve(real_pair())).status,r.chosen,
                 r.alternatives[0].windows[0][1],r.alternatives[0].connections[0].settings.d_receiver,
                 r.alternatives[0].connections[0].relative))
    case("F03","Привязка в смешанном стенде","P01",("E","E","E","measured",True),
         lambda:(b.anchors[0].grade,b.mounts[0].grade,
                 (p:=pos(solve(b).chosen,"P01-001")).grade,
                 next(i.origin for i in b.local.instances if i.ref==p.owner),E in p.sources))


def preservation():
    s = fixture()
    before = tuple(f for f in s.fields if f.source==("src:measure",1)
                   and not f.ref[0].startswith("field:pair."))
    copy = loads(dumps(migrate(s))).current.inputs.local
    return len(before),copy==s


def f04(log):
    p = reset_locks()
    a = manual()
    log.case("F04","N05 · замки и ревизия","снять locks → φ17",
             (1,2,35,("pins","phi_deg"),True),lambda:(p.current.ref[1],len(p.rejected),
             p.current.inputs.links[-1].settings.phi_deg,p.current.inputs.links[-1].locks,
             loads(dumps(p))==p))
    for locks in (("pins",),("phi_deg",)):
        log.case("F04","Частичная потеря",locks,True,lambda:edit(start(a),
            update_edge(a,ref=("edge:tube",3),locks=locks)).current.inputs==a)
    q = edit(start(a),resize(a,120))
    log.case("F04","Перепривязка","L120",(1,2,True,True,True,True),lambda:(
        q.previous.ref[1],q.current.ref[1],q.current.inputs.anchors==a.anchors,
        q.current.inputs.links[-1].locks==a.links[-1].locks,
        q.current.inputs.links[-1].settings==a.links[-1].settings,loads(dumps(q))==q))


def spatial(s,name):
    return next(x for x in s.spatial if x.owner[0]=="inst:"+name)


def f05(log):
    case,bad = log.case,log.bad
    a = functions(None)
    r = solve(a)
    s = r.chosen
    case("F05","N08 · не вся сборка","P01 guide=null",
         ("unique",False,False,False,"side_incomplete",None),lambda:(r.status,s.spatial_complete,
         spatial(s,"P01-001").world_known,spatial(s,"P01-001").relative_known,
         pos(s,"P01-001").method,common_frame(pos(s,"P01-001"),pos(s,"p"))))
    free = solve(replace(chain(),anchors=())).chosen
    case("F05","Связная цепь без мира","p↔v",(None,None,"relative",True),lambda:(
         pos(free,"p").world,pos(free,"v").world,common_frame(pos(free,"p"),pos(free,"v")),
         pos(free,"p").root==pos(free,"v").root))
    separate = solve(replace(chain(),anchors=(),links=chain().links[:1])).chosen
    case("F05","Два свободных корня","p, v",(None,False),lambda:(
         common_frame(pos(separate,"p"),pos(separate,"v")),
         pos(separate,"p").root==pos(separate,"v").root))
    m = solve(measured()).chosen
    case("F05","Известная поза при неизвестном fit","E",
         ("world","E",False,True),lambda:(common_frame(pos(m,"a"),pos(m,"b")),
         pos(m,"b").grade,m.spatial_complete,"fit_unknown" in spatial(m,"b").reasons))
    case("F05","R01 и неполные группы","без динамики",(2,True,True),
         lambda:(len(spatial(s,"R01-001").group_map),"motion_unknown" in spatial(s,"R01-001").reasons,
                 "group_map_incomplete" in spatial(s,"R01-001").reasons))
    case("F05","Запрет F01","foot",True,lambda:any(x.role=="forbidden"
         and x.permission=="forbidden" for x in spatial(s,"plusKnown").regions))
    for name in ("pump","shock","knee"):
        case("F05","Справочный резерв",name,(None,True),lambda:(
             spatial(s,name).regions,"reference_only" in spatial(s,name).reasons))
    case("F05","Нет формы функции","клапан, воздух",("unknown",False),
         lambda:next((x.coverage,x.shape_known) for x in spatial(s,"P01-001").regions
                     if x.key[2]=="air"))
    c = chain()
    p = start(c)
    new = resize(c,120)
    q = edit(p,new)
    case("F05","Действующая версия окна","после L120",("stale","current",("edge:tube",2),False),
         lambda:(q.validity(c),q.validity(new),spatial(q.current.result.chosen,"open").window_edge,
                 any(x.role=="candidate" for x in spatial(q.current.result.chosen,"open").regions)))
    case("F05","Параметры изменились","ручная связь","stale",lambda:p.validity(manual()))
    k = (owner("open"),"region","tube")
    bad("F05","Устаревший снимок","L100",lambda:current_region(q,c,k))
    bad("F05","Чужая редакция региона","старый Ref",lambda:current_region(q,new,k))
    bad("F05","Старое окно B.2","B.1",lambda:current_region(p,c,(k[0],"region","B.1")))
    case("F05","Форма действующего региона","L120",120,lambda:
         current_region(q,new,(("inst:open",2),"region","tube")).shape.length)
    b = cylinder("ear")
    bad("F05","Mark не задаёт форму","ear",lambda:current_region(start(b),b,
         (owner("c"),"region","ear")))
    case("F05","Зеркало локальной метки","E01",(-5,0,20),
         lambda:json.loads(dumps(start(replace(eccentric(),mirror_E=True,side="left"))))[
             "view"]["nodes"][1]["regions"][0]["pose"]["t"],T)
    folder = B/"implementation_v2_09_b3"
    old = (folder/"minimal.json").read_text()
    bad("F05","Архив не current","graph/1",lambda:loads(old))
    case("F05","Явный импорт входов","graph/1 → graph/2",28,lambda:legacy_count(folder))
    doc = json.loads(old)
    doc["current"][1] += 1
    bad("F05","Испорченная ревизия","graph/1",lambda:import_v1_inputs(json.dumps(doc)))
    doc = json.loads(dumps(q))
    doc["history"][-1]["result"] = doc["history"][0]["result"]
    bad("F05","Результат не той редакции","graph/2",lambda:loads(json.dumps(doc)))
    doc = json.loads(dumps(p))
    doc["history"][0]["result"]["chosen"]["spatial_complete"] = True
    bad("F05","Подмена полноты","graph/2",lambda:loads(json.dumps(doc)))


def legacy_count(folder):
    old = json.loads((folder/"05_results.json").read_text())
    old["minimal"] = json.loads((folder/"minimal.json").read_text())
    return sum(loads(dumps(start(import_v1_inputs(json.dumps(doc))))).current.ref[1]==1
               for doc in old.values())


def control_projects():
    """Положительные и неполные стенды, отклонённые транзакции — в rejected."""
    projects = examples()
    projects.update(N01=start(no_phase()),N02=mismatch()[1],N03=start(no_face(included(10))),
                    N04=edit(start(real_pair()),update_edge(n04(),ref=("edge:real",2))),
                    N05=reset_locks(),N08=start(functions(None)))
    scenes = dict(included=included(),inclined=inclined(),reverse_mount=reverse(included()),
                  no_plane=no_face(included()),parallel=inclined(89.999999999),
                  omitted_d=included(None),unknown_length=point_pair(),unknown_fit=competitor(),
                  budget=replace(competitor(),budget=1),no_world=replace(chain(),anchors=()),
                  separate=replace(chain(),anchors=(),links=chain().links[:1]),
                  zero=chain(d=0),empty=resize(chain(d=0),0),button=cylinder("button"))
    scenes["inclined_G"] = replace(inclined(),anchors=(Anchor(owner("p"),
        Pose.rotation((2,3,7),37,(17,9,83)),True,E),))
    scenes["near_zero"] = inclined(0,-1e-12,0)
    scenes["within_tolerance"] = included(33+5e-9)
    scenes["N01_reordered"] = replace(no_phase(),order=no_phase().order[::-1])
    for part in ("guide","point","normal"):
        scenes["missing_"+part] = hide(cylinder(),2,part)
        scenes["tube_"+part] = hide(included(),1,part)
        scenes["receiver_"+part] = hide(included(),2,part)
    for name,a in scenes.items():
        projects[name] = start(a,"asm:"+name)
    projects["manual_length"] = edit(start(manual()),resize(manual(),120))
    for label,b in (("bad_axis",inclined(120)),("negative",inclined(0,-2,2)),
                    ("beyond",inclined(60,70,70))):
        fixed = replace(b,links=b.links[:1])
        projects[label] = edit(start(fixed,"asm:"+label),b)
    for tag in ("link","anchor","side"):
        a = functions() if tag=="side" else measured()
        if tag=="side":
            draft = replace(a,mounts=(replace(a.mounts[0],grade="M"),))
        elif tag=="anchor":
            draft = replace(a,anchors=(replace(a.anchors[0],grade="M"),))
        else:
            draft = update_edge(a,ref=("edge:m",2),grade="M")
        projects["unsupported_M_"+tag] = edit(start(a,"asm:"+tag),draft)
    return projects


def run_fix():
    log = Log()
    for suite in (f01,f02,f03,f04,f05):
        suite(log)
    log.finish()
    return log.rows


def control_output():
    original = run_all()
    audit = probes()
    if any(r["status"]!="PASS" for r in audit):
        raise SystemExit(audit)
    extra = run_fix()
    docs = {}
    for name,p in control_projects().items():
        text = dumps(p)
        if dumps(loads(dumps(loads(text))))!=text:
            raise SystemExit(name)
        docs[name] = json.loads(text)
    print(VERSION,ENGINE,"регрессия",len(original),"F",len(extra),"аудит",len(audit))
    return dict(regression=original,audit=audit,fix=extra,documents=docs)


if __name__=="__main__":
    control_output()

