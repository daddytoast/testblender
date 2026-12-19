"""C1-L1. One pose of a two-group synthetic fixture, in mm."""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from collections.abc import Mapping
from types import MappingProxyType
from weakref import WeakKeyDictionary

from scripts.v2_09_b import clearance4 as static
from scripts.v2_09_b.frames import Pose, require
from scripts.v2_09_b.records import check_id
from scripts.v2_09_b.shapes import Box

A, B = "group:A", "group:B"
M1, M2, M3 = "module:M1", "module:M2", "module:M3"
OBS = "obstacle:E"
VERSION = ("C1-L1/1", static.ENGINE, static.VERSION)


@dataclass(frozen=True)
class Group:
    id: str
    base: Pose | None
    rev: int = 1


@dataclass(frozen=True)
class Joint:
    id: str
    frame: Pose | None
    delta: Pose | None
    limits: tuple | None
    rev: int = 1


@dataclass(frozen=True)
class Module:
    id: str
    size: tuple
    rev: int = 1
    label: str = ""

    def copy_as(self, new_id):
        check_id(new_id, "module")
        require(new_id != self.id, "duplicate ID")
        return replace(self, id=new_id, rev=1)


@dataclass(frozen=True)
class Binding:
    module: str
    group: str | None
    local: Pose | None
    rev: int = 1


@dataclass(frozen=True)
class Fixture:
    groups: tuple[Group, ...]
    modules: tuple[Module, ...]
    bindings: tuple[Binding, ...]
    joint: Joint
    placement: Pose | None
    obstacle: Pose | None
    obstacle_size: tuple
    selection: tuple[str, ...]
    rigid: tuple[tuple[str, str], ...] = ()
    assembly: str = "assembly:E"
    source: str = "E C1"
    rev: int = 1
    placement_rev: int = 1
    obstacle_rev: int = 1
    q: float = 2
    epsilon: float = .02


def validate(f):
    check_id(f.assembly, "assembly")
    require(f.source.strip() and f.joint.id == "joint:AB", "source or joint")
    require(0 <= f.epsilon < f.q, "threshold")
    for rev in (f.rev, f.placement_rev, f.obstacle_rev, f.joint.rev,
                *(x.rev for x in f.groups + f.modules + f.bindings)):
        require(type(rev) is int and rev > 0, "revision")
    groups = {g.id: g for g in f.groups}
    modules = {m.id: m for m in f.modules}
    require(len(groups) == len(f.groups) and len(modules) == len(f.modules), "duplicate ID")
    require(groups.keys() == {A, B}, "group IDs")
    for m in f.modules:
        check_id(m.id, "module")
        Box(m.size)
    Box(f.obstacle_size)
    links = {}
    edges = list(f.rigid)
    for link in f.bindings:
        require(link.module in modules and (link.group is None or link.group in groups), "dangling binding")
        require(link.module not in links, "two bindings")
        links[link.module] = link
        if link.group is not None:
            edges.append((link.group, link.module))
    require(links.keys() == modules.keys(), "missing binding")
    graph = {k: set() for k in groups | modules}
    for x, y in edges:
        require(x in graph and y in graph, "dangling edge")
        graph[x].add(y)
        graph[y].add(x)
    seen, todo = set(), [A]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(graph[node])
    require(B not in seen, "rigid A-B path")
    require(not f.rigid, "additional rigid constraint outside L1")
    require(len(set(f.selection)) == len(f.selection) and set(f.selection) <= modules.keys(),
            "invalid selection")
    return groups, modules, links


def group_poses(f, groups):
    a, b = groups[A].base, groups[B].base
    j, d = f.joint.frame, f.joint.delta
    wa = f.placement.compose(a) if f.placement and a else None
    if None in (wa, b, j, d):
        return {A: wa, B: None}
    ab = a.inverse().compose(b)
    return {A: wa, B: wa.compose(j).compose(d).compose(j.inverse()).compose(ab)}


def digest(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode()).hexdigest()


def plan(f):
    groups, modules, links = validate(f)
    poses = group_poses(f, groups)
    obstacle = f.placement.compose(f.obstacle) if f.placement and f.obstacle else None
    expected = {}
    for mid in sorted(f.selection):
        key = (f.assembly, mid, OBS)
        m, link = modules[mid], links[mid]
        group = poses.get(link.group)
        pose = group.compose(link.local) if group and link.local else None
        frames = [asdict(groups[A])] if link.group else []
        if link.group == B:
            frames.extend((asdict(groups[B]), asdict(f.joint)))
        revisions = dict(module=m.rev, binding=link.rev, obstacle=f.obstacle_rev,
                         placement=f.placement_rev, frames=[x["rev"] for x in frames])
        dependencies = dict(version=VERSION, key=key, source=f.source, threshold=(f.q, f.epsilon),
                            placement=(f.placement_rev, asdict(f.placement) if f.placement else None), frames=frames,
                            binding=asdict(link), module=(m.rev, m.size),
                            obstacle=(f.obstacle_rev, asdict(f.obstacle) if f.obstacle else None, f.obstacle_size))
        reason = None
        if not link.group or not link.local:
            reason = "unknown binding"
        elif not pose or not obstacle:
            reason = "unknown frame"
        expected[key] = (digest(dependencies), m, pose, obstacle, reason, revisions)
    request = digest((VERSION, f.assembly, f.rev, f.source, f.q, f.epsilon,
                      [(k, v[0]) for k, v in expected.items()]))
    return request, expected


def _tree(value, frozen=False):
    """Own all containers. Return detached dictionaries for presentation."""
    if isinstance(value, Mapping):
        data = {k: _tree(v, frozen) for k, v in value.items()}
        return MappingProxyType(data) if frozen else data
    if isinstance(value, (tuple, list)):
        return tuple(_tree(v, frozen) for v in value)
    if isinstance(value, Pose):
        return Pose(value.R, value.t)
    return value


# Only locally evaluated objects have an independent reference. No wire trust in L1.
_issued = WeakKeyDictionary()


@dataclass(frozen=True, eq=False)
class Answer:
    revision: int
    sha: str
    pairs: Mapping
    motion: str = "unknown"
    realStatus: str = "unknown"

    def __post_init__(self):
        object.__setattr__(self, "pairs", _tree(self.pairs, frozen=True))


def _integrity(answer):
    # JSON arrays preserve tuple key boundaries. Each row includes its dependency SHA.
    hashes = []
    for key, row in sorted(answer.pairs.items()):
        data = _tree(row)
        if data["pose"] is not None:
            data["pose"] = asdict(data["pose"])
        hashes.append((key, digest((key, data))))
    return digest((answer.revision, answer.sha, answer.motion, answer.realStatus, hashes))


def _consistent(row):
    if row["reason"] is not None:
        return row["modelStatus"] == "unknown" and "evidence" not in row
    raw = row["evidence"]["raw"]
    if any(row[k] != value for k, value in raw.items()):
        return False
    bounds = raw["g"]["bounds"]
    if bounds is not None and not (0 <= bounds[0] <= bounds[1]):
        return False
    return raw["modelStatus"] == static.classify(bounds, raw["relation"], *row["threshold"])


def _intact(answer):
    if type(answer) is not Answer or answer not in _issued:
        return False
    try:
        return (_integrity(answer) == _issued[answer]
                and all(_consistent(row) for row in answer.pairs.values()))
    except (AttributeError, KeyError, TypeError, IndexError, ValueError):
        return False


def evaluate(f):
    request, expected = plan(f)
    pairs = {}
    for key, (sha, m, pose, obstacle, reason, revisions) in expected.items():
        row = dict(sha=sha, reason=reason, modelStatus="unknown", motion="unknown",
                   realStatus="unknown", threshold=(f.q, f.epsilon), pose=pose, revisions=revisions)
        if not reason:
            def stand(name, rev, size, world):
                return static.Stand((("inst:" + name, rev), "region", name), "local:body",
                                    "fixed", f.source, Box(size), world)
            a = stand("module." + m.id.split(":")[1], m.rev, m.size, pose)
            b = stand("obstacle.E", f.obstacle_rev, f.obstacle_size, obstacle)
            query = static.Query(("check:C1", f.rev), (a,), (b,), q_clearance=f.q, epsilon=f.epsilon)
            result = static.calculate(query)
            pair = result["pairs"][0]
            row.update(pair["raw"], evidence=pair)
        pairs[key] = row
    answer = Answer(f.rev, request, pairs)
    require(all(_consistent(row) for row in answer.pairs.values()), "inconsistent static result")
    _issued[answer] = _integrity(answer)
    return answer


def summary(answer, current):
    if not _intact(answer):
        return dict(request="rejected", freshness="invalid", coverage="unknown",
                    geometry="unknown", pairs={}, conflicts=[], motion="unknown", realStatus="unknown")
    sha, expected = plan(current)
    fresh = sha == answer.sha and current.rev == answer.revision and expected.keys() == answer.pairs.keys()
    rows = {}
    for key, (signature, *_) in expected.items():
        old = answer.pairs.get(key)
        ok = old is not None and old["sha"] == signature
        fresh &= ok
        rows[key] = dict(_tree(old), freshness="current") if ok else dict(
            modelStatus="unknown", freshness="stale", reason="missing or changed dependencies",
            motion="unknown", realStatus="unknown")
    known = [r["modelStatus"] for r in rows.values() if r["modelStatus"] != "unknown"]
    coverage = "unknown" if not known else "full" if len(known) == len(rows) else "partial"
    geometry = next((s for s in ("penetration", "contact", "insufficient") if s in known), "unknown")
    if fresh and coverage == "full" and set(known) == {"clear"}:
        geometry = "clear"
    return dict(request="evaluated" if expected else "empty", coverage=coverage,
                freshness="current" if fresh else "stale", geometry=geometry, pairs=rows,
                conflicts=[k for k, r in rows.items() if r["modelStatus"] == "penetration"],
                motion="unknown", realStatus="unknown")


def receive(previous, candidate, current):
    for answer in (candidate, previous):
        if answer is not None and summary(answer, current)["freshness"] == "current":
            return answer
    return None


@dataclass(frozen=True)
class FrameInput:
    version: str
    source: str
    unit: str
    basis_BU: Pose
    world_from_graph_mm: Pose


def mixed_preflight(*, current=None, current_records=None, current_registration=None, trusted_source=None):
    """Only screen declarations. No mixed pairs are evaluated in L1."""
    require(isinstance(current, Fixture), "missing current")
    require(isinstance(current_records, tuple) and current_records and all(current_records), "missing current records")
    r = current_registration
    require(isinstance(r, FrameInput), "missing current registration")
    require(r.version == "frame/1" and r.unit == "mm" and r.source.strip()
            and r.source == trusted_source, "untrusted frame")
    require(r.basis_BU == Pose() and r.world_from_graph_mm == Pose(), "frame alignment")
    return "requires B.5 in L2"


def component_evidence(f, neck_mm, button_mm):
    """No clamp assignment or finger envelope in the single-pose fixture."""
    return dict(R01=dict(neck_mm=neck_mm, limits=None, clamp=None),
                L01=dict(button_mm=button_mm, finger_access="unknown"),
                motion="unknown", realStatus="unknown")
