bl_info = {
    "name": "Накладка · Конструктор голени D.1",
    "author": "Проект Накладка",
    "version": (0, 1, 0),
    "blender": (5, 1, 2),
    "location": "3D View > Sidebar > Накладка",
    "category": "3D View",
}

import math
from uuid import uuid4

import bpy
from bpy.props import FloatProperty, PointerProperty, StringProperty
from .geometry import cylinder, plain

TAG = "nakladka_d1_uid"


class NAKD1_PG_Settings(bpy.types.PropertyGroup):
    diameter: FloatProperty(name="Наружный диаметр, мм", default=30, precision=3)
    length: FloatProperty(name="Длина, мм", default=100, precision=3)
    uid: StringProperty(options={'HIDDEN'})
    tube: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})


def owned(scene):
    settings = scene.nakladka_d1
    obj = settings.tube
    if not settings.uid or obj is None or obj.get(TAG) != settings.uid or obj not in scene.objects[:]:
        raise ValueError("Потеряна привязка трубки к сцене")
    if sum(o.get(TAG) == settings.uid for o in bpy.data.objects) != 1:
        raise ValueError("Обнаружены дубликаты ID трубки")
    if (obj.type != 'MESH' or obj.data is None or obj.data.get(TAG) != settings.uid
            or obj.data.users != 1 or len(obj.users_scene) != 1
            or tuple(obj.users_collection) != (scene.collection,) or not obj.is_editable
            or not obj.data.is_editable or obj.children or obj.data.shape_keys):
        raise ValueError("Проверьте привязку, коллекцию и совместное использование трубки")
    if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
            or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
            or not all(math.isfinite(x) for row in obj.matrix_world for x in row)):
        raise ValueError("Поддерживается отдельная трубка без масштабирования в режиме объекта")
    return obj


def make_mesh(scene, uid):
    settings = scene.nakladka_d1
    # RNA can clamp infinity to the largest representable float.
    if max(settings.diameter, settings.length) >= 3.4028234e38:
        raise ValueError("Размер за пределами допустимого диапазона Blender")
    units = scene.unit_settings
    # Same conversion as V2.08, including the unitless scene convention.
    scale = 1.0 if units.system == 'NONE' else units.scale_length
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Проверьте масштаб единиц сцены")
    model = plain(settings.diameter, settings.length)
    vertices, faces = cylinder(model, 1000*scale)
    mesh = bpy.data.meshes.new("D.1 · Габарит T01")
    try:
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        mesh[TAG] = uid
        mesh["diameter_mm"] = settings.diameter
        mesh["length_mm"] = settings.length
        return mesh
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise


class TubeAction:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def execute(self, context):
        try:
            self.apply(context.scene)
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class NAKD1_OT_add(TubeAction, bpy.types.Operator):
    bl_idname = "nakd1.add"
    bl_label = "Добавить трубку"

    def apply(self, scene):
        settings = scene.nakladka_d1
        if settings.uid or settings.tube or any(TAG in obj for obj in scene.objects):
            raise ValueError("В этой сцене уже есть трубка или её привязка")
        uid = uuid4().hex
        mesh = make_mesh(scene, uid)
        obj = bpy.data.objects.new("D.1 · Трубка", mesh)
        try:
            obj[TAG] = uid
            scene.collection.objects.link(obj)
            settings.tube = obj
            settings.uid = uid
        except Exception:
            settings.tube = None
            settings.uid = ""
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            raise


class NAKD1_OT_update(TubeAction, bpy.types.Operator):
    bl_idname = "nakd1.update"
    bl_label = "Обновить"

    def apply(self, scene):
        obj = owned(scene)
        old = obj.data
        obj.data = make_mesh(scene, obj[TAG])
        bpy.data.meshes.remove(old)


class NAKD1_OT_remove(TubeAction, bpy.types.Operator):
    bl_idname = "nakd1.remove"
    bl_label = "Удалить трубку"

    def apply(self, scene):
        obj = owned(scene)
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        scene.nakladka_d1.uid = ""


class NAKD1_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD1_PT_shin"
    bl_label = "Конструктор голени · D.1"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        settings = context.scene.nakladka_d1
        layout.label(text="Контрольный габарит. Размеры требуют проверки")
        layout.label(text="Стенка и полость неизвестны")
        layout.prop(settings, "diameter")
        layout.prop(settings, "length")
        add = layout.row()
        add.enabled = not settings.uid
        add.operator("nakd1.add")
        actions = layout.column()
        actions.enabled = bool(settings.uid)
        actions.operator("nakd1.update")
        actions.operator("nakd1.remove")


CLASSES = (NAKD1_PG_Settings, NAKD1_OT_add, NAKD1_OT_update, NAKD1_OT_remove, NAKD1_PT_shin)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d1 = PointerProperty(type=NAKD1_PG_Settings)


def unregister():
    del bpy.types.Scene.nakladka_d1
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
