"""Common E fixture and the first isolated Blender stage."""
import json
from dataclasses import replace
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import bpy
from scripts.v2_09_b.codec import parse
from scripts.v2_09_c import pose
from scripts.v2_09_c.l2 import adaptive_mesh as mesh, adapter
from tests.v2_09_c.run_c2 import fixture

checks = []


def expect(label, wanted, got):
    checks.append(dict(check=label, expected=wanted, actual=got, passed=wanted == got))
    if wanted != got:
        raise AssertionError(checks[-1])


def save(name, value):
    with Path(name).open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)


def base():
    expect("Blender", ((5, 1, 2), "ec6e62d40fa9"), (bpy.app.version, bpy.app.build_hash.decode()))
    return replace(fixture(), obstacle=pose.Pose(t=(200, 0, 0)))


def cube(center):
    return [tuple((value + offset)/1000 for value, offset in zip(center, (x, y, z)))
            for z in (-2, 2) for x, y in ((-2, -2), (2, -2), (2, 2), (-2, 2))]


def geometry(record, target):
    doc = parse(record)
    proof = doc["proof"]
    expect("closed positive metric reader", [True, True, 1000, []],
           [proof["closed_edges"], proof["signed_mm3"] > 0, proof["k_mm_BU"], proof["unknown"]])
    vertices = mesh.shell_reader.derive(doc["inputs"])[1]
    center = vertices.mean(axis=0).tolist()
    size = (vertices.max(axis=0) - vertices.min(axis=0)).tolist()
    for label, wanted, got in (("center mm", target, center), ("size mm", (4, 4, 4), size)):
        expect(label, [round(x, 4) for x in wanted], [round(x, 4) for x in got])
    return dict(centerMm=center, sizeMm=size, mmSha=proof["mm_sha"], readerSha=doc["sha256"],
                matrix=doc["inputs"]["world_BU"], owner=doc["inputs"]["owner"])


def report(view):
    return {k: v for k, v in view.items() if k != "sweep"}


def create():
    f = base()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    data = bpy.data.meshes.new("E cube")
    quads = [(0,3,2,1), (4,5,6,7), (0,1,5,4), (1,2,6,5), (2,3,7,6), (3,0,4,7)]
    data.from_pydata(cube((0, 0, 0)), [], [face for a,b,c,d in quads for face in ((a,b,c),(a,c,d))])
    data.update()
    obj = bpy.data.objects.new("Obstacle", data)
    obj["b5_id"], obj["revision"], obj["source"] = adapter.ID, 1, adapter.SOURCE
    obj.location.x = .2
    scene.collection.objects.link(obj)
    for name, value in (("q", 2), ("epsilon", .03)):
        try:
            mesh.evaluate(replace(f, **{name: value}))
        except ValueError as exc:
            expect("reject "+name, "threshold mismatch", str(exc))
        else:
            raise AssertionError(name)
    series = mesh.evaluate(f)
    view = mesh.publish(f, series)
    expect("A publication", "current", view["status"])
    sweep = view["sweep"]
    expect("A angles", [-30, 30], sweep["anglesDeg"])
    expect("A endpoints", ["clear", "clear"], [r["status"] for r in sweep["rows"]])
    expect("A interval", ["pruned"], [i["stop"] for i in sweep["intervals"]])
    expect("A extra control", "clear", view["control"]["modelStatus"])
    geo = geometry(series["data"]["reader"], (200, 0, 0))
    bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd()/"far.blend"))
    save("far.json", dict(series=series, checks=checks, geometry=geo, publication=report(view)))


if __name__ == "__main__":
    create()
