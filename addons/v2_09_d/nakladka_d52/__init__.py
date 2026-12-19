bl_info = {
    "name": "Накладка · Конструктор голени D.5.2",
    "author": "Проект Накладка",
    "version": (0, 5, 2),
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

from .geometry import DEFAULTS, PURPOSES, ROUND, dimensions, finite, revolve, sections, side_mesh, side_plan

TAG = "nakladka_d52_uid"
OWNER = "nakladka_d52_owner"
PARTS = {
    "sleeve": ("Втулка", (.95, .38, .06, 1)),
    "tube": ("Трубка", (.075, .32, .66, 1)),
    "adapter": ("Адаптер", (.12, .55, .36, 1)),
}
KINDS = [(key, title, "") for key, (title, _) in PARTS.items()]
SIDE_TYPES = [(key, title, "") for key, title in PURPOSES.items()]
STYLES = {**PARTS, **{key: (title, (.55, .22, .45, 1)) for key, title in PURPOSES.items()}}


def normalize_angle(side, context):
    if finite(side.angle) and not 0 <= side.angle < 360:
        side.angle = side.angle % 360


class NAKD52_PG_Side(bpy.types.PropertyGroup):
    uid: StringProperty(options={'HIDDEN'})
    owner: StringProperty(options={'HIDDEN'})
    kind: EnumProperty(name="Назначение", items=SIDE_TYPES)
    center: FloatProperty(name="Центр, мм", description="От нижнего торца своей детали вдоль +Z")
    angle: FloatProperty(name="Угол, °", update=normalize_angle,
                         description="Вокруг локальной Z: 0° +X, 90° +Y, 180° −X, 270° −Y")
    reach: FloatProperty(name="Вылет, мм", description="От наружного профиля на высоте центра по радиусу")
    width: FloatProperty(name="Ширина, мм", description="По касательной к поверхности на высоте центра")
    height: FloatProperty(name="Высота, мм", description="Полная высота вдоль оси детали")
    diameter: FloatProperty(name="Диаметр, мм", description="Диаметр круглого торца поперёк радиуса")
    support: EnumProperty(name="Опора", description="При центре точно на уступе выберите сторону",
                          items=[("AUTO", "По профилю", ""), ("ABOVE", "Выше уступа", ""),
                                 ("BELOW", "Ниже уступа", "")])


class NAKD52_PG_Zone(bpy.types.PropertyGroup):
    shape: EnumProperty(name="Зона", items=[("CYL", "Цилиндр", ""), ("TAPER", "Переход", "")])
    length: FloatProperty(name="Длина, мм", default=10, precision=3)
    top: FloatProperty(name="Верхний Ø, мм", default=30, precision=3)
    bottom: FloatProperty(name="Нижний Ø, мм", default=30, precision=3)


class NAKD52_PG_Row(bpy.types.PropertyGroup):
    sides: CollectionProperty(type=NAKD52_PG_Side)
    active_side: IntProperty(default=0, min=0)
    new_side: EnumProperty(name="Добавить", items=SIDE_TYPES)
    uid: StringProperty(options={'HIDDEN'})
    kind: EnumProperty(name="Тип", items=KINDS)
    profiled: bpy.props.BoolProperty(default=False)
    zones: CollectionProperty(type=NAKD52_PG_Zone)
    active_zone: IntProperty(default=0, min=0)
    diameter: FloatProperty(name="Наружный Ø, мм", precision=3)
    visible: FloatProperty(name="Длина, мм", description="Видимая длина вдоль оси", precision=3)


class NAKD52_PG_Link(bpy.types.PropertyGroup):
    uid: StringProperty()
    obj: PointerProperty(type=bpy.types.Object)


class NAKD52_PG_Settings(bpy.types.PropertyGroup):
    initialized: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    rows: CollectionProperty(type=NAKD52_PG_Row)
    active: IntProperty(default=0, min=0)
    new_kind: EnumProperty(name="Новый", items=KINDS, default="adapter")
    links: CollectionProperty(type=NAKD52_PG_Link)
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


def side_data(side):
    keys = ("diameter",) if side.kind in ROUND else ("width", "height")
    data = {k: getattr(side, k) for k in ("uid", "owner", "kind", "center", "reach", "support", *keys)}
    data["angle"] = side.angle % 360 if finite(side.angle) else side.angle
    if side.kind == "BUTTON":
        data.update(state="rest", stroke="unknown", fingerAccess="unknown")
    return data


def draft_sides(p):
    sides = []
    for row in p.rows:
        for i, side in enumerate(row.sides, 1):
            if side.owner != row.uid:
                raise ValueError(f"{PARTS[row.kind][0]} · элемент {i}: потеряна привязка")
            sides.append(side_data(side))
    return sides


def add_side(row, data):
    side = row.sides.add()
    for key in ("uid", "kind", "angle", "center", "reach", "support", "width", "height", "diameter"):
        if key in data:
            setattr(side, key, data[key])
    side.owner = row.uid
    row.active_side = len(row.sides)-1


def restore(p, state):
    p.rows.clear()
    for values in state["rows"]:
        row = p.rows.add()
        row.uid, row.kind, row.profiled, zones = values
        if row.profiled:
            load_zones(row, zones)
        else:
            row.visible, row.diameter = zones[0][1:]
        for data in state["sides"]:
            if data["owner"] == row.uid:
                add_side(row, data)
    p.active = 0


def scale_mm(scene):
    units = scene.unit_settings
    return 1000 * (1 if units.system == 'NONE' else units.scale_length)


def pending(p, state, factor):
    return draft(p) != state["rows"] or state["scale"] != factor or draft_sides(p) != state["sides"]


def matrix_values(obj):
    return [x for row in obj.matrix_basis for x in row]


def owned(scene, state):
    p = scene.nakladka_d52
    rows = state.get("rows", [])
    parents = {s["uid"]: s["owner"] for s in state.get("sides", [])}
    ids = [row[0] for row in rows] + list(parents)
    links = {link.uid: link.obj for link in p.links}
    if len(links) != len(p.links) or len(ids) != len(links) or set(ids) != set(links):
        raise ValueError("Повреждены привязки D.5.2")
    counts = dict.fromkeys(ids, 0)
    for obj in bpy.data.objects:
        uid = obj.get(TAG)
        if isinstance(uid, str) and uid in counts:
            counts[uid] += 1
    for uid, obj in links.items():
        if obj is None or obj.get(TAG) != uid or obj not in scene.objects[:]:
            raise ValueError("Потеряна привязка детали D.5.2")
        if counts[uid] != 1:
            raise ValueError("Дубликат ID D.5.2")
        if (obj.type != 'MESH' or not obj.data or obj.data.get(TAG) != uid
                or obj.data.users != 1 or len(obj.users_scene) != 1
                or tuple(obj.users_collection) != (scene.collection,) or not obj.is_editable
                or not obj.data.is_editable or obj.children or obj.data.shape_keys):
            raise ValueError("Проверьте владельца и общие данные D.5.2")
        if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
                or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
                or not all(math.isfinite(x) for x in matrix_values(obj))):
            raise ValueError("Допустимы только перенос и поворот основания")
        if obj.get(OWNER) != parents.get(uid):
            raise ValueError("Повреждена связь с деталью: "+obj.name)
        if uid != rows[-1][0] and matrix_values(obj) != state["placement"].get(uid):
            raise ValueError("Отмените отдельное перемещение детали «"+obj.name+"»")
    if set(links.values()) != {o for o in scene.objects if TAG in o}:
        raise ValueError("Есть объект D.5.2 без привязки")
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
    p = scene.nakladka_d52
    rows = draft(p)
    spans = sections(rows)
    sides = draft_sides(p)
    plan, bounds = side_plan(rows, spans, sides)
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
    kinds = {uid: kind for uid, kind, _, _ in rows}
    parents = {}
    for i, side in enumerate(sides, 1):
        uid = side["uid"]
        kinds[uid] = side["kind"]
        parents[uid] = side["owner"]
        targets[uid] = targets[side["owner"]]
        try:
            geometry[uid] = side_mesh(plan[uid], factor)
        except ValueError as exc:
            raise ValueError(f"Элемент {i} · {PURPOSES[side['kind']]}: {exc}") from exc
    previous_kinds = {r[0]: r[1] for r in state.get("rows", [])}
    previous_kinds.update({s["uid"]: s["kind"] for s in state.get("sides", [])})
    for uid in old.keys() & kinds.keys():
        if old[uid].get(OWNER) != parents.get(uid):
            raise ValueError("Подмена привязки: "+old[uid].name)
    names = dict(state.get("auto_names", {}))
    previous = {uid: (obj.data, obj.matrix_basis.copy(), tuple(obj.color)) for uid, obj in old.items()}
    old_names = {uid: obj.name for uid, obj in old.items()}
    previous_json = p.applied
    removed = [obj for uid, obj in old.items() if uid not in kinds]
    prepared, current = {}, {}
    try:
        for uid, kind in kinds.items():
            title, color = STYLES[kind]
            mesh = bpy.data.meshes.new("D.5.2 · "+title)
            prepared[uid] = mesh
            mesh[TAG] = uid
            vertices, faces = geometry[uid]
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            material = bpy.data.materials.new("D.5.2 · "+title)
            material[TAG] = uid
            material.diffuse_color = color
            mesh.materials.append(material)
        for uid, kind in kinds.items():
            title, color = STYLES[kind]
            if uid in old:
                obj = old[uid]
                current[uid] = obj
                obj.data = prepared[uid]
            else:
                obj = bpy.data.objects.new("D.5.2 · "+title, prepared[uid])
                current[uid] = obj
                obj[TAG] = uid
                if uid in parents:
                    obj[OWNER] = parents[uid]
                names[uid] = obj.name
                scene.collection.objects.link(obj)
            if uid in old and previous_kinds[uid] != kind and obj.name == names.get(uid):
                obj.name = "D.5.2 · "+title
                names[uid] = obj.name
            obj.color = color
            if not old or uid != state["rows"][-1][0] or uid != rows[-1][0]:
                obj.matrix_basis = targets[uid]
        placement = {uid: matrix_values(obj) for uid, obj in current.items()}
        names = {uid: names[uid] for uid in current}
        bind(p, current)
        p.applied = json.dumps(dict(rows=rows, sides=sides, sidePlan=plan, bounds=bounds,
                                    scale=factor, placement=placement, auto_names=names,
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
    "SIDE_ADD": "Добавить элемент", "SIDE_SELECT": "Выбрать элемент",
    "SIDE_COPY": "Скопировать", "SIDE_DROP": "Убрать элемент",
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


class NAKD52_OT_assembly(bpy.types.Operator):
    bl_idname = "nakd52.assembly"
    bl_label = "Конструктор голени · D.5.2"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[(key, label, "") for key, label in ACTIONS.items()])
    index: IntProperty(default=0, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def invoke(self, context, event):
        if self.action == "SIMPLIFY":
            p = context.scene.nakladka_d52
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
        p = scene.nakladka_d52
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
            if key.startswith("SIDE_"):
                if not count:
                    return {'CANCELLED'}
                row = p.rows[index]
                if key == "SIDE_ADD":
                    add_side(row, dict(uid=uuid4().hex, kind=row.new_side))
                elif not row.sides:
                    return {'CANCELLED'}
                elif key == "SIDE_SELECT":
                    row.active_side = min(self.index, len(row.sides)-1)
                elif key == "SIDE_COPY":
                    data = side_data(row.sides[row.active_side])
                    add_side(row, dict(data, uid=uuid4().hex))
                else:
                    row.sides.remove(row.active_side)
                    row.active_side = max(0, min(row.active_side, len(row.sides)-1))
            elif key in ("PROFILE", "SIMPLIFY") or key.endswith("ZONE"):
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
                restore(p, state)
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
    row.operator("nakd52.assembly", text=ACTIONS[key]).action = key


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
        op = column.operator("nakd52.assembly", text=f"{i+1}. {diameters} × {zone[1]:g}",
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


def draw_sides(layout, item, plan):
    layout.prop(item, "new_side")
    button(layout, "SIDE_ADD")
    if not item.sides:
        return
    for i, side in enumerate(item.sides):
        label = f"{i+1}. {PURPOSES[side.kind]} · {side.angle:g}°"
        op = layout.operator("nakd52.assembly", text=label, depress=i == item.active_side)
        op.action, op.index = "SIDE_SELECT", i
        if plan.get(side.uid, {}).get("overhang"):
            layout.label(text="Выход за торец", icon='INFO')
    side = item.sides[item.active_side]
    for key in ("kind", "center", "angle", "reach", "support"):
        layout.prop(side, key)
    if side.kind in ROUND:
        layout.prop(side, "diameter")
    else:
        layout.prop(side, "width")
        layout.prop(side, "height")
    if side.kind == "BUTTON":
        layout.label(text="В покое · ход неизвестен")
        layout.label(text="Доступ пальца неизвестен")
    button(layout, "SIDE_COPY")
    button(layout, "SIDE_DROP")


class NAKD52_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD52_PT_shin"
    bl_label = "Конструктор голени · D.5.2"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        p = context.scene.nakladka_d52
        state = json.loads(p.applied or "{}")
        rows = draft(p)
        count = len(rows)
        plan = {}
        error = None
        try:
            spans = sections(rows)
            plan, bounds = side_plan(rows, spans, draft_sides(p))
        except ValueError as exc:
            error = str(exc)
        layout.label(text="Сверху вниз · мм")
        column = layout.column(align=True)
        for i, (_, kind, profiled, zones) in enumerate(rows):
            try:
                diameter, length = dimensions(zones)
                size = f"Ø{diameter:g} × {length:g}"
            except ValueError:
                size = "Проверьте размеры"
            title = f"{i+1}. {PARTS[kind][0]}  {size}"
            op = column.operator("nakd52.assembly", text=title, depress=p.initialized and i == p.active)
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
            header, body = layout.panel("NAKD52_sides", default_closed=True)
            header.label(text=f"Боковые элементы ({len(item.sides)})")
            if body:
                draw_sides(body, item, plan)
        layout.prop(p, "new_kind")
        button(layout, "ABOVE")
        button(layout, "BELOW")
        if error:
            for line in error.split(": "):
                layout.label(text=line)
        else:
            layout.label(text=f"Цепь: {spans[rows[0][0]][1]:g} мм")
            layout.label(text=f"Габарит Z: {bounds[1]-bounds[0]:g} мм")
            layout.label(text=f"Границы: {bounds[0]:g} … {bounds[1]:g}")
        if state:
            layout.label(text=f"Применено: {state['total']:g} мм")
            applied_bounds = state["bounds"]
            layout.label(text=f"Габарит Z: {applied_bounds[1]-applied_bounds[0]:g} мм")
            changed = bool(error) or pending(p, state, scale_mm(context.scene))
            if changed:
                layout.label(text="Есть изменения", icon='INFO')
            button(layout, "RESTORE", changed)
            button(layout, "UPDATE", count > 0)
            button(layout, "REMOVE")
        else:
            button(layout, "CREATE", count > 0)


CLASSES = (NAKD52_PG_Side, NAKD52_PG_Zone, NAKD52_PG_Row, NAKD52_PG_Link,
           NAKD52_PG_Settings, NAKD52_OT_assembly, NAKD52_PT_shin)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d52 = PointerProperty(type=NAKD52_PG_Settings)


def unregister():
    del bpy.types.Scene.nakladka_d52
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
