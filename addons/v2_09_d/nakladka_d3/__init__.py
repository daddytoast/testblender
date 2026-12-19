bl_info = {
    "name": "Накладка · Конструктор голени D.3",
    "author": "Проект Накладка",
    "version": (0, 3, 0),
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

from .geometry import cylinder, sections

TAG = "nakladka_d3_uid"
ROLE = "nakladka_d3_role"
PARTS = {
    "adapter": ("Нижний адаптер", (.12, .55, .36, 1)),
    "tube": ("Трубка", (.075, .32, .66, 1)),
    "sleeve": ("Верхняя втулка", (.95, .38, .06, 1)),
}
FIELDS = tuple(role + suffix for role in PARTS for suffix in ("_diameter", "_visible"))


class NAKD3_PG_Settings(bpy.types.PropertyGroup):
    adapter_diameter: FloatProperty(name="Наружный Ø", default=42, precision=3)
    adapter_visible: FloatProperty(name="Видимая длина", default=30, precision=3)
    tube_diameter: FloatProperty(name="Наружный Ø", default=30, precision=3)
    tube_visible: FloatProperty(name="Видимая длина", default=80, precision=3,
        description="Расстояние вдоль оси от верхнего края нижнего адаптера до нижнего края верхней втулки")
    sleeve_diameter: FloatProperty(name="Наружный Ø", default=44, precision=3)
    sleeve_visible: FloatProperty(name="Видимая длина", default=40, precision=3)
    adapter: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    tube: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    sleeve: PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    applied: StringProperty(options={'HIDDEN'})


def scale_mm(scene):
    units = scene.unit_settings
    return 1000 * (1 if units.system == 'NONE' else units.scale_length)


def matrix_values(obj):
    return [x for row in obj.matrix_basis for x in row]


def measurements(settings):
    values = [getattr(settings, key) for key in FIELDS]
    # RNA can clamp infinity to the maximum float.
    if any(v >= 3.4028234e38 for v in values):
        raise ValueError("Размер за пределами диапазона Blender")
    return values, sections(*values)


def owned(scene):
    settings = scene.nakladka_d3
    state = json.loads(settings.applied or "{}")
    objects = {}
    for role in PARTS:
        obj = getattr(settings, role)
        if not state and obj is None:
            continue
        uid = state.get("ids", {}).get(role)
        if (not uid or obj is None or obj not in scene.objects[:] or obj.get(TAG) != uid
                or obj.get(ROLE) != role):
            raise ValueError("Потеряна привязка D.3")
        if sum(o.get(TAG) == uid for o in bpy.data.objects) != 1:
            raise ValueError("Дубликат ID D.3")
        if (obj.type != 'MESH' or not obj.data or obj.data.get(TAG) != uid
                or obj.data.get(ROLE) != role or obj.data.users != 1 or len(obj.users_scene) != 1
                or tuple(obj.users_collection) != (scene.collection,) or not obj.is_editable
                or not obj.data.is_editable or obj.children or obj.data.shape_keys):
            raise ValueError("Проверьте владельца и общие данные D.3")
        if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
                or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
                or not all(math.isfinite(x) for x in matrix_values(obj))):
            raise ValueError("Допустимы только перенос и поворот нижнего адаптера")
        if role != "adapter" and matrix_values(obj) != state["placement"].get(role):
            raise ValueError("Отмените отдельное перемещение детали «"+PARTS[role][0]+"»")
        objects[role] = obj
    if set(objects.values()) != {o for o in scene.objects if TAG in o}:
        raise ValueError("Есть объект D.3 без привязки")
    return objects


def discard(mesh):
    uid = mesh.get(TAG)
    materials = list(mesh.materials)
    bpy.data.meshes.remove(mesh)
    for material in materials:
        if material and material.users == 0 and material.get(TAG) == uid:
            bpy.data.materials.remove(material)


def apply_parts(scene, objects):
    settings = scene.nakladka_d3
    factor = scale_mm(scene)
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Проверьте масштаб сцены")
    values, spans = measurements(settings)
    geometry = {role: cylinder(s.diameter/2, s.end-s.start, factor) for role, s in spans.items()}
    base = objects["adapter"].matrix_basis.copy() if objects else Matrix.Identity(4)
    targets = {role: base @ Matrix.Translation((0, 0, s.start/factor))
               for role, s in spans.items() if role != "adapter"}
    if not all(math.isfinite(x) for matrix in targets.values() for row in matrix for x in row):
        raise ValueError("Размеры выходят за диапазон координат Blender")
    old = {role: obj.data for role, obj in objects.items()}
    poses = {role: obj.matrix_basis.copy() for role, obj in objects.items() if role != "adapter"}
    prepared, created, ids = {}, {}, {}
    try:
        for role, (vertices, faces) in geometry.items():
            title, color = PARTS[role]
            uid = objects[role][TAG] if objects else uuid4().hex
            ids[role] = uid
            mesh = bpy.data.meshes.new("D.3 · "+title)
            prepared[role] = mesh
            mesh[TAG], mesh[ROLE] = uid, role
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            if objects and old[role].materials and old[role].materials[0]:
                material = old[role].materials[0]
            else:
                material = bpy.data.materials.new("D.3 · "+title)
                material[TAG] = uid
                material.diffuse_color = color
            mesh.materials.append(material)
        for role, mesh in prepared.items():
            if objects:
                objects[role].data = mesh
            else:
                title, color = PARTS[role]
                obj = bpy.data.objects.new("D.3 · "+title, mesh)
                created[role] = obj
                obj[TAG], obj[ROLE] = ids[role], role
                obj.color = color
                scene.collection.objects.link(obj)
                setattr(settings, role, obj)
        for role, target in targets.items():
            getattr(settings, role).matrix_basis = target
        placement = {role: matrix_values(getattr(settings, role)) for role in targets}
        settings.applied = json.dumps(dict(values=values, ids=ids, scale=factor,
                                           placement=placement, total=spans["sleeve"].end), allow_nan=False)
    except Exception:
        for role, mesh in old.items():
            objects[role].data = mesh
        for role, matrix in poses.items():
            objects[role].matrix_basis = matrix
        for role, obj in created.items():
            setattr(settings, role, None)
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in prepared.values():
            discard(mesh)
        raise
    for mesh in old.values():
        discard(mesh)


class NAKD3_OT_assembly(bpy.types.Operator):
    bl_idname = "nakd3.assembly"
    bl_label = "Конструктор голени"
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(items=[
        ("CREATE", "Создать сборку", ""), ("UPDATE", "Обновить сборку", ""),
        ("REMOVE", "Удалить сборку", "")])

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def invoke(self, context, event):
        if self.action == "REMOVE":
            return context.window_manager.invoke_confirm(self, event, title="Удалить сборку?",
                                                          confirm_text="Удалить")
        return self.execute(context)

    def execute(self, context):
        scene = context.scene
        try:
            objects = owned(scene)
            if self.action == "CREATE" and objects:
                raise ValueError("Сборка уже создана")
            if self.action != "CREATE" and not objects:
                raise ValueError("Сначала создайте сборку")
            if self.action == "REMOVE":
                meshes = [obj.data for obj in objects.values()]
                bpy.data.batch_remove(ids=tuple(objects.values()))
                for mesh in meshes:
                    discard(mesh)
                scene.nakladka_d3.applied = ""
            else:
                apply_parts(scene, objects)
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class NAKD3_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD3_PT_shin"
    bl_label = "Конструктор голени"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        settings = context.scene.nakladka_d3
        state = json.loads(settings.applied or "{}")
        layout.label(text="Наружные габариты")
        for role, (title, _) in reversed(PARTS.items()):
            header, body = layout.panel("NAKD3_"+role, default_closed=False)
            header.label(text=title+" · мм")
            if body:
                body.prop(settings, role+"_diameter")
                body.prop(settings, role+"_visible")
        try:
            values, spans = measurements(settings)
            layout.label(text=f"Длина по полям: {spans['sleeve'].end:g} мм")
            pending = values != state.get("values") or state.get("scale") != scale_mm(context.scene)
        except ValueError:
            layout.label(text="Проверьте размеры", icon='ERROR')
            pending = True
        if state:
            layout.label(text=f"Применено: {state['total']:g} мм")
            if pending:
                layout.label(text="Есть изменения", icon='INFO')
            layout.operator("nakd3.assembly", text="Обновить сборку").action = 'UPDATE'
            layout.operator("nakd3.assembly", text="Удалить сборку").action = 'REMOVE'
        else:
            layout.operator("nakd3.assembly", text="Создать сборку").action = 'CREATE'


CLASSES = (NAKD3_PG_Settings, NAKD3_OT_assembly, NAKD3_PT_shin)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d3 = PointerProperty(type=NAKD3_PG_Settings)


def unregister():
    del bpy.types.Scene.nakladka_d3
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
