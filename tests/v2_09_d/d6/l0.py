"""Independent scalar rotations and explicit joint sequence in millimetres."""
import json
import math
from pathlib import Path
import runpy

here = Path(__file__).resolve().parent
package = here.parents[2]/"addons/v2_09_d/nakladka_d6"
for folder in (here, package):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
chain = runpy.run_path(str(package/"geometry.py"))["chain"]
rows = [[uid, "tube", False, [["CYL", length, 30]]] for uid, length in zip("abcd", (40,80,30,19))]
checks = []


def verify(label, expected, actual):
    ok = all(math.isclose(x, y, rel_tol=0, abs_tol=1e-10) for x, y in zip(expected, actual, strict=True))
    checks.append(dict(check=label, expected=list(expected), actual=list(actual), passed=ok))
    assert ok, checks[-1]


def lift(point, joint, length):
    _, _, dx, dy, alpha, beta = joint
    x, y, z = point
    a, b = map(math.radians, (alpha, beta))
    y, z = y*math.cos(b)+z*math.sin(b), z*math.cos(b)-y*math.sin(b)
    return (dx+x*math.cos(a)+z*math.sin(a), dy+y, length+z*math.cos(a)-x*math.sin(a))


for a, b in [(0,0), (30,0), (-30,0), (0,30), (0,-30), (37,-23), (-17,42), (121,101)]:
    pairs = [["b","a",5,-3,a,b], ["c","b",-8,11,-22,17], ["d","c",1,2,13,-7]]
    for n in (1, 2, 3):
        frames, top, _ = chain(rows[:n+1], pairs[:n])
        for z, actual in ((0,frames["a"][0]), (40,top)):
            point = (0,0,z)
            for pair, length in zip(pairs[:n], (80,30,19)):
                point = lift(point, pair, length)
            verify(f"{a},{b} joints={n} z={z}", point, actual)
for i, bad in enumerate(("wrong","wrong",math.inf,-math.inf,math.nan,math.inf)):
    pair = ["b","a",0,0,0,0]
    pair[i] = bad
    try:
        chain(rows[:2], [pair])
    except ValueError:
        verify("reject field "+str(i), [True], [True])
    else:
        raise AssertionError(pair)
print(json.dumps(checks, allow_nan=False))
