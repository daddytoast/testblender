import copy
import math
import os
import json
from pathlib import Path

previous = Path(os.environ["OPT01_PREVIOUS"])
ids = json.loads((previous/"a.json").read_text())["uid"]
bpy.ops.wm.open_mainfile(filepath=str(previous/"assembly.blend"), load_ui=False, use_scripts=False)
scene = bpy.context.scene
p = scene.nakladka_d5
state = json.loads(p.applied)
expect("draft IDs", ids, [r.uid for r in p.rows])
expect("saved applied transition", ["TAPER", 15, 30, 50], state["rows"][2][3][1])
expect("saved draft transition", 46, p.rows[2].zones[1].bottom)
expect("pending", True, addon.pending(p, state, addon.scale_mm(scene)))
profile = [[(0,60), (5,60), (5,50), (20,30), (30,30)], [(30,30), (110,30)], [(110,44), (150,44)]]
parts = measure(ids, profile, 150)
action("RESTORE")
expect("restore", state["rows"], addon.draft(p))


def vertices():
    return [[tuple(v.co) for v in parts[uid].data.vertices] for uid in ids]


before = vertices()
p.rows[2].zones[1].bottom = 46
action("UPDATE")
profile = copy.deepcopy(profile)
profile[0][2] = (5,46)
measure(ids, profile, 150)
after = vertices()
expect("other objects", True, before[:2] == after[:2])
expect("only shoulder ring changes", True,
       [i for i, (a,b) in enumerate(zip(before[2], after[2])) if a != b] == list(range(256,384)))
p.rows[2].zones[1].length = 25
action("UPDATE")
extended = [[(0,60), (5,60), (5,46), (30,30), (40,30)], [(40,30), (120,30)], [(120,44), (160,44)]]
measure(ids, extended, 160)
action("SELECT", index=1)
action("DROP")
action("UPDATE")
measure([ids[0], ids[2]], [extended[0], [(40,44), (80,44)]], 80)
foreign = scene.objects["Foreign"]
before = [tuple(v.co) for v in foreign.data.vertices]
others = sorted(o.name for o in scene.objects if addon.TAG not in o)
action("REMOVE")
expect("foreign objects", others, sorted(scene.objects.keys()))
expect("D4 tag", "D4-test", foreign["nakladka_d4_uid"])
expect("foreign mesh", before, [tuple(v.co) for v in foreign.data.vertices])
# check.py passes its writer into run_path. Validate the same list it will serialize.
for record in save.__globals__["checks"]:
    expected, actual = record["expected"], record["actual"]
    if "relativeTolerance" in record:
        matches = actual > 0 and math.isclose(actual, expected, rel_tol=record["relativeTolerance"])
    else:
        matches = actual == expected
    if not matches or record["passed"] is not True:
        raise AssertionError(record)
save("b.json", ids)
