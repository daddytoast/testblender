bl_info = {
    "name": "Накладка · Конструктор голени D.9.2 FIX 2",
    "author": "Проект Накладка",
    "version": (0, 9, 4),
    "blender": (5, 1, 2),
    "location": "3D View > Sidebar > Накладка",
    "category": "3D View",
}

import json
from . import rig
from array import array
from functools import lru_cache
from hashlib import sha256
from . import bands, projection, selection, tree
from .geometry import ROLES, MODES, DEFAULT_PAIR
from pathlib import Path
from . import library, pilot, assemblies as kits
import math
from uuid import uuid4

import bpy
from bpy.props import CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Matrix

from .geometry import DEFAULTS, PURPOSES, ROUND, dimensions, finite, assembly

TAG = "nakladka_d92_uid"
OWNER = "nakladka_d92_owner"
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


class NAKD92_PG_Side(bpy.types.PropertyGroup):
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


class NAKD92_PG_Zone(bpy.types.PropertyGroup):
    shape: EnumProperty(name="Зона", items=[("CYL", "Цилиндр", ""), ("TAPER", "Переход", "")])
    length: FloatProperty(name="Длина, мм", default=10, precision=3)
    top: FloatProperty(name="Верхний Ø, мм", default=30, precision=3)
    bottom: FloatProperty(name="Нижний Ø, мм", default=30, precision=3)


class NAKD92_PG_Row(bpy.types.PropertyGroup):
    provenance: StringProperty(options={'HIDDEN'})
    role: EnumProperty(name="Роль",items=[(k,v,"") for k,v in ROLES.items()])
    mode: EnumProperty(name="Соединение",items=[(k,v,"") for k,v in MODES.items() if k!="legacy"]+[("legacy","Данные v1","")],default="unknown")
    twist: FloatProperty(name="Осевой поворот, °")
    lock_turn: EnumProperty(name="Замок относительно втулки",
        items=[(str(v),str(v)+"°","",v) for v in (0,90,180,270)],
        get=lambda self: int(self.twist) if self.twist in (0,90,180,270) else 0,
        set=lambda self,v: setattr(self,"twist",float(v)))
    built: FloatProperty(name="Встроенный угол, °")
    azimuth: FloatProperty(name="Азимут модуля, °")
    lower: StringProperty(options={'HIDDEN'})
    dx: FloatProperty(name="Смещение X, мм", precision=3,
                      description="По локальной X нижней детали до наклона, минус к −X")
    dy: FloatProperty(name="Смещение Y, мм", precision=3,
                      description="По локальной Y нижней детали до наклона, минус к −Y")
    alpha: FloatProperty(name="Наклон к +X, °", precision=3,
                         description="К локальной +X нижней детали, минус к −X")
    beta: FloatProperty(name="Наклон к +Y, °", precision=3,
                        description="К локальной +Y нижней детали, минус к −Y")
    sides: CollectionProperty(type=NAKD92_PG_Side)
    active_side: IntProperty(default=0, min=0)
    new_side: EnumProperty(name="Добавить", items=SIDE_TYPES)
    uid: StringProperty(options={'HIDDEN'})
    kind: EnumProperty(name="Тип", items=KINDS)
    profiled: bpy.props.BoolProperty(default=False)
    zones: CollectionProperty(type=NAKD92_PG_Zone)
    active_zone: IntProperty(default=0, min=0)
    diameter: FloatProperty(name="Наружный Ø, мм", precision=3)
    visible: FloatProperty(name="Длина, мм", description="Видимая длина вдоль оси", precision=3)


class NAKD92_PG_Link(bpy.types.PropertyGroup):
    uid: StringProperty()
    obj: PointerProperty(type=bpy.types.Object)


class NAKD92_PG_Settings(bpy.types.PropertyGroup):
    controller: PointerProperty(type=bpy.types.Object)
    rig_id: StringProperty(options={'HIDDEN'})
    sync_note: StringProperty(options={'SKIP_SAVE'})
    use_width: bpy.props.BoolProperty(name="Учесть ширину хомута",default=False)
    width_mm: StringProperty(name="Ширина, мм")
    show_details: bpy.props.BoolProperty(name="Подробности и ограничения")
    initialized: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    rows: CollectionProperty(type=NAKD92_PG_Row)
    active: IntProperty(default=0, min=0)
    new_kind: EnumProperty(name="Новый", items=KINDS, default="adapter")
    links: CollectionProperty(type=NAKD92_PG_Link)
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


FIELDS = ("mode","alpha","beta","twist","built","azimuth","dx","dy")


def roles(p):
    return {row.uid:row.role for row in p.rows}


def row_title(kind,role):
    return PARTS[kind][0] if role=="plain" else ROLES[role]


def joints(p):
    return [[r.lower,r.uid,*(getattr(r,k) for k in FIELDS),p.rows[i+1].role,r.role]
            for i,r in enumerate(p.rows[:-1])]


def set_pair(row,values):
    for k,v in zip(FIELDS,values,strict=True):
        setattr(row,k,v)


def assign_pairs(p,previous):
    values={(j[0],j[1]):j[2:10] for j in previous}
    for i,row in enumerate(p.rows):
        row.lower=p.rows[i+1].uid if i+1<len(p.rows) else ""
        set_pair(row,values.get((row.lower,row.uid),DEFAULT_PAIR))


def lost_pairs(previous,current):
    retained={(j[0],j[1]) for j in current}
    return any(tuple(j[2:10])!=DEFAULT_PAIR and tuple(j[:2]) not in retained for j in previous)


def restore(p, state):
    # Stage all RNA values alongside the old draft before retiring any rows.
    count = len(p.rows)
    try:
        for values in state["rows"]:
            row = p.rows.add()
            row.uid, row.kind, row.profiled, zones = values
            row.role = state["roles"][row.uid]
            row.provenance = state["origins"].get(row.uid, "")
            if row.profiled:
                load_zones(row, zones)
            else:
                row.visible, row.diameter = zones[0][1:]
            for data in state["sides"]:
                if data["owner"] == row.uid:
                    add_side(row, data)
        for i, pair in enumerate(state["joints"]):
            row = p.rows[count+i]
            row.lower = pair[0]
            set_pair(row,pair[2:10])
    except Exception:
        while len(p.rows)>count:
            p.rows.remove(len(p.rows)-1)
        raise
    for _ in range(count):
        p.rows.remove(0)
    p.initialized = True
    p.active = 0


def scale_mm(scene):
    units = scene.unit_settings
    return 1000 * (1 if units.system == 'NONE' else units.scale_length)


def pending(p, state, factor):
    return roles(p)!=state["roles"] or joints(p) != state["joints"] or draft(p) != state["rows"] or state["scale"] != factor or draft_sides(p) != state["sides"]


def matrix_values(obj):
    return [x for row in obj.matrix_basis for x in row]


def owned(scene, state):
    p = scene.nakladka_d92
    rows = state.get("rows", [])
    parents = {s["uid"]: s["owner"] for s in state.get("sides", [])}
    ids = [row[0] for row in rows] + list(parents)
    links = {link.uid: link.obj for link in p.links}
    if len(links) != len(p.links) or len(ids) != len(links) or set(ids) != set(links):
        raise ValueError("Повреждены привязки D.9.2 FIX 2")
    _,groups=tree.inspect(scene,state)
    if any(set(group.objects)!={obj for key,obj in links.items() if parents.get(key,key)==uid}
           for uid,group in groups.items()):
        raise ValueError("Проверьте состав коллекций")
    counts = dict.fromkeys(ids, 0)
    for obj in bpy.data.objects:
        uid = obj.get(TAG)
        if isinstance(uid, str) and uid in counts:
            counts[uid] += 1
    for uid, obj in links.items():
        if obj is None or obj.get(TAG) != uid or obj not in scene.objects[:]:
            raise ValueError("Потеряна привязка детали D.9.2 FIX 2")
        if counts[uid] != 1:
            raise ValueError("Дубликат ID D.9.2 FIX 2")
        if (obj.type != 'MESH' or not obj.data or obj.data.get(TAG) != uid
                or obj.data.users != 1 or len(obj.users_scene) != 1
                or tuple(obj.users_collection) != (groups[parents.get(uid,uid)],) or not obj.is_editable
                or not obj.data.is_editable or obj.children or obj.data.shape_keys):
            raise ValueError("Проверьте владельца и общие данные D.9.2 FIX 2")
        if (obj.mode != 'OBJECT' or obj.parent or obj.modifiers or obj.constraints or obj.animation_data
                or tuple(obj.scale) != (1, 1, 1) or tuple(obj.delta_scale) != (1, 1, 1)
                or not all(math.isfinite(x) for x in matrix_values(obj))):
            raise ValueError("Допустимы только перенос и поворот основания")
        if obj.get(OWNER) != parents.get(uid):
            raise ValueError("Повреждена связь с деталью: "+obj.name)
        if uid != rows[-1][0] and matrix_values(obj) != state["placement"].get(uid):
            raise ValueError("Отмените отдельное перемещение детали «"+obj.name+"»")
    if set(links.values()) != {o for o in scene.objects if TAG in o}:
        raise ValueError("Есть объект D.9.2 без привязки")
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


def mesh_stamp(mesh):
    # Bulk reads also catch edits made before Blender sends dependency updates.
    stamp = sha256()
    for seq, key, width, dtype in ((mesh.vertices,"co",3,"f"), (mesh.edges,"vertices",2,"i"),
                                   (mesh.loops,"vertex_index",1,"i"), (mesh.polygons,"loop_start",1,"i")):
        values = array(dtype,[0]) * (len(seq)*width)
        seq.foreach_get(key,values)
        stamp.update(len(seq).to_bytes(8,"little"))
        stamp.update(values)
    return stamp.hexdigest()


def band_stamp(state):
    payload = {k:v for k,v in state.items() if k != "bandStamp"}
    return sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()


def current_bands(scene, state):
    p = scene.nakladka_d92
    if rig.changed(p):
        return None, "Изменение контроллера"
    if not state:
        return None, "Создайте сборку"
    try:
        if state.get("algorithm") != projection.VERSION or state.get("bandStamp") != band_stamp(state):
            return None, "Изменились данные или алгоритм · обновите сборку"
        if scale_mm(scene) != state["scale"]:
            return None, "Изменён масштаб сцены"
        if pending(p,state,state["scale"]) or state["origins"] != {r.uid:r.provenance for r in p.rows if r.provenance}:
            return None, "Есть неприменённые изменения"
        links = owned(scene,state)
        base = state["rows"][-1][0]
        if len(state["rows"]) + len(state["sides"]) > 1 and matrix_values(links[base]) != state["placement"][base]:
            return None, "Основание перемещено · обновите сборку"
        for uid,obj in links.items():
            if mesh_stamp(obj.data) != state["meshStamps"][uid]:
                return None, "Изменена сетка · "+obj.name
        return state["bands"], ""
    except ValueError as exc:
        return None,str(exc)
    except (RuntimeError,ReferenceError,KeyError,TypeError):
        return None,"Проверьте сетки и привязки"


# Transient inspection state, never serialized into a scene or a library.
_choices = {}
_handler = None


@bpy.app.handlers.persistent
def clear_choices(_):
    _choices.clear()


class NAKD92_OT_inspect(bpy.types.Operator):
    bl_idname = "nakd92.inspect"
    bl_label = "Выбрать участок для просмотра"
    token: StringProperty(options={'HIDDEN','SKIP_SAVE'})

    def execute(self,context):
        scene = context.scene
        if not self.token:
            _choices.pop(scene.session_uid,None)
        else:
            state = json.loads(scene.nakladka_d92.applied or "{}")
            if current_bands(scene,state)[0] is None:
                return {'CANCELLED'}
            chosen = next((v for v in selection.options(state) if json.dumps(v)==self.token),None)
            if chosen is None:
                return {'CANCELLED'}
            _choices[scene.session_uid] = chosen
        for area in context.screen.areas if context.screen else ():
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


@lru_cache(maxsize=128)
def circle(radius,z):
    from mathutils import Vector
    return tuple(Vector((radius*math.cos(i*math.tau/128),radius*math.sin(i*math.tau/128),z))
                 for i in range(128))


def center_ranges(state,raw):
    width = float(raw.strip().replace(",","."))
    if not math.isfinite(width) or width <= 0:
        raise ValueError("Проверьте ширину")
    ranges = []
    for uid,a,b,d,_,_ in selection.options(state):
        span = selection.centers(a,b,width)
        if span:
            ranges.append((uid,*span,d))
    return ranges


def contours(scene,layer,space=None):
    p = scene.nakladka_d92
    choice = _choices.get(scene.session_uid)
    if not p.use_width and not choice:
        return ()
    state = json.loads(p.applied or "{}")
    if current_bands(scene,state)[0] is None:
        return ()
    if p.use_width:
        try:
            ranges = center_ranges(state,p.width_mm)
        except ValueError:
            return ()
    elif choice in selection.options(state):
        ranges = [choice[:4]]
    else:
        return ()
    links = {link.uid:link.obj for link in p.links}
    scale = state["scale"]
    loops = []
    for uid,a,b,d in ranges:
        obj = links[uid]
        if not obj.visible_get(view_layer=layer) or (space and not obj.visible_in_viewport_get(space)):
            continue
        matrix = obj.matrix_world.copy()
        loops.extend([matrix @ v for v in circle(d/(2*scale),z/scale)] for z in (a,b))
    return tuple(loops)


def overlay():
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    loops = contours(ctx.scene,ctx.view_layer,ctx.space_data)
    if not loops:
        return
    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    shader.bind()
    shader.uniform_float("viewportSize",gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth",3.0)
    for i,loop in enumerate(loops):
        color = ((1,.22,.02,1),(.03,.75,1,1))[i%2]
        shader.uniform_float("color",color)
        batch_for_shader(shader,"LINE_STRIP",{"pos":loop+loop[:1]}).draw(shader)


def draw_choices(body,scene,state,names):
    p = scene.nakladka_d92
    body.label(text="Справочно · функция требует уточнения")
    if any(s["kind"]=="BUTTON" for s in state["sides"]):
        body.label(text="Кнопка · ход неизвестен")
        body.label(text="Доступ пальца неизвестен")
    body.prop(p,"use_width")
    if p.use_width:
        body.prop(p,"width_mm")
        try:
            ranges = center_ranges(state,p.width_mm)
        except ValueError:
            body.label(text="Введите ширину больше нуля",icon='ERROR')
            return
        body.label(text=f"Зон для центра по сборке · {len(ranges)}")
        if ranges:
            body.label(text="На всех видимых деталях")
            body.label(text="Оранжевый — низ, голубой — верх")
            if p.show_details:
                for uid,a,b,d in ranges:
                    body.label(text=f"{names[uid]} Ø{d:g} · {selection.limits(a,b)}")
        return
    chosen = _choices.get(scene.session_uid)
    options = list(selection.options(state))
    if not options:
        body.label(text="Нет данных для выбора · см. подробности")
    for option in options:
        uid,a,b,d,_,_ = option
        box = body.box()
        op = box.operator("nakd92.inspect",text=f"{names[uid]} · Ø{d:g}",depress=chosen==option)
        op.token = json.dumps(option)
        box.label(text=f"{selection.limits(a,b)} · длина {b-a:.7g}")
        if chosen==option:
            box.label(text=f"Середина · {a+(b-a)/2:.9g} мм")
            box.operator("nakd92.inspect",text="Снять выбор").token = ""


def draw_bands(layout, scene, state):
    header, body = layout.panel("NAKD92_bands",default_closed=True)
    header.label(text="Участки под хомут")
    if not body:
        return
    body.label(text="Сравнение высот по оси, даже вдали")
    body.label(text="Крепление и столкновения не проверены")
    result, reason = current_bands(scene,state)
    if result is None:
        body.label(text=reason,icon='ERROR')
        return
    body.label(text="От нижнего торца по своей оси, мм")
    body.label(text="Границы исключены · касание недопустимо")
    names = {uid:f"{n}. {PARTS[kind][0]}" for n,(uid,kind,_,_) in enumerate(state["rows"],1)}
    draw_choices(body,scene,state,names)
    body.prop(scene.nakladka_d92,"show_details")
    if not scene.nakladka_d92.show_details:
        return
    counters = {}
    for side in state["sides"]:
        owner = side["owner"]
        counters[owner] = counters.get(owner,0)+1
        names[side["uid"]] = f"{names[owner]} · {counters[owner]} {PURPOSES[side['kind']]}"
    for n,(uid,kind,_,_) in enumerate(state["rows"],1):
        box = body.box()
        box.label(text=f"{n}. {PARTS[kind][0]}")
        for note in result[uid]["notes"]:
            box.label(text=note)
        item = result[uid]
        for i in reversed(range(len(item["intervals"]))):
            lo,hi,d = item["intervals"][i]
            box.label(text=f"Профиль Ø{d:.8g} · {lo:.8g} … {hi:.8g} · длина {hi-lo:.8g}")
            if item["segments"] is None:
                box.label(text=item["error"],icon='ERROR')
                continue
            segment = item["segments"][i]
            if not segment["outside"]:
                box.label(text="Вне проекций · нет участков")
            for a,b in segment["outside"]:
                box.label(text=f"Вне проекций · {a:.8g} … {b:.8g}")
            for hit in segment["hits"]:
                a,b = hit["start"],hit["end"]
                text = f"Касание границы · {a:.8g}" if hit["touch"] else f"Перекрытие по оси · {a:.8g} … {b:.8g}"
                box.label(text=text)
                box.label(text="    "+names[hit["uid"]])


@lru_cache(maxsize=1)
def preview(encoded):
    _, _, plan, metrics = assembly(*json.loads(encoded))
    return plan, metrics


def apply(scene, state, old):
    p = scene.nakladka_d92
    rows = draft(p)
    sides = draft_sides(p)
    pairs = joints(p)
    factor = scale_mm(scene)
    frames, geometry, plan, metrics = assembly(rows, pairs, sides, factor)
    band_info = bands.describe(rows,pairs,sides,{r.uid:json.loads(r.provenance) for r in p.rows if r.provenance})
    projection.calculate(rows,sides,frames,plan,band_info)
    base = old[state["rows"][-1][0]].matrix_basis.copy() if old else Matrix.Identity(4)
    targets = {}
    for uid, (origin, rotation) in frames.items():
        local = Matrix(rotation).to_4x4()
        local.translation = tuple(x/factor for x in origin)
        targets[uid] = base @ local
    if not all(math.isfinite(x) for matrix in targets.values() for row in matrix for x in row):
        raise ValueError("Положение выходит за диапазон Blender")
    kinds = {uid: kind for uid, kind, _, _ in rows}
    kinds.update({s["uid"]: s["kind"] for s in sides})
    parents = {s["uid"]: s["owner"] for s in sides}
    previous_kinds = {r[0]: r[1] for r in state.get("rows", [])}
    previous_kinds.update({s["uid"]: s["kind"] for s in state.get("sides", [])})
    for uid in old.keys() & kinds.keys():
        if old[uid].get(OWNER) != parents.get(uid):
            raise ValueError("Подмена привязки: "+old[uid].name)
    names = dict(state.get("auto_names", {}))
    # Restore raw RNA channels, avoiding a second matrix decomposition on rollback.
    previous = {}
    for uid,obj in old.items():
        rotation = {"QUATERNION":"rotation_quaternion","AXIS_ANGLE":"rotation_axis_angle"}.get(
            obj.rotation_mode,"rotation_euler")
        channels = {key:tuple(getattr(obj,key)) for key in ("location",rotation,"scale","color")}
        previous[uid] = (obj.data,channels)
    old_names = {uid: obj.name for uid, obj in old.items()}
    previous_json = p.applied
    removed = [obj for uid, obj in old.items() if uid not in kinds]
    old_root,groups=tree.inspect(scene,state)
    titles={uid:row_title(kind,roles(p)[uid]) for uid,kind,_,_ in rows}
    titles.update({v["uid"]:PURPOSES[v["kind"]] for v in sides})
    rebuild=([r[0] for r in state.get("rows",[])]!=[r[0] for r in rows] or
             state.get("roles")!=roles(p) or kinds!=previous_kinds or
             [v["uid"] for v in state.get("sides",[])]!=[v["uid"] for v in sides])
    if p.rig_id:
        if rebuild or set(old)!=set(kinds):
            raise ValueError("Для смены деталей отключите арматуру")
        # No datablock replacement or material churn from the timer.
        backups={}
        reshaped={}
        try:
            for uid,obj in old.items():
                mesh=obj.data
                vertices,faces=geometry[uid]
                if (len(mesh.vertices)!=len(vertices) or len(mesh.polygons)!=len(faces)
                    or any(tuple(poly.vertices)!=tuple(face) for poly,face in zip(mesh.polygons,faces))):
                    reshaped[uid]=([tuple(v.co) for v in mesh.vertices],
                                   [tuple(poly.vertices) for poly in mesh.polygons])
                    mesh.clear_geometry()
                    mesh.from_pydata(vertices,[],faces)
                    mesh.update()
                else:
                    coords=array("f",(v for xyz in vertices for v in xyz))
                    saved=array("f",[0])*len(coords)
                    mesh.vertices.foreach_get("co",saved)
                    if coords!=saved:
                        backups[uid]=saved
                        mesh.vertices.foreach_set("co",coords)
                        mesh.update()
                if uid!=rows[-1][0]:
                    obj.matrix_basis=targets[uid]
                    obj.scale=(1,1,1)
            record=dict(state,rows=rows,sides=sides,sidePlan=plan,joints=pairs,**metrics,
                scale=factor,placement={uid:matrix_values(obj) for uid,obj in old.items()},
                origins={r.uid:r.provenance for r in p.rows if r.provenance},
                bands=band_info,meshStamps={uid:mesh_stamp(obj.data) for uid,obj in old.items()})
            record["bandStamp"]=band_stamp(record)
            p.applied=json.dumps(record,allow_nan=False)
        except Exception:
            for uid,(verts,faces) in reshaped.items():
                mesh=old[uid].data
                mesh.clear_geometry()
                mesh.from_pydata(verts,[],faces)
                mesh.update()
            for uid,saved in backups.items():
                mesh=old[uid].data
                mesh.vertices.foreach_set("co",saved)
                mesh.update()
            for uid,(_,channels) in previous.items():
                for key,value in channels.items():
                    setattr(old[uid],key,value)
            raise
        return
    staged=None
    prepared, current = {}, {}
    try:
        for uid, kind in kinds.items():
            title, color = STYLES[kind]
            mesh = bpy.data.meshes.new("D.9.2 · "+title)
            prepared[uid] = mesh
            mesh[TAG] = uid
            vertices, faces = geometry[uid]
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
            material = bpy.data.materials.new("D.9.2 · "+title)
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
                obj = bpy.data.objects.new("D.9.2 · "+title, prepared[uid])
                current[uid] = obj
                obj[TAG] = uid
                if uid in parents:
                    obj[OWNER] = parents[uid]
                names[uid] = obj.name

            if uid in old and previous_kinds[uid] != kind and obj.name == names.get(uid):
                obj.name = "D.9.2 · "+title
                names[uid] = obj.name
            obj.color = color
            if not old or uid != state["rows"][-1][0] or uid != rows[-1][0]:
                obj.matrix_basis = targets[uid]
                # Decomposition of a float32 rotation can introduce spurious scale.
                obj.scale = (1, 1, 1)
        if rebuild:
            staged=tree.stage(scene,rows,titles,sides,current,groups)
        placement = {uid: matrix_values(obj) for uid, obj in current.items()}
        names = {uid: names[uid] for uid in current}
        bind(p, current)
        record = dict(tree=(staged or old_root)[tree.KEY], roles=roles(p), algorithm=projection.VERSION, origins={r.uid:r.provenance for r in p.rows if r.provenance},
                                    rows=rows, sides=sides, sidePlan=plan, joints=pairs, **metrics,
                                    scale=factor, placement=placement, auto_names=names,
                                    bands=band_info, meshStamps={uid:mesh_stamp(obj.data) for uid,obj in current.items()},
                                    motion="unknown", realStatus="unknown")
        record["bandStamp"] = band_stamp(record)
        p.applied = json.dumps(record,allow_nan=False)
        if removed:
            bpy.data.batch_remove(ids=removed)
    except Exception:
        tree.detach(staged)
        for uid, obj in current.items():
            if uid in old:
                obj.data,channels = previous[uid]
                for key,value in channels.items():
                    setattr(obj,key,value)
                obj.name = old_names[uid]
            else:
                bpy.data.objects.remove(obj, do_unlink=True)
        bind(p, old)
        p.applied = previous_json
        for mesh in prepared.values():
            discard(mesh)
        raise
    if staged:
        tree.detach(old_root)
        staged.name="Голень"
        for i,c in enumerate(staged.children,1):
            c.name=f"{i:02} · {titles[c[tree.ROW]]}"
            for n,obj in enumerate(c.objects):
                obj.name=f"{n:02} · {titles[obj[TAG]]}"
    for mesh, _ in previous.values():
        discard(mesh)


def library_path():
    root = bpy.utils.user_resource('CONFIG', create=True)
    if not root:
        raise ValueError("Недоступен каталог настроек Blender")
    return Path(root) / "nakladka" / "parts.json"


catalog = None
revision = None
library_error = ""


def refresh():
    global catalog, revision, library_error
    try:
        catalog, revision = library.load(library_path())
        library_error = ""
    except (OSError, ValueError, RuntimeError) as exc:
        catalog, revision, library_error = None, None, str(exc)


def selected_part(p):
    if not p.initialized or not 0 <= p.active < len(p.rows):
        raise ValueError("Выберите деталь в черновике")
    row = p.rows[p.active]
    if any(s.owner != row.uid for s in row.sides):
        raise ValueError("Проверьте привязку боковых элементов")
    return library.snapshot(row.kind, row.profiled, zone_values(row), [side_data(s) for s in row.sides])


def insert_part(p, index, instance):
    insert(p, instance["kind"], index)
    row = p.rows[index]
    row.uid = instance["uid"]
    row.profiled = instance["profiled"]
    if row.profiled:
        load_zones(row, instance["zones"])
    else:
        row.visible, row.diameter = instance["zones"][0][1:]
    for side in instance["sides"]:
        add_side(row, side)


LIBRARY_ACTIONS = {"SAVE": "Сохранить как шаблон", "RENAME": "Переименовать",
                   "DELETE": "Удалить шаблон", "REFRESH": "Обновить список"}


class NAKD92_OT_library(bpy.types.Operator):
    """Файловая операция вне истории отмены сцены"""
    bl_idname = "nakd92.library"
    bl_label = "Мои детали"
    bl_options = {'INTERNAL'}
    action: EnumProperty(items=[(k, v, "") for k, v in LIBRARY_ACTIONS.items()])
    template_id: StringProperty(options={'HIDDEN'})
    title: StringProperty(name="Название", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.action == "REFRESH":
            return self.execute(context)
        if self.action != "SAVE":
            if catalog is None:
                return {'CANCELLED'}
            try:
                self.title = library.find(catalog, self.template_id)["name"]
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(
            self, title=LIBRARY_ACTIONS[self.action], confirm_text=LIBRARY_ACTIONS[self.action])

    def draw(self, context):
        if self.action == "DELETE":
            self.layout.label(text="Удалить «"+self.title+"»?")
        else:
            if self.action == "SAVE":
                self.layout.label(text="Текущие поля выбранной детали черновика")
                self.layout.label(text="v1 сохраняет геометрию без данных каталога", icon='INFO')
            self.layout.prop(self, "title")
        self.layout.label(text="Отмена сцены не меняет библиотеку")

    def execute(self, context):
        global catalog, revision
        try:
            if self.action == "REFRESH":
                refresh()
            if catalog is None:
                raise ValueError(library_error)
            if self.action != "REFRESH":
                part = selected_part(context.scene.nakladka_d92) if self.action == "SAVE" else None
                updated = library.edited(catalog, self.action, self.template_id, self.title, part)
                revision = library.write(library_path(), revision, updated)
                catalog = updated
        except (ValueError, OSError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        for area in context.screen.areas if context.screen else ():
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


ACTIONS = {
    "INSERT_ABOVE": "Вставить выше", "INSERT_BELOW": "Вставить ниже",
    "RESET_JOINT": "Сбросить стык",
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


class NAKD92_OT_assembly(bpy.types.Operator):
    bl_idname = "nakd92.assembly"
    bl_label = "Конструктор голени · D.9.2 FIX 2"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[(key, label, "") for key, label in ACTIONS.items()])
    template_id: StringProperty(options={'HIDDEN'})
    index: IntProperty(default=0, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return (context.mode == 'OBJECT' or (context.mode=='POSE' and context.object==context.scene.nakladka_d92.controller)) and context.scene.is_editable

    def invoke(self, context, event):
        if self.action == "SIMPLIFY":
            p = context.scene.nakladka_d92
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
        p = scene.nakladka_d92
        key = self.action
        instance = None
        if key in ("INSERT_ABOVE", "INSERT_BELOW"):
            try:
                if catalog is None or library.read_bytes(library_path()) != revision:
                    raise ValueError("Обновите список шаблонов")
                instance = library.instantiate(library.find(catalog, self.template_id)["part"])
            except (ValueError, OSError, RuntimeError) as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
        if not p.initialized:
            for kind in DEFAULTS:
                insert(p, kind, len(p.rows))
            p.active = 0
            assign_pairs(p, [])
            p.initialized = True
        count = len(p.rows)
        index = min(p.active, count-1)
        try:
            state = json.loads(p.applied or "{}")
            previous = joints(p)
            if instance:
                insert_part(p, max(0, index + (key == "INSERT_BELOW")), instance)
            elif key == "RESET_JOINT":
                if not 0 <= index < count-1:
                    return {'CANCELLED'}
                row = p.rows[index]
                set_pair(row,DEFAULT_PAIR)
            elif key.startswith("SIDE_"):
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
                if p.rig_id:
                    raise ValueError("Отключите арматуру для ручной перестройки")
                objects = owned(scene, state)
                if key == "CREATE" and objects:
                    raise ValueError("Сборка уже создана")
                if key != "CREATE" and not objects:
                    raise ValueError("Сначала создайте сборку")
                if key == "REMOVE":
                    root,_=tree.inspect(scene,state)
                    meshes = [obj.data for obj in objects.values()]
                    bpy.data.batch_remove(ids=tuple(objects.values()))
                    tree.cleanup(root)
                    p.links.clear()
                    p.applied = ""
                    _choices.pop(scene.session_uid,None)
                    for mesh in meshes:
                        discard(mesh)
                else:
                    apply(scene, state, objects)
                    choice = _choices.pop(scene.session_uid,None)
                    if choice:
                        updated = json.loads(p.applied)
                        if all(state.get(k)==updated[k] for k in ("rows","sides","joints","origins","scale","algorithm","bands","meshStamps")):
                            _choices[scene.session_uid] = (*choice[:-1],updated["bandStamp"])
            if instance or key in ("ABOVE", "BELOW", "DROP", "UP", "DOWN"):
                assign_pairs(p, previous)
                if lost_pairs(previous, joints(p)):
                    self.report({'WARNING'}, "Стык с настройками исключён из черновика")
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def button(layout, key, enabled=True):
    row = layout.row()
    row.enabled = enabled
    row.operator("nakd92.assembly", text=ACTIONS[key]).action = key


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
        op = column.operator("nakd92.assembly", text=f"{i+1}. {diameters} × {zone[1]:g}",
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
        op = layout.operator("nakd92.assembly", text=label, depress=i == item.active_side)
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


def draw_metrics(layout, values):
    layout.label(text=f"Сумма длин: {values['total']:.3f} мм")
    layout.label(text=f"Проекция Z: {values['projection']:.3f} мм")
    layout.label(text=f"Габарит сетки Z: {values['extent']:.3f} мм")


def draw_library(layout, context, p, count):
    header, body = layout.panel("NAKD92_library", default_closed=True)
    header.label(text="Мои детали")
    if not body:
        return

    def command(line, key, uid=""):
        op = line.operator("nakd92.library", text=LIBRARY_ACTIONS[key])
        op.action, op.template_id = key, uid

    command(body, "REFRESH")
    if catalog is None:
        body.label(text="Библиотека недоступна", icon='ERROR')
        body.label(text=library_error)
        return
    if p.initialized and count:
        body.label(text="Текущие поля выбранной детали")
        command(body, "SAVE")
    wm = context.window_manager
    body.prop(wm, "nakladka_d92_search", text="Поиск")
    query = wm.nakladka_d92_search.strip().casefold()
    for entry in catalog["templates"]:
        if query not in entry["name"].casefold():
            continue
        uid, part = entry["id"], entry["part"]
        diameter, length = dimensions(part["zones"])
        box = body.box()
        box.label(text=entry["name"])
        box.label(text=f"{PARTS[part['kind']][0]} · Ø{diameter:g} × {length:g} мм")
        line = box.row(align=True)
        for key in (("INSERT_ABOVE", "INSERT_BELOW") if count else ("INSERT_ABOVE",)):
            op = line.operator("nakd92.assembly", text=ACTIONS[key] if count else "Вставить первой")
            op.action, op.template_id = key, uid
        line = box.row(align=True)
        command(line, "RENAME", uid)
        command(line, "DELETE", uid)


cards = {}
families = [("ALL","Все",""), ("T01","Трубки и модули",""), ("V01","Зажимные",""),
            ("D01","Двойные",""), ("G01","Фланцевые",""), ("L01","Замки","")]


class NAKD92_OT_card(bpy.types.Operator):
    bl_idname = "nakd92.card"
    bl_label = "Выбрать карточку"
    bl_options = {'INTERNAL'}
    uid: StringProperty()

    def execute(self, context):
        context.window_manager.nakladka_d92_card = self.uid
        return {'FINISHED'}


class NAKD92_OT_measure(bpy.types.Operator):
    bl_idname = "nakd92.measure"
    bl_label = "Мерки выбранной детали"
    bl_options = {'UNDO'}
    uid: StringProperty(options={'HIDDEN'})
    below: bpy.props.BoolProperty(options={'HIDDEN'})
    diameter: StringProperty(name="Наружный Ø, мм", options={'SKIP_SAVE'})
    length: StringProperty(name="Видимая длина, мм", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.is_editable

    def invoke(self, context, event):
        card = cards.get(self.uid)
        if not card or card["status"] != "manual":
            return {'CANCELLED'}
        self.diameter, self.length = pilot.proposed(card), ""
        return context.window_manager.invoke_props_dialog(self, confirm_text="Вставить в черновик")

    def draw(self, context):
        card = cards[self.uid]
        self.layout.label(text=card["article"]+" · "+card["scope"])
        self.layout.label(text="Введите измеренные значения")
        self.layout.prop(self,"diameter")
        self.layout.prop(self,"length")
        self.layout.label(text="Выступы неизвестны. Уточните вручную")

    def cancel(self, context):
        self.diameter = self.length = ""

    def execute(self, context):
        p = context.scene.nakladka_d92
        try:
            part, info = pilot.prepare(cards.get(self.uid), self.diameter, self.length, scale_mm(context.scene))
        except (ValueError, OverflowError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        if not p.initialized:
            for kind in DEFAULTS:
                insert(p, kind, len(p.rows))
            p.active = 0
            assign_pairs(p, [])
            p.initialized = True
        old = joints(p)
        insert_part(p, min(len(p.rows), p.active + int(self.below)), part)
        p.rows[p.active].provenance = info
        assign_pairs(p, old)
        if lost_pairs(old, joints(p)):
            self.report({'WARNING'}, "Стык с настройками исключён из черновика")
        return {'FINISHED'}


def draw_pilot(layout, context, count):
    header, body = layout.panel("NAKD92_pilot", default_closed=True)
    header.label(text="Каталог")
    if not body:
        return
    if not cards:
        body.label(text="Каталог недоступен", icon='ERROR')
        return
    wm = context.window_manager
    body.prop(wm, "nakladka_d92_query", text="Поиск")
    body.prop(wm, "nakladka_d92_family", text="Семейство")
    matches = pilot.search(cards, wm.nakladka_d92_query, wm.nakladka_d92_family)
    for c in matches:
        label = c["article"]+" · "+c["brand"]+" · "+c["id"][-5:]
        body.operator("nakd92.card", text=label, depress=c["id"]==wm.nakladka_d92_card).uid=c["id"]
    c = cards.get(wm.nakladka_d92_card)
    if c not in matches:
        body.label(text="Выберите карточку" if matches else "Нет совпадений")
        return
    from textwrap import wrap
    box = body.box()
    def note(text):
        for line in wrap(text, 33):
            box.label(text=line)
    note(c["name"])
    note("Марка каталога · "+c["brand"])
    note(c["document"][0]+" · "+c["locator"])
    note(dict(manual="По замерам", reference="Справочно", conflict="Конфликт")[c["status"]])
    for f in c["fields"].values():
        if f["value"] is not None:
            note(f["meaning"]+" "+str(f["value"])+" мм")
    note(c["reason"])
    note(c["scope"])
    note("Уточнить · "+c["measure"])
    if c["status"] == "manual":
        note("Измерьте наружный Ø и видимую длину")
        for below, label in (enumerate(("Вставить выше","Вставить ниже")) if count else [(0,"Вставить первой")]):
            op = box.operator("nakd92.measure", text=label)
            op.uid, op.below = c["id"], bool(below)


book = None
book_raw = None
book_error = ""
errors = (OSError, ValueError, RuntimeError, OverflowError, RecursionError)


def book_path():
    return library_path().with_name("assemblies_v3.json")


def refresh_book():
    global book, book_raw, book_error
    try:
        book_raw = library.read_bytes(book_path())
        previous = None
        if book_raw is None:
            previous = library.read_bytes(library_path().with_name("assemblies_v2.json"))
            if previous is None:
                previous = library.read_bytes(library_path().with_name("assemblies.json"))
        book = kits.decode(book_raw) if book_raw is not None else (kits.decode(previous) if previous is not None else kits.document([]))
        book_error = ""
    except errors as exc:
        book, book_error = None, str(exc)


def capture(scene):
    p = scene.nakladka_d92
    rows, pairs, sides = draft(p), joints(p), draft_sides(p)
    if not p.initialized:
        pairs = [[low[0],high[0],*DEFAULT_PAIR,"plain","plain"] for high,low in zip(rows,rows[1:])]
    assembly(rows, pairs, sides, scale_mm(scene))
    positions = []
    for i, (uid, kind, profiled, zones) in enumerate(rows):
        part = library.snapshot(kind, profiled, zones, [s for s in sides if s["owner"]==uid])
        info = json.loads(p.rows[i].provenance or "null") if p.initialized else None
        positions.append(dict(key=f"p{i}",part=part,origin=info,role=roles(p).get(uid,"plain")))
    return dict(positions=positions,joints=[[f"p{i+1}",f"p{i}",*pair[2:10]] for i,pair in enumerate(pairs)])


def current_book():
    if book is None or library.read_bytes(book_path()) != book_raw:
        raise ValueError("Обновите список сборок")
    return book


class NAKD92_OT_load(bpy.types.Operator):
    bl_idname = "nakd92.load"
    bl_label = "Загрузить в черновик"
    bl_options = {'UNDO'}
    uid: StringProperty()

    def invoke(self, context, event):
        p = context.scene.nakladka_d92
        if p.initialized or p.applied:
            return context.window_manager.invoke_confirm(self,event,title="Заменить весь черновик?",
                message="Несохранённые поля будут потеряны",confirm_text="Заменить")
        return self.execute(context)

    def execute(self, context):
        try:
            item = kits.find(current_book(),self.uid)
            restore(context.scene.nakladka_d92,kits.prepare(item,scale_mm(context.scene)))
        except errors as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


BOOK_ACTIONS = dict(SAVE="Сохранить как новую", UPDATE="Обновить шаблон", RENAME="Переименовать",
                    DELETE="Удалить", EXPORT="Экспорт JSON", IMPORT="Импорт JSON", REFRESH="Обновить список")


class NAKD92_OT_book(bpy.types.Operator):
    bl_idname = "nakd92.book"
    bl_label = "Мои сборки"
    bl_options = {'INTERNAL'}
    action: EnumProperty(items=[(k,v,"") for k,v in BOOK_ACTIONS.items()])
    uid: StringProperty(options={'HIDDEN'})
    title: StringProperty(name="Название",options={'SKIP_SAVE'})
    filepath: StringProperty(subtype='FILE_PATH',options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.json",options={'HIDDEN'})
    check_existing: bpy.props.BoolProperty(default=True,options={'HIDDEN'})

    def invoke(self,context,event):
        if self.action == "REFRESH":
            return self.execute(context)
        self.title = ""
        if self.uid:
            try:
                self.title = kits.find(current_book(),self.uid)["name"]
            except errors as exc:
                self.report({'ERROR'},str(exc))
                return {'CANCELLED'}
        if self.action in ("IMPORT","EXPORT"):
            self.check_existing = self.action=="EXPORT"
            self.filepath = "assembly.json" if self.check_existing else ""
            context.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        return context.window_manager.invoke_props_dialog(self,title=BOOK_ACTIONS[self.action],
            confirm_text=BOOK_ACTIONS[self.action])

    def draw(self,context):
        if self.action in ("SAVE","UPDATE"):
            p = context.scene.nakladka_d92
            self.layout.label(text="Сохраняются текущие поля черновика")
            if p.applied:
                try:
                    changed = pending(p,json.loads(p.applied),scale_mm(context.scene))
                except errors:
                    changed = True
                if changed:
                    self.layout.label(text="Есть неприменённые изменения",icon='INFO')
        if self.action in ("SAVE","RENAME","IMPORT"):
            self.layout.prop(self,"title",text="Новое имя (необязательно)" if self.action=="IMPORT" else "Название")
        elif self.action in ("UPDATE","DELETE"):
            self.layout.label(text="«"+self.title+"»?")

    def execute(self,context):
        global book, book_raw
        try:
            if self.action=="REFRESH":
                refresh_book()
                if book is None:
                    raise ValueError(book_error)
            else:
                data = current_book()
                snapshot = None
                if self.action in ("IMPORT","EXPORT"):
                    path = Path(bpy.path.abspath(self.filepath))
                    if path.suffix.lower()!=".json":
                        raise ValueError("Выберите файл .json")
                    if self.action=="EXPORT":
                        for protected in (book_path(),library_path().with_name("assemblies_v2.json"),library_path().with_name("assemblies.json"),library_path(),pilot.PATH):
                            if path.resolve()==protected.resolve() or (
                                    path.exists() and protected.exists() and path.samefile(protected)):
                                raise ValueError("Защищённый файл")
                        single = kits.document([kits.find(data,self.uid)],kits.ONE)
                        kits.write(path,library.read_bytes(path),single,kits.ONE)
                        return {'FINISHED'}
                    snapshot = kits.decode(path.read_bytes(),kits.ONE)["items"][0]
                    kits.prepare(snapshot,scale_mm(context.scene))
                elif self.action in ("SAVE","UPDATE"):
                    snapshot = capture(context.scene)
                updated = kits.edit(data,self.action,self.uid,self.title,snapshot)
                book_raw = kits.write(book_path(),book_raw,updated)
                book = updated
        except errors as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        for area in context.screen.areas if context.screen else ():
            area.tag_redraw()
        return {'FINISHED'}


def draw_book(layout,context):
    header, body = layout.panel("NAKD92_book",default_closed=True)
    header.label(text="Мои сборки")
    if not body:
        return

    def command(line,key,uid=""):
        op = line.operator("nakd92.book",text=BOOK_ACTIONS[key])
        op.action,op.uid = key,uid

    command(body,"REFRESH")
    if book is None:
        body.label(text="Библиотека сборок недоступна",icon='ERROR')
        body.label(text=book_error)
        return
    body.label(text="Текущие поля черновика")
    command(body,"SAVE")
    command(body,"IMPORT")
    wm = context.window_manager
    body.prop(wm,"nakladka_d92_filter",text="Поиск")
    for item in book["items"]:
        if wm.nakladka_d92_filter.strip().casefold() not in item["name"].casefold():
            continue
        box = body.box()
        uid = item["id"]
        parts = item["positions"]
        total = sum(dimensions(r["part"]["zones"])[1] for r in parts)
        box.label(text=item["name"])
        box.label(text=f"Деталей: {len(parts)} · {total:.3f} мм")
        box.operator("nakd92.load",text="Загрузить в черновик").uid = uid
        command(box,"UPDATE",uid)
        line = box.row(align=True)
        command(line,"RENAME",uid)
        command(line,"DELETE",uid)
        command(box,"EXPORT",uid)


class NAKD92_PT_shin(bpy.types.Panel):
    bl_idname = "NAKD92_PT_shin"
    bl_label = "Конструктор голени · D.9.2 FIX 2"
    bl_category = "Накладка"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'

    def draw(self, context):
        layout = self.layout
        p = context.scene.nakladka_d92
        state = json.loads(p.applied or "{}")
        rows = draft(p)
        count = len(rows)
        plan = {}
        error = None
        try:
            pairs = joints(p) if p.initialized else [
                [low[0], high[0], *DEFAULT_PAIR,"plain","plain"] for high, low in zip(rows, rows[1:])]
            plan, metrics = preview(json.dumps([rows,pairs,draft_sides(p),scale_mm(context.scene)]))
        except (ValueError, OverflowError) as exc:
            error = str(exc)
        rig.draw(layout,p)
        layout.label(text="Сверху вниз · мм")
        column = layout.column(align=True)
        for i, (_, kind, profiled, zones) in enumerate(rows):
            try:
                diameter, length = dimensions(zones)
                size = f"Ø{diameter:g} × {length:g}"
            except ValueError:
                size = "Проверьте размеры"
            label = ROLES[p.rows[i].role] if p.initialized and p.rows[i].role!="plain" else PARTS[kind][0]
            title = f"{i+1:02} · {label}  {size}"
            op = column.operator("nakd92.assembly", text=title, depress=p.initialized and i == p.active)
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
            box.prop(item,"role")
            if item.profiled:
                draw_profile(box, item)
            else:
                box.prop(item, "diameter")
                box.prop(item, "visible")
                button(box, "PROFILE")
            if item.provenance:
                info = json.loads(item.provenance)
                card, m = info["card"], info["measured"]
                box.label(text=f"{card['brand']} · {card['article']} · {card['source']}")
                box.label(text=card["scope"])
                box.label(text=f"Ввод при вставке: Ø{m['outer']:g} × {m['visible']:g} мм")
                box.label(text="Текущие поля локальные · данные неполные")
            button(box, "DROP")
            if p.active < count-1:
                header, body = layout.panel("NAKD92_joint", default_closed=True)
                header.label(text="Стык с нижней деталью")
                if body:
                    if item.mode=="legacy":
                        body.label(text=f"v1 X {item.dx:g} Y {item.dy:g} мм")
                        body.label(text=f"Углы {item.alpha:g}° и {item.beta:g}°")
                        body.label(text="Сбросьте для явного уточнения")
                    else:
                        body.prop(item,"mode")
                        if item.mode=="pyramid":
                            body.prop(item,"alpha")
                            body.prop(item,"beta")
                        elif item.mode=="seat":
                            body.prop(item,"twist")
                        elif item.mode=="special":
                            body.label(text="Источник · нижний модуль")
                            body.prop(item,"built")
                            body.prop(item,"azimuth")
                        if item.mode in ("auto","pyramid") and item.role=="lock" and p.rows[p.active+1].role=="collar":
                            body.label(text="Замок относительно втулки")
                            body.row(align=True).prop(item,"lock_turn",expand=True)
                    button(body, "RESET_JOINT")
            header, body = layout.panel("NAKD92_sides", default_closed=True)
            header.label(text=f"Боковые элементы ({len(item.sides)})")
            if body:
                draw_sides(body, item, plan)
        draw_bands(layout, context.scene, state)
        draw_book(layout, context)
        draw_pilot(layout, context, count)
        draw_library(layout, context, p, count)
        layout.prop(p, "new_kind")
        button(layout, "ABOVE")
        button(layout, "BELOW")
        if error:
            for line in error.split(": "):
                layout.label(text=line)
        else:
            draw_metrics(layout, metrics)
            for i,r in enumerate(p.rows[:-1],1):
                if r.uid in metrics["corrections"]:
                    a,b=metrics["corrections"][r.uid]
                    layout.label(text=f"Стык {i} · X {a:.3f}° Y {b:.3f}°")
                    if max(abs(a),abs(b))>5+1e-10:
                        layout.label(text="За ориентиром ±5° по оси",icon='ERROR')
            layout.label(text="Допустимость регулировки неизвестна")
        layout.label(text="Возможны щели и пересечения")
        if state:
            layout.label(text="Применено")
            draw_metrics(layout, state)
            if lost_pairs(state["joints"], joints(p)):
                layout.label(text="Будет утрачен настроенный стык", icon='ERROR')
            changed = bool(error) or pending(p, state, scale_mm(context.scene))
            if changed:
                layout.label(text="Есть изменения", icon='INFO')
            button(layout, "RESTORE", changed)
            if not p.rig_id:
                button(layout, "UPDATE", count > 0)
                button(layout, "REMOVE")
        else:
            button(layout, "CREATE", count > 0)


CLASSES = (rig.NAKD92_OT_reconnect, rig.NAKD92_OT_rig, NAKD92_OT_inspect, NAKD92_OT_load, NAKD92_OT_book, NAKD92_OT_card, NAKD92_OT_measure, NAKD92_PG_Side, NAKD92_PG_Zone, NAKD92_PG_Row, NAKD92_PG_Link,
           NAKD92_PG_Settings, NAKD92_OT_library, NAKD92_OT_assembly, NAKD92_PT_shin)


def register():
    if hasattr(bpy.types.Scene,"nakladka_d92"):
        raise RuntimeError("Отключите D.9.2 и перезапустите Blender")
    global cards, _handler
    try:
        cards = pilot.load()
    except (OSError, ValueError):
        cards = {}
    wm = bpy.types.WindowManager
    refresh_book()
    wm.nakladka_d92_filter = StringProperty(options={'SKIP_SAVE'})
    wm.nakladka_d92_query = StringProperty(options={'SKIP_SAVE'})
    wm.nakladka_d92_card = StringProperty(options={'SKIP_SAVE'})
    wm.nakladka_d92_family = EnumProperty(items=families, options={'SKIP_SAVE'})
    refresh()
    bpy.types.WindowManager.nakladka_d92_search = StringProperty(options={'SKIP_SAVE'})
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.nakladka_d92 = PointerProperty(type=NAKD92_PG_Settings)
    rig.hooks(True)
    bpy.app.handlers.load_pre.append(clear_choices)
    if not bpy.app.timers.is_registered(rig.tick):
        bpy.app.timers.register(rig.tick,persistent=True)
    if _handler is None:
        _handler = bpy.types.SpaceView3D.draw_handler_add(overlay,(), 'WINDOW','POST_VIEW')


def unregister():
    rig.hooks(False)
    if bpy.app.timers.is_registered(rig.tick):
        bpy.app.timers.unregister(rig.tick)
    global _handler
    if _handler is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handler,'WINDOW')
        _handler = None
    if clear_choices in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(clear_choices)
    clear_choices(None)
    del bpy.types.WindowManager.nakladka_d92_filter
    del bpy.types.WindowManager.nakladka_d92_query
    del bpy.types.WindowManager.nakladka_d92_card
    del bpy.types.WindowManager.nakladka_d92_family
    del bpy.types.WindowManager.nakladka_d92_search
    del bpy.types.Scene.nakladka_d92
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
