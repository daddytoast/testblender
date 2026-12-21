"""Independent interval fixtures for D.9.1.1."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d911"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d911"] = ModuleType("pure_d911")
stub.__path__ = [str(package)]
checks = []


def expect(label, expected, actual):
    checks.append(dict(check=label, expected=deepcopy(expected), actual=deepcopy(actual),
                       passed=expected == actual))
    assert checks[-1]["passed"], checks[-1]


import math
K=import_module("pure_d911.assemblies")
G=import_module("pure_d911.geometry")
data=K.decode((here/"control.json").read_bytes(),K.ONE)
item=data["items"][0]
state=K.prepare(item)
rows,j=state["rows"],state["joints"]
def close(label,a,b):
    expect(label,[round(v,8) for v in a],[round(v,8) for v in b])
def reject(label,fn):
    try:
        fn()
    except ValueError:
        expect(label,True,True)
    else:
        raise AssertionError(label)
for a,b,t in ((0,0,0),(5,0,0),(-5,0,0),(5,-4,45),(-5,5,90)):
    j[2][3:5]=a,b
    j[1][5]=t
    corr={}
    frames,top,_=G.chain(rows,j,corr)
    lock,collar,tube,base=[frames[r[0]] for r in rows]
    x,y=map(math.radians,(a,b))
    axis=(math.sin(x)*math.cos(y),math.sin(y),math.cos(x)*math.cos(y))
    close("seat",[v[2] for v in tube[1]],[v[2] for v in collar[1]])
    close("axis",axis,[v[2] for v in tube[1]])
    close("lock",[0,0,1],[v[2] for v in lock[1]])
    close("center",[183*axis[0],183*axis[1],12+183*axis[2]],lock[0])
    if not b:
        close("upper",[-a,0],corr[rows[0][0]])
    for high,low,L in ((lock,collar,40),(collar,tube,143),(tube,base,12)):
        close("contact",high[0],[p+L*r[2] for p,r in zip(*low)])
for index,value in ((3,1),(4,-1),(8,1),(9,-1),(5,361)):
    bad=deepcopy(item)
    bad["joints"][1][index]=value
    reject("import",lambda:K.prepare(bad))
    pairs=deepcopy(j)
    pairs[1][index]=value
    reject("chain",lambda:G.chain(rows,pairs))
special=deepcopy(j[2])
special[2:10]=["special",0,0,0,20,90,0,0]
special[-2]="module"
frame=G.chain(rows[2:],[special])[0][rows[2][0]]
close("module",[0,math.sin(math.radians(20)),math.cos(math.radians(20))],[r[2] for r in frame[1]])
special[3]=3
reject("regulation separate",lambda:G.chain(rows[2:],[special]))
v1=deepcopy(data)
v1["version"]=1
old=v1["items"][0]
for pos in old["positions"]:del pos["role"]
for pair in old["joints"]:pair[2:]=[4,-1,5,2]
legacy=K.prepare(K.decode(json.dumps(v1).encode(),K.ONE)["items"][0])
expect("v1 preserved",["legacy",5,2,0,0,0,4,-1],legacy["joints"][0][2:10])
reject("legacy blocked",lambda:G.chain(legacy["rows"],legacy["joints"]))
print(json.dumps(checks))
