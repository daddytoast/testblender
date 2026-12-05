# -*- coding: utf-8 -*-
"""Build and bake the Group 4 demonstration with Blender 5.1."""
from collections import Counter
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_group1_axis import build as build_axis
from build_group2_profile import build as build_profile
from build_group3_shell import build_all_groups, build_demo_object
from nodes_common import add_input, add_node, add_output, in_sock, link, new_group, out_sock


ROOT = Path(__file__).resolve().parents[1]
GROUP_NAME = "NK.4_Закладные"
WELD_MM = 0.01
SHELLS = ("Перед", "Зад")
SEAM = "nk4_weld"
REMOVE = "nk4_port"
PORT_INDEX = "nk4_port_index"
NORMAL = "Normal"
TANGENT = "nk4_tangent"
PART = "nk4_feature"
ATTACHMENT = "nk4_attachment"
CLAMP, MAGNET_FRONT, MAGNET_BACK, LONG_MALE, LONG_FEMALE, CUT_MALE, CUT_FEMALE = range(1, 8)
Z = Vector((0, 0, 1))


def named(tree, number, name, data_type):
    node = add_node(tree, "GeometryNodeInputNamedAttribute", number, name, -600, 0,
                    data_type=data_type)
    node.inputs["Name"].default_value = name
    return node


def stats(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        return sum(not edge.is_manifold for edge in bm.edges), bm.calc_volume(signed=True)
    finally:
        bm.free()


def recalculate_normals(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()


def build_inserts(templates, group_name=GROUP_NAME, *, world_space=False):
    """Assemble port-marked hosts and matching local-space inserts."""
    tree = new_group(group_name)
    tree.use_fake_user = True
    for name in (*SHELLS, "Точки_крепления"):
        add_input(tree, name, "NodeSocketGeometry")
    for name in SHELLS:
        add_output(tree, name + "_с_закладными", "NodeSocketGeometry")
    add_output(tree, "Провер_ВСЕ_OK", "NodeSocketBool")
    add_output(tree, "Провер_Отчёт", "NodeSocketString")

    gin = tree.nodes.new("NodeGroupInput")
    gin.location = (-1050, 150)
    gout = tree.nodes.new("NodeGroupOutput")
    gout.location = (1700, 150)
    checks, switches = [], []
    for side, (name, template) in enumerate(zip(SHELLS, templates)):
        y = 1100 - side * 1800

        def node(kind, number, label, x, dy=0, **properties):
            return add_node(tree, kind, f"4.{side}.{number}", label, x, y + dy, **properties)

        port = named(tree, f"4.{side}.01", REMOVE, "BOOLEAN")
        port.location.y = y
        delete = node("GeometryNodeDeleteGeometry", "02", "Открыть только грани порта",
                      -330, domain="FACE", mode="ALL")
        tree.links.new(gin.outputs[name], delete.inputs["Geometry"])
        link(tree, port, "Attribute_Bool", delete, "Selection")

        source = node("GeometryNodeObjectInfo", "03", "Меши закладных",
                      -850, -230)
        source.inputs["Object"].default_value = template
        placed = source
        if not world_space:
            index = named(tree, f"4.{side}.04", PORT_INDEX, "INT")
            index.location.y = y - 490
            normal = named(tree, f"4.{side}.05", NORMAL, "FLOAT_VECTOR")
            normal.location.y = y - 750
            position = node("GeometryNodeInputPosition", "06", "Координата точки", -600, -980)

            tangent = named(tree, f"4.{side}.06b", TANGENT, "FLOAT_VECTOR")
            tangent.location.y = y - 1200
            samples = []
            fields = ((position, "Position"), (normal, "Attribute_Vector"), (tangent, "Attribute_Vector"))
            for i, (field, socket) in enumerate(fields):
                sample = node("GeometryNodeSampleIndex", f"07{i}", "Точка крепления",
                              -330, -250 - i * 270, data_type="FLOAT_VECTOR", domain="POINT")
                tree.links.new(gin.outputs["Точки_крепления"], sample.inputs["Geometry"])
                link(tree, index, "Attribute_Int", sample, "Index")
                link(tree, field, socket, sample, "Value_Vector")
                samples.append(sample)

            # Blender 5.1 uses Rotation sockets. The old Align Euler node also
            # aligns local Z to the supplied normal.
            align = node("FunctionNodeAlignRotationToVector", "08", "Ось Z → Normal",
                         -60, -500, axis="Z")
            link(tree, samples[1], "Value_Vector", align, "Vector")
            orient = node("FunctionNodeAlignRotationToVector", "08b", "Касательная вдоль детали",
                          150, -700, axis="Y", pivot_axis="Z")
            link(tree, align, "Rotation", orient, "Rotation")
            link(tree, samples[2], "Value_Vector", orient, "Vector")
            rotate = node("FunctionNodeRotateVector", "09", "Повернуть примитив", 150, -380)
            link(tree, orient, "Rotation", rotate, "Rotation")
            link(tree, position, "Position", rotate, "Vector")
            move = node("ShaderNodeVectorMath", "10", "Координаты на оболочке",
                        350, -200, operation="ADD")
            link(tree, rotate, "Vector", move, "Vector")
            link(tree, samples[0], "Value_Vector", move, "Vector_001")
            placed = node("GeometryNodeSetPosition", "11", "Установить примитив", 570, -200)
            link(tree, source, "Geometry", placed, "Geometry")
            link(tree, move, "Vector", placed, "Position")
        join = node("GeometryNodeJoinGeometry", "12", "Порт и примитив", 770)
        link(tree, delete, "Geometry", join, "Geometry")
        link(tree, placed, "Geometry", join, "Geometry")

        weld_flag = named(tree, f"4.{side}.13", SEAM, "BOOLEAN")
        weld_flag.location = (770, y - 240)
        weld = node("GeometryNodeMergeByDistance", "14", "Сварить два контура", 980)
        weld.inputs["Distance"].default_value = WELD_MM
        link(tree, join, "Geometry", weld, "Geometry")
        link(tree, weld_flag, "Attribute_Bool", weld, "Selection")

        neighbors = node("GeometryNodeInputMeshEdgeNeighbors", "15", "Грани на ребре", 1000, -230)
        invalid = node("FunctionNodeCompare", "16", "Число граней ≠ 2", 1180, -230,
                       data_type="INT", operation="NOT_EQUAL")
        link(tree, neighbors, "Face Count", invalid, "A_INT")
        in_sock(invalid, "B_INT").default_value = 2
        bad_edges = node("GeometryNodeSeparateGeometry", "17", "Незамкнутые рёбра", 1180, -480,
                         domain="EDGE")
        link(tree, weld, "Geometry", bad_edges, "Geometry")
        link(tree, invalid, "Result", bad_edges, "Selection")
        count = node("GeometryNodeAttributeDomainSize", "18", "Число дефектов", 1380, -470,
                     component="MESH")
        link(tree, bad_edges, "Selection", count, "Geometry")
        zero = node("FunctionNodeCompare", "19", "Нет дефектов", 1580, -450,
                    data_type="INT", operation="EQUAL")
        link(tree, count, "Edge Count", zero, "A_INT")
        in_sock(zero, "B_INT").default_value = 0
        checks.append(zero)

        switch = node("GeometryNodeSwitch", "20", "При ошибке: исходный меш", 1370)
        switch.input_type = "GEOMETRY"
        tree.links.new(gin.outputs[name], in_sock(switch, "False"))
        link(tree, weld, "Geometry", switch, "True")
        switches.append(switch)
        tree.links.new(out_sock(switch, "Output"), gout.inputs[name + "_с_закладными"])

    passed = add_node(tree, "FunctionNodeBooleanMath", "V4.1", "Обе половины", 1800, -450,
                      operation="AND")
    for i, check in enumerate(checks):
        link(tree, check, "Result", passed, ("Boolean", "Boolean_001")[i])
    for switch in switches:
        link(tree, passed, "Boolean", switch, "Switch")
    tree.links.new(out_sock(passed, "Boolean"), gout.inputs["Провер_ВСЕ_OK"])
    report = add_node(tree, "GeometryNodeSwitch", "V4.2", "Отчёт о сварке", 1900, -650)
    report.input_type = "STRING"
    in_sock(report, "True").default_value = "Сварка: 0 незамкнутых рёбер"
    in_sock(report, "False").default_value = "Дефект сварки: возвращён исходный меш"
    link(tree, passed, "Boolean", report, "Switch")
    tree.links.new(out_sock(report, "Output"), gout.inputs["Провер_Отчёт"])
    gout.location.x = 2180
    return tree


def mesh_object(name, vertices, faces, collection=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    (collection or bpy.context.collection).objects.link(obj)
    return obj


def attribute(mesh, name, data_type, domain, values):
    existing = mesh.attributes.get(name)
    if existing is not None:
        mesh.attributes.remove(existing)
    attr = mesh.attributes.new(name, data_type, domain)
    attr.data.foreach_set("vector" if data_type == "FLOAT_VECTOR" else "value", values)


def grouped_surface(shell_obj, name):
    """Read the actual evaluated mesh and sampling geometry from GN."""
    obj, _, master, _, _, g3 = shell_obj
    out = next(n for n in master.nodes if n.bl_idname == "NodeGroupOutput")
    source = g3.outputs[name]
    master.links.new(source, out.inputs["Geometry"])
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return bpy.data.meshes.new_from_object(evaluated)


def ordered_boundary(mesh, patch):
    """Directed perimeter, oriented like the removed faces."""
    boundary = set()
    for face in patch:
        vertices = list(mesh.polygons[face].vertices)
        for a, b in zip(vertices, vertices[1:] + vertices[:1]):
            if (b, a) in boundary:
                boundary.remove((b, a))
            else:
                boundary.add((a, b))
    successors = dict(boundary)
    if len(successors) != len(boundary):
        raise ValueError("Разветвлённый контур порта")
    start = min(successors)
    loop = [start]
    for _ in range(len(successors) - 1):
        loop.append(successors[loop[-1]])
    if len(set(loop)) != len(successors) or successors[loop[-1]] != start:
        raise ValueError("Порт должен иметь один замкнутый контур")
    return loop


def loft(loop, layers, rectangular_layers=1, pocket_offset=0):
    """An open patch from the host contour through a stack of closed profiles.

    A profile is (width, length, z). Equal width and length describe a
    circle on circular layers. The first layer is a rectangular pad.
    """
    base_angles = [math.atan2(v.y, v.x) % math.tau for v in loop]
    order = sorted(range(len(loop)), key=base_angles.__getitem__)
    if any(order[(i + 1) % len(order)] != (order[i] + 1) % len(order)
           for i in range(len(order))):
        raise ValueError("Контур порта не виден целиком из точки крепления")
    vertices = [loop[i] for i in order]
    faces = []
    angles = [base_angles[i] for i in order]
    # Add samples at corners of the pad and uniformly around the pilot bore.
    width, length, _ = layers[0]
    corner = math.atan2(length, width)
    extra = [corner, math.pi - corner, math.pi + corner, math.tau - corner]
    extra += [i * math.tau / 32 for i in range(32)]
    directions = [(a, i) for i, a in enumerate(angles)]
    directions.extend((a, None) for a in extra
                      if all(abs(math.remainder(a - b, math.tau)) > 0.002 for b in angles))
    directions.sort()
    directions = [value for i, value in enumerate(directions)
                  if i == 0 or value[0] - directions[i - 1][0] > 1e-6]
    size = len(directions)
    for layer, (w, length, z) in enumerate(layers):
        start = len(vertices)
        for angle, _ in directions:
            x, y = math.cos(angle), math.sin(angle)
            if layer < rectangular_layers:
                scale = 1 / max(abs(x) / (w / 2), abs(y) / (length / 2))
                x, y = x * scale, y * scale
            else:
                x, y = x * w / 2, y * length / 2 + pocket_offset
            vertices.append(Vector((x, y, z)))
        if layer == 0:
            indices = [i for i, (_, base) in enumerate(directions) if base is not None]
            for i, (a, b) in enumerate(zip(indices, indices[1:] + [indices[0] + size])):
                top = [start + j % size for j in range(a, b + 1)]
                faces.append(tuple([i, (i + 1) % len(indices), *reversed(top)]))
        else:
            for i in range(size):
                j = (i + 1) % size
                faces.append((start - size + i, start - size + j, start + j, start + i))
    faces.append(tuple(range(len(vertices) - size, len(vertices))))
    return vertices, faces


PROFILES = {
    CLAMP: [(14, 22, 4), (14, 22, 9.5), (11, 11, 9.5), (11, 11, 11),
            (4.2, 4.2, 11), (4.2, 4.2, 5.5)],
    MAGNET_FRONT: [(15, 25, 4.1), (15, 25, 7.1), (12, 12, 7.1), (12, 12, 8.6),
                   (10.2, 10.2, 8.6), (10.2, 10.2, 5.5)],
    MAGNET_BACK: [(15, 23, 3), (17, 17, 3.6), (11, 11, 10.6),
                  (9, 9, 10.6), (9, 9, 12.1), (4.2, 4.2, 12.1), (4.2, 4.2, 6.6)],
}


def nearest_port(mesh, bvh, factor, phi):
    low = min(v.co.z for v in mesh.vertices)
    high = max(v.co.z for v in mesh.vertices)
    height = low + (high - low) * factor
    ring = [v.co for v in mesh.vertices if abs(v.co.z - height) < 6]
    if not ring:
        raise ValueError("Нет профиля на заданной высоте")
    left, right = min(v.x for v in ring), max(v.x for v in ring)
    # This is refined by the radial ray. For the demo the axis has zero
    # frontal tilt. The axis's sagittal bend is recovered from seam vertices.
    seam = sorted(ring, key=lambda v: -abs(v.x - (left + right) / 2))[:6]
    origin = Vector(((left + right) / 2, sum(v.y for v in seam) / len(seam), height))
    phi = math.radians(phi)
    radial = Vector((math.cos(phi), math.sin(phi), 0))
    point, normal, face, _ = bvh.ray_cast(origin, radial)
    if face is None or normal.dot(radial) >= 0:
        raise ValueError(f"Внутренняя поверхность не найдена: Factor={factor}, φ={math.degrees(phi)}")
    return mesh.polygons[face].center.copy(), normal, [face], point


def standard_entries(side):
    entries = [(factor, (150, 210)[side], CLAMP) for factor in (0.25, 0.75)]
    for factor, angles in ((0.35, (30, 90)), (0.65, (90, 150))):
        entries.extend((factor, phi + 180 * side, (MAGNET_FRONT, MAGNET_BACK)[side])
                       for phi in angles)
    return entries


def mount_geometry(mesh, bvh, coords, factor, phi, geometry, joint):
    if isinstance(geometry, int):
        feature = geometry
        position, normal, port_faces, requested = nearest_port(mesh, bvh, factor, phi)
    else:
        feature, interface, _, inward, axis = geometry
        position, normal, face = port_under_pad(bvh, mesh, interface, inward, axis)
        port_faces = [face]
    boundary = ordered_boundary(mesh, port_faces)
    tangent = Z - normal * normal.dot(Z)
    if tangent.length < 1e-6:
        tangent = Vector((0, 1, 0)) - normal * normal.y
    tangent.normalize()
    rotation = Matrix((tangent.cross(normal), tangent, normal)).transposed().to_quaternion()
    inverse = rotation.inverted()
    perimeter = [coords[i] for i in boundary]
    local_loop = [inverse @ (p - position) for p in perimeter]
    if isinstance(geometry, int):
        patch, faces, base = insert_primitive(local_loop, feature)
        offset = inverse @ (requested - position)
        patch = [p - offset if i in base else p for i, p in enumerate(patch)]
        position = requested
    else:
        patch, faces, base = connector_primitive(local_loop, position, rotation, geometry, joint)
    return (feature, position, normal, tangent, rotation, patch, faces, base, port_faces, boundary)


def prepare_half(mesh, name, side, points, template_collection, materials, connectors,
                 *, cut=False, entries=None, joint=None):
    attr_faces = [False] * len(mesh.polygons)
    attr_verts = [False] * len(mesh.vertices)
    points_out, polygons, feature_ids, attachment_ids, indices, seam_flags = [], [], [], [], [], []
    coords = [v.co.copy() for v in mesh.vertices]
    bvh = BVHTree.FromPolygons(coords, [tuple(p.vertices) for p in mesh.polygons])
    if entries is None:
        entries = [] if cut else standard_entries(side)
    for factor, phi, geometry in entries + connectors:
        try:
            mount = mount_geometry(mesh, bvh, coords, factor, phi, geometry, joint)
        except ValueError as exc:
            raise ValueError(f"{name}, Factor={factor:.4f}, φ={phi}: {exc}") from exc
        feature, position, normal, tangent, _, patch, faces, base, port_faces, boundary = mount
        if any(attr_faces[f] for f in port_faces):
            raise ValueError(f"{name}: порты пересекаются")
        prior = [coords[i] for i, selected in enumerate(attr_verts) if selected]
        perimeter = [coords[i] for i in boundary]
        if (any((p - q).length <= WELD_MM for p in perimeter for q in prior)
                or any((p - q).length <= WELD_MM for i, p in enumerate(perimeter)
                       for q in perimeter[:i])):
            raise ValueError(f"{name}, Factor={factor}, φ={phi}: неоднозначный контур сварки")
        start = len(points_out)
        index = len(points)
        points.append((position, normal, feature, side, factor, phi, tangent))
        points_out.extend(patch)
        polygons.extend(tuple(i + start for i in p) for p in faces)
        feature_ids.extend([feature] * len(faces))
        attachment_ids.extend([index + (10001 if cut else 1)] * len(faces))
        indices.extend([index] * len(patch))
        seam_flags.extend([i in base for i in range(len(patch))])
        for face in port_faces:
            attr_faces[face] = True
        for vertex in boundary:
            attr_verts[vertex] = True

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if cut:
        obj["nk4_segment"] = name
    else:
        obj["nk4_shell"] = name
        mesh.materials.clear()
        mesh.materials.append(materials[0])
    attribute(mesh, REMOVE, "BOOLEAN", "FACE", attr_faces)
    attribute(mesh, SEAM, "BOOLEAN", "POINT", attr_verts)
    template = mesh_object("Профили — " + name, points_out, polygons, template_collection)
    template.data.materials.append(materials[1])
    attribute(template.data, SEAM, "BOOLEAN", "POINT", seam_flags)
    attribute(template.data, PORT_INDEX, "INT", "POINT", indices)
    attribute(template.data, PART, "INT", "FACE", feature_ids)
    attribute(template.data, ATTACHMENT, "INT", "FACE", attachment_ids)
    return obj, template


def bake(obj, other, side, group, attachment_points):
    wrapper = new_group("NK.4_Сборка_" + obj.name)
    wrapper.use_fake_user = True
    add_input(wrapper, "Geometry", "NodeSocketGeometry")
    add_output(wrapper, "Geometry", "NodeSocketGeometry")
    gin = wrapper.nodes.new("NodeGroupInput")
    gout = wrapper.nodes.new("NodeGroupOutput")
    gout.location.x = 560
    build = wrapper.nodes.new("GeometryNodeGroup")
    build.node_tree = group
    # Use immutable source meshes so both evaluations see the same inputs.
    other_info = wrapper.nodes.new("GeometryNodeObjectInfo")
    other_info.inputs["Object"].default_value = other
    points_info = wrapper.nodes.new("GeometryNodeObjectInfo")
    points_info.inputs["Object"].default_value = attachment_points
    wrapper.links.new(gin.outputs["Geometry"], build.inputs[SHELLS[side]])
    wrapper.links.new(other_info.outputs["Geometry"], build.inputs[SHELLS[1 - side]])
    wrapper.links.new(points_info.outputs["Geometry"], build.inputs["Точки_крепления"])
    diagnostic = wrapper.nodes.new("GeometryNodeStoreNamedAttribute")
    diagnostic.data_type = "BOOLEAN"
    diagnostic.domain = "POINT"
    diagnostic.inputs["Name"].default_value = "nk4_node_ok"
    wrapper.links.new(build.outputs[SHELLS[side] + "_с_закладными"], diagnostic.inputs["Geometry"])
    wrapper.links.new(build.outputs["Провер_ВСЕ_OK"], in_sock(diagnostic, "Value_Bool"))
    wrapper.links.new(diagnostic.outputs["Geometry"], gout.inputs["Geometry"])
    mod = obj.modifiers.new(GROUP_NAME, "NODES")
    mod.node_group = wrapper
    apply_modifier(obj, mod)
    recalculate_normals(obj.data)
    errors, volume = stats(obj.data)
    if errors or volume <= 0 or PART not in obj.data.attributes:
        raise RuntimeError(f"{obj.name}: дефекты={errors}, объём={volume}, сварка не принята")


def apply_modifier(obj, mod):
    with bpy.context.temp_override(object=obj, active_object=obj):
        bpy.ops.object.modifier_apply(modifier=mod.name)


def add_cylinder(name, radius, depth, position):
    bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=radius, depth=depth,
                                        location=position, rotation=(math.pi / 2, 0, 0))
    bpy.context.object.name = name
    return bpy.context.object


def clamp_halves(material):
    """Extruded annular profiles with integral ears and transverse bores."""
    radius, thickness, height, ear_width = 22, 3.5, 14, 9
    ear_thickness, fillet_radius = 4.5, 2
    outer = radius + thickness
    right = outer + ear_width
    fillet_cy = ear_thickness + fillet_radius
    fillet_cx = math.sqrt((outer + fillet_radius) ** 2 - fillet_cy ** 2)
    start = math.atan2(fillet_cy, fillet_cx)
    fillet = [(fillet_cx + fillet_radius * math.cos(a), fillet_cy + fillet_radius * math.sin(a))
              for a in (-math.pi / 2 - (math.pi / 2 - start) * i / 10 for i in range(11))]
    outline = [(radius, 0), (right, 0), (right, ear_thickness), *fillet[:-1]]
    outline += [(outer * math.cos(a), outer * math.sin(a))
                for a in (start + (math.pi - 2 * start) * i / 64 for i in range(65))]
    outline += [(-x, y) for x, y in reversed(fillet[:-1])]
    outline += [(-right, ear_thickness), (-right, 0), (-radius, 0)]
    outline += [(radius * math.cos(math.pi * i / 64), radius * math.sin(math.pi * i / 64))
                for i in range(63, 0, -1)]

    results = []
    size = len(outline)
    for side in range(2):
        direction = -1 if side else 1
        vertices = [(x, direction * (y + 0.5), z)
                    for z in (-height / 2, height / 2) for x, y in outline]
        faces = [tuple(reversed(range(size))), tuple(range(size, size * 2))]
        faces.extend((i, (i + 1) % size, size + (i + 1) % size, size + i)
                     for i in range(size))
        if side:
            faces = [tuple(reversed(face)) for face in faces]
        obj = mesh_object("Хомут_" + SHELLS[side], vertices, faces)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(obj.data)
        bm.free()
        for x in (radius + thickness + ear_width / 2, -radius - thickness - ear_width / 2):
            tool = add_cylinder("Сверло Ø3.2", 1.6, 14, (x, 0, 0))
            mod = obj.modifiers.new("Отверстие Ø3.2", "BOOLEAN")
            mod.operation = "DIFFERENCE"
            mod.solver = "EXACT"
            mod.object = tool
            apply_modifier(obj, mod)
            bpy.data.objects.remove(tool, do_unlink=True)
        obj.data.materials.clear()
        obj.data.materials.append(material)
        for polygon in obj.data.polygons:
            polygon.material_index = 0
        obj["nk4_clamp_half"] = SHELLS[side]
        results.append(obj)
    return results


def preview(objects, *, filepath=None, print_layout=False):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 6 if print_layout else 12
    scene.cycles.use_denoising = True
    scene.world = bpy.data.worlds.new("Превью")
    if scene.world.node_tree is None:
        scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.3, 0.3, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.65
    for xyz, energy, size in (((280, -200, 320), 2100000, 260),
                              ((140, 280, 260), 1600000, 220)):
        data = bpy.data.lights.new("Превью", "AREA")
        data.energy = energy
        data.shape = "DISK"
        data.size = size
        light = bpy.data.objects.new("Превью", data)
        scene.collection.objects.link(light)
        light.location = xyz
        light.rotation_euler = (Vector((0, 0, 150)) - light.location).to_track_quat("-Z", "Y").to_euler()
    for material in bpy.data.materials:
        if material.users:
            if material.node_tree is None:
                material.use_nodes = True
            material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = material.diffuse_color
    scene.render.resolution_x = 600 if print_layout else 1000
    scene.render.resolution_y = 620 if print_layout else 840
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(filepath or ROOT / "builds/group4_inserts.png")
    camera_data = bpy.data.cameras.new("Превью")
    scene.camera = bpy.data.objects.new("Превью", camera_data)
    scene.collection.objects.link(scene.camera)
    scene.camera.location = (55, -760, 328)
    scene.camera.rotation_euler = (Vector((0, 0, 175)) - scene.camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 485
    camera_data.clip_end = 2000

    # Render an exploded layout so the interior and two clamp halves are visible.
    poses = [(obj.location.copy(), obj.rotation_euler.copy()) for obj in objects]
    if print_layout:
        for obj in objects:
            front = obj.name.startswith("Перед")
            z = 9 if obj.name.endswith("_Верх") else -9
            obj.location = (-104 if front else 104, 0, z)
            obj.rotation_euler.z = 0 if front else math.pi
    else:
        for obj, x, rot in zip(objects[:2], (-104, 104), (0, math.pi)):
            obj.location.x = x
            obj.rotation_euler.z = rot
        for obj, x in zip(objects[2:], (-22, 22)):
            obj.location = (x, -100, 103 if x < 0 else 68)
    try:
        bpy.ops.render.render(write_still=True)
    finally:
        for obj, (location, rotation) in zip(objects, poses):
            obj.location = location
            obj.rotation_euler = rotation



def manifold_body(name, vertices, faces):
    body = mesh_object(name, vertices, faces)
    recalculate_normals(body.data)
    return body


QUADS = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
         (2, 3, 7, 6), (3, 0, 4, 7)]


def box_between(name, a, b, point, span, inward, axis, depth_a, depth_b):
    vertices = [point + span * s + inward * h + axis * d
                for d in (depth_a, depth_b)
                for s, h in ((a[0], b[0]), (a[1], b[0]), (a[1], b[1]), (a[0], b[1]))]
    return manifold_body(name, vertices, QUADS)


def local_boolean(body, tool, operation):
    mod = body.modifiers.new(operation, "BOOLEAN")
    mod.operation = operation
    mod.solver = "EXACT"
    mod.object = tool
    apply_modifier(body, mod)
    bpy.data.objects.remove(tool, do_unlink=True)
    bad, volume = stats(body.data)
    if bad or volume <= 0:
        raise ValueError(f"{body.name}: локальная операция {operation}, дефекты={bad}, объём={volume}")


def connector_primitive(loop, position, rotation, port, dimensions=None):
    """Model the whole connector as a closed local solid, then open its base."""
    feature, interface, span, inward, axis = port
    cut = feature in (CUT_MALE, CUT_FEMALE)
    male = feature in (CUT_MALE, LONG_MALE)
    pad_height = 5 if cut else 6
    pin_radius, pin_depth = ((2, 6) if cut else (1.5, 5))
    bore_radius, bore_depth = ((2.075, 7) if cut else (1.6, 6))
    pad_width, pad_length, lap_depth, lap_width = 15, 12, 1.2, 2.4
    if cut and dimensions is not None:
        pad_width, pad_length, pad_height = dimensions.pad
        pin_radius, pin_depth = dimensions.pin_diameter / 2, dimensions.pin_length
        bore_radius = (dimensions.pin_diameter + dimensions.pin_clearance) / 2
        bore_depth = dimensions.bore_depth
        lap_depth, lap_width = dimensions.lap_depth, dimensions.lap_width
    # Axis points from the owning part toward its mate. Ends meet at the
    # interface. The body lies entirely on the owning side of that plane.
    shoulder = 8.0 if cut else 3.2
    clearance = 0.05
    extent = (shoulder, shoulder + pad_height)
    body = box_between("Площадка соединения", (-pad_width / 2, pad_width / 2), extent,
                       interface, span, inward, axis, -pad_length, -clearance)
    neck_center = interface - axis * 8 + inward * (shoulder + pad_height * 0.54)
    # A rectangle inside the pad connects its back to the curved inner wall.
    local_center = rotation.inverted() @ (neck_center - position)
    if len(loop) != 4 or local_center.z <= 0.5:
        raise ValueError(f"Недоступна шейка соединения: грани={len(loop)}, расстояние={local_center.z:.2f}")
    neck_vertices = list(loop)
    neck_vertices.extend(local_center + Vector((v.x * 0.32, v.y * 0.32, 0)) for v in loop)
    neck = manifold_body("Шейка", [position + rotation @ p for p in neck_vertices], QUADS)
    local_boolean(neck, body, "UNION")

    pin_center = interface + inward * (shoulder + pad_height / 2)
    if male:
        radius, depth, start = pin_radius, pin_depth, -0.5
        end = depth - clearance
    else:
        radius, depth = bore_radius, bore_depth
        start, end = -depth - clearance, 0.5
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=radius, depth=end - start,
                                        location=pin_center + axis * ((start + end) / 2),
                                        rotation=Z.rotation_difference(axis).to_euler())
    local_boolean(neck, bpy.context.object, "UNION" if male else "DIFFERENCE")
    # Keep the tongue on the same global side of the paired interface.
    half_width = lap_width / 2 + (0 if male else clearance)
    tongue_x = pad_width / 2 - lap_width / 2 - 1.3
    tongue = box_between("Четверть", (tongue_x - half_width, tongue_x + half_width),
                         (extent[0] + (0.25 if male else 0.2),
                          extent[1] - (0.25 if male else 0.2)),
                         interface, span, inward, axis,
                         -0.55 if male else -(lap_depth + 2 * clearance),
                         lap_depth - clearance if male else 0.5)
    local_boolean(neck, tongue, "UNION" if male else "DIFFERENCE")

    return open_base(neck, loop, position, rotation)


def open_base(body, loop, position=None, rotation=None):
    if rotation is None:
        vertices = [v.co.copy() for v in body.data.vertices]
    else:
        inverse = rotation.inverted()
        vertices = [inverse @ (v.co - position) for v in body.data.vertices]
    faces = [tuple(f.vertices) for f in body.data.polygons]
    base = {i for i, v in enumerate(vertices) if any((v - p).length < 0.002 for p in loop)}
    if len(base) != len(loop):
        raise ValueError("Локальная операция изменила вершины основания")
    faces = [f for f in faces if not set(f) <= base]
    edge_uses = Counter(tuple(sorted((a, b))) for f in faces for a, b in zip(f, f[1:] + f[:1]))
    outer = {e for e, uses in edge_uses.items() if uses == 1}
    if (len(outer) != len(base) or any(set(edge) - base for edge in outer)
            or any(uses > 2 for uses in edge_uses.values())):
        raise ValueError("Основание соединения потеряло исходный контур")
    bpy.data.objects.remove(body, do_unlink=True)
    return vertices, faces, base


def mesh_bvh(mesh):
    return BVHTree.FromPolygons([v.co.copy() for v in mesh.vertices],
                                [tuple(p.vertices) for p in mesh.polygons])


def insert_primitive(loop, feature):
    is_front = feature == MAGNET_FRONT
    vertices, faces = loft(loop, PROFILES[feature],
                           rectangular_layers=1 if feature == MAGNET_BACK else 2,
                           pocket_offset=-3 if is_front else 0)
    if feature == MAGNET_BACK:
        return vertices, faces, set(range(len(loop)))

    body = manifold_body("Закладная", vertices, faces + [tuple(reversed(range(len(loop))))])
    if is_front:
        # The 9 mm boss is beside the recessed 10.2 mm seat.
        bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=4.5, depth=2,
                                            location=(0, 7.7, 7.6))
        local_boolean(body, bpy.context.object, "UNION")
    else:
        for x in (-5.85, 5.85):
            rib = box_between("Ребро жёсткости", (-0.85, 0.85), (-11, 11),
                              Vector((x, 0, 0)), Vector((1, 0, 0)),
                              Vector((0, 1, 0)), Z, 9, 12)
            local_boolean(body, rib, "UNION")
    return open_base(body, loop)


def port_under_pad(bvh, mesh, interface, inward, axis):
    origin = interface - axis * 8 + inward * 22
    hit, normal, face, _ = bvh.ray_cast(origin, -inward, 40)
    if face is None or normal.dot(inward) < 0.45 or len(mesh.polygons[face].vertices) != 4:
        raise ValueError("Под площадкой соединения не найдена внутренняя грань")
    return mesh.polygons[face].center.copy(), normal, face


def lengthwise_ports(meshes, factors=(0.25, 0.5, 0.75)):
    """Sample three paired stations along the lateral front/rear rim."""
    all_ports = [[], []]
    front = meshes[0]
    high = max(v.co.z for v in front.vertices)
    low = min(v.co.z for v in front.vertices)
    tree = mesh_bvh(front)
    for factor in factors:
        h = low + (high - low) * factor
        ring = [v.co for v in front.vertices if abs(v.co.z - h) < 8]
        lateral = sorted(ring, key=lambda v: -v.x)[:6]
        seam_y = sum(v.y for v in lateral) / len(lateral)
        # Find the actual inner edge a little on either side of the rim.
        sample, normal, _, _ = tree.ray_cast(Vector((0, seam_y + 3, h)), Vector((1, 0, 0)))
        if sample is None or normal.x > -0.45:
            raise ValueError("Не найден внутренний край продольного стыка")
        rim, split, _, _ = tree.ray_cast(Vector((sample.x + 0.95, seam_y - 20, h)),
                                         Vector((0, 1, 0)), 42)
        if rim is None or split.y > -0.45:
            raise ValueError("Не найдена плоскость продольного стыка")
        inward = Vector((-1, 0, 0))
        inward = (inward - split * inward.dot(split)).normalized()
        span = inward.cross(split).normalized()
        interface = rim + inward * 0.95
        for side, feature in enumerate((LONG_MALE, LONG_FEMALE)):
            all_ports[side].append((factor, 0, (feature, interface, span, inward,
                                               split if side == 0 else -split)))
    return all_ports


def cut_ports(mesh, plane_point, plane_normal, angles, upper):
    """Place pairs using the same plane and inner surface on both segments."""
    tree = mesh_bvh(mesh)
    ports = []
    ring = [v.co for v in mesh.vertices if abs(v.co.z - plane_point.z) < 14]
    lateral = sorted(ring, key=lambda v: -abs(v.x))[:8]
    axis_center = Vector((0, sum(v.y for v in lateral) / len(lateral), plane_point.z))
    for nominal, placement in angles:
        phi = math.radians(placement)
        radial = Vector((math.cos(phi), math.sin(phi), 0))
        radial = (radial - plane_normal * radial.dot(plane_normal)).normalized()
        # The ring edge itself can be coplanar with a cap. Sample from
        # the upper side and project the location back to the cap.
        sample, n, _, _ = tree.ray_cast(axis_center + 0.3 * plane_normal, radial)
        if sample is None or n.dot(radial) > -0.45:
            raise ValueError(f"Не найден внутренний край разреза для φ={nominal}")
        interface = sample - plane_normal * (sample - plane_point).dot(plane_normal)
        inward = -radial
        span = inward.cross(plane_normal).normalized()
        axis = -plane_normal if upper else plane_normal
        ports.append((0.5, nominal, (CUT_MALE if upper else CUT_FEMALE,
                                     interface, span, inward, axis)))
    return ports


def point_mesh(name, points, collection):
    anchor = mesh_object(name, [p[0] for p in points], [], collection)
    attribute(anchor.data, NORMAL, "FLOAT_VECTOR", "POINT", [x for p in points for x in p[1]])
    attribute(anchor.data, TANGENT, "FLOAT_VECTOR", "POINT", [x for p in points for x in p[6]])
    for offset, attr_name in enumerate((PART, "nk4_side", "Factor", "Phi"), 2):
        attribute(anchor.data, attr_name, "INT" if offset < 4 else "FLOAT", "POINT",
                  [p[offset] for p in points])
    return anchor


def copy_inputs(objects, collection):
    originals = []
    for obj in objects:
        original = bpy.data.objects.new("Вход — " + obj.name, obj.data.copy())
        collection.objects.link(original)
        originals.append(original)
    return originals


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    sources = bpy.data.collections.new("NK.4 — исходники сварки")
    scene.collection.children.link(sources)
    materials = []
    for name, color in (("Оболочка", (0.22, 0.42, 0.63, 1)),
                        ("Закладные", (0.96, 0.42, 0.09, 1)),
                        ("Хомут", (0.16, 0.71, 0.43, 1))):
        material = bpy.data.materials.new(name)
        material.diffuse_color = color
        materials.append(material)

    from build_group5_print import build_print_pipeline

    shell = build_demo_object(build_axis(), build_profile(), build_all_groups())
    result = build_print_pipeline(shell, sources, materials)
    shells, segments = result.halves, result.segments.values()
    bpy.data.objects.remove(shell[0], do_unlink=True)
    if segments:
        print_collection = bpy.data.collections.new("Сегменты для печати")
        scene.collection.children.link(print_collection)
        print_collection.hide_render = True
        for obj in segments:
            for collection in list(obj.users_collection):
                collection.objects.unlink(obj)
            print_collection.objects.link(obj)
            obj.hide_set(True)
    for obj in sources.objects:
        obj.hide_render = True
        obj.hide_set(True)
    clamp = clamp_halves(materials[2])
    for obj in clamp:
        obj.location.z = 87.5
    preview(shells + clamp)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "builds/group4_inserts.blend"))
    print("Группа 4: меши применены, .blend и PNG сохранены")


if __name__ == "__main__":
    main()
