"""Independent interval fixtures for D.8.2."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d82"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d82"] = ModuleType("pure_d82")
stub.__path__ = [str(package)]
checks = []


def expect(label, expected, actual):
    checks.append(dict(check=label, expected=deepcopy(expected), actual=deepcopy(actual),
                       passed=expected == actual))
    assert checks[-1]["passed"], checks[-1]


import math
P=import_module("pure_d82.projection")
G=import_module("pure_d82.geometry")
B=import_module("pure_d82.bands")
target=((0,0,0),(0,0,1))
I=((1,0,0),(0,1,0),(0,0,1))
root=math.sqrt(3)
tilt=((root/2,0,.5),(0,1,0),(-.5,0,root/2))
def close(label,expected,actual):
    expect(label,[round(x,9) for x in expected],[round(x,9) for x in actual])


def cut(sources):
    return P.clip(0,80,sources)


cyl=[["CYL",40,40]]
same=cut({"n":P.extent(target,((0,0,80),I),cyl)})
expect("touch",True,same["hits"][0]["touch"])
expect("no shortening",[[0,80]],same["outside"])
for x in (0,10000):
    span=P.extent(target,((x,0,80),tilt),cyl)
    close("tilted "+str(x),[70,90+20*root],span)
    expect("rest",[[0,70]],cut({"a":span})["outside"])
cross=((0,0,1),(0,1,0),(-1,0,0))
span=P.extent(target,((0,0,40),cross),[["CYL",50,10]])
expect("transverse",[[0,35],[45,80]],cut({"a":span})["outside"])
two=cut({"a":(10,30),"b":(20,45)})
expect("union",[[0,10],[45,80]],two["outside"])
expect("sources",["a","b"],[h["uid"] for h in two["hits"]])
expect("full",[],cut({"a":(-10,30),"b":(30+1e-14,90)})["outside"])
close("taper",[-5,10*root+10],P.extent(target,((0,0,0),tilt),[["TAPER",20,40,20]]))
close("step",[-20,20+root/2],P.extent(target,((0,0,0),tilt),[["CYL",1,2],["CYL",1,80]]))
rows=[["n","tube",False,cyl],["m","tube",False,[["CYL",1,30]]],["t","tube",False,[["CYL",80,30]]]]
pairs=[["m","n",0,0,30,30],["t","m",0,0,0,0]]
frames,_,spans=G.chain(rows,pairs)
close("two angles",[81-5*math.sqrt(7),111+5*math.sqrt(7)],P.extent(target,frames["n"],cyl))
sides=[dict(uid="v",owner="n",kind="LUG",angle=0,center=0,reach=10,width=8,height=6,support="AUTO"),
       dict(uid="b",owner="t",kind="BUTTON",angle=90,center=5,reach=3,diameter=4,support="AUTO")]
plan,_=G.side_plan(rows,spans,sides)
close("box over end",[81-15-root-2.25,81-10+root+2.25],P.extent(target,frames["n"],side=plan["v"]))
close("disc",[3,7],P.extent(target,frames["t"],side=plan["b"]))
close("tilted disc",[84.75-18*root/4-math.sqrt(13)/2,84.75-15*root/4+math.sqrt(13)/2],P.extent(target,frames["n"],side=plan["b"]))
def result():
    return P.calculate(rows,sides,frames,plan,B.describe(rows,pairs,sides,{"n":{"family":"R01"}}))
r=result()
expect("excluded",[],r["n"]["intervals"])
expect("nonadjacent and no own cut",["m","n","v"],sorted(r["t"]["sources"]))
expect("original cut",[(0,3,30),(7,80,30)],r["t"]["intervals"])
del plan["b"]
expect("unknown",None,result()["m"]["segments"])
expect("independent owner",True,result()["t"]["segments"] is not None)
frames["n"]=((0,0,0),((0,0,0),)*3)
expect("degenerate",None,result()["t"]["segments"])
print(json.dumps(checks))
