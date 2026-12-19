"""C1-L2. One M3 stand and one explicitly registered Blender reader."""
from dataclasses import asdict, dataclass

import bpy
from scripts.v2_09_b import bridge5, clearance4 as static, shell_reader, snapshot
from scripts.v2_09_b.codec import parse
from scripts.v2_09_b.frames import Pose, require
from scripts.v2_09_b.shapes import Box
from scripts.v2_09_c import pose

SCENE = ("scene:function", 1)
ID = "C1Obstacle"
SOURCE = "E C1 positive cube"
KEY = ("assembly:E", pose.M3, pose.OBS)
SCOPE = dict(motion="unknown", realStatus="unknown")


@dataclass(frozen=True)
class Live:
    c: str
    query: static.Query | None
    records: tuple
    registration: bridge5.Registration | None
    reason: str | None = None


@dataclass(frozen=True)
class Evidence:
    c: str
    result: str
    proof: str
    records: tuple
    registration: bridge5.Registration


def obstacle():
    bpy.context.view_layer.update()
    objects = [o for o in bpy.context.scene.objects if o.get("b5_id") == ID]
    require(objects, "missing obstacle ID")
    require(len(objects) == 1, "duplicate obstacle ID")
    obj = objects[0]
    require(obj.type == "MESH" and not obj.modifiers and obj.get("revision") == 1
            and obj.get("source") == SOURCE, "unexpected obstacle provenance")
    return obj


def capture(f):
    request, expected = pose.plan(f)
    require(tuple(expected) == (KEY,) and (f.q, f.epsilon) == (2, .02), "outside E")
    signature, module, world, _, _, revisions = expected[KEY]
    c = snapshot.encode(dict(key=KEY, revision=f.rev, revisions=revisions,
                             query_sha=request, pair_sha=signature))
    if world is None:
        link = next(b for b in f.bindings if b.module == module.id)
        reason = "unknown binding" if not link.group or not link.local else "unknown frame"
        return Live(c, None, (), None, reason)
    obj = obstacle()
    record = shell_reader.read(obj, ID, scene=SCENE, basis=Pose(), kind="positive",
                               source=SOURCE, revision=obj["revision"])
    wall = bridge5.stand(record, "material")
    body = static.Stand((("inst:C1.M3", module.rev), "region", "whole"), "local:body",
                        "fixed", f.source, Box(module.size), world)
    frame = bridge5.Registration(
        ("frame:function", 1), "E C1 shared XYZ datum in mm", SCENE, "METRIC", 1.0,
        ((("inst:"+ID, 1), "positive", SOURCE),), None, None,
        ((body.key, snapshot.digest(asdict(body))),), basis_BU=Pose(), world_from_graph_mm=Pose())
    query = static.Query(("check:C1L2", 1), (body,), (wall,), q_clearance=f.q, epsilon=f.epsilon)
    return Live(c, query, (record,), frame)


def export(live):
    require(live.query is not None, live.reason or "missing query")
    result, proof = bridge5.export(live.query, live.records, live.registration)
    return Evidence(live.c, result, proof, live.records, live.registration)


def check(old, live):
    """The C fingerprint describes the plan. B also checks the actual scene."""
    if live.reason and live.query is None:
        return dict(**SCOPE, c="stale" if old.c != live.c else "unknown", b5="not_run",
                    status="unknown", modelStatus="unknown", expected=[KEY], reason=live.reason)
    require(live.query is not None, "missing current query")
    require(live.records and all(live.records), "missing current records")
    require(live.registration is not None, "missing current registration")
    b = bridge5.check(old.result, old.proof, old.records, live.query, old.registration,
                      current_records=live.records, current_registration=live.registration)
    c = "current" if old.c == live.c else "stale"
    fresh = c == b == "current"
    pair = parse(old.result)["pairs"][0]
    return dict(**SCOPE, c=c, b5=b, status="current" if fresh else "stale",
                modelStatus=pair["raw"]["modelStatus"] if fresh else "unknown")
