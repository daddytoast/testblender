bl_info = {
    "name": "Nakladka V2",
    "author": "Проект Накладка V2",
    "version": (2, 6, 0),
    "blender": (5, 1, 2),
    "location": "3D-вид → боковая панель → Nakladka V2",
    "description": "Создание и обновление наружной поверхности голени по меркам",
    "category": "3D View",
}

import json
import bpy
import numpy as np
from bpy.props import EnumProperty, FloatProperty, PointerProperty
from .core.calf_adaptive import AdaptiveCalf
from .core.calf_math import ANGLES, STEP, quads

MARK = "nakladka_v206_model"
VALUES = ("length", "lower", "maximum", "peak", "side", "reference")
DEFAULTS = (350., 220., 360., 105., "right", "C")


class NAKLADKA_PG_Parameters(bpy.types.PropertyGroup):
    length: FloatProperty(name="Длина голени, мм", default=350, precision=2,
                          description="Расстояние между верхней и нижней плоскостями")
    lower: FloatProperty(name="Нижний обхват, мм", default=220, precision=2,
                         description="Периметр контура в нижней плоскости")
    maximum: FloatProperty(name="Максимальный обхват икры, мм", default=360, precision=2,
                           description="Наибольший горизонтальный обхват")
    peak: FloatProperty(name="До максимума сверху, мм", default=105, precision=2,
                        description="Расстояние от верхней границы вниз до максимального обхвата")
    side: EnumProperty(name="Сторона", items=[("right","Правая","Правая голень"),
                                              ("left","Левая","Зеркальное отражение правой")])
    reference: EnumProperty(name="Эталон", items=[("C","C — анатомический","Основной эталон"),
                                                  ("D","D — стилизованный","Более мягкие переходы")])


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
    model=AdaptiveCalf(*args[:5],reference=args[5])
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
        measured=(depth[-1]-depth[0],perimeter[-1],perimeter[peak],depth[peak]-depth[0])
        if not np.isfinite(measured).all() or np.any(np.diff(depth)<=0) or np.any(perimeter<=0):
            raise ValueError("Сечения выродились при записи координат Blender.")
        return mesh,list(measured)
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise


def rebuild(operator,context,create):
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
            for key in VALUES:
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
    return json.dumps({key:getattr(params,key) for key in VALUES})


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
    bl_description="Заполнить поля мерками правого эталона C. Геометрия обновляется кнопкой «Обновить форму»"
    bl_options={"REGISTER","UNDO"}

    @classmethod
    def poll(cls,context):
        obj=target(context)
        return context.mode=="OBJECT" and (obj.is_editable if obj else not models(context))

    def execute(self,context):
        params=(target(context) or context.scene).nakladka_params
        for key,value in zip(VALUES,DEFAULTS):
            setattr(params,key,value)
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
        for key in VALUES[:-1]:
            layout.prop(params,key)
        header,body=layout.panel("nakladka_v206_advanced",default_closed=True)
        header.label(text="Расширенные настройки")
        if body:
            body.prop(params,"reference")
        if params.maximum>0 and params.length>0 and outside(params):
            layout.label(text="Вне основной области испытаний",icon="ERROR")
        layout.label(text="Естественность формы оцените визуально.")
        layout.operator("nakladka.create")
        layout.operator("nakladka.update")
        layout.operator("nakladka.reset")
        if obj and "nakladka_measured_mm" in obj:
            if obj.get("nakladka_built_inputs")!=input_record(params):
                layout.label(text="Мерки изменены. Обновите форму.",icon="INFO")
            box=layout.box()
            box.label(text="После построения, мм")
            for label,value in zip(("Длина","Нижний обхват","Максимальный обхват","До максимума сверху"),obj["nakladka_measured_mm"]):
                box.label(text=f"{label}: {value:.3f}")


CLASSES=(NAKLADKA_PG_Parameters,NAKLADKA_OT_Create,NAKLADKA_OT_Update,NAKLADKA_OT_Reset,NAKLADKA_PT_Main)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    for owner in (bpy.types.Object,bpy.types.Scene):
        owner.nakladka_params=PointerProperty(type=NAKLADKA_PG_Parameters)


def unregister():
    for owner in (bpy.types.Object,bpy.types.Scene):
        del owner.nakladka_params
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
