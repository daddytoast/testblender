"""Явные стенды E. Чтение файлов только при вызове."""
from dataclasses import replace
from pathlib import Path
from .fixtures import fixture, source
from scripts.v2_09_b.records import Snapshot
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.assembly import (Assembly, Node, Anchor, Mark, SideMount, Button, local_node)
from scripts.v2_09_b.connections import (Port, Frame, Settings, Link, Thread, frame, X, BODY)
from scripts.v2_09_b.zones import Cut

E = ("src:bench",1)
CAT = ("src:search",1)
ZERO = Settings("face",0,0,0,0,0,0)
HEAD = Settings("included",None,0,0,0,0,0)


def owner(name):
    return "inst:"+name,1


def key(k,p):
    return k,"port",p


def z(mm):
    return Pose(t=(0,0,mm))


def local(*names, catalog=False):
    s = fixture()
    items = tuple(i for i in s.instances if i.state in names)
    templates = tuple(t for t in s.templates if t.ref in {i.template for i in items})
    fields = tuple(f for f in s.fields if any(f.ref in i.fields for i in items)
                   or (catalog and f.ref[0].startswith("field:catalog.")))
    sources = tuple(x for x in s.sources if x.ref in {f.source for f in fields}
                    |{t.source for t in templates} or (catalog and x.ref==CAT))
    return Snapshot(sources+(source("bench",Path(__file__).resolve(),"E B.3/1"),),
                    fields,templates,items,())


def port(name,kind,pose=Pose(),nominal=None,**kw):
    return Port(name,kind,E,face=frame(pose,E),series="E",allowed=True,
                nominal=nominal,nominal_source=E if nominal else None,**kw)


def rig(name,*ports,article=None,regions=(),**kw):
    return Node(owner(name),"rig",(BODY,),ports,regions,E,article,CAT if article else None,**kw)


def link(name,a,b,settings=ZERO,pins=None,mode="proposed",locks=()):
    return Link(("edge:"+name,1),owner(a),owner(b),E,settings,mode,
                (key(owner(a),pins[0]),key(owner(b),pins[1])) if pins else (None,None),locks)


def scene(nodes,links=(),s=None,**kw):
    return Assembly(s or local(),nodes,links,tuple(n.owner for n in nodes),**kw)


def tube(s,item,initial=None):
    n = local_node(s,item)
    _,values = s.parameters(item)
    return replace(n,ports=tuple(replace(p,series="E",allowed=True,
        mount=frame(X,E) if p.kind=="receiver" else Frame(),
        nominal=values["D0"].value if p.kind=="tube" else None,
        nominal_source=E if p.kind=="tube" else None) for p in n.ports),initial=initial)


def chain(name="open",d=33,fixed=False,reverse=False,initial=Pose(),extras=()):
    s = local(name,*extras)
    t = next(i for i in s.instances if i.state==name)
    # Старое L_insert остаётся в архиве полей, не участвует в сборке.
    t = replace(t,fields=tuple(r for r in t.fields if not r[0].endswith(".L_insert")),
                cuts=(Cut("access","B",(60,65)),) if name=="open" else ())
    s = replace(s,instances=(t,)+tuple(i for i in s.instances if i.ref!=t.ref))
    nominal = 22 if name=="short" else 30
    p = rig("p",replace(port("out","pyramid"),mount=frame(Pose(),E)))
    v = rig("v",port("in","sleeve",X,nominal,observed=30.5 if nominal==30 else None))
    nodes = (p,tube(s,t,initial),v)+tuple(local_node(s,i) for i in s.instances[1:])
    anchors = (Anchor(p.owner,Pose(),True,E),)
    if fixed or reverse:
        anchors = ((anchors if fixed else ())+(Anchor(v.owner,z(112),True,E),))
    settings = replace(ZERO,d_receiver=d,tube_model="plane")
    links = (link("head","p",name,HEAD),link("tube",name,"v",settings))
    if reverse:
        links = tuple(replace(e,a=e.b,b=e.a) for e in reversed(links))
        nodes = nodes[::-1]
    return scene(nodes,links,s,anchors=anchors,side="right")


def resize(a,length):
    from scripts.v2_09_b.snapshot import resize_tube
    return resize_tube(a,a.local.instances[0].ref,length)


def cylinder(feature=None):
    s = local()
    x = Node(owner("c"),"cylinder",(BODY,),(
        port("b","tube",z(40),20),port("a","tube",Pose(X.R,(0,0,-40)),20)),
        (Mark(feature,"access",BODY,Pose(t=(11,0,15))),) if feature else (),E,
        radius=10,length=80)
    return scene((rig("l",port("in","sleeve",Pose(),20)),x,
                  rig("r",port("in","sleeve",X,20))),
                 (link("l","l","c"),link("r","c","r")),s,anchors=(Anchor(owner("l"),Pose(),True,E),))


def cycle(shift=1,angle=0):
    nodes = tuple(rig(n,port("a","receiver",X),port("b","pyramid")) for n in "abc")
    return scene(nodes,(link("ab","a","b"),link("bc","b","c"),
                        link("ca","c","a",replace(ZERO,u=shift,phi_deg=angle))))


def service(article="4R152",state="attached"):
    s = local(catalog=True)
    electric = article=="4R152"
    node = Node(owner("pump"),"service",("local:base","local:unit"),(),(),E,article,CAT,
                state if electric else None,90 if electric else None)
    return scene((node,),s=s)


def functions(guide=(1,0,0)):
    a = chain(extras=("P01-001","L01-001","R01-001","plusKnown","shock","pump","knee"))
    host = owner("p")
    f = Frame((3,4,50),(0,0.6,0.8),guide,(E,E,E if guide else None))
    return replace(a,mounts=(SideMount(owner("P01-001"),host,BODY,f,Pose(),E),),
                   buttons=(Button((owner("L01-001"),"region","button"),-1,37,E),))
