"""Adaptive static sampling of E. Interval labels guide sampling only."""
from dataclasses import asdict, dataclass
from math import hypot, radians
from itertools import product
import heapq
from scripts.v2_09_b.frames import number, require
from scripts.v2_09_c import pose, sampling

VERSION = "C2-L1.2/1"


@dataclass(frozen=True)
class Sweep:
    start: float = -30
    end: float = 30
    resolution: float = 0.5
    budget: int = 64

    def __post_init__(self):
        require(-360 <= number(self.start) < number(self.end) <= 360
                and self.end-self.start <= 360, "ascending unwrapped arc up to one turn")
        require(1e-6 <= number(self.resolution) <= 360, "angular resolution in degrees")
        require(type(self.budget) is int and 2 <= self.budget <= 4096, "pose budget")


def request(base, spec):
    require(isinstance(spec, Sweep) and base.selection, "nonempty selection and Sweep required")
    number(base.q)
    number(base.epsilon)
    return pose.digest((VERSION, pose.VERSION, sampling.AXIS, "degrees", "mm",
                        asdict(base), asdict(spec)))


def _radius(base):
    """Farthest box corner in joint XY, before delta. A and obstacle are fixed."""
    groups, modules, links = pose.validate(base)
    a, b = groups[pose.A].base, groups[pose.B].base
    j, local = base.joint.frame, links[pose.M3].local
    if None in (a, b, j, local):
        return None
    transform = j.inverse().compose(a.inverse().compose(b)).compose(local)
    corners = product(*[(-v/2, v/2) for v in modules[pose.M3].size])
    return max(hypot(*transform.apply(c)[:2]) for c in corners)


def evaluate(base, spec=Sweep()):
    def box_rows(angle):
        evidence = sampling.evaluate(base, (angle,))
        view = sampling.summary(evidence, base, (angle,))
        require(view["freshness"] == "current", "invalid static evidence")
        # Retain static/2 verbatim. Identical positive-volume boxes overlap
        # even when triangulated topology is unresolved. No tolerance here.
        obstacle = base.placement.compose(base.obstacle) if base.placement and base.obstacle else None
        sizes = {m.id: tuple(m.size) for m in base.modules}
        for row in view["rows"]:
            pair = row["pair"]
            actual = evidence.answers[0].pairs[pair]["pose"]
            identical = (actual is not None and actual == obstacle
                         and sizes[pair[1]] == tuple(base.obstacle_size)
                         and min(sizes[pair[1]]) > 0)
            row["assessment"] = row["status"]
            row["observedGapMm"] = row["gapMm"]
            row["basis"] = "static/2"
            if identical and row["status"] == "unknown":
                row.update(assessment="penetration", observedGapMm=(0, 0),
                           basis="exact-identical-boxes")
        return view["rows"]

    return partition_sweep(base, spec, box_rows, obstacle_known=base.obstacle is not None)


def partition_sweep(base, spec, rows_at, *, obstacle_known):
    """Partition a fixed-axis sweep using one stationary obstacle provider."""
    key = request(base, spec)
    samples, queue, leaves = {}, [], []

    def sample(angle):
        samples[angle] = {r["pair"]: r for r in rows_at(angle)}

    lo, hi = float(spec.start), float(spec.end)
    sample(lo)
    sample(hi)
    radius = _radius(base)

    def partition(left, right):
        # Each interior point is within half the angular span of one endpoint.
        # Distance to a fixed set changes by at most the corner travel bound.
        labels = []
        pending = False
        for pair, a in samples[left].items():
            b = samples[right][pair]
            bound = None
            if pair[1] != pose.M3:
                label = "fixed" if a["assessment"] != "unknown" else "unknown"
            elif radius is None or a["centerMm"] is None or not obstacle_known:
                label = "unknown"
            else:
                if a["assessment"] == b["assessment"] == "clear":
                    travel = radius * radians(right-left) / 2
                    bound = min(a["observedGapMm"][0], b["observedGapMm"][0]) - travel
                if bound is not None and bound > base.q + base.epsilon + 1e-9:
                    label = "pruned"
                elif right-left <= spec.resolution:
                    label = "resolution"
                else:
                    label = "pending"
                    pending = True
            labels.append(dict(pair=pair, stop=label, estimatedLowerMm=bound))
        if pending:
            heapq.heappush(queue, (left-right, left, right, labels))
        else:
            leaves.append((left, right, labels))

    partition(lo, hi)
    while queue and len(samples) < spec.budget:
        _, left, right, _ = heapq.heappop(queue)
        mid = (left + right) / 2
        sample(mid)
        partition(left, mid)
        partition(mid, right)
    for _, left, right, labels in queue:
        for item in labels:
            if item["stop"] == "pending":
                item["stop"] = "budget"
        leaves.append((left, right, labels))

    rows = [dict(row, index=i) for i, angle in enumerate(sorted(samples))
            for row in samples[angle].values()]
    known = [r for r in rows if r["assessment"] != "unknown"]
    measured = [r for r in known if r["observedGapMm"] is not None]
    minimum = None
    if measured:
        winner = min(measured, key=lambda r: r["observedGapMm"][1])
        minimum = dict(angleDeg=winner["angleDeg"], pair=winner["pair"],
                       boundsMm=[min(r["observedGapMm"][0] for r in measured), winner["observedGapMm"][1]])
    intervals = []
    for left, right, labels in sorted(leaves):
        for label in labels:
            pair = label["pair"]
            ends = [samples[x][pair]["assessment"] for x in (left, right)]
            intervals.append(dict(startDeg=left, endDeg=right, **label, endpointStatus=ends,
                                  transition=("penetration" in ends and
                                              any(s in ("clear", "insufficient") for s in ends))))
    result = dict(key=key, spec=asdict(spec), anglesDeg=sorted(samples), poses=len(samples),
                  intervals=intervals, budgetExhausted=bool(queue), rows=rows,
                  assessmentCoverage="full" if len(known)==len(rows) else "partial" if known else "unknown",
                  coverage=("full" if all(r["status"]!="unknown" for r in rows) else
                            "partial" if any(r["status"]!="unknown" for r in rows) else "unknown"),
                  minimumObserved=minimum, conflicts=[r for r in rows if r["assessment"]=="penetration"],
                  allSamplesClear=bool(rows) and all(r["assessment"]=="clear" for r in rows),
                  motion="unknown", realStatus="unknown")
    require(request(base, spec)==key, "request changed during evaluation")
    return dict(data=result, sha256=pose.digest(result))


def summary(record, current, spec=Sweep()):
    """Only expose results matching a separately supplied request."""
    key = request(current, spec)
    try:
        data = record["data"]
        if pose.digest(data)==record["sha256"] and data["key"]==key:
            return dict(data, freshness="current")
    except (ValueError, KeyError, TypeError):
        pass
    return dict(freshness="stale", coverage="unknown", allSamplesClear=False,
                motion="unknown", realStatus="unknown", minimumObserved=None,
                conflicts=[], rows=[], intervals=[])
