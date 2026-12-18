"""Независимые подслучаи J01–J05. Запуск python3 -B -m tests.v2_09_b.test_b4_fix."""
from dataclasses import replace, asdict
from fractions import Fraction as Q
from math import cos, pi, dist
from pathlib import Path

from scripts.v2_09_b import codec, snapshot
from scripts.v2_09_b.clearance4 import (VERSION, ENGINE, Query, Joint, Mask, graph, calculate,
                                       dumps, loads, validity)
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.shapes import Tube, Cylinder, Box, Profile, Frustum
from scripts.v2_09_b.mesh4 import mirror
from .test_gate import Log
from .test_b4 import (part, cube, merge, select, functions, eccentric, control_output as previous)

OLD = Path("/home/dev/nakladka-catalogs/implementation_v2_09_b4")
TURN = Pose(((0,-1,0),(1,0,0),(0,0,1)),(9,2,-7))


def moved(a,g):
    return replace(a,pose=g.compose(a.pose))


def proof_valid(a,b,proof):
    """Независимая проверка по точным барицентрическим координатам на кубах."""
    def delta(p,q):
        return tuple(x-y for x,y in zip(p,q))
    def dot(u,v):
        return sum(x*y for x,y in zip(u,v))
    faces = {}
    point = tuple(map(Q,proof["exact"]))
    if tuple(map(float,point))!=proof["point"]:
        return False
    for side,item in zip("AB",(a,b)):
        f = proof["feature"+side]
        if (f["key"]!=item.key or f["mesh"]!=item.shape.ref or
                f["geometry"]!=snapshot.digest(asdict(item.shape))):
            return False
        faces[side] = [item.pose.apply(item.shape.vertices[i]) for i in item.shape.faces[f["face"]]]
    side = proof["edge_owner"]
    edge = faces[side]
    i = proof["edge"]
    start,end = edge[i],edge[(i+1)%3]
    vector = delta(end,start)
    t = dot(delta(point,start),vector)/dot(vector,vector)
    if not (0<t<1 and all(p+t*v==x for p,v,x in zip(start,vector,point))):
        return False
    x,y,z = faces["B" if side=="A" else "A"]
    u,v,w = delta(y,x),delta(z,x),delta(point,x)
    uu,uv,vv = dot(u,u),dot(u,v),dot(v,v)
    det = uu*vv-uv*uv
    l = (dot(w,u)*vv-dot(w,v)*uv)/det
    r = (dot(w,v)*uu-dot(w,u)*uv)/det
    normal = tuple(u[i-2]*v[i-1]-v[i-2]*u[i-1] for i in range(3))
    return (l>0 and r>0 and l+r<1 and dot(normal,w)==0 and dot(normal,vector)!=0)


class Checks:
    def __init__(self):
        self.log = Log()
        self.docs = {}
        self.rejections = {}

    def run(self,name,a,b,**kw):
        def items(x):
            return x if type(x) is tuple else (x,)
        query = Query(("check:"+name,1),items(a),items(b),**kw)
        assert name not in self.docs
        doc = calculate(query)
        self.docs[name] = doc
        self.name = name
        return doc["pairs"][0]

    def case(self,title,expected,actual,tolerance=None):
        self.log.case(self.name[:3],title,self.name,expected,lambda:actual,tolerance)

    def bad(self,name,payload,action):
        self.rejections[name] = payload
        self.log.bad(name[:3],"Ожидаемый отказ",name,action)


def frames(c):
    wall = part("wall",Tube(33,100,30,"synthetic"),role="shell")
    bar = part("rod",Cylinder(10,80),(18,0,10))
    transforms = (Pose(),TURN,Pose(((0,0,1),(1,0,0),(0,1,0)),(-7,1,8)),
                  Pose(((-1,0,0),(0,1,0),(0,0,-1)),(20,40,-30)))
    for k,g in enumerate(transforms):
        for x,status,place in ((0,"clear","inside_lumen"),(18,"clear","inside_lumen"),
                               (20,"contact","inside_lumen")):
            rod = replace(bar,pose=Pose(t=(x,0,10)))
            for rev in (0,1):
                a,b = (rod,wall) if rev else (wall,rod)
                p = c.run(f"J01.r{k}.x{x}.{rev}",moved(a,g),moved(b,g))
                r = p["raw"]
                c.case("Общая база",("analytic",status,status,place),
                       (p["method"],r["modelStatus"],p["source"]["status"],r["placement"]))
                c.case("Радиальные расстояния",[[20-x]*2]*2,[r[key]["bounds"] for key in ("g","b")],0)
                for key in ("g","b"):
                    w = r[key]["witness"]
                    s,t = (w["b"],w["a"]) if rev else (w["a"],w["b"])
                    # Инверсия точной перестановки независима от Pose.inverse.
                    def local(point):
                        return tuple(sum((v-u)*h for v,u,h in zip(point,g.t,row))
                                     for row in zip(*g.R))
                    l,h = local(s),local(t)
                    c.case("Принадлежность "+key,True,
                           w["scope"]=="world" and w["featureA"]["key"]==a.key and
                           w["featureB"]["key"]==b.key and dist(s,t)==20-x and
                           l[:2]==(30,0) and h[:2]==(10+x,0) and 10<=l[2]==h[2]<=90)
        box = part("box",Box((6,8,10)),(0,0,20))
        far = part("far",Box((2,2,2)),(10,0,20))
        for a,b,target in ((wall,box,25),(box,wall,25),(box,far,6),(far,box,6)):
            p = c.run(f"J01.box{k}.{a.key[2]}.{b.key[2]}",moved(a,g),moved(b,g))
            c.case("Бокс в полости или пара боксов","analytic",p["method"])
            c.case("Ближайшие границы",(target,target),p["raw"]["g"]["bounds"],0)
    for angle in (42,80):
        g = Pose.rotation((0,0,1),angle,(37,-12,28))
        p = c.run("J01.float"+str(angle),moved(wall,g),moved(bar,g))
        s = p["source"]
        c.case("Сохранённые двоичные позы",("mesh","unknown",None,True),
               (p["method"],s["status"],p["raw"]["g"]["error"]["transform"],
                s["g"][0]<2<s["g"][1]))
    p = c.run("J01.relativeRotation",wall,replace(bar,pose=Pose.rotation((0,1,0),3,(0,0,10))))
    c.case("Относительный наклон",("mesh","different local axes",32),
           (p["method"],p["selection"],p["regions"][0]["generation"]["n"]))
    almost = replace(bar,pose=Pose.rotation((0,0,1),1e-12,(18,0,10)))
    p = c.run("J01.almost",wall,almost)
    c.case("Близкие матрицы различаются",("mesh","unknown"),(p["method"],p["source"]["status"]))
    p = c.run("J01.epsilon",replace(wall,n=32),replace(bar,n=32),epsilon=1.9)
    c.case("Интервал пересекает ε","unknown",p["source"]["status"])
    a,b = [moved(part(k,Box((4,4,4)),t),TURN) for k,t in (("x",(0,0,0)),("y",(1,1,1)))]
    joint = Joint(("edge:j",1),((a.key[0],"port","out"),(b.key[0],"port","in")),
                  (a.key,b.key),(a.state,b.state))
    mask = Mask(("mask:j",1),joint,Box((10,10,10)),TURN,"E")
    p = c.run("J01.mask",a,b,joint=joint,mask=mask)
    c.case("Не расширять маску",("penetration","unknown"),(p["raw"]["modelStatus"],p["after"]["status"]))
    for n,phase,diagonal in ((32,0,0),(32,180/32,1),(64,180/64,0),(64,0,1)):
        for k,g in enumerate(transforms[:2]):
            a,b = [replace(moved(z,g),n=n,phase_deg=phase,diagonal=diagonal) for z in (wall,bar)]
            p = c.run(f"J01.mesh{n}.{diagonal}.{k}",a,b)
            r = p["raw"]
            w = r["g"]["witness"]
            # Одинаковые правильные многоугольники. При фазе 0 нормаль ближайшей
            # грани составляет π/n с осью смещения, при полуфазе совпадает с ней.
            target = 20*cos(pi/n)-18*(1 if phase else cos(pi/n))
            c.case("Зазор сетки",((target,target),target),
                   (r["g"]["bounds"],dist(w["a"],w["b"])),1e-12)
            c.case("Раздельные статусы",("mesh","insufficient","unknown",True),
                   (p["method"],r["modelStatus"],p["source"]["status"],
                    p["source"]["g"][0]<2<p["source"]["g"][1]))
            c.case("Сетка и признаки",True,all(
                d["generation"]==dict(n=n,phase_deg=phase,diagonal=diagonal)
                and d["geometry"]==w[key]["geometry"] and 0<=w[key]["face"]<d["faces"]
                for d,key in zip(p["regions"],("featureA","featureB"))))
    a = replace(functions(),anchors=())
    p = c.run("J01.relative",select("open","tube"),select("open","neck"),
              assembly=graph(snapshot.start(a)))
    w = p["raw"]["g"]["witness"]
    c.case("Относительный свидетель",("relative",("inst:open",1)),(w["scope"],w["root"]))
    p = c.run("J01.roots",select("open","tube"),select("R01-001","section.1","foot"),
              assembly=graph(snapshot.start(a)))
    c.case("Разные деревья",(None,None,"unknown"),(p["coordinate_scope"],p["source"]["g"],p["source"]["status"]))
    for sign in (-1,1):
        m = merge(cube(4),cube(2),(8,0,0))
        p = c.run("J01.mirror"+str(sign),part("a",mirror(m) if sign<0 else m),
                  part("b",Box((2,2,2)),(15*sign,0,0)))
        c.case("Отражение и порядок обхода",("mesh","clear",True),
               (p["method"],p["source"]["status"],p["raw"]["g"]["bounds"]==(5,5)))
    c.bad("J01.det","diag(-1,1,1)",lambda:Pose(((-1,0,0),(0,1,0),(0,0,1))))


def budget(c):
    a = part("a",cube(4,"a"))
    b = part("b",cube(4,"b"),(1,1,1))
    for rev,(s,t) in enumerate(((a,b),(b,a))):
        for limit in (1,2,7,23,24,1000000):
            p = c.run(f"J02.cross.{rev}.{limit}",s,t,budget=limit)
            r = p["raw"]
            c.case("Строгий факт при ограничении",("penetration","penetration",(0,0),(0,0)),
                   (r["modelStatus"],p["after"]["status"],r["g"]["bounds"],r["b"]["bounds"]))
            c.case("Проверка точного свидетельства",True,proof_valid(s,t,p["crossing"]))
            c.case("Остаток поиска",(min(24,limit),limit>=24,None if limit>=24 else "budget"),
                   (p["visits"],p["search_complete"],p["stop"]))
    for label,shape,t,status,g,boundary in (
            ("contact",b.shape,(4,0,0),"contact",0,0),
            ("same",b.shape,(0,0,0),"unknown",0,0),
            ("inside",cube(2,"inner"),(0,0,0),"penetration",0,1),
            ("apart",b.shape,(7,0,0),"clear",3,3)):
        for limit in (1,1000000):
            p = c.run(f"J02.{label}.{limit}",a,part("b",shape,t),budget=limit)
            r = p["raw"]
            c.case("Нет строгого пересечения граней",("unknown" if limit==1 else status,False),
                   (r["modelStatus"],"crossing" in p))
            for metric,expected in (("g",g),("b",boundary)):
                lo,hi = r[metric]["bounds"]
                c.case(metric+" содержит эталон "+str(expected),True,
                       lo<=expected<=hi and (limit==1 or lo==hi))
    missing = replace(part("missing",None),assertion="unknown",coverage="unknown")
    items = a,replace(a,key=(("inst:air",1),"region","air"),role="channel"),replace(
        a,key=(("inst:env",1),"region","outer"),role="envelope",assertion="approximation"),missing
    c.run("J02.many",items,b,budget=1)
    doc = c.docs[c.name]
    body,air,env,absent = doc["pairs"]
    c.case("Охват и доступ",("partial","blocked","blocked","unknown","possible_conflict",None),
           (doc["material"]["coverage"],doc["functional"],air["functional"],body["realStatus"],
            env["realStatus"],absent["raw"]["g"]["bounds"]))
    c.case("Сводка и исключения",True,all(body["pair"] in doc["material"][key]
           for key in ("penetrations","after_conflicts")) and all(
           p["crossing"] and not p["search_complete"] for p in (body,air,env)))


def surfaces(c):
    m,n = cube(4,"a"),cube(4,"b")
    opened = replace(m,faces=m.faces[1:])
    a,b = part("a",opened),part("b",n,(7,0,0))
    second = replace(b,shape=replace(n,faces=n.faces[1:]))
    for k,(u,v) in enumerate(((a,b),(a,second))):
        for i,g in enumerate((Pose(),TURN)):
            for rev in (0,1):
                s,t = (v,u) if rev else (u,v)
                p = c.run(f"J03.open.{k}.{i}.{rev}",moved(s,g),moved(t,g))
                r = p["raw"]
                surf = r["b_surface"]
                w = surf["witness"]
                axes = [5,2] if rev else [2,5]
                expected = ("open","open" if k else "valid")
                c.case("Вид поверхностей",expected[::-1] if rev else expected,p["topology"])
                c.case("Объём неизвестен",(None,None,"unknown","unknown","partial"),
                       (r["g"]["bounds"],r["b"]["bounds"],r["modelStatus"],p["realStatus"],p["coverage"]))
                c.case("Известные грани",(3,3),surf["bounds"],0)
                c.case("Две точки на исходных гранях",axes,
                       [w[key][i]-(2 if i else 0) for key in ("a","b")],0)
                c.case("Индексы и система",True,all(
                    w[key]["mesh"]==item.shape.ref and w[key]["key"]==item.key and
                    0<=w[key]["face"]<len(item.shape.faces) for key,item in
                    (("featureA",s),("featureB",t))) and w["scope"]=="world" and surf["search_complete"])
    p = c.run("J03.budget",a,b,budget=1)
    surf = p["raw"]["b_surface"]
    c.case("Лимит поверхностного поиска",(False,"budget",True),
           (surf["search_complete"],p["stop"],surf["bounds"][0]<=3<=surf["bounds"][1]))
    p = c.run("J03.diagonal",a,part("b",n,(7,7,0)),budget=1)
    lo,hi = p["raw"]["b_surface"]["bounds"]
    c.case("Диагональ 3√2",True,Q(lo)**2<=18<=Q(hi)**2)
    p = c.run("J03.access",replace(a,role="access"),b,obstacle_inventory="complete",obstacle_basis="E")
    c.case("Поверхность не доказывает доступ","unknown",p["functional"])
    p = c.run("J03.one",part("a",replace(m,faces=(m.faces[2],))),b)
    c.case("Одна грань исходной нумерации",(3,3),p["raw"]["b_surface"]["bounds"],0)
    c.case("Индекс единственной грани",0,p["raw"]["b_surface"]["witness"]["featureA"]["face"])
    for i,offset in enumerate(((1,1,1),(4,0,0))):
        p = c.run("J03.meet"+str(i),replace(a,role="channel"),part("b",second.shape,offset))
        c.case("Пересечение известных граней",((0,0),"unknown",None,None),
               (p["raw"]["b_surface"]["bounds"],p["functional"],p["raw"]["g"]["bounds"],p.get("crossing")))
    for name,bad in (
        ("winding",replace(opened,faces=(opened.faces[0][::-1],)+opened.faces[1:])),
        ("degenerate",replace(opened,faces=opened.faces+((0,0,1),))),
        ("self_intersection",merge(opened,n,(1,1,1)))):
        p = c.run("J03."+name,part("a",bad),b)
        c.case("Непригодные грани",(name,"invalid",None),
               (p["topology"][0],p["validity"],p["raw"]["b_surface"]))
    for name,faces in (("empty",()),("index",((0,1,8),))):
        c.bad("J03."+name,dict(base=asdict(m),faces=faces),lambda:replace(m,faces=faces))


def domain(c):
    unit = Box((1,1,1))
    a,b = part("a",unit),part("b",unit,(5,0,0))
    q = Query(("check:domain",1),(a,),(b,))
    huge = 1e308
    for label,request in (
        ("overflow",replace(q,first=(part("a",unit,(-huge,0,0)),),second=(part("b",unit,(huge,0,0)),))),
        ("translation",replace(q,first=(part("a",unit,(1000001,0,0)),))),
        ("box",replace(q,first=(part("a",Box((huge,1,1))),))),
        ("radius",replace(q,first=(part("a",Cylinder(1000001,1)),))),
        ("profile",replace(q,first=(part("a",Profile(((0,2),(huge,1)))),))),
        ("cone",replace(q,first=(part("a",Frustum(1,2,huge)),))),
        ("tiny",replace(q,first=(part("a",Box((1e-300,1,1))),))),
        ("threshold",replace(q,q_clearance=huge)),
        ("bool",replace(q,q_clearance=True))):
        c.bad("J04."+label,asdict(request),lambda:calculate(request))
    for value in (float("inf"),float("-inf"),float("nan"),True):
        c.bad("J04.pose"+str(value),str(value),lambda:Pose(t=(value,0,0)))
        c.bad("J04.dimension"+str(value),str(value),lambda:Box((value,1,1)))
        c.bad("J04.q"+str(value),str(value),lambda:calculate(replace(q,epsilon=value)))
    m = cube(4)
    for value in (huge,1000001,True,float("nan"),float("inf")):
        c.bad("J04.vertex"+str(value),dict(base=asdict(m),x0=str(value)),
              lambda:replace(m,vertices=((value,0,0),)+m.vertices[1:]))
    for shift in (999995,999996):
        scene = eccentric()
        anchor = replace(scene.anchors[0],pose=Pose(t=(shift,0,0)))
        project = graph(snapshot.start(replace(scene,anchors=(anchor,))))
        bridge = select("offset","bridge")
        if shift==999995:
            p = c.run("J04.selectEdge",bridge,a,assembly=project)
            c.case("Конечная поза на границе",1e6,p["regions"][0]["pose"]["t"][0],0)
        else:
            request = replace(q,first=(bridge,),assembly=project)
            c.bad("J04.selectOutside",asdict(request),lambda:calculate(request))
    big = Box((10**6,1,1))
    p = c.run("J04.edges",part("a",big,(-1e6,0,0)),part("b",big,(1e6,0,0)),
              epsilon=0,q_clearance=1e6)
    c.case("Размер, поза и порог на границе",("clear",True),
           (p["source"]["status"],p["raw"]["g"]["bounds"]==(1e6,1e6)))
    p = c.run("J04.small",part("a",Box((1e-12,)*3)),part("b",Box((1e-12,)*3),(3e-12,0,0)))
    c.case("Малый положительный зазор",("unknown",True),
           (p["source"]["status"],p["raw"]["g"]["bounds"][0]>0))
    p = c.run("J04.mixed",part("a",big),part("b",Box((1e-12,)*3),(500001,0,0)))
    lo,hi = p["raw"]["g"]["bounds"]
    c.case("Разные масштабы",True,Q(lo)<=1-Q(1e-12)/2<=Q(hi))
    p = c.run("J04.meshEdge",part("a",cube(2e6)),part("b",unit))
    c.case("Координаты вершин ±10⁶",("penetration",True),
           (p["raw"]["modelStatus"],p["raw"]["b"]["bounds"]==(999999.5,999999.5)))


def persistence(c):
    c.bad("J05.version1","B.4 minimal.json",lambda:loads((OLD/"minimal.json").read_text()))
    for name,key,path,value in (
        ("source","J01.mesh32.0.0",("source","status"),"clear"),
        ("status","J02.cross.0.1",("raw","modelStatus"),"unknown"),
        ("cross","J02.cross.0.1",("crossing","featureA","face"),1),
        ("point","J02.cross.0.1",("crossing","exact",0),"17"),
        ("budget","J02.cross.0.1",("search_complete",),True),
        ("scope","J01.relative",("raw","g","witness","scope"),"world"),
        ("surface","J03.open.0.0.0",("raw","b_surface","bounds"),[0,0]),
        ("ref","J03.open.0.0.0",("raw","b_surface","witness","featureB","mesh",1),9),
        ("phase","J01.mesh32.0.0",("regions",0,"generation","phase_deg"),7),
        ("input","J01.mesh32.0.0",("inputs","first",0,"diagonal"),1),
        ("domain","J04.edges",("domain","max_mm"),1e20),
        ("algorithm","J04.edges",("algorithm",),"static/1"),
        ("hash","J04.edges",("digest",),"0"*64)):
        doc = codec.parse(snapshot.encode(c.docs[key]))
        target = doc if path[0] in ("inputs","algorithm","domain","digest") else doc["pairs"][0]
        for field in path[:-1]:
            target = target[field]
        target[path[-1]] = value
        c.bad("J05."+name,doc,lambda:loads(snapshot.encode(doc)))
    text = snapshot.encode(c.docs["J02.cross.0.1"])
    q = loads(text)
    for name,query in (("revision",replace(q,ref=(q.ref[0],2))),
                       ("search",replace(q,budget=24)),
                       ("pose",replace(q,first=(moved(q.first[0],TURN),)))):
        c.name = "J05."+name
        c.docs[c.name] = calculate(query)
        c.case("Новая редакция относительно J02.cross.0.1",("stale","current",True),
               (validity(text,query),validity(text,q),c.docs[c.name]["digest"]!=c.docs["J02.cross.0.1"]["digest"]))
    for name,d in c.docs.items():
        text = snapshot.encode(d)
        c.log.case("J05","Два чтения с пересчётом",name,True,
                   lambda:dumps(loads(text))==dumps(loads(text))==text)


def suite():
    c = Checks()
    for block in (frames,budget,surfaces,domain,persistence):
        block(c)
    for row in c.log.rows:
        row.update(schema=VERSION,algorithm=ENGINE,source="task_b4_fix.md / "+row["group"])
    if any(row["status"]!="PASS" for row in c.log.rows):
        c.log.finish()
    print(VERSION,ENGINE,"PASS",len(c.log.rows),"FAIL 0 SKIP 0")
    return dict(rows=c.log.rows,documents=c.docs,negative=c.rejections)


def control_output():
    return dict(previous=previous(),fix=suite())


if __name__=="__main__":
    suite()

