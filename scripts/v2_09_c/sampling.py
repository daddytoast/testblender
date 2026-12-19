"""Ordered static samples on E. No inference between angles or about R01."""
from dataclasses import asdict, dataclass, replace

from scripts.v2_09_b.frames import Pose, number, require
from scripts.v2_09_c import pose

AXIS = (0, 0, 1)
GROUPS = {pose.M1: pose.A, pose.M2: pose.A, pose.M3: pose.B}


@dataclass(frozen=True)
class Samples:
    key: str
    answers: tuple[pose.Answer, ...]


def _request(base, angles):
    require(isinstance(angles, (tuple, list)) and angles, "expected ordered nonempty angles")
    degrees = tuple(float(number(angle)) for angle in angles)
    _, modules, links = pose.validate(base)
    require(base.assembly == "assembly:E" and base.source == "E C1", "only stand E")
    require(modules.keys() == GROUPS.keys(), "expected M1, M2, M3")
    for mid, group in GROUPS.items():
        require(links[mid].group in (None, group), "unexpected group")
    fixtures = tuple(
        replace(base, joint=replace(base.joint, delta=Pose.rotation(AXIS, angle)))
        for angle in degrees
    )
    requests = tuple(pose.plan(f)[0] for f in fixtures)
    key = pose.digest(("C2-L1/1", "local", AXIS, "deg", "mm", asdict(base), degrees, requests))
    return key, degrees, fixtures


def evaluate(base, angles):
    key, _, fixtures = _request(base, angles)
    return Samples(key, tuple(pose.evaluate(f) for f in fixtures))


def summary(samples, current, angles):
    """Compare local C.1 evidence against a separately supplied current request."""
    key, degrees, fixtures = _request(current, angles)
    matching = samples.key == key and len(samples.answers) == len(fixtures)
    rows, conflicts = [], []
    fresh = matching
    for index, (angle, fixture) in enumerate(zip(degrees, fixtures)):
        view = pose.summary(samples.answers[index], fixture) if matching else None
        current_pose = bool(view and view["freshness"] == "current")
        fresh &= current_pose
        for pair in pose.plan(fixture)[1]:
            item = view["pairs"][pair] if current_pose else {}
            status = item.get("modelStatus", "unknown")
            reason = item.get("reason") if current_pose else "stale sample request or evidence"
            if status == "unknown" and not reason:
                reason = item["evidence"]["reasons"] or "unresolved static result"
            center = item["pose"].t if item.get("pose") else None
            row = dict(index=index, angleDeg=angle, pair=pair, centerMm=center,
                       status=status, gapMm=item.get("g", {}).get("bounds"), reason=reason,
                       coverage="full" if status != "unknown" else "unknown",
                       freshness="current" if current_pose else "stale",
                       motion="unknown", realStatus="unknown")
            rows.append(row)
            if status == "penetration":
                conflicts.append(dict(index=index, angleDeg=angle, pair=pair))
    known = sum(row["status"] != "unknown" for row in rows)
    coverage = "unknown" if not known else "full" if known == len(rows) else "partial"
    return dict(key=samples.key, currentKey=key, anglesDeg=degrees, frame=current.joint.id,
                localAxis=AXIS, rows=rows, conflicts=conflicts, coverage=coverage,
                freshness="current" if fresh else "stale", motion="unknown", realStatus="unknown",
                allSamplesClear=fresh and bool(rows) and all(row["status"] == "clear" for row in rows))
