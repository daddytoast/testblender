bl_info = {
    "name": "Накладка · Конструктор голени D.5.1 · Разворот",
    "author": "Проект Накладка",
    "version": (0, 5, 1),
    "blender": (5, 1, 2),
    "location": "3D View > Sidebar > Накладка",
    "category": "3D View",
}

import json
import math
from uuid import uuid4

import bpy
from bpy.props import CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Matrix

from .geometry import DEFAULTS, dimensions, revolve, sections

TAG = "nakladka_d5_uid"
PARTS = {
    "sleeve": ("Втулка", (.95, .38, .06, 1)),
    "tube": ("Трубка", (.075, .32, .66, 1)),
    "adapter": ("Адаптер", (.12, .55, .36, 1)),
}
KINDS = [(key, title, "") for key, (title, _) in PARTS.items()]


class NAKD5_PG_Zone(bpy.types.PropertyGroup):
    shape: EnumProperty(name="Зона", items=[("CYL", "Цилиндр", ""), ("TAPER", "Переход", "")])
    length: FloatProperty(name="Длина, мм", default=10, precision=3)
    top: FloatProperty(name="Верхний Ø, мм", default=30, precision=3)
    bottom: FloatProperty(name="Нижний Ø, мм", default=30, precision=3)


class NAKD5_PG_Row(bpy.types.PropertyGroup):
    uid: StringProperty(options={'HIDDEN'})
    kind: EnumProperty(name="Тип", items=KINDS)
    profiled: bpy.props.BoolProperty(default=False)
    zones: CollectionProperty(type=NAKD5_PG_Zone)
    active_zone: IntProperty(default=0, min=0)
    diameter: FloatProperty(name="Наружный Ø, мм", precision=3)
    visible: FloatProperty(name="Длина, мм", description="Видимая длина вдоль оси", precision=3)


class NAKD5_PG_Link(bpy.types.PropertyGroup):
    uid: StringProperty()
    obj: PointerProperty(type=bpy.types.Object)


class NAKD5_PG_Settings(bpy.types.PropertyGroup):
    initialized: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    rows: CollectionProperty(type=NAKD5_PG_Row)
    active: IntProperty(default=0, min=0)
    new_kind: EnumProperty(name="Новый", items=KINDS, default="adapter")
    links: CollectionProperty(type=NAKD5_PG_Link)
    applied: StringProperty(options={'HIDDEN'})


def zone_values(item):
    if not item.profiled:
        return [["CYL", item.visible, item.diameter]]
    return [[z.shape, z.length, z.top] if z.shape == "CYL" else [z.shape, z.length, z.top, z.bottom]
            for z in item.zones]


def load_zones(item, zones):
    item.zones.clear()
    for values in zones:
        z = item.zones.add()
        z.shape, z.length, z.top = values[:3]
        z.bottom = values[-1]
    item.active_zone = 0


def draft(p):
    if not p.initialized:
        return [[kind, kind, False, [["CYL", length, d]]] for kind, (d, length) in DEFAULTS.items()]
    return [[r.uid, r.kind, r.profiled, zone_values(r)] for r in p.rows]


def insert(p, kind, index):
    row = p.rows.add()
    row.uid = uuid4().hex
    row.kind = kind
    row.diameter, row.visible = DEFAULTS[kind]
    p.rows.move(len(p.rows)-1, index)
    p.active = index


def restore(p, rows):
    p.rows.clear()
    for values in rows:
        row = p.rows.add()
        row.uid, row.kind, row.profiled, zones = values
        if row.profiled:
            load_zones(row, zones)
        else:
            row.visible, row.diameter = zones[0][1:]
    p.active = 0


def scale_mm(scene):
    units = scene.unit_settings
    return 1000 * (1 if units.system == 'NONE' else units.scale_length)


def pending(p, state, factor):
    return draft(p) != state["rows"] or state["scale"] != factor


def matrix_values(obj):
    return [x for row in obj.matrix_basis for x in row]


def owned(scene, state):
    p = scene.nakladka_d5
    rows = state.get("rows", [])
    ids = [row[0] for row in rows]
    links = {link.uid: link.obj for link in p.links}
    if len(links) != len(p.links) or len(ids) != len(links) or set(ids) != set(links):
        raise ValueError("Повреждены привязки D.5.1 · Разворот")
    counts = dict.fromkeys(ids, 0)
    for obj in bpy.data.objects:
        uid = obj.get(TAG)
        if uid in counts:
            counts[uid] += 1
    for uid, obj in links.items():
        if obj is None or obj.get(TAG) != uid or obj not in scene.objects[:]:
            raise ValueError("Потеряна привязка детали D.5.1 · Разворот")
        if counts[uid] != 1:
            raise ValueError("Дубликат ID D.5.1 · Разворот")
        if (obj.type != 'MESH' or not obj.data or obj.data.get(TAG) != uid
                or obj.data.users != 1 or len(obj.users_scene) != 1
                or tuple(obj.users_collection) != (scene.collection,) or not obj.is_editable
                or not obj.data.is_editable or obj.children or obj.data.shape_keys):
            raise ValueError("Проверьте владельца и общие данные D.5.1 · Разворот")
        if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
                or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
                or not all(math.isfinite(x) for x in matrix_values(obj))):
            raise ValueError("Допустимы только перенос и поворот основания")
        if uid != ids[-1] and matrix_values(obj) != state["placement"].get(uid):
            raise ValueError("Отмените отдельное перемещение детали «"+obj.name+"»")
    if set(links.values()) != {o for o in scene.objects if TAG in o}:
        raise ValueError("Есть объект D.5.1 без привязки")
    return links


def discard(mesh):
    uid = mesh.get(TAG)
    materials = list(mesh.materials)
    bpy.data.meshes.remove(mesh)
    for material in materials:
        if material and material.users == 0 and material.get(TAG) == uid:
            bpy.data.materials.remove(material)


def bind(p, objects):
    p.links.clear()
    for uid, obj in objects.items():
        link = p.links.add()
        link.uid, link.obj = uid, obj


def apply(scene, state, old):
    p = scene.nakladka_d5
    rows = draft(p)
    spans = sections(rows)
    factor = scale_mm(scene)
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Проверьте масштаб сцены")
    # Read the last applied bottom object before changing any binding.
    base = old[state["rows"][-1][0]].matrix_basis.copy() if old else Matrix.Identity(4)
    targets = {uid: base @ Matrix.Translation((0, 0, start/factor))
               for uid, (start, _) in spans.items()}
    if not all(math.isfinite(x) for matrix in targets.values() for row in matrix for x in row):
        raise ValueError("Положение выходит за диапазон Blender")
    geometry = {uid: revolve(zones, factor) for uid, _, _, zones in rows}
    previous_kinds = {r[0]: r[1] for r in state.get("rows", [])}
    names = dict(state.get("auto_names", {}))
    previous = {uid: (obj.data, obj.matrix_basis.copy(), tuple(obj.color)) for uid, obj in old.items()}
    old_names = {uid: obj.name for uid, obj in old.items()}
    previous_json = p.applied
    removed = [obj for uid, obj in old.items() if uid not in spans]
    prepared, current = {}, {}
    try:
        for uid, kind, _, _ in rows:
            title, color = PARTS[kind]
            mesh = bpy.data.meshes.new("D.5.1 · "+title)
            prepared[uid] = mesh
            mesh[TAG] = uid
            vertices, faces = geometry[uid]
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            material = bpy.data.materials.new("D.5.1 · "+title)
            material[TAG] = uid
            material.diffuse_color = color
            mesh.materials.append(material)
        for uid, kind, _, _ in rows:
            title, color = PARTS[kind]
            if uid in old:
                obj = old[uid]
                current[uid] = obj
                obj.data = prepared[uid]
            else:
                obj = bpy.data.objects.new("D.5.1 · "+title, prepared[uid])
                current[uid] = obj
                obj[TAG] = uid
                names[uid] = obj.name
                scene.collection.objects.link(obj)
            if uid in old and previous_kinds[uid] != kind and obj.name == names.get(uid):
                obj.name = "D.5.1 · "+title
                names[uid] = obj.name
            obj.color = color
            if not old or uid != state["rows"][-1][0] or spans[uid][0] != 0:
                obj.matrix_basis = targets[uid]
        placement = {uid: matrix_values(obj) for uid, obj in current.items()}
        names = {uid: names[uid] for uid in current}
        bind(p, current)
        p.applied = json.dumps(dict(rows=rows, scale=factor, placement=placement, auto_names=names,
                                    total=spans[rows[0][0]][1]), allow_nan=False)
        if removed:
            bpy.data.batch_remove(ids=removed)
    except Exception:
        for uid, obj in current.items():
            if uid in old:
                obj.data, obj.matrix_basis, obj.color = previous[uid]
                obj.name = old_names[uid]
            else:
                bpy.data.objects.remove(obj, do_unlink=True)
        bind(p, old)
        p.applied = previous_json
        for mesh in prepared.values():
            discard(mesh)
        raise
    for mesh, _, _ in previous.values():
        discard(mesh)


ACTIONS = {
    "PROFILE": "Профиль", "SIMPLIFY": "Упростить до цилиндра",
    "ZONE": "Выбрать зону", "ADD_ZONE": "Добавить зону ниже",
    "UP_ZONE": "Выше", "DOWN_ZONE": "Ниже", "DROP_ZONE": "Убрать зону",
    "SELECT": "Выбрать участок",
    "ABOVE": "Добавить выше", "BELOW": "Добавить ниже",
    "UP": "Вверх", "DOWN": "Вниз", "DROP": "Убрать из списка",
    "RESTORE": "Восстановить список", "CREATE": "Создать сборку",
    "UPDATE": "Обновить сборку", "REMOVE": "Удалить сборку",
    "FLIP_ZONE": "Развернуть конус",
}


def edit_profile(item, key, index):
    if key == "PROFILE":
        if item.profiled:
            return
        zones = zone_values(item)
        dimensions(zones)
        load_zones(item, zones)
        item.profiled = True
        return
    if not item.profiled:
        raise ValueError("Выберите профиль")
    zones = item.zones
    active = min(item.active_zone, len(zones)-1)
    if key == "SIMPLIFY":
        item.diameter, item.visible = dimensions(zone_values(item))
        item.profiled = False
        zones.clear()
    elif key == "FLIP_ZONE":
        if active < 0 or zones[active].shape != "TAPER":
            raise ValueError("Выберите конический переход")
        z = zones[active]
        z.top, z.bottom = z.bottom, z.top
    elif key == "ADD_ZONE":
        new = zones.add()
        if active >= 0:
            previous = zones[active]
            new.top = previous.bottom if previous.shape == "TAPER" else previous.top
            new.bottom = new.top
        zones.move(len(zones)-1, active+1)
        item.active_zone = active+1
    elif key == "ZONE" and 0 <= index < len(zones):
        item.active_zone = index
    elif key == "DROP_ZONE" and active >= 0:
        zones.remove(active)
        item.active_zone = max(0, min(active, len(zones)-1))
    elif key in ("UP_ZONE", "DOWN_ZONE"):
        target = active + (-1 if key == "UP_ZONE" else 1)
        if not 0 <= target < len(zones):
            raise ValueError("Зона уже на краю")
        zones.move(active, target)
        item.active_zone = target


class NAKD5_OT_assembly(bpy.types.Operator):
    bl_idname = "nakd5.assembly"
    bl_label = "Конструктор голени · D.5.1 · Разворот"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[(key, label, "") for key, label in ACTIONS.items()])
    index: IntProperty(default=0, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def invoke(self, context, event):
        if self.action == "SIMPLIFY":
            p = context.scene.nakladka_d5
            try:
                diameter, length = dimensions(zone_values(p.rows[p.active]))
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
            return context.window_manager.invoke_confirm(
                self, event, title="Удалить зоны профиля?",
                message=f"Останется цилиндр Ø{diameter:g} × {length:g} мм",
                confirm_text="Упростить")
        if self.action == "REMOVE":
            return context.window_manager.invoke_confirm(self, event, title="Удалить сборку?",
                                                          confirm_text="Удалить")
        return self.execute(context)

    def execute(self, context):
        scene = context.scene
        p = scene.nakladka_d5
        key = self.action
        if not p.initialized:
            for kind in DEFAULTS:
                insert(p, kind, len(p.rows))
            p.active = 0
            p.initialized = True
        count = len(p.rows)
        index = min(p.active, count-1)
        try:
            state = json.loads(p.applied or "{}")
            if key in ("PROFILE", "SIMPLIFY") or key.endswith("ZONE"):
                if not count:
                    return {'CANCELLED'}
                edit_profile(p.rows[index], key, self.index)
            elif key == "SELECT":
                p.active = min(self.index, max(0, count-1))
            elif key in ("ABOVE", "BELOW"):
                insert(p, p.new_kind, max(0, index + (key == "BELOW")))
            elif key in ("UP", "DOWN"):
                target = index + (-1 if key == "UP" else 1)
                if not 0 <= target < count:
                    return {'CANCELLED'}
                p.rows.move(index, target)
                p.active = target
            elif key == "DROP":
                if not count:
                    return {'CANCELLED'}
                p.rows.remove(index)
                p.active = max(0, min(index, count-2))
            elif key == "RESTORE":
                if not state:
                    return {'CANCELLED'}
                restore(p, state["rows"])
            else:
                objects = owned(scene, state)
                if key == "CREATE" and objects:
                    raise ValueError("Сборка уже создана")
                if key != "CREATE" and not objects:
                    raise ValueError("Сначала создайте сборку")
                if key == "REMOVE":
                    meshes = [obj.data for obj in objects.values()]
                    bpy.data.batch_remove(ids=tuple(objects.values()))
                    p.links.clear()
                    p.applied = ""
                    for mesh in meshes:
                        discard(mesh)
                else:
                    apply(scene, state, objects)
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def button(layout, key, enabled=True):
    row = layout.row()
    row.enabled = enabled
    row.operator("nakd5.assembly", text=ACTIONS[key]).action = key


def draw_profile(box, item):
    zones = zone_values(item)
    try:
        diameter, length = dimensions(zones)
        box.label(text=f"Макс. Ø{diameter:g} · {length:g} мм")
    except ValueError:
        box.label(text="Проверьте зоны", icon='ERROR')
    column = box.column(align=True)
    for i, zone in enumerate(zones):
        diameters = f"Ø{zone[2]:g}" if zone[0] == "CYL" else f"Ø{zone[2]:g} → Ø{zone[3]:g}"
        op = column.operator("nakd5.assembly", text=f"{i+1}. {diameters} × {zone[1]:g}",
                             depress=i == item.active_zone)
        op.action, op.index = "ZONE", i
    if zones:
        z = item.zones[item.active_zone]
        box.prop(z, "shape")
        box.prop(z, "length")
        if z.shape == "CYL":
            box.prop(z, "top", text="Наружный Ø, мм")
        else:
            box.prop(z, "top")
            box.prop(z, "bottom")
            button(box, "FLIP_ZONE", z.top != z.bottom)
        line = box.row(align=True)
        button(line, "UP_ZONE", item.active_zone > 0)
        button(line, "DOWN_ZONE", item.active_zone < len(zones)-1)
        button(box, "DROP_ZONE")
    button(box, "ADD_ZONE")
    button(box, "SIMPLIFY", bool(zones))


class NAKD5_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD5_PT_shin"
    bl_label = "Конструктор голени · D.5.1 · Разворот"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        p = context.scene.nakladka_d5
        state = json.loads(p.applied or "{}")
        rows = draft(p)
        count = len(rows)
        layout.label(text="Сверху вниз · мм")
        column = layout.column(align=True)
        for i, (_, kind, profiled, zones) in enumerate(rows):
            try:
                diameter, length = dimensions(zones)
                size = f"Ø{diameter:g} × {length:g}"
            except ValueError:
                size = "Проверьте размеры"
            title = f"{i+1}. {PARTS[kind][0]}  {size}"
            op = column.operator("nakd5.assembly", text=title, depress=p.initialized and i == p.active)
            op.action, op.index = "SELECT", i
        if not p.initialized:
            layout.label(text="Выберите строку")
        elif count:
            line = layout.row(align=True)
            button(line, "UP", p.active > 0)
            button(line, "DOWN", p.active < count-1)
            item = p.rows[min(p.active, count-1)]
            box = layout.box()
            box.prop(item, "kind")
            if item.profiled:
                draw_profile(box, item)
            else:
                box.prop(item, "diameter")
                box.prop(item, "visible")
                button(box, "PROFILE")
            button(box, "DROP")
        layout.prop(p, "new_kind")
        button(layout, "ABOVE")
        button(layout, "BELOW")
        try:
            spans = sections(rows)
            layout.label(text=f"По полям: {spans[rows[0][0]][1]:g} мм")
        except ValueError:
            layout.label(text="Проверьте размеры" if count else "Список пуст")
        if state:
            layout.label(text=f"Применено: {state['total']:g} мм")
            changed = pending(p, state, scale_mm(context.scene))
            if changed:
                layout.label(text="Есть изменения", icon='INFO')
            button(layout, "RESTORE", changed)
            button(layout, "UPDATE", count > 0)
            button(layout, "REMOVE")
        else:
            button(layout, "CREATE", count > 0)


CLASSES = (NAKD5_PG_Zone, NAKD5_PG_Row, NAKD5_PG_Link, NAKD5_PG_Settings, NAKD5_OT_assembly, NAKD5_PT_shin)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d5 = PointerProperty(type=NAKD5_PG_Settings)


def unregister():
    del bpy.types.Scene.nakladka_d5
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
