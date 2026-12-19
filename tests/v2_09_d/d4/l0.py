"""Pure geometry and static checks outside Blender."""
import json
from pathlib import Path
import runpy
import subprocess

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[2] / "addons/v2_09_d/nakladka_d4"
for folder in (PACKAGE, HERE):
    for path in folder.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
        result = subprocess.run(["git", "diff", "--no-index", "--check", "--", "/dev/null", str(path)],
                                capture_output=True)
        assert result.returncode in (0, 1) and not result.stdout and not result.stderr, result

sections = runpy.run_path(str(PACKAGE/"geometry.py"))["sections"]
a = ("a", "adapter", 42, 30)
b = ("b", "adapter", 42, 20)
checks = []


def check(rows, expected):
    try:
        actual = sections(rows)
    except ValueError:
        actual = "rejected"
    assert actual == expected, (rows, actual)
    checks.append(dict(input=repr(rows), expected=expected, actual=actual))


check([b, a], {"a": (0, 30), "b": (30, 50)})
check([a, b], {"b": (0, 20), "a": (20, 50)})
check([a], {"a": (0, 30)})
for rows in ([], [a, a], [("", "tube", 30, 1)], [("x", "other", 30, 1)]):
    check(rows, "rejected")
for invalid in (0, -1, True, None, "30", float("inf"), float("nan")):
    check([("x", "tube", invalid, 80)], "rejected")
    check([("x", "tube", 30, invalid)], "rejected")
print(json.dumps(checks))
