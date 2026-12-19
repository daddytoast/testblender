"""Independent expectations for C1-L1. No Blender imports."""
from dataclasses import replace
from math import dist
from scripts.v2_09_c.pose import (
    A, B, M1, M2, M3, OBS, Pose, Group, Joint, Module, Binding, Fixture,
    FrameInput, mixed_preflight, component_evidence, evaluate, receive, summary, plan
)

ORDER = ("T04", "T05", "T06", "T01", "T02", "T03", "T07", "T08")
CUBE = (2, 2, 2)


def at(x, y=0, z=0):
    return Pose(t=(x, y, z))


def fixture(x=1, third=6, selection=(M1, M3)):
    return Fixture((Group(A, Pose()), Group(B, Pose())),
                   tuple(Module(k, CUBE) for k in (M1, M2, M3)),
                   (Binding(M1, A, at(x)), Binding(M2, A, at(3, 2)),
                    Binding(M3, B, at(third))), Joint("joint:AB", Pose(), Pose(), None),
                   Pose(), Pose(), CUBE, selection)


def key(mid):
    return ("assembly:E", mid, OBS)


def run_case(name, checks):
    def expect(title, wanted, actual, tol=None):
        ok = wanted == actual if tol is None else dist(wanted, actual) <= tol
        checks.append(dict(check=title, expected=wanted, actual=actual, passed=ok, tolerance=tol))
        if not ok:
            raise AssertionError(title)

    def rejected(title, reason, operation):
        try:
            operation()
        except ValueError as exc:
            expect(title, reason, str(exc))
        else:
            expect(title, reason, "accepted")

    def view(f):
        return summary(evaluate(f), f)

    f = fixture()
    if name == "T04":
        expect("mobile joint", 2, len(plan(f)[1]))
        for label, edge in (("direct", (A, B)), ("indirect", (M1, M3))):
            rejected(label, "rigid A-B path", lambda: plan(replace(f, rigid=(edge,))))
        rejected("duplicate", "duplicate ID", lambda: plan(replace(f, modules=f.modules+f.modules[:1])))
        rejected("copy", "duplicate ID", lambda: f.modules[0].copy_as(M1))
        expect("new entity", "module:M4", f.modules[0].copy_as("module:M4").id)
        rejected("invalid ID", "dangling binding", lambda: plan(replace(
            f, bindings=f.bindings[:2]+(Binding(M3, "group:missing", Pose()),))))
        rejected("two parents", "two bindings", lambda: plan(replace(
            f, bindings=f.bindings+(Binding(M1, B, Pose()),))))
    elif name == "T05":
        missing = replace(f, bindings=f.bindings[:2]+(Binding(M3, None, None),))
        s = view(missing)
        expect("expected pairs", [key(M1), key(M3)], list(s["pairs"]))
        expect("partial conflict", ("partial", "penetration", [key(M1)]),
               (s["coverage"], s["geometry"], s["conflicts"]))
        row = s["pairs"][key(M3)]
        expect("missing", ("unknown", "unknown binding"), (row["modelStatus"], row["reason"]))
        expect("only missing", "unknown", view(replace(missing, selection=(M3,)))["coverage"])
        far = view(replace(missing, obstacle=at(7)))
        expect("no global clear", ("clear", "unknown", "partial"),
               (far["pairs"][key(M1)]["modelStatus"], far["geometry"], far["coverage"]))
        expect("empty", "unknown", view(replace(f, selection=()))["geometry"])
        expect("unknown delta", "partial", view(replace(f, joint=replace(f.joint, delta=None)))["coverage"])
    elif name == "T06":
        frame = FrameInput("frame/1", "fixture E", "mm", Pose(), Pose())
        inputs = dict(current=f, current_records=("E1",), current_registration=frame, trusted_source="fixture E")
        expect("defer", "requires B.5 in L2", mixed_preflight(**inputs))
        for title, reason, change in (
                ("registration", "missing current registration", dict(current_registration=None)),
                ("records", "missing current records", dict(current_records=None)),
                ("query", "missing current", dict(current=None)),
                ("origin", "frame alignment", dict(current_registration=replace(frame, basis_BU=at(30)))),
                ("axes", "frame alignment", dict(current_registration=replace(
                    frame, world_from_graph_mm=Pose.rotation((0, 0, 1), 90)))),
                ("unit", "untrusted frame", dict(current_registration=replace(frame, unit="m"))),
                ("source", "untrusted frame", dict(current_registration=replace(frame, source="other")))):
            rejected(title, reason, lambda: mixed_preflight(**(inputs | change)))
        old = evaluate(f)
        expect("pure E available", "penetration", summary(old, f)["geometry"])
        for label, changed in (("revision", replace(f, rev=2)), ("same rev", fixture(third=7))):
            latest = evaluate(changed)
            expect(label, "stale", summary(old, changed)["freshness"])
            expect("late "+label, True, receive(latest, old, changed) is latest)
        expect("changed joint", ["current", "stale"], [r["freshness"] for r in
               summary(old, replace(f, joint=replace(f.joint, delta=at(2))))["pairs"].values()])
        expect("independent conflict", [key(M1)], summary(old, fixture(third=7))["conflicts"])
        expect("threshold", "stale", summary(old, replace(f, q=3))["freshness"])
        expect("selection", "stale", summary(old, replace(f, selection=(M1,)))["freshness"])
    elif name == "T01":
        f = fixture(x=6)
        old = evaluate(f)
        altered = replace(f, modules=(replace(f.modules[0], size=(4, 2, 2), rev=2),)+f.modules[1:])
        expect("bases and links", True, (f.groups, f.bindings) == (altered.groups, altered.bindings))
        expect("revised gap", (3, 3), view(altered)["pairs"][key(M1)]["g"]["bounds"])
        expect("old gap", (4, 4), old.pairs[key(M1)]["g"]["bounds"])
        expect("dependency", ["stale", "current"],
               [r["freshness"] for r in summary(old, altered)["pairs"].values()])
        renamed = replace(f, modules=tuple(replace(m, label="renamed") for m in reversed(f.modules)),
                          groups=f.groups[::-1], bindings=f.bindings[::-1], selection=f.selection[::-1])
        expect("identity", "current", summary(old, renamed)["freshness"])
    elif name == "T02":
        f = fixture(x=6, selection=(M1,))
        old = evaluate(f)
        shifted = replace(f, placement=at(10, -7, 3))
        new = evaluate(shifted)
        for label, answer, points in (("base", old, ((5, 0, 0), (1, 0, 0))),
                                      ("shift", new, ((15, -7, 3), (11, -7, 3)))):
            gap = answer.pairs[key(M1)]["g"]
            expect(label, (4, 4), gap["bounds"])
            for side, point in zip("ab", points):
                expect(label+side, point, gap["witness"][side], 1e-8)
        expect("world witness", "stale", summary(old, shifted)["pairs"][key(M1)]["freshness"])
    elif name == "T03":
        j = Pose.rotation((0, 0, 1), 90, (10, 0, 0))
        f = replace(f, groups=(Group(A, at(100, 20)), Group(B, at(112, 20))),
                    bindings=f.bindings[:2]+(Binding(M3, B, at(0, 1)),),
                    joint=replace(f.joint, frame=j), selection=(M1, M2, M3))
        d = Pose.rotation((1, 0, 0), 90, (1, 2, 3))
        moved = replace(f, joint=replace(f.joint, delta=d))
        for label, scene, world, local in (("base", f, (112,21,0), (1,-2,0)),
                                           ("move", moved, (108,22,1), (2,2,1)),
                                           ("again", moved, (108,22,1), (2,2,1))):
            planned = plan(scene)[1]
            poses = [planned[key(mid)][2] for mid in (M1, M2, M3)]
            expect(label+" W", world, poses[2].t, 1e-8)
            expect(label+" J", local, ((poses[2].t[1]-20), 110-poses[2].t[0], poses[2].t[2]), 1e-8)
            rotation = ((1,0,0),(0,1,0),(0,0,1)) if label == "base" else ((0,0,1),(0,1,0),(-1,0,0))
            for i, row in enumerate(poses[2].R):
                expect(label+" M3 orientation "+str(i), rotation[i], row, 1e-10)
            relative = poses[0].inverse().compose(poses[1])
            expect(label+" rigid", (2, 2, 0), relative.t, 1e-8)
            for i, row in enumerate(relative.R):
                expect(label+" matrix "+str(i), ((1,0,0),(0,1,0),(0,0,1))[i], row, 1e-10)
    elif name == "T07":
        for travel in (0, 5):
            facts = component_evidence(f, 5, travel)
            expect("R01 "+str(travel), dict(neck_mm=5, limits=None, clamp=None), facts["R01"])
            expect("L01 "+str(travel), dict(button_mm=travel, finger_access="unknown"), facts["L01"])
    elif name == "T08":
        for x, status in ((-6,"clear"), (0,"penetration"), (6,"clear"),
                          (2,"contact"), (3,"insufficient")):
            scene = replace(fixture(third=0, selection=(M3,)), joint=replace(f.joint, delta=at(x)))
            s = view(scene)
            expect("x="+str(x), (status, "unknown", "unknown"), (s["geometry"], s["motion"], s["realStatus"]))
    else:
        raise ValueError(name)


def run_fix(name, checks):
    from scripts.v2_09_c.pose import _consistent, _tree

    def check(title, expected, actual):
        checks.append(dict(check=title, expected=expected, actual=actual, passed=actual == expected))
        if expected != actual:
            raise AssertionError(title)

    if name == "F01":
        f = fixture(selection=(M1,))
        answer = evaluate(f)
        k = key(M1)
        check("current accepted", True, receive(None, answer, f) is answer)
        for label, path, value in (
                ("status", ("modelStatus",), "clear"),
                ("bounds", ("g", "bounds"), (4, 4)),
                ("witness", ("evidence", "raw", "g", "witness", "a"), (20, 0, 0))):
            def change(row):
                for part in path[:-1]:
                    row = row[part]
                row[path[-1]] = value
            try:
                change(answer.pairs[k])
            except TypeError:
                blocked = True
            else:
                blocked = False
            check(label+" immutable", True, blocked)
            edited = _tree(answer.pairs)
            change(edited[k])
            forged = replace(answer, pairs=edited)
            check(label+" rejected", None, receive(None, forged, f))
            check(label+" invalid", "invalid", summary(forged, f)["freshness"])
            check(label+" previous", True, receive(answer, forged, f) is answer)
            check(label+" raw", False, _consistent(forged.pairs[k]))
        row = _tree(answer.pairs[k])
        for item in (row, row["evidence"]["raw"]):
            item["modelStatus"] = "clear"
        check("raw contradicts relation and g", False, _consistent(row))
        detached = summary(answer, f)["pairs"][k]
        detached["g"]["bounds"] = (4, 4)
        detached["evidence"]["raw"]["g"]["witness"]["a"] = (20, 0, 0)
        check("isolated gap", (0, 0), answer.pairs[k]["g"]["bounds"])
        check("isolated evidence", "penetration", summary(answer, f)["geometry"])
        check("external copy", None, receive(None, replace(answer), f))
        changed = replace(f, rev=2)
        check("two stale", None, receive(answer, evaluate(changed), replace(f, rev=3)))
        check("stale previous and corrupt candidate", None, receive(answer, forged, changed))
        # Simulate storage damage below the frozen API without modifying a production record.
        object.__setattr__(answer, "revision", 2)
        check("damaged local header", "invalid", summary(answer, changed)["freshness"])
        check("damaged previous", None, receive(answer, forged, changed))
    elif name == "F02":
        f = fixture()
        for limits in (None, (-45, 45)):
            scene = replace(f, joint=replace(f.joint, limits=limits))
            for travel in (0, 5):
                facts = component_evidence(scene, 5, travel)
                tag = f"E={limits}, button={travel}"
                check(tag+" joint", limits, scene.joint.limits)
                check(tag+" R01", dict(neck_mm=5, limits=None, clamp=None), facts["R01"])
                check(tag+" L01", dict(button_mm=travel, finger_access="unknown"), facts["L01"])
                check(tag+" scope", ("unknown", "unknown"), (facts["motion"], facts["realStatus"]))
    else:
        raise ValueError(name)
