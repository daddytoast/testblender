"""C2-L1 on stand E. Run from the project root with Python -B."""
import argparse
from dataclasses import replace
import json
from math import dist, sqrt
import os
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve()
ROOT = SOURCE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.opt01_runner import Runner, Step
from scripts.v2_09_c import pose, sampling

OUT = Path("/home/dev/nakladka-catalogs/c2_l1")
CONFIG = dict(sideMm=4, radiusMm=40, qMm=1, epsilonMm=0.02, toleranceMm=1e-8,
              anglesDeg=[-30, 0, 30], translationMm=[13, -7, 5])
INVALID = {"empty": [], "bool": [False], "text": ["30"], "none": [None],
           "nan": [float("nan")], "positive_inf": [float("inf")], "negative_inf": [-float("inf")]}


def save(name, value):
    Path(name).write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def fixture():
    size = (CONFIG["sideMm"],) * 3
    center = pose.Pose(t=(CONFIG["radiusMm"], 0, 0))
    return pose.Fixture(
        (pose.Group(pose.A, pose.Pose()), pose.Group(pose.B, pose.Pose())),
        tuple(pose.Module(mid, size) for mid in (pose.M1, pose.M2, pose.M3)),
        (pose.Binding(pose.M1, pose.A, pose.Pose(t=(-80, 0, 0))),
         pose.Binding(pose.M2, pose.A, pose.Pose(t=(-100, 0, 0))),
         pose.Binding(pose.M3, pose.B, center)),
        pose.Joint("joint:AB", pose.Pose(), pose.Pose(), None),
        pose.Pose(), center, size, (pose.M3,), q=CONFIG["qMm"], epsilon=CONFIG["epsilonMm"])


def generate():
    base = fixture()
    angles = CONFIG["anglesDeg"]
    moved = replace(base, placement=pose.Pose(t=tuple(CONFIG["translationMm"])))
    links = base.bindings
    partial = replace(base, selection=(pose.M1, pose.M3),
                      bindings=(replace(links[0], local=None), *links[1:]))
    changed = replace(base, bindings=(*links[:2], replace(links[2], local=pose.Pose(t=(41, 0, 0)))))
    revised = replace(base, joint=replace(base.joint, rev=2))
    views = {}
    for name, stand, order in (
        ("edges", base, angles[::2]), ("three", base, angles), ("reverse", base, angles[::-1]),
        ("moved", moved, angles), ("partial", partial, angles),
    ):
        result = sampling.evaluate(stand, order)
        views[name] = sampling.summary(result, replace(stand), list(order))
        if name == "three":
            for label, current, requested in (
                ("placement", moved, angles), ("binding", changed, angles),
                ("revision", revised, angles), ("order", base, angles[::-1]),
                ("subset", base, angles[::2]),
            ):
                views[label] = sampling.summary(result, current, requested)
    rejected = {}
    for name, values in INVALID.items():
        try:
            sampling.evaluate(base, values)
        except ValueError as exc:
            rejected[name] = str(exc)
    save("samples.json", dict(views=views, rejected=rejected, version=pose.VERSION))


def verify():
    data = json.loads((Path(os.environ["OPT01_PREVIOUS"]) / "samples.json").read_text())
    views = data["views"]
    checks = []

    def expect(name, expected, actual, tolerance=None):
        passed = expected == actual if tolerance is None else (
            isinstance(actual, list) and len(actual) == len(expected) and dist(expected, actual) <= tolerance
        )
        checks.append(dict(check=name, expected=expected, actual=actual, passed=passed, tolerance=tolerance))

    # Closest corners in XY at either end, with overlapping Z intervals.
    gap = dist((19 * sqrt(3) + 1, 19 - sqrt(3)), (38, 2))
    m3 = ["assembly:E", "module:M3", "obstacle:E"]
    m1 = ["assembly:E", "module:M1", "obstacle:E"]
    angles = [-30, 0, 30]
    for name, order in (("edges", [-30, 30]), ("three", angles), ("reverse", angles[::-1]),
                        ("moved", angles), ("partial", angles)):
        view = views[name]
        partial = name == "partial"
        expected = [(angle, pair) for angle in order for pair in ([m1, m3] if partial else [m3])]
        expect(name + " order", expected, [(r["angleDeg"], r["pair"]) for r in view["rows"]])
        expect(name + " frame", ["joint:AB", [0, 0, 1]], [view["frame"], view["localAxis"]])
        expect(name + " summary", ["current", "partial" if partial else "full", name == "edges"],
               [view["freshness"], view["coverage"], view["allSamplesClear"]])
        expect(name + " conflicts", [] if name == "edges" else [dict(index=1, angleDeg=0, pair=m3)],
               view["conflicts"])
        expect(name + " current key", view["key"], view["currentKey"])
        for row, (angle, pair) in zip(view["rows"], expected):
            label = f"{name} {angle} {pair[1]}"
            expect(label + " freshness", "current", row["freshness"])
            if pair == m1:
                expect(label + " missing", ["unknown", "unknown binding", None, "unknown"],
                       [row["status"], row["reason"], row["gapMm"], row["coverage"]])
                continue
            center = [20 * sqrt(3), 20 if angle > 0 else -20, 0] if angle else [40, 0, 0]
            if name == "moved":
                center = [x + t for x, t in zip(center, (13, -7, 5))]
            expect(label + " center", center, row["centerMm"], CONFIG["toleranceMm"])
            expect(label + " status", ["clear" if angle else "penetration", "full", None],
                   [row["status"], row["coverage"], row["reason"]])
            expect(label + " gap", [gap, gap] if angle else [0, 0], row["gapMm"], CONFIG["toleranceMm"])
    for name in ("placement", "binding", "revision", "order", "subset"):
        view = views[name]
        expect(name + " stale", ["stale", "unknown", False, []],
               [view["freshness"], view["coverage"], view["allSamplesClear"], view["conflicts"]])
        expect(name + " changed key", True, view["key"] != view["currentKey"])
        expect(name + " obsolete rows", True, bool(view["rows"]) and all(
            r["status"] == "unknown" and r["freshness"] == "stale" and r["gapMm"] is None
            for r in view["rows"]))
    for old, new in (("placement", "moved"), ("order", "reverse"), ("subset", "edges")):
        expect(new + " request", views[old]["currentKey"], views[new]["key"])
    for name, view in views.items():
        expect(name + " motion and reality", True, all(
            item["motion"] == item["realStatus"] == "unknown" for item in [view, *view["rows"]]))
    expect("invalid angles", sorted(INVALID), sorted(data["rejected"]))
    failed = [check["check"] for check in checks if not check["passed"]]
    save("results.json", dict(state="FAIL" if failed else "PASS", checks=checks, config=CONFIG, **data))
    if failed:
        raise AssertionError(failed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("start", "status", "resume", "A", "B"))
    mode = parser.parse_args().mode
    if mode in ("A", "B"):
        {"A": generate, "B": verify}[mode]()
        return 0
    sources = {SOURCE, ROOT / "scripts/opt01_runner.py"}
    for module in tuple(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename and Path(filename).resolve().is_relative_to(ROOT / "scripts"):
            sources.add(Path(filename).resolve())
    steps = [
        Step(name=name, command=(sys.executable, "-B", str(SOURCE), name),
             sources=tuple(sorted(sources)), inputs=(), outputs=(output,),
             timeout_seconds=60, config=CONFIG)
        for name, output in (("A", "samples.json"), ("B", "results.json"))
    ]
    runner = Runner(OUT, steps)
    result = runner.status() if mode == "status" else runner.run(mode)
    print(json.dumps(result))
    return int(result["state"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
