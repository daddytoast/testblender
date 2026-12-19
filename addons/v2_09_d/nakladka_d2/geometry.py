"""Synthetic T01 dimensions in mm. The bundled B modules are copied at packaging."""
import hashlib
import json
import math

from dataclasses import replace

from .core import assembly, connections, records, templates
from .core.frames import Pose


def plain(diameter, length):
    values = {"D0": diameter, "L_tube": length}
    if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in values.values()):
        raise ValueError("Введите конечные положительные диаметр и длину в мм")
    digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    source = records.Source(("src:bench", 1), "D2/input", "D.2", digest)
    fields = tuple(
        records.Field(("field:"+key, 1), source.ref, key, key, str(value), value, "mm",
                      "E", (None, None), "plain", "Демонстрационный ввод D.2")
        for key, value in values.items()
    )
    template = records.Template(("tpl:D2", 1), "family:T01", "plain", ("local:body",),
                                (), source.ref, "D2/plain")
    item = records.Instance(("inst:D2", 1), template.ref, "synthetic", "plain",
                            tuple(f.ref for f in fields), (("local:body", None),), None)
    snapshot = records.Snapshot((source,), fields, (template,), (item,), ())
    return snapshot, item, templates.build(snapshot, item)


def dimensions(diameter, length, outer, height, nominal, depth, paired):
    snapshot, item, model = plain(diameter, length)
    shape = model.region("tube").shape
    parts = {"tube": (shape.radius, shape.length)}
    if not paired:
        return parts, None
    if not all(math.isfinite(x) and 0 < x < 3.4028234e38 for x in (outer, height, nominal, depth)):
        raise ValueError("Введите положительные конечные размеры втулки")
    if depth > min(length, height):
        raise ValueError("Глубина больше длины трубки или высоты втулки")
    if outer <= nominal:
        raise ValueError("Наружный диаметр втулки должен превышать номинал")
    source = snapshot.sources[0].ref
    tube = assembly.local_node(snapshot, item)
    ports = tuple(replace(p, series="E", allowed=True, nominal=diameter, nominal_source=source)
                  for p in tube.ports)
    tube = replace(tube, ports=ports)
    port = connections.Port("in", "sleeve", source, face=connections.frame(connections.X, source),
                            series="E", allowed=True, nominal=nominal, nominal_source=source)
    sleeve = assembly.Node(("inst:sleeve", 1), "rig", (connections.BODY,), (port,), (), source)
    settings = connections.Settings("face", depth, 0, 0, 0, 0, 0, tube_model="plane")
    pins = ((tube.owner, "port", "end"), (sleeve.owner, "port", "in"))
    link = connections.Link(("edge:D2", 1), tube.owner, sleeve.owner, source, settings,
                            mode="declared", pins=pins)
    graph = assembly.Assembly(snapshot, (tube, sleeve), (link,), (tube.owner, sleeve.owner),
                              anchors=(assembly.Anchor(tube.owner, Pose(), True, source),))
    result = assembly.solve(graph)
    if result.status != "unique":
        reasons = [reason for failure in result.excluded for reason in failure.reasons]
        if diameter != nominal:
            raise ValueError("Диаметр трубки и номинал порта должны совпадать")
        raise ValueError("B.3: " + ", ".join(reasons or [result.status]))
    connection, = result.chosen.connections
    if connection.depth.status != "defined":
        raise ValueError("B.3: " + connection.depth.reason)
    placement = next(p.world for p in result.chosen.positions if p.owner == sleeve.owner)
    if placement is None or placement.R != Pose().R or placement.t[:2] != (0, 0):
        raise ValueError("B.3: нет прямого соосного стыка")
    parts["sleeve"] = (outer/2, height)
    return parts, placement.t[2]


def cylinder(radius_mm, length_mm, mm_per_unit):
    radius = radius_mm / mm_per_unit
    bottom, top = 0, length_mm / mm_per_unit
    if not all(1e-37 <= size <= 3e38 for size in (radius, top-bottom)):
        raise ValueError("Размеры выходят за диапазон координат Blender")
    count = 128
    angles = [math.tau*i/count for i in range(count)]
    vertices = [(radius*math.cos(a), radius*math.sin(a), z) for z in (bottom, top) for a in angles]
    faces = [tuple(reversed(range(count))), tuple(range(count, 2*count))]
    for i in range(count):
        j = (i+1) % count
        faces.append((i, j, j+count, i+count))
    return vertices, faces
