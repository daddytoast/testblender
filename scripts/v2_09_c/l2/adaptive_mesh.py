"""Synchronous E sweep. The placeholder obstacle only belongs to the C plan."""
from dataclasses import asdict, replace
from math import isfinite

from scripts.v2_09_b import bridge5, clearance4 as static, shell_reader, snapshot
from scripts.v2_09_b.codec import parse
from scripts.v2_09_b.frames import Pose, require
from scripts.v2_09_b.shapes import Box
from scripts.v2_09_c import adaptive, pose, sampling
from scripts.v2_09_c.l2 import adapter

VERSION = "C2-L2/1"
SPEC = adaptive.Sweep()


def plan_key(base):
    require((base.q, base.epsilon) == (1, .02), "threshold mismatch")
    require(base.assembly == "assembly:E" and base.selection == (pose.M3,)
            and base.obstacle == Pose(t=(200, 0, 0)), "outside E")
    sampling._request(base, (0,))
    return pose.digest((VERSION, adaptive.request(base, SPEC)))


def read_scene():
    obj = adapter.obstacle()
    record = shell_reader.read(obj, adapter.ID, scene=adapter.SCENE, basis=Pose(),
                               kind="positive", source=adapter.SOURCE, revision=obj["revision"])
    doc = shell_reader.unpack(record)
    inputs, proof = doc["inputs"], doc["proof"]
    require(inputs["system"] == "METRIC" and inputs["scale"] == 1 and
            proof["closed_edges"] and proof["signed_mm3"] > 0 and not proof["unknown"],
            "expected closed positive metric mesh")
    return record


def live_at(base, angle, record):
    delta = Pose.rotation(sampling.AXIS, angle)
    fixture = replace(base, joint=replace(base.joint, delta=delta))
    request, expected = pose.plan(fixture)
    signature, module, world, _, _, revisions = expected[adapter.KEY]
    require(world is not None and tuple(module.size) == (4, 4, 4), "invalid M3")
    c = snapshot.encode(dict(key=adapter.KEY, revision=fixture.rev, revisions=revisions,
                             query_sha=request, pair_sha=signature))
    wall = bridge5.stand(record, "material")
    body = static.Stand((("inst:C2.M3", module.rev), "region", "whole"), "local:body",
                        "fixed", fixture.source, Box(module.size), world)
    frame = bridge5.Registration(
        ("frame:function", 1), "E C2 shared XYZ datum in mm", adapter.SCENE, "METRIC", 1.0,
        ((("inst:"+adapter.ID, 1), "positive", adapter.SOURCE),), None, None,
        ((body.key, snapshot.digest(asdict(body))),), basis_BU=Pose(), world_from_graph_mm=Pose())
    query = static.Query(("check:C2L2", 1), (body,), (wall,), q_clearance=base.q, epsilon=base.epsilon)
    return adapter.Live(c, query, (record,), frame)


def row_at(angle, live, result):
    doc = parse(result)
    require(doc["threshold"] == dict(q_clearance=1, epsilon=.02)
            and doc["algorithm"] == "static/2" and doc["version"] == static.VERSION
            and snapshot.encode(doc["inputs"]) == snapshot.encode(asdict(live.query)),
            "unexpected static inputs")
    pair, = doc["pairs"]
    raw = pair["raw"]
    status, gap = raw["modelStatus"], raw["g"]["bounds"]
    if gap is not None:
        require(len(gap) == 2 and all(map(isfinite, gap)) and 0 <= gap[0] <= gap[1], "gap")
    require(status != "clear" or gap is not None, "missing clear bounds")
    return dict(angleDeg=angle, pair=adapter.KEY, centerMm=live.query.first[0].pose.t,
                status=status, assessment=status, gapMm=gap, observedGapMm=gap, basis="static/2",
                reason=pair["reasons"] if status == "unknown" else None, **adapter.SCOPE)


def evaluate(base):
    key = plan_key(base)
    record = read_scene()
    evidence = []

    def sample(angle):
        live = live_at(base, angle, record)
        old = adapter.export(live)
        evidence.append(dict(angle=angle, c=old.c, result=old.result, proof=old.proof,
                             frame=snapshot.encode(asdict(old.registration))))
        return [row_at(angle, live, old.result)]

    sweep = adaptive.partition_sweep(base, SPEC, sample, obstacle_known=True)
    if 0 not in sweep["data"]["anglesDeg"]:
        sample(0.)
    data = dict(version=VERSION, plan=key, reader=record, evidence=evidence, sweep=sweep)
    return dict(data=data, sha256=pose.digest(data))


def validate_series(base, data, reader):
    """Replay the queue against stored rows, without repeating static calculations."""
    entries = iter(data["evidence"])

    def replay(angle):
        entry = next(entries)
        live = live_at(base, angle, reader)
        require(entry["angle"] == angle and entry["c"] == live.c, "pose order or C plan")
        require(entry["frame"] == snapshot.encode(asdict(live.registration)), "frame mismatch")
        proof = parse(entry["proof"])
        signature = proof.pop("sha256")
        require(signature == snapshot.digest(proof) and proof == parse(snapshot.encode(dict(
            version="2.09-B.5/2", links=bridge5.bind(live.query, live.records, live.registration),
            static_sha=snapshot.digest(parse(entry["result"])), registration=asdict(live.registration),
            frame_sha=snapshot.digest(asdict(live.registration))))), "proof mismatch")
        return [row_at(angle, live, entry["result"])]

    replayed = adaptive.partition_sweep(base, SPEC, replay, obstacle_known=True)
    if 0 not in replayed["data"]["anglesDeg"]:
        replay(0.)
    require(next(entries, None) is None and pose.digest(replayed) == pose.digest(data["sweep"]),
            "inconsistent sweep")
    return replayed["data"]


def publish(base, series):
    """Always capture the current reader independently, including after reopening."""
    key = plan_key(base)
    hidden = dict(status="stale", c="stale", b5="stale", sweep=None, control=None,
                  bridgeChecks=0, verifiedRecords=0, **adapter.SCOPE)
    try:
        reader = read_scene()
        data = series["data"]
        require(data["version"] == VERSION and pose.digest(data) == series["sha256"], "series digest")
        hidden["c"] = "current" if key == data["plan"] else "stale"
        entry = next(e for e in data["evidence"] if e["angle"] == 0)
        old = adapter.Evidence(entry["c"], entry["result"], entry["proof"], (data["reader"],),
                               bridge5.registration_loads(entry["frame"]))
        live = live_at(base, 0., reader)
        control = adapter.check(old, live)
        hidden.update(bridgeChecks=1, b5=control["b5"])
        require(control["status"] == hidden["c"] == "current" and reader == data["reader"],
                "changed C plan or Blender mesh")
        sweep = validate_series(base, data, reader)
        return dict(hidden, status="current", sweep=sweep, control=control,
                    verifiedRecords=len(data["evidence"]))
    except (ValueError, KeyError, TypeError, StopIteration, IndexError) as exc:
        return dict(hidden, reason=str(exc))
