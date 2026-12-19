bl_info = {
    "name": "Накладка · Конструктор голени D.2",
    "author": "Проект Накладка",
    "version": (0, 2, 0),
    "blender": (5, 1, 2),
    "location": "3D View > Sidebar > Накладка",
    "category": "3D View",
}

import json
import math
from uuid import uuid4

import bpy
from bpy.props import FloatProperty, PointerProperty, StringProperty
from mathutils import Matrix

from .geometry import cylinder, dimensions

TAG = "nakladka_d2_uid"
ROLES = {"tube": ("Трубка", (.075, .32, .66, 1)), "sleeve": ("Втулка", (.95, .38, .06, 1))}
FIELDS = ("diameter", "length", "outer", "height", "nominal", "depth")


class NAKD2_PG_Settings(bpy.types.PropertyGroup):
    diameter: FloatProperty(name="Ø трубки", default=30, precision=3)
    length: FloatProperty(name="Длина", default=100, precision=3)
    outer: FloatProperty(name="Ø втулки", default=44, precision=3)
    height: FloatProperty(name="Высота", default=40, precision=3)
    nominal: FloatProperty(name="Ø порта", default=30, precision=3)
    depth: FloatProperty(name="Вставка", default=20, precision=3)
    tube: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    sleeve: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    applied: StringProperty(options={'HIDDEN'})


def scale_mm(scene):
    units = scene.unit_settings
    return 1000 * (1 if units.system == 'NONE' else units.scale_length)


def matrix_values(obj):
    return [x for row in obj.matrix_basis for x in row]


def owned(scene, state):
    settings = scene.nakladka_d2
    objects = {}
    for role in ROLES:
        obj = getattr(settings, role)
        uid = state.get(role)
        if obj is None and not uid:
            continue
        if not uid or obj is None or obj.get(TAG) != uid or obj not in scene.objects[:]:
            raise ValueError("Потеряна привязка D.2")
        if sum(o.get(TAG) == uid for o in bpy.data.objects) != 1:
            raise ValueError("Дубликат ID D.2")
        if (obj.type != 'MESH' or not obj.data or obj.data.get(TAG) != uid
                or obj.data.users != 1 or len(obj.users_scene) != 1
                or tuple(obj.users_collection) != (scene.collection,) or not obj.is_editable
                or not obj.data.is_editable or obj.children or obj.data.shape_keys):
            raise ValueError("Проверьте привязку и общие данные D.2")
        if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
                or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
                or not all(math.isfinite(x) for x in matrix_values(obj))):
            raise ValueError("Допустимы только перенос и поворот трубки")
        objects[role] = obj
    if set(objects.values()) != {o for o in scene.objects if TAG in o}:
        raise ValueError("Есть объект D.2 без привязки")
    if "sleeve" in objects:
        if "tube" not in objects or matrix_values(objects["sleeve"]) != state.get("placement"):
            raise ValueError("Втулка перемещена отдельно. Отмените её перемещение")
    return objects


def discard(mesh):
    materials = list(mesh.materials)
    bpy.data.meshes.remove(mesh)
    for material in materials:
        if material and material.users == 0 and material.get(TAG):
            bpy.data.materials.remove(material)


def apply_parts(scene, objects, values, paired):
    settings = scene.nakladka_d2
    factor = scale_mm(scene)
    if not math.isfinite(factor) or factor <= 0 or max(values[:2]) >= 3.4028234e38:
        raise ValueError("Проверьте размеры и масштаб сцены")
    parts, offset = dimensions(*values, paired)
    geometry = {role: cylinder(*sizes, factor) for role, sizes in parts.items()}
    old = {role: obj.data for role, obj in objects.items()}
    old_pose = objects["sleeve"].matrix_basis.copy() if "sleeve" in objects else None
    prepared, created = {}, {}
    state = dict(values=values if paired else values[:2], scale=factor, offset=offset)
    try:
        for role, (vertices, faces) in geometry.items():
            title, color = ROLES[role]
            uid = objects[role][TAG] if role in objects else uuid4().hex
            state[role] = uid
            mesh = bpy.data.meshes.new("D.2 · "+title)
            prepared[role] = mesh
            mesh[TAG] = uid
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            if role in old and old[role].materials and old[role].materials[0]:
                material = old[role].materials[0]
            else:
                material = bpy.data.materials.new("D.2 · "+title)
                material[TAG] = uid
                material.diffuse_color = color
            mesh.materials.append(material)
        for role, mesh in prepared.items():
            if role in old:
                objects[role].data = mesh
            else:
                title, color = ROLES[role]
                obj = bpy.data.objects.new("D.2 · "+title, mesh)
                created[role] = obj
                obj[TAG] = state[role]
                obj.color = color
                scene.collection.objects.link(obj)
                setattr(settings, role, obj)
        if paired:
            settings.sleeve.matrix_basis = settings.tube.matrix_basis @ Matrix.Translation((0, 0, offset/factor))
            state["placement"] = matrix_values(settings.sleeve)
        settings.applied = json.dumps(state, allow_nan=False)
    except Exception:
        for role, mesh in old.items():
            objects[role].data = mesh
        if old_pose is not None:
            objects["sleeve"].matrix_basis = old_pose
        for role, obj in created.items():
            setattr(settings, role, None)
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in prepared.values():
            discard(mesh)
        raise
    for mesh in old.values():
        discard(mesh)


def remove(settings, objects, state, role):
    if role == "tube" and "sleeve" in objects:
        raise ValueError("Сначала удалите втулку")
    if role not in objects:
        raise ValueError("Деталь отсутствует")
    obj = objects[role]
    mesh = obj.data
    remaining = ""
    if role == "sleeve":
        remaining = json.dumps(dict(tube=state["tube"], scale=state["scale"],
                                    values=state["values"][:2], offset=None))
    bpy.data.objects.remove(obj, do_unlink=True)
    discard(mesh)
    settings.applied = remaining


class NAKD2_OT_assembly(bpy.types.Operator):
    bl_idname = "nakd2.assembly"
    bl_label = "Конструктор голени"
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(items=[
        ("TUBE", "Добавить трубку", ""), ("SLEEVE", "Добавить втулку", ""),
        ("UPDATE", "Обновить сборку", ""), ("REMOVE_SLEEVE", "Удалить втулку", ""),
        ("REMOVE_TUBE", "Удалить трубку", "")])

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def execute(self, context):
        scene = context.scene
        settings = scene.nakladka_d2
        try:
            state = json.loads(settings.applied or "{}")
            objects = owned(scene, state)
            if self.action.startswith("REMOVE_"):
                remove(settings, objects, state, self.action[7:].lower())
            else:
                if self.action == "TUBE" and objects:
                    raise ValueError("Трубка уже добавлена")
                if self.action != "TUBE" and "tube" not in objects:
                    raise ValueError("Сначала добавьте трубку")
                if self.action == "SLEEVE" and "sleeve" in objects:
                    raise ValueError("Втулка уже добавлена")
                values = [getattr(settings, key) for key in FIELDS]
                apply_parts(scene, objects, values, self.action == "SLEEVE" or "sleeve" in objects)
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class NAKD2_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD2_PT_shin"
    bl_label = "Конструктор голени"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        settings = context.scene.nakladka_d2
        state = json.loads(settings.applied or "{}")
        paired = "sleeve" in state
        layout.label(text="D.2 · Стенд E · мм")
        layout.label(text="Наружные габариты")
        layout.label(text="Полость неизвестна")
        layout.label(text="Совместимость")
        layout.label(text="не подтверждена")
        layout.label(text="Трубка + втулка" if paired else "Трубка" if state else "Сборка пуста")
        for key in FIELDS[:2]:
            layout.prop(settings, key)
        if not state:
            layout.operator("nakd2.assembly", text="Добавить трубку").action = 'TUBE'
            return
        for key in FIELDS[2:]:
            layout.prop(settings, key)
        if not paired:
            layout.operator("nakd2.assembly", text="Добавить втулку").action = 'SLEEVE'
        else:
            layout.label(text=f"Открыто: {state['offset']:g} мм")
            layout.label(text=f"Всего: {state['offset']+state['values'][3]:g} мм")
        if (state["scale"] != scale_mm(context.scene)
                or any(getattr(settings, key) != value for key, value in zip(FIELDS, state["values"]))):
            layout.label(text="Есть изменения", icon='INFO')
            layout.label(text="Итоги до обновления")
        layout.operator("nakd2.assembly", text="Обновить сборку").action = 'UPDATE'
        if paired:
            layout.operator("nakd2.assembly", text="Удалить втулку").action = 'REMOVE_SLEEVE'
            layout.label(text="Сначала снимите втулку")
        row = layout.row()
        row.enabled = not paired
        row.operator("nakd2.assembly", text="Удалить трубку").action = 'REMOVE_TUBE'


CLASSES = (NAKD2_PG_Settings, NAKD2_OT_assembly, NAKD2_PT_shin)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d2 = PointerProperty(type=NAKD2_PG_Settings)


def unregister():
    del bpy.types.Scene.nakladka_d2
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
