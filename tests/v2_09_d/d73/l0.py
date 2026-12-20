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
package = here.parents[2]/"addons/v2_09_d/nakladka_d73"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d73"] = ModuleType("pure_d73")
stub.__path__ = [str(package)]
lib = import_module("pure_d73.library")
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


kits=import_module("pure_d73.assemblies")
part=lib.snapshot("tube",False,[["CYL",80,30]],[])
snap=dict(positions=[dict(key=f"p{i}",part=part,origin=None) for i in range(3)],
          joints=[["p1","p0",0,0,0,0],["p2","p1",5,-3,30,0]])
book=kits.edit(kits.document([]),"SAVE",name=" Голень №1 ",snapshot=snap)
item=book["items"][0]
raw=kits.encode(book)
expect("UTF8",True,"Голень №1".encode() in raw)
expect("round trip",book,kits.decode(raw))
a,b=kits.prepare(item),kits.prepare(item)
a["rows"][0][3][0][1]=42
expect("nested independence",80,b["rows"][0][3][0][1])
expect("fresh UUIDs",6,len({r[0] for r in a["rows"]+b["rows"]}))
reject("duplicate key",lambda:kits.decode(b'{"x":1,"x":2}'))
reject("broken",lambda:kits.decode(b'{'),json.JSONDecodeError)
reject("collision",lambda:kits.edit(book,"IMPORT",name=" голЕНЬ №1 ",snapshot=item))
reject("duplicate id",lambda:kits.encode(kits.document([item,dict(item,name="X")])))
reject("wrong type",lambda:kits.decode(raw,kits.ONE))
for k,v in (("version",True),("version",2),("angle","rad"),("length","cm"),("extra",1)):
    reject(k,lambda:kits.validate(dict(book,**{k:v})))
for pairs in ([],snap["joints"][:1],snap["joints"][:1]*2,
              [["p0","p1",0,0,0,0],snap["joints"][1]]):
    reject("bad pairs",lambda:kits.prepare(dict(item,joints=pairs)))
for i,v in ((0,"foreign"),(1,"p1"),(2,None),(3,"5"),(4,float("inf")),(5,True)):
    bad=deepcopy(item)
    bad["joints"][0][i]=v
    reject("pair field",lambda:kits.prepare(bad))
for k,v in (("origin",{}),("key","p1"),("part",dict(part,zones=[["CYL",0,30]]))):
    bad=deepcopy(item)
    bad["positions"][0][k]=v
    reject(k,lambda:kits.prepare(bad))
with TemporaryDirectory(dir=here) as folder:
    path=Path(folder)/"assemblies.json"
    kits.write(path,None,book)
    with patch.object(lib.os,"replace",side_effect=OSError("test")):
        reject("write failure",lambda:kits.write(path,raw,kits.document([])),OSError)
    expect("preserved",True,path.read_bytes()==raw)
    path.write_bytes(raw+b" ")
    reject("external change",lambda:kits.write(path,raw,book))
    expect("stale preserved",True,path.read_bytes()==raw+b" ")
print(json.dumps(checks))
