"""Independent interval fixtures for D.8.1."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d81"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d81"] = ModuleType("pure_d81")
stub.__path__ = [str(package)]
checks = []


def expect(label, expected, actual):
    checks.append(dict(check=label, expected=deepcopy(expected), actual=deepcopy(actual),
                       passed=expected == actual))
    assert checks[-1]["passed"], checks[-1]


def reject(label, operation, error=ValueError):
    try:
        operation()
    except error as exc:
        actual = type(exc).__name__
    else:
        actual = "accepted"
    expect(label, error.__name__, actual)


bands=import_module("pure_d81.bands")
zones=[["CYL",4,30],["TAPER",2,30,30],["CYL",2,30],["CYL",4,40],["CYL",6,40]]
rows=[["a","tube",True,zones],["b","tube",False,[["CYL",5,40]]]]
pairs=[["b","a",0,0,45,-8]]


def spans(cuts):
    sides=[dict(uid=str(i),owner="a",kind="LUG",angle=i*90,center=(a+b)/2,height=b-a,
                reach=1,width=2,support="BELOW") for i,(a,b) in enumerate(cuts)]
    return bands.local_bands(rows,pairs,sides)


expect("merge step taper separate",dict(a=[(0,10,40),(10,12,30),(14,18,30)],b=[(0,5,40)]),spans([]))
expect("touch overlap",[(0,1,40),(11,12,30),(14,18,30)],spans([(4,8),(1,5),(8,11)])["a"])
expect("clip",[(2,10,40),(10,12,30),(14,16,30)],spans([(-2,2),(16,20)])["a"])
expect("full",[],spans([(-1,19)])["a"])
reject("duplicate ID",lambda:bands.local_bands(rows[:1]*2,pairs,[]))
reject("foreign pair",lambda:bands.local_bands(rows,[["x","a",0,0,0,0]],[]))
reject("foreign side",lambda:bands.local_bands(rows,pairs,[dict(uid="s",owner="x")]))
for info in ({"card":{"family":"R01"}},{"motion":"moving"},{"function":"torsion"},{"function":"shock_absorbing"}):
    result=bands.describe(rows,pairs,[],{"a":info})
    expect(str(info),[],result["a"]["intervals"])
    expect("only own",[(0,5,40)],result["b"]["intervals"])
expect("name not evidence","requires_clarification",bands.describe(rows,pairs,[],{"a":{"name":"R01"}})["a"]["status"])
print(json.dumps(checks))
