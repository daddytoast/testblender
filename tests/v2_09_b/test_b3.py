"""Приёмка O01–O15. Запуск python3 -B -m tests.v2_09_b.test_b3."""
from dataclasses import replace, asdict, FrozenInstanceError
from math import sqrt, pi
import csv
import json

from scripts.v2_09_b import codec
from scripts.v2_09_b.frames import I, Pose, cross, dot
from scripts.v2_09_b.assembly import (solve, presentation, Anchor, local_node)
from scripts.v2_09_b.connections import Frame, Settings, Thread, frame, X, fit
from scripts.v2_09_b.snapshot import (edit, start, loads, dumps, migrate, add_node,
    replace_node, duplicate, remove_node)
from .fixtures_b3 import (owner, key, z, port, rig, link, scene, chain, cycle, cylinder, resize,
    local, service, functions, E, ZERO, HEAD)
from .test_gate import gate, Log, bench, changed
from . import run
from .fixtures import fixture, B, B0, ref

T = 1e-8
R = 1e-10


def pos(s, name):
    return next(p for p in s.positions if p.owner[0]=="inst:"+name)


def ends(s):
    return tuple((e.receiver[2],e.mate[2]) for e in s.connections)


def closure(r):
    return next(f.residuals[0] for f in r.excluded if f.residuals)


def update_edge(a, **kwargs):
    e = a.links[-1]
    return replace(a,links=a.links[:-1]+(replace(e,**kwargs),))


def ports(a, k, *ports):
    n = replace(a.nodes[k],ports=ports)
    return replace(a,nodes=tuple(n if x.owner==n.owner else x for x in a.nodes))


def axial(log):
    case = log.case
    for initial in (Pose(),X):
        for reverse in (False,True):
            a = chain(reverse=reverse,initial=initial)
            b = solve(a)
            label = ("X" if initial==X else "I","v→p" if reverse else "p→v")
            case("O01","Однозначные концы",label,("unique",(("head","out"),("in","free"))),
                 lambda:(b.status,ends(b.chosen)))
            case("O01","Повороты",label,(I,I,I),lambda:tuple(
                 pos(b.chosen,k).world.R for k in ("p","open","v")),R)
            case("O01","Мировые точки",label,((0,0,0),(0,0,0),(0,0,112)),
                 lambda:tuple(pos(b.chosen,k).world.t for k in ("p","open","v")),T)
            case("O01","Конец в рамке втулки",label,(0,0,33),
                 lambda:pos(b.chosen,"v").world.inverse().compose(
                     pos(b.chosen,"open").world).apply((0,0,145)),T)
    free = solve(replace(chain(),anchors=())).chosen
    case("O01","Без якоря","свободная компонента",True,
         lambda:all(p.world is None for p in free.positions))
    case("O01","Относительная поза","без мира",(0,0,112),
         lambda:pos(free,"open").relative.inverse().compose(pos(free,"v").relative).t,T)
    s = local("plain")
    n = local_node(s,s.instances[0])
    n = replace(n,ports=tuple(replace(p,nominal=20,nominal_source=E,series="E",allowed=True)
                            for p in n.ports))
    a = scene((rig("l",port("in","sleeve",Pose(),20)),n,rig("r",port("in","sleeve",X,20))),
              (link("l","l","plain"),link("r","plain","r")),s,anchors=(Anchor(owner("l"),Pose(),False,E),))
    for k in ("start","end"):
        r = solve(replace(a,links=(link("l","l","plain",pins=("in",k),mode="manual"),a.links[1])))
        case("O02","Два свободных торца",k,True,
             lambda:{c.mate[2] for c in r.chosen.connections}=={"start","end"})
        case("O02","Положение второй втулки",k,(0,0,80),lambda:pos(r.chosen,"r").world.t,T)
    s = solve(chain("short",10)).chosen
    case("O02","Укороченная E","h1=12 L40",(("head","out"),("in","free")),lambda:ends(s))
    case("O02","Нет A","T01-003",(52,"absent",()),lambda:(
         s.windows[0][1],s.windows[0][2].status,s.windows[0][2].after))


def compare(log):
    case,bad = log.case,log.bad
    thread = Thread("ISO",30,1.5,"metric","R","E")
    out = port("a","threadOut",thread=thread)
    inn = port("b","threadIn",thread=thread)
    tube = port("a","tube",nominal=30,observed=30)
    socket = port("b","sleeve",nominal=30,observed=30.5)
    def pair(a,b,settings=ZERO):
        return solve(scene((rig("a",a),rig("b",b)),(link("ab","a","b",settings),)))
    for title,p,q,status in (
        ("Два приёмника",port("a","receiver"),port("b","receiver"),"conflict"),
        ("Номиналы 22/30",replace(tube,nominal=22),socket,"conflict"),
        ("Серия",replace(tube,series="Y"),socket,"conflict"),
        ("Неизвестный стандарт",replace(out,thread=replace(thread,standard=None)),inn,"unknown"),
        ("Зажим",tube,replace(socket,state="open",requires="closed"),"conflict"),
        ("Одинаковые роли",replace(tube,role="in"),replace(socket,role="in"),"conflict")):
        case("O03",title,(p.kind,q.kind),status,lambda:pair(p,q).status)
    for title,settings in (("Нет mount",HEAD),("Нет d",replace(ZERO,d_receiver=None)),
                           ("Непрерывная фаза",replace(ZERO,phi_deg=None))):
        case("O03",title,asdict(settings),("unknown",None),
             lambda:((c:=pair(tube,socket,settings).chosen.connections[0]).orientation,c.relative))
    case("O04","Независимый номинал","Ø30/30.5",("match","unknown","unknown"),
         lambda:((c:=pair(tube,socket).chosen.connections[0]).fit,c.physical,c.permission))
    case("O04","Нет номинала втулки","30.5","unknown",
         lambda:pair(tube,replace(socket,nominal=None,nominal_source=None)).status)
    bad("O04","Нет источника","номинал=30",lambda:pair(tube,replace(socket,nominal_source=None)))
    for field,v in (("pitch",1),("diameter",32),("profile","other"),("hand","L"),
                    ("execution","B"),("standard","other"),("pitch",None)):
        case("O08","Резьба "+field,v,"conflict" if v is not None else "unknown",
             lambda:pair(out,replace(inn,thread=replace(thread,**{field:v}))).status)
    case("O08","Резьба","шесть полей","match",lambda:fit(out,inn)[0])
    for contract,expected in ((None,"unknown"),(E,"unique")):
        case("O08","Парный договор",contract,expected,lambda:pair(
             port("a","custom",contract=contract),port("b","custom",contract=contract)).status)


def search(log):
    case,bad = log.case,log.bad
    p,v = rig("p",port("p","pyramid")),rig("v",port("v","sleeve",X,30))
    m = rig("m",port("a","receiver",X,variant="P"),port("b","pyramid",variant="P"),
            port("c","receiver",X,variant="T"),port("d","tube",nominal=30,variant="T"))
    a = scene((p,m,v),(link("1","p","m"),link("2","m","v")))
    case("O05","Только первый сосед","P/T","ambiguous",lambda:solve(replace(a,links=a.links[:1])).status)
    case("O05","Оба соседа","p m v",(("c","p"),("v","d")),lambda:ends(solve(a).chosen))
    case("O08","Исключающие исполнения","a+d","conflict",
         lambda:solve(ports(a,1,m.ports[0],m.ports[3])).status)
    case("O05","Повтор порта","p+m дважды","conflict",
         lambda:solve(replace(a,links=(a.links[0],link("3","m","p")))).status)
    bad("O05","Два закреплённых ребра","p",lambda:solve(replace(a,links=(
        link("1","p","m",pins=("p","a")),link("2","p","m",pins=("p","c"))))))
    case("O05","Бюджет","после первого пути",("unknown",None,("budget",)),
         lambda:((r:=solve(replace(cylinder(),budget=3))).status,r.chosen,r.incomplete))
    a = cylinder()
    case("O06","Симметрия E","два торца",("equivalent",2,"a"),
         lambda:((r:=solve(a)).status,len(r.alternatives),r.chosen.connections[0].mate[2]))
    for mark in ("ear","button"):
        case("O06","Асимметрия",mark,("ambiguous",2,None),
             lambda:((r:=solve(cylinder(mark))).status,len(r.alternatives),r.chosen))
    a = cylinder("ear")
    case("O06","Явный выбор","b",("unique","b"),
         lambda:((r:=solve(replace(a,links=(link("l","l","c",pins=("in","b"),mode="manual"),
                                             a.links[1])))).status,r.chosen.connections[0].mate[2]))
    one = replace(a,links=a.links[:1])
    b,c = a.nodes[1].ports
    case("O06","Неизвестный конкурент","один match, один unknown",("unknown",None,2),
         lambda:((r:=solve(ports(one,1,replace(b,allowed=None),c))).status,r.chosen,len(r.alternatives)))
    case("O08","Замкнутый цикл","0",2,lambda:len(solve(cycle(0)).alternatives))
    r = solve(cycle())
    case("O08","Невязка","1 мм",("conflict","cycle"),lambda:(r.status,closure(r).reason))
    case("O08","Нормы","1 мм",(1,0),lambda:(closure(r).mm,closure(r).radians),R)
    case("O08","Свидетели","a c / a b c",
         (("inst:a","edge:ca","inst:c"),("inst:a","edge:ab","inst:b","edge:bc","inst:c")),
         lambda:tuple(tuple(k[0] for k in path) for path in (closure(r).first,closure(r).second)))
    case("O08","Невязка угла","90°",pi/2,lambda:closure(solve(cycle(0,90))).radians,R)

def catalog(log):
    case = log.case
    with (B0/"03_components.csv").open(encoding="utf-8-sig") as file:
        rows = {r["id"]:r for r in csv.DictReader(file,delimiter=";")}
    s = local(catalog=True)
    for sku,id in (("4R57","S14-P172-32a175362f"),("4R57=WR","S14-P173-3bc34e40f4")):
        for other in ("2R49","2R50","4R95","4R98"):
            a = scene((rig("x",port("p","pyramid"),article=sku),
                       rig("y",port("r","receiver"),article=other)),(link("e","x","y"),),s)
            case("O07","Запрет и локатор",(sku,other),(sku,True,"conflict",(id,)),
                 lambda:(rows[id]["артикул_группа"],other in rows[id]["данные_источника"],
                         (r:=solve(a)).status,r.excluded[0].reasons))
    for other in ("4R57=ST","4R57=WR-ST","4R57X"):
        case("O07","Без переноса запрета",other,("unknown",("series",)),
             lambda:fit(port("p","pyramid"),replace(port("r","receiver"),series=None),other,"4R98"))
    case("O07","Артикулы МК","S13 7","МК-008,МК-008-01",
         lambda:rows["S13-P007-e6a237ac55"]["артикул_группа"])
    m = rig("m",port("upper","pyramid"),port("lower","pyramid"),article="МК-008")
    n = rig("new",port("upper","pyramid"),port("lower","sleeve"),article="МК-008-01")
    a = scene((m,rig("b",port("r","receiver"))),
              (link("pair","m","b",pins=("lower","r"),mode="manual"),),s)
    p = edit(start(a),replace_node(a,m.owner,n,(a.links[0].ref,)))
    case("O07","Смена исполнения","МК-008→-01",("sleeve",(),(("inst:m",1),("edge:pair",1))),
         lambda:(p.current.inputs.nodes[-1].ports[-1].kind,p.current.inputs.links,p.current.invalidated))
    case("O07","Прежний приёмник","-01","conflict",lambda:solve(replace(
        p.current.inputs,links=(link("fresh","new","b",pins=("lower","r")),))).status)
    for tag in ("S14-P142-d91ff3ff5a","S14-P208-a6be083f1d"):
        case("O07","Спор номинала",tag,(True,True,None),lambda:(
             "30" in rows[tag]["размеры_фрагменты"],"34" in rows[tag]["размеры_фрагменты"],
             next(f.value for f in s.fields if f.ref==ref("catalog.unresolved"))))
    case("O07","7H13CE","S11 59",(36,38.2),lambda:tuple(f.value for f in s.fields
         if f.quantity=="hole_pitch" and "7H13CE" in f.locator))
    for sku,tag,term in (("4R180","S14-P267-8d360464fa","торсионное"),
                         ("4R152","S14-P270-71dd8f01d3","зарядки")):
        case("O15","Проверка локатора",sku,(sku,True,tag),lambda:(
             rows[tag]["артикул_группа"],term in rows[tag]["данные_источника"],
             presentation(service(sku),None)["services"][0]["locator"]))
    def mode(a):
        return presentation(a,solve(a).chosen)["services"][0]
    case("O15","Механический","4R180",("torsion/shock",None,None,None,None),
         lambda:tuple(mode(service("4R180"))[k] for k in
                      ("operation","limits","orientation_deg","service","trajectory")))
    case("O15","Разные интерфейсы","4R180 / 4R152",(("disc","pyramid interface"),
         ("plate4","plate4"),2),lambda:(mode(service("4R180"))["interfaces"],
         mode(service())["interfaces"],mode(service())["channels"]))
    a = service()
    b = replace(a,nodes=(replace(a.nodes[0],state="removed",owner=("inst:pump",2)),),
                order=(("inst:pump",2),))
    project = edit(start(a),b)
    case("O15","Снятие","4R152",("attached","removed",90,None,None,None,"stale"),
         lambda:(mode(project.previous.inputs)["service"],*(mode(project.current.inputs)[k]
                 for k in ("service","orientation_deg","limits","operation","trajectory")),
                 project.validity(a)))


def tube_tests(log):
    case = log.case
    for fixed in (False,True):
        a = chain(fixed=fixed)
        project = start(a)
        s = project.current.result.chosen
        case("O09","Начальное состояние",("L100",fixed),(145,112,((15,45),),((45,60),(65,112))),
             lambda:(s.windows[0][1],pos(s,"v").world.t[2],s.windows[0][2].after,s.windows[0][3].after),T)
        draft = resize(a,120)
        out = edit(project,draft)
        if fixed:
            failure = out.rejected[0]
            case("O09","Несовместимые фиксаторы","L120",(20,0),
                 lambda:(closure(failure.result).mm,closure(failure.result).radians),R)
            case("O09","Полный откат","p=0 v=112",(True,1,"stale",True,"current","stale"),
                 lambda:(out.current==project.current,out.current.ref[1],failure.validity,
                         failure.draft==draft,out.validity(a),out.validity(draft)))
            case("O09","Повтор отказа","тот же ввод",True,lambda:edit(out,draft)==out)
            case("O09","Сохранение отказа","JSON",True,lambda:loads(dumps(out))==out)
        else:
            s = out.current.result.chosen
            case("O09","Пересчёт","120 cut60…65",(165,132,((15,45),),((45,60),(65,132))),
                 lambda:(s.windows[0][1],pos(s,"v").world.t[2],s.windows[0][2].after,s.windows[0][3].after),T)
            case("O09","Версии","после правки",(1,2,2,2),lambda:(out.previous.ref[1],
                 out.current.ref[1],s.windows[0][0][1],s.connections[1].ref[1]))
            case("O09","Исключение применяется один раз","120→100→120",True,
                 lambda:solve(resize(resize(draft,100),120)).chosen.windows[0][1:]==s.windows[0][1:])
    for length,d,h,status,after in ((33,33,78,"absent",()),(100,0,145,"preliminary",((45,60),(65,145.0))),
                                    (100,None,145,"unknown",None),(0,0,45,"absent",())):
        a = resize(chain(d=d),length)
        s = solve(a).chosen
        case("O09","Границы B E",(length,d),(h,status,after,((15,45),)),
             lambda:(s.windows[0][1],s.windows[0][3].status,s.windows[0][3].after,s.windows[0][2].after))
    case("O09","Избыточное вложение","101>100","conflict",lambda:solve(chain(d=101)).status)
    log.bad("O09","Отрицательное d",-1,lambda:solve(chain(d=-1)))
    a = chain(d=15)
    for model,expected in (("plane",30),(None,None)):
        b = update_edge(a,settings=replace(a.links[-1].settings,beta_deg=60,tube_model=model))
        case("O09","d вдоль трубки","15/cos60 "+str(model),expected,
             lambda:solve(b).chosen.connections[-1].d_tube,T if model else None)
    a = chain()
    v = a.nodes[-1].ports[0]
    b = ports(a,2,replace(v,mount=frame(Pose(X.R,(0,0,33)),E)))
    b = ports(b,1,b.nodes[1].ports[0],replace(b.nodes[1].ports[1],mount=frame(z(145),E)))
    b = update_edge(b,settings=replace(a.links[-1].settings,basis="included"))
    s = solve(b).chosen
    case("O09","Вложение уже в mount","d=33",(112,0,33),lambda:(
         pos(s,"v").world.t[2],s.connections[-1].matrix.t[2],s.connections[-1].d_tube),T)


def manual():
    a = chain()
    e = a.links[-1]
    settings = replace(e.settings,phi_deg=35,beta_deg=8,alpha_deg=-4,u=4,v=2,d_receiver=20)
    return update_edge(a,ref=("edge:tube",2),settings=settings,mode="manual",
                       pins=(key(owner("open"),"free"),key(owner("v"),"in")),
                       locks=("pins","phi_deg"))


def transactions(log):
    case,bad = log.case,log.bad
    initial = start(chain())
    a = manual()
    project = edit(initial,a)
    case("O11","Правка связи","ручной режим",(2,"manual",35,8,-4,4,2,20,("pins","phi_deg")),
         lambda:((e:=project.current.result.chosen.connections[-1]).ref[1],e.mode,
                 e.settings.phi_deg,e.settings.beta_deg,e.settings.alpha_deg,
                 e.settings.u,e.settings.v,e.settings.d_receiver,e.locks))
    def repeat():
        p = loads(dumps(project))
        for _ in range(100):
            if solve(p.current.inputs)!=project.current.result:
                return False
            p = edit(p,p.current.inputs)
        return dumps(p)==dumps(project)
    case("O11","100 пересчётов","точное равенство JSON",True,repeat)
    b = resize(a,120)
    out = edit(project,b)
    case("O11","Сохранить настройки","L120",(3,True,2),lambda:(
        out.current.ref[1],out.current.inputs.links[-1].settings==a.links[-1].settings,
        out.current.inputs.links[-1].pins[0][0][1]))
    for field,draft in (("phi",update_edge(a,ref=("edge:tube",3),settings=replace(
            a.links[-1].settings,phi_deg=0))),("порт",update_edge(a,ref=("edge:tube",3),
            pins=(key(owner("open"),"head"),a.links[-1].pins[1])))):
        case("O11","Запрет изменения",field,"stale",lambda:edit(project,draft).rejected[-1].validity)
    p = edit(project,add_node(a,rig("extra")))
    case("O10","Добавление","extra",(3,4),lambda:(p.current.ref[1],len(p.current.inputs.nodes)))
    d = duplicate(p.current.inputs,owner("open"),"inst:copy")
    q = edit(p,d)
    case("O10","Независимая копия","новый ID",(4,5,True,True,None),
         lambda:(q.current.ref[1],len(q.current.inputs.nodes),q.current.inputs.local.fields==a.local.fields,
                 q.current.inputs.links==a.links,pos(q.current.result.chosen,"copy").world))
    bad("O10","Иммутабельность","копия",lambda:setattr(d.nodes[-1],"owner",owner("z")),FrozenInstanceError)
    bad("O10","Повтор ID","open",lambda:duplicate(d,owner("open"),"inst:open"))
    bad("O10","Удаление с ребром","v",lambda:remove_node(d,owner("v"),()))
    swapped = replace_node(d,owner("v"),rig("new",port("out","pyramid")),(a.links[-1].ref,))
    r = edit(q,swapped)
    case("O10","Замена со снятием связи","v→new",(1,("inst:v","edge:tube"),True),
         lambda:(len(r.current.inputs.links),tuple(x[0] for x in r.current.invalidated),
                 r.current.inputs.local.fields==a.local.fields))
    removed = remove_node(swapped,owner("extra"),())
    u = edit(r,removed)
    case("O10","Удаление","extra",(("inst:extra",1),),lambda:u.current.invalidated)
    case("O10","Повторное использование ID","extra","stale",lambda:edit(u,swapped).rejected[-1].validity)
    case("O10","Перестановка","обратный порядок",True,lambda:edit(project,replace(a,
         order=a.order[::-1])).current.result==project.current.result)
    case("O10","Только граф","убрать второе ребро",None,
         lambda:pos(edit(project,replace(a,links=a.links[:1])).current.result.chosen,"v").world)
    case("O10","История правок","повторное чтение",True,lambda:loads(dumps(u))==u)
    f = functions()
    lock = next(n for n in f.nodes if n.recipe=="lock")
    bad("O10","Потеря доступа","finger",lambda:solve(replace(f,nodes=tuple(
        replace(n,regions=tuple(x for x in n.regions if x.id!="finger")) if n==lock else n
        for n in f.nodes))))
    bad("O10","Нельзя выдать копию за M","L01",lambda:duplicate(f,lock.owner,"inst:copy"))
    case("O10","Исходные измерения","правка L120",True,lambda:all(x in resize(f,120).local.fields
         for x in f.local.fields if x.grade=="M"))

def persistence(log):
    case,bad = log.case,log.bad
    text = (B/"implementation_v2_09_b2"/"04_results.json").read_text()
    old = loads(text)
    case("O12","B.2/1 до миграции","04_results",True,lambda:codec.dumps(old)==text)
    p = migrate(old)
    case("O12","Явная миграция","30 экземпляров",(True,(),(),True,True,True),
         lambda:(p.current.inputs.local==old,p.current.inputs.links,p.current.inputs.anchors,
                 all(x.world is None for x in p.current.result.chosen.positions),
                 any("unknown" in x for x in p.migration),any("stale" in x for x in p.migration)))
    case("O12","Двойной цикл","B.2 → B.3",True,
         lambda:dumps(loads(dumps(loads(dumps(p)))))==dumps(p))
    p = start(manual())
    original = dumps(p)
    for name,mutation in (
        ("версия",lambda d,a:d.update(schema="2.09-B.3/999")),
        ("алгоритм",lambda d,a:d.update(algorithm="graph/999")),
        ("порт",lambda d,a:a["links"][1]["pins"][0].__setitem__(2,"ghost")),
        ("владелец",lambda d,a:a["links"][1]["a"].__setitem__(1,2)),
        ("группа",lambda d,a:a["nodes"][1].update(groups=[])),
        ("источник",lambda d,a:a["anchors"][0].update(source=["src:bench",99])),
        ("результат",lambda d,a:d["history"][0]["result"].update(status="unknown")),
        ("число",lambda d,a:a["links"][1]["settings"].update(u=True)),
        ("дайджест",lambda d,a:d["history"][0].update(digest="0"*64)),
        ("граница R",lambda d,a:a["anchors"][0]["pose"]["R"][0].__setitem__(0,1+4e-11))):
        def corrupt():
            d = codec.parse(original)
            mutation(d,d["history"][0]["inputs"])
            return loads(json.dumps(d))
        bad("O12","Атомарный отказ",name,corrupt)
    for text in ('{"schema":0,"schema":1}', '{"x":NaN}', '{"x":1e999}'):
        bad("O12","Строгий JSON",text,lambda:loads(text))
    case("O12","После отказов","без частичного принятия",True,lambda:original==dumps(p))
    a = manual()
    for tag,pins in (("ghost",(key(owner("open"),"ghost"),key(owner("v"),"in"))),
                     ("rev",(key(("inst:open",2),"free"),key(owner("v"),"in")))):
        bad("O12","Прямая проверка ссылки",tag,lambda:solve(update_edge(a,pins=pins)))
    bad("O12","Численный отказ без изменения принятого снимка","diag",lambda:start(replace(
        a,anchors=(replace(a.anchors[0],pose=Pose(((1+4e-11,0,0),I[1],I[2]))),))))
    e = bench(fixture())
    q = migrate(e)
    broken = changed(e,ref("series60.row_B_z"),value=99)
    case("O12","Откат R","55→99",("stale",True),
         lambda:((x:=edit(q,replace(q.current.inputs,local=broken))).rejected[0].validity,
                 x.current==q.current))


def eccentric():
    s = local("offset")
    n = local_node(s,s.instances[0])
    n = replace(n,ports=tuple(replace(p,contract=E,allowed=True) for p in n.ports))
    return scene((rig("base",port("p","custom",contract=E)),n,
                  rig("tip",port("q","custom",X,contract=E))),
                 (link("base","base","offset",pins=("p","a")),
                  link("tip","offset","tip",pins=("b","q"))),s,
                 anchors=(Anchor(owner("base"),Pose(),True,E),),side="right",anatomy=Pose())


def geometry(log):
    case,bad = log.case,log.bad
    c = Settings("face",3,4,2,90,0,0).matrix()
    case("O13","Базис C","90°",((0,1,0),(1,0,0),(0,0,-1)),lambda:c.R,R)
    case("O13","Обратный перенос","4,2,−3",(-2,-4,-3),lambda:c.inverse().t,T)
    case("O13","Прямой ход","1,0,0",(4,3,-3),lambda:c.apply((1,0,0)),T)
    case("O13","Обратный ход","4,3,−3",(1,0,0),lambda:c.inverse().apply((4,3,-3)),T)
    case("O13","Порядок ZYX","φ=β=α=90°",((0,0,-1),(0,-1,0),(-1,0,0)),
         lambda:Settings("face",3,4,2,90,90,90).matrix().R,R)
    a = eccentric()
    s = solve(a).chosen
    tip = pos(s,"tip").world
    case("O13","Второй порт через граф","E01",(10,0,40),lambda:tip.t,T)
    case("O13","Проба вдоль +Z","100 мм",(23.917310096,0,139.026806874),
         lambda:tip.apply((0,0,100)),T)
    case("O13","Наклон","8°",(0.13917310096006544,0,0.9902680687415704),
         lambda:tuple(r[2] for r in tip.R),R)
    g = Pose.rotation((0,0,1),90,(20,30,50))
    b = replace(a,anchors=(replace(a.anchors[0],pose=g),))
    t = solve(b).chosen
    case("O13","Общая G","Rz90 и перенос",(20,40,90),lambda:pos(t,"tip").world.t,T)
    case("O13","Инвариант G","относительная T",(tip.R,tip.t),
         lambda:((p:=pos(t,"base").world.inverse().compose(pos(t,"tip").world)).R,p.t),R)
    left = replace(a,side="left",mirror_E=True)
    view = presentation(left,solve(left).chosen)
    mirror = next(p.world for p in view["positions"] if p.owner==owner("tip"))
    case("O13","Зеркальная точка","левая",(-23.917310096,0,139.026806874),
         lambda:mirror.apply((0,0,100)),T)
    case("O13","Отражённый локальный бокс","центр",(-5,0,20),
         lambda:view["nodes"][1]["regions"][0].pose.t,T)
    case("O13","det и ортогональность","SRS",(1,I),lambda:(
         dot(mirror.R[0],cross(*mirror.R[1:])),mirror.inverse().compose(mirror).R),R)
    case("O13","Зеркало после загрузки","JSON",True,lambda:loads(dumps(start(left)))==start(left))
    bad("O13","Нет зеркала M","L01",lambda:solve(replace(functions(),mirror_E=True)))
    bad("O13","Нет зеркала резьбы","threadOut",lambda:solve(scene((
        rig("r",port("t","threadOut")),),side="left",mirror_E=True)))
    case("O13","Внешний наклон и фаза","β=60 φ=90 α=0",
         (0,-sqrt(3)/2,-0.5),lambda:tuple(row[2] for row in
         Settings("face",3,0,0,90,60,0).matrix().R),R)


def real_pair():
    s = local("T01-002","V01-001")
    return scene(tuple(local_node(s,i) for i in s.instances),
                 (link("real","V01-001","T01-002",Settings("face"),
                       pins=("in","free"),mode="declared"),),s)


def measured():
    return scene((rig("a",replace(port("i","receiver"),series=None,face=Frame())),
                  rig("b",replace(port("j","pyramid"),face=Frame()))),
                 (link("m","a","b",Settings("measured",measured=Pose(t=(3,7,42))),
                       pins=("i","j"),mode="manual"),),anchors=(Anchor(owner("a"),Pose(),True,E),))


def functional(log):
    case,bad = log.case,log.bad
    a = real_pair()
    r = solve(a)
    case("O04","Карточки A","T01-002 и V01",("unknown",None,None,None,None),
         lambda:(r.status,r.chosen,r.alternatives[0].connections[0].relative,
                 r.alternatives[0].connections[0].d_tube,r.alternatives[0].windows[0][1]))
    case("O04","Сырое поле сохранено","T01-002","33/500",
         lambda:next(f.raw for f in a.local.fields if f.quantity=="H_raw"))
    p = loads(dumps(start(measured())))
    case("O14","Ручная измеренная T на стенде E","базы неизвестны",
         ("unknown","measured","unknown",(3,7,42)),lambda:(
         (e:=p.current.result.chosen.connections[0]).fit,e.orientation,e.physical,
          pos(p.current.result.chosen,"b").world.t))
    bad("O14","Нет источника ручной позы","manual",lambda:solve(update_edge(
        measured(),source=("src:missing",1))))
    a = functions()
    r = solve(a).chosen
    valve = pos(r,"P01-001").world
    case("O14","Точка P01","host=p",(3,4,50),lambda:valve.t,T)
    case("O14","Через 10 мм","нормаль 0 0.6 0.8",(3,10,58),lambda:valve.apply((0,0,10)),T)
    case("O14","Ось Y","ориентир X",(0,0.8,-0.6),lambda:tuple(x[1] for x in valve.R),R)
    for guide in (None,(0,0.6,0.8)):
        case("O14","Свободная фаза P01",guide,None,
             lambda:pos(solve(functions(guide)).chosen,"P01-001").world)
    case("O14","Нет осевого влияния","снять клапан",True,
         lambda:all(pos(r,k)==pos(solve(replace(a,mounts=())).chosen,k) for k in ("p","open","v"))
         and len(r.connections)==2 and r.windows[0][1]==145)
    bad("O14","Чужая группа P01","foot",lambda:solve(replace(a,mounts=(
        replace(a.mounts[0],group="local:foot"),))))
    for buttons,expected in ((a.buttons,(-1,37)),((),(None,None))):
        case("O14","L01 знак и азимут",str(expected),expected,
             lambda:presentation(replace(a,buttons=buttons),r)["buttons"][0][1:])
    case("O14","F01","нет крепежа","forbidden",lambda:next(
         n["permission"] for n in presentation(a,r)["nodes"] if n["owner"]==owner("plusKnown")))
    case("O14","R01 группы","разрыв",2,lambda:sum(
         any(k==owner("R01-001") for k,g in group) for group in r.groups))
    case("O14","R01 пределы","статический обмер",(None,None),lambda:tuple(
         presentation(a,r)["services"][0][k] for k in ("stroke","angle")))
    case("O14","Резерв","S01 K01 насос",[(None,None)]*3,lambda:[
         (n.ports,n.regions) for n in a.nodes if n.recipe in ("shock","knee","pump")])
    s = local("R01-001")
    n = local_node(s,s.instances[0])
    x = rig("x",port("a","pyramid"),port("b","tube",nominal=30))
    b = scene((n,x),(link("l","x","R01-001",Settings("face"),pins=("a","receiver")),
                     link("r","x","R01-001",Settings("face"),pins=("b","tube"))),s)
    case("O14","Запрет жёсткого моста","R01",("Жёсткий мост R01",),
         lambda:solve(b).excluded[0].reasons)


def additional(log):
    from scripts.v2_09_b.snapshot import resize_tube
    case,bad = log.case,log.bad
    a = real_pair()
    bad("O09","База A без обмера","d=0",lambda:solve(update_edge(a,settings=ZERO)))
    a = chain()
    case("O09","Полный контроль окна без выреза","L100 d33",((45,112.0),),
         lambda:solve(resize(chain("full",33),100)).chosen.windows[0][3].after)
    p = migrate(local("open"))
    d = resize_tube(p.current.inputs,owner("open"),20)
    case("O09","Старое L_insert не ограничивает новую длину","33→нет связи",
         (2,65,"unknown",True),lambda:((q:=edit(p,d)).current.ref[1],
         q.current.result.chosen.windows[0][1],q.current.result.chosen.windows[0][3].status,
         all(f in q.current.inputs.local.fields for f in p.current.inputs.local.fields)))
    a = cylinder("ear")
    p = start(a)
    for rev,k in ((2,"a"),(3,"b")):
        edge = replace(link("l","l","c",pins=("in",k),mode="manual"),ref=("edge:l",rev))
        p = edit(p,replace(a,links=(edge,a.links[-1])))
        case("O11","Смена порта с чтением",k,(rev,k),
             lambda:((q:=loads(dumps(p))).current.ref[1],q.current.result.chosen.connections[0].mate[2]))
    a = chain()
    case("O11","Отсутствие дискретизации","фаза неизвестна","unknown",lambda:solve(update_edge(
         a,settings=replace(a.links[-1].settings,phi_deg=None))).status)
    q = start(a)
    bad_pose = Pose(((1+4e-11,0,0),I[1],I[2]))
    draft = replace(a,nodes=(replace(a.nodes[0],initial=bad_pose),)+a.nodes[1:])
    bad("O12","Проверка начальной позы","строгий импорт",lambda:start(draft))
    case("O12","Не снимать фиксатор правкой","потеря якоря",True,
         lambda:edit(q,replace(a,anchors=())).current==q.current)
    b = replace(a,anchors=a.anchors+(Anchor(owner("v"),bad_pose,True,E),))
    case("O12","Численный отказ транзакции","diag",("stale",True),
         lambda:((x:=edit(q,b)).rejected[0].validity,x.current==q.current))
    f = functions()
    r = next(n for n in f.nodes if n.recipe=="rotator")
    wrong = replace(f.local,groups=("group:same",),instances=tuple(replace(i,
        group_map=tuple((g,"group:same") for g in r.groups)) if i.ref==r.owner else i
        for i in f.local.instances))
    case("O14","Явное замыкание через groupMap","R01","conflict",
         lambda:solve(replace(f,local=wrong)).status)
    case("O14","Сохранение P01 и настроек L01","L120",True,
         lambda:loads(dumps(edit(start(f),resize(f,120)))).current.inputs.mounts==f.mounts
         and edit(start(f),resize(f,120)).current.inputs.buttons==f.buttons)
    a = service()
    b = replace(a,nodes=(replace(a.nodes[0],orientation_deg=180,owner=("inst:pump",2)),),
                order=(("inst:pump",2),))
    case("O15","Поворот без снятия","E 90→180",("attached",180),
         lambda:((n:=edit(start(a),b).current.inputs.nodes[0]).state,n.orientation_deg))


def examples():
    """Каждое значение — самостоятельный документ B.3."""
    minimum = scene((rig("p",port("out","pyramid")),rig("r",port("in","receiver",X))),
                    (link("pair","p","r"),),anchors=(Anchor(owner("p"),Pose(),True,E),))
    fixed,free = chain(fixed=True),chain()
    uncertain = cylinder("ear")
    a = service()
    b = replace(a,nodes=(replace(a.nodes[0],owner=("inst:pump",2),state="removed"),),
                order=(("inst:pump",2),))
    closed = cycle(0)
    defect = update_edge(cycle(),ref=("edge:ca",2))
    samples = {
        "minimal":start(minimum,"asm:minimal"),
        "forward":edit(start(free,"asm:length"),resize(free,120)),
        "reverse":start(chain(reverse=True),"asm:reverse"),
        "locked":edit(start(fixed,"asm:locked"),resize(fixed,120)),
        "manual":edit(start(free,"asm:manual"),manual()),
        "measured_E":start(measured(),"asm:measurement"),
        "equivalent":start(cylinder(),"asm:symmetric"),
        "alternatives":start(uncertain,"asm:ear"),
        "closure":edit(start(closed,"asm:loop"),defect),
        "E01":start(eccentric(),"asm:E01"),
        "mirror":start(replace(eccentric(),side="left",mirror_E=True),"asm:mirror"),
        "functions":start(functions(),"asm:functions"),
        "A_incomplete":start(real_pair(),"asm:incomplete"),
        "4R152":edit(start(a,"asm:service"),b),
        "4R180":start(service("4R180"),"asm:motion"),
        "no_B":start(resize(free,33),"asm:full"),
        "short":start(chain("short",10),"asm:short"),
        "migration":migrate(run.minimal(fixture())),
    }
    samples["tilt"] = start(update_edge(free,settings=replace(
        free.links[-1].settings,beta_deg=60,d_receiver=15)),"asm:tilt")
    samples["unknown_depth"] = start(chain(d=None),"asm:unknown")
    catalog_data = local(catalog=True)
    for sku in ("4R57","4R57=WR"):
        for other in ("2R49","2R50","4R95","4R98"):
            base = scene((rig("x",port("p","pyramid"),article=sku),
                          rig("y",port("r","receiver"),article=other)),s=catalog_data)
            samples[sku+"/"+other] = edit(start(base,"asm:"+sku.replace("=",".")+"."+other),
                                          replace(base,links=(link("pair","x","y"),)))
    for key,p in samples.items():
        text = dumps(p)
        if dumps(loads(text))!=text:
            raise ValueError(key)
    return samples


def run_all():
    original = run.Results()
    s = fixture()
    run.test_data(s,original)
    run.test_math(original)
    run.test_models(s,original)
    run.test_zones(original)
    if len(original.rows)!=158 or any(r["status"]!="PASS" for r in original.rows):
        raise SystemExit("Ошибка D/Q")
    checks = gate()
    log = Log()
    for suite in (axial,compare,search,catalog,tube_tests,transactions,persistence,geometry,functional,additional):
        suite(log)
    log.finish()
    return original.rows+checks+sorted(log.rows,key=lambda r:r["id"])


if __name__=="__main__":
    print("Всего",len(run_all()))
