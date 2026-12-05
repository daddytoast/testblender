bl_info = {
    "name": "Nakladka V2",
    "author": "Проект Накладка V2",
    "version": (2, 7, 0),
    "blender": (5, 1, 2),
    "location": "3D-вид → боковая панель → Nakladka V2",
    "description": "Создание и обновление наружной поверхности голени по меркам",
    "category": "3D View",
}

import json
import threading
import time
import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty
from .core.calf_adaptive import AdaptiveCalf
from .core.calf_control import ControlledCalf
from . import overlay
from .core.calf_math import ANGLES, STEP, quads

MARK = "nakladka_v206_model"
VALUES = ("length", "lower", "maximum", "peak", "side", "reference", "manual_upper", "upper")
DEFAULTS = (350., 220., 360., 105., "right", "C", False, 302.)


# Only UI edits on the main thread may schedule an undoable build.
_pending=None
_PAUSE=.45


def cancel_pending(*args):
    global _pending
    _pending=None
    if bpy.app.timers.is_registered(flush_pending):
        bpy.app.timers.unregister(flush_pending)


def edited(self,context):
    global _pending
    if threading.current_thread() is not threading.main_thread():
        return
    obj=self.id_data
    if not isinstance(obj,bpy.types.Object) or not obj.get(MARK):
        return
    if not self.auto:
        if _pending and _pending[2]==obj.session_uid:
            cancel_pending()
        return
    if not context.window or target(context)!=obj or context.mode!="OBJECT":
        return
    _pending=(context.window.as_pointer(),context.scene.session_uid,obj.session_uid,
              input_record(self),time.monotonic()+_PAUSE)
    if not bpy.app.timers.is_registered(flush_pending):
        bpy.app.timers.register(flush_pending,first_interval=_PAUSE)


def flush_pending():
    global _pending
    if _pending is None:
        return None
    window_id,scene_id,uid,record,deadline=_pending
    if time.monotonic()<deadline:
        return max(.01,deadline-time.monotonic())
    window=next((w for w in bpy.context.window_manager.windows if w.as_pointer()==window_id),None)
    if window and window.scene.session_uid==scene_id:
        with bpy.context.temp_override(window=window):
            obj=target(bpy.context)
            if (bpy.context.preferences.edit.use_global_undo and obj and obj.session_uid==uid and obj.nakladka_params.auto and obj.is_editable
                and bpy.context.mode=="OBJECT" and input_record(obj.nakladka_params)==record
                and obj.get("nakladka_built_inputs")!=record):
                if window.modal_operators:
                    return .15
                _pending=None
                # Explicit undo push for Python dispatch outside the UI operator.
                bpy.ops.nakladka.update("EXEC_DEFAULT",True)
    _pending=None
    return None


class NAKLADKA_PG_Parameters(bpy.types.PropertyGroup):
    length: FloatProperty(update=edited,name="Длина голени, мм", default=350, precision=2,
                          description="Расстояние между верхней и нижней плоскостями")
    lower: FloatProperty(update=edited,name="Нижний обхват, мм", default=220, precision=2,
                         description="Периметр контура в нижней плоскости")
    maximum: FloatProperty(update=edited,name="Максимальный обхват икры, мм", default=360, precision=2,
                           description="Наибольший горизонтальный обхват")
    peak: FloatProperty(update=edited,name="До максимума сверху, мм", default=105, precision=2,
                        description="Расстояние от верхней границы вниз до максимального обхвата")
    side: EnumProperty(update=edited,name="Сторона", items=[("right","Правая","Правая голень"),
                                              ("left","Левая","Зеркальное отражение правой")])
    reference: EnumProperty(update=edited,name="Эталон", items=[("C","C — анатомический","Основной эталон"),
                                                  ("D","D — стилизованный","Более мягкие переходы")])


    manual_upper: BoolProperty(update=edited,name="Задать верх вручную",default=False)
    upper: FloatProperty(update=edited,name="Верх, мм",default=302,precision=2)
    auto: BoolProperty(update=edited,name="Автообновление",description="Обновить форму после короткой паузы в редактировании")
    show_sizes: BoolProperty(name="Показать размеры",description="Подписать сечения и длину в окне 3D")


def auto_top(params):
    return params.lower+(params.maximum-params.lower)*82/140


def models(context):
    return [o for o in context.scene.objects if o.type=="MESH" and o.get(MARK)==1]


def target(context):
    found=models(context)
    if context.active_object in found:
        return context.active_object
    return found[0] if len(found)==1 else None


def outside(params):
    return not (.1875 <= (params.maximum-params.lower)/params.maximum <= .55
                and .2 <= params.peak/params.length <= 150/350
                and 300 <= params.length <= 400 and 310 <= params.maximum <= 410)


def make_mesh(params, scene, obj):
    args=tuple(getattr(params,key) for key in VALUES)
    model=ControlledCalf(*args[:5],reference=args[5],upper=args[7] if args[6] else None)
    # Bound interactive allocation explicitly before constructing Python face lists.
    if sum(np.ceil(np.diff(model.depth)/STEP))*ANGLES > 1000000:
        raise ValueError("Для этих мерок требуется более миллиона граней. Построение отменено.")
    rings=model.grid()
    units=scene.unit_settings
    mm_per_unit=1000*(units.scale_length if units.system!="NONE" else 1.)
    matrix=np.array(obj.matrix_world.to_3x3()) if obj else np.eye(3)
    # Compensate object and parent scaling while leaving their transforms intact.
    u,s,vt=np.linalg.svd(matrix)
    if s.min()<=0:
        raise ValueError("Нулевой масштаб объекта или родителя. Задайте ненулевой масштаб.")
    rotation=u@vt
    if np.linalg.det(rotation)<0:
        u[:,-1]*=-1
        rotation=u@vt
    local=(rings/mm_per_unit)@np.linalg.solve(matrix,rotation).T
    coords=local.astype(np.float32)
    if not np.isfinite(coords).all():
        raise ValueError("Координаты выходят за точность сетки Blender.")
    mesh=bpy.data.meshes.new("Накладка · поверхность")
    try:
        mesh.from_pydata(coords.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
        mesh.update()
        mesh.polygons.foreach_set("use_smooth",np.ones(len(mesh.polygons),dtype=bool))
        if obj:
            for mat in obj.data.materials:
                mesh.materials.append(mat)
            old_count=len(obj.data.polygons)
            if old_count and old_count%ANGLES==0 and len(mesh.materials)>1:
                indices=np.empty(old_count,dtype=np.int32)
                obj.data.polygons.foreach_get("material_index",indices)
                row=np.linspace(0,old_count//ANGLES-1,len(rings)-1).round().astype(int)
                mesh.polygons.foreach_set("material_index",indices.reshape(-1,ANGLES)[row].ravel())
        actual=np.empty(coords.size,dtype=np.float32)
        mesh.vertices.foreach_get("co",actual)
        mm=actual.reshape(coords.shape).astype(float)@matrix.T@rotation*mm_per_unit
        depth=-mm[:,:,2].mean(axis=1)
        perimeter=np.linalg.norm(np.roll(mm,-1,axis=1)-mm,axis=2).sum(axis=1)
        peak=int(perimeter.argmax())
        measured=(depth[-1]-depth[0],perimeter[-1],perimeter[peak],depth[peak]-depth[0],perimeter[0])
        if not np.isfinite(measured).all() or np.any(np.diff(depth)<=0) or np.any(perimeter<=0):
            raise ValueError("Сечения выродились при записи координат Blender.")
        return mesh,list(measured)
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise


def rebuild(operator,context,create):
    if _pending is not None:
        cancel_pending()
    obj=target(context)
    if create and models(context) or not create and obj is None:
        operator.report({"WARNING"},"Проверьте выбор модели в текущей сцене.")
        return {"CANCELLED"}
    if obj and (not obj.is_editable or obj.mode!="OBJECT"):
        operator.report({"WARNING"},"Для обновления нужен редактируемый объект в объектном режиме.")
        return {"CANCELLED"}
    params=(context.scene if create else obj).nakladka_params
    context.view_layer.update()
    try:
        with np.errstate(over="raise",invalid="raise",divide="raise"):
            mesh,measured=make_mesh(params,context.scene,obj)
    except (ValueError,RuntimeError,ArithmeticError,MemoryError,np.linalg.LinAlgError,OSError) as exc:
        message=str(exc)
        operator.report({"WARNING"},message if any("А"<=c<="я" for c in message)
                        else "Построение невозможно. Проверьте мерки, масштаб и файлы эталонов.")
        return {"CANCELLED"}
    old=obj.data if obj else None
    prior_measures=list(obj["nakladka_measured_mm"]) if obj and "nakladka_measured_mm" in obj else None
    prior_inputs=obj.get("nakladka_built_inputs") if obj else None
    try:
        if create:
            obj=bpy.data.objects.new("Накладка V2",mesh)
            obj[MARK]=1
            for key in (*VALUES,"auto","show_sizes"):
                setattr(obj.nakladka_params,key,getattr(params,key))
            context.scene.collection.objects.link(obj)
        else:
            obj.data=mesh
        store_result(obj,params,measured)
    except Exception:
        if create and obj:
            bpy.data.objects.remove(obj,do_unlink=True)
        elif old:
            obj.data=old
            for key,value in (("nakladka_measured_mm",prior_measures),("nakladka_built_inputs",prior_inputs)):
                if value is not None:
                    obj[key]=value
                elif key in obj:
                    del obj[key]
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
        operator.report({"WARNING"},"Не удалось записать модель. Проверьте доступность объекта для редактирования.")
        return {"CANCELLED"}
    if _pending is not None:
        cancel_pending()
    if old and not old.users:
        bpy.data.meshes.remove(old)
    if create:
        for selected in context.selected_objects:
            selected.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active=obj
    operator.report({"WARNING"} if outside(params) else {"INFO"},
                    "Форма построена. Мерки вне основной области испытаний." if outside(params)
                    else "Форма построена.")
    return {"FINISHED"}


def input_record(params):
    keys=VALUES if params.manual_upper else VALUES[:6]
    return json.dumps({key:getattr(params,key) for key in keys})


def store_result(obj,params,measured):
    obj["nakladka_measured_mm"]=measured
    obj["nakladka_built_inputs"]=input_record(params)


class NAKLADKA_OT_Create(bpy.types.Operator):
    bl_idname="nakladka.create"
    bl_label="Создать модель"
    bl_description="Создать открытую поверхность по введённым меркам"
    bl_options={"REGISTER","UNDO"}

    @classmethod
    def poll(cls,context):
        return context.mode=="OBJECT" and not models(context)

    def execute(self,context):
        return rebuild(self,context,True)


class NAKLADKA_OT_Update(bpy.types.Operator):
    bl_idname="nakladka.update"
    bl_label="Обновить форму"
    bl_description="Перестроить сетку указанной модели по текущим полям"
    bl_options={"REGISTER","UNDO"}

    @classmethod
    def poll(cls,context):
        return context.mode=="OBJECT" and target(context) is not None

    def execute(self,context):
        return rebuild(self,context,False)


class NAKLADKA_OT_Reset(bpy.types.Operator):
    bl_idname="nakladka.reset"
    bl_label="Восстановить эталонные параметры"
    bl_description="Вернуть правый эталон C; при автообновлении сразу перестроить форму"
    bl_options={"REGISTER","UNDO"}

    @classmethod
    def poll(cls,context):
        obj=target(context)
        return context.mode=="OBJECT" and (obj.is_editable if obj else not models(context))

    def execute(self,context):
        params=(target(context) or context.scene).nakladka_params
        prior=[getattr(params,key) for key in VALUES]
        for key,value in zip(VALUES,DEFAULTS):
            setattr(params,key,value)
        if target(context) and params.auto:
            result=rebuild(self,context,False)
            if result!={"FINISHED"}:
                for key,value in zip(VALUES,prior):
                    setattr(params,key,value)
            return result
        return {"FINISHED"}


class NAKLADKA_PT_Main(bpy.types.Panel):
    bl_label="Наружная форма голени"
    bl_idname="NAKLADKA_PT_main"
    bl_space_type="VIEW_3D"
    bl_region_type="UI"
    bl_category="Nakladka V2"

    def draw(self,context):
        layout=self.layout
        obj=target(context)
        if not obj and models(context):
            layout.label(text="Выберите одну из моделей накладки.",icon="INFO")
            return
        params=(obj or context.scene).nakladka_params
        if obj:
            layout.label(text=obj.name,icon="MESH_DATA")
        layout.label(text="Мерки · мм")
        layout.prop(params,"auto")
        if params.auto and not context.preferences.edit.use_global_undo:
            layout.label(text="Для автообновления включите Global Undo.",icon="INFO")
        fields(layout,params)
        layout.label(text=f"Верх по расчёту: {auto_top(params):.2f} мм")
        layout.prop(params,"show_sizes")
        if not (0<params.lower<params.maximum and 0<params.peak<params.length):
            layout.label(text="Проверьте обхваты и глубину пика.",icon="ERROR")
        elif params.manual_upper and not 0<params.upper<params.maximum:
            layout.label(text="Верх должен быть больше 0 и меньше икры.",icon="ERROR")
        elif outside(params):
            layout.label(text="Вне основной области испытаний",icon="ERROR")
        layout.label(text="Естественность формы оцените визуально.")
        layout.operator("nakladka.create")
        layout.operator("nakladka.update")
        layout.operator("nakladka.reset")
        if obj and "nakladka_measured_mm" in obj:
            if obj.get("nakladka_built_inputs")!=input_record(params):
                layout.label(text="Мерки ещё не применены.",icon="INFO")
            box=layout.box()
            box.label(text="После построения, мм")
            for label,value in zip(("Длина","Нижний обхват","Максимальный обхват","До максимума сверху","Верхний обхват"),obj["nakladka_measured_mm"]):
                box.label(text=f"{label}: {value:.3f}")


def fields(layout,params):
    for key,label in zip(VALUES[:5],("Длина","Низ","Икра","До пика","Сторона")):
        layout.prop(params,key,text=label)
    header,body=layout.panel("nakladka_v207_advanced",default_closed=True)
    header.label(text="Расширенные настройки")
    if body:
        body.prop(params,"reference")
        body.prop(params,"manual_upper")
        if params.manual_upper:
            body.prop(params,"upper")


_draw_handle=None


@persistent
def cancel_for_history(*args):
    cancel_pending()


CLASSES=(NAKLADKA_PG_Parameters,NAKLADKA_OT_Create,NAKLADKA_OT_Update,NAKLADKA_OT_Reset,NAKLADKA_PT_Main)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    for owner in (bpy.types.Object,bpy.types.Scene):
        owner.nakladka_params=PointerProperty(type=NAKLADKA_PG_Parameters)


    global _draw_handle
    _draw_handle=bpy.types.SpaceView3D.draw_handler_add(overlay.draw,(target,),"WINDOW","POST_PIXEL")
    for handlers in (bpy.app.handlers.load_pre,bpy.app.handlers.save_pre,bpy.app.handlers.undo_pre,bpy.app.handlers.redo_pre):
        handlers.append(cancel_for_history)


def unregister():
    global _draw_handle
    cancel_for_history()
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle,"WINDOW")
        _draw_handle=None
    for handlers in (bpy.app.handlers.load_pre,bpy.app.handlers.save_pre,bpy.app.handlers.undo_pre,bpy.app.handlers.redo_pre):
        if cancel_for_history in handlers:
            handlers.remove(cancel_for_history)
    for owner in (bpy.types.Object,bpy.types.Scene):
        del owner.nakladka_params
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
