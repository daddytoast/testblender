"""Статика G01–G12. Независимые номиналы заданы в миллиметрах."""
from dataclasses import replace
from math import cos, sin, radians, pi, dist

from scripts.v2_09_b import snapshot, codec
from scripts.v2_09_b.clearance4 import (VERSION, ENGINE, Stand, Select, Query, Joint, Mask,
    graph, calculate, dumps, loads, validity, classify)
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.shapes import Box, Cylinder, Tube, Frustum, Profile
from scripts.v2_09_b.mesh4 import Mesh, triangulate, mirror
from .test_gate import Log
from .test_b3 import (eccentric, real_pair, functions, local_node, owner, rig, port, link,
    X, scene, chain, pos, local, Anchor, ZERO, E, solve)


def part(name,s,t=(0,0,0),**kw):
    return Stand((owner(name),"region",name),"local:body","fixed","E B.4 / "+name,
                 s,Pose(t=t),**kw)


def select(name,region,group="body"):
    return Select((owner(name),"region",region),"local:"+group)


def plain(d1,d2):
    s = local("plain")
    n = local_node(s,s.instances[0])
    n = replace(n,ports=tuple(replace(p,nominal=20,nominal_source=E,series="E",allowed=True)
                            for p in n.ports))
    def depth(d):
        return replace(ZERO,d_receiver=d,tube_model="plane")
    return scene((rig("l",port("in","sleeve",Pose(),20)),n,rig("r",port("in","sleeve",X,20))),
                 (link("l","l","plain",depth(d1),pins=("in","start"),mode="manual"),
                  link("r","r","plain",depth(d2),pins=("in","end"),mode="manual")),s,
                 anchors=(Anchor(owner("l"),Pose(),False,E),))


def cube(size,ref="cube"):
    return triangulate(("mesh:"+ref,1),Box((size,)*3))


def merge(first,second,t=(0,0,0),reverse=False):
    vs = first.vertices+tuple(Pose(t=t).apply(p) for p in second.vertices)
    fs = first.faces+tuple(tuple(i+len(first.vertices) for i in
                          (f[::-1] if reverse else f)) for f in second.faces)
    return Mesh(("mesh:compound",1),vs,fs)


def raw(d,i=0):
    return d["pairs"][i]["raw"]


def gap(d,i=0):
    return raw(d,i)["g"]["bounds"]


def values(d):
    r = raw(d)
    return gap(d),r["b"]["bounds"],r["modelStatus"]


def suite():
    log = Log()
    docs,stale,negative = {},[],[]
    def run(name,a,b,**kw):
        q = Query(("check:"+name,1),a if type(a) is tuple else (a,),
                  b if type(b) is tuple else (b,),**kw)
        assert name not in docs
        docs[name] = calculate(q)
        return docs[name]
    def case(d,title,expected,fn,tol=None):
        name = d["id"][0][6:]
        log.case(name[:3],title,name,expected,fn,tol)
    def exact(d,g,b,status):
        case(d,"Закрытые интервалы g, b",((g,g),(b,b)),lambda:values(d)[:2],0)
        case(d,"Класс",status,lambda:values(d)[2])
        case(d,"Расстояния между свидетелями",(g,b),lambda:
             [dist(raw(d)[i]["witness"]["a"],raw(d)[i]["witness"]["b"]) for i in ("g","b")],1e-10)
    wall = part("wall",Tube(33,100,30,"synthetic"),role="shell")
    plane = part("plane",Box((10,80,150)),(30,0,40),role="shell")
    rod = part("rod",Cylinder(10,80),(0,0,10))
    def moved(a,*t):
        return replace(a,pose=Pose(t=t))
    for x,g,status in ((0,20,"clear"),(6,14,"clear"),(20,0,"contact"),(22,0,"penetration")):
        b = moved(rod,x,0,10)
        d = run("G01.smooth"+str(x),wall,b)
        exact(d,g,g,status)
        if x<20:
            case(d,"Полость","inside_lumen",lambda:raw(d)["placement"])
        m = run("G01.mesh"+str(x),replace(wall,n=32,phase_deg=180/32),replace(b,n=32))
        expected = max(0,30*cos(pi/32)-x-10)
        case(m,"Грань напротив вершины",(expected,expected),lambda:gap(m),1e-12)
        case(m,"Класс вписанной сетки","clear" if x<20 else "penetration",
             lambda:raw(m)["modelStatus"])
        case(m,"Номинал в расширенном интервале",True,lambda:
             all(raw(m)[k]["reference"][0]<=g<=raw(m)[k]["reference"][1] for k in ("g","b")))
        log.rows[-1]["inputs"] = [m["id"],g]
    for name,obj,b in (("tiny",part("tiny",Cylinder(.5,80),(31.5,0,10)),1),
                       ("large",part("large",Cylinder(40,120),(0,0,-10)),7),
                       ("box",part("largeBox",Box((80,80,120)),(0,0,50)),7)):
        for i,(a,c) in enumerate(((wall,obj),(obj,wall))):
            exact(run("G02."+name+str(i),a,c),0,b,"penetration")
            m = run("G02.mesh"+name+str(i),replace(a,n=32),replace(c,n=32))
            case(m,"Внутренность и граница",(True,True,"penetration"),lambda:
                 (gap(m)==(0,0),raw(m)["b"]["bounds"][0]>0,raw(m)["modelStatus"]))
            case(m,"b эталона",True,lambda:raw(m)["b"]["reference"][0]<=b<=raw(m)["b"]["reference"][1])
    for name,obj,g in (("exterior",moved(rod,52,0,10),9),
                       ("crosses_end",part("cross",Cylinder(10,70),(0,0,-10)),20)):
        d = run("G03."+name,wall,obj)
        exact(d,g,g,"clear")
        case(d,"Размещение",name,lambda:raw(d)["placement"])
        m = run("G03.mesh"+name,replace(wall,n=32),replace(obj,n=32))
        case(m,"Зазор без крышки",True,lambda:gap(m)[0]>0 and
             raw(m)["g"]["reference"][0]<=g<=raw(m)["g"]["reference"][1])
    exact(run("G03.disks",part("a",Cylinder(4,5)),part("b",Cylinder(6,10),(0,0,8))),3,3,"clear")
    d = run("G03.box",wall,part("inner",Box((6,8,10)),(0,0,20)))
    exact(d,25,25,"clear")

    mesh = cube(4)
    f = mesh.faces
    for reason,bad in (("open",replace(mesh,faces=f[1:])),
        ("winding",replace(mesh,faces=(f[0][::-1],)+f[1:])),
        ("self_intersection",merge(mesh,mesh,(1,1,1))),
        ("degenerate",replace(mesh,faces=f+((0,0,1),))),
        ("nonmanifold_edge",replace(mesh,faces=f+((0,1,6),))),
        ("duplicate_face",replace(mesh,faces=f+(f[0],))),
        ("duplicate_vertex",replace(mesh,vertices=mesh.vertices+(mesh.vertices[0],))),
        ("shell_orientation",merge(mesh,cube(2)))):
        d = run("G04."+reason,part("broken",bad),plane)
        case(d,"Брак топологии",(reason,"invalid",None,"unknown"),lambda:
             (d["pairs"][0]["topology"][0],d["pairs"][0]["validity"],gap(d),raw(d)["modelStatus"]))
    cavity = part("cavity",merge(mesh,cube(2),reverse=True))
    inner = part("inner",Box((1,1,1)))
    exact(run("G04.inner",cavity,inner),.5,.5,"insufficient")
    for direction in (0,1):
        a,b = part("many",merge(mesh,mesh,(12,0,0))),moved(inner,12,0,0)
        d = run("G04.multi"+str(direction),*((a,b) if direction==0 else (b,a)))
        exact(d,0,1.5,"penetration")
        case(d,"Две компоненты",2,lambda:d["pairs"][0]["components"][direction])
    exact(run("G04.tube",replace(wall,n=32),part("far",Box((2,2,2)),(40,0,50))),6,6,"clear")
    for interval,relation,status in (((1.98,1.99),"separate","insufficient"),
        ((1.99,2.01),"separate","unknown"),((2,2.02),"separate","clear"),
        ((.01,.01),"separate","unknown"),((.019,.021),"separate","unknown"),
        ((0,0),"unknown","unknown"),(None,"unknown","unknown"),((0,0),"contact","contact")):
        log.case("G05","Знак, ε и порог",(interval,relation,2,.02),status,
                 lambda:classify(interval,relation))
    unit = part("block",Box((2,2,2)))
    d = run("G05.close",unit,moved(inner,1.51,0,0))
    case(d,"Положительный зазор",("unknown",True),lambda:(raw(d)["modelStatus"],gap(d)[0]>0))
    d = run("G05.null",unit,replace(inner,pose=None,assertion="unknown",coverage="unknown"))
    case(d,"Нет базы",None,lambda:gap(d))

    tube = part("pipe",Tube(15,80,12,"synthetic"))
    ear = part("ear",Box((14,6,6)),(20,0,20))
    screw = part("screw",Box((6,4,4)),(26,0,50))
    missing = replace(screw,shape=None,assertion="unknown",coverage="unknown",inventory="partial")
    exact(run("G06.pipe",tube,plane),10,10,"clear")
    d = run("G06.ear",(tube,ear),plane)
    case(d,"Ухо до x27",(ear.key,0,"penetration"),lambda:
         (d["material"]["known_model_min"]["upper"]["pair"][0],gap(d,1)[1],
          raw(d,1)["modelStatus"]))
    case(d,"Точка внутри уха",(26,0,20),lambda:raw(d,1)["g"]["witness"]["a"],0)
    d = run("G06.screw",(tube,screw),plane)
    case(d,"Независимый винт",screw.key,lambda:raw(d,1)["g"]["witness"]["featureA"]["key"])
    d = run("G06.absent",(tube,missing),plane)
    case(d,"Утрата сведений",("partial","unknown",0),lambda:
         (d["material"]["coverage"],d["material"]["realStatus"],d["material"]["total_E"]["lower"]))


    def assembly(a):
        return graph(snapshot.start(a))
    def info(d,i=0):
        return d["pairs"][0]["regions"][i]
    def single(a,b,scene):
        return Query(("check:one",1),(a,),(b,),assembly(scene))
    ends = tuple(part("adapter"+str(i),Box((30,30,10)),(0,0,i)) for i in (0,15))
    d = run("G07.adapter",ends+(moved(screw,26,0,15),),plane)
    case(d,"Адаптер без трубки",((10,10),(10,10),(0,0)),lambda:
         [gap(d,i) for i in range(3)],0)
    case(d,"Источник пересечения",[(screw.key,plane.key)],lambda:d["material"]["penetrations"])
    bridge = select("offset","bridge")
    for side in ("left","right"):
        a = replace(eccentric(),side=side,mirror_E=side=="left")
        d = run("G07."+side,bridge,plane,assembly=assembly(a))
        exact(d,9,9,"clear")
        case(d,"Каноническая рамка E01",(5,0,20),lambda:info(d)["pose"]["t"],0)
        case(d,"Край x16",16,lambda:raw(d)["g"]["witness"]["a"][0],0)
    a = eccentric()
    endpoint = pos(solve(a).chosen,"tip").world
    tip = replace(part("tipBox",Box((8,6,12))),pose=endpoint)
    d = run("G07.tip",tip,plane,assembly=assembly(a))
    angle = radians(8)
    expected = 15-4*cos(angle)-6*sin(angle)
    case(d,"Порт B, x=10 и наклон 8°",(expected,expected),lambda:gap(d),1e-12)
    case(d,"Дальняя вершина E01",(25-expected,40-4*sin(angle)+6*cos(angle)),
         lambda:raw(d)["g"]["witness"]["a"][::2],1e-12)
    p01 = select("P01-001","thread")
    tube_region = select("open","tube")
    for guide in (None,(1,0,0)):
        a = functions(guide)
        d = run("G07.mount"+str(int(bool(guide))),p01,plane,assembly=assembly(a))
        if guide:
            case(d,"Боковая рамка",(3,4,50),lambda:info(d)["pose"]["t"],0)
            case(d,"Наклонный клапан, x центра 3, радиус 5",25-3-5,lambda:gap(d)[0],1e-10)
            case(d,"Частная проверка",("world",False),lambda:
                 (d["pairs"][0]["coordinate_scope"],info(d)["context"]["spatial_complete"]))
        else:
            case(d,"Неизвестный guide",(None,None),lambda:(info(d)["pose"],gap(d)))
    foot,socket = select("R01-001","section.1","foot"),select("R01-001","section.3","socket")
    d = run("G07.rotator",foot,socket,assembly=assembly(functions()))
    case(d,"R01 раздельные группы",("local:foot","local:socket","relative","unknown"),lambda:
         (info(d)["group"],info(d,1)["group"],d["pairs"][0]["coordinate_scope"],d["motion"]))
    case(d,"Ступени z20…25",(5,5),lambda:gap(d),0)
    a = replace(functions(),anchors=())
    d = run("G07.relativeOwners",tube_region,p01,assembly=assembly(a))
    case(d,"Два узла одного дерева",("relative","penetration"),lambda:
         (d["pairs"][0]["coordinate_scope"],raw(d)["modelStatus"]))
    d = run("G07.free",foot,tube_region,assembly=assembly(a))
    case(d,"Разные корни",(None,None),lambda:(d["pairs"][0]["coordinate_scope"],gap(d)))
    d = run("G07.relative",tube_region,select("open","neck"),assembly=assembly(a))
    case(d,"Один свободный корень",("relative",min(map(owner,("p","open","v"))),True),lambda:
         (d["pairs"][0]["coordinate_scope"],d["pairs"][0]["root"],gap(d) is not None))
    d = run("G07.noWorld",tube_region,plane,assembly=assembly(a))
    case(d,"Оболочка без общей базы",None,lambda:gap(d))
    d = run("G07.foot",select("plusKnown","open"),select("plusKnown","foot"),assembly=assembly(a))
    case(d,"F01 нет тела",None,lambda:gap(d))
    s = local("D01-002")
    adapter = scene((local_node(s,s.instances[0]),),s=s)
    d = run("G07.D01",select("D01-002","endA"),select("D01-002","middle"),assembly=assembly(adapter))
    case(d,"Нет интерполяции центра",("NoneType",None),lambda:(info(d,1)["primitive"],gap(d)))
    for i,(l,r,mid) in enumerate(((10,20,((10.,60.),)),(50,40,()),(None,20,None))):
        d = run("G07.ends"+str(i),select("plain","tube"),plane,assembly=assembly(plain(l,r)))
        ctx = info(d)["context"]["context"]
        case(d,"Независимые торцы",([("edge:l",1),("edge:r",1)],mid),lambda:(ctx["ends"],ctx["middle"]))
    for depth in (33,None):
        d = run("G07.insertion"+str(depth),tube_region,plane,assembly=assembly(chain(d=depth)))
        ctx = info(d)["context"]["context"]
        case(d,"Только глубина из текущего ребра",(("edge:tube",1),"preliminary",
             "unknown" if depth is None else "preliminary"),lambda:
             (ctx["edge"],*(w["status"] for w in ctx["windows"])))
        case(d,"Поза цилиндра учитывает h1",(0,0,45),lambda:info(d)["pose"]["t"],0)
    log.bad("G07","Нет выбора T01-002 и V01","real_pair",lambda:
            calculate(single(select("T01-002","tube"),select("V01-001","body"),real_pair())))
    for name in ("pump","shock","knee"):
        log.bad("G07","Только справка",name,lambda:calculate(single(select(name,"body"),plane,a)))
    turn = Pose(((0,-1,0),(1,0,0),(0,0,1)),(150,-30,45))
    def rotated(a):
        return replace(a,pose=turn.compose(a.pose))
    def reflected(a):
        x,y,z = a.pose.t
        m = a.shape if type(a.shape) is Mesh else triangulate(("mesh:flat",1),a.shape)
        return replace(a,pose=Pose(t=(-x,y,z)),shape=mirror(m))
    asymmetric = part("asym",merge(mesh,cube(2),(8,0,0)),(2,0,25))
    for op in (rotated,reflected):
        exact(run("G07."+op.__name__,op(asymmetric),op(plane)),14,14,"clear")

    plug = part("plug",Box((12,4,4)),(6,0,0))
    mate = part("mate",Box((10,2,2)),(7,0,0))
    third = part("third",Box((1,1,1)),(4,0,0))
    shell = replace(part("shell",Box((1,1,1)),(5,0,0)),role="shell")
    j = Joint(("edge:fit",1),((plug.key[0],"port","out"),(mate.key[0],"port","in")),
              (plug.key,mate.key),("fixed","fixed"))
    mask = Mask(("mask:seat",1),j,Box((6,2,2)),Pose(t=(5,0,0)),"E, разрешено x2…8, |y|,|z|≤1")
    other = (mate,third,shell)
    d = run("G08.local",plug,other,joint=j,mask=mask)
    case(d,"Сохранено сырьё и остаток",("penetration","penetration",["8","12"]),lambda:
         (raw(d)["modelStatus"],d["pairs"][0]["after"]["status"],
          d["pairs"][0]["after"]["remaining"][0][0]))
    case(d,"Свидетель остатка",(10,0,0),lambda:d["pairs"][0]["after"]["g"]["witness"]["a"],0)
    case(d,"Третья деталь и оболочка",[(plug.key,x.key) for x in other],
         lambda:d["material"]["after_conflicts"])
    split = replace(mask,pose=Pose(t=(7,0,0)),basis="E, разрешено x4…10, |y|,|z|≤1")
    d = run("G08.two",plug,mate,joint=j,mask=split)
    case(d,"Два независимых остатка той же пары",[["2","4"],["10","12"]],
         lambda:[cell[0] for cell in d["pairs"][0]["after"]["remaining"]])
    full = replace(mask,region=Box((10,2,2)),pose=Pose(t=(7,0,0)),basis="E, разрешено x2…12")
    d = run("G08.full",plug,other,joint=j,mask=full)
    case(d,"Исключён только локальный объём",["excluded","penetration","penetration"],
         lambda:[r["after"]["status"] for r in d["pairs"]])
    d = run("G08.unproven",plug,mate,joint=j,mask=replace(full,basis=None))
    case(d,"Нет основания",("penetration","unknown"),lambda:(raw(d)["modelStatus"],d["pairs"][0]["after"]["status"]))
    for bad in (replace(j,edge=("edge:fit",2)),replace(j,pair=(plug.key,third.key)),
                replace(j,states=("fixed","open")),replace(j,ports=j.ports[::-1])):
        log.bad("G08","Неприменимая маска",str(bad),lambda:calculate(
            Query(("check:test",1),(plug,),other,joint=j,mask=replace(mask,binding=bad))))

    envelope = replace(tube,role="envelope",shape=Cylinder(15,80),assertion="approximation")
    obstacle = part("probe",Cylinder(4,60),(0,0,10))
    d = run("G09.envelopes",envelope,replace(obstacle,role="envelope",assertion="approximation"))
    case(d,"Перекрытие огибающих",("penetration","possible_conflict",None),lambda:
         (raw(d)["modelStatus"],d["pairs"][0]["realStatus"],d["material"]["total_E"]["upper"]))
    d = run("G09.filled",envelope,obstacle)
    case(d,"Заполненный канал",("possible_conflict","unknown"),lambda:
         (d["pairs"][0]["realStatus"],d["material"]["realStatus"]))
    exact(run("G09.hollow",tube,obstacle),8,8,"clear")
    d = run("G09.known",(ear,missing),plane)
    case(d,"Сохранено доказанное пересечение",("partial",[(ear.key,plane.key)],0,"unknown"),lambda:
         (d["material"]["coverage"],d["material"]["penetrations"],
          d["material"]["total_E"]["upper"],d["material"]["realStatus"]))
    d = run("G09.omitted",(tube,missing),plane)
    case(d,"Неизвестный выступ",("clear",dict(lower=0,upper=10.0),"unknown"),lambda:
         (raw(d)["modelStatus"],d["material"]["total_E"],d["material"]["realStatus"]))
    d = run("G09.outer",replace(envelope,assertion="outer_bound",basis="E: r≤15, z0…80"),plane)
    case(d,"Внешняя оценка E",dict(lower=10.0,upper=None),lambda:d["material"]["total_E"])
    d = run("G09.subset",replace(ear,assertion="occupied_subset",basis="E: весь бокс занят",
                               coverage="partial"),plane)
    case(d,"Занятая часть E",dict(lower=0,upper=0),lambda:d["material"]["total_E"])
    log.bad("G09","Требуется исходная гарантия","outer",lambda:calculate(
            Query(("check:fake",1),(replace(envelope,assertion="outer_bound"),),(plane,))))


    button_obstacle = part("stop",Box((2,4,4)),(48,0,15))
    for press in (0,5):
        edge = 42-press
        body = part("L01",Box((20,30,30)),(-10,0,15))
        button = part("button",Box((edge,2,2)),(edge/2,0,15))
        access = part("finger",Box((14,8,8)),(edge+7,0,15),role="access")
        d = run("G10.button"+str(press),(body,button,access),button_obstacle,q_button=press)
        case(d,"Корпус и кнопка",("clear","clear",edge,"blocked","unknown"),lambda:
             (raw(d)["modelStatus"],raw(d,1)["modelStatus"],47-int(gap(d,1)[0]),
              d["functional"],d["motion"]))
        case(d,"Зазор от торца кнопки",(47-edge,47-edge),lambda:gap(d,1),0)
    channel = part("air",Box((6,6,20)),(0,0,12),role="channel")
    service = part("service",Box((4,4,4)),(30,0,12),role="service")
    valve = part("P01",Box((6,6,6)),(0,0,-1))
    d = run("G10.channel",(valve,channel,service),part("cap",Box((2,2,2)),(0,0,14)))
    case(d,"Клапан, воздух, обслуживание",("clear","blocked","unknown","unknown"),lambda:
         (raw(d)["modelStatus"],d["pairs"][1]["functional"],d["pairs"][2]["functional"],d["motion"]))
    for label,selection in (("empty",()),("partial",(plane,missing)),("incomplete",(plane,))):
        d = run("G10."+label,channel,selection)
        case(d,"Нет доказанного охвата","unknown",lambda:d["functional"])
    d = run("G10.complete",channel,plane,obstacle_inventory="complete",obstacle_basis="E, только плита")
    case(d,"Полный набор E","free",lambda:d["functional"])

    for n,phase,diagonal in ((64,180/64,0),(128,180/128,0),(256,180/256,0),
                            (128,180/128,1),(128,0,1)):
        marker = f"G11.n{n}.d{diagonal}."+("half" if phase else "vertex")
        bar = part("shaft",Cylinder(15,80),n=n,phase_deg=phase,diagonal=diagonal)
        d = run(marker,bar,plane)
        sag = 15*(1-cos(pi/n))
        target = 10+sag if phase else 10
        g = raw(d)["g"]
        case(d,"Сетка против x25",(target,target),lambda:g["bounds"],1e-12)
        case(d,"Стрела вписанного многоугольника",sag,lambda:g["error"]["meshA"],3e-11)
        case(d,"Гладкий зазор 10 в интервале",True,lambda:g["reference"][0]<=10<=g["reference"][1])
        case(d,"Бюджет ширины 0.017",n>=128,lambda:g["reference_width"]<=.017)
        if n==128 and phase and diagonal:
            m = run("G11.turn",rotated(bar),rotated(plane))
            case(m,"Общее вращение и перенос",(target,target),lambda:gap(m),1e-12)
            m = run("G11.budget",bar,plane,budget=1)
            case(m,"Исчерпан бюджет",("unknown",True,True),lambda:
                 (raw(m)["modelStatus"],"budget" in m["pairs"][0]["reasons"],
                  gap(m)[0]<=target<=gap(m)[1]))
    moving = part("solid",mesh)
    other_box = part("second",Box((4,4,4)))
    for i,coords in enumerate(((4,0,0),(4,4,0),(4,4,4))):
        exact(run("G11.touch"+str(i),moving,moved(other_box,*coords)),0,0,"contact")
    d = run("G11.near",moving,moved(other_box,4+2**-40,0,0))
    exact(d,2**-40,2**-40,"unknown")
    tilt = Pose.rotation((0,0,1),1e-8,(4+1e-8,0,0))
    d = run("G11.tilt",moving,replace(other_box,pose=tilt))
    # Минимальная x вершины с y в пределах противоположной грани.
    near = tilt.t[0]-2-2*(cos(radians(1e-8))+sin(radians(1e-8)))
    case(d,"Почти параллельные грани",(near,near),lambda:gap(d),1e-15)
    case(d,"Нет доказанного касания",("unknown",True),lambda:(raw(d)["modelStatus"],gap(d)[0]>0))
    d = run("G11.ambiguous",moving,other_box)
    case(d,"Совпадение одних границ",("unknown",True),lambda:
         (raw(d)["modelStatus"],"unresolved topology" in d["pairs"][0]["reasons"]))
    for name,s in (("linear",Frustum(15,12,30)),("profile",Profile(((0,15),(10,12),(30,14))))):
        d = run("G11."+name,part(name,s,n=16),plane)
        case(d,"Только представленная сетка",((10.,10.),None,None),lambda:
             (gap(d),raw(d)["g"]["reference"],raw(d)["g"]["error"]["meshA"]))
    d = run("G11.apex",part("apex",Frustum(15,0,30)),plane)
    case(d,"Вершина на оси","unknown",lambda:raw(d)["modelStatus"])

    def change(label,base,update):
        text = dumps(base)
        new = dumps(update)
        before,after = map(codec.parse,(text,new))
        docs["G12."+label+".old"] = before
        docs["G12."+label+".new"] = after
        stale.append(dict(input=label,old=before["digest"],new=after["digest"],
                          reason="changed "+label,validity=validity(text,update)))
        log.case("G12","Старая ревизия остаётся только в истории",label,
                 ("current","stale",True,True),lambda:
                 (validity(text,base),stale[-1]["validity"],before["digest"]!=after["digest"],
                  dumps(loads(text))==text))
        def attached():
            for pair in after["pairs"]:
                for metric in ("g","b"):
                    w = pair["raw"][metric]["witness"]
                    if w:
                        for k,r in zip(("featureA","featureB"),pair["regions"]):
                            if w[k]["geometry"]!=r["geometry"] or w[k]["key"]!=r["key"]:
                                return False
                            if w[k]["face"] is not None and not 0<=w[k]["face"]<r["faces"]:
                                return False
            return True
        log.case("G12","Текущие признаки",label,True,attached)
    q = Query(("check:revision",1),(moving,),(plane,))
    changed_mesh = replace(mesh,vertices=((-2,-2,-2.25),)+mesh.vertices[1:])
    for label,update in (("vertex",replace(moving,shape=changed_mesh)),
            ("winding",replace(moving,shape=replace(mesh,faces=(f[0][::-1],)+f[1:]))),
            ("mesh_ref",replace(moving,shape=replace(mesh,ref=("mesh:cube",2)))),
            ("pose",moved(moving,1,0,0)),("state",replace(moving,state="pressed")),
            ("revision",replace(moving,key=(("inst:solid",2),"region","solid"))),
            ("source",replace(moving,source="E new")),("group",replace(moving,group="local:other"))):
        change(label,q,replace(q,first=(update,)))
    for k,v in (("epsilon",.01),("budget",10),("q_clearance",3)):
        change(k,q,replace(q,**{k:v}))
    qb = loads(snapshot.encode(docs["G10.button0"]))
    change("q_button",qb,replace(qb,q_button=5))
    change("obstacle",qb,replace(qb,second=(third,)))
    base = replace(q,first=(replace(rod,n=16),))
    for k,v in (("diagonal",1),("phase_deg",5),("n",20)):
        change(k,base,replace(base,first=(replace(base.first[0],**{k:v}),)))
    masked = replace(q,first=(plug,),second=other,mask=mask,joint=j)
    change("mask",masked,replace(masked,mask=full))
    change("neighbor",q,replace(q,second=(shell,)))
    project = snapshot.start(chain())
    edited = snapshot.edit(project,replace(chain(),order=chain().order[::-1]))
    log.case("G12","Новая current ревизия","order",2,lambda:edited.current.ref[1])
    source = single(tube_region,plane,chain())
    change("assembly",source,replace(source,assembly=graph(edited)))
    for name,query in (("ref",replace(source,assembly=replace(source.assembly,ref=("asm:bench",4)))),
                        ("digest",replace(source,assembly=replace(source.assembly,digest="0"*64))),
                        ("group",replace(source,first=(replace(tube_region,group="local:foot"),))),
                        ("region",replace(source,first=(select("open","B.1"),))),
                        ("budget",replace(q,budget=-1)),("bool",replace(q,epsilon=True)),
                        ("untyped",replace(q,first=[moving]))):
        log.bad("G12","Отклонён вход",name,lambda:calculate(query))
    for name,wrong in (("coord",((0,0),)),("infinite",((0,0,float("inf")),))):
        log.bad("G12","Размер или координата",name,lambda:replace(mesh,vertices=wrong))
    for face in ((0,1,9),(0,True,2),(0,1)):
        log.bad("G12","Индекс",face,lambda:replace(mesh,faces=(face,)))
    log.bad("G12","det −1","Q04",lambda:Pose(((-1,0,0),(0,1,0),(0,0,1))))
    sample = dumps(q)
    for name,path,value in (("version",("version",),"old"),("algorithm",("algorithm",),"other"),
        ("null",("inputs","budget"),None),("extra",("formula",),"1/0"),
        ("hash",("digest",),"0"*64),("status",("pairs",0,"raw","modelStatus"),"penetration"),
        ("interval",("pairs",0,"raw","g","bounds"),[-1,0]),
        ("face",("pairs",0,"raw","b","witness","featureA","face"),89),
        ("revision",("inputs","first",0,"key",0,1),0)):
        doc = codec.parse(sample)
        target = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        negative.append(dict(name=name,payload=snapshot.encode(doc)))
    for name,text in (("duplicate",'{"a":1,"a":2}'),("NaN","NaN"),("overflow","1e999"),("inf","Infinity")):
        negative.append(dict(name=name,payload=text))
    for bad in negative:
        log.bad("G12","JSON",bad["name"],lambda:loads(bad["payload"]))
    for name,d in docs.items():
        text = snapshot.encode(d)
        log.case("G12","Два независимых чтения",name,True,lambda:
                 dumps(loads(text))==dumps(loads(text))==text)
    for row in log.rows:
        row.update(schema=VERSION,algorithm=ENGINE)
    if any(r["status"]!="PASS" for r in log.rows):
        log.finish()
    print(VERSION,ENGINE,"PASS",len(log.rows),"FAIL 0 SKIP 0")
    return dict(rows=log.rows,documents=docs,stale=stale,negative=negative)


def control_output():
    """Полный результат одного процесса для побайтового сравнения."""
    from .test_fix import control_output as regression
    from .test_h01 import h01, full
    previous = regression()
    previous["H01"] = h01()
    previous["H01_graphs"] = {}
    for angle in (42,80):
        project = snapshot.start(full(angle))
        revised = snapshot.edit(project,replace(project.current.inputs,
                                order=project.current.inputs.order[::-1]))
        text = snapshot.dumps(revised)
        if snapshot.dumps(snapshot.loads(snapshot.dumps(snapshot.loads(text))))!=text:
            raise ValueError("Повторное чтение H01")
        previous["H01_graphs"][str(angle)] = codec.parse(text)
    previous["static"] = suite()
    return previous


if __name__=="__main__":
    suite()

