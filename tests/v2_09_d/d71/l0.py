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
package = here.parents[2]/"addons/v2_09_d/nakladka_d71"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
stub = sys.modules["pure_d71"] = ModuleType("pure_d71")
stub.__path__ = [str(package)]
lib = import_module("pure_d71.library")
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


zones = [["CYL",10,30], ["TAPER",10.2,50,30], ["CYL",5.1,60]]
side = dict(kind="BOSS", width=6, height=4, angle=0, center=15.3, reach=4, support="BELOW")
part = lib.snapshot("adapter", True, zones, [dict(side, uid="source", owner="scene")])
with TemporaryDirectory(dir=here) as folder:
    path = Path(folder)/"parts.json"
    empty, token = lib.load(path)
    data = lib.edited(empty, "SAVE", name="  Адаптер №1 ", part=part)
    raw = lib.write(path, token, data)
    entry = data["templates"][0]
    uid = entry["id"]
    expect("UTF-8", True, "Адаптер №1".encode() in raw)
    expect("round trip", data, lib.load(path)[0])
    expect("clean snapshot", [side], entry["part"]["sides"])
    zones[1][2] = 90
    a, b = lib.instantiate(part), lib.instantiate(part)
    a["zones"][1][2] = 70
    a["sides"][0]["angle"] = 123
    expect("deep copies", [50,50,0], [b["zones"][1][2],part["zones"][1][2],b["sides"][0]["angle"]])
    expect("IDs", 5, len({uid,a["uid"],b["uid"],a["sides"][0]["uid"],b["sides"][0]["uid"]}))
    expect("owner", a["uid"], a["sides"][0]["owner"])
    renamed = lib.edited(data, "RENAME", uid, "../../Деталь")
    expect("stable ID", uid, renamed["templates"][0]["id"])
    for name in (" аДАПТЕР №1 ", "  ", "a\x00b"):
        reject("name "+repr(name), lambda: lib.edited(data, "SAVE", name=name, part=part))
    reject("duplicate key", lambda: lib.decode(b'{"version":1,"version":1,"templates":[]}'))
    reject("bad encoding", lambda: lib.decode(b'\xff'), UnicodeDecodeError)
    reject("bad JSON", lambda: lib.decode(b'{'), json.JSONDecodeError)
    for version in (2, "1", True, 1.0, None):
        reject("version "+repr(version), lambda: lib.decode(json.dumps(dict(data, version=version)).encode()))
    duplicate = dict(data, templates=[entry,dict(entry,name="Other")])
    reject("duplicate ID", lambda: lib.encode(duplicate))
    for k, value in (("uid","unsafe"),("kind","missing"),("profiled",1),("zones",[]),
                     ("zones",[["CYL",-1,3]]),("zones",[["TAPER",1,2]]),("sides",{})):
        reject("part "+k, lambda: lib.validate_part(dict(part, **{k:value})))
    for k, value in (("center",True),("reach","4"),("angle",float("inf")),("width",float("nan")),
                     ("support","AUTO"),("support","other"),("center",26),("height",0)):
        bad = deepcopy(data)
        bad["templates"][0]["part"]["sides"][0][k] = value
        reject("side "+k, lambda: lib.decode(json.dumps(bad).encode()))
    with patch.object(lib.os, "replace", side_effect=OSError("test")):
        reject("replace failure", lambda: lib.write(path,raw,renamed), OSError)
    expect("preserved on failure", True, path.read_bytes()==raw and list(path.parent.iterdir())==[path])
    updated = lib.write(path, raw, renamed)
    reject("external change", lambda: lib.write(path,raw,empty))
    expect("stale writer blocked", True, updated == path.read_bytes())
    path.write_bytes(b'{')
    reject("corrupt existing", lambda: lib.write(path,b'{',empty), json.JSONDecodeError)
    expect("corruption preserved", "{", path.read_text())
print(json.dumps(checks, allow_nan=False))
