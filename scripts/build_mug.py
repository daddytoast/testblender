"""Paste into Blender's Text Editor and click Run Script.

To generate builds/mug.blend from the repository root:
blender -b -t 2 --python-exit-code 1 --python scripts/build_mug.py
"""

import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Quaternion


def make_mesh(name, vertices, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    topology = bmesh.new()
    topology.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(topology, faces=list(topology.faces))
    topology.to_mesh(mesh)
    topology.free()
    for face in mesh.polygons:
        face.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def ring_surface(name, rings):
    sides = len(rings[0])
    faces = []
    for ring in range(len(rings) - 1):
        for side in range(sides):
            following = (side + 1) % sides
            faces.append((
                ring * sides + side,
                ring * sides + following,
                (ring + 1) * sides + following,
                (ring + 1) * sides + side,
            ))
    faces.append(tuple(reversed(range(sides))))
    faces.append(tuple(range((len(rings) - 1) * sides, len(rings) * sides)))
    return make_mesh(name, [point for ring in rings for point in ring], faces)


def body():
    # Radius and height in millimeters, from underside to interior floor.
    profile = [
        (32, 1.6), (34, 1.6), (35, 0.4), (36, 0), (37.5, 0),
        (38.5, 0.5), (39, 1.5), (39.5, 3.5), (40, 8), (40.5, 16),
        (41, 33), (41.4, 54), (41.8, 75), (42, 88),
    ]
    profile.extend(
        (40 + 2 * math.cos(angle), 88 + 2 * math.sin(angle))
        for angle in (math.pi * step / 12 for step in range(1, 13))
    )
    profile.extend([
        (37.8, 75), (37.4, 54), (37, 33), (36.5, 17), (36.1, 11),
        (35.5, 8.7), (34.3, 7), (32.5, 6), (30, 5.8),
    ])
    angles = [math.tau * step / 160 for step in range(160)]
    return ring_surface("Кружка", [
        [(radius * math.cos(a), radius * math.sin(a), height) for a in angles]
        for radius, height in profile
    ])


def handle():
    rings = []
    for step in range(73):
        angle = math.radians(-90 + 180 * step / 72)
        x, z = math.cos(angle), math.sin(angle)
        ring = []
        for side in range(40):
            section = math.tau * side / 40
            offset = 6.2 * math.cos(section)
            ring.append((39.4 + (26.6 + offset) * x, 7 * math.sin(section),
                         48 + (30 + offset) * z))
        rings.append(ring)
    return ring_surface("Ручка", rings)


def verify_mesh(mesh):
    topology = bmesh.new()
    topology.from_mesh(mesh)
    assert all(edge.is_manifold and edge.is_contiguous for edge in topology.edges)
    remaining = set(topology.verts)
    frontier = [remaining.pop()]
    while frontier:
        vertex = frontier.pop()
        for edge in vertex.link_edges:
            neighbor = edge.other_vert(vertex)
            if neighbor in remaining:
                remaining.remove(neighbor)
                frontier.append(neighbor)
    assert not remaining, "The mug must be a single connected mesh"
    assert topology.calc_volume(signed=True) > 0
    topology.free()


def main(output=None):
    if output is not None:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    scene.unit_settings.length_unit = "MILLIMETERS"

    mug = body()
    grip = handle()
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = mug
    mug.select_set(True)
    union = mug.modifiers.new("Соединение с ручкой", "BOOLEAN")
    union.operation = "UNION"
    union.solver = "EXACT"
    union.object = grip
    bpy.ops.object.modifier_apply(modifier=union.name)
    grip_mesh = grip.data
    bpy.data.objects.remove(grip, do_unlink=True)
    bpy.data.meshes.remove(grip_mesh)
    verify_mesh(mug.data)
    assert all(abs(actual - expected) < 0.01
               for actual, expected in zip(mug.dimensions, (114.2, 84, 90)))

    glaze = bpy.data.materials.new("Бирюзовая глазурь")
    glaze.diffuse_color = (0.025, 0.28, 0.25, 1)
    glaze.use_nodes = True
    shader = glaze.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = glaze.diffuse_color
    shader.inputs["Roughness"].default_value = 0.24
    mug.data.materials.clear()
    mug.data.materials.append(glaze)

    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active
                view.region_3d.view_rotation = Quaternion((0.81, 0.52, 0.15, 0.23)).normalized()
                view.region_3d.view_location = (13, 0, 45)
                view.region_3d.view_distance = 210
                view.overlay.show_overlays = False
                view.shading.color_type = "MATERIAL"
                view.clip_end = 2000

    if output is not None:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)


if __name__ == "__main__":
    script_path = globals().get("__file__")
    if bpy.app.background and script_path and Path(script_path).is_file():
        main(Path(script_path).resolve().parents[1] / "builds" / "mug.blend")
    else:
        main()
