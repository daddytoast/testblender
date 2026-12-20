"""Portable JSON and transaction tests. No Blender profile required."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d72"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d72"] = ModuleType("pure_d72")
stub.__path__ = [str(package)]
lib = import_module("pure_d72.library")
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


ids = ['S09-T098-1118d0eaaa', 'S09-T099-1765e72587', 'S09-T099-1ba1c96838', 'S09-T110-3db81b116c', 'S09-T110-1974ff5bae', 'S09-T106-f5af2afc19', 'S09-T121-f717d03c0d', 'S09-T121-a788350d08', 'S09-T349-f5c6aa818d', 'S11-P059-41b297f52c', 'S11-P059-e1c8010a32', 'S14-P142-d91ff3ff5a', 'S14-P208-a6be083f1d']
pilot = import_module("pure_d72.pilot")
cards = pilot.load()
expect("IDs",ids,list(cards))
expect("unique",13,len(set(ids)))
for i,c in enumerate(cards.values()):
    expect(c["id"], "manual" if i<8 else "reference" if i==8 else "conflict", c["status"])
    expect("locator",True,str(int(ids[i][5:8])) in c["locator"])
    expect("no substitution", ["",None,None], [pilot.proposed(c),c["fields"]["outer"]["value"],c["fields"]["visible"]["value"]])
    if i>=8:
        reject("locked",lambda: pilot.prepare(c,"44","22",1))
expect("compatible only",30,cards[ids[3]]["fields"]["compatible"]["value"])
expect("working only",[32,45],[cards[k]["fields"]["work"]["value"] for k in ids[6:8]])
synthetic=deepcopy(cards[ids[0]])
synthetic["id"]="TEST"
synthetic["fields"]["outer"].update(status="verified",value=39)
expect("synthetic diameter","39",pilot.proposed(synthetic))
for value in ("1,5","1.5"):
    expect("decimal",1.5,pilot.mm(value))
for value in ("","0","-1","1,2.3","inf","NaN","1e999"):
    reject("invalid "+value,lambda:pilot.mm(value))
with TemporaryDirectory(dir=here) as folder:
    path=Path(folder)/"bad.json"
    path.write_bytes(pilot.PATH.read_bytes().replace(b"manual",b"locked"))
    reject("tampered",lambda:pilot.load(path))
print(json.dumps(checks))
