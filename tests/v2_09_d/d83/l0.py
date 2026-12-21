"""Independent interval fixtures for D.8.3."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d83"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d83"] = ModuleType("pure_d83")
stub.__path__ = [str(package)]
checks = []


def expect(label, expected, actual):
    checks.append(dict(check=label, expected=deepcopy(expected), actual=deepcopy(actual),
                       passed=expected == actual))
    assert checks[-1]["passed"], checks[-1]


S=import_module("pure_d83.selection")
expect("open",(14,26),S.centers(10,30,8))
for w in (20,21,19.999999999999996):
    expect("touch or insufficient",None,S.centers(10,30,w))
for w in (0,-1,None,True,float("inf"),float("nan")):
    try:
        S.centers(10,30,w)
    except ValueError:
        expect("reject "+repr(w),True,True)
    else:
        raise AssertionError(w)
expect("adapter",None,S.centers(17.3,17.8,20))
expect("distinct display",True,len(set(S.limits(10,10.000000001)[1:-1].split(" … ")))==2)
item=dict(status="requires_clarification",intervals=[[0,80,30]],segments=[dict(outside=[[10,30],[40,50]])])
state=dict(rows=[[k,"tube",False,[]] for k in "abcd"],algorithm="v",bandStamp="hash",
           bands=dict(a=item,b=item,c=dict(item,status="excluded"),d=dict(item,segments=None)))
options=list(S.options(state))
expect("ordered, separate, eligible only",[("a",40),("a",10),("b",40),("b",10)],[o[:2] for o in options])
state["rows"].reverse()
state["bandStamp"]="new"
expect("no reassignment",False,options[0] in S.options(state))
print(json.dumps(checks))
