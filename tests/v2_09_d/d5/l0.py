"""Pure geometry and static checks outside Blender."""
import json
from pathlib import Path
import runpy
import subprocess

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[2] / "addons/v2_09_d/nakladka_d5"
for folder in (PACKAGE, HERE):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
        result = subprocess.run(["git", "diff", "--no-index", "--check", "--", "/dev/null", str(path)],
                                capture_output=True)
        assert result.returncode in (0, 1) and not result.stdout and not result.stderr, result

geometry = runpy.run_path(str(PACKAGE/"geometry.py"))
checks = []


def check(zones, expected):
    try:
        actual = geometry["rings"](zones)
        vertices, faces = geometry["revolve"](zones, 1)
        assert len(set(vertices)) == len(actual)*128 and len(faces) == (len(actual)-1)*128+2
    except ValueError:
        actual = "rejected"
    assert actual == expected, (zones, actual)
    checks.append(dict(input=repr(zones), expected=expected, actual=actual))


a = ["CYL", 5, 60]
b = ["CYL", 10, 30]
check([a, b], [(0, 30), (10, 30), (10, 60), (15, 60)])
check([b, a], [(0, 60), (5, 60), (5, 30), (15, 30)])
check([a, a], [(0, 60), (5, 60), (10, 60)])
check([["TAPER", 10, 40, 20]], [(0, 20), (10, 40)])
check([["TAPER", 10, 20, 40]], [(0, 40), (10, 20)])
check([b, ["TAPER", 15, 30, 50], a], [(0, 60), (5, 60), (5, 50), (20, 30), (30, 30)])
for zones in ([], [["TAPER", 1, 2]], [["CYL", 1, 2, 3]], [["BAD", 1, 2]]):
    check(zones, "rejected")
for invalid in (0, -1, True, None, "30", float("inf"), float("nan")):
    check([["CYL", invalid, 80]], "rejected")
    check([["TAPER", 30, invalid, 20]], "rejected")
    check([["TAPER", 30, 20, invalid]], "rejected")
print(json.dumps(checks))
