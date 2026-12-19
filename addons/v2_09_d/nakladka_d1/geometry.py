"""Synthetic T01 dimensions in mm. The bundled B modules are copied at packaging."""
import hashlib
import json
import math

from .core import records, templates


def plain(diameter, length):
    values = {"D0": diameter, "L_tube": length}
    if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in values.values()):
        raise ValueError("Введите конечные положительные диаметр и длину в мм")
    digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    source = records.Source(("src:D1", 1), "D1/input", "D.1", digest)
    fields = tuple(
        records.Field(("field:"+key, 1), source.ref, key, key, str(value), value, "mm",
                      "E", (None, None), "plain", "Демонстрационный ввод D.1")
        for key, value in values.items()
    )
    template = records.Template(("tpl:D1", 1), "family:T01", "plain", ("local:body",),
                                (), source.ref, "D1/plain")
    item = records.Instance(("inst:D1", 1), template.ref, "synthetic", "plain",
                            tuple(f.ref for f in fields), (("local:body", None),), None)
    snapshot = records.Snapshot((source,), fields, (template,), (item,), ())
    return templates.build(snapshot, item)


def cylinder(model, mm_per_unit):
    shape = model.region("tube").shape
    radius = shape.radius / mm_per_unit
    bottom, top = (port.face.t[2] / mm_per_unit for port in model.ports)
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
