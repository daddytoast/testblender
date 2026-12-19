"""Pure D.5.2 checks, independent of Blender."""
import json
from pathlib import Path
import runpy
import struct
import subprocess

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[2] / "addons/v2_09_d/nakladka_d52"
for folder in (PACKAGE, HERE):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
        result = subprocess.run(["git", "diff", "--no-index", "--check", "--", "/dev/null", str(path)],
                                capture_output=True)
        assert result.returncode in (0, 1) and not result.stdout and not result.stderr, result

geometry = runpy.run_path(str(PACKAGE/"geometry.py"))
zones = [["CYL", 10, 30], ["TAPER", 15, 30, 50], ["CYL", 5, 60]]
rows = [["a", "adapter", True, zones]]
spans = {"a": (0, 30)}
side = dict(uid="s", owner="a", kind="BOSS", width=4, height=2, angle=0, center=8, reach=4, support="AUTO")
checks = []


def check(expected, **changes):
    try:
        plan, bounds = geometry["side_plan"](rows, spans, [dict(side, **changes)])
        part = plan["s"]
        actual = [part["radius"], part["angle"], bounds, part["overhang"]]
    except ValueError:
        actual = "rejected"
    checks.append(dict(input=repr(changes), expected=expected, actual=actual))
    assert actual == expected, checks[-1]


for angle in (0, 90, 180, 270, -90, 360, 810):
    check([23, angle % 360, [0, 30], False], angle=angle)
check([30, 0, [-1, 30], True], center=0)
check([15, 0, [0, 31], True], center=30)
check([15, 0, [0, 30], False], center=20)
check("rejected", center=5)
check([30, 0, [0, 30], False], center=5, support="BELOW")
check([25, 0, [0, 30], False], center=5, support="ABOVE")
check("rejected", center=-1)
check("rejected", center=31)
check("rejected", owner="missing")
check("rejected", uid="a")
for key in ("reach", "width", "height", "center", "angle", "diameter"):
    for bad in (None, True, "4", float("inf"), float("nan")):
        check("rejected", kind="SCREW" if key == "diameter" else "BOSS", **{key: bad})
    if key not in ("center", "angle"):
        for bad in (0, -1):
            check("rejected", kind="BUTTON" if key == "diameter" else "LUG", **{key: bad})

def f32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


fractional = [["CYL", 10, 30], ["TAPER", f32(10.2), 50, 30], ["CYL", f32(5.1), 60]]
for profile, center, choice, expected in (
    (fractional, 15.3, "AUTO", "rejected"),
    (fractional, 15.3, "ABOVE", 15),
    (fractional, 15.3, "BELOW", 25),
    (fractional, 15.299, "AUTO", 24.99902),
    (fractional, 15.301, "AUTO", 15),
    (fractional, 25.3, "AUTO", 15),
    (fractional, 25.301, "AUTO", "rejected"),
    (zones, 5, "AUTO", "rejected"),
    (zones, 5, "ABOVE", 25),
    (zones, 5, "BELOW", 30),
):
    try:
        actual = round(geometry["support"](profile, f32(center), choice), 5)
    except ValueError:
        actual = "rejected"
    checks.append(dict(input=repr((profile, f32(center), choice)), expected=expected, actual=actual))
    assert actual == expected, checks[-1]
print(json.dumps(checks))
