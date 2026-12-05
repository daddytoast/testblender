"""Run with Blender in background. -- --renders also renders the comparison plates."""
import sys
from pathlib import Path
import math
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calf_math import ROOT, Surface, quads

OUT = ROOT / "renders/V2_02"
BLEND = ROOT / "builds/V2_02_calf_reference.blend"
VIEWS = {"front": (0, 1, 0), "back": (0, -1, 0), "medial": (-1, 0, 0),
         "lateral": (1, 0, 0), "front_diag": (1, 1, 0), "back_diag": (-1, -1, 0)}
target = Vector((0, 0, -175))


def collection(name):
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


def lines(col, name, paths, cyclic):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    for path in paths:
        spline = curve.splines.new("POLY")
        spline.points.add(len(path)-1)
        for point, xyz in zip(spline.points, path):
            point.co = (*xyz, 1)
        spline.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, curve)
    col.objects.link(obj)
    obj.show_in_front = True


def make_mesh(col, name, rings):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(rings.reshape(-1, 3).tolist(), [], quads(*rings.shape[:2]))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    mesh.materials.append(material)
    mesh.polygons.foreach_set("use_smooth", [True]*len(mesh.polygons))
    return obj


def camera_for(name, direction):
    data = bpy.data.cameras.new(name)
    data.type = "ORTHO"
    data.ortho_scale = 394
    data.clip_end = 3000
    obj = bpy.data.objects.new(name, data)
    rig.objects.link(obj)
    obj.location = target+Vector(direction).normalized()*800
    obj.rotation_euler = (target-obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj


def set_light(cam, grazing):
    direction = Vector((0.99, 0.12, 0.08) if grazing else (-0.75, 0.65, 1.0))
    direction = cam.rotation_euler.to_quaternion() @ direction
    sun.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
scene.unit_settings.length_unit = "MILLIMETERS"
material = bpy.data.materials.new("Нейтральный серый")
material.diffuse_color = (0.44, 0.44, 0.44, 1)
material.use_nodes = True
shader = material.node_tree.nodes.get("Principled BSDF")
shader.inputs["Base Color"].default_value = material.diffuse_color
shader.inputs["Roughness"].default_value = 0.44
cols = [collection("A — PCHIP"), collection("B — C2")]
sections = collection("Опорные сечения")
guides = collection("Диагностические направляющие")
rig = collection("Камеры и свет")
for method, col in zip("AB", cols):
    surface = Surface(method)
    rings = surface.grid()
    make_mesh(col, method+" — правая голень", rings)
    lines(guides, method+" — 8 направлений", rings[:, ::12].transpose(1, 0, 2), False)
    if method == "A":
        lines(sections, "Общие шесть сечений", surface.rings(surface.depth), True)
for col in (cols[1], sections, guides):
    col.hide_viewport = col.hide_render = True
cameras = {name: camera_for(name, d) for name, d in VIEWS.items()}
sun = bpy.data.objects.new("Студийный свет", bpy.data.lights.new("Свет", "SUN"))
rig.objects.link(sun)
sun.data.energy = 3
sun.data.angle = math.radians(8)
scene.camera = cameras["front_diag"]
set_light(scene.camera, False)
scene.world = bpy.data.worlds.new("Студия")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.23, 0.23, 0.23, 1)
scene.render.engine = "CYCLES"
scene.cycles.samples = 8
scene.cycles.use_denoising = True
scene.render.resolution_x = 420
scene.render.resolution_y = 600
scene.render.resolution_percentage = 100
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        space = area.spaces.active
        space.clip_end = 3000
        space.overlay.show_overlays = False
        space.region_3d.view_rotation = scene.camera.rotation_euler.to_quaternion()
        space.region_3d.view_distance = 660
        space.region_3d.view_location = target
        space.region_3d.view_perspective = "ORTHO"
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))
if "--renders" in sys.argv:
    OUT.mkdir(exist_ok=True, parents=True)
    for index, method in enumerate("AB"):
        for i, col in enumerate(cols):
            col.hide_render = i != index
            col.hide_viewport = i != index
        for name in [*VIEWS, "grazing"]:
            scene.camera = cameras["back_diag" if name == "grazing" else name]
            set_light(scene.camera, name == "grazing")
            scene.render.filepath = str(OUT / f"{method}_{name}.png")
            bpy.ops.render.render(write_still=True)
